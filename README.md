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
- `meko_client.py` — real Meko Cloud MCP client (streamable HTTP
  JSON-RPC, env key only). `meko_adapter.py` — governance-first
  adapter executing on Meko across all judged context types when
  `MEKO_API_KEY` is set; local-only and labelled as such without.
- `demo_meko.py` — one script, local or live. `DEMO-SCRIPT.md`,
  `MEKO-INTEGRATION.md` — research, go-live sequence, honest gaps.
- `tests/` — 11 tests, stdlib only, fake Meko transport.

Status Dec 24 2026: integration code ready + tested; NOT live
(no account/key yet — approval gate). Kill: Meko not live by
Jan 14, 2027 -> drop. Nothing registered/submitted/posted.
AI assistance disclosure: built by AI agents under human direction;
human approves idea, accounts, repo publication, and final submission.
