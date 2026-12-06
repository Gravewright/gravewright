"""Runner entry point: the same application as direct hosting.

The Runner listens on every network interface like any Gravewright server, so
players on the local network, a tunnel or a reverse proxy can reach it. CSRF,
session, address and WebSocket origin checks run in the normal stack.
"""

from config.asgi import application  # noqa: F401
