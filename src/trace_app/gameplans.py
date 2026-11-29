"""Stage TRC website game plans as reviewed game changes (never writes by itself).

The website's staff export ("trc-gameplans", version 1) lists every team's
active game plan: five starters by full name with their play types and play
initiator flag, plus the Help Defense / Zone Usage / Run Plays sliders.

This module only maps that document onto the loaded workspace, using fields
TRACE already writes through its reviewed preview/apply flow:

* per starter: Vitals "Play Type 1-4" and "Play Initiator";
* per team: Coaching "Help Defense", "Zone Usage Frequency" and
  "Run Plays Frequency" (when the team's coach record is writable).

Starters themselves (the lineup order) are reported but not written: the
rotation remains read only in TRACE until lineup writes are verified for the
build. Teams and players are matched by exact full name (the same matching
rules as the TRC player import); anything ambiguous or missing is skipped
with a warning instead of guessed.
"""

import copy

from .roster import RosterError, validate_roster
from .trc import matching_name

FORMAT = 'trc-gameplans'
POSITIONS = ('PG', 'SG', 'SF', 'PF', 'C')
PLAY_TYPES = {'None', 'Isolation', 'Isolation Point', 'Iso Wing', 'Pnr Ballhandler', 'P&R Point', 'Pnr Wing',
              'Pnr Screener', 'Low Post', 'High Post', 'Guard Post', 'Cutter', 'Handoff',
              'Handoff Ballhandler', 'Mid Range', '3PT'}
SLIDERS = {'help_defense': 'Help Defense', 'zone_usage': 'Zone Usage Frequency', 'run_plays': 'Run Plays Frequency'}


def _check_document(document):
    if not isinstance(document, dict) or document.get('format') != FORMAT:
        raise RosterError('Choose a game plan export downloaded from the TRC website (Game plan readiness page).')
    if document.get('version') != 1:
        raise RosterError('This game plan export version is not supported; update TRACE.')
    teams = document.get('teams')
    if not isinstance(teams, list) or len(teams) > 64:
        raise RosterError('The game plan export has no valid teams list.')
    return teams


def stage_gameplans(document, target):
    """Return (merged workspace, scoped sync roster, warnings, starters summary)."""

    teams = _check_document(document)
    merged = validate_roster(target)
    scope = {'name': 'TRC game plans', 'players': [], 'teams': []}
    scoped_players = {}
    warnings, starters = [], []

    by_team_name = {}
    for team in merged['teams']:
        by_team_name.setdefault(matching_name(team['name']), []).append(team)
    players_by_team = {}
    for player in merged['players']:
        players_by_team.setdefault(player.get('team_id'), {}).setdefault(matching_name(player['name']), []).append(player)

    for plan in teams:
        if not isinstance(plan, dict) or not isinstance(plan.get('team'), str):
            raise RosterError('Each game plan needs a team name.')
        label = plan['team']
        for problem in plan.get('problems') or []:
            warnings.append(f'{label}: website flags "{problem}"')
        matches = by_team_name.get(matching_name(label), [])
        if len(matches) != 1:
            warnings.append(f"{label}: {'ambiguous team name' if matches else 'team not found in the loaded roster'}; skipped.")
            continue
        team = matches[0]
        roster = players_by_team.get(team['team_id'], {})
        lineup = plan.get('lineup') or []
        if not isinstance(lineup, list):
            raise RosterError(f'{label}: lineup must be a list.')
        row = {'team': team['name'], 'slot': plan.get('slot'), 'plan': plan.get('name'), 'starters': {}}
        for entry in lineup:
            if not isinstance(entry, dict) or entry.get('position') not in POSITIONS:
                continue
            position, name = entry['position'], entry.get('player')
            row['starters'][position] = name
            if not isinstance(name, str) or not name.strip():
                continue
            found = roster.get(matching_name(name), [])
            if len(found) != 1:
                warnings.append(f"{label} {position} {name}: {'ambiguous name' if found else 'not on this team in the loaded roster'}; skipped.")
                continue
            player = found[0]
            values = {}
            play_types = entry.get('play_types_2k27') or []
            if not isinstance(play_types, list):
                play_types = []
            for index, play_type in enumerate(play_types[:4], start=1):
                if play_type in PLAY_TYPES:
                    values[f'Play Type {index}'] = play_type
                else:
                    warnings.append(f'{label} {position} {name}: play type {index} has no 2K27 match; skipped.')
            if isinstance(entry.get('initiator'), bool):
                values['Play Initiator'] = 'Yes' if entry['initiator'] else 'No'
            if not values:
                continue
            player['vitals'].update(values)
            staged = scoped_players.setdefault(player['player_id'], {
                'player_id': player['player_id'], 'name': player['name'], 'vitals': {}})
            staged['vitals'].update(copy.deepcopy(values))
        starters.append(row)
        listed = ', '.join(f"{pos} {row['starters'].get(pos) or '(empty)'}" for pos in POSITIONS)
        warnings.append(f"{team['name']} starters (set in game): {listed}")

        strategy = plan.get('strategy') or {}
        coaching = {}
        for key, field in SLIDERS.items():
            value = strategy.get(key)
            if type(value) is int and 0 <= value <= 100:
                coaching[field] = value
        if coaching:
            section = team.get('coaching')
            if not isinstance(section, dict) or not isinstance(section.get('values'), dict):
                warnings.append(f'{label}: coaching values were not read from the game; sliders skipped.')
            else:
                section['values'].update(coaching)
                scope['teams'].append({'team_id': team['team_id'], 'name': team['name'],
                                       'coaching': {'values': copy.deepcopy(coaching)}})

    scope['players'] = list(scoped_players.values())
    if starters:
        warnings.append('Starters are not written by TRACE yet; set each lineup in NBA 2K27 using the starters listed for each team.')
    return validate_roster(merged), validate_roster(scope), warnings, starters
