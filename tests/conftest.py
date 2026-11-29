"""Test setup: import the plugin's Qt-free modules without calibre.

calibre loads the plugin as the package ``calibre_plugins.library_source_profiles``.
We register that package name pointing at the source folder *without*
running its ``__init__.py`` (which needs calibre), so the modules' absolute
imports work unchanged.
"""

import os
import sys
import types

import pytest

PLUGIN_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'library_source_profiles')

if 'calibre_plugins.library_source_profiles' not in sys.modules:
    root = sys.modules.setdefault('calibre_plugins', types.ModuleType('calibre_plugins'))
    root.__path__ = getattr(root, '__path__', [])
    pkg = types.ModuleType('calibre_plugins.library_source_profiles')
    pkg.__path__ = [os.path.normpath(PLUGIN_DIR)]
    sys.modules[pkg.__name__] = pkg
    root.library_source_profiles = pkg


class FakeSource:
    def __init__(self, name, can_be_disabled=True):
        self.name = name
        self.can_be_disabled = can_be_disabled

    def __repr__(self):
        return 'FakeSource(%r)' % self.name


class FakeRegistry:
    """Stands in for calibre.customize.ui (all_metadata_plugins & co)."""

    def __init__(self, installed, enabled=(), fixed=()):
        self._sources = {n: FakeSource(n, n not in fixed) for n in installed}
        self.enabled = set(enabled)
        self.calls = []

    def install(self, name, enabled=True):
        self._sources[name] = FakeSource(name)
        if enabled:
            self.enabled.add(name)

    def uninstall(self, name):
        self._sources.pop(name)
        self.enabled.discard(name)

    def sources(self):
        return dict(self._sources)

    def is_enabled(self, plugin):
        return plugin.name in self.enabled

    def set_enabled(self, plugin, enabled):
        self.calls.append((plugin.name, enabled))
        if not enabled and not plugin.can_be_disabled:
            raise ValueError('Plugin %s cannot be disabled' % plugin.name)
        (self.enabled.add if enabled else self.enabled.discard)(plugin.name)


class FakeCache:
    def __init__(self, library_id):
        self.library_id = library_id
        self.prefs = {}

    def pref(self, name, default=None):
        return self.prefs.get(name, default)

    def set_pref(self, name, val):
        self.prefs[name] = val


class FakeDB:
    """Minimal LibraryDatabase: library_path + new_api.pref/set_pref."""

    def __init__(self, path, library_id=None):
        self.library_path = path
        self.new_api = FakeCache(library_id or 'uuid-' + os.path.basename(path))


BOOK_SOURCES = ['Amazon.com', 'Google', 'Open Library']
ALL_SOURCES = BOOK_SOURCES + ['Google Images', 'Comicvine']


@pytest.fixture
def registry():
    return FakeRegistry(ALL_SOURCES, enabled=BOOK_SOURCES)


@pytest.fixture
def books():
    return FakeDB('/libs/Test-Books')


@pytest.fixture
def comics():
    return FakeDB('/libs/Test-Comics')
