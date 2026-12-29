import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import app
import modelkeuze


class ModelTest(unittest.TestCase):
    @patch.object(modelkeuze, "catalog", return_value=({"default": "General", "fast": "Fast"}, "default"))
    def test_selects_available_model(self, catalog):
        ask = Mock(return_value='{"model":"fast","reason":"Geschikt voor tekst."}')
        choice = modelkeuze.choose("codex", {}, ask)
        self.assertEqual(choice.model, "fast")
        self.assertEqual(ask.call_args.kwargs["model"], "default")
        self.assertIn("fast", ask.call_args.args[0])

    @patch.object(modelkeuze, "catalog", return_value=({"main": "General", "fast": "Fast"}, "main"))
    def test_invalid_or_unavailable(self, catalog):
        for response in ('{"model":"unknown","reason":"Snel"}', "invalid", RuntimeError()):
            choice = modelkeuze.choose("codex", {}, Mock(side_effect=[response]))
            self.assertEqual(choice.model, "main")

    @patch.object(modelkeuze, "catalog", return_value=({"only": "General"}, None))
    def test_single_model(self, catalog):
        ask = Mock()
        self.assertEqual(modelkeuze.choose("codex", {}, ask).model, "only")
        ask.assert_not_called()

    def test_choice_used_for_notes_and_both_reports(self):
        with tempfile.TemporaryDirectory() as work, patch.object(app, "DATA", Path(work)), \
                patch.object(app, "complete_pdfs"), patch.object(app, "ask_codex", return_value="Tekst\n## Voor sociale media\nWij delen een terugblik.") as ask:
            folder = Path(work) / "42"
            folder.mkdir()
            (folder / "42-transcript.txt").write_text("Vergadering\n" + "zin\n" * 23000)
            app.process(42, "fast")
            self.assertEqual(ask.call_count, 4)
            self.assertTrue(all(call.kwargs["model"] == "fast" for call in ask.call_args_list))
