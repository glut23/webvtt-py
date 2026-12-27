import pathlib
import tempfile
import unittest

import webvtt
from webvtt.models import CueSettings, Region


class TestRepairEmptySettings(unittest.TestCase):
    def test_repair_and_save_caption_file(self):
        content = (
            'WEBVTT\n\n'
            'REGION\n'
            'id:dialog\n'
            'width:\n'
            'lines:3\n\n'
            '00:00:01.000 --> 00:00:02.000 '
            'region:dialog align: size:80% align:start\n'
            'Hello\n'
            )
        with tempfile.TemporaryDirectory() as folder:
            source = pathlib.Path(folder) / 'source.vtt'
            source.write_text(content, encoding='utf-8')
            vtt = webvtt.read(source)
            self.assertIn('width:\n', vtt.content)
            self.assertIn('align: size:80%', vtt.content)

            vtt.regions[0].width = '60%'
            vtt[0].settings.align = 'center'
            result = pathlib.Path(folder) / 'repaired.vtt'
            vtt.save(result)
            restored = webvtt.read(result, strict=True)
            self.assertEqual(list(restored.regions[0]),
                             ['id:dialog', 'width:60%', 'lines:3'])
            self.assertEqual(str(restored[0].settings),
                             'region:dialog align:center size:80%')
            self.assertEqual(restored[0].text, 'Hello')
            self.assertEqual(restored[0].start, '00:00:01.000')
            self.assertEqual(restored[0].end, '00:00:02.000')

    def test_remove_all_empty_and_nonempty_cue_settings(self):
        settings = CueSettings.from_string(
            'line: align:left line:0 another: line: bare :x'
            )
        settings.line = None
        self.assertIsNone(settings.line)
        self.assertEqual(str(settings), 'align:left another: bare :x')

    def test_remove_all_empty_and_nonempty_region_settings(self):
        region = Region.from_string('id:dialog width: lines:3 width:50% width:')
        region.width = None
        self.assertIsNone(region.width)
        self.assertEqual(str(region), 'id:dialog lines:3')
        self.assertEqual(Region.from_string(str(region), strict=True), region)
