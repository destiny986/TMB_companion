"""Real browser acceptance tests. Run with: python -m pytest -m browser."""
import json
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import urlopen
from uuid import uuid4

import pytest
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / '.browser-artifacts'
pytestmark = pytest.mark.browser


@pytest.fixture
def browser_app(tmp_path, request):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0))
        port = sock.getsockname()[1]
    log = (tmp_path / 'server.log').open('w',encoding='utf-8')
    request.node.server_log = tmp_path / 'server.log'
    process = subprocess.Popen([sys.executable, str(ROOT / 'main.py'), '--port', str(port),
                                '--db',str(tmp_path / 'game.sqlite3'),'--no-browser'],
                               cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
    base = f'http://127.0.0.1:{port}'
    try:
        for _ in range(120):
            if process.poll() is not None:
                log.flush()
                pytest.fail((tmp_path / 'server.log').read_text(encoding='utf-8'))
            try:
                with urlopen(base + '/api/state',timeout=.5):
                    break
            except OSError:
                time.sleep(.1)
        else:
            pytest.fail('Server did not start')
        with sync_playwright() as p:
            try:
                browser = p.chromium.launch(channel='msedge',headless=True)
            except Exception:
                browser = p.chromium.launch(headless=True)
            yield base, browser
            browser.close()
    finally:
        process.terminate()
        process.wait(timeout=10)
        log.close()


def start_game(page, base):
    page.goto(base)
    page.get_by_role('button',name='Дреллен',exact=False).click()
    page.get_by_role('button',name='Начать приключение').click()
    expect(page.locator('#day-value')).to_have_text('1')
    expect(page.locator('#connection-status')).to_have_text('В сети')


def test_shared_game_local_flip_history_confirmations_and_reset(browser_app):
    base,browser = browser_app
    a = browser.new_page(viewport={'width':1440,'height':1000})
    b = browser.new_page()
    a.set_default_timeout(8000)
    b.set_default_timeout(8000)
    errors=[]
    a.on('pageerror',lambda e: errors.append(str(e)))
    start_game(a,base)
    b.goto(base)
    expect(b.locator('#day-value')).to_have_text('1')
    a.get_by_role('button',name='Перевернуть текущую карту').click()
    expect(a.locator('#current-card')).to_have_class('flip-card flipped')
    expect(b.locator('#current-card')).to_have_class('flip-card')
    a.get_by_role('button',name='Увеличить прогресс').click()
    expect(b.locator('#progress-value')).to_have_text('1')
    a.get_by_role('button',name='Следующая встреча',exact=False).click()
    a.get_by_role('button',name='Отмена',exact=True).click()
    expect(a.locator('#day-value')).to_have_text('1')
    a.get_by_role('button',name='Следующая встреча',exact=False).click()
    a.get_by_role('button',name='Подтвердить',exact=True).click()
    expect(b.locator('#day-value')).to_have_text('2')
    expect(a.locator('#current-card')).to_have_class('flip-card')
    a.wait_for_function("document.querySelector('#card-front').complete && document.querySelector('#card-front').naturalWidth > 0")
    ARTIFACTS.mkdir(exist_ok=True)
    a.screenshot(path=str(ARTIFACTS / 'desktop.png'),full_page=True,animations='disabled')
    a.get_by_role('button',name='История встреч',exact=False).click()
    a.locator('.history-row').first.click()
    expect(a.locator('#history-card')).to_be_visible()
    a.locator('#history-card').click()
    expect(a.locator('#history-card')).to_have_class('flip-card flipped')
    a.get_by_role('button',name='Закрыть окно').click()
    a.get_by_role('button',name='Новая игра',exact=True).click()
    a.get_by_role('button',name='Подтвердить',exact=True).click()
    expect(a.get_by_role('heading',name='Выберите тирана')).to_be_visible()
    expect(b.get_by_role('heading',name='Выберите тирана')).to_be_visible()
    a.screenshot(path=str(ARTIFACTS / 'setup.png'),full_page=True)
    assert errors == []
    a.close(); b.close()


def test_mobile_qr_special_cards_and_request_failure(browser_app, tmp_path):
    base,browser = browser_app
    page = browser.new_page(viewport={'width':390,'height':844},is_mobile=True,has_touch=True)
    page.set_default_timeout(8000)
    start_game(page,base)
    page.get_by_role('button',name='Подключить устройство').click()
    expect(page.locator('#join-qr')).to_be_visible()
    page.wait_for_function("document.querySelector('#join-qr').naturalWidth > 0")
    ARTIFACTS.mkdir(exist_ok=True)
    page.screenshot(path=str(ARTIFACTS / 'mobile-qr.png'),full_page=True)
    assert '127.0.0.1' not in page.locator('#join-url').input_value()
    page.get_by_role('button',name='Закрыть окно').click()
    page.get_by_role('button',name='Особые карты',exact=True).click()
    for width in (1440, 390):
        page.set_viewport_size({'width':width, 'height':844})
        for title, detail in (
            ('Охота на охотников', 'База · Особая 4'),
            ('Эбонитовая дверь', 'База · Особая 5'),
            ('Молнорские торговцы', 'База · Особая 6'),
            ('Грядёт заварушка', '40 дней Дейлора · Особая 1'),
        ):
            row = page.locator('.special-row').filter(has_text=title)
            expect(row).to_be_visible()
            assert row.locator('span').evaluate('(node) => node.firstChild.textContent') == title
            expect(row.locator('small')).to_have_text(detail)
        assert page.locator('#modal').evaluate('(node) => node.scrollWidth <= node.clientWidth')
        page.screenshot(path=str(ARTIFACTS / f'special-cards-{width}.png'),full_page=True)
    checks = page.locator('#modal-content input[type=checkbox]')
    apply = page.get_by_role('button',name='Применить',exact=True)
    assert checks.count() == 4
    assert all(not c.is_checked() for c in checks.all())
    expect(apply).to_be_disabled()
    before = page.request.get(base + '/api/state').json()
    selected_title = page.locator('.special-row span').first.evaluate('(node) => node.firstChild.textContent')
    checks.first.check()
    expect(apply).to_be_enabled()
    checks.first.uncheck()
    expect(apply).to_be_disabled()
    checks.first.check()
    apply.click()
    expect(page.locator('#modal')).not_to_be_visible()
    expect(page.locator('#deck-count')).to_have_text(str(before['game']['remaining_count'] + 1))
    page.get_by_role('button',name='Особые карты',exact=True).click()
    assert page.locator('#modal-content input[type=checkbox]:disabled').count() == 0
    selected_row = page.locator('.special-row').filter(has_text=selected_title)
    expect(selected_row.locator('input')).to_be_checked()
    expect(selected_row.locator('input')).to_be_enabled()
    expect(selected_row.locator('small')).to_contain_text('в колоде')
    expect(apply).to_be_disabled()
    selected_row.locator('input').uncheck()
    page.get_by_role('button',name='Закрыть окно').click()
    page.get_by_role('button',name='Особые карты',exact=True).click()
    expect(selected_row.locator('input')).to_be_checked()  # close cancels the draft
    selected_row.locator('input').uncheck()
    checks.nth(1).check()  # one atomic mixed edit
    apply.click()
    expect(page.locator('#modal')).not_to_be_visible()
    page.get_by_role('button',name='Особые карты',exact=True).click()
    expect(checks.first).not_to_be_checked()
    expect(checks.nth(1)).to_be_checked()
    checks.nth(1).uncheck()  # remove all selected specials
    apply.click()
    expect(page.locator('#modal')).not_to_be_visible()
    expect(page.locator('#deck-count')).to_have_text(str(before['game']['remaining_count']))
    after = page.request.get(base + '/api/state').json()
    for key in ('day', 'progress', 'current', 'history'):
        assert after['game'][key] == before['game'][key]
    page.reload()
    page.get_by_role('button',name='Особые карты',exact=True).click()
    expect(checks.first).not_to_be_checked()
    checks.first.check()  # removed card can be added again
    apply.click()
    expect(page.locator('#modal')).not_to_be_visible()
    page.route('**/api/actions',lambda route: route.fulfill(status=503,json={'detail':'Сохранение недоступно'}))
    page.get_by_role('button',name='Увеличить прогресс').click()
    expect(page.locator('#toast')).to_contain_text('Сохранение недоступно')
    expect(page.locator('#progress-value')).to_have_text('0')
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    page.screenshot(path=str(ARTIFACTS / 'mobile.png'),full_page=True)
    page.close()


def post_action(page, base, state, kind, payload=None):
    response = page.request.post(base + '/api/actions', data={
        'action_id': str(uuid4()), 'expected_revision': state['revision'],
        'game_id': state['game']['id'], 'kind': kind, 'payload': payload or {},
    })
    assert response.ok, response.text()
    return response.json()


def test_special_cards_draft_conflict_busy_failure_and_reconnect(browser_app):
    base, browser = browser_app
    page = browser.new_page()
    page.set_default_timeout(8000)
    page.add_init_script('window.wslist=[];window.WebSocket=class extends WebSocket{constructor(...args){super(...args);wslist.push(this)}}')
    start_game(page, base)
    state = page.request.get(base + '/api/state').json()
    page.locator('#special-button').click()
    check = page.locator('.special-row input').first
    apply = page.get_by_role('button', name='Применить', exact=True)
    check.check()
    state = post_action(page, base, state, 'counter', {'counter': 'progress', 'delta': 1})
    expect(page.locator('#progress-value')).to_have_text('1')
    apply.click()
    expect(page.locator('#toast')).to_contain_text('Игра уже изменилась')
    expect(page.locator('#modal')).not_to_be_visible()
    assert page.request.get(base + '/api/state').json() == state
    page.locator('#special-button').click()
    expect(check).not_to_be_checked()
    expect(apply).to_be_disabled()
    page.evaluate('wslist[wslist.length-1].close()')
    expect(page.locator('#connection-status')).to_have_text('Переподключение…')
    expect(apply).to_be_disabled()
    expect(page.locator('#connection-status')).to_have_text('В сети')
    expect(apply).to_be_disabled()  # reconnect must preserve the dirty-state guard
    check.check()
    pending = []
    page.route('**/api/actions', lambda route: pending.append(route))
    apply.click()
    expect(apply).to_be_disabled()
    expect(page.locator('#connection-status')).to_have_text('В сети')
    assert len(pending) == 1
    pending[0].fulfill(status=503, json={'detail': 'Сохранение недоступно'})
    expect(page.locator('#toast')).to_contain_text('Сохранение недоступно')
    ARTIFACTS.mkdir(exist_ok=True)
    page.screenshot(path=str(ARTIFACTS / 'special-save-error.png'), full_page=True)
    expect(page.locator('#modal [role=alert]')).to_have_text('Сохранение недоступно')
    expect(page.locator('#modal [role=alert]')).to_be_visible()
    expect(page.locator('#modal')).to_be_visible()
    expect(check).to_be_checked()
    expect(apply).to_be_enabled()
    assert page.request.get(base + '/api/state').json() == state
    page.unroute('**/api/actions')
    apply.click()
    expect(page.locator('#modal')).not_to_be_visible()
    page.locator('#special-button').click()
    expect(check).to_be_checked()
    expect(apply).to_be_disabled()
    expect(page.locator('#modal [role=alert]')).to_be_hidden()
    page.close()


def test_special_cards_shown_and_returned_are_checked_and_locked(browser_app):
    base, browser = browser_app
    page = browser.new_page()
    page.set_default_timeout(8000)
    start_game(page, base)
    state = page.request.get(base + '/api/state').json()
    special = state['game']['special_cards'][0]['card']['id']
    state = post_action(page, base, state, 'update_specials',
                        {'add_card_ids': [special], 'remove_card_ids': []})
    for _ in range(2):
        state = post_action(page, base, state, 'counter', {'counter': 'day', 'delta': 1})
    for _ in range(state['game']['remaining_count']):
        state = post_action(page, base, state, 'next')
        if state['game']['current']['card']['id'] == special:
            break
    assert state['game']['current']['card']['id'] == special
    for phase in ('shown', 'returned'):
        expect(page.locator('#day-value')).to_have_text(str(state['game']['day']))
        page.locator('#special-button').click()
        check = page.locator('.special-row input').first
        expect(check).to_be_checked()
        expect(check).to_be_disabled()
        expect(page.locator('.special-row small').first).to_contain_text('уже показывалась')
        expect(page.get_by_role('button', name='Применить', exact=True)).to_be_disabled()
        page.get_by_role('button', name='Закрыть окно').click()
        if phase == 'shown':
            state = post_action(page, base, state, 'return')
    page.close()


def test_history_titles_metadata_statuses_and_fallback(browser_app):
    base,browser = browser_app
    page = browser.new_page(viewport={'width':1440,'height':1000})
    page.set_default_timeout(8000)
    start_game(page,base)
    for button in ('Следующая встреча', 'Замешать назад', 'Заменить встречу'):
        page.get_by_role('button',name=button,exact=False).click()
        page.get_by_role('button',name='Подтвердить',exact=True).click()
        expect(page.locator('#modal')).not_to_be_visible()
    state = page.request.get(base + '/api/state').json()
    history = state['game']['history']
    assert {entry['status'] for entry in history} == {'played', 'returned', 'replaced'}
    # A long title from the real catalog also exercises narrow-screen wrapping.
    assert all(entry['card']['game_name'] for entry in history)
    from tmb.catalog import Catalog
    catalog = Catalog.load(ROOT / 'Data')
    history[0]['card'] = next(card for card in catalog.cards.values()
                              if card.expansion == 'База' and card.name == 'Кооп 14').public()
    # Serve a complete snapshot at the websocket boundary for controlled display cases.
    page.route_web_socket('**/ws',lambda ws: ws.send(json.dumps(state)))
    page.reload()
    expect(page.locator('#connection-status')).to_have_text('В сети')
    statuses = {'played':'Разыграна', 'returned':'Возвращена', 'replaced':'Заменена'}
    ARTIFACTS.mkdir(exist_ok=True)
    for width in (1440, 390):
        page.set_viewport_size({'width':width, 'height':1000})
        page.get_by_role('button',name='История встреч',exact=False).click()
        for index, item in enumerate(reversed(history)):
            row = page.locator('.history-row').nth(index)
            card = item['card']
            detail = f"{card['expansion']} · {card['name']}"
            assert row.locator('.history-text').evaluate('(node) => node.firstChild.textContent') == card['game_name']
            expect(row.locator('small')).to_have_text(detail)
            expect(row.locator('.history-day')).to_have_text(f"День {item['day']}")
            expect(row.locator('.history-status')).to_have_text(statuses[item['status']])
            row.click()
            expect(page.locator('#modal-title')).to_have_text(card['game_name'])
            expect(page.locator('#history-card img').first).to_have_attribute('alt',card['game_name'] + ' — лицо')
            expect(page.locator('#modal-content .join-help')).to_contain_text(detail)
            page.locator('#history-card').click()
            expect(page.locator('#history-card')).to_have_class('flip-card flipped')
            page.get_by_role('button',name='← К списку встреч',exact=True).click()
        assert page.locator('#modal').evaluate('(node) => node.scrollWidth <= node.clientWidth')
        page.screenshot(path=str(ARTIFACTS / f'history-titles-{width}.png'),full_page=True)
        page.get_by_role('button',name='Закрыть окно').click()
    history[-1]['card']['game_name'] = None
    page.reload()
    expect(page.locator('#connection-status')).to_have_text('В сети')
    page.get_by_role('button',name='История встреч',exact=False).click()
    row = page.locator('.history-row').first
    fallback_card = history[-1]['card']
    assert row.locator('.history-text').evaluate('(node) => node.firstChild.textContent') == fallback_card['name']
    expect(row.locator('small')).to_have_text(fallback_card['expansion'])
    row.click()
    expect(page.locator('#modal-title')).to_have_text(fallback_card['name'])
    page.close()


def test_audio_is_local_restarts_and_stale_confirmation_is_dismissed(browser_app):
    base,browser = browser_app
    a,b = browser.new_page(),browser.new_page()
    a.set_default_timeout(8000); b.set_default_timeout(8000)
    start_game(a,base); b.goto(base)
    expect(b.locator('#day-value')).to_have_text('1')
    a.get_by_role('button',name='Воспроизвести озвучку',exact=True).click()
    a.wait_for_function("!document.querySelector('#narration').paused")
    assert b.locator('#narration').evaluate('(audio) => audio.paused')
    a.get_by_role('button',name='Остановить озвучку',exact=True).click()
    assert a.locator('#narration').evaluate('(audio) => audio.paused && audio.currentTime === 0')
    a.get_by_role('button',name='Воспроизвести озвучку',exact=True).click()
    a.wait_for_function("!document.querySelector('#narration').paused")
    b.locator('#next-button').click(); b.get_by_role('button',name='Подтвердить',exact=True).click()
    expect(a.locator('#day-value')).to_have_text('2')
    assert a.locator('#narration').evaluate('(audio) => audio.paused && audio.currentTime === 0')
    a.locator('#next-button').click()
    b.locator('#next-button').click(); b.get_by_role('button',name='Подтвердить',exact=True).click()
    expect(a.locator('#day-value')).to_have_text('3')
    a.get_by_role('button',name='Подтвердить',exact=True).click()
    expect(a.locator('#toast')).to_contain_text('Игра уже изменилась')
    expect(a.locator('#day-value')).to_have_text('3')
    expect(a.locator('#modal')).not_to_be_visible()
    a.close(); b.close()


def test_reconnect_retries_failed_image_without_resetting_healthy_flip(browser_app):
    base,browser = browser_app
    page = browser.new_page()
    page.set_default_timeout(8000)
    page.add_init_script('window.wslist=[];window.WebSocket=class extends WebSocket{constructor(...args){super(...args);wslist.push(this)}}')
    requests=[]
    def face_request(route):
        requests.append(route.request.url)
        if len(requests) == 1:
            route.abort('internetdisconnected')
        else:
            route.continue_()
    page.route('**/media/*/front*',face_request)
    start_game(page,base)
    page.wait_for_function("document.querySelector('#card-front').complete && !!document.querySelector('#card-front').src && !document.querySelector('#card-front').naturalWidth")
    page.evaluate('wslist[0].close()')
    page.wait_for_function("wslist.length>1 && document.querySelector('#connection-dot').classList.contains('online')")
    page.wait_for_function("document.querySelector('#card-front').naturalWidth > 0",timeout=5000)
    assert len(requests) >= 2
    page.locator('#current-card').click()
    page.evaluate('wslist[wslist.length-1].close()')
    page.wait_for_function("wslist.length>2 && document.querySelector('#connection-dot').classList.contains('online')")
    expect(page.locator('#current-card')).to_have_class('flip-card flipped')
    page.close()


def test_normal_websocket_close_does_not_report_server_error(browser_app,request):
    base,browser = browser_app
    page = browser.new_page()
    page.add_init_script('window.wslist=[];window.WebSocket=class extends WebSocket{constructor(...args){super(...args);wslist.push(this)}}')
    start_game(page,base)
    page.evaluate('wslist[0].close()')
    page.wait_for_function("wslist.length>1 && document.querySelector('#connection-dot').classList.contains('online')")
    # Verify the real ASGI server's log, after it has processed the disconnect.
    assert 'Exception in ASGI application' not in request.node.server_log.read_text(encoding='utf-8',errors='replace')
    page.close()
