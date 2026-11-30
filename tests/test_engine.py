from pathlib import Path
import copy
import json
import random

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def engine():
    from tmb.catalog import Catalog
    from tmb.engine import Engine
    return Engine(Catalog.load(ROOT / 'Data'), random.Random(42))


def test_rewards_accept_every_card_without_changing_game_or_rng(engine):
    state = engine.new('drellen')
    original = copy.deepcopy(state)
    assert state['rewards'] == []
    rng_before = engine.rng.getstate()
    for card_id in engine.catalog.cards:
        state = engine.apply(state, 'set_reward', {'card_id': card_id, 'enabled': True})
    assert state['rewards'] == list(engine.catalog.cards)
    assert {key: value for key, value in state.items() if key != 'rewards'} == {
        key: value for key, value in original.items() if key != 'rewards'}
    assert engine.rng.getstate() == rng_before
    assert original['rewards'] == []
    assert [card['id'] for card in engine.public(state)['rewards']] == list(engine.catalog.cards)


def test_rewards_membership_is_idempotent_and_readding_moves_to_end(engine):
    state = engine.new('drellen')
    first, second = list(engine.catalog.cards)[:2]
    for card_id in (first, first, second):
        state = engine.apply(state, 'set_reward', {'card_id': card_id, 'enabled': True})
    assert state['rewards'] == [first, second]
    for _ in range(2):
        state = engine.apply(state, 'set_reward', {'card_id': first, 'enabled': False})
    assert state['rewards'] == [second]
    state = engine.apply(state, 'set_reward', {'card_id': first, 'enabled': True})
    assert state['rewards'] == [second, first]
    # Advancing and returning the encounter must not consume its saved reward.
    current = state['current']['card_id']
    state = engine.apply(state, 'set_reward', {'card_id': current, 'enabled': True})
    state = engine.apply(state, 'return', {})
    assert current in state['rewards']


@pytest.mark.parametrize('payload', [
    {}, {'card_id': 'missing', 'enabled': True}, {'card_id': [], 'enabled': True},
    {'enabled': True}, {'card_id': None, 'enabled': False},
    {'card_id': 'current', 'enabled': 1}, {'card_id': 'current', 'enabled': 'true'},
    {'card_id': 'current', 'enabled': None},
])
def test_invalid_reward_payload_is_atomic(engine, payload):
    from tmb.engine import DomainError
    state = engine.new('drellen')
    before = copy.deepcopy(state)
    if payload.get('card_id') == 'current':
        payload = {**payload, 'card_id': state['current']['card_id']}
    with pytest.raises(DomainError):
        engine.apply(state, 'set_reward', payload)
    assert state == before


def test_legacy_save_starts_with_empty_rewards_without_rewriting(engine):
    state = engine.new('drellen')
    state.pop('rewards', None)
    before = copy.deepcopy(state)
    engine.validate_saved(state)
    assert engine.public(state)['rewards'] == []
    updated = engine.apply(state, 'set_reward', {'card_id': state['current']['card_id'], 'enabled': True})
    assert updated['rewards'] == [state['current']['card_id']]
    assert state == before


@pytest.mark.parametrize('rewards', [None, {}, 'card', [None], [[]], ['missing'], ['duplicate', 'duplicate']])
def test_saved_rewards_are_validated(engine, rewards):
    state = engine.new('drellen')
    state['rewards'] = [state['current']['card_id']] * 2 if rewards == ['duplicate', 'duplicate'] else rewards
    with pytest.raises(ValueError):
        engine.validate_saved(state)


def test_real_catalog_has_complete_unique_cards(engine):
    c = engine.catalog
    assert len(c.cards) == 97
    assert [len(c.starting[d]) for d in (1, 2, 3)] == [8, 8, 8]
    assert len(c.cooperative) == 54
    assert len(c.specials) == 4
    assert len(c.tyrant_cards['drellen']) == 2
    assert all(card.front.is_file() and card.back.is_file() and card.audio.is_file()
               for card in c.cards.values())
    names = json.loads((ROOT / 'tmb' / 'card_names.json').read_text(encoding='utf-8'))
    assert set(names) == {card.front.relative_to(ROOT / 'Data').as_posix().removesuffix(' лицо.png')
                          for card in c.cards.values()}
    assert all(isinstance(card.game_name, str) and card.game_name.strip() for card in c.cards.values())


