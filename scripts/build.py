"""Build the installable plugin zip.

    python scripts/build.py [--version VERSION] [--output FILE]

calibre expects __init__.py at the root of the zip, so the *contents* of
library_source_profiles/ are zipped (plus README.md), not the folder itself.

The version is a "v1.2.3" tag: it is written into the plugin's version tuple
in the zip ("v1.2.3" -> (1, 2, 3); "v3.2" -> (3, 2, 0)). The source keeps
(0, 0, 0), so any other version, such as a test build's "main-0ef2a1c",
leaves the zip at 0.0.0, which is what calibre then shows. A "v..." version
that is not numeric stops the build, because calibre could not load it.

The default output is dist/Library_Source_Profiles.zip. During development,
`calibre-customize -b library_source_profiles` installs the folder directly.
"""

import argparse
import os
import re
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, 'library_source_profiles')
DEFAULT_OUTPUT = os.path.join(ROOT, 'dist', 'Library_Source_Profiles.zip')
SOURCE_VERSION = 'version = (0, 0, 0)'
TAG = re.compile(r'^v[0-9]+(\.[0-9]+){0,2}$')


def version_tuple(version):
    """(1, 2, 3) for a "v1.2.3" tag, None for a test build's version."""
    if not TAG.match(version):
        if version.startswith('v'):
            raise SystemExit('Version %s is not v<major>[.<minor>[.<patch>]]' % version)
        return None
    parts = [int(x) for x in version[1:].split('.')]
    return tuple(parts + [0] * (3 - len(parts)))


def plugin_files():
    """(path on disk, name in the zip) of everything that goes in the zip."""
    for dirpath, dirnames, filenames in os.walk(SRC):
        dirnames[:] = sorted(d for d in dirnames if d != '__pycache__')
        for name in sorted(filenames):
            if not name.endswith(('.pyc', '.pyo')):
                path = os.path.join(dirpath, name)
                yield path, os.path.relpath(path, SRC).replace(os.sep, '/')
    yield os.path.join(ROOT, 'README.md'), 'README.md'


def build(output=DEFAULT_OUTPUT, version='v0.0.0'):
    numbers = version_tuple(version)
    output = os.path.abspath(output)
    os.makedirs(os.path.dirname(output), exist_ok=True)
    # A fresh archive, never added to one left over from an earlier run.
    with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as zf:
        for path, arcname in plugin_files():
            if arcname == '__init__.py' and numbers is not None:
                with open(path, encoding='utf-8') as f:
                    text = f.read()
                if SOURCE_VERSION not in text:
                    raise SystemExit('%s not found in __init__.py' % SOURCE_VERSION)
                zf.writestr(arcname, text.replace(SOURCE_VERSION, 'version = %r' % (numbers,), 1))
            else:
                zf.write(path, arcname)
    return output


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--version', default='v0.0.0',
                        help='a v<major>[.<minor>[.<patch>]] tag, or a test build name')
    parser.add_argument('--output', default=DEFAULT_OUTPUT, help='zip file to write')
    args = parser.parse_args(argv)
    print(build(args.output, args.version))


if __name__ == '__main__':
    main(sys.argv[1:])
