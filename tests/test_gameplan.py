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
        player('game-6', 'Bench Only', 'game-team-28'),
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


def plan(lineup, roster=(), **strategy):
    return {'team': 'Phoenix Suns', 'roster': list(roster), 'strategy': {'playbook': '03 Lakers', 'offensive_tempo': 'Patient Offense',
                                                  'run_plays': 20, 'zone_usage': 10, 'help_defense': 60, **strategy},
            'lineup': lineup}


def slot(name, touches=70, initiator=True, play_types=('Isolation', 'Post Up Low', 'Cutter', '3PT')):
    return {'name': name, 'touches': touches, 'initiator': initiator, 'play_types': list(play_types)}


def test_plan_applies_to_the_team_its_lineup_belongs_to():
    roster = workspace()
    plans = validate_gameplans({'gameplans': [plan({'PG': slot('Pup Smoke'), 'SF': slot('Aaron Guangdong', 55, False)})]})
    merged, scope, warnings, applied, players = apply_gameplans(plans, roster, scope_of(roster), BUILD)
    assert applied == ['game-team-2'] and warnings == [] and players == ['game-2', 'game-1']
    team = next(t for t in scope['teams'] if t['team_id'] == 'game-team-2')
    assert team['coaching']['values'] == {'Playbook': 230, 'Offensive Tempo': 7, 'Run Plays Frequency': 20,
                                          'Zone Usage Frequency': 10, 'Help Defense': 60}
    assert 'coaching' not in next(t for t in scope['teams'] if t['team_id'] == 'game-team-28')
    aaron = next(p for p in scope['players'] if p['player_id'] == 'game-1')
    assert aaron['tendencies'] == {'Touches': 55}
    assert aaron['vitals'] == {'Play Initiator': 0, 'Play Type 1': 1, 'Play Type 2': 8, 'Play Type 3': 11, 'Play Type 4': 15}
    assert next(p for p in merged['players'] if p['player_id'] == 'game-1')['tendencies']['Touches'] == 55
    assert roster['teams'][0]['coaching']['values']['Playbook'] == 0  # inputs are not mutated


def run(*plans):
    roster = workspace()
    return apply_gameplans(validate_gameplans({'gameplans': list(plans)}), roster, scope_of(roster), BUILD)


def player_scope(scope, identity):
    return next(p for p in scope['players'] if p['player_id'] == identity)


def coached(scope):
    return [t['team_id'] for t in scope['teams'] if 'coaching' in t]


def test_lineup_players_on_different_game_teams_each_get_their_settings():
    # Two of three site players are on game-team-28: it gets the coach settings.
    _, scope, warnings, applied, players = run(
        plan({'PG': slot('Pup Smoke', 66), 'C': slot('Steve Nash', 80)}, roster=['Steve Nash', 'Bench Only']))
    assert warnings == [] and applied == ['game-team-28'] and coached(scope) == ['game-team-28']
    assert sorted(players) == ['game-2', 'game-3']
    assert player_scope(scope, 'game-2')['tendencies'] == {'Touches': 66}
    assert player_scope(scope, 'game-3')['tendencies'] == {'Touches': 80}
    assert player_scope(scope, 'game-3')['vitals']['Play Type 4'] == 15


def test_site_roster_outvotes_the_lineup_to_pick_the_coach_team():
    workspace_players = ['Aaron Guangdong', 'Pup Smoke']  # both on game-team-2
    _, scope, _, applied, _ = run(plan({'C': slot('Steve Nash')}, roster=workspace_players + ['Steve Nash']))
    assert applied == ['game-team-2']


