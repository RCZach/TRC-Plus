"""Direct game access with server-owned snapshots and reviewed write plans."""

import hashlib
import json
import os
import secrets
import struct
import time
from dataclasses import replace
from pathlib import Path

from .fields import RecordProfile, number
from .roster import RosterError, validate_roster
from .settings import DEFAULT_GAME_PATH
from .windows_memory import WindowsMemory
from .mappings import ValueCatalog
from . import signature_catalog
from . import team_support
from .team_sections import team_code_patterns
from .paths import default_values_path
from .player_summary import player_summary, read_teams
from .player_contract import contract_labels
from .player_body import (read_body, read_body_model, snapshot_body, encode_body,
                          decode_body, body_span, is_body_field, BODY_SIZE, BODY_POINTER, BODY_SCALES,
                          body_values, body_code_patterns, relocate_body_proofs, register_body_proofs,
                          unregister_body_proofs)
from .player_face import (FACE_CATEGORY, FACE_ENTRY, FACE_FIELDS, FACE_LAYOUT, FACE_WRITABLE, SLIDER_FIELDS,
                          decode_face, encode_face,
                          face_pointer, face_pointer_offset, face_supported, find_face_descriptors,
                          find_face_pointer_offset, is_face_field, register_face_build, snapshot_face,
                          unregister_face_build, valid_entry, validate_face_array)
from .player_college import (read_college, build_college_catalog, validate_college_catalog, COLLEGE_FIELD,
                             college_label, register_college_build)
from .setter_mappings import SETTER_FIELDS, SETTER_BUILD, verified_setter_fields
from .team_sections import populate_team_sections
from .team_identity import populate_team_labels
from .team_sections import COACH_FIELDS, COACH_CHOICE_FIELDS, read_coach_value
from .coaching import enable_coaching, prepare_coaching, validate_coaching_context, coaching_value
from . import build_support
from .build_support import BuildSupport


# Read-only fallback chain reported by the public NBA 2K27 player editor.
# The chain is only a candidate on other builds; _validate_roster_table must
# prove it points to this profile's player records before TRACE uses it.
COMMUNITY_ROOT_RVA = 161861320
# Build-specific roster roots for the same root -> +168 -> count/table shape.
# 6AFF76E7:42B86000: located by an offline scan of the executable for code that
# dereferences a .data global at +0xA8, then confirmed read-only on the running
# game (2026-11-29, user approved): count 5,670, table validated, first records
# Tyrese Maxey / V.J. Edgecombe / Jaylen Brown, matching earlier loads. Read only.
COMMUNITY_ROOT_RVAS = {
    '6aff76e7:42b86000': 0x9AF14E8,
    # 6B0F74C0:40DB1000 (2026-12-09): the same offline scan ranked the same three
    # .data globals first, each moved by +0x1000 (31/22/16 +0xA8 dereferences).
    # Read-only probe on the running game: 0x9AF24E8 -> count 5,670, table
    # validated, first records Tyrese Maxey / V.J. Edgecombe / Jaylen Brown.
    # 0xA47D128 and 0xB323390 did not validate. Writes: see COMMUNITY_WRITE_BUILDS.
    '6b0f74c0:40db1000': 0x9AF24E8,
}


def community_root_rva(build):
    return COMMUNITY_ROOT_RVAS.get(build.casefold(), COMMUNITY_ROOT_RVA)
COMMUNITY_ROSTER_POINTER_OFFSET = 168
# Face fields on a new build: of the 56 bytes compared with the last supported
# build, none may fail and at least this many must pass field_evidence.
FACE_MIN_PASSED = 30
COMMUNITY_PLAYER_COUNT_OFFSET = 16
COMMUNITY_PLAYER_TABLE_OFFSET = 24
# Upper bound on player slots read when the game's own count is unknown.
MAX_ROSTER_SLOTS = 6000


def record_names(record, first, last):
    """Return (first, last) when both name slots hold plausible text, else None."""
    names = []
    for offset, width in ((first, 24), (last, 20)):
        raw = record[offset:offset + width * 2]
        try:
            value = raw.decode('utf-16-le').split('\0', 1)[0].strip()
        except UnicodeDecodeError:
            return None
        if not value or len(value) > width or not any(char.isalpha() for char in value):
            return None
        if any(not char.isprintable() for char in value):
            return None
        names.append(value)
    return tuple(names)

# Exact pointer references observed on this build and rechecked after a roster
# reload, a switch to another roster, and a game restart. Field write support
# is separately limited below. Excludes references that moved into the table
# on selection or became null while the new roster remained readable.
OBSERVED_PLAYER_POINTERS = {
    '6ad2e48c:36532000': (
        0xAAE3F70, 0xAAE4430, 0xAB452B0, 0xAB45770,
        0xAB49470, 0xAB49930,
    ),
}

# Individually verified through in-game edits, confirmed screen readouts,
# or named setter masks matched against the exact running executable:
# Driving Layup 82 -> 83, Speed 77 -> 78, Driving Layup Tendency 70 -> 71.
# The packed tendency observation also preserved its neighboring bits.
OBSERVED_BUILD_WRITABLE_FIELDS = {
    '6ad2e48c:36532000': {
        ('attributes', 'Driving Layup'): (0x43C, 8, 0, 'bits'),
        ('attributes', 'Speed'): (0x453, 8, 0, 'bits'),
        ('tendencies', 'Driving Layup Tendency'): (0x471, 7, 7, 'bits'),
        ('badges', 'Rise Up'): (0x4D6, 3, 7, 'bits'),
        # Named setter masks checked against this exact running build; the
        # three in-game captures independently anchor the packed block.
        ('badges', 'Reserved'): (0x4D3, 1, 5, 'bits'),
        ('badges', 'Friendly'): (0x4D3, 1, 6, 'bits'),
        ('badges', 'Team Player'): (0x4D3, 1, 7, 'bits'),
        ('badges', 'Extremely Confident'): (0x4D4, 1, 0, 'bits'),
        ('badges', 'Keep It Real'): (0x4D4, 1, 1, 'bits'),
        ('badges', 'Pat My Back'): (0x4D4, 1, 2, 'bits'),
        ('badges', 'Expressive'): (0x4D4, 1, 3, 'bits'),
        ('badges', 'Unpredictable'): (0x4D4, 1, 4, 'bits'),
        ('badges', 'Laid Back'): (0x4D4, 1, 5, 'bits'),
        ('badges', 'Media Ringmaster'): (0x4D4, 1, 6, 'bits'),
        ('badges', 'Warm Weather Fan'): (0x4D4, 1, 7, 'bits'),
        ('badges', 'Finance Savvy'): (0x4D5, 1, 0, 'bits'),
        ('badges', 'Alpha Dog'): (0x4D5, 1, 1, 'bits'),
        ('badges', 'Enforcer'): (0x4D5, 1, 2, 'bits'),
        ('badges', 'Work Ethic'): (0x4D5, 3, 3, 'bits'),
        ('badges', 'Marketability'): (0x4D5, 3, 6, 'bits'),
        ('signatures', 'Jumpshot Base'): (0x408, 10, 0, 'bits'),
        ('vitals', 'Weight'): (0x108, 32, 0, 'float'),
        ('vitals', 'First Name'): (0x28, 320, 0, 'utf16'),
        ('vitals', 'Last Name'): (0, 320, 0, 'utf16'),
        ('vitals', 'Number'): (0x114, 7, 11, 'bits'),
        ('vitals', 'Birth Day'): (0x114, 5, 1, 'bits'),
        ('vitals', 'Birth Month'): (0x36A, 4, 12, 'bits'),
        ('vitals', 'Position'): (0x12D, 3, 0, 'bits'),
        ('vitals', 'Secondary Position'): (0x12D, 3, 3, 'bits'),
        ('vitals', 'Dominant Hand'): (0x12C, 1, 22, 'bits'),
        ('vitals', 'Dominant Dunk Hand'): (0x12C, 2, 23, 'bits'),
        ('vitals', 'Forced Non-Starter'): (0x354, 2, 26, 'bits'),
        ('vitals', 'Play Initiator'): (0x2D6, 1, 5, 'bits'),
        ('vitals', 'FIBA Team'): (0x420, 16, 16, 'bits'),
        ('vitals', 'High School'): (0x100, 16, 16, 'bits'),
        ('vitals', 'Birthplace'): (0x100, 16, 0, 'bits'),
        ('vitals', 'Play Type 1'): (0x1A8, 4, 0, 'bits'),
        ('vitals', 'Play Type 2'): (0x1A8, 4, 4, 'bits'),
        ('vitals', 'Play Type 3'): (0x1A9, 4, 0, 'bits'),
        ('vitals', 'Play Type 4'): (0x1A9, 4, 4, 'bits'),
        ('vitals', 'Birth Year'): (0x110, 12, 16, 'bits'),
        ('vitals', 'Years Pro'): (0x3E0, 5, 17, 'bits'),
        ('vitals', 'Injury 1 Duration Days'): (0x354, 20, 0, 'injury_days'),
        ('vitals', 'Injury 2 Duration Days'): (0x358, 20, 0, 'injury_days'),
        ('vitals', 'Min Potential'): (0x3FC, 7, 0, 'bits'),
        ('vitals', 'Max Potential'): (0x3FC, 7, 7, 'bits'),
        ('vitals', 'Bust Percent'): (0x3FC, 7, 21, 'bits'),
        ('vitals', 'AVG Percent'): (0x358, 7, 20, 'bits'),
        ('vitals', 'Boom Percent'): (0x3FC, 7, 14, 'bits'),
        ('vitals', 'Play for Winner'): (0x2E0, 7, 12, 'bits'),
        ('vitals', 'Financial Security'): (0x2E0, 7, 19, 'bits'),
        ('vitals', 'Loyalty'): (0x2E0, 7, 5, 'bits'),
        ('vitals', 'Peak Age'): (0x114, 6, 18, 'bits'),
        ('vitals', 'Peak End Age'): (0x114, 6, 24, 'bits'),
        ('gear', 'Shoe Home Style'): (0x184, 13, 0, 'bits'),
        ('accessories', 'Headband'): (0x1C8, 4, 22, 'bits'),
        ('hotzones', 'Under Basket'): (0x1CC, 2, 0, 'bits'),
        ('hotzones', 'Close Left'): (0x1CF, 2, 2, 'bits'),
        ('hotzones', 'Close Middle'): (0x1CC, 2, 2, 'bits'),
        ('hotzones', 'Close Right'): (0x1CF, 2, 4, 'bits'),
        ('hotzones', 'Mid-Range Left'): (0x1DC, 2, 3, 'bits'),
        ('hotzones', 'Mid-Range Left Center'): (0x1CC, 2, 4, 'bits'),
        ('hotzones', 'Mid-Range Center'): (0x1CC, 2, 6, 'bits'),
        ('hotzones', 'Mid-Range Right Center'): (0x372, 2, 3, 'bits'),
        ('hotzones', 'Mid-Range Right'): (0x37E, 2, 7, 'bits'),
        ('hotzones', 'Three Left'): (0x1D2, 2, 6, 'bits'),
        ('hotzones', 'Three Left Center'): (0x1D3, 2, 6, 'bits'),
        ('hotzones', 'Three Center'): (0x177, 2, 0, 'bits'),
        ('hotzones', 'Three Right Center'): (0x35F, 2, 5, 'bits'),
        ('hotzones', 'Three Right'): (0x1CF, 2, 0, 'bits'),
    },
}

# User-approved section compatibility after representative live observations.
# Pin the approved field layouts: later profile changes require new approval.
# These hashes describe layouts, not individual in-game verification results.
APPROVED_BUILD_SECTION_LAYOUTS = {
    '6ad2e48c:36532000': {
        # Re-approved by the user on 2026-12-29 for all three builds: Hands moved
        # from 0x470 (Reaction Time) to 0x46F. Nothing else in the section changed.
        # Re-approved by the user again the same day: six durability labels were
        # corrected (0x45F-0x464). No byte moved.
        'attributes': 'f836033b14c02a1f95abb4cb925f3e2b941a9aca10ff96d106766c63e4224b3a',
        'tendencies': '1ce733f432acde2ddbcd82833981e237d4533d7093783dad20cf4fd870ee8acd',
        'badges': '3052a6823311c2e948ae097cdb40371e469acb299af602777464a42842fd4a10',
        'signatures': '0e9d663aee7c993f5414c2144a1b3cbcb33be8fc5ded83369475dee03824e6a6',
    },
}

