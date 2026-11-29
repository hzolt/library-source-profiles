# Library Source Profiles: detailed design

This document turns [PLAN.md](PLAN.md) into the design the code follows. It records where the
design deviates from the plan and why, and which calibre behaviour was checked against calibre's
source.

## 1. Architecture

```
calibre GUI ──hooks/menu──▶ ui.py ──▶ controller.py ──▶ profiles.py ──▶ registry ──▶ calibre.customize.ui
                (Qt)          │        (rules, no Qt)    (model, no Qt)   (adapter)
                              ├──▶ dialogs.py (checklist)
                              └──▶ config.py  (JSONConfig + settings widget)
```

| Module | Responsibility | Qt | Unit tested |
|---|---|---|---|
| `profiles.py` | Profile format, validation, `capture`, `plan`, `apply`, per-library storage, status text | no | yes |
| `controller.py` | Session rules: when to apply, when to auto-save, dry run, default profile, "show active" text | no | yes |
| `ui.py` | `InterfaceAction`: forwards hooks and menu clicks, shows messages and dialogs | yes | integration only |
| `dialogs.py` | Profile checklist dialog | yes | integration only |
| `config.py` | `JSONConfig` settings, settings widget | yes | integration only |
| `__init__.py` | `InterfaceActionBase` (loaded by every calibre process, kept import-free) | no | n/a |

The plan put the core logic in `profiles.py`. The design adds `controller.py` so that the rules
most likely to have bugs (sticky, locked and dry run, and which library gets saved when) can be
tested without Qt or calibre. Every call into calibre's plugin registry goes through a
*registry* adapter: `CalibreRegistry` in production, `FakeRegistry` in `tests/conftest.py`.

## 2. Data model

### Per-library profile

Stored with `db.new_api.set_pref('library_source_profiles', profile)` in the library's
`metadata.db`:

```json
{
  "version": 1,
  "enabled_sources": ["Comicvine"],
  "known_sources": ["Amazon.com", "Comicvine", "Google", "Google Images", "Open Library"],
  "updated": "2026-11-29T01:05:00"
}
```

Invariants (enforced by `make_profile` / `normalize`):

- Names are sorted case-insensitively and de-duplicated.
- `enabled_sources ⊆ known_sources`.
- `known_sources: null` is allowed (for a hand-written profile) and means "every installed
  source is known", so no source counts as new.
- Unknown keys are kept on every rewrite, so a profile written by a newer plugin version (for
  example with Phase 3 keys) survives a sticky save by an older version.
- Invalid data (`enabled_sources` missing, or not a list of strings) is treated as **no
  profile**, never as an empty profile. An empty profile would switch every source off.
- "Reset to default" writes `null`: `Cache` has no public API to delete a pref, and `null`
  reads back as unset.

### Plugin-global settings

`JSONConfig('plugins/Library Source Profiles')`, keys and defaults in
`controller.DEFAULT_SETTINGS`:

| Key | Default | Values |
|---|---|---|
| `mode` | `sticky` | `sticky`, `locked` (anything else reads as `sticky`) |
| `default_profile` | `null`, captured on first run | a profile as above |
| `notify_on_switch` | `true` | bool |
| `new_source_policy` | `disabled` | `disabled`, `enabled` (anything else reads as `disabled`) |
| `dry_run` | `false` | bool |

## 3. Behaviour

### 3.1 Resolving a library's profile

`resolve(db)` returns the library's own profile (origin `library`), or else the default profile
(origin `default`). On first run the default is captured from the sources enabled at that
moment.

### 3.2 Applying (`profiles.apply`)

1. `installed` = every `Source` plugin from `all_metadata_plugins()`, enabled or not.
2. `new` = installed sources the profile has never seen (`installed − known_sources`).
3. `wanted` = `enabled_sources` (plus `new` if the policy is `enabled`), restricted to installed
   sources.
4. For each installed source whose state differs, call `enable_plugin` / `disable_plugin`.
   States that already match are not touched, so applying twice is harmless.
5. Errors for single sources (for example `ValueError` for `can_be_disabled = False`) are
   collected in `failed` and never raised.
6. Dry run computes the same plan and calls nothing.

The result feeds the status bar line: `Metadata sources (Comics): Comicvine`, followed by
`not installed here: …`, `new sources left off: …` and `could not change: …` when they apply.
Routine messages show for 5 s. Messages about missing, new or failed sources show for 12 s, also
go to the tray notifier, and appear even with `notify_on_switch` off.

### 3.3 Hooks

