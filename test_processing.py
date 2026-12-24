"""Controleer echte procesisolatie en annuleren zonder een opname of account."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtCore as C, QtWidgets as W
from processing import Processing


class ProcessTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt = W.QApplication.instance() or W.QApplication([])

    def test_isolated_worker(self):
        with tempfile.TemporaryDirectory() as work:
            runner = Path(work) / "job.py"
            runner.write_text('''import os, sys, time
assert os.getsid(0) == os.getpid()
assert os.environ["OPENBLAS_NUM_THREADS"] == "1"
if sys.argv[2] == "1":
    print('VOORTGANG ["Transcriptie", "Test", 45]', flush=True)
    time.sleep(20)
elif sys.argv[2] == "2":
    sys.exit(5)
''')
            process = Processing(None)
            loop = C.QEventLoop()
            done = []
            updates = []

            def update(*values):
                updates.append(values)
                process.stop()

            process.update.connect(update)
            process.done.connect(done.append)
            process.done.connect(loop.quit)
            timer = C.QTimer()
            timer.setSingleShot(True)
            timer.timeout.connect(loop.quit)
            with patch.object(sys, "argv", [str(runner)]):
                for mid in (1, 2, 3):
                    process.start(mid, "fast")
                    timer.start(8000)
                    loop.exec()
                    timer.stop()
                    self.assertEqual(len(done), mid)
                    self.assertIsNone(process.temp)
            self.assertEqual(updates, [("Transcriptie", "Test", 45)])
            self.assertEqual(done[0], "stopped")
            self.assertIsInstance(done[1], RuntimeError)
            self.assertEqual(done[2], "finished")

    def test_group_disappears_during_cleanup(self):
        # A terminated process group on macOS may still exist with no
        # signalable members. The final killpg must not swallow done.
        process = Processing(None)
        done = []
        process.done.connect(done.append)
        for error in (PermissionError, ProcessLookupError):
            with self.subTest(error=error):
                process.temp = tempfile.TemporaryDirectory()
                folder = Path(process.temp.name)
                (folder / "partial.wav").write_bytes(b"partial")
                process.group = 4567
                process.stopping = True
                process.kill_timer.start(100)
                with patch("processing.os.killpg", side_effect=error) as send:
                    process.finished(1, C.QProcess.CrashExit)
                    process.finished(1, C.QProcess.CrashExit)
                    send.assert_called_once()
                self.assertEqual(done, ["stopped"])
                self.assertFalse(folder.exists())
                self.assertFalse(process.kill_timer.isActive())
                self.assertEqual(process.group, 0)
                done.clear()

    def test_stop_falls_back_to_worker_and_allows_next_job(self):
        with tempfile.TemporaryDirectory() as work:
            runner = Path(work) / "job.py"
            runner.write_text('''import signal, sys, time
if sys.argv[2] == "1":
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    print('VOORTGANG ["Opname ophalen","Test",3]', flush=True)
    time.sleep(10)
''')
            process = Processing(None)
            loop = C.QEventLoop()
            done = []
            process.done.connect(done.append)
            process.done.connect(loop.quit)
            process.update.connect(lambda *_: process.stop())
            timer = C.QTimer()
            timer.setSingleShot(True)
            timer.timeout.connect(loop.quit)
            with patch.object(sys, "argv", [str(runner)]), \
                    patch("processing.os.killpg", side_effect=PermissionError):
                for mid in (1, 2):
                    process.start(mid, "fast")
                    timer.start(5000)
                    loop.exec()
                    timer.stop()
                    self.assertEqual(len(done), mid)
                    self.assertEqual(process.child.state(), C.QProcess.NotRunning)
                    self.assertIsNone(process.temp)
            self.assertEqual(done, ["stopped", "finished"])
