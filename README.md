# Infra-Assist MCP Server

**Infra-Assist** is a GitHub Copilot tool (MCP server) that connects directly to your Azure infrastructure repository.  
Ask questions in plain English inside VS Code and get back Bicep templates, Helm values, AKS configurations, and more — all pulled from your indexed repository, not from the internet.

---

## What Can It Do?

Type questions like these directly in GitHub Copilot Chat in VS Code:

> *"Give me the sweeper-aks template file"*  
> *"What is the AKS configuration for my service?"*  
> *"Give me a pipeline-ready YAML for a CVN2 deployment with 2 replicas for topservice"*  
> *"What Helm values are used for the production environment?"*

The agent reads from your **Azure AI Search index** (`my-index-bicepandhelm`) which contains your actual Bicep templates, ARM templates, Helm charts, values files, and parameter files.

---

## Before You Start — What You Need

Make sure the following are installed on your machine:

| Requirement | How to Check | Download Link |
|---|---|---|
| **Python 3.10 or newer** | Open Terminal → type `python --version` | https://www.python.org/downloads/ |
| **Git** | Open Terminal → type `git --version` | https://git-scm.com/downloads |
| **Azure CLI** | Open Terminal → type `az --version` | https://aka.ms/installazurecli |
| **VS Code** | Check if it opens | https://code.visualstudio.com/ |
| **GitHub Copilot extension** | Check VS Code Extensions panel | Search "GitHub Copilot" in Extensions |

---

## Step-by-Step Setup

### Step 1 — Get the Code

1. Open **VS Code**
2. Open the **Terminal** (menu: **Terminal → New Terminal**)
3. Run this command to download the project:

```
git clone https://github.com/your-org/Infra-Assist.git
```

4. Move into the project folder:

```
cd Infra-Assist
```

---

### Step 2 — Install Python Dependencies

1. In the same **Terminal**, run:

```
pip install -r requirements.txt
```

2. Wait for it to finish. You should see `Successfully installed ...` at the end.

> **If you see "pip not found"**, try `pip3 install -r requirements.txt` instead.

---

### Step 3 — Configure Your Environment File

1. In the Terminal, create your configuration file by copying the example:

```
copy .env.example .env
```

> On Mac/Linux use: `cp .env.example .env`

2. Open the `.env` file in VS Code:

```
code .env
```

3. Fill in the two required values:

```
AZURE_AI_PROJECT_ENDPOINT=https://saketpocs-resource.services.ai.azure.com/api/projects/saketpocs
AZURE_AI_AGENT_ID=asst_75bUB9DDGFwvE3YHZU80uiv1
```

