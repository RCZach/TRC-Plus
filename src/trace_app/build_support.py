"""Automatic, evidence-based support for NBA 2K27 builds Trace has not seen.

When 2K patches the game, the player record layout has so far stayed the same
while code and global addresses moved. Trace handles a new build in two
read-only steps, both against the running game, and fails closed at each one:

1. Roster root. Scan the module's .data section for a global whose
   root -> +168 -> count/table chain reaches a player table that passes the
   profile's name validation. Exactly one distinct table must validate.
2. Field evidence. Compare every field that was writable on the last build
   Trace wrote to (its saved reference snapshot) with the same profile offsets
   on the new build, player by player for uniquely named players. A field
   opens only when it agrees far above chance (Cohen's kappa) on many
   non-default values. A field with too little variation stays read-only.
   A whole rating section opens when several of its fields pass and none
   conclusively fails, mirroring the section rule used for earlier ports.

Results are saved per build, so the next connect reuses them. Nothing here
writes game memory; writes still go through the reviewed, journaled,
read-back and rollback-capable path, and only after the user starts live
editing or applies a reviewed plan. Native structures (Body, College, team
sections, named setters) are not record fields and are never enabled here.
"""

import json
import math
import struct
import time
from collections import Counter
from pathlib import Path

from .roster import RosterError

VERSION = 1
# Evidence thresholds. Measured on 6B0F74C0 against the 6AD2E48C snapshot of
# Nov 22, 2026: real fields scored kappa >= 0.93 on 1,423 players; unrelated
# bits score near 0.
MIN_PLAYERS = 200
MIN_AGREEMENT = 0.90
MIN_KAPPA = 0.85
MIN_CONFIRMED = 50  # equal values that differ from the field's most common value
FAIL_KAPPA = 0.5
SECTION_MIN_PASSED = 3
SECTIONS = ('attributes', 'tendencies', 'badges', 'signatures')
RECORD_KINDS = ('bits', 'float', 'utf16', 'injury_days')
REFERENCE_PLAYERS = 10000  # every uniquely named player on a full roster
ROSTER_POINTER_OFFSET, PLAYER_COUNT_OFFSET, PLAYER_TABLE_OFFSET = 168, 16, 24


def key_text(key):
    return f'{key[0]}/{key[1]}'


def text_key(text):
    category, name = text.split('/', 1)
    return category, name


def layout(field):
    return [field.offset, field.bits, field.shift, field.kind]


def module_sections(process):
    """Section table of the running module, read from its in-memory PE header."""
    header = process.read(process.module_base, 0x1000)
    pe = struct.unpack_from('<I', header, 0x3C)[0]
    if header[pe:pe + 4] != b'PE\0\0':
        raise RosterError('The game module header is not a PE image.')
    count = struct.unpack_from('<H', header, pe + 6)[0]
    optional = struct.unpack_from('<H', header, pe + 20)[0]
    sections = {}
    for index in range(count):
        name, size, address = struct.unpack_from('<8sII', header, pe + 24 + optional + index * 40)
        sections[name.rstrip(b'\0').decode('ascii', 'replace')] = (address, size)
    return sections


