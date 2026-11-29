"""scripts/build.py: what goes into the plugin zip, and the version in it."""

import importlib.util
import os
import zipfile

import pytest

_spec = importlib.util.spec_from_file_location(
    'build', os.path.join(os.path.dirname(__file__), '..', 'scripts', 'build.py'))
build = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(build)


def _read(zip_path, name):
    with zipfile.ZipFile(zip_path) as zf:
        return zf.read(name).decode('utf-8')


def test_zip_layout(tmp_path):
    out = build.build(str(tmp_path / 'p.zip'))
    with zipfile.ZipFile(out) as zf:
        names = zf.namelist()
    # calibre needs __init__.py and the import-name file at the root
    for name in ('__init__.py', 'plugin-import-name-library_source_profiles.txt',
                 'ui.py', 'profiles.py', 'controller.py', 'config.py', 'dialogs.py',
                 'images/icon.png', 'README.md'):
        assert name in names
    assert not [n for n in names if '__pycache__' in n or n.endswith('.pyc')]


@pytest.mark.parametrize('tag, expected', [
    ('v1.2.3', '(1, 2, 3)'),
    ('v3.2', '(3, 2, 0)'),
    ('v4', '(4, 0, 0)'),
])
def test_tag_is_written_into_the_version(tmp_path, tag, expected):
    out = build.build(str(tmp_path / 'p.zip'), tag)
    assert 'version = %s\n' % expected in _read(out, '__init__.py')


def test_test_build_keeps_zero_version(tmp_path):
    out = build.build(str(tmp_path / 'p.zip'), 'main-0ef2a1c')
    assert 'version = (0, 0, 0)\n' in _read(out, '__init__.py')


@pytest.mark.parametrize('tag', ['v1.x', 'v1.2.3.4', 'v'])
def test_non_numeric_tag_stops_the_build(tmp_path, tag):
    with pytest.raises(SystemExit):
        build.build(str(tmp_path / 'p.zip'), tag)
    assert not (tmp_path / 'p.zip').exists()


def test_rebuild_replaces_the_zip(tmp_path):
    out = str(tmp_path / 'p.zip')
    with zipfile.ZipFile(out, 'w') as zf:
        zf.writestr('stale.txt', 'left over')
    build.build(out)
    with zipfile.ZipFile(out) as zf:
        assert 'stale.txt' not in zf.namelist()
