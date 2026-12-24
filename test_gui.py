import json
import os
import tempfile
import unittest
from datetime import datetime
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
        self.paths = [directory / f"1-{key}.pdf" for key in (*gui.DOCUMENTS, "verslag-PRO")]
        for path in self.paths:
            path.write_bytes(b"%PDF")
        self.win = gui.Window()
        self.addCleanup(self.win.close)
        self.addCleanup(gui.logging.getLogger().removeHandler, self.win.logger)
        self.win.show()
        self.win.loaded(self.entries[1:])
        self.qt.processEvents()

    def rows(self):
        layout = self.win.scroll.widget().layout()
        return [layout.itemAt(i).widget() for i in range(layout.count()-1)]

    def test_calendar(self):
        self.assertEqual(len(self.rows()), 1)
        self.win.all_days.click()
        self.qt.processEvents()
        rows = self.rows()
        self.assertEqual(len(rows), 31)
        self.assertEqual(rows[0].layout().itemAt(0).widget().text(), "do  24 dec 2026")
        self.assertEqual([i for i, r in enumerate(rows) if r.objectName() == "week"], [4, 11, 18, 25])
        self.assertEqual([w.text() for w in rows[14].findChildren(gui.W.QLabel)
                          if w.objectName() == "name"], ["Raad", "Commissie"])
        bar = self.win.scroll.verticalScrollBar()
        bar.setValue(170)
        self.win.older.click()
        self.win.loaded(self.entries)
        self.qt.processEvents()
        self.assertEqual(bar.value(), 170)
        self.assertEqual(len(self.rows()), 62)
        self.assertEqual(self.win.months, 2)

    def test_pdf_links(self):
        self.assertTrue(self.win.latest.isVisible())
        self.win.older.click()
        self.qt.processEvents()
        self.assertEqual(len(self.rows()), 2)
        self.assertFalse(any(btn.objectName() == "link" for btn in self.rows()[1].findChildren(gui.W.QPushButton)))
        with patch.object(gui, "open_path") as opened:
            for btn in self.win.latest.findChildren(gui.W.QPushButton):
                if btn.objectName() == "link":
                    btn.click()
            self.assertEqual([c.args[0] for c in opened.call_args_list],
                             self.paths + [self.paths[0].parent])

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
