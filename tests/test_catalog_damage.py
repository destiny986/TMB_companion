from pathlib import Path
import json
import sqlite3

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_orphan_back_or_audio_is_rejected_with_filename(tmp_path):
    from tmb.catalog import Catalog
    orphan = tmp_path / 'База' / 'Особые Встречи' / 'Особая 1 оборот.png'
    orphan.parent.mkdir(parents=True)
    orphan.write_bytes(b'image')
    with pytest.raises(ValueError,match='Особая 1'):
        Catalog.load(tmp_path)


@pytest.mark.parametrize('field',['current','deck','planned','seen','history','added_specials','rewards'])
def test_saved_card_references_are_validated_before_serving(tmp_path,field):
    from tmb.app import create_app
    from tmb.catalog import Catalog
    from tmb.engine import Engine
    from tmb.storage import Service
    path = tmp_path / 'game.sqlite3'
    engine = Engine(Catalog.load(ROOT / 'Data'))
    Service(path,engine)
    state = engine.new('drellen')
    missing = 'missing-card-id'
    if field == 'current': state['current']['card_id'] = missing
    elif field == 'planned': state['planned']['2'] = missing
    elif field == 'history': state['history'].append({'card_id':missing,'day':1,'status':'played'})
    else: state[field].append(missing)
    with sqlite3.connect(path) as db:
        db.execute('UPDATE state SET game=? WHERE id=1',(json.dumps(state),))
    with pytest.raises(ValueError,match='Data'):
        create_app(ROOT / 'Data',path,adapters_provider=lambda: [])
