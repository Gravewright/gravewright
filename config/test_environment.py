import importlib
from contextlib import chdir
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from config.environment import BASE_DIR, env_bool, env_path, load_environment


class EnvironmentTests(unittest.TestCase):
    def test_dotenv_uses_project_root_instead_of_user_data_or_working_directory(self):
        with tempfile.TemporaryDirectory() as temporary, patch.dict(os.environ, clear=True):
            work = Path(temporary)
            root = work / 'project'
            user = work / 'profile'
            data = user / 'Gravewright/data'
            root.mkdir()
            data.mkdir(parents=True)
            (root / '.env').write_text('APP_NAME=Project\n')
            (data / '.env').write_text('APP_NAME=User\nUSER_ONLY=ignored\n')
            (work / '.env').write_text('APP_NAME=Working directory\nCWD_ONLY=ignored\n')
            os.environ['LOCALAPPDATA'] = str(user)
            with chdir(work):
                load_environment(root)
            self.assertEqual(os.environ['APP_NAME'], 'Project')
            self.assertNotIn('USER_ONLY', os.environ)
            self.assertNotIn('CWD_ONLY', os.environ)

    def test_dotenv_priority_and_literal_secrets(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {'PORT': '9000'}, clear=True):
            root = Path(directory)
            (root / '.env').write_text('PORT=3000\nSECRET="literal-${PORT}-#-value"\n')
            load_environment(root)
            self.assertEqual(os.environ['PORT'], '9000')
            self.assertEqual(os.environ['SECRET'], 'literal-${PORT}-#-value')

    def test_paths_are_project_relative(self):
        with patch.dict(os.environ, {'GRAVEWRIGHT_DATABASE': 'data/custom.sqlite3'}):
            self.assertEqual(env_path('GRAVEWRIGHT_DATABASE', ''), BASE_DIR / 'data/custom.sqlite3')

    def test_booleans(self):
        for value, expected in [('true', True), (' ON ', True), ('false', False), ('0', False)]:
            with self.subTest(value=value), patch.dict(os.environ, {'TEST_BOOL': value}):
                self.assertEqual(env_bool('TEST_BOOL'), expected)
        with patch.dict(os.environ, {'TEST_BOOL': 'typo'}):
            with self.assertRaises(ValueError):
                env_bool('TEST_BOOL')

    def test_any_address_is_accepted_and_old_network_lines_change_nothing(self):
        # Reload settings with a controlled environment; never change the local .env.
        import config.settings as settings
        try:
            with patch.dict(os.environ, {
                'GRAVEWRIGHT_PUBLIC_ORIGIN': 'https://vtt.example.org:8443',
                'DJANGO_DEBUG': 'true', 'DJANGO_SECURE_COOKIES': 'true',
                'DJANGO_ALLOWED_HOSTS': 'localhost', 'GRAVEWRIGHT_ALLOW_TUNNELS': 'false',
                'GRAVEWRIGHT_HOST': '127.0.0.1',
            }):
                importlib.reload(settings)
                self.assertEqual(settings.ALLOWED_HOSTS, ['*'])
                self.assertEqual(settings.CSRF_TRUSTED_ORIGINS, [])
                self.assertEqual(settings.GRAVEWRIGHT_LISTEN_ADDRESS, '0.0.0.0')
                # Secure is set per HTTPS response, so LAN HTTP and a tunnel work together.
                self.assertFalse(settings.SESSION_COOKIE_SECURE)
                self.assertEqual(settings.SECURE_HSTS_SECONDS, 0)
        finally:
            importlib.reload(settings)

    def test_default_extension_folders(self):
        """The shipped Django folder is importable; a configured folder must exist."""
        import config.settings as settings
        original = list(sys.path)
        try:
            importlib.reload(settings)
            self.assertEqual(settings.GRAVEWRIGHT_API_MODULES_ROOT, BASE_DIR / 'extensions/api')
            self.assertEqual(settings.GRAVEWRIGHT_DJANGO_MODULES_ROOT, BASE_DIR / 'extensions/django')
            self.assertIn(str(BASE_DIR / 'extensions/django'), sys.path)
            with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {
                'GRAVEWRIGHT_DJANGO_MODULES_ROOT': directory,
            }):
                importlib.reload(settings)
                self.assertEqual(settings.GRAVEWRIGHT_DJANGO_MODULES_ROOT, Path(directory).resolve())
                self.assertIn(str(Path(directory).resolve()), sys.path)
            with patch.dict(os.environ, {'GRAVEWRIGHT_API_MODULES_ROOT': 'extensions/absent'}):
                with self.assertRaises(ValueError):
                    importlib.reload(settings)
        finally:
            sys.path[:] = original
            importlib.reload(settings)

    def test_launcher_listens_on_every_interface_at_the_configured_port(self):
        from main import main
        # On Windows without UTF-8 mode the launcher re-executes itself; replacing
        # the test process would start a real server and end the whole suite.
        with patch('os.execv'), patch.dict(os.environ, {'DJANGO_SETTINGS_MODULE': 'config.settings',
                                                       'GRAVEWRIGHT_HOST': '127.0.0.1'}), patch(
            'django.core.management.execute_from_command_line'
        ) as execute, patch('sys.argv', ['main.py', '--dev', '--noreload']), patch(
            'django.conf.settings.GRAVEWRIGHT_PORT', 3123
        ):
            main()
            # A leftover GRAVEWRIGHT_HOST in an old environment changes nothing.
            execute.assert_called_once_with(['main.py', 'runserver', '0.0.0.0:3123', '--noreload'])
