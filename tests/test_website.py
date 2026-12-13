import json
from email.message import Message
from io import BytesIO
from threading import Thread
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from unittest.mock import Mock, patch

import pytest

from trace_app.app import DEFAULT_PROFILE, create_server
from trace_app.fields import RecordProfile
from trace_app.mappings import ValueCatalog
from trace_app.roster import RosterError
from trace_app.trc import merge_trc_with_scope
from trace_app.website import EXPORT_URL, NoRedirects, fetch_export


def test_import_endpoint_reports_duplicate_slot_without_aborting_other_players(tmp_path):
    game = Mock()
    game.profile = RecordProfile(json.loads(DEFAULT_PROFILE.read_text(encoding='utf-8')))
    workspace = tmp_path / 'roster.json'
    server = create_server(0, workspace, game=game)
    try:
        # Exercise the real handler without a client socket: some managed
        # Windows environments block loopback clients even though binding works.
        handler = server.RequestHandlerClass.__new__(server.RequestHandlerClass)
        handler.server = server
        handler.headers = Message()
        handler.headers['Host'] = f'127.0.0.1:{server.server_port}'
        replies = []
        handler.reply = lambda status, body: replies.append((status, body))
        handler.path = '/api/session'
        handler.do_GET()
        token = replies[-1][1]['token']
        payload = {'merge': True, 'document': {
            'Player A': {'Signatures': {'Dunk Package 1': 'Elite Contact Dunks Off Two',
                                       'Go-To Dunk Package': 'Elite Contact Dunks Off One',
                                       'Dunk Package 2': 'Pro Contact Dunks Off Two'}},
            'Player B': {'Attributes': {'Speed': 90}}},
            'target': {'players': [
                {'player_id': 'game-1', 'name': 'Player A', 'signatures': {'Dunk Package 1': 166}},
                {'player_id': 'game-2', 'name': 'Player B', 'attributes': {'Speed': 75}}], 'teams': []}}
        body = json.dumps(payload).encode()
        handler.path = '/api/import'
        handler.headers['X-Editor-Token'] = token
        handler.headers['Content-Length'] = str(len(body))
        handler.rfile = BytesIO(body)
        handler.do_POST()
        status, result = replies[-1]
        assert status == 200
        assert len(result['warnings']) == 1 and 'Player A' in result['warnings'][0]
        assert 'Dunk Package 1' in result['warnings'][0]
        assert result['roster']['players'][0]['signatures']['Dunk Package 1'] == 166
        assert result['sync_roster']['players'][0]['signatures'] == {'Dunk Package 2': 'Pro Contact Dunks Off Two'}
        assert result['roster']['players'][1]['attributes']['Speed'] == 90
        assert result['matched_player_ids'] == ['game-1', 'game-2']
        assert not workspace.exists() and not game.mock_calls
    finally:
        server.server_close()


def response(document, content_type='application/json'):
    result = BytesIO(json.dumps(document).encode())
    result.headers = Message()
    result.headers['Content-Type'] = content_type
    return result


def test_fetches_full_roster_and_handles_empty_roster():
    with patch('trace_app.website.build_opener') as factory:
        factory.return_value.open.return_value = response({'name': 'TRC full roster', 'players': [
            {'player_id': '42', 'name': 'Custom Player', 'attributes': {'Speed': 80}},
        ], 'teams': []})
        roster = fetch_export(['Custom Player'])
        assert roster['players'][0]['attributes']['Speed'] == 80
        assert roster['players'][0]['player_id'] == '42'
        request = factory.return_value.open.call_args.args[0]
        assert request.full_url == EXPORT_URL
        assert request.get_method() == 'POST'
        assert json.loads(request.data) == {'names': ['Custom Player']}
        assert request.get_header('Authorization') is None
        factory.return_value.open.return_value = response({'players': [], 'teams': []})
        assert fetch_export(['Nobody Here'])['players'] == []


def test_empty_loaded_roster_does_not_fetch():
    with patch('trace_app.website.build_opener') as factory:
        assert fetch_export([])['players'] == []
        factory.assert_not_called()


