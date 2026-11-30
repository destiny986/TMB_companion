from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def app(tmp_path):
    from tmb.app import create_app
    return create_app(ROOT / 'Data', tmp_path / 'game.sqlite3',adapters_provider=lambda: [])


def meta(state):
    return {'action_id':str(uuid4()), 'expected_revision':state['revision'],
            'game_id':state['game']['id'] if state['game'] else None}


def create(client):
    before = client.get('/api/state').json()
    response = client.post('/api/game', json={**meta(before), 'tyrant_id':'drellen'})
    assert response.status_code == 200
    return response.json()


def test_rewards_are_shared_durable_and_do_not_change_other_game_fields(app, tmp_path):
    from copy import deepcopy
    from tmb.app import create_app
    with TestClient(app) as client:
        state = create(client)
        card = state['game']['current']['card']
        before = deepcopy(app.state.service.read_internal()['game'])
        command = {**meta(state), 'kind': 'set_reward',
                   'payload': {'card_id': card['id'], 'enabled': True}}
        with client.websocket_connect('/ws') as a, client.websocket_connect('/ws') as b:
            assert a.receive_json() == b.receive_json() == state
            response = client.post('/api/actions', json=command)
            assert response.status_code == 200
            after = response.json()
            assert after['game']['rewards'] == [card]
            assert a.receive_json() == b.receive_json() == after
        expected = {**before, 'rewards': [card['id']]}
        assert app.state.service.read_internal()['game'] == expected
        assert client.post('/api/actions', json=command).json() == after
        stale = client.post('/api/actions', json={**meta(state), 'kind': 'set_reward',
            'payload': {'card_id': card['id'], 'enabled': False}})
        assert stale.status_code == 409 and stale.json()['state'] == after
        for payload in ({'card_id': 'missing', 'enabled': True},
                        {'card_id': card['id'], 'enabled': 1}):
            invalid = client.post('/api/actions', json={**meta(after), 'kind': 'set_reward', 'payload': payload})
            assert invalid.status_code == 422
        assert client.get('/api/state').json() == after
    with TestClient(create_app(ROOT / 'Data', tmp_path / 'game.sqlite3', adapters_provider=lambda: [])) as client:
        assert client.get('/api/state').json() == after
        assert client.post('/api/actions', json=command).json() == after
        removed = client.post('/api/actions', json={**meta(after), 'kind': 'set_reward',
            'payload': {'card_id': card['id'], 'enabled': False}}).json()
        assert removed['game']['rewards'] == []
        assert client.app.state.service.read_internal()['game'] == before
        added = client.post('/api/actions', json={**meta(removed), 'kind': 'set_reward',
            'payload': {'card_id': card['id'], 'enabled': True}}).json()
        client.post('/api/actions', json={**meta(added), 'kind': 'reset'})
        assert create(client)['game']['rewards'] == []


def test_legacy_save_rewards_are_read_without_rewrite_then_saved(app, tmp_path):
    import json
    import sqlite3
    from tmb.app import create_app
    with TestClient(app) as client:
        state = create(client)
        legacy = app.state.service.read_internal()['game']
        legacy.pop('rewards', None)
    with sqlite3.connect(tmp_path / 'game.sqlite3') as db:
        db.execute('UPDATE state SET game=? WHERE id=1', (json.dumps(legacy),))
    with TestClient(create_app(ROOT / 'Data', tmp_path / 'game.sqlite3', adapters_provider=lambda: [])) as client:
        assert client.get('/api/state').json()['game']['rewards'] == []
        assert client.app.state.service.read_internal()['game'] == legacy
        response = client.post('/api/actions', json={**meta(state), 'kind': 'set_reward',
            'payload': {'card_id': legacy['current']['card_id'], 'enabled': True}})
        assert response.status_code == 200
        assert len(response.json()['game']['rewards']) == 1


