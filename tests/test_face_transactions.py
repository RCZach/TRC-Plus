import json
import struct

import pytest

from trace_app.player_face import (FACE_ENTRY, FACE_FIELDS, FACE_LAYOUT, FACE_POINTER, FACE_READ_ONLY,
                                  FACE_WRITABLE, decode_face, encode_face, validate_face_array)
from trace_app.roster import RosterError
from test_connections import FakeGame, FakeMemory

BUILD = '6B0F74C0:40DB1000'
# Madison Macy's stored entry, read-only live on 2026-12-13 (Upper Nose Width 64).
MADISON = bytes.fromhex('1e007f7f017f917f6f00877f7f71005f7f7f00000000404595787f6f047149002a71007f62'
                        '00000055717f71000c6d1000000c106d00000000000000')


def test_layout_names_all_56_bytes_and_keeps_presets_read_only():
    assert len(MADISON) == FACE_ENTRY == 0x3C
    assert [index for _, index, _ in FACE_FIELDS] == list(range(56))
    assert FACE_LAYOUT['UpperNoseWidth'] == (22, 8)
    assert FACE_LAYOUT['ExpressionRigIndex'] == (55, 4)
    assert len(FACE_READ_ONLY) == 12 and len(FACE_WRITABLE) == 44
    assert all(name.endswith('Preset') for name in FACE_READ_ONLY - {'ExpressionRigIndex'})
    # Byte 64 sits between steps 5 (63) and 6 (76); Roster Creator showed 5.
    assert decode_face(MADISON)['UpperNoseWidth'] == 5.0


@pytest.mark.parametrize('step,stored', [(0, 0), (5, 63), (10, 127), (15, 191), (20, 255)])
def test_slider_steps_use_the_in_game_scale_and_round_trip(step, stored):
    # 10 -> 127 and 15 -> 191 and 20 -> 255 were observed live; floor is the
    # dominant byte at every step across 5,664 live faces.
    after = encode_face(MADISON, {'UpperNoseWidth': step})
    assert after[22] == stored and decode_face(after)['UpperNoseWidth'] == step


def test_encode_changes_only_the_requested_bytes():
    after = encode_face(MADISON, {'UpperNoseWidth': 15, 'MouthWidth': 0, 'LowerTeethLength': 110})
    assert [i for i, (a, b) in enumerate(zip(MADISON, after)) if a != b] == [22, 32, 46]
    assert decode_face(after)['UpperNoseWidth'] == 15
    assert decode_face(after)['LowerTeethLength'] == 110  # raw byte field


def test_unverified_scales_stay_raw_bytes():
    from trace_app.player_face import RAW_FIELDS, SLIDER_FIELDS, face_schema
    assert len(SLIDER_FIELDS) == 35 and len(RAW_FIELDS) == 9
    assert RAW_FIELDS == {'BrowProminence'} | {n for n in FACE_WRITABLE if 'Teeth' in n}
    schema = {f['name']: f for f in face_schema()}
    assert schema['UpperNoseWidth']['maximum'] == 20 and schema['UpperNoseWidth']['faceScale'] == 'slider'
    assert schema['BrowProminence']['maximum'] == 255 and schema['BrowProminence']['label'].endswith('(raw)')


@pytest.mark.parametrize('values', [{'NosePreset': 1}, {'ExpressionRigIndex': 1}, {'UpperNoseWidth': 21},
                                    {'UpperNoseWidth': 191}, {'UpperNoseWidth': -1}, {'UpperNoseWidth': True},
                                    {'UpperNoseWidth': '5'}, {'UpperNoseWidth': 5.5}, {'BrowProminence': 256},
                                    {'Unknown': 1}])
def test_invalid_face_values_never_produce_bytes(values):
    with pytest.raises(RosterError):
        encode_face(MADISON, values)


@pytest.mark.parametrize('raw', [MADISON[:56] + b'\2\0\0\0', MADISON[:55] + b'\x80' + MADISON[56:], MADISON[:40]])
def test_unrecognized_entries_are_not_decoded_or_encoded(raw):
    assert decode_face(raw) == {}
    with pytest.raises(RosterError):
        encode_face(raw, {'UpperNoseWidth': 1})


