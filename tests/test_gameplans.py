import pytest

from trace_app.gameplans import stage_gameplans
from trace_app.roster import RosterError


def workspace():
    return {
        'name': 'NBA 2K27 roster',
        'teams': [
            {'team_id': 'game-team-0', 'name': 'Toronto Raptors',
             'coaching': {'values': {'Help Defense': 50, 'Zone Usage Frequency': 50, 'Run Plays Frequency': 50}}},
            {'team_id': 'game-team-1', 'name': 'Miami Heat'},
        ],
        'players': [
            {'player_id': f'game-{i}', 'name': name, 'team_id': 'game-team-0', 'vitals': {'Play Type 1': 'None'}}
            for i, name in enumerate(['Ann One', 'Ben Two', 'Cal Three', 'Dee Four', 'Eli Five Jr.'])
        ] + [{'player_id': 'game-9', 'name': 'Other Guy', 'team_id': 'game-team-1'}],
    }


def export(**overrides):
    names = ['Ann One', 'Ben Two', 'Cal Three', 'Dee Four', 'Eli Five Jr']
    lineup = [{'position': pos, 'player': name, 'initiator': pos == 'PG',
               'play_types_2k27': ['Isolation', 'Pnr Screener', 'Handoff Ballhandler', '3PT']}
              for pos, name in zip(['PG', 'SG', 'SF', 'PF', 'C'], names)]
    plan = {'team': 'Toronto Raptors', 'slot': 2, 'name': 'Main', 'problems': [],
            'lineup': lineup, 'strategy': {'help_defense': 60, 'zone_usage': 40, 'run_plays': 20}}
    plan.update(overrides)
    return {'format': 'trc-gameplans', 'version': 1, 'teams': [plan]}


def test_stages_play_types_initiator_and_sliders():
    merged, scope, warnings, starters = stage_gameplans(export(), workspace())
    staged = {p['player_id']: p['vitals'] for p in scope['players']}
    assert staged['game-0'] == {'Play Type 1': 'Isolation', 'Play Type 2': 'Pnr Screener',
                                'Play Type 3': 'Handoff Ballhandler', 'Play Type 4': '3PT', 'Play Initiator': 'Yes'}
    assert staged['game-1']['Play Initiator'] == 'No'
    assert 'game-4' in staged  # "Eli Five Jr" matches "Eli Five Jr." (optional period)
    assert [t['team_id'] for t in scope['teams']] == ['game-team-0']
    assert scope['teams'][0]['coaching']['values'] == {'Help Defense': 60, 'Zone Usage Frequency': 40,
                                                       'Run Plays Frequency': 20}
    team = next(t for t in merged['teams'] if t['team_id'] == 'game-team-0')
    assert team['coaching']['values']['Help Defense'] == 60
    assert next(p for p in merged['players'] if p['player_id'] == 'game-0')['vitals']['Play Type 2'] == 'Pnr Screener'
    assert starters[0]['starters']['C'] == 'Eli Five Jr'
    assert any('starters (set in game): PG Ann One' in w for w in warnings)


def test_skips_players_not_on_that_team_and_unknown_teams():
    plan = export()
    plan['teams'][0]['lineup'][0]['player'] = 'Other Guy'  # on the Heat in the game
    plan['teams'].append({'team': 'Nowhere Team', 'lineup': [], 'strategy': {}})
    _, scope, warnings, _ = stage_gameplans(plan, workspace())
    assert 'game-9' not in {p['player_id'] for p in scope['players']}
    assert any('Other Guy: not on this team' in w for w in warnings)
    assert any('Nowhere Team: team not found' in w for w in warnings)


def test_team_without_readable_coaching_keeps_sliders_out():
    plan = export(team='Miami Heat', lineup=[])
    _, scope, warnings, _ = stage_gameplans(plan, workspace())
    assert scope['teams'] == []
    assert any('coaching values were not read' in w for w in warnings)


def test_duplicate_starter_is_staged_once_and_site_problems_shown():
    plan = export(problems=['Ann One is listed at both PG and SG.'])
    plan['teams'][0]['lineup'][1]['player'] = 'Ann One'
    _, scope, warnings, _ = stage_gameplans(plan, workspace())
    assert [p['player_id'] for p in scope['players']].count('game-0') == 1
    assert any('website flags' in w for w in warnings)


def test_rejects_other_documents():
    with pytest.raises(RosterError):
        stage_gameplans({'players': []}, workspace())
