"""Exact-build, read-only team rotation, staff and coach-default readouts.

All references are resolved from validated team membership at load time.
No team/staff write support is implied by displaying these values.
"""

import hashlib
import struct
import zlib
from collections import defaultdict

from .roster import RosterError

TEAM_BUILD = '6ad2e48c:36532000'
TEAM_STAFF_OFFSET = 0xF70
SPECIAL_TEAM_INDEX_OFFSET = 0x135C
ORIGINAL_TEAM_TYPE_OFFSET = 0x1338
# Schema order places OriginalId between ColorTertiary and AudioChantVariation.
# Keep this candidate separate until cross-roster captures confirm its meaning.
ORIGINAL_TEAM_ID_CANDIDATE_OFFSET = 0x1358
TEAM_DESERIALIZER_PROOF = (
    0x3A554E0, 24931, 'abe5b75ab41118dbe13310c3bfe98ec762c138af538600bf6af9ed212e9629f4',
)
STAFF_SIZE = 0x1A0
COACH_FIELDS = {'Help Defense': 357, 'Run Plays Frequency': 346, 'Zone Usage Frequency': 348, 'Tempo': 356, 'Off-ball Defense Aggressiveness': 340, 'On-ball Defense Aggressiveness': 341, 'Fastbreak': 342, 'Crash Boards': 343, 'Double Team Frequency': 347, 'Inside Shot Tendency': 349, 'Close Shot Tendency': 350, 'Mid-range Shot Tendency': 351, 'Three-point Shot Tendency': 352, 'Drive Tendency': 353, 'Post Up Tendency': 354, 'Alley-oop Tendency': 355}
CODE_PROOFS = {'TEAMDATA::SetLineupPlayerByIndex': (49386816, 1424, 'd0edb11ead13e2fde4e5c1ccadcfceba852ce5664f367619560953ea2340987d'), 'TEAMDATA::SetStaff_Internal': (49855904, 905, 'bfa49f588e871bc9b78fd2f66b53aaab389a4765299e20bd6e7d83514b6eb4cc'), 'STAFFDATA::SetCoachAttribute': (49808800, 584, '2428944047ae15a530df46485d138893b5c57a239a0fefadda3a34736a92822f'), 'PLAYERDATA::SetPlayingTime': (37055168, 211, '8c6571c5d7848e7ee9b434800b72241ede72305c2e890487c6053cdf989fa96f')}
PROPERTY_PROOFS = {'FirstName': (144900608, 'f52363a1a85ee84b50000000020000000010001601000100'), 'LastName': (144900648, 'de786068a85ee84b78000000020000000010001601000100'), 'Job': (144905888, '18a695c35d5ad41182010000010000000005000701000000'), 'HelpDefense': (144904488, 'c576b1af11c0ab8e65010000010000000008000401000000'), 'RunPlayTendency': (144904048, '8f28931011c0ab8e5a010000010000000008000401000000'), 'ZoneUsage': (144904128, '6942065c11c0ab8e5c010000010000000008000401000000'), 'Tempo': (144904448, '6bc474b511c0ab8e64010000010000000008000401000000'), 'STAFFDATA_JOB': (144899776, '7caf0dc80000000000000000d4433ce001000000000000003af650fa020000000000000010f68cf60300000000000000095eddcd0400000000000000cc24343805000000000000001f88e3e60600000000000000351d73aa0700000000000000887c3ead080000000000000008b84db009000000000000006c7d576a0a00000000000000eac966560b00000000000000f3244c3a0c000000000000005fd1bec70d0000000000000089b96c970e0000000000000033e8650e0f00000000000000a5d862791000000000000000064d06e71100000000000000629cb7fe1200000000000000d8cdbe671300000000000000a64524fd1400000000000000d97a0c031500000000000000cdacf2591600000000000000fe08374e170000000000000050c2e8ca1800000000000000de1b0a861900000000000000102dd37b1a00000000000000aa7cdae21b000000000000003c4cdd951c000000000000009fd9b90b1d0000000000000009e9be7c1e00000000000000b3b8b7e51f00000000000000'), 'OffBallDefAggressiveness': (144903808, '9b169fd811c0ab8e54010000010000000008000401000000'), 'OnBallDefAggressiveness': (144903848, 'e98a5bec11c0ab8e55010000010000000008000401000000'), 'Fastbreak': (144903888, 'a0ecadd011c0ab8e56010000010000000008000401000000'), 'Crashboard': (144903928, '780440f311c0ab8e57010000010000000008000401000000'), 'DoubleTeamTendency': (144904088, '4e82cb6b11c0ab8e5b010000010000000008000401000000'), 'ShotInsideTendency': (144904168, '8c07946511c0ab8e5d010000010000000008000401000000'), 'ShotCloseTendency': (144904208, '048beae511c0ab8e5e010000010000000008000401000000'), 'ShotMediumTendency': (144904248, '897bc59011c0ab8e5f010000010000000008000401000000'), 'ShotThreeTendency': (144904288, '9a684a6011c0ab8e60010000010000000008000401000000'), 'DriveTendency': (144904328, '630a1d0311c0ab8e61010000010000000008000401000000'), 'PostUpTendency': (144904368, 'a370941211c0ab8e62010000010000000008000401000000'), 'AlleyOopTendency': (144904408, '2a4c988d11c0ab8e63010000010000000008000401000000')}
STAFF_ROLES = ['COACH', 'SCOUT', 'TRAINER', 'GM', 'CFO', 'OWNER', 'HEAD_ASSISTANT', 'ASSISTANT_GM', 'SHOTDOCTOR', 'GUARDGURU', 'WINGWHISPERER', 'BIGMANCOACH', 'POSTDMASTER', 'PERIMETERDMASTER', 'DOMESTICSCOUT1', 'DOMESTICSCOUT2', 'DOMESTICSCOUT3', 'DOMESTICSCOUT4', 'FOREIGNSCOUT1', 'FOREIGNSCOUT2', 'STRENGTHTRAINER', 'STAMINATRAINER', 'SPORTSPSYCH', 'SPORTSSCIENCE', 'PHYSIO', 'SLEEPDOCTOR', 'FRONTOFFICEASSIST1', 'FRONTOFFICEASSIST2', 'FRONTOFFICEASSIST3', 'FRONTOFFICEASSIST4', 'FRONTOFFICEASSIST5', 'FRONTOFFICEASSIST6']



