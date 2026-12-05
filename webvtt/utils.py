"""
Deprecated: the name before 0.9.0 of the internal module ``webvtt._utils``.

Using its names raises a ``DeprecationWarning``, and 1.0 removes this module:
use the public API of the ``webvtt`` package instead.
"""

import typing

from . import _utils


# the public names before 0.9.0, which a star import looks up through
# __getattr__, so that it warns and still imports them; they are not
# defined here, which pyflakes reports
__all__ = [  # noqa: F822
    'CODEC_BOMS',
    'FileWrapper',
    'iter_blocks_of_lines'
    ]


def __getattr__(name: str) -> typing.Any:
    """Return a name of ``webvtt._utils``, warning that 1.0 removes it."""
    return _utils._deprecated_name(__name__, _utils, name)
