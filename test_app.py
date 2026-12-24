import json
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
    def test_calendar(self):
        with patch.object(app, 'api', side_effect=[{'events': {'event': []}},
                                                   {'events': {'event': [EVENT]}}]) as api:
            self.assertEqual(list(app.meetings(DAY)), [(1575480, DAY)])
            self.assertIn('year=2027&month=1', api.call_args.args[0])

    def test_private(self):
        for changes in [dict(confidential=1), dict(canceled=1), dict(permission_group='members')]:
            self.assertFalse(app.public({'organisation': 2026, '@attributes': EVENT['@attributes'] | changes}))

    def test_stream(self):
        self.assertIn('Raad%201', app.stream(VIDEO))
        with self.assertRaises(ValueError):
            app.stream(VIDEO | dict(httpstreamer='http://localhost'))

    def test_late_recording_and_restart(self):
        text = 'Het voorstel om het zwembad te renoveren is aangenomen.'
        with tempfile.TemporaryDirectory() as tmp, patch.object(app, 'DATA', Path(tmp)), \
                patch.object(app, 'api', return_value={'event': [EVENT]}) as api, \
                patch.object(app, 'transcribe', return_value=[(1, text)]) as transcribe:
            app.process(1575480, DAY)
            transcribe.assert_not_called()
            api.return_value = {'event': [EVENT | {'media': {'video': [VIDEO]}}]}
            app.process(1575480, DAY)
            app.process(1575480, DAY)
            transcribe.assert_called_once()
            self.assertEqual(json.loads((app.DATA / '1575480.json').read_text())['samenvatting'], [text])