def discover_roster_root(process, validate, near=(), chunk=0x100000):
    """Return the one .data RVA whose chain reaches a validated player table.

    validate(table, count) must prove the table holds the profile's players.
    Returns None unless exactly one distinct table validates. Read only.
    """
    try:
        address, size = module_sections(process)['.data']
    except (KeyError, RosterError, OSError, struct.error):
        return None
    base = process.module_base
    candidates = []
    for start in range(0, size, chunk):
        try:
            data = process.read(base + address + start, min(chunk, size - start))
        except (RosterError, OSError):
            continue
        for offset, (value,) in enumerate(struct.iter_unpack('<Q', data[:len(data) // 8 * 8])):
            if 0x10000 <= value <= 0x7FFFFFFFFFFF and not value % 8:
                candidates.append((address + start + offset * 8, value))
    tables = {}
    for rva, root in candidates:
        try:
            roster = struct.unpack('<Q', process.read(root + ROSTER_POINTER_OFFSET, 8))[0]
            if not 0x10000 <= roster <= 0x7FFFFFFFFFFF:
                continue
            count = struct.unpack('<I', process.read(roster + PLAYER_COUNT_OFFSET, 4))[0]
            table = struct.unpack('<Q', process.read(roster + PLAYER_TABLE_OFFSET, 8))[0]
        except (RosterError, OSError, struct.error):
            continue
        if 100 <= count <= 10000 and 0x10000 <= table <= 0x7FFFFFFFFFFF and validate(table, count):
            tables.setdefault(table, []).append(rva)
    if len(tables) != 1:
        return None
    rvas = next(iter(tables.values()))
    # Several globals may hold the same root; prefer the one nearest a known root.
    return min(rvas, key=lambda rva: min((abs(rva - known) for known in near), default=rva))


def unique_names(names_records):
    counts = Counter(name for name, _ in names_records)
    return {name: record for name, record in names_records if counts[name] == 1 and name.strip()}


def make_reference(profile, build, names_records, keys):
    """Snapshot of fields writable on a supported build, for later comparison."""
    fields = {key: profile.fields[key] for key in keys
              if key in profile.fields and profile.fields[key].kind in RECORD_KINDS}
    players = unique_names(names_records)
    names = sorted(players)[:REFERENCE_PLAYERS]
    values = {}
    for key, field in fields.items():
        column = []
        for name in names:
            value = field.decode(players[name])
            column.append(None if isinstance(value, float) and not math.isfinite(value) else value)
        values[key_text(key)] = column
    return {'version': VERSION, 'build': build, 'created': time.time(),
            'layouts': {key_text(key): layout(field) for key, field in fields.items()},
            'names': names, 'values': values}


def field_evidence(reference_column, live_column):
    pairs = [(a, b) for a, b in zip(reference_column, live_column) if a is not None]
    n = len(pairs)
    if not n:
        return {'players': 0, 'agreement': 0.0, 'kappa': None, 'confirmed': 0, 'verdict': 'inconclusive'}
    equal = sum(a == b for a, b in pairs)
    reference, live = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    mode = reference.most_common(1)[0][0]
    confirmed = sum(1 for a, b in pairs if a == b and a != mode)
    chance = sum(reference[value] * live.get(value, 0) for value in reference) / (n * n)
    agreement = equal / n
    kappa = None if chance >= 1 else (agreement - chance) / (1 - chance)
    varied = n - reference[mode]
    if n < MIN_PLAYERS or kappa is None:
        verdict = 'inconclusive'
    elif agreement >= MIN_AGREEMENT and kappa >= MIN_KAPPA and confirmed >= MIN_CONFIRMED:
        verdict = 'pass'
    elif kappa < FAIL_KAPPA and varied >= MIN_CONFIRMED:
        verdict = 'fail'  # Enough variation to tell, and it does not line up.
    else:
        verdict = 'inconclusive'
    return {'players': n, 'agreement': round(agreement, 4),
            'kappa': None if kappa is None else round(kappa, 4), 'confirmed': confirmed, 'verdict': verdict}


def evaluate(profile, reference, build, names_records, companions=()):
    """Compare a new build's records with a reference snapshot. Read only.

    companions are internal fields (such as name-state flags) that are never
    public writable fields but must match before a dependent field opens.
    """
    if reference.get('version') != VERSION or reference.get('build', '').casefold() == build.casefold():
        return None
    players = unique_names(names_records)
    names = reference['names']
    present = [index for index, name in enumerate(names) if name in players]
    results = {}
    for text, column in reference['values'].items():
        key = text_key(text)
        field = profile.fields.get(key)
        if (not field or not (field.writable or key in companions) or
                layout(field) != reference['layouts'].get(text)):
            continue
        live = [field.decode(players[names[index]]) for index in present]
        results[key] = field_evidence([column[index] for index in present], live)
    companions_passed = bool(companions) and all(
        results.get(key, {}).get('verdict') == 'pass' for key in companions)
    passed = {key for key, result in results.items() if result['verdict'] == 'pass' and key not in companions}
    sections = {}
    for category in SECTIONS:
        members = [key for key in profile.fields if key[0] == category]
        verdicts = [results[key]['verdict'] for key in members if key in results]
        # Every field of the section must have been writable on the reference build.
        complete = len(verdicts) == len(members) and members
        approved = bool(complete and verdicts.count('pass') >= SECTION_MIN_PASSED and 'fail' not in verdicts)
        sections[category] = {'passed': verdicts.count('pass'), 'failed': verdicts.count('fail'),
                              'fields': len(members), 'approved': approved}
        if approved:
            passed.update(key for key in members if profile.fields[key].writable)
    return {'version': VERSION, 'build': build, 'reference_build': reference['build'],
            'reference_created': reference['created'], 'created': time.time(),
            'matched_players': len(present),
            'sections': sections, 'companions_passed': companions_passed,
            'fields': {key_text(key): {**result, 'layout': layout(profile.fields[key])} for key, result in results.items()},
            'writable': sorted(key_text(key) for key in passed),
            'writable_layouts': {key_text(key): layout(profile.fields[key]) for key in passed}}


class BuildSupport:
    """Saved roster roots, reference snapshot and evidence, in local app data."""

    def __init__(self, path):
        self.path = Path(path) if path else None

    def _file(self, name):
        return self.path / name if self.path else None

    def _read(self, name):
        file = self._file(name)
        if not file or not file.exists():
            return None
        try:
            return json.loads(file.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return None

    def _write(self, name, document):
        file = self._file(name)
        if not file:
            return
        file.parent.mkdir(parents=True, exist_ok=True)
        temporary = file.with_suffix('.tmp')
        temporary.write_text(json.dumps(document, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
        temporary.replace(file)

    @staticmethod
    def _build_name(build):
        return build.replace(':', '_').upper() + '.json'

    def build(self, build):
        document = self._read(self._build_name(build))
        return document if document and document.get('build', '').casefold() == build.casefold() else None

    def save_build(self, build, **values):
        document = self.build(build) or {'version': VERSION, 'build': build}
        document.update(values)
        self._write(self._build_name(build), document)
        return document

    def reference(self):
        return self._read('reference.json')

    def save_reference(self, reference):
        self._write('reference.json', reference)

    def companions_passed(self, build, profile, companions):
        evidence = (self.build(build) or {}).get('evidence') or {}
        fields = evidence.get('fields', {})
        return bool(evidence.get('companions_passed')) and all(
            key in profile.fields and fields.get(key_text(key), {}).get('layout') == layout(profile.fields[key])
            for key in companions)

    def writable(self, build, profile):
        """Fields whose saved evidence still matches the current profile layout."""
        evidence = (self.build(build) or {}).get('evidence') or {}
        keys = set()
        for text, saved in evidence.get('writable_layouts', {}).items():
            key = text_key(text)
            field = profile.fields.get(key)
            if field and field.writable and layout(field) == saved:
                keys.add(key)
        return keys


def masked_find(data, pattern, masked):
    """Offsets where pattern matches, ignoring the (start, length) ranges in masked."""
    import re
    keep = [True] * len(pattern)
    for start, length in masked:
        keep[start:start + length] = [False] * length
    regex = re.compile(b''.join(re.escape(bytes([byte])) if kept else b'.' for byte, kept in zip(pattern, keep)), re.S)
    return [match.start() for match in regex.finditer(data)]
