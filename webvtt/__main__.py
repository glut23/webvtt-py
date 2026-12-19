"""Run the command line interface with ``python -m webvtt``."""

# the entry point of python -m webvtt, with no public names
__all__ = []

from .cli import main

if __name__ == '__main__':
    main()
