"""
Infra-Assist MCP Server
Exposes an Azure AI Foundry Agent (with RAG + vector index) as an MCP server.
"""

from .mcp_server import main

__version__ = "1.0.0"
__all__ = ["main"]
