"""SRT format module."""

# an internal module, see the package reference
__all__ = []

import html
import operator
import typing
import re
from collections.abc import Collection, Generator, Iterable, Mapping, Sequence

from .models import (
    Caption,
    CueSettings,
    ParseIssue,
    Style,
    _ASCII_WHITESPACE,
    _CueTag,
    _caption_from_timings,
    _iter_cue_text_tokens,
    _skipped_block,
    _unescape_cue_text
    )
from .errors import MalformedFileError
from . import _utils


_TIMESTAMP = r'[0-9]+:[0-9]{1,2}:[0-9]{1,2}[,.][0-9]+'

# A line that starts with digits and a colon, with the arrow anywhere after
# them, is taken as cue timings, so malformed timings, such as those without
# the hours or with a stray space, as in ``00:00:03 ,000 --> 00:00:04,000``,
# are reported as invalid cue blocks, while an ordinary arrow in caption
# text, as in ``a --> b``, does not start a new cue.
_TIMINGS_START = re.compile(r'\s*[0-9]+:.*-->')

# a character of a CSS identifier, or an escape, as in ``c\+1`` or ``\31 a``.
# Each character matches one alternative only, and a hex escape takes all
# its digits, so that a selector that does not match fails in linear time
_CSS_IDENTIFIER = (
    r'(?:[a-zA-Z0-9_-]|[^\x00-\x7f]|'
    r'\\(?:(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{1,5}(?![0-9a-fA-F]))[ \t\n\r\f]?|'
    r'[^\n\r\f0-9a-fA-F]))+'
    )

# a ::cue() selector with a type, classes or both, as in ::cue(c.loud)
_CUE_SELECTOR = re.compile(
    rf'::cue\(\s*([a-zA-Z]+)?((?:\.{_CSS_IDENTIFIER})*)\s*\)'
    )

_CSS_CLASS = re.compile(rf'\.({_CSS_IDENTIFIER})')

_CSS_ESCAPE = re.compile(
    r'\\(?:([0-9a-fA-F]{1,6})[ \t\n\r\f]?|(.))', re.DOTALL
    )

# Split rules and selectors only at unescaped delimiters. Match the
# contents without requiring a delimiter, so a missing one takes linear time.
_CSS_RULES = re.compile(r'(?:\\.|[^}\\])+', re.DOTALL)
_CSS_SELECTORS = re.compile(r'(?:\\.|[^,\\])+', re.DOTALL)

# a hex colour with one digit for each channel, and maybe one for the alpha
_CSS_SHORT_HEX = re.compile(r'#([0-9a-f]{3})[0-9a-f]?', re.IGNORECASE)

# a number or a percentage, as the channels of an rgb() colour
_CSS_NUMBER = r'([+-]?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)%?)'

# an rgb() or rgba() colour, its channels separated by commas, as in
# rgba(255, 0, 0, 0.5), or by spaces, as in rgb(255 0 0 / 50%)
_CSS_RGB = [
    re.compile(
        rf'rgba?\(\s*{_CSS_NUMBER}{separator}{_CSS_NUMBER}{separator}'
        rf'{_CSS_NUMBER}\s*(?:{alpha}\s*{_CSS_NUMBER}\s*)?\)',
        re.IGNORECASE | re.ASCII
        )
    for separator, alpha in ((r'\s*,\s*', ','), (r'\s+', '/'))
    ]


class _ColourRule(typing.NamedTuple):
    """The colour of a ``::cue()`` selector of the styles."""

    # the tag name of the selector, or None for any tag
    name: str | None
    # the classes that a tag needs to have
    classes: frozenset[str]
    # the specificity of the selector and the position of its rule, the
    # largest of which applies
    priority: tuple[int, int, int]
    colour: str
    important: bool


_Colours = list[_ColourRule] | dict[str | None, list[_ColourRule]]


# the cue tags that SRT players support
_SRT_TAGS = {'b', 'i', 'u'}

