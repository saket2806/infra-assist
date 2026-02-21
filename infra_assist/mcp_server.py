"""
mcp_server.py
Infra-Assist MCP Server – exposes Azure AI Foundry agent as MCP tools.

Scope
─────
These tools ONLY assist with questions grounded in the indexed infrastructure
repository (AI Search index: my-index-bicepandhelm), which contains:
  • Azure Bicep templates (.bicep)
  • ARM (Azure Resource Manager) JSON templates
  • Helm charts and Helm values files
  • Parameter files and variable definitions
  • README and Markdown documentation

The agent answers ONLY from indexed repository content.
It does NOT generate code from general knowledge or the web.

Tools
─────
• ask_infra_agent          – one-shot question (stateless)
• ask_infra_agent_threaded – multi-turn conversation (stateful)
"""

import json
import logging
import os
import sys

os.environ["FASTMCP_QUIET"] = "1"
os.environ["FASTMCP_NO_BANNER"] = "1"
os.environ["FASTMCP_HIDE_BANNER"] = "1"
os.environ["NO_COLOR"] = "1"

from fastmcp import FastMCP  # pylint: disable=wrong-import-position

from .constants import SERVER_NAME, validate_config
from .foundry_client import get_agent_client

logging.basicConfig(
    level=logging.WARNING,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    stream=sys.stderr,
)
logger = logging.getLogger(__name__)

mcp = FastMCP(name=SERVER_NAME)

# ── Infrastructure run hint ───────────────────────────────────────────────────
# ROOT CAUSE FIX: The Foundry agent already has comprehensive system instructions
# enforcing RAG-only answers from AI Search index (my-index-bicepandhelm).
# Sending a conflicting additional_instructions (e.g. "generate code if not found")
# causes the agent to timeout (incomplete) or ignore the RAG index entirely.
#
# This hint is intentionally MINIMAL and COMPLEMENTARY — it only reinforces
# output formatting without contradicting the agent's core behaviour.

_INFRA_RUN_HINT = (
    "Format your response with clear section headers, bullet points, and proper "
    "code blocks (specify language: bicep, json, or yaml). "
    "Cite the exact source file name from the index for every code snippet. "
    "Do not generate or infer content that is not present in the indexed repository."
)

# ── Topic guard ────────────────────────────────────────────────────────────────
# Lightweight keyword check; rejects obviously off-topic questions before
# spending a Foundry run on them.
# Keywords are aligned with the actual content of the indexed repository
# (my-index-bicepandhelm): Bicep, ARM, Helm, values, parameters, README, services.

_INFRA_KEYWORDS = {
    # IaC formats
    "bicep", "arm template", "arm json", ".bicep", "azuredeploy",
    # Helm
    "helm", "chart", "helm chart", "values", "values.yaml", "helmfile",
    "helm release", "helm values", "helm deploy", "helm config",
    # Repository content types
    "template", "template file", "parameter file", "parameter",
    "module", "variable", "output", "readme", "markdown",
    # Azure services
    "aks", "kubernetes", "k8s", "keyvault", "key vault", "storage account",
    "app service", "function app", "container app", "container registry",
    "acr", "virtual network", "vnet", "subnet", "nsg", "network security",
    "application gateway", "load balancer", "azure sql", "cosmos db",
    "service bus", "event hub", "api management", "apim", "logic app",
    "vpn gateway", "private endpoint", "private link", "front door",
    "azure firewall", "ddos", "managed identity", "rbac", "role assignment",
    "azure policy", "policy", "diagnostic setting", "log analytics",
    "monitor", "alert", "action group", "backup", "recovery vault",
    # Compliance / governance
    "tcb", "compliance", "cis benchmark", "nist", "pci", "hipaa", "soc2",
    "governance", "blueprint", "landing zone",
    # Generic infra signals
    "deploy", "provision", "infrastructure", "resource group", "subscription",
    "configuration", "config", "service", "azure",
}


def _is_infra_topic(question: str) -> bool:
    """Return True if the question appears to be infrastructure-related."""
    lower = question.lower()
    return any(kw in lower for kw in _INFRA_KEYWORDS)


# ── Tool 1: Stateless (one-shot) ──────────────────────────────────────────────

