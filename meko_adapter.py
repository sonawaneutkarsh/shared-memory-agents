"""Adapter seam: local SharedMemory <-> Meko MCP (cloud.mekodata.ai).

NOT wired to a live account. ContextCon requires Meko as the context
layer (30% of judging), so before submission this adapter must be the
real backend. Integration steps (need Utkarsh's approval + accounts):
  1. He registers on HackerEarth + signs up free at cloud.mekodata.ai
     (no credit card on free tier; 1,000 context searches, 10,000
     memory adds, 1,000 conversation turns lifetime).
  2. He creates a datapack "supervisor-team" and an API key
     (Settings > API Keys, shown once) and stores it via secure entry.
  3. Set MEKO_API_KEY + MEKO_DATAPACK_ID; this adapter then speaks MCP
     JSON-RPC to https://mcp.mekodata.ai/mcp with
     Authorization: Bearer <key> and a User-Agent header (both required).
Tool mapping (docs.mekodata.ai/reference/mcp-server/):
  memory_add -> memory_add | context_search -> context_search
  conversation_add -> conversation_add_message
  artifact_put -> artifact_* | trace_add -> decision trace via
  conversation_add_message reasoning/plan fields (verify exact tool
  name in docs at integration time).
Until then every method delegates to the local store and says so.
"""
import os
from shared_memory import SharedMemory


class MekoAdapter:
    def __init__(self, local: SharedMemory):
        self.local = local
        self.live = bool(os.environ.get("MEKO_API_KEY")
                         and os.environ.get("MEKO_DATAPACK_ID"))
        self.endpoint = "https://mcp.mekodata.ai/mcp"

    def status(self):
        return {"backend": "meko-cloud" if self.live else "local-mock",
                "endpoint": self.endpoint,
                "note": "live" if self.live else
                        "no key/datapack configured; local store only"}
