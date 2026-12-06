"""Main webvtt package."""

__version__ = '0.9.0'

from .webvtt import WebVTT
from . import segmenter
from .models import (  # noqa
    Caption, CueSettings, ParseIssue, Region, Style, Timestamp,
    ValidationIssue, escape
    )
from .errors import (  # noqa
    WebVTTError, MalformedFileError, MalformedCaptionError,
    MalformedRegionError, MissingFilenameError
    )
# the names before 0.9.0 of the internal modules, deprecated until 1.0
from . import sbv, srt, utils, vtt  # noqa

# the public API, see the package reference in the documentation, with
# __version__ too, which is left out so that a star import does not replace
# the __version__ of the module importing it
__all__ = [
    'WebVTT', 'Caption', 'CueSettings', 'ParseIssue', 'Region', 'Style',
    'Timestamp', 'ValidationIssue',
    'WebVTTError', 'MalformedFileError', 'MalformedCaptionError',
    'MalformedRegionError', 'MissingFilenameError',
    'read', 'from_buffer', 'from_string', 'from_srt', 'from_sbv', 'segment',
    'escape'
    ]

read = WebVTT.read
read_buffer = WebVTT.read_buffer
from_buffer = WebVTT.from_buffer
from_srt = WebVTT.from_srt
from_sbv = WebVTT.from_sbv
from_string = WebVTT.from_string
segment = segmenter.segment
