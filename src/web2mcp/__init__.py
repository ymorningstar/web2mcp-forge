"""web2mcp-forge: authorized web surfaces to OpenAPI + FastMCP bundles."""
from .discover import discover
from .generate import export_bundle, mcp_server_source, openapi_document
__all__ = ["discover", "export_bundle", "mcp_server_source", "openapi_document"]
__version__ = "0.1.0"
