Upgrading
=========

Upgrading to 1.0.0
------------------

read_buffer
~~~~~~~~~~~

``WebVTT.read_buffer`` and its alias ``webvtt.read_buffer``, deprecated in
0.5.0, are removed. Use ``from_buffer`` instead:

.. code-block:: python

    import io
    import webvtt

    content = 'WEBVTT\n\n00:00:00.500 --> 00:00:07.000\nHello\n'

    # before: webvtt.read_buffer(io.StringIO(content))
    vtt = webvtt.from_buffer(io.StringIO(content))


The file argument of WebVTT
~~~~~~~~~~~~~~~~~~~~~~~~~~~

The ``file`` argument of ``WebVTT``, deprecated in 0.6.0, is removed, so
``WebVTT(file='captions.vtt')`` raises ``TypeError``. Set the ``file``
attribute instead:

.. code-block:: python

    # before: vtt = webvtt.WebVTT(file='captions.vtt')
    vtt = webvtt.WebVTT()
    vtt.file = 'captions.vtt'


Timestamp
~~~~~~~~~

The fields of a ``Timestamp`` are read-only. To move a cue, assign a new
value to ``caption.start`` or ``caption.end``, or call
``caption.shift(offset)``. Assigning a value that is not a valid time to
``caption.start_time`` or ``caption.end_time`` raises
``MalformedCaptionError``, as assigning it to ``start`` and ``end`` does.

Timestamps now compare and hash by the time they represent. The constructor
carries fields over their ranges and raises ``TypeError`` for fields that
are not ``int``. The ``repr`` uses the normalized values, for example
``Timestamp(hours=0, minutes=1, seconds=0, milliseconds=0)`` for
``Timestamp(seconds=60)``. See :class:`~webvtt.models.Timestamp` for the
supported ranges.

Timestamps pickled by earlier versions cannot be loaded. If you saved
pickles containing timestamps or captions, re-create them from the subtitle
file.


Setting the text of a caption
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

In 0.9, assigning ``caption.text = '<i>A &amp; B</i>'`` set cue markup
and raised a ``DeprecationWarning``. A viewer saw "A & B" in italics.
In 1.0, the same assignment displays ``<i>A &amp; B</i>`` literally without
a warning. To keep the italics, assign
``caption.raw_text = '<i>A &amp; B</i>'``.
The ``text`` argument to ``Caption()`` also accepts cue markup.


Internal modules
~~~~~~~~~~~~~~~~

The modules ``webvtt.vtt``, ``webvtt.srt``, ``webvtt.sbv`` and
``webvtt.utils``, deprecated in 0.9.0, are removed, as is
``ParserOutput.from_data``. Read and write captions through the public API
of the ``webvtt`` package, as in the notes for 0.9.0 below. The modules
``webvtt._vtt``, ``webvtt._srt``, ``webvtt._sbv`` and ``webvtt._utils`` are
internal, and can change in any release.

Every module has an ``__all__`` with its public names, so a star import such
as ``from webvtt.models import *`` imports only those, and one from an
internal module imports nothing. Import other names from where they are
defined, as ``re`` from the standard library rather than from
``webvtt.models``.

The class attributes ``Timestamp.PATTERN``, ``CueSettings.VALIDATORS`` and
``Region.VALIDATORS``, and the constant ``webvtt.webvtt.DEFAULT_ENCODING``,
are private, and ``Caption.VOICE_SPAN_PATTERN`` is removed. A ``VALIDATORS``
set on a subclass of ``CueSettings`` or ``Region`` is no longer used. To read
or check a timestamp string, use ``Timestamp.from_string``, which raises
``MalformedCaptionError`` for one that is not valid. The voices of a caption
are in ``Caption.voice`` and ``Caption.voices``.


Comparing captions and settings
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Comparing a ``Caption``, ``CueSettings`` or ``Region`` with an object of
another type lets that object decide, as ``Timestamp``, ``Style`` and
``WebVTT`` already did. An instance of a subclass now equals an equal
instance of the class from either side, and ``caption == unittest.mock.ANY``
is true. Comparing with an unrelated type, such as a string, is still false.


