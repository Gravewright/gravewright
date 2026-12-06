"""GM campaign assistant: tools over native services and an optional MCP endpoint.

The tools in :mod:`gravewright.assistant.tools` act as the campaign GM through the
same services, receipts, revisions and post-commit notifications as the browser.
:mod:`gravewright.assistant.views` exposes them to Model Context Protocol clients
when ``GRAVEWRIGHT_MCP_ENABLED`` is true. See docs/en/mcp.md.
"""