@mcp.tool()
async def ask_infra_agent(
    question: str,
    additional_instructions: str = "",
) -> str:
    """
    Ask the Azure AI Foundry Infra-Assist agent a question about content in
    the indexed infrastructure repository (AI Search index: my-index-bicepandhelm).

    USE THIS TOOL ONLY when the user asks about:
      - Bicep templates (.bicep) or ARM JSON templates for any Azure resource
      - Helm charts, Helm values files, or Helm releases
      - Parameter files or variable definitions in the repository
      - Azure resource configurations: AKS, Key Vault, Storage Account,
        App Service, Virtual Network, NSG, RBAC, Azure Policy, TCB compliance
      - Named services in the repo (e.g. "sweeper-aks", "my-service")
      - README / Markdown documentation files in the repository

    DO NOT use this tool for general programming questions or topics completely
    unrelated to Azure infrastructure or the indexed repository.

    The agent answers STRICTLY from indexed repository content.
    It does NOT generate code from general knowledge or the web.
    If the answer is not in the index, the agent returns:
    "The requested information is not defined in the indexed repository code."

    Each call starts a **fresh thread** – suitable for standalone questions.
    For follow-up questions in the same conversation use `ask_infra_agent_threaded`.

    Args:
        question:                The infrastructure question or request.
                                 Be specific – include service name, environment,
                                 or file name if known (e.g. "sweeper-aks").
        additional_instructions: Optional run-scoped context that does NOT
                                 conflict with the agent's core instructions
                                 (e.g. "Focus on the production environment.").

    Returns:
        JSON string with keys:
          answer    – response grounded strictly in the indexed repository
          citations – source file/document names from the RAG index
          thread_id – save this to continue the conversation
          run_id    – Foundry run identifier
          status    – "completed" | "failed" | ...
    """
    # ── Config guard ─────────────────────────────────────────────
    missing = validate_config()
    if missing:
        return json.dumps({
            "error": f"Missing required environment variables: {', '.join(missing)}. "
                     "Set them in your .env file or environment.",
            "answer": None,
        })

    if not question.strip():
        return json.dumps({"error": "question cannot be empty.", "answer": None})

    # ── Topic guard ───────────────────────────────────────────────
    if not _is_infra_topic(question):
        return json.dumps({
            "answer": (
                "This tool only assists with questions about the indexed "
                "infrastructure repository (Bicep, ARM, Helm, AKS, Key Vault, "
                "Storage Account, compliance, and other Azure resource configurations). "
                "Please rephrase your question to focus on Azure infrastructure."
            ),
            "citations": [],
            "status": "skipped",
        })

    # ── Build run-scoped instructions ─────────────────────────────
    # Only send a formatting hint — the agent's core Foundry instructions
    # (RAG-only, no external knowledge) must not be overridden here.
    run_instructions = _INFRA_RUN_HINT
    if additional_instructions.strip():
        run_instructions = f"{_INFRA_RUN_HINT}\n\n{additional_instructions.strip()}"

    # ── Call agent ───────────────────────────────────────────────
    try:
        client = get_agent_client()
        result = client.ask(
            question=question.strip(),
            additional_instructions=run_instructions,
        )
        return json.dumps(result, ensure_ascii=False)
    except Exception as exc:  # pylint: disable=broad-except
        logger.exception("ask_infra_agent failed")
        return json.dumps({"error": str(exc), "answer": None})


# ── Tool 2: Stateful (multi-turn) ────────────────────────────────────────────

@mcp.tool()
async def ask_infra_agent_threaded(
    question: str,
    thread_id: str = "",
    additional_instructions: str = "",
) -> str:
    """
    Ask the Infra-Assist agent a follow-up question within an existing
    infrastructure conversation about the indexed repository
    (AI Search index: my-index-bicepandhelm).

    USE THIS TOOL ONLY for multi-turn follow-ups about content in the indexed
    repository:
      - Bicep templates, ARM templates, Helm charts, values files
      - Azure resource configurations (AKS, Key Vault, Storage Account,
        App Service, Virtual Network, NSG, RBAC, Policy, TCB compliance, etc.)
      - Named services, parameter files, or README documents in the repo

    DO NOT use this tool for topics completely unrelated to Azure infrastructure
    or the indexed repository.

    The agent answers STRICTLY from indexed repository content – it does NOT
    generate or infer from general knowledge or the web.

    Pass the `thread_id` returned by a previous call to maintain context across
    multiple turns. If `thread_id` is empty a new thread is created automatically.

    Example multi-turn flow:
      Turn 1: "Show me the sweeper-aks Bicep template."
      Turn 2: "What parameters does it expose?"  ← same thread_id

    Args:
        question:                The follow-up question or request.
        thread_id:               Thread ID from a previous response. Leave empty
                                 to start a new conversation.
        additional_instructions: Optional run-scoped context (must not conflict
                                 with the agent's core RAG-only instructions).

    Returns:
        JSON string with the same keys as `ask_infra_agent`.
    """
    missing = validate_config()
    if missing:
        return json.dumps({
            "error": f"Missing required environment variables: {', '.join(missing)}.",
            "answer": None,
        })

    if not question.strip():
        return json.dumps({"error": "question cannot be empty.", "answer": None})

    # ── Topic guard ───────────────────────────────────────────────
    if not _is_infra_topic(question):
        return json.dumps({
            "answer": (
                "This tool only assists with questions about the indexed "
                "infrastructure repository (Bicep, ARM, Helm, AKS, Key Vault, "
                "Storage Account, compliance, and other Azure resource configurations). "
                "Please rephrase your question to focus on Azure infrastructure."
            ),
            "citations": [],
            "status": "skipped",
        })

    # ── Build run-scoped instructions ─────────────────────────────
    run_instructions = _INFRA_RUN_HINT
    if additional_instructions.strip():
        run_instructions = f"{_INFRA_RUN_HINT}\n\n{additional_instructions.strip()}"

    try:
        client = get_agent_client()
        result = client.ask(
            question=question.strip(),
            thread_id=thread_id.strip() or None,
            additional_instructions=run_instructions,
        )
        return json.dumps(result, ensure_ascii=False)
    except Exception as exc:  # pylint: disable=broad-except
        logger.exception("ask_infra_agent_threaded failed")
        return json.dumps({"error": str(exc), "answer": None})


# ── Entry point ───────────────────────────────────────────────────────────────

def main() -> None:
    """Start the MCP server (stdio transport – default for VS Code)."""
    missing = validate_config()
    if missing:
        print(
            f"[infra-assist] ERROR – missing env vars: {', '.join(missing)}\n"
            "Create a .env file from .env.example and fill in the values.",
            file=sys.stderr,
        )
        sys.exit(1)

    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