@pytest.mark.parametrize('pointers', [
    {'a': 0x900000, 'b': 0x900000},                 # shared
    {'a': 0x900000, 'b': 0x900000 + FACE_ENTRY + 1},  # not one 0x3C array
    {'a': 0x900000, 'b': 0x900000 + 12000 * FACE_ENTRY},  # wider than any seen array
    {'a': 0x200000 + 0x10, 'b': 0x200000 + 0x10 + FACE_ENTRY},  # inside the player table
    {'a': 0},
])
def test_face_array_validation_fails_closed(pointers):
    with pytest.raises(RosterError):
        validate_face_array(pointers, 0x200000, 0x200000 + 3 * 0x4F8)


class FaceMemory(FakeMemory):
    def __init__(self, profile):
        super().__init__(profile)
        self.build = BUILD
        self.child = 0x900000
        self.faces = bytearray(MADISON * 3)
        self.move_after_write = False
        for index in range(3):
            struct.pack_into('<Q', self.data, index * profile.stride + FACE_POINTER, self.child + index * FACE_ENTRY)

    def read(self, address, size):
        if self.child <= address and address + size <= self.child + len(self.faces):
            offset = address - self.child
            return bytes(self.faces[offset:offset + size])
        return super().read(address, size)

    def write(self, address, data):
        if not self.child <= address < self.child + len(self.faces):
            return super().write(address, data)
        self.writes.append((address, data))
        offset = address - self.child
        if self.fail_write == len(self.writes):
            if self.partial_failure:
                self.faces[offset:offset + 1] = data[:1]
            raise RosterError('Simulated face write failure')
        self.faces[offset:offset + len(data)] = data
        if self.move_after_write:
            struct.pack_into('<Q', self.data, FACE_POINTER, self.child + 2 * FACE_ENTRY)


@pytest.fixture
def game(tmp_path):
    result = FakeGame(tmp_path, build=BUILD)
    result.memory = FaceMemory(result.profile)
    result.face_research_writes = True
    stride = result.profile.stride
    result.records = {f'game-{i}': bytes(result.memory.data[i * stride:(i + 1) * stride]) for i in range(3)}
    result.identity = result.status()
    players = [{'player_id': identity} for identity in result.records]
    result.face_snapshots = result._read_faces(result.memory, result.identity, players, result.records, [])
    result.face_values = {k: decode_face(v['data']) for k, v in result.face_snapshots.items()}
    assert players[0]['face']['UpperNoseWidth'] == 5.0
    result.set_live(True)
    return result


def edit(game, field='UpperNoseWidth', value=15):
    return game.edit({'player_id': 'game-0', 'category': 'face', 'field': field, 'value': value})


def test_face_live_write_journal_and_exact_undo_redo(game):
    original, main = bytes(game.memory.faces), bytes(game.memory.data)
    edit(game)
    edited = bytes(game.memory.faces)
    assert edited[22] == 191 and sum(a != b for a, b in zip(original, edited)) == 1
    assert bytes(game.memory.data) == main
    game.undo()
    assert bytes(game.memory.faces) == original
    game.undo(redo=True)
    assert bytes(game.memory.faces) == edited
    logs = [json.loads(line) for line in game.audit_path.read_text().splitlines()]
    assert all(any(p.get('region') == 'face' for p in log['patches']) for log in logs)
    assert [log['outcome'] for log in logs] == ['started', 'applied'] * 3


def test_release_users_can_write_sliders_but_raw_bytes_need_research(game):
    game.face_research_writes = False
    game.identity = game.status()
    allowed = {tuple(k) for k in game.identity['writable_fields'] or []}
    assert game.identity['writable_fields'] is None or (
        ('face', 'UpperNoseWidth') in allowed and ('face', 'BrowProminence') not in allowed)
    edit(game)  # slider: released
    assert game.memory.faces[22] == 191
    count = len(game.memory.writes)
    with pytest.raises(RosterError, match='research'):
        edit(game, 'BrowProminence', 100)
    preview = game.preview({'players': [{'player_id': 'game-0', 'name': 'Example',
                                         'face': {'LowerTeethLength': 110, 'MouthWidth': 12}}], 'teams': []})
    assert [c['field'] for c in preview['changes']] == ['MouthWidth']
    assert any('LowerTeethLength' in w and 'research' in w for w in preview['warnings'])
    assert len(game.memory.writes) == count


def test_face_presets_stay_read_only_even_with_research_writes(game):
    with pytest.raises(RosterError):
        edit(game, 'NosePreset', 2)
    assert not game.memory.writes


