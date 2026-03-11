"""
Constants for Infra-Assist MCP Server.
"""

import os
from dotenv import load_dotenv

load_dotenv()

# ── Server ────────────────────────────────────────────────────────
__version__  = "1.0.0"
SERVER_NAME  = f"infra-assist({__version__})"

# ── Infra Repository ─────────────────────────────────────────────
# Absolute path to the local clone of the infrastructure repository.
# The MCP server reads Bicep/Helm/parameter files directly from this path.
# Example: C:\repos\PTMS-Infra\PTMS-Common\src\Infra
INFRA_REPO_PATH: str = os.getenv(
    "INFRA_REPO_PATH",
    r"C:\Users\saketkumar\source\repos\PTMS-Infra\PTMS-Common\src\Infra",
)

# Maximum file size (bytes) the MCP server will read and return.
# Protects against returning huge binary files into the LLM context.
MAX_FILE_BYTES: int = int(os.getenv("INFRA_ASSIST_MAX_FILE_BYTES", str(256 * 1024)))  # 256 KB

# ── Validation ────────────────────────────────────────────────────
def validate_config() -> list[str]:
    """Return a list of missing required config values."""
    missing = []
    if not INFRA_REPO_PATH or not os.path.isdir(INFRA_REPO_PATH):
        missing.append(
            f"INFRA_REPO_PATH (current value '{INFRA_REPO_PATH}' is not a valid directory)"
        )
    return missing
