"""Profile-driven little-endian record decoding and packed-field encoding."""

import math
import struct
from dataclasses import dataclass

from .roster import RosterError
from .trc import CATEGORIES
from .mappings import expand_profile
from .mappings import label_key, SIGNATURE_ALIASES


def number(value):
    return int(value, 0) if isinstance(value, str) else int(value)


@dataclass(frozen=True)
class Field:
    category: str
    name: str
    offset: int
    bits: int
    shift: int
    kind: str = 'bits'
    writable: bool = True
    verified_build: str | None = None
    allowed_values: tuple | None = None
    # Further builds with their own recorded evidence for this exact layout.
    also_verified_builds: tuple = ()

    def verified_for(self, build):
        if not self.verified_build:
            return True
        build = (build or '').casefold()
        return build == self.verified_build.casefold() or build in {b.casefold() for b in self.also_verified_builds}

    @property
    def size(self):
        return (self.shift + self.bits + 7) // 8

    def decode(self, record):
        raw = record[self.offset:self.offset + self.size]
        if len(raw) != self.size:
            raise RosterError(f'{self.name}: truncated record.')
        if self.kind == 'float':
            value = struct.unpack('<f', raw)[0]
            return value if math.isfinite(value) else None
        if self.kind == 'utf16':
            end = next((i for i in range(0, len(raw), 2) if raw[i:i+2] == b'\0\0'), len(raw))
            return raw[:end].decode('utf-16-le')
        value = (int.from_bytes(raw, 'little') >> self.shift) & ((1 << self.bits) - 1)
        if self.kind == 'injury_days':
            return value // 1440 if value % 1440 == 0 else None
        return value // 3 + 25 if self.category == 'attributes' else value

    def encode(self, record, value):
        if not self.writable:
            raise RosterError(f'{self.name}: this field is read only.')
        if self.kind == 'utf16':
            if not isinstance(value, str) or not value.strip() or any(ord(char) < 32 for char in value):
                raise RosterError(f'{self.name}: enter a non-empty name without control characters.')
            raw = value.encode('utf-16-le') + b'\0\0'
            if len(raw) > self.size:
                raise RosterError(f'{self.name}: name must fit in 19 UTF-16 code units.')
            record[self.offset:self.offset + len(raw)] = raw
            return
        if self.kind == 'float':
            if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
                raise RosterError(f'{self.name}: enter a positive finite number in game units.')
            try:
                record[self.offset:self.offset + self.size] = struct.pack('<f', value)
            except (OverflowError, struct.error) as error:
                raise RosterError(f'{self.name}: value cannot be represented as a game float.') from error
            return
        if type(value) is not int:
            raise RosterError(f'{self.name}: requires a numeric game ID or integer value.')
        if self.kind == 'college_reference' and (not 0x10000 <= value <= 0x7FFFFFFFFFFF or value % 8):
            raise RosterError('College / From: invalid internal catalog reference.')
        if self.allowed_values is not None and value not in self.allowed_values:
            raise RosterError(f'{self.name}: choose a supported field value.')
        minimum, maximum = (25, 99) if self.category == 'attributes' else (0, (1 << self.bits) - 1)
        if self.kind == 'injury_days':
            maximum = ((1 << self.bits) - 1) // 1440
        if self.category == 'tendencies':
            maximum = 100
        if self.category == 'badges':
            maximum = 5
        if not minimum <= value <= maximum:
            raise RosterError(f'{self.name}: game value must be from {minimum} to {maximum}.')
        encoded = value * 1440 if self.kind == 'injury_days' else (value - 25) * 3 if self.category == 'attributes' else value
        raw = int.from_bytes(record[self.offset:self.offset + self.size], 'little')
        mask = ((1 << self.bits) - 1) << self.shift
        record[self.offset:self.offset + self.size] = ((raw & ~mask) | (encoded << self.shift)).to_bytes(self.size, 'little')


