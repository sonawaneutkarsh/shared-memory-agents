"""Cortex Memory <-> Meko: governance layer over the real Meko backend.

Local SharedMemory stays the policy engine (trust tiers, contested
quarantine, private visibility, token-budgeted search). When
MEKO_API_KEY is set, every accepted write/search is ALSO executed on
Meko Cloud via meko_client.MekoClient, covering all context types
ContextCon judging names (30% "Use of Meko"): conversations, memory,
learning (memory_promote of critic-verified facts into shared
knowledge), knowledge base, artifacts, decision tracing
(conversation_add_message reasoning/plan + track_token_usage).

Tool names/inputs per docs.mekodata.ai/reference/mcp-server/
(checked Dec 24, 2026). Without a key: local only, and status()
says so plainly. Nothing here creates accounts or datapacks silently;
datapack_create is an explicit call.
"""
from __future__ import annotations

import base64
import hashlib
import json

from meko_client import MekoClient
from shared_memory import SharedMemory

# Memories are bucketed by exact agent_id in Meko; a shared team id
# lets cortex search surface worker/critic writes. Author stays in
# metadata/text for provenance.
TEAM_AGENT_ID = "supervisor-team"


class MekoAdapter:
    def __init__(self, local: SharedMemory | None = None,
                 client: MekoClient | None = None):
        self.local = local or SharedMemory("supervisor-team")
        self.client = client or MekoClient()
        self.live = self.client.configured
        self._conversation_id = None

    def status(self):
        return {"backend": "meko-cloud" if self.live else "local-only",
                "endpoint": self.client.url,
                "datapack_id": self.client.datapack_id or None,
                "note": ("live: writes/searches hit Meko MCP" if self.live
                         else "MEKO_API_KEY unset; local store only, "
                              "NOT a valid ContextCon submission state")}

    # ---- datapack (explicit, approval-gated upstream) --------------
    def ensure_datapack(self, name="supervisor-team"):
        """Find by exact name, else create. Call only with approval."""
        self.ensure_conversation()  # search requires conversation_id
        found = self.client.call_tool(
            "datapack_search", {"name": name, "limit": 5})
        packs = found.get("datapacks", []) if isinstance(found, dict) \
            else []
        if packs:
            self.client.datapack_id = (packs[0].get("id")
                                       or packs[0].get("datapack_id", ""))
            return {"datapack_id": self.client.datapack_id,
                    "created": False}
        made = self.client.call_tool("datapack_create", {"name": name})
        self.client.datapack_id = (made.get("id")
                                   or made.get("datapack_id", ""))
        return {"datapack_id": self.client.datapack_id, "created": True}

    def ensure_conversation(self):
        """Start (once) before any write/search: live tool schemas
        require conversation_id, injected by the client afterwards."""
        if self.live and not self._conversation_id:
            self.conversation_start()
        return self._conversation_id

    # ---- memory ------------------------------------------------------
    def memory_add(self, *, key, value, author, role, source="",
                   confidence=0.8, visibility="shared", verified=False):
        """Governance first: only accepted facts reach Meko. Contested /
        rejected facts stay local-quarantined (that is the point)."""
        verdict = self.local.memory_add(
            key=key, value=value, author=author, role=role, source=source,
            confidence=confidence, visibility=visibility,
            verified=verified)
        verdict["meko"] = None
        if not self.live or verdict["result"] not in (
                "stored", "superseded"):
            return verdict
        self.ensure_conversation()
        text = (f"[{key}] {value} (author={author}, role={role}, "
                f"source={source or 'unsourced'}, "
                f"confidence={confidence}, verified={verified}, "
                f"visibility={visibility}, version={verdict['version']})")
        stored = self.client.call_tool("memory_add", {
            "text": text, "agent_id": TEAM_AGENT_ID,
            # Live schema: metadata is a JSON string, not an object.
            "metadata": json.dumps(
                {"key": key, "author": author, "role": role,
                 "source": source, "confidence": confidence,
                 "verified": verified, "visibility": visibility})})
        verdict["meko"] = stored
        # Learning layer: critic/human-verified shared facts get promoted
        # into datapack shared knowledge. One-way in Meko, so gate hard.
        mem_id = None
        if isinstance(stored, dict):
            mem_id = stored.get("id") or stored.get("memory_id")
            if not mem_id and stored.get("results"):
                mem_id = stored["results"][0].get("id")
        if verified and visibility == "shared" and mem_id:
            verdict["meko_promoted"] = self.client.call_tool(
                "memory_promote",
                {"memory_ids": [mem_id], "agent_id": TEAM_AGENT_ID})
        return verdict

    def context_search(self, query, *, token_budget=400,
                       requester_role="worker", agent_id=TEAM_AGENT_ID):
        local = self.local.context_search(
            query, token_budget=token_budget,
            requester_role=requester_role)
        if not self.live:
            local["meko"] = None
            return local
        self.ensure_conversation()
        local["meko"] = self.client.call_tool("context_search", {
            "query": query, "agent_id": agent_id, "limit": 10})
        return local

    # ---- conversations + decision traces -----------------------------
    def conversation_start(self, agent_id=TEAM_AGENT_ID,
                           session_id="supervisor-team-demo",
                           title="Supervisor team session"):
        if not self.live:
            return {"meko": None}
        made = self.client.call_tool("conversation_create", {
            "agent_id": agent_id, "session_id": session_id,
            "title": title})
        self._conversation_id = (made.get("id")
                                 or made.get("conversation_id")
                                 or (made.get("conversation") or {}).get("id"))
        self.client.conversation_id = self._conversation_id
        return made

    def trace_add(self, agent, action, reason, facts_used, tokens_in=0):
        local = self.local.trace_add(agent, action, reason, facts_used,
                                     tokens_in)
        if not self.live:
            return {**local, "meko": None}
        self.ensure_conversation()
        turn = self.client.call_tool("conversation_add_message", {
            "conversation_id": self._conversation_id,
            "input": f"Decision needed: {action}",
            "output": action, "agent_id": TEAM_AGENT_ID,
            "reasoning": reason,
            "plan": [f"used fact: {k}" for k in facts_used],
            "metadata": json.dumps(
                {"facts_used": facts_used, "author": agent})})
        usage = None
        if tokens_in:
            usage = self.client.call_tool("track_token_usage", {
                "conversation_id": self._conversation_id,
                "name": action[:80], "input_tokens": tokens_in,
                "total_tokens": tokens_in})
        return {**local, "meko": turn, "meko_usage": usage}

    def explain(self, action_substring):
        return self.local.explain(action_substring)

    # ---- knowledge base + artifacts ----------------------------------
    def knowledge_upload(self, filename, content: bytes):
        """Presigned-URL flow: request URL, POST exact bytes (<=5MB free)."""
        if not self.live:
            return {"meko": None, "note": "local only"}
        self.ensure_conversation()
        req = self.client.call_tool("knowledgebase_upload_document", {
            "agent_id": TEAM_AGENT_ID,
            "filename": filename, "size": len(content),
            "content_hash": hashlib.sha256(content).hexdigest(),
            "content_head_base64": base64.b64encode(
                content[:3072]).decode()})
        if req.get("already_uploaded"):
            return req
        url = req.get("upload_url") or req.get("url")
        if not url:
            return {"meko": req, "note": "no upload_url in response; "
                                         "inspect before retrying"}
        # Server instructions: POST the bytes to the presigned URL.
        # requests, not urllib: urllib timed out on this host live.
        import requests
        # Presigned S3 POST: form fields + file part, not raw bytes.
        resp = requests.post(
            url, data=req.get("fields") or {},
            files={"file": (filename, content)}, timeout=20)
        # Never surface presigned fields/signature in logs or demos.
        return {"datapack_id": req.get("datapack_id"),
                "key": req.get("key"),
                "already_uploaded": req.get("already_uploaded"),
                "upload_status": resp.status_code}

    def artifact_put(self, name, content, author):
        local = self.local.artifact_put(name, content, author)
        if not self.live:
            return {**local, "meko": None}
        raw = content.encode() if isinstance(content, str) else content
        self.ensure_conversation()
        stored = self.client.call_tool("artifact_put", {
            "filename": name,
            "content_base64": base64.b64encode(raw).decode(),
            "content_type": "text/markdown", "agent_id": TEAM_AGENT_ID})
        return {**local, "meko": stored}

    def dump(self):
        return self.local.dump()

    def metrics(self):
        facts = self.local.facts
        return {"active": sum(f.status == "active" for f in facts),
                "superseded": sum(f.status == "superseded" for f in facts),
                "contested": sum(f.status == "contested" for f in facts),
                "traces": len(self.local.traces),
                "backend": self.status()["backend"]}
