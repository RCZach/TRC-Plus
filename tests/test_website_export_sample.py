"""Trace must keep accepting everything the Russell Cup website sends.

`fixtures/website_export_sample.json` is a copy of the website's own sample,
`TheRussellCup/logs/testdata/roster_export_sample.json`. The website builds it
from made-up players through its real export page, so it lists every name the
site can send. Do not edit it here: change the website, then copy the file.
"""

import json
from email.message import Message
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from trace_app.app import DEFAULT_PROFILE
from trace_app.coaching import COACHING_BUILDS, coaching_value
from trace_app.fields import RecordProfile
from trace_app.game import GameConnection
from trace_app.gameplan import PLAY_TYPES, STRATEGY_FIELDS, apply_gameplans
from trace_app.mappings import ValueCatalog
from trace_app.roster import RosterError
from trace_app.trc import merge_trc_with_scope
from trace_app.website import fetch_export_with_gameplans

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = Path(__file__).with_name('fixtures') / 'website_export_sample.json'
WEBSITE_SAMPLE = ROOT.parent / 'TheRussellCup' / 'logs' / 'testdata' / 'roster_export_sample.json'
SAMPLE = json.loads(FIXTURE.read_text(encoding='utf-8'))
EXPORT = SAMPLE['export']
# A build ID starts with the executable's timestamp, so the highest is newest.
BUILD = max(COACHING_BUILDS, key=lambda build: int(build.split(':')[0], 16)).upper()
STYLE_CATEGORIES = ('gear', 'accessories')
CATEGORIES = ('attributes', 'badges', 'tendencies', 'hotzones', 'signatures', 'vitals', *STYLE_CATEGORIES)


@pytest.fixture(scope='module')
def profile():
    return RecordProfile(json.loads(DEFAULT_PROFILE.read_text(encoding='utf-8')))


@pytest.fixture(scope='module')
def synced(profile):
    """Download and merge the sample the way a website sync does."""
    reply = BytesIO(json.dumps(EXPORT).encode('utf-8'))
    reply.headers = Message()
    reply.headers['Content-Type'] = 'application/json'
    with patch('trace_app.website.build_opener') as factory:
        factory.return_value.open.return_value = reply
        source, plans = fetch_export_with_gameplans([row['name'] for row in EXPORT['players']])
    warnings = []
    source = profile.canonical_document(source, conflict_warnings=warnings)
    game = {
        'name': 'Game roster',
        'players': [{'player_id': f'game-{index}', 'name': row['name'], 'team_id': 'game-team-1'}
                    for index, row in enumerate(EXPORT['players'])],
        'teams': [{'team_id': 'game-team-1', 'name': 'Game team',
                   'coaching': {'values': {field: 0 for field in STRATEGY_FIELDS.values()}}}],
    }
    merged, scope, merge_warnings = merge_trc_with_scope(source, game)
    return SimpleNamespace(plans=plans, merged=merged, scope=scope, warnings=warnings + merge_warnings)


def test_every_website_player_and_value_survives_the_sync(synced):
    assert synced.warnings == []
    assert len(synced.scope['players']) == len(EXPORT['players'])
    for sent, player in zip(EXPORT['players'], synced.scope['players']):
        assert sum(len(player[category]) for category in CATEGORIES) == sum(
            len(sent.get(category, {})) for category in CATEGORIES), sent['name']
        assert player['face'] == sent['face']


def test_every_website_value_can_be_written_on_the_newest_build(profile, synced):
    connection = SimpleNamespace(
        profile=profile, identity={'build': BUILD}, college_catalog=None,
        catalog=ValueCatalog(DEFAULT_PROFILE.with_name('field_values.json')))
    refused = []
    for player in synced.scope['players']:
        for category in CATEGORIES:
            for name, value in player[category].items():
                if category in STYLE_CATEGORIES:
                    # The website hides these until Trace has their value names.
                    if (category, name) not in profile.fields:
                        refused.append(f'{category} / {name}: unknown field')
                    continue
                try:
                    _, _, skipped = profile.patch(
                        bytes(profile.stride), {category: {name: value}},
                        lambda *args: GameConnection.normalize_value(connection, *args), BUILD)
                except RosterError as error:
                    skipped = [str(error)]
                refused.extend(f'{category} / {name} = {value!r}: {reason}' for reason in skipped)
    assert refused == []


def test_website_game_plan_applies_without_warnings(synced):
    assert len(synced.plans) == len(EXPORT['gameplans']) > 0
    _, scope, warnings, *_ = apply_gameplans(synced.plans, synced.merged, synced.scope, BUILD)
    assert warnings == []
    assert set(scope['teams'][0]['coaching']['values']) == set(STRATEGY_FIELDS.values())


def test_every_website_coaching_choice_and_play_type_is_known():
    choices = SAMPLE['choices']
    for key, options in choices['strategy'].items():
        for option in options:
            assert type(coaching_value(STRATEGY_FIELDS[key], option, BUILD)) is int
    assert set(choices['play_types']) <= set(PLAY_TYPES)


@pytest.mark.skipif(not WEBSITE_SAMPLE.exists(), reason='The website project is not beside this one.')
def test_sample_is_the_websites_current_one():
    assert SAMPLE == json.loads(WEBSITE_SAMPLE.read_text(encoding='utf-8')), (
        'The website sample changed. Copy it over tests/fixtures/website_export_sample.json and rerun.')
