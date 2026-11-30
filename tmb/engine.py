"""Game rules. Every transition works on a copy, so refusals are atomic."""
from copy import deepcopy
import random
from uuid import uuid4

from .catalog import Catalog


class DomainError(ValueError):
    pass


class Engine:
    def __init__(self, catalog: Catalog, rng=None):
        self.catalog = catalog
        self.rng = rng or random.SystemRandom()

    def new(self, tyrant_id: str) -> dict:
        tyrant = self.catalog.tyrants.get(tyrant_id)
        if not tyrant:
            raise DomainError('Выберите тирана из списка.')
        deck = self.rng.sample(self.catalog.cooperative, tyrant.days - 3)
        deck += self.catalog.tyrant_cards[tyrant_id]
        self.rng.shuffle(deck)
        state = {'id': str(uuid4()), 'tyrant_id': tyrant_id, 'day': 1, 'progress': 0,
                 'planned': {str(day): self.rng.choice(pool) for day, pool in self.catalog.starting.items()},
                 'deck': deck, 'seen': [], 'added_specials': [], 'history': [], 'rewards': [], 'current': None}
        self._show(state, state['planned']['1'])
        return state

    def _available(self, state, pool):
        return [c for c in pool if c not in state['seen'] and c not in state['deck']]

    def _special_options(self, state):
        added = set(state['added_specials'])
        current = {state['current']['card_id']}
        available = set(self.catalog.specials) - added - set(state['deck']) - current
        removable = (set(self.catalog.specials) & added & set(state['deck'])) - current
        return available, removable

    def _show(self, state, card_id):
        state['current'] = {'card_id': card_id, 'instance_id': str(uuid4())}
        if card_id not in state['seen']:
            state['seen'].append(card_id)

    def _draw(self, state):
        day = state['day']
        if day <= 3:
            pool = self._available(state, self.catalog.starting[day])
            if not pool:
                raise DomainError(f'Не осталось новых карт дня {day}. Измените день или начните новую игру.')
            planned = state['planned'][str(day)]
            card = planned if planned in pool else self.rng.choice(pool)
        else:
            if not state['deck']:
                raise DomainError('Колода закончилась. Добавьте доступную особую карту или начните новую игру.')
            card = state['deck'].pop(0)
        self._show(state, card)

    def apply(self, original: dict, kind: str, payload: dict) -> dict:
        state = deepcopy(original)
        if kind == 'counter':
            counter, delta = payload.get('counter'), payload.get('delta')
            if counter not in ('day', 'progress') or type(delta) is not int or delta not in (-1, 1):
                raise DomainError('Счетчик изменяется на +1 или −1.')
            state[counter] = max(1 if counter == 'day' else 0, state[counter] + delta)
        elif kind == 'set_reward':
            self._set_reward(state, payload)
        elif kind == 'add_specials':
            self._add_specials(state, payload)
        elif kind == 'update_specials':
            self._update_specials(state, payload)
        elif kind == 'return_same_day':
            self._return_same_day(state)
        elif kind in ('next', 'return', 'replace'):
            self._advance_encounter(state, kind)
        else:
            raise DomainError('Неизвестное действие.')
        return state

    def _set_reward(self, state, payload):
        card_id, enabled = payload.get('card_id'), payload.get('enabled')
        if not isinstance(card_id, str) or card_id not in self.catalog.cards or type(enabled) is not bool:
            raise DomainError('Укажите существующую карту и состояние награды.')
        rewards = state.setdefault('rewards', [])
        if enabled and card_id not in rewards:
            rewards.append(card_id)
        elif not enabled and card_id in rewards:
            rewards.remove(card_id)

    def _add_specials(self, state, payload):
        cards = payload.get('card_ids')
        if not isinstance(cards, list) or not cards or any(not isinstance(c, str) for c in cards):
            raise DomainError('Выберите дополнительные карты.')
        available, _ = self._special_options(state)
        if len(cards) != len(set(cards)) or not set(cards) <= available:
            raise DomainError('Одна из выбранных карт уже добавлена или недоступна.')
        self._place_specials(state, cards, [], 'shuffle')

    def _update_specials(self, state, payload):
        additions, removals = payload.get('add_card_ids'), payload.get('remove_card_ids')
        placement = payload.get('placement', 'shuffle')
        if placement not in ('shuffle', 'top'):
            raise DomainError('Выберите добавление сверху или замешивание в колоду.')
        if any(not isinstance(cards, list) or any(not isinstance(c, str) for c in cards)
               for cards in (additions, removals)):
            raise DomainError('Передайте списки добавляемых и убираемых особых карт.')
        add, remove = set(additions), set(removals)
        if not (add or remove):
            raise DomainError('Сначала измените выбор особых карт.')
        available, removable = self._special_options(state)
        if (len(additions) != len(add) or len(removals) != len(remove) or add & remove
                or not add <= available or not remove <= removable):
            raise DomainError('Одна из выбранных особых карт недоступна для добавления или удаления.')
        self._place_specials(state, additions, removals, placement)

    def _place_specials(self, state, additions, removals, placement):
        remaining = [c for c in state['deck'] if c not in removals]
        state['deck'] = additions + remaining if placement == 'top' else remaining + additions
        state['added_specials'] = [c for c in state['added_specials'] if c not in removals] + additions
        if additions and placement == 'shuffle':
            self.rng.shuffle(state['deck'])

    def _return_same_day(self, state):
        if state['day'] < 4:
            raise DomainError('Замешивание в тот же день доступно с дня 4.')
        if not state['deck']:
            raise DomainError('Колода закончилась. Добавьте доступную особую карту или начните новую игру.')
        current = state['current']['card_id']
        card = state['deck'].pop(0)
        state['history'].append({'card_id': current, 'day': state['day'], 'status': 'returned'})
        state['deck'].append(current)
        self.rng.shuffle(state['deck'])
        self._show(state, card)

    def _advance_encounter(self, state, kind):
        current = state['current']['card_id']
        state['history'].append({'card_id': current, 'day': state['day'],
                                 'status': {'next': 'played', 'return': 'returned', 'replace': 'replaced'}[kind]})
        if kind == 'return':
            state['deck'].append(current)
            self.rng.shuffle(state['deck'])
        if kind != 'replace':
            state['day'] += 1
            self._draw(state)
        elif state['day'] <= 3:
            pool = self._available(state, self.catalog.starting[state['day']])
            if not pool:
                raise DomainError('Все карты этого стартового дня уже показывались.')
            self._show(state, self.rng.choice(pool))
        else:
            pool = self._available(state, self.catalog.cooperative)
            if not pool:
                raise DomainError('Не осталось новых кооперативных встреч для замены.')
            state['deck'].append(self.rng.choice(pool))
            self.rng.shuffle(state['deck'])
            self._draw(state)

    def public(self, state):
        if state is None:
            return None
        card = lambda card_id: self.catalog.cards[card_id].public()
        tyrant = self.catalog.tyrants[state['tyrant_id']]
        available, removable = self._special_options(state)
        return {'id': state['id'], 'tyrant': {'id': tyrant.id, 'name': tyrant.name,
                'days': tyrant.days, 'progress': tyrant.progress}, 'day': state['day'],
                'progress': state['progress'], 'current': {'instance_id': state['current']['instance_id'],
                'card': card(state['current']['card_id'])}, 'remaining_count': len(state['deck']),
                'history': [{'card': card(h['card_id']), 'day': h['day'], 'status': h['status']} for h in state['history']],
                'rewards': [card(c) for c in state.get('rewards', [])],
                'special_cards': [{'card': card(c), 'available': c in available,
                                  'added': c in state['added_specials'], 'removable': c in removable}
                                 for c in self.catalog.specials]}

    def validate_saved(self, state):
        if state is None:
            return
        try:
            rewards = state.get('rewards', [])
            if (not isinstance(rewards, list) or any(not isinstance(c, str) for c in rewards)
                    or len(rewards) != len(set(rewards))):
                raise TypeError('Неверный список наград.')
            refs = {state['current']['card_id'], *state['deck'], *state['seen'],
                    *state['planned'].values(), *state['added_specials'], *rewards,
                    *(entry['card_id'] for entry in state['history'])}
            if state['tyrant_id'] not in self.catalog.tyrants:
                raise ValueError('Неизвестный тиран в сохранении.')
        except (KeyError, TypeError) as exc:
            raise ValueError('Сохранение повреждено. Восстановите резервную копию файла SQLite.') from exc
        missing = refs - self.catalog.cards.keys()
        if missing:
            raise ValueError('В Data отсутствуют карты сохраненной партии: ' + ', '.join(sorted(missing)) +
                             '. Восстановите исходные файлы Data; сохранение не изменено.')
