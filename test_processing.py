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
