"""Build the installable plugin zip: dist/library-source-profiles-<version>.zip

calibre expects __init__.py at the root of the zip, so the *contents* of
library_source_profiles/ are zipped, not the folder itself.

    python scripts/build.py
    calibre-customize -a dist/library-source-profiles-0.1.0.zip

During development `calibre-customize -b library_source_profiles` does the
same in one step.
"""
import ast
import os
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, 'library_source_profiles')
DIST = os.path.join(ROOT, 'dist')


def plugin_version():
    with open(os.path.join(SRC, '__init__.py'), encoding='utf-8') as f:
        tree = ast.parse(f.read())
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and any(getattr(t, 'id', None) == 'version' for t in node.targets):
            return '.'.join(str(x) for x in ast.literal_eval(node.value))
    raise SystemExit('version not found in __init__.py')


def main():
    os.makedirs(DIST, exist_ok=True)
    out = os.path.join(DIST, 'library-source-profiles-%s.zip' % plugin_version())
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as zf:
        for dirpath, dirnames, filenames in os.walk(SRC):
            dirnames[:] = sorted(d for d in dirnames if d != '__pycache__')
            for name in sorted(filenames):
                if name.endswith(('.pyc', '.pyo')):
                    continue
                path = os.path.join(dirpath, name)
                zf.write(path, os.path.relpath(path, SRC).replace(os.sep, '/'))
    print(out)


if __name__ == '__main__':
    main()
