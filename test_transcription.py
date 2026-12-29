"""Controleer de sprekersindex, betaalgrens, hervatten en verrijken zonder accounts."""
import base64
import hashlib
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch, Mock
from urllib.parse import parse_qs, urlsplit
from urllib.request import urlopen
from urllib.error import HTTPError

import app
import documents
import online
from speakers import Timeline, UNKNOWN
from test_app import VIDEO, EVENT


def event(*turns):
    speakers = [
        {"@attributes": {"id": 5}, "firstname": "Robin", "lastname": "Hillebrand",
         "party": {"name": "PRO Heemskerk"}, "function": "Commissievoorzitter"},
        {"@attributes": {"id": 6}, "firstname": "Debby", "lastname_prefix": "van ",
         "lastname": "Schaik", "party": {"name": "PRO Heemskerk"}, "function": "Raadslid"}]
    markers = [{"@attributes": {"start_time": t, "speaker_id": sid}} for t, sid in turns]
    return EVENT | {"agenda": [{"speaker_indexation": {"speaker_index": markers}}],
                    "speakers": {"speaker": speakers}}


class SpeakersTest(unittest.TestCase):
    def test_turn_inside_segment(self):
        timeline = Timeline(event((-60, 5), (-46, 6), (-44, 6)), 60)
        self.assertIn("Debby van Schaik", timeline.hints)
        self.assertEqual(timeline.times, [0, 14])
        self.assertEqual(timeline.segment(13, 16, "Mevrouw? Dank u.", [(13, "Mevrouw?"), (14, " Dank"), (15, " u.")]),
                         [(13, "**Robin Hillebrand — Commissievoorzitter** Mevrouw?"),
                          (14, "**Debby van Schaik — PRO Heemskerk** Dank u.")])

    def test_uncertain(self):
        source = event((5, 6), (9, 6), (9, 5), (11, 42))
        for timeline, start, end in [(Timeline(source, 60), 2, 3), (Timeline(source, 60), 8, 10),
                                     (Timeline(source, 60), 10, 11), (Timeline(source, 60), 11, 12),
                                     (Timeline(source, 60, False), 6, 8)]:
            self.assertIn(UNKNOWN, timeline.segment(start, end, "Vraag")[0][1])

    def test_social_retry(self):
        answer = "Besluit\n\n## Voor sociale media\n\nWij delen een terugblik."
        with patch.object(app, "ask_codex", side_effect=["Samenvatting", answer]) as ask:
            self.assertEqual(documents.extract_post(app.chatgpt("Vergadering", app.SHORT)),
                             "Wij delen een terugblik.")
            self.assertEqual(ask.call_count, 2)
        self.assertFalse(documents.extract_post(answer + "\n## Nog een bericht\nOngewenst"))

    def test_existing(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(app, "DATA", Path(tmp)), \
                patch.object(app, "recording", return_value=(event((0, 5), (14, 6)), [VIDEO])), \
                patch.object(app, "recording_duration", return_value=60), \
                patch.object(app, "ask_codex", side_effect=[RuntimeError, "Kort\n## Voor sociale media\nWij delen dit.", "Verslag"]), \
                patch.object(online, "request") as network:
            src = documents.work_folder(app.DATA, 42)
            src.mkdir(parents=True)
            original = src / "42-transcript.txt"
            original.write_text("Test\nDeel 1\n[0:00:00] Welkom.\n[0:00:14] Dank u.")
            previous = original.read_bytes()
            folder = app.DATA / "42"
            folder.mkdir()
            for key in app.DOCUMENTS:
                (folder / f"42-{key}.pdf").write_bytes(b"oud")
            with self.assertRaises(RuntimeError):
                app.update_existing(42, None)
            self.assertEqual(original.read_bytes(), previous)
            self.assertTrue(all(f.read_bytes() == b"oud" for f in folder.iterdir()))
            app.update_existing(42, None)
            self.assertIn("Debby van Schaik — PRO Heemskerk", original.read_text())
            self.assertEqual(documents.social_post(app.DATA, 42), "Wij delen dit.")
            self.assertEqual(len(list(folder.iterdir())), 3)
            self.assertEqual(next(src.glob("vorige-versie-*/42-transcript.txt")).read_bytes(), previous)
            network.assert_not_called()


class OnlineTest(unittest.TestCase):
    def test_pkce(self):
        with online.Login() as login, patch.object(online, "request", return_value={"key": "dummy"}) as exchange, \
                patch.object(online, "keychain") as vault:
            query = parse_qs(urlsplit(login.url).query)
            expected = base64.urlsafe_b64encode(hashlib.sha256(login.verifier.encode()).digest()).decode().rstrip("=")
            self.assertEqual(query["code_challenge"], [expected])
            self.assertNotIn(login.verifier, login.url)
            worker = threading.Thread(target=login.finish, daemon=True)
            worker.start()
            callback = query["callback_url"][0]
            with self.assertRaises(HTTPError):
                urlopen(callback + "invalid?code=wrong", timeout=3)
            with urlopen(callback + "?code=right", timeout=3) as response:
                self.assertEqual(response.status, 200)
                self.assertNotIn(b"right", response.read())
            worker.join(timeout=3)
            self.assertFalse(worker.is_alive())
            self.assertEqual(exchange.call_args.args[1]["code"], "right")
            self.assertEqual(exchange.call_args.args[1]["code_verifier"], login.verifier)
            vault.return_value.set_password.assert_called_once_with(online.APP_NAME, online.ACCOUNT, "dummy")

    def test_local_no_upload(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(online, "quote", return_value=[10, 1, 2]), \
                patch.object(online, "keychain") as key, patch.object(online, "upload") as upload:
            batches = [([(None, 0, 10, Path(tmp)/"online-0.json")], Timeline({}, 10))]
            self.assertIsNone(online.transcribe(batches, "ffmpeg", lambda _: False, Mock()))
            key.assert_not_called()
            upload.assert_not_called()

    def test_online_and_resume(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(online, "keychain"), \
                patch.object(online, "quote", return_value=[600, 0.1, 0.2]) as quote, \
                patch.object(online, "upload") as upload:
            folder = Path(tmp)
            cached = folder / "online-0.json"
            cached.write_text(json.dumps({"text": "", "cost": 0.01}))
            chunks = [(None, 0, 600, cached), (None, 600, 600, folder / "online-600.json")]
            def run():
                return online.transcribe([(chunks, Timeline(event((0, 6)), 1200))], "ffmpeg", lambda _: True, Mock())
            upload.return_value = {"text": "Dank u", "usage": {"cost": 0.02},
                                   "words": [{"start": 10, "end": 11, "word": "Dank"},
                                             {"start": 11, "end": 12, "word": "u"}]}
            self.assertEqual(run(), [[(610, "**Debby van Schaik — PRO Heemskerk** Dank u")]])
            self.assertEqual(run()[0][0][0], 610)
            upload.assert_called_once()
            quote.assert_called_once_with(600)
            self.assertIn("0,03000", online.total(folder))


class SpellingTest(unittest.TestCase):
    def test_correct_known_firstname_only(self):
        t = Timeline(event((0, 5)), 30)
        value = t.segment(1, 5, "Ik ben Robin Hillenbrand en zij is Dina Hillenbrand.")[0][1]
        self.assertIn("Ik ben Robin Hillebrand en zij is Dina Hillenbrand.", value)
