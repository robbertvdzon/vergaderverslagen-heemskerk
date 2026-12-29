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
        self.start = self.enterContext(patch.object(self.win.processor, "start"))
        self.win.show()
        self.win.loaded(self.entries[1:], self.win.revision, self.win.month, self.win.last)
        self.qt.processEvents()

    def test_classic_layout_and_pro_heads(self):
        self.win.resize(800, 645)
        self.win.entries[2]["title"] = "Raadsinformatiebijeenkomst Veiligheid en openbare orde"
        self.win.pick(2)
        self.qt.processEvents()
        logo = self.win.findChild(gui.W.QLabel, "logo")
        self.assertFalse(logo.pixmap().isNull())
        self.assertGreater(logo.x(), self.win.month_label.x())
        panel = self.win.details.itemAt(0).widget()
        title = panel.findChild(gui.W.QLabel, "meeting")
        self.assertEqual(title.accessibleName(), self.win.entries[2]["title"])
        self.assertGreater(panel.y(), self.win.cells[34].geometry().bottom())
        self.assertEqual(self.win.cells[6].geometry().right(), panel.geometry().right())
        self.assertLess(self.win.latest.y(), self.win.month_label.y())
        self.assertEqual(self.win.year_label.font(), self.win.month_label.font())
        self.assertFalse(self.win.year_label.font().italic())
        for widget in (title, self.win.month_label, self.win.year_label):
            info = widget.fontInfo()
            self.assertEqual((info.family(), info.styleName()), gui.heading_face())
            self.assertEqual(widget.font().capitalization(), gui.G.QFont.AllUppercase)

    def test_prefer_installed_pro_face(self):
        with patch.object(gui.G.QFontDatabase, "families", return_value=["Trade Gothic Next LT Pro"]), \
             patch.object(gui.G.QFontDatabase, "styles", return_value=["Regular", "Heavy Condensed Italic", "Heavy Condensed"]):
            self.assertEqual(gui.heading_face.__wrapped__(), ("Trade Gothic Next LT Pro", "Heavy Condensed"))

    def test_name_and_return_to_current_month(self):
        self.assertEqual(self.win.windowTitle(), "Vergaderverslagen Heemskerk")
        self.assertFalse(self.win.current_btn.isVisible())
        self.win.latest.click()
        self.assertTrue(self.win.current_btn.isVisible())
        self.assertEqual(self.win.current_btn.text(), "Naar deze maand")
        self.win.current_btn.click()
        self.assertEqual(self.win.month, date(2026, 12, 1))
        self.assertFalse(self.win.current_btn.isVisible())
        self.assertFalse(self.win.newer.isEnabled())
        self.win.older.click()
        previous = self.win.revision
        gui.datetime.now.return_value = datetime(2027, 1, 2)
        self.win.current_btn.click()
        self.win.loaded([], previous, date(2026, 11, 1), date(2026, 11, 30))
        self.assertEqual(self.win.month, date(2027, 1, 1))
        self.assertEqual(self.win.last, date(2027, 1, 2))
        self.assertFalse(self.win.current_btn.isVisible())
        self.start.assert_not_called()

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

    def test_manual_only_even_with_old_preference(self):
        (gui.app.DATA / ".automatisch").touch()
        second = gui.Window()
        self.addCleanup(second.close)
        second.loaded(self.entries[1:], second.revision, second.month, second.last)
        with patch.object(second, "process") as process:
            second.received(2, True)
            second.model_selected(gui.app.modelkeuze.Choice("fast", "Advies"))
            second.signed_in = True
            second.received(3, True)
            second.timer.timeout.emit()
            process.assert_not_called()
        self.assertEqual(second.findChildren(gui.W.QCheckBox), [second.use_online])
        self.assertFalse(second.use_online.isChecked())
        self.assertFalse(second.use_online.isEnabled())
        self.assertTrue(second.current_btn.isHidden())
        self.assertTrue(second.settings.isAncestorOf(second.refresh_btn))

    def test_refresh_visible_month_only(self):
        self.win.submit.reset_mock()
        self.win.older.click()
        self.win.submit.assert_called_once()
        with patch.object(gui.app, "calendar", return_value=self.entries[:1]) as calendar:
            load, callback = self.win.submit.call_args.args
            callback(load())
            calendar.assert_called_once_with(date(2026, 11, 30), date(2026, 11, 1))
        self.assertTrue(self.win.refresh_btn.isEnabled())
        self.win.refresh_btn.click()
        self.assertFalse(self.win.refresh_btn.isEnabled())
        self.assertEqual(self.win.selected, 1)
        self.start.assert_not_called()

    def test_wait_for_model_then_resume(self):
        self.win.resume_mid = 2
        self.win.set_login(True)
        self.assertTrue(self.win.selecting)
        self.win.process(3)
        self.assertFalse(self.win.busy)
        self.win.model_selected(gui.app.modelkeuze.Choice("fast", "Advies"))
        self.assertEqual(self.win.active, 2)
        self.start.assert_called_once_with(2, "fast")
        self.win.busy = False

    def test_stop_active_meeting_from_another_month(self):
        self.win.signed_in = True
        self.win.process(2)
        self.win.older.click()
        self.win.processor.update.emit("Transcriptie", "0:10:00 van 1:00:00", 16)
        self.assertIn("Raad", self.win.task_title.text())
        self.assertEqual(self.win.task_bar.value(), 16)
        self.assertTrue(self.win.stop_btn.isVisible())
        with patch.object(self.win.processor, "stop") as stop:
            self.win.stop_btn.click()
            stop.assert_called_once()
        self.assertIn("stoppen", self.win.task_text.text())
        self.assertFalse(self.win.stop_btn.isEnabled())
        self.win.processor.done.emit("stopped")
        self.assertFalse(self.win.busy)
        self.assertFalse(self.win.task_panel.isVisible())
        self.assertEqual(json.loads(self.win.pause_file.read_text()), [2])
        self.win.process(3)
        self.assertEqual(self.win.active, 3)
        self.win.finished(False)
        self.assertEqual(json.loads(self.win.pause_file.read_text()), [2])
        self.start.reset_mock()
        self.win.received(2, True)
        self.start.assert_not_called()
        self.win.process(2)
        self.start.assert_called_once()
        self.win.finished(False)
        self.assertEqual(json.loads(self.win.pause_file.read_text()), [])

    def test_worker_failure(self):
        self.win.signed_in = True
        self.win.process(2)
        self.win.processor.done.emit(RuntimeError("Gestopt door macOS"))
        self.assertFalse(self.win.busy)
        self.assertIn("Gestopt door macOS", self.win.info.text())
        self.assertIn(2, self.win.paused)
        self.assertTrue(self.win.isVisible())

    def test_calendar_labels(self):
        for number, name, code in (
            (14377, "Raadsvergadering Begrotingsraad", "RAAD"),
            (14379, "Commissie Bestuur, Financiën en Economische zaken", "BFE"),
            (14380, "Commissie Mens, Maatschappij en Welzijn", "MMW"),
            (14381, "Commissie Ruimte, Wonen en Klimaat", "RWK"),
        ):
            self.assertEqual(gui.calendar_label(dict(title="Andere titel", category_id=number)), code)
            self.assertEqual(gui.calendar_label(dict(title=name)), code)
        self.assertEqual(gui.calendar_label(dict(title="Training leden auditcommissie", category_id=14383)), "Training")
        self.assertEqual(gui.calendar_label(dict(title="Werkbezoek", category_id=99999)), "Werkbezoek")
        self.win.latest.click()
        cell = next(c for c in self.win.cells if c.day == date(2026, 11, 10))
        self.assertIn("RAAD", cell.toolTip())
        self.assertIn("Begrotingsraad", cell.accessibleName())

    def test_types(self):
        self.assertEqual(gui.meeting_type("Commissie Ruimte"), "Commissie")
        self.assertEqual(gui.meeting_type("Raadsvergadering Begrotingsraad"), "Raadsvergadering")
        self.assertEqual(gui.meeting_type("Fractievergaderingen"), "Fractievergadering")
        self.assertEqual(gui.meeting_type("Raadsinformatiebijeenkomst IJmond"), "Raadsinformatie")
        self.assertEqual(gui.meeting_type("Onbekend"), "Vergadering")

    def test_catalog_failure(self):
        self.win.set_login(True)
        self.win.model_selected(TimeoutError())
        self.assertIsNone(self.win.choice.model)
        self.assertFalse(self.win.selecting)
        self.assertTrue(self.win.model_btn.isEnabled())

    def test_check_update_and_open_download(self):
        self.win.checked_updates(RuntimeError())
        self.assertFalse(self.win.update_btn.isVisible())
        self.win.checked_updates(gui.updates.Release("1.10.0", 999))
        self.assertTrue(self.win.update_btn.isVisible())
        with patch.object(gui.G.QDesktopServices, "openUrl", return_value=True) as browser:
            def download():
                dialog = self.qt.activeModalWidget()
                next(b for b in dialog.buttons() if b.text() == "Download en sluit app").click()
            gui.C.QTimer.singleShot(20, download)
            self.win.update_btn.click()
            self.assertEqual(browser.call_args.args[0].toString(), self.win.release.download)
            self.assertFalse(self.win.isVisible())

    def test_copy_only_the_post(self):
        folder = gui.work_folder(gui.app.DATA, 1)
        folder.mkdir(parents=True)
        (folder / "1-samenvatting.md").write_text("Kort\n## Voor sociale media\nWij delen een terugblik.")
        self.win.latest.click()
        with patch.object(gui.W.QApplication, "clipboard") as clipboard:
            panel = self.win.details.itemAt(0).widget()
            next(b for b in panel.findChildren(gui.W.QPushButton) if b.text() == "Kopieer socialmediabericht").click()
            clipboard.return_value.setText.assert_called_once_with("Wij delen een terugblik.")

    def test_prompt_before_upload(self):
        self.win.busy = True
        try:
            with patch.object(self.win.processor.child, "write") as send:
                for text, expected in (("Lokaal verwerken", b"local\n"), ("Online verwerken", b"online\n")):
                    def choose():
                        dialog = self.qt.activeModalWidget()
                        next(b for b in dialog.buttons() if b.text() == text).click()
                    gui.C.QTimer.singleShot(20, choose)
                    self.win.confirm_upload([123, 0.01, 0.02])
                    send.assert_called_with(expected)
        finally:
            self.win.busy = False
