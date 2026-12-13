"""Offline evidence for bringing up a new NBA 2K27 executable build in TRACE.

Reads only the on-disk executable (never a process) and prints the values to
pin for the new build, with the evidence behind each one. Nothing is installed:
review the output, then edit the build tables by hand (see
docs/new-build-procedure.md).

Usage:
    python scripts/port_build.py "D:\\...\\NBA2K27.exe" [--previous 6AFF76E7:42B86000]

Steps:
  1. Build fingerprint (TIMESTAMP:SIZEOFIMAGE).
  2. Roster root candidates: .data globals dereferenced at +0xA8 (ranked).
  3. Team/staff reflection descriptors and POE table: uniform RVA delta.
  4. Team setter code proofs: unique displacement-masked match of the
     6AD2E48C audit bytes (data/diagnostics/*-code-audit.json).
  5. TEAMDATA::SetLineupPlayerByIndex: the only code referencing its name
     string, bounded by .pdata, with its cmp r8d, 0x14 bound.
  6. Dispatch tables: same-position RIP-relative lea; table-relative entries
     rebased to the previous build must reproduce its pinned digests.
  7. Animation catalog: scripts/extract_animation_enums.py output compared
     with config/signature_values_2k27.json.
  8. Body wingspan model: each 6AD2E48C proof function (local audits
     data/diagnostics/body-*-functions.json) by the same masked match; its
     RIP-relative operands give the model constants and model global.

Needs capstone (pip install capstone, or data/diagnostics/analysis_libs).
"""

import argparse
import collections
import hashlib
import json
import mmap
import re
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
sys.path.insert(0, str(ROOT / 'data' / 'diagnostics' / 'analysis_libs'))

import capstone  # noqa: E402
from capstone import x86  # noqa: E402

from trace_app import player_body as pb  # noqa: E402
from trace_app import team_sections as ts  # noqa: E402

AUDITS = ('data/diagnostics/team-setter-code-audit.json', 'data/diagnostics/named-setter-code-audit.json')
LINEUP = 'TEAMDATA::SetLineupPlayerByIndex'


class Image:
    def __init__(self, path):
        self.file = open(path, 'rb')
        self.map = mmap.mmap(self.file.fileno(), 0, access=mmap.ACCESS_READ)
        m = self.map
        pe = struct.unpack_from('<I', m, 0x3C)[0]
        count = struct.unpack_from('<H', m, pe + 6)[0]
        optional = struct.unpack_from('<H', m, pe + 20)[0]
        self.build = f'{struct.unpack_from("<I", m, pe + 8)[0]:08X}:{struct.unpack_from("<I", m, pe + 0x50)[0]:X}'
        self.sections = {}
        for i in range(count):
            name, vsize, va, rsize, raw = struct.unpack_from('<8sIIII', m, pe + 24 + optional + i * 40)
            self.sections[name.rstrip(b'\0').decode()] = (va, vsize, raw, rsize)

    def read(self, rva, size):
        for va, vsize, raw, rsize in self.sections.values():
            if va <= rva < va + rsize:
                return self.map[raw + rva - va:raw + rva - va + size]
        return b''

    def to_rva(self, offset):
        for va, vsize, raw, rsize in self.sections.values():
            if raw <= offset < raw + rsize:
                return va + offset - raw
        return None

    def section(self, name):
        va, vsize, raw, rsize = self.sections[name]
        return va, self.map[raw:raw + rsize]


