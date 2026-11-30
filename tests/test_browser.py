"""Real browser acceptance tests. Run with: python -m pytest -m browser."""
import base64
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
            if getattr(request, 'param', 'chromium') == 'webkit':
                if not Path(p.webkit.executable_path).is_file():
                    pytest.skip('Install Safari engine: python -m playwright install webkit')
                browser = p.webkit.launch(headless=True)
            else:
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


def assert_card_pixels_match(page, actual, expected):
    if actual == expected:
        return
    difference = page.evaluate('''async sources => {
        const pixels = async source => {
            const img = new Image(); img.src = 'data:image/png;base64,' + source;
            await img.decode();
            const canvas = document.createElement('canvas');
            canvas.width = img.width; canvas.height = img.height;
            const context = canvas.getContext('2d'); context.drawImage(img, 0, 0);
            return {width: img.width, height: img.height,
                data: context.getImageData(0, 0, img.width, img.height).data};
        };
        const [a, b] = await Promise.all(sources.map(pixels));
        if (a.width !== b.width || a.height !== b.height) return 255;
        let maximum = 0;
        for (let i = 0; i < a.data.length; i++) {
            maximum = Math.max(maximum, Math.abs(a.data[i] - b.data[i]));
        }
        return maximum;
    }''', [base64.b64encode(png).decode() for png in (actual, expected)])
    # Compositing a rotated back can round individual color channels by 1/255.
    assert difference <= 1, f'Card rendering differs by {difference}/255'


def test_wide_layout_enlarges_card_and_keeps_controls_in_view(browser_app):
    base, browser = browser_app
    page = browser.new_page()
    start_game(page, base)
    page.wait_for_function('document.querySelector("#card-front").naturalWidth > 0')
    controls = ('.adventure-line', '.left-tools', '.counters', '.audio-tools',
                '.encounter-actions', '.card-caption', '.topbar', 'footer')
    ARTIFACTS.mkdir(exist_ok=True)
    for width, height in ((1001, 768), (1024, 768), (1280, 720),
                          (1366, 768), (1536, 864), (1920, 1080)):
        page.set_viewport_size({'width': width, 'height': height})
        assert page.evaluate('document.documentElement.scrollHeight <= innerHeight'), (width, height)
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), (width, height)
        card = page.locator('#current-card').bounding_box()
        ratio = page.locator('#card-front').evaluate('(img) => img.naturalWidth / img.naturalHeight')
        image_width = min(card['width'], card['height'] * ratio)
        previous_width = min(420, max(340, min(height * .51, 600)) * ratio)
        assert image_width > previous_width * 1.05, (width, height, image_width, previous_width)
        for selector in controls:
            box = page.locator(selector).bounding_box()
            assert box and box['x'] >= 0 and box['y'] >= 0, selector
            assert box['x'] + box['width'] <= width + 1, selector
            assert box['y'] + box['height'] <= height + 1, selector
        actions = page.locator('.encounter-actions .button')
        boxes = [button.bounding_box() for button in actions.all()]
        assert max(box['width'] for box in boxes) - min(box['width'] for box in boxes) < 1
        assert max(box['height'] for box in boxes) - min(box['height'] for box in boxes) < 1
        counters = page.locator('.counters').bounding_box()
        audio = page.locator('.audio-tools').bounding_box()
        left = page.locator('.left-tools').bounding_box()
        assert left['x'] + left['width'] <= card['x']
        assert counters['x'] >= card['x'] + card['width'] - 1
        assert counters['y'] + counters['height'] <= audio['y']
        assert audio['y'] + audio['height'] <= boxes[0]['y']
        page.screenshot(path=str(ARTIFACTS / f'wide-{width}x{height}.png'), animations='disabled')
    page.set_viewport_size({'width': 1001, 'height': 500})
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    page.locator('#replace-button').scroll_into_view_if_needed()
    expect(page.locator('#replace-button')).to_be_in_viewport()
    page.locator('#replace-button').click()
    expect(page.locator('#modal')).to_be_visible()
    page.close()


def test_layout_switches_between_mobile_and_wide_at_1001(browser_app):
    base, browser = browser_app
    page = browser.new_page()
    start_game(page, base)
    for width in (1001, 1000, 900, 768, 721, 720, 390, 320, 1001):
        page.set_viewport_size({'width': width, 'height': 844})
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        card = page.locator('#current-card').bounding_box()
        counters = page.locator('.counters').bounding_box()
        actions = page.locator('.encounter-actions').bounding_box()
        if width >= 1001:
            expect(page.locator('.deck-note')).to_be_visible()
            assert counters['x'] >= card['x'] + card['width'] - 1
        else:
            expect(page.locator('.deck-note')).to_be_hidden()
            assert counters['y'] + counters['height'] <= card['y']
            assert actions['y'] >= card['y'] + card['height']
            special = page.locator('#special-button').bounding_box()
            history = page.locator('#history-button').bounding_box()
            audio = page.locator('.audio-tools').bounding_box()
            assert special['y'] == history['y']
            assert history['y'] + history['height'] <= card['y']
            rewards = page.locator('#rewards-button').bounding_box()
            assert history['y'] + history['height'] <= rewards['y']
            assert rewards['y'] + rewards['height'] <= card['y']
            assert rewards['x'] + rewards['width'] / 2 == pytest.approx(width / 2, abs=1)
            assert card['y'] + card['height'] <= audio['y']
            assert audio['y'] + audio['height'] <= actions['y']
    page.close()