COACH_PROPERTY_NAMES = ('HelpDefense', 'RunPlayTendency', 'ZoneUsage', 'Tempo', 'OffBallDefAggressiveness', 'OnBallDefAggressiveness', 'Fastbreak', 'Crashboard', 'DoubleTeamTendency', 'ShotInsideTendency', 'ShotCloseTendency', 'ShotMediumTendency', 'ShotThreeTendency', 'DriveTendency', 'PostUpTendency', 'AlleyOopTendency')

# Each addition is named by its own reflection descriptor and written by the
# pinned native scalar setter; ratings are displayed under Staff.
COACH_RATING_FIELDS = ('Coach Offense', 'Coach Defense', 'Coach Business', 'Coach Training', 'Coach Charisma', 'Coach Analytics', 'Coach Potential')
COACH_FIELDS.update({'Lineup Form Factor': 345, 'Coach Offense': 362, 'Coach Defense': 363, 'Coach Business': 364, 'Coach Training': 365, 'Coach Charisma': 366, 'Coach Analytics': 367, 'Coach Potential': 305})
COACH_PROPERTY_NAMES += ('LineupFormFactor', 'Offense', 'Defense', 'Business', 'Training', 'Charisma', 'Analytics', 'GrowthPotential')
PROPERTY_PROOFS.update({
    'LineupFormFactor': (144904008, 'd7e1c60811c0ab8e59010000010000000008000401000000'),
    'Offense': (144904688, 'bdea8b9011c0ab8e6a010000010000000008000401000000'),
    'Defense': (144904728, 'e9cc181411c0ab8e6b010000010000000008000401000000'),
    'Business': (144904768, '6e0ca5f111c0ab8e6c010000010000000008000401000000'),
    'Training': (144904808, 'd9e8642c11c0ab8e6d010000010000000008000401000000'),
    'Charisma': (144904848, '115dacc011c0ab8e6e010000010000000008000401000000'),
    'Analytics': (144904888, '2b64336811c0ab8e6f010000010000000008000401000000'),
    'GrowthPotential': (144901328, 'e0e28efe81f32a0e30010000040000000008082401000000'),
})
CODE_PROOFS["STAFFDATA::SetAttribute"] = (49807680, 247, '1bd6fb20d665b1163e53cb6c70e561e8d1aabb7b037f2a48ae41f627a3395a1b')
DISPATCH_PROOFS = {
    'STAFFDATA::SetAttribute:0': (124993668, 28, 'de22b1c3a421a79348eb974c8b11a1aa60163b6ec9f7ebafc0def7914a0858ab'),
    'STAFFDATA::SetCoachAttribute:0': (124993820, 96, 'fd600301513d3dc693bb581c2809b4b2c4b829af20027220b4ac033abd4c7a19'),
    'STAFFDATA::SetCoachAttribute:1': (124993916, 28, '59f0844fedb712d956dc3eb9e2d54ba34e3b1931e67d3b27c50fcf411b8b3dc3'),
}

# The system setter stores an unsigned byte without additional receiver updates.
# TRACE intentionally accepts only 0–100, a subset of the native byte domain.
COACH_SYSTEM_FIELDS = ('Balanced Proficiency', 'Grit and Grind Proficiency', 'Pace and Space Proficiency', 'Perimeter Proficiency', 'Post Proficiency', 'Triangle Proficiency', 'Seven Seconds Proficiency', 'Defense First Proficiency')
COACH_RATING_FIELDS += COACH_SYSTEM_FIELDS
COACH_FIELDS.update({'Balanced Proficiency': 368, 'Grit and Grind Proficiency': 369, 'Pace and Space Proficiency': 370, 'Perimeter Proficiency': 371, 'Post Proficiency': 372, 'Triangle Proficiency': 373, 'Seven Seconds Proficiency': 374, 'Defense First Proficiency': 375})
COACH_PROPERTY_NAMES += ('SystemBalanced', 'SystemGritAndGrind', 'SystemPaceAndSpace', 'SystemPerimeter', 'SystemPost', 'SystemTriangle', 'SystemSevenSeconds', 'SystemDefenseFirst')
COACH_DIAGNOSTIC_PROPERTIES = {
    'BenchDepth': (0x158, 144903968, 'b6d6e90911c0ab8e58010000010000000008000401000000'),
    'BenchUtilization': (0x150, 144903648, 'db46c39411c0ab8e50010000010000000008000401000000'),
    'PreferencePlayerAge': (0x152, 144903728, '012bb8f111c0ab8e52010000010000000008000401000000'),
    'PreferenceSystemProficiency': (0x183, 144905968, '7ccd080d11c0ab8e83010000010000000008000401000000'),
}
PROPERTY_PROOFS.update({name: (rva, header) for name, (_, rva, header) in COACH_DIAGNOSTIC_PROPERTIES.items()})
POE_PROPERTIES = {
    'POEDefense': (144902888, 'f6fdbcb3ec374e4544010000040000000005002701000000'),
    'POEDefense2': (144902928, 'd955b84eec374e4544010000040000000005052701000000'),
    'POEDefense3': (144902968, '4f65bf39ec374e45440100000400000000050a2701000000'),
    'POEOffense': (144903008, 'a2db2f37ec374e45440100000400000000050f2701000000'),
    'POEOffense2': (144903048, '12533a22ec374e4544010000040000000005142701000000'),
    'POEOffense3': (144903088, '84633d55ec374e4544010000040000000005192701000000'),
}
PROPERTY_PROOFS.update(POE_PROPERTIES)
POE_LABELS = (
    'No Preference', 'Get to Basket', 'Get Shooters Open', 'Feed the Post',
    'Pick and Roll Offense', 'Neutral Offense Focus', 'Run Offense Through Scorer',
    'Patient Offense', 'Neutral Offense Tempo', 'Shoot at Will', 'Crash Offensive Boards',
    'Neutral Offense Rebound', 'Limit Transition', 'Protect Paint', 'Neutral Defense Focus',
    'Limit Perimeter Shots', 'Play Conservative', 'Neutral Defense Tempo', 'Play Physical',
    'Crash Defensive Boards', 'Neutral Defense Rebound', 'Run in Transition',
)
POE_TABLE_RVA = 144898928
POE_TABLE_HASH = '617bf3c47e9bc61613c7281afc99954bda279154bf9b9ed72ca044550f3d3f5e'
PROPERTY_PROOFS.update({
    'SystemBalanced': (144904928, 'a8e65d6e11c0ab8e70010000010000000008000401000000'),
    'SystemGritAndGrind': (144904968, '99d80f3511c0ab8e71010000010000000008000401000000'),
    'SystemPaceAndSpace': (144905008, '715ed12511c0ab8e72010000010000000008000401000000'),
    'SystemPerimeter': (144905048, '5855900f11c0ab8e73010000010000000008000401000000'),
    'SystemPost': (144905088, '4273363511c0ab8e74010000010000000008000401000000'),
    'SystemTriangle': (144905128, 'e7eabe7311c0ab8e75010000010000000008000401000000'),
    'SystemSevenSeconds': (144905168, '86493d1811c0ab8e76010000010000000008000401000000'),
    'SystemDefenseFirst': (144905208, '08413f2a11c0ab8e77010000010000000008000401000000'),
})
CODE_PROOFS["STAFFDATA::SetSystemAbilityByIndex"] = (49809696, 258, '8931d2da371500a7f1195718eda8651adf8ec86675731b3b86d28042c4d3d39f')
DISPATCH_PROOFS["STAFFDATA::SetSystemAbilityByIndex:0"] = (124993976, 32, '2a8ffba3a888c64440ef390d4e81c4bb9fa3e36e08b53e55082b6522c862d62f')

