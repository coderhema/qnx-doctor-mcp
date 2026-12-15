"""QNX Doctor: an MCP server for QNX 8.0 diagnostics.

The primary interface is a local Model Context Protocol server (stdio) that
exposes fixed, read-only QNX diagnostic tools over SSH, saves raw evidence,
and optionally builds/runs a user-approved QNX probe. It never executes
AI-suggested fixes. A compatibility CLI is also available.
"""

__version__ = "0.1.0"
SCHEMA_VERSION = "1.0"

EXIT_OK = 0
EXIT_WARNINGS = 1
EXIT_CRITICAL = 2
EXIT_ERROR = 3