def test_rewards_current_history_and_local_media(browser_app):
    base, browser = browser_app
    a, b = browser.new_page(), browser.new_page()
    a.set_default_timeout(8000)
    b.set_default_timeout(8000)
    start_game(a, base)
    b.goto(base)
    expect(b.locator('#connection-status')).to_have_text('В сети')
    before = a.request.get(base + '/api/state').json()
    a.locator('#current-card').click()
    a.locator('#audio-button').click()
    a.wait_for_function("!document.querySelector('#narration').paused && document.querySelector('#narration').currentTime > 0")
    toggle = a.get_by_role('button', name='Добавить награду', exact=True)
    toggle.click()
    expect(a.locator('#reward-button')).to_have_attribute('aria-pressed', 'true')
    expect(b.locator('#reward-button')).to_have_attribute('aria-pressed', 'true')
    expect(a.locator('#current-card')).to_have_class('flip-card flipped')
    media = a.locator('#narration').evaluate('(audio) => ({paused:audio.paused, time:audio.currentTime, ended:audio.ended, ready:audio.readyState})')
    assert not media['paused'] and media['time'] > 0, media
    after = a.request.get(base + '/api/state').json()
    assert after['game'] == {**before['game'], 'rewards': [before['game']['current']['card']]}
    a.locator('#reward-button').click()
    expect(b.locator('#reward-button')).to_have_attribute('aria-pressed', 'false')
    state = a.request.get(base + '/api/state').json()
    post_action(a, base, state, 'next')
    expect(a.locator('#day-value')).to_have_text('2')
    a.locator('#history-button').click()
    a.locator('.history-row').first.click()
    a.locator('#history-card').click()
    a.locator('#modal').get_by_role('button', name='Добавить награду', exact=True).click()
    expect(a.locator('#history-card')).to_have_class('flip-card flipped')
    expect(a.locator('#modal').get_by_role('button', name='Убрать награду', exact=True)).to_be_enabled()
    assert a.request.get(base + '/api/state').json()['game']['rewards'] == [before['game']['current']['card']]
    a.locator('#modal').get_by_role('button', name='Убрать награду', exact=True).click()
    expect(a.locator('#modal').get_by_role('button', name='Добавить награду', exact=True)).to_be_enabled()
    expect(a.locator('#history-card')).to_have_class('flip-card flipped')
    a.close(); b.close()


@pytest.mark.parametrize('source', ['current', 'history'])
def test_reward_toggle_keeps_keyboard_focus(browser_app, source):
    base, browser = browser_app
    page = browser.new_page()
    start_game(page, base)
    if source == 'history':
        state = page.request.get(base + '/api/state').json()
        post_action(page, base, state, 'next')
        expect(page.locator('#day-value')).to_have_text('2')
        page.locator('#history-button').click()
        page.locator('.history-row').first.click()
    toggle = page.locator('#reward-button' if source == 'current' else '#history-reward-button')
    toggle.focus()
    page.keyboard.press('Space')
    expect(toggle).to_have_attribute('aria-pressed', 'true')
    expect(toggle).to_be_enabled()
    expect(toggle).to_be_focused()
    # Do not reclaim focus if the user moves to another control during a request.
    pending = []
    page.route('**/api/actions', lambda route: pending.append(route), times=1)
    page.keyboard.press('Space')
    expect(toggle).to_be_disabled()
    other = page.locator('#audio-button' if source == 'current' else '#history-card')
    other.focus()
    pending[0].continue_()
    expect(toggle).to_be_enabled()
    expect(other).to_be_focused()
    page.close()


def test_rewards_list_viewer_and_remote_updates(browser_app):
    base, browser = browser_app
    a = browser.new_page(viewport={'width': 390, 'height': 844})
    b = browser.new_page()
    a.set_default_timeout(8000)
    errors = []
    a.on('pageerror', lambda error: errors.append(str(error)))
    start_game(a, base)
    b.goto(base)
    a.locator('#rewards-button').click()
    expect(a.locator('#rewards-list').get_by_text('Пока нет наград', exact=True)).to_be_visible()
    state = a.request.get(base + '/api/state').json()
    first = state['game']['current']['card']
    state = post_action(b, base, state, 'set_reward', {'card_id': first['id'], 'enabled': True})
    state = post_action(b, base, state, 'next')
    second = state['game']['current']['card']
    state = post_action(b, base, state, 'set_reward', {'card_id': second['id'], 'enabled': True})
    rows = a.locator('.reward-row')
    expect(rows).to_have_count(2)
    expect(rows.first.locator('.history-text')).to_contain_text(second['game_name'])
    assert a.locator('.history-day, .history-status').count() == 0
    rows.first.locator('.reward-open').click()
    a.locator('#reward-card').click()
    state = post_action(b, base, state, 'counter', {'counter': 'progress', 'delta': 1})
    expect(a.locator('#progress-value')).to_have_text('1')
    expect(a.locator('#reward-card')).to_have_class('flip-card flipped')
    state = post_action(b, base, state, 'set_reward', {'card_id': second['id'], 'enabled': False})
    expect(a.locator('#modal-title')).to_have_text('Награды')
    expect(rows).to_have_count(1)
    rows.first.locator('.reward-open').click()
    a.locator('#modal').get_by_role('button', name='Убрать награду', exact=True).click()
    expect(a.locator('#modal-title')).to_have_text('Награды')
    expect(a.locator('#rewards-list').get_by_text('Пока нет наград', exact=True)).to_be_visible()
    # Row removal is independent of opening the card.
    state = a.request.get(base + '/api/state').json()
    state = post_action(b, base, state, 'set_reward', {'card_id': first['id'], 'enabled': True})
    rows.first.get_by_role('button', name='Убрать награду', exact=False).click()
    expect(rows).to_have_count(0)
    expect(a.locator('#modal-title')).to_have_text('Награды')
    a.get_by_role('button', name='Закрыть окно').click()
    a.reload()
    a.locator('#rewards-button').click()
    expect(a.locator('#rewards-list').get_by_text('Пока нет наград', exact=True)).to_be_visible()
    assert not errors
    a.close(); b.close()


