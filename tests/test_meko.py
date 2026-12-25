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
        {"upload_url": "https://example.invalid/up"}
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


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn(); print("PASS", name)
    print("ALL PASS")
