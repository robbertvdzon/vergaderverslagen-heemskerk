import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import app

DAY = date(2027, 1, 21)
VIDEO = dict(httpstreamer='http://wowza1.notubiz.nl/nbvod/_definst_',
             httpstreamname='Heemskerk/bestanden/Raad 1.mp4/playlist.m3u8')
EVENT = {'@attributes': dict(id=1575480, permission_group='public', confidential=0),
         'organisation': 2026, 'title': 'Commissie',
         'start_dates': {'start_date': {'@attributes': {'date': str(DAY)}}}}


class Tests(unittest.TestCase):
    def test_work_folder_after_rename(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(Path, "home", return_value=Path(tmp)):
            archive = Path(tmp) / "Gemeentevergaderingen"
            support = Path(tmp) / "Library/Application Support"
            self.assertEqual(app.work_folder(archive, 123),
                             support / "Vergaderverslagen Heemskerk/Werkbestanden/123")
            old = support / "Raadsmap/Werkbestanden/123"
            old.mkdir(parents=True)
            self.assertEqual(app.work_folder(archive, 123), old)

    def test_calendar(self):
        with patch.object(app, 'api', side_effect=[{'events': {'event': []}},
                                                   {'events': {'event': [EVENT]}}]) as api:
            self.assertEqual(list(app.meetings(DAY)), [(1575480, DAY)])
            self.assertIn('year=2027&month=1', api.call_args.args[0])

    def test_agenda_preserves_category(self):
        event = EVENT | {'@attributes': EVENT['@attributes'] | {'category_id': 14381}}
        with patch.object(app, 'api', return_value={'events': {'event': [event]}}):
            self.assertEqual(next(app.calendar(DAY, DAY))["category_id"], 14381)

    def test_private(self):
        for changes in [dict(confidential=1), dict(canceled=1), dict(permission_group='members')]:
            self.assertFalse(app.public({'organisation': 2026, '@attributes': EVENT['@attributes'] | changes}))

    def test_stream(self):
        self.assertIn('Raad%201', app.stream(VIDEO))
        with self.assertRaises(ValueError):
            app.stream(VIDEO | dict(httpstreamer='http://localhost'))

    def test_late_recording_and_restart(self):
        text = 'Het voorstel om het zwembad te renoveren is aangenomen.'
        with tempfile.TemporaryDirectory() as tmp, patch.object(app, 'DATA', Path(tmp)), patch.object(app, 'chatgpt', return_value='Zwembad akkoord'), \
                patch.object(app, 'api', return_value={'event': [EVENT]}) as api, \
                patch.object(app, 'transcribe', return_value=[(1, text)]) as transcribe:
            app.process(1575480)
            transcribe.assert_not_called()
            api.return_value = {'event': [EVENT | {'media': {'video': [VIDEO]}}]}
            app.process(1575480)
            app.process(1575480)
            transcribe.assert_called_once()
            self.assertIn('Zwembad akkoord', (app.work_folder(app.DATA, 1575480) / '1575480-samenvatting.md').read_text())
            self.assertIn('Zwembad akkoord', (app.work_folder(app.DATA, 1575480) / '1575480-verslag-PRO.md').read_text())
            self.assertIn(text, (app.work_folder(app.DATA, 1575480) / '1575480-transcript.txt').read_text())

    def test_retry_after_login_failure(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(app, 'DATA', Path(tmp)), \
                patch.object(app, 'api') as api, patch.object(app, 'chatgpt', side_effect=[RuntimeError, 'Kort', 'Lang']):
            (app.DATA / '42').mkdir()
            (app.DATA / '42' / '42-transcript.txt').write_text('Voorbeeld')
            with self.assertRaises(RuntimeError):
                app.process(42)
            self.assertFalse((app.work_folder(app.DATA, 42) / '42-samenvatting.md').exists())
            self.assertTrue(app.process(42))
            api.assert_not_called()

    def test_long_meeting(self):
        with patch.object(app, 'chatgpt', side_effect=['eerste', 'tweede']) as chat:
            text = 'Deel 2\n' + 'x' * 80000 + '\n' + 'y' * 20000
            self.assertEqual(app.source_for_reports(text), 'eerste\n\ntweede')
            chat.assert_called_with('Deel 2\n' + 'y' * 20000, app.NOTES)

    def test_report_retry_preserves_summary_and_uses_transcript(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(app, 'DATA', Path(tmp)), \
                patch.object(app, 'api') as api, \
                patch.object(app, 'chatgpt', side_effect=['Kort', RuntimeError, 'Uitgebreid']) as chat:
            (app.DATA / '42').mkdir()
            (app.DATA / '42' / '42-transcript.txt').write_text('Originele bron')
            with self.assertRaises(RuntimeError):
                app.process(42)
            brief = app.work_folder(app.DATA, 42) / '42-samenvatting.md'
            first = brief.read_bytes()
            self.assertTrue(app.process(42))
            self.assertFalse(app.process(42))
            self.assertEqual(brief.read_bytes(), first)
            self.assertEqual(chat.call_count, 3)
            chat.assert_called_with('Originele bron', app.REPORT)
            api.assert_not_called()

    def test_missing_summary_only(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(app, 'DATA', Path(tmp)), \
                patch.object(app, 'chatgpt', return_value='Kort') as chat:
            (app.DATA / '42').mkdir()
            (app.DATA / '42' / '42-transcript.txt').write_text('Bron')
            report = app.work_folder(app.DATA, 42) / '42-verslag-PRO.md'
            report.parent.mkdir(parents=True)
            report.write_text('Bestaand verslag')
            self.assertTrue(app.process(42))
            self.assertEqual(report.read_text(), 'Bestaand verslag')
            chat.assert_called_once_with('Bron', app.SHORT)

    def test_calendar_boundary_and_duplicate(self):
        older = EVENT | {'start_dates': {'start_date': {'@attributes': {'date': '2027-01-06'}}}}
        with patch.object(app, 'api', return_value={'events': {'event': [older, EVENT, EVENT]}}):
            self.assertEqual(len(list(app.calendar(DAY, date(2027, 1, 7)))), 1)

    def test_import_only_known_files_without_overwriting(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp)
            dest = src / 'nieuw'
            (src / '1-transcript.txt').write_text('tekst')
            (src / '1-verslag-PRO.pdf').write_bytes(b'%PDF')
            (src / 'audio.wav').write_bytes(b'audio')
            app.import_previous(src, dest)
            (src / '1-transcript.txt').write_text('later gewijzigd')
            app.import_previous(src, dest)
            self.assertEqual((app.work_folder(dest, 1)/'1-transcript.txt').read_text(), 'tekst')
            self.assertEqual(set(app.pdfs(dest, 1)), {'verslag-PRO'})
            self.assertFalse((dest/'1'/'audio.wav').exists())

    def test_restore_missing_pdfs_offline(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(app, 'DATA', Path(tmp)), \
                patch.object(app, 'chatgpt') as chat, patch.object(app, 'api') as api:
            path = app.DATA / '42'
            path.mkdir()
            (path/'42-transcript.txt').write_text('Titel\n[00:00:01] Welkom & hallo <iedereen>')
            (path/'42-verslag-PRO.md').write_text('Titel\n## Test\n| Nummer | Uitslag |\n|---|---|\n|1|Akkoord|')
            (path/'42-samenvatting.md').write_text('Titel\n**Kern**')
            self.assertTrue(app.process(42))
            self.assertFalse(app.process(42))
            self.assertEqual(set(app.pdfs(app.DATA, 42)), set(app.DOCUMENTS))
            for file in app.pdfs(app.DATA, 42).values():
                self.assertTrue(file.read_bytes().startswith(b'%PDF'))
            chat.assert_not_called()
            api.assert_not_called()


    def test_move_old_files_preserves_existing_pdfs_and_sources(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(app, "DATA", Path(tmp)):
            directory = app.DATA / "42"
            directory.mkdir()
            for key in app.DOCUMENTS:
                (directory / f"42-{key}.pdf").write_bytes(b"%PDF original")
            previous = ["42-transcript.txt", "42-samenvatting.md", "42-verslag.md",
                        "42-verslag-PRO.md", "42-verslag.pdf"]
            for name in previous:
                (directory / name).write_bytes(name.encode())
            app.migrate_archive(app.DATA)
            app.migrate_archive(app.DATA)
            self.assertFalse(app.process(42))
            self.assertEqual(sorted(p.name for p in directory.iterdir()),
                             ["42-samenvatting.pdf", "42-transcript.pdf", "42-verslag-PRO.pdf"])
            for p in directory.iterdir():
                self.assertEqual(p.read_bytes(), b"%PDF original")
            for name in previous:
                self.assertEqual((app.work_folder(app.DATA, 42)/name).read_bytes(), name.encode())

    def test_old_report_does_not_count_as_pro(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(app, "DATA", Path(tmp)), \
                patch.object(app, "chatgpt", return_value="Bijdragen PRO") as chat:
            directory = app.DATA / "42"
            directory.mkdir()
            (directory/"42-transcript.txt").write_text("Bron")
            (directory/"42-verslag.pdf").write_bytes(b"%PDF algemeen")
            (directory/"42-samenvatting.pdf").write_bytes(b"%PDF kort")
            self.assertTrue(app.process(42))
            chat.assert_called_once_with("Bron", app.REPORT)
            self.assertTrue((directory/"42-verslag-PRO.pdf").exists())
            self.assertFalse((directory/"42-verslag.pdf").exists())

    def test_recover_audio_only_for_same_source(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(app, "DATA", Path(tmp)), \
                patch.object(app, "recording", return_value=(EVENT, [VIDEO])), \
                patch.object(app, "recognize", return_value=[(1, "Welkom")]) as recognize, \
                patch.object(app, "transcribe") as download, \
                patch.object(app, "chatgpt", return_value="Test"):
            directory = app.work_folder(app.DATA, 42)
            directory.mkdir(parents=True)
            cached = app.recovery_path(directory, app.stream(VIDEO))
            cached.touch()
            self.assertTrue(app.process(42))
            download.assert_not_called()
            recognize.assert_called_once_with(cached)
            self.assertFalse(cached.exists())
            self.assertTrue((directory/"42-transcript.txt").exists())
