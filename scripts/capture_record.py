"""Read-only before/after capture of one player record on the running game.

Used to confirm field mappings on a new build (docs/new-build-procedure.md,
step 5). Never writes game memory.

    python scripts/capture_record.py before "Aaron Guangdong" capture.json
    (make the edits in Roster Creator and save/exit the player)
    python scripts/capture_record.py after capture.json

`after` lists every changed bit range, the profile fields it belongs to
(decoded raw, ignoring build gates), and any bits no profile field explains.
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from trace_app.fields import RecordProfile  # noqa: E402
from trace_app.game import GameConnection  # noqa: E402

DOCUMENT = json.loads((ROOT / 'config' / 'offsets_2k27.json').read_text(encoding='utf-8'))


def connection():
    return GameConnection(DOCUMENT, enable_writes=False, audit_path=Path('NUL'), support_path=None)


def find_player(name):
    conn = connection()
    loaded = conn.load()
    matches = [p for p in loaded['roster']['players'] if p['name'] == name]
    if len(matches) != 1:
        raise SystemExit(f'{len(matches)} players named {name!r}; need exactly one.')
    return conn, loaded['status'], int(matches[0]['player_id'].split('-')[1])


def read_record(conn, status, index):
    profile = RecordProfile(DOCUMENT)
    with conn.memory.open() as process:
        return process.read(status['base'] + index * profile.stride, profile.stride)


def decode_all(record):
    profile = RecordProfile(DOCUMENT)
    values = {}
    for (category, name), field in profile.fields.items():
        if field.kind in ('college_reference',):
            continue
        try:
            values[f'{category}/{name}'] = field.decode(record)
        except Exception:  # noqa: BLE001 - diagnostic only
            pass
    return values


def field_bits(field):
    if field.kind in ('float', 'utf16'):
        return {(field.offset * 8 + i) for i in range(field.size * 8)}
    return {field.offset * 8 + field.shift + i for i in range(field.bits)}


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest='mode', required=True)
    b = sub.add_parser('before'); b.add_argument('name'); b.add_argument('output')
    a = sub.add_parser('after'); a.add_argument('capture')
    args = parser.parse_args()
    if args.mode == 'before':
        conn, status, index = find_player(args.name)
        record = read_record(conn, status, index)
        Path(args.output).write_text(json.dumps({
            'name': args.name, 'index': index, 'build': status['build'], 'pid': status['pid'],
            'record': record.hex()}, indent=2), encoding='utf-8')
        print(f"saved {args.name} slot {index} on {status['build']} (pid {status['pid']})")
        return
    saved = json.loads(Path(args.capture).read_text(encoding='utf-8'))
    conn, status, index = find_player(saved['name'])
    if index != saved['index'] or status['build'] != saved['build']:
        raise SystemExit(f"Player slot/build changed: {index} {status['build']} vs {saved['index']} {saved['build']}")
    if status['pid'] != saved['pid']:
        print('note: the game restarted between captures; heap pointers will differ')
    before, after = bytes.fromhex(saved['record']), read_record(conn, status, index)
    changed = {o * 8 + i for o, (x, y) in enumerate(zip(before, after)) for i in range(8) if (x ^ y) >> i & 1}
    profile = RecordProfile(DOCUMENT)
    old, new = decode_all(before), decode_all(after)
    explained = set()
    print('changed fields:')
    for (category, name), field in profile.fields.items():
        bits = field_bits(field) & changed if field.kind != 'college_reference' else set()
        if bits:
            explained |= bits
            key = f'{category}/{name}'
            print(f'  {key}: {old.get(key)} -> {new.get(key)}  @0x{field.offset:X} bits={field.bits} shift={field.shift}')
    rest = sorted(changed - explained)
    print('unexplained changed bytes:', sorted({hex(b // 8) for b in rest}))
    for offset in sorted({b // 8 for b in rest}):
        print(f'  0x{offset:X}: {before[offset]:02x} -> {after[offset]:02x}')


if __name__ == '__main__':
    main()