Upgrading to 0.9.0
------------------

0.9.0 has changes that may need updates to the code using the library. These
are the ones most likely to need them, with what to change. The
:doc:`history` lists all of them.


Cue tags across line breaks
~~~~~~~~~~~~~~~~~~~~~~~~~~~

``text``, ``voice`` and ``voices`` read cue tags across line breaks, as
WebVTT does, instead of in each line. A ``<`` on one line with a ``>`` on a
later one is now a tag, and the text between them is left out of ``text``.
Write a ``<`` that is text as ``&lt;``, for example with
``webvtt.escape()``:

.. code-block:: python

    import webvtt

    caption = webvtt.Caption(text='a < b\nc > d')
    # before: 'a < b\nc > d'
    caption.text  # 'a  d'

    caption = webvtt.Caption(text=webvtt.escape('a < b') + '\nc > d')
    caption.raw_text  # 'a &lt; b\nc > d'

A tag that spans lines joins them in ``text``, so ``text`` can have fewer
lines than ``lines``. Use ``lines`` or ``raw_text`` for the lines as they are
written:

.. code-block:: python

    caption = webvtt.Caption(text=['a <b', 'c> d'])
    caption.lines  # ['a <b', 'c> d']
    caption.text   # 'a  d'


Voice names
~~~~~~~~~~~

``voice`` and ``voices`` remove the leading and trailing ASCII whitespace of
voice names and collapse runs of it to a single space, read names that span
lines, and read voice spans with classes of any character. Only ASCII
whitespace ends the name of a tag, so ``<v`` followed by a no-break space is
not a voice span. Code that stripped the names itself can use them as they
are returned:

.. code-block:: python

    import webvtt

    # before: 'Bob   Smith '
    webvtt.Caption(text='<v  Bob   Smith >Hi</v>').voice  # 'Bob Smith'

    # before: None
    webvtt.Caption(text='<v.lo-ud Bob>Hi</v>').voice  # 'Bob'

    # before: 'Bob'
    webvtt.Caption(text='<v\xa0Bob>Hi</v>').voice  # None


Character references in text
~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``text``, ``voice`` and ``voices`` resolve character references such as
``&amp;`` and ``&lt;``, so they return the text a viewer reads. ``raw_text``,
``lines`` and WebVTT output keep the references as written. SRT and SBV
output have the resolved text too, also SRT with ``keep_formatting``. Code
that resolved the references itself, as with ``html.unescape``, would now
resolve them twice, so that ``&amp;lt;`` becomes ``<`` instead of ``&lt;``:
remove that step, and use ``raw_text`` where the references are needed:

.. code-block:: python

    import webvtt

    caption = webvtt.Caption(text='Tom &amp; Jerry &lt;3')
    # before: 'Tom &amp; Jerry &lt;3'
    caption.text      # 'Tom & Jerry <3'
    caption.raw_text  # 'Tom &amp; Jerry &lt;3'

    # before: 'Tom &amp; Jerry'
    webvtt.Caption(text='<v Tom &amp; Jerry>Hi</v>').voice  # 'Tom & Jerry'


Text of SRT and SBV files
~~~~~~~~~~~~~~~~~~~~~~~~~

The text of SRT and SBV files is read as it is shown, and escaped into
``raw_text`` as WebVTT cue text, so nothing in it is lost or read as a tag.
``&`` is text, so ``&amp;`` in an SRT file stays ``&amp;`` in ``text``,
including in the SRT files that ``save_as_srt`` wrote up to 0.8.0, which
wrote references as they were. Only the ``b``, ``i``, ``u`` and ``font`` tags
and the ``{\anN}`` position tags of SRT are read as markup, so other tags,
such as ``<v Bob>``, are text, and SBV has no markup at all:

