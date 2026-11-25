"""Durable state and command receipts. No in-memory state can outrun a commit."""
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3

from .engine import DomainError, Engine


class Conflict(Exception):
    pass


class Service:
    def __init__(self, path: Path, engine: Engine):
        self.path, self.engine = path, engine
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS state (id INTEGER PRIMARY KEY CHECK(id=1), revision INTEGER NOT NULL, game TEXT)')
            db.execute('INSERT OR IGNORE INTO state VALUES (1, 0, NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS receipts (action_id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL)')

    def _connect(self):
        return sqlite3.connect(self.path, timeout=5)

    @staticmethod
    def _read(db):
        revision, game = db.execute('SELECT revision, game FROM state WHERE id=1').fetchone()
        return {'revision': revision, 'game': json.loads(game) if game else None}

    def read_internal(self):
        with closing(self._connect()) as db:
            return self._read(db)

    def public(self, state):
        return {'revision': state['revision'], 'game': self.engine.public(state['game'])}

    def snapshot(self):
        return self.public(self.read_internal())

    def command(self, action_id, expected_revision, game_id, kind, payload):
        fingerprint = hashlib.sha256(json.dumps([expected_revision, game_id, kind, payload],
                                                sort_keys=True).encode()).hexdigest()
        with closing(self._connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            state = self._read(db)
            receipt = db.execute('SELECT fingerprint FROM receipts WHERE action_id=?', (action_id,)).fetchone()
            if receipt:
                if receipt[0] != fingerprint:
                    raise Conflict('Идентификатор запроса уже использован другим действием.')
                return self.public(state)
            current_id = state['game']['id'] if state['game'] else None
            if state['revision'] != expected_revision or current_id != game_id:
                raise Conflict('Игра уже изменилась на другом устройстве. Проверьте обновленный экран.')
            if kind == 'create':
                if state['game']:
                    raise Conflict('Игра уже создана.')
                game = self.engine.new(payload.get('tyrant_id'))
            else:
                if not state['game']:
                    raise DomainError('Сначала создайте игру.')
                game = None if kind == 'reset' else self.engine.apply(state['game'], kind, payload)
            updated = {'revision': state['revision'] + 1, 'game': game}
            db.execute('UPDATE state SET revision=?, game=? WHERE id=1',
                       (updated['revision'], json.dumps(game, ensure_ascii=False) if game else None))
            db.execute('INSERT INTO receipts VALUES (?, ?)', (action_id, fingerprint))
            # The connection context commits before this return reaches callers.
            return self.public(updated)