# Only supported SRT markup starts a tag. A literal '<' before a real
# tag must not consume that tag's closing '>'. Even a name as in 'a<b '
# can be text if another '<' comes first. Allow '<' in quoted attributes.
_SRT_TAG_START = re.compile(
    rf'<(?:(?:b|i|u|font)(?=[{_ASCII_WHITESPACE}>])'
    rf'''(?=[^<>]*(?:>|=[{_ASCII_WHITESPACE}]*["']))|'''
    rf'/[{_ASCII_WHITESPACE}]*(?:b|i|u|font)[{_ASCII_WHITESPACE}]*(?=>))',
    re.IGNORECASE | re.ASCII
    )

# the color of a font tag, quoted or not
_FONT_COLOUR = re.compile(
    r'''\bcolor\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"']+))''',
    re.IGNORECASE
    )

# a colour that can be written in a style, as a name, a hex colour or a
# function such as rgb(255, 0, 0), with its parentheses balanced so that
# the rest of the style is read
_COLOUR_VALUE = re.compile(r'#?[\w-]+(?:\([\w\s,.%/+-]*\))?')

# a {\anN} tag, which places the cue as the keys of a numeric keypad
_POSITION_TAG = re.compile(r'\{\\an([1-9])\}')

# the line and align cue settings of each {\anN} tag
_POSITIONS: dict[int, tuple[str | None, str | None]] = {
    1: (None, 'left'), 2: (None, None), 3: (None, 'right'),
    4: ('50%,center', 'left'), 5: ('50%,center', None),
    6: ('50%,center', 'right'),
    7: ('0', 'left'), 8: ('0', None), 9: ('0', 'right'),
    }


class SRTCueBlock:
    """Representation of a cue timing block."""

    CUE_TIMINGS_PATTERN = re.compile(
        rf'\s*({_TIMESTAMP})\s*-->\s*({_TIMESTAMP})'
        )

    def __init__(
            self,
            index: str | None,
            start: str,
            end: str,
            payload: Sequence[str]
            ):
        """
        Initialize.

        :param index: cue index, or None for a cue without an index
        :param start: start time
        :param end: end time
        :param payload: caption text
        """
        self.index = index
        self.start = start
        self.end = end
        self.payload = payload

    @classmethod
    def is_valid(
            cls,
            lines: Sequence[str]
            ) -> bool:
        """
        Validate the lines for a match of a cue time block.

        The cue index is optional, as most SRT players read cues without
        one.

        :param lines: the lines to be validated
        :returns: true for a matching cue time block
        """
        timings = _timings_line(lines)
        return bool(
          len(lines) > timings and
          cls.CUE_TIMINGS_PATTERN.match(lines[timings])
          )

    @classmethod
    def from_lines(
            cls,
            lines: Sequence[str]
            ) -> 'SRTCueBlock':
        """
        Create a `SRTCueBlock` from lines of text.

        :param lines: the lines of text
        :returns: `SRTCueBlock` instance
        """
        timings = _timings_line(lines)
        index = lines[0] if timings else None

        match = cls.CUE_TIMINGS_PATTERN.match(lines[timings])
        assert match is not None

        payload = lines[timings + 1:]

        return cls(index, match.group(1), match.group(2), payload)


def parse(
        lines: Sequence[str],
        issues: list[ParseIssue] | None = None,
        styles: list[Style] | None = None
        ) -> list[Caption]:
    r"""
    Parse SRT captions from lines of text.

    The colours of ``font`` tags become cue classes, and ``{\anN}`` tags
    become cue settings, see `parse_captions`. Text outside supported tags
    is literal and escaped to valid WebVTT cue text.

    :param lines: lines of text
    :param issues: a list to add the blocks that are skipped to
    :param styles: a list to add the style of the colours of the cue
        classes to
    :returns: list of `Caption` objects

    :raises MalformedFileError: if the content is not in SRT format
    """
    if not is_valid_content(lines):
        raise MalformedFileError('Invalid format')

    return parse_captions(lines, issues, styles)


def is_valid_content(lines: Sequence[str]) -> bool:
    """
    Validate lines of text for valid SRT content.

    The first two non-blank lines must be a cue index and the cue
    timings. The first cue can have no text.

    :param lines: lines of text
    :returns: true for a valid SRT content
    """
    non_blank = (line for line in lines if line.strip(_ASCII_WHITESPACE))
    return _is_index_and_timings(next(non_blank, ''), next(non_blank, ''))