.. code-block:: python

    import webvtt

    vtt = webvtt.from_string(
        '1\n00:00:00,000 --> 00:00:01,000\nTom &amp; Jerry <3 <v Bob>Hi\n',
        format='srt'
        )
    # before: 'Tom &amp; Jerry Hi'
    vtt[0].text      # 'Tom &amp; Jerry <3 <v Bob>Hi'
    vtt[0].raw_text  # 'Tom &amp;amp; Jerry &lt;3 &lt;v Bob&gt;Hi'

    vtt = webvtt.from_string('0:00:00.000,0:00:01.000\n<i>a</i> & b\n',
                             format='sbv')
    # before: 'a & b'
    vtt[0].text  # '<i>a</i> & b'

SRT cannot tell literal text such as ``<b>`` or ``{\an8}`` from markup, so
save captions with such text as WebVTT to keep it.

Only ASCII whitespace makes a line blank or a caption empty, as in WebVTT. A
no-break space is text, so a line with only no-break spaces is kept when
reading SRT and SBV, a caption with only a no-break space is written to them
instead of left out, and ``validate()`` does not report it as empty:

.. code-block:: python

    import webvtt

    vtt = webvtt.WebVTT(captions=[webvtt.Caption(0, 1, '\xa0')])
    # before: ['empty']
    [issue.code for issue in vtt.validate()]  # []


Repeated identifiers in validate()
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``validate()`` and ``webvtt validate`` report a caption with the cue
identifier of an earlier caption as an ``identifier`` error, and a caption in
a region whose identifier more than one region defines as a ``region``
error, as WebVTT requires both identifiers to be unique. A file without
errors before can have them now, and ``webvtt validate`` then exits with
status 1. Give the captions and regions unique identifiers, or remove the
cue identifiers that are not needed:

.. code-block:: python

    import webvtt

    vtt = webvtt.WebVTT(captions=[
        webvtt.Caption(0, 1, 'one', identifier='intro'),
        webvtt.Caption(2, 3, 'two', identifier='intro'),
        ])
    # before: []
    [issue.code for issue in vtt.validate()]  # ['identifier']

    vtt.captions[1].identifier = None
    vtt.validate()  # []


NULL characters in WebVTT files
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Reading WebVTT replaces each U+0000 NULL with U+FFFD REPLACEMENT CHARACTER,
as the WebVTT parser algorithm does, in the cue identifiers, text and
settings, the comments and the header. Code that looked for ``'\x00'`` in
captions read from WebVTT looks for ``'�'`` instead:

.. code-block:: python

    import webvtt

    vtt = webvtt.from_string(
        'WEBVTT\n\nid\x00\n00:00:00.000 --> 00:00:01.000\ntext\x00\n'
        )
    # before: 'id\x00' and 'text\x00'
    vtt[0].identifier  # 'id�'
    vtt[0].text        # 'text�'

SRT and SBV are read as before.


Saving files
~~~~~~~~~~~~

Saving a file with ``save``, ``save_as_srt``, ``save_as_sbv``, ``segment``
or the command line writes the new contents to a temporary file next to it,
and then replaces the file, so a save that fails keeps the previous contents.
Code that keeps the file open while saving to it sees a difference:

* on POSIX, an open handle keeps reading the old file: open the path again
  to read the saved captions
* on Windows, saving fails while another handle that prevents replacing the
  file is open: close it before saving

The file keeps its permission bits and, where permitted, its owner and group,
but not access control lists or extended attributes. A file with several hard
links, or in a folder where a temporary file cannot be created, is written in
place, as before, so all its names see the new captions. See
:doc:`usage` for the details.


Preparing for 1.0
~~~~~~~~~~~~~~~~~

0.9.0 raises a ``DeprecationWarning`` for what changes in 1.0. Python only
shows it for code in ``__main__`` and when running tests, so run the tests
of your code with warnings shown, as in ``python -W error::DeprecationWarning
-m unittest``, to find it.

