"""Graphical entrypoint, also frozen by the native GitHub Actions builds."""
import argparse
from pathlib import Path
import sys

if not getattr(sys, 'frozen', False):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.launcher.core import project_root
from scripts.runtime_storage import configure_runtime_storage


def main():
    parser = argparse.ArgumentParser(description='Gravewright graphical launcher')
    parser.add_argument('--project', type=Path, help='Extracted installation folder')
    parser.add_argument('--smoke-test', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--smoke-output', type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    import tkinter as tk
    root = None
    try:
        project = project_root(args.project)
        configure_runtime_storage(project)
        root = tk.Tk()
        from scripts.launcher.ui import Window
        window = Window(root, project)
        if args.smoke_test:
            def finish():
                if args.smoke_output:
                    args.smoke_output.write_text('Gravewright launcher UI ready\n', encoding='utf-8')
                window.request_close()
            root.after(800, finish)
        root.mainloop()
        return 0
    except Exception as error:
        if args.smoke_test:
            raise
        # This is the launcher's own error view, not a native confirmation or
        # an application dialog. It also covers read-only extraction folders.
        if root is None:
            root = tk.Tk()
        for widget in root.winfo_children():
            widget.destroy()
        root.title('Gravewright Launcher')
        tk.Label(root, text=str(error), wraplength=600, padx=24, pady=24).pack()
        tk.Button(root, text='Close / Fechar / Cerrar', command=root.destroy).pack(pady=16)
        root.mainloop()
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