@pytest.mark.parametrize('tyrant,days,progress,main_size', [
    ('marrow',12,10,11), ('duster',13,10,13), ('goblin',12,8,11),
    ('drellen',10,6,9), ('mulmesh',9,6,8), ('gendricks',10,8,9), ('nom',8,6,7),
])
def test_each_tyrant_deck(engine, tyrant, days, progress, main_size):
    state = engine.new(tyrant)
    assert state['day'] == 1 and state['progress'] == 0
    assert engine.catalog.tyrants[tyrant].days == days
    assert engine.catalog.tyrants[tyrant].progress == progress
    assert len(state['deck']) == main_size
    assert len(set(state['deck'])) == main_size
    assert set(engine.catalog.tyrant_cards[tyrant]) <= set(state['deck'])
    assert state['current']['card_id'] in engine.catalog.starting[1]


def test_next_routes_by_corrected_day_and_progress_is_manual(engine):
    state = engine.new('drellen')
    original = state['current']
    for _ in range(4):
        state = engine.apply(state, 'counter', {'counter':'day', 'delta':1})
    assert state['current'] == original and state['day'] == 5
    state = engine.apply(state, 'next', {})
    assert state['day'] == 6 and state['progress'] == 0
    assert state['current']['card_id'] in engine.catalog.cooperative + engine.catalog.tyrant_cards['drellen']


def test_starting_replacement_never_reuses_a_shown_card(engine):
    from tmb.engine import DomainError
    state = engine.new('drellen')
    seen = {state['current']['card_id']}
    for _ in range(7):
        state = engine.apply(state, 'replace', {})
        assert state['day'] == 1
        assert state['current']['card_id'] not in seen
        seen.add(state['current']['card_id'])
    before = copy.deepcopy(state)
    with pytest.raises(DomainError):
        engine.apply(state, 'replace', {})
    assert state == before


def test_main_replacement_adds_one_fresh_coop_without_advancing(engine):
    state = engine.new('drellen')
    for _ in range(3):
        state = engine.apply(state, 'next', {})
    before = len(state['deck'])
    old = state['current']['card_id']
    state = engine.apply(state, 'replace', {})
    assert state['day'] == 4
    assert len(state['deck']) == before
    assert old not in state['deck'] and state['current']['card_id'] != old
    assert state['history'][-1]['status'] == 'replaced'


def test_return_allows_same_card_with_new_occurrence(engine):
    state = engine.new('drellen')
    state['day'] = 4
    state['deck'] = []
    old = state['current']
    state = engine.apply(state, 'return', {})
    assert state['current']['card_id'] == old['card_id']
    assert state['current']['instance_id'] != old['instance_id']
    assert state['day'] == 5
    assert state['history'][-1]['status'] == 'returned'


@pytest.mark.parametrize('deck_size', [1, 4])
def test_same_day_return_draws_top_before_shuffling_remainder(engine, monkeypatch, deck_size):
    state = engine.new('drellen')
    for _ in range(3):
        state = engine.apply(state, 'next', {})
    state['deck'] = state['deck'][:deck_size]
    state['progress'] = 2
    before = copy.deepcopy(state)
    old = before['current']['card_id']
    top = before['deck'][0]
    shuffles = []
    shuffle = engine.rng.shuffle

    def record_shuffle(deck):
        shuffles.append(deck[:])
        shuffle(deck)

    monkeypatch.setattr(engine.rng, 'shuffle', record_shuffle)
    result = engine.apply(state, 'return_same_day', {})
    assert state == before
    assert result['current']['card_id'] == top
    assert result['current']['instance_id'] != before['current']['instance_id']
    assert result['day'] == 4 and result['progress'] == 2
    assert result['history'] == before['history'] + [
        {'card_id': old, 'day': 4, 'status': 'returned'}]
    assert result['seen'] == before['seen'] + [top]
    assert shuffles == [before['deck'][1:] + [old]]
    assert sorted(result['deck']) == sorted(before['deck'][1:] + [old])
    assert len(result['deck']) == deck_size and result['deck'].count(old) == 1
    if deck_size == 1:
        again = engine.apply(result, 'return_same_day', {})
        assert again['current']['card_id'] == old
        assert again['current']['instance_id'] != before['current']['instance_id']
        assert again['deck'] == [top] and again['day'] == 4


