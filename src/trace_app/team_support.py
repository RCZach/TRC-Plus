"""Automatic team list, rotation, staff and coaching support for a new build.

Everything here reads the game only. A new build earns each part from the last
supported build's saved reference (build_support's reference.json):

- summary: overall ratings and the team list. Overall must pass the player
  evidence test, and at least 90% of the reference's uniquely named teams must
  validate with the same name.
- team: rotation, staff and coach defaults, coaching writes included. Every
  team code proof must relocate uniquely (team_sections.relocate_team_proofs),
  all team sections must verify, and the coach values of at least 20 teams
  must match the reference.
"""

from . import build_support
from .coaching import COACHING_BUILDS, COUNTED_ROSTER_BUILDS
from .player_summary import SUMMARY_BUILDS, player_summary, read_teams
from .roster import RosterError
from .team_sections import (PINNED_TEAM_BUILDS, populate_team_sections, register_team_proofs, relocate_team_proofs,
                            unregister_team_proofs, verified_team_sections)

PINNED_SUMMARY_BUILDS = frozenset(SUMMARY_BUILDS)
MIN_TEAM_SHARE = 0.90
MIN_COACH_TEAMS = 20
MIN_COACH_AGREEMENT = 0.95
# Every section the relocated proofs can open; the team deserializer
# (special_team_index) is pinned only on 6AD2E48C and stays off.
TEAM_SECTIONS = frozenset({'rotation', 'staff', 'coach_diagnostics', 'coach_emphasis', 'coach_playbook', 'coaching'})


def _unique_teams(teams):
    names = [team['name'] for team in teams]
    return {team['name']: team for team in teams if names.count(team['name']) == 1}


def team_reference(players, teams, reference_names, patterns):
    """What a supported build contributes to later builds' team evidence.

    patterns is team_code_patterns() of the running build, or None.
    """
    by_name = {player['name']: player for player in players}
    native = {'summary': [(by_name[name]['metadata'].get('overall') if name in by_name else None)
                          for name in reference_names],
              'teams': {name: {'abbreviation': team.get('metadata', {}).get('abbreviation'),
                               'coach': (team.get('coaching') or {}).get('values')}
                        for name, team in _unique_teams(teams).items()}}
    if patterns:
        native['team_code'] = patterns
    return native


def register_summary(build):
    SUMMARY_BUILDS.add(build.casefold())


def unregister_summary(build):
    if build.casefold() not in PINNED_SUMMARY_BUILDS:
        SUMMARY_BUILDS.discard(build.casefold())


def register_team(build, proofs):
    register_team_proofs(build, proofs)
    COACHING_BUILDS.add(build.casefold())
    COUNTED_ROSTER_BUILDS.add(build.casefold())  # Automatic builds use the game's own player count.


def unregister_team(build):
    if build.casefold() in PINNED_TEAM_BUILDS:
        return
    unregister_team_proofs(build)
    COACHING_BUILDS.discard(build.casefold())
    COUNTED_ROSTER_BUILDS.discard(build.casefold())


def serialize_proofs(proofs):
    return {'code': {name: list(value) for name, value in proofs['code'].items()},
            'dispatch': {key: list(value) for key, value in proofs['dispatch'].items()},
            'delta': proofs['delta'], 'choices': proofs['choices']}


def register_saved(build, native):
    """Re-pin from a saved, passed result. Malformed saved data registers nothing."""
    if (native.get('summary') or {}).get('passed'):
        register_summary(build)
        team = native.get('team') or {}
        if team.get('passed') and isinstance(team.get('proofs'), dict):
            try:
                proofs = team['proofs']
                register_team(build, {'code': {name: (int(rva), int(size), str(digest))
                                               for name, (rva, size, digest) in proofs['code'].items()},
                                      'dispatch': {key: (int(rva), int(size), str(digest))
                                                   for key, (rva, size, digest) in proofs['dispatch'].items()},
                                      'delta': int(proofs['delta']),
                                      'choices': {name: {str(label): int(value) for label, value in options.items()}
                                                  for name, options in proofs['choices'].items()}})
            except (KeyError, TypeError, ValueError, AttributeError):
                unregister_team(build)


def adapt_teams(process, profile, base, players, records, reference, sections):
    """Summary and team evidence on a new build. sections() returns module blobs.

    players/records are the loaded table in load()'s shape. Registers what
    passes and unregisters what does not.
    """
    build = process.build
    native = reference.get('native') or {}
    result = {}
    overall = native.get('summary')
    reference_teams = native.get('teams') or {}
    if not overall or not reference_teams:
        return result
    register_summary(build)
    names = reference['names']
    by_name = build_support.unique_names([(player['name'], records[player['player_id']]) for player in players])
    present = [index for index, name in enumerate(names) if name in by_name]
    evidence = build_support.field_evidence(
        [overall[index] for index in present],
        [player_summary(profile, by_name[names[index]], build).get('overall') for index in present])
    try:
        teams = read_teams(process, profile, base, players, records)
    except (RosterError, OSError):
        teams = []
    live_teams = _unique_teams(teams)
    matched = sorted(set(live_teams) & set(reference_teams))
    share = len(matched) / len(reference_teams)
    summary_passed = evidence['verdict'] == 'pass' and share >= MIN_TEAM_SHARE
    result['summary'] = {'overall': evidence, 'teams': len(live_teams), 'matched_teams': len(matched),
                         'team_share': round(share, 4), 'passed': summary_passed}
    if not summary_passed:
        unregister_summary(build)
        return result
    team_result = {'passed': False, 'proofs': None}
    result['team'] = team_result
    patterns = native.get('team_code')
    if not patterns:
        return result
    try:
        blobs = sections()
        text_rva, text = blobs['.text']
        others = [(rva, blob) for name, (rva, blob) in blobs.items() if name != '.text']
        proofs = relocate_team_proofs(text_rva, text, others, patterns,
                                      lambda rva, size: process.read(process.module_base + rva, size))
    except (KeyError, RosterError, OSError):
        proofs = None
    team_result['relocated'] = proofs is not None
    if not proofs:
        return result
    register_team(build, proofs)
    enabled = verified_team_sections(process, profile)
    team_result['sections'] = sorted(enabled)
    pairs = playbook = playbook_equal = equal = compared = 0
    if TEAM_SECTIONS <= enabled:
        snapshots = {}
        populate_team_sections(process, profile, base, players, records, teams, snapshots)
        for name in matched:
            before = reference_teams[name].get('coach') or {}
            after = (live_teams[name].get('coaching') or {}).get('values') or {}
            shared = [key for key in before if key in after]
            if not shared:
                continue
            compared += 1
            for key in shared:
                pairs += 1
                equal += before[key] == after[key]
                if key == 'Playbook':
                    playbook += 1
                    playbook_equal += before[key] == after[key]
    agreement = equal / pairs if pairs else 0.0
    passed = (TEAM_SECTIONS <= enabled and compared >= MIN_COACH_TEAMS and agreement >= MIN_COACH_AGREEMENT and
              playbook >= MIN_COACH_TEAMS and playbook_equal / playbook >= build_support.MIN_AGREEMENT)
    team_result.update({'coach_teams': compared, 'coach_agreement': round(agreement, 4),
                        'playbook_teams': playbook, 'passed': passed,
                        'proofs': serialize_proofs(proofs) if passed else None})
    if not passed:
        unregister_team(build)
    return result
