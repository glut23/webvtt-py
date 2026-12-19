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

The modules ``webvtt._vtt``, ``webvtt._srt``, ``webvtt._sbv`` and
``webvtt._utils`` read and write each format, and are internal: what they
contain can change in any release, so they are not documented here.
:mod:`webvtt.cli` is the command line, see :doc:`cli`, and ``webvtt.__main__``
runs it for ``python -m webvtt``. The ``__all__`` of each module lists its
public names, and is empty for the internal modules and ``webvtt.__main__``.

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
