"""Turn Russell Cup submitted game plans into reviewable Trace roster values.

Nothing here touches the game. The result only fills a preview document; the
user still reviews the changes and authorizes Apply. A plan applies only when
its lineup players resolve to exactly one loaded game team. Values without a
verified mapping become warnings, never guesses.
"""

import copy

from .roster import RosterError
from .trc import matching_name

POSITIONS = ('PG', 'SG', 'SF', 'PF', 'C')
MAX_GAMEPLANS = 200

# Site strategy key -> Trace coaching field.
STRATEGY_FIELDS = {
    'playbook': 'Playbook',
    'offensive_focus': 'Offensive Focus',
    'offensive_tempo': 'Offensive Tempo',
    'offensive_rebounding': 'Offensive Rebounding',
    'defensive_focus': 'Defensive Focus',
    'defensive_aggression': 'Defensive Aggression',
    'defensive_rebounding': 'Defensive Rebounding',
    'run_plays': 'Run Plays Frequency',
    'zone_usage': 'Zone Usage Frequency',
    'help_defense': 'Help Defense',
}
# Site play type label -> native PLAYERDATA_PLAYTYPE ID (docs/team-mapping-notes.md).
PLAY_TYPES = {
    'Isolation': 1, 'Isolation Point': 2, 'Isolation Wing': 3, 'P&R Ball Handler': 4,
    'P&R Point': 5, 'P&R Wing': 6, 'P&R Roll Man': 7, 'Post Up Low': 8, 'Post Up High': 9,
    'Guard Post Up': 10, 'Cutter': 11, 'Handoff Receiver': 12, 'Handoff Passer': 13,
    'Mid Range': 14, '3PT': 15,
}
TOUCHES_RANGE = range(50, 91)


def validate_gameplans(document):
    """Return the export's game plans in a strict shape, or raise."""
    plans = document.get('gameplans', []) if isinstance(document, dict) else []
    if not isinstance(plans, list) or len(plans) > MAX_GAMEPLANS:
        raise RosterError('TRC game plans must be a list.')
    result = []
    for plan in plans:
        if (not isinstance(plan, dict) or not isinstance(plan.get('team'), str) or
                not isinstance(plan.get('strategy'), dict) or not isinstance(plan.get('lineup'), dict)):
            raise RosterError('A TRC game plan is malformed.')
        lineup = {}
        for position in POSITIONS:
            slot = plan['lineup'].get(position)
            if slot is None:
                continue
            if (not isinstance(slot, dict) or not isinstance(slot.get('name', ''), str) or
                    not isinstance(slot.get('play_types', []), list)):
                raise RosterError(f"{plan['team']}: game plan slot {position} is malformed.")
            lineup[position] = slot
        result.append({'team': plan['team'].strip(), 'strategy': plan['strategy'], 'lineup': lineup})
    return result


def apply_gameplans(plans, workspace, scope, build):
    """Add game-plan values to the merged workspace and the preview scope.

    workspace: the merged roster (game IDs and team links).
    scope: the preview document for this sync; it gains only plan values.
    Returns (workspace, scope, warnings, applied_team_ids).
    """
    from .coaching import coaching_value

    workspace, scope = copy.deepcopy(workspace), copy.deepcopy(scope)
    by_name = {}
    for player in workspace['players']:
        by_name.setdefault(matching_name(player['name']), []).append(player)
    teams = {team['team_id']: team for team in workspace['teams']}
    scope_teams = {team['team_id']: team for team in scope['teams']}
    scope_players = {player['player_id']: player for player in scope['players']}
    warnings, applied = [], []
    for plan in plans:
        label = plan['team']
        filled = {position: slot for position, slot in plan['lineup'].items() if slot.get('name', '').strip()}
        if not filled:
            warnings.append(f'{label} game plan: no lineup players; skipped.')
            continue
        resolved, problems = {}, []
        for position, slot in filled.items():
            matches = by_name.get(matching_name(slot['name']), [])
            if len(matches) != 1:
                problems.append(f"{slot['name']} ({'ambiguous' if matches else 'not in the loaded roster'})")
            else:
                resolved[position] = matches[0]
        team_ids = {player.get('team_id') for player in resolved.values()}
        if problems or len(team_ids) != 1 or None in team_ids:
            reason = ('; '.join(problems) if problems else
                      'lineup players are on different game teams' if len(team_ids) > 1 else
                      'lineup players have no validated game team')
            warnings.append(f'{label} game plan: {reason}; skipped.')
            continue
        team_id = team_ids.pop()
        team = teams[team_id]
        coaching = team.get('coaching')
        if not isinstance(coaching, dict) or not isinstance(coaching.get('values'), dict):
            warnings.append(f"{label} game plan: {team['name']} has no readable coach in this game build; "
                            'coach settings skipped.')
        else:
            values = {}
            for key, field in STRATEGY_FIELDS.items():
                if key not in plan['strategy']:
                    continue
                if field not in coaching['values']:
                    warnings.append(f'{label} / {field}: not mapped for this game build; skipped.')
                    continue
                try:
                    values[field] = coaching_value(field, plan['strategy'][key], build)
                except RosterError as error:
                    warnings.append(f'{label} / {field}: {error} Skipped.')
            coaching['values'].update(values)
            target = scope_teams.setdefault(team_id, {'team_id': team_id, 'name': team['name']})
            target['coaching'] = {'values': dict(values)}
        for position, player in resolved.items():
            slot = filled[position]
            tendencies, vitals = {}, {}
            touches = slot.get('touches')
            if type(touches) is int and touches in TOUCHES_RANGE:
                tendencies['Touches'] = touches
            elif touches is not None:
                warnings.append(f"{player['name']} / Touches: {touches!r} is outside 50–90; skipped.")
            if isinstance(slot.get('initiator'), bool):
                vitals['Play Initiator'] = int(slot['initiator'])
            types = slot.get('play_types', [])
            if types:
                ids = [PLAY_TYPES.get(name) if isinstance(name, str) else None for name in types[:4]]
                if len(ids) != 4 or None in ids:
                    warnings.append(f"{player['name']} / Play Types: {types!r} are not four known play types; skipped.")
                else:
                    vitals.update({f'Play Type {index}': value for index, value in enumerate(ids, 1)})
            for category, values in (('tendencies', tendencies), ('vitals', vitals)):
                player.setdefault(category, {}).update(values)
                scoped = scope_players.get(player['player_id'])
                if scoped is None:
                    scoped = {key: copy.deepcopy(player[key]) for key in ('player_id', 'name')}
                    scoped.update({cat: {} for cat in ('attributes', 'tendencies', 'badges', 'vitals',
                                                        'signatures', 'advanced', 'gear', 'accessories',
                                                        'hotzones', 'appearance')})
                    scope['players'].append(scoped)
                    scope_players[player['player_id']] = scoped
                scoped.setdefault(category, {}).update(values)
        applied.append(team_id)
    scope['teams'] = list(scope_teams.values())
    return workspace, scope, warnings, applied