def test_rewards_errors_conflicts_and_mutation_lock(browser_app):
    base, browser = browser_app
    page = browser.new_page(viewport={'width': 390, 'height': 600})
    page.set_default_timeout(8000)
    page.add_init_script('window.wslist=[];window.WebSocket=class extends WebSocket{constructor(...args){super(...args);wslist.push(this)}}')
    start_game(page, base)
    page.locator('#reward-button').click()
    expect(page.locator('#reward-button')).to_have_attribute('aria-pressed', 'true')
    page.locator('#rewards-button').click()
    page.locator('.reward-open').click()
    page.locator('#reward-card').click()
    remove = page.locator('#modal').get_by_role('button', name='Убрать награду', exact=True)
    pending = []
    page.route('**/api/actions', lambda route: pending.append(route), times=1)
    remove.click()
    expect(remove).to_be_disabled()
    expect(page.locator('#modal-close')).to_be_disabled()
    page.keyboard.press('Escape')
    expect(page.locator('#modal')).to_be_visible()
    pending[0].fulfill(status=503, content_type='application/json', body=json.dumps({'detail': 'Ошибка сохранения'}))
    expect(page.locator('#modal-status')).to_contain_text('Ошибка сохранения')
    expect(remove).to_be_enabled()
    expect(page.locator('#reward-card')).to_have_class('flip-card flipped')
    def conflict(route):
        state = page.request.get(base + '/api/state').json()
        post_action(page, base, state, 'counter', {'counter': 'progress', 'delta': 1})
        route.continue_()
    page.route('**/api/actions', conflict, times=1)
    remove.click()
    expect(page.locator('#modal-status')).to_contain_text('Игра уже изменилась')
    expect(page.locator('#reward-card')).to_have_class('flip-card flipped')
    page.evaluate('wslist[wslist.length-1].close()')
    expect(page.locator('#connection-status')).to_have_text('Переподключение…')
    expect(remove).to_be_disabled()
    expect(page.locator('#connection-status')).to_have_text('В сети')
    expect(remove).to_be_enabled()
    remove.click()
    expect(page.locator('#modal-title')).to_have_text('Награды')
    page.close()


def test_rewards_scroll_focus_long_titles_and_reset(browser_app):
    from tmb.catalog import Catalog
    base, browser = browser_app
    page = browser.new_page(viewport={'width': 390, 'height': 600})
    start_game(page, base)
    state = page.request.get(base + '/api/state').json()
    cards = list(Catalog.load(ROOT / 'Data').cards.values())[:20]
    for card in cards:
        state = post_action(page, base, state, 'set_reward', {'card_id': card.id, 'enabled': True})
    page.locator('#rewards-button').click()
    rows = page.locator('.reward-row')
    expect(rows).to_have_count(20)
    remove = rows.nth(5).get_by_role('button', name='Убрать награду', exact=False)
    remove.focus()
    scroll = page.locator('#modal').evaluate('(node) => node.scrollTop')
    state = post_action(page, base, state, 'counter', {'counter': 'progress', 'delta': 1})
    expect(page.locator('#progress-value')).to_have_text('1')
    expect(remove).to_be_focused()
    assert page.locator('#modal').evaluate('(node) => node.scrollTop') == scroll
    removed_id = rows.nth(5).get_attribute('data-card-id')
    remove.click()
    expect(rows).to_have_count(19)
    expect(rows.nth(5).get_by_role('button', name='Убрать награду', exact=False)).to_be_focused()
    assert removed_id not in rows.evaluate_all('(rows) => rows.map(row => row.dataset.cardId)')
    opening = rows.nth(14).locator('.reward-open')
    opening.scroll_into_view_if_needed()
    opening.focus()
    scroll = page.locator('#modal').evaluate('(node) => node.scrollTop')
    opening.click()
    back = page.get_by_role('button', name='← К списку наград', exact=True)
    expect(back).to_be_focused()
    back.click()
    expect(opening).to_be_focused()
    assert page.locator('#modal').evaluate('(node) => node.scrollTop') == scroll
    card_id = rows.nth(14).get_attribute('data-card-id')
    opening.click()
    state = page.request.get(base + '/api/state').json()
    post_action(page, base, state, 'set_reward', {'card_id': card_id, 'enabled': False})
    expect(page.locator('#modal-title')).to_have_text('Награды')
    expect(rows).to_have_count(18)
    expect(rows.nth(14).locator('.reward-open')).to_be_focused()
    assert page.locator('#modal').evaluate('(node) => node.scrollTop') == scroll
    ARTIFACTS.mkdir(exist_ok=True)
    for width in (320, 390, 1440):
        page.set_viewport_size({'width': width, 'height': 844})
        page.locator('#modal').evaluate('(node) => node.scrollTop = 0')
        assert page.locator('#modal').evaluate('(node) => node.scrollWidth <= node.clientWidth')
        page.screenshot(path=str(ARTIFACTS / f'rewards-list-{width}.png'), full_page=True)
    rows.first.locator('.reward-open').click()
    page.locator('#modal').get_by_role('button', name='Убрать награду', exact=True).scroll_into_view_if_needed()
    page.locator('#reward-card img').evaluate_all('(images) => Promise.all(images.map(image => image.decode()))')
    page.screenshot(path=str(ARTIFACTS / 'reward-viewer.png'), full_page=True, animations='disabled')
    state = page.request.get(base + '/api/state').json()
    post_action(page, base, state, 'reset')
    expect(page.locator('#modal')).not_to_be_visible()
    page.close()


