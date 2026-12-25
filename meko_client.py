"""Real Meko Cloud MCP client (streamable HTTP, JSON-RPC 2.0).

Docs (checked Dec 24, 2026):
- Endpoint https://mcp.mekodata.ai/mcp, API key from Settings > API Keys
  (docs.mekodata.ai/reference/mcp-server/).
- Auth: `Authorization: Bearer <key>`; a User-Agent header is also
  required (Cloud WAF rejects requests without either)
  (docs.mekodata.ai/integrations/).
- Key comes from env MEKO_API_KEY only. Never hardcode, never commit.
  Optional MEKO_MCP_URL override (local Meko), MEKO_DATAPACK_ID default.

Transport is injectable for tests: callable(url, headers, payload_dict)
-> (status, headers_dict, body_text). Default uses urllib (stdlib only).
Responses may be plain JSON or SSE (`data:` lines); both are parsed.
Mcp-Session-Id from initialize is echoed on later calls when present.
"""
from __future__ import annotations

import http.client
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_URL = "https://mcp.mekodata.ai/mcp"
PROTOCOL_VERSION = "2025-03-26"

# The API key is sent as a Bearer header to this endpoint, so an
# env/argument override must never be able to redirect it elsewhere.
ALLOWED_HOSTS = {"mcp.mekodata.ai"}
ALLOWED_HOST_SUFFIXES = (".mekodata.ai",)
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


def validate_endpoint(url):
    """HTTPS + host allowlist (http only for loopback local Meko)."""
    parts = urllib.parse.urlsplit(url or "")
    host = (parts.hostname or "").lower()
    if parts.username or parts.password:
        raise ValueError("Meko endpoint must not contain credentials")
    if host in LOCAL_HOSTS:
        if parts.scheme not in ("http", "https"):
            raise ValueError("Meko local endpoint must be http(s)")
        return url
    if parts.scheme != "https":
        raise ValueError("Meko endpoint must be https")
    if host not in ALLOWED_HOSTS and not host.endswith(
            ALLOWED_HOST_SUFFIXES):
        raise ValueError(f"Meko endpoint host not allowed: {host!r}")
    return url


_SENSITIVE_KEY = re.compile(
    r"(?i)(api[_-]?key|access[_-]?key|secret|token|password|signature|"
    r"authorization|upload_url|presigned|fields|credential)")
# Query params that carry presigned-URL signatures.
_SIGNED_PARAM = re.compile(
    r"(?i)(x-amz-[^=&\s\"']+|awsaccesskeyid|signature|sig|token|"
    r"access_token|api[_-]?key)=[^&\s\"']+")


def redact_text(text):
    """Strip bearer/API keys and signed-URL material from any string
    that may reach an error message, log, or demo return value."""
    text = str(text)
    text = re.sub(r"(?i)bearer\s+[A-Za-z0-9._\-]+", "Bearer [redacted]",
                  text)
    text = re.sub(r"\bmko_[A-Za-z0-9._\-]+", "[redacted]", text)
    text = _SIGNED_PARAM.sub(lambda m: m.group(0).split("=")[0]
                             + "=[redacted]", text)
    text = re.sub(
        r'(?i)("(?:api[_-]?key|secret|token|password|signature|'
        r'upload_url|authorization)"\s*:\s*")[^"]*(")',
        r"\1[redacted]\2", text)
    return text