def roster_roots(image):
    data_va, data_vsize = image.sections['.data'][:2]
    text_va, text = image.section('.text')
    counts = collections.Counter()
    for match in re.finditer(rb'[\x48\x4c]\x8b[\x05\x0d\x15\x1d\x25\x2d\x35\x3d]', text):
        i = match.start()
        target = text_va + i + 7 + struct.unpack_from('<i', text, i + 3)[0]
        if not data_va <= target < data_va + data_vsize:
            continue
        register = ((text[i + 2] >> 3) & 7) | (8 if text[i] & 4 else 0)
        window = text[i + 7:i + 40]
        for j in range(len(window) - 6):
            rex, modrm = window[j], window[j + 2]
            if rex not in (0x48, 0x49, 0x4C, 0x4D) or window[j + 1] != 0x8B or modrm >> 6 != 2 or modrm & 7 == 4:
                continue
            if (modrm & 7) | (8 if rex & 1 else 0) == register and struct.unpack_from('<i', window, j + 3)[0] == 0xA8:
                counts[target] += 1
                break
    return counts.most_common(5)


def property_delta(image):
    first = bytes.fromhex(ts.PROPERTY_PROOFS['FirstName'][1])
    results = []
    offset = image.map.find(first)
    while offset >= 0:
        delta = image.to_rva(offset) - ts.PROPERTY_PROOFS['FirstName'][0]
        bad = []
        for name, (rva, encoded) in ts.PROPERTY_PROOFS.items():
            expected, raw = bytes.fromhex(encoded), image.read(rva + delta, len(bytes.fromhex(encoded)))
            loose = name in ts.COACH_PROPERTY_NAMES or name in ts.COACH_DIAGNOSTIC_PROPERTIES
            if not ((raw[:4] == expected[:4] and raw[8:] == expected[8:]) if loose else raw == expected):
                bad.append(name)
        poe = hashlib.sha256(image.read(ts.POE_TABLE_RVA + delta, 12 * len(ts.POE_LABELS))).hexdigest()
        results.append({'delta': hex(delta), 'mismatched': bad, 'poe_table': poe == ts.POE_TABLE_HASH})
        offset = image.map.find(first, offset + 1)
    return results


def audit_instructions():
    instructions = {}

    def walk(node):
        if isinstance(node, dict):
            if isinstance(node.get('rva'), str) and isinstance(node.get('bytes'), str):
                instructions[int(node['rva'], 16)] = bytes.fromhex(node['bytes'])
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)
    for path in AUDITS:
        walk(json.loads((ROOT / path).read_text(encoding='utf-8')))
    return instructions


def masked_match(image, disassembler, old, rva):
    """Unique .text match of old code with RIP and branch displacements masked."""
    text_va, text = image.section('.text')
    keep, rip_operands = [True] * len(old), []
    for ins in disassembler.disasm(old, rva):
        start = ins.address - rva
        rip = any(op.type == x86.X86_OP_MEM and op.mem.base == x86.X86_REG_RIP for op in ins.operands)
        branch = ins.group(capstone.CS_GRP_JUMP) or ins.group(capstone.CS_GRP_CALL)
        if rip and ins.disp_offset:
            keep[start + ins.disp_offset:start + ins.disp_offset + ins.disp_size] = [False] * ins.disp_size
            rip_operands.append((start, ins.size, ins.disp_offset, ins.address + ins.size + ins.disp))
        if branch and ins.imm_offset and any(op.type == x86.X86_OP_IMM for op in ins.operands):
            keep[start + ins.imm_offset:start + ins.imm_offset + ins.imm_size] = [False] * ins.imm_size
    pattern = b''.join(re.escape(bytes([b])) if k else b'.' for b, k in zip(old, keep))
    hits = [m.start() for m in re.finditer(pattern, text, re.S)]
    return [text_va + hit for hit in hits], rip_operands


