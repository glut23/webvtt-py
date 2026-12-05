webvtt-py package reference
===========================

This page documents the public API of webvtt-py. These names can be
imported from the ``webvtt`` package, and are in ``webvtt.__all__``:

* the classes :class:`~webvtt.webvtt.WebVTT`,
  :class:`~webvtt.models.Caption`, :class:`~webvtt.models.CueSettings`,
  :class:`~webvtt.models.Region`, :class:`~webvtt.models.Style`,
  :class:`~webvtt.models.Timestamp`, :class:`~webvtt.models.ParseIssue` and
  :class:`~webvtt.models.ValidationIssue`, documented below in the modules
  that define them, which they can also be imported from
* the errors of :mod:`webvtt.errors`
* the functions ``read``, ``from_buffer``, ``from_string``, ``from_srt`` and
  ``from_sbv``, which are the class methods of
  :class:`~webvtt.webvtt.WebVTT` with the same names, ``segment``, which is
  :func:`webvtt.segmenter.segment`, and :func:`~webvtt.models.escape`

``webvtt.__version__`` is the version of the package. ``__all__`` leaves it
out, so that ``from webvtt import *`` does not replace the ``__version__`` of
the module importing it.

``webvtt.read_buffer`` also works until 1.0, which removes it, as
:meth:`~webvtt.webvtt.WebVTT.read_buffer` is deprecated in favor of
``from_buffer``.

The modules ``webvtt._vtt``, ``webvtt._srt``, ``webvtt._sbv`` and
``webvtt._utils`` read and write each format, and are internal: what they
contain can change in any release, so they are not documented here. Their
names before 0.9.0, ``webvtt.vtt``, ``webvtt.srt``, ``webvtt.sbv`` and
``webvtt.utils``, work until 1.0, which removes them, with a
``DeprecationWarning``.
:mod:`webvtt.cli` is the command line, see :doc:`cli`.

webvtt.webvtt
-------------

.. automodule:: webvtt.webvtt
    :members:

webvtt.models
-------------

.. automodule:: webvtt.models
    :members:
    :inherited-members:

webvtt.segmenter
----------------

.. automodule:: webvtt.segmenter
    :members:

webvtt.cli
----------

.. automodule:: webvtt.cli
    :members:

webvtt.errors
-------------

.. automodule:: webvtt.errors
    :members:
    :show-inheritance:
