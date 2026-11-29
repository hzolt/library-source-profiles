"""Core data model and apply/capture logic for Library Source Profiles.

This module has no Qt imports and imports nothing else from the plugin, so
it can be unit tested outside calibre (see ``tests/``).  Everything that
touches calibre's plugin registry goes through a small *registry* object;
the real one wraps :mod:`calibre.customize.ui`, tests pass a fake.

A *profile* is a plain JSON-serialisable dict::

    {
        "version": 1,
        "enabled_sources": ["Comicvine"],
        "known_sources": ["Amazon.com", "Comicvine", "Google", ...],
        "updated": "2026-11-29T01:05:00"
    }

``known_sources`` lists every source that existed when the profile was
saved, so sources installed later can be told apart from sources the user
deliberately switched off.  ``known_sources`` may be ``None`` (hand-written
profiles); then every installed source counts as known.
"""

from collections import namedtuple
from datetime import datetime

PREF_KEY = 'library_source_profiles'
PROFILE_VERSION = 1

POLICY_DISABLED = 'disabled'
POLICY_ENABLED = 'enabled'
NEW_SOURCE_POLICIES = (POLICY_DISABLED, POLICY_ENABLED)


def sort_names(names):
    """Sort source names the way a user expects to read them."""
    return sorted(set(names), key=lambda n: (n.casefold(), n))


def now_iso():
    return datetime.now().replace(microsecond=0).isoformat()


# Registry adapters {{{

class CalibreRegistry:
    """Adapter over :mod:`calibre.customize.ui` (imported lazily)."""

    def __init__(self):
        from calibre.customize import ui
        self._ui = ui

    def sources(self):
        """Return ``{name: plugin}`` for every installed metadata source."""
        return {p.name: p for p in self._ui.all_metadata_plugins()}

    def is_enabled(self, plugin):
        return not self._ui.is_disabled(plugin)

    def set_enabled(self, plugin, enabled):
        # Both functions persist to customize.py.json immediately and take
        # effect without a restart.  disable_plugin() raises ValueError for
        # plugins with can_be_disabled = False.
        if enabled:
            self._ui.enable_plugin(plugin)
        else:
            self._ui.disable_plugin(plugin)


_calibre_registry = None


def default_registry():
    global _calibre_registry
    if _calibre_registry is None:
        _calibre_registry = CalibreRegistry()
    return _calibre_registry


def _reg(registry):
    return default_registry() if registry is None else registry

# }}}

# Profile construction and validation {{{


def make_profile(enabled_sources, known_sources, base=None, updated=None):
    """Build a well-formed profile.

    ``base`` is an existing profile whose extra keys (for example keys added
    by a newer plugin version) are carried over unchanged.
    """
    enabled = set(enabled_sources)
    profile = dict(base) if base else {}
    profile.update({
        'version': PROFILE_VERSION,
        'enabled_sources': sort_names(enabled),
        'known_sources': None if known_sources is None else sort_names(set(known_sources) | enabled),
        'updated': updated or now_iso(),
    })
    return profile


def _is_name_list(value):
    return isinstance(value, (list, tuple)) and all(isinstance(x, str) for x in value)


def normalize(raw):
    """Return a clean copy of ``raw``, or ``None`` if it is not a usable profile.

    Invalid data is never "repaired" into an empty profile: an empty
    ``enabled_sources`` would switch every source off, so junk is treated as
    "no profile" and the caller falls back to the default instead.
    """
    if not isinstance(raw, dict):
        return None
    enabled = raw.get('enabled_sources')
    if not _is_name_list(enabled):
        return None
    known = raw.get('known_sources')
    if known is not None and not _is_name_list(known):
        known = None
    updated = raw.get('updated')
    profile = dict(raw)
    profile['version'] = raw.get('version', PROFILE_VERSION)
    profile['enabled_sources'] = sort_names(enabled)
    profile['known_sources'] = None if known is None else sort_names(set(known) | set(enabled))
    profile['updated'] = updated if isinstance(updated, str) else None
    return profile


def same_sources(a, b):
    """True if two profiles enable and know exactly the same sources."""
    if a is None or b is None:
        return a is b
    return (set(a['enabled_sources']) == set(b['enabled_sources'])
            and _known(a) == _known(b))


def _known(profile):
    k = profile.get('known_sources')
    return None if k is None else set(k)

# }}}

# Capture / plan / apply {{{


def current_enabled(registry=None):
    reg = _reg(registry)
    return sort_names(n for n, p in reg.sources().items() if reg.is_enabled(p))


def capture(previous=None, registry=None):
    """Snapshot the currently enabled sources as a profile.

    If ``previous`` is given, sources it mentions that are *not installed on
    this computer* are kept as they were (enabled or not), so a library that
    travels between machines with different source plugins does not lose
    them.  Extra keys of ``previous`` are carried over.
    """
    reg = _reg(registry)
    installed = reg.sources()
    enabled = {n for n, p in installed.items() if reg.is_enabled(p)}
    known = set(installed)
    if previous is not None:
        absent_enabled = set(previous['enabled_sources']) - set(installed)
        absent_known = (_known(previous) or set()) - set(installed)
        enabled |= absent_enabled
        known |= absent_known | absent_enabled
    return make_profile(enabled, known, base=previous)


