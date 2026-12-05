import os
import sys
import unittest
import warnings

import webvtt
from webvtt import _sbv, _srt, _utils, _vtt
from webvtt.models import Caption, Style

# the names before 0.9.0 of the internal modules, deprecated until 1.0, with
# the names they had that were public
OLD_MODULES = {
    'vtt': (_vtt, ('ParserOutput', 'WebVTTCueBlock', 'WebVTTCommentBlock',
                   'WebVTTStyleBlock', 'WebVTTRegionBlock', 'parse',
                   'is_valid_content', 'parse_items', 'parse_item', 'write',
                   'to_str')),
    'srt': (_srt, ('SRTCueBlock', 'parse', 'is_valid_content',
                   'parse_captions', 'write')),
    'sbv': (_sbv, ('SBVCueBlock', 'parse', 'write')),
    'utils': (_utils, ('CODEC_BOMS', 'FileWrapper', 'iter_blocks_of_lines')),
    }


class TestOldModuleNames(unittest.TestCase):

    def assert_warns_once(self, function, *args):
        with warnings.catch_warnings(record=True) as warns:
            warnings.simplefilter('always')
            result = function(*args)
        self.assertEqual(len(warns), 1)
        self.assertIs(warns[0].category, DeprecationWarning)
        # the warning points to the code using the old name
        self.assertEqual(os.path.basename(warns[0].filename),
                         os.path.basename(__file__))
        return result, str(warns[0].message)

    def test_names_through_old_modules_warn(self):
        for old_name, (internal, names) in OLD_MODULES.items():
            module = getattr(webvtt, old_name)
            for name in names:
                with self.subTest(module=old_name, name=name):
                    value, message = self.assert_warns_once(
                        getattr, module, name
                        )
                    self.assertIs(value, getattr(internal, name))
                    self.assertIn(f'webvtt.{old_name} is deprecated',
                                  message)
                    self.assertIn(f'instead of webvtt.{old_name}.{name}',
                                  message)

    def test_old_modules_without_warning_until_used(self):
        # the package keeps them as attributes, as before 0.9.0
        with warnings.catch_warnings():
            warnings.simplefilter('error')
            for old_name in OLD_MODULES:
                with self.subTest(module=old_name):
                    self.assertIs(getattr(webvtt, old_name),
                                  sys.modules[f'webvtt.{old_name}'])

    def test_star_import_from_old_module(self):
        for old_name, (internal, names) in OLD_MODULES.items():
            with self.subTest(module=old_name):
                namespace = {}
                with warnings.catch_warnings(record=True) as warns:
                    warnings.simplefilter('always')
                    exec(f'from webvtt.{old_name} import *', namespace)
                imported = {name: value for name, value in namespace.items()
                            if not name.startswith('__')}
                self.assertEqual(imported,
                                 {name: getattr(internal, name)
                                  for name in names})
                self.assertEqual(len(warns), len(names))
                self.assertTrue(all(warning.category is DeprecationWarning
                                    for warning in warns))

    def test_import_from_old_module_warns(self):
        with warnings.catch_warnings(record=True) as warns:
            warnings.simplefilter('always')
            from webvtt.srt import parse
        self.assertIs(parse, _srt.parse)
        self.assertEqual(len(warns), 1)
        self.assertIs(warns[0].category, DeprecationWarning)

    def test_old_names_work(self):
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', DeprecationWarning)
            captions = webvtt.srt.parse(
                ['1', '00:00:01,000 --> 00:00:02,000', 'a']
                )
            content = webvtt.vtt.to_str(captions, [], [], [])
        self.assertEqual(
            content, 'WEBVTT\n\n00:00:01.000 --> 00:00:02.000\na\n'
            )

    def test_other_names_raise_attribute_error(self):
        for old_name in OLD_MODULES:
            module = getattr(webvtt, old_name)
            for name in ('no_such_name', '__wrapped__'):
                with self.subTest(module=old_name, name=name):
                    with warnings.catch_warnings():
                        warnings.simplefilter('error')
                        with self.assertRaises(AttributeError) as cm:
                            getattr(module, name)
                    self.assertIn(repr(name), str(cm.exception))
                    self.assertIn(repr(f'webvtt.{old_name}'),
                                  str(cm.exception))

    def test_internal_modules_do_not_warn(self):
        with warnings.catch_warnings():
            warnings.simplefilter('error')
            for internal, names in OLD_MODULES.values():
                for name in names:
                    getattr(internal, name)

    def test_parser_output_from_data_warns(self):
        caption = Caption('00:00:01.000', '00:00:02.000', 'a')
        style = Style('::cue { color: red; }')
        output, message = self.assert_warns_once(
            _vtt.ParserOutput.from_data,
            {'items': [caption, style], 'footer_comments': ['end']}
            )
        self.assertEqual(output.captions, [caption])
        self.assertEqual(output.styles, [style])
        self.assertEqual(output.footer_comments, ['end'])
        self.assertIn('ParserOutput.from_data is deprecated', message)