def test_apostrophe_variant_reaches_merge_and_refuses_ambiguous_matches():
    player = {'player_id': 'game-1', 'name': "Custom O'Keefe", 'attributes': {'Speed': 25}}
    target = {'players': [player], 'teams': []}
    curly = {'player_id': 'trc-1', 'name': 'Custom O’Keefe', 'attributes': {'Speed': 76}}
    straight = {'player_id': 'trc-2', 'name': player['name'], 'attributes': {'Speed': 90}}
    with patch('trace_app.website.build_opener') as factory:
        opener = factory.return_value.open
        for loaded_name in (player['name'], curly['name']):
            opener.return_value = response({'players': [curly], 'teams': []})
            merged, scope, warnings = merge_trc_with_scope(fetch_export([loaded_name]), target)
            assert set(json.loads(opener.call_args.args[0].data)['names']) == {player['name'], curly['name']}
            assert warnings == []
            assert merged['players'][0]['player_id'] == 'game-1'
            assert scope['players'][0]['attributes']['Speed'] == 76
        with patch('trace_app.website.MAX_QUERY_BYTES', 38):
            opener.side_effect = [response({'players': [straight], 'teams': []}),
                                  response({'players': [curly], 'teams': []})]
            merged, scope, warnings = merge_trc_with_scope(fetch_export([player['name']]), target)
            assert all(len(call.args[0].data) <= 38 for call in opener.call_args_list[-2:])
        assert warnings == [f"{player['name']}: ambiguous name; skipped."]
        assert merged['players'][0]['attributes']['Speed'] == 25
        assert scope['players'][0]['attributes'] == {}


def test_suffix_punctuation_variants_fetch_only_requested_multiword_names():
    with patch('trace_app.website.build_opener') as factory:
        factory.return_value.open.return_value = response({'players': [
            {'player_id': '9988', 'name': 'Zachary James Jr', 'attributes': {'Speed': 80}},
            {'player_id': '9762', 'name': 'Colton Fishscale Barkberg'},
        ], 'teams': []})
        roster = fetch_export(['Zachary James Jr.', 'Colton Fishscale Barkberg'])
        request = factory.return_value.open.call_args.args[0]
    assert json.loads(request.data)['names'] == [
        'Zachary James Jr.', 'Colton Fishscale Barkberg', 'Zachary James Jr']
    assert [player['name'] for player in roster['players']] == [
        'Zachary James Jr', 'Colton Fishscale Barkberg']


def test_confirmed_colton_alias_queries_exact_website_name():
    with patch('trace_app.website.build_opener') as factory:
        factory.return_value.open.return_value = response({'players': [
            {'player_id': '9762', 'name': 'Colton Fishscale Barkberg',
             'attributes': {'Passing Vision': 99}},
        ], 'teams': []})
        roster = fetch_export(['Colton Fishcale Barkberg'])
        request = factory.return_value.open.call_args.args[0]
    assert json.loads(request.data)['names'] == ['colton fishscale barkberg']
    assert roster['players'][0]['name'] == 'Colton Fishscale Barkberg'
    assert roster['players'][0]['attributes']['Passing Vision'] == 99


def test_rejects_unrequested_players():
    with patch('trace_app.website.build_opener') as factory:
        factory.return_value.open.return_value = response({'players': [
            {'player_id': '42', 'name': 'Different Player'},
        ], 'teams': []})
        with pytest.raises(RosterError, match='outside the loaded roster'):
            fetch_export(['Custom Player'])


def test_large_loaded_roster_is_fetched_in_one_filtered_request():
    names = [f'Player {number}' for number in range(90)]
    with patch('trace_app.website.build_opener') as factory:
        factory.return_value.open.return_value = response({'players': [
            {'player_id': '89', 'name': 'Player 89'},
        ], 'teams': []})
        roster = fetch_export(names)
        request = factory.return_value.open.call_args.args[0]
        factory.return_value.open.assert_called_once()
    assert json.loads(request.data)['names'] == names
    assert [player['name'] for player in roster['players']] == ['Player 89']


@pytest.mark.parametrize('document,content_type', [('<html>Login</html>', 'text/html'),
                                                 ([], 'application/json'),
                                                 ({'Player': {'Attributes': {'Speed': 999}}}, 'application/json')])
def test_invalid_website_response_is_rejected(document, content_type):
    with patch('trace_app.website.build_opener') as factory:
        factory.return_value.open.return_value = response(document, content_type)
        with pytest.raises(RosterError):
            fetch_export(['Custom Player'])


def test_network_failures_size_limit_and_redirects_are_reported():
    with patch('trace_app.website.build_opener') as factory:
        factory.return_value.open.side_effect = URLError('offline')
        with pytest.raises(RosterError, match='Could not reach'):
            fetch_export(['Custom Player'])
        factory.return_value.open.side_effect = HTTPError(EXPORT_URL, 403, 'Denied', {}, None)
        with pytest.raises(RosterError, match='HTTP 403'):
            fetch_export(['Custom Player'])
        factory.return_value.open.side_effect = None
        factory.return_value.open.return_value = response({'Player': {}})
        with patch('trace_app.website.MAX_EXPORT_BYTES', 5):
            with pytest.raises(RosterError, match='128 MB'):
                fetch_export(['Custom Player'])
    with pytest.raises(RosterError, match='redirected'):
        NoRedirects().redirect_request(None, None, 302, '', {}, 'http://elsewhere/')


