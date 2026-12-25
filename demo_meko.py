"""ContextCon demo, one script both modes.

No MEKO_API_KEY: local governance demo (honest label, not submittable).
With MEKO_API_KEY (+ optional MEKO_DATAPACK_ID): same flow executed on
Meko Cloud — conversation, memory, promotion, context_search,
knowledge upload, artifact, decision trace, token usage.

Run: python3 demo_meko.py
"""
import json

from meko_adapter import MekoAdapter

a = MekoAdapter()
print("STATUS", json.dumps(a.status(), indent=2))
if a.live and not a.client.datapack_id:
    print("DATAPACK", a.ensure_datapack())
if a.live:
    print("TOOLS", len(a.client.list_tools()), "Meko tools visible")
    print("CONVERSATION", a.conversation_start())

# 1. Worker writes research, one wrong unsourced deadline.
print(a.memory_add(key="cognizant.deadline",
                   value="Jan 11 2027 11:59 PM ET", author="worker-1",
                   role="worker", confidence=0.7))
print(a.memory_add(key="user.rule.approval",
                   value="never post/submit/send without user approval",
                   author="cortex", role="cortex",
                   source="APPROVAL-GATE.md", confidence=1.0))

# 2. Critic verifies at source; verified beats confident -> superseded,
#    and (live) promoted into shared knowledge.
print(a.memory_add(key="cognizant.deadline",
                   value="Jan 11 2027 11:00 AM ET", author="critic",
                   role="critic", verified=True, confidence=0.9,
                   source="https://cognizant-agenticweb.devpost.com/rules"))

# 3. Equal-tier conflict quarantined, never reaches Meko as fact.
a.memory_add(key="hevy.prize", value="EUR 11,000", author="worker-1",
             role="worker", confidence=0.9,
             source="https://www.hevyapp.com/labs/rules/")
print(a.memory_add(key="hevy.prize", value="USD 11,000",
                   author="worker-2", role="worker", confidence=0.85))

# 4. Knowledge + artifact layers.
print(a.knowledge_upload(
    "approval-gate.md",
    b"# Approval gate\nNever post, submit, or send without approval.\n"))
print(a.artifact_put("submission-plan.md",
                     "# Plan\nSubmit Jan 7-8, deadline Jan 11 11:00 AM ET",
                     author="cortex"))

# 5. Fresh agent searches instead of re-researching; slice + omissions.
ctx = a.context_search("cognizant deadline approval rule",
                       token_budget=120)
print("CONTEXT local slice:", ctx["facts"])
print("tokens sent/in-scope:", ctx["tokens_sent"], "/",
      ctx["tokens_in_scope"], "| omitted:", ctx["omitted"],
      "| reduction %:", ctx["reduction_pct"])
if ctx.get("meko"):
    print("CONTEXT meko buckets:", json.dumps(ctx["meko"])[:600])

# 6. Decision trace + audit answer.
print(a.trace_add("cortex", "schedule cognizant submit Jan 7-8",
                  "deadline Jan 11 11:00 AM ET; approval gate applies",
                  ["cognizant.deadline", "user.rule.approval"],
                  tokens_in=ctx["tokens_sent"]))
print("EXPLAIN", a.explain("schedule cognizant")["reason"])
print("METRICS", a.metrics())
