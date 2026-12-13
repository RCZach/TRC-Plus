"""Per-build reads and encoding for each player's face-sculpt entry.

Like the Body structure, offsets here are relative to a validated runtime
pointer, never offsets within the main player record.

Evidence (see docs/next-steps-handoff.md section 8):
- The 56 descriptors (name CRC, byte, bits) were read offline from the
  6B0F74C0:40DB1000 executable and named by CRC32 against its own strings.
- Read-only live, 2026-12-13: every roster record holds a pointer at +0x70 to
  its own 0x3C-byte entry (56 face bytes, then a u32 that is 0 or 1). All
  5,670 pointers were distinct and lay in one contiguous 0x3C-stride array.
- Slider scale: Roster Creator stores slider k (0-20) as floor(k * 12.75).
  Upper Nose Width 15 = 191 was confirmed in-game and survived a save and
  reload. Across 5,664 live faces, 34 more sliders show the same 21-step grid
  far above chance (SLIDER_FIELDS). BrowProminence and the teeth fields do
  not, so they stay raw stored bytes.

New builds: FACE_BUILD_POINTERS is pinned for 6B0F74C0. Other builds are
registered only from saved automatic evidence (register_face_build): the
descriptor table found by name CRC, the pointer array validated, and values
matching the last supported build (see GameConnection._adapt_native).

Writes: the 35 slider fields are writable for all users on face builds (user
decision, 2026-12-13). Evidence: a written Upper Nose Width showed in game, and
after a roster save and restart the whole 56-byte entry came back byte-exact
in a new allocation, so a save keeps every face byte. The 9 raw-byte fields
(unverified scale) are writable only with GameConnection.face_research_writes.
Preset IDs and ExpressionRigIndex are unverified enums: read only.
"""

import math
import struct
import zlib

from .roster import RosterError


FACE_BUILD_POINTERS = {'6b0f74c0:40db1000': 0x70}
_PINNED_FACE_BUILDS = frozenset(FACE_BUILD_POINTERS)
FACE_POINTER = 0x70
FACE_ENTRY = 0x3C
FACE_BYTES = 56
# Largest array seen live was ~11,336 entries; allow headroom, never more.
FACE_ARRAY_LIMIT = 12000
# Descriptor type CRC shared by all 56 face-sculpt entries (40-byte entries).
FACE_DESCRIPTOR_TYPE = 0x0E2AF381

# (name, byte, bits). Order and offsets from the executable's descriptor table.
FACE_FIELDS = tuple((name, index, 8) for index, name in enumerate((
    'HeadPreset', 'SkullPreset', 'SkullWidth', 'SkullHeight', 'EarPreset', 'LowerEarAngle',
    'UpperEarAngle', 'EarRotation', 'EarScale', 'BrowPreset', 'BrowProminence', 'TempleWidth',
    'EyebrowsDistance', 'BrowPosition', 'EyesPreset', 'EyesSize', 'EyesDistance', 'EyesAngle',
    'UpperEyelidsPosition', 'UpperEyelidsCreasePosition', 'LowerEyelidsPosition', 'NosePreset',
    'UpperNoseWidth', 'LowerNoseWidth', 'NosePosition', 'UpperNoseProminence',
    'MiddleNoseProminence', 'LowerNoseProminence', 'CheekPreset', 'UpperCheekWidth',
    'MiddleCheekWidth', 'MouthPreset', 'MouthWidth', 'UpperLipThickness', 'UpperLipProminence',
    'UpperLipDentPosition', 'LowerLipThickness', 'LowerLipProminence', 'ChinPreset', 'ChinDimple',
    'ChinProminence', 'FrontChinWidth', 'RearChinWidth', 'ChinPosition', 'Teeth_lowerPreset',
    'LowerTeethAngle', 'LowerTeethLength', 'LowerTeethScale', 'LowerTeethGap', 'Teeth_upperPreset',
    'UpperTeethAngle', 'UpperTeethScale', 'UpperTeethLength', 'UpperTeethGap', 'HeadWidth'))) + (
    ('ExpressionRigIndex', 55, 4),)
