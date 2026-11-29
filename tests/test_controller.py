"""Session behaviour, following the manual test plan in docs/PLAN.md section 7."""

import pytest
from conftest import BOOK_SOURCES, FakeDB

from calibre_plugins.library_source_profiles import profiles as P
from calibre_plugins.library_source_profiles.controller import (
    DEFAULT_SETTINGS, ORIGIN_DEFAULT, ORIGIN_LIBRARY, Controller,
)


@pytest.fixture
def settings():
    return dict(DEFAULT_SETTINGS)


@pytest.fixture
def messages():
    return []


@pytest.fixture
def ctl(settings, registry, messages):
    return Controller(settings, registry, notify=lambda m, important=False: messages.append(m))


def start(ctl, db):
    """What initialization_complete() does."""
    ctl.ensure_default_profile()
    return ctl.apply_library(db, 'startup')


def switch(ctl, old, new):
    """What library_about_to_change() + library_changed() do."""
    ctl.leave(old, new)
    return ctl.apply_library(new, 'switch')


def test_first_run_captures_default(ctl, settings, books):
    start(ctl, books)
    assert settings['default_profile']['enabled_sources'] == BOOK_SOURCES
    assert P.load(books) is None  # still following the default


def test_switching_round_trip_sticky(ctl, registry, books, comics):
    start(ctl, books)
    switch(ctl, books, comics)
    registry.enabled = {'Comicvine'}          # user ticks boxes in Preferences
    switch(ctl, comics, books)
    assert registry.enabled == set(BOOK_SOURCES)
    assert P.load(comics)['enabled_sources'] == ['Comicvine']
    switch(ctl, books, comics)
    assert registry.enabled == {'Comicvine'}


def test_restart_in_comics(settings, registry, books, comics, ctl):
    start(ctl, books)
    switch(ctl, books, comics)
    registry.enabled = {'Comicvine'}
    ctl.autosave(comics, 'shutdown')
    registry.enabled = set(BOOK_SOURCES)      # e.g. changed by another tool
    fresh = Controller(settings, registry)
    start(fresh, comics)
    assert registry.enabled == {'Comicvine'}


def test_locked_mode_does_not_save_on_leave(ctl, settings, registry, books, comics):
    settings['mode'] = 'locked'
    start(ctl, books)
    switch(ctl, books, comics)
    registry.enabled = {'Comicvine'}
    switch(ctl, comics, books)
    assert P.load(comics) is None
    switch(ctl, books, comics)
    assert registry.enabled == set(BOOK_SOURCES)   # comics follows the default


def test_unchanged_library_keeps_following_default(ctl, settings, registry, books, comics):
    start(ctl, books)
    switch(ctl, books, comics)
    switch(ctl, comics, books)
    assert P.load(books) is None and P.load(comics) is None
    settings['default_profile'] = P.make_profile(['Google'], registry.sources())
    switch(ctl, books, comics)
    assert registry.enabled == {'Google'}


def test_dry_run_never_saves_or_switches(ctl, settings, registry, books, comics, messages):
    P.save(comics, P.make_profile(['Comicvine'], registry.sources()))
    settings['dry_run'] = True
    start(ctl, books)
    switch(ctl, books, comics)
    assert registry.enabled == set(BOOK_SOURCES)
    switch(ctl, comics, books)   # sticky would have saved Books' sources into Comics
    assert P.load(comics)['enabled_sources'] == ['Comicvine']
    assert any(m.startswith('[dry run] Metadata sources (Test-Comics)') for m in messages)


def test_autosave_requires_profile_applied_this_session(ctl, registry, books, comics):
    start(ctl, books)
    registry.enabled = {'Comicvine'}
    assert ctl.autosave(comics) is False      # comics was never applied
    assert P.load(comics) is None


def test_new_source_notice_is_shown_once(ctl, registry, books, comics, messages):
    start(ctl, books)
    switch(ctl, books, comics)
    registry.install('Kobo Books', enabled=True)
    switch(ctl, comics, books)
    assert 'Kobo Books' not in registry.enabled  # policy: disabled
    assert 'new sources left off: Kobo Books' in messages[-1]
    switch(ctl, books, comics)
    switch(ctl, comics, books)
    assert 'Kobo Books' not in messages[-1]


def test_missing_source_warns_and_survives_sticky_save(ctl, registry, books, comics, messages):
    # Profile written on a PC that has "Barnes & Noble" installed
    P.save(comics, P.make_profile(['Comicvine', 'Barnes & Noble'],
                                  list(registry.sources()) + ['Barnes & Noble']))
    start(ctl, books)
    switch(ctl, books, comics)
    assert 'not installed here: Barnes & Noble' in messages[-1]
    registry.enabled.add('Google')
    switch(ctl, comics, books)                   # sticky save on this PC
    assert P.load(comics)['enabled_sources'] == ['Barnes & Noble', 'Comicvine', 'Google']


def test_library_renamed_keeps_profile(ctl, registry, books, comics):
    P.save(comics, P.make_profile(['Comicvine'], registry.sources()))
    start(ctl, books)
    comics.library_path = '/elsewhere/Comics (renamed)'  # profile lives in metadata.db
    switch(ctl, books, comics)
    assert registry.enabled == {'Comicvine'}


def test_reopening_same_library_saves_to_new_connection(ctl, registry, books):
    # e.g. Restore database: calibre opens a second connection to the same
    # library, with its own prefs cache, before library_about_to_change().
    start(ctl, books)
    registry.enabled = {'Comicvine'}
    reopened = FakeDB(books.library_path)
    switch(ctl, books, reopened)
    assert P.load(reopened)['enabled_sources'] == ['Comicvine']
    assert registry.enabled == {'Comicvine'}


def test_menu_actions(ctl, settings, registry, books):
    start(ctl, books)
    registry.enabled = {'Google'}
    ctl.save_current(books)
    assert ctl.resolve(books)[1] == ORIGIN_LIBRARY
    ctl.reset_to_default(books)
    assert ctl.resolve(books)[1] == ORIGIN_DEFAULT
    assert registry.enabled == set(BOOK_SOURCES)
    registry.enabled = {'Open Library'}
    ctl.set_current_as_default()
    assert settings['default_profile']['enabled_sources'] == ['Open Library']


def test_edit_dialog_prefill_depends_on_mode(ctl, settings, registry, books):
    start(ctl, books)
    registry.enabled = {'Comicvine'}
    assert ctl.editable_profile(books)[0]['enabled_sources'] == ['Comicvine']
    settings['mode'] = 'locked'
    assert ctl.editable_profile(books)[0]['enabled_sources'] == BOOK_SOURCES


def test_describe_shows_pending_changes(ctl, registry, books):
    start(ctl, books)
    registry.enabled.discard('Google')
    text = '\n'.join(ctl.describe(books))
    assert 'Library: Test-Books' in text
    assert 'Off now, on in the profile: Google' in text
    assert 'saved to this library when you leave it' in text


def test_invalid_settings_fall_back(ctl, settings):
    settings['mode'] = 'bogus'
    settings['new_source_policy'] = 'maybe'
    assert ctl.mode == 'sticky' and ctl.new_source_policy == 'disabled'
