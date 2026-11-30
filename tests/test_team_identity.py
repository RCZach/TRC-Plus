from copy import deepcopy

from trace_app.team_identity import TEAM_IDENTITY_BUILD, TEAM_LABELS, populate_team_labels


def team(identity='game-team-90', kind=1, candidate=594, name='Philadelphia 76ers'):
    return {'team_id': identity, 'name': name, 'metadata': {
        'source': 'game', 'original_team_type': kind,
        'original_team_id_candidate': candidate}}


def test_labels_follow_native_key_without_changing_identity_or_name():
    teams = [team(), team('game-team-117', candidate=595),
             team('game-team-1', kind=27, candidate=770),
             team('game-team-38', kind=0, candidate=0)]
    before = deepcopy(teams)
    populate_team_labels(teams, TEAM_IDENTITY_BUILD.upper())
    assert [t['metadata'].get('team_display_name') for t in teams] == [
        '1976-77 Philadelphia 76ers', '2000-01 Philadelphia 76ers',
        'All-Time Philadelphia 76ers', None]
    for current, original in zip(teams, before):
        assert current['team_id'] == original['team_id']
        assert current['name'] == original['name']
    teams[0]['team_id'] = 'game-team-72'
    populate_team_labels(teams, TEAM_IDENTITY_BUILD)
    assert teams[0]['metadata']['team_display_name'] == '1976-77 Philadelphia 76ers'


def test_uncertain_keys_and_other_builds_remain_unlabeled():
    cases = [team(), team(kind=27, candidate=594), team(candidate=9999),
             team(name='Renamed 76ers'), team(candidate=True)]
    cases[0]['metadata'].pop('original_team_type')
    populate_team_labels(cases, TEAM_IDENTITY_BUILD)
    assert all('team_display_name' not in t['metadata'] for t in cases)
    valid = team()
    populate_team_labels([valid], TEAM_IDENTITY_BUILD)
    populate_team_labels([valid], 'other-build')
    assert 'team_display_name' not in valid['metadata']


def test_duplicate_key_invalidates_both_labels_even_with_different_names():
    a, b = team(), team('game-team-999', name='Custom copy')
    populate_team_labels([a], TEAM_IDENTITY_BUILD)
    populate_team_labels([a, b], TEAM_IDENTITY_BUILD)
    assert all('team_display_name' not in t['metadata'] for t in (a, b))


def test_catalog_contains_all_previously_matched_special_teams():
    assert len(TEAM_LABELS) == 96
    assert sum(key[0] == 1 for key in TEAM_LABELS) == 66
    assert sum(key[0] == 27 for key in TEAM_LABELS) == 30