def _is_cue_start(lines: Sequence[str]) -> bool:
    """
    Validate if the lines start with cue timings or a cue index and timings.

    A line with only digits followed by caption text is not a cue start,
    as caption text can have such a line, e.g. a year.

    :param lines: the lines to be validated
    :returns: true if the lines start a cue
    """
    return bool(_TIMINGS_START.match(lines[0])) or (
        len(lines) > 1 and _is_index_and_timings(lines[0], lines[1])
        )


def _is_index(line: str) -> bool:
    """Return whether a line can be a cue index, a line with only digits."""
    line = line.strip()
    return line.isascii() and line.isdigit()


def _timings_line(lines: Sequence[str]) -> int:
    """Return the position of the cue timings, after the index if any."""
    return 1 if lines and _is_index(lines[0]) else 0


def _is_index_and_timings(line: str, next_line: str) -> bool:
    """Return whether a line is a cue index followed by the cue timings."""
    return _is_index(line) and bool(_TIMINGS_START.match(next_line))


def _iter_cue_blocks(
        lines: Sequence[str]
        ) -> Generator[_utils._NumberedBlock, None, None]:
    """
    Iterate blocks of text, also splitting a block where a cue starts.

    A cue starts at a cue index followed by the cue timings, even without
    an empty line before it. A block with only a cue index followed by a
    block starting with the cue timings is joined with it, as the index of
    that cue.

    :param lines: lines of text
    :returns: the line number where each block starts, from 1, and its lines
    """
    index_block: _utils._NumberedBlock | None = None

    for number, block_lines in _iter_split_blocks(lines):
        if index_block is not None:
            if _TIMINGS_START.match(block_lines[0]):
                number = index_block[0]
                block_lines = index_block[1] + block_lines
            else:
                yield index_block
            index_block = None

        if len(block_lines) == 1 and _is_index(block_lines[0]):
            index_block = number, block_lines
        else:
            yield number, block_lines

    if index_block is not None:
        yield index_block


def _iter_split_blocks(
        lines: Sequence[str]
        ) -> Generator[_utils._NumberedBlock, None, None]:
    """
    Iterate blocks of text, splitting a block where a cue index follows.

    :param lines: lines of text
    :returns: the line number where each block starts, from 1, and its lines
    """
    for number, block_lines in _utils._iter_blocks_between_blank_lines(
            lines, whitespace=_ASCII_WHITESPACE):
        start = 0
        for i in range(1, len(block_lines) - 1):
            if _is_index_and_timings(block_lines[i], block_lines[i + 1]):
                yield number + start, block_lines[start:i]
                start = i
        yield number + start, block_lines[start:]


def parse_captions(
        lines: Sequence[str],
        issues: list[ParseIssue] | None = None,
        styles: list[Style] | None = None
        ) -> list[Caption]:
    r"""
    Parse captions from the text.

    Blocks of text that do not start a cue are taken as part of the text
    of the previous cue, as some files have empty lines in the caption
    text. They are skipped when there is no such cue, as when the previous
    cue is not valid.

    A ``font`` tag with a colour becomes a ``c`` tag with a class for the
    colour, named from it, as in ``<c.color-ff0000>``, with a ``::cue``
    rule for each class in a style. Other ``font`` tags and attributes
    are removed, keeping their text. The first ``{\anN}`` tag of a cue
    becomes its ``line`` and ``align`` cue settings, and all of them are
    removed from the text, as are the lines that they leave empty.

    :param lines: lines of text
    :param issues: a list to add the blocks that are skipped to
    :param styles: a list to add the style of the colours of the cue
        classes to, when there are any
    :returns: list of `Caption` objects
    """
    skipped: list[ParseIssue] = []
    cues = _read_cues(lines, skipped)
    _convert_captions([caption for _, _, caption in cues], styles)

    # a cue has no text only after the blocks that can add to it are read
    skipped.extend(
        _skipped_block(number, 'Cue without text', block_lines)
        for number, block_lines, caption in cues if not caption.lines
        )
    if issues is not None:
        issues.extend(sorted(skipped, key=operator.attrgetter('line')))

    return [caption for _, _, caption in cues if caption.lines]


