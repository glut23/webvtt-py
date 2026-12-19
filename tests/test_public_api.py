import ast
import importlib
import inspect
import unittest

PUBLIC_MODULES = {
    'webvtt.webvtt': ['WebVTT'],
    'webvtt.models': [
        'Timestamp', 'Caption', 'CueSettings', 'Region', 'Style',
        'ParseIssue', 'ValidationIssue', 'escape'
        ],
    'webvtt.segmenter': [
        'segment', 'slice_segments', 'write_segments', 'write_manifest',
        'DEFAULT_SECONDS', 'DEFAULT_MPEGTS'
        ],
    'webvtt.errors': [
        'WebVTTError', 'MalformedFileError', 'MalformedCaptionError',
        'MalformedRegionError', 'MissingFilenameError'
        ],
    'webvtt.cli': ['main'],
    }

INTERNAL_MODULES = (
    'webvtt._vtt', 'webvtt._srt', 'webvtt._sbv', 'webvtt._utils',
    'webvtt.__main__'
    )


def defined_names(module):
    """
    Return the names a module defines at module level, without imports.

    Names bound in the blocks of statements such as ``if`` and ``try`` count,
    and the bodies of functions and classes are not looked into.
    """
    names = set()
    nodes = list(ast.parse(inspect.getsource(module)).body)
    while nodes:
        node = nodes.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                             ast.ClassDef)):
            names.add(node.name)
            continue
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            continue
        for child in ast.iter_child_nodes(node):
            if (isinstance(child, ast.Name) and
                    isinstance(child.ctx, ast.Store)):
                names.add(child.id)
            elif isinstance(child, (ast.stmt, ast.expr, ast.excepthandler,
                                    ast.withitem, ast.match_case)):
                nodes.append(child)
    return names


def star_import(name):
    namespace = {}
    exec(f'from {name} import *', namespace)
    del namespace['__builtins__']
    return namespace


class TestPublicAPI(unittest.TestCase):

    def test_public_modules(self):
        # the public names of each module, which grow only on purpose
        for name, public_names in PUBLIC_MODULES.items():
            with self.subTest(module=name):
                module = importlib.import_module(name)
                self.assertEqual(sorted(module.__all__), sorted(public_names))
                self.assertEqual(len(module.__all__), len(set(module.__all__)))
                self.assertEqual(sorted(star_import(name)),
                                 sorted(public_names))

    def test_defined_names_without_underscore_are_public(self):
        # a new name without an underscore must be added to __all__ or
        # renamed, so that the API does not grow by accident
        for name in ('webvtt', *PUBLIC_MODULES):
            with self.subTest(module=name):
                module = importlib.import_module(name)
                public = {n for n in defined_names(module)
                          if not n.startswith('_')}
                self.assertLessEqual(public, set(module.__all__))

    def test_internal_modules_export_nothing(self):
        for name in INTERNAL_MODULES:
            with self.subTest(module=name):
                module = importlib.import_module(name)
                self.assertEqual(module.__all__, [])
                self.assertEqual(star_import(name), {})
