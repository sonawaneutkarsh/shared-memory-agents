import json
import sys
import pathlib

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
from meko_client import MekoClient, MekoError, _parse_body
from meko_adapter import MekoAdapter


class FakeTransport:
    """Records calls; answers initialize/tools like Meko MCP would."""

    def __init__(self, sse=False):
        self.calls = []
        self.sse = sse

    def __call__(self, url, headers, payload):
        self.calls.append((headers, payload))
        method = payload["method"]
        if method == "notifications/initialized":
            return 202, {}, ""
        if method == "initialize":
            result = {"protocolVersion": "2025-03-26",
                      "serverInfo": {"name": "meko"}}
        elif method == "tools/list":
            result = {"tools": [{"name": "memory_add"}]}
        elif method == "tools/call":
            name = payload["params"]["name"]
            inner = {"id": "mem-1", "tool": name,
                     "args": payload["params"]["arguments"]}
            result = {"content": [{"type": "text",
                                   "text": json.dumps(inner)}]}
        else:
            result = {}
        msg = {"jsonrpc": "2.0", "id": payload.get("id"),
               "result": result}
        body = (f"event: message\ndata: {json.dumps(msg)}\n\n"
                if self.sse else json.dumps(msg))
        return 200, {"Mcp-Session-Id": "sess-1"}, body


def live_adapter(sse=False):
    t = FakeTransport(sse=sse)
    client = MekoClient(api_key="mko_tkn_test", datapack_id="dp-1",
                        transport=t)
    return MekoAdapter(client=client), t


def test_auth_headers_and_session():
    a, t = live_adapter()
    a.memory_add(key="d", value="Jan 11", author="w", role="worker")
    headers = [h for h, _ in t.calls]
    assert all(h["Authorization"] == "Bearer mko_tkn_test"
               for h in headers)
    assert all(h["User-Agent"] for h in headers)
    assert headers[-1]["Mcp-Session-Id"] == "sess-1"
    methods = [p["method"] for _, p in t.calls]
    assert methods[:2] == ["initialize", "notifications/initialized"]


def test_datapack_id_injected_and_sse_parsed():
    a, t = live_adapter(sse=True)
    out = a.context_search("deadline")
    assert out["meko"]["tool"] == "context_search"
    assert out["meko"]["args"]["datapack_id"] == "dp-1"


def test_contested_fact_never_reaches_meko():
    a, t = live_adapter()
    a.memory_add(key="p", value="EUR", author="w1", role="worker",
                 confidence=0.9)
    before = len(t.calls)
    r = a.memory_add(key="p", value="USD", author="w2", role="worker",
                     confidence=0.85)
    assert r["result"] == "contested_quarantined" and r["meko"] is None
    assert len(t.calls) == before  # no Meko write for quarantined fact


def test_verified_fact_promoted():
    a, t = live_adapter()
    a.memory_add(key="d", value="11:59 PM", author="w", role="worker")
    r = a.memory_add(key="d", value="11:00 AM", author="c",
                     role="critic", verified=True, source="rules")
    tools = [p["params"]["name"] for _, p in t.calls
             if p["method"] == "tools/call"]
    assert tools[-2:] == ["memory_add", "memory_promote"]
    assert r["meko_promoted"]["args"]["memory_ids"] == ["mem-1"]


def test_no_key_local_only_honest_status():
    a = MekoAdapter(client=MekoClient(api_key=""))
    assert a.live is False
    assert "NOT a valid" in a.status()["note"]
    r = a.memory_add(key="d", value="x", author="w", role="worker")
    assert r["result"] == "stored" and r["meko"] is None


def test_parse_body_and_error():
    assert _parse_body('{"a":1}') == {"a": 1}
    assert _parse_body('data: {"b":2}\n\n') == {"b": 2}

    def boom(url, headers, payload):
        return 401, {}, "unauthorized"
    c = MekoClient(api_key="bad", transport=boom)
    try:
        c.initialize()
        assert False, "should raise"
    except MekoError as e:
        assert "401" in str(e)




def test_conversation_started_before_write_and_injected():
    a, t = live_adapter()
    a.memory_add(key="d", value="x", author="worker-1", role="worker")
    tools = [(p["params"]["name"], p["params"]["arguments"])
             for _, p in t.calls if p["method"] == "tools/call"]
    assert tools[0][0] == "conversation_create"
    assert tools[1][0] == "memory_add"
    assert tools[1][1]["conversation_id"] == "mem-1"  # fake id
    assert tools[1][1]["agent_id"] == "supervisor-team"
    assert json.loads(tools[1][1]["metadata"])["author"] == "worker-1"