def _read_cues(
        lines: Sequence[str],
        skipped: list[ParseIssue]
        ) -> list[tuple[int, list[str], Caption]]:
    """
    Read the cues of the text, with the blocks that add to their text.

    :param lines: lines of text
    :param skipped: a list to add the blocks that are skipped to
    :returns: the line number, the lines of the block and the caption of
        each cue
    """
    cues: list[tuple[int, list[str], Caption]] = []
    caption: Caption | None = None

    for number, block_lines in _iter_cue_blocks(lines):
        if _is_cue_start(block_lines):
            caption = _parse_cue(block_lines)
            if caption is None:
                skipped.append(_skipped_block(
                    number, 'Invalid cue block', block_lines
                    ))
            else:
                cues.append((number, block_lines, caption))
        elif caption is not None:
            caption.lines.extend(block_lines)
        else:
            skipped.append(_skipped_block(
                number, 'Invalid block', block_lines
                ))
    return cues


def _parse_cue(lines: Sequence[str]) -> Caption | None:
    """
    Parse a cue from the lines of a block that starts a cue.

    :param lines: the lines of the block
    :returns: a `Caption`, or None if the cue is not valid
    """
    if not SRTCueBlock.is_valid(lines):
        return None

    cue_block = SRTCueBlock.from_lines(lines)
    return _caption_from_timings(cue_block.start,
                                 cue_block.end,
                                 cue_block.payload
                                 )


def _convert_captions(
        captions: Iterable[Caption],
        styles: list[Style] | None
        ) -> None:
    """
    Convert the font and position tags of the captions read from SRT.

    :param captions: the captions, changed in place
    :param styles: a list to add the style of the colours of the cue
        classes to, when there are any
    """
    # the classes of the colours, in order of first use
    classes: dict[str, str] = {}
    for caption in captions:
        _convert_markup(caption, classes)
    if classes and styles is not None:
        styles.append(_colour_style(classes))


def _convert_markup(caption: Caption, classes: dict[str, str]) -> None:
    """
    Convert the font and position tags of a caption read from SRT.

    :param caption: the caption, changed in place
    :param classes: the classes of the colours, which new colours are
        added to
    """
    text = caption.raw_text
    position = _POSITION_TAG.search(text)
    converted = _convert_fonts(_POSITION_TAG.sub('', text), classes)
    # a line left with only tags that are removed would end the cue, and the
    # lines read from SRT are not blank
    caption.lines = [line for line in converted.split('\n')
                     if line.strip(_ASCII_WHITESPACE)]

    if position is not None:
        line_setting, align = _POSITIONS[int(position.group(1))]
        caption.settings = CueSettings(line=line_setting, align=align)


def _convert_fonts(
        text: str,
        classes: dict[str, str]
        ) -> str:
    """
    Convert supported SRT tags and escape literal text as cue text.

    Font colours become cue classes, and bold, italic and underline tags
    keep their meaning, also when they overlap, see `_OpenSRTTags`. Other
    tags and character references are literal text, so their ampersands and
    angle brackets are escaped.

    :param text: the text, with tags read across line breaks
    :param classes: the classes of the colours, which new colours are
        added to
    :returns: the text in WebVTT cue syntax
    """
    output = []
    open_tags = _OpenSRTTags(classes)
    for token in _iter_cue_text_tokens(text, tag_start=_SRT_TAG_START):
        if isinstance(token, str):
            output.append(open_tags.reopen())
            output.append(html.escape(token, quote=False))
        elif token.kind == 'end':
            output.append(open_tags.close(token.name.lower()))
        else:
            output.append(open_tags.open(token))
    return ''.join(output)