# Head coach Coaching -> Playbook selection: STAFFDATA PlaybookID, 9 bits at
# +0x122. Confirmed 2026-11-29 on 6AFF76E7 by switching one team between both
# '03 Lakers entries (230 and 57) with no other team changing. Read only.
PLAYBOOK_ID_OFFSET, PLAYBOOK_ID_BITS = 0x122, 9
PROPERTY_PROOFS['PlaybookID'] = (144901008, 'cf55ebac4aa0f99822010000020000000009001701000000')

# Build 6AFF76E7:42B86000. Located offline in the executable file, 2026-11-29:
# - All 47 property descriptors above, PlaybookID included, are byte-identical
#   at one uniform +0x22F90 shift.
# - The POE label table is byte-identical at the same shift.
# - Each code proof below was rebuilt from the saved 6AD2E48C instruction audit,
#   which matches the pinned old digest. It has a unique match in the new .text
#   when only RIP-relative and branch displacements are ignored. Each hash pins
#   the new build's own bytes.
# SetLineupPlayerByIndex is pinned separately (see its entry). The dispatch
# tables and the team deserializer were not relocated, so coach defaults
# ('coaching') and coaching writes stay off on this build. Rotation, staff, coach diagnostics,
# emphasis, and playbook are read only.
NEW_TEAM_BUILD = '6aff76e7:42b86000'
# Build 6B0F74C0:40DB1000. Located offline in the executable file, 2026-12-09:
# - All 47 property descriptors and the POE label table match at one uniform
#   +0x23F90 shift.
# - SetStaff_Internal, SetCoachAttribute, SetAttribute, SetSystemAbilityByIndex
#   and SetPlayingTime each have a unique match in .text for the 6AD2E48C audit
#   bytes with only RIP-relative and branch displacements masked.
# - SetLineupPlayerByIndex is again the only code referencing its name string;
#   its .pdata function is 1,646 bytes like 6AFF76E7's, the reference sits at
#   the same function offset (+0x11D), and the cmp r8d, 0x14 bound is present.
# - Each dispatch table is at the same-position RIP-relative lea. Its
#   table-relative entries, rebased to the 6AFF76E7 function and table
#   addresses, reproduce that build's pinned table digests exactly.
# Every hash pins this build's own bytes. Coach choices and coaching writes
# are enabled below and in coaching.py on readback evidence.
BUILD_6B0F74C0 = '6b0f74c0:40db1000'
PROPERTY_RVA_DELTAS = {TEAM_BUILD: 0, NEW_TEAM_BUILD: 0x22F90, BUILD_6B0F74C0: 0x23F90}
BUILD_CODE_PROOFS = {
    TEAM_BUILD: CODE_PROOFS,
    NEW_TEAM_BUILD: {
        'TEAMDATA::SetStaff_Internal': (49921024, 905, '198688c277ab4531bace300b13cc352e5156491ef070a424227de66bdef22080'),
        'STAFFDATA::SetCoachAttribute': (49872688, 584, '727b9c3f3d0c395afea4d7aad1f59b7e41c5888eeebf7f3c6be2fea8fc0a562f'),
        'STAFFDATA::SetAttribute': (49871568, 247, '42328bb06708b3d12f4539b3420dbaafef0dda9a9e702a7c6444521b4cb78235'),
        'STAFFDATA::SetSystemAbilityByIndex': (49873584, 258, 'd9315115fe5a14db5cbfad691556d68c621a3d51b725613a23298f4a1331bf79'),
        'PLAYERDATA::SetPlayingTime': (37106784, 211, 'cdc03b77d501ab8bd2c2c5ed8c7763a28bad788b672798d323d491b694672135'),
        # Recompiled in this build, so it is not byte-equivalent and has no masked
        # match. It is identified as the only code that references the
        # 'TEAMDATA::SetLineupPlayerByIndex' string (at 0x2F28F5D). It keeps the
        # same 5-way dispatch and 20-slot bound (cmp r8d, 0x14). The hash covers
        # the whole function per .pdata (0x2F28E40-0x2F294AE).
        'TEAMDATA::SetLineupPlayerByIndex': (49450560, 1646, 'fb3bc21028e14872a58464981208046325f195dc8c3a70b9b320e6decc177f0b'),
    },
    BUILD_6B0F74C0: {
        'TEAMDATA::SetStaff_Internal': (0x2F9BCD0, 905, '550e1c39bcaa8058080672d9ae569c5b19b23aabd6ec7c9cce9ee6be165f1599'),
        'STAFFDATA::SetCoachAttribute': (0x2F90000, 584, '879cf9f4b856bff875064fb657b0180028c217679a80fe4177dbfc71c0df3e92'),
        'STAFFDATA::SetAttribute': (0x2F8FBA0, 247, 'e1923b7aa7358750afe374cec6f8a1473296eefd9c6d4abf7f65c93c0d69cf74'),
        'STAFFDATA::SetSystemAbilityByIndex': (0x2F90380, 258, '26271f656ebda1ff50cdfb9a9707bf5697abe19d93713d1110994d4453b78404'),
        'PLAYERDATA::SetPlayingTime': (0x2363560, 211, '9f7d984cc1947c16e6f9d13ad7f42107b3b269944f65583767a0f98ae82f3813'),
        'TEAMDATA::SetLineupPlayerByIndex': (0x2F28F10, 1646, '110c714dd326599b4908ce863bcc473b05937da86bfdfd7eb99edb3b219358ab'),
    },
}
# 6AFF76E7 switch tables (2026-11-30, offline): each was found as the same-position
# RIP-relative lea in the relocated function. Every entry resolves to the same
# offset from the function start as in 6AD2E48C, so the property dispatch is
# unchanged. Pinned to the new bytes.
BUILD_DISPATCH_PROOFS = {
    TEAM_BUILD: DISPATCH_PROOFS,
    NEW_TEAM_BUILD: {
        'STAFFDATA::SetAttribute:0': (125117908, 28, '59523e19b07572fec808ff608ae667781e4697f1809d2114c040fdb53f0bc562'),
        'STAFFDATA::SetCoachAttribute:0': (125118060, 96, '00d61b3c87013660e230ad642537bb7b38a688d7ce716342e9cee28c14721049'),
        'STAFFDATA::SetCoachAttribute:1': (125118156, 28, '857205c0430f074ffbbad1c0f0b2c3d13eae793c6d74a93edc14d027870dc34f'),
        'STAFFDATA::SetSystemAbilityByIndex:0': (125118216, 32, 'd725ab3b650aea155bd67f5473199c243d08b4bf6de60203db7c82f4ebe67bda'),
    },
    BUILD_6B0F74C0: {
        'STAFFDATA::SetAttribute:0': (0x7753614, 28, '5fe7aa4b79544b0f982f4f98174f128a5d731115ae8b3ed124c1659355b9e3c2'),
        'STAFFDATA::SetCoachAttribute:0': (0x77536AC, 96, '03d8ff5b912534b8134d2ee3067b9a5bad75446b779331cf154fbe957bd81e54'),
        'STAFFDATA::SetCoachAttribute:1': (0x775370C, 28, 'de8466a81d19c5ce884b12e9097ebdeffb12b09c038fc34c1b615050283add40'),
        'STAFFDATA::SetSystemAbilityByIndex:0': (0x7753748, 32, 'd58cda63939761da1fa31bf907d16fdf43c04f2d8ef75d36f63fc08ec10a75df'),
    },
}
BUILD_DESERIALIZER_PROOFS = {TEAM_BUILD: TEAM_DESERIALIZER_PROOF}