class Plan(namedtuple('Plan', 'to_enable to_disable new_sources missing wanted')):
    """What applying a profile would change.

    to_enable / to_disable -- installed sources whose state must change
    new_sources -- installed sources the profile has never seen
    missing     -- sources the profile enables that are not installed here
    wanted      -- installed sources that end up enabled
    """

    @property
    def changes(self):
        return [(n, True) for n in self.to_enable] + [(n, False) for n in self.to_disable]


def wanted_sources(profile, installed_names, new_source_policy=POLICY_DISABLED):
    """Names of installed sources that ``profile`` wants enabled."""
    installed_names = set(installed_names)
    known = _known(profile)
    new = set() if known is None else installed_names - known
    wanted = set(profile['enabled_sources'])
    if new_source_policy == POLICY_ENABLED:
        wanted |= new
    return wanted & installed_names, new


def plan(profile, new_source_policy=POLICY_DISABLED, registry=None):
    reg = _reg(registry)
    installed = reg.sources()
    wanted, new = wanted_sources(profile, installed, new_source_policy)
    to_enable, to_disable = [], []
    for name, plugin in installed.items():
        on_now = reg.is_enabled(plugin)
        should = name in wanted
        if should and not on_now:
            to_enable.append(name)
        elif on_now and not should:
            to_disable.append(name)
    missing = set(profile['enabled_sources']) - set(installed)
    return Plan(sort_names(to_enable), sort_names(to_disable), sort_names(new),
                sort_names(missing), sort_names(wanted))


class ApplyResult(namedtuple('ApplyResult', 'plan changed failed dry_run')):
    """Outcome of :func:`apply`.

    changed -- ``[(name, enabled)]`` actually switched (planned, if dry_run)
    failed  -- ``[(name, error message)]`` for switches calibre refused
    """

    @property
    def new_sources(self):
        return self.plan.new_sources

    @property
    def missing(self):
        return self.plan.missing

    @property
    def enabled(self):
        return self.plan.wanted


def apply(profile, new_source_policy=POLICY_DISABLED, dry_run=False, registry=None):
    """Enable/disable installed sources so they match ``profile``.

    Idempotent: only sources whose state differs are touched, so calling it
    twice (e.g. from both initialization_complete and library_changed) is
    harmless.  Never raises for an individual source; failures are reported
    in the result instead.
    """
    reg = _reg(registry)
    p = plan(profile, new_source_policy, reg)
    if dry_run:
        return ApplyResult(p, p.changes, [], True)
    installed = reg.sources()
    changed, failed = [], []
    for name, on in p.changes:
        try:
            reg.set_enabled(installed[name], on)
        except Exception as err:
            failed.append((name, str(err) or err.__class__.__name__))
        else:
            changed.append((name, on))
    return ApplyResult(p, changed, failed, False)


def acknowledge_new_sources(profile, new_sources, new_source_policy=POLICY_DISABLED):
    """Record the policy decision for ``new_sources`` in the profile.

    After this the sources count as known, so the "new source" notice is
    shown once instead of on every library switch.  The effective set of
    enabled sources does not change.
    """
    new_sources = set(new_sources)
    if not new_sources or _known(profile) is None:
        return profile
    enabled = set(profile['enabled_sources'])
    if new_source_policy == POLICY_ENABLED:
        enabled |= new_sources
    return make_profile(enabled, _known(profile) | new_sources, base=profile)


def edited_profile(base, enabled_sources, installed_names):
    """Profile produced by the edit dialog.

    Every source shown in the dialog (installed ones plus any absent ones the
    base profile mentions) becomes known.
    """
    known = set(installed_names) | set(enabled_sources)
    if base is not None:
        known |= (_known(base) or set()) | set(base['enabled_sources'])
    return make_profile(enabled_sources, known, base=base)

# }}}

# Per-library storage {{{


def load(db):
    """Return the library's own profile, or ``None`` if it has none."""
    return normalize(db.new_api.pref(PREF_KEY, None))


def save(db, profile):
    db.new_api.set_pref(PREF_KEY, profile)


def delete(db):
    # Cache has no public "delete pref"; a null value reads back as "unset".
    db.new_api.set_pref(PREF_KEY, None)

# }}}

# Messages {{{


def _names(names):
    return ', '.join(names) if names else 'none'


def summary(result, library_name):
    """One-line status bar message for an apply result."""
    if result.dry_run:
        parts = ['[dry run] Metadata sources (%s): %s' % (library_name, _names(result.enabled))]
        on = [n for n, v in result.changed if v]
        off = [n for n, v in result.changed if not v]
        if on:
            parts.append('would enable: ' + ', '.join(on))
        if off:
            parts.append('would disable: ' + ', '.join(off))
        if not on and not off:
            parts.append('no changes')
    else:
        parts = ['Metadata sources (%s): %s' % (library_name, _names(result.enabled))]
    if result.missing:
        parts.append('not installed here: ' + ', '.join(result.missing))
    if result.new_sources:
        state = 'enabled' if set(result.new_sources) & set(result.enabled) else 'left off'
        parts.append('new sources %s: %s' % (state, ', '.join(result.new_sources)))
    if result.failed:
        parts.append('could not change: ' + ', '.join(n for n, _ in result.failed))
    return ' · '.join(parts)

# }}}