# TRC lists the shorts controls under Gear; the game profile keeps them under
# Accessories. Values still resolve through the target field's own checks.
CROSS_CATEGORY_ALIASES = {
    ('gear', 'Shorts'): ('accessories', 'Shorts Items'),
    ('gear', 'Shorts Frequency'): ('accessories', 'Shorts Item Frequency'),
    ('gear', 'Shorts Home Color'): ('accessories', 'Shorts Items Home Color'),
    ('gear', 'Shorts Away Color'): ('accessories', 'Shorts Items Away Color'),
}
# TRC accessory names that differ from the profile's.
ACCESSORY_ALIASES = {
    'Arm Frequency Paired': 'Is Arm Frequency Paired',
    'Knee Frequency Paired': 'Is Knee Frequency Paired',
    'Leg Frequency Paired': 'Is Leg Frequency Paired',
}

# TRACE 1.3.1 and earlier used the wrong body part for these six bytes
# (0x45F-0x464). Four old names are also correct names for other bytes, so they
# cannot be plain aliases: a player's six values are renamed together, and only
# when a hand name, which the game does not have, shows that they are old.
OLD_DURABILITY_NAMES = {
    'Left Shoulder Durability': 'Neck Durability',
    'Right Shoulder Durability': 'Back Durability',
    'Left Elbow Durability': 'Left Shoulder Durability',
    'Right Elbow Durability': 'Right Shoulder Durability',
    'Left Hand Durability': 'Left Elbow Durability',
    'Right Hand Durability': 'Right Elbow Durability',
}
OLD_DURABILITY_MARKERS = ('Left Hand Durability', 'Right Hand Durability')


