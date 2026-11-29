from conftest import ALL_SOURCES, BOOK_SOURCES, FakeDB, FakeRegistry

from calibre_plugins.library_source_profiles import profiles as P


def test_capture_snapshots_enabled_and_known(registry):
    p = P.capture(registry=registry)
    assert p['version'] == 1
    assert p['enabled_sources'] == ['Amazon.com', 'Google', 'Open Library']
    assert set(p['known_sources']) == set(ALL_SOURCES)
    assert p['updated']


def test_capture_keeps_sources_not_installed_here(registry):
    # Saved on another computer that has "Barnes & Noble" (on) and "Douban" (off).
    previous = P.make_profile(['Comicvine', 'Barnes & Noble'],
                              ALL_SOURCES + ['Barnes & Noble', 'Douban'])
    previous['phase3_setting'] = {'x': 1}
    p = P.capture(previous=previous, registry=registry)
    assert 'Barnes & Noble' in p['enabled_sources']
    assert 'Douban' in p['known_sources'] and 'Douban' not in p['enabled_sources']
    # Installed sources reflect the live state, not the previous profile
    assert 'Comicvine' not in p['enabled_sources']
    # Keys from newer plugin versions survive
    assert p['phase3_setting'] == {'x': 1}


def test_apply_switches_and_is_idempotent(registry):
    comics = P.make_profile(['Comicvine'], ALL_SOURCES)
    r = P.apply(comics, registry=registry)
    assert registry.enabled == {'Comicvine'}
    assert sorted(r.changed) == sorted([('Comicvine', True), ('Amazon.com', False),
                                        ('Google', False), ('Open Library', False)])
    registry.calls.clear()
    r = P.apply(comics, registry=registry)
    assert r.changed == [] and registry.calls == []


def test_apply_reports_missing_sources_without_failing(registry):
    p = P.make_profile(['Google', 'Barnes & Noble'], ALL_SOURCES + ['Barnes & Noble'])
    r = P.apply(p, registry=registry)
    assert r.missing == ['Barnes & Noble']
    assert registry.enabled == {'Google'}


def test_new_source_policy(registry):
    p = P.make_profile(['Google'], ['Google', 'Amazon.com'])  # older profile
    r = P.apply(p, P.POLICY_DISABLED, registry=registry)
    assert set(r.new_sources) == {'Open Library', 'Google Images', 'Comicvine'}
    assert registry.enabled == {'Google'}
    r = P.apply(p, P.POLICY_ENABLED, registry=registry)
    assert registry.enabled == {'Google', 'Open Library', 'Google Images', 'Comicvine'}


def test_known_sources_none_means_nothing_is_new(registry):
    p = P.normalize({'enabled_sources': ['Google']})
    assert p['known_sources'] is None
    r = P.apply(p, P.POLICY_ENABLED, registry=registry)
    assert r.new_sources == [] and registry.enabled == {'Google'}


def test_dry_run_changes_nothing(registry):
    r = P.apply(P.make_profile(['Comicvine'], ALL_SOURCES), dry_run=True, registry=registry)
    assert registry.enabled == set(BOOK_SOURCES) and registry.calls == []
    assert ('Comicvine', True) in r.changed
    assert P.summary(r, 'Comics').startswith('[dry run] Metadata sources (Comics): Comicvine')


def test_source_that_cannot_be_disabled_is_reported(registry):
    reg = FakeRegistry(['Google', 'Pinned'], enabled=['Google', 'Pinned'], fixed=['Pinned'])
    r = P.apply(P.make_profile(['Google'], ['Google', 'Pinned']), registry=reg)
    assert r.failed and r.failed[0][0] == 'Pinned'
    assert 'could not change: Pinned' in P.summary(r, 'X')


def test_acknowledge_new_sources():
    p = P.make_profile(['Google'], ['Google'])
    off = P.acknowledge_new_sources(p, ['Comicvine'], P.POLICY_DISABLED)
    assert off['enabled_sources'] == ['Google'] and 'Comicvine' in off['known_sources']
    on = P.acknowledge_new_sources(p, ['Comicvine'], P.POLICY_ENABLED)
    assert on['enabled_sources'] == ['Comicvine', 'Google']


def test_normalize_rejects_junk():
    for junk in (None, [], 'x', {}, {'enabled_sources': 'Google'},
                 {'enabled_sources': [1, 2]}):
        assert P.normalize(junk) is None
    p = P.normalize({'enabled_sources': ['b', 'A'], 'known_sources': 'bad'})
    assert p['enabled_sources'] == ['A', 'b'] and p['known_sources'] is None


def test_edited_profile_marks_everything_shown_as_known():
    base = P.make_profile(['Comicvine', 'Barnes & Noble'], ['Comicvine', 'Barnes & Noble'])
    p = P.edited_profile(base, ['Google'], ['Google', 'Comicvine'])
    assert p['enabled_sources'] == ['Google']
    assert set(p['known_sources']) == {'Google', 'Comicvine', 'Barnes & Noble'}


def test_storage_roundtrip():
    db = FakeDB('/libs/X')
    assert P.load(db) is None
    p = P.make_profile(['Google'], ['Google'])
    P.save(db, p)
    assert P.load(db)['enabled_sources'] == ['Google']
    P.delete(db)
    assert P.load(db) is None


def test_summary_mentions_problems(registry):
    p = P.make_profile(['Comicvine', 'Gone'], ['Comicvine', 'Gone'])
    msg = P.summary(P.apply(p, registry=registry), 'Comics')
    assert msg.startswith('Metadata sources (Comics): Comicvine')
    assert 'not installed here: Gone' in msg
    assert 'new sources left off:' in msg