def body_proofs(image, disassembler):
    import ast
    instructions = {}

    def walk(node):
        if isinstance(node, dict):
            if isinstance(node.get('rva'), str) and isinstance(node.get('bytes'), str):
                instructions[int(node['rva'], 16)] = bytes.fromhex(node['bytes'])
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)
        elif isinstance(node, str) and node.startswith("[{'rva'"):
            walk(ast.literal_eval(node))
    for path in ('data/diagnostics/body-compute-functions.json', 'data/diagnostics/body-static-functions.json'):
        walk(json.loads((ROOT / path).read_text(encoding='utf-8')))
    code, targets = {}, collections.defaultdict(set)
    for rva, (size, digest) in pb.MODEL_CODE_HASHES.items():
        old, cursor = bytearray(), rva
        while cursor < rva + size and cursor in instructions:
            old += instructions[cursor]
            cursor += len(instructions[cursor])
        old = bytes(old[:size])
        if hashlib.sha256(old).hexdigest() != digest:
            return {'error': f'audit bytes for {rva:#x} missing or do not match the 6AD2E48C digest'}
        hits, operands = masked_match(image, disassembler, old, rva)
        if len(hits) != 1:
            return {'error': f'{rva:#x}: {len(hits)} masked matches (need exactly 1)'}
        new = image.read(hits[0], size)
        code[hex(hits[0])] = [hex(size), hashlib.sha256(new).hexdigest()]
        for start, length, offset, target in operands:
            targets[target].add(hits[0] + start + length + struct.unpack_from('<i', new, start + offset)[0])
    constants = {}
    for rva, expected in pb.MODEL_CONSTANTS.items():
        found = targets.get(rva, set())
        if len(found) != 1 or image.read(next(iter(found)), 4).hex() != expected:
            return {'error': f'constant {rva:#x} not uniquely relocated with identical bytes'}
        constants[hex(next(iter(found)))] = expected
    model = targets.get(pb.BODY_MODEL_RVA, set())
    if len(model) != 1:
        return {'error': 'model global not uniquely relocated'}
    return {'model_rva': hex(next(iter(model))), 'code': code, 'constants': constants}


def code_proofs(image, disassembler):
    instructions = audit_instructions()
    text_va, text = image.section('.text')
    found = {}
    for name, (rva, size, digest) in ts.CODE_PROOFS.items():
        if name == LINEUP:
            continue  # Recompiled since 6AD2E48C; see lineup_proof.
        old, cursor = bytearray(), rva
        while cursor < rva + size and cursor in instructions:
            old += instructions[cursor]
            cursor += len(instructions[cursor])
        old = bytes(old[:size])
        if hashlib.sha256(old).hexdigest() != digest:
            found[name] = 'audit bytes missing or do not match the 6AD2E48C digest'
            continue
        keep = [True] * size
        for ins in disassembler.disasm(old, rva):
            start = ins.address - rva
            rip = any(op.type == x86.X86_OP_MEM and op.mem.base == x86.X86_REG_RIP for op in ins.operands)
            branch = ins.group(capstone.CS_GRP_JUMP) or ins.group(capstone.CS_GRP_CALL)
            if rip and ins.disp_offset:
                keep[start + ins.disp_offset:start + ins.disp_offset + ins.disp_size] = [False] * ins.disp_size
            if branch and ins.imm_offset and any(op.type == x86.X86_OP_IMM for op in ins.operands):
                keep[start + ins.imm_offset:start + ins.imm_offset + ins.imm_size] = [False] * ins.imm_size
        pattern = b''.join(re.escape(bytes([b])) if k else b'.' for b, k in zip(old, keep))
        hits = [m.start() for m in re.finditer(pattern, text, re.S)]
        found[name] = ([text_va + hits[0], size, hashlib.sha256(text[hits[0]:hits[0] + size]).hexdigest()]
                       if len(hits) == 1 else f'{len(hits)} masked matches (need exactly 1)')
    return found


def lineup_proof(image, disassembler):
    text_va, text = image.section('.text')
    needle = b'\0' + LINEUP.encode() + b'\0'
    strings, offset = [], image.map.find(needle)
    while offset >= 0:
        strings.append(image.to_rva(offset + 1))
        offset = image.map.find(needle, offset + 1)
    refs = [text_va + m.start() for m in re.finditer(rb'[\x48\x4c]\x8d[\x05\x0d\x15\x1d\x25\x2d\x35\x3d]', text)
            if text_va + m.start() + 7 + struct.unpack_from('<i', text, m.start() + 3)[0] in strings]
    pdata_va, pdata = image.section('.pdata')
    results = []
    for ref in refs:
        for j in range(0, len(pdata) - 11, 12):
            begin, end, _ = struct.unpack_from('<III', pdata, j)
            if begin <= ref < end:
                code = text[begin - text_va:end - text_va]
                bound = any(i.mnemonic == 'cmp' and i.op_str == 'r8d, 0x14' for i in disassembler.disasm(code, begin))
                results.append({'rva': begin, 'size': end - begin, 'sha256': hashlib.sha256(code).hexdigest(),
                                'ref_offset': hex(ref - begin), 'cmp_r8d_0x14': bound})
                break
    return results


