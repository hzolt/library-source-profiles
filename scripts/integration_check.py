"""Integration check against a real calibre installation (no main window).

It enables and disables metadata sources FOR REAL, so it refuses to run
unless CALIBRE_CONFIG_DIRECTORY points at a throwaway directory:

    export CALIBRE_CONFIG_DIRECTORY=/tmp/lsp-config      # never your real one
    calibre-customize -b library_source_profiles
    QT_QPA_PLATFORM=offscreen calibre-debug -e scripts/integration_check.py

What it checks:
  1. the installed plugin is loaded and its modules import inside calibre
  2. the real source registry (calibre.customize.ui) can be read and switched
  3. profiles are stored in, and read back from, a real metadata.db
  4. the sticky/locked round trip from docs/PLAN.md section 7 with real libraries
  5. a fresh calibre process (as used by bulk download workers) sees the change
  6. the Qt modules import and the dialog and settings widget work
"""

import json
import os
import subprocess
import sys
import tempfile

PLUGIN_NAME = 'Library Source Profiles'
failures = []


def check(cond, what):
    print(('  ok    ' if cond else '  FAIL  ') + what)
    if not cond:
        failures.append(what)


def enabled_now():
    from calibre.customize.ui import all_metadata_plugins, is_disabled
    return {p.name for p in all_metadata_plugins() if not is_disabled(p)}


def set_sources(names):
    """Simulate ticking boxes in Preferences -> Metadata download."""
    from calibre.customize.ui import all_metadata_plugins, disable_plugin, enable_plugin
    for p in all_metadata_plugins():
        (enable_plugin if p.name in names else disable_plugin)(p)


def main():
    cfg = os.environ.get('CALIBRE_CONFIG_DIRECTORY')
    if not cfg:
        raise SystemExit('Refusing to run: set CALIBRE_CONFIG_DIRECTORY to a throwaway directory.')
    from calibre.utils.config import config_dir
    print('config dir:', config_dir)

    print('1. plugin loaded')
    from calibre.customize.ui import initialized_plugins
    check(any(p.name == PLUGIN_NAME for p in initialized_plugins()), 'plugin is installed')
    from calibre_plugins.library_source_profiles import controller as C
    from calibre_plugins.library_source_profiles import profiles as P

    print('2. source registry')
    reg = P.default_registry()
    names = P.sort_names(reg.sources())
    print('  sources:', ', '.join(names))
    check(len(names) >= 3, 'at least three metadata sources installed')
    books_set, comics_set = set(names[:2]), {names[2]}
    original = enabled_now()

    print('3. per-library storage')
    from calibre.library import db as LibraryDatabase
    root = tempfile.mkdtemp(prefix='lsp-libs-')
    books = LibraryDatabase(os.path.join(root, 'Test-Books'))
    comics = LibraryDatabase(os.path.join(root, 'Test-Comics'))
    check(C.LibraryRef.from_db(books).name == 'Test-Books', 'library name from db.library_path')
    check(bool(C.LibraryRef.from_db(books).uuid), 'db.new_api.library_id available')
    check(P.load(books) is None, 'new library has no profile')

    print('4. sticky round trip')
    set_sources(books_set)
    settings = dict(C.DEFAULT_SETTINGS)
    msgs = []
    ctl = C.Controller(settings, notify=lambda m, important=False: msgs.append(m), log=print)
    ctl.ensure_default_profile()
    ctl.apply_library(books, 'startup')
    check(set(settings['default_profile']['enabled_sources']) == books_set, 'default captured')
    ctl.leave(books, comics)
    ctl.apply_library(comics, 'switch')
    set_sources(comics_set)
    ctl.leave(comics, books)
    ctl.apply_library(books, 'switch')
    check(enabled_now() == books_set, 'books sources restored')
    check(set(P.load(comics)['enabled_sources']) == comics_set, 'comics profile saved in metadata.db')
    ctl.leave(books, comics)
    ctl.apply_library(comics, 'switch')
    check(enabled_now() == comics_set, 'comics sources restored')
    check(msgs and msgs[-1].startswith('Metadata sources (Test-Comics): '), 'status message')

    print('5. persistence and other processes')
    comics_path = comics.library_path
    comics.close()
    reopened = LibraryDatabase(comics_path)
    check(set(P.load(reopened)['enabled_sources']) == comics_set, 'profile survives reopening the library')
    reopened.close()
    with open(os.path.join(config_dir, 'customize.py.json')) as f:
        disabled = json.load(f).get('disabled_plugins', {})
    disabled = set(disabled.get('__value__', ()))  # calibre's JSON encoding of a set
    check(books_set <= disabled, 'customize.py.json updated on disk')
    out = subprocess.run(
        # No comprehensions: calibre-debug -c code cannot see its imports from inside them
        [os.environ.get('CALIBRE_DEBUG_EXE', 'calibre-debug'), '-c',
         'from calibre.customize.ui import all_metadata_plugins, is_disabled\n'
         'names = []\n'
         'for p in all_metadata_plugins():\n'
         '    if not is_disabled(p): names.append(p.name)\n'
         'print("|".join(sorted(names)))'],
        capture_output=True, text=True).stdout.strip().splitlines()
    seen = set(out[-1].split('|')) if out and out[-1] else set()
    check(seen == comics_set, 'a new process sees the switched sources (%s)' % ', '.join(sorted(seen)))

    print('6. Qt modules')
    from calibre.gui2 import Application
    app = Application([])  # noqa: F841 keep a reference
    from calibre_plugins.library_source_profiles import config, dialogs, ui  # noqa: F401
    from qt.core import Qt
    d = dialogs.ProfileDialog(None, 'Test', 'intro', P.load(books) or ctl.default_profile(), reg.sources())
    d.set_all(Qt.CheckState.Unchecked)
    d.list.item(0).setCheckState(Qt.CheckState.Checked)
    check(d.profile()['enabled_sources'] == [names[0]], 'profile dialog returns checked sources')
    w = config.ConfigWidget()
    w.locked.setChecked(True)
    w.save_settings()
    check(config.prefs['mode'] == 'locked', 'settings widget saves to JSONConfig')
    config.prefs['mode'] = 'sticky'

    books.close()
    set_sources(original)
    print()
    if failures:
        print('FAILED: %d check(s)' % len(failures))
        sys.exit(1)
    print('All integration checks passed.')


main()