# 6AFF76E7:42B86000 (2026-11-29). The user edited one field per section on Aaron
# Guangdong in Roster Creator. A read-only before/after diff of his record
# changed exactly these profile layouts and no other bits; the only other
# changes were heap pointers that moved with a game restart:
# Driving Layup 25 -> 26, Driving Layup Tendency 0 -> 10, Rise Up 0 -> 1
# (Bronze), Jumpshot Base 0 -> 4, Close Left 0 -> 2 (Hot), Play Type 1 0 -> 1
# (Isolation). The user approved the same section-level compatibility as on
# 6AD2E48C for the four sections that had a confirmed representative. Writes
# use the counted community roster path, pinned by a name fingerprint.
OBSERVED_BUILD_WRITABLE_FIELDS['6aff76e7:42b86000'] = {
    ('attributes', 'Driving Layup'): (0x43C, 8, 0, 'bits'),
    ('tendencies', 'Driving Layup Tendency'): (0x471, 7, 7, 'bits'),
    ('badges', 'Rise Up'): (0x4D6, 3, 7, 'bits'),
    ('signatures', 'Jumpshot Base'): (0x408, 10, 0, 'bits'),
    ('hotzones', 'Close Left'): (0x1CF, 2, 2, 'bits'),
    ('vitals', 'Play Type 1'): (0x1A8, 4, 0, 'bits'),
    # Second capture on the same player (2026-11-30): Play Type 2 0 -> 8 (Low
    # Post), 3 0 -> 11 (Cutter), 4 0 -> 15 (3PT), Play Initiator 1 -> 0, and
    # Touches 0 -> 60 (already in the tendencies section). No other bits changed.
    ('vitals', 'Play Type 2'): (0x1A8, 4, 4, 'bits'),
    ('vitals', 'Play Type 3'): (0x1A9, 4, 0, 'bits'),
    ('vitals', 'Play Type 4'): (0x1A9, 4, 4, 'bits'),
    ('vitals', 'Play Initiator'): (0x2D6, 1, 5, 'bits'),
    # Third capture (2026-12-05, Tyrese Maxey, slot 0): Roster Creator
    # Position PG -> SF (0 -> 2) and Secondary Position SG -> None (1 -> 5),
    # both in 0x12D. POSITIONEDITED (0x1B8 bit 16) stayed 0. The only other
    # changed bytes were the game's own cached overall/offense/defense rating
    # floats (0x1AC-0x1B7), which it recomputes; Trace never writes them.
    ('vitals', 'Position'): (0x12D, 3, 0, 'bits'),
    ('vitals', 'Secondary Position'): (0x12D, 3, 3, 'bits'),
}
APPROVED_BUILD_SECTION_LAYOUTS['6aff76e7:42b86000'] = {
    section: APPROVED_BUILD_SECTION_LAYOUTS['6ad2e48c:36532000'][section]
    for section in ('attributes', 'tendencies', 'badges', 'signatures')
}
# 6B0F74C0:40DB1000 (2026-12-09). No Roster Creator capture this time: the user
# approved enabling the same fields and section layouts as 6AFF76E7 on
# readback evidence. With the same profile offsets, 1,268 of the latest player
# values Trace journaled on 6AFF76E7 (Dec 5 and earlier) read back identically
# on this build, across attributes (183), tendencies (467), badges (406),
# signatures (43), and the gated Play Types, Play Initiator, Position,
# Secondary Position and Close Left fields (169 of 180). The remainder are valid
# values consistent with later edits. Record stride, names and the counted
# roster table were validated live, and the 128-record name fingerprint still
# pins roster identity before any write.
OBSERVED_BUILD_WRITABLE_FIELDS['6b0f74c0:40db1000'] = dict(OBSERVED_BUILD_WRITABLE_FIELDS['6aff76e7:42b86000'])
# 6B0F74C0 vitals (2026-12-13, user-requested). Read-only live comparison of
# the running game with the full 6AD2E48C roster load of Nov 22, 2026, using
# build_support.field_evidence: 1,423 uniquely named players. Every vital that
# was writable on 6AD2E48C and has a record-field layout passed with kappa
# 0.88-1.0 and 69-1,407 matching non-default values, as did the name-state
# companions (NAME_STATE_BUILDS). Left read-only: Forced Non-Starter and both
# injury durations (no non-default values to compare), Height/Wingspan/body
# and College / From (native structures pinned to 6AD2E48C code).
OBSERVED_BUILD_WRITABLE_FIELDS['6b0f74c0:40db1000'].update({
    key: OBSERVED_BUILD_WRITABLE_FIELDS['6ad2e48c:36532000'][key] for key in (
        ('vitals', 'Weight'), ('vitals', 'First Name'), ('vitals', 'Last Name'),
        ('vitals', 'Number'), ('vitals', 'Birth Day'), ('vitals', 'Birth Month'),
        ('vitals', 'Birth Year'), ('vitals', 'Dominant Hand'), ('vitals', 'Dominant Dunk Hand'),
        ('vitals', 'FIBA Team'), ('vitals', 'High School'), ('vitals', 'Birthplace'),
        ('vitals', 'Years Pro'), ('vitals', 'Min Potential'), ('vitals', 'Max Potential'),
        ('vitals', 'Bust Percent'), ('vitals', 'AVG Percent'), ('vitals', 'Boom Percent'),
        ('vitals', 'Play for Winner'), ('vitals', 'Financial Security'), ('vitals', 'Loyalty'),
        ('vitals', 'Peak Age'), ('vitals', 'Peak End Age'))})
OBSERVED_BUILD_WRITABLE_FIELDS['6b0f74c0:40db1000'][('vitals', 'Skin Type')] = (476, 3, 0, 'bits')
# 6B0F74C0 record fields that 6AD2E48C enabled through hot-zone captures and
# named-setter code proofs (2026-12-13, user-requested). The same read-only
# comparison with the Nov 22 6AD2E48C load passed each of these (kappa
# 0.94-1.0, 95-1,095 matching non-default values, 1,423 players); no field
# failed. They are plain packed record fields, so record evidence stands in
# for the setter proofs on this build; value limits still come from the
# profile. Left read-only: 13 frequency fields and Headband, Headband Logo
# Position, Shirts Item Frequency and Jersey Bagginess (too little variation).
OBSERVED_BUILD_WRITABLE_FIELDS['6b0f74c0:40db1000'].update({
    ('accessories', 'Left Ankle Item Away Color'): (0x1A4, 3, 18, 'bits'),
    ('accessories', 'Left Ankle Item Home Color'): (0x1A4, 3, 15, 'bits'),
    ('accessories', 'Left Arm Item Away Color'): (0x194, 3, 14, 'bits'),
    ('accessories', 'Left Arm Item Home Color'): (0x194, 3, 11, 'bits'),
    ('accessories', 'Left Elbow Item Away Color'): (0x198, 3, 3, 'bits'),
    ('accessories', 'Left Elbow Item Home Color'): (0x198, 3, 0, 'bits'),
    ('accessories', 'Left Fingers Item Away Color'): (0x1A0, 3, 3, 'bits'),
    ('accessories', 'Left Fingers Item Home Color'): (0x1A0, 3, 0, 'bits'),
    ('accessories', 'Left Knee Item Away Color'): (0x1A4, 3, 3, 'bits'),
    ('accessories', 'Left Knee Item Home Color'): (0x1A4, 3, 0, 'bits'),
    ('accessories', 'Left Leg Item Away Color'): (0x1A0, 3, 19, 'bits'),
    ('accessories', 'Left Leg Item Home Color'): (0x1A0, 3, 16, 'bits'),
    ('accessories', 'Left Wrist Frequency'): (0x3D8, 3, 9, 'bits'),
    ('accessories', 'Left Wrist Item Away Color'): (0x198, 5, 22, 'bits'),
    ('accessories', 'Left Wrist Item Home Color'): (0x198, 5, 17, 'bits'),
    ('accessories', 'Right Ankle Item Away Color'): (0x1A4, 3, 27, 'bits'),
    ('accessories', 'Right Ankle Item Home Color'): (0x1A4, 3, 24, 'bits'),
    ('accessories', 'Right Arm Item Away Color'): (0x194, 3, 25, 'bits'),
    ('accessories', 'Right Arm Item Home Color'): (0x194, 3, 22, 'bits'),
    ('accessories', 'Right Elbow Item Away Color'): (0x19C, 3, 0, 'bits'),
    ('accessories', 'Right Elbow Item Home Color'): (0x198, 3, 10, 'bits'),
    ('accessories', 'Right Fingers Item Away Color'): (0x1A0, 3, 9, 'bits'),
    ('accessories', 'Right Fingers Item Home Color'): (0x1A0, 3, 6, 'bits'),
    ('accessories', 'Right Knee Frequency'): (0x3DC, 3, 11, 'bits'),
    ('accessories', 'Right Knee Item Away Color'): (0x1A4, 3, 9, 'bits'),
    ('accessories', 'Right Knee Item Home Color'): (0x1A4, 3, 6, 'bits'),
    ('accessories', 'Right Leg Item Away Color'): (0x1A0, 3, 29, 'bits'),
    ('accessories', 'Right Leg Item Home Color'): (0x1A0, 3, 26, 'bits'),
    ('accessories', 'Right Wrist Frequency'): (0x3D8, 3, 12, 'bits'),
    ('accessories', 'Right Wrist Item Away Color'): (0x19C, 5, 3, 'bits'),
    ('accessories', 'Right Wrist Item Home Color'): (0x198, 5, 27, 'bits'),
    ('accessories', 'Shorts Items Away Color'): (0x194, 3, 3, 'bits'),
    ('accessories', 'Shorts Items Home Color'): (0x194, 3, 0, 'bits'),
    ('gear', 'Preferred Shorts Type'): (0x3D0, 3, 8, 'bits'),
    ('gear', 'Shirts Items Away Color'): (0x370, 3, 11, 'bits'),
    ('gear', 'Shirts Items Home Color'): (0x3D0, 3, 24, 'bits'),
    ('gear', 'Shoe Away Style'): (0x184, 13, 13, 'bits'),
    ('gear', 'Shoe Home Style'): (0x184, 13, 0, 'bits'),
    ('gear', 'Shorts Length'): (0x3F4, 4, 9, 'bits'),
    ('hotzones', 'Close Middle'): (0x1CC, 2, 2, 'bits'),
    ('hotzones', 'Close Right'): (0x1CF, 2, 4, 'bits'),
    ('hotzones', 'Mid-Range Center'): (0x1CC, 2, 6, 'bits'),
    ('hotzones', 'Mid-Range Left'): (0x1DC, 2, 3, 'bits'),
    ('hotzones', 'Mid-Range Left Center'): (0x1CC, 2, 4, 'bits'),
    ('hotzones', 'Mid-Range Right'): (0x37E, 2, 7, 'bits'),
    ('hotzones', 'Mid-Range Right Center'): (0x372, 2, 3, 'bits'),
    ('hotzones', 'Three Center'): (0x177, 2, 0, 'bits'),
    ('hotzones', 'Three Left'): (0x1D2, 2, 6, 'bits'),
    ('hotzones', 'Three Left Center'): (0x1D3, 2, 6, 'bits'),
    ('hotzones', 'Three Right'): (0x1CF, 2, 0, 'bits'),
    ('hotzones', 'Three Right Center'): (0x35F, 2, 5, 'bits'),
    ('hotzones', 'Under Basket'): (0x1CC, 2, 0, 'bits'),
})
APPROVED_BUILD_SECTION_LAYOUTS['6b0f74c0:40db1000'] = dict(APPROVED_BUILD_SECTION_LAYOUTS['6aff76e7:42b86000'])
COMMUNITY_WRITE_BUILDS = frozenset({'6aff76e7:42b86000', '6b0f74c0:40db1000'})
# Builds whose name-state companion layouts are verified (see NAME_STATE_LAYOUTS).
NAME_STATE_BUILDS = frozenset({'6ad2e48c:36532000', '6b0f74c0:40db1000'})
NAME_STATE_KEYS = (('advanced', 'FIRSTNAMEVETTED'), ('advanced', 'LASTNAMEVETTED'), ('advanced', 'FIRSTLASTNAMESID'))
# Profile option labels Trace accepts in place of IDs (TRC exports send
# "PG".."C" and "None"). 6AFF76E7 capture: SG=1 -> None=5, PG=0 -> SF=2; the
# same enum matched the user's displayed positions on 6AD2E48C.
PROFILE_LABEL_FIELDS = frozenset({('vitals', 'Position'), ('vitals', 'Secondary Position')})

NAME_STATE_LAYOUTS = {
    'FIRSTNAMEVETTED': (0x110, 1, 31, 'bits'),
    'LASTNAMEVETTED': (0x114, 1, 0, 'bits'),
    'FIRSTLASTNAMESID': (0x2E8, 16, 0, 'bits'),
}


