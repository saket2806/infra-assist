"""
repo_client.py
Reads Bicep, Helm, parameter, and config.yaml files directly from the
local infrastructure repository.  No Azure credentials required.
"""

import fnmatch
import logging
import os
from pathlib import Path
from typing import Optional

from .constants import INFRA_REPO_PATH, MAX_FILE_BYTES

logger = logging.getLogger(__name__)

# ── File-type buckets ─────────────────────────────────────────────
_INFRA_FILE_PATTERNS: dict[str, list[str]] = {
    "bicep":      ["*.bicep"],
    "parameters": ["*.parameters.json", "*.parameters.*.json", "*.bicepparam"],
    "helm":       ["Chart.yaml", "Chart.yml", "values.yaml", "values.yml", "values-*.yaml", "values-*.yml"],
    "config":     ["config.yaml", "config.yml"],
    "arm":        ["azuredeploy.json", "arm.json"],
    "docs":       ["*.md"],
    "yaml":       ["*.yaml", "*.yml"],
}

# Category matching priority (most-specific first; yaml is catch-all last)
_CATEGORY_ORDER = ["bicep", "parameters", "arm", "docs", "helm", "config", "yaml"]

# Directories to skip during recursive walks
_SKIP_DIRS = {"__pycache__", ".git", ".venv", "node_modules", "expected"}


def _repo_root() -> Path:
    return Path(INFRA_REPO_PATH)


def _is_text_file(path: Path) -> bool:
    """Quick check: try decoding the first 512 bytes as UTF-8."""
    try:
        with open(path, "rb") as fh:
            fh.read(512).decode("utf-8")
        return True
    except (UnicodeDecodeError, OSError):
        return False


# ── Public API ────────────────────────────────────────────────────

def list_files(file_types: Optional[list[str]] = None) -> dict[str, list[str]]:
    """
    Walk the infra repo and return files grouped by type.

    Parameters
    ----------
    file_types : list[str] | None
        Subset of keys from _INFRA_FILE_PATTERNS to return.
        None → return all categories.

    Returns
    -------
    dict mapping category → list of relative paths (forward-slash).
    """
    root = _repo_root()
    requested = set(file_types) if file_types else set(_INFRA_FILE_PATTERNS)
    result: dict[str, list[str]] = {k: [] for k in requested}

    # Iterate categories in defined priority so specific patterns win over catch-alls
    priority_order = [c for c in _CATEGORY_ORDER if c in requested]

    for dirpath, dirnames, filenames in os.walk(root):
        # Prune unwanted directories in-place so os.walk skips them
        dirnames[:] = [d for d in dirnames if d not in _SKIP_DIRS]

        for fname in filenames:
            full = Path(dirpath) / fname
            rel  = full.relative_to(root).as_posix()

            for category in priority_order:
                patterns = _INFRA_FILE_PATTERNS.get(category, [])
                if any(fnmatch.fnmatch(fname, pat) for pat in patterns):
                    # Avoid duplicate entries when a file matches multiple buckets
                    # (e.g. values.yaml matches both "helm" and "yaml")
                    result[category].append(rel)
                    break  # first match wins; avoids duplicates across buckets

    # Sort each list for deterministic output
    for k in result:
        result[k] = sorted(set(result[k]))

    return result


def read_file(relative_path: str) -> dict:
    """
    Read a file from the infra repo and return its content.

    Parameters
    ----------
    relative_path : str
        Path relative to INFRA_REPO_PATH (forward or back slashes accepted).

    Returns
    -------
    {
      "path":     str,   # normalised relative path
      "content":  str,   # file text (UTF-8)
      "size":     int,   # bytes
      "truncated": bool, # True if content was clipped to MAX_FILE_BYTES
    }
    or
    {
      "error": str
    }
    """
    root = _repo_root()
    # Normalise separators and resolve to prevent path traversal
    clean = Path(relative_path.replace("\\", "/"))
    full  = (root / clean).resolve()

    # Security: ensure the resolved path is still inside the repo root
    try:
        full.relative_to(root.resolve())
    except ValueError:
        return {"error": f"Path '{relative_path}' is outside the repo root. Access denied."}

    if not full.exists():
        return {"error": f"File not found: {relative_path}"}
    if not full.is_file():
        return {"error": f"'{relative_path}' is a directory, not a file."}

    size = full.stat().st_size
    truncated = size > MAX_FILE_BYTES

    try:
        with open(full, "r", encoding="utf-8", errors="replace") as fh:
            content = fh.read(MAX_FILE_BYTES) if truncated else fh.read()
    except OSError as exc:
        return {"error": f"Cannot read file: {exc}"}

    if truncated:
        content += f"\n\n... [TRUNCATED – file is {size} bytes; showing first {MAX_FILE_BYTES}]"

    return {
        "path":      clean.as_posix(),
        "content":   content,
        "size":      size,
        "truncated": truncated,
    }


def search_files(pattern: str, include_content: bool = False) -> list[dict]:
    """
    Glob-search for files whose **name** matches the given fnmatch pattern.

    Parameters
    ----------
    pattern        : fnmatch/glob pattern matched against the filename only, e.g. "*.bicep"
    include_content: If True, also return first 2 KB of each matching file.

    Returns
    -------
    List of { "path": str, "content": str (optional) }
    """
    root   = _repo_root()
    matches: list[dict] = []

    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in _SKIP_DIRS]
        for fname in filenames:
            if fnmatch.fnmatch(fname, pattern):
                full = Path(dirpath) / fname
                rel  = full.relative_to(root).as_posix()
                entry: dict = {"path": rel}
                if include_content and _is_text_file(full):
                    try:
                        with open(full, "r", encoding="utf-8", errors="replace") as fh:
                            entry["content"] = fh.read(2048)
                    except OSError:
                        pass
                matches.append(entry)

    return sorted(matches, key=lambda m: m["path"])


def get_config_schema() -> str:
    """
    Return the Pydantic model source (model.py) that defines the config.yaml schema.
    This gives the LLM the exact field names, types, and optional/required status.
    """
    result = read_file("model.py")
    return result.get("content", result.get("error", "model.py not found"))


def get_example_configs() -> list[dict]:
    """
    Return all config.yaml files found under tests/ as labelled examples.
    These show the LLM the real format/patterns used in the repo.
    """
    root  = _repo_root()
    tests = root / "tests"
    examples = []

    if not tests.is_dir():
        return examples

    for dirpath, dirnames, filenames in os.walk(tests):
        dirnames[:] = [d for d in dirnames if d not in _SKIP_DIRS]
        for fname in filenames:
            if fname in ("config.yaml", "config.yml"):
                full = Path(dirpath) / fname
                rel  = full.relative_to(root).as_posix()
                label = Path(dirpath).relative_to(tests).as_posix()
                try:
                    with open(full, "r", encoding="utf-8", errors="replace") as fh:
                        content = fh.read()
                    examples.append({"label": label, "path": rel, "content": content})
                except OSError:
                    pass

    return examples
