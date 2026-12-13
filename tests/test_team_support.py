import copy
import hashlib
import random
import struct

import pytest

from trace_app import signature_catalog, team_sections as ts, team_support
from trace_app.coaching import COACHING_BUILDS, COUNTED_ROSTER_BUILDS
from trace_app.player_summary import SUMMARY_BUILDS

NEW = 'abcdef01:40db1000'
DELTA = 0x51000


@pytest.fixture
def clean():
    saved = [copy.deepcopy(table) for table in (ts.BUILD_CODE_PROOFS, ts.BUILD_DISPATCH_PROOFS, ts.PROPERTY_RVA_DELTAS,
                                                ts.BUILD_POE_TABLES, ts.COACH_CHOICES)]
    sets = [set(value) for value in (ts.TEAM_SHAPE_BUILDS, COACHING_BUILDS, COUNTED_ROSTER_BUILDS, SUMMARY_BUILDS,
                                     signature_catalog.RUNTIME_BUILDS)]
    yield
    for table, value in zip((ts.BUILD_CODE_PROOFS, ts.BUILD_DISPATCH_PROOFS, ts.PROPERTY_RVA_DELTAS,
                             ts.BUILD_POE_TABLES, ts.COACH_CHOICES), saved):
        table.clear()
        table.update(value)
    for target, value in zip((ts.TEAM_SHAPE_BUILDS, COACHING_BUILDS, COUNTED_ROSTER_BUILDS, SUMMARY_BUILDS,
                              signature_catalog.RUNTIME_BUILDS), sets):
        target.clear()
        target.update(value)


def synthetic_build(monkeypatch):
    """A fake new build: relocated team code, dispatch tables and descriptors."""
    rng = random.Random(7)
    text_rva, text = 0x1000, bytearray(rng.randbytes(0x80000))
    table_base = 0x200000
    patterns, tables, places, memory = {'code': {}, 'dispatch': {}}, {}, {}, {}
    table_rvas = {key: table_base + index * 0x100 for index, key in enumerate(ts.DISPATCH_PROOFS)}
    for index, (name, (size, masked, operands)) in enumerate(ts.TEAM_CODE_SHAPE.items()):
        place = 0x1000 + index * 0x2000
        code = bytearray(rng.randbytes(size))
        for start, length in masked:
            if not any(start == op_start + offset for op_start, _, offset, _ in operands):
                code[start:start + length] = rng.randbytes(length)
        rva = text_rva + place
        old = bytearray(code)
        for start, length, offset, key in operands:
            struct.pack_into('<i', code, start + offset, table_rvas[key] - (rva + start + length))
            struct.pack_into('<i', old, start + offset, rng.randrange(-2 ** 31, 2 ** 31))
        text[place:place + size] = code
        patterns['code'][name] = bytes(old).hex()
        places[name] = rva
    for key, table in table_rvas.items():
        function = places[key.rsplit(':', 1)[0]]
        offsets = [rng.randrange(0x10, 0x200) for _ in range(7)]
        patterns['dispatch'][key] = offsets
        memory[table] = struct.pack('<7i', *[function + offset - table for offset in offsets])
    for name, (rva, encoded) in ts.PROPERTY_PROOFS.items():
        memory[rva + DELTA] = bytes.fromhex(encoded)
    poe = rng.randbytes(12 * len(ts.POE_LABELS))
    memory[ts.POE_TABLE_RVA + DELTA] = poe
    monkeypatch.setattr(ts, 'POE_TABLE_HASH', hashlib.sha256(poe).hexdigest())
    patterns['choices'] = ts.COACH_CHOICES[ts.BUILD_6B0F74C0]
    data_rva = min(memory) - 0x100
    data = bytearray(max(rva + len(raw) for rva, raw in memory.items()) - data_rva)
    for rva, raw in memory.items():
        data[rva - data_rva:rva - data_rva + len(raw)] = raw

    def read(rva, size):
        return bytes(data[rva - data_rva:rva - data_rva + size])
    return text_rva, text, data_rva, data, patterns, places, table_rvas, read


