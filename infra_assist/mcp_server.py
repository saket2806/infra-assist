"""
mcp_server.py
Infra-Assist MCP Server – reads the infrastructure repository directly and
exposes its content as MCP tools so that an LLM can generate config.yaml.

Scope
─────
These tools expose the LOCAL infrastructure repository on disk:
  • Azure Bicep templates (.bicep)
  • ARM (Azure Resource Manager) JSON templates
  • Helm Chart.yaml and values files
  • Parameter files (.parameters.json, .bicepparam)
  • The Pydantic config schema (model.py)
  • Reference config.yaml examples from tests/

No Azure credentials or network calls are required.
The calling LLM synthesises the config.yaml from the file content returned.

Tools
─────
• list_infra_files       – inventory all relevant files, grouped by type
• read_infra_file        – read any single file from the repo
• search_infra_files     – glob-search for files by filename pattern
• get_config_schema      – return model.py (Pydantic schema for config.yaml)
• get_example_configs    – return reference config.yaml files from tests/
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

from .constants import SERVER_NAME, INFRA_REPO_PATH, validate_config
from .repo_client import (
    list_files,
    read_file,
    search_files,
    get_config_schema as _get_config_schema,
    get_example_configs as _get_example_configs,
)

logging.basicConfig(
    level=logging.WARNING,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    stream=sys.stderr,
)
logger = logging.getLogger(__name__)

mcp = FastMCP(name=SERVER_NAME)


# ── Tool 1: list_infra_files ──────────────────────────────────────────────────

@mcp.tool()
async def list_infra_files(
    file_types: list[str] | None = None,
) -> str:
    """
    List files in the infrastructure repository, grouped by type.

    Use this to understand what is available in the repo before reading
    individual files or generating a config.yaml.
    Also call `get_config_generation_guide` before generating any config.yaml.

    Supported file_types values (pass a subset or empty list for all):
      "bicep"      – Azure Bicep templates (.bicep)
      "parameters" – Parameter files (.parameters.json, .bicepparam)
      "helm"       – Helm Chart.yaml / values.yaml / values-*.yaml
      "config"     – Existing config.yaml reference files
      "arm"        – ARM JSON templates (azuredeploy.json, arm.json)
      "docs"       – Markdown documentation (*.md)

    Args:
        file_types: List of categories to return. Empty list → return all.

    Returns:
        JSON object mapping category → sorted list of relative file paths.

    Example:
        list_infra_files(["bicep", "helm"])
        → { "bicep": ["arm/aks.bicep", "arm/akv.bicep", ...],
            "helm":  ["helm/Chart.yaml", "helm/templates/deployment.yaml", ...] }
    """
    missing = validate_config()
    if missing:
        return json.dumps({"error": f"Repo path invalid: {', '.join(missing)}"})

    try:
        result = list_files(list(file_types) if file_types else None)
        return json.dumps(result, ensure_ascii=False)
    except Exception as exc:  # pylint: disable=broad-except
        logger.exception("list_infra_files failed")
        return json.dumps({"error": str(exc)})


# ── Tool 2: read_infra_file ───────────────────────────────────────────────────

@mcp.tool()
async def read_infra_file(
    relative_path: str,
) -> str:
    """
    Read the content of a single file from the infrastructure repository.

    Use this after `list_infra_files` to fetch the actual content of Bicep
    templates, values files, parameters, or existing config.yaml examples.

    Args:
        relative_path: Path relative to the repo root (forward or back slashes).
                       Examples:
                         "arm/aks.bicep"
                         "helm/Chart.yaml"
                         "arm/main.parameters.json"
                         "tests/schema-complete/config.yaml"

    Returns:
        JSON with keys:
          path      – normalised relative path
          content   – UTF-8 text of the file
          size      – file size in bytes
          truncated – true if file was larger than the read limit (256 KB)
        or { "error": "..." } if the file does not exist or cannot be read.
    """
    missing = validate_config()
    if missing:
        return json.dumps({"error": f"Repo path invalid: {', '.join(missing)}"})

    if not relative_path.strip():
        return json.dumps({"error": "relative_path cannot be empty."})

    try:
        result = read_file(relative_path.strip())
        return json.dumps(result, ensure_ascii=False)
    except Exception as exc:  # pylint: disable=broad-except
        logger.exception("read_infra_file failed")
        return json.dumps({"error": str(exc)})


# ── Tool 3: search_infra_files ────────────────────────────────────────────────

@mcp.tool()
async def search_infra_files(
    pattern: str,
    include_content: bool = False,
) -> str:
    """
    Search the infrastructure repository for files whose name matches a
    glob/fnmatch pattern.

    Useful when you know part of a filename but not the full path, or when
    looking for all files of a specific naming convention.

    Args:
        pattern         : Glob pattern matched against the filename only.
                          Examples: "*.bicep", "values-*.yaml", "main.parameters.json"
        include_content : If true, return the first 2 KB of each matching file
                          alongside the path (useful for quick inspection).

    Returns:
        JSON array of { "path": str, "content": str (if include_content) }
        sorted by path.

    Examples:
        search_infra_files("*.bicep")
        search_infra_files("config.yaml", include_content=True)
    """
    missing = validate_config()
    if missing:
        return json.dumps({"error": f"Repo path invalid: {', '.join(missing)}"})

    if not pattern.strip():
        return json.dumps({"error": "pattern cannot be empty."})

    try:
        result = search_files(pattern.strip(), include_content=include_content)
        return json.dumps(result, ensure_ascii=False)
    except Exception as exc:  # pylint: disable=broad-except
        logger.exception("search_infra_files failed")
        return json.dumps({"error": str(exc)})


# ── Tool 4: get_config_schema ─────────────────────────────────────────────────

@mcp.tool()
async def get_config_schema() -> str:
    """
    Return the Pydantic data model (model.py) that defines the exact schema
    of config.yaml used in this infrastructure repository.

    Call `get_config_generation_guide` first, THEN use this tool to understand:
      - All top-level sections: variables, arm, ev2, templates
      - Every supported Azure resource type: Aks, Acr, Akv, Sbn, Cosmos,
        StorageAccount, DnsZones, Law
      - Service model fields: name, identity, image_tar, replicas, env, akv,
        ingress, geneva, mdsd, mdm, network_policy, schedule, probes
      - Which fields are required vs optional
      - Allowed enum values (e.g. Model: aks | vn2 | cvn2, AksTier: Free | Standard | Premium)

    Returns:
        The full text of model.py from the infra repository.
    """
    missing = validate_config()
    if missing:
        return json.dumps({"error": f"Repo path invalid: {', '.join(missing)}"})

    try:
        content = _get_config_schema()
        return json.dumps({"schema_source": "model.py", "content": content}, ensure_ascii=False)
    except Exception as exc:  # pylint: disable=broad-except
        logger.exception("get_config_schema failed")
        return json.dumps({"error": str(exc)})


# ── Tool 5: get_example_configs ───────────────────────────────────────────────

@mcp.tool()
async def get_example_configs() -> str:
    """
    Return all reference config.yaml files from the tests/ directory of the
    infrastructure repository.

    Combined with `get_config_generation_guide`, use this tool to see real-world examples of the config.yaml format,
    including how variables, templates, arm groups, services, and ev2 sections
    are structured for different scenarios:
      - schema-complete : full example showing every supported field
      - private-endpoint-test : config with private endpoints and Cosmos DB
      - region-agnostic : config using __REGIONSHORT__ placeholder
      - shared-templates : config with prod and German cloud variants
      - demo-services : simple multi-service demo configuration

    Returns:
        JSON array of { "label": str, "path": str, "content": str }
        where label is the test folder name (e.g. "schema-complete").
    """
    missing = validate_config()
    if missing:
        return json.dumps({"error": f"Repo path invalid: {', '.join(missing)}"})

    try:
        examples = _get_example_configs()
        return json.dumps(examples, ensure_ascii=False)
    except Exception as exc:  # pylint: disable=broad-except
        logger.exception("get_example_configs failed")
        return json.dumps({"error": str(exc)})


# ── Tool 6: get_config_generation_guide ──────────────────────────────────────

@mcp.tool()
async def get_config_generation_guide() -> str:
    """
    Return the complete guide for generating a correct config.yaml.

    !! CALL THIS TOOL FIRST before generating any config.yaml !!

    This tool returns:
      1. A list of REQUIRED QUESTIONS to ask the user before generating.
         If the user has not answered all of them, ask before proceeding.
      2. NAMING CONVENTIONS that must be followed exactly.
      3. RULES – required ARM resources that must be present for given features.
      4. COMMON MISTAKES that caused incorrect configs in the past.

    Returns:
        JSON object with keys: required_questions, naming_conventions,
        required_arm_resource_rules, common_mistakes, generation_checklist.
    """
    guide = {
        "required_questions": [
            {
                "id": "Q1",
                "question": "What is the service/project name? (used as `project` variable)",
                "why": "Drives all resource name prefixes. Cannot be defaulted.",
            },
            {
                "id": "Q2",
                "question": "What environment is this for? (dev / ppe / prod)",
                "why": "Controls tier (Free for dev, Standard/Premium for prod) and AZ settings.",
            },
            {
                "id": "Q3",
                "question": "Which Azure region(s) should resources be deployed to? (e.g. eastus2, westus3)",
                "why": "Required for resource group location and region-aware naming.",
            },
            {
                "id": "Q4",
                "question": "What Azure resources are required? (e.g. AKS, AKV, ACR, SBN, Cosmos, Storage)",
                "why": "Determines which ARM sections to include.",
            },
            {
                "id": "Q5",
                "question": "If AKS is needed: what services/containers will run on it, and do they need ingress (HTTP/HTTPS)?",
                "why": "Ingress requires dns_zones_name and a dns_zones ARM resource.",
            },
            {
                "id": "Q6",
                "question": "If AKV is needed: does the service need TLS certs from AKV (OneCertV2 / self-signed), or just secrets?",
                "why": "Certs require `issuers` and `certs` under AKV. Secrets only need the `secrets` list in the service akv block.",
            },
            {
                "id": "Q7",
                "question": "What is the DNS zone name for ingress hosts? (e.g. myservice-dev.net) — only if HTTP/HTTPS ingress is needed",
                "why": "Used in `dns_zones_name` variable and `dns_zones` ARM resource.",
            },
            {
                "id": "Q8",
                "question": "Do you have an Ev2 service_id, tenant_id, and subscription_key? Or should placeholders be used?",
                "why": "ev2 block is required for deployment. Real GUIDs are needed for actual rollout.",
            },
            {
                "id": "Q9",
                "question": "Is this a single-region or multi-region deployment?",
                "why": "Multi-region configs should use a regional template pattern with parameters.",
            },
            {
                "id": "Q10",
                "question": "Should Geneva (mdsd/mdm) logging and metrics be enabled?",
                "why": "If yes, `mdsd: true`, `mdm: true`, and a `geneva:` block are needed in the service template.",
            },
        ],
        "naming_conventions": {
            "dns_zones_variable": "Always use `dns_zones_name` (plural) — NEVER `dns_zone` (singular).",
            "prefix_pattern": "Standard prefix is `${project}-${env}-${region}`. Use this consistently for all resource names.",
            "akv_variable": "Name pattern: `${prefix}-kv`",
            "aks_variable": "Name pattern: `${prefix}-aks`",
            "identity_variable": "Name pattern: `${prefix}-<service>-identity`",
            "cert_variable": "Name pattern: `${prefix}-https-cert`",
            "resource_group": "Name pattern: `${prefix}-rg`",
        },
        "required_arm_resource_rules": [
            {
                "if": "Any service has ingress with hosts",
                "then": "A `dns_zones` entry with `existing: true` MUST be present in the ARM group. The `dns_zones_name` variable MUST be defined.",
                "mistake_without_this": "Ingress host resolves to undefined DNS zone; deployment fails.",
            },
            {
                "if": "AKV is used to mount secrets/certs into a service",
                "then": "The service identity MUST have `Key Vault Secrets User` AND `Key Vault Certificate User` role assignments on the AKV resource.",
                "mistake_without_this": "Pod fails to start; secret download forbidden.",
            },
            {
                "if": "AKS services reference an ACR image",
                "then": "`acr` list under AKS must include the ACR name. The ACR resource must also appear under the same ARM group.",
                "mistake_without_this": "Image pull fails with ImagePullBackOff.",
            },
            {
                "if": "AKS `law` field is set",
                "then": "A `law` resource with that name must exist in the same ARM group.",
                "mistake_without_this": "ARM deployment fails with resource not found.",
            },
            {
                "if": "Service bus sku is Premium",
                "then": "Set `sku: Premium` explicitly under `sbn`. Role assignments must separate Sender and Receiver identities.",
                "mistake_without_this": "LocalAuth disabled by default on Premium; wrong role causes 401.",
            },
        ],
        "common_mistakes": [
            "Using `dns_zone` (singular) instead of `dns_zones_name` — causes variable resolution failure.",
            "Defining `ingress` in BOTH the service template AND the service reference — service-level overrides template-level, but it is confusing. Keep ingress only at the level where it varies.",
            "Omitting `availability_zones: []` for dev AKS clusters — required to explicitly disable zone redundancy for Free/dev tier.",
            "Omitting `service_tag` on AKS — required for network policy enforcement in PTAI environments.",
            "Omitting `ev2.version` field — all configs must include `version: '$BUILD_BUILDNUMBER'`.",
            "Omitting `dns_zones` ARM resource when using ingress hosts — DNS zone must be declared even if `existing: true`.",
            "Using duplicate variable `ingress` both in template and in the service call block.",
            "Not adding `acr` resource under the ARM group when AKS references it.",
        ],
        "generation_checklist": [
            "[ ] Q1-Q10 all answered (or user confirmed placeholders are acceptable)",
            "[ ] `dns_zones_name` variable defined if any ingress is used",
            "[ ] `dns_zones` ARM resource present if any ingress is used",
            "[ ] `availability_zones` set on every AKS resource",
            "[ ] `service_tag` set on every AKS resource",
            "[ ] `ev2.version: '$BUILD_BUILDNUMBER'` present",
            "[ ] Every identity that accesses AKV has correct role_assignments",
            "[ ] ACR resource declared in ARM group if AKS uses it",
            "[ ] Template `ingress` not duplicated with service-level `ingress`",
            "[ ] `law` ARM resource declared if AKS `law` field is set",
        ],
    }
    return json.dumps(guide, ensure_ascii=False, indent=2)


# ── Entry point ───────────────────────────────────────────────────────────────

def main() -> None:
    """Start the MCP server (stdio transport – default for VS Code)."""
    missing = validate_config()
    if missing:
        # Log the warning but DO NOT exit — the server must stay alive so VS
        # Code can connect to it.  Each tool returns a friendly error when
        # INFRA_REPO_PATH is not yet configured.
        logger.warning(
            "infra-assist: repo path not configured. Tools will return setup "
            "instructions until INFRA_REPO_PATH or INFRA_REPO_URL is set. "
            "Details: %s",
            "; ".join(missing),
        )
    else:
        logger.warning("infra-assist MCP server starting. Repo: %s", INFRA_REPO_PATH)

    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