class GameConnection:
    def __init__(self, profile, memory=None, expected_build=None, enable_writes=False,
                 audit_path=Path('data/game_updates.jsonl'), game_path=DEFAULT_GAME_PATH, values_path=None,
                 support_path='auto'):
        self.profile = RecordProfile(profile)
        # Automatic new-build support lives beside the journal in local app data.
        if support_path == 'auto':
            # Scripts log to the NUL device; they get no saved build support.
            support_path = None if Path(audit_path).name.casefold() == 'nul' else Path(audit_path).parent / 'build_support'
        self.support = BuildSupport(support_path)
        self.support_messages = []
        self._native_attempted = set()
        self._body_code = None
        self._team_code = None
        self.profile_build = self.profile.base.get('Verified Build', expected_build) or ''
        if not isinstance(self.profile_build, str):
            raise RosterError('The roster profile build fingerprint must be text.')
        self.memory = memory or WindowsMemory(game_path)
        self.expected_build = expected_build
        self.enable_writes = enable_writes
        self.audit_path = audit_path
        self.catalog = ValueCatalog(values_path if values_path is not None else default_values_path())
        self.records = {}
        self.body_values = {}
        self.college_catalog = None
        self.college_labels = {}
        self.body_snapshots = {}
        self.face_snapshots = {}
        self.face_values = {}
        # Face sliders are released (user decision, 2026-12-13). The raw-byte
        # face fields, whose in-game scale is unverified, stay research-only.
        self.face_research_writes = False
        self.team_snapshots = {}
        self.team_ownership = None
        self.identity = None
        self.plans = {}
        self.live_enabled = False
        self.undo_stack, self.redo_stack = [], []
        self.captures = {}

    def configure(self, settings):
        self.memory = WindowsMemory(settings['game_path'])
        self.expected_build = settings['verified_build']
        self.enable_writes = settings['enable_writes']
        self.invalidate()

    def invalidate(self):
        self.records, self.identity, self.plans = {}, None, {}
        self.body_values = {}
        self.college_catalog = None
        self.college_labels = {}
        self.body_snapshots = {}
        self.face_snapshots = {}
        self.face_values = {}
        self.team_snapshots = {}
        self.team_ownership = None
        self.live_enabled = False
        self.undo_stack, self.redo_stack = [], []
        self.captures = {}

    def capture_change(self, document):
        player_id = document.get('player_id')
        if not isinstance(player_id, str) or not self.identity or player_id not in self.records:
            raise RosterError('Select a player from the loaded game roster.')
        label = document.get('label')
        if not isinstance(label, str) or not label.strip() or len(label) > 160:
            raise RosterError('Describe the single field being changed, such as Hotzones / Close Left.')
        with self.memory.open() as process:
            if self._status(process) != self.identity:
                raise RosterError('Game connection changed. Reload its roster.')
            address = self.identity['base'] + int(player_id.split('-')[1]) * self.profile.stride
            record = process.read(address, self.profile.stride)
            self._check_player_identity(record, self.records[player_id])
        capture_id = secrets.token_hex(16)
        self.captures = {capture_id: {'player_id': player_id, 'label': label.strip(),
                                    'created': time.monotonic(), 'status': self.identity.copy(), 'before': record.hex()}}
        return {'capture_id': capture_id, 'label': label.strip(), 'build': self.identity['build']}

    def compare_change(self, document):
        capture_id = document.get('capture_id')
        if not isinstance(capture_id, str):
            raise RosterError('A before-snapshot capture ID is required.')
        capture = self.captures.get(capture_id)
        if not capture or time.monotonic() - capture['created'] > 600:
            raise RosterError('Capture expired. Take another before snapshot.')
        with self.memory.open() as process:
            if self._status(process) != capture['status']:
                raise RosterError('Game connection changed during capture.')
            address = self.identity['base'] + int(capture['player_id'].split('-')[1]) * self.profile.stride
            after = process.read(address, self.profile.stride)
        before = bytes.fromhex(capture['before'])
        self._check_player_identity(after, before)
        changed = []
        for offset, (a, b) in enumerate(zip(before, after)):
            if a != b:
                changed.append({'offset': hex(offset), 'before': a, 'after': b,
                                'changed_bits': [bit for bit in range(8) if (a ^ b) & (1 << bit)],
                                'suspected_cache': 0xE8 <= offset <= 0xEF or 0x1AA <= offset <= 0x1BA})
        if not changed:
            raise RosterError('No player-record change detected. Make one change in 2K and commit it to the roster, then compare again.')
        known = [{'category': field.category, 'field': field.name, 'before': field.decode(before), 'after': field.decode(after)}
                 for field in self.profile.fields.values() if field.decode(before) != field.decode(after)]
        report = {**capture, 'after': after.hex(), 'changed_bytes': changed, 'known_fields': known,
                  'note': 'Observation only. Changed locations are candidates, not automatically enabled offsets.'}
        self.audit_path.parent.joinpath('mapping_captures').mkdir(parents=True, exist_ok=True)
        path = self.audit_path.parent / 'mapping_captures' / f'{document["capture_id"]}.json'
        path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding='utf-8')
        return {'report': report, 'path': str(path.resolve())}

    def _check_player_identity(self, current, snapshot):
        for offset in [number(self.profile.base['Offset Last Name']), number(self.profile.base['Offset First Name'])]:
            if current[offset:offset + 40] != snapshot[offset:offset + 40]:
                raise RosterError('Player record changed. Reload the game roster.')

    def _validate_roster_table(self, process, address, count):
        """Check that a candidate table contains the profile's expected names."""
        if not 0x10000 <= address <= 0x7FFFFFFFFFFF or not 100 <= count <= 10000:
            return False
        stride = self.profile.stride
        first = number(self.profile.base['Offset First Name'])
        last = number(self.profile.base['Offset Last Name'])
        sample_count = min(count, 128)
        try:
            sample = process.read(address, sample_count * stride)
        except RosterError:
            return False
        valid, unique = 0, set()
        for index in range(sample_count):
            names = record_names(sample[index * stride:(index + 1) * stride], first, last)
            if names:
                valid += 1
                unique.add(names)
        return valid >= min(100, sample_count) and len(unique) >= min(80, sample_count)

    def _roster_end_warnings(self, process, base, end, limit, array_count):
        """Explain a roster read that may have stopped before the last player.

        The load stops at the first slot whose last name is empty because the
        table's true length is unknown for most builds. Later slots are only
        inspected here, read-only, to tell the user that players may exist
        past the stop. They are never loaded or made editable.
        """
        stride = self.profile.stride
        first = number(self.profile.base['Offset First Name'])
        last = number(self.profile.base['Offset Last Name'])
        if end >= limit:
            if array_count and array_count <= limit:
                return []
            return [f'TRACE stopped reading at its {limit:,}-slot safety limit. '
                    'Players stored after that point were not loaded.']
        named, first_named = 0, None
        for start in range(end + 1, limit, 64):
            count = min(64, limit - start)
            try:
                chunk = process.read(base + start * stride, count * stride)
            except (RosterError, OSError):
                break
            for index in range(count):
                if record_names(chunk[index * stride:(index + 1) * stride], first, last):
                    named += 1
                    if first_named is None:
                        first_named = start + index
        if not named:
            return []
        return [f'TRACE stopped reading at empty slot {end:,}, but {named:,} later slot(s), '
                f'starting at slot {first_named:,}, contain player names. Those players were not '
                'loaded and cannot be synced. In NBA 2K27, check for a deleted or blank player '
                'before them, then load again.']

    def _community_roster_candidate(self, process):
        """Try a documented community pointer path, then validate before use.

        The source editor verifies a different executable build. This path is
        therefore never trusted on its own and is only attempted for the same
        player stride/name layout. No value from this probe enables writes.
        """
        if (self.profile.stride != 0x4F8 or
                number(self.profile.base['Offset First Name']) != 0x28 or
                number(self.profile.base['Offset Last Name']) != 0):
            return None
        try:
            root = struct.unpack('<Q', process.read(
                process.module_base + self._root_rva(process.build), 8))[0]
            if not 0x10000 <= root <= 0x7FFFFFFFFFFF:
                return None
            roster = struct.unpack('<Q', process.read(
                root + COMMUNITY_ROSTER_POINTER_OFFSET, 8))[0]
            if not 0x10000 <= roster <= 0x7FFFFFFFFFFF:
                return None
            count = struct.unpack('<I', process.read(
                roster + COMMUNITY_PLAYER_COUNT_OFFSET, 4))[0]
            table = struct.unpack('<Q', process.read(
                roster + COMMUNITY_PLAYER_TABLE_OFFSET, 8))[0]
        except (RosterError, OSError, struct.error):
            return None
        if self._validate_roster_table(process, table, count):
            return table, count
        return None

    def _static_build(self, build):
        build = build.casefold()
        return (build == self.profile_build.casefold() or build in OBSERVED_PLAYER_POINTERS or
                build in COMMUNITY_WRITE_BUILDS or build in COMMUNITY_ROOT_RVAS)

    def _automatic_root(self, build):
        if self._static_build(build):
            return None
        rva = (self.support.build(build) or {}).get('roster_root_rva')
        return rva if isinstance(rva, int) else None

    def _root_rva(self, build):
        return COMMUNITY_ROOT_RVAS.get(build.casefold()) or self._automatic_root(build) or COMMUNITY_ROOT_RVA

    def _automatic_fields(self, build):
        """Fields opened by saved evidence on a build without static support."""
        if self._automatic_root(build) is None:
            return set()
        keys = self.support.writable(build, self.profile)
        if not self.support.companions_passed(build, self.profile, NAME_STATE_KEYS):
            # Renames also update the name-state companions; never without them.
            keys -= {('vitals', 'First Name'), ('vitals', 'Last Name')}
        for key in keys:
            field = self.profile.fields[key]
            if not field.verified_for(build):
                # Saved evidence verifies this exact layout on this build only.
                self.profile.fields[key] = replace(field, also_verified_builds=field.also_verified_builds + (build,))
        return keys

    def _native_passed(self, build, key):
        return bool((((self.support.build(build) or {}).get('native') or {}).get(key) or {}).get('passed'))

    def _register_native(self, build):
        """Re-pin College and Body from saved, validated native evidence."""
        native = (self.support.build(build) or {}).get('native') or {}
        field = self.profile.fields.get(COLLEGE_FIELD)
        if ((native.get('college') or {}).get('passed') and field and
                field.kind == 'college_reference' and field.verified_build):
            register_college_build(build)
            if not field.verified_for(build):
                self.profile.fields[COLLEGE_FIELD] = replace(
                    field, also_verified_builds=field.also_verified_builds + (build,))
        team_support.register_saved(build, native)
        if (native.get('animations') or {}).get('passed'):
            signature_catalog.register_build(build)
        face = native.get('face') or {}
        if face.get('passed'):
            try:
                register_face_build(build, face.get('pointer_offset'))
            except RosterError:
                pass
        body = native.get('body') or {}
        if body.get('passed') and isinstance(body.get('proofs'), dict):
            proofs = body['proofs']
            try:
                register_body_proofs(build, (int(proofs['model_rva']),
                                             {int(rva): (int(size), digest) for rva, (size, digest) in proofs['code'].items()},
                                             {int(rva): value for rva, value in proofs['constants'].items()}))
            except (KeyError, TypeError, ValueError):
                pass

    def _adapt_native(self, process, status, reference, names_records):
        """College and Body on a new build: read-only evidence, saved per build."""
        native = reference.get('native') or {}
        players = build_support.unique_names(names_records)
        names = reference['names']
        present = [index for index, name in enumerate(names) if name in players]
        result = {}
        cache = {}

        def sections():
            # Module sections the code and descriptor searches need, read once.
            if not cache:
                for section, (rva, size) in build_support.module_sections(process).items():
                    if section in ('.text', '.rdata', '.data'):
                        cache[section] = (rva, b''.join(
                            process.read(process.module_base + rva + start, min(0x400000, size - start))
                            for start in range(0, size, 0x400000)))
            return cache

        try:
            result['animations'] = signature_catalog.catalog_evidence(process.path, process.build, self.profile)
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            result['animations'] = {'passed': False, 'error': type(error).__name__}
        if result['animations']['passed']:
            signature_catalog.register_build(process.build)
        if native.get('teams'):
            stride = self.profile.stride
            first = number(self.profile.base['Offset First Name'])
            last = number(self.profile.base['Offset Last Name'])
            table, team_players, team_records = process.read(
                status['base'], min(status['array_count'], MAX_ROSTER_SLOTS) * stride), [], {}
            for index in range(len(table) // stride):
                record = table[index * stride:(index + 1) * stride]
                if not any(record[last:last + 2]):
                    continue
                identity = f'game-{index}'
                team_players.append({'player_id': identity, 'name': ' '.join(record_names(record, first, last) or ()),
                                     'metadata': {'game_index': index}})
                team_records[identity] = record
            try:
                result.update(team_support.adapt_teams(process, self.profile, status['base'], team_players,
                                                       team_records, reference, sections))
            except (RosterError, OSError, struct.error):
                team_support.unregister_team(process.build)
                team_support.unregister_summary(process.build)
        labels = native.get('college')
        if labels:
            live = [college_label(process, players[names[index]]) for index in present]
            evidence = build_support.field_evidence([labels[index] for index in present], live)
            # The catalog itself is rebuilt and validated at every load.
            result['college'] = {**evidence, 'passed': evidence['verdict'] == 'pass'}
        faces = native.get('face')
        if faces:
            result['face'] = self._adapt_face(process, status, names, present, players, faces)
        body = native.get('body') or {}
        patterns = native.get('body_code')
        if body and patterns:
            columns = {name: build_support.field_evidence(
                [body[name][index] for index in present],
                [body_values(process, players[names[index]]).get(name) for index in present])
                for name in body}
            verdicts = [entry['verdict'] for entry in columns.values()]
            proofs = None
            if columns.get('Height', {}).get('verdict') == 'pass' and 'fail' not in verdicts:
                try:
                    text_rva, text = sections()['.text']
                    proofs = relocate_body_proofs(text_rva, text, patterns,
                                                  lambda rva: process.read(process.module_base + rva, 4))
                except (KeyError, RosterError, OSError, struct.error):
                    proofs = None
            editable = 0
            if proofs:
                register_body_proofs(process.build, proofs)
                try:
                    model = read_body_model(process)
                    for _, record in names_records:
                        child = int.from_bytes(record[BODY_POINTER:BODY_POINTER + 8], 'little')
                        if not 0x10000 <= child <= 0x7FFFFFFFFFFF - BODY_SIZE or child % 4:
                            continue
                        try:
                            raw = process.read(child, BODY_SIZE)
                            if body_span(raw, model) == (int.from_bytes(raw[2:4], 'little') & 0x7FFF):
                                editable += 1
                        except RosterError:
                            continue
                except (RosterError, OSError):
                    proofs = None
            # The native formula must reproduce stored wingspans for many players.
            passed = bool(proofs and editable >= build_support.MIN_CONFIRMED)
            if not passed:
                unregister_body_proofs(process.build)
            result['body'] = {'fields': columns, 'reproduced_wingspans': editable, 'passed': passed,
                              'proofs': {'model_rva': proofs[0],
                                         'code': {str(rva): list(value) for rva, value in proofs[1].items()},
                                         'constants': {str(rva): value for rva, value in proofs[2].items()}}
                              if passed else None}
        return result

    def _adapt_face(self, process, status, names, present, players, faces):
        """Face evidence on a new build, read only: descriptors, pointer array, values."""
        result = {'passed': False}
        try:
            descriptors = None
            for section, (rva, size) in build_support.module_sections(process).items():
                if section == '.text' or not size:
                    continue
                blob = b''.join(process.read(process.module_base + rva + start, min(0x400000, size - start))
                                for start in range(0, size, 0x400000))
                descriptors = find_face_descriptors(blob, rva)
                if descriptors is not None:
                    break
            result['descriptors_rva'] = descriptors
            if descriptors is None:
                return result
            records = {name: players[name] for name in players}
            table_end = status['base'] + min(status['array_count'], MAX_ROSTER_SLOTS) * self.profile.stride
            offset = find_face_pointer_offset(records, status['base'], table_end, self.profile.stride)
            result['pointer_offset'] = offset
            if offset is None:
                return result
            live = {}
            for index in present:
                raw = process.read(face_pointer(players[names[index]], offset), FACE_ENTRY)
                live[index] = raw if valid_entry(raw) else None
        except (KeyError, RosterError, OSError, struct.error):
            return result
        columns = {}
        for name, byte, bits in FACE_FIELDS:
            reference = [bytes.fromhex(faces[index])[byte] if faces[index] else None for index in present]
            current = [live[index][byte] if live[index] else None for index in present]
            columns[name] = build_support.field_evidence(reference, current)
        verdicts = [entry['verdict'] for entry in columns.values()]
        result['fields'] = columns
        # Every byte of one shared record: none may contradict, and most must
        # independently line up with the last supported build.
        result['passed'] = 'fail' not in verdicts and verdicts.count('pass') >= FACE_MIN_PASSED
        return result

    def _observed_roster_candidate(self, process, validate_names=True):
        """Accept observed references only with exact build/layout and consensus."""
        offsets = OBSERVED_PLAYER_POINTERS.get(process.build.casefold())
        if (not offsets or self.profile.stride != 0x4F8 or
                number(self.profile.base['Offset First Name']) != 0x28 or
                number(self.profile.base['Offset Last Name']) != 0):
            return None
        try:
            pointers = [struct.unpack('<Q', process.read(process.module_base + offset, 8))[0]
                        for offset in offsets]
        except (RosterError, OSError, struct.error):
            return None
        if len(set(pointers)) != 1:
            return None
        table = pointers[0]
        # 128 is the validation sample size, not an inferred roster count.
        if (0x10000 <= table <= 0x7FFFFFFFFFFF and
                (not validate_names or self._validate_roster_table(process, table, 128))):
            return table
        return None

    def _name_state_fields(self, build):
        if build.casefold() not in NAME_STATE_BUILDS and not (
                self._automatic_root(build) is not None and
                self.support.companions_passed(build, self.profile, NAME_STATE_KEYS)):
            return {}
        fields = {}
        for name, layout in NAME_STATE_LAYOUTS.items():
            field = self.profile.fields.get(('advanced', name))
            if field is None or (field.offset, field.bits, field.shift, field.kind) != layout:
                raise RosterError('Name companion fields do not match the observed build layout.')
            # These internal companions never become public writable fields.
            fields[name] = replace(field, writable=True)
        return fields

    def _status(self, process, name_masks=()):
        if not process.alive():
            raise RosterError('NBA 2K27 closed. Start the game and reconnect.')
        pointer = 0
        profile_matches = process.build.casefold() == self.profile_build.casefold()
        if profile_matches:
            pointer = struct.unpack('<Q', process.read(process.module_base + self.profile.pointer_offset, 8))[0]
            for offset in self.profile.base.get('Player Offset Chain', []):
                if pointer == 0:
                    break
                pointer = struct.unpack('<Q', process.read(pointer + number(offset), 8))[0]
        array_count = None
        array_source = 'profile' if profile_matches else 'unsupported build'
        roster_identity = None
        if pointer == 0:
            # Only a transaction that already pinned a fully validated roster
            # may mask its own changed name bytes. Pointer consensus remains
            # mandatory even if an intermediate rename affects name validation.
            observed = self._observed_roster_candidate(process, validate_names=not name_masks)
            if observed:
                pointer = observed
                array_source = 'validated build references'
                sample = process.read(pointer, 128 * self.profile.stride)
                name_sample = bytearray(b''.join(
                    sample[index * self.profile.stride:index * self.profile.stride + 88]
                    for index in range(128)))
                for index, offset, size in name_masks:
                    if not (0 <= index < 128 and 0 <= offset < 88 and 0 < size <= 88-offset):
                        raise RosterError('Invalid internal name transaction mask.')
                    start = index * 88 + offset
                    name_sample[start:start+size] = bytes(size)
                roster_identity = hashlib.sha256(name_sample).hexdigest()
        if pointer == 0:
            candidate = self._community_roster_candidate(process)
            if candidate:
                pointer, array_count = candidate
                array_source = 'validated community path'
                if process.build.casefold() in COMMUNITY_WRITE_BUILDS or self._automatic_root(process.build) is not None:
                    # Pin the roster contents too: a replacement roster can
                    # reuse the same table address and player count. A rename
                    # transaction masks only its own changed name bytes.
                    sample = process.read(pointer, 128 * self.profile.stride)
                    name_sample = bytearray(b''.join(
                        sample[index * self.profile.stride:index * self.profile.stride + 88]
                        for index in range(128)))
                    for index, offset, size in name_masks:
                        if not (0 <= index < 128 and 0 <= offset < 88 and 0 < size <= 88-offset):
                            raise RosterError('Invalid internal name transaction mask.')
                        start = index * 88 + offset
                        name_sample[start:start+size] = bytes(size)
                    roster_identity = hashlib.sha256(name_sample).hexdigest()
        if pointer and not 0x10000 <= pointer <= 0x7FFFFFFFFFFF:
            raise RosterError('Player array pointer is invalid for this build. Check the offset profile.')
        body_model = None
        automatic = array_source == 'validated community path' and self._automatic_root(process.build) is not None
        if automatic:
            self._register_native(process.build)
        if pointer and self.profile.stride == 0x4F8 and (
                array_source in ('profile', 'validated build references') or automatic or
                (array_source == 'validated community path' and process.build.casefold() in COMMUNITY_WRITE_BUILDS)):
            try:
                if not automatic or self._native_passed(process.build, 'body'):
                    body_model = read_body_model(process)
            except (RosterError, OSError):
                pass
        college_valid = bool(validate_college_catalog(process, self.profile, self.college_catalog, pointer) and
                             (not automatic or self._native_passed(process.build, 'college')))
        verified_fields = None
        if (array_source == 'validated build references' or automatic or
                (array_source == 'validated community path' and
                 process.build.casefold() in COMMUNITY_WRITE_BUILDS)):
            allowed_fields = set()
            if automatic:
                allowed_fields.update(self._automatic_fields(process.build))
            try:
                name_state_valid = bool(self._name_state_fields(process.build))
            except RosterError:
                name_state_valid = False
            for key, layout in OBSERVED_BUILD_WRITABLE_FIELDS.get(process.build.casefold(), {}).items():
                field = self.profile.fields.get(key)
                if key in (('vitals', 'First Name'), ('vitals', 'Last Name')) and not name_state_valid:
                    continue
                if (field and field.writable and (field.offset, field.bits, field.shift, field.kind) == layout and
                        field.verified_for(process.build)):
                    allowed_fields.add(key)
            for category, expected_layout in APPROVED_BUILD_SECTION_LAYOUTS.get(process.build.casefold(), {}).items():
                fields = [field for field in self.profile.fields.values()
                          if field.category == category]
                layouts = sorted((field.name, field.offset, field.bits, field.shift, field.kind) for field in fields)
                actual_layout = hashlib.sha256(json.dumps(layouts, separators=(',', ':')).encode()).hexdigest()
                if actual_layout == expected_layout:
                    allowed_fields.update((field.category, field.name) for field in fields if field.writable)
            if body_model:
                allowed_fields.update(('vitals', name) for name in ('Height', 'Wingspan', 'Shoulder Width', 'Neck Length', 'Trunk Length'))
            allowed_fields.update(verified_setter_fields(process, self.profile))
            if face_supported(process.build) and self.profile.stride == 0x4F8:
                allowed_fields.update((FACE_CATEGORY, name) for name in
                                      (FACE_WRITABLE if self.face_research_writes else SLIDER_FIELDS))
            if college_valid:
                allowed_fields.add(COLLEGE_FIELD)
            verified_fields = [list(key) for key in sorted(allowed_fields)]
        can_write = bool(pointer and (array_source == 'profile' or verified_fields))
        return {'connected': True, 'backend': 'native', 'process': process.path.name,
                'path': str(process.path), 'pid': process.pid, 'created': process.created,
                'build': process.build, 'module_base': process.module_base, 'base': pointer,
                'profile_build': self.profile_build, 'can_write': can_write,
                'array_count': array_count, 'array_source': array_source,
                'roster_identity': roster_identity,
                'college_writable': college_valid,
                'college_catalog_identity': self.college_catalog['sha256'] if college_valid else None,
                'body_writable': body_model is not None,
                'body_model_identity': body_model['fingerprint'] if body_model else None,
                'writable_fields': verified_fields,
                'build_support': self._support_summary(process.build, automatic) if pointer else None,
                'writes_enabled': bool(can_write and self.enable_writes and self.expected_build and
                                       process.build.casefold() == self.expected_build.casefold())}

    def _support_summary(self, build, automatic):
        if not automatic:
            return {'mode': 'pinned'}
        saved = self.support.build(build) or {}
        evidence = saved.get('evidence') or {}
        return {'mode': 'automatic', 'roster_root_rva': saved.get('roster_root_rva'),
                'reference_build': evidence.get('reference_build'),
                'matched_players': evidence.get('matched_players'),
                'evidence_fields': len(evidence.get('writable', []))}

    def _support_new_build(self, process):
        """Read-only discovery and field evidence for a build without static support."""
        build = process.build
        if self._static_build(build) or self.support.path is None:
            return
        if self._automatic_root(build) is None:
            rva = build_support.discover_roster_root(
                process, lambda table, count: self._validate_roster_table(process, table, count),
                near=tuple(COMMUNITY_ROOT_RVAS.values()))
            if rva is None:
                self.support_messages.append(f'TRACE could not find a unique validated roster for build {build}.')
                return
            self.support.save_build(build, roster_root_rva=rva, root_found=time.time())
        saved = self.support.build(build) or {}
        reference_native = (self.support.reference() or {}).get('native') or {}
        native_keys = ([key for key in ('college', 'body', 'face') if key in reference_native] or ['college', 'body'])
        native_keys += ['animations'] + (['summary'] if 'teams' in reference_native else []) + (
            ['team'] if 'team_code' in reference_native else [])
        native_done = all(((saved.get('native') or {}).get(key) or {}).get('passed') for key in native_keys)
        if saved.get('evidence') and (native_done or build.casefold() in self._native_attempted):
            return
        reference = self.support.reference()
        if not reference:
            self.support_messages.append(
                f'Build {build} loads read only: no saved roster from a supported build to compare against. '
                'Load a roster once on a supported build to enable automatic adaptation.')
            return
        status = self._status(process)
        if not status['base'] or not status.get('array_count'):
            return
        stride = self.profile.stride
        first, last = number(self.profile.base['Offset First Name']), number(self.profile.base['Offset Last Name'])
        data = process.read(status['base'], min(status['array_count'], MAX_ROSTER_SLOTS) * stride)
        names_records = []
        for index in range(len(data) // stride):
            record = data[index * stride:(index + 1) * stride]
            names = record_names(record, first, last)
            if names:
                names_records.append((' '.join(names), record))
        evidence = saved.get('evidence')
        if not evidence:
            evidence = build_support.evaluate(self.profile, reference, build, names_records, NAME_STATE_KEYS)
            if not evidence or not evidence['writable']:
                self.support_messages.append(f'Build {build} loads read only: no field passed the automatic evidence check.')
                return
            self.support.save_build(build, evidence=evidence)
        opened = len(self._automatic_fields(build))
        if not opened:
            self.support_messages.append(f'Build {build} loads read only: no field passed the automatic evidence check.')
            return
        native = saved.get('native') or {}
        if not native_done and reference.get('native') and build.casefold() not in self._native_attempted:
            # A failed native check retries once per session, keeping what passed.
            self._native_attempted.add(build.casefold())
            fresh = self._adapt_native(process, status, reference, names_records)
            native = {key: native[key] if (native.get(key) or {}).get('passed') else fresh.get(key, native.get(key))
                      for key in set(native) | set(fresh)}
            self.support.save_build(build, native=native)
        if ((native or {}).get('face') or {}).get('passed'):
            register_face_build(build, native['face']['pointer_offset'])
        extras = [label for key, label in (('college', 'College / From'), ('body', 'Body'), ('face', 'Face'),
                                           ('summary', 'the team list'), ('team', 'rotation, staff and coaching'),
                                           ('animations', 'animation names'))
                  if ((native or {}).get(key) or {}).get('passed')]
        self.support_messages.append(
            f'TRACE adapted to NBA 2K27 build {build} automatically: {opened} fields '
            f'matched build {evidence["reference_build"]} for {evidence["matched_players"]:,} players'
            + (f', plus {" and ".join(extras)}.' if extras else '.'))

    def _save_reference(self, status, players, records, teams=()):
        """Remember this supported build's writable values for future builds."""
        if not status.get('writable_fields') or self.support.path is None:
            return
        keys = {tuple(key) for key in status['writable_fields']}
        try:
            if self._name_state_fields(status['build']):
                keys.update(NAME_STATE_KEYS)
        except RosterError:
            pass  # Mismatched companions: future builds cannot open names.
        names_records = [(player['name'], records[player['player_id']]) for player in players]
        reference = build_support.make_reference(self.profile, status['build'], names_records, keys)
        by_name = {player['name']: player for player in players}
        native = {}
        if status.get('college_writable'):
            native['college'] = [by_name[name]['vitals'].get('College / From') for name in reference['names']]
        if self.face_snapshots and face_supported(status['build']):
            snapshots = {by_name[name]['player_id']: self.face_snapshots.get(by_name[name]['player_id'])
                         for name in reference['names'] if name in by_name}
            native['face'] = [(snapshots.get(by_name[name]['player_id']) or {}).get('data', b'').hex() or None
                              if name in by_name else None for name in reference['names']]
        if status.get('body_writable') and self._body_code:
            native['body'] = {field: [by_name[name]['vitals'].get(field) for name in reference['names']]
                              for field in ('Height', *BODY_SCALES)}
            native['body_code'] = self._body_code
        if teams and status['build'].casefold() in team_support.SUMMARY_BUILDS:
            native.update(team_support.team_reference(players, teams, reference['names'],
                                                      getattr(self, '_team_code', None)))
        if native:
            reference['native'] = native
        existing = self.support.reference()
        if (existing and existing.get('build', '').casefold() != status['build'].casefold() and
                (not set(existing.get('values', {})) <= set(reference['values']) or
                 not set(existing.get('native', {})) <= set(native))):
            return  # Never trade a fuller reference for one from a less-supported build.
        try:
            self.support.save_reference(reference)
        except OSError:
            pass  # A missing reference only disables automatic adaptation later.

    def status(self):
        with self.memory.open() as process:
            return self._status(process)

    def diagnostics(self):
        """Collect a read-only report explaining each known roster lookup step."""
        with self.memory.open() as process:
            report = {
                'process': process.path.name,
                'pid': process.pid,
                'build': process.build,
                'module_base': f'0x{process.module_base:X}',
                'profile': {
                    'verified_build': self.profile_build,
                    'pointer_offset': f'0x{self.profile.pointer_offset:X}',
                    'stride': f'0x{self.profile.stride:X}',
                    'first_name_offset': f'0x{number(self.profile.base["Offset First Name"]):X}',
                    'last_name_offset': f'0x{number(self.profile.base["Offset Last Name"]):X}',
                    'pointer_chain': self.profile.base.get('Player Offset Chain', []),
                },
                'probes': {},
                'read_only': True,
            }

            def probe(label, address, size, fmt):
                try:
                    value = struct.unpack(fmt, process.read(address, size))[0]
                    report['probes'][label] = {
                        'address': f'0x{address:X}',
                        'value': f'0x{value:X}' if fmt != '<I' else value,
                    }
                    return value
                except (RosterError, OSError, struct.error) as error:
                    report['probes'][label] = {
                        'address': f'0x{address:X}', 'error': str(error)[:240],
                    }
                    return None

            def pointer_probe(label, address):
                value = probe(label, address, 8, '<Q')
                if value is not None:
                    valid = 0x10000 <= value <= 0x7FFFFFFFFFFF
                    report['probes'][label]['valid_pointer'] = valid
                    if not valid:
                        report['probes'][label]['reason'] = (
                            'Null pointer; lookup stops here.' if value == 0 else
                            'Outside the supported user-space pointer range; lookup stops here.')
                        return None
                return value

            if process.build.casefold() == self.profile_build.casefold():
                pointer = pointer_probe('profile_pointer_slot', process.module_base + self.profile.pointer_offset)
                for index, offset in enumerate(self.profile.base.get('Player Offset Chain', [])):
                    if not pointer:
                        break
                    pointer = pointer_probe(f'profile_chain_{index}', pointer + number(offset))
            else:
                report['probes']['profile_pointer_slot'] = {'reason': 'Profile build does not match the running game.'}

            observed_offsets = OBSERVED_PLAYER_POINTERS.get(process.build.casefold(), ())
            if observed_offsets:
                observed = [pointer_probe(f'observed_build_pointer_{index}', process.module_base + offset)
                            for index, offset in enumerate(observed_offsets)]
                consensus = all(observed) and len(set(observed)) == 1
                report['observed_build_lookup'] = {
                    'references_agree': bool(consensus),
                    'validated': bool(consensus and self._observed_roster_candidate(process)),
                    'read_only': True,
                }

            root_address = process.module_base + self._root_rva(process.build)
            root = pointer_probe('community_root_pointer', root_address)
            roster = pointer_probe('community_roster_pointer', root + COMMUNITY_ROSTER_POINTER_OFFSET) if root else None
            count = probe('community_player_count', roster + COMMUNITY_PLAYER_COUNT_OFFSET, 4, '<I') if roster else None
            table = pointer_probe('community_player_table', roster + COMMUNITY_PLAYER_TABLE_OFFSET) if roster else None
            if table and count and 100 <= count <= 10000:
                valid = self._validate_roster_table(process, table, count)
                report['probes']['community_player_table']['validated'] = valid
                report['probes']['community_player_table']['count'] = count
                if valid:
                    sample_count = min(count, 5)
                    sample = process.read(table, sample_count * self.profile.stride)
                    first = number(self.profile.base['Offset First Name'])
                    last = number(self.profile.base['Offset Last Name'])
                    report['sample_players'] = []
                    for index in range(sample_count):
                        row = sample[index * self.profile.stride:(index + 1) * self.profile.stride]
                        first_name = row[first:first + 48].decode('utf-16-le').split('\0', 1)[0]
                        last_name = row[last:last + 40].decode('utf-16-le').split('\0', 1)[0]
                        report['sample_players'].append(f'{first_name} {last_name}'.strip())
            return report

    def load(self):
        self.invalidate()
        players, records, body_values, body_snapshots = [], {}, {}, {}
        team_snapshots = {}
        team_ownership = None
        stride = self.profile.stride
        first = number(self.profile.base['Offset First Name'])
        last = number(self.profile.base['Offset Last Name'])
        self.support_messages = []
        self._body_code = None
        self._team_code = None
        with self.memory.open() as process:
            status = self._status(process)
            if status['array_source'] in ('unsupported build', 'validated community path'):
                self._support_new_build(process)
                status = self._status(process)
            if not status['base']:
                if status['array_source'] == 'unsupported build':
                    verified = self.profile_build or 'no verified build'
                    raise RosterError(f'NBA 2K27 build {status["build"]} has no validated roster path. '
                                      f'The selected profile specifies {verified}.')
                raise RosterError(
                    f'No player array was found at profile offset 0x{self.profile.pointer_offset:X} '
                    f'for game build {status["build"]}. Confirm a roster is open in NBA 2K27. '
                    'TRACE also checked the read-only fallback paths, but could not validate them. '
                    'The player layout or game-build offsets may have changed.'
                )
            counted = bool(status.get('array_count'))
            limit = min(status.get('array_count') or MAX_ROSTER_SLOTS, MAX_ROSTER_SLOTS)
            end = limit
            for index in range(limit):
                address = status['base'] + index * stride
                if not any(process.read(address + last, 2)):
                    if counted:
                        # The game's own count marks the table end, so a
                        # blank slot is a gap (e.g. a deleted player), not
                        # the end. Skip it and keep reading.
                        continue
                    end = index
                    break
                record = process.read(address, stride)
                def name_at(offset, characters):
                    value = record[offset:offset + characters * 2].decode('utf-16-le').split('\0', 1)[0]
                    if any(ord(char) < 32 for char in value):
                        raise RosterError('Invalid player names in memory. Check the offset profile.')
                    return value
                name = f'{name_at(first, 24)} {name_at(last, 20)}'.strip()
                identity = f'game-{index}'
                players.append({'player_id': identity, 'name': name,
                                'metadata': {'game_index': index, **player_summary(self.profile, record, status['build'])},
                                **self.profile.decode(record, status['build'])})
                labels = contract_labels(self.profile, status['build'], players[-1]['advanced'])
                if labels:
                    players[-1]['metadata']['contract_labels'] = labels
                body_values[identity] = read_body(process, self.profile, record, address)
                if body_values[identity]:
                    try:
                        body_snapshots[identity] = snapshot_body(process, self.profile, record, address)
                        body_values[identity] = decode_body(body_snapshots[identity]['data'])
                    except (RosterError, OSError):
                        body_values[identity] = {}
                players[-1]['vitals'].update(body_values[identity])
                players[-1]['metadata'].update(read_college(process, self.profile, record, address))
                records[identity] = record
                if index % 100 == 0 and self._status(process) != status:
                    raise RosterError('Game connection changed during loading. Try again.')
            if not players:
                raise RosterError('No players found. Load a roster in the game and check the profile.')
            load_warnings = self._roster_end_warnings(process, status['base'], end, limit,
                                                      status.get('array_count'))
            teams = read_teams(process, self.profile, status['base'], players, records)
            populate_team_sections(process, self.profile, status['base'], players, records, teams, team_snapshots)
            model = read_body_model(process) if status.get('body_writable') else None
            body_owners = {}
            for identity, raw in records.items():
                child = int.from_bytes(raw[BODY_POINTER:BODY_POINTER+8], 'little')
                body_owners.setdefault(child, []).append(identity)
            for player in players:
                snapshot = body_snapshots.get(player['player_id'])
                editable = bool(model and snapshot and body_owners.get(snapshot['pointer']) == [player['player_id']])
                if editable:
                    try:
                        editable = body_span(snapshot['data'], model) == (int.from_bytes(snapshot['data'][2:4], 'little') & 0x7FFF)
                    except RosterError:
                        editable = False
                player['metadata']['body_editable'] = editable
            face_snapshots = self._read_faces(process, status, players, records, load_warnings)
            if self._status(process) != status:
                raise RosterError('Game connection changed during loading. Try again.')
            team_ownership = enable_coaching(process, self.profile, status['base'], records, team_snapshots, teams)
            self.college_catalog = build_college_catalog(process, self.profile, records, status['base'])
            for player in players:
                label = player['metadata'].get('college_from')
                if label:
                    player['vitals']['College / From'] = label
                    pointer = int.from_bytes(records[player['player_id']][0xB0:0xB8], 'little')
                    self.college_labels[pointer] = label
            final_status = self._status(process)
            self._body_code = body_code_patterns(process) if final_status.get('body_writable') else None
            try:
                self._team_code = team_code_patterns(process)
            except (RosterError, OSError):
                self._team_code = None
            expected_status = {**status, 'college_writable': final_status['college_writable'],
                               'college_catalog_identity': final_status['college_catalog_identity']}
            if status['writable_fields'] is not None:
                expected_fields = {tuple(k) for k in status['writable_fields']}
                if final_status['college_writable']:
                    expected_fields.add(COLLEGE_FIELD)
                expected_status['writable_fields'] = [list(k) for k in sorted(expected_fields)]
                expected_status['can_write'] = bool(expected_fields)
                expected_status['writes_enabled'] = bool(expected_fields and self.enable_writes and self.expected_build and
                                                          status['build'].casefold() == self.expected_build.casefold())
            if final_status != expected_status:
                self.invalidate()
                raise RosterError('Game connection changed while resolving the college catalog.')
            status = final_status
        populate_team_labels(teams, status['build'])
        roster = validate_roster({'name': 'NBA 2K27 roster', 'players': players, 'teams': teams})
        self.records, self.identity = records, status
        self.body_values = body_values
        self.body_snapshots = body_snapshots
        self.face_snapshots = face_snapshots
        self.face_values = {identity: decode_face(snapshot['data']) for identity, snapshot in face_snapshots.items()}
        self.team_snapshots, self.team_ownership = team_snapshots, team_ownership
        self._save_reference(status, players, records, teams)
        return {'roster': roster, 'status': status, 'field_values': self.field_values(),
                'warnings': self.support_messages + load_warnings}

    def _face_table_end(self, base, identities):
        return base + (max(int(i.split('-')[1]) for i in identities) + 1) * self.profile.stride

    def _read_faces(self, process, status, players, records, warnings):
        """Read every player's face entry, or none: the array is validated as a whole."""
        if not records or not face_supported(status['build']) or self.profile.stride != 0x4F8:
            return {}
        snapshots = {}
        try:
            offset = face_pointer_offset(status['build'])
            validate_face_array({i: face_pointer(r, offset) for i, r in records.items()}, status['base'],
                                self._face_table_end(status['base'], records))
            for identity, record in records.items():
                address = status['base'] + int(identity.split('-')[1]) * self.profile.stride
                snapshots[identity] = snapshot_face(process, self.profile, record, address)
        except (RosterError, OSError) as error:
            warnings.append(f'Face values were not loaded: {error}')
            return {}
        for player in players:
            player[FACE_CATEGORY] = decode_face(snapshots[player['player_id']]['data'])
        return snapshots

    def field_values(self):
        if not self.identity:
            return {}
        build = self.identity['build'].upper()
        result = {category: {field: {label: entry['value'] for label, entry in values.items()}
                           for field, values in fields.items()}
                for category, fields in self.catalog.document['builds'].get(build, {}).items()}
        for (category, name), field in self.profile.fields.items():
            if category == 'signatures':
                native = signature_catalog.choices(build, field)
                if native:
                    native.update(result.get(category, {}).get(name, {}))
                    result.setdefault(category, {})[name] = native
        if self.college_catalog:
            result.setdefault('vitals', {})['College / From'] = {name: name for name in self.college_catalog['choices']}
        return result

    def _public_changes(self, changes):
        labels = self.college_catalog['names'] if self.college_catalog else self.college_labels
        return [{**change, **({k: labels.get(change[k], 'Unknown college') for k in ('old', 'value') if k in change}
                  if (change.get('category'), change.get('field')) == COLLEGE_FIELD else {})} for change in changes]

    def normalize_value(self, category, name, value):
        if (category, name) == COLLEGE_FIELD:
            if not self.college_catalog or not self.identity or not self.identity.get('college_writable') or not isinstance(value, str):
                raise RosterError('College / From: choose a named entry from the loaded game catalog.')
            matches = [ptr for label, ptr in self.college_catalog['choices'].items() if label.casefold() == value.strip().casefold()]
            if len(matches) != 1:
                raise RosterError('College / From: the name is absent or ambiguous in the loaded catalog.')
            return matches[0]
        field = self.profile.fields.get((category, name))
        if isinstance(value, str) and field and field.kind != 'utf16':
            if not self.identity:
                raise RosterError('Load a game roster to resolve build-specific named values.')
            if category == 'hotzones':
                if not field.verified_build or not field.verified_for(self.identity['build']):
                    raise RosterError(f'{name}: hot-zone choices are not verified for this game build.')
                options = next((item.get('options') for item in self.profile.document['Hotzones']
                                if item.get('name') == name), None)
                matches = [code for label, code in (options or {}).items()
                           if label.casefold() == value.strip().casefold()]
                if len(matches) != 1:
                    raise RosterError(f'{name}: choose a verified hot-zone value (Cold, Neutral, or Hot).')
                return matches[0]
            if (category, name) in PROFILE_LABEL_FIELDS:
                if not field.verified_for(self.identity['build']):
                    raise RosterError(f'{name}: position choices are not verified for this game build.')
                options = next((item.get('options') for item in self.profile.document['Vitals']
                                if item.get('name') == name), None)
                matches = [code for label, code in (options or {}).items()
                           if label.casefold() == value.strip().casefold()]
                if len(matches) != 1:
                    raise RosterError(f'{name}: choose one of {", ".join(options or {})}.')
                return matches[0]
            if category == 'signatures':
                try:
                    native = signature_catalog.resolve(self.identity['build'], field, value)
                except RosterError:
                    native = None
                if native is not None:
                    # A contradictory user observation needs investigation, never
                    # silently replace it with an extracted ID (or vice versa).
                    observed = [entry['value'] for label, entry in self.catalog.values(
                        self.identity['build'], category, name).items()
                                if signature_catalog.label_key(label) == signature_catalog.label_key(value)]
                    if any(code != native for code in observed):
                        raise RosterError(f'{name}: learned and native animation IDs disagree; skipped.')
                    return native
            return self.catalog.resolve(self.identity['build'], category, name, value)
        return value

    def learn_value(self, document):
        player_id, category, name = (document.get(key) for key in ('player_id', 'category', 'field'))
        if not all(isinstance(value, str) for value in (player_id, category, name)):
            raise RosterError('A loaded player, category, and field are required.')
        field = self.profile.fields.get((category, name))
        if not self.identity or player_id not in self.records or not field or not field.writable or field.kind != 'bits':
            raise RosterError('Select a mapped numeric game field on a loaded player.')
        with self.memory.open() as process:
            if self._status(process) != self.identity:
                raise RosterError('Game connection changed. Reload the roster before learning names.')
            address = self.identity['base'] + int(player_id.split('-')[1]) * self.profile.stride
            current = process.read(address, self.profile.stride)
            snapshot = self.records[player_id]
            for offset, size in [(number(self.profile.base['Offset Last Name']), 40),
                                 (number(self.profile.base['Offset First Name']), 40)]:
                if current[offset:offset+size] != snapshot[offset:offset+size]:
                    raise RosterError('Player identity changed. Reload before learning a name.')
            value = field.decode(current)
        # Refresh only the learned field, retaining conflict checks for other values.
        refreshed = bytearray(snapshot)
        field.encode(refreshed, value)
        result = self.catalog.learn(self.identity['build'], category, name, document.get('label'), value, player_id)
        self.records[player_id] = bytes(refreshed)
        self.plans = {}
        return {'mapping': result, 'field_values': self.field_values(),
                'changes': [{'player_id': player_id, 'category': category, 'field': name, 'value': value}]}

    def preview(self, document):
        if not self.identity:
            raise RosterError('Load the game roster before planning changes.')
        if self.status() != self.identity:
            raise RosterError('Game connection changed. Reload its roster.')
        document = self.profile.canonical_document(document)
        changes, warnings, patches = [], [], []
        for player in document['players']:
            before = self.records.get(player['player_id'])
            if before is None:
                warnings.append(f"{player['name']}: no game record; merge TRC into the loaded game roster first.")
                continue
            body_requested = {name: value for name, value in player.get('vitals', {}).items()
                              if is_body_field('vitals', name) and value != self.body_values.get(player['player_id'], {}).get(name)}
            for name in list(player.get('vitals', {})):
                if is_body_field('vitals', name):
                    player['vitals'].pop(name)
            if player.get('vitals', {}).get('College / From') == self.college_labels.get(int.from_bytes(before[0xB0:0xB8], 'little')):
                player['vitals'].pop('College / From', None)
            after, edits, skipped = self.profile.patch(before, player, self.normalize_value, self.identity['build'])
            current_face = self.face_values.get(player['player_id'], {})
            face_requested = {name: value for name, value in (player.get(FACE_CATEGORY) or {}).items()
                              if value != current_face.get(name)}
            if face_requested:
                snapshot = self.face_snapshots.get(player['player_id'])
                for name, value in face_requested.items():
                    try:
                        if not snapshot:
                            raise RosterError('no validated face entry for this player')
                        if not self._face_write_allowed(name):
                            raise RosterError('read only; raw face bytes need research writes')
                        encode_face(snapshot['data'], {name: value})
                        edits.append({'category': FACE_CATEGORY, 'field': name, 'old': current_face[name], 'value': value})
                    except RosterError as error:
                        skipped.append(f'{name}: {error}; skipped.')
            if body_requested:
                try:
                    snapshot = self.body_snapshots.get(player['player_id'])
                    if not self.identity.get('body_writable') or not snapshot:
                        raise RosterError('no enabled memory mapping for this loaded Body structure')
                    with self.memory.open() as process:
                        model = read_body_model(process)
                    if model['fingerprint'] != self.identity.get('body_model_identity'):
                        raise RosterError('Body model changed; reload before previewing')
                    body_after = encode_body(snapshot['data'], body_requested, model)
                    old_values, new_values = decode_body(snapshot['data']), decode_body(body_after)
                    edits.extend({'category': 'vitals', 'field': name, 'old': old_values[name], 'value': new_values[name]}
                                 for name in body_requested if old_values[name] != new_values[name])
                except RosterError as error:
                    skipped.extend(f'{name}: {error}; skipped.' for name in body_requested)
            allowed = self.identity.get('writable_fields')
            if allowed is not None:
                allowed = {tuple(key) for key in allowed}
                for edit in edits:
                    if (edit['category'], edit['field']) not in allowed:
                        skipped.append(f"{edit['field']}: read only; not enabled for this build.")
                edits = [edit for edit in edits if (edit['category'], edit['field']) in allowed]
            changes.extend({'name': player['name'], 'player_id': player['player_id'], **edit} for edit in edits)
            warnings.extend(f"{player['name']}: {warning}" for warning in skipped)
            if before != after:
                patches.append({'player_id': player['player_id'], 'index': int(player['player_id'].split('-')[1]),
                                'before': before.hex(), 'after': after.hex()})
        for team in document['teams']:
            section = team.get('coaching', {})
            if not isinstance(section, dict) or not isinstance(section.get('values', {}), dict):
                raise RosterError('Team coaching values must be an object.')
            saved = self.team_snapshots.get(team['team_id'])
            for name, value in section.get('values', {}).items():
                known = name in COACH_FIELDS or name in COACH_CHOICE_FIELDS
                old = read_coach_value(saved['data'], name) if saved and known else None
                if value == old:
                    continue
                try:
                    value = coaching_value(name, value, self.identity['build'])
                    if value == old:
                        continue
                    if not saved or name not in saved.get('writable_fields', []):
                        raise RosterError('no independently owned, verified coach mapping')
                    changes.append({'team_id': team['team_id'], 'name': saved['name'], 'category': 'coaching',
                                    'field': name, 'old': old, 'value': value})
                except RosterError as error:
                    warnings.append(f"{team['name']} / {name}: {error}; skipped.")
        requested_coaching = [c for c in changes if 'team_id' in c]
        if requested_coaching:
            with self.memory.open() as process:
                if self._status(process) != self.identity:
                    raise RosterError('Game connection changed; reload the roster.')
                prepare_coaching(process, self.profile, self.team_ownership, self.team_snapshots, requested_coaching)
        if changes:
            warnings.append('Full display names, team assignments, metadata, unmapped hotzones, and raw Advanced fields remain local. First/last names and promoted mapped fields can be edited in their category tabs.')
        plan_id = secrets.token_urlsafe(24)
        self.plans = {plan_id: {'created': time.monotonic(), 'patches': patches, 'changes': changes}}
        return {'plan_id': plan_id, 'changes': self._public_changes(changes), 'warnings': warnings,
                'writes_enabled': self.identity['writes_enabled'],
                'can_apply': self.identity['can_write']}

    def _log(self, plan_id, status, plan, outcome):
        self.audit_path.parent.mkdir(parents=True, exist_ok=True)
        with self.audit_path.open('a', encoding='utf-8') as file:
            file.write(json.dumps({'time': time.time(), 'plan_id': plan_id, 'status': status,
                                   'outcome': outcome, **plan}) + '\n')
            file.flush()
            os.fsync(file.fileno())

    def history_state(self):
        return {'live_enabled': self.live_enabled, 'undo_count': len(self.undo_stack),
                'redo_count': len(self.redo_stack)}

    def set_live(self, enabled):
        if type(enabled) is not bool:
            raise RosterError('Live editing must be true or false.')
        if enabled:
            if not self.identity:
                raise RosterError('Load the game roster before starting live editing.')
            if not self.identity['can_write']:
                raise RosterError(f'NBA 2K27 build {self.identity["build"]} has no verified fields available for writes.')
            with self.memory.open(writable=True) as process:
                status = self._status(process)
                if status != self.identity:
                    raise RosterError('Game connection changed. Reload its roster.')
                # Explicitly starting live editing authorizes writes for this session/build.
                self.expected_build, self.enable_writes = status['build'], True
                self.identity = self._status(process)
            self.plans = {}
        self.live_enabled = enabled
        return {'status': self.status(), **self.history_state()}

    def edit_team(self, document):
        if not self.live_enabled:
            raise RosterError('Start live editing before changing game values.')
        identity, category, name = (document.get(key) for key in ('team_id', 'category', 'field'))
        if 'player_id' in document or not all(isinstance(v, str) for v in (identity, category, name)) or category != 'coaching':
            raise RosterError('A mapped team, coaching category and field are required.')
        saved = self.team_snapshots.get(identity)
        if not saved or name not in saved.get('writable_fields', []):
            raise RosterError('This coaching field is read only for the loaded team.')
        value = coaching_value(name, document.get('value'), self.identity['build'] if self.identity else None)
        old = read_coach_value(saved['data'], name)
        if 'expected' in document and (type(document['expected']) is not int or document['expected'] != old):
            raise RosterError('Another edit changed this coaching field; reload the roster.')
        if value == old:
            return {'changes': [], **self.history_state()}
        changes = [{'team_id': identity, 'category': 'coaching', 'field': name, 'old': old, 'value': value}]
        self._write_changes(changes, 'live')
        self.undo_stack.append(changes)
        self.redo_stack = []
        return {'changes': changes, **self.history_state()}

    def edit(self, document):
        if 'team_id' in document:
            return self.edit_team(document)
        if not self.live_enabled:
            raise RosterError('Start live editing before changing game values.')
        player_id, category, name = (document.get(key) for key in ('player_id', 'category', 'field'))
        if not all(isinstance(value, str) for value in (player_id, category, name)):
            raise RosterError('A player, category, and field are required.')
        body_field = is_body_field(category, name)
        face_field = is_face_field(category, name)
        field = self.profile.fields.get((category, name))
        if face_field:
            return self._edit_face(document, player_id, name)
        if not body_field and (not field or not field.writable):
            raise RosterError('This field is local only; no enabled game mapping.')
        snapshot = self.records.get(player_id)
        if snapshot is None:
            raise RosterError('This player is not mapped to the loaded game roster.')
        if body_field:
            body_snapshot = self.body_snapshots.get(player_id)
            if not self.identity.get('body_writable') or not body_snapshot:
                raise RosterError('Body editing requires a verified loaded Body structure. Reload the roster.')
            old = decode_body(body_snapshot['data']).get(name)
        else:
            old = field.decode(snapshot)
        if 'expected' in document and (self.normalize_value(category, name, document['expected']) if (category, name) == COLLEGE_FIELD else document['expected']) != old:
            raise RosterError('Another edit changed this field. Reload the game roster.')
        value = self.normalize_value(category, name, document.get('value'))
        if not body_field:
            check = bytearray(snapshot)
            field.encode(check, value)
            value = field.decode(check)
        if value == old:
            return {'changes': [], **self.history_state()}
        changes = [{'player_id': player_id, 'category': category, 'field': name, 'old': old, 'value': value}]
        self._write_changes(changes, 'live')
        self.undo_stack.append(changes)
        self.redo_stack = []
        return {'changes': self._public_changes(changes), **self.history_state()}

    def _face_write_allowed(self, name, status=None):
        status = status or self.identity
        if not (status and face_supported(status['build']) and
                name in (FACE_WRITABLE if self.face_research_writes else SLIDER_FIELDS)):
            return False
        allowed = status.get('writable_fields')
        return allowed is None or [FACE_CATEGORY, name] in allowed

    def _edit_face(self, document, player_id, name):
        if not self._face_write_allowed(name):
            raise RosterError('This face field is read only for this build; raw face bytes need research writes.')
        snapshot = self.face_snapshots.get(player_id)
        if snapshot is None:
            raise RosterError('Face editing requires a validated loaded face entry. Reload the roster.')
        old = decode_face(snapshot['data']).get(name)
        if 'expected' in document and document['expected'] != old:
            raise RosterError('Another edit changed this field. Reload the game roster.')
        value = document.get('value')
        encode_face(snapshot['data'], {name: value})  # validates before any write
        if value == old:
            return {'changes': [], **self.history_state()}
        changes = [{'player_id': player_id, 'category': FACE_CATEGORY, 'field': name, 'old': old, 'value': value}]
        self._write_changes(changes, 'live')
        self.undo_stack.append(changes)
        self.redo_stack = []
        return {'changes': changes, **self.history_state()}

    def undo(self, redo=False):
        stack = self.redo_stack if redo else self.undo_stack
        if not stack:
            raise RosterError('No game edit to redo.' if redo else 'No game edit to undo.')
        original = stack[-1]
        changes = [{**change, **({'restore_body': change['body_after']} if 'body_after' in change else {}),
                    **({'restore_face': change['face_after']} if 'face_after' in change else {})}
                   for change in original] if redo else [{**change, 'old': change['value'], 'value': change['old'],
                                          **({'restore_bytes': change['raw_before']} if 'raw_before' in change else {}),
                                          **({'restore_body': change['body_before']} if 'body_before' in change else {}),
                                          **({'restore_face': change['face_before']} if 'face_before' in change else {}),
                                          **({'restore_name_state': change['name_state_before']} if 'name_state_before' in change else {})}
                                         for change in reversed(original)]
        self._write_changes(changes, 'redo' if redo else 'undo')
        stack.pop()
        (self.undo_stack if redo else self.redo_stack).append(original)
        return {'changes': self._public_changes(changes), **self.history_state()}

    def apply(self, plan_id):
        plan = self.plans.pop(plan_id, None)
        if plan is None or time.monotonic() - plan['created'] > 300:
            raise RosterError('Plan expired. Preview game changes again.')
        if not plan['changes']:
            raise RosterError('No supported game changes to apply.')
        if self.identity is None:
            raise RosterError('Game connection changed. Reload its roster.')
        temporary_writes = not self.identity['writes_enabled']
        previous_build, previous_writes = self.expected_build, self.enable_writes
        if not self.identity['can_write']:
            raise RosterError(f'NBA 2K27 build {self.identity["build"]} has no verified fields available for writes.')
        try:
            if temporary_writes:
                with self.memory.open() as process:
                    status = self._status(process)
                    if status != self.identity:
                        raise RosterError('Game connection changed. Reload its roster.')
                    self.expected_build, self.enable_writes = status['build'], True
                    self.identity = self._status(process)
                    if not self.identity['writes_enabled']:
                        raise RosterError('This game build has no verified fields available for writes.')
            self._write_changes(plan['changes'], 'bulk', plan_id)
        finally:
            if temporary_writes:
                self.expected_build, self.enable_writes = previous_build, previous_writes
                if self.identity is not None:
                    self.identity['writes_enabled'] = False
        self.undo_stack.append(plan['changes'])
        self.redo_stack = []
        return {'applied': len(plan['changes']), 'changes': self._public_changes(plan['changes']), **self.history_state()}

    def _write_changes(self, changes, kind, transaction_id=None):
        if not self.identity or not self.identity['writes_enabled']:
            raise RosterError('Writes require enabled game editing. Start live editing or enable writes in Connection details.')
        grouped = {}
        team_changes = []
        allowed = self.identity.get('writable_fields')
        for change in changes:
            if 'team_id' in change:
                team_changes.append(change)
                continue
            if allowed is not None and [change['category'], change['field']] not in allowed:
                raise RosterError('This field is read only; it has not been verified or approved for this game build.')
            player_id = change['player_id']
            if player_id not in self.records:
                raise RosterError('Unknown game player record.')
            grouped.setdefault(player_id, []).append(change)
        with self.memory.open(writable=True) as process:
            status = self._status(process)
            if status != self.identity or not status['writes_enabled']:
                raise RosterError('Game connection changed. Reload the game roster before applying.')
            if any((c['category'], c['field']) == COLLEGE_FIELD for c in changes) and not status.get('college_writable'):
                raise RosterError('College / From catalog changed or is not validated; reload the roster.')
            requested_setter_fields = {(c['category'], c['field']) for c in changes} & SETTER_FIELDS.keys()
            # Other builds allow these record fields only through their own
            # pinned or automatic evidence (checked above via writable_fields).
            if status['build'].casefold() != SETTER_BUILD:
                requested_setter_fields = set()
            if requested_setter_fields and requested_setter_fields - verified_setter_fields(process, self.profile):
                raise RosterError('Named setter code, field layout, or accepted values changed; reload a supported build.')
            patches, refreshed, edits, refreshed_body, body_guards = [], {}, [], {}, []
            refreshed_face, face_guards = {}, []
            model = None
            owners = {}
            if any(is_face_field(c['category'], c['field']) for c in changes if 'player_id' in c):
                if not all(self._face_write_allowed(c['field'], status) for c in changes
                           if 'player_id' in c and is_face_field(c['category'], c['field'])):
                    raise RosterError('This face field is read only for this build; raw face bytes need research writes.')
                # Re-prove the whole array: every player still owns a distinct entry.
                validate_face_array({identity: int.from_bytes(process.read(
                    status['base'] + int(identity.split('-')[1]) * self.profile.stride + face_pointer_offset(status['build']), 8), 'little')
                    for identity in self.records}, status['base'], self._face_table_end(status['base'], self.records))
            if any(is_body_field(c['category'], c['field']) for c in changes):
                if not status.get('body_writable'):
                    raise RosterError('The loaded Body model is not verified for editing.')
                model = read_body_model(process)
                if model['fingerprint'] != status.get('body_model_identity'):
                    raise RosterError('The Body model changed. Reload the game roster.')
                for identity in self.records:
                    parent = status['base'] + int(identity.split('-')[1])*self.profile.stride
                    child = int.from_bytes(process.read(parent+BODY_POINTER, 8), 'little')
                    owners.setdefault(child, []).append(identity)

            def append_edits(address, before, after):
                offset = 0
                while offset < len(before):
                    if before[offset] == after[offset]:
                        offset += 1
                        continue
                    start = offset
                    while offset < len(before) and before[offset] != after[offset]:
                        offset += 1
                    edits.append((address+start, before[start:offset], after[start:offset]))

            coaching_regions, coaching_targets = [], {}
            if team_changes:
                coaching_regions, coaching_targets = prepare_coaching(process, self.profile, self.team_ownership,
                                                                      self.team_snapshots, team_changes)
                for region in coaching_regions:
                    append_edits(region['address'], region['before'], region['after'])
                    patches.append({**{k: v for k, v in region.items() if k not in ('before', 'after')},
                                    'region': 'coach', 'before': region['before'].hex(), 'after': region['after'].hex(),
                                    'ownership_fingerprint': self.team_ownership['fingerprint']})
            for player_id, fields in grouped.items():
                address = status['base'] + int(player_id.split('-')[1]) * self.profile.stride
                before = process.read(address, self.profile.stride)
                snapshot = self.records[player_id]
                # Guard player identity and requested values, not unrelated game caches.
                for offset, size in [(number(self.profile.base['Offset Last Name']), 40),
                                     (number(self.profile.base['Offset First Name']), 48)]:
                    if before[offset:offset + size] != snapshot[offset:offset + size]:
                        raise RosterError('Player record changed. Reload the game roster.')
                after = bytearray(before)
                body_fields = [c for c in fields if is_body_field(c['category'], c['field'])]
                if body_fields:
                    saved = self.body_snapshots.get(player_id)
                    current = snapshot_body(process, self.profile, before, address)
                    pointer, body_before = current['pointer'], current['data']
                    if not saved or current != saved:
                        raise RosterError('Body values or pointer changed. Reload the game roster.')
                    array_end = status['base'] + (max(int(i.split('-')[1]) for i in self.records)+1)*self.profile.stride
                    if (status['base']-BODY_SIZE < pointer < array_end or owners.get(pointer) != [player_id]):
                        raise RosterError('Body data is shared or overlaps player records; editing is disabled.')
                    old_values = decode_body(body_before)
                    for change in body_fields:
                        if old_values.get(change['field']) != change['old']:
                            raise RosterError('A Body value changed. Reload before applying.')
                    restores = {c['restore_body'] for c in body_fields if 'restore_body' in c}
                    if restores:
                        if len(restores) != 1 or any('restore_body' not in c for c in body_fields):
                            raise RosterError('Invalid internal Body recovery data.')
                        body_after = bytes.fromhex(restores.pop())
                        if (len(body_after) != BODY_SIZE or
                                body_span(body_after, model) != (int.from_bytes(body_after[2:4], 'little') & 0x7FFF)):
                            raise RosterError('Invalid Body recovery measurements.')
                        # Recovery may restore only the requested fields and
                        # the dependent span, including exact original floats.
                        allowed = {2, 3}
                        for change in body_fields:
                            if change['field'] == 'Height':
                                allowed.update((0, 1))
                            else:
                                offset = BODY_SCALES[change['field']][0]
                                allowed.update(range(offset, offset+4))
                        if (any(a != b and i not in allowed for i, (a, b) in enumerate(zip(body_before, body_after))) or
                                ((body_before[1] ^ body_after[1]) & 0x80) or ((body_before[3] ^ body_after[3]) & 0x80)):
                            raise RosterError('Body recovery would overwrite unrelated data.')
                    else:
                        body_after = encode_body(body_before, {c['field']: c['value'] for c in body_fields}, model)
                    new_values = decode_body(body_after)
                    for change in body_fields:
                        if new_values.get(change['field']) != change['value']:
                            raise RosterError('Body recovery value does not match the requested change.')
                        change.setdefault('body_before', body_before.hex())
                        change.setdefault('body_after', body_after.hex())
                    body_guards.append((address+BODY_POINTER, pointer))
                    append_edits(pointer, body_before, body_after)
                    patches.append({'player_id': player_id, 'region': 'body', 'address': pointer,
                                    'pointer_offset': BODY_POINTER, 'before': body_before.hex(), 'after': body_after.hex()})
                    refreshed_body[player_id] = {'pointer': pointer, 'data': body_after}
                face_fields = [c for c in fields if is_face_field(c['category'], c['field'])]
                if face_fields:
                    saved = self.face_snapshots.get(player_id)
                    current = snapshot_face(process, self.profile, before, address)
                    pointer, face_before = current['pointer'], current['data']
                    if not saved or current != saved:
                        raise RosterError('Face values or pointer changed. Reload the game roster.')
                    old_values = decode_face(face_before)
                    for change in face_fields:
                        if old_values.get(change['field']) != change['old']:
                            raise RosterError('A face value changed. Reload before applying.')
                    restores = {c['restore_face'] for c in face_fields if 'restore_face' in c}
                    if restores:
                        if len(restores) != 1 or any('restore_face' not in c for c in face_fields):
                            raise RosterError('Invalid internal face recovery data.')
                        face_after = bytes.fromhex(restores.pop())
                        allowed_bytes = {FACE_LAYOUT[c['field']][0] for c in face_fields}
                        if (len(face_after) != FACE_ENTRY or
                                any(a != b and i not in allowed_bytes
                                    for i, (a, b) in enumerate(zip(face_before, face_after)))):
                            raise RosterError('Face recovery would overwrite unrelated data.')
                    else:
                        face_after = encode_face(face_before, {c['field']: c['value'] for c in face_fields})
                    new_values = decode_face(face_after)
                    for change in face_fields:
                        if new_values.get(change['field']) != change['value']:
                            raise RosterError('Face recovery value does not match the requested change.')
                        change.setdefault('face_before', face_before.hex())
                        change.setdefault('face_after', face_after.hex())
                    face_guards.append((address + face_pointer_offset(status['build']), pointer))
                    append_edits(pointer, face_before, face_after)
                    patches.append({'player_id': player_id, 'region': 'face', 'address': pointer,
                                    'pointer_offset': face_pointer_offset(status['build']), 'before': face_before.hex(), 'after': face_after.hex()})
                    refreshed_face[player_id] = {'pointer': pointer, 'data': face_after}
                for change in fields:
                    if is_body_field(change['category'], change['field']) or is_face_field(change['category'], change['field']):
                        continue
                    field = self.profile.fields[change['category'], change['field']]
                    if (change['category'], change['field']) == COLLEGE_FIELD and (change['old'] not in self.college_catalog['names'] or change['value'] not in self.college_catalog['names']):
                        raise RosterError('College / From: reference is outside the validated catalog.')
                    if not field.verified_for(status['build']):
                        raise RosterError('This field is not mapped for the running game build.')
                    if field.allowed_values is not None and field.decode(before) not in field.allowed_values:
                        raise RosterError('The current field value is not recognized; validate it before editing.')
                    if change['category'] == 'vitals' and change['field'] in ('Injury 1 Duration Days', 'Injury 2 Duration Days'):
                        slot = 1 if change['field'] == 'Injury 1 Duration Days' else 2
                        active_type = self.profile.fields['advanced', f'INJURY{slot}TYPE'].decode(before)
                        active_status = self.profile.fields['advanced', f'INJURY{slot}STATUS'].decode(before)
                        duration = field.decode(before)
                        if not 1 <= active_type <= 156 or active_status not in (1, 4) or not duration or change['value'] <= 0:
                            raise RosterError('Create or clear injuries inside NBA 2K27; TRACE can adjust an existing active injury duration.')
                    if field.decode(before) != change['old']:
                        raise RosterError('Roster changed in an edited field; reload before applying.')
                    if field.kind == 'utf16':
                        change.setdefault('raw_before', before[field.offset:field.offset+field.size].hex())
                        state_fields = self._name_state_fields(status['build'])
                        if state_fields:
                            change.setdefault('name_state_before', {name: item.decode(after) for name, item in state_fields.items()})
                            if 'restore_name_state' in change:
                                restored_state = change['restore_name_state']
                                if not isinstance(restored_state, dict) or set(restored_state) != set(state_fields):
                                    raise RosterError('Invalid internal name state recovery data.')
                                for name, value in restored_state.items():
                                    state_fields[name].encode(after, value)
                            else:
                                flag = 'FIRSTNAMEVETTED' if change['field'] == 'First Name' else 'LASTNAMEVETTED'
                                state_fields[flag].encode(after, 1)
                                state_fields['FIRSTLASTNAMESID'].encode(after, 65535)
                    if 'restore_bytes' in change:
                        raw = bytes.fromhex(change['restore_bytes'])
                        if len(raw) != field.size or field.kind != 'utf16':
                            raise RosterError('Invalid internal name recovery data.')
                        after[field.offset:field.offset+field.size] = raw
                        if field.decode(after) != change['value']:
                            raise RosterError('Name recovery data does not match the requested value.')
                    else:
                        field.encode(after, change['value'])
                after = bytes(after)
                append_edits(address, before, after)
                patches.append({'player_id': player_id, 'before': before.hex(), 'after': after.hex()})
                refreshed[player_id] = after
            name_masks = []
            if status['array_source'] in ('validated build references', 'validated community path'):
                for address, old, new in edits:
                    index, offset = divmod(address-status['base'], self.profile.stride)
                    if 0 <= index < 128 and offset < 88:
                        name_masks.append((index, offset, min(len(new), 88-offset)))

            def transaction_status():
                if coaching_targets:
                    validate_coaching_context(process, self.profile, self.team_ownership, coaching_targets)
                if any(int.from_bytes(process.read(address, 8), 'little') != pointer for address, pointer in body_guards):
                    raise RosterError('Body pointer moved during the transaction.')
                if any(int.from_bytes(process.read(address, 8), 'little') != pointer for address, pointer in face_guards):
                    raise RosterError('Face pointer moved during the transaction.')
                return self._status(process, name_masks) if name_masks else self._status(process)

            guard_status = transaction_status() if name_masks else status
            if self._status(process) != status:
                raise RosterError('Player array moved. Reload the game roster.')
            transaction_id = transaction_id or secrets.token_urlsafe(24)
            plan = {'kind': kind, 'changes': changes, 'patches': patches}
            self._log(transaction_id, status, plan, 'started')
            attempted = []
            try:
                for address, old, new in edits:
                    if transaction_status() != guard_status:
                        raise RosterError('Game connection changed during the update.')
                    if process.read(address, len(old)) != old:
                        raise RosterError('A game value changed during the update.')
                    attempted.append((address, old, new))
                    process.write(address, new)
                    if process.read(address, len(new)) != new:
                        raise RosterError('Game memory verification failed.')
                for address, _, new in edits:
                    if process.read(address, len(new)) != new:
                        raise RosterError('A game value changed before verification finished.')
                for region in coaching_regions:
                    if process.read(region['address'], len(region['after'])) != region['after']:
                        raise RosterError('Coach data changed before verification finished.')
                for snapshot in refreshed_body.values():
                    if process.read(snapshot['pointer'], BODY_SIZE) != snapshot['data']:
                        raise RosterError('Body data changed before verification finished.')
                for snapshot in refreshed_face.values():
                    if process.read(snapshot['pointer'], FACE_ENTRY) != snapshot['data']:
                        raise RosterError('Face data changed before verification finished.')
                if transaction_status() != guard_status:
                    raise RosterError('Game connection changed before verification finished.')
                final_status = self._status(process) if name_masks else status
                if name_masks:
                    # Normal validation must accept the completed names too.
                    if ({k: v for k, v in final_status.items() if k != 'roster_identity'} !=
                            {k: v for k, v in status.items() if k != 'roster_identity'}):
                        raise RosterError('The renamed roster failed validation.')
                    if transaction_status() != guard_status:
                        raise RosterError('Game connection changed after name verification.')
                    for address, _, new in edits:
                        if process.read(address, len(new)) != new:
                            raise RosterError('A name value changed after verification.')
            except Exception as error:
                restored = True
                for address, old, _ in reversed(attempted):
                    try:
                        if transaction_status() != guard_status:
                            restored = False
                            break
                        process.write(address, old)
                        if process.read(address, len(old)) != old:
                            restored = False
                    except Exception:
                        restored = False
                self.invalidate()
                outcome = 'rolled-back' if restored else 'rollback-failed'
                self._log(transaction_id, status, plan, outcome)
                raise RosterError(f'Game update failed: {error} ({outcome}). Reload the game roster before continuing.') from error
            try:
                self._log(transaction_id, status, plan, 'applied')
            except OSError:
                self.invalidate()
                raise RosterError('Game values were applied, but the completion log could not be saved. Reload before continuing.')
        for region in coaching_regions:
            self.team_snapshots[region['team_id']]['data'] = region['after']
        self.records.update(refreshed)
        self.body_snapshots.update(refreshed_body)
        self.body_values.update({identity: decode_body(snapshot['data']) for identity, snapshot in refreshed_body.items()})
        self.face_snapshots.update(refreshed_face)
        self.face_values.update({identity: decode_face(snapshot['data']) for identity, snapshot in refreshed_face.items()})
        self.identity = final_status
        self.plans = {}
