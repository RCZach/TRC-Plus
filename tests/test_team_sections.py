import json
import struct
import zlib
from pathlib import Path
from types import SimpleNamespace
from dataclasses import replace

import pytest

from trace_app.app import DEFAULT_PROFILE
from trace_app.fields import RecordProfile
from trace_app.roster import RosterError
from trace_app import team_sections
from trace_app.team_sections import (TEAM_BUILD, CODE_PROOFS, PROPERTY_PROOFS, STAFF_ROLES, COACH_FIELDS,
                                     COACH_DIAGNOSTIC_PROPERTIES,
                                     populate_team_sections, verified_team_sections)


def fixture_data(failure=None):
    profile = RecordProfile(json.loads(DEFAULT_PROFILE.read_text(encoding='utf-8')))
    proof = json.loads((Path(__file__).parent / 'fixtures' / 'team_layout_2k27.json').read_text())
    module, base, root, staff = 0x100000, 0x200000, 0x400000, 0x500000
    memory = {module + int(rva, 16): bytearray.fromhex(raw) for rva, raw in proof['code'].items()}
    for rva, raw in proof['dispatch'].items():
        memory[module + int(rva, 16)] = bytearray.fromhex(raw)
    for entry in proof['properties']:
        memory[module + entry['rva']] = bytearray.fromhex(entry['hex'])
    for name, (_, rva, header) in COACH_DIAGNOSTIC_PROPERTIES.items():
        memory[module + rva] = bytearray.fromhex(header)
        memory[module + rva][4:8] = zlib.crc32(b'u8').to_bytes(4, 'little')
        if failure == 'diagnostic_property' and name == 'BenchDepth':
            memory[module + rva][8] ^= 1
    if failure == 'canonical_type':
        for name in ('HelpDefense', 'RunPlayTendency', 'ZoneUsage', 'Tempo'):
            memory[module + PROPERTY_PROOFS[name][0]][4:8] = zlib.crc32(b'u8').to_bytes(4, 'little')
        memory[module + PROPERTY_PROOFS['GrowthPotential'][0]][4:8] = zlib.crc32(b'u32').to_bytes(4, 'little')
    if failure == 'code':
        memory[module + CODE_PROOFS['PLAYERDATA::SetPlayingTime'][0]][0] ^= 1
    if failure == 'property':
        memory[module + PROPERTY_PROOFS['HelpDefense'][0]][8] ^= 1
    if failure == 'type':
        memory[module + PROPERTY_PROOFS['HelpDefense'][0]][4:8] = bytes(4)
    if failure == 'names':
        memory[module + PROPERTY_PROOFS['FirstName'][0]][8] ^= 1
    data = bytearray(profile.stride * 2)
    players, records = [], {}
    for index, minutes in enumerate((29, 35)):
        raw = bytearray(profile.stride)
        raw[:4] = 'AA'.encode('utf-16-le')
        first = f'Player{index}'.encode('utf-16-le')
        raw[40:40+len(first)] = first
        struct.pack_into('<Q', raw, 0x60, root)
        replace(profile.fields['advanced', 'PLAYINGTIME'], writable=True).encode(raw, minutes)
        records[f'game-{index}'] = bytes(raw)
        data[index*profile.stride:(index+1)*profile.stride] = raw
        players.append({'player_id': f'game-{index}', 'team_id': 'team-0', 'metadata': {'game_index': index}})
    memory[base] = data
    team = bytearray(0x1400)
    struct.pack_into('<2Q', team, 0, base, base + profile.stride)
    struct.pack_into('<Q', team, 0xF70, staff)
    memory[root] = team
    raw = bytearray(0x1A0)
    for offset, text in ((0x50, 'Morgan'), (0x78, 'Coach')):
        encoded = text.encode('utf-16-le')
        raw[offset:offset+len(encoded)] = encoded
    for offset, value in ((0x165, 50), (0x15A, 70), (0x15C, 8), (0x164, 75)):
        raw[offset] = value
    for offset, value in ((0x158, 10), (0x150, 49), (0x152, 0), (0x183, 45)):
        raw[offset] = value
    if failure == 'job':
        raw[0x182] = 1
    if failure == 'unknown_value':
        raw[0x165] = 200
    memory[staff] = raw
    if failure == 'membership':
        struct.pack_into('<Q', team, 8, base)
    if failure == 'player_identity':
        data[0] ^= 1
    if failure == 'unreadable':
        memory.pop(staff)
    calls = {}

    def read(address, size):
        calls[address] = calls.get(address, 0) + 1
        if failure == 'moving_staff' and address == staff and calls[address] == 2:
            changed = bytearray(raw)
            changed[0x50] ^= 1
            return bytes(changed)
        if failure == 'moving_team' and address == root and calls[address] == 2:
            changed = bytearray(team[:size])
            changed[0] ^= 1
            return bytes(changed)
        for start, contents in memory.items():
            if start <= address and address + size <= start + len(contents):
                return bytes(contents[address-start:address-start+size])
        raise RosterError('Unreadable fixture')

    process = SimpleNamespace(build='OTHER' if failure == 'build' else TEAM_BUILD,
                              module_base=module, read=read)
    teams = [{'team_id': 'team-0', 'name': 'Example Team', 'metadata': {}}]
    return process, profile, base, players, records, teams


