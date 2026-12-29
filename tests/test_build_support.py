import json
import random
import struct

import pytest

from trace_app import build_support
from trace_app.app import DEFAULT_PROFILE
from trace_app.build_support import discover_roster_root, field_evidence
from trace_app.game import GameConnection, NAME_STATE_KEYS
from trace_app.roster import RosterError

PINNED = '6B0F74C0:40DB1000'
NEW = 'ABCDEF01:12345000'
MODULE = 0x7FF600000000
TABLE, ROOT, ROSTER = 0x200000000, 0x300000000, 0x300000100
DATA_RVA, DATA_SIZE = 0x9AF0000, 0x4000
PINNED_ROOT_RVA, NEW_ROOT_RVA = 0x9AF24E8, 0x9AF34E8
COUNT = 300


def pe_header():
    header = bytearray(0x1000)
    header[0:2] = b'MZ'
    struct.pack_into('<I', header, 0x3C, 0x80)
    header[0x80:0x84] = b'PE\0\0'
    struct.pack_into('<H', header, 0x86, 1)
    struct.pack_into('<H', header, 0x94, 0xF0)
    struct.pack_into('<8sII', header, 0x80 + 24 + 0xF0, b'.data', DATA_SIZE, DATA_RVA)
    return bytes(header)


class FakeProcess:
    def __init__(self, records, build, root_rva, decoys=()):
        self.path, self.pid, self.created = type('P', (), {'name': 'NBA2K27.exe'})(), 1, 100
        self.build, self.module_base = build, MODULE
        self.regions = {MODULE: bytearray(pe_header()), MODULE + DATA_RVA: bytearray(DATA_SIZE),
                        TABLE: bytearray(b''.join(records)), ROOT: bytearray(0x200)}
        struct.pack_into('<Q', self.regions[MODULE + DATA_RVA], root_rva - DATA_RVA, ROOT)
        for rva, value in decoys:
            struct.pack_into('<Q', self.regions[MODULE + DATA_RVA], rva - DATA_RVA, value)
        roster = self.regions[ROOT]
        struct.pack_into('<Q', roster, 168, ROSTER)
        struct.pack_into('<I', roster, 0x100 + 16, len(records))
        struct.pack_into('<Q', roster, 0x100 + 24, TABLE)
        self.writes = []

    def open(self, writable=False):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def alive(self):
        return True

    def _region(self, address, size):
        for start, data in self.regions.items():
            if start <= address and address + size <= start + len(data):
                return start, data
        raise RosterError('Unreadable fake memory.')

    def read(self, address, size):
        start, data = self._region(address, size)
        return bytes(data[address - start:address - start + size])

    def write(self, address, data):
        start, region = self._region(address, len(data))
        region[address - start:address - start + len(data)] = data
        self.writes.append((address, bytes(data)))


def profile_document():
    return json.loads(DEFAULT_PROFILE.read_text(encoding='utf-8'))


def make_records(connection, seed=7):
    """Players with unique names and varied values in every pinned 6B0F74C0 field."""
    from trace_app.game import OBSERVED_BUILD_WRITABLE_FIELDS
    profile = connection.profile
    keys = {key for key in profile.fields if key[0] in build_support.SECTIONS}
    keys |= set(OBSERVED_BUILD_WRITABLE_FIELDS[PINNED.casefold()]) | set(NAME_STATE_KEYS)
    fields = [profile.fields[key] for key in sorted(keys) if profile.fields[key].kind in ('bits', 'float')]
    rng = random.Random(seed)
    records = []
    for index in range(COUNT):
        raw = bytearray(profile.stride)
        for field in fields:
            if field.kind == 'float':
                raw[field.offset:field.offset + 4] = struct.pack('<f', rng.choice((180.0, 200.0, 215.0, 240.0)))
                continue
            limit = min((1 << field.bits) - 1, 96 if field.category == 'attributes' else 100)
            value = rng.randint(0, max(limit, 1))
            current = int.from_bytes(raw[field.offset:field.offset + field.size], 'little')
            mask = ((1 << field.bits) - 1) << field.shift
            current = (current & ~mask) | ((value << field.shift) & mask)
            raw[field.offset:field.offset + field.size] = current.to_bytes(field.size, 'little')
        last, first = f'Last{index:03d}'.encode('utf-16-le'), f'First{index:03d}'.encode('utf-16-le')
        raw[0:40] = bytes(40)
        raw[0x28:0x58] = bytes(0x30)
        raw[0:len(last)] = last
        raw[0x28:0x28 + len(first)] = first
        records.append(bytes(raw))
    return records