| calibre call | Controller | Notes |
|---|---|---|
| `initialization_complete()` | `ensure_default_profile()`, then `apply_library(current_db)` | The only startup hook. calibre does **not** call `library_changed` for the library it starts with |
| `library_about_to_change(olddb, db)` | `leave(olddb, db)` → `autosave(olddb)` | Both libraries are open. If `db` is the *same* library reopened (e.g. Restore database), the save goes to `db` (see 4.2) |
| `library_changed(db)` | `apply_library(db)` | |
| `shutting_down()` | `autosave(current_db)` | The library is still open. calibre does not catch exceptions here, so the plugin catches everything |

All hooks are wrapped in the `hook` decorator in `ui.py`, which logs exceptions and never
re-raises them.

### 3.4 Auto-save (sticky mode)

`autosave(db)` stores `capture(previous=resolved profile)` into `db`, but **only if** all of
these hold:

1. The mode is sticky **and** dry run is off. In dry run the profile was never applied, so the
   live state still belongs to the previous library, and saving it would overwrite this
   library's profile.
2. This library's profile was applied in this session (`controller.active`). This prevents
   capturing a state that belongs to another library, for example after a hook failed.
3. The live state differs from what the profile would apply (`plan(...).changes` is non-empty).
   An unchanged library is not rewritten. A library without a profile **keeps following the
   default** until the user changes a source there.

`capture(previous=…)` merges in sources the previous profile mentions that are not installed on
this computer, keeping their enabled or disabled state. A library shared between a PC that has
Comicvine and one that doesn't therefore keeps its Comicvine setting.

### 3.5 New and missing sources

- **Missing** (in the profile, not installed here): skipped, reported, and kept in the profile
  (see 3.4).
- **New** (installed, not in `known_sources`): the policy decides on or off. On first sight
  the decision is written back to the profile (`acknowledge_new_sources`), so the notice shows
  once. The effective state does not change. In dry run nothing is written. This also happens
  in locked mode: it is bookkeeping, not a capture of the user's toggles.

### 3.6 Menu

| Item | Controller call | Notes |
|---|---|---|
| Edit this library's profile... | `editable_profile` → dialog → `save_profile` (save + apply) | Sticky: pre-filled with the **live** state, which is the pending profile. Locked or dry run: pre-filled with the **stored** profile |
| Save current sources as this library's profile | `save_current` | |
| Re-apply this library's profile | `apply_library(reason='manual')` | Not in the plan. Discards temporary changes in locked mode, and applies after turning dry run off |
| Reset this library to the default profile | `reset_to_default` (delete + apply) | Asks for confirmation |
| Set current sources as the default profile | `set_current_as_default` | |
| Show active profile | `describe` | Library, origin, last saved, mode, profile versus live state, pending changes, missing and new sources, dry run |
| Settings... | `do_user_config` | Changing the default re-applies it if the current library follows the default |

Actions that switch sources ask for confirmation while jobs are running (see 4.4).

## 4. calibre behaviour checked against the source (calibre 7.6)

### 4.1 Plugin enable and disable (`calibre/customize/ui.py`)

- `is_disabled(plugin)` takes a plugin object. `enabled_plugins` overrides both
  `disabled_plugins` and the built-in `default_disabled_plugins`, which is why some sources
  ship disabled.
- `enable_plugin` / `disable_plugin` accept a plugin or a name and write `customize.py.json`
  immediately. `disable_plugin` raises `ValueError` if `can_be_disabled` is false.
- `all_metadata_plugins()` yields every `Source`, enabled or not. `metadata_plugins(caps)` filters
  by `is_disabled` **at call time**.
- Preferences → Metadata download commits through the same `enable_plugin` /
  `disable_plugin`, so changes made there and changes made by the plugin are interchangeable.

### 4.2 Library switch (`calibre/gui2/ui.py`, `library_moved`)

1. The new db is opened.
2. `library_about_to_change(olddb, db)` is called for every action, each in its own try/except.
3. The views switch to the new db.
4. `library_changed(db)` is called for every action, each in its own try/except.
5. `library_broker.gui_library_changed(db, olddb)` keeps the old db loaded, because the content
   server may still use it, and prunes it later. It is closed at once only when the same
   library was reopened (Restore database, for example).

When the same library is reopened, two connections to one `metadata.db` exist during the
hooks, and each keeps its own in-memory prefs. A sticky save into `olddb` would not be seen by
`db`, so `library_changed(db)` would apply a stale profile. `Controller.leave` therefore saves
into `db` when both refer to the same path.

### 4.3 Shutdown (`calibre/gui2/ui.py`, `shutdown`)

1. The db is cleaned and `field_metadata` is saved.
2. `db.prefs.write_serialized(...)` writes the prefs backup (`metadata_db_prefs_backup.json`).
3. `action.shutting_down()` is called for every action with **no** try/except, and its return
   value is ignored.