FACE_LAYOUT = {name: (index, bits) for name, index, bits in FACE_FIELDS}
# Bit position within the byte. ExpressionRigIndex is bits 3-6 of byte 55
# (descriptor: word 0x34, shift 27); bits 0-2 belong to a separate 3-bit field
# of another type, and bit 7 is unused.
FACE_SHIFTS = {'ExpressionRigIndex': 3}
FACE_READ_ONLY = frozenset(name for name, _, _ in FACE_FIELDS
                           if name.endswith('Preset') or name == 'ExpressionRigIndex')
FACE_WRITABLE = tuple(name for name, _, _ in FACE_FIELDS if name not in FACE_READ_ONLY)
FACE_CATEGORY = 'face'

SLIDER_STEPS = 20
SLIDER_STEP = 12.75  # 255 / 20
# Live grid evidence, 6B0F74C0, 5,664 faces, values other than 0/127/255:
# share on the 18 interior grid bytes vs 7.1% by chance (z >= 4 for each).
SLIDER_FIELDS = frozenset({
    'SkullWidth', 'SkullHeight', 'LowerEarAngle', 'UpperEarAngle', 'EarRotation', 'EarScale',
    'TempleWidth', 'EyebrowsDistance', 'BrowPosition', 'EyesSize', 'EyesDistance', 'EyesAngle',
    'UpperEyelidsPosition', 'UpperEyelidsCreasePosition', 'LowerEyelidsPosition', 'UpperNoseWidth',
    'LowerNoseWidth', 'NosePosition', 'UpperNoseProminence', 'MiddleNoseProminence',
    'LowerNoseProminence', 'UpperCheekWidth', 'MiddleCheekWidth', 'MouthWidth', 'UpperLipThickness',
    'UpperLipProminence', 'UpperLipDentPosition', 'LowerLipThickness', 'LowerLipProminence',
    'ChinDimple', 'ChinProminence', 'FrontChinWidth', 'RearChinWidth', 'ChinPosition', 'HeadWidth'})
RAW_FIELDS = frozenset(FACE_WRITABLE) - SLIDER_FIELDS
_SLIDER_BYTES = {math.floor(k * SLIDER_STEP): k for k in range(SLIDER_STEPS + 1)}


def is_face_field(category, name):
    return category == FACE_CATEGORY and name in FACE_LAYOUT


def face_supported(build):
    return isinstance(build, str) and build.casefold() in FACE_BUILD_POINTERS


def face_pointer_offset(build):
    return FACE_BUILD_POINTERS.get(build.casefold()) if isinstance(build, str) else None


def register_face_build(build, pointer_offset):
    """Enable reads on a build from saved, validated automatic evidence."""
    if (type(pointer_offset) is not int or not 0 <= pointer_offset <= 0x4F8 - 8 or pointer_offset % 8 or
            not isinstance(build, str)):
        raise RosterError('Invalid face evidence.')
    FACE_BUILD_POINTERS[build.casefold()] = pointer_offset


def unregister_face_build(build):
    if isinstance(build, str) and build.casefold() not in _PINNED_FACE_BUILDS:
        FACE_BUILD_POINTERS.pop(build.casefold(), None)


def slider_value(raw_byte):
    """Stored byte -> 0-20 slider. Grid bytes give whole steps; bytes the
    editor did not write (scanned faces) give the nearest tenth."""
    if raw_byte in _SLIDER_BYTES:
        return _SLIDER_BYTES[raw_byte]
    return round(raw_byte / SLIDER_STEP, 1)


def valid_entry(raw):
    """Structural check of one entry: the trailing u32 is 0 or 1 and byte 55's
    unused top bit is clear. Anything else is not a recognized face."""
    return (len(raw) == FACE_ENTRY and int.from_bytes(raw[FACE_BYTES:], 'little') in (0, 1)
            and not raw[55] & 0x80)


