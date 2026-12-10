Stability policy
================

From version 1.0 onward, you can rely on the names in the :doc:`package`,
including their documented arguments and return values. For scripts using
the :doc:`cli`, this covers the commands, options, exit codes, results on
standard output and errors on standard error.

When handling errors, catch the documented exception type. Error and warning
messages and the output of ``repr()`` may change between releases. The same
applies to the wording of a parse or validation issue. For example, use
``ParseIssue.line`` to locate a skipped block, or ``ValidationIssue.code``,
``severity`` and ``index`` to handle a validation result.

Names starting with an underscore are internal unless the reference explicitly
documents them, as it does for ``webvtt.__version__``. The old format and
utility modules ``webvtt.vtt``, ``webvtt.srt``, ``webvtt.sbv`` and
``webvtt.utils`` are internal too.

Releases and deprecations
-------------------------

A change that breaks the public API requires a major release. Minor releases
add features and patch releases fix bugs. Before a deprecated Python API is
removed, it emits a ``DeprecationWarning`` naming its replacement for at least
one minor release.

A parser change that brings the reading of a file closer to the WebVTT
specification counts as a bug fix. If a fix changes how existing input is
read, the :doc:`history` lists it under changes that may need updates to
code using the library.

The current release supports Python 3.10 through 3.15. A minor release may
drop a Python version after that version reaches end of life, as webvtt-py
0.7.0 did for Python 3.7 through 3.9.
