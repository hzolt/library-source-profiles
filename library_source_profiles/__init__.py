"""Library Source Profiles: per-library metadata download sources for calibre.

This file is loaded by every calibre process (GUI, command line tools,
workers), so it must stay light: no Qt and no plugin imports at module level.
"""

from calibre.customize import InterfaceActionBase


class LibrarySourceProfilesPlugin(InterfaceActionBase):
    name = 'Library Source Profiles'
    description = ('Remember which metadata download sources are enabled for '
                   'each library and switch them automatically when you '
                   'change libraries.')
    supported_platforms = ['windows', 'osx', 'linux']
    author = 'hzolt'
    # Written from the git tag by scripts/build.py: v1.2.3 -> (1, 2, 3).
    # Test builds (from main, or local) keep 0.0.0.
    version = (0, 0, 0)
    minimum_calibre_version = (6, 0, 0)

    actual_plugin = 'calibre_plugins.library_source_profiles.ui:LibrarySourceProfilesAction'

    def is_customizable(self):
        return True

    def config_widget(self):
        from calibre_plugins.library_source_profiles.config import ConfigWidget
        return ConfigWidget()

    def save_settings(self, config_widget):
        changed_default = config_widget.save_settings()
        ac = self.actual_plugin_
        if ac is not None:
            ac.apply_settings(default_profile_changed=changed_default)
