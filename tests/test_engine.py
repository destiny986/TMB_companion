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
