import importlib
import unittest

import webvtt
from webvtt import _vtt
from webvtt.models import Caption, CueSettings, Region, Timestamp

# the names before 0.9.0 of the internal modules, which 1.0 removes
OLD_MODULES = ('vtt', 'srt', 'sbv', 'utils')


class TestRemovedNames(unittest.TestCase):

    def test_old_modules_are_removed(self):
        for old_name in OLD_MODULES:
            with self.subTest(module=old_name):
                self.assertFalse(hasattr(webvtt, old_name))
                with self.assertRaises(ModuleNotFoundError):
                    importlib.import_module(f'webvtt.{old_name}')

    def test_parser_output_from_data_is_removed(self):
        self.assertFalse(hasattr(_vtt.ParserOutput, 'from_data'))

    def test_class_attributes_are_private(self):
        for cls, name in ((Timestamp, 'PATTERN'),
                          (CueSettings, 'VALIDATORS'),
                          (Region, 'VALIDATORS'),
                          (Caption, 'VOICE_SPAN_PATTERN')):
            with self.subTest(name=f'{cls.__name__}.{name}'):
                self.assertFalse(hasattr(cls, name))
        self.assertFalse(hasattr(webvtt.webvtt, 'DEFAULT_ENCODING'))
