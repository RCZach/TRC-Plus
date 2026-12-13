"""Extract explicit animation enums from an on-disk executable, without process access.

Outputs evidence for review; does not access a process or install the catalog.
Usage: python scripts/extract_animation_enums.py NBA2K27.exe output.json
"""

import argparse
import hashlib
import json
import mmap
import re
import struct
import zlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / 'src'))


def extract(data):
    pe = struct.unpack_from('<I', data, 0x3C)[0]
    if data[:2] != b'MZ' or data[pe:pe + 4] != b'PE\0\0':
        raise ValueError('Expected a PE executable.')
    build = f'{struct.unpack_from("<I", data, pe + 8)[0]:08X}:{struct.unpack_from("<I", data, pe + 0x50)[0]:X}'
    results = []
    for match in re.finditer(rb'\x00(SIG_[A-Z0-9_]+|PLAYERDATA_DUNK_PACKAGE)\x00', data):
        position, names = match.end(), []
        while len(names) < 2000:
            end = data.find(b'\0', position, position + 180)
            if end < 0:
                break
            name, position = data[position:end], end + 1
            if not name:
                continue
            if name.startswith((b'SIG_', b'PLAYERDATA_')) or not re.fullmatch(rb'[A-Za-z0-9_]+', name):
                break
            names.append(name)
        if len(names) < 2:
            continue
        tables, position = [], 0
        needle = struct.pack('<I', zlib.crc32(names[0]))
        while True:
            position = data.find(needle, position)
            if position < 0:
                break
            size = 12 * len(names)
            if position + size <= len(data):
                entries = [struct.unpack_from('<III', data, position + i * 12) for i in range(len(names))]
                if all(crc == zlib.crc32(name) and padding == 0
                       for name, (crc, value, padding) in zip(names, entries)):
                    tables.append({'file_offset': position,
                                   'sha256': hashlib.sha256(data[position:position + size]).hexdigest(),
                                   'values': [value for crc, value, padding in entries]})
            position += 4
        consistent = bool(tables) and all(t['values'] == tables[0]['values'] for t in tables)
        results.append({'enum': match.group(1).decode(), 'name_block_file_offset': match.start() + 1,
                        'name_count': len(names), 'consistent_explicit_tables': consistent,
                        'tables': tables,
                        'entries': [{'symbol': name.decode(), 'value': value}
                                    for name, value in zip(names, tables[0]['values'])] if consistent else []})
    return {'build': build, 'source': 'on-disk PE; no running-process access',
            'write_authorized': False, 'enums': results}


from trace_app.animation_extract import extract_registered  # noqa: E402  (re-exported for tests)


def add_glossary_labels(catalog, glossary, source):
    """Join English labels through exact full enum+symbol keys; never import IDs.

    The HQ glossary and executable can have different versions. A label is
    usable only when its exact symbolic key exists in the bound native enum.
    Conflicting labels are kept as multiple targets so resolution fails closed.
    """
    records = []

    def walk(node):
        if isinstance(node, dict):
            key, label = node.get('Anim ID'), node.get('Anim Name', {}).get('EN')
            if isinstance(key, str) and isinstance(label, str) and label.strip():
                records.append((key, label))
            for child in node.values():
                walk(child)
        elif isinstance(node, list):
            for child in node:
                walk(child)

    walk(glossary)
    for enum, entry in catalog['enums'].items():
        labels = {}
        # Retain separately documented spelling reviews when refreshing HQ
        # labels. The target must still exist in this exact native enum.
        for label, review in entry.get('label_reviews', {}).items():
            symbol = review.get('symbol')
            if symbol in entry['values']:
                labels.setdefault(label, set()).add(symbol)
        prefix = enum + '_'
        for key, label in records:
            if key.startswith(prefix) and key[len(prefix):] in entry['values']:
                labels.setdefault(label, set()).add(key[len(prefix):])
        entry['labels'] = {label: sorted(symbols) for label, symbols in sorted(labels.items())}
    catalog['label_source'] = source
    return catalog


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('executable', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--profile', type=Path, default=Path(__file__).parents[1] / 'config' / 'offsets_2k27.json')
    parser.add_argument('--heuristic', action='store_true', help='Use the earlier exploratory string-block scan.')
    parser.add_argument('--glossary', type=Path, help='Optional HQ animation glossary JSON; label-to-symbol joins only.')
    parser.add_argument('--glossary-source', help='Source URL or immutable revision for the optional glossary.')
    args = parser.parse_args()
    with args.executable.open('rb') as source, mmap.mmap(source.fileno(), 0, access=mmap.ACCESS_READ) as data:
        if args.heuristic:
            result = extract(data)
        else:
            from trace_app.fields import RecordProfile
            profile = RecordProfile(json.loads(args.profile.read_text(encoding='utf-8')))
            fields = [(name, field.offset, field.bits, field.shift)
                      for (category, name), field in profile.fields.items() if category == 'signatures']
            result = extract_registered(data, fields)
            if args.glossary:
                if not args.glossary_source:
                    parser.error('--glossary-source is required with --glossary')
                result = add_glossary_labels(result, json.loads(args.glossary.read_text(encoding='utf-8')),
                                             {'url': args.glossary_source, 'role': 'labels only; IDs from native tables'})
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    if args.heuristic:
        for item in result['enums']:
            print(item['enum'], item['name_count'], 'names;', len(item['tables']), 'explicit tables;',
                  'consistent' if item['consistent_explicit_tables'] else 'unresolved')
    else:
        print(result['build'], len(result['fields']), 'bound fields;', len(result['enums']), 'registered enums')


if __name__ == '__main__':
    main()

