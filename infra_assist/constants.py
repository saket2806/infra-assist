"""
Constants for Infra-Assist MCP Server.

Repository source priority
──────────────────────────
1. INFRA_REPO_PATH  – absolute path to a local directory (fastest, no network)
2. INFRA_REPO_URL   – HTTPS or SSH URL of a remote git repository
                      The server performs a shallow clone (--depth 1) into a
                      temporary directory on first use and reuses it for the
                      lifetime of the process.

Optional helpers for remote repos
──────────────────────────────────
INFRA_REPO_SUBDIR   – sub-directory inside the repo that contains the infra
                      files (arm/, helm/, model.py, tests/).
                      Example: "PTMS-Common/src/Infra"
INFRA_REPO_TOKEN    – Personal Access Token (or GitHub fine-grained token) for
                      private repositories. Injected as a credential helper so
                      it is never embedded in the logged URL.
INFRA_REPO_BRANCH   – Branch/tag to clone. Defaults to the remote HEAD.
"""

import logging
import os
import subprocess
import tempfile
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

# ── Server ────────────────────────────────────────────────────────
__version__  = "1.0.0"
SERVER_NAME  = f"infra-assist({__version__})"

# ── Infra Repository inputs ───────────────────────────────────────
_INFRA_REPO_PATH_RAW: str = os.getenv("INFRA_REPO_PATH", "")
_INFRA_REPO_URL:      str = os.getenv("INFRA_REPO_URL", "").strip()
_INFRA_REPO_SUBDIR:   str = os.getenv("INFRA_REPO_SUBDIR", "").strip().lstrip("/\\")
_INFRA_REPO_TOKEN:    str = os.getenv("INFRA_REPO_TOKEN", "").strip()
_INFRA_REPO_BRANCH:   str = os.getenv("INFRA_REPO_BRANCH", "").strip()

# Maximum file size (bytes) the MCP server will read and return.
MAX_FILE_BYTES: int = int(os.getenv("INFRA_ASSIST_MAX_FILE_BYTES", str(256 * 1024)))  # 256 KB

# Module-level cache so the clone only happens once per process.
_cloned_tmp_dir: tempfile.TemporaryDirectory | None = None


def _clone_repo() -> str:
    """
    Shallow-clone INFRA_REPO_URL into a temporary directory and return
    the path to the infra files (applying INFRA_REPO_SUBDIR if set).

    Security:
    - INFRA_REPO_TOKEN is passed via GIT_ASKPASS, never embedded in the URL.
    - Clone is read-only (--depth 1, no push remote configured).
    """
    global _cloned_tmp_dir  # pylint: disable=global-statement

    if _cloned_tmp_dir is not None:
        # Reuse the existing clone for the lifetime of this process.
        root = _cloned_tmp_dir.name
        return os.path.join(root, _INFRA_REPO_SUBDIR) if _INFRA_REPO_SUBDIR else root

    # Validate URL scheme — only allow https:// or git@ (SSH) to prevent
    # command injection via a crafted INFRA_REPO_URL value.
    url = _INFRA_REPO_URL
    if not (url.startswith("https://") or url.startswith("git@")):
        raise ValueError(
            f"INFRA_REPO_URL must start with 'https://' or 'git@', got: {url!r}"
        )

    tmp = tempfile.TemporaryDirectory(prefix="infra-assist-clone-")
    logger.warning("Cloning infra repo from %s into %s", url, tmp.name)

    cmd = ["git", "clone", "--depth", "1", "--single-branch"]
    if _INFRA_REPO_BRANCH:
        cmd += ["--branch", _INFRA_REPO_BRANCH]

    # Credential helper: write a minimal askpass script that returns the token.
    # This avoids embedding the secret in the URL (e.g. https://token@host/repo).
    env = {**os.environ}
    if _INFRA_REPO_TOKEN:
        askpass_script = os.path.join(tmp.name, "_askpass.py")
        with open(askpass_script, "w", encoding="utf-8") as fh:
            # The script receives one arg ("Username" or "Password") and
            # always returns the token — works for both PAT-as-password and
            # GitHub fine-grained tokens.
            fh.write(
                "import sys\n"
                f"print({_INFRA_REPO_TOKEN!r})\n"
            )
        env["GIT_ASKPASS"] = f"python {askpass_script}"
        env["GIT_TERMINAL_PROMPT"] = "0"

    cmd += [url, tmp.name]

    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        env=env,
        timeout=120,
    )
    if result.returncode != 0:
        tmp.cleanup()
        # Redact any token that may appear in stderr before surfacing the error.
        safe_err = result.stderr.replace(_INFRA_REPO_TOKEN, "***") if _INFRA_REPO_TOKEN else result.stderr
        raise RuntimeError(f"git clone failed: {safe_err.strip()}")

    _cloned_tmp_dir = tmp  # keep alive for process lifetime
    root = tmp.name
    cloned_path = os.path.join(root, _INFRA_REPO_SUBDIR) if _INFRA_REPO_SUBDIR else root
    logger.warning("Clone complete. Using infra path: %s", cloned_path)
    return cloned_path


def _resolve_infra_repo_path() -> str:
    """
    Return the resolved path to the infra files, cloning from the remote
    URL if a local path is not available.
    """
    # Priority 1: explicit local path that actually exists
    if _INFRA_REPO_PATH_RAW and os.path.isdir(_INFRA_REPO_PATH_RAW):
        return _INFRA_REPO_PATH_RAW

    # Priority 2: remote URL (clone on demand).
    # Only attempt if INFRA_REPO_URL genuinely looks like a URL – both env vars
    # are set to the same ${input:infraRepoSource} in mcp.json, so
    # INFRA_REPO_URL may hold a local path when the user chose a local clone.
    _url_looks_valid = _INFRA_REPO_URL.startswith("https://") or _INFRA_REPO_URL.startswith("git@")
    if _INFRA_REPO_URL and _url_looks_valid:
        return _clone_repo()

    # Nothing valid configured — return the raw value so validate_config()
    # can produce a helpful error message.
    return _INFRA_REPO_PATH_RAW


# Resolved at import time so all modules can import INFRA_REPO_PATH directly.
# Errors are caught here so a misconfigured path never prevents the server from
# starting; validate_config() will surface a clear message to the user instead.
try:
    INFRA_REPO_PATH: str = _resolve_infra_repo_path()
except Exception as _exc:  # pylint: disable=broad-except
    logger.error("infra-assist: failed to resolve repo path at startup: %s", _exc)
    INFRA_REPO_PATH = ""


# ── Validation ────────────────────────────────────────────────────
def validate_config() -> list[str]:
    """Return a list of missing required config values."""
    missing = []
    if not INFRA_REPO_PATH or not os.path.isdir(INFRA_REPO_PATH):
        missing.append(
            "Neither INFRA_REPO_PATH (local directory) nor INFRA_REPO_URL (remote git URL) "
            "is configured correctly.\n"
            "  • Local path  → set INFRA_REPO_PATH to the folder containing arm/, helm/, model.py\n"
            "  • Remote repo → set INFRA_REPO_URL to the HTTPS/SSH clone URL\n"
            f"  Current INFRA_REPO_PATH value: '{_INFRA_REPO_PATH_RAW}'\n"
            f"  Current INFRA_REPO_URL  value: '{_INFRA_REPO_URL}'"
        )
    return missing
