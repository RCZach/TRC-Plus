import copy

import pytest

from trace_app.gameplan import apply_gameplans, validate_gameplans
from trace_app.roster import RosterError

BUILD = '6AFF76E7:42B86000'
CATEGORIES = ('attributes', 'tendencies', 'badges', 'vitals', 'signatures', 'advanced', 'gear',
              'accessories', 'hotzones', 'appearance')


def player(identity, name, team):
    return {'player_id': identity, 'name': name, 'team_id': team, **{c: {} for c in CATEGORIES}}


def workspace():
    values = {'Playbook': 0, 'Offensive Tempo': 9, 'Run Plays Frequency': 62, 'Zone Usage Frequency': 8,
              'Help Defense': 74, 'Offensive Focus': 5}
    return {'name': 'NBA 2K27 roster', 'players': [
        player('game-1', 'Aaron Guangdong', 'game-team-2'),
        player('game-2', 'Pup Smoke', 'game-team-2'),
        player('game-3', 'Steve Nash', 'game-team-28'),
        player('game-4', 'Twin Name', 'game-team-2'),
        player('game-5', 'Twin Name', 'game-team-28'),
    ], 'teams': [
        # Two same-named teams: only membership can tell them apart.
        {'team_id': 'game-team-2', 'name': 'Phoenix Suns', 'coaching': {'values': dict(values)}},
        {'team_id': 'game-team-28', 'name': 'Phoenix Suns', 'coaching': {'values': dict(values)}},
    ]}


def scope_of(roster):
    scope = copy.deepcopy(roster)
    for record in scope['players']:
        for category in CATEGORIES:
            record[category] = {}
    for team in scope['teams']:
        team.pop('coaching', None)
    return scope


def plan(lineup, **strategy):
    return {'team': 'Phoenix Suns', 'strategy': {'playbook': '03 Lakers', 'offensive_tempo': 'Patient Offense',
                                                  'run_plays': 20, 'zone_usage': 10, 'help_defense': 60, **strategy},
            'lineup': lineup}


def slot(name, touches=70, initiator=True, play_types=('Isolation', 'Post Up Low', 'Cutter', '3PT')):
    return {'name': name, 'touches': touches, 'initiator': initiator, 'play_types': list(play_types)}


def test_plan_applies_to_the_team_its_lineup_belongs_to():
    roster = workspace()
    plans = validate_gameplans({'gameplans': [plan({'PG': slot('Pup Smoke'), 'SF': slot('Aaron Guangdong', 55, False)})]})
    merged, scope, warnings, applied = apply_gameplans(plans, roster, scope_of(roster), BUILD)
    assert applied == ['game-team-2'] and warnings == []
    team = next(t for t in scope['teams'] if t['team_id'] == 'game-team-2')
    assert team['coaching']['values'] == {'Playbook': 230, 'Offensive Tempo': 7, 'Run Plays Frequency': 20,
                                          'Zone Usage Frequency': 10, 'Help Defense': 60}
    assert 'coaching' not in next(t for t in scope['teams'] if t['team_id'] == 'game-team-28')
    aaron = next(p for p in scope['players'] if p['player_id'] == 'game-1')
    assert aaron['tendencies'] == {'Touches': 55}
    assert aaron['vitals'] == {'Play Initiator': 0, 'Play Type 1': 1, 'Play Type 2': 8, 'Play Type 3': 11, 'Play Type 4': 15}
    assert next(p for p in merged['players'] if p['player_id'] == 'game-1')['tendencies']['Touches'] == 55
    assert roster['teams'][0]['coaching']['values']['Playbook'] == 0  # inputs are not mutated


@pytest.mark.parametrize('lineup, reason', [
    ({'PG': slot('Pup Smoke'), 'C': slot('Steve Nash')}, 'different game teams'),
    ({'PG': slot('Pup Smoke'), 'C': slot('Nobody Here')}, 'not in the loaded roster'),
    ({'PG': slot('Twin Name')}, 'ambiguous'),
    ({}, 'no lineup players'),
])
def test_plans_without_one_clear_team_are_skipped(lineup, reason):
    roster = workspace()
    merged, scope, warnings, applied = apply_gameplans(validate_gameplans({'gameplans': [plan(lineup)]}),
                                                       roster, scope_of(roster), BUILD)
    assert applied == [] and len(warnings) == 1 and reason in warnings[0]
    assert all('coaching' not in t for t in scope['teams'])
    assert all(not p['tendencies'] and not p['vitals'] for p in scope['players'])


def test_unmapped_values_become_warnings_not_guesses():
    roster = workspace()
    lineup = {'PG': slot('Pup Smoke', touches=95, play_types=('Isolation', 'Teleport', 'Cutter', '3PT'))}
    plans = validate_gameplans({'gameplans': [plan(lineup, playbook='Imaginary', defensive_focus='Protect The Paint')]})
    _, scope, warnings, applied = apply_gameplans(plans, roster, scope_of(roster), BUILD)
    assert applied == ['game-team-2']
    text = '\n'.join(warnings)
    assert 'Playbook' in text and 'Touches' in text and 'Play Types' in text
    assert 'Defensive Focus: not mapped' in text  # not readable for this team in the fixture
    pup = next(p for p in scope['players'] if p['player_id'] == 'game-2')
    assert pup['tendencies'] == {} and pup['vitals'] == {'Play Initiator': 1}


def test_choice_fields_stay_unwritten_on_builds_without_a_choice_table():
    roster = workspace()
    _, scope, warnings, _ = apply_gameplans(validate_gameplans({'gameplans': [plan({'PG': slot('Pup Smoke')})]}),
                                            roster, scope_of(roster), '6AD2E48C:36532000')
    values = next(t for t in scope['teams'] if t['team_id'] == 'game-team-2')['coaching']['values']
    assert 'Playbook' not in values and 'Offensive Tempo' not in values
    assert values['Run Plays Frequency'] == 20
    assert any('not verified for this game build' in w for w in warnings)


@pytest.mark.parametrize('document', [
    {'gameplans': 'nope'}, {'gameplans': [{'team': 'X'}]},
    {'gameplans': [{'team': 'X', 'strategy': {}, 'lineup': {'PG': 'Pup'}}]},
])
def test_malformed_gameplans_are_rejected(document):
    with pytest.raises(RosterError):
        validate_gameplans(document)
