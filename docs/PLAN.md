# Library Source Profiles: Calibre plugin plan

*Per-library metadata source sets for Calibre. Plan, 29 Nov 2026.*

## 1. Problem

Calibre stores which metadata download sources are enabled (Preferences → Sharing → Metadata download) in its **global** config folder (`customize.py.json` → `disabled_plugins`). The library doesn't store it. Every library shares one set of sources, so switching from a book library to a comics library means ticking boxes by hand each time.

**Goal:** each library remembers its own set of enabled metadata sources, and Calibre applies that set automatically when the library opens.

## 2. Options considered

| Option | How | Verdict |
|---|---|---|
| Separate config dirs | One launcher per library with `CALIBRE_CONFIG_DIRECTORY` | ❌ Duplicates *all* config and plugins (AI Metadata settings, templates, etc.) |
| Action Chains + Quick Preferences | Event "Library Changed" / "Calibre Initialized" → condition on library name → Quick Preferences source menu item | ⚠️ No code, but only works if QP items *set* a state. If they *toggle*, each switch flips it. Mappings live in chains, not in the library |
| Action Chains custom action | ~20 lines of Python in the Action Chains module editor | ✅ OK as a stop-gap. Depends on Action Chains, no UI for editing profiles |
| **Own GUI plugin** | `InterfaceAction` with library-switch hooks | ✅ **Chosen.** Clean, idempotent, profile stored in the library, own UI |

## 3. Design

### 3.1 Core idea
- On **library open**: read that library's profile → enable or disable each metadata source to match.
- On **library leave** (optional "sticky" mode): save the current set of sources into the library being left. Ticking boxes in Preferences then just sticks to that library.

### 3.2 Calibre APIs used
| Purpose | API |
|---|---|
| List sources | `calibre.customize.ui.all_metadata_plugins()` |
| State | `is_disabled(plugin)` |
| Change state | `enable_plugin(plugin)` / `disable_plugin(plugin)`: takes effect immediately, no restart |
| Per-library storage | `db.new_api.pref(key, default)` / `db.new_api.set_pref(key, value)` (stored inside `metadata.db`) |
| Library identity | `db.new_api.library_id` (UUID), `db.library_path`, `gui.iactions['Choose Library'].library_name()` |
| Plugin-global settings | `JSONConfig('plugins/Library Source Profiles')` |
| Hooks | `initialization_complete()`, `library_about_to_change(olddb, db)`, `library_changed(db)`, `shutting_down()` |
| Feedback | `gui.status_bar.show_message(msg, 5000)` |

### 3.3 Data model

**Per library** (`db.new_api.set_pref('library_source_profiles', …)`):
```json
{
  "version": 1,
  "enabled_sources": ["Comicvine"],
  "known_sources": ["Amazon.com", "Google", "Google Images", "Open Library", "Comicvine"],
  "updated": "2026-11-29T01:05:00"
}
```
- `known_sources` = all sources installed when the profile was saved. It is used to detect sources installed later.
- Stored in `metadata.db`, so the profile **moves with the library** (rename, move, opened from another machine).

**Plugin-global** (`JSONConfig`):
```json
{
  "mode": "sticky",
  "default_profile": { "enabled_sources": ["Amazon.com", "Google", "Open Library"] },
  "notify_on_switch": true,
  "new_source_policy": "disabled",
  "dry_run": false
}
```
- `mode`: `sticky` (auto-save on leave) or `locked` (only manual save).
- `default_profile`: used for libraries without a profile. It is captured automatically from the current state on first run.
- `new_source_policy`: what to do with a source the profile doesn't know about: `disabled` (default) or `enabled`.

### 3.4 Behaviour

| Event | Action |
|---|---|
| `initialization_complete()` | Apply the profile of the current library (or the default) |
| `library_changed(db)` | Apply the profile of `db` (or the default) |
| `library_about_to_change(olddb, db)` | Sticky mode: capture the current state → save into `olddb` |
| `shutting_down()` | Sticky mode: capture → save into the current library; `return True` |

The apply step is **idempotent**: it only calls enable/disable where the state differs. Startup may trigger both `initialization_complete` and `library_changed`, which is harmless.

### 3.5 Core logic (no Qt, unit-testable)
```python
# profiles.py
from calibre.customize.ui import (all_metadata_plugins, is_disabled,
                                   enable_plugin, disable_plugin)

PREF_KEY = 'library_source_profiles'

def capture():
    names = [p.name for p in all_metadata_plugins()]
    return {
        'version': 1,
        'enabled_sources': [p.name for p in all_metadata_plugins() if not is_disabled(p)],
        'known_sources': names,
    }

def load(db):
    return db.new_api.pref(PREF_KEY, None)

def save(db, profile):
    db.new_api.set_pref(PREF_KEY, profile)

def apply(profile, new_source_policy='disabled', dry_run=False):
    installed = {p.name: p for p in all_metadata_plugins()}
    wanted = set(profile['enabled_sources'])
    known = set(profile.get('known_sources', installed))
    new_sources = set(installed) - known
    if new_source_policy == 'enabled':
        wanted |= new_sources
    missing = wanted - set(installed)          # in profile, not installed here
    changed = []
    for name, p in installed.items():
        should_be_on = name in wanted
        if should_be_on == (not is_disabled(p)):
            continue
        if not dry_run:
            (enable_plugin if should_be_on else disable_plugin)(p)
        changed.append((name, should_be_on))
    return changed, new_sources, missing
```

