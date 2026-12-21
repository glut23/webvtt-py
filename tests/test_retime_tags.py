import unittest

import webvtt
from webvtt import Caption, WebVTT


class RetimeTagsTestCase(unittest.TestCase):

    def test_shift_opt_in(self):
        caption = Caption(1, 3, 'A<00:02.000>B')
        caption.shift(0.25)
        self.assertEqual(caption.raw_text, 'A<00:02.000>B')
        caption.shift(0.5, retime_tags=True)
        self.assertEqual(caption.raw_text, 'A<00:02.500>B')

    def test_shift_from_start_keeps_markup_and_layout(self):
        vtt = webvtt.from_string(
            'WEBVTT\n\n00:00.000 --> 00:03.000\n<00:02.000>Hi\n\n'
            'name\n00:03.000 --> 00:07.000 align:start\n'
            '<v Ada>one <00:04.500><b>two</b>\n'
            '&lt;00:05.000&gt; <000:00:06.789>three</v>\n'
            )
        vtt.shift(2, start=3, retime_tags=True)
        self.assertEqual(vtt[0].raw_text, '<00:02.000>Hi')
        self.assertEqual(vtt[1].identifier, 'name')
        self.assertEqual(vtt[1].settings.align, 'start')
        self.assertEqual(vtt[1].raw_text, (
            '<v Ada>one <00:06.500><b>two</b>\n'
            '&lt;00:05.000&gt; <000:00:08.789>three</v>'
            ))

    def test_scan_whole_tags_only(self):
        prefix = ('<v Name\n<00:02.000><0:1.2><00:62.000>'
                  '<００:０２.０００><4><>')
        caption = Caption(1, 3, [prefix, 'A<00:02.000>B', ''])
        caption.shift(1, retime_tags=True)
        self.assertEqual(caption.lines, [prefix.split('\n')[0],
                         prefix.split('\n')[1], 'A<00:03.000>B', ''])

    def test_hours_added_when_needed(self):
        caption = Caption(3598, 3605, 'X<59:59.999>Y')
        caption.shift(.001, retime_tags=True)
        self.assertEqual(caption.raw_text, 'X<01:00:00.000>Y')

    def test_sync_uses_each_section_and_extrapolates(self):
        c = Caption(0, 10, 'A<00:01.000>B<00:05.001>C<00:09.000>D')
        vtt = WebVTT(captions=[c])
        vtt.sync((2, 4), (4, 8), (8, 10), retime_tags=True)
        self.assertEqual(c.raw_text, 'A<00:02.000>B<00:08.501>C<00:10.500>D')
        self.assertEqual(c.end, '00:00:11.000')

    def test_change_framerate(self):
        c = Caption(1, 4, 'A<00:02.000>B')
        WebVTT(captions=[c]).change_framerate(25, 24, retime_tags=True)
        self.assertEqual(c.raw_text, 'A<00:02.083>B')

    def test_no_tags_or_no_change_preserves_lines(self):
        for lines in ([], ['no timing'], ['<00:02.000>']):
            c = Caption(1, 3, lines)
            original = c.lines
            c.shift(0, retime_tags=True)
            self.assertIs(c.lines, original)

    def test_shift_drop_before_zero(self):
        dropped = Caption(1, 3, 'A<00:02.000>B')
        kept = Caption(3, 5, 'C<00:04.500>D')
        vtt = WebVTT(captions=[dropped, kept])
        vtt.shift(-4, drop_before_zero=True, retime_tags=True)
        self.assertEqual(vtt.captions, [kept])
        self.assertEqual(kept.raw_text, 'C<00:00.500>D')

    def test_shift_trims_tags_at_or_before_zero(self):
        vtt = WebVTT(captions=[
            Caption(1, 5, 'A<00:02.000>B<00:02.500><b>C</b><00:02.501>D'),
            Caption(6, 8, 'E<00:07.000>F')
            ])
        vtt.shift(-2.5, drop_before_zero=True, retime_tags=True)
        self.assertEqual(vtt.captions, [
            Caption(0, 2.5, 'AB<b>C</b><00:00.001>D'),
            Caption(3.5, 5.5, 'E<00:04.500>F')
            ])

    def test_invalid_input_tag_reports_original_caption(self):
        for raw in ('<00:01.000>A', 'A<00:03.000>B', 'A<00:03.001>B',
                    'A<00:02.000>B<00:01.500>C', 'A<00:02.000>B<00:02.000>C'):
            with self.subTest(raw=raw):
                c = Caption(1, 3, raw)
                with self.assertRaises(ValueError) as cm:
                    c.shift(1, retime_tags=True)
                self.assertIn('invalid in the input caption '
                              '00:00:01.000 --> 00:00:03.000',
                              str(cm.exception))
                self.assertEqual(c, Caption(1, 3, raw))

    def test_trim_checks_input_order_before_dropping_tags(self):
        vtt = WebVTT(captions=[Caption(1, 5, 'A<00:02.000>B'),
                               Caption(1, 5, '<00:02.000>A<00:01.500>B')])
        original = vtt.content
        with self.assertRaisesRegex(ValueError, 'invalid in the input'):
            vtt.shift(-2.5, drop_before_zero=True, retime_tags=True)
        self.assertEqual(vtt.content, original)

    def test_shared_caption_retimed_only_once(self):
        c = Caption(1, 3, 'A<00:02.000>B')
        WebVTT(captions=[c, c]).shift(2, retime_tags=True)
        self.assertEqual(c.raw_text, 'A<00:04.000>B')

    def test_reject_collisions_before_changing_any_caption(self):
        for raw in ('<00:00.001>A', 'A<00:03.999>B',
                    'A<00:01.999>B<00:02.000>C', 'A<00:04.001>B'):
            with self.subTest(raw=raw):
                vtt = WebVTT(captions=[Caption(0, 3, 'A<00:01.500>B'),
                                       Caption(0, 4, raw)])
                original = vtt.content
                with self.assertRaises(ValueError):
                    vtt.change_framerate(1, 4, retime_tags=True)
                self.assertEqual(vtt.content, original)

    def test_shift_word_crossing_zero(self):
        c = Caption(1, 5, 'A<00:02.000>B')
        with self.assertRaises(ValueError):
            c.shift(-2, retime_tags=True)
        self.assertEqual(c.start, '00:00:01.000')
        self.assertEqual(c.raw_text, 'A<00:02.000>B')