class _OpenSRTTags:
    """
    The open tags of an SRT text, with the cue tags they are converted to.

    SRT players apply each tag on its own, so ``<b><i>x</b> y</i> z`` has
    ``y`` in italics and ``z`` without formatting. WebVTT ignores an end tag
    that is not of the last open tag, which would leave the ``b`` tag open
    until the end of the cue. So the tags opened after the one that ends are
    closed with it, and opened again before the text that follows, as in
    ``<b><i>x</i></b><i> y</i> z``.
    """

    def __init__(self, classes: dict[str, str]) -> None:
        """
        Initialize, with no tag open.

        :param classes: the classes of the colours, which new colours are
            added to
        """
        self._classes = classes
        # the name of each tag, with its cue start and end tags, which are
        # empty for a font tag without a colour
        self._tags: list[tuple[str, str, str]] = []
        self._counts: dict[str, int] = {}
        # the position of the first tag to open again, if any
        self._reopen_from = 0

    def open(self, tag: _CueTag) -> str:
        """
        Open a tag.

        :param tag: the start tag
        :returns: the cue start tags, or an empty string for a font tag
            without a colour or a tag inside another one with its name
        """
        name = tag.name.lower()
        self._counts[name] = self._counts.get(name, 0) + 1
        if name == 'font':
            class_name = _colour_class(tag.annotation, self._classes)
            start, end = (('', '') if class_name is None
                          else (f'<c.{class_name}>', '</c>'))
        elif self._counts[name] > 1:
            # it changes nothing, and with a single one of them the tags to
            # open again take linear time
            return ''
        else:
            start, end = f'<{name}>', f'</{name}>'

        reopened = self.reopen()
        self._tags.append((name, start, end))
        self._reopen_from = len(self._tags)
        return reopened + start

    def close(self, name: str) -> str:
        """
        Close the last open tag with a name.

        :param name: the name of the end tag
        :returns: the cue end tags, which are empty when the end tag changes
            nothing. An end tag of a tag that is not open is kept, except
            for font tags, as WebVTT ignores it
        """
        count = self._counts.get(name, 0)
        if not count:
            return '' if name == 'font' else f'</{name}>'
        self._counts[name] = count - 1
        if count > 1 and name != 'font':
            return ''

        index = len(self._tags) - 1
        while self._tags[index][0] != name:
            index -= 1
        end_tags = [end for _, _, end in self._tags[index:self._reopen_from]]
        if self._tags.pop(index)[1]:
            self._reopen_from = min(self._reopen_from, index)
            return ''.join(reversed(end_tags))
        # a font tag without a colour has nothing to close
        self._reopen_from -= index < self._reopen_from
        return ''

    def reopen(self) -> str:
        """
        Open again the tags closed with one opened before them.

        :returns: the cue start tags, empty when there are none
        """
        start_tags = [start for _, start, _ in self._tags[self._reopen_from:]]
        self._reopen_from = len(self._tags)
        return ''.join(start_tags)


def _colour_class(
        attributes: str,
        classes: dict[str, str]
        ) -> str | None:
    """
    Return the class of the colour of a font tag.

    The class is named from the colour, as ``color-ff0000`` for
    ``#ff0000``, with a number added when another colour has the name.

    :param attributes: the attributes of the font tag
    :param classes: the classes of the colours, which a new colour is
        added to
    :returns: the class, or None when the tag has no colour that can be
        written in a style
    """
    match = _FONT_COLOUR.search(attributes)
    if match is None:
        return None
    colour = next(g for g in match.groups() if g is not None).strip().lower()
    words = re.findall(r'[^\W_]+', colour)
    if not words or not _COLOUR_VALUE.fullmatch(colour):
        return None

    if colour not in classes:
        name = base = 'color-' + '-'.join(words)
        taken = set(classes.values())
        number = 2
        while name in taken:
            name = f'{base}-{number}'
            number += 1
        classes[colour] = name
    return classes[colour]


def _colour_style(classes: Mapping[str, str]) -> Style:
    """
    Return the style with the colour of each class.

    :param classes: the classes of the colours
    :returns: a `Style` with a ``::cue`` rule for each class
    """
    lines = []
    for colour, name in classes.items():
        lines.extend([f'::cue(.{name}) {{', f'  color: {colour};', '}'])
    return Style(lines)


def _position_tag(settings: CueSettings) -> str:
    r"""
    Return the ``{\anN}`` tag for the line and align cue settings.

    The line is at the top for a line number from the top or a percentage
    under a third, in the middle for a percentage up to two thirds, and
    at the bottom otherwise. Only the left and right alignments are
    written, as the side of start and end depends on the direction of the
    text, and many files, such as those of YouTube, align every cue to the
    start.

    :param settings: the cue settings
    :returns: the tag, or empty for a cue at the bottom center, where SRT
        players place it, or with vertical text
    """
    if settings.vertical:
        return ''
    # 0 for the bottom, 1 for the middle and 2 for the top
    row = 0
    line = (settings.line or '').partition(',')[0]
    if line.endswith('%'):
        percentage = float(line[:-1])
        if percentage < 100 / 3:
            row = 2
        elif percentage <= 200 / 3:
            row = 1
    elif line and int(line) >= 0:
        row = 2
    column = {'left': 0, 'right': 2}.get(
        settings.align or '', 1
        )
    number = row * 3 + column + 1
    return '' if number == 2 else f'{{\\an{number}}}'