def test_reward_save_failure_rolls_back_membership_and_receipt(app, monkeypatch):
    import sqlite3
    with TestClient(app) as client:
        state = create(client)
        original_connect = app.state.service._connect
        def denying_connection():
            db = original_connect()
            db.set_authorizer(lambda operation, table, *args:
                sqlite3.SQLITE_DENY if operation == sqlite3.SQLITE_INSERT and table == 'receipts'
                else sqlite3.SQLITE_OK)
            return db
        monkeypatch.setattr(app.state.service, '_connect', denying_connection)
        command = {**meta(state), 'kind': 'set_reward',
            'payload': {'card_id': state['game']['current']['card']['id'], 'enabled': True}}
        assert client.post('/api/actions', json=command).status_code == 503
        assert client.get('/api/state').json() == state
        monkeypatch.setattr(app.state.service, '_connect', original_connect)
        response = client.post('/api/actions', json=command)
        assert response.status_code == 200
        assert len(response.json()['game']['rewards']) == 1


def test_persistence_routes_and_private_deck(app, tmp_path):
    with TestClient(app) as client:
        assert client.get('/game', follow_redirects=False).status_code == 307
        state = create(client)
        assert client.get('/', follow_redirects=False).status_code == 307
        assert state['game']['day'] == 1
        assert 'deck' not in state['game'] and 'seen' not in state['game']
        assert state['game']['current']['card']['game_name']
        assert {(entry['card']['expansion'], entry['card']['name']): entry['card']['game_name']
                for entry in state['game']['special_cards']} == {
            ('База', 'Особая 4'): 'Охота на охотников',
            ('База', 'Особая 5'): 'Эбонитовая дверь',
            ('База', 'Особая 6'): 'Молнорские торговцы',
            ('40 дней Дейлора', 'Особая 1'): 'Грядёт заварушка',
        }
        hidden = app.state.service.read_internal()['game']['deck'][:]
    from tmb.app import create_app
    with TestClient(create_app(ROOT / 'Data', tmp_path / 'game.sqlite3',adapters_provider=lambda: [])) as client:
        assert client.get('/api/state').json() == state
        assert client.app.state.service.read_internal()['game']['deck'] == hidden


def test_two_clients_receive_changes_and_duplicate_is_not_reapplied(app):
    with TestClient(app) as client, client.websocket_connect('/ws') as a, client.websocket_connect('/ws') as b:
        assert a.receive_json()['game'] is None
        assert b.receive_json()['game'] is None
        state = create(client)
        assert a.receive_json() == state and b.receive_json() == state
        command = {**meta(state), 'kind':'next'}
        response = client.post('/api/actions', json=command)
        assert response.status_code == 200
        after = response.json()
        assert after['game']['day'] == 2
        assert a.receive_json() == after and b.receive_json() == after
        assert client.post('/api/actions',json=command).json() == after
        conflict = client.post('/api/actions',json={**meta(state),'kind':'next'})
        assert conflict.status_code == 409
        assert conflict.json()['state'] == after


def test_simultaneous_next_only_advances_once(app):
    with TestClient(app) as client:
        state = create(client)
        commands = [{**meta(state), 'kind':'next'} for _ in range(2)]
        with ThreadPoolExecutor(2) as pool:
            responses = list(pool.map(lambda c: client.post('/api/actions',json=c), commands))
        assert sorted(r.status_code for r in responses) == [200,409]
        assert client.get('/api/state').json()['game']['day'] == 2


def test_invalid_actions_no_mutation_and_media(app):
    with TestClient(app) as client:
        state = create(client)
        for payload in ({'counter':'day','delta':True}, {'counter':'day','delta':20}):
            response = client.post('/api/actions', json={**meta(state),'kind':'counter','payload':payload})
            assert response.status_code == 422
        assert client.get('/api/state').json() == state
        card = state['game']['current']['card']
        for side, content_type in [('front','image/png'),('back','image/png'),('audio','audio/mpeg')]:
            response = client.get(card[side], headers={'Range':'bytes=0-31'})
            assert response.status_code in (200,206)
            assert response.headers['content-type'].startswith(content_type)
        assert client.get('/media/not-a-card/front').status_code == 404
        assert client.post('/api/actions',json={**meta(state),'kind':'reset'}).json()['game'] is None


def test_replay_is_durable_and_cannot_target_new_game(app, tmp_path):
    with TestClient(app) as client:
        state = create(client)
        command = {**meta(state),'kind':'next'}
        after = client.post('/api/actions',json=command).json()
    from tmb.app import create_app
    with TestClient(create_app(ROOT / 'Data', tmp_path / 'game.sqlite3',adapters_provider=lambda: [])) as client:
        assert client.post('/api/actions',json=command).json() == after
        reset = client.post('/api/actions',json={**meta(after),'kind':'reset'}).json()
        newer = create(client)
        assert newer['revision'] > reset['revision']
        stale = client.post('/api/actions',json={**meta(after),'kind':'next'})
        assert stale.status_code == 409