> **Where to find these values:**
> - `AZURE_AI_PROJECT_ENDPOINT` → Go to [Azure AI Foundry Studio](https://ai.azure.com) → your project → **Overview** → copy the **Endpoint**
> - `AZURE_AI_AGENT_ID` → Go to **Agents** tab → click your agent → copy the **ID** shown at the top

4. Save the file (**Ctrl+S**)

---

### Step 4 — Log In to Azure

1. In the **Terminal**, run:

```
az login
```

2. A browser window will open — sign in with your **Microsoft / Azure account**
3. After signing in, come back to the Terminal. You should see your subscription listed.

> You only need to do this once per day (or when your session expires).

---

### Step 5 — Open the Project in VS Code

1. Open **VS Code**
2. Go to **File → Open Folder**
3. Select the **Infra-Assist** folder you cloned in Step 1
4. Click **Open**

---

### Step 6 — Enable the MCP Server in VS Code

The MCP server configuration is already included in the project at `.vscode/mcp.json`.  
VS Code will automatically detect it when you open the folder.

To verify it is running:

1. Open **GitHub Copilot Chat** in VS Code (click the Copilot icon in the sidebar, or press **Ctrl+Alt+I**)
2. Click the **Tools** (🔧) icon in the chat input area
3. Look for **infra-assist** in the list — it should appear with two tools:
   - `ask_infra_agent`
   - `ask_infra_agent_threaded`

> **If infra-assist does not appear**, restart VS Code and try again.

---

### Step 7 — Test It

1. Open **GitHub Copilot Chat** (**Ctrl+Alt+I**)
2. Make sure you are in **Agent mode** (select `Agent` from the dropdown next to the chat input)
3. Type a question, for example:

```
give me template file for sweeper-aks
```

4. Copilot will call the Infra-Assist tool and return the Bicep/YAML configuration from your indexed repository.

---

## Example Questions to Ask

| Question | What You Get Back |
|---|---|
| `give me the aks configuration for my service as per template` | Full AKS YAML config with identity, ACR, node pool settings |
| `give me template file for sweeper-aks` | Complete sweeper-aks Bicep/YAML template with all resources |
| `what helm values are defined for production?` | Helm values.yaml contents for the prod environment |
| `show me the key vault configuration for sweeper service` | Key Vault resource definition, certs, role assignments |
| `give me a CVN2 deployment YAML with 2 replicas for topservice` | Pipeline-ready Kubernetes Deployment manifest |
| `what environment variables are configured for sweeper-pme?` | Exact env var names and values from the service definition |
| `what azure resources are deployed in sweeper-eastus-rg?` | Full list of resources: AKS, ACR, Key Vault, identities |

---

## Multi-Turn Conversations

Use `ask_infra_agent_threaded` to ask follow-up questions in the same conversation context:

- **Turn 1:** *"Show me the sweeper-aks template"*
- **Turn 2:** *"What parameters does it expose?"* ← uses `thread_id` from Turn 1

Copilot handles this automatically when you continue in the same chat session.

---

## Project File Structure

```
Infra-Assist/
├── infra_assist/
│   ├── __main__.py         ← entry point (starts the MCP server)
│   ├── mcp_server.py       ← MCP tools: ask_infra_agent, ask_infra_agent_threaded
│   ├── foundry_client.py   ← connects to Azure AI Foundry agent
│   └── constants.py        ← reads .env configuration
├── .vscode/
│   └── mcp.json            ← VS Code MCP server registration (auto-detected)
├── .env                    ← your local config (never commit this)
├── .env.example            ← template for .env
├── requirements.txt        ← Python dependencies
└── README.md               ← this file
```

---

## Troubleshooting

### "infra-assist not showing in Copilot Tools"

1. Make sure the **Infra-Assist folder** is open in VS Code (not a parent folder)
2. Restart VS Code completely
3. Check the `.vscode/mcp.json` file exists in the project root

### "Authentication error / az login required"

1. Open Terminal
2. Run `az login`
3. Sign in with your Azure account

### "The requested information is not defined in the indexed repository"

The agent found no matching content in the AI Search index for your question.  
This means the relevant file has not been uploaded/indexed yet. Contact your infrastructure team to add the file to the `my-index-bicepandhelm` index in Azure AI Foundry.

### "Python not found"

1. Download Python from https://www.python.org/downloads/
2. During installation, check **"Add Python to PATH"**
3. Restart VS Code and Terminal

### Server starts but gives no response

1. Verify your `.env` file has both values filled in (no `<placeholder>` text remaining)
2. Run `az login` in the Terminal to refresh your Azure session
3. Restart VS Code

---

## Need Help?

Contact the **Infrastructure Platform team** or open an issue in this repository.

Both tools return JSON:

```json
{
  "answer":    "...",
  "thread_id": "thread_abc123",
  "citations": ["fileId1", "fileId2"],
  "run_id":    "run_xyz",
  "status":    "completed"
}
```

---

## Authentication

Uses `DefaultAzureCredential` which resolves in this order:

1. `AZURE_CLIENT_ID` / `AZURE_CLIENT_SECRET` / `AZURE_TENANT_ID` env vars (CI/CD)
2. Workload Identity (AKS)
3. VS Code credential
4. **Azure CLI** (`az login`) ← easiest for local development
