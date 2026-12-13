"""Exact-build reads and encoding for the separately allocated Body structure.

These are deliberately outside RecordProfile: offsets here are relative to a
validated runtime pointer, never offsets within the main player record.
"""

import math
import struct
import hashlib

from .roster import RosterError


BODY_BUILD = '6ad2e48c:36532000'
BODY_POINTER = 0x78
BODY_SIZE = 0x1C
BODY_MODEL_RVA = 0xBB9BE20
MODEL_CODE_HASHES = {
    0x7BAAD0: (0x1B5, 'fd3dbdf9b9b22e3dca104b0c6bee58d6d2614b1a39c71020123b4139746ece57'),
    0x3D1DB90: (0x37E, 'ae9de2977127ee9a8b6251970d043f707ee440686138b7d3d498350a78ee3d8b'),
    0x2E24B30: (0xD3, '592d0c3635fae15354fa04853ba86aa1cb6f1cd8043c09720fb91a52339c174a'),
}
MODEL_CONSTANTS = {0x5D0E560: '0ad7233c', 0x5D0DAC8: '0000c842',
                   0x5D00440: '0000003f', 0x5D00398: '0000803f', 0x5D00434: 'ffffff7f'}
# 6B0F74C0:40DB1000 (2026-12-13, user-requested). Located offline in the
# executable: each 6AD2E48C proof function (bytes from the saved audit, which
# reproduce the pinned digests) has exactly one match in the new .text with
# only RIP-relative and branch displacements masked. Following the same
# RIP-relative operands gives every model constant, byte-identical, and the
# model global that the wingspan setter loads. That global is also one of only
# two .data pointers whose target has the 22-bone parent table. Each hash pins
# the new build's own bytes. Live check: see docs/architecture.md.
BODY_PROOFS = {
    BODY_BUILD: (BODY_MODEL_RVA, MODEL_CODE_HASHES, MODEL_CONSTANTS),
    '6b0f74c0:40db1000': (0xBBC5760, {
        0x7BE0F0: (0x1B5, '0f2627932e9864e4e3ab34a34fb73471c3df59a85d896f17f68ec62f81a8474e'),
        0x3D349F0: (0x37E, '765131e0c7156c05b8df0d2e3022471045277de45e59a3d622617bea96b386fd'),
        0x2E34D50: (0xD3, 'e15918d426f22318dc2b47ce2f98feb6f1de43fc047ffdd09476d9bce61da4ff'),
    }, {0x5D2C560: '0ad7233c', 0x5D2BAC8: '0000c842', 0x5D1E440: '0000003f',
        0x5D1E398: '0000803f', 0x5D1E434: 'ffffff7f'}),
}
PINNED_BODY_BUILDS = frozenset(BODY_PROOFS)
# Structure of the three proof functions, in BODY_PROOFS order, derived
# offline with capstone from the pinned builds: (size, masked byte ranges for
# RIP-relative and branch displacements, RIP operands that load the model
# global or a MODEL_CONSTANTS key as (start, instruction size, displacement
# offset, role)). It holds no game code. With the bytes read from a pinned
# build's running game, it relocates the proofs on a new build without a
# disassembler (relocate_body_proofs).
BODY_CODE_SHAPE = (
    (437, ((110, 4), (117, 4), (125, 1), (132, 1), (134, 4), (141, 4), (154, 1), (156, 4), (163, 4), (178, 4), (190, 4), (244, 4), (256, 4), (279, 4), (305, 1), (326, 4), (338, 4), (366, 4), (373, 4), (380, 4), (387, 4), (392, 4), (399, 1)),
     ((106, 8, 4, 97576288), (114, 7, 3, 'model'), (138, 7, 3, 'model'), (160, 7, 3, 'model'), (186, 8, 4, 97573576))),
    (894, ((85, 4), (105, 1), (111, 4), (132, 1), (145, 1), (147, 1), (180, 1), (193, 1), (202, 4), (207, 1), (212, 4), (244, 1), (256, 1), (258, 1), (293, 4), (313, 1), (319, 4), (356, 1), (373, 1), (378, 1), (403, 1), (409, 1), (411, 4), (432, 1), (448, 1), (453, 1), (461, 4), (484, 1), (503, 1), (505, 4), (515, 4), (533, 4), (549, 1), (566, 4), (576, 1), (630, 1), (647, 1), (655, 1), (661, 4), (688, 4), (772, 4), (777, 1), (814, 4), (849, 1), (855, 1), (865, 4), (886, 1), (893, 1)),
     ((562, 8, 4, 97518488), (656, 9, 5, 97518644), (684, 8, 4, 97518656), (768, 8, 4, 97518488))),
    (211, ((57, 4), (69, 4), (86, 4), (106, 1), (128, 4), (140, 4), (168, 4), (175, 4), (182, 4), (189, 4), (194, 4), (201, 1)),
     ()),
)


