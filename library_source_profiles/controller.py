"""Session logic: decides *when* profiles are applied and saved.

``ui.py`` forwards calibre's hooks and menu actions here and only handles Qt.
This module has no Qt imports, so the sticky/locked/dry-run rules are unit
tested together with :mod:`profiles` (see ``tests/test_controller.py``).
"""

import os
from collections import namedtuple

from calibre_plugins.library_source_profiles import profiles

MODE_STICKY = 'sticky'
MODE_LOCKED = 'locked'
MODES = (MODE_STICKY, MODE_LOCKED)

ORIGIN_LIBRARY = 'library'
ORIGIN_DEFAULT = 'default'

DEFAULT_SETTINGS = {
    'mode': MODE_STICKY,
    'default_profile': None,  # captured from the current state on first run
    'notify_on_switch': True,
    'new_source_policy': profiles.POLICY_DISABLED,
    'dry_run': False,
}


def _noop(*args, **kwargs):
    pass


class LibraryRef(namedtuple('LibraryRef', 'key name uuid')):
    """Identity of an open library.

    ``key`` (the normalised path) identifies the library within a session;
    the profile itself lives in metadata.db, so it follows the library when
    it is renamed, moved or opened on another computer.
    """

    @classmethod
    def from_db(cls, db):
        path = getattr(db, 'library_path', None) or ''
        if isinstance(path, bytes):
            path = os.fsdecode(path)
        if path:
            norm = os.path.normpath(path)
            key = os.path.normcase(os.path.abspath(norm))
            name = os.path.basename(norm) or norm
        else:
            key, name = 'db-%x' % id(db), '?'
        try:
            uuid = db.new_api.library_id
        except Exception:
            uuid = None
        return cls(key, name, uuid)


Active = namedtuple('Active', 'library origin')