def connection(tmp_path, process):
    game = GameConnection(profile_document(), audit_path=tmp_path / 'game_updates.jsonl',
                          values_path=tmp_path / 'values.json')
    game.memory = process
    return game


def save_pinned_reference(tmp_path):
    seed = connection(tmp_path, None)
    records = make_records(seed)
    pinned = connection(tmp_path, FakeProcess(records, PINNED, PINNED_ROOT_RVA))
    pinned.load()
    assert (tmp_path / 'build_support' / 'reference.json').exists()
    return records


def test_field_evidence_requires_agreement_far_above_chance():
    rng = random.Random(1)
    reference = [rng.randint(0, 20) for _ in range(500)]
    assert field_evidence(reference, list(reference))['verdict'] == 'pass'
    assert field_evidence(reference, [rng.randint(0, 20) for _ in range(500)])['verdict'] == 'fail'
    # A field that never varies proves nothing about its location.
    assert field_evidence([0] * 500, [0] * 500)['verdict'] == 'inconclusive'
    # Too few players.
    assert field_evidence(reference[:100], reference[:100])['verdict'] == 'inconclusive'
    # A low-entropy flag that agrees only by chance must not pass.
    flags = [1 if rng.random() < 0.1 else 0 for _ in range(2000)]
    other = [1 if rng.random() < 0.1 else 0 for _ in range(2000)]
    result = field_evidence(flags, other)
    assert result['agreement'] > 0.8 and result['verdict'] != 'pass'


def test_roster_root_discovery_requires_one_validated_table(tmp_path):
    records = make_records(connection(tmp_path, None))
    process = FakeProcess(records, NEW, NEW_ROOT_RVA, decoys=[(DATA_RVA + 0x10, TABLE), (DATA_RVA + 0x18, 0x123456788)])
    game = connection(tmp_path, process)
    validate = lambda table, count: game._validate_roster_table(process, table, count)
    assert discover_roster_root(process, validate, near=(PINNED_ROOT_RVA,)) == NEW_ROOT_RVA
    # A second, distinct validated table makes the result ambiguous: fail closed.
    other_table = 0x500000000
    process.regions[other_table] = bytearray(process.regions[TABLE])
    other_root, other_roster = 0x600000000, 0x600000100
    process.regions[other_root] = bytearray(0x200)
    struct.pack_into('<Q', process.regions[other_root], 168, other_roster)
    struct.pack_into('<I', process.regions[other_root], 0x100 + 16, COUNT)
    struct.pack_into('<Q', process.regions[other_root], 0x100 + 24, other_table)
    struct.pack_into('<Q', process.regions[MODULE + DATA_RVA], 0x20, other_root)
    assert discover_roster_root(process, validate) is None


def test_new_build_adapts_automatically_and_writes_through_reviewed_path(tmp_path):
    records = save_pinned_reference(tmp_path)
    process = FakeProcess(records, NEW, NEW_ROOT_RVA)
    game = connection(tmp_path, process)
    before = game.status()
    assert before['base'] == 0 and before['can_write'] is False
    loaded = game.load()
    status = loaded['status']
    assert any('adapted to NBA 2K27 build' in warning for warning in loaded['warnings'])
    assert status['array_source'] == 'validated community path' and status['array_count'] == COUNT
    assert status['build_support']['mode'] == 'automatic'
    assert status['build_support']['roster_root_rva'] == NEW_ROOT_RVA
    assert status['build_support']['reference_build'] == PINNED
    writable = {tuple(key) for key in status['writable_fields']}
    assert {('attributes', 'Driving Layup'), ('tendencies', 'Touches'), ('vitals', 'Birth Year'),
            ('vitals', 'First Name'), ('vitals', 'Weight')} <= writable
    # Never opened automatically: native structures and fields with no evidence.
    assert not {('vitals', 'Height'), ('vitals', 'College / From'), ('vitals', 'Forced Non-Starter')} & writable
    assert status['writes_enabled'] is False and not process.writes
    # Saved evidence is reused by a fresh connection without recomputing.
    again = connection(tmp_path, process).status()
    assert {tuple(key) for key in again['writable_fields']} == writable

    game.set_live(True)
    game.edit({'player_id': 'game-5', 'category': 'vitals', 'field': 'Birth Year', 'value': 1999})
    field = game.profile.fields['vitals', 'Birth Year']
    assert field.decode(process.read(TABLE + 5 * game.profile.stride, game.profile.stride)) == 1999
    game.edit({'player_id': 'game-3', 'category': 'vitals', 'field': 'First Name', 'value': 'Renamed'})
    record = process.read(TABLE + 3 * game.profile.stride, game.profile.stride)
    assert game.profile.fields['vitals', 'First Name'].decode(record) == 'Renamed'
    assert game.profile.fields['advanced', 'FIRSTNAMEVETTED'].decode(record) == 1