def test_wide_card_flip_does_not_introduce_page_scroll(browser_app):
    base, browser = browser_app
    page = browser.new_page(viewport={'width': 1920, 'height': 1080})
    page.emulate_media(reduced_motion='no-preference')
    start_game(page, base)
    page.wait_for_function('document.querySelector("#card-back").naturalWidth > 0')
    for _ in range(2):
        page.locator('#current-card').click()
        overflow = page.evaluate('''async () => {
            const frames = [];
            const start = performance.now();
            while (performance.now() - start < 800) {
                await new Promise(requestAnimationFrame);
                if (document.documentElement.scrollHeight > innerHeight ||
                    document.documentElement.scrollWidth > innerWidth) {
                    frames.push([document.documentElement.scrollWidth,
                                 document.documentElement.scrollHeight]);
                }
            }
            return frames;
        }''')
        assert not overflow, overflow
    page.close()


@pytest.mark.parametrize('browser_app', ['chromium', 'webkit'], indirect=True)
def test_tablet_rotation_matches_fresh_card_layout(browser_app):
    base, browser = browser_app
    device = {'is_mobile': True, 'has_touch': True, 'device_scale_factor': 2}
    page = browser.new_page(viewport={'width': 820, 'height': 1180}, **device)
    start_game(page, base)
    ARTIFACTS.mkdir(exist_ok=True)
    for portrait, landscape in (((820, 1180), (1180, 820)),
                                ((768, 1024), (1024, 768)),
                                ((834, 1194), (1194, 834))):
        page.set_viewport_size({'width': portrait[0], 'height': portrait[1]})
        expect(page.locator('.deck-note')).to_be_hidden()
        page.evaluate('''() => new Promise(resolve =>
            requestAnimationFrame(() => requestAnimationFrame(resolve)))''')
        page.set_viewport_size({'width': landscape[0], 'height': landscape[1]})
        fresh = browser.new_page(viewport={'width': landscape[0], 'height': landscape[1]}, **device)
        fresh.goto(base)
        for target in (page, fresh):
            expect(target.locator('.deck-note')).to_be_visible()
            target.wait_for_function('''() => ['#card-front', '#card-back', '.brand-logo']
                .every(selector => {const img = document.querySelector(selector);
                    return img.complete && img.naturalWidth > 0;})''')
            target.evaluate('document.fonts.ready')
            target.evaluate('window.scrollTo(0, 0)')
        for selector in ('#current-card', '.flip-inner', '#card-front', '#card-back'):
            rotated = page.locator(selector).bounding_box()
            initial = fresh.locator(selector).bounding_box()
            assert rotated['width'] == pytest.approx(initial['width'], abs=1), (landscape, selector)
            assert rotated['height'] == pytest.approx(initial['height'], abs=1), (landscape, selector)
        engine = browser.browser_type.name
        rotated_image = page.locator('#current-card').screenshot(
            path=str(ARTIFACTS / f'rotation-{engine}-{landscape[0]}.png'), animations='disabled')
        fresh_image = fresh.locator('#current-card').screenshot(animations='disabled')
        assert_card_pixels_match(page, rotated_image, fresh_image)
        # Resizing must also repaint the back without resetting the local flip.
        for target in (page, fresh):
            target.locator('#current-card').click()
            target.wait_for_function('''document.querySelector('.flip-inner')
                .getAnimations().every(animation => animation.playState === 'finished')''')
        state = page.request.get(base + '/api/state').json()
        sources = page.locator('#current-card img').evaluate_all('(images) => images.map(img => img.src)')
        page.set_viewport_size({'width': portrait[0], 'height': portrait[1]})
        page.evaluate('''() => new Promise(resolve =>
            requestAnimationFrame(() => requestAnimationFrame(resolve)))''')
        page.set_viewport_size({'width': landscape[0], 'height': landscape[1]})
        expect(page.locator('#current-card')).to_have_attribute('aria-pressed', 'true')
        expect(page.locator('#current-card')).to_have_class('flip-card flipped')
        rotated_back = page.locator('#current-card').screenshot(
            path=str(ARTIFACTS / f'rotation-back-{engine}-{landscape[0]}.png'), animations='disabled')
        fresh_back = fresh.locator('#current-card').screenshot(
            path=str(ARTIFACTS / f'fresh-back-{engine}-{landscape[0]}.png'), animations='disabled')
        assert_card_pixels_match(page, rotated_back, fresh_back)
        assert page.locator('#current-card img').evaluate_all('(images) => images.map(img => img.src)') == sources
        assert page.request.get(base + '/api/state').json() == state
        page.locator('#current-card').click()
        page.wait_for_function('''document.querySelector('.flip-inner')
            .getAnimations().every(animation => animation.playState === 'finished')''')
        fresh.close()
    page.close()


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
            assert row.locator('.special-copy').evaluate('(node) => node.firstChild.textContent') == title
            expect(row.locator('small')).to_have_text(detail)
            for button in row.get_by_role('button').all():
                bounds = button.bounding_box()
                assert bounds['width'] >= 44 and bounds['height'] >= 44
        assert page.locator('#modal').evaluate('(node) => node.scrollWidth <= node.clientWidth')
        page.screenshot(path=str(ARTIFACTS / f'special-cards-{width}.png'),full_page=True)
    assert page.locator('#modal-content input[type=checkbox]').count() == 0
    assert page.get_by_role('button',name='Применить',exact=True).count() == 0
    before = page.request.get(base + '/api/state').json()
    first = page.locator('.special-row').nth(0)
    second = page.locator('.special-row').nth(1)
    first.get_by_role('button',name='Положить сверху',exact=False).click()
    expect(page.locator('#modal')).to_be_visible()
    expect(page.locator('#deck-count')).to_have_text(str(before['game']['remaining_count'] + 1))
    expect(first.get_by_role('button',name='Убрать из колоды',exact=False)).to_be_enabled()
    expect(first.locator('.special-status')).to_have_text('В колоде')
    second.get_by_role('button',name='Положить сверху',exact=False).click()
    expect(page.locator('#deck-count')).to_have_text(str(before['game']['remaining_count'] + 2))
    page.get_by_role('button',name='Закрыть окно').click()
    page.get_by_role('button',name='Особые карты',exact=True).click()
    expect(first.get_by_role('button',name='Убрать из колоды',exact=False)).to_be_enabled()
    first.get_by_role('button',name='Убрать из колоды',exact=False).click()
    first.get_by_role('button',name='Замешать в колоду',exact=False).click()
    expect(page.locator('#deck-count')).to_have_text(str(before['game']['remaining_count'] + 2))
    first.get_by_role('button',name='Убрать из колоды',exact=False).click()
    second.get_by_role('button',name='Убрать из колоды',exact=False).click()
    expect(page.locator('#deck-count')).to_have_text(str(before['game']['remaining_count']))
    after = page.request.get(base + '/api/state').json()
    for key in ('day', 'progress', 'current', 'history'):
        assert after['game'][key] == before['game'][key]
    page.reload()
    page.get_by_role('button',name='Особые карты',exact=True).click()
    first.get_by_role('button',name='Положить сверху',exact=False).click()
    expect(first.get_by_role('button',name='Убрать из колоды',exact=False)).to_be_enabled()
    page.route('**/api/actions',lambda route: route.fulfill(status=503,json={'detail':'Сохранение недоступно'}))
    first.get_by_role('button',name='Убрать из колоды',exact=False).click()
    expect(page.locator('#modal-status')).to_contain_text('Сохранение недоступно')
    expect(first.get_by_role('button',name='Убрать из колоды',exact=False)).to_be_enabled()
    expect(page.locator('#progress-value')).to_have_text('0')
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    page.screenshot(path=str(ARTIFACTS / 'mobile.png'),full_page=True)
    page.close()