@pytest.mark.parametrize('day', [1, 2, 3])
def test_same_day_return_rejects_starting_days_without_changes(engine, day):
    from tmb.engine import DomainError
    state = engine.new('drellen')
    state['day'] = day
    before = copy.deepcopy(state)
    with pytest.raises(DomainError, match='с дня 4'):
        engine.apply(state, 'return_same_day', {})
    assert state == before


def test_same_day_return_rejects_empty_deck_without_changes(engine):
    from tmb.engine import DomainError
    state = engine.new('drellen')
    state['day'] = 4
    state['deck'] = []
    before = copy.deepcopy(state)
    with pytest.raises(DomainError, match='Колода закончилась'):
        engine.apply(state, 'return_same_day', {})
    assert state == before


def test_specials_add_once_and_exhaustion_is_atomic(engine):
    from tmb.engine import DomainError
    state = engine.new('drellen')
    special = engine.catalog.specials[0]
    state = engine.apply(state, 'add_specials', {'card_ids':[special]})
    assert state['deck'].count(special) == 1
    before = copy.deepcopy(state)
    with pytest.raises(DomainError):
        engine.apply(state, 'add_specials', {'card_ids':[special]})
    assert state == before
    state['day'] = 4
    state['deck'] = []
    before = copy.deepcopy(state)
    with pytest.raises(DomainError):
        engine.apply(state, 'next', {})
    assert state == before


def test_counter_bounds_and_revisit_starting_day(engine):
    state = engine.new('nom')
    state = engine.apply(state,'counter',{'counter':'day','delta':-1})
    state = engine.apply(state,'counter',{'counter':'progress','delta':-1})
    assert (state['day'],state['progress']) == (1,0)
    first = state['current']['card_id']
    state = engine.apply(state,'next',{})
    state = engine.apply(state,'counter',{'counter':'day','delta':-1})
    state = engine.apply(state,'replace',{})
    assert state['current']['card_id'] in engine.catalog.starting[1]
    assert state['current']['card_id'] != first


def special_flags(engine, state, card_id):
    return next(item for item in engine.public(state)['special_cards']
                if item['card']['id'] == card_id)


def test_specials_update_removes_readds_and_shuffles_only_remaining_deck(engine, monkeypatch):
    state = engine.new('drellen')
    first, second = engine.catalog.specials[:2]
    state = engine.apply(state, 'add_specials', {'card_ids': [first]})
    flags = special_flags(engine, state, first)
    assert flags['added'] and flags['removable'] and not flags['available']
    before = copy.deepcopy(state)
    shuffles = []
    monkeypatch.setattr(engine.rng, 'shuffle', lambda deck: shuffles.append(deck[:]))
    state = engine.apply(state, 'update_specials',
                         {'add_card_ids': [second], 'remove_card_ids': [first]})
    assert shuffles == [[c for c in before['deck'] if c != first] + [second]]
    assert state['added_specials'] == [second]
    assert first not in state['deck'] and state['deck'].count(second) == 1
    assert {k: v for k, v in state.items() if k not in ('deck', 'added_specials')} == {
        k: v for k, v in before.items() if k not in ('deck', 'added_specials')}
    assert before['deck'].count(first) == 1  # apply does not mutate its input
    flags = special_flags(engine, state, first)
    assert flags['available'] and not flags['added'] and not flags['removable']
    state = engine.apply(state, 'update_specials',
                         {'add_card_ids': [first], 'remove_card_ids': [second]})
    assert state['deck'].count(first) == 1 and state['added_specials'] == [first]
    state['deck'] = [first]
    state = engine.apply(state, 'update_specials',
                         {'add_card_ids': [], 'remove_card_ids': [first]})
    assert state['deck'] == [] and state['added_specials'] == []
    assert len(shuffles) == 2  # removal alone never shuffles


