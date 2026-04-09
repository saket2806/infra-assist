"""
foundry_client.py
Thin wrapper around the azure-ai-projects SDK for talking to a
Foundry Agent that has a vector-index RAG tool attached.
"""

import logging
from typing import Optional

from azure.ai.projects import AIProjectClient
from azure.ai.agents.models import MessageRole
from azure.identity import DefaultAzureCredential

from .constants import (
    FOUNDRY_ENDPOINT,
    FOUNDRY_AGENT_ID,
    MAX_COMPLETION_TOKENS,
    AZURE_TENANT_ID,
)

logger = logging.getLogger(__name__)


def _build_client() -> AIProjectClient:
    """Create an authenticated AIProjectClient using DefaultAzureCredential.

    DefaultAzureCredential tries (in order):
      1. Environment variables (AZURE_CLIENT_ID / SECRET / TENANT)
      2. Workload identity (AKS)
      3. VS Code credential
      4. Azure CLI  ← most convenient during local dev (`az login`)

    VisualStudioCodeCredential is excluded because it reads the VS Code
    signed-in account (which may be a different tenant) and does not
    reliably honour the tenant_id override.

    SharedTokenCacheCredential is excluded to avoid stale cached tokens
    from other signed-in accounts.

    With these excluded, the chain falls through to AzureCliCredential,
    which uses the account from `az login` (correct tenant in local dev).
    """
    credential = DefaultAzureCredential(
        exclude_visual_studio_code_credential=True,
        exclude_shared_token_cache_credential=True,
    )
    return AIProjectClient(
        endpoint=FOUNDRY_ENDPOINT,
        credential=credential,
    )


class FoundryAgentClient:
    """
    Handles all interaction with the Foundry agent.

    Two modes of use
    ─────────────────
    • Stateless  – call `ask()` with no thread_id.  A fresh thread is
                   created each call; ideal for one-shot questions.
    • Stateful   – pass a thread_id returned by a previous `ask()` call
                   to continue the same conversation (multi-turn).
    """

    def __init__(self) -> None:
        self._client: Optional[AIProjectClient] = None

    @property
    def client(self) -> AIProjectClient:
        if self._client is None:
            self._client = _build_client()
        return self._client

    # ── Public API ────────────────────────────────────────────────

    def ask(
        self,
        question: str,
        thread_id: Optional[str] = None,
        additional_instructions: Optional[str] = None,
    ) -> dict:
        """
        Send `question` to the Foundry agent and return its reply.

        Returns
        -------
        {
          "answer":    str,           # agent's text response
          "thread_id": str,           # reuse for follow-up questions
          "citations": list[str],     # file/doc names cited (if any)
          "run_id":    str,
          "status":    str,           # "completed" | "failed" | ...
        }
        """
        agents = self.client.agents

        # ── 1. Ensure we have a thread ────────────────────────────
        if thread_id is None:
            thread = agents.threads.create()
            thread_id = thread.id
            logger.debug("Created new thread: %s", thread_id)
        else:
            logger.debug("Reusing thread: %s", thread_id)

        # ── 2. Add the user message ───────────────────────────────
        agents.messages.create(
            thread_id=thread_id,
            role=MessageRole.USER,
            content=question,
        )

        # ── 3. Run the agent (blocks until done / timeout) ────────
        run_kwargs: dict = dict(
            thread_id=thread_id,
            agent_id=FOUNDRY_AGENT_ID,
        )
        if additional_instructions:
            run_kwargs["additional_instructions"] = additional_instructions
        if MAX_COMPLETION_TOKENS > 0:
            run_kwargs["max_completion_tokens"] = MAX_COMPLETION_TOKENS

        run = agents.runs.create_and_process(
            **run_kwargs,
        )

        logger.debug("Run %s finished with status: %s", run.id, run.status)

        # ── 4. Handle failures ────────────────────────────────────
        if run.status != "completed":
            error_detail = getattr(run, "last_error", None)
            return {
                "answer":    f"Agent run did not complete. Status: {run.status}. "
                             f"Detail: {error_detail}",
                "thread_id": thread_id,
                "citations": [],
                "run_id":    run.id,
                "status":    run.status,
            }

        # ── 5. Collect the assistant messages ─────────────────────
        messages = agents.messages.list(thread_id=thread_id, run_id=run.id)

        answer_parts: list[str] = []
        citations:    list[str] = []

        for msg in messages:
            if msg.role != MessageRole.AGENT:
                continue
            for block in msg.content:
                # Text block
                if hasattr(block, "text"):
                    answer_parts.append(block.text.value)
                    # Extract inline file citations (annotations)
                    for ann in getattr(block.text, "annotations", []):
                        source = getattr(ann, "file_citation", None) or \
                                 getattr(ann, "file_path", None)
                        if source:
                            fname = getattr(source, "file_id", str(source))
                            if fname not in citations:
                                citations.append(fname)

        answer = "\n\n".join(answer_parts).strip() or "(no text response)"

        return {
            "answer":    answer,
            "thread_id": thread_id,
            "citations": citations,
            "run_id":    run.id,
            "status":    run.status,
        }


# Module-level singleton – avoids rebuilding the client on every call
_agent_client: Optional[FoundryAgentClient] = None


def get_agent_client() -> FoundryAgentClient:
    global _agent_client  # pylint: disable=global-statement
    if _agent_client is None:
        _agent_client = FoundryAgentClient()
    return _agent_client
