import importlib.util
import json
from pathlib import Path

from trace_app import signature_catalog
from trace_app.app import DEFAULT_PROFILE
from trace_app.fields import RecordProfile
from trace_app.mappings import expand_profile

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts' / 'export_animation_master_list.py'
BUILD = '6AFF76E7:42B86000'


def load_script():
    spec = importlib.util.spec_from_file_location('export_animation_master_list', SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_every_exported_label_resolves_to_its_id_in_trace():
    document = load_script().build_master_list(BUILD)
    profile = RecordProfile(expand_profile(json.loads(DEFAULT_PROFILE.read_text(encoding='utf-8'))))
    assert document['build'] == BUILD and len(document['fields']) == 72
    assert {field['group'] for field in document['fields']} <= set(document['groups'])
    for field in document['fields']:
        record = profile.fields['signatures', field['name']]
        labels = [choice['label'].casefold() for choice in field['choices']]
        assert len(labels) == len(set(labels)), field['name']
        for choice in field['choices']:
            assert signature_catalog.resolve(BUILD, record, choice['label']) == choice['id']
            assert choice['label_source'] in ('reference', 'symbol') and choice['symbol']


def test_menu_names_follow_the_confirmed_2k_screen_labels():
    fields = {field['name']: field for field in load_script().build_master_list(BUILD)['fields']}
    assert fields['Jumpshot Base']['menu_name'] == 'Lower/Base'
    assert fields['Dunk Package 1']['menu_name'] == 'Go-To Dunk Package'
    assert fields['Layup Package']['menu_name'] == 'Layup Package'