Setting ``Caption.text`` to a value with ``&``, ``<`` or ``>`` raises it, as
from 1.0 ``text`` takes plain text and escapes them, so cue tags set through
it are shown as text. Set cue text with ``raw_text``, which ``Caption()``
also takes, and escape plain text that goes into cue text with
``webvtt.escape()``:

.. code-block:: python

    import webvtt

    caption = webvtt.Caption(text='Hello')

    # before: caption.text = '<i>Hello</i>'
    caption.raw_text = '<i>Hello</i>'

    name = 'Tom & Jerry'
    caption.raw_text = f'<b>{webvtt.escape(name)}</b>'
    caption.raw_text  # '<b>Tom &amp; Jerry</b>'

From 1.0, a ``Timestamp`` cannot be changed, and it is compared and hashed by
the time it represents, so ``Timestamp(0, 60, 0, 0)`` equals
``Timestamp(1, 0, 0, 0)``. It raises the warning when one of its fields is
assigned, as that also moves every caption that shares it, and when it is
created with fields that are not ``int``, negative or over their range, which
1.0 rejects or carries over. Set the time of a caption instead, and create a
timestamp from a total with ``Timestamp.from_milliseconds`` or
``Timestamp.from_seconds``:

.. code-block:: python

    import webvtt

    caption = webvtt.Caption('00:00:01.000', '00:00:02.000', 'Hello')

    # before: caption.start_time.seconds = 5
    caption.start = '00:00:05.000'

    # before: webvtt.Timestamp(0, 75, 0, 0)
    str(webvtt.Timestamp.from_milliseconds(75 * 60_000))  # '01:15:00.000'

``Caption.start_time`` and ``end_time`` raise the warning too when they are
assigned something other than a ``Timestamp`` or what ``start`` and ``end``
take, which 1.0 rejects.

The modules ``webvtt.vtt``, ``webvtt.srt``, ``webvtt.sbv`` and
``webvtt.utils`` are internal, and renamed ``webvtt._vtt`` and so on. Their
names through the old modules, as ``webvtt.srt.parse``, raise the warning,
and 1.0 removes the old modules. Use the public API of the ``webvtt`` package
instead, see :doc:`package`:

.. code-block:: python

    import io
    import webvtt

    content = '1\n00:00:01,000 --> 00:00:02,000\nHello\n'

    # before: webvtt.srt.parse(content.splitlines()), webvtt.vtt.parse(...)
    vtt = webvtt.from_string(content, format='srt')

    # before: webvtt.srt.write(f, vtt.captions), webvtt.vtt.to_str(...)
    f = io.StringIO()
    vtt.write(f, format='srt')
    vtt.to_string('vtt')  # 'WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nHello\n'

Patching or assigning a name through an old module, as with
``unittest.mock.patch('webvtt.srt.parse')``, no longer changes what the
library uses, which is in ``webvtt._srt`` and the other internal modules.
The classes of these modules have the new module names in ``__module__``,
as ``webvtt._srt``, and a star import from an old module brings in only the
names it defined, not those it imported, such as ``Caption``.
The byte order marks of ``webvtt.utils.CODEC_BOMS`` are in the ``codecs``
module of the standard library, as ``codecs.BOM_UTF8``. 1.0 also makes
private, without a warning first, the class attributes ``Timestamp.PATTERN``,
``CueSettings.VALIDATORS`` and ``Region.VALIDATORS``, and
``webvtt.webvtt.DEFAULT_ENCODING``, and removes
``Caption.VOICE_SPAN_PATTERN``.


Upgrading to 0.8.0
------------------

0.8.0 has changes that may need updates to the code using the library. These
are the ones most likely to need them, with what to change. The
:doc:`history` lists all of them.


Total length
~~~~~~~~~~~~

``total_length`` returns a float with the milliseconds, from the earliest
start to the latest end of the captions, instead of whole seconds from the
start of the first caption to the end of the last one, which was wrong for
captions out of order. Round it or convert it to an ``int`` where whole
seconds are needed:

.. code-block:: python

    import webvtt

    vtt = webvtt.read('captions.vtt')
    vtt.total_length       # 3.5
    int(vtt.total_length)  # 3


Comparing styles and captions
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``Style`` and ``WebVTT`` are equal when they have the same content, as
``Caption`` and ``Region`` are, instead of only to themselves. For the same
reason they can no longer be used in sets or as dictionary keys, which raises
``TypeError``. Compare them with ``is`` to tell whether they are the same
object, and key a dictionary by ``id()`` or keep them in a list:

.. code-block:: python

    import webvtt

    vtt = webvtt.read('captions.vtt')
    other = webvtt.read('captions.vtt')
    vtt == other  # True, before False
    vtt is other  # False

    files = {id(vtt): 'captions.vtt'}


Byte Order Mark of SRT and SBV files
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``from_srt`` and ``from_sbv`` keep the Byte Order Mark of the file, as
``read`` does, and ``save_as_srt`` keeps it and saves in the encoding of the
file that was read, as ``save`` does, instead of saving in UTF-8 without it.
Pass ``add_bom=False`` to save without it, and ``encoding`` to save in another
encoding:

.. code-block:: python

    import webvtt

    vtt = webvtt.from_srt('captions_with_bom.srt')
    vtt.save_as_srt('with_bom.srt')
    vtt.save_as_srt('without_bom.srt', add_bom=False)


SRT colours and positions
~~~~~~~~~~~~~~~~~~~~~~~~~

Reading SRT converts its markup to WebVTT. A ``font`` tag with a ``color``
becomes a ``c`` tag with a class named from the colour, with a ``STYLE`` block
that gives the class its colour, other ``font`` tags are removed, keeping
their text, and a ``{\anN}`` tag becomes the ``line`` and ``align`` cue
settings. ``raw_text`` has the ``c`` tags instead of the ``font`` tags, and
``text`` no longer has the ``{\anN}`` tags. Read the position from the cue
settings, and save with ``keep_formatting`` to write the ``font`` tags back:

.. code-block:: python

    import webvtt

    # 1
    # 00:00:01,000 --> 00:00:02,500
    # {\an8}<font color="#ff0000">Hello</font> world
    vtt = webvtt.from_srt('captions.srt')

    vtt[0].text           # 'Hello world', before '{\an8}Hello world'
    vtt[0].raw_text       # '<c.color-ff0000>Hello</c> world'
    vtt[0].settings.line  # '0', at the top

    vtt.save_as_srt('captions.srt', keep_formatting=True)


SRT and SBV files in the CLI
~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The commands of the CLI read files with the ``.srt`` and ``.sbv`` extensions
as SRT and SBV, instead of WebVTT. A WebVTT file with one of these extensions
needs ``--format vtt``:

::

    $ webvtt validate captions.srt --format vtt


Upgrading to 0.7.0
------------------

0.7.0 has changes that may need updates to the code using the library. These
are the ones most likely to need them, with what to change. The
:doc:`history` lists all of them.


Python 3.10 or later
~~~~~~~~~~~~~~~~~~~~

Python 3.7, 3.8 and 3.9 are no longer supported, as they are end-of-life.
Stay on webvtt-py 0.6.0 to run on them:

::

    $ pip install 'webvtt-py<0.7'


Segmenting into a folder with an earlier run
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Segmenting into a folder that has the playlist or segments of an earlier run
raises ``FileExistsError``, and the ``segment`` command exits with an error,
instead of writing over them. Pass ``overwrite=True``, or ``--overwrite`` on
the command line, to replace them, which also deletes the segments of the
earlier run that the new playlist does not have:

.. code-block:: python

    import webvtt

    webvtt.segment('captions.vtt', 'output/path', overwrite=True)

::

    $ webvtt segment captions.vtt -o output/path --overwrite


Reading strings and bytes
~~~~~~~~~~~~~~~~~~~~~~~~~