# Coach choice fields written as masked bit fields of the head coach record.
# 6AD2E48C code: TEAMDATA::SetPlaybookID writes only (team +0xF70)[0] +0x122,
# masked to 9 bits, for IDs below 0x171. The POE copiers store each emphasis
# as a 5-bit slot of the +0x144 dword for values below 0x16, with no other side
# effects. Row-to-slot order was confirmed on 6AFF76E7 against the user's
# Coaching screen for Nick Nurse's 76ers (2026-11-29/30). Choices use the
# Russell Cup labels with the native IDs from docs/team-mapping-notes.md.
# Neither field type is writable on a build without a choice table here.
COACH_CHOICE_FIELDS = {  # name: (offset, size, shift, bits, native upper bound)
    'Playbook': (0x122, 2, 0, 9, 0x171),
    'Offensive Focus': (0x144, 4, 15, 5, 0x16),
    'Offensive Tempo': (0x144, 4, 20, 5, 0x16),
    'Offensive Rebounding': (0x144, 4, 25, 5, 0x16),
    'Defensive Focus': (0x144, 4, 0, 5, 0x16),
    'Defensive Aggression': (0x144, 4, 5, 5, 0x16),
    'Defensive Rebounding': (0x144, 4, 10, 5, 0x16),
}
_PLAYBOOK_LABELS = (
    [(name, index) for index, name in enumerate((
        '76ers', 'Bucks', 'Bulls', 'Cavaliers', 'Celtics', 'Clippers', 'Grizzlies', 'Hawks', 'Heat', 'Hornets',
        'Jazz', 'Kings', 'Knicks', 'Lakers', 'Magic', 'Mavericks', 'Nets', 'Nuggets', 'Pacers', 'Pelicans',
        'Pistons', 'Raptors', 'Rockets', 'Spurs', 'Suns', 'Thunder', 'Timberwolves', 'Trailblazers', 'Warriors'))] +
    [('Wizards', 38), ('Standard', 39), ('Team Playbook 1', 57), ('Team Playbook 2', 58),
     ('65 Celtics', 65), ('65 Lakers', 66), ('71 Bucks', 67), ('71 Lakers', 68), ('71 Hawks', 69), ('72 Lakers', 70),
     ('85 76ers', 147), ('85 Bucks', 148), ('86 Bulls', 149), ('86 Hawks', 151), ('89 Bulls', 154),
     ('90 Cavaliers', 155), ('91 Hawks', 156), ('91 Bulls', 159), ('91 Warriors', 164), ('91 Trailblazers', 178),
     ('93 Bulls', 184), ('93 Hornets', 185), ('94 Rockets', 186), ('94 Nuggets', 187),
     ('95 Knicks (might get banned)', 188), ('95 Magic', 189), ('96 Bulls', 190), ('96 Sonics', 191),
     ('98 Bulls', 192), ('98 Jazz', 193), ('98 Lakers', 194), ('00 Raptors', 198), ('01 76ers', 199),
     # '03 Lakers' is the historical entry (230), confirmed live. 57 is the
     # first team slot, which this roster happens to display as '03 Lakers.
     ('03 Mavericks', 229), ('03 Lakers', 230), ('03 Sonics', 231), ('03 Wizards', 232), ('04 Timberwolves', 235),
     ('06 Lakers', 239), ('06 Heat', 241), ('07 Cavaliers', 242), ('07 Lakers', 243), ('08 Celtics', 246),
     ('08 Lakers', 248), ('10 Lakers', 262), ('13 Heat', 283), ('82 Georgetown', 314), ('82 North Carolina', 315),
     ('84 Team USA', 316), ('84 NBA Stars', 317), ('88 Hawks', 318), ('88 Lakers', 319),
     ('Freelance Practice', 330), ('Midnight', 331)])
COACH_CHOICES = {
    NEW_TEAM_BUILD: {
        'Playbook': dict(_PLAYBOOK_LABELS),
        'Offensive Focus': {'No Preference': 0, 'Get To The Basket': 1, 'Get Shooters Open': 2, 'Feed The Post': 3,
                            'Pick & Roll Offense': 4, 'Neutral Offensive Focus': 5, 'Play Through Star': 6},
        'Offensive Tempo': {'No Preference': 0, 'Patient Offense': 7, 'Average Tempo': 8, 'Shoot At Will': 9},
        'Offensive Rebounding': {'No Preference': 0, 'Crash Offensive Glass': 10,
                                 'Some Crash, Others Run Back': 11, 'Limit Transition': 12},
        'Defensive Focus': {'No Preference': 0, 'Protect The Paint': 13, 'Neutral Defensive Focus': 14,
                            'Limit Perimeter Shots': 15},
        'Defensive Aggression': {'No Preference': 0, 'Conservative Defense': 16,
                                 'Neutral Defensive Aggression': 17, 'Play Physical Defense': 18},
        'Defensive Rebounding': {'No Preference': 0, 'Crash Defensive Glass': 19, 'Some Crash, Others Run': 20,
                                 'Run In Transition': 21},
    },
}

