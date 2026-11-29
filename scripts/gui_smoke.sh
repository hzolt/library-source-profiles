#!/usr/bin/env bash
# End-to-end smoke test in the real calibre GUI (Linux, runs offscreen).
#
# Uses a throwaway config directory and two throwaway libraries, so your
# real calibre setup is never touched. Steps: start calibre in Test-Books,
# switch to Test-Comics through a second `calibre --with-library` call (the
# running instance switches libraries), shut down with `calibre -s`, then
# check the hook log and the resulting source state.
set -euo pipefail

REPO=$(cd "$(dirname "$0")/.." && pwd)
WORK=${1:-$(mktemp -d -t lsp-smoke-XXXX)}
export CALIBRE_CONFIG_DIRECTORY="$WORK/config" QT_QPA_PLATFORM=offscreen
BOOKS="$WORK/libs/Test-Books" COMICS="$WORK/libs/Test-Comics" LOG="$WORK/gui.log"
mkdir -p "$CALIBRE_CONFIG_DIRECTORY" "$BOOKS" "$COMICS"
echo "work dir: $WORK"

calibre-customize -b "$REPO/library_source_profiles" >/dev/null
calibredb --with-library "$BOOKS" list >/dev/null
calibredb --with-library "$COMICS" list >/dev/null

# Skip the welcome wizard, start in Books, make Comics a known library and
# give Comics a profile with a single source.
calibre-debug -c "
from calibre.utils.config import dynamic, prefs
from calibre.gui2 import gprefs
from calibre.library import db
import calibre.customize.ui  # loads plugins, which registers calibre_plugins.*
from calibre_plugins.library_source_profiles import profiles
dynamic.set('welcome_wizard_was_run', True)
prefs['library_path'] = '$BOOKS'
gprefs['library_usage_stats'] = {'$BOOKS': 2, '$COMICS': 1}
d = db('$COMICS')
profiles.save(d, profiles.make_profile(['Edelweiss'], list(profiles.default_registry().sources())))
d.close()
" >/dev/null 2>&1

calibre-debug -g >"$LOG" 2>&1 &
GUI=$!
wait_for() { for _ in $(seq 1 60); do grep -q "$1" "$LOG" && return 0; sleep 1; done; echo "timeout waiting for: $1"; cat "$LOG"; kill $GUI; exit 1; }

wait_for '\[Library Source Profiles\] startup'
calibre --with-library "$COMICS" >/dev/null 2>&1 || true
wait_for '\[Library Source Profiles\] switch'
calibre -s >/dev/null 2>&1 || true
wait $GUI || true

echo "--- plugin log ---"
grep '\[Library Source Profiles\]' "$LOG" | tee "$WORK/plugin.log"
if grep -B2 -A12 'Traceback' "$LOG" | grep -q 'library_source_profiles'; then
    echo "FAIL: traceback from the plugin"; exit 1
fi
order=$(sed -E 's/^\[Library Source Profiles\] ([a-z]+).*/\1/' "$WORK/plugin.log" | grep -v Captured | tr '\n' ' ')
[ "$order" = "startup leave switch shutdown " ] || { echo "FAIL: unexpected hook order: $order"; exit 1; }
echo "hook order: $order"

calibre-debug -c "
from calibre.customize.ui import all_metadata_plugins, is_disabled
names = []
for p in all_metadata_plugins():
    if not is_disabled(p): names.append(p.name)
print('enabled after shutdown:', ', '.join(sorted(names)))
" 2>/dev/null | tail -1 | tee "$WORK/final.txt"
grep -qx 'enabled after shutdown: Edelweiss' "$WORK/final.txt" || { echo "FAIL: wrong sources"; exit 1; }
echo "PASS"