def test_sse_incremental_and_incomplete_read():
    import http.client
    from meko_client import _read_response_body

    class Resp:
        def __init__(self, lines):
            self.lines = list(lines)
        def readline(self):
            if not self.lines:
                raise AssertionError("read past complete event")
            return self.lines.pop(0)

    body = _read_response_body(
        Resp([b'event: message\n', b'data: {"id": 7, "result": {}}\n',
              b'data: {"id": 8}\n']), {"id": 7})
    assert '"id": 7' in body and '"id": 8' not in body

    class Broken:
        def readline(self):
            raise http.client.IncompleteRead(b'data: {"id": 1}\n')
    assert "id" in _read_response_body(Broken(), {"id": 1})


def test_retry_idempotent_only():
    calls = {"n": 0}

    def flaky(url, headers, payload):
        calls["n"] += 1
        if payload["method"] == "initialize" and calls["n"] == 1:
            raise TimeoutError("slow")
        if payload["method"] == "notifications/initialized":
            return 202, {}, ""
        msg = {"jsonrpc": "2.0", "id": payload.get("id"), "result": {}}
        return 200, {}, json.dumps(msg)

    MekoClient(api_key="k", transport=flaky).initialize()
    assert calls["n"] == 3  # failed init, retried init, notification

    calls["n"] = 0

    def flaky_call(url, headers, payload):
        if payload["method"] == "tools/call":
            calls["n"] += 1
            raise TimeoutError("ambiguous write")
        if payload["method"] == "notifications/initialized":
            return 202, {}, ""
        msg = {"jsonrpc": "2.0", "id": payload.get("id"), "result": {}}
        return 200, {}, json.dumps(msg)

    c = MekoClient(api_key="k", transport=flaky_call)
    try:
        c.call_tool("memory_add", {"text": "x"})
        assert False
    except TimeoutError:
        pass
    assert calls["n"] == 1  # never replay a non-idempotent write


def test_kb_upload_posts_bytes():
    import requests
    a, t = live_adapter()
    seen = {}

    class FakeResp:
        status_code = 200

    orig = a.client.call_tool
    a.client.call_tool = lambda name, args=None: (
        {"upload_url": "https://bucket.s3.amazonaws.com/up"
                       "?X-Amz-Signature=sekret",
         "fields": {"policy": "sekret"}, "key": "k1",
         "datapack_id": "dp-1"}
        if name == "knowledgebase_upload_document" else orig(name, args))
    real = requests.post
    requests.post = lambda url, data=None, files=None, timeout=None: (
        seen.update(method="POST", timeout=timeout, data=data,
                    files=files) or FakeResp())
    try:
        out = a.knowledge_upload("x.md", b"hello")
    finally:
        requests.post = real
    assert seen["method"] == "POST" and seen["timeout"] == 20
    assert seen["files"] == {"file": ("x.md", b"hello")}
    assert out["upload_status"] == 200
    assert "sekret" not in json.dumps(out)  # presigned never returned
    assert set(out) <= {"datapack_id", "key", "already_uploaded",
                        "upload_status"}


def test_private_fact_never_syncs_and_worker_cannot_promote():
    a, t = live_adapter()
    before = len(t.calls)
    r = a.memory_add(key="secret.note", value="private-value-123",
                     author="w", role="worker", visibility="private")
    assert r["result"] == "stored" and r["meko"] is None
    assert len(t.calls) == before  # zero cloud calls for private fact
    # Worker self-asserting verified: stripped, no promotion.
    r = a.memory_add(key="d", value="Jan 11", author="w", role="worker",
                     verified=True)
    tools = [p["params"]["name"] for _, p in t.calls
             if p["method"] == "tools/call"]
    assert "memory_promote" not in tools
    assert "meko_promoted" not in r
    meta = json.loads([p["params"]["arguments"]["metadata"]
                       for _, p in t.calls if p["method"] == "tools/call"
                       and p["params"]["name"] == "memory_add"][-1])
    assert meta["verified"] is False


def test_cloud_search_filtered_vs_quarantine_and_visibility():
    a, t = live_adapter()
    a.memory_add(key="price", value="EUR-100", author="w1", role="worker",
                 confidence=0.9)
    a.memory_add(key="price", value="USD-999", author="w2", role="worker",
                 confidence=0.85)  # contested challenger, quarantined
    a.memory_add(key="note", value="private-value-123", author="h",
                 role="human", visibility="private")
    cloud = {"results": [
        {"text": "[price] EUR-100 (author=w1)",
         "metadata": json.dumps({"key": "price",
                                 "visibility": "shared"})},
        {"text": "[price] USD-999 (author=w2)",
         "metadata": json.dumps({"key": "price",
                                 "visibility": "shared"})},
        {"text": "[note] private-value-123",
         "metadata": json.dumps({"key": "note",
                                 "visibility": "private"})},
        {"text": "stale copy mentioning private-value-123"},
        {"text": "[deadline] Jan 11",
         "metadata": json.dumps({"key": "deadline",
                                 "visibility": "shared"})},
    ]}
    orig = a.client.call_tool
    a.client.call_tool = lambda name, args=None: (
        cloud if name == "context_search" else orig(name, args))
    out = a.context_search("price", requester_role="worker")
    texts = [e["text"] for e in out["meko"]["results"]]
    assert texts == ["[price] EUR-100 (author=w1)",
                     "[deadline] Jan 11"]


