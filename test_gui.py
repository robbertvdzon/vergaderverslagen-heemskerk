import json
import os
import tempfile
import unittest
from datetime import datetime, date
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import gui


class AgendaTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt = gui.W.QApplication.instance() or gui.W.QApplication([])
        cls.qt.setStyle("Fusion")
        cls.qt.setStyleSheet(gui.STYLE)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.enterContext(patch.object(gui.app, "DATA", root))
        self.enterContext(patch.object(gui.Window, "submit"))
        clock = self.enterContext(patch.object(gui, "datetime"))
        clock.now.return_value = datetime(2026, 12, 24)
        self.entries = [
            dict(mid=1, title="Begrotingsraad", day="2026-11-10", time="16:00"),
            dict(mid=2, title="Raad", day="2026-12-10", time="20:00"),
            dict(mid=3, title="Commissie", day="2026-12-10", time="19:00"),
        ]
        (root / ".kalender.json").write_text(json.dumps(self.entries))
        directory = root / "1"
        directory.mkdir()
        self.paths = [directory / f"1-{key}.pdf" for key in gui.DOCUMENTS]
        for path in self.paths:
            path.write_bytes(b"%PDF")
        self.win = gui.Window()
        self.addCleanup(self.win.close)
        self.addCleanup(gui.logging.getLogger().removeHandler, self.win.logger)
        self.win.show()
        self.win.loaded(self.entries[1:], self.win.revision, self.win.month, self.win.last)
        self.qt.processEvents()

    def test_calendar(self):
        self.assertEqual(self.win.month, date(2026, 12, 1))
        self.assertFalse(self.win.newer.isEnabled())
        self.assertEqual(len([c for c in self.win.cells if c.isVisible()]), 35)
        cell = next(c for c in self.win.cells if c.day == date(2026, 12, 10))
        cell.click()
        self.assertEqual(self.win.selected, 3)
        panel = self.win.details.itemAt(0).widget()
        slots = panel.findChildren(gui.W.QPushButton, "slot")
        self.assertEqual(len(slots), 2)
        slots[1].click()
        self.assertEqual(self.win.selected, 2)
        old_revision = self.win.revision
        self.win.older.click()
        self.win.loaded([], old_revision, date(2026, 12, 1), self.win.today)
        self.assertEqual(self.win.month, date(2026, 11, 1))
        self.assertEqual(self.win.selected, 1)
        self.assertIn(2, self.win.entries)
        self.assertEqual(len([c for c in self.win.cells if c.isVisible()]), 42)
        self.win.newer.click()
        self.assertEqual(self.win.month, date(2026, 12, 1))

    def test_pdf_links(self):
        self.assertTrue(self.win.latest.isVisible())
        self.win.latest.click()
        self.assertEqual(self.win.month, date(2026, 11, 1))
        panel = self.win.details.itemAt(0).widget()
        with patch.object(gui, "open_path") as opened:
            for btn in panel.findChildren(gui.W.QPushButton, "link"):
                btn.click()
            panel.findChild(gui.W.QPushButton, "map").click()
            self.assertEqual([c.args[0] for c in opened.call_args_list],
                             self.paths + [self.paths[0].parent])

    def test_recent_jobs_while_viewing_old_month(self):
        self.win.older.click()
        self.win.signed_in = True
        self.win.auto.setChecked(True)
        with patch.object(self.win, "process") as process:
            self.win.received(2, True)
            process.assert_called_once_with(2)

    def test_wait_for_model_then_resume(self):
        self.win.resume_mid = 2
        self.win.set_login(True)
        self.assertTrue(self.win.selecting)
        self.win.process(3)
        self.assertFalse(self.win.busy)
        self.win.model_selected(gui.app.modelkeuze.Choice("fast", "Advies"))
        self.assertEqual(self.win.active, 2)
        with patch.object(gui.app, "process") as process:
            self.win.submit.call_args.args[0]()
            process.assert_called_once_with(2, "fast")
        self.win.busy = False

    def test_catalog_failure(self):
        self.win.set_login(True)
        self.win.model_selected(TimeoutError())
        self.assertIsNone(self.win.choice.model)
        self.assertFalse(self.win.selecting)
        self.assertTrue(self.win.model_btn.isEnabled())