def test_reference_with_the_old_hands_byte_never_vouches_for_hands(tmp_path):
    records = save_pinned_reference(tmp_path)
    path = tmp_path / 'build_support' / 'reference.json'
    reference = json.loads(path.read_text(encoding='utf-8'))
    # TRACE 1.3.1 and earlier captured Reaction Time (0x470) under the name Hands.
    reference['layouts']['attributes/Hands'] = [0x470, 8, 0, 'bits']
    path.write_text(json.dumps(reference), encoding='utf-8')
    status = connection(tmp_path, FakeProcess(records, NEW, NEW_ROOT_RVA)).load()['status']
    writable = {tuple(key) for key in status['writable_fields']}
    assert ('attributes', 'Hands') not in writable
    assert ('attributes', 'Driving Layup') in writable  # Its own evidence still opens it.
    # Loading once on a supported build replaces the stale snapshot.
    connection(tmp_path, FakeProcess(records, PINNED, PINNED_ROOT_RVA)).load()
    assert json.loads(path.read_text(encoding='utf-8'))['layouts']['attributes/Hands'] == [0x46F, 8, 0, 'bits']


def test_reference_with_old_durability_names_never_vouches_for_them(tmp_path):
    records = save_pinned_reference(tmp_path)
    path = tmp_path / 'build_support' / 'reference.json'
    reference = json.loads(path.read_text(encoding='utf-8'))
    old = {'Left Shoulder': 0x45F, 'Right Shoulder': 0x460, 'Left Elbow': 0x461,
           'Right Elbow': 0x462, 'Left Hand': 0x463, 'Right Hand': 0x464}
    column = reference['values']['attributes/Driving Layup']
    for name in ('Neck', 'Back'):
        for part in ('layouts', 'values'):
            del reference[part][f'attributes/{name} Durability']
    for name, offset in old.items():
        reference['layouts'][f'attributes/{name} Durability'] = [offset, 8, 0, 'bits']
        reference['values'][f'attributes/{name} Durability'] = column
    path.write_text(json.dumps(reference), encoding='utf-8')
    status = connection(tmp_path, FakeProcess(records, NEW, NEW_ROOT_RVA)).load()['status']
    writable = {name for category, name in status['writable_fields'] if category == 'attributes'}
    assert 'Driving Layup' in writable
    assert not writable & {f'{name} Durability' for name in (*old, 'Neck', 'Back')}
    # Loading once on a supported build replaces the stale snapshot.
    connection(tmp_path, FakeProcess(records, PINNED, PINNED_ROOT_RVA)).load()
    layouts = json.loads(path.read_text(encoding='utf-8'))['layouts']
    assert layouts['attributes/Neck Durability'] == [0x45F, 8, 0, 'bits']
    assert layouts['attributes/Left Shoulder Durability'] == [0x461, 8, 0, 'bits']
    assert 'attributes/Left Hand Durability' not in layouts


def test_moved_record_layout_stays_read_only(tmp_path):
    records = save_pinned_reference(tmp_path)
    # Shift everything after the names by one byte, as a layout change would.
    moved = [record[:0x100] + bytes(1) + record[0x100:-1] for record in records]
    process = FakeProcess(moved, NEW, NEW_ROOT_RVA)
    game = connection(tmp_path, process)
    loaded = game.load()
    status = loaded['status']
    saved = json.loads((tmp_path / 'build_support' / 'ABCDEF01_12345000.json').read_text(encoding='utf-8'))
    assert saved['roster_root_rva'] == NEW_ROOT_RVA
    sections = saved['evidence']['sections']
    assert all(not sections[name]['approved'] and sections[name]['failed'] for name in build_support.SECTIONS)
    # Only the unmoved name text still matches, and renames need the moved
    # name-state companions, so nothing is writable.
    assert saved['evidence']['companions_passed'] is False
    assert status['can_write'] is False and not status['writable_fields']
    with pytest.raises(RosterError, match='no verified fields'):
        game.set_live(True)
    assert not process.writes


def test_new_build_without_reference_loads_read_only(tmp_path):
    records = make_records(connection(tmp_path, None))
    process = FakeProcess(records, NEW, NEW_ROOT_RVA)
    loaded = connection(tmp_path, process).load()
    assert loaded['status']['can_write'] is False
    assert any('no saved roster from a supported build' in warning for warning in loaded['warnings'])
    assert len(loaded['roster']['players']) == COUNT


CATALOG = 0x700000000