def decode_face(raw):
    """Editor values: 0-20 sliders where the scale is evidenced, else raw bytes."""
    if not valid_entry(raw):
        return {}
    values = {}
    for name, index, bits in FACE_FIELDS:
        value = (raw[index] >> FACE_SHIFTS.get(name, 0)) & ((1 << bits) - 1)
        values[name] = slider_value(value) if name in SLIDER_FIELDS else value
    return values


def encode_face(before, values):
    """Change only the requested bytes; every other byte is preserved.

    Slider fields take whole steps 0-20 (stored as floor(step * 12.75)); the
    remaining writable fields take raw bytes 0-255.
    """
    if not valid_entry(before):
        raise RosterError('Face values are not recognized; reload the roster.')
    raw = bytearray(before)
    for name, value in values.items():
        if name not in FACE_LAYOUT:
            raise RosterError(f'{name}: unknown face field.')
        if name in FACE_READ_ONLY:
            raise RosterError(f'{name}: preset IDs are not verified; read only.')
        if name in SLIDER_FIELDS:
            if type(value) is not int or not 0 <= value <= SLIDER_STEPS:
                raise RosterError(f'{name}: enter a whole slider value from 0 to {SLIDER_STEPS}.')
            raw[FACE_LAYOUT[name][0]] = math.floor(value * SLIDER_STEP)
        else:
            if type(value) is not int or not 0 <= value <= 255:
                raise RosterError(f'{name}: enter a whole number from 0 to 255.')
            raw[FACE_LAYOUT[name][0]] = value
    return bytes(raw)


def face_pointer(record, offset=FACE_POINTER):
    return int.from_bytes(record[offset:offset + 8], 'little')


def validate_face_array(pointers, table_base, table_end):
    """Fail closed unless every player owns a distinct entry of one array.

    pointers maps player identity -> face pointer. Returns the array start.
    """
    values = list(pointers.values())
    if not values or any(not 0x10000 <= p <= 0x7FFFFFFFFFFF - FACE_ENTRY for p in values):
        raise RosterError('Invalid face pointer.')
    if len(set(values)) != len(values):
        raise RosterError('Face entries are shared between players; editing is disabled.')
    start = min(values)
    if (any((p - start) % FACE_ENTRY for p in values) or
            max(values) - start >= FACE_ARRAY_LIMIT * FACE_ENTRY):
        raise RosterError('Face pointers do not form one recognized array.')
    if start < table_end and table_base < max(values) + FACE_ENTRY:
        raise RosterError('Face entries overlap player records; editing is disabled.')
    return start


def find_face_pointer_offset(records, table_base, table_end, stride=0x4F8):
    """The one 8-aligned record offset whose pointers form a valid face array.

    records maps identity -> record bytes. Returns None unless exactly one
    offset validates; used only to collect evidence on a new build.
    """
    found = []
    for offset in range(0, stride - 7, 8):
        try:
            validate_face_array({i: face_pointer(r, offset) for i, r in records.items()}, table_base, table_end)
        except RosterError:
            continue
        found.append(offset)
    return found[0] if len(found) == 1 else None