def test_special_cards_live_updates_conflicts_and_pending_controls(browser_app):
    base, browser = browser_app
    page = browser.new_page(viewport={'width':390, 'height':500})
    other = browser.new_page()
    page.set_default_timeout(8000)
    other.set_default_timeout(8000)
    start_game(page, base)
    other.goto(base)
    expect(other.locator('#connection-status')).to_have_text('В сети')
    for client in (page, other):
        client.get_by_role('button',name='Особые карты',exact=True).click()
    first = page.locator('.special-row').first
    other.locator('.special-row').first.get_by_role('button',name='Положить сверху',exact=False).click()
    expect(first.get_by_role('button',name='Убрать из колоды',exact=False)).to_be_enabled()
    # The next click captures the revision received while the dialog was open.
    second = page.locator('.special-row').nth(1)
    second.get_by_role('button',name='Положить сверху',exact=False).click()
    expect(other.locator('.special-row').nth(1).get_by_role('button',name='Убрать из колоды',exact=False)).to_be_enabled()

    scroll = page.locator('#modal').evaluate('(node) => { node.scrollTop = 40; return node.scrollTop; }')
    assert scroll > 0
    state = page.request.get(base + '/api/state').json()
    state = post_action(page, base, state, 'counter', {'counter':'progress', 'delta':1})
    expect(page.locator('#progress-value')).to_have_text('1')
    assert page.locator('#modal').evaluate('(node) => node.scrollTop') == scroll
    ARTIFACTS.mkdir(exist_ok=True)
    page.screenshot(path=str(ARTIFACTS / 'special-actions-390.png'), full_page=True)

    def concurrent_change(route):
        state = page.request.get(base + '/api/state').json()
        post_action(page, base, state, 'counter', {'counter':'progress', 'delta':1})
        route.continue_()
    page.route('**/api/actions', concurrent_change, times=1)
    first.get_by_role('button',name='Убрать из колоды',exact=False).click()
    expect(page.locator('#modal-status')).to_contain_text('Игра уже изменилась')
    expect(page.locator('#modal')).to_be_visible()
    expect(first.get_by_role('button',name='Убрать из колоды',exact=False)).to_be_enabled()

    pending = []
    page.route('**/api/actions', lambda route: pending.append(route), times=1)
    first.get_by_role('button',name='Убрать из колоды',exact=False).click()
    expect(page.get_by_role('button',name='Закрыть окно')).to_be_disabled()
    assert all(button.is_disabled() for button in page.locator('.special-action').all())
    page.keyboard.press('Escape')
    expect(page.locator('#modal')).to_be_visible()
    assert len(pending) == 1
    pending[0].continue_()
    expect(first.get_by_role('button',name='Положить сверху',exact=False)).to_be_enabled()
    expect(page.get_by_role('button',name='Закрыть окно')).to_be_enabled()
    expect(other.locator('.special-row').first.get_by_role('button',name='Положить сверху',exact=False)).to_be_enabled()
    page.close()
    other.close()