def test_team_proofs_relocate_only_when_unique_and_identical(monkeypatch, clean):
    text_rva, text, data_rva, data, patterns, places, table_rvas, read = synthetic_build(monkeypatch)
    proofs = ts.relocate_team_proofs(text_rva, bytes(text), [(data_rva, bytes(data))], patterns, read)
    assert proofs and proofs['delta'] == DELTA
    assert {name: value[0] for name, value in proofs['code'].items()} == places
    assert {key: value[0] for key, value in proofs['dispatch'].items()} == table_rvas

    # A second copy of a function is ambiguous.
    duplicate = bytearray(text)
    size = ts.TEAM_CODE_SHAPE['PLAYERDATA::SetPlayingTime'][0]
    start = places['PLAYERDATA::SetPlayingTime'] - text_rva
    duplicate[0x70000:0x70000 + size] = text[start:start + size]
    assert ts.relocate_team_proofs(text_rva, bytes(duplicate), [(data_rva, bytes(data))], patterns, read) is None

    # A dispatch entry that jumps elsewhere in the function fails closed.
    changed = copy.deepcopy(patterns)
    changed['dispatch']['STAFFDATA::SetAttribute:0'][3] += 4
    assert ts.relocate_team_proofs(text_rva, bytes(text), [(data_rva, bytes(data))], changed, read) is None

    # A changed descriptor (a moved coach field) fails closed.
    moved = bytearray(data)
    rva = ts.PROPERTY_PROOFS['Offense'][0] + DELTA - data_rva
    moved[rva + 8] ^= 1
    assert ts.relocate_team_proofs(text_rva, bytes(text), [(data_rva, bytes(moved))], patterns,
                                   lambda r, n: bytes(moved[r - data_rva:r - data_rva + n])) is None


def test_saved_team_proofs_register_and_never_touch_pinned_builds(monkeypatch, clean):
    text_rva, text, data_rva, data, patterns, _, _, read = synthetic_build(monkeypatch)
    proofs = ts.relocate_team_proofs(text_rva, bytes(text), [(data_rva, bytes(data))], patterns, read)
    native = {'summary': {'passed': True}, 'team': {'passed': True, 'proofs': team_support.serialize_proofs(proofs)}}
    team_support.register_saved(NEW, native)
    assert NEW in SUMMARY_BUILDS and NEW in COACHING_BUILDS and NEW in COUNTED_ROSTER_BUILDS
    assert ts.BUILD_CODE_PROOFS[NEW] == proofs['code'] and ts.PROPERTY_RVA_DELTAS[NEW] == DELTA
    team_support.unregister_team(NEW)
    team_support.unregister_summary(NEW)
    assert NEW not in ts.BUILD_CODE_PROOFS and NEW not in COACHING_BUILDS and NEW not in SUMMARY_BUILDS
    # Malformed saved proofs register nothing; a failed summary registers nothing.
    team_support.register_saved(NEW, {'summary': {'passed': True}, 'team': {'passed': True, 'proofs': {'code': 1}}})
    assert NEW not in ts.BUILD_CODE_PROOFS and NEW not in COACHING_BUILDS
    team_support.register_saved(NEW, {'summary': {'passed': False}, 'team': native['team']})
    assert NEW not in ts.BUILD_CODE_PROOFS
    for build in team_support.PINNED_SUMMARY_BUILDS:
        team_support.unregister_summary(build)
        team_support.unregister_team(build)
        assert build in SUMMARY_BUILDS
    assert ts.BUILD_6B0F74C0 in ts.BUILD_CODE_PROOFS and ts.BUILD_6B0F74C0 in COACHING_BUILDS


def test_animation_catalog_opens_only_for_an_identical_extraction(tmp_path, monkeypatch, clean):
    from trace_app import animation_extract
    from trace_app.fields import RecordProfile
    import json
    from pathlib import Path
    profile = RecordProfile(json.loads((Path(__file__).parents[1] / 'config' / 'offsets_2k27.json').read_text(encoding='utf-8')))
    document = signature_catalog._document()
    executable = tmp_path / 'NBA2K27.exe'
    executable.write_bytes(b'MZ' + bytes(64))
    found = {'build': 'ABCDEF01:40DB1000', 'enums': copy.deepcopy(document['enums']),
             'fields': copy.deepcopy(document['fields']), 'primitives': copy.deepcopy(document.get('primitives', {}))}
    monkeypatch.setattr(animation_extract, 'extract_registered', lambda data, fields: found)
    assert signature_catalog.catalog_evidence(executable, NEW, profile)['passed'] is True
    assert signature_catalog.catalog_evidence(executable, 'abcdef02:40db1000', profile)['passed'] is False
    enum = next(iter(found['enums']))
    symbol = next(iter(found['enums'][enum]['values']))
    found['enums'][enum]['values'][symbol] += 1
    assert signature_catalog.catalog_evidence(executable, NEW, profile)['passed'] is False

    field = next(field for (category, _), field in profile.fields.items()
                 if category == 'signatures' and field.name in document['fields'])
    assert signature_catalog.choices(NEW, field) == {}
    signature_catalog.register_build(NEW)
    assert signature_catalog.choices(NEW, field) == signature_catalog.choices(document['build'], field) != {}