@pytest.mark.parametrize('failure', [None, 'canonical_type', 'code', 'property', 'type', 'names',
                                   'job', 'unknown_value', 'membership', 'player_identity',
                                   'unreadable', 'moving_staff', 'moving_team', 'build'])
def test_team_sections_require_code_metadata_membership_and_stable_references(failure):
    process, profile, base, players, records, teams = fixture_data(failure)
    populate_team_sections(process, profile, base, players, records, teams)
    team = teams[0]
    if failure in ('membership', 'player_identity', 'moving_team', 'build'):
        assert not any(k in team for k in ('rotation', 'staff', 'coaching'))
        return
    assert ('rotation' in team) == (failure != 'code')
    if 'rotation' in team:
        assert team['rotation']['minutes'] == {'game-0': 29, 'game-1': 35}
        assert team['rotation']['total_minutes'] == 64  # Do not invent/force a 240-minute total.
    if failure == 'names':
        assert 'staff' not in team and 'coaching' not in team
    elif failure in ('job', 'unreadable', 'moving_staff'):
        assert team['staff']['entries'] == [] and 'coaching' not in team
    else:
        assert team['staff']['entries'] == [{'role_code': 0, 'role': 'COACH', 'name': 'Morgan Coach'}]
        assert ('coaching' in team) == (failure not in ('property', 'type'))
        if 'coaching' in team:
            expected = {'Run Plays Frequency': 70, 'Zone Usage Frequency': 8, 'Tempo': 75}
            if failure != 'unknown_value':
                expected['Help Defense'] = 50
            expected.update({name: 0 for name in COACH_FIELDS if name not in ('Help Defense', 'Run Plays Frequency', 'Zone Usage Frequency', 'Tempo')})
            assert team['coaching']['values'] == expected
    assert str(0x400000) not in json.dumps(team) and str(0x500000) not in json.dumps(team)
    assert not profile.fields['advanced', 'PLAYINGTIME'].writable


def test_staff_role_ids_come_from_explicit_native_table():
    raw = bytes.fromhex(PROPERTY_PROOFS['STAFFDATA_JOB'][1])
    assert len(STAFF_ROLES) == 32 and len(raw) == 32 * 12
    for index, name in enumerate(STAFF_ROLES):
        crc, value, pad = struct.unpack_from('<III', raw, index * 12)
        assert crc == zlib.crc32(name.encode()) and value == index and pad == 0


@pytest.mark.parametrize('failure', [None, 'diagnostic_property', 'moving_staff'])
def test_coach_diagnostics_require_proof_and_stay_out_of_coaching_values(failure):
    process, profile, base, players, records, teams = fixture_data(failure)
    populate_team_sections(process, profile, base, players, records, teams)
    team = teams[0]
    values = team['metadata'].get('coach_property_diagnostics')
    if failure:
        assert values is None
    else:
        assert values == {'BenchDepth': 10, 'BenchUtilization': 49,
                          'PreferencePlayerAge': 0, 'PreferenceSystemProficiency': 45}
    assert set(COACH_DIAGNOSTIC_PROPERTIES).isdisjoint(team.get('coaching', {}).get('values', {}))


def _new_build_process(monkeypatch, playbook=230, tamper_playbook_property=False, include_lineup=False):
    """Serve the 6AD2E48C fixture at the new build's shifted property RVAs."""
    process, profile, base, players, records, teams = fixture_data()
    module, staff = process.module_base, 0x500000
    delta = team_sections.PROPERTY_RVA_DELTAS[team_sections.NEW_TEAM_BUILD]
    shifted = {module + rva + delta: module + rva for rva, _ in PROPERTY_PROOFS.values()}
    playbook_rva, playbook_hex = PROPERTY_PROOFS['PlaybookID']
    playbook_bytes = bytearray.fromhex(playbook_hex)
    if tamper_playbook_property:
        playbook_bytes[8] ^= 1
    # Synthetic code proofs: the fixture's old bytes stand in for the new build's.
    monkeypatch.setitem(team_sections.BUILD_CODE_PROOFS, team_sections.NEW_TEAM_BUILD,
                        {name: proof for name, proof in CODE_PROOFS.items()
                         if include_lineup or name != 'TEAMDATA::SetLineupPlayerByIndex'})
    original = process.read

    def read(address, size):
        if address == module + playbook_rva + delta:
            return bytes(playbook_bytes[:size])
        raw = original(shifted.get(address, address), size)
        if address == staff and size == 0x1A0:
            raw = bytearray(raw)
            raw[0x122:0x124] = (playbook | 0x0200 * 0x7F).to_bytes(2, 'little')
            raw = bytes(raw)
        return raw

    process.read = read
    process.build = team_sections.NEW_TEAM_BUILD.upper()
    return process, profile, base, players, records, teams