4. The settings are written and the library is closed.

Consequence: a profile saved at shutdown is in `metadata.db` right away, but only reaches
calibre's prefs *backup* file at the next shutdown. This doesn't matter in practice.

### 4.4 Metadata download and jobs

- `ChooseLibraryAction.change_library_allowed()` refuses to switch libraries while
  `job_manager.has_jobs()`. So a library switch can never happen during a bulk download.
- Bulk download (`gui2/metadata/bulk_download.py`) runs `fork_job(...)` once per **batch of 10
  books**. Each worker reads `customize.py.json` when it starts. A *manual* change during a
  download therefore affects the batches not yet started, so `ui.py` asks for confirmation
  first.
- The single-book *Download metadata* dialog calls `metadata_plugins(['identify'])` when it
  runs, so it sees changes immediately.

### 4.5 Other APIs used

| API | Checked |
|---|---|
| `Cache.pref(name, default=None, namespace=None)`, `Cache.set_pref(name, val, namespace=None)` | yes |
| `Cache.library_id` (property), `LibraryDatabase.library_path` | yes |
| `gui.current_db` (`library_view.model().db`) | yes |
| `status_bar.show_message(msg, timeout=0, show_notification=True)` | yes |
| `get_icons(name, plugin_name='')`, injected into plugin modules | yes, with a one-argument fallback |
| `InterfaceAction.create_menu_action(menu, unique_name, text, icon, ..., triggered=...)` | yes |

## 5. Verification status

Run in this repository's development container against **calibre 7.6** (Ubuntu package, Linux,
offscreen Qt):

| Check | Tool | Result |
|---|---|---|
| Rules and model, 28 cases | `python -m pytest` | pass |
| Real registry, real `metadata.db`, change visible to a new process, dialog and settings widget | `scripts/integration_check.py` | pass |
| Real GUI: hook order `startup → leave → switch → shutdown`, Comics profile applied, no plugin errors | `scripts/gui_smoke.sh` | pass |

Phase 0 spike items still open, because they need a desktop session:

- [x] Hook order at startup, on switch and on shutdown (`gui_smoke.sh`, calibre 7.6).
- [x] `olddb` usable inside `library_about_to_change` (source, 4.2; sticky save in
      `integration_check.py`).
- [x] A switched set reaches new worker processes (`integration_check.py` §5).
- [ ] Open the *Download metadata* dialog right after a switch: the source list shows the new
      set. Expected from the source (4.4).
- [ ] Start a bulk download and try to switch: calibre refuses. Then use *Re-apply* during the
      download: the confirmation appears. Check whether `has_jobs()` counts the bulk download.
- [ ] Preferences → Metadata download open during a switch (unlikely): check that nothing is
      overwritten.
- [ ] Windows, and the oldest supported calibre (6.0, needed for `qt.core`).
- [ ] Toolbar button and menu, by eye (the smoke test runs offscreen).

## 6. Test coverage

| PLAN §7 case | Automated test |
|---|---|
| 1 Fresh install captures the default | `test_first_run_captures_default` |
| 2 Books ↔ Comics round trip | `test_switching_round_trip_sticky`, `integration_check.py` §4, `gui_smoke.sh` |
| 3 Restart in Comics | `test_restart_in_comics`, `integration_check.py` §5 |
| 4 Sticky off | `test_locked_mode_does_not_save_on_leave` |
| 5 New source installed | `test_new_source_notice_is_shown_once`, `test_new_source_policy` |
| 6 Profile names a missing source | `test_missing_source_warns_and_survives_sticky_save` |
| 7 Bulk download during a switch | blocked by calibre (4.4); manual spike item |
| 8 Library moved or renamed | `test_library_renamed_keeps_profile` |

Also covered: dry run, the auto-save guard, idempotent apply, sources that can't be disabled,
junk profiles, menu actions, edit pre-fill per mode, and the "show active" text.

`scripts/integration_check.py` and `scripts/gui_smoke.sh` cover the same paths inside a real
calibre, with a throwaway config directory and throwaway libraries (see section 5).

## 7. Decisions on the plan's open questions

| Question | Decision for v0.1 |
|---|---|
| Libraries and source sets | Not hard-coded. The default is captured on first run and each library is set from the menu or in sticky mode |
| Where the GUI runs | Platform-neutral. Paths come from calibre (`JSONConfig`, `metadata.db`) |
| Default mode | **Sticky** |
| Phase 3 from the start? | No. The profile format keeps unknown keys, so Phase 3 can add keys without migration |
| Separate from the NanoGPT plugin? | Yes, single purpose |
