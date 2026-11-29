"""Profile editor: a checklist of metadata sources."""

from qt.core import (
    QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QListWidget,
    QListWidgetItem, QPushButton, Qt, QVBoxLayout,
)

from calibre_plugins.library_source_profiles import profiles


class ProfileDialog(QDialog):
    """Edit which sources a profile enables.

    Installed sources are listed normally.  Sources the profile mentions but
    that are not installed on this computer are listed too (so they can be
    switched off), marked "not installed here", and are kept in the profile.
    """

    def __init__(self, parent, title, intro, profile, installed_names):
        QDialog.__init__(self, parent)
        self.setWindowTitle(title)
        self.base = profile
        self.installed = set(installed_names)

        layout = QVBoxLayout(self)
        label = QLabel(intro, self)
        label.setWordWrap(True)
        layout.addWidget(label)

        self.list = QListWidget(self)
        layout.addWidget(self.list)
        enabled = set(profile['enabled_sources']) if profile else set()
        known = profile.get('known_sources') if profile else None
        absent = (set(known or ()) | enabled) - self.installed
        for name in profiles.sort_names(self.installed | absent):
            text = name
            if name not in self.installed:
                text += '  (not installed here)'
            elif known is not None and name not in known:
                text += '  (new)'
            item = QListWidgetItem(text, self.list)
            item.setData(Qt.ItemDataRole.UserRole, name)
            item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if name in enabled else Qt.CheckState.Unchecked)
            if name not in self.installed:
                f = item.font()
                f.setItalic(True)
                item.setFont(f)

        row = QHBoxLayout()
        for text, state in ((_('Select &all'), Qt.CheckState.Checked),
                            (_('Select &none'), Qt.CheckState.Unchecked)):
            b = QPushButton(text, self)
            b.clicked.connect(lambda checked=False, s=state: self.set_all(s))
            row.addWidget(b)
        row.addStretch(10)
        layout.addLayout(row)

        sb = QDialogButtonBox.StandardButton
        bb = QDialogButtonBox(sb.Ok | sb.Cancel, self)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        layout.addWidget(bb)
        self.resize(420, 480)

    def items(self):
        return [self.list.item(i) for i in range(self.list.count())]

    def set_all(self, state):
        for item in self.items():
            item.setCheckState(state)

    def enabled_sources(self):
        return [item.data(Qt.ItemDataRole.UserRole) for item in self.items()
                if item.checkState() == Qt.CheckState.Checked]

    def profile(self):
        """The edited profile (call after exec() returned Accepted)."""
        return profiles.edited_profile(self.base, self.enabled_sources(), self.installed)


def edit_profile(parent, title, intro, profile, installed_names):
    """Show the editor; return the edited profile or None if cancelled."""
    d = ProfileDialog(parent, title, intro, profile, installed_names)
    if d.exec() == QDialog.DialogCode.Accepted:
        return d.profile()
    return None
