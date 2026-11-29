"""GUI glue: calibre hooks, the toolbar menu and user messages.

All decisions live in controller.py; this module only translates calibre
events and menu clicks into controller calls and shows the results.
"""

import traceback
from functools import wraps

from qt.core import QToolButton

from calibre.gui2 import error_dialog, info_dialog, question_dialog
from calibre.gui2.actions import InterfaceAction

from calibre_plugins.library_source_profiles import profiles
from calibre_plugins.library_source_profiles.config import prefs
from calibre_plugins.library_source_profiles.controller import (
    ORIGIN_DEFAULT, Controller, LibraryRef,
)

PLUGIN_NAME = 'Library Source Profiles'


def log(msg):
    # Shows up when calibre runs with calibre-debug -g
    try:
        print('[%s] %s' % (PLUGIN_NAME, msg))
    except Exception:
        pass


def hook(func):
    """Never let an exception from a calibre hook escape.

    calibre wraps most hooks itself, but not shutting_down(): an exception
    there would abort the rest of calibre's shutdown sequence.
    """
    @wraps(func)
    def wrapper(self, *args, **kwargs):
        try:
            return func(self, *args, **kwargs)
        except Exception:
            log('Error in %s:\n%s' % (func.__name__, traceback.format_exc()))
    return wrapper


def menu_action(func):
    """Menu slot: drop the signal's ``checked`` argument, report errors."""
    @wraps(func)
    def wrapper(self, *args):
        try:
            return func(self)
        except Exception:
            error_dialog(self.gui, _('Library Source Profiles'), _(
                'Something went wrong. Click "Show details" for more information.'),
                det_msg=traceback.format_exc(), show=True)
    return wrapper


class LibrarySourceProfilesAction(InterfaceAction):

    name = PLUGIN_NAME
    action_spec = (_('Source profiles'), None,
                   _('Metadata download sources for this library'), None)
    popup_type = QToolButton.ToolButtonPopupMode.InstantPopup
    action_add_menu = True
    action_type = 'current'
    dont_add_to = frozenset(('context-menu', 'context-menu-device', 'toolbar-device',
                             'menubar-device', 'context-menu-cover-browser'))

    def genesis(self):
        self.controller = Controller(prefs, notify=self.show_status, log=log)
        self.qaction.setIcon(self.plugin_icon())
        self.menu = self.qaction.menu()
        self.build_menu()

    def plugin_icon(self):
        # get_icons() is injected into plugin modules by calibre's loader
        try:
            return get_icons('images/icon.png', PLUGIN_NAME)  # noqa: F821
        except TypeError:
            return get_icons('images/icon.png')  # noqa: F821

    def build_menu(self):
        m, add = self.menu, self.create_menu_action
        add(m, 'lsp-edit', _("&Edit this library's profile..."), 'edit_input.png',
            triggered=self.edit_library_profile)
        add(m, 'lsp-save', _("&Save current sources as this library's profile"), 'save.png',
            triggered=self.save_current)
        add(m, 'lsp-reapply', _("Re-&apply this library's profile"), 'view-refresh.png',
            triggered=self.reapply)
        add(m, 'lsp-reset', _('&Reset this library to the default profile'), 'edit-undo.png',
            triggered=self.reset_to_default)
        m.addSeparator()
        add(m, 'lsp-set-default', _('Set current sources as the &default profile'), None,
            triggered=self.set_current_as_default)
        m.addSeparator()
        add(m, 'lsp-show', _('Show a&ctive profile'), 'dialog_information.png',
            triggered=self.show_active)
        add(m, 'lsp-settings', _('Se&ttings...'), 'config.png',
            triggered=self.show_settings)

    # Helpers {{{

    @property
    def db(self):
        return self.gui.current_db

    def show_status(self, msg, important=False):
        timeout = 12000 if important else 5000
        try:
            self.gui.status_bar.show_message(msg, timeout, show_notification=important)
        except TypeError:
            self.gui.status_bar.show_message(msg, timeout)

    def confirm_if_jobs_running(self):
        """Bulk metadata download forks a new worker for every 10 books, so
        changing sources while it runs affects the books still to come.
        calibre already refuses to switch libraries while jobs run; this
        covers manual changes."""
        try:
            busy = self.gui.job_manager.has_jobs()
        except Exception:
            busy = False
        return not busy or question_dialog(self.gui, _('Jobs are running'), _(
            'Some jobs are still running. A metadata download in progress will'
            ' use the changed sources for the books it has not reached yet.'
            ' Change the sources anyway?'))

    # }}}

    # calibre hooks {{{

    @hook
    def initialization_complete(self):
        # Only called at startup; library_changed() is not called for the
        # library calibre opens with.
        self.controller.ensure_default_profile()
        self.controller.apply_library(self.db, reason='startup')

    @hook
    def library_about_to_change(self, olddb, db):
        # Both libraries are open here: calibre opens db before this hook and
        # keeps olddb loaded afterwards (the content server may use it).
        self.controller.leave(olddb, db)

    @hook
    def library_changed(self, db):
        self.controller.apply_library(db, reason='switch')

    @hook
    def shutting_down(self):
        # The library is still open; calibre closes it after this hook.
        self.controller.autosave(self.db, reason='shutdown')
        return True

    def apply_settings(self, default_profile_changed=False):
        if default_profile_changed:
            self.controller.default_profile_changed(self.db)

    # }}}

    # Menu actions {{{

    @menu_action
    def edit_library_profile(self):
        db = self.db
        name = LibraryRef.from_db(db).name
        profile, origin = self.controller.editable_profile(db)
        intro = _('Metadata sources to enable whenever the library "%s" is opened.') % name
        if origin == ORIGIN_DEFAULT:
            intro += ' ' + _('This library has no profile yet, so the default'
                             ' profile is shown. OK gives it its own profile.')
        from calibre_plugins.library_source_profiles.dialogs import edit_profile
        new = edit_profile(self.gui, _('Source profile: %s') % name, intro,
                           profile, profiles.default_registry().sources())
        if new is not None and self.confirm_if_jobs_running():
            self.controller.save_profile(db, new)

    @menu_action
    def save_current(self):
        db = self.db
        new = self.controller.save_current(db)
        self.show_status(_('Saved metadata sources for %(lib)s: %(src)s') % dict(
            lib=LibraryRef.from_db(db).name, src=', '.join(new['enabled_sources']) or _('none')))

    @menu_action
    def reapply(self):
        if self.confirm_if_jobs_running():
            self.controller.apply_library(self.db, reason='manual')

    @menu_action
    def reset_to_default(self):
        db = self.db
        name = LibraryRef.from_db(db).name
        if profiles.load(db) is None:
            info_dialog(self.gui, _('Nothing to reset'), _(
                'The library "%s" already uses the default profile.') % name, show=True)
            return
        if question_dialog(self.gui, _('Reset to default?'), _(
                'Delete the source profile of the library "%s" and use the default'
                ' profile from now on?') % name) and self.confirm_if_jobs_running():
            self.controller.reset_to_default(db)

    @menu_action
    def set_current_as_default(self):
        new = self.controller.set_current_as_default()
        self.show_status(_('Default metadata sources: %s') % (
            ', '.join(new['enabled_sources']) or _('none')))

    @menu_action
    def show_active(self):
        info_dialog(self.gui, _('Active source profile'),
                    '\n'.join(self.controller.describe(self.db)), show=True)

    @menu_action
    def show_settings(self):
        self.interface_action_base_plugin.do_user_config(self.gui)

    # }}}