def find_face_descriptors(blob, base_rva=0):
    """Locate the 56 face descriptors in module data by name CRC and entry shape.

    Each 40-byte entry: name CRC32, a type word, u32 word offset, size 4, then
    00 <bits> <shift> 24 and u32 1. On disk the type word is the type CRC
    FACE_DESCRIPTOR_TYPE; the running game replaces it with a runtime value,
    so only its consistency across all 56 entries is required. Returns the RVA
    of the first entry only if every field is found once at its expected byte
    and width, within one table; else None.
    """
    positions, types = [], set()
    for name, index, bits in FACE_FIELDS:
        needle = struct.pack('<I', zlib.crc32(name.encode()) & 0xFFFFFFFF)
        hits, at = [], blob.find(needle)
        while at != -1:
            if at % 4 == 0 and at + 24 <= len(blob):
                kind, word, size, zero, width, shift, tag, one = struct.unpack_from('<IIIBBBBI', blob, at + 4)
                if size == 4 and zero == 0 and tag == 0x24 and one == 1:
                    hits.append((at, kind, word + shift // 8, width, shift % 8))
            at = blob.find(needle, at + 1)
        if len(hits) != 1 or hits[0][2:] != (index, bits, FACE_SHIFTS.get(name, 0)):
            return None
        positions.append(hits[0][0])
        types.add(hits[0][1])
    if len(types) != 1 or positions != sorted(positions) or positions[-1] - positions[0] >= 0x1000:
        return None
    return base_rva + positions[0]


def snapshot_face(process, profile, record, player_address):
    """Read a player's face entry twice around a recheck of its owner record."""
    offset = face_pointer_offset(process.build)
    if offset is None or profile.stride != 0x4F8 or len(record) != profile.stride:
        raise RosterError('Face editing is not mapped for this build or player layout.')
    pointer = face_pointer(record, offset)
    if not 0x10000 <= pointer <= 0x7FFFFFFFFFFF - FACE_ENTRY:
        raise RosterError('Invalid face pointer.')
    raw = process.read(pointer, FACE_ENTRY)
    fresh = process.read(player_address, profile.stride)
    if (not valid_entry(raw) or fresh[:0x58] != record[:0x58] or
            fresh[offset:offset + 8] != record[offset:offset + 8] or
            process.read(pointer, FACE_ENTRY) != raw):
        raise RosterError('Face values changed or are not recognized. Reload the roster.')
    return {'pointer': pointer, 'data': raw}


FACE_GROUPS = (('Head', ('Head', 'Skull', 'Temple')), ('Ears', ('Ear',)), ('Brows', ('Brow', 'Eyebrows')),
               ('Eyes', ('Eye',)), ('Nose', ('Nose',)), ('Cheeks', ('Cheek',)), ('Mouth', ('Mouth', 'Lip')),
               ('Chin', ('Chin',)), ('Teeth', ('Teeth',)), ('Expression', ('Expression',)))


def face_group(name):
    for group, needles in FACE_GROUPS:
        if any(needle in name for needle in needles):
            return group
    return 'Other'


def face_label(name):
    label = ''.join(f' {c}' if c.isupper() and i else c for i, c in enumerate(name.replace('_', ' ')))
    return ' '.join(label.split()).replace('Teeth lower', 'Lower Teeth').replace('Teeth upper', 'Upper Teeth')


def face_schema():
    """UI schema for the face category.

    Slider fields use the in-game 0-20 scale; the rest are raw stored bytes.
    Write availability comes from the live connection's writable_fields: the
    sliders on face builds, plus the raw fields only with research writes.
    """
    result = []
    for name, _, bits in FACE_FIELDS:
        slider = name in SLIDER_FIELDS
        entry = {'name': name, 'label': f'{face_label(name)} (raw)' if name in RAW_FIELDS else face_label(name),
                 'kind': 'bits', 'bits': bits, 'writable': name in FACE_WRITABLE,
                 'readOnly': name in FACE_READ_ONLY, 'linkedFace': True, 'ui_group': face_group(name),
                 'faceScale': 'slider' if slider else 'raw',
                 'minimum': 0, 'maximum': SLIDER_STEPS if slider else (1 << bits) - 1}
        if name in FACE_READ_ONLY:
            entry['readOnlyReason'] = 'Preset and rig IDs are not verified; read only.'
        elif not slider:
            entry['readOnlyReason'] = 'Stored byte; the in-game slider scale for this field is not verified.'
            entry['researchOnly'] = True
        result.append(entry)
    return result