### 3.6 UI
Toolbar button / menu **"Source profiles"**:
- **Edit this library's profile…**: a checklist of all installed sources. OK saves the profile and applies it.
- **Save current sources as this library's profile**
- **Reset this library to default** (deletes the library's profile)
- **Set current sources as default profile**
- **Show active profile**: library name, enabled sources, mode.
- **Settings…** (also via Preferences → Plugins → Customize): mode, notify, new-source policy, dry run.

After each switch, the status bar shows: `Metadata sources (Comics): Comicvine`.

## 4. Plugin layout
```
library_source_profiles/
├── __init__.py          # InterfaceActionBase: name, version, min calibre, actual_plugin
├── plugin-import-name-library_source_profiles.txt
├── ui.py                # InterfaceAction: hooks + menu
├── profiles.py          # core logic (section 3.5)
├── config.py            # ConfigWidget + JSONConfig prefs
├── dialogs.py           # profile checklist dialog
└── images/icon.png
```

## 5. Edge cases

| Case | Handling |
|---|---|
| Source in the profile but not installed on this machine (library opened from another PC) | Skip it, mention it in the status message, and keep it in the profile |
| Source installed after the profile was saved | Apply `new_source_policy`, show a one-time notice, add it to `known_sources` on the next save |
| Library without a profile | Apply the default profile. In sticky mode, the library gets its own profile on first leave |
| Calibre crash / kill | Nothing is lost. The next start re-applies the profile of whichever library opens |
| Bulk metadata download running during a switch | Worker job likely keeps the set it started with. **Verify in the spike** |
| Preferences → Metadata download dialog open during a switch | Unlikely. Dialog changes are captured on the next leave (sticky) |
| Read-only / content-server-only access | The plugin runs only in the GUI. The content server is unaffected and only sees an extra pref key in `metadata.db` |
| Headless scripts on the NAS | Out of scope. Use `fetch-ebook-metadata -p <source>` per call |
| GUI plugins (e.g. AI Metadata) | Out of scope for v1: disabling a GUI plugin needs a restart. A possible later phase could hide or block its action per library |

## 6. Phases

**Phase 0: Spike (≈1 h)**
- Log hook order at startup and on switch (`calibre-debug -g`).
- Confirm that `enable_plugin`/`disable_plugin` show up immediately in the *Download metadata* dialog and in bulk download.
- Confirm that `olddb` is still writable inside `library_about_to_change`.
- Confirm the behaviour of a running bulk download job across a switch.

**Phase 1: MVP**
- `profiles.py` core, apply on `initialization_complete` + `library_changed`.
- Menu: Save current, Reset, Show active.
- Status bar message.

**Phase 2: Comfort**
- Sticky mode (`library_about_to_change` + `shutting_down`).
- Edit dialog (checklist), default profile, new-source detection, dry run.

**Phase 3: Full metadata download profile**
- Also snapshot the global download settings from `calibre.ebooks.metadata.sources.prefs.msprefs` (e.g. field selection `ignore_fields`, `cover_priorities`, tag/author map rules).
- Optionally include per-source settings (`plugin.prefs`, e.g. the Amazon domain).
- Keep these opt-in per key, because some users want them global.

**Phase 4 (optional)**
- Per-library guard for GUI plugins (hide or disable their toolbar action).
- Export/import profiles as JSON.

## 7. Test plan
Use two throwaway libraries (`Test-Books`, `Test-Comics`):
1. Fresh install → the default profile is captured from the current state.
2. Books: Amazon + Google on. Switch to Comics, set Comicvine only, switch back → Amazon + Google again.
3. Restart Calibre in Comics → Comicvine only.
4. Sticky off → changes are not saved on leave.
5. Install a new source → notice shown, policy applied.
6. Profile names a missing source → warning, no crash.
7. Bulk download started, then a switch → note what happens.
8. Library moved or renamed → the profile still applies.

Dev loop: `calibre-customize -b library_source_profiles/` → `calibre-debug -g`.

## 8. Open questions
- Which libraries and which source sets? (e.g. Books: Amazon/Google/Open Library; Comics: Comicvine)
- Where does the Calibre GUI run (Windows PC vs. container)? This only matters for testing and config paths.
- Default mode: **sticky** (recommended) or locked?
- Is Phase 3 (field selection, tag map rules per library) wanted from the start?
- Keep this separate from the NanoGPT metadata plugin? (Recommended: yes, single purpose.)
