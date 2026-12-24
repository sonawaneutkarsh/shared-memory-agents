# Cortex Memory — ContextCon spike (local, not entered)

Theme 01 *One Memory, Every Coding Agent* + Theme 07 auditability.
A supervisor team (cortex / workers / independent critic) shares one
structured memory instead of re-learning and silently overwriting.

- `shared_memory.py` — datapack store: provenance on every fact,
  trust-tier conflict resolution (critic-verified beats worker;
  equal-tier conflicts quarantined as contested), private/shared
  visibility, relevance-scored `context_search` under a token budget
  with omissions reported, decision traces with `explain()`.
- `demo.py` — worker writes a wrong deadline, critic corrects it at
  source, two workers disagree and get quarantined, a fresh agent
  queries instead of re-researching. Run: `python3 demo.py`
- `meko_adapter.py` — seam to Meko MCP (`https://mcp.mekodata.ai/mcp`).
  **Not live**: no account/key. ContextCon requires Meko as context
  layer (30% of judging), so integration is mandatory before submit.
- `tests/` — `python3 tests/test_shared_memory.py` (5 tests, stdlib only)

Status Dec 23 2026: spike only. Nothing registered/submitted/posted.
AI assistance disclosure: built by AI agents under human direction;
human approves idea, accounts, repo publication, and final submission.
