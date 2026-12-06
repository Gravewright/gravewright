"""Server child with graceful console-stop handling on Windows, macOS and Linux."""
import os
from pathlib import Path
import signal
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))


def main():
    # Selects the server's own log under the Runner profile (config/runner.py) while
    # Django loads its settings; programs this server starts keep their own logging.
    os.environ['GRAVEWRIGHT_SERVER_PROCESS']='1'
    from daphne.server import Server
    from twisted.internet import reactor
    from config.managed_asgi import application
    from scripts.gravewright_runner import finish_asyncio
    os.environ.pop('GRAVEWRIGHT_SERVER_PROCESS',None)
    from django.conf import settings
    endpoint=f'tcp:port={settings.GRAVEWRIGHT_PORT}:interface={settings.GRAVEWRIGHT_LISTEN_ADDRESS}'
    server=Server(application,endpoints=[endpoint],signal_handlers=True,verbosity=1)
    if hasattr(signal,'SIGBREAK'):
        signal.signal(signal.SIGBREAK,lambda *_:reactor.callFromThread(server.stop))
    try:server.run()
    finally:finish_asyncio(reactor._asyncioEventloop)


if __name__=='__main__':main()