def _strip_css_comments(css: str) -> str:
    """
    Remove the comments from CSS.

    A comment without an end runs to the end of the CSS. This scans for
    the comments with ``str.find``, as a non-greedy regex for them rescans
    the rest of the CSS from every comment start without an end, which is
    quadratic in the length of the CSS.

    :param css: the CSS text
    :returns: the CSS without comments
    """
    parts = []
    pos = 0
    while True:
        start = css.find('/*', pos)
        if start < 0:
            break
        parts.append(css[pos:start])
        end = css.find('*/', start + 2)
        if end < 0:
            return ''.join(parts)
        pos = end + 2
    parts.append(css[pos:])
    return ''.join(parts)


def _font_colour(colour: str) -> str:
    """
    Return a CSS colour as it is written in a ``font`` tag.

    SRT players read colour names and hex colours with two digits for each
    channel, so ``#f00`` and ``rgb(255, 0, 0)`` become ``#ff0000``, without
    their alpha, if any. Other colours are returned as they are.

    :param colour: the CSS colour
    :returns: the colour for the ``font`` tag
    """
    short_hex = _CSS_SHORT_HEX.fullmatch(colour)
    if short_hex is not None:
        return '#' + ''.join(digit * 2 for digit in short_hex[1])
    for pattern in _CSS_RGB:
        rgb = pattern.fullmatch(colour)
        if rgb is not None:
            return '#' + ''.join(map(_hex_channel, rgb.group(1, 2, 3)))
    return colour


def _hex_channel(value: str) -> str:
    """
    Return the two hex digits of a channel of a CSS ``rgb()`` colour.

    :param value: a number from 0 to 255 or a percentage. A value out of
        range is taken as the nearest one in it, as in CSS
    :returns: the hex digits of the value rounded to the nearest integer
    """
    number = (float(value[:-1]) * 255 / 100 if value.endswith('%')
              else float(value))
    return f'{int(min(max(number, 0), 255) + 0.5):02x}'


def _css_colour(declarations: str) -> tuple[str, bool] | None:
    """
    Return the colour in the declarations of a CSS rule.

    The last ``color`` declaration of the highest importance applies, as
    written in a ``font`` tag, see `_font_colour`.
    A value that cannot be written in a ``font`` tag is ignored.

    :param declarations: the declarations of the rule
    :returns: the colour and whether it is important, or None
    """
    colour: tuple[str, bool] | None = None
    for declaration in declarations.split(';'):
        name, _, value = declaration.partition(':')
        value, _, annotation = value.partition('!')
        value = value.strip()
        important = annotation.strip().lower() == 'important'
        if (name.strip().lower() == 'color' and value and
                not any(char in value for char in '"<>') and
                (colour is None or important >= colour[1])):
            colour = _font_colour(value), important
    return colour


def _cue_colours(styles: Iterable[Style]) -> list[_ColourRule]:
    """
    Return the colours of the ``::cue()`` selectors of the styles.

    Only the ``color`` of selectors with a tag name, classes or both is
    read, as in ``::cue(.loud)``, ``::cue(c.loud.red)`` or ``::cue(b)``.

    :param styles: Iterable of `Style` objects
    :returns: the colour rules, in the order of the styles
    """
    rules = []
    position = 0
    for style in styles:
        for rule in _CSS_RULES.findall(_strip_css_comments(style.text)):
            selectors, _, declarations = rule.rpartition('{')
            declaration = _css_colour(declarations)
            if declaration is None:
                continue
            colour, important = declaration
            position += 1
            for selector in _CSS_SELECTORS.findall(selectors):
                colour_rule = _colour_rule(selector.strip(), position,
                                           colour, important)
                if colour_rule is not None:
                    rules.append(colour_rule)
    return rules