def dispatch_proofs(image, disassembler, previous, code):
    old_code = ts.BUILD_CODE_PROOFS[previous]
    found = {}
    for key, (old_table, size, digest) in ts.BUILD_DISPATCH_PROOFS[previous].items():
        function = key.rsplit(':', 1)[0]
        if not isinstance(code.get(function), list):
            found[key] = 'function not relocated'
            continue
        start, length, _ = code[function]
        matches = []
        for ins in disassembler.disasm(image.read(start, length), start):
            for op in ins.operands:
                if ins.mnemonic != 'lea' or op.type != x86.X86_OP_MEM or op.mem.base != x86.X86_REG_RIP:
                    continue
                table = ins.address + ins.size + op.mem.disp
                raw = image.read(table, size)
                if len(raw) != size:
                    continue
                entries = struct.unpack(f'<{size // 4}i', raw)
                rebased = struct.pack(f'<{size // 4}I', *[
                    (table + e - start + old_code[function][0] - old_table) & 0xFFFFFFFF for e in entries])
                if hashlib.sha256(rebased).hexdigest() == digest:
                    matches.append([table, size, hashlib.sha256(raw).hexdigest()])
        found[key] = matches[0] if len(matches) == 1 else f'{len(matches)} rebased matches (need exactly 1)'
    return found


def animation_catalog(path):
    import subprocess
    import tempfile
    with tempfile.TemporaryDirectory() as folder:
        output = Path(folder) / 'animation.json'
        subprocess.run([sys.executable, str(ROOT / 'scripts' / 'extract_animation_enums.py'), path, str(output)],
                       check=True, capture_output=True)
        new = json.loads(output.read_text(encoding='utf-8'))
    shipped = json.loads((ROOT / 'config' / 'signature_values_2k27.json').read_text(encoding='utf-8'))
    enums = {k: v['values'] for k, v in new['enums'].items()} == {k: v['values'] for k, v in shipped['enums'].items()}
    fields = ({k: (v['enum'], v['layout']) for k, v in new['fields'].items()} ==
              {k: (v['enum'], v['layout']) for k, v in shipped['fields'].items()})
    primitives = ({k: v['layout'] for k, v in new['primitives'].items()} ==
                  {k: v['layout'] for k, v in shipped['primitives'].items()})
    return {'enums_identical': enums, 'field_layouts_identical': fields, 'primitives_identical': primitives}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('executable')
    parser.add_argument('--previous', help='Previously supported build to rebase dispatch tables from '
                        '(default: the newest build in team_sections.BUILD_DISPATCH_PROOFS).')
    args = parser.parse_args()
    image = Image(args.executable)
    previous = (args.previous or list(ts.BUILD_DISPATCH_PROOFS)[-1]).casefold()
    disassembler = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
    disassembler.detail = True
    report = {'build': image.build, 'previous_build': previous}
    report['roster_root_candidates'] = [[hex(rva), n] for rva, n in roster_roots(image)]
    report['property_delta'] = property_delta(image)
    code = code_proofs(image, disassembler)
    lineup = lineup_proof(image, disassembler)
    report['code_proofs'] = code
    report['lineup_candidates'] = lineup
    report['dispatch_proofs'] = dispatch_proofs(image, disassembler, previous, code)
    report['animation_catalog'] = animation_catalog(args.executable)
    report['body_proofs'] = body_proofs(image, disassembler)
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