def register_body_proofs(build, proofs):
    """Pin proofs that automatic adaptation relocated and validated for one build."""
    if build.casefold() not in PINNED_BODY_BUILDS:
        BODY_PROOFS[build.casefold()] = proofs


def unregister_body_proofs(build):
    if build.casefold() not in PINNED_BODY_BUILDS:
        BODY_PROOFS.pop(build.casefold(), None)


def body_code_patterns(process):
    """The running pinned build's own proof code, checked against its digests."""
    proofs = BODY_PROOFS.get(process.build.casefold())
    if not proofs:
        return None
    patterns = []
    for rva, (size, digest) in proofs[1].items():
        code = process.read(process.module_base + rva, size)
        if hashlib.sha256(code).hexdigest() != digest:
            return None
        patterns.append(code.hex())
    return patterns


def relocate_body_proofs(text_rva, text, patterns, read_constant):
    """Find each proof function by a unique masked match; follow its operands.

    read_constant(rva) returns the 4 bytes at a module RVA. Returns proofs in
    the BODY_PROOFS shape, or None unless every function, constant and the
    model global relocate uniquely with identical constant bytes.
    """
    import re
    if not patterns or len(patterns) != len(BODY_CODE_SHAPE):
        return None
    code_hashes, constants, models = {}, {}, set()
    for pattern, (size, masked, operands) in zip(patterns, BODY_CODE_SHAPE):
        old = bytes.fromhex(pattern)
        if len(old) != size:
            return None
        keep = [True] * size
        for start, length in masked:
            keep[start:start + length] = [False] * length
        regex = re.compile(b''.join(re.escape(bytes([b])) if k else b'.' for b, k in zip(old, keep)), re.S)
        hits = [match.start() for match in regex.finditer(text)]
        if len(hits) != 1:
            return None
        code = text[hits[0]:hits[0] + size]
        rva = text_rva + hits[0]
        code_hashes[rva] = (size, hashlib.sha256(code).hexdigest())
        for start, length, offset, role in operands:
            target = rva + start + length + struct.unpack_from('<i', code, start + offset)[0]
            if role == 'model':
                models.add(target)
            else:
                expected = MODEL_CONSTANTS[role]
                if constants.get(target, expected) != expected or read_constant(target) != bytes.fromhex(expected):
                    return None
                constants[target] = expected
    if len(models) != 1 or sorted(constants.values()) != sorted(MODEL_CONSTANTS.values()):
        return None
    return (models.pop(), code_hashes, constants)
MODEL_PARENTS = (-1, 0, 1, 2, 3, 4, 3, 6, 7, 8, 3, 10, 11, 12, 0, 14, 15, 16, 0, 18, 19, 20)
# Independently observed at 50 and in two distinct combined edit captures.
BODY_SCALES = {
    'Wingspan': (0x0C, 0.002),
    'Shoulder Width': (0x08, 0.002),
    'Neck Length': (0x10, 0.004),
    'Trunk Length': (0x04, 0.004),
}


def body_schema():
    return [{'name': name, 'kind': 'float' if name == 'Height' else 'bits',
             'bits': 15 if name == 'Height' else 32,
             'writable': True, 'readOnly': False, 'verified_build': BODY_BUILD,
             'also_verified_builds': sorted(build.upper() for build in BODY_PROOFS if build != BODY_BUILD),
             'linkedBody': True,
             **({'units': 'inches', 'minimum': 1, 'maximum': 129} if name == 'Height' else {'minimum': 0, 'maximum': 100})}
            for name in ('Height', *BODY_SCALES)]


