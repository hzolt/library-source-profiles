# Library Source Profiles

A calibre GUI plugin that gives each library its own set of **metadata download sources**
(Preferences → Sharing → Metadata download). Switch from your book library to your comics
library and Comicvine is on and Amazon/Google are off, without ticking boxes by hand.

calibre stores the enabled sources globally (`customize.py.json`). This plugin stores a
*profile* inside each library's `metadata.db` and applies it whenever that library opens.
Because the profile lives in the library, it moves with the library when it is renamed,
moved or opened from another computer.

> Status: **early development, not released yet.** Phase 1 and most of Phase 2 of the
> [plan](docs/PLAN.md) are implemented and pass unit, integration and GUI smoke tests on
> calibre 7.6 (Linux). Not yet tried by hand on a desktop. See
> [docs/DESIGN.md](docs/DESIGN.md) for how it works and what is still open.

## Install

1. Get the zip:
   - a release: `Library_Source_Profiles-<version>.zip` from the repository's
     [Releases](../../releases), or
   - the latest build of `main`: `Library_Source_Profiles-main.zip` from the `main-build`
     pre-release (calibre shows its version as 0.0.0), or
   - build it yourself: `python scripts/build.py` writes `dist/Library_Source_Profiles.zip`.
2. In calibre: Preferences → Plugins → *Load plugin from file*, pick the zip, restart calibre.
   (Or from a shell: `calibre-customize -a Library_Source_Profiles-<version>.zip`.)
3. Add the **Source profiles** button to a toolbar: Preferences → Toolbars & menus.

Requires calibre 6.0 or later.

## Use

On first start, the plugin saves your current sources as the **default profile**. Every
library uses the default until it gets a profile of its own.

In the default **sticky** mode you don't need the menu at all. Open a library, tick the
sources you want in Preferences → Metadata download, and switch away. The plugin saves those
sources into the library you left and restores them the next time it opens.

The **Source profiles** button menu:

| Item | What it does |
|---|---|
| Edit this library's profile... | Checklist of all sources; OK saves the profile and applies it |
| Save current sources as this library's profile | Snapshot of what is enabled right now |
| Re-apply this library's profile | Undo temporary changes (useful in locked mode) |
| Reset this library to the default profile | Deletes the library's own profile |
| Set current sources as the default profile | Used by every library without its own profile |
| Show active profile | Library, profile origin, enabled sources, pending changes, problems |
| Settings... | Same as Preferences → Plugins → Library Source Profiles → Customize |

After each switch the status bar shows e.g. `Metadata sources (Comics): Comicvine`.

### Settings

| Setting | Default | Meaning |
|---|---|---|
| Sticky / Locked | Sticky | Sticky saves the current sources when you leave a library. Locked saves only from the menu |
| Sources installed after a profile was saved | Leave them disabled | Or enable them. Either way you get a one-time notice |
| Show the active sources in the status bar | On | Problems (missing or new sources) are always shown |
| Dry run | Off | Only report what would change. Nothing is switched or saved automatically |
| Default profile | Captured on first run | Edit it with *Edit default profile...* |

### Good to know

- A source in a profile that isn't installed on this computer is skipped, reported in the
  status bar, and **kept** in the profile for the computer that has it.
- calibre doesn't let you switch libraries while jobs run. If you change sources from the menu
  during a bulk metadata download, the books it hasn't reached yet use the new sources. The
  plugin asks before doing that.
- Only metadata *source* plugins are switched. GUI plugins, field selection, cover priorities
  and per-source settings stay global for now (Phase 3/4 in the plan).
- Headless use (`fetch-ebook-metadata`, the content server) is not affected.

## Development

```
library_source_profiles/   the plugin (zipped as-is)
  __init__.py              InterfaceActionBase: metadata, settings entry point
  ui.py                    InterfaceAction: calibre hooks, menu, messages (Qt)
  controller.py            session rules: when to apply/save (no Qt)
  profiles.py              data model, capture/plan/apply (no Qt, no calibre at import)
  config.py                JSONConfig settings + settings widget (Qt)
  dialogs.py               profile checklist dialog (Qt)
tests/                     pytest; runs without calibre via a fake source registry
scripts/build.py           builds the installable zip (--version v1.2.3 --output FILE)
scripts/integration_check.py  checks against a real calibre (run with calibre-debug -e)
scripts/gui_smoke.sh       end-to-end run of the real calibre GUI, offscreen (Linux)
scripts/make_icon.py       regenerates images/icon.png (Pillow)
docs/PLAN.md               original plan
docs/DESIGN.md             detailed design and calibre API notes
```

```sh
python -m pytest            # unit tests (no calibre needed)
ruff check .                # lint
calibre-customize -b library_source_profiles && calibre-debug -g   # run in calibre

# Against a real calibre, in a throwaway config dir (never point these at your real one):
export CALIBRE_CONFIG_DIRECTORY=$(mktemp -d)
calibre-customize -b library_source_profiles
QT_QPA_PLATFORM=offscreen calibre-debug -e scripts/integration_check.py
scripts/gui_smoke.sh        # creates its own config dir and libraries
```

With `calibre-debug -g`, the plugin logs every hook to the console, with lines prefixed
`[Library Source Profiles]`.

### Continuous integration and releases

`.github/workflows/build-calibre-package.yml` lints and tests every pull request and push. It
also builds the zip:

- **Push to `main`:** replaces the `main-build` pre-release with
  `Library_Source_Profiles-main.zip`.
- **Tag `v*`:** publishes a release named after the tag, with
  `Library_Source_Profiles-<tag>.zip`.

The version comes only from the tag. The source keeps `version = (0, 0, 0)`, and
`scripts/build.py` writes the tag into the zip: `v1.2.3` becomes `(1, 2, 3)`, and `v3.2` becomes
`(3, 2, 0)`. A `v...` tag that isn't numeric fails the build, because calibre couldn't load it.
To release:

```sh
git tag v0.1.0 && git push origin v0.1.0
```