def test_website_api_requires_session_and_does_not_save_or_write(tmp_path):
    data = tmp_path / 'roster.json'
    game = Mock()
    game.profile.canonical_document = lambda roster: roster
    server = create_server(0, data, game=game)
    worker = Thread(target=server.serve_forever, daemon=True)
    worker.start()
    base = f'http://127.0.0.1:{server.server_port}'
    try:
        with urlopen(base + '/api/session') as stream:
            session = json.load(stream)
        with patch('trace_app.app.fetch_export_with_gameplans', return_value=({'players': [], 'teams': []}, [])) as fetch:
            for token, expected_status in [('wrong', 403), (session['token'], 200)]:
                request = Request(base + '/api/trc/export', data=b'{"names":["Custom Player"]}', headers={'X-Editor-Token': token})
                if expected_status == 403:
                    with pytest.raises(HTTPError) as denied:
                        urlopen(request)
                    assert denied.value.code == 403
                    fetch.assert_not_called()
                else:
                    with urlopen(request) as stream:
                        reply = json.load(stream)
                        assert reply['roster']['players'] == [] and reply['gameplans'] == []
            fetch.assert_called_once_with(['Custom Player'])
        assert not data.exists()
        assert not game.mock_calls
    finally:
        server.shutdown()
        server.server_close()
        worker.join()


def test_trc_match_endpoint_uses_confirmed_alias_without_guessing_duplicates(tmp_path):
    server = create_server(0, tmp_path / 'roster.json')
    worker = Thread(target=server.serve_forever, daemon=True)
    worker.start()
    base = f'http://127.0.0.1:{server.server_port}'
    try:
        with urlopen(base + '/api/session') as stream:
            token = json.load(stream)['token']
        payload = {'source_names': ['Colton Fishscale Barkberg', 'Colton Fishscale Barkberger'],
                   'players': [{'player_id': 'game-1', 'name': 'Colton Fishcale Barkberg'}]}
        request = Request(base + '/api/trc/matches', data=json.dumps(payload).encode(),
                          headers={'Content-Type': 'application/json', 'X-Editor-Token': token})
        with urlopen(request) as stream:
            assert json.load(stream)['matched_player_ids'] == ['game-1']
        payload['players'].append({'player_id': 'game-2', 'name': 'Colton Fishscale Barkberg'})
        request = Request(base + '/api/trc/matches', data=json.dumps(payload).encode(),
                          headers={'Content-Type': 'application/json', 'X-Editor-Token': token})
        with urlopen(request) as stream:
            assert json.load(stream)['matched_player_ids'] == []
    finally:
        server.shutdown()
        server.server_close()
        worker.join()


def test_trc_shoe_alias_overwrites_game_value_before_canonicalization(tmp_path):
    game = Mock()
    game.profile = RecordProfile(json.loads(DEFAULT_PROFILE.read_text(encoding='utf-8')))
    server = create_server(0, tmp_path / 'roster.json', game=game)
    worker = Thread(target=server.serve_forever, daemon=True)
    worker.start()
    base = f'http://127.0.0.1:{server.server_port}'
    try:
        with urlopen(base + '/api/session') as stream:
            token = json.load(stream)['token']
        document = {
            'merge': True,
            'document': {'players': [{'player_id': 'trc-1', 'name': 'Adrian Higgins',
                                      'gear': {'Shoe Away': 'Kobe XI All Star'},
                                      'attributes': {'Pass Vision': 75}}], 'teams': []},
            'target': {'players': [{'player_id': 'game-1', 'name': 'Adrian Higgins',
                                   'gear': {'Shoe Away Style': 123, 'Shoe Home Style': 456},
                                   'attributes': {'Passing Vision': 25}}], 'teams': []},
        }
        request = Request(base + '/api/import', data=json.dumps(document).encode(),
                          headers={'Content-Type': 'application/json', 'X-Editor-Token': token})
        with urlopen(request) as stream:
            result = json.load(stream)
        assert result['warnings'] == []
        assert result['matched_player_ids'] == ['game-1']
        assert result['roster']['players'][0]['gear'] == {
            'Shoe Away Style': 'Kobe XI All Star', 'Shoe Home Style': 456}
        assert result['sync_roster']['players'][0]['gear'] == {
            'Shoe Away Style': 'Kobe XI All Star'}
        assert result['roster']['players'][0]['attributes'] == {'Passing Vision': 75}
        assert result['sync_roster']['players'][0]['attributes'] == {'Passing Vision': 75}
        catalog = ValueCatalog(DEFAULT_PROFILE.parent / 'field_values.json')
        _, changes, skipped = game.profile.patch(
            bytes(game.profile.stride), result['sync_roster']['players'][0],
            lambda category, name, value: (catalog.resolve('6AD2E48C:36532000', category, name, value)
                                           if category == 'gear' else value),
            '6AD2E48C:36532000',
        )
        assert changes == [{'field': 'Passing Vision', 'category': 'attributes', 'old': 25, 'value': 75}]
        assert any('Shoe Away Style' in warning and 'no verified game ID' in warning for warning in skipped)
        assert not game.mock_calls
    finally:
        server.shutdown()
        server.server_close()
        worker.join()


