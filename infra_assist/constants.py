"""
Constants for Infra-Assist MCP Server.
"""

import os
from dotenv import load_dotenv

load_dotenv()

# ── Server ────────────────────────────────────────────────────────
__version__  = "1.0.0"
SERVER_NAME  = f"infra-assist({__version__})"

# ── Azure AI Foundry ──────────────────────────────────────────────
# Format: "https://<resource>.services.ai.azure.com/api/projects/<project>"
# Found in: AI Foundry Studio → Project → Overview → Endpoint
FOUNDRY_ENDPOINT: str = os.getenv("AZURE_AI_PROJECT_ENDPOINT", "")

# Agent ID from: AI Foundry Studio → Agents tab → your agent → ID
FOUNDRY_AGENT_ID: str = os.getenv("AZURE_AI_AGENT_ID", "")

# Azure tenant ID – forces DefaultAzureCredential to the correct tenant
AZURE_TENANT_ID: str = os.getenv("AZURE_TENANT_ID", "")

# ── Thread / Run settings ─────────────────────────────────────────
# Max tokens the agent can use per response (0 = model default)
MAX_COMPLETION_TOKENS: int     = int(os.getenv("INFRA_ASSIST_MAX_TOKENS", "0"))

# ── Validation ────────────────────────────────────────────────────
def validate_config() -> list[str]:
    """Return a list of missing required config values."""
    missing = []
    if not FOUNDRY_ENDPOINT:
        missing.append("AZURE_AI_PROJECT_ENDPOINT")
    if not FOUNDRY_AGENT_ID:
        missing.append("AZURE_AI_AGENT_ID")
    return missing
