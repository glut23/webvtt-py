"""Models module."""

__all__ = [
    'Timestamp', 'Caption', 'CueSettings', 'Region', 'Style', 'ParseIssue',
    'ValidationIssue', 'escape'
    ]

import bisect
import copy
import datetime
import decimal
import fractions
import functools
import html
import math
import operator
import re
import typing
from collections.abc import Callable, Generator, Iterable, Iterator, Sequence
from dataclasses import dataclass

from .errors import MalformedCaptionError, MalformedRegionError
from ._utils import _split_lines

# a context of our own, so rounding does not depend on the decimal context
# of the caller
_DECIMAL_CONTEXT = decimal.Context()

# the largest timestamp, 9999999999:59:59.999, as hours have up to 10 digits,
# far more than any video lasts, so times past it are rejected the same on
# every Python version instead of converting huge numbers, which is slow
# before Python 3.11 and raises ValueError after it
_MAX_MILLISECONDS = 10 ** 10 * 3_600_000 - 1
_OUT_OF_RANGE = 'Time after the largest timestamp 9999999999:59:59.999'


def _time_fields(total: int) -> tuple[int, int, int, int]:
    """Return the hours, minutes, seconds and milliseconds of a time."""
    seconds, milliseconds = divmod(total, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return hours, minutes, seconds, milliseconds


@functools.total_ordering
class Timestamp:
    """An immutable time in milliseconds."""

    __slots__ = ('__total', '__weakref__')

    # hours have up to 10 digits, see _MAX_MILLISECONDS
    _PATTERN = re.compile(
        r'(?:([0-9]{1,10}):)?([0-9]{1,2}):([0-9]{1,2})\.([0-9]{1,3})'
        )

    def __init__(
            self,
            hours: int = 0,
            minutes: int = 0,
            seconds: int = 0,
            milliseconds: int = 0
            ):
        """
        Initialize from time fields, carrying values over their range.

        :raises TypeError: if a field is not an ``int``
        :raises MalformedCaptionError: if the total is before zero or
            after the largest timestamp
        """
        # Inspect the slot, bypassing a subclass's missing-attribute fallback.
        try:
            object.__getattribute__(self, '_Timestamp__total')
        except AttributeError:
            pass
        else:
            raise AttributeError('Timestamp is immutable')
        if any(type(field) is not int
               for field in (hours, minutes, seconds, milliseconds)):
            raise TypeError('Timestamp fields must be integers')
        total = ((hours * 60 + minutes) * 60 + seconds) * 1000 + milliseconds
        if total < 0:
            raise MalformedCaptionError('Timestamp before zero')
        if total > _MAX_MILLISECONDS:
            raise MalformedCaptionError(_OUT_OF_RANGE)
        self.__total = total

    @property
    def hours(self) -> int:
        """Return the hours."""
        return self.__total // 3_600_000

    @property
    def minutes(self) -> int:
        """Return the minutes within the hour."""
        return self.__total // 60_000 % 60

    @property
    def seconds(self) -> int:
        """Return the seconds within the minute."""
        return self.__total // 1000 % 60

    @property
    def milliseconds(self) -> int:
        """Return the milliseconds within the second."""
        return self.__total % 1000

    def __str__(self) -> str:
        """Return the string representation of the timestamp."""
        return '%02d:%02d:%02d.%03d' % self.to_tuple()

    def to_tuple(self) -> tuple[int, int, int, int]:
        """Return the timestamp in tuple form."""
        return _time_fields(self.__total)

    def __repr__(self) -> str:
        """Return the timestamp with its normalized fields."""
        hours, minutes, seconds, milliseconds = self.to_tuple()
        return (f'{self.__class__.__name__}(hours={hours}, minutes={minutes}, '
                f'seconds={seconds}, milliseconds={milliseconds})')

    def __hash__(self) -> int:
        """Hash the time represented by the timestamp."""
        return hash(self.__total)

    def __reduce_ex__(
            self,
            protocol: typing.SupportsIndex
            ) -> str | tuple[typing.Any, ...]:
        """Keep slots and any subclass state with every pickle protocol."""
        if type(self) is Timestamp:
            return Timestamp.from_milliseconds, (self.__total,)
        # The legacy object reducer rejects slots. Its newer reconstruction
        # tuple can also be serialized by a protocol 0 or 1 pickler.
        return super().__reduce_ex__(max(2, operator.index(protocol)))

    def __eq__(self, other: object) -> bool:
        """Compare equality with other object."""
        if not isinstance(other, Timestamp):
            return NotImplemented
        return self.__total == other.__total

    def __lt__(self, other: 'Timestamp') -> bool:
        """Compare less than with other object."""
        if not isinstance(other, Timestamp):
            return NotImplemented
        return self.__total < other.__total

    @classmethod
    def from_string(cls, value: str) -> 'Timestamp':
        """
        Return a `Timestamp` instance from a string value.

        The fields can be shorter than the WebVTT format requires, as in
        ``0:1:5.2``, and the fraction of a second is padded on the right so
        ``.2`` is read as 200 milliseconds. The hours can have up to 10
        digits.

        :param value: the timestamp in ``[hh:]mm:ss.mmm`` format
        :returns: a `Timestamp` instance

        :raises MalformedCaptionError: if the timestamp is not valid
        """
        if type(value) is not str:
            raise MalformedCaptionError(f'Invalid timestamp {value!r}')

        match = cls._PATTERN.fullmatch(value)
        if not match:
            raise MalformedCaptionError(f'Invalid timestamp {value!r}')

        hours, minutes, seconds, fraction = match.groups()
        minutes, seconds = int(minutes), int(seconds)
        if minutes > 59 or seconds > 59:
            raise MalformedCaptionError(f'Invalid timestamp {value!r}')

        total = ((int(hours or 0) * 60 + minutes) * 60 + seconds) * 1000
        return cls._from_milliseconds(total + int(fraction.ljust(3, '0')))

    @classmethod
    def from_seconds(cls, value: float) -> 'Timestamp':
        """
        Return a `Timestamp` instance from a number of seconds.

        The value is rounded to the nearest millisecond as written, with
        halves rounded up, so ``1.9996`` and ``1.9995`` are read as
        ``00:00:02.000``.

        :param value: the timestamp in seconds
        :returns: a `Timestamp` instance

        :raises MalformedCaptionError: if the value is not a finite number
            of seconds greater than or equal to zero, or is after the
            largest timestamp
        """
        if (
                type(value) is bool or
                not isinstance(value, (int, float)) or
                not _is_finite(value) or
                value < 0
                ):
            raise MalformedCaptionError(f'Invalid timestamp {value!r}')

        try:
            return cls._from_milliseconds(_in_milliseconds(value))
        except ValueError as error:
            raise MalformedCaptionError(str(error)) from None

    @classmethod
    def from_milliseconds(cls, value: int) -> 'Timestamp':
        """
        Return a `Timestamp` instance from a number of milliseconds.

        :param value: the timestamp in milliseconds, an ``int`` greater than
            or equal to zero
        :returns: a `Timestamp` instance

        :raises MalformedCaptionError: if the value is not an ``int``, is
            before zero or is after the largest timestamp
        """
        if type(value) is not int or value < 0:
            raise MalformedCaptionError(f'Invalid timestamp {value!r}')
        if value > _MAX_MILLISECONDS:
            raise MalformedCaptionError(_OUT_OF_RANGE)
        return cls._from_milliseconds(value)

    @classmethod
    def _from_milliseconds(cls, value: int) -> 'Timestamp':
        """
        Return a `Timestamp` instance from a number of milliseconds.

        :param value: the timestamp in milliseconds, zero or greater
        :returns: a `Timestamp` instance

        :raises ValueError: if the value is after the largest timestamp
        """
        if value > _MAX_MILLISECONDS:
            raise ValueError(_OUT_OF_RANGE)

        if cls is not Timestamp:
            # A subclass may initialize more than the time fields.
            return cls(*_time_fields(value))
        timestamp = object.__new__(cls)
        timestamp.__total = value
        return timestamp

    def in_seconds(self) -> int:
        """
        Return the timestamp in seconds.

        The milliseconds are left out, use `in_milliseconds` for the exact
        value.
        """
        return self.__total // 1000

    def in_milliseconds(self) -> int:
        """Return the timestamp in milliseconds."""
        return self.__total


def _is_finite(value: float | fractions.Fraction) -> bool:
    """
    Return whether a number is finite.

    Integers and fractions are always finite, and are not passed to
    ``math.isfinite``, which raises OverflowError for those too large to
    convert to a float.
    """
    return not isinstance(value, float) or math.isfinite(value)


def _in_milliseconds(value: float | datetime.timedelta) -> int:
    """
    Return a number of seconds or a ``timedelta`` in milliseconds.

    The value is rounded to the nearest millisecond with halves rounded away
    from zero. A float is rounded as written, from its shortest
    representation, so ``259.0395`` is 259040 milliseconds although the
    closest float is slightly smaller. A number past the range of a
    timestamp, in either direction, is returned as one millisecond past it,
    as converting a huge number can overflow.

    :param value: a finite number of seconds or a ``timedelta``
    :returns: the value in milliseconds
    """
    if isinstance(value, datetime.timedelta):
        seconds = decimal.Decimal(
            value // datetime.timedelta(microseconds=1)
            ).scaleb(-6, context=_DECIMAL_CONTEXT)
    elif abs(value) >= (_MAX_MILLISECONDS + 1) // 1000:
        return _MAX_MILLISECONDS + 1 if value > 0 else -_MAX_MILLISECONDS - 1
    elif isinstance(value, float):
        seconds = decimal.Decimal(float.__repr__(value))
    else:
        seconds = decimal.Decimal(value)

    return int(
        seconds.scaleb(3, context=_DECIMAL_CONTEXT).to_integral_value(
            rounding=decimal.ROUND_HALF_UP,
            context=_DECIMAL_CONTEXT
            )
        )


def _offset_in_milliseconds(
        offset: float | datetime.timedelta,
        name: str = 'offset'
        ) -> int:
    """
    Return a shift offset in milliseconds.

    :param offset: a number of seconds or a ``timedelta``
    :param name: what the value is, for the error messages
    :returns: the offset rounded to the nearest millisecond, halves away
        from zero

    :raises TypeError: if the offset is not a number or a ``timedelta``
    :raises ValueError: if the offset is not finite
    """
    if isinstance(offset, datetime.timedelta):
        return _in_milliseconds(offset)

    if type(offset) is bool or not isinstance(offset, (int, float)):
        raise TypeError(f'Invalid {name} {offset!r}')

    if not _is_finite(offset):
        raise ValueError(f'Invalid {name} {offset!r}')

    return _in_milliseconds(offset)


# a time in the captions, which public signatures write out in full
_Position = str | Timestamp | float | datetime.timedelta


def _position_in_milliseconds(value: _Position) -> int:
    """
    Return a position in the captions in milliseconds.

    :param value: a timestamp, as a string or a `Timestamp`, a number of
        seconds or a ``timedelta``
    :returns: the position rounded to the nearest millisecond, halves away
        from zero

    :raises MalformedCaptionError: if the timestamp string is not valid
    :raises TypeError: if the value is not of a supported type
    :raises ValueError: if the value is not finite, is before zero or is
        after the largest timestamp
    """
    if isinstance(value, str):
        return Timestamp.from_string(value).in_milliseconds()

    if isinstance(value, Timestamp):
        return value.in_milliseconds()

    milliseconds = _offset_in_milliseconds(value, name='timestamp')
    # A position just before zero can round to zero milliseconds.
    if (value.days if isinstance(value, datetime.timedelta) else value) < 0:
        raise ValueError(f'Invalid timestamp {value!r}')
    if milliseconds > _MAX_MILLISECONDS:
        raise ValueError(_OUT_OF_RANGE)

    return milliseconds


def _to_timestamp(value: _Position) -> Timestamp:
    """
    Return a time of a caption or of a range as a `Timestamp`.

    :param value: a timestamp, as a string or a `Timestamp`, a number of
        seconds or a ``timedelta``
    :returns: the time rounded to the nearest millisecond, halves away from
        zero

    :raises MalformedCaptionError: if the value is not of a supported type,
        is not finite, is before zero or is after the largest timestamp
    """
    if isinstance(value, str):
        return Timestamp.from_string(value)
    if isinstance(value, Timestamp):
        return value

    try:
        milliseconds = _position_in_milliseconds(value)
    except (TypeError, ValueError) as error:
        raise MalformedCaptionError(str(error)) from None

    return Timestamp._from_milliseconds(milliseconds)


def _optional_timestamp(
        value: _Position | None
        ) -> Timestamp | None:
    """
    Return a time that may be missing as a `Timestamp`.

    :param value: the time, or None or an empty string when it is missing,
        as times were only strings before and an empty one was accepted
    :returns: the time as with `_to_timestamp`, or None when it is missing

    :raises MalformedCaptionError: if the value is not a valid time
    """
    if isinstance(value, str):
        return Timestamp.from_string(value) if value else None
    if value is None:
        return None
    return _to_timestamp(value)


def _time_or_zero(value: _Position | None) -> Timestamp:
    """
    Return a time that may be missing as a `Timestamp`, or zero.

    :param value: the time, or None or an empty string when it is missing
    :returns: the time as with `_to_timestamp`, or ``00:00:00.000`` when it
        is missing

    :raises MalformedCaptionError: if the value is not a valid time
    """
    timestamp = _optional_timestamp(value)
    return Timestamp._from_milliseconds(0) if timestamp is None else timestamp


def _divide_rounded(numerator: int, denominator: int) -> int:
    """
    Divide two integers rounding to the nearest integer, halves away from zero.

    :param numerator: the dividend
    :param denominator: the divisor, greater than zero
    :returns: the rounded quotient
    """
    quotient, remainder = divmod(abs(numerator), denominator)
    quotient += 2 * remainder >= denominator
    return quotient if numerator >= 0 else -quotient


def _sync_mapping(
        points: Sequence[Sequence[_Position]]
        ) -> Callable[[int], int]:
    """
    Return the function mapping times in milliseconds for sync points.

    Times are mapped along the line between the two neighbouring points,
    and before the first or after the last point along the line of the
    outermost points.

    :param points: two or more ``(from, to)`` pairs
    :returns: the mapping of milliseconds to milliseconds

    :raises MalformedCaptionError: if a timestamp string is not valid
    :raises TypeError: if a point is not a pair of supported values
    :raises ValueError: if there are fewer than two points, two points have
        the same ``from`` time, or the points would change the order of the
        captions
    """
    if len(points) < 2:
        raise ValueError('At least two sync points are required')

    pairs = sorted(_sync_point(point) for point in points)
    for (from_1, to_1), (from_2, to_2) in zip(pairs, pairs[1:]):
        if from_1 == from_2:
            raise ValueError(
                'Two sync points have the same time '
                f'{Timestamp._from_milliseconds(from_1)}'
                )
        if to_1 >= to_2:
            raise ValueError(
                'Sync points must keep the order of the captions, '
                f'{Timestamp._from_milliseconds(from_1)} is moved to '
                f'{Timestamp._from_milliseconds(to_1)} but '
                f'{Timestamp._from_milliseconds(from_2)} to '
                f'{Timestamp._from_milliseconds(to_2)}'
                )

    from_times = [from_time for from_time, _ in pairs]

    def mapping(milliseconds: int) -> int:
        index = bisect.bisect_right(from_times, milliseconds) - 1
        index = min(max(index, 0), len(pairs) - 2)
        (from_1, to_1), (from_2, to_2) = pairs[index], pairs[index + 1]
        return _divide_rounded(
            to_1 * (from_2 - from_1) + (milliseconds - from_1) * (to_2 - to_1),
            from_2 - from_1
            )

    return mapping


def _sync_point(point: Sequence[_Position]) -> tuple[int, int]:
    """
    Return a ``(from, to)`` sync point in milliseconds.

    :param point: a pair of positions
    :returns: the pair in milliseconds

    :raises TypeError: if the point is not a pair
    """
    if not isinstance(point, (tuple, list)) or len(point) != 2:
        raise TypeError(f'Invalid sync point {point!r}')

    return (_position_in_milliseconds(point[0]),
            _position_in_milliseconds(point[1]))


# a frame rate, which public signatures write out in full
_FrameRate = float | fractions.Fraction


def _framerate_mapping(
        from_fps: _FrameRate,
        to_fps: _FrameRate
        ) -> Callable[[int], int]:
    """
    Return the function mapping times in milliseconds between frame rates.

    :param from_fps: the frame rate the captions are timed for
    :param to_fps: the frame rate of the video
    :returns: the mapping of milliseconds to milliseconds

    :raises TypeError: if a frame rate is not a number
    :raises ValueError: if a frame rate is not finite or not above zero
    """
    ratio = _frame_rate(from_fps) / _frame_rate(to_fps)
    return lambda milliseconds: _divide_rounded(
        milliseconds * ratio.numerator,
        ratio.denominator
        )


def _frame_rate(value: _FrameRate) -> fractions.Fraction:
    """
    Return a frame rate as an exact fraction, as written.

    :param value: the frame rate, e.g. ``25``, ``23.976`` or
        ``Fraction(24000, 1001)``
    :returns: the frame rate as a fraction

    :raises TypeError: if the frame rate is not a number
    :raises ValueError: if the frame rate is not finite or not above zero
    """
    if (
            type(value) is bool or
            not isinstance(value, (int, float, fractions.Fraction))
            ):
        raise TypeError(f'Invalid frame rate {value!r}')

    if not _is_finite(value) or value <= 0:
        raise ValueError(f'Invalid frame rate {value!r}')

    if isinstance(value, float):
        return fractions.Fraction(decimal.Decimal(float.__repr__(value)))

    return fractions.Fraction(value)


class _CueTag(typing.NamedTuple):
    """
    A cue tag of cue text, as read by `_iter_cue_text_tokens`.

    The name of a start tag ends at the first ``.`` or ASCII whitespace,
    and its classes are the parts after each ``.`` up to the first ASCII
    whitespace, with any character. The annotation is the rest of the tag,
    with leading and trailing ASCII whitespace removed and each run of it
    replaced with a single space, as in the WebVTT cue text parsing rules.
    The name of an end tag is the text after the ``/``, without leading
    and trailing ASCII whitespace.
    """

    #: the text between ``<`` and ``>``, as written
    content: str
    kind: typing.Literal['start', 'end', 'timestamp']
    #: the name of a start or end tag, empty for a timestamp tag
    name: str = ''
    #: the classes of a start tag
    classes: tuple[str, ...] = ()
    #: the annotation of a start tag, such as the name of a voice
    annotation: str = ''


# ASCII whitespace, which WebVTT treats as spaces, as between cue settings
# and in cue tags
_ASCII_WHITESPACE = ' \t\n\f\r'
_SETTINGS_SEPARATOR = re.compile(f'[{_ASCII_WHITESPACE}]+')
# a start tag: its name and classes, up to the first whitespace, and the
# annotation after the whitespace
_START_TAG = re.compile(
    f'([^{_ASCII_WHITESPACE}]*)[{_ASCII_WHITESPACE}]*(.*)', re.DOTALL
    )


def _scan_cue_text(
        text: str,
        *,
        tag_start: re.Pattern[str] | None = None
        ) -> Generator[tuple[str, bool], None, None]:
    """
    Iterate the text and the content of the cue tags of cue text.

    A tag runs from a ``<`` to the next ``>``, also across line breaks. A
    ``<`` without a ``>`` after it is part of the text. The scan stops at
    the first one, as no later ``<`` in the text has a ``>`` after it
    either, which keeps it linear in the length of the text.

    :param text: the cue text
    :param tag_start: a pattern restricting tag starts, as for SRT, or
        None to treat every less-than sign as a tag start
    :returns: tuples of the text or the tag content, as written, and true
        for a tag
    """
    pos = 0
    while True:
        if tag_start is None:
            start = text.find('<', pos)
        else:
            match = tag_start.search(text, pos)
            start = match.start() if match is not None else -1
        if start < 0:
            break
        end = text.find('>', start + 1)
        if end < 0:
            break
        if start > pos:
            yield text[pos:start], False
        yield text[start + 1:end], True
        pos = end + 1
    if pos < len(text):
        yield text[pos:], False


def _iter_cue_text_tokens(
        text: str,
        *,
        tag_start: re.Pattern[str] | None = None
        ) -> Generator[str | _CueTag, None, None]:
    """
    Iterate the text and the cue tags of cue text.

    The tags are found as by `_scan_cue_text`, and the text is given as
    written, with its character references.

    :param text: the cue text
    :param tag_start: the tag start pattern of `_scan_cue_text`, if any
    :returns: the text between the tags, as strings, and the tags, as
        `_CueTag`
    """
    for token, is_tag in _scan_cue_text(text, tag_start=tag_start):
        yield _cue_tag(token) if is_tag else token


def _cue_tag(content: str) -> _CueTag:
    """
    Read a cue tag.

    :param content: the text between ``<`` and ``>``
    :returns: the tag
    """
    if content.startswith('/'):
        return _CueTag(content, 'end', content[1:].strip(_ASCII_WHITESPACE))
    if content and content[0] in '0123456789':
        return _CueTag(content, 'timestamp')
    match = _START_TAG.match(content)
    # always matches, as every part can be empty
    assert match is not None
    name, *classes = match[1].split('.')
    annotation = match[2]
    if annotation:
        annotation = _SETTINGS_SEPARATOR.sub(' ', annotation).rstrip(' ')
    return _CueTag(content, 'start', name, tuple(classes), annotation)


_NUMERIC_REFERENCE = re.compile(r'&#([xX][0-9a-fA-F]+|[0-9]+);?')


def _unescape_numeric_reference(match: re.Match[str]) -> str:
    """Resolve a numeric reference without discarding valid code points."""
    digits = match[1]
    base, max_digits = 10, 7
    if digits[0] in 'xX':
        digits = digits[1:]
        base, max_digits = 16, 6
    digits = digits.lstrip('0')
    # Bound int() conversion, keeping the value of long leading zeroes.
    if len(digits) > max_digits:
        return '\ufffd'
    value = int(digits or '0', base)
    resolved = html.unescape(f'&#{value};')
    # HTML reports controls and noncharacters as parse errors but keeps
    # them. html.unescape drops some instead; keep their code points.
    if resolved == '':
        return chr(value)
    return resolved


def _unescape_cue_text(text: str) -> str:
    """Decode character references in a text token or a tag annotation."""
    output = []
    pos = 0
    for match in _NUMERIC_REFERENCE.finditer(text):
        output.append(html.unescape(text[pos:match.start()]))
        output.append(_unescape_numeric_reference(match))
        pos = match.end()
    output.append(html.unescape(text[pos:]))
    # Do not decode the joined result: a numeric reference can yield '&'.
    return ''.join(output)


def _voice(token: str | _CueTag) -> str | None:
    """
    Return the voice of a voice span start tag.

    :param token: a token of `_iter_cue_text_tokens`
    :returns: the voice, or None when the token is not a ``v`` start tag
        with a name
    """
    if (isinstance(token, _CueTag) and token.kind == 'start'
            and token.name == 'v'):
        # References can introduce whitespace after the tag was read.
        name = _SETTINGS_SEPARATOR.sub(
            ' ', _unescape_cue_text(token.annotation)
            ).strip(' ')
        return name if name else None
    return None


_PERCENTAGE = re.compile(r'[0-9]+(?:\.[0-9]+)?%')
_LINE_NUMBER = re.compile(r'-?[0-9]+')
_NUMBER_OF_LINES = re.compile(r'[0-9]+')


def _is_percentage(value: str) -> bool:
    """Return whether the value is a WebVTT percentage from 0 to 100."""
    return bool(_PERCENTAGE.fullmatch(value)) and float(value[:-1]) <= 100


def _is_valid_line(value: str) -> bool:
    """Return whether the value is valid for the line cue setting."""
    line, separator, alignment = value.partition(',')
    return (
        (_is_percentage(line) or bool(_LINE_NUMBER.fullmatch(line))) and
        (not separator or alignment in ('start', 'center', 'end'))
        )


def _is_valid_position(value: str) -> bool:
    """Return whether the value is valid for the position cue setting."""
    position, separator, alignment = value.partition(',')
    return (
        _is_percentage(position) and
        (not separator or
         alignment in ('line-left', 'center', 'line-right'))
        )


def _is_valid_anchor(value: str) -> bool:
    """Return whether the value is two percentages separated by a comma."""
    x, separator, y = value.partition(',')
    return bool(separator) and _is_percentage(x) and _is_percentage(y)


def _is_valid_identifier(value: str) -> bool:
    """Return whether the value is a valid region identifier."""
    return (
        bool(value) and
        '-->' not in value and
        not _SETTINGS_SEPARATOR.search(value)
        )


def _split_setting(setting: str) -> tuple[str, str] | None:
    """
    Split a setting in name and value at its first colon.

    :param setting: a setting as written, e.g. ``line:0``
    :returns: the name and value, or None when there is no colon or it is
        the first or last character
    """
    name, _, value = setting.partition(':')
    if not name or not value:
        return None
    return name, value


def _setting_name(setting: str) -> str | None:
    """Return the name of a setting, or None when it has no name."""
    parts = _split_setting(setting)
    return parts[0] if parts else None


def _setting_property(name: str, doc: str) -> property:
    """Return a property to get and set the setting with that name."""
    return property(
        lambda self: self._get(name),
        lambda self, value: self._set(name, value),
        doc=doc
        )


_SettingsT = typing.TypeVar('_SettingsT', bound='_Settings')


class _Settings:
    """
    Base for settings written as ``name:value`` and separated by spaces.

    The settings are kept as written and in their original order, so they
    are written back the same, including those that are not valid or not
    known. A property returns the value of its setting when it is valid,
    the last valid one when it is repeated, and validates a new value.
    """

    _VALIDATORS: typing.ClassVar[dict[str, Callable[[str], bool]]] = {}

    # what a setting is called in error messages
    _KIND = 'setting'
    # the error raised for settings that are not valid
    _ERROR: typing.ClassVar[type[MalformedCaptionError]] = (
        MalformedCaptionError
        )

    def __init__(self) -> None:
        """Initialize without settings."""
        self._settings: list[str] = []

    def _set_given(self, **values: str | None) -> None:
        """
        Set the settings that are given, in order.

        The settings that are None are not set, as there are none to
        remove yet, which keeps creating empty settings fast.

        :raises MalformedCaptionError: if a value is not valid
        """
        for name, value in values.items():
            if value is not None:
                setattr(self, name, value)

    @classmethod
    def from_string(
            cls: type[_SettingsT],
            value: str,
            strict: bool = False
            ) -> _SettingsT:
        """
        Return an instance from settings separated by spaces.

        :param value: the settings, e.g. ``line:0 align:start``
        :param strict: raise an error on settings that are not known, not
            valid or repeated instead of keeping them
        :returns: an instance with the settings

        :raises MalformedCaptionError: if the value is not a string, or if
            strict and a setting is not known, not valid or repeated
        """
        if type(value) is not str:
            raise cls._ERROR(f'Invalid {cls._KIND}s {value!r}')

        settings = cls()
        settings._settings = [
            setting
            for setting in _SETTINGS_SEPARATOR.split(value)
            if setting
            ]

        if strict:
            names: set[str] = set()
            for setting in settings._settings:
                parts = _split_setting(setting)
                if (not parts or
                        parts[0] not in cls._VALIDATORS or
                        not cls._VALIDATORS[parts[0]](parts[1])):
                    raise cls._ERROR(f'Invalid {cls._KIND} {setting!r}')
                if parts[0] in names:
                    raise cls._ERROR(f'Repeated {cls._KIND} {setting!r}')
                names.add(parts[0])

        return settings

    def __str__(self) -> str:
        """Return the settings separated by a space."""
        return ' '.join(self._settings)

    def __repr__(self) -> str:
        """Return the string representation of the settings."""
        return f'<{self.__class__.__name__} text={str(self)!r}>'

    def __bool__(self) -> bool:
        """Return whether there is any setting."""
        return bool(self._settings)

    def __iter__(self) -> Iterator[str]:
        """Iterate the settings as written, e.g. ``line:0``."""
        return iter(self._settings)

    def __eq__(self, other: object) -> bool:
        """Compare equality with another object."""
        if not isinstance(other, type(self)):
            return NotImplemented

        return self._settings == other._settings

    def _get(self, name: str) -> str | None:
        """Return the value of the last valid setting with that name."""
        value = None
        for setting in self._settings:
            parts = _split_setting(setting)
            if (parts and
                    parts[0] == name and
                    self._VALIDATORS[name](parts[1])):
                value = parts[1]
        return value

    def _set(self, name: str, value: str | None) -> None:
        """
        Set the setting with that name, or remove it when the value is None.

        Every setting with that name is replaced by a single one where the
        first of them was, or added at the end when there is none.

        :raises MalformedCaptionError: if the value is not valid
        """
        if value is not None and (
                type(value) is not str or
                not self._VALIDATORS[name](value)
                ):
            raise self._ERROR(f'Invalid {name} {self._KIND} {value!r}')

        indexes = [
            index
            for index, setting in enumerate(self._settings)
            if _setting_name(setting) == name
            ]
        for index in reversed(indexes):
            del self._settings[index]
        if value is not None:
            self._settings.insert(
                indexes[0] if indexes else len(self._settings),
                f'{name}:{value}'
                )


class CueSettings(_Settings):
    """
    Representation of the cue settings of a caption.

    The settings are kept as written and in their original order, so they
    are written back the same, including those that are not valid or not
    known. A property returns the value of its setting when it is valid,
    the last valid one when it is repeated, and validates a new value.
    """

    _VALIDATORS = {
        'vertical': lambda value: value in ('rl', 'lr'),
        'line': _is_valid_line,
        'position': _is_valid_position,
        'size': _is_percentage,
        'align': lambda value: value in (
            'start', 'center', 'end', 'left', 'right'
            ),
        'region': _is_valid_identifier,
        }

    _KIND = 'cue setting'

    def __init__(self,
                 *,
                 vertical: str | None = None,
                 line: str | None = None,
                 position: str | None = None,
                 size: str | None = None,
                 align: str | None = None,
                 region: str | None = None
                 ):
        """
        Initialize.

        :param vertical: writing direction, ``rl`` or ``lr``
        :param line: line position, as a line number or a percentage with
            an optional alignment, e.g. ``-1`` or ``10%,end``
        :param position: position as a percentage with an optional
            alignment, e.g. ``50%,line-left``
        :param size: size as a percentage, e.g. ``80%``
        :param align: text alignment, ``start``, ``center``, ``end``,
            ``left`` or ``right``
        :param region: identifier of a region

        :raises MalformedCaptionError: if a value is not valid
        """
        super().__init__()
        self._set_given(vertical=vertical,
                        line=line,
                        position=position,
                        size=size,
                        align=align,
                        region=region
                        )

    @classmethod
    def from_string(cls, value: str, strict: bool = False) -> 'CueSettings':
        """
        Return a `CueSettings` instance from the settings of a cue.

        :param value: the cue settings, e.g. ``line:0 align:start``
        :param strict: raise an error on settings that are not known, not
            valid or repeated instead of keeping them
        :returns: a `CueSettings` instance

        :raises MalformedCaptionError: if the value is not a string, or if
            strict and a setting is not known, not valid or repeated
        """
        return super().from_string(value, strict)

    vertical = _setting_property(
        'vertical',
        'Writing direction, ``rl`` or ``lr``.'
        )
    line = _setting_property(
        'line',
        'Line position, as a line number or a percentage with an optional '
        'alignment.'
        )
    position = _setting_property(
        'position',
        'Position as a percentage with an optional alignment.'
        )
    size = _setting_property('size', 'Size as a percentage.')
    align = _setting_property(
        'align',
        'Text alignment, ``start``, ``center``, ``end``, ``left`` or '
        '``right``.'
        )
    region = _setting_property('region', 'Identifier of a region.')


def _to_cue_settings(
        value: str | CueSettings | None
        ) -> CueSettings:
    """
    Return a new `CueSettings` instance from the value.

    :param value: the cue settings as a string, a `CueSettings` instance
        that is copied, or None for no settings
    :returns: a `CueSettings` instance

    :raises MalformedCaptionError: if the value is not a string, a
        `CueSettings` instance or None
    """
    if isinstance(value, CueSettings):
        settings = CueSettings()
        settings._settings = list(value._settings)
        return settings
    if value is None:
        return CueSettings()
    return CueSettings.from_string(value)


def escape(text: str) -> str:
    """
    Escape plain text as cue text.

    ``&``, ``<`` and ``>`` become the character references ``&amp;``,
    ``&lt;`` and ``&gt;``, so the text is shown as it is instead of being
    read as cue tags or character references. Use it for plain text given
    to `Caption` or `Caption.raw_text`, which take cue text, as in
    ``Caption(text=f'<b>{webvtt.escape(name)}</b>')``.

    :param text: the plain text
    :returns: the text as cue text

    :raises TypeError: if the text is not a string
    """
    if not isinstance(text, str):
        raise TypeError(f'Expected the text as a string, got {text!r}')
    return (text.replace('&', '&amp;')
            .replace('<', '&lt;')
            .replace('>', '&gt;'))


class Caption:
    """Representation of a caption."""

    def __init__(
            self,
            start: str | Timestamp | float | datetime.timedelta | None = None,
            end: str | Timestamp | float | datetime.timedelta | None = None,
            text: str | Sequence[str] | None = None,
            identifier: str | None = None,
            settings: str | CueSettings | None = None
            ):
        """
        Initialize.

        :param start: start time of the caption, a timestamp string, a
            `Timestamp`, a number of seconds or a ``timedelta``, rounded to
            the nearest millisecond. Default: ``00:00:00.000``
        :param end: end time of the caption, as the start time
        :param text: cue text or a sequence of its lines. As with `raw_text`,
            cue tags and character references are accepted.
        :param identifier: optional identifier
        :param settings: optional cue settings, as a string such as
            ``line:0 align:start`` or a `CueSettings` instance

        :raises MalformedCaptionError: if start or end are not valid, or
            settings is not a string, a `CueSettings` instance or None
        :raises TypeError: if text is not a string or a sequence of strings
        """
        self._start_time = _time_or_zero(start)
        self._end_time = _time_or_zero(end)
        self.identifier = identifier
        self._settings = _to_cue_settings(settings)
        self.lines = _caption_lines([] if text is None else text)
        self.comments: list[str] = []

    @property
    def start_time(self) -> Timestamp:
        """Return the start time of the caption as a `Timestamp`."""
        return self._start_time

    @start_time.setter
    def start_time(
            self,
            value: str | Timestamp | float | datetime.timedelta
            ) -> None:
        """
        Set the start time of the caption.

        :param value: a `Timestamp`, or what `start` takes
        :raises MalformedCaptionError: if the value is not a valid time
        """
        self._start_time = _to_timestamp(value)

    @property
    def end_time(self) -> Timestamp:
        """Return the end time of the caption as a `Timestamp`."""
        return self._end_time

    @end_time.setter
    def end_time(
            self,
            value: str | Timestamp | float | datetime.timedelta
            ) -> None:
        """
        Set the end time of the caption, as `start_time` sets the start.

        :param value: a `Timestamp`, or what `end` takes
        :raises MalformedCaptionError: if the value is not a valid time
        """
        self._end_time = _to_timestamp(value)

    def __repr__(self) -> str:
        """Return the string representation of the caption."""
        cleaned_text = self.text.replace('\n', '\\n')
        return (f'<{self.__class__.__name__} '
                f'start={self.start!r} '
                f'end={self.end!r} '
                f'text={cleaned_text!r} '
                f'identifier={self.identifier!r} '
                f'settings={str(self.settings)!r}>'
                )

    def __str__(self) -> str:
        """Return a readable representation of the caption."""
        cleaned_text = self.text.replace('\n', '\\n')
        return f'{self.start} {self.end} {cleaned_text}'

    def __eq__(self, other: object) -> bool:
        """Compare equality with another object."""
        if not isinstance(other, type(self)):
            return NotImplemented

        return (self.start == other.start and
                self.end == other.end and
                self.raw_text == other.raw_text and
                self.identifier == other.identifier and
                self.settings == other.settings
                )

    @property
    def start(self) -> str:
        """Return the start time of the caption."""
        return str(self.start_time)

    @start.setter
    def start(
            self,
            value: str | Timestamp | float | datetime.timedelta
            ) -> None:
        """
        Set the start time of the caption.

        :param value: a timestamp string, a `Timestamp`, a number of seconds
            or a ``timedelta``, rounded to the nearest millisecond

        :raises MalformedCaptionError: if the value is not a valid time
        """
        self.start_time = value

    @property
    def end(self) -> str:
        """Return the end time of the caption."""
        return str(self.end_time)

    @end.setter
    def end(
            self,
            value: str | Timestamp | float | datetime.timedelta
            ) -> None:
        """
        Set the end time of the caption.

        :param value: a timestamp string, a `Timestamp`, a number of seconds
            or a ``timedelta``, rounded to the nearest millisecond

        :raises MalformedCaptionError: if the value is not a valid time
        """
        self.end_time = value

    @property
    def settings(self) -> CueSettings:
        """Return the cue settings of the caption."""
        return self._settings

    @settings.setter
    def settings(self, value: str | CueSettings | None) -> None:
        """
        Set the cue settings of the caption, or clear them when None.

        A `CueSettings` instance is copied, so it is not shared with the
        caption it may come from.

        :raises MalformedCaptionError: if the value is not a string, a
            `CueSettings` instance or None
        """
        self._settings = _to_cue_settings(value)

    @property
    def start_in_seconds(self) -> int:
        """Return the start time of the caption in seconds."""
        return self.start_time.in_seconds()

    @property
    def end_in_seconds(self) -> int:
        """Return the end time of the caption in seconds."""
        return self.end_time.in_seconds()

    @property
    def start_in_milliseconds(self) -> int:
        """Return the start time of the caption in milliseconds."""
        return self.start_time.in_milliseconds()

    @property
    def end_in_milliseconds(self) -> int:
        """Return the end time of the caption in milliseconds."""
        return self.end_time.in_milliseconds()

    @property
    def duration(self) -> float:
        """
        Return the duration of the caption in seconds.

        It is 0 for a caption that ends before it starts.
        """
        return max(
            self.end_in_milliseconds - self.start_in_milliseconds, 0
            ) / 1000

    def copy(self) -> 'Caption':
        """
        Return a copy of the caption that shares nothing with it.

        Changing the times, lines, settings or comments of the copy leaves
        the caption unchanged, unlike ``copy.copy``, which shares them.
        """
        return copy.deepcopy(self)

    def shift(
            self,
            offset: float | datetime.timedelta,
            *,
            retime_tags: bool = False
            ) -> None:
        """
        Shift the start and end time of the caption.

        The offset is rounded to the nearest millisecond, halves away from
        zero, and a timestamp that would fall before zero is set to
        ``00:00:00.000``.

        :param offset: a number of seconds or a ``timedelta``, negative
            values move the caption earlier
        :param retime_tags: also shift WebVTT timestamp tags in the cue text

        :raises TypeError: if the offset is not a number or a ``timedelta``
        :raises ValueError: if the offset is not finite, or would move a
            time after the largest timestamp, or timestamp tags do not
            increase strictly inside the caption before or after retiming.
            The caption is left unchanged on error
        """
        offset_ms = _offset_in_milliseconds(offset)
        _retime_captions([self], lambda ms: ms + offset_ms,
                         retime_tags=retime_tags)

    def _retimed(
            self,
            mapping: Callable[[int], int]
            ) -> tuple[Timestamp, Timestamp]:
        """
        Return the start and end time of the caption mapped to new times.

        A time mapped before zero is set to ``00:00:00.000``.

        :param mapping: the function mapping a time in milliseconds to the
            new time in milliseconds
        :returns: the new start and end time

        :raises ValueError: if a time is mapped after the largest timestamp
        """
        return (
            Timestamp._from_milliseconds(
                max(mapping(self.start_time.in_milliseconds()), 0)
                ),
            Timestamp._from_milliseconds(
                max(mapping(self.end_time.in_milliseconds()), 0)
                )
            )

    @property
    def raw_text(self) -> str:
        """Return the text of the caption (including cue tags)."""
        return '\n'.join(self.lines)

    @raw_text.setter
    def raw_text(self, value: str | Sequence[str]) -> None:
        """
        Set the text of the caption as cue text, with its cue tags.

        Plain text can be escaped with `escape` first.

        :param value: the cue text, or a sequence of its lines

        :raises TypeError: if the value is not a string or a sequence of
            strings
        """
        self.lines = _caption_lines(value)

    @property
    def text(self) -> str:
        """Return the text without cue tags, resolving character references."""
        # Decode before joining, so references cannot form across tags.
        return ''.join(
            _unescape_cue_text(token)
            for token in _iter_cue_text_tokens(self.raw_text)
            if isinstance(token, str)
            )

    @text.setter
    def text(self, value: str | Sequence[str]) -> None:
        """
        Set the plain text of the caption.

        Escape ``&``, ``<`` and ``>`` so they display literally.
        Use `raw_text` to set cue tags.

        :param value: the text, or a sequence of its lines

        :raises TypeError: if the value is not a string or a sequence of
            strings
        """
        self.lines = [escape(line) for line in _caption_lines(value)]

    @property
    def voice(self) -> str | None:
        """Return the resolved voice name of the initial voice span, if any."""
        first = next(_iter_cue_text_tokens(self.raw_text), '')
        return _voice(first)

    @property
    def voices(self) -> list[str]:
        """
        Return the voices of every voice span in the text, in order.

        Unlike `voice`, which only reads a voice span at the start of the
        text, the spans can be anywhere in the text, and a voice is
        returned once for each of its spans. The names are read as for
        `voice`, so a caption that starts with a voice span has it first.
        """
        tokens = _iter_cue_text_tokens(self.raw_text)
        return [voice for voice in map(_voice, tokens) if voice is not None]


def _caption_lines(
        text: str | Iterable[str]
        ) -> list[str]:
    """
    Return the lines of the text of a caption.

    :param text: the text, split on its line breaks, or its lines
    :returns: the lines

    :raises TypeError: if the text is not a string or an iterable of strings
    """
    if isinstance(text, str):
        return _split_lines(text)

    # bytes are iterable, as integers
    lines = (list(text)
             if isinstance(text, Iterable) and
             not isinstance(text, (bytes, bytearray))
             else None
             )
    if lines is None or not all(isinstance(line, str) for line in lines):
        raise TypeError(
            f'Expected the text as a string or a sequence of lines, '
            f'got {text!r}'
            )
    return lines


# Cue timestamps require full fields, unlike Timestamp.from_string.
_CUE_TIMESTAMP = re.compile(
    r'(?:[0-9]{2,}:)?[0-5][0-9]:[0-5][0-9]\.[0-9]{3}'
    )


def _timestamp_tag_time(
        token: str,
        caption: Caption,
        previous: int
        ) -> int | None:
    """
    Return a timestamp tag's time in milliseconds, or None for other tags.

    Validation and retiming check the same complete tags in the input.
    The first tag must follow the caption start, and each subsequent tag
    must follow the one before it.

    :raises ValueError: if the time is out of order or outside the caption
    """
    if not _CUE_TIMESTAMP.fullmatch(token):
        return None
    time = Timestamp.from_string(token).in_milliseconds()
    if not previous < time < caption.end_in_milliseconds:
        raise ValueError(
            f'Timestamp tag <{token}> is invalid in the input caption '
            f'{caption.start} --> {caption.end}: tags must increase '
            'strictly between the start and end'
            )
    return time


def _format_timestamp_tag(time: int, width: int) -> str:
    """Keep the hour width and omit hours only where still possible."""
    timestamp = Timestamp._from_milliseconds(time)
    if width == len('00:00.000') and not timestamp.hours:
        return str(timestamp)[3:]
    return str(timestamp).zfill(width)


def _retimed_lines(
        caption: Caption,
        mapping: Callable[[int], int],
        start: Timestamp,
        end: Timestamp,
        *,
        drop_before_zero: bool
        ) -> list[str] | None:
    """Map whole timestamp tags, returning new lines only if changed."""
    original = caption.raw_text
    if '<' not in original:
        return None

    previous_input = caption.start_in_milliseconds
    previous = start.in_milliseconds()
    parts = []
    for token, is_tag in _scan_cue_text(original):
        if not is_tag:
            parts.append(token)
            continue
        input_time = _timestamp_tag_time(token, caption, previous_input)
        if input_time is not None:
            previous_input = input_time
            time = mapping(input_time)
            if drop_before_zero and time <= 0:
                continue
            if not previous < time < end.in_milliseconds():
                raise ValueError(
                    f'Timestamp tag <{token}> would not increase strictly '
                    f'inside the caption {start} --> {end}'
                    )
            previous = time
            token = _format_timestamp_tag(time, len(token))
        parts.append(f'<{token}>')

    return _changed_lines(original, ''.join(parts))


def _changed_lines(original: str, updated: str) -> list[str] | None:
    """Omit lines emptied by dropping tags, as they would end the cue."""
    if original == updated:
        return None
    pairs = zip(original.split('\n'), updated.split('\n'))
    return [line for old, line in pairs if line or not old]


def _retime_captions(
        captions: Iterable[Caption],
        mapping: Callable[[int], int],
        *,
        retime_tags: bool,
        drop_before_zero: bool = False
        ) -> None:
    """
    Change the start and end time of the captions with a mapping.

    The new times of every caption are computed before any caption is
    changed, so the captions are left unchanged when one cannot be.

    :param captions: the captions to change
    :param mapping: the function mapping a time in milliseconds to the new
        time in milliseconds

    :param retime_tags: also map timestamp tags in the text
    :param drop_before_zero: skip removed captions and drop timestamp
        tags shifted to or before zero in the ones that are kept

    :raises ValueError: if a time is mapped after the largest timestamp
        or tags would not increase strictly inside a caption
    """
    captions = list(captions)
    times = [caption._retimed(mapping) for caption in captions]
    edits = []
    if retime_tags:
        for caption, (start, end) in zip(captions, times):
            if drop_before_zero and not end.in_milliseconds():
                continue
            lines = _retimed_lines(caption, mapping, start, end,
                                   drop_before_zero=drop_before_zero)
            if lines is not None:
                edits.append((caption, lines))

    for caption, (start_time, end_time) in zip(captions, times):
        caption.start_time, caption.end_time = start_time, end_time
    for caption, lines in edits:
        caption.lines = lines


# the separators of the fields of an SRT or SBV timing
_TIMING_FIELDS = re.compile('[:,.]')


def _timing_in_milliseconds(value: str) -> int:
    """
    Return the milliseconds of a SRT or SBV timestamp.

    As in most SRT readers, the separator before the milliseconds can be a
    comma or a dot, the milliseconds are read as a number, so ``07,5`` is 5
    milliseconds, and fields over their range carry over, so ``07,1500``
    is 8.5 seconds.

    :param value: the timestamp in ``hh:mm:ss,mmm`` format
    :returns: the timestamp in milliseconds

    :raises ValueError: if a field is past the range of a timestamp
    """
    fields = _TIMING_FIELDS.split(value)
    # a field with more than 17 significant digits is past the largest
    # timestamp whatever its unit, so it is rejected without converting it
    if (max(map(len, fields)) > 17 and
            any(len(field.lstrip('0')) > 17 for field in fields)):
        raise ValueError(_OUT_OF_RANGE)

    hours, minutes, seconds, milliseconds = map(int, fields)
    return ((hours * 60 + minutes) * 60 + seconds) * 1000 + milliseconds


def _caption_from_timings(
        start: str,
        end: str,
        lines: Sequence[str]
        ) -> Caption | None:
    """
    Return a caption from the cue timings of SRT or SBV.

    :param start: the start time in ``hh:mm:ss,mmm`` format
    :param end: the end time in ``hh:mm:ss,mmm`` format
    :param lines: the lines of the caption text
    :returns: a `Caption` instance, or None if a time cannot be read or
        is after the largest timestamp
    """
    try:
        start_time = Timestamp._from_milliseconds(
            _timing_in_milliseconds(start)
            )
        end_time = Timestamp._from_milliseconds(_timing_in_milliseconds(end))
    except ValueError:
        return None

    return Caption(start_time, end_time, lines)


@dataclass
class ParseIssue:
    """
    Record of a block that was skipped when reading captions.

    :param line: the line number where the block starts, from 1
    :param message: why the block was skipped
    :param lines: the lines of the block
    """

    line: int
    message: str
    lines: list[str]

    def __str__(self) -> str:
        """Return the line number and the message."""
        return f'line {self.line}: {self.message}'


_ValidationCode = typing.Literal[
    'timing', 'order', 'identifier', 'region', 'timestamp', 'overlap', 'empty'
    ]
_Severity = typing.Literal['error', 'warning']


@dataclass
class ValidationIssue:
    """
    Record of a problem found in the captions by ``WebVTT.validate``.

    :param index: the index of the caption in ``captions``, from 0
    :param code: the kind of problem: ``timing`` for an end that is not
        after the start, ``order`` for a caption that starts before the
        previous one, ``identifier`` for a cue identifier that an earlier
        caption already has, ``region`` for a region that is not defined
        or that more than one region defines, ``timestamp`` for a timestamp
        tag outside the caption or out of order, ``overlap`` for a caption
        that overlaps an earlier one, or ``empty`` for a caption without text
    :param severity: ``error`` when the captions are not valid WebVTT, or
        ``warning`` when they are valid but likely have a mistake
    :param message: a description of the problem, where captions are
        numbered from 1 as in a file
    """

    index: int
    code: _ValidationCode
    severity: _Severity
    message: str

    def __str__(self) -> str:
        """Return the caption number, from 1, the severity and the message."""
        return f'caption {self.index + 1}: {self.severity}: {self.message}'


def _skipped_block(
        number: int,
        kind: str,
        lines: list[str]
        ) -> ParseIssue:
    """
    Return the record of a block of SRT or SBV that is skipped.

    :param number: the line number where the block starts
    :param kind: the description of what is wrong with the block
    :param lines: the lines of the block
    :returns: a `ParseIssue` instance
    """
    return ParseIssue(number, f'{kind} {lines!r}', lines)


class Style:
    """Representation of a style."""

    def __init__(self, text: str | list[str]):
        """Initialize.

        :param text: the style text, or a list of its lines, which is
            copied, as for a caption
        """
        self.lines = (_split_lines(text)
                      if isinstance(text, str)
                      else list(text)
                      )
        self.comments: list[str] = []

    def __repr__(self) -> str:
        """Return the string representation of the style."""
        return f'<{self.__class__.__name__} text={self.text!r}>'

    def __eq__(self, other: object) -> bool:
        """
        Compare equality with another object.

        Styles are equal when they have the same lines. The comments are not
        compared, as for captions and regions.
        """
        if not isinstance(other, Style):
            return NotImplemented

        return self.lines == other.lines

    @property
    def text(self) -> str:
        """Return the text of the style."""
        return '\n'.join(self.lines)


class Region(_Settings):
    """
    Representation of a region.

    A region is an area of the video where captions are rendered, defined
    in a REGION block of the header and referred to by its identifier in
    the ``region`` cue setting of the captions.

    The settings are kept as written and in their original order, so they
    are written back the same, including those that are not valid or not
    known. A property returns the value of its setting when it is valid,
    the last valid one when it is repeated, and validates a new value.
    """

    _VALIDATORS = {
        'id': _is_valid_identifier,
        'width': _is_percentage,
        'lines': lambda value: bool(_NUMBER_OF_LINES.fullmatch(value)),
        'regionanchor': _is_valid_anchor,
        'viewportanchor': _is_valid_anchor,
        'scroll': lambda value: value == 'up',
        }

    _KIND = 'region setting'
    _ERROR = MalformedRegionError

    def __init__(self,
                 *,
                 id: str | None = None,
                 width: str | None = None,
                 lines: str | None = None,
                 regionanchor: str | None = None,
                 viewportanchor: str | None = None,
                 scroll: str | None = None
                 ):
        """
        Initialize.

        :param id: identifier of the region
        :param width: width as a percentage of the video, e.g. ``40%``
        :param lines: number of lines of text, e.g. ``3``
        :param regionanchor: point of the region anchored to the video, as
            two percentages of the region, e.g. ``0%,100%``
        :param viewportanchor: point of the video the region is anchored
            to, as two percentages of the video, e.g. ``10%,90%``
        :param scroll: ``up`` for the lines to scroll up

        :raises MalformedRegionError: if a value is not valid
        """
        super().__init__()
        self._set_given(id=id,
                        width=width,
                        lines=lines,
                        regionanchor=regionanchor,
                        viewportanchor=viewportanchor,
                        scroll=scroll
                        )
        self.comments: list[str] = []

    @classmethod
    def from_string(cls, value: str, strict: bool = False) -> 'Region':
        """
        Return a `Region` instance from the settings of a region block.

        :param value: the region settings separated by spaces or line
            breaks, e.g. ``id:fred width:40%``
        :param strict: raise an error on settings that are not known, not
            valid or repeated instead of keeping them
        :returns: a `Region` instance

        :raises MalformedRegionError: if the value is not a string or
            contains ``-->``, which cannot be in a region block, or if strict
            and a setting is not known, not valid or repeated
        """
        if type(value) is str and '-->' in value:
            raise MalformedRegionError(f'Invalid region settings {value!r}')
        return super().from_string(value, strict)

    id = _setting_property('id', 'Identifier of the region.')
    width = _setting_property(
        'width',
        'Width as a percentage of the video.'
        )
    lines = _setting_property('lines', 'Number of lines of text.')
    regionanchor = _setting_property(
        'regionanchor',
        'Point of the region anchored to the video, as two percentages.'
        )
    viewportanchor = _setting_property(
        'viewportanchor',
        'Point of the video the region is anchored to, as two percentages.'
        )
    scroll = _setting_property('scroll', '``up`` if the lines scroll up.')