def _index_colours(styles: Iterable[Style]) -> _Colours:
    """Group the colour rules by a class a matching tag must have."""
    rules = _cue_colours(styles)
    if len(rules) <= 1:
        return rules

    index: dict[str | None, list[_ColourRule]] = {}
    for rule in rules:
        # Index a compound selector only once, preferring the shortest
        # list. Rules for a tag name alone go under None.
        key = min(rule.classes, key=lambda c: len(index.get(c, ())),
                  default=None)
        index.setdefault(key, []).append(rule)
    return index


def _colour_rule(
        selector: str,
        position: int,
        colour: str,
        important: bool
        ) -> _ColourRule | None:
    """
    Return the colour rule of a ``::cue()`` selector.

    :param selector: the selector
    :param position: the position of the rule in the styles
    :param colour: the colour of the rule
    :param important: whether the colour is marked as important
    :returns: the colour rule, or None for a selector that is not read
    """
    match = _CUE_SELECTOR.fullmatch(selector)
    if match is None or not any(match.groups()):
        return None
    name, classes = match.group(1), match.group(2)
    class_selectors = _CSS_CLASS.findall(classes)
    class_names = frozenset(
        _css_unescape(class_name) for class_name in class_selectors
        )
    # repeated classes count for specificity, even if they match only once
    priority = (len(class_selectors), int(name is not None), position)
    return _ColourRule(name and name.lower(), class_names, priority, colour,
                       important)


def _css_unescape(identifier: str) -> str:
    r"""
    Return a CSS identifier without its escapes.

    :param identifier: the identifier, as in ``c\+1`` or ``\31 a``
    :returns: the identifier, as in ``c+1`` or ``1a``
    """
    def unescape(match: re.Match[str]) -> str:
        if match.group(2) is not None:
            return match.group(2)
        code = int(match.group(1), 16)
        if code == 0 or 0xd800 <= code <= 0xdfff or code > 0x10ffff:
            return '\ufffd'
        return chr(code)

    return _CSS_ESCAPE.sub(unescape, identifier)


def _tag_colour(
        name: str,
        classes: Collection[str],
        colours: Iterable[_ColourRule]
        ) -> str | None:
    """
    Return the colour of a cue tag.

    :param name: the tag name
    :param classes: the classes of the tag
    :param colours: the colour rules of the styles
    :returns: the colour of the matching rule with the highest importance
        and specificity, the last one of them, or None when none matches
    """
    tag_classes = set(classes)
    matches = [
        rule for rule in colours
        if rule.name in (None, name) and rule.classes <= tag_classes
        ]
    if not matches:
        return None
    priority = operator.attrgetter('important', 'priority')
    return max(matches, key=priority).colour


def _srt_tags(
        tag: _CueTag,
        colours: _Colours
        ) -> tuple[str, str] | None:
    """
    Return the SRT tags for a cue start tag.

    :param tag: the cue start tag
    :param colours: the colour rules of the styles
    :returns: the SRT start and end tags, which are empty when SRT has no
        tag for it, or None for a tag whose name is not a word, as no cue
        tag has one
    """
    name = tag.name
    if not name.isalpha():
        return None
    # font tags, as in WebVTT written by versions that kept those of SRT,
    # are kept as they are, on one line
    if name == 'font':
        content = tag.content.replace('\n', ' ')
        return f'<{content}>', '</font>'
    start_tags = end_tags = ''
    if name in _SRT_TAGS:
        start_tags, end_tags = f'<{name}>', f'</{name}>'
    if isinstance(colours, list):
        rules: Iterable[_ColourRule] = colours
    elif len(tag.classes) == 1 and None not in colours:
        # A single class for each colour, as when read from SRT.
        rules = colours.get(tag.classes[0], ())
    else:
        # Priority includes source order, so list order does not matter.
        rules = (rule for key in (None, *set(tag.classes))
                 for rule in colours.get(key, ()))
    colour = _tag_colour(name, tag.classes, rules)
    if colour is not None:
        start_tags += f'<font color="{colour}">'
        end_tags = '</font>' + end_tags
    return start_tags, end_tags