# Same native playbook/emphasis IDs on 6B0F74C0: journaled 6AFF76E7 choices
# (e.g. Bulls playbook 57 and all six emphasis slots, Raptors playbook 18)
# read back unchanged, and every team's values are inside the native bounds.
COACH_CHOICES[BUILD_6B0F74C0] = COACH_CHOICES[NEW_TEAM_BUILD]


def coach_choice_options(build, name):
    return COACH_CHOICES.get((build or '').casefold(), {}).get(name)


def read_coach_value(raw, name):
    if name in COACH_CHOICE_FIELDS:
        offset, size, shift, bits, _ = COACH_CHOICE_FIELDS[name]
        return (int.from_bytes(raw[offset:offset + size], 'little') >> shift) & ((1 << bits) - 1)
    return raw[COACH_FIELDS[name]]


def write_coach_value(buffer, name, value):
    if name in COACH_CHOICE_FIELDS:
        offset, size, shift, bits, _ = COACH_CHOICE_FIELDS[name]
        mask = ((1 << bits) - 1) << shift
        word = int.from_bytes(buffer[offset:offset + size], 'little')
        buffer[offset:offset + size] = ((word & ~mask) | (value << shift)).to_bytes(size, 'little')
    else:
        buffer[COACH_FIELDS[name]] = value


def coach_value_recognized(build, raw, name):
    """True when the current value is inside the native setter's own bound."""
    if name in COACH_CHOICE_FIELDS:
        return coach_choice_options(build, name) is not None and read_coach_value(raw, name) < COACH_CHOICE_FIELDS[name][4]
    return raw[COACH_FIELDS[name]] <= 100
BUILD_POE_TABLES = {build: POE_TABLE_RVA + delta for build, delta in PROPERTY_RVA_DELTAS.items()}


def property_matches(name, raw):
    expected = bytes.fromhex(PROPERTY_PROOFS[name][1])
    if name in COACH_PROPERTY_NAMES or name in COACH_DIAGNOSTIC_PROPERTIES:
        # Startup resolves uint8_t/uint32_t aliases to canonical u8/u32.
        return (len(raw) == 24 and raw[:4] == expected[:4] and raw[8:] == expected[8:] and
                int.from_bytes(raw[4:8], 'little') in
                ((zlib.crc32(b'uint32_t'), zlib.crc32(b'u32')) if name == 'GrowthPotential' else
                 (zlib.crc32(b'uint8_t'), zlib.crc32(b'u8'))))
    return raw == expected


# Masked displacement ranges and dispatch-table lea operands of each team code
# proof, derived offline with capstone from the 6B0F74C0 functions pinned in
# BUILD_CODE_PROOFS (2026-12-13). Shipped as data, so relocation needs no
# disassembler: (size, ((start, length), ...), ((start, length, offset, table), ...)).
TEAM_CODE_SHAPE = {
    'TEAMDATA::SetLineupPlayerByIndex': (1646, (
        (24, 4), (33, 4), (57, 4), (69, 4), (83, 1), (96, 4), (111, 4), (127, 4), (142, 4), (158, 4), (173, 4),
        (189, 1), (194, 4), (227, 4), (239, 4), (267, 4), (274, 4), (281, 4), (288, 4), (296, 4), (303, 1),
        (322, 1), (336, 1), (350, 1), (365, 4), (380, 4), (389, 4), (402, 4), (409, 4), (416, 4), (429, 4),
        (438, 4), (448, 1), (477, 4), (486, 1), (492, 4), (528, 4), (533, 4), (561, 1), (563, 4), (591, 1),
        (593, 1), (616, 1), (618, 1), (638, 1), (640, 1), (655, 1), (666, 4), (671, 4), (694, 4), (712, 4),
        (719, 4), (733, 4), (751, 4), (770, 1), (787, 1), (789, 4), (828, 1), (839, 4), (848, 1), (853, 1),
        (873, 1), (892, 1), (894, 1), (908, 1), (920, 1), (929, 1), (933, 1), (939, 1), (949, 4), (986, 1),
        (996, 4), (1005, 1), (1010, 1), (1030, 1), (1050, 1), (1052, 1), (1066, 1), (1078, 1), (1087, 1),
        (1091, 1), (1108, 1), (1121, 4), (1133, 4), (1158, 4), (1191, 4), (1203, 4), (1231, 4), (1238, 4),
        (1245, 4), (1252, 4), (1260, 4), (1268, 4), (1273, 4), (1281, 4), (1314, 4), (1326, 4), (1354, 4),
        (1361, 4), (1368, 4), (1375, 4), (1383, 4), (1391, 4), (1396, 4), (1404, 4), (1437, 4), (1449, 4),
        (1477, 4), (1484, 4), (1491, 4), (1498, 4), (1506, 4), (1514, 4), (1519, 4), (1527, 4), (1560, 4),
        (1572, 4), (1600, 4), (1607, 4), (1614, 4), (1621, 4), (1629, 4), (1637, 4), (1642, 4),
    ), ()),
    'TEAMDATA::SetStaff_Internal': (905, (
        (52, 4), (85, 4), (94, 4), (101, 4), (109, 4), (117, 4), (130, 4), (145, 4), (176, 4), (196, 4),
        (217, 4), (235, 4), (268, 4), (288, 4), (308, 4), (323, 4), (342, 4), (364, 4), (375, 4), (445, 4),
        (457, 4), (485, 4), (492, 4), (499, 4), (506, 4), (511, 4), (519, 4), (525, 4), (532, 4), (547, 4),
        (559, 4), (566, 4), (581, 4), (587, 4), (594, 4), (609, 4), (628, 4), (678, 4), (697, 4), (739, 1),
        (747, 4), (756, 1), (760, 4), (801, 4), (813, 4), (825, 4), (853, 4), (860, 4), (872, 4), (884, 4),
    ), ()),
    'STAFFDATA::SetCoachAttribute': (584, (
        (19, 4), (34, 1), (38, 4), (50, 4), (63, 4), (80, 4), (92, 4), (120, 4), (127, 4), (134, 4), (142, 4),
        (150, 4), (157, 1), (164, 4), (173, 4), (196, 1), (200, 4), (212, 4), (225, 4), (242, 4), (254, 4),
        (282, 4), (289, 4), (296, 4), (304, 4), (311, 1), (319, 4), (340, 4), (352, 4), (364, 4), (376, 4),
        (388, 4), (400, 4), (412, 4), (424, 4), (436, 4), (448, 1), (457, 1), (466, 1), (475, 1), (484, 1),
        (493, 1), (502, 1), (511, 1), (520, 1), (529, 1), (538, 1), (547, 1), (556, 1), (565, 1),
    ), ((170, 7, 3, 'STAFFDATA::SetCoachAttribute:0'), (316, 7, 3, 'STAFFDATA::SetCoachAttribute:1'),)),
    'PLAYERDATA::SetPlayingTime': (211, (
        (55, 4), (67, 4), (84, 4), (106, 1), (128, 4), (140, 4), (168, 4), (175, 4), (182, 4), (189, 4),
        (194, 4), (201, 1),
    ), ()),
    'STAFFDATA::SetAttribute': (247, (
        (19, 4), (34, 1), (38, 4), (50, 4), (63, 4), (80, 4), (92, 4), (120, 4), (127, 4), (134, 4), (142, 4),
        (149, 1), (155, 1), (162, 4), (183, 1), (192, 1), (201, 1), (210, 1), (219, 1), (228, 1),
    ), ((159, 7, 3, 'STAFFDATA::SetAttribute:0'),)),
    'STAFFDATA::SetSystemAbilityByIndex': (258, (
        (8, 1), (14, 4), (127, 4), (140, 4), (152, 4), (165, 4), (182, 4), (194, 4), (222, 4), (229, 4),
        (236, 4), (244, 4), (251, 1),
    ), ((11, 7, 3, 'STAFFDATA::SetSystemAbilityByIndex:0'),)),
}
# Builds whose team code is masked-equivalent to the shape above: 6B0F74C0,
# plus new builds whose functions relocated against it at runtime.
TEAM_SHAPE_BUILDS = {BUILD_6B0F74C0}
PINNED_TEAM_BUILDS = frozenset({TEAM_BUILD, NEW_TEAM_BUILD, BUILD_6B0F74C0})