def post_action(page, base, state, kind, payload=None):
    response = page.request.post(base + '/api/actions', data={
        'action_id': str(uuid4()), 'expected_revision': state['revision'],
        'game_id': state['game']['id'], 'kind': kind, 'payload': payload or {},
    })
    assert response.ok, response.text()
    return response.json()


def test_return_mode_dialog_cancels_and_keeps_day_restriction_after_reconnect(browser_app):
    base, browser = browser_app
    page = browser.new_page()
    page.set_default_timeout(8000)
    page.add_init_script('window.wslist=[];window.WebSocket=class extends WebSocket{constructor(...args){super(...args);wslist.push(this)}}')
    start_game(page, base)
    state = page.request.get(base + '/api/state').json()
    expect(page.locator('#return-button .action-detail')).to_have_text('+1 день / тот же день')
    expect(page.locator('#return-button [data-icon]')).to_have_attribute('data-icon', 'shuffle')
    for day in (1, 2, 3):
        if day > 1:
            state = post_action(page, base, state, 'counter', {'counter': 'day', 'delta': 1})
        expect(page.locator('#day-value')).to_have_text(str(day))
        page.locator('#return-button').click()
        expect(page.locator('#modal-title')).to_have_text('Замешать встречу назад')
        expect(page.locator('#modal-actions button')).to_have_count(3)
        expect(page.get_by_role('button', name='+1 день', exact=True)).to_be_enabled()
        expect(page.get_by_role('button', name='тот же день', exact=True)).to_be_disabled()
        expect(page.get_by_text('Доступно с дня 4', exact=True)).to_be_visible()
        page.get_by_role('button', name='Отмена', exact=True).click()
        expect(page.locator('#modal')).not_to_be_visible()
        assert page.request.get(base + '/api/state').json() == state
    page.locator('#return-button').click()
    advance = page.get_by_role('button', name='+1 день', exact=True)
    same_day = page.get_by_role('button', name='тот же день', exact=True)
    page.evaluate('wslist[wslist.length-1].close()')
    expect(page.locator('#connection-status')).to_have_text('Переподключение…')
    expect(advance).to_be_disabled()
    expect(same_day).to_be_disabled()
    expect(page.locator('#connection-status')).to_have_text('В сети')
    expect(advance).to_be_enabled()
    expect(same_day).to_be_disabled()
    state = post_action(page, base, state, 'counter', {'counter': 'day', 'delta': 1})
    expect(same_day).to_be_enabled()
    expect(page.get_by_text('Доступно с дня 4', exact=True)).to_be_hidden()
    state = post_action(page, base, state, 'counter', {'counter': 'day', 'delta': -1})
    expect(same_day).to_be_disabled()
    page.get_by_role('button', name='Отмена', exact=True).click()
    assert page.request.get(base + '/api/state').json() == state
    page.close()


def test_return_modes_apply_once_and_sync_the_new_encounter(browser_app):
    base, browser = browser_app
    a, b = browser.new_page(), browser.new_page()
    a.set_default_timeout(8000)
    b.set_default_timeout(8000)
    start_game(a, base)
    b.goto(base)
    expect(b.locator('#connection-status')).to_have_text('В сети')
    before = a.request.get(base + '/api/state').json()
    a.locator('#return-button').click()
    a.get_by_role('button', name='+1 день', exact=True).click()
    expect(a.locator('#modal')).not_to_be_visible()
    expect(a.locator('#day-value')).to_have_text('2')
    expect(b.locator('#day-value')).to_have_text('2')
    state = a.request.get(base + '/api/state').json()
    assert state['revision'] == before['revision'] + 1
    assert state['game']['remaining_count'] == before['game']['remaining_count'] + 1
    assert state['game']['history'][-1] == {
        'card': before['game']['current']['card'], 'day': 1, 'status': 'returned'}
    for _ in range(2):
        state = post_action(a, base, state, 'next')
    state = post_action(a, base, state, 'counter', {'counter': 'progress', 'delta': 1})
    expect(a.locator('#day-value')).to_have_text('4')
    expect(b.locator('#day-value')).to_have_text('4')
    before = state
    a.locator('#current-card').click()
    a.get_by_role('button', name='Воспроизвести озвучку', exact=True).click()
    a.wait_for_function("!document.querySelector('#narration').paused")
    a.locator('#return-button').click()
    a.get_by_role('button', name='тот же день', exact=True).click()
    expect(a.locator('#modal')).not_to_be_visible()
    state = a.request.get(base + '/api/state').json()
    assert state['revision'] == before['revision'] + 1
    assert state['game']['day'] == 4 and state['game']['progress'] == 1
    assert state['game']['remaining_count'] == before['game']['remaining_count']
    assert state['game']['current']['card']['id'] != before['game']['current']['card']['id']
    assert state['game']['history'][-1] == {
        'card': before['game']['current']['card'], 'day': 4, 'status': 'returned'}
    for page in (a, b):
        expect(page.locator('#card-front')).to_have_attribute('src', state['game']['current']['card']['front'])
        expect(page.locator('#day-value')).to_have_text('4')
        expect(page.locator('#progress-value')).to_have_text('1')
    expect(a.locator('#current-card')).not_to_have_class('flip-card flipped')
    assert a.locator('#narration').evaluate('(audio) => audio.paused && audio.currentTime === 0')
    for width in (320, 390, 1001, 1440):
        a.set_viewport_size({'width': width, 'height': 900})
        button = a.locator('#return-button')
        button.scroll_into_view_if_needed()
        assert button.evaluate('(node) => node.scrollWidth <= node.clientWidth')
        a.locator('#return-button').click()
        assert a.evaluate('document.documentElement.scrollWidth <= innerWidth')
        assert a.locator('#modal').evaluate('(node) => node.scrollWidth <= node.clientWidth')
        for label in ('+1 день', 'тот же день', 'Отмена'):
            expect(a.get_by_role('button', name=label, exact=True)).to_be_in_viewport()
        ARTIFACTS.mkdir(exist_ok=True)
        a.screenshot(path=str(ARTIFACTS / f'return-modes-{width}.png'), full_page=True)
        a.get_by_role('button', name='Отмена', exact=True).click()
    a.close()
    b.close()