def decode_body(raw):
    if len(raw) < 0x14:
        return {}
    # Height is an unsigned 16-bit count of hundredths of a centimetre.
    height = struct.unpack_from('<H', raw)[0] & 0x7FFF
    if not height:
        return {}
    values = {'Height': round(height / 254, 2)}
    for name, (offset, step) in BODY_SCALES.items():
        scale = struct.unpack_from('<f', raw, offset)[0]
        if not math.isfinite(scale):
            return {}
        slider = 50 + (scale - 1) / step
        # Reject unsupported scale values instead of clamping or inventing IDs.
        if not -0.0001 <= slider <= 100.0001 or abs(slider - round(slider)) > 0.0001:
            return {}
        values[name] = round(slider)
    return values


def read_body(process, profile, record, player_address):
    if (process.build.casefold() not in BODY_PROOFS or profile.stride != 0x4F8 or
            len(record) != profile.stride):
        return {}
    pointer_bytes = record[BODY_POINTER:BODY_POINTER + 8]
    pointer = int.from_bytes(pointer_bytes, 'little')
    if not 0x10000 <= pointer <= 0x7FFFFFFFFFFF - 0x14 or pointer % 4:
        return {}
    try:
        raw = process.read(pointer, 0x14)
        # Do not publish a readout if the player or its Body allocation changed.
        fresh = process.read(player_address, profile.stride)
        if (fresh[:0x58] != record[:0x58] or
                fresh[BODY_POINTER:BODY_POINTER + 8] != pointer_bytes or
                process.read(pointer, 0x14) != raw):
            return {}
        return decode_body(raw)
    except (RosterError, OSError):
        return {}


def body_values(process, record):
    """Read-only Body readout for evidence; no build or write implication."""
    pointer = int.from_bytes(record[BODY_POINTER:BODY_POINTER + 8], 'little')
    if not 0x10000 <= pointer <= 0x7FFFFFFFFFFF - 0x14 or pointer % 4:
        return {}
    try:
        return decode_body(process.read(pointer, 0x14))
    except (RosterError, OSError):
        return {}


def is_body_field(category, name):
    return category == 'vitals' and name in ('Height', *BODY_SCALES)


def snapshot_body(process, profile, record, player_address):
    if process.build.casefold() not in BODY_PROOFS or profile.stride != 0x4F8:
        raise RosterError('Body editing is not mapped for this player layout.')
    pointer = int.from_bytes(record[BODY_POINTER:BODY_POINTER+8], 'little')
    if not 0x10000 <= pointer <= 0x7FFFFFFFFFFF-BODY_SIZE or pointer % 4:
        raise RosterError('Invalid Body pointer.')
    raw = process.read(pointer, BODY_SIZE)
    fresh = process.read(player_address, profile.stride)
    if (not decode_body(raw) or fresh[:0x58] != record[:0x58] or
            fresh[BODY_POINTER:BODY_POINTER+8] != record[BODY_POINTER:BODY_POINTER+8] or
            process.read(pointer, BODY_SIZE) != raw):
        raise RosterError('Body values changed or are not recognized. Reload the roster.')
    return {'pointer': pointer, 'data': raw}


def f32(value):
    return struct.unpack('<f', struct.pack('<f', value))[0]


def read_body_model(process):
    """Resolve and validate the model used by the native wingspan calculation."""
    if process.build.casefold() not in BODY_PROOFS:
        raise RosterError('Body editing is not mapped for this executable build.')
    model_rva, code_hashes, constants = BODY_PROOFS[process.build.casefold()]
    for rva, (size, digest) in code_hashes.items():
        if hashlib.sha256(process.read(process.module_base + rva, size)).hexdigest() != digest:
            raise RosterError('Body calculation code does not match the verified build.')
    for rva, expected in constants.items():
        if process.read(process.module_base+rva, 4) != bytes.fromhex(expected):
            raise RosterError('Body calculation constants do not match the verified build.')
    reads = []
    def read(address, size):
        if not 0x10000 <= address <= 0x7FFFFFFFFFFF - size:
            raise RosterError('Invalid Body model address.')
        raw = process.read(address, size)
        reads.append((address, raw))
        return raw
    global_address = process.module_base + model_rva
    pointer = struct.unpack('<Q', read(global_address, 8))[0]
    header = read(pointer, 0x60)
    count = struct.unpack_from('<I', header, 0x4C)[0]
    if count != len(MODEL_PARENTS):
        raise RosterError('The loaded Body model layout is not supported.')
    def array(offset, fmt, size):
        address = struct.unpack_from('<Q', header, offset)[0]
        return struct.unpack(fmt, read(address, size))
    parents = array(8, '<22i', 88)
    positions = array(0x10, '<88f', 352)
    landmarks = array(0x28, '<14i', 56)
    groups = array(0x38, '<22i', 88)
    height, span = struct.unpack_from('<2f', header, 0x54)
    if (parents != MODEL_PARENTS or landmarks[10] != 10 or landmarks[13] != 13 or
            any(group not in range(7) for group in groups) or
            any(not math.isfinite(v) for v in (*positions, height, span)) or
            height <= 0 or span <= 0):
        raise RosterError('The loaded Body model values are not supported.')
    if any(process.read(address, len(raw)) != raw for address, raw in reads):
        raise RosterError('The Body model changed during the read.')
    fingerprint = hashlib.sha256(b''.join(struct.pack('<Q', address) + raw for address, raw in reads)).hexdigest()
    return {'parents': parents, 'positions': [positions[i:i+4] for i in range(0, 88, 4)],
            'groups': groups, 'height': height, 'span': span, 'fingerprint': fingerprint}