class RecordProfile:
    def __init__(self, document):
        document = expand_profile(document)
        self.document = document
        self.base = document['Base']
        self.stride = number(self.base['Player Offset Length'])
        self.pointer_offset = number(self.base['Player Base Address'])
        self.fields = {}
        self.ambiguous = set()
        for section, category in CATEGORIES.items():
            for item in document.get(section, []):
                field = Field(category, item.get('id', item.get('name')), number(item['offset']),
                              number(item.get('bits', item.get('length'))),
                              number(item.get('shift', item.get('startBit', 0))), item.get('kind', 'bits'), item.get('writable', True),
                              item.get('verified_build'), (None if item.get('allow_numeric_ids') else
                              tuple(item['options'].values()) if item.get('options') else
                              tuple(range(item.get('minimum', 0), item['maximum'] + 1)) if 'maximum' in item else None),
                              tuple(item.get('also_verified_builds', ())))
                if field.bits <= 0 or field.shift < 0 or field.offset < 0 or field.offset + field.size > self.stride:
                    raise RosterError(f'{field.name}: field is outside the player record.')
                key = (category, field.name)
                if key in self.fields or key in self.ambiguous:
                    self.ambiguous.add(key)
                    self.fields.pop(key, None)
                else:
                    self.fields[key] = field
        self.aliases = {}
        for (category, name), field in self.fields.items():
            if field.writable:
                self.aliases[category, label_key(name)] = name
                if category in ('gear', 'accessories'):
                    self.aliases[category, label_key(name.replace(' Item ', ' ').replace(' Items ', ' '))] = name
        gear_aliases = {'Shoe Home': 'Shoe Home Style', 'Shoe Away': 'Shoe Away Style',
                        'Sock Length Home': 'Socks Item Home', 'Sock Length Away': 'Socks Item Away',
                        'Shorts Preferred Type': 'Preferred Shorts Type', 'Undershirt': 'Shirts Items',
                        'Undershirt Home Color': 'Shirts Items Home Color',
                        'Undershirt Away Color': 'Shirts Items Away Color'}
        for alias, name in gear_aliases.items():
            if ('gear', name) in self.fields:
                self.aliases['gear', label_key(alias)] = name
        for alias, name in SIGNATURE_ALIASES.items():
            if ('signatures', name) in self.fields:
                self.aliases['signatures', label_key(alias)] = name
        self.aliases['accessories', label_key('Headband Logo')] = 'Headband Logo Position'
        for alias, name in ACCESSORY_ALIASES.items():
            if ('accessories', name) in self.fields:
                self.aliases['accessories', label_key(alias)] = name
        self.moves = {}
        for (source, alias), (target, name) in CROSS_CATEGORY_ALIASES.items():
            if (target, name) in self.fields:
                self.moves[source, label_key(alias)] = target
                self.aliases[target, label_key(alias)] = name
        if ('attributes', 'Miscellaneous Durability') in self.fields:
            self.aliases['attributes', label_key('Miscanellous Durability')] = 'Miscellaneous Durability'
        if ('attributes', 'Passing Vision') in self.fields:
            self.aliases['attributes', label_key('Pass Vision')] = 'Passing Vision'

    def canonical_name(self, category, name):
        return self.aliases.get((category, label_key(name)), name)

    def _rename_old_durability(self, player, conflict_warnings):
        """Move values saved under TRACE's old durability names to the right names."""
        if ('attributes', 'Neck Durability') not in self.fields:
            return
        present = {label_key(name) for name in player['attributes']}
        if not present.intersection(map(label_key, OLD_DURABILITY_MARKERS)):
            return
        old_names = {label_key(old): new for old, new in OLD_DURABILITY_NAMES.items()}
        if present.intersection(map(label_key, ('Neck Durability', 'Back Durability'))):
            # Old and corrected names together: the shared names could mean either byte.
            message = f'{player["name"]}: old and corrected durability names are mixed'
            if conflict_warnings is None:
                raise RosterError(f'{message}; load the game roster again.')
            conflict_warnings.append(f'{message}; skipped these fields; existing workspace values retained.')
            affected = set(old_names) | {label_key(new) for new in OLD_DURABILITY_NAMES.values()}
            player['attributes'] = {name: value for name, value in player['attributes'].items()
                                    if label_key(name) not in affected}
            return
        player['attributes'] = {old_names.get(label_key(name), name): value
                                for name, value in player['attributes'].items()}

    def canonical_document(self, document, *, conflict_warnings=None):
        from .roster import validate_roster
        result = validate_roster(document)
        for player in result['players']:
            self._rename_old_durability(player, conflict_warnings)
            for category in list(CATEGORIES.values()):
                for name in list(player[category]):
                    target = self.moves.get((category, label_key(name)))
                    if target:
                        # Kept under its TRC name so the target category's
                        # alias and conflict checks apply as usual.
                        player[target].setdefault(name, player[category].pop(name))
            for category in CATEGORIES.values():
                normalized, groups = {}, {}
                for name, value in player[category].items():
                    key = self.canonical_name(category, name)
                    groups.setdefault(key, []).append((name, value))
                for key, entries in groups.items():
                    value = entries[0][1]
                    if any(other != value for _, other in entries[1:]):
                        if conflict_warnings is None:
                            raise RosterError(f'{player["name"]}: conflicting values for {key}.')
                        # Import sources may skip an ambiguous field, but previews
                        # and writes keep strict canonicalization by default.
                        details = '; '.join(f'{name}={value!r}' for name, value in entries)
                        conflict_warnings.append(
                            f'{player["name"]}: conflicting source values for {key} ({details}); '
                            'skipped this field; existing workspace value retained.')
                        continue
                    normalized[key] = value
                player[category] = normalized
        return result

    def decode(self, record, build=None):
        values = {category: {} for category in CATEGORIES.values()}
        for field in self.fields.values():
            if field.kind == 'college_reference':
                continue  # References are resolved to portable labels by GameConnection.
            if not field.verified_for(build):
                continue
            value = field.decode(record)
            if field.allowed_values is not None and value not in field.allowed_values:
                continue
            # Reserved bit patterns are not valid roster values.
            maximum = {'attributes': 99, 'tendencies': 100, 'badges': 5}.get(field.category)
            if value is not None and (maximum is None or value <= maximum):
                values[field.category][field.name] = value
        return values

    def patch(self, before, player, normalize=None, build=None):
        after, changes, warnings = bytearray(before), [], []
        for category in CATEGORIES.values():
            for name, value in player.get(category, {}).items():
                field = self.fields.get((category, name))
                # Advanced definitions include caches, IDs and overlapping fields.
                if (not field or not field.writable or
                        not field.verified_for(build)):
                    if category != 'advanced' or value != (field.decode(before) if field else None):
                        warnings.append(f'{name}: no enabled memory mapping; skipped.')
                    continue
                if value == field.decode(before):
                    continue
                try:
                    if field.kind == 'college_reference' and normalize is None:
                        raise RosterError('College / From requires a validated live catalog.')
                    if normalize:
                        value = normalize(category, name, value)
                    if value == field.decode(before):
                        continue
                    field.encode(after, value)
                except RosterError as error:
                    warnings.append(str(error))
                    continue
                changes.append({'field': name, 'category': category, 'old': field.decode(before), 'value': field.decode(after)})
        return bytes(after), changes, warnings