def redact_obj(obj):
    """Deep-redact sensitive keys/values in a server return value."""
    if isinstance(obj, dict):
        return {k: ("[redacted]" if _SENSITIVE_KEY.search(str(k))
                    else redact_obj(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [redact_obj(v) for v in obj]
    if isinstance(obj, str):
        return redact_text(obj)
    return obj


class MekoError(RuntimeError):
    pass


TIMEOUT = 20
IDEMPOTENT_METHODS = {"initialize", "tools/list"}


def _read_response_body(resp, payload):
    """Read incrementally; stop once a complete SSE data event for this
    request id arrives instead of waiting for EOF. The Meko SSE stream
    through some proxies never terminates cleanly, so resp.read() hangs
    to timeout or raises IncompleteRead. Partial bytes are usable."""
    want_id = payload.get("id")
    chunks = []
    buffered = ""  # accumulates a multi-line plain-JSON body
    try:
        while True:
            line = resp.readline()
            if not line:
                break
            chunks.append(line)
            text = line.decode(errors="replace").strip()
            if text.startswith("data:"):
                chunk = text[5:].strip()
                if chunk and chunk != "[DONE]":
                    try:
                        msg = json.loads(chunk)
                    except ValueError:
                        continue
                    if want_id is None or msg.get("id") == want_id:
                        break
            elif text:
                # Plain JSON may span lines: buffer until it parses
                # as one complete document, never break on line 1.
                buffered += text
                if buffered.startswith("{"):
                    try:
                        json.loads(buffered)
                        break
                    except ValueError:
                        continue
    except http.client.IncompleteRead as e:
        if e.partial:
            chunks.append(e.partial)
        body = b"".join(chunks).decode(errors="replace")
        if _complete_message(body, want_id):
            return body
        raise  # truncated stream: surface it, don't fake a body
    return b"".join(chunks).decode(errors="replace")


def _complete_message(body, want_id):
    """True if body already holds the complete JSON-RPC message."""
    try:
        msg = _parse_body(body)
    except (ValueError, TypeError):
        return False
    return isinstance(msg, dict) and (
        want_id is None or msg.get("id") == want_id)


def _requests_transport(url, headers, payload):
    """Preferred transport: urllib through some proxies returns 200
    with an empty/truncated chunked SSE body (verified live Dec 24,
    2026: 1/6 urllib vs 4/4 requests). Stream lines and stop at the
    complete data event for this request id."""
    import requests
    want_id = payload.get("id")
    lines = []
    buffered = ""  # accumulates a multi-line plain-JSON body
    with requests.post(url, json=payload, headers=headers,
                       timeout=TIMEOUT, stream=True) as resp:
        # A stream error before the complete message arrives must
        # propagate (caller retries idempotent methods only); never
        # return a partial body as if it were the response.
        for line in resp.iter_lines(decode_unicode=True):
            if not line:
                continue
            lines.append(line)
            text = line.strip()
            if text.startswith("data:"):
                chunk = text[5:].strip()
                if chunk and chunk != "[DONE]":
                    try:
                        msg = json.loads(chunk)
                    except ValueError:
                        continue
                    if want_id is None or msg.get("id") == want_id:
                        break
            elif text:
                buffered += text
                if buffered.startswith("{"):
                    try:
                        json.loads(buffered)
                        break
                    except ValueError:
                        continue  # keep buffering until complete
        return resp.status_code, dict(resp.headers), "\n".join(lines)


def _default_transport(url, headers, payload):
    try:
        import requests  # noqa: F401
    except ImportError:
        return _urllib_transport(url, headers, payload)
    return _requests_transport(url, headers, payload)


def _urllib_transport(url, headers, payload):
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(), method="POST",
        headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            return (resp.status, dict(resp.headers),
                    _read_response_body(resp, payload))
    except urllib.error.HTTPError as e:
        try:
            body = _read_response_body(e, payload)
        except Exception:
            body = ""
        return e.code, dict(e.headers or {}), body


def _parse_body(body: str):
    """Return the JSON-RPC message from a JSON or SSE body."""
    body = body.strip()
    if not body:
        return None
    if body.startswith("{"):
        return json.loads(body)
    last = None
    for line in body.splitlines():
        line = line.strip()
        if line.startswith("data:"):
            chunk = line[5:].strip()
            if chunk and chunk != "[DONE]":
                try:
                    last = json.loads(chunk)
                except ValueError:
                    continue  # incomplete event; completeness checked
                    # by caller via _complete_message / empty result
    return last


def _network_errors():
    """Exception types that mean 'no trustworthy response arrived'.
    requests' ConnectionError/Timeout do NOT subclass the builtins,
    so they must be named explicitly or idempotent retries miss them."""
    errs = [TimeoutError, ConnectionError, OSError,
            urllib.error.URLError, http.client.HTTPException]
    try:
        import requests
        errs += [requests.exceptions.ConnectionError,
                 requests.exceptions.Timeout,
                 requests.exceptions.ChunkedEncodingError]
    except ImportError:
        pass
    return tuple(errs)


class MekoClient:
    def __init__(self, api_key=None, url=None, datapack_id=None,
                 transport=None):
        self.api_key = api_key or os.environ.get("MEKO_API_KEY", "")
        self.url = validate_endpoint(
            url or os.environ.get("MEKO_MCP_URL", DEFAULT_URL))
        self.datapack_id = datapack_id or os.environ.get(
            "MEKO_DATAPACK_ID", "")
        self.transport = transport or _default_transport
        self.session_id = None
        self.conversation_id = None
        self._next_id = 0
        self.initialized = False

    @property
    def configured(self) -> bool:
        return bool(self.api_key)

    def _headers(self):
        h = {"Content-Type": "application/json",
             "Accept": "application/json, text/event-stream",
             # NOTE: "Connection: close" breaks the chunked SSE body
             # through this proxy (empty/truncated); do not add it.
             "User-Agent": "cortex-memory/1.0 (ContextCon)"}
        if self.api_key:
            h["Authorization"] = f"Bearer {self.api_key}"
        if self.session_id:
            h["Mcp-Session-Id"] = self.session_id
        return h

    def _rpc(self, method, params=None, notify=False):
        payload = {"jsonrpc": "2.0", "method": method,
                   "params": params or {}}
        if not notify:
            self._next_id += 1
            payload["id"] = self._next_id
        # Retry only idempotent methods; tools/call (e.g. memory_add,
        # no dedupe) must never be replayed after an ambiguous failure.
        attempts = 3 if method in IDEMPOTENT_METHODS else 1
        for attempt in range(attempts):
            try:
                status, headers, body = self.transport(
                    self.url, self._headers(), payload)
                if (attempt < attempts - 1 and not notify
                        and (not body.strip() or status >= 500)):
                    time.sleep(0.5 * (attempt + 1))
                    continue
                break
            except _network_errors():
                # Idempotent methods retry; tools/call gets exactly
                # one attempt (attempts == 1) and the error surfaces.
                if attempt == attempts - 1:
                    raise
                time.sleep(0.5 * (attempt + 1))
        sid = headers.get("Mcp-Session-Id") or headers.get(
            "mcp-session-id")
        if sid:
            self.session_id = sid
        if status >= 400:
            raise MekoError(redact_text(
                f"Meko HTTP {status} on {method}: {body[:300]}"))
        if notify:
            return None
        try:
            msg = _parse_body(body)
        except ValueError:
            raise MekoError(
                f"incomplete Meko response on {method}") from None
        if msg is None:
            raise MekoError(f"empty Meko response on {method}")
        if "error" in msg:
            raise MekoError(redact_text(
                f"Meko error on {method}: {msg['error']}"))
        return msg.get("result", {})

    def initialize(self):
        result = self._rpc("initialize", {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {},
            "clientInfo": {"name": "cortex-memory", "version": "1.0"}})
        self._rpc("notifications/initialized", notify=True)
        self.initialized = True
        return result

    def list_tools(self):
        if not self.initialized:
            self.initialize()
        return self._rpc("tools/list").get("tools", [])

    def call_tool(self, name, arguments=None):
        if not self.initialized:
            self.initialize()
        args = dict(arguments or {})
        if self.datapack_id and "datapack_id" not in args:
            args["datapack_id"] = self.datapack_id
        # Live schemas require conversation_id on memory_add/promote,
        # context_search, artifact_put, knowledgebase upload, etc.
        if (self.conversation_id and "conversation_id" not in args
                and name != "conversation_create"):
            args["conversation_id"] = self.conversation_id
        result = self._rpc("tools/call",
                           {"name": name, "arguments": args})
        if result.get("isError"):
            raise MekoError(redact_text(
                f"Meko tool {name} error: {result}"))
        # MCP tools return content blocks; Meko payloads are JSON text.
        for block in result.get("content", []):
            if block.get("type") == "text":
                try:
                    return json.loads(block["text"])
                except (ValueError, TypeError):
                    return {"text": block["text"]}
        return result