def test_new_build_enables_read_only_staff_and_playbook_but_not_coaching(monkeypatch):
    process, profile, base, players, records, teams = _new_build_process(monkeypatch)
    enabled = verified_team_sections(process, profile)
    assert {'staff', 'coach_diagnostics', 'coach_playbook'} <= enabled
    assert not enabled & {'rotation', 'coaching', 'special_team_index'}
    populate_team_sections(process, profile, base, players, records, teams)
    team = teams[0]
    assert team['staff']['entries'] == [{'role_code': 0, 'role': 'COACH', 'name': 'Morgan Coach'}]
    # Only the low 9 bits are PlaybookID; the neighboring Padding0 bits are ignored.
    assert team['metadata']['coach_playbook_id'] == 230
    assert 'coaching' not in team and 'rotation' not in team


def test_new_build_playbook_requires_its_property_descriptor(monkeypatch):
    process, profile, base, players, records, teams = _new_build_process(monkeypatch, tamper_playbook_property=True)
    populate_team_sections(process, profile, base, players, records, teams)
    assert 'coach_playbook_id' not in teams[0]['metadata']
    assert 'staff' in teams[0]


def test_new_build_rotation_needs_the_pinned_lineup_proof(monkeypatch):
    process, profile, base, players, records, teams = _new_build_process(monkeypatch, include_lineup=True)
    assert 'rotation' in verified_team_sections(process, profile)
    populate_team_sections(process, profile, base, players, records, teams)
    assert teams[0]['rotation']['minutes'] == {'game-0': 29, 'game-1': 35}
    assert 'coaching' not in teams[0]


def test_real_new_build_pins_every_code_proof_trace_checks():
    proofs = team_sections.BUILD_CODE_PROOFS[team_sections.NEW_TEAM_BUILD]
    assert set(proofs) == set(CODE_PROOFS)
    assert set(team_sections.BUILD_DISPATCH_PROOFS[team_sections.NEW_TEAM_BUILD]) == set(team_sections.DISPATCH_PROOFS)


def test_6b0f74c0_pins_every_proof_and_coach_choices():
    build = team_sections.BUILD_6B0F74C0
    assert set(team_sections.BUILD_CODE_PROOFS[build]) == set(CODE_PROOFS)
    assert set(team_sections.BUILD_DISPATCH_PROOFS[build]) == set(team_sections.DISPATCH_PROOFS)
    assert team_sections.BUILD_POE_TABLES[build] == team_sections.POE_TABLE_RVA + 0x23F90
    assert team_sections.coach_choice_options(build, 'Playbook')['03 Lakers'] == 230
    from trace_app.coaching import COACHING_BUILDS, COUNTED_ROSTER_BUILDS
    assert build in COACHING_BUILDS and build in COUNTED_ROSTER_BUILDS


def test_coach_choice_codec_preserves_neighboring_bits():
    raw = bytearray(0x1A0)
    raw[0x122:0x124] = (0xFE00 | 72).to_bytes(2, 'little')  # Padding0 bits set
    packed = 0
    for slot, value in enumerate((14, 17, 20, 5, 8, 11)):  # Def x3, Off x3
        packed |= value << (5 * slot)
    packed |= 0b11 << 30
    raw[0x144:0x148] = packed.to_bytes(4, 'little')
    assert team_sections.read_coach_value(raw, 'Playbook') == 72
    assert team_sections.read_coach_value(raw, 'Offensive Tempo') == 8
    team_sections.write_coach_value(raw, 'Playbook', 230)
    team_sections.write_coach_value(raw, 'Offensive Tempo', 9)
    assert int.from_bytes(raw[0x122:0x124], 'little') == 0xFE00 | 230
    after = int.from_bytes(raw[0x144:0x148], 'little')
    assert after == (packed & ~(31 << 20)) | (9 << 20)
    assert team_sections.read_coach_value(raw, 'Defensive Focus') == 14


def test_coaching_value_accepts_listed_choices_only():
    from trace_app.coaching import coaching_value
    build = '6AFF76E7:42B86000'
    assert coaching_value('Playbook', '03 Lakers', build) == 230
    assert coaching_value('Playbook', 57, build) == 57
    assert coaching_value('Offensive Tempo', 'shoot at will', build) == 9
    for name, value in (('Playbook', 72), ('Playbook', 'Unknown'), ('Defensive Focus', 9), ('Offensive Tempo', True)):
        with pytest.raises(RosterError):
            coaching_value(name, value, build)
    with pytest.raises(RosterError):
        coaching_value('Playbook', 230, TEAM_BUILD)  # no verified choice table for the old build


def test_new_build_coaching_section_exposes_playbook_choice(monkeypatch):
    process, profile, base, players, records, teams = _new_build_process(monkeypatch, include_lineup=True)
    monkeypatch.setitem(team_sections.BUILD_DISPATCH_PROOFS, team_sections.NEW_TEAM_BUILD,
                        team_sections.DISPATCH_PROOFS)
    populate_team_sections(process, profile, base, players, records, teams)
    coaching = teams[0]['coaching']
    assert coaching['values']['Playbook'] == 230
    assert coaching['choices']['Playbook']['03 Lakers'] == 230
    assert coaching['field_order'][0] == 'Playbook'
