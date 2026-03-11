# Infra-Assist – Copilot Instructions

This repository is an **MCP server** (`infra-assist`) that helps service teams generate
`config.yaml` files for deploying services on the PTMS Azure infrastructure.

## When a user asks you to generate a config.yaml or infrastructure config

**Always use the infra-assist MCP tools — never guess the schema.**

Required tool call order:
1. `get_config_generation_guide` — MUST be called first; contains required questions, naming rules, and common mistakes
2. `get_config_schema` — Pydantic model defining every valid field and type
3. `get_example_configs` — real reference configs from the tests/ directory
4. `read_infra_file` — read the relevant Bicep file(s) for the requested resource types

## When to use the /generate-config prompt

Tell the user to type `/generate-config` in Copilot chat (agent mode).
This prompt file (`.vscode/generate-config.prompt.md`) automates the entire workflow.

## Critical schema rules (never violate these)

- `arm.groups` is a **list of group objects** — each group has typed resource lists: `aks:`, `akv:`, `acr:`, `law:`, `sbn:`, `dns_zones:`, `cosmos:`, `storage_accounts:`
- `templates:` is a **dict** keyed by template name — NEVER a list
- Services live under `aks[].services` — NEVER at the top level
- `ingress` uses `hosts: [list]` and `types: [http|https]` — no `host`, `port`, `tls`, `cert` fields
- `akv` in a service template uses `path:` + `secrets[name/key/crt/file]` — no `mount_path` or `secret_name`
- Probes use `initial_delay_seconds`, `period_seconds`, `timeout_seconds`, `failure_threshold` — no `http_get` subfields
- `ev2` requires ALL of: `service_id`, `service_group`, `environment`, `display_name`, `tenant_id`, `subscription_key`, `notification_email`, `version`, `cloud_name`

## Security rules to always enforce

- AKV `role_assignments` must include **both** `Key Vault Secrets User` AND `Key Vault Certificate User`
- `availability_zones: []` must be explicitly set on AKS for `Free`/dev tier
- `service_tag` must be set on every AKS cluster
- `identities:` must be declared in the resource group that owns the managed identity
- Never embed subscription IDs, tenant IDs, or secrets as plain variable values — use placeholders
- Prefer **separate resource groups** for the secrets layer (AKV) and compute layer (AKS/ACR) to limit blast radius