def test_endpoint_https_host_allowlist():
    for bad in ("http://mcp.mekodata.ai/mcp",
                "https://evil.example.com/mcp",
                "https://mcp.mekodata.ai.evil.com/mcp",
                "https://user:pass@mcp.mekodata.ai/mcp"):
        try:
            MekoClient(api_key="k", url=bad, transport=lambda *a: None)
            assert False, bad
        except ValueError:
            pass
    MekoClient(api_key="k", url="https://mcp.mekodata.ai/mcp",
               transport=lambda *a: None)
    MekoClient(api_key="", url="http://localhost:8080/mcp",
               transport=lambda *a: None)


def test_errors_and_returns_redacted():
    def boom(url, headers, payload):
        return 401, {}, ("bad Bearer mko_tkn_secret123 "
                         "https://x.s3.amazonaws.com/k"
                         "?X-Amz-Signature=sekret&token=abc")
    c = MekoClient(api_key="k", transport=boom)
    try:
        c.initialize()
        assert False
    except MekoError as e:
        assert "secret123" not in str(e) and "sekret" not in str(e)
        assert "token=abc" not in str(e)


def test_kb_all_branches_allowlisted():
    a, t = live_adapter()
    orig = a.client.call_tool
    secret_req = {"upload_url": "https://bucket.s3.amazonaws.com/up"
                                "?X-Amz-Signature=sekret",
                  "fields": {"policy": "sekret"}, "key": "k1",
                  "datapack_id": "dp-1", "already_uploaded": True}
    a.client.call_tool = lambda name, args=None: (
        secret_req if name == "knowledgebase_upload_document"
        else orig(name, args))
    out = a.knowledge_upload("x.md", b"hi")
    assert out == {"datapack_id": "dp-1", "key": "k1",
                   "already_uploaded": True}
    # No-URL branch and disallowed-host branch leak nothing either.
    for req in ({"fields": {"policy": "sekret"}, "key": "k2"},
                {"upload_url": "https://evil.example.com/up?sig=sekret",
                 "fields": {"policy": "sekret"}, "key": "k3"}):
        a.client.call_tool = lambda name, args=None, req=req: (
            req if name == "knowledgebase_upload_document"
            else orig(name, args))
        out = a.knowledge_upload("x.md", b"hi")
        assert "sekret" not in json.dumps(out)
        assert "upload_url" not in out and "fields" not in out


def test_transport_buffers_complete_json_and_reraises_stream_errors():
    import requests
    from meko_client import _requests_transport

    class FakeResp:
        status_code = 200
        headers = {}
        def __init__(self, lines, fail=False):
            self._lines, self._fail = lines, fail
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False
        def iter_lines(self, decode_unicode=True):
            yield from self._lines
            if self._fail:
                raise requests.exceptions.ChunkedEncodingError("cut")

    real = requests.post
    try:
        # Pretty JSON across lines: buffer until complete, don't
        # break on the first "{" line.
        requests.post = lambda *a, **k: FakeResp(
            ['{"jsonrpc": "2.0",', ' "id": 1, "result": {}}'])
        status, _, body = _requests_transport("u", {}, {"id": 1})
        assert json.loads(body)["id"] == 1
        # Stream dies mid-message: error propagates, no partial body.
        requests.post = lambda *a, **k: FakeResp(
            ['data: {"id": 2, "result":'], fail=True)
        try:
            _requests_transport("u", {}, {"id": 1})
            assert False
        except requests.exceptions.ChunkedEncodingError:
            pass
    finally:
        requests.post = real


def test_network_errors_retry_idempotent_tool_single_attempt():
    import requests
    calls = {"init": 0, "tool": 0}

    def flaky(url, headers, payload):
        if payload["method"] == "initialize":
            calls["init"] += 1
            if calls["init"] == 1:
                raise requests.exceptions.ConnectionError("down")
        if payload["method"] == "notifications/initialized":
            return 202, {}, ""
        if payload["method"] == "tools/call":
            calls["tool"] += 1
            raise requests.exceptions.Timeout("ambiguous write")
        msg = {"jsonrpc": "2.0", "id": payload.get("id"), "result": {}}
        return 200, {}, json.dumps(msg)

    c = MekoClient(api_key="k", transport=flaky)
    c.initialize()  # requests ConnectionError retried (idempotent)
    assert calls["init"] == 2
    try:
        c.call_tool("memory_add", {"text": "x"})
        assert False
    except requests.exceptions.Timeout:
        pass
    assert calls["tool"] == 1  # exactly one attempt for a tool write


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn(); print("PASS", name)
    print("ALL PASS")