def team_code_patterns(process):
    """The running build's own team proof code and normalized dispatch tables.

    Every function is checked against its pinned digest first. Dispatch entries
    are stored as offsets from their function, the form a relocated build must
    reproduce exactly. Returns None unless this build has the full shipped shape.
    """
    build = process.build.casefold()
    code, dispatch = BUILD_CODE_PROOFS.get(build), BUILD_DISPATCH_PROOFS.get(build)
    if (build not in TEAM_SHAPE_BUILDS or not code or not dispatch or set(code) != set(TEAM_CODE_SHAPE) or
            set(dispatch) != set(DISPATCH_PROOFS) or build not in COACH_CHOICES or build not in PROPERTY_RVA_DELTAS):
        return None
    functions, tables = {}, {}
    for name, (rva, size, digest) in code.items():
        raw = process.read(process.module_base + rva, size)
        if size != TEAM_CODE_SHAPE[name][0] or hashlib.sha256(raw).hexdigest() != digest:
            return None
        functions[name] = raw.hex()
    for key, (rva, size, digest) in dispatch.items():
        raw = process.read(process.module_base + rva, size)
        if size % 4 or hashlib.sha256(raw).hexdigest() != digest:
            return None
        function = code[key.rsplit(':', 1)[0]][0]
        tables[key] = [rva + entry - function for entry in struct.unpack(f'<{size // 4}i', raw)]
    return {'code': functions, 'dispatch': tables, 'choices': COACH_CHOICES[build]}


