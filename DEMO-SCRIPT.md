# ContextCon demo script (<5 min, target 4:15) — Utkarsh records

0:00-0:30 Problem. "I run a supervisor team of agents: a cortex,
workers, an independent critic. They kept re-learning the same facts,
and one worker's wrong deadline nearly shipped. Shared memory
without governance is a rumor mill. Cortex Memory fixes that, on
Meko." Show architecture line: governance layer -> Meko datapack.

0:30-1:30 Wrong fact, corrected. Run demo_meko.py live (key in env).
Worker stores Cognizant deadline 11:59 PM unsourced. Critic verifies
at source, stores 11:00 AM verified. Point at superseded verdict +
Meko portal: memory present, promoted to shared knowledge.
"Verified beats confident. Provenance on every fact."

1:30-2:15 Conflict quarantine. Two workers disagree EUR vs USD
11,000. Contested, original kept, challenger parked, and crucially
NOT written to Meko as fact. "Last-write-wins is how shared memory
poisons a team. Ours quarantines and asks for adjudication."

2:15-3:15 Fresh agent, no re-research. context_search slice:
tokens sent vs in-scope, omissions named, Meko buckets
(memory/knowledge/conversation) on screen. Knowledge doc +
artifact already in datapack from same run.

3:15-4:00 Audit. Decision trace: why submit Jan 7-8, facts used,
token usage tracked. explain() answers in one call. Portal tour:
conversation, memories, knowledge, artifact — all five context
types, one datapack, three agent roles.

4:00-4:15 Close. "One memory, every agent, governed. Built with AI
agents under my direction; I approved the design and can defend it.
Repo and setup in the submission."

Recording notes: terminal + portal side by side, zoom font, no API
key visible (env set before recording), rehearse once (~30 min total
human time incl. upload).
