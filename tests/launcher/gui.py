"""Exercise the native window with synthetic data and all supported languages."""
import os
from pathlib import Path
import sys
import tempfile
import tkinter as tk
from tkinter import ttk

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.launcher.ui import Window


def main():
    with tempfile.TemporaryDirectory(dir=ROOT / 'data', prefix='launcher-ui-') as directory:
        project = Path(directory)
        os.environ['GRAVEWRIGHT_RUNNER_ROOT'] = str(project / 'data/runner')
        (project / 'manage.py').touch()
        (project / 'pyproject.toml').write_text('[project]\n')
        root = tk.Tk()
        window = Window(root, project)
        try:
            for language in ('en', 'pt-BR', 'es'):
                window.settings['language'] = language
                window.refresh()
                root.geometry('620x560')
                root.update()
                assert window.open.instate(['disabled'])
                window.show_settings()
                root.update()
                assert root.grab_current() is window.panel
                children = window.panel.winfo_children()
                port = next(child for child in children if type(child) is ttk.Entry)
                save = next(child for child in children if isinstance(child, ttk.Button))
                port.delete(0, 'end')
                port.insert(0, '70000')
                save.invoke()
                assert window.panel is not None, 'Invalid port was accepted'
                port.delete(0, 'end')
                port.insert(0, '3001')
                save.invoke()
                root.update()
                assert window.panel is None
                assert window.settings['port'] == 3001
                assert root.grab_current() is None
                for button in (window.primary, window.check, window.repair, window.logs):
                    assert button.winfo_width() >= button.winfo_reqwidth()
                for index in range(510):
                    window.append(f'{index}: Long diagnostic message /Gravewright São Paulo/installation/data/')
                assert int(window.details.index('end-1c').split('.')[0]) <= 500
            for attempt in range(20):
                window.show_settings()
                root.update()
                assert root.grab_current() is window.panel, attempt
                window.dismiss()
                root.update()
        finally:
            window.request_close()
    print('Native launcher UI, settings, translations and small-window checks passed.')


if __name__ == '__main__':
    main()
