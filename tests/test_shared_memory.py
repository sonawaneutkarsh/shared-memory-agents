import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
from shared_memory import SharedMemory


def fresh():
    return SharedMemory("test")


def test_critic_correction_supersedes_worker():
    m = fresh()
    m.memory_add(key="d", value="11:59 PM", author="w", role="worker",
                 confidence=0.99)
    r = m.memory_add(key="d", value="11:00 AM", author="c", role="critic",
                     source="rules", confidence=0.8, verified=True)
    assert r["result"] == "superseded" and m.get("d").value == "11:00 AM"
    assert m.get("d").version == 2


def test_equal_tier_conflict_quarantined():
    m = fresh()
    m.memory_add(key="p", value="EUR", author="w1", role="worker",
                 confidence=0.9)
    r = m.memory_add(key="p", value="USD", author="w2", role="worker",
                     confidence=0.85)
    assert r["result"] == "contested_quarantined"
    assert m.get("p").value == "EUR"  # original kept, challenger parked


def test_lower_trust_rejected_and_duplicate_dropped():
    m = fresh()
    m.memory_add(key="r", value="ask first", author="h", role="human",
                 confidence=1.0)
    assert m.memory_add(key="r", value="post freely", author="w",
                        role="worker")["result"] == "rejected_lower_trust"
    assert m.memory_add(key="r", value="ask first", author="w",
                        role="worker")["result"] == "duplicate_dropped"


def test_private_visibility_and_context_budget():
    m = fresh()
    m.memory_add(key="secret", value="x", author="c", role="cortex",
                 visibility="private")
    assert m.get("secret", "worker") is None
    assert m.get("secret", "cortex") is not None
    for i in range(20):
        m.memory_add(key=f"fact{i}", value="deadline " + "word " * 20,
                     author="w", role="worker")
    ctx = m.context_search("deadline", token_budget=60)
    assert ctx["tokens_sent"] <= 60 and ctx["omitted"]
    assert ctx["reduction_pct"] > 50


def test_explain_trace():
    m = fresh()
    m.memory_add(key="d", value="Jan 11", author="w", role="worker",
                 source="rules")
    m.trace_add("cortex", "submit early", "deadline risk", ["d"])
    out = m.explain("submit")
    assert out["reason"] == "deadline risk"
    assert out["facts"][0]["source"] == "rules"


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn(); print("PASS", name)
    print("ALL PASS")