@pytest.mark.parametrize('failure', ['stale', 'pointer', 'shared', 'unrecognized', 'build'])
def test_face_preflight_rejects_uncertain_data_without_writing(game, failure):
    stride = game.profile.stride
    if failure == 'stale':
        game.memory.faces[2] ^= 1
    elif failure == 'pointer':
        struct.pack_into('<Q', game.memory.data, FACE_POINTER, game.memory.child + 2 * FACE_ENTRY + 0x3C * 3)
    elif failure == 'shared':
        struct.pack_into('<Q', game.memory.data, stride + FACE_POINTER, game.memory.child)
    elif failure == 'unrecognized':
        game.memory.faces[56] = 2
        game.face_snapshots['game-0']['data'] = bytes(game.memory.faces[:FACE_ENTRY])
    else:
        game.memory.build = 'OTHER'
    with pytest.raises(RosterError):
        edit(game)
    assert not game.memory.writes


@pytest.mark.parametrize('partial', [False, True])
def test_face_failure_rolls_back(game, partial):
    original = bytes(game.memory.faces)
    game.memory.fail_write = 1
    game.memory.partial_failure = partial
    with pytest.raises(RosterError, match='rolled-back'):
        edit(game)
    assert bytes(game.memory.faces) == original
    assert not game.records and not game.face_snapshots


def test_face_pointer_movement_refuses_rollback_into_old_entry(game):
    game.memory.move_after_write = True
    with pytest.raises(RosterError, match='rollback-failed'):
        edit(game)
    assert len(game.memory.writes) == 1


def test_mixed_bulk_face_and_record_transaction_has_one_undo(game):
    original = bytes(game.memory.faces), bytes(game.memory.data)
    document = {'players': [{'player_id': 'game-0', 'name': 'Example',
                             'face': {'UpperNoseWidth': 15, 'MouthWidth': 10},
                             'attributes': {'Driving Layup': 50}}], 'teams': []}
    preview = game.preview(document)
    assert len(preview['changes']) == 3
    assert game.apply(preview['plan_id'])['applied'] == 3
    assert game.memory.faces[22] == 191 and game.memory.faces[32] == 127
    game.undo()
    assert (bytes(game.memory.faces), bytes(game.memory.data)) == original


def test_face_undo_refuses_to_overwrite_an_external_face_edit(game):
    edit(game)
    game.memory.faces[22] = 100
    count = len(game.memory.writes)
    with pytest.raises(RosterError):
        game.undo()
    assert len(game.memory.writes) == count


def test_face_schema_is_exposed_to_the_ui_but_never_becomes_record_fields(tmp_path):
    from trace_app.app import DEFAULT_PROFILE
    from trace_app.mappings import expand_profile
    from trace_app.player_face import face_schema
    profile = expand_profile(json.loads(DEFAULT_PROFILE.read_text(encoding='utf-8')))
    assert [f['name'] for f in profile['Face']] == [name for name, _, _ in FACE_FIELDS]
    assert sum(f['writable'] for f in face_schema()) == 44
    game = FakeGame(tmp_path, build=BUILD)
    assert not any(category == 'face' for category, _ in game.profile.fields)


def test_app_turns_on_face_research_writes_only_when_asked(tmp_path):
    from trace_app.app import create_server
    for flag in (False, True):
        game = FakeGame(tmp_path, build=BUILD)
        server = create_server(0, tmp_path / 'roster.json', game=game, settings_path=tmp_path / 'settings.json',
                               face_research_writes=flag)
        try:
            assert game.face_research_writes is flag
        finally:
            server.server_close()


# --- Automatic adaptation on a new build -------------------------------------------------

import random
import zlib

from trace_app.player_face import (FACE_DESCRIPTOR_TYPE, face_supported, find_face_descriptors,
                                   find_face_pointer_offset, register_face_build, unregister_face_build)

NEW_BUILD = 'AAAAAAAA:11111111'


