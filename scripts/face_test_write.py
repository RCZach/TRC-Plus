"""Research test write of one face slider (AGENTS.md: research test writes).

Only with the user's approval for this exact player, field and value. Uses
Trace's normal journaled path: build, process and roster validation, the
whole face array re-proven, before-value check, write, readback, rollback on
failure. The journal is Trace's own game_updates.jsonl.

    python scripts/face_test_write.py "Madison" "Macy" UpperNoseWidth 15
    (look at the player in 2K)
    python scripts/face_test_write.py "Madison" "Macy" UpperNoseWidth 5 --expected 15

The second command writes the old value back through the same path; it
refuses if the field no longer holds --expected. Slider fields take the
in-game 0-20 step (stored as floor(step * 12.75)). BrowProminence and the
teeth fields take raw bytes (0-255). A scanned face can hold a byte between
two steps (shown with a decimal); writing a step back stores that step's byte,
not the original in-between byte. Presets and ExpressionRigIndex are read only.
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from trace_app.app import DEFAULT_SETTINGS  # noqa: E402
from trace_app.game import GameConnection  # noqa: E402
from trace_app.mappings import expand_profile  # noqa: E402
from trace_app.paths import user_root  # noqa: E402
from trace_app.player_face import FACE_WRITABLE, face_supported  # noqa: E402
from trace_app.settings import load_settings  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('first')
    parser.add_argument('last')
    parser.add_argument('field', choices=FACE_WRITABLE)
    parser.add_argument('value', type=int)
    parser.add_argument('--expected', type=float, help='refuse unless the field currently holds this value')
    args = parser.parse_args()

    settings = load_settings(DEFAULT_SETTINGS)
    profile = expand_profile(json.loads((ROOT / 'config' / 'offsets_2k27.json').read_text(encoding='utf-8')))
    game = GameConnection(profile, game_path=settings['game_path'],
                          audit_path=user_root() / 'data' / 'game_updates.jsonl')
    game.face_research_writes = True
    roster = game.load()
    build = roster['status']['build']
    if not face_supported(build):
        sys.exit(f'Face mapping is not verified for build {build}; nothing written.')
    matches = [p for p in roster['roster']['players'] if p['name'] == f'{args.first} {args.last}']
    if len(matches) != 1 or not matches[0].get('face'):
        sys.exit(f'Expected one loaded player with a validated face; found {len(matches)}. Nothing written.')
    player = matches[0]
    old = player['face'][args.field]
    print(f'build {build}; {player["name"]} ({player["player_id"]}); {args.field} = {old}')
    if args.expected is not None and old != args.expected:
        sys.exit(f'{args.field} holds {old}, not --expected {args.expected}; nothing written.')
    game.set_live(True)
    result = game.edit({'player_id': player['player_id'], 'category': 'face', 'field': args.field,
                        'value': args.value, 'expected': old})
    if not result['changes']:
        print('Already at that value; nothing written.')
        return
    print(f'{args.field}: {old} -> {game.face_values[player["player_id"]][args.field]} (written, read back)')
    exact = isinstance(old, int)
    print(f'Restore: python scripts/face_test_write.py "{args.first}" "{args.last}" {args.field} {round(old)} '
          f'--expected {args.value}' + ('' if exact else f'  (old value {old} was between steps; this writes the nearest step)'))


if __name__ == '__main__':
    main()