def test_website_face_section_reaches_the_sync_preview_scope_only_when_set():
    target = {'players': [{'player_id': 'game-1', 'name': 'Face Player', 'face': {'UpperNoseWidth': 5.0,
                                                                                    'BrowProminence': 64}},
                          {'player_id': 'game-2', 'name': 'Plain Player', 'face': {'UpperNoseWidth': 7}}],
              'teams': []}
    with patch('trace_app.website.build_opener') as factory:
        factory.return_value.open.return_value = response({'name': 'TRC full roster', 'players': [
            {'player_id': '1', 'name': 'Face Player', 'attributes': {}, 'face': {'UpperNoseWidth': 15}},
            # Never edited on the website: an empty section changes nothing.
            {'player_id': '2', 'name': 'Plain Player', 'attributes': {}, 'face': {}},
        ], 'teams': []})
        source = fetch_export(['Face Player', 'Plain Player'])
    assert source['players'][0]['face'] == {'UpperNoseWidth': 15}
    merged, scope, warnings = merge_trc_with_scope(source, target)
    assert warnings == []
    assert merged['players'][0]['face'] == {'UpperNoseWidth': 15, 'BrowProminence': 64}
    assert [player['face'] for player in scope['players']] == [{'UpperNoseWidth': 15}, {}]
    assert merged['players'][1]['face'] == {'UpperNoseWidth': 7}


@pytest.mark.parametrize('face', [[], 'HeadWidth', 3])
def test_malformed_website_face_section_is_skipped_with_a_warning(face):
    target = {'players': [{'player_id': 'game-1', 'name': 'Face Player', 'face': {'HeadWidth': 4}}], 'teams': []}
    source = {'players': [{'player_id': '1', 'name': 'Face Player', 'face': face}], 'teams': []}
    merged, scope, warnings = merge_trc_with_scope(source, target)
    assert warnings == ['Face Player: TRC face values must be an object; face skipped.']
    assert merged['players'][0]['face'] == {'HeadWidth': 4} and scope['players'][0]['face'] == {}


def test_name_keyed_trc_export_accepts_a_face_section():
    from trace_app.trc import import_document
    roster = import_document({'Face Player': {'Face': {'HeadWidth': 12}}})
    assert roster['players'][0]['face'] == {'HeadWidth': 12}
    assert 'Face' not in roster['players'][0]['metadata']['trc_extra']


def test_trc_shorts_and_paired_accessory_names_reach_the_profile_fields():
    profile = RecordProfile(json.loads(DEFAULT_PROFILE.read_text(encoding='utf-8')))
    source = {'players': [{'player_id': 'trc-1', 'name': 'Shorts Player',
                           'gear': {'Shorts': 'Compression Shorts', 'Shorts Frequency': 'Often',
                                    'Shorts Home Color': 'White', 'Shorts Away Color': 'Black',
                                    'Shoe Home': 'Kobe XI All Star'},
                           'accessories': {'Arm Frequency Paired': 'Yes', 'Knee Frequency Paired': 'No',
                                           'Leg Frequency Paired': 'Yes', 'Headband': 'None'}}], 'teams': []}
    player = profile.canonical_document(source)['players'][0]
    # Shorts controls are accessories in the game profile.
    assert player['gear'] == {'Shoe Home Style': 'Kobe XI All Star'}
    assert player['accessories'] == {
        'Shorts Items': 'Compression Shorts', 'Shorts Item Frequency': 'Often',
        'Shorts Items Home Color': 'White', 'Shorts Items Away Color': 'Black',
        'Is Arm Frequency Paired': 'Yes', 'Is Knee Frequency Paired': 'No',
        'Is Leg Frequency Paired': 'Yes', 'Headband': 'None'}


def test_moved_shorts_value_conflicting_with_an_accessory_value_is_skipped():
    profile = RecordProfile(json.loads(DEFAULT_PROFILE.read_text(encoding='utf-8')))
    source = {'players': [{'player_id': 'trc-1', 'name': 'Shorts Player',
                           'gear': {'Shorts Home Color': 'White'},
                           'accessories': {'Shorts Items Home Color': 'Black'}}], 'teams': []}
    warnings = []
    player = profile.canonical_document(source, conflict_warnings=warnings)['players'][0]
    assert 'Shorts Items Home Color' not in player['accessories'] and player['gear'] == {}
    assert len(warnings) == 1 and 'Shorts Items Home Color' in warnings[0]
    with pytest.raises(RosterError, match='conflicting'):
        profile.canonical_document(source)