def descriptor_blob(skip=None, wrong=None, duplicate=None, kind=FACE_DESCRIPTOR_TYPE, odd_kind=None):
    blob = bytearray(b'\xff' * 0x40)
    for name, index, bits in FACE_FIELDS:
        if name == skip:
            continue
        if name == 'ExpressionRigIndex':
            blob += bytes(0x28)  # an unrelated entry sits between, as on 6B0F74C0
        word, shift = (index // 4) * 4, (index % 4) * 8 + (3 if name == 'ExpressionRigIndex' else 0)
        if name == wrong:
            word += 4
        entry = struct.pack('<IIIIBBBBI', zlib.crc32(name.encode()), kind + (name == odd_kind), word, 4, 0, bits,
                            shift, 0x24, 1)
        blob += entry.ljust(0x28, b'\0')
    if duplicate:
        blob += struct.pack('<IIIIBBBBI', zlib.crc32(duplicate.encode()), kind, 0, 4, 0, 8, 0, 0x24, 1).ljust(0x28, b'\0')
    return bytes(blob)


def test_descriptor_table_is_found_only_when_every_field_matches():
    assert find_face_descriptors(descriptor_blob(), 0x5000) == 0x5040
    assert find_face_descriptors(descriptor_blob(skip='MouthWidth')) is None
    assert find_face_descriptors(descriptor_blob(wrong='UpperNoseWidth')) is None
    assert find_face_descriptors(descriptor_blob(duplicate='ChinPosition')) is None
    # The running game replaces the on-disk type CRC with one runtime value.
    assert find_face_descriptors(descriptor_blob(kind=0x91C74719), 0x5000) == 0x5040
    assert find_face_descriptors(descriptor_blob(kind=0x91C74719, odd_kind='MouthWidth')) is None


def pointer_records(offset, count=5, base=0x900000, decoy=None, spacing=FACE_ENTRY):
    records = {}
    for i in range(count):
        record = bytearray(0x4F8)
        struct.pack_into('<Q', record, offset, base + i * spacing)
        if decoy is not None:
            struct.pack_into('<Q', record, decoy, base + 0x100000 + i * FACE_ENTRY)
        records[f'p{i}'] = bytes(record)
    return records


def test_pointer_offset_is_found_only_when_unique():
    assert find_face_pointer_offset(pointer_records(0x80), 0x200000, 0x210000) == 0x80
    assert find_face_pointer_offset(pointer_records(0x80, decoy=0x90), 0x200000, 0x210000) is None
    assert find_face_pointer_offset(pointer_records(0x80, spacing=FACE_ENTRY + 4), 0x200000, 0x210000) is None


def test_new_build_registration_accepts_only_sane_offsets_and_never_drops_pinned_builds():
    with pytest.raises(RosterError):
        register_face_build(NEW_BUILD, 0x71)
    register_face_build(NEW_BUILD, 0x80)
    try:
        assert face_supported(NEW_BUILD)
    finally:
        unregister_face_build(NEW_BUILD)
    assert not face_supported(NEW_BUILD)
    unregister_face_build(BUILD)
    assert face_supported(BUILD)


class NewBuildProcess:
    module_base = 0x140000000
    build = NEW_BUILD

    def __init__(self, blob, faces):
        self.blob, self.faces = blob, faces

    def read(self, address, size):
        if self.module_base + 0x5000 <= address < self.module_base + 0x5000 + len(self.blob):
            start = address - self.module_base - 0x5000
            return self.blob[start:start + size]
        if address in self.faces:
            return self.faces[address][:size]
        raise RosterError('unmapped')


def random_face(rng):
    raw = bytearray(rng.randrange(256) for _ in range(56)) + bytes(4)
    raw[55] &= 0x0F
    return bytes(raw)


@pytest.mark.parametrize('case', ['match', 'shuffled', 'no_descriptors', 'moved_pointer'])
def test_face_adaptation_needs_descriptors_pointer_array_and_matching_values(tmp_path, monkeypatch, case):
    rng = random.Random(7)
    names = [f'Player {i:03}' for i in range(300)]
    reference = [random_face(rng) for _ in names]
    live = list(reference)
    if case == 'shuffled':
        rng.shuffle(live)
    offset = 0x88 if case == 'moved_pointer' else 0x70
    players, faces = {}, {}
    for i, name in enumerate(names):
        record = bytearray(0x4F8)
        pointer = 0x900000 + i * FACE_ENTRY
        struct.pack_into('<Q', record, offset, pointer)
        players[name], faces[pointer] = bytes(record), live[i]
    blob = descriptor_blob(skip='HeadWidth' if case == 'no_descriptors' else None)
    monkeypatch.setattr('trace_app.build_support.module_sections',
                        lambda process: {'.text': (0x1000, 0x1000), '.rdata': (0x5000, len(blob))})
    game = FakeGame(tmp_path, build=BUILD)
    status = {'base': 0x200000, 'array_count': 300, 'build': NEW_BUILD}
    result = game._adapt_face(NewBuildProcess(blob, faces), status, names, list(range(300)), players,
                              [face.hex() for face in reference])
    assert result['passed'] is (case in ('match', 'moved_pointer'))
    if result['passed']:
        assert result['pointer_offset'] == offset and result['descriptors_rva'] == 0x5040
        assert not face_supported(NEW_BUILD)  # evidence alone registers nothing


def test_supported_build_saves_each_players_face_bytes_for_future_builds(game):
    status = {**game.identity, 'writable_fields': [['attributes', 'Driving Layup']]}
    players = [{'player_id': identity, 'name': f'Player {identity}', 'vitals': {}} for identity in game.records]
    game.face_snapshots['game-1']['data'] = bytes(game.memory.faces[FACE_ENTRY:2 * FACE_ENTRY])
    game._save_reference(status, players, game.records)
    reference = game.support.reference()
    faces = dict(zip(reference['names'], reference['native']['face']))
    assert faces['Player game-0'] == MADISON.hex()
    assert len(faces) == 3


def test_expression_rig_index_reads_bits_3_to_6_of_byte_55():
    raw = bytearray(MADISON)
    raw[55] = (5 << 3) | 0b100  # rig 5, plus the separate 3-bit field below it
    assert decode_face(bytes(raw))['ExpressionRigIndex'] == 5
    raw[55] = 0b100
    assert decode_face(bytes(raw))['ExpressionRigIndex'] == 0


def test_website_face_sync_stages_only_sliders_and_applies_through_the_journaled_path(game):
    from trace_app.trc import merge_trc_with_scope
    original = bytes(game.memory.faces)
    loaded = dict(game.face_values['game-0'])
    target = {'players': [{'player_id': 'game-0', 'name': 'Madison Macy', 'face': loaded}], 'teams': []}
    # The website's eighth export section. Research writes are on in this
    # fixture, yet raw, preset and expression fields still never come from TRC.
    source = {'players': [{'player_id': '42', 'name': 'Madison Macy', 'face': {
        'UpperNoseWidth': 15, 'MouthWidth': 10, 'BrowProminence': 3, 'LowerTeethLength': 110,
        'NosePreset': 1, 'ExpressionRigIndex': 2, 'EyesSize': 21, 'ChinDimple': '5',
        'HeadWidth': True}}], 'teams': []}
    merged, scope, warnings = merge_trc_with_scope(source, target)
    assert scope['players'][0]['face'] == {'UpperNoseWidth': 15, 'MouthWidth': 10}
    assert merged['players'][0]['face'] == {**loaded, 'UpperNoseWidth': 15, 'MouthWidth': 10}
    skipped = {field for field in ('BrowProminence', 'LowerTeethLength', 'NosePreset', 'ExpressionRigIndex',
                                   'EyesSize', 'ChinDimple', 'HeadWidth')
               if any(f'face {field}:' in warning for warning in warnings)}
    assert len(warnings) == len(skipped) == 7
    assert not game.memory.writes  # merging and previewing never write

    preview = game.preview(scope)
    assert sorted((c['field'], c['old'], c['value']) for c in preview['changes']) == [
        ('MouthWidth', loaded['MouthWidth'], 10), ('UpperNoseWidth', 5.0, 15)]
    assert not game.memory.writes
    assert game.apply(preview['plan_id'])['applied'] == 2
    assert game.memory.faces[22] == 191 and game.memory.faces[32] == 127
    assert sum(a != b for a, b in zip(original, game.memory.faces)) == 2
    logs = [json.loads(line) for line in game.audit_path.read_text().splitlines()]
    assert [log['outcome'] for log in logs] == ['started', 'applied']
    assert any(p.get('region') == 'face' for p in logs[-1]['patches'])
    game.undo()
    assert bytes(game.memory.faces) == original


def test_website_face_sync_skips_players_without_a_writable_face(game):
    from trace_app.trc import merge_trc_with_scope
    target = {'players': [{'player_id': 'game-1', 'name': 'Other Player',
                           'face': dict(game.face_values['game-1'])}], 'teams': []}
    source = {'players': [{'player_id': '7', 'name': 'Other Player', 'face': {'UpperNoseWidth': 15}}],
              'teams': []}
    _, scope, warnings = merge_trc_with_scope(source, target)
    assert warnings == []
    game.face_snapshots.pop('game-1')  # e.g. a build whose face entry is not validated
    preview = game.preview(scope)
    assert preview['changes'] == []
    assert any('UpperNoseWidth' in w and 'no validated face entry' in w for w in preview['warnings'])
    assert not game.memory.writes