def test_unresolved_players_warn_but_the_rest_of_the_plan_applies():
    _, scope, warnings, applied, players = run(
        plan({'PG': slot('Pup Smoke'), 'C': slot('Nobody Here'), 'SF': slot('Twin Name')}))
    assert applied == ['game-team-2'] and players == ['game-2']
    assert len(warnings) == 2
    assert any('Nobody Here (not in the loaded roster); player settings skipped' in w for w in warnings)
    assert any('Twin Name (ambiguous); player settings skipped' in w for w in warnings)
    # Ambiguous names never touch either same-named player.
    assert not player_scope(scope, 'game-4')['vitals'] and not player_scope(scope, 'game-5')['vitals']


def test_tied_vote_skips_only_the_coach_settings():
    _, scope, warnings, applied, players = run(plan({'PG': slot('Pup Smoke'), 'C': slot('Steve Nash')}))
    assert applied == [] and coached(scope) == []
    assert sorted(players) == ['game-2', 'game-3']
    assert len(warnings) == 1 and 'coach settings skipped' in warnings[0] and 'split evenly' in warnings[0]


def test_no_matching_team_skips_only_the_coach_settings():
    _, scope, warnings, applied, players = run(plan({'PG': slot('Nobody Here')}, roster=['Twin Name']))
    assert applied == [] and players == [] and coached(scope) == []
    assert any('none of its players are on a loaded game team' in w for w in warnings)
    assert all(not p['tendencies'] and not p['vitals'] for p in scope['players'])


def test_same_named_game_teams_are_told_apart_by_membership():
    _, _, _, applied, _ = run(plan({'C': slot('Steve Nash')}))
    assert applied == ['game-team-28']  # both game teams are called Phoenix Suns


def test_plan_without_lineup_players_is_skipped():
    _, scope, warnings, applied, players = run(plan({}, roster=['Pup Smoke']))
    assert applied == [] and players == [] and 'no lineup players' in warnings[0]
    assert coached(scope) == []


def test_unmapped_values_become_warnings_not_guesses():
    roster = workspace()
    lineup = {'PG': slot('Pup Smoke', touches=95, play_types=('Isolation', 'Teleport', 'Cutter', '3PT'))}
    plans = validate_gameplans({'gameplans': [plan(lineup, playbook='Imaginary', defensive_focus='Protect The Paint')]})
    _, scope, warnings, applied, _ = apply_gameplans(plans, roster, scope_of(roster), BUILD)
    assert applied == ['game-team-2']
    text = '\n'.join(warnings)
    assert 'Playbook' in text and 'Touches' in text and 'Play Types' in text
    assert 'Defensive Focus: not mapped' in text  # not readable for this team in the fixture
    pup = next(p for p in scope['players'] if p['player_id'] == 'game-2')
    assert pup['tendencies'] == {} and pup['vitals'] == {'Play Initiator': 1}


def test_choice_fields_stay_unwritten_on_builds_without_a_choice_table():
    roster = workspace()
    _, scope, warnings, _, _ = apply_gameplans(validate_gameplans({'gameplans': [plan({'PG': slot('Pup Smoke')})]}),
                                            roster, scope_of(roster), '6AD2E48C:36532000')
    values = next(t for t in scope['teams'] if t['team_id'] == 'game-team-2')['coaching']['values']
    assert 'Playbook' not in values and 'Offensive Tempo' not in values
    assert values['Run Plays Frequency'] == 20
    assert any('not verified for this game build' in w for w in warnings)


@pytest.mark.parametrize('document', [
    {'gameplans': 'nope'}, {'gameplans': [{'team': 'X'}]},
    {'gameplans': [{'team': 'X', 'strategy': {}, 'lineup': {'PG': 'Pup'}}]},
    {'gameplans': [{'team': 'X', 'strategy': {}, 'lineup': {}, 'roster': 'Pup Smoke'}]},
    {'gameplans': [{'team': 'X', 'strategy': {}, 'lineup': {}, 'roster': [7]}]},
    {'gameplans': [{'team': 'X', 'strategy': {}, 'lineup': {}, 'roster': ['A'] * 101}]},
])
def test_malformed_gameplans_are_rejected(document):
    with pytest.raises(RosterError):
        validate_gameplans(document)
