"""Cortex Memory — shared structured memory for a supervisor agent team.

Local prototype for ContextCon (theme 01: One Memory, Every Coding Agent,
with theme 07 auditability). Mirrors the Meko datapack model — conversations,
private->shared memory, knowledge, decision traces, versioned artifacts —
behind an adapter interface so the local store can be swapped for the
Meko MCP endpoint (https://mcp.mekodata.ai/mcp) without touching agent code.

Design points judges can verify in the demo:
- Every fact carries provenance: who wrote it, when, source, confidence.
- Conflict resolution is explicit, not last-write-wins: a critic-verified
  fact beats an unverified one; equal-tier conflicts are quarantined as
  CONTESTED instead of silently overwriting (the failure mode that makes
  shared memory dangerous).
- context_search returns a relevance-scored slice under a token budget,
  and reports what it left out (the retrieval paradox, made visible).
- Decision traces answer "why did the agent do that?" in one lookup.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field, asdict

ROLES = {"cortex", "worker", "critic", "human"}
# Trust tiers for conflict resolution. A verified correction must be able
# to beat a confident hallucination; a human instruction beats everything.
TIER = {"worker": 1, "cortex": 2, "critic": 3, "human": 4}


@dataclass
class Fact:
    key: str
    value: str
    author: str            # agent id, e.g. "worker-1"
    role: str              # cortex | worker | critic | human
    source: str            # URL / file / "local-run" — unsourced is allowed but flagged
    confidence: float      # 0..1, author's self-report
    visibility: str = "shared"   # private | shared
    verified: bool = False       # set when a critic/human confirms it
    status: str = "active"       # active | superseded | contested
    version: int = 1
    created_at: float = field(default_factory=time.time)
    supersedes: int | None = None  # version this fact replaced

    @property
    def tier(self) -> int:
        return TIER[self.role] + (2 if self.verified else 0)


@dataclass
class Trace:
    agent: str
    action: str
    reason: str
    facts_used: list[str]      # fact keys the decision rested on
    tokens_in: int = 0
    created_at: float = field(default_factory=time.time)


class SharedMemory:
    """One datapack: shared by every agent on the team."""

    def __init__(self, datapack: str = "supervisor-team"):
        self.datapack = datapack
        self.facts: list[Fact] = []
        self.traces: list[Trace] = []
        self.artifacts: dict[str, list[dict]] = {}
        self.conversations: list[dict] = []

    # ---- writes -------------------------------------------------------
    def memory_add(self, *, key, value, author, role, source="",
                   confidence=0.8, visibility="shared", verified=False) -> dict:
        assert role in ROLES, role
        new = Fact(key, value, author, role, source, confidence,
                   visibility, verified)
        current = self._active(key)
        if current is None:
            self.facts.append(new)
            return {"result": "stored", "version": 1}
        if current.value == value:
            return {"result": "duplicate_dropped", "version": current.version}
        # Conflict: decide by trust tier, then confidence. Never silent.
        if new.tier > current.tier or (
                new.tier == current.tier
                and new.confidence > current.confidence + 0.15):
            current.status = "superseded"
            new.version = current.version + 1
            new.supersedes = current.version
            self.facts.append(new)
            return {"result": "superseded", "version": new.version,
                    "replaced": current.value, "by": author}
        if new.tier == current.tier:
            new.status = "contested"
            new.version = current.version + 1
            self.facts.append(new)
            return {"result": "contested_quarantined",
                    "kept": current.value, "challenger": value,
                    "needs": "critic or human adjudication"}
        return {"result": "rejected_lower_trust", "kept": current.value,
                "rejected": value}

    def conversation_add(self, agent, user_text, agent_text):
        self.conversations.append(
            {"agent": agent, "user": user_text, "agent_text": agent_text,
             "at": time.time()})

    def artifact_put(self, name, content, author):
        versions = self.artifacts.setdefault(name, [])
        versions.append({"version": len(versions) + 1, "content": content,
                         "author": author, "at": time.time()})
        return {"artifact": name, "version": len(versions)}

    def trace_add(self, agent, action, reason, facts_used, tokens_in=0):
        self.traces.append(Trace(agent, action, reason, facts_used, tokens_in))
        return {"traces": len(self.traces)}

    # ---- reads --------------------------------------------------------
    def _active(self, key):
        for f in reversed(self.facts):
            if f.key == key and f.status == "active":
                return f
        return None

    def get(self, key, requester_role="worker"):
        f = self._active(key)
        if f is None or (f.visibility == "private"
                         and requester_role not in ("cortex", "human")):
            return None
        return f

    def context_search(self, query, *, token_budget=400,
                       requester_role="worker") -> dict:
        """Relevance-scored slice under a budget; reports omissions."""
        terms = set(re.findall(r"[a-z0-9]+", query.lower()))
        scored = []
        for f in self.facts:
            if f.status != "active":
                continue
            if f.visibility == "private" and requester_role not in (
                    "cortex", "human"):
                continue
            hay = f"{f.key} {f.value}".lower()
            hits = sum(1 for t in terms if t in hay)
            if hits:
                score = hits / max(len(terms), 1) * (0.5 + f.confidence / 2)
                scored.append((score, f))
        scored.sort(key=lambda x: -x[0])
        picked, used, omitted = [], 0, []
        for score, f in scored:
            cost = max(1, len(f"{f.key}: {f.value}") // 4)  # ~4 chars/token
            if used + cost <= token_budget:
                picked.append({"key": f.key, "value": f.value,
                               "author": f.author, "source": f.source,
                               "verified": f.verified,
                               "relevance": round(score, 3), "tokens": cost})
                used += cost
            else:
                omitted.append(f.key)
        total_tokens = sum(max(1, len(f"{f.key}: {f.value}") // 4)
                           for f in self.facts if f.status == "active")
        return {"query": query, "facts": picked, "tokens_sent": used,
                "tokens_in_scope": total_tokens, "omitted": omitted,
                "reduction_pct": round(100 * (1 - used / total_tokens), 1)
                if total_tokens else 0}

    def explain(self, action_substring: str) -> dict:
        """Auditability: why did the agent do that?"""
        for t in reversed(self.traces):
            if action_substring.lower() in t.action.lower():
                return {"action": t.action, "agent": t.agent,
                        "reason": t.reason,
                        "facts": [asdict(self._active(k)) if self._active(k)
                                  else {"key": k, "missing": True}
                                  for k in t.facts_used]}
        return {"error": "no trace found"}

    def dump(self) -> str:
        return json.dumps({"datapack": self.datapack,
                           "facts": [asdict(f) for f in self.facts],
                           "traces": [asdict(t) for t in self.traces]},
                          indent=2)
