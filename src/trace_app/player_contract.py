"""Read-only contract enum labels from the registered 2K27 reflection tables."""

CONTRACT_BUILD = '6ad2e48c:36532000'

# Symbols appear in this value order in the native name/CRC tables.
OPTIONS = ('No Option', 'Team Option', 'Player Option', 'Team Option 2')
INCENTIVES = ('None', 'MVP', 'DPOY', 'All-NBA First Team', 'All-NBA Second Team',
              'All-NBA Third Team', 'All-Defense', 'All-Star', 'Playoffs',
              'Conference Finals', 'NBA Finals', 'Championship')
PROMISES = ('None', 'Sign Buddy', 'Keep a Friend', 'Get Rid of Enemy',
            'Never Sign Enemy', 'Keep Player Until Retirement')
RESIGN_STATUS = ('None', 'Will Re-sign', 'Will Retire', 'Test Free Agency', 'Refuse to Re-sign')

ENUM_FIELDS = {
    'CONTRACTOPTION': ((880, 2, 21), OPTIONS),
    'EXTENSIONOPTION': ((888, 2, 7), OPTIONS),
    'CONTRACTINCENTIVETYPE1': ((512, 4, 0), INCENTIVES),
    'CONTRACTINCENTIVETYPE2': ((516, 4, 0), INCENTIVES),
    'CONTRACTINCENTIVETYPE3': ((520, 4, 0), INCENTIVES),
    'CONTRACTPROMISETYPE1': ((524, 3, 0), PROMISES),
    'CONTRACTPROMISETYPE2': ((524, 3, 3), PROMISES),
    'RESIGNSTATUS': ((748, 3, 1), RESIGN_STATUS),
}


def contract_labels(profile, build, advanced):
    if build.casefold() != CONTRACT_BUILD:
        return {}
    labels = {}
    for name, (layout, choices) in ENUM_FIELDS.items():
        field = profile.fields.get(('advanced', name))
        if not field or field.kind != 'bits' or (field.offset, field.bits, field.shift) != layout:
            continue
        value = advanced.get(name)
        if type(value) is int and 0 <= value < len(choices):
            labels[name] = {'value': value, 'label': choices[value]}
    return labels