class _OpenTags:
    """
    The open cue tags of a cue text, with their SRT end tags.

    Closing the tags takes linear time in their number: the count of each
    name tells at once whether a tag with the name is open, and the tags
    passed over while looking for it from the last one are all closed.
    """

    def __init__(self) -> None:
        """Initialize, with no tag open."""
        self._tags: list[tuple[str, str]] = []
        self._counts: dict[str, int] = {}

    def open(self, name: str, end_tags: str) -> None:
        """
        Open a tag.

        :param name: the name of the cue start tag
        :param end_tags: the SRT end tags that close it
        """
        self._tags.append((name, end_tags))
        self._counts[name] = self._counts.get(name, 0) + 1

    def close(self, name: str) -> list[str]:
        """
        Close the last open tag with a name and the tags opened after it.

        :param name: the name of the cue end tag
        :returns: the SRT end tags, or none when no tag with the name is
            open
        """
        if not self._counts.get(name):
            return []
        index = len(self._tags) - 1
        while self._tags[index][0] != name:
            index -= 1
        return self._close_from(index)

    def close_all(self) -> list[str]:
        """
        Close every open tag.

        :returns: the SRT end tags
        """
        return self._close_from(0)

    def _close_from(self, index: int) -> list[str]:
        """
        Close the tags from a position on.

        :param index: the position of the first tag to close
        :returns: the SRT end tags, the last opened first
        """
        closed = self._tags[index:]
        del self._tags[index:]
        for name, _ in closed:
            self._counts[name] -= 1
        return [end_tags for _, end_tags in reversed(closed)]


def _format_cue_text(
        text: str,
        colours: _Colours
        ) -> str:
    """
    Convert the cue tags of a cue text to SRT tags.

    Bold, italic, underline and ``font`` tags are kept, and a class with a
    colour adds a ``font`` tag with that colour. Other tags are removed,
    keeping their text, and the tags left open at the end of the text are
    closed. Tags are read across line breaks, as when the tags are removed
    from the text, so a tag that spans lines joins them. Character
    references in each text token are resolved once.

    :param text: the cue text
    :param colours: the colour rules of the styles
    :returns: the text with SRT tags
    """
    output = []
    open_tags = _OpenTags()
    for token in _iter_cue_text_tokens(text):
        if isinstance(token, str):
            output.append(_unescape_cue_text(token))
        elif token.kind == 'end':
            output.extend(open_tags.close(token.name))
        elif token.kind == 'start':
            tags = _srt_tags(token, colours)
            if tags is not None:
                start_tags, end_tags = tags
                output.append(start_tags)
                open_tags.open(token.name, end_tags)
    output.extend(open_tags.close_all())
    return ''.join(output)


def write(
        f: typing.IO[str],
        captions: Iterable[Caption],
        styles: Iterable[Style] | None = None
        ) -> None:
    r"""
    Write captions to an output.

    Captions without text, such as text of blank lines or only of cue tags,
    are left out, as a cue without text cannot be read back from SRT, and
    the others are numbered consecutively. The ``line`` and ``align`` cue
    settings are written as a ``{\anN}`` tag, see `_position_tag`.
    Nonbreaking spaces are text, not blank lines. Literal text shaped
    like SRT markup cannot be distinguished from formatting on reading;
    use WebVTT to keep both that text and its formatting.
    The text is split into lines on CR, LF and CRLF, as it is read, so a
    carriage return, as from ``&#13;``, is a line break.

    :param f: file or file-like object
    :param captions: Iterable of `Caption` objects
    :param styles: Iterable of `Style` objects to keep the formatting of
        the cue text, or None to write the text without cue tags
    """
    colours = None if styles is None else _index_colours(styles)
    output = []
    index = 0
    for caption in captions:
        # the text without cue tags, so tags with no text are left out also
        # when keeping the formatting
        plain_text = caption.text
        if not plain_text.strip(_ASCII_WHITESPACE):
            continue
        text = (plain_text if colours is None
                else _format_cue_text(caption.raw_text, colours))
        lines = [line for line in _utils._split_lines(text)
                 if line.strip(_ASCII_WHITESPACE)]
        # a text with a position tag, as written by earlier versions, keeps
        # it
        if not _POSITION_TAG.search(text):
            lines[0] = _position_tag(caption.settings) + lines[0]
        index += 1
        output.extend([
            f'{index}',
            '{} --> {}'.format(*map(lambda x: x.replace('.', ','),
                                    (caption.start, caption.end))
                               ),
            *lines,
            ''
            ])
    f.write('\n'.join(output))