``from_buffer`` raises ``TypeError`` for a string or bytes, which are not
file-like objects and it never read, instead of ``MalformedFileError``. Code
that catches ``MalformedFileError`` for them gets the new error. Read a string
with ``from_string``, and bytes as a file-like object:

.. code-block:: python

    import io

    import webvtt

    vtt = webvtt.from_string('WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nHi\n')
    vtt = webvtt.from_buffer(io.BytesIO(b'WEBVTT\n'))

``from_buffer`` also raises ``ValueError`` for ``strict=True`` with the
``srt`` or ``sbv`` format, which have no strict parsing, instead of ignoring
it. Remove ``strict=True`` for those formats.


Saving to paths with an extension
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``save``, ``save_as_srt`` and the ``-o`` option of the CLI write a path with
an extension as given, so ``captions.webvtt`` is no longer saved as
``captions.webvtt.vtt``. Saving without a path, or to a folder, keeps the
extension of the file that was read when it is of the format, so captions
read from ``captions.webvtt`` are saved to it instead of ``captions.vtt``.
Pass the full path to save to another name:

.. code-block:: python

    import webvtt

    vtt = webvtt.read('captions.webvtt')
    vtt.save()                 # captions.webvtt
    vtt.save('captions.vtt')   # captions.vtt


SRT encoding
~~~~~~~~~~~~

``save_as_srt`` saves captions read from SRT with an ``encoding`` in that
encoding, instead of UTF-8. Other captions are saved in UTF-8, instead of the
encoding of the locale. Pass the encoding to save in another one:

.. code-block:: python

    import webvtt

    vtt = webvtt.from_srt('captions.srt', encoding='cp1252')
    vtt.save_as_srt('cp1252.srt')                    # cp1252
    vtt.save_as_srt('utf-8.srt', encoding='utf-8')   # UTF-8


Byte Order Mark
~~~~~~~~~~~~~~~

``save`` raises ``ValueError`` for ``add_bom=True`` with an encoding without a
Byte Order Mark, such as ``latin-1``, and for ``add_bom=False`` with
``utf-8-sig``, ``utf-16`` or ``utf-32``, which always write one, instead of
ignoring ``add_bom``. Use an encoding that matches: ``utf-8`` without a Byte
Order Mark, or ``utf-8`` with ``add_bom=True`` for one. For UTF-16 or UTF-32
without a Byte Order Mark, use an encoding with the byte order, such as
``utf-16-le``.


Strict parsing
~~~~~~~~~~~~~~

Strict parsing raises errors for more content that is not valid WebVTT: cues
whose end time is not after the start time, blocks that are not a cue,
comment, style or region, comments where ``NOTE`` is not followed by a space,
a tab or a line break, styles after the first cue, and ``WEBVTT`` followed by
other text in the first line, such as ``WEBVTTX``. Files that passed strict
parsing before may raise an error now; read them without ``strict=True`` to
skip those blocks, as the default parsing does.

Default parsing also follows WebVTT more closely: styles after the first cue
and blocks such as ``NOTEBOOK`` are ignored, and SRT cues without an index are
read instead of skipped.


Text that cannot be written
~~~~~~~~~~~~~~~~~~~~~~~~~~~

Writing WebVTT raises ``ValueError`` for ``-->`` in a comment or in the header
text, which WebVTT does not allow, instead of writing a file that cannot be
read back.


Caption text
~~~~~~~~~~~~

Setting ``Caption.text`` to a value that is not a string or a sequence of
lines raises ``TypeError`` instead of ``AttributeError``, and creating a
``Caption`` with lines that are not strings raises it instead of accepting
them. Code that catches ``AttributeError`` for it gets the new error.


Lists of items and lines
~~~~~~~~~~~~~~~~~~~~~~~~

``WebVTT`` keeps the lists given as arguments as its attributes, also when they
are empty, so adding to an empty list after creating the instance shows in it.
``Style`` copies a list of lines, as ``Caption`` does. Pass a copy, such as
``list(captions)``, to keep a list apart from the instance.
