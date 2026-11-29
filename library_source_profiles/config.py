"""Plugin-global settings (JSONConfig) and the settings widget."""

from qt.core import (
    QButtonGroup, QCheckBox, QComboBox, QFormLayout, QGroupBox, QHBoxLayout,
    QLabel, QPushButton, QRadioButton, QVBoxLayout, QWidget,
)

from calibre.utils.config import JSONConfig

from calibre_plugins.library_source_profiles import profiles
from calibre_plugins.library_source_profiles.controller import (
    DEFAULT_SETTINGS, MODE_LOCKED, MODE_STICKY,
)

# Stored as <calibre config dir>/plugins/Library Source Profiles.json
prefs = JSONConfig('plugins/Library Source Profiles')
for _key, _value in DEFAULT_SETTINGS.items():
    prefs.defaults[_key] = _value


class ConfigWidget(QWidget):

    def __init__(self):
        QWidget.__init__(self)
        self.default_profile = profiles.normalize(prefs['default_profile'])
        self.default_profile_changed = False
        layout = QVBoxLayout(self)

        box = QGroupBox(_('When you leave a library'), self)
        bl = QVBoxLayout(box)
        self.sticky = QRadioButton(_(
            '&Sticky: remember the sources that are enabled at that moment for that library'), box)
        self.locked = QRadioButton(_(
            '&Locked: keep the saved profile; save only with "Save current sources..."'), box)
        self.mode_group = QButtonGroup(self)
        for b in (self.sticky, self.locked):
            self.mode_group.addButton(b)
            bl.addWidget(b)
        (self.locked if prefs['mode'] == MODE_LOCKED else self.sticky).setChecked(True)
        layout.addWidget(box)

        form = QFormLayout()
        self.policy = QComboBox(self)
        self.policy.addItem(_('Leave them disabled'), profiles.POLICY_DISABLED)
        self.policy.addItem(_('Enable them'), profiles.POLICY_ENABLED)
        idx = self.policy.findData(prefs['new_source_policy'])
        self.policy.setCurrentIndex(max(0, idx))
        form.addRow(_('Sources &installed after a profile was saved:'), self.policy)
        layout.addLayout(form)

        self.notify = QCheckBox(_(
            'Show the active sources in the status &bar after switching libraries'), self)
        self.notify.setChecked(bool(prefs['notify_on_switch']))
        layout.addWidget(self.notify)
        self.dry_run = QCheckBox(_(
            '&Dry run: only report what would change (nothing is switched or saved automatically)'), self)
        self.dry_run.setChecked(bool(prefs['dry_run']))
        layout.addWidget(self.dry_run)

        box = QGroupBox(_('Default profile'), self)
        bl = QVBoxLayout(box)
        la = QLabel(_('Used for libraries that have no profile of their own.'), box)
        la.setWordWrap(True)
        bl.addWidget(la)
        row = QHBoxLayout()
        self.default_summary = QLabel(box)
        self.default_summary.setWordWrap(True)
        row.addWidget(self.default_summary, 10)
        b = QPushButton(_('&Edit default profile...'), box)
        b.clicked.connect(self.edit_default)
        row.addWidget(b)
        bl.addLayout(row)
        layout.addWidget(box)
        layout.addStretch(10)
        self.update_default_summary()

    def update_default_summary(self):
        p = self.default_profile
        if p is None:
            text = _('Not set yet: it is captured from the current sources on first use.')
        else:
            text = _('Enabled: %s') % (', '.join(p['enabled_sources']) or _('none'))
        self.default_summary.setText(text)

    def edit_default(self):
        from calibre_plugins.library_source_profiles.dialogs import edit_profile
        reg = profiles.default_registry()
        base = self.default_profile or profiles.capture(registry=reg)
        new = edit_profile(self, _('Default profile'), _(
            'Sources enabled in libraries that have no profile of their own.'),
            base, reg.sources())
        if new is not None:
            self.default_profile = new
            self.default_profile_changed = True
            self.update_default_summary()

    def save_settings(self):
        """Write the settings; return True if the default profile changed."""
        prefs['mode'] = MODE_LOCKED if self.locked.isChecked() else MODE_STICKY
        prefs['new_source_policy'] = self.policy.currentData()
        prefs['notify_on_switch'] = self.notify.isChecked()
        prefs['dry_run'] = self.dry_run.isChecked()
        if self.default_profile_changed:
            prefs['default_profile'] = self.default_profile
        return self.default_profile_changed
