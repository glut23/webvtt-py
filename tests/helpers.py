import contextlib
import os
import tempfile
import warnings


@contextlib.contextmanager
def named_temporary_file(*args, **kwargs):
    """
    Return a named temporary file that can be opened again by its name.

    On Windows, a file of tempfile.NamedTemporaryFile cannot be opened
    again while it is open, so it is created with delete=False and removed
    when the block ends.
    """
    f = tempfile.NamedTemporaryFile(*args, delete=False, **kwargs)
    try:
        with f:
            yield f
    finally:
        os.remove(f.name)


@contextlib.contextmanager
def deprecated():
    """
    Ignore the DeprecationWarning of a use that changes in 1.0.

    For the tests that make such a use on purpose, to check that it works
    as before until then.
    """
    with warnings.catch_warnings():
        warnings.simplefilter('ignore', DeprecationWarning)
        yield