def test_reconnect_receives_latest_snapshot(app):
    with TestClient(app) as client:
        state = create(client)
        with client.websocket_connect('/ws') as ws:
            assert ws.receive_json() == state
        state = client.post('/api/actions',json={**meta(state),'kind':'next'}).json()
        with client.websocket_connect('/ws') as ws:
            assert ws.receive_json() == state


def test_save_failure_rolls_back_update_and_receipt(app,monkeypatch):
    import sqlite3
    with TestClient(app) as client:
        state = create(client)
        original_connect = app.state.service._connect
        def denying_connection():
            db = original_connect()
            db.set_authorizer(lambda operation, table, *args:
                              sqlite3.SQLITE_DENY if operation == sqlite3.SQLITE_INSERT and table == 'receipts'
                              else sqlite3.SQLITE_OK)
            return db
        monkeypatch.setattr(app.state.service,'_connect',denying_connection)
        command = {**meta(state),'kind':'next'}
        assert client.post('/api/actions',json=command).status_code == 503
        assert client.get('/api/state').json() == state
        monkeypatch.setattr(app.state.service,'_connect',original_connect)
        response = client.post('/api/actions',json=command)
        assert response.status_code == 200
        assert response.json()['game']['day'] == 2


def test_cross_origin_mutation_is_refused(app):
    with TestClient(app) as client:
        before = client.get('/api/state').json()
        response = client.post('/api/game',json={**meta(before),'tyrant_id':'drellen'},
                               headers={'Origin':'http://unrelated.example'})
        assert response.status_code == 403
        assert client.get('/api/state').json() == before


def test_same_day_return_is_shared_deduplicated_and_durable(app, tmp_path):
    with TestClient(app) as client:
        state = create(client)
        for _ in range(3):
            state = client.post('/api/actions', json={**meta(state), 'kind': 'next'}).json()
        before = app.state.service.read_internal()['game']
        command = {**meta(state), 'kind': 'return_same_day', 'payload': {}}
        with client.websocket_connect('/ws') as a, client.websocket_connect('/ws') as b:
            assert a.receive_json() == b.receive_json() == state
            response = client.post('/api/actions', json=command)
            assert response.status_code == 200
            after = response.json()
            assert a.receive_json() == b.receive_json() == after
        assert after['revision'] == state['revision'] + 1
        assert after['game']['day'] == 4
        assert after['game']['current']['card']['id'] == before['deck'][0]
        assert after['game']['remaining_count'] == state['game']['remaining_count']
        assert after['game']['history'][-1] == {
            'card': state['game']['current']['card'], 'day': 4, 'status': 'returned'}
        hidden = app.state.service.read_internal()['game']
        assert hidden['deck'].count(before['current']['card_id']) == 1
        assert client.post('/api/actions', json=command).json() == after
        stale = client.post('/api/actions', json={**meta(state), 'kind': 'return_same_day'})
        assert stale.status_code == 409 and stale.json()['state'] == after
        assert app.state.service.read_internal()['game'] == hidden
    from tmb.app import create_app
    with TestClient(create_app(ROOT / 'Data', tmp_path / 'game.sqlite3', adapters_provider=lambda: [])) as client:
        assert client.get('/api/state').json() == after
        assert client.app.state.service.read_internal()['game'] == hidden
        assert client.post('/api/actions', json=command).json() == after


def test_same_day_return_before_day_four_does_not_save_a_revision(app):
    with TestClient(app) as client:
        state = create(client)
        response = client.post('/api/actions', json={**meta(state), 'kind': 'return_same_day'})
        assert response.status_code == 422
        assert 'с дня 4' in response.json()['detail']
        assert client.get('/api/state').json() == state


