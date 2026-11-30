import json
from dataclasses import replace

from trace_app.app import DEFAULT_PROFILE
from trace_app.fields import RecordProfile
from trace_app.player_contract import CONTRACT_BUILD, contract_labels


def test_contract_labels_require_exact_layout_and_keep_unknown_codes_raw():
    profile = RecordProfile(json.loads(DEFAULT_PROFILE.read_bytes()))
    raw = {'CONTRACTOPTION': 0, 'EXTENSIONOPTION': 3, 'CONTRACTINCENTIVETYPE1': 7,
           'CONTRACTPROMISETYPE1': 7, 'SALARYYEAR1': 6_300_000}
    assert contract_labels(profile, CONTRACT_BUILD.upper(), raw) == {
        'CONTRACTOPTION': {'value': 0, 'label': 'No Option'},
        'EXTENSIONOPTION': {'value': 3, 'label': 'Team Option 2'},
        'CONTRACTINCENTIVETYPE1': {'value': 7, 'label': 'All-Star'},
    }
    field_key = ('advanced', 'EXTENSIONOPTION')
    profile.fields[field_key] = replace(profile.fields[field_key], shift=6)
    assert 'EXTENSIONOPTION' not in contract_labels(profile, CONTRACT_BUILD, raw)
    assert contract_labels(profile, 'other', raw) == {}