class Controller:

    def __init__(self, settings, registry=None, notify=None, log=None):
        """
        settings -- mapping with the keys of DEFAULT_SETTINGS (a JSONConfig
                    in calibre, a dict in tests); written to for the default
                    profile only
        registry -- metadata source registry (None: calibre's)
        notify   -- callable(message, important) for user-visible messages
        log      -- callable(message) for debug output
        """
        self.settings = settings
        self.registry = registry
        self.notify = notify or _noop
        self.log = log or _noop
        self.active = None  # Active for the library whose profile was applied

    # Settings {{{

    def setting(self, key):
        try:
            return self.settings[key]
        except KeyError:
            return DEFAULT_SETTINGS[key]

    @property
    def mode(self):
        return MODE_LOCKED if self.setting('mode') == MODE_LOCKED else MODE_STICKY

    @property
    def new_source_policy(self):
        v = self.setting('new_source_policy')
        return v if v in profiles.NEW_SOURCE_POLICIES else profiles.POLICY_DISABLED

    @property
    def dry_run(self):
        return bool(self.setting('dry_run'))

    @property
    def notify_on_switch(self):
        return bool(self.setting('notify_on_switch'))

    @property
    def autosave_enabled(self):
        # Never auto-save in dry run: the profile was not applied, so the
        # current state belongs to the previous library and saving it would
        # overwrite this library's profile.
        return self.mode == MODE_STICKY and not self.dry_run

    # }}}

    # Default profile {{{

    def ensure_default_profile(self):
        """On first run, capture the current state as the default profile."""
        if profiles.normalize(self.setting('default_profile')) is not None:
            return False
        default = profiles.capture(registry=self.registry)
        self.settings['default_profile'] = default
        self.log('Captured default profile: %s' % ', '.join(default['enabled_sources']))
        return True

    def default_profile(self):
        self.ensure_default_profile()
        return profiles.normalize(self.setting('default_profile'))

    def set_default_profile(self, profile):
        self.settings['default_profile'] = profile

    def set_current_as_default(self):
        new = profiles.capture(previous=self.default_profile(), registry=self.registry)
        self.set_default_profile(new)
        return new

    # }}}

    def resolve(self, db):
        """Return ``(profile, origin)``: the library's own profile or the default."""
        own = profiles.load(db)
        if own is not None:
            return own, ORIGIN_LIBRARY
        return self.default_profile(), ORIGIN_DEFAULT

    def is_active(self, db):
        return self.active is not None and self.active.library.key == LibraryRef.from_db(db).key

    def _store(self, db, origin, profile):
        if origin == ORIGIN_LIBRARY:
            profiles.save(db, profile)
        else:
            self.set_default_profile(profile)

    # Hooks {{{

    def apply_library(self, db, reason='switch'):
        """Apply the profile of ``db`` (library opened, or a manual change).

        reason -- 'startup', 'switch' or 'manual'; manual changes are always
                  reported, automatic ones only if notify_on_switch is on or
                  something needs attention.
        """
        lib = LibraryRef.from_db(db)
        profile, origin = self.resolve(db)
        result = profiles.apply(profile, self.new_source_policy, self.dry_run, self.registry)
        if result.new_sources and not self.dry_run:
            self._store(db, origin, profiles.acknowledge_new_sources(
                profile, result.new_sources, self.new_source_policy))
        self.active = Active(lib, origin)
        msg = profiles.summary(result, lib.name)
        self.log('%s (%s, %s profile): %s' % (reason, lib.name, origin, msg))
        important = bool(result.new_sources or result.missing or result.failed)
        if reason == 'manual' or self.notify_on_switch or important:
            self.notify(msg, important)
        return result

    def leave(self, olddb, newdb=None):
        """library_about_to_change(olddb, newdb).

        calibre opens the new library *before* this hook.  When it reopens
        the same library (after "Restore database", for example) the new
        connection already holds its own cached copy of the prefs, so the
        save must go there or library_changed() would read a stale profile.
        """
        target = olddb
        if newdb is not None and LibraryRef.from_db(newdb).key == LibraryRef.from_db(olddb).key:
            target = newdb
        return self.autosave(target, reason='leave')

    def autosave(self, db, reason='leave'):
        """Sticky mode: store the current sources into the library ``db``.

        Called when leaving a library and on shutdown.  Does nothing unless
        this library's profile was applied in this session (so a state that
        belongs to another library is never captured), and nothing if the
        current state still matches what the library resolves to, so a
        library without a profile keeps following the default until the user
        actually changes something there.
        """
        lib = LibraryRef.from_db(db)
        if not self.autosave_enabled:
            self.log('%s (%s): auto-save is off (%s)' % (
                reason, lib.name, 'dry run' if self.dry_run else self.mode))
            return False
        if not self.is_active(db):
            self.log('%s (%s): not saving, its profile was not applied in this session' % (reason, lib.name))
            return False
        profile, origin = self.resolve(db)
        if not profiles.plan(profile, self.new_source_policy, self.registry).changes:
            self.log('%s (%s): sources unchanged, nothing to save' % (reason, lib.name))
            return False
        new = profiles.capture(previous=profile, registry=self.registry)
        profiles.save(db, new)
        self.active = Active(lib, ORIGIN_LIBRARY)
        self.log('%s (%s): saved %s' % (reason, lib.name, ', '.join(new['enabled_sources']) or 'none'))
        return True

    # }}}

    # Menu actions {{{

    def editable_profile(self, db):
        """Profile to pre-fill the edit dialog with, and its origin.

        In sticky mode the current state *is* the pending profile (it is
        saved on leave), so the dialog shows what is enabled right now.  In
        locked mode (or dry run) it shows the stored profile.
        """
        profile, origin = self.resolve(db)
        if self.autosave_enabled and self.is_active(db):
            return profiles.capture(previous=profile, registry=self.registry), origin
        return profile, origin

    def save_profile(self, db, profile):
        """Store an edited profile for ``db`` and apply it."""
        profiles.save(db, profile)
        return self.apply_library(db, reason='manual')

    def save_current(self, db):
        new = profiles.capture(previous=self.resolve(db)[0], registry=self.registry)
        profiles.save(db, new)
        self.active = Active(LibraryRef.from_db(db), ORIGIN_LIBRARY)
        return new

    def reset_to_default(self, db):
        profiles.delete(db)
        return self.apply_library(db, reason='manual')

    def default_profile_changed(self, db):
        """Re-apply if ``db`` follows the default profile."""
        if db is not None and profiles.load(db) is None:
            return self.apply_library(db, reason='manual')

    def describe(self, db):
        """Lines of text for the "Show active profile" dialog."""
        lib = LibraryRef.from_db(db)
        profile, origin = self.resolve(db)
        p = profiles.plan(profile, self.new_source_policy, self.registry)
        names = lambda xs: ', '.join(xs) if xs else 'none'  # noqa: E731
        lines = [
            'Library: %s' % lib.name,
            'Profile: %s' % ("this library's own profile" if origin == ORIGIN_LIBRARY
                             else 'the default profile (this library has none of its own)'),
            'Last saved: %s' % (profile.get('updated') or 'unknown'),
            'Mode: %s' % ('sticky (changes are saved when you leave the library)'
                          if self.mode == MODE_STICKY else 'locked (saved only on request)'),
            '',
            'Enabled by the profile: %s' % names(profile['enabled_sources']),
            'Enabled right now: %s' % names(profiles.current_enabled(self.registry)),
        ]
        if p.to_disable:
            lines.append('On now, off in the profile: %s' % names(p.to_disable))
        if p.to_enable:
            lines.append('Off now, on in the profile: %s' % names(p.to_enable))
        if p.changes and self.autosave_enabled:
            lines.append('These changes will be saved to this library when you leave it.')
        if p.missing:
            lines.append('Not installed on this computer: %s' % names(p.missing))
        if p.new_sources:
            lines.append('Installed since the profile was saved: %s' % names(p.new_sources))
        if self.dry_run:
            lines.append('')
            lines.append('Dry run is on: profiles are not applied and nothing is saved automatically.')
        return lines

    # }}}