def test_return_modes_block_pending_requests_show_errors_and_reject_stale_dialog(browser_app):
    base, browser = browser_app
    page = browser.new_page()
    page.set_default_timeout(8000)
    start_game(page, base)
    state = page.request.get(base + '/api/state').json()
    for _ in range(3):
        state = post_action(page, base, state, 'next')
    expect(page.locator('#day-value')).to_have_text('4')
    page.locator('#return-button').click()
    advance = page.get_by_role('button', name='+1 день', exact=True)
    same_day = page.get_by_role('button', name='тот же день', exact=True)
    pending = []
    page.route('**/api/actions', lambda route: pending.append(route))
    same_day.click()
    expect(advance).to_be_disabled()
    expect(same_day).to_be_disabled()
    page.keyboard.press('Escape')
    expect(page.locator('#modal')).to_be_visible()
    expect(page.get_by_role('button', name='Отмена', exact=True)).to_be_disabled()
    expect(page.get_by_role('button', name='Закрыть окно', exact=True)).to_be_disabled()
    page.mouse.click(2, 2)  # The native dialog backdrop must not dismiss a pending action.
    expect(page.locator('#modal')).to_be_visible()
    assert len(pending) == 1
    pending.pop().fulfill(status=503, json={'detail': 'Сохранение недоступно'})
    expect(page.locator('#modal [role=alert]')).to_have_text('Сохранение недоступно')
    expect(page.locator('#modal')).to_be_visible()
    expect(advance).to_be_enabled()
    expect(same_day).to_be_enabled()
    expect(page.get_by_role('button', name='Отмена', exact=True)).to_be_enabled()
    expect(page.get_by_role('button', name='Закрыть окно', exact=True)).to_be_enabled()
    assert page.request.get(base + '/api/state').json() == state
    advance.click()
    expect(advance).to_be_disabled()
    expect(same_day).to_be_disabled()
    expect(page.get_by_role('button', name='Отмена', exact=True)).to_be_disabled()
    expect(page.get_by_role('button', name='Закрыть окно', exact=True)).to_be_disabled()
    page.keyboard.press('Escape')
    page.mouse.click(2, 2)
    expect(page.locator('#modal')).to_be_visible()
    assert len(pending) == 1
    pending.pop().fulfill(status=422, json={'detail': 'Колода закончилась.'})
    expect(page.locator('#modal [role=alert]')).to_have_text('Колода закончилась.')
    expect(advance).to_be_enabled()
    expect(same_day).to_be_enabled()
    page.unroute('**/api/actions')
    state = post_action(page, base, state, 'counter', {'counter': 'progress', 'delta': 1})
    expect(page.locator('#progress-value')).to_have_text('1')
    same_day.click()
    expect(page.locator('#modal')).not_to_be_visible()
    expect(page.locator('#toast')).to_contain_text('Игра уже изменилась')
    assert page.request.get(base + '/api/state').json() == state
    page.close()


def test_special_cards_failure_and_reconnect_preserve_confirmed_state(browser_app):
    base, browser = browser_app
    page = browser.new_page()
    page.set_default_timeout(8000)
    page.add_init_script('window.wslist=[];window.WebSocket=class extends WebSocket{constructor(...args){super(...args);wslist.push(this)}}')
    start_game(page, base)
    state = page.request.get(base + '/api/state').json()
    page.locator('#special-button').click()
    row = page.locator('.special-row').first
    top = row.get_by_role('button', name='Положить сверху', exact=False)
    state = post_action(page, base, state, 'counter', {'counter': 'progress', 'delta': 1})
    expect(page.locator('#progress-value')).to_have_text('1')
    page.evaluate('wslist[wslist.length-1].close()')
    expect(page.locator('#connection-status')).to_have_text('Переподключение…')
    expect(top).to_be_disabled()
    expect(page.locator('#connection-status')).to_have_text('В сети')
    expect(top).to_be_enabled()
    pending = []
    page.route('**/api/actions', lambda route: pending.append(route))
    top.click()
    expect(top).to_be_disabled()
    expect(page.locator('#connection-status')).to_have_text('В сети')
    assert len(pending) == 1
    pending[0].fulfill(status=503, json={'detail': 'Сохранение недоступно'})
    expect(page.locator('#toast')).to_contain_text('Сохранение недоступно')
    ARTIFACTS.mkdir(exist_ok=True)
    page.screenshot(path=str(ARTIFACTS / 'special-save-error.png'), full_page=True)
    expect(page.locator('#modal [role=alert]')).to_have_text('Сохранение недоступно')
    expect(page.locator('#modal [role=alert]')).to_be_visible()
    expect(page.locator('#modal')).to_be_visible()
    expect(top).to_be_enabled()
    assert row.get_by_role('button').count() == 2
    assert page.request.get(base + '/api/state').json() == state
    page.unroute('**/api/actions')
    top.focus()
    page.keyboard.press('Enter')
    remove = row.get_by_role('button', name='Убрать из колоды', exact=False)
    expect(remove).to_be_enabled()
    expect(remove).to_be_focused()
    expect(page.locator('#modal')).to_be_visible()
    expect(page.locator('#modal [role=alert]')).to_be_hidden()
    page.close()


