"""Demo: cortex + worker + critic share one memory; nobody re-learns,
a wrong fact gets corrected by the critic, a tie gets quarantined,
and context_search sends a slice instead of stuffing everything."""
from shared_memory import SharedMemory

m = SharedMemory("supervisor-team")

# Worker researches a competition and writes what it found (one error).
print(m.memory_add(key="sentry.deadline", value="Dec 27 2026 11:59 PM PST",
                   author="worker-1", role="worker",
                   source="https://dev.to/challenges/sentry-2026-12-02",
                   confidence=0.95))
print(m.memory_add(key="cognizant.deadline", value="Jan 11 2027 11:59 PM ET",
                   author="worker-1", role="worker", source="",
                   confidence=0.7))  # WRONG time, unsourced
print(m.memory_add(key="user.rule.approval",
                   value="never post/submit/send without user approval",
                   author="cortex", role="cortex", source="APPROVAL-GATE.md",
                   confidence=1.0))
print(m.memory_add(key="user.private.note", value="main-account session: never",
                   author="cortex", role="cortex", confidence=1.0,
                   visibility="private"))

# Critic checks at source and corrects the worker. Verified beats confident.
print(m.memory_add(key="cognizant.deadline", value="Jan 11 2027 11:00 AM ET",
                   author="critic-gemini", role="critic",
                   source="https://cognizant-agenticweb.devpost.com/rules",
                   confidence=0.9, verified=True))

# Two workers disagree at equal tier -> quarantined, not overwritten.
m.memory_add(key="hevy.prize", value="EUR 11,000", author="worker-1",
             role="worker", source="https://www.hevyapp.com/labs/rules/",
             confidence=0.9)
print(m.memory_add(key="hevy.prize", value="USD 11,000", author="worker-2",
                   role="worker", source="", confidence=0.85))

# A fresh worker (never saw the research) asks instead of re-researching.
ctx = m.context_search("cognizant deadline approval rule", token_budget=120)
print("\ncontext_search ->", ctx)

# Cortex acts, trace records why; anyone can audit in one call.
m.trace_add("cortex", "schedule cognizant submit Jan 7-8",
            "deadline Jan 11 11:00 AM ET, submit 3 days early; approval gate applies",
            ["cognizant.deadline", "user.rule.approval"],
            tokens_in=ctx["tokens_sent"])
print("\nexplain ->", m.explain("schedule cognizant")["reason"])

# Private fact is invisible to workers, visible to cortex.
print("\nworker sees private:", m.get("user.private.note", "worker"))
print("cortex sees private:", m.get("user.private.note", "cortex").value)
print("\nactive facts:", sum(1 for f in m.facts if f.status == "active"),
      "| superseded:", sum(1 for f in m.facts if f.status == "superseded"),
      "| contested:", sum(1 for f in m.facts if f.status == "contested"))
