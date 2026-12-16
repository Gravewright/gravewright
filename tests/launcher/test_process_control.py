"""Windows process ownership preserves real errors and completed child results."""
import ctypes
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts import process_control


def windows_error(code):
    error = OSError(code, 'Windows job failure')
    error.winerror = code
    return error


class WindowsJobTests(unittest.TestCase):
    def setUp(self):
        self.api = SimpleNamespace(
            CreateJobObjectW=Mock(return_value=123),
            SetInformationJobObject=Mock(return_value=True),
            AssignProcessToJobObject=Mock(return_value=True),
            CloseHandle=Mock(return_value=True),
        )
        self.process = Mock(_handle=456)
        self.process.poll.return_value = None
        self.enterContext(patch.object(ctypes, 'WinDLL', return_value=self.api, create=True))
        self.last_error = self.enterContext(patch.object(ctypes, 'get_last_error', return_value=5, create=True))
        self.enterContext(patch.object(ctypes, 'WinError', side_effect=windows_error, create=True))

    def test_access_denied_after_confirmed_exit_preserves_result(self):
        for returncode in (0, 17):
            with self.subTest(returncode=returncode):
                self.api.CloseHandle.reset_mock()
                self.api.AssignProcessToJobObject.return_value = False
                self.process.poll.return_value = returncode
                self.process.returncode = returncode
                job = process_control.WindowsJob(self.process)
                self.assertIsNone(job.handle)
                self.assertEqual(self.process.returncode, returncode)
                job.close()
                self.api.CloseHandle.assert_called_once_with(123)

    def test_access_denied_for_live_process_still_fails(self):
        self.api.AssignProcessToJobObject.return_value = False
        with self.assertRaises(OSError) as raised:
            process_control.WindowsJob(self.process)
        self.assertEqual(raised.exception.winerror, 5)
        self.process.poll.assert_called_once_with()
        self.api.CloseHandle.assert_called_once_with(123)

    def test_configuration_failure_is_not_hidden_by_child_exit(self):
        self.api.SetInformationJobObject.return_value = False
        self.process.poll.return_value = 0
        with self.assertRaises(OSError) as raised:
            process_control.WindowsJob(self.process)
        self.assertEqual(raised.exception.winerror, 5)
        self.api.AssignProcessToJobObject.assert_not_called()
        self.process.poll.assert_not_called()
        self.api.CloseHandle.assert_called_once_with(123)

    def test_other_assignment_errors_are_not_hidden_by_child_exit(self):
        self.api.AssignProcessToJobObject.return_value = False
        self.last_error.return_value = 6
        self.process.poll.return_value = 0
        with self.assertRaises(OSError) as raised:
            process_control.WindowsJob(self.process)
        self.assertEqual(raised.exception.winerror, 6)
        self.process.poll.assert_not_called()
        self.api.CloseHandle.assert_called_once_with(123)

    def test_success_keeps_job_until_closed(self):
        job = process_control.WindowsJob(self.process)
        self.assertEqual(job.handle, 123)
        self.process.poll.assert_not_called()
        self.api.CloseHandle.assert_not_called()
        job.close()
        job.close()
        self.api.CloseHandle.assert_called_once_with(123)

    def test_spawn_terminates_live_child_when_assignment_fails(self):
        self.api.AssignProcessToJobObject.return_value = False
        with patch.object(process_control, 'os', SimpleNamespace(name='nt')), \
                patch.object(subprocess, 'CREATE_NEW_PROCESS_GROUP', 512, create=True), \
                patch.object(subprocess, 'Popen', return_value=self.process):
            with self.assertRaises(OSError):
                process_control.spawn(['fixture.exe'])
        self.process.kill.assert_called_once_with()
        self.process.wait.assert_called_once_with()
        self.api.CloseHandle.assert_called_once_with(123)


@unittest.skipUnless(os.name == 'nt', 'Requires the Windows job API')
class NativeWindowsJobTests(unittest.TestCase):
    def test_child_finishes_before_job_assignment(self):
        for returncode in (0, 17):
            with self.subTest(returncode=returncode), subprocess.Popen(
                    [sys.executable, '-c', f'raise SystemExit({returncode})']) as process:
                self.assertEqual(process.wait(timeout=10), returncode)
                job = process_control.WindowsJob(process)
                try:
                    self.assertEqual(process.returncode, returncode)
                finally:
                    job.close()


if __name__ == '__main__':
    unittest.main()
