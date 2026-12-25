# Meko integration — researched Dec 24, 2026, code ready, key pending

## Official requirements (verified)
- ContextCon (HackerEarth/Yugabyte): every project MUST use Meko as
  context layer; any model/MCP client. Deadline Jan 17, 2027
  11:59 PM PT. Judging: Use of Meko 30% (conversations, memory,
  learning, knowledge, artifacts, decision tracing; Postgres in
  context; sharing between agents), Impact 25, Technical 20,
  Innovation 15, Presentation 10. Submit: demo video <5 min, public
  GitHub repo w/ setup, optional docs/metrics. Solo OK, 18+, worldwide,
  free. Registration needs name/email/company/LinkedIn/GitHub.
  Source: https://www.hackerearth.com/lp/challenges/contextcon
- Meko MCP: endpoint `https://mcp.mekodata.ai/mcp`, API key from
  Settings > API Keys (shown once, `mko_tkn_…`, max 10 active, 1-yr
  expiry). Auth `Authorization: Bearer <key>` AND a User-Agent header
  (WAF rejects missing either). OAuth exists but CLI/localhost
  callback is rejected — use API key for scripts.
  Sources: https://docs.mekodata.ai/reference/mcp-server/ ,
  https://docs.mekodata.ai/integrations/
- Free tier (one-time, never resets): 1,000 conversation turns,
  10,000 memory adds, 1,000 memory searches, 1,000 KB searches,
  1,000 context searches, 2,000 searchable turns. Demo uses <20 of
  each. KB file cap 5 MB free; artifact cap 5 MB, soft-expire 30 days
  after last access on free.
- No `scope` argument on tool calls (retired v2.1.0). memory_add has
  NO duplicate check — governance layer must dedupe (ours does).
  memory_promote is one-way (private -> shared knowledge) and
  owner/maintainer only — ours gates it to verified+shared only.
  knowledgebase_upload_document is presigned-URL: declare filename/
  size/SHA-256/first-3072-bytes-base64, then PUT exact bytes <5 min.

## What is built (this folder)
- `meko_client.py` — real streamable-HTTP MCP JSON-RPC client,
  env-key only (`MEKO_API_KEY`, opt `MEKO_DATAPACK_ID`,
  `MEKO_MCP_URL`), initialize handshake, session-id echo, JSON+SSE
  parsing, injectable transport.
- `meko_adapter.py` — governance-first adapter: local trust-tier /
  contested-quarantine policy decides what may reach Meko; accepted
  writes execute on Meko across ALL judged context types:
  memory_add, memory_promote (learning), context_search,
  conversation_create/add_message (reasoning+plan = decision trace),
  track_token_usage, knowledgebase_upload_document (presigned PUT),
  artifact_put, datapack_search/create (explicit only).
- `demo_meko.py` — same script local (labelled NOT submittable) and
  live. `tests/` — 11 tests pass (5 governance + 6 Meko client/
  adapter with fake transport; no network, no key).

## Go-live sequence (once Utkarsh approves accounts)
1. Register HackerEarth ContextCon (his details) + Meko Cloud free
   signup. ~15 human min, or agent with his approval per gate.
2. Create API key Settings > API Keys; store via secure entry,
   export as MEKO_API_KEY in run env only. Never commit.
3. `python3 demo_meko.py` — auto-finds/creates datapack
   "supervisor-team", runs full flow live. Verify in Meko portal:
   conversation, memories, promoted knowledge, artifact.
4. Screenshot portal for submission docs; record <5 min demo
   (DEMO-SCRIPT.md); make repo public; submit before Jan 17.
   Kill criterion stands: Meko not live by Jan 14 -> drop.

## Honest gaps until live run
- Exact response field names (id vs memory_id etc.) handled
  defensively but unverified against live server.
- Postgres-in-context judging sub-point: datapack is Meko/Yugabyte
  backed by construction; show portal datapack view in demo, do not
  claim direct SQL use (not in MCP surface).
- Token metric in demo is local slice accounting; live context_search
  buckets shown alongside, not conflated.

## Live verified Dec 24, 2026 (evening ET)
Registered ContextCon (HackerEarth, Google tekcrec), Meko Cloud free
workspace, API key `contextcon` created. `demo_meko.py` live run PASS
exit 0: datapack `supervisor-team` found/created, 49 tools, conversation,
memory_add stored, critic supersede + memory_promote inserted, contested
fact quarantined locally (never sent), KB presigned S3 POST 204, artifact
stored, context_search returned the verified deadline from Meko memory,
decision trace accepted, token usage recorded.
Live-schema facts learned: `conversation_id` required on memory/promote/
search/artifact/KB (datapack_search too, despite schema), `metadata` is a
JSON string, memories bucket by exact `agent_id` (shared `supervisor-team`,
author in metadata), KB upload is presigned multipart POST with form
fields. Transport: `requests` streaming (urllib returns empty/truncated
chunked SSE through this proxy; `Connection: close` makes it worse).
Retries only for idempotent initialize/tools-list, never tools/call.