@pytest.mark.parametrize('phase', ['current', 'played', 'replaced'])
def test_specials_update_cannot_remove_shown_cards(engine, phase):
    from tmb.engine import DomainError
    state = engine.new('drellen')
    special = engine.catalog.specials[0]
    state = engine.apply(state, 'add_specials', {'card_ids': [special]})
    state['deck'].remove(special)
    state['day'] = 4
    engine._show(state, special)
    if phase != 'current':
        state = engine.apply(state, {'played': 'next', 'replaced': 'replace',
                                    'returned': 'return'}[phase], {})
    before = copy.deepcopy(state)
    flags = special_flags(engine, state, special)
    assert flags['added'] and not flags['available'] and not flags['removable']
    with pytest.raises(DomainError):
        engine.apply(state, 'update_specials',
                     {'add_card_ids': [engine.catalog.specials[1]], 'remove_card_ids': [special]})
    assert state == before


@pytest.mark.parametrize('payload', [
    {}, {'add_card_ids': [], 'remove_card_ids': []},
    {'add_card_ids': None, 'remove_card_ids': []},
    {'add_card_ids': [], 'remove_card_ids': 'special'},
    {'add_card_ids': [1], 'remove_card_ids': []},
    {'add_card_ids': [], 'remove_card_ids': [[]]},
    {'add_card_ids': ['unknown'], 'remove_card_ids': []},
    {'add_card_ids': [], 'remove_card_ids': ['unknown']},
])
def test_specials_update_invalid_payload_is_atomic(engine, payload, monkeypatch):
    from tmb.engine import DomainError
    state = engine.new('drellen')
    before = copy.deepcopy(state)
    shuffles = []
    monkeypatch.setattr(engine.rng, 'shuffle', lambda deck: shuffles.append(deck[:]))
    with pytest.raises(DomainError):
        engine.apply(state, 'update_specials', payload)
    assert state == before and shuffles == []


def test_specials_update_rejects_duplicates_overlap_and_unavailable_cards(engine):
    from tmb.engine import DomainError
    state = engine.new('drellen')
    first, second = engine.catalog.specials[:2]
    state = engine.apply(state, 'add_specials', {'card_ids': [first]})
    before = copy.deepcopy(state)
    for add, remove in [([second, second], []), ([], [first, first]),
                        ([first], [first]), ([first], []), ([], [second]),
                        ([second], [state['deck'][0]])]:
        with pytest.raises(DomainError):
            engine.apply(state, 'update_specials', {'add_card_ids': add, 'remove_card_ids': remove})
        assert state == before


@pytest.mark.parametrize('day', [1, 2, 3, 4])
def test_specials_top_preserves_order_and_draws_from_main_deck(engine, monkeypatch, day):
    state = engine.new('drellen')
    state['day'] = day
    original = state
    before = copy.deepcopy(state)
    first, second, third = engine.catalog.specials[:3]
    def unexpected_shuffle(deck):
        pytest.fail('Putting a card on top must not shuffle the deck')
    monkeypatch.setattr(engine.rng, 'shuffle', unexpected_shuffle)
    state = engine.apply(state, 'update_specials',
                         {'add_card_ids': [first, second], 'remove_card_ids': [], 'placement': 'top'})
    assert state['deck'] == [first, second] + before['deck']
    state = engine.apply(state, 'update_specials',
                         {'add_card_ids': [third], 'remove_card_ids': [], 'placement': 'top'})
    assert state['deck'] == [third, first, second] + before['deck']
    assert {k: v for k, v in state.items() if k not in ('deck', 'added_specials')} == {
        k: v for k, v in before.items() if k not in ('deck', 'added_specials')}
    assert original == before
    if day < 3:
        state = engine.apply(state, 'next', {})
        assert state['current']['card_id'] in engine.catalog.starting[day + 1]
        assert state['deck'][0] == third
    state['day'] = 3
    state = engine.apply(state, 'next', {})
    assert state['current']['card_id'] == third


