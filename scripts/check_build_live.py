"""Read-only live checks for a new NBA 2K27 build. Never writes game memory.

Run only with the game open in offline mode (see AGENTS.md). For each candidate
roster root, follows root -> +168 -> count/table and validates the table. With
--root, it then loads the whole roster through Trace with the new build's
summary gate opened in this process only, and compares:
  - overall/position with a saved roster load (--baseline), and
  - the latest value of every field Trace journaled on --previous
    (data/game_updates.jsonl), decoding build-gated fields raw.

Usage:
    python scripts/check_build_live.py --candidates 0x9AF24E8 0xA47D128 0xB323390
    python scripts/check_build_live.py --root 0x9AF24E8 --baseline roster.json --previous 6AFF76E7:42B86000
"""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from trace_app import game, player_summary  # noqa: E402
from trace_app.fields import RecordProfile  # noqa: E402
from trace_app.game import GameConnection  # noqa: E402

PROFILE_PATH = ROOT / 'config' / 'offsets_2k27.json'


def connection(document):
    return GameConnection(document, enable_writes=False, audit_path=Path('NUL'), support_path=None)


def probe_candidates(document, candidates):
    build = connection(document).status()['build'].casefold()
    for rva in candidates:
        game.COMMUNITY_ROOT_RVAS[build] = rva
        conn = connection(document)
        with conn.memory.open() as process:
            print(hex(rva), conn._community_roster_candidate(process))


def unique(players):
    counts = Counter(p['name'] for p in players)
    return {p['name']: p for p in players if counts[p['name']] == 1}


def check_root(document, rva, baseline, previous):
    conn = connection(document)
    build = conn.status()['build'].casefold()
    game.COMMUNITY_ROOT_RVAS[build] = rva
    player_summary.SUMMARY_BUILDS = player_summary.SUMMARY_BUILDS | {build}
    conn = connection(document)
    result = conn.load()
    status, roster = result['status'], result['roster']
    players = roster['players']
    print('build', status['build'], 'source', status['array_source'], 'count', status['array_count'],
          'players', len(players), 'teams', len(roster['teams']), 'warnings', result['warnings'])
    print('first players', [p['name'] for p in players[:3]])
    print('team sections', dict(Counter(k for t in roster['teams'] for k in t if k in ('rotation', 'staff', 'coaching'))))
    if baseline:
        saved = json.loads(Path(baseline).read_text(encoding='utf-8'))
        saved = saved.get('roster', saved)['players']
        a, b = unique(saved), unique(players)

        def summary(p):
            md = p.get('metadata', {})
            return md.get('overall'), md.get('position'), md.get('secondary_position')
        common = set(a) & set(b)
        print('baseline: unique names', len(common), 'overall/position equal',
              sum(summary(a[n]) == summary(b[n]) for n in common))
    if previous:
        profile = RecordProfile(document)
        latest = {}
        for line in (ROOT / 'data' / 'game_updates.jsonl').read_text(encoding='utf-8').splitlines():
            entry = json.loads(line) if line.strip() else {}
            if entry.get('outcome') == 'applied' and entry.get('status', {}).get('build', '').casefold() == previous.casefold():
                for change in entry.get('changes', []):
                    if change.get('player_id'):
                        latest[(change['player_id'], change['category'], change['field'])] = change
        equal = differ = 0
        with conn.memory.open() as process:
            for (pid, category, name), change in latest.items():
                field = profile.fields.get((category, name))
                if not field:
                    continue
                record = process.read(status['base'] + int(pid.split('-')[1]) * profile.stride, profile.stride)
                if pid not in conn.records or next((p['name'] for p in players if p['player_id'] == pid), None) != change['name']:
                    continue
                if field.decode(record) == change['value']:
                    equal += 1
                else:
                    differ += 1
        print(f'journaled {previous} player values: equal {equal}, differ {differ} '
              '(differences can be later edits; inspect them)')
        coaching = {}
        for line in (ROOT / 'data' / 'game_updates.jsonl').read_text(encoding='utf-8').splitlines():
            entry = json.loads(line) if line.strip() else {}
            if entry.get('outcome') == 'applied' and entry.get('status', {}).get('build', '').casefold() == previous.casefold():
                for change in entry.get('changes', []):
                    if change.get('category') == 'coaching':
                        coaching.setdefault(change['name'], {})[change['field']] = change['value']
        # Team IDs are not stable across loads and names repeat (classic teams),
        # so report the best-matching same-named team. Choice fields read only
        # when the build has a COACH_CHOICES table; patch one in to check it.
        for name, values in coaching.items():
            best = max((sum(t['coaching']['values'].get(f) == v for f, v in values.items()), t['coaching'].get('coach'))
                       for t in roster['teams'] if t['name'] == name and 'coaching' in t) if any(
                t['name'] == name and 'coaching' in t for t in roster['teams']) else (0, None)
            print(f'  coaching {name}: {best[0]}/{len(values)} journaled values match (coach {best[1]})')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--candidates', nargs='*', default=[], type=lambda v: int(v, 0))
    parser.add_argument('--root', type=lambda v: int(v, 0))
    parser.add_argument('--baseline')
    parser.add_argument('--previous')
    args = parser.parse_args()
    document = json.loads(PROFILE_PATH.read_text(encoding='utf-8'))
    if args.candidates:
        probe_candidates(document, args.candidates)
    if args.root is not None:
        check_root(document, args.root, args.baseline, args.previous)


if __name__ == '__main__':
    main()