def test_special_cards_current_played_and_returned_have_correct_actions(browser_app):
    base, browser = browser_app
    page = browser.new_page()
    page.set_default_timeout(8000)
    start_game(page, base)
    state = page.request.get(base + '/api/state').json()
    special, second = [item['card']['id'] for item in state['game']['special_cards'][:2]]
    state = post_action(page, base, state, 'update_specials',
                        {'add_card_ids': [special, second], 'remove_card_ids': [], 'placement':'top'})
    for _ in range(2):
        state = post_action(page, base, state, 'counter', {'counter': 'day', 'delta': 1})
    state = post_action(page, base, state, 'next')
    assert state['game']['current']['card']['id'] == special
    expect(page.locator('#day-value')).to_have_text('4')
    page.locator('#special-button').click()
    row = page.locator('.special-row').first
    remove = row.get_by_role('button',name='Убрать из колоды',exact=False)
    expect(remove).to_be_disabled()
    expect(row.locator('.special-status')).to_contain_text('Текущая карта')
    state = post_action(page, base, state, 'return_same_day')
    expect(remove).to_be_enabled()
    expect(row.locator('.special-status')).to_have_text('В колоде')
    remove.click()
    top = row.get_by_role('button',name='Положить сверху',exact=False)
    expect(top).to_be_enabled()
    top.click()
    expect(remove).to_be_enabled()
    state = page.request.get(base + '/api/state').json()
    state = post_action(page, base, state, 'next')
    expect(remove).to_be_disabled()
    expect(row.locator('.special-status')).to_contain_text('Текущая карта')
    state = post_action(page, base, state, 'next')
    expect(row.locator('.special-status')).to_contain_text('отсутствует в колоде')
    expect(remove).to_be_disabled()
    page.close()


@pytest.mark.parametrize('status', [503, 409])
def test_special_cards_errors_stay_in_view_on_short_screens(browser_app, status):
    base, browser = browser_app
    page = browser.new_page(viewport={'width':390, 'height':500})
    page.set_default_timeout(8000)
    start_game(page, base)
    page.locator('#special-button').click()
    state = page.request.get(base + '/api/state').json()
    page.route('**/api/actions', lambda route: route.fulfill(status=status,
        json={'detail':'Не удалось сохранить действие. Повторите после проверки состояния.', 'state':state}))
    page.locator('.special-row').first.get_by_role('button',name='Положить сверху',exact=False).click()
    expect(page.locator('#modal-status')).to_contain_text('Не удалось сохранить')
    expect(page.locator('#modal-status')).to_be_in_viewport()
    assert page.locator('#modal').evaluate('(node) => node.scrollTop') == 0
    page.locator('#modal').evaluate('(node) => { node.scrollTop = node.scrollHeight; }')
    expect(page.locator('#modal-status')).to_be_in_viewport()
    ARTIFACTS.mkdir(exist_ok=True)
    page.screenshot(path=str(ARTIFACTS / f'special-error-{status}-390.png'),full_page=True)
    page.close()


def test_special_cards_failed_request_bounds_state_recovery(browser_app):
    base, browser = browser_app
    page = browser.new_page()
    page.set_default_timeout(8000)
    start_game(page, base)
    page.locator('#special-button').click()
    recovery = []
    page.route('**/api/state', lambda route: recovery.append(route))
    page.route('**/api/actions', lambda route: route.abort(), times=1)
    top = page.locator('.special-row').first.get_by_role('button',name='Положить сверху',exact=False)
    top.click()
    expect(page.locator('#modal-status')).to_contain_text('Нет ответа от сервера')
    expect(page.get_by_role('button',name='Закрыть окно')).to_be_disabled()
    expect(page.get_by_role('button',name='Закрыть окно')).to_be_enabled(timeout=7500)
    assert len(recovery) == 1
    expect(top).to_be_enabled()
    page.unroute('**/api/state')
    top.click()
    expect(page.locator('.special-row').first.get_by_role('button',name='Убрать из колоды',exact=False)).to_be_enabled()
    page.close()


def test_history_titles_metadata_statuses_and_fallback(browser_app):
    base,browser = browser_app
    page = browser.new_page(viewport={'width':1440,'height':1000})
    page.set_default_timeout(8000)
    start_game(page,base)
    for selector, confirmation in (('#next-button', 'Подтвердить'),
                                   ('#return-button', '+1 день'),
                                   ('#replace-button', 'Подтвердить')):
        page.locator(selector).click()
        page.get_by_role('button',name=confirmation,exact=True).click()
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