@pytest.mark.parametrize('placement', ['top', 'shuffle', 'legacy'])
def test_specials_remove_preserves_order_and_allows_returned_card_to_be_readded(engine, monkeypatch, placement):
    state = engine.new('drellen')
    first, second = engine.catalog.specials[:2]
    state = engine.apply(state, 'update_specials',
                         {'add_card_ids': [first, second], 'remove_card_ids': [], 'placement': 'top'})
    state['day'] = 3
    state = engine.apply(state, 'next', {})
    assert state['current']['card_id'] == first
    state = engine.apply(state, 'return_same_day', {})
    assert state['current']['card_id'] == second and first in state['deck']
    assert special_flags(engine, state, first)['removable']
    before = copy.deepcopy(state)
    def unexpected_shuffle(deck):
        pytest.fail('Removing a card must not shuffle the deck')
    monkeypatch.setattr(engine.rng, 'shuffle', unexpected_shuffle)
    state = engine.apply(state, 'update_specials', {'add_card_ids': [], 'remove_card_ids': [first]})
    assert state['deck'] == [c for c in before['deck'] if c != first]
    assert state['seen'] == before['seen'] and state['history'] == before['history']
    assert special_flags(engine, state, first)['available']
    monkeypatch.undo()
    if placement == 'legacy':
        state = engine.apply(state, 'add_specials', {'card_ids': [first]})
    else:
        state = engine.apply(state, 'update_specials',
                             {'add_card_ids': [first], 'remove_card_ids': [], 'placement': placement})
    if placement == 'top':
        assert state['deck'] == [first] + [c for c in before['deck'] if c != first]
    assert sorted(state['deck']) == sorted(before['deck'])
    assert state['deck'].count(first) == 1
    assert state['seen'].count(first) == 1
    assert state['history'] == before['history']


def test_specials_top_and_removal_work_on_empty_deck(engine, monkeypatch):
    state = engine.new('drellen')
    state['deck'] = []
    special = engine.catalog.specials[0]
    def unexpected_shuffle(deck):
        pytest.fail('Top insertion and removal must not shuffle')
    monkeypatch.setattr(engine.rng, 'shuffle', unexpected_shuffle)
    state = engine.apply(state, 'update_specials',
                         {'add_card_ids': [special], 'remove_card_ids': [], 'placement': 'top'})
    assert state['deck'] == [special]
    state = engine.apply(state, 'update_specials', {'add_card_ids': [], 'remove_card_ids': [special]})
    assert state['deck'] == [] and special_flags(engine, state, special)['available']


@pytest.mark.parametrize('placement', ['bottom', '', None, True, [], {}])
def test_specials_invalid_placement_is_atomic(engine, placement):
    from tmb.engine import DomainError
    state = engine.new('drellen')
    before = copy.deepcopy(state)
    with pytest.raises(DomainError):
        engine.apply(state, 'update_specials', {'add_card_ids': [engine.catalog.specials[0]],
                     'remove_card_ids': [], 'placement': placement})
    assert state == before


def test_specials_current_card_cannot_be_removed_even_if_present_in_deck(engine):
    from tmb.engine import DomainError
    state = engine.new('drellen')
    special = engine.catalog.specials[0]
    state = engine.apply(state, 'add_specials', {'card_ids': [special]})
    engine._show(state, special)
    before = copy.deepcopy(state)
    assert not special_flags(engine, state, special)['removable']
    with pytest.raises(DomainError):
        engine.apply(state, 'update_specials', {'add_card_ids': [], 'remove_card_ids': [special]})
    assert state == before