def relocate_team_proofs(text_rva, text, data_sections, patterns, read):
    """Relocate the team proofs on a new build. Read only; fails closed.

    text is the module's .text bytes at text_rva; data_sections is a list of
    (rva, bytes) for the other sections; read(rva, size) reads module bytes.
    Each function needs exactly one masked match, each dispatch table exactly
    one lea and identical function-relative entries, and every property
    descriptor plus the emphasis label table one uniform shift.
    """
    from .build_support import masked_find
    if not patterns or set(patterns.get('code', {})) != set(TEAM_CODE_SHAPE):
        return None
    code, table_rvas = {}, {}
    for name, (size, masked, operands) in TEAM_CODE_SHAPE.items():
        old = bytes.fromhex(patterns['code'][name])
        if len(old) != size:
            return None
        hits = masked_find(text, old, masked)
        if len(hits) != 1:
            return None
        raw = text[hits[0]:hits[0] + size]
        rva = text_rva + hits[0]
        code[name] = (rva, size, hashlib.sha256(raw).hexdigest())
        for start, length, offset, key in operands:
            if key in table_rvas:
                return None
            table_rvas[key] = (rva + start + length + struct.unpack_from('<i', raw, start + offset)[0], rva)
    reference_tables = patterns.get('dispatch') or {}
    if set(table_rvas) != set(DISPATCH_PROOFS) or set(reference_tables) != set(DISPATCH_PROOFS):
        return None
    dispatch = {}
    for key, (table, function) in table_rvas.items():
        size = 4 * len(reference_tables[key])
        raw = read(table, size)
        if len(raw) != size or [table + entry - function for entry in struct.unpack(f'<{size // 4}i', raw)] != \
                reference_tables[key]:
            return None
        dispatch[key] = (table, size, hashlib.sha256(raw).hexdigest())
    anchor_rva, anchor = PROPERTY_PROOFS['FirstName'][0], bytes.fromhex(PROPERTY_PROOFS['FirstName'][1])
    deltas = set()
    for rva, blob in data_sections:
        position = blob.find(anchor)
        while position >= 0:
            delta = rva + position - anchor_rva
            if all(property_matches(name, read(proof_rva + delta, len(encoded) // 2))
                   for name, (proof_rva, encoded) in PROPERTY_PROOFS.items()):
                deltas.add(delta)
            position = blob.find(anchor, position + 1)
    if len(deltas) != 1:
        return None
    delta = deltas.pop()
    if hashlib.sha256(read(POE_TABLE_RVA + delta, 12 * len(POE_LABELS))).hexdigest() != POE_TABLE_HASH:
        return None
    choices = patterns.get('choices') or {}
    if set(choices) != set(COACH_CHOICE_FIELDS):
        return None
    return {'code': code, 'dispatch': dispatch, 'delta': delta, 'choices': choices}


def register_team_proofs(build, proofs):
    """Pin a new build's relocated team proofs for this session."""
    build = build.casefold()
    if build in PINNED_TEAM_BUILDS:
        return
    BUILD_CODE_PROOFS[build] = {name: tuple(value) for name, value in proofs['code'].items()}
    BUILD_DISPATCH_PROOFS[build] = {key: tuple(value) for key, value in proofs['dispatch'].items()}
    PROPERTY_RVA_DELTAS[build] = proofs['delta']
    BUILD_POE_TABLES[build] = POE_TABLE_RVA + proofs['delta']
    COACH_CHOICES[build] = {name: dict(options) for name, options in proofs['choices'].items()}
    TEAM_SHAPE_BUILDS.add(build)


def unregister_team_proofs(build):
    build = build.casefold()
    if build in PINNED_TEAM_BUILDS:
        return
    for table in (BUILD_CODE_PROOFS, BUILD_DISPATCH_PROOFS, PROPERTY_RVA_DELTAS, BUILD_POE_TABLES, COACH_CHOICES):
        table.pop(build, None)
    TEAM_SHAPE_BUILDS.discard(build)


def verified_team_sections(process, profile):
    build = process.build.casefold()
    if build not in BUILD_CODE_PROOFS or profile.stride != 0x4F8:
        return set()
    code_ok, property_ok = {}, {}
    build_code = BUILD_CODE_PROOFS[build]
    for name in CODE_PROOFS:
        if name not in build_code:
            code_ok[name] = False
            continue
        rva, size, digest = build_code[name]
        try:
            raw = process.read(process.module_base + rva, size)
            code_ok[name] = len(raw) == size and hashlib.sha256(raw).hexdigest() == digest
        except (RosterError, OSError):
            code_ok[name] = False
    delta = PROPERTY_RVA_DELTAS[build]
    for name, (rva, encoded) in PROPERTY_PROOFS.items():
        expected = bytes.fromhex(encoded)
        try:
            raw = process.read(process.module_base + rva + delta, len(expected))
            property_ok[name] = property_matches(name, raw)
        except (RosterError, OSError):
            property_ok[name] = False
    dispatch_proofs = BUILD_DISPATCH_PROOFS.get(build)
    dispatch_ok = dispatch_proofs is not None
    for rva, size, digest in (dispatch_proofs or {}).values():
        try:
            dispatch_ok = dispatch_ok and hashlib.sha256(process.read(process.module_base + rva, size)).hexdigest() == digest
        except (RosterError, OSError):
            dispatch_ok = False
    enabled = set()
    if build in BUILD_DESERIALIZER_PROOFS:
        rva, size, digest = BUILD_DESERIALIZER_PROOFS[build]
        try:
            raw = process.read(process.module_base + rva, size)
            if len(raw) == size and hashlib.sha256(raw).hexdigest() == digest:
                enabled.add('special_team_index')
        except (RosterError, OSError):
            pass
    field = profile.fields.get(('advanced', 'PLAYINGTIME'))
    if (code_ok['TEAMDATA::SetLineupPlayerByIndex'] and code_ok['PLAYERDATA::SetPlayingTime'] and field and
            (field.offset, field.bits, field.shift, field.kind) == (0x12C, 7, 15, 'bits')):
        enabled.add('rotation')
    if (code_ok['TEAMDATA::SetStaff_Internal'] and
            all(property_ok.get(k) for k in ('FirstName', 'LastName', 'Job', 'STAFFDATA_JOB'))):
        enabled.add('staff')
        if all(property_ok[name] for name in COACH_DIAGNOSTIC_PROPERTIES):
            enabled.add('coach_diagnostics')
        if all(property_ok[name] for name in POE_PROPERTIES):
            try:
                table = process.read(process.module_base + BUILD_POE_TABLES[build], 12 * len(POE_LABELS))
                if hashlib.sha256(table).hexdigest() == POE_TABLE_HASH:
                    enabled.add('coach_emphasis')
            except (RosterError, OSError):
                pass
        if property_ok.get('PlaybookID'):
            enabled.add('coach_playbook')
        if (code_ok['STAFFDATA::SetCoachAttribute'] and code_ok['STAFFDATA::SetAttribute'] and
                code_ok['STAFFDATA::SetSystemAbilityByIndex'] and dispatch_ok and
                all(property_ok.get(k) for k in COACH_PROPERTY_NAMES)):
            enabled.add('coaching')
    return enabled


def staff_readout(raw, role):
    if len(raw) != STAFF_SIZE or raw[0x182] & 31 != role:
        return None
    names = []
    try:
        for start in (0x50, 0x78):
            text = raw[start:start+40].decode('utf-16-le')
            if '\0' not in text:
                return None
            name = text.split('\0', 1)[0].strip()
            if any(not c.isprintable() for c in name):
                return None
            names.append(name)
    except UnicodeError:
        return None
    full = ' '.join(n for n in names if n)
    if not full:
        return None
    return {'role_code': role, 'role': STAFF_ROLES[role], 'name': full}


def populate_team_sections(process, profile, base, players, records, teams, snapshots=None):
    if not teams or not players:
        return
    enabled = verified_team_sections(process, profile)
    if not enabled:
        return
    groups = defaultdict(list)
    for player in players:
        if player.get('team_id'):
            groups[player['team_id']].append(player)
    for team in teams:
        group = groups[team['team_id']]
        if not group:
            continue
        pointer = int.from_bytes(records[group[0]['player_id']][0x60:0x68], 'little')
        if not 0x10000 <= pointer <= 0x7FFFFFFFFFFF - (SPECIAL_TEAM_INDEX_OFFSET + 1) or pointer % 8:
            continue
        try:
            header = process.read(pointer, 0x358)
            expected = {base + p['metadata']['game_index'] * profile.stride for p in group}
            members = [v for v in struct.unpack_from('<20Q', header) if v]
            if len(set(members)) != len(members) or set(members) != expected:
                continue
            by_address = {base + p['metadata']['game_index'] * profile.stride: p['player_id'] for p in group}
            fresh_records = {}
            for address in expected:
                row = process.read(address, profile.stride)
                snapshot = records[by_address[address]]
                if row[:0x58] != snapshot[:0x58] or row[0x60:0x68] != pointer.to_bytes(8, 'little'):
                    break
                fresh_records[address] = row
            if len(fresh_records) != len(expected):
                continue
            sections = {}
            identity_bytes = None
            if 'special_team_index' in enabled:
                try:
                    size = SPECIAL_TEAM_INDEX_OFFSET - ORIGINAL_TEAM_TYPE_OFFSET + 1
                    raw_identity = process.read(pointer + ORIGINAL_TEAM_TYPE_OFFSET, size)
                    if len(raw_identity) == size:
                        identity_bytes = raw_identity
                except (RosterError, OSError):
                    pass
            if 'rotation' in enabled:
                field = profile.fields['advanced', 'PLAYINGTIME']
                minutes = {by_address[address]: field.decode(fresh_records[address]) for address in members}
                sections['rotation'] = {'player_ids': [by_address[a] for a in members], 'minutes': minutes,
                                        'total_minutes': sum(minutes.values()), 'read_only': True, 'source': 'game'}
            coach, coach_pointer = None, None
            coach_diagnostics = None
            coach_emphasis = None
            coach_playbook = None
            if 'staff' in enabled:
                try:
                    slots_raw = process.read(pointer + TEAM_STAFF_OFFSET, 32 * 8)
                    staff, coach = [], None
                    for role, child in enumerate(struct.unpack('<32Q', slots_raw)):
                        if not 0x10000 <= child <= 0x7FFFFFFFFFFF - STAFF_SIZE or child % 8:
                            continue
                        try:
                            raw = process.read(child, STAFF_SIZE)
                            entry = staff_readout(raw, role)
                            if not entry or process.read(child, STAFF_SIZE) != raw:
                                continue
                            staff.append(entry)
                            if role == 0:
                                coach = (entry, raw)
                                coach_pointer = child
                        except (RosterError, OSError):
                            continue
                    if process.read(pointer + TEAM_STAFF_OFFSET, len(slots_raw)) == slots_raw:
                        sections['staff'] = {'entries': staff, 'read_only': True, 'source': 'game'}
                        if 'coach_diagnostics' in enabled and coach:
                            coach_diagnostics = {name: coach[1][offset]
                                                 for name, (offset, _, _) in COACH_DIAGNOSTIC_PROPERTIES.items()}
                        if 'coach_emphasis' in enabled and coach:
                            packed = int.from_bytes(coach[1][0x144:0x148], 'little')
                            coach_emphasis = {}
                            for slot, name in enumerate(POE_PROPERTIES):
                                value = (packed >> (5 * slot)) & 31
                                entry = {'value': value}
                                if value < len(POE_LABELS):
                                    entry['label'] = POE_LABELS[value]
                                coach_emphasis[name] = entry
                        if 'coach_playbook' in enabled and coach:
                            raw_id = int.from_bytes(coach[1][PLAYBOOK_ID_OFFSET:PLAYBOOK_ID_OFFSET + 2], 'little')
                            coach_playbook = raw_id & ((1 << PLAYBOOK_ID_BITS) - 1)
                        if 'coaching' in enabled and coach:
                            values = {name: coach[1][offset] for name, offset in COACH_FIELDS.items()
                                      if coach[1][offset] <= 100}
                            choices = {}
                            for name in COACH_CHOICE_FIELDS:
                                options = coach_choice_options(process.build, name)
                                needed = 'coach_playbook' if name == 'Playbook' else 'coach_emphasis'
                                if options and needed in enabled:
                                    choices[name] = options
                                    values[name] = read_coach_value(coach[1], name)
                            sections['coaching'] = {'values': values, 'coach': coach[0]['name'],
                                                    'read_only': True, 'source': 'coach_defaults',
                                                    'field_order': list(choices) + list(COACH_FIELDS),
                                                    'rating_fields': list(COACH_RATING_FIELDS)}
                            if choices:
                                sections['coaching']['choices'] = choices
                except (RosterError, OSError, struct.error):
                    pass
            # Avoid combining a moved team or changed minutes with old members.
            if process.read(pointer, len(header)) != header:
                continue
            stable = True
            for address, before in fresh_records.items():
                after = process.read(address, profile.stride)
                if (after[:0x58] != before[:0x58] or after[0x60:0x68] != before[0x60:0x68] or
                        ('rotation' in enabled and profile.fields['advanced', 'PLAYINGTIME'].decode(after) !=
                         profile.fields['advanced', 'PLAYINGTIME'].decode(before))):
                    stable = False
                    break
            if stable:
                if coach_diagnostics is not None:
                    team.setdefault('metadata', {})['coach_property_diagnostics'] = coach_diagnostics
                if coach_emphasis is not None:
                    team.setdefault('metadata', {})['coach_emphasis_diagnostics'] = coach_emphasis
                if coach_playbook is not None:
                    team.setdefault('metadata', {})['coach_playbook_id'] = coach_playbook
                if identity_bytes is not None:
                    try:
                        if process.read(pointer + ORIGINAL_TEAM_TYPE_OFFSET, len(identity_bytes)) == identity_bytes:
                            metadata = team.setdefault('metadata', {})
                            metadata['special_team_data_index'] = int.from_bytes(identity_bytes[-1:], 'little', signed=True)
                            original_type = (int.from_bytes(identity_bytes[:4], 'little') >> 15) & 0x3F
                            if original_type < 0x24:
                                metadata['original_team_type'] = original_type
                            start = ORIGINAL_TEAM_ID_CANDIDATE_OFFSET - ORIGINAL_TEAM_TYPE_OFFSET
                            metadata['original_team_id_candidate'] = int.from_bytes(identity_bytes[start:start + 2], 'little')
                    except (RosterError, OSError):
                        pass
                team.update(sections)
                if snapshots is not None and 'coaching' in sections:
                    snapshots[team['team_id']] = {'team_pointer': pointer, 'coach_pointer': coach_pointer,
                        'team_signature': header[:160] + header[0x2FA:0x358], 'data': coach[1],
                        'name': team['name'], 'coach': coach[0]['name']}
        except (RosterError, OSError, ValueError, struct.error):
            continue
    # Invalidate just these derived sections if code/metadata changed mid-load.
    if verified_team_sections(process, profile) != enabled:
        if snapshots is not None:
            snapshots.clear()
        for team in teams:
            for key in ('rotation', 'coaching', 'staff'):
                team.pop(key, None)
            for key in ('special_team_data_index', 'original_team_type', 'original_team_id_candidate',
                        'coach_property_diagnostics', 'coach_emphasis_diagnostics', 'coach_playbook_id'):
                team.get('metadata', {}).pop(key, None)