def with_colleges(records):
    """Point every player at one of ten 72-byte college catalog entries."""
    result = []
    for index, record in enumerate(records):
        raw = bytearray(record)
        struct.pack_into('<Q', raw, 0xB0, CATALOG + (index % 10) * 72)
        result.append(bytes(raw))
    return result


def catalog_region():
    region = bytearray(72 * 10)
    for index in range(10):
        name = f'College {index}'.encode()
        region[index * 72:index * 72 + len(name)] = name
    return region


@pytest.fixture
def clean_registries():
    from trace_app import player_body, player_college
    colleges, proofs = set(player_college.COLLEGE_BUILDS), dict(player_body.BODY_PROOFS)
    yield
    player_college.COLLEGE_BUILDS.clear()
    player_college.COLLEGE_BUILDS.update(colleges)
    player_body.BODY_PROOFS.clear()
    player_body.BODY_PROOFS.update(proofs)


def test_college_adapts_on_new_build_only_with_matching_labels(tmp_path, clean_registries):
    records = with_colleges(make_records(connection(tmp_path, None)))
    pinned_process = FakeProcess(records, PINNED, PINNED_ROOT_RVA)
    pinned_process.regions[CATALOG] = catalog_region()
    pinned = connection(tmp_path, pinned_process).load()
    assert pinned['status']['college_writable'] is True
    reference = json.loads((tmp_path / 'build_support' / 'reference.json').read_text(encoding='utf-8'))
    assert set(reference['native']['college']) == {f'College {index}' for index in range(10)}

    process = FakeProcess(records, NEW, NEW_ROOT_RVA)
    process.regions[CATALOG] = catalog_region()
    game = connection(tmp_path, process)
    loaded = game.load()
    status = loaded['status']
    assert status['college_writable'] is True and ['vitals', 'College / From'] in status['writable_fields']
    assert any('plus College / From' in warning for warning in loaded['warnings'])
    assert status['body_writable'] is False  # The fake pinned build had no Body model to learn from.

    # Another new build whose labels were reordered: College stays read only.
    other = 'ABCDEF02:12345000'
    shuffled = catalog_region()
    shuffled[:72], shuffled[72:144] = shuffled[72:144], shuffled[:72]
    process = FakeProcess(records, other, NEW_ROOT_RVA)
    process.regions[CATALOG] = shuffled
    labels = connection(tmp_path, process).load()['status']
    assert ['attributes', 'Driving Layup'] in labels['writable_fields']
    assert labels['college_writable'] is False and ['vitals', 'College / From'] not in labels['writable_fields']


def test_body_relocation_needs_unique_code_and_identical_constants(clean_registries):
    from trace_app.player_body import BODY_CODE_SHAPE, MODEL_CONSTANTS, relocate_body_proofs
    rng = random.Random(3)
    text_rva, text = 0x1000, bytearray(rng.randbytes(0x40000))
    constants = {rva: 0x30000 + index * 0x100 for index, rva in enumerate(MODEL_CONSTANTS)}
    model = 0x50000
    patterns, places = [], [0x1000, 0x9000, 0x15000]
    for (size, masked, operands), place in zip(BODY_CODE_SHAPE, places):
        code = bytearray(rng.randbytes(size))
        rva = text_rva + place
        for start, length, offset, role in operands:
            target = model if role == 'model' else constants[role]
            struct.pack_into('<i', code, start + offset, target - (rva + start + length))
        text[place:place + size] = code
        old = bytearray(code)
        for start, length in masked:  # The reference build's displacements differ.
            old[start:start + length] = rng.randbytes(length)
        patterns.append(bytes(old).hex())
    memory = {target: bytes.fromhex(MODEL_CONSTANTS[role]) for role, target in constants.items()}
    read = lambda rva: memory.get(rva, bytes(4))
    proofs = relocate_body_proofs(text_rva, bytes(text), patterns, read)
    assert proofs and proofs[0] == model
    assert sorted(proofs[1]) == [text_rva + place for place in places]
    assert set(proofs[2]) == set(constants.values())
    # A changed constant or a second copy of a function fails closed.
    wrong = dict(memory)
    wrong[constants[next(iter(MODEL_CONSTANTS))]] = bytes(4)
    assert relocate_body_proofs(text_rva, bytes(text), patterns, lambda rva: wrong.get(rva, bytes(4))) is None
    duplicate = bytearray(text)
    size = BODY_CODE_SHAPE[2][0]
    duplicate[0x30000 - 0x1000 + 0x800:0x30000 - 0x1000 + 0x800 + size] = text[places[2]:places[2] + size]
    assert relocate_body_proofs(text_rva, bytes(duplicate), patterns, read) is None