def body_span(raw, model):
    """Reproduce the verified native helper with float32 operation rounding.

    The validated model has one leaf at 13 and its shoulder at 10. The native
    helper uses neutral arm scale while computing the base span, then the
    forward caller multiplies the result by the stored arm scale.
    """
    if len(raw) != BODY_SIZE or not decode_body(raw):
        raise RosterError('Body values are not recognized; reload or validate them in the game.')
    scalars = [struct.unpack_from('<f', raw, o)[0] for o in (0x14, 4, 8)]
    scalars += [1.0] + [struct.unpack_from('<f', raw, o)[0] for o in (0x10, 0x18)]
    if any(not math.isfinite(v) or v <= 0 for v in scalars):
        raise RosterError('Body model scales are invalid.')
    ratio = f32(f32((int.from_bytes(raw[:2], 'little') & 0x7FFF) * f32(0.01)) / model['height'])
    arm = base_arm = 0.0
    bone = 13
    while bone != 10:
        squares = [f32(v*v) for v in model['positions'][bone]]
        length = f32(math.sqrt(f32(f32(squares[0]+squares[1]) + f32(squares[2]+squares[3]))))
        group = model['groups'][bone]
        scale = scalars[group] if group <= 5 else 1.0
        arm = f32(arm + f32(length*scale))
        base_arm = f32(base_arm + length)
        bone = model['parents'][bone]
    x = base_x = 0.0
    while bone != -1:
        group = model['groups'][bone]
        scale = scalars[group] if group <= 5 else 1.0
        x = f32(x + f32(model['positions'][bone][0]*scale))
        base_x = f32(base_x + model['positions'][bone][0])
        bone = model['parents'][bone]
    arm = f32(arm + abs(x))
    base_arm = f32(base_arm + abs(base_x))
    span = f32(f32(ratio+ratio) * f32(arm + f32(f32(model['span']*f32(0.5))-base_arm)))
    span = f32(span * struct.unpack_from('<f', raw, 0x0C)[0])
    encoded = round(f32(span*f32(100)))
    if not 1 <= encoded <= 0x7FFF:
        raise RosterError('Calculated wingspan is outside the supported game range.')
    return encoded


def encode_body(before, values, model):
    if body_span(before, model) != (int.from_bytes(before[2:4], 'little') & 0x7FFF):
        raise RosterError('Body measurements are inconsistent; validate them in the game before editing.')
    raw = bytearray(before)
    for name, value in values.items():
        if type(value) not in (int, float) or not math.isfinite(value) or int(value) != value:
            raise RosterError(f'{name}: enter a whole number.')
        value = int(value)
        if name == 'Height':
            if not 1 <= value <= 129:
                raise RosterError('Height must be from 1 to 129 whole inches.')
            height = (int.from_bytes(before[:2], 'little') & 0x8000) | value*254
            struct.pack_into('<H', raw, 0, height)
        elif name in BODY_SCALES:
            if not 0 <= value <= 100:
                raise RosterError(f'{name}: enter a whole number from 0 to 100.')
            offset, step = BODY_SCALES[name]
            struct.pack_into('<f', raw, offset, f32(1 + (value-50)*step))
        else:
            raise RosterError('Unknown Body field.')
    span = body_span(bytes(raw), model)
    struct.pack_into('<H', raw, 2, (int.from_bytes(before[2:4], 'little') & 0x8000) | span)
    return bytes(raw)