def test_special_removal_is_shared_deduplicated_and_durable(app, tmp_path):
    with TestClient(app) as client, client.websocket_connect('/ws') as a, client.websocket_connect('/ws') as b:
        a.receive_json(); b.receive_json()
        state = create(client)
        assert a.receive_json() == b.receive_json() == state
        first, second = [item['card']['id'] for item in state['game']['special_cards'][:2]]
        state = client.post('/api/actions', json={**meta(state), 'kind': 'add_specials',
                            'payload': {'card_ids': [first]}}).json()
        assert a.receive_json() == b.receive_json() == state
        stale = {**meta(state), 'kind': 'update_specials',
                 'payload': {'add_card_ids': [], 'remove_card_ids': [first]}}
        command = {**meta(state), 'kind': 'update_specials',
                   'payload': {'add_card_ids': [second], 'remove_card_ids': [first]}}
        response = client.post('/api/actions', json=command)
        assert response.status_code == 200
        after = response.json()
        assert a.receive_json() == b.receive_json() == after
        assert after['revision'] == state['revision'] + 1
        flags = {item['card']['id']: item for item in after['game']['special_cards']}
        assert flags[first]['available'] and not flags[first]['added']
        assert flags[second]['added'] and flags[second]['removable']
        hidden = app.state.service.read_internal()['game']
        assert first not in hidden['deck'] and hidden['deck'].count(second) == 1
        assert client.post('/api/actions', json=command).json() == after
        conflict = client.post('/api/actions', json=stale)
        assert conflict.status_code == 409 and conflict.json()['state'] == after
        invalid = client.post('/api/actions', json={**meta(after), 'kind': 'update_specials',
                              'payload': {'add_card_ids': [first], 'remove_card_ids': ['unknown']}})
        assert invalid.status_code == 422
        assert app.state.service.read_internal()['game'] == hidden
        assert client.get('/api/state').json() == after
    from tmb.app import create_app
    with TestClient(create_app(ROOT / 'Data', tmp_path / 'game.sqlite3', adapters_provider=lambda: [])) as client:
        assert client.get('/api/state').json() == after
        assert client.app.state.service.read_internal()['game'] == hidden
        # Legacy additions also work after removal, using the same save schema.
        response = client.post('/api/actions', json={**meta(after), 'kind': 'add_specials',
                               'payload': {'card_ids': [first]}})
        assert response.status_code == 200


def test_top_specials_keep_order_through_removal_and_restart(app, tmp_path):
    with TestClient(app) as client, client.websocket_connect('/ws') as a, client.websocket_connect('/ws') as b:
        a.receive_json(); b.receive_json()
        state = create(client)
        assert a.receive_json() == b.receive_json() == state
        original = app.state.service.read_internal()['game']
        first, second = [item['card']['id'] for item in state['game']['special_cards'][:2]]
        command = {**meta(state), 'kind':'update_specials', 'payload':{
            'add_card_ids':[first, second], 'remove_card_ids':[], 'placement':'top'}}
        response = client.post('/api/actions', json=command)
        assert response.status_code == 200
        state = response.json()
        assert a.receive_json() == b.receive_json() == state
        assert app.state.service.read_internal()['game']['deck'] == [first, second] + original['deck']
        assert client.post('/api/actions', json=command).json() == state
        assert state['revision'] == command['expected_revision'] + 1
        invalid = client.post('/api/actions', json={**meta(state), 'kind':'update_specials',
            'payload':{'add_card_ids':[], 'remove_card_ids':[first], 'placement':'bottom'}})
        assert invalid.status_code == 422 and client.get('/api/state').json() == state
        response = client.post('/api/actions', json={**meta(state), 'kind':'update_specials',
            'payload':{'add_card_ids':[], 'remove_card_ids':[second]}})
        assert response.status_code == 200
        state = response.json()
        assert a.receive_json() == b.receive_json() == state
        assert app.state.service.read_internal()['game']['deck'] == [first] + original['deck']
        for key in ('day', 'progress', 'planned', 'current', 'history', 'seen'):
            assert app.state.service.read_internal()['game'][key] == original[key]
    from tmb.app import create_app
    with TestClient(create_app(ROOT / 'Data', tmp_path / 'game.sqlite3', adapters_provider=lambda: [])) as client:
        assert client.get('/api/state').json() == state
        assert client.app.state.service.read_internal()['game']['deck'] == [first] + original['deck']
        for _ in range(3):
            response = client.post('/api/actions', json={**meta(state), 'kind':'next'})
            assert response.status_code == 200
            state = response.json()
        assert state['game']['current']['card']['id'] == first
