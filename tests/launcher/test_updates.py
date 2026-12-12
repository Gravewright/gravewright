"""GUI-only source updates preserve binaries and recover code and data."""
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.update_supervisor import Supervisor, read


class DesktopUpdateTests(unittest.TestCase):
    def test_gui_update_and_failed_restart_preserve_native_executable_and_user_data(self):
        for failure in (False, True):
            with self.subTest(failure=failure), tempfile.TemporaryDirectory(dir=ROOT / 'data') as directory:
                work = Path(directory)
                origin, candidate = work / 'Mesa ç', work / 'candidate'
                origin.mkdir()
                candidate.mkdir()
                (origin / 'Gravewright.exe').write_bytes(b'original native executable')
                (origin / '.env').write_text('private configuration')
                (origin / 'Gravewright Runner.sh').write_text('legacy startup')
                (origin / 'Install Linux.sh').write_text('legacy installer')
                for root, version in ((origin, '1.0.0'), (candidate, '2.0.0')):
                    (root / 'pyproject.toml').write_text(f'[project]\nversion = "{version}"\n')
                    (root / 'scripts/launcher').mkdir(parents=True)
                    for name in ('launcher/bootstrap.py', 'launcher/core.py', 'launcher/recovery.py', 'gravewright_runner.py'):
                        (root / 'scripts' / name).write_text(version)
                database = origin / 'data/db.sqlite3'
                database.parent.mkdir()
                with closing(sqlite3.connect(database)) as connection, connection:
                    connection.execute('CREATE TABLE fixture(value TEXT)')
                    connection.execute('INSERT INTO fixture VALUES (?)', ('campaign',))
                with patch.dict(os.environ, {'DJANGO_SETTINGS_MODULE': 'config.runner',
                                             'GRAVEWRIGHT_RUNNER_DATA': str(database.parent),
                                             'GW_UV': 'fixture-uv'}, clear=True):
                    supervisor = Supervisor(origin, origin / 'data/updates', database,
                                            origin / 'data/media', '127.0.0.1', 3000)
                ready_calls = []
                def ready():
                    ready_calls.append(True)
                    if failure and len(ready_calls) == 1:
                        raise RuntimeError('Intentional startup failure')
                with patch.dict(os.environ, {'GW_UV': 'fixture-uv'}), \
                        patch('scripts.update_supervisor.download'), \
                        patch('scripts.update_supervisor.extract', return_value=candidate), \
                        patch.object(supervisor, 'command') as commands, \
                        patch.object(supervisor, 'start'), patch.object(supervisor, 'stop'), \
                        patch.object(supervisor, 'ready', side_effect=ready):
                    supervisor.apply({'version': '2.0.0', 'artifact': {'size': 1}, 'keep_old': False})
                self.assertEqual(read(supervisor.state / 'progress.json')['stage'],
                                 'rolled_back' if failure else 'complete',
                                 (supervisor.state / 'update.log').read_text()
                                 if (supervisor.state / 'update.log').exists() else '')
                self.assertEqual((origin / 'Gravewright.exe').read_bytes(), b'original native executable')
                self.assertEqual((origin / '.env').read_text(), 'private configuration')
                with closing(sqlite3.connect(database)) as connection:
                    self.assertEqual(connection.execute('SELECT value FROM fixture').fetchone(), ('campaign',))
                self.assertEqual((origin / 'scripts/launcher/core.py').read_text(), '1.0.0' if failure else '2.0.0')
                self.assertEqual((origin / 'Gravewright Runner.sh').exists(), failure)
                self.assertEqual((origin / 'Install Linux.sh').exists(), failure)
                self.assertFalse((origin / 'data/.runner-launchers').exists())
                self.assertFalse(any('create_runner.py' in str(call) for call in commands.call_args_list))


if __name__ == '__main__':
    unittest.main()
