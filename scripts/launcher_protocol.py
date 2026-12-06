"""Private, per-launch control channel; no network listener or shared PID file."""
import _thread
import json
from pathlib import Path
import signal
import threading
import time


class LauncherSession:
    def __init__(self, directory):
        self.directory = Path(directory) if directory else None
        self.finished = threading.Event()
        self.thread = None

    def ready(self, url):
        if self.directory:
            temporary = self.directory / 'ready.tmp'
            temporary.write_text(json.dumps({'url': url}), encoding='utf-8')
            temporary.replace(self.directory / 'ready.json')

    def start(self):
        if not self.directory:
            return
        if not (self.directory / 'heartbeat').is_file():
            raise ValueError('Missing graphical launcher session')

        def watch():
            while not self.finished.wait(1):
                try:
                    expired = time.time() - (self.directory / 'heartbeat').stat().st_mtime > 30
                    requested = (self.directory / 'stop').exists()
                except OSError:
                    expired, requested = True, True
                if expired or requested:
                    # Schedule the Runner's normal signal handler on its main
                    # thread, including Windows processes without a console.
                    _thread.interrupt_main(signal.SIGTERM)
                    return

        self.thread = threading.Thread(target=watch, daemon=True)
        self.thread.start()

    def close(self):
        self.finished.set()
        if self.thread:
            self.thread.join(timeout=2)
