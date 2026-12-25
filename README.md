# Cortex Memory — ContextCon

Theme 01 *One Memory, Every Coding Agent* + Theme 07 auditability.
A supervisor team (cortex / workers / independent critic) shares one
structured memory instead of re-learning and silently overwriting.
Shared memory without governance is a rumor mill; Cortex Memory puts
a governance layer in front of [Meko](https://mekodata.ai) so only
facts that pass policy reach the shared datapack.

## How it works

- `shared_memory.py` — datapack store: provenance on every fact,
  trust-tier conflict resolution (critic-verified beats worker;
  equal-tier conflicts quarantined as contested), private/shared
  visibility, relevance-scored `context_search` under a token budget
  with omissions reported, decision traces with `explain()`.
- `meko_client.py` — real Meko Cloud MCP client (streamable HTTP
  JSON-RPC, API key from environment only, endpoint host allowlist,
  secret redaction, retries only for idempotent calls — never for
  `tools/call`, because `memory_add` has no dedupe).
- `meko_adapter.py` — governance-first adapter: local policy decides
  what may reach Meko. Private facts never sync to the cloud,
  contested facts are quarantined locally, promotion to shared
  knowledge is restricted to authorized roles (critic/human), and
  cloud search results are filtered against local quarantine and
  visibility before any agent sees them. Accepted writes execute on
  Meko across memory, promoted knowledge, conversation, knowledge
  base, artifacts, and decision traces.
- `demo.py` — local governance demo: a worker writes a wrong
  deadline, the critic corrects it at source, two workers disagree
  and get quarantined, a fresh agent queries instead of
  re-researching.
- `demo_meko.py` — the same flow against live Meko Cloud when
  `MEKO_API_KEY` is set; local-only and labelled as such without.

## Setup

```bash
pip install -r requirements.txt
python3 demo.py            # local governance demo, no key needed
python3 demo_meko.py       # local mode, labelled NOT submittable
MEKO_API_KEY=<your key> python3 demo_meko.py   # live Meko run
```

Get a Meko API key from Meko Cloud Settings > API Keys. The key is
read from the environment only and is never committed.

## Live verification (Dec 24, 2026)

Registered for ContextCon; Meko Cloud free workspace created.
`demo_meko.py` live run passed end to end: datapack
`supervisor-team`, 49 MCP tools, conversation created, memory stored,
critic supersede + `memory_promote` inserted, contested fact
quarantined locally and never sent, knowledge-base upload (presigned
POST, HTTP 204), artifact stored, Meko `context_search` returned the
verified deadline, decision trace accepted, token usage recorded.

## Metrics

- Context slice from the local demo run: 26 of 31 in-scope tokens
  sent to a fresh agent (16.1% reduction), with omissions named
  instead of silently dropped.
- Live demo uses under 20 calls of each Meko free-tier quota.
- 22 tests pass (17 Meko client/adapter + 5 shared-memory
  governance), fake transport, no network or key required:

```bash
python3 tests/test_meko.py
python3 tests/test_shared_memory.py
```

## Docs

- `MEKO-INTEGRATION.md` — Meko research, live-schema facts, honest gaps.
- `DEMO-SCRIPT.md` — demo video script.
- `SUBMISSION.md` — submission outline and judging map.

## AI disclosure

Built with AI coding agents under my direction. I approved the idea,
the accounts, this repo's publication, and the submission, and I
recorded the demo narration in my own voice.
