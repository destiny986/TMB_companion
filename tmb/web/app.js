const $ = (selector) => document.querySelector(selector);
const paths = {
  qr:'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M6 6h1v1H6z M17 6h1v1h-1z M6 17h1v1H6z M14 14h3v3h-3z M20 14h1v3 M14 20v1h3 M20 20h1v1h-1z',
  reset:'M4 10a8 8 0 1 1 1 8 M4 4v6h6',
  cards:'M6 5l12-2 3 16-12 2z M6 8H3v13h4',
  arrow:'M4 12h16 M14 6l6 6-6 6',
  shuffle:'M3 6h3c5 0 7 12 12 12h3 M17 14l4 4-4 4 M3 18h3c2 0 4-2 5-5 M14 8c1-1 2-2 4-2h3 M17 2l4 4-4 4',
  special:'M6 3h12a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z M12 7l1.5 3 3.3.5-2.4 2.3.6 3.3-3-1.6-3 1.6.6-3.3-2.4-2.3 3.3-.5z',
  history:'M12 5v16 M12 5C9 3 5 3 2 4v15c3-1 7-1 10 2 3-3 7-3 10-2V4c-3-1-7-1-10 1 M5 8l4 1 M5 12l4 1 M15 9l4-1 M15 13l4-1',
  flip:'M5 5h14v14H5z M1 12h4 M19 12h4 M8 2l-3 3 3 3 M16 16l3 3-3 3',
  play:'M9 5l11 7-11 7z', stop:'M7 7h10v10H7z',
  replace:'M4 7h15 M15 3l4 4-4 4 M20 17H5 M9 13l-4 4 4 4',
  top:'M4 10h16v5H4z M4 18h16 M4 21h16 M12 2v6 M9 5l3 3 3-3',
  remove:'M5 3h10a2 2 0 0 1 2 2v5 M17 19a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2 M12 14h10',
  rewardAdd:'M5 4h10v5c0 4-2 6-5 6s-5-2-5-6V4z M5 6H2v3c0 2 1 3 4 3 M15 6h3v3c0 2-1 3-4 3 M10 15v5 M6 21h8 M21 4h6 M24 1v6',
  rewardRemove:'M5 4h10v5c0 4-2 6-5 6s-5-2-5-6V4z M5 6H2v3c0 2 1 3 4 3 M15 6h3v3c0 2-1 3-4 3 M10 15v5 M6 21h8 M21 4h6',
};
function icon(name) {
  const node = document.createElement('span'); node.className = 'icon';
  const viewBox = name === 'rewardAdd' || name === 'rewardRemove' ? '0 0 28 24' : '0 0 24 24';
  node.innerHTML = `<svg viewBox="${viewBox}" aria-hidden="true"><path d="${paths[name] || paths.cards}"/></svg>`;
  return node;
}
document.querySelectorAll('[data-icon]').forEach(node => node.replaceChildren(icon(node.dataset.icon).firstChild));
function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}
function cardInfo(card) {
  return {
    title: card.game_name || card.name,
    detail: card.expansion + (card.game_name ? ` · ${card.name}` : ''),
  };
}

let snapshot = null, connected = false, busy = false, selectedTyrant = null;
let occurrence = null, socket = null, retry = 700, toastTimer;
let specialFocus = null;
let rewardFocus = null;
let rewardToggleFocus = null, rewardListPosition = null;
const audio = $('#narration');
const dialog = $('#modal');
const statuses = {played:'Разыграна',returned:'Возвращена',replaced:'Заменена'};

// Some iPad browsers keep the flip layer at its old painted size after rotation.
// Rebuild that layer after layout settles, without replacing images or flipping it.
const currentCard = $('#current-card');
let cardPaintSize = null, cardPaintFrame;
new ResizeObserver(([entry]) => {
  const {width, height} = entry.contentRect;
  if (!width || !height) { cardPaintSize = null; return; }
  const previous = cardPaintSize;
  cardPaintSize = {width, height};
  if (!previous || (previous.width === width && previous.height === height)) return;
  cancelAnimationFrame(cardPaintFrame);
  cardPaintFrame = requestAnimationFrame(() => {
    if ($('#game').hidden) return;
    const inner = currentCard.querySelector('.flip-inner');
    inner.style.display = 'none';
    void inner.offsetWidth;
    inner.style.removeProperty('display');
  });
}).observe(currentCard);

function toast(message) {
  $('#toast').textContent = message; $('#toast').hidden = false;
  if (dialog.open) {
    $('#modal-status').textContent = message; $('#modal-status').hidden = false;
  }
  clearTimeout(toastTimer); toastTimer = setTimeout(() => $('#toast').hidden = true, 6500);
}
function updateControls() {
  const disabled = !connected || busy || !snapshot;
  const focused = document.activeElement;
  if (disabled && focused?.matches('.special-row .special-action')) {
    specialFocus = {card:focused.closest('.special-row').dataset.cardId, action:focused.dataset.action};
  }
  if (disabled) {
    rememberRewardFocus();
    if (focused?.matches('#reward-button, #history-reward-button')) {
      rewardToggleFocus = {button:focused, gameId:snapshot?.game?.id};
    }
  }
  document.querySelectorAll('.counter-button, #next-button, #return-button, #replace-button, #reset-button').forEach(b => b.disabled = disabled);
  $('#special-button').disabled = disabled;
  $('#create-button').disabled = disabled || !selectedTyrant;
  document.querySelectorAll('[data-mutation]').forEach(b => b.disabled = disabled || b.dataset.unchanged === 'true'
    || b.dataset.unavailable === 'true'
    || Number(b.dataset.minDay || 0) > (snapshot?.game?.day || 0));
  document.querySelectorAll('[data-reward-navigation]').forEach(b => b.disabled = busy);
  const returnDayHelp = $('#return-day-help');
  if (returnDayHelp) returnDayHelp.hidden = (snapshot?.game?.day || 0) >= 4;
  const returnPending = busy && dialog.dataset.returnMode === 'true';
  $('#modal-close').disabled = returnPending || (busy && (dialog.dataset.specialMode === 'true' || !!dialog.dataset.rewardMode));
  const returnCancel = $('#return-cancel');
  if (returnCancel) returnCancel.disabled = returnPending;
  $('#connection-status').textContent = connected ? 'В сети' : 'Переподключение…';
  $('#connection-dot').classList.toggle('online', connected);
  if (!disabled && specialFocus && dialog.open && dialog.dataset.specialMode === 'true') {
    const row = Array.from(dialog.querySelectorAll('.special-row')).find(r => r.dataset.cardId === specialFocus.card);
    const buttons = Array.from(row?.querySelectorAll('.special-action') || []).filter(b => !b.disabled);
    const target = buttons.find(b => b.dataset.action === specialFocus.action) || buttons[0];
    (target || $('#modal-close')).focus({preventScroll:true});
    specialFocus = null;
  }
  if (!disabled && rewardFocus && dialog.open && dialog.dataset.rewardMode === 'list') {
    const rows = Array.from(dialog.querySelectorAll('.reward-row'));
    const row = rows.find(r => r.dataset.cardId === rewardFocus.cardId)
      || rows[Math.min(rewardFocus.index, rows.length - 1)];
    (row?.querySelector(`[data-reward-action="${rewardFocus.action}"]`) || $('#modal-close')).focus({preventScroll:true});
    rewardFocus = null;
  }
  if (!disabled && rewardToggleFocus) {
    const {button, gameId} = rewardToggleFocus;
    const active = document.activeElement;
    if (snapshot.game?.id === gameId && button.isConnected && (!dialog.open || dialog.contains(button))
        && (active === document.body || active === dialog || active === button)) {
      button.focus({preventScroll:true});
    }
    rewardToggleFocus = null;
  }
}
function stopAudio() {
  audio.pause(); audio.currentTime = 0; updateAudio();
}
function updateAudio() {
  const playing = !audio.paused && !audio.ended;
  $('#audio-button').classList.toggle('playing', playing);
  $('#audio-button').replaceChildren(icon(playing ? 'stop' : 'play'));
  $('#audio-button').setAttribute('aria-label', playing ? 'Остановить озвучку' : 'Воспроизвести озвучку');
  $('#audio-label').textContent = playing ? 'Остановить озвучку' : 'Озвучка встречи';
}
function applyState(next) {
  if (snapshot && next.revision <= snapshot.revision) return;
  const oldGame = snapshot?.game?.id;
  snapshot = next;
  const game = snapshot.game;
  if (oldGame && oldGame !== game?.id) {
    dialog.close(); rewardListPosition = null; rewardToggleFocus = null;
  }
  $('#setup').hidden = !!game; $('#game').hidden = !game; $('#reset-button').hidden = !game;
  const route = game ? '/game' : '/';
  if (location.pathname !== route) history.replaceState(null, '', route);
  if (game) {
    $('#tyrant-name').textContent = game.tyrant.name;
    $('#day-value').textContent = game.day;
    $('#day-target').textContent = '/ ' + game.tyrant.days;
    $('#progress-value').textContent = game.progress;
    $('#progress-target').textContent = '/ ' + game.tyrant.progress;
    $('#day-value').classList.toggle('danger', game.day >= game.tyrant.days);
    $('#progress-value').classList.toggle('success', game.progress >= game.tyrant.progress);
    $('#deck-count').textContent = game.remaining_count;
    $('#history-count').textContent = game.history.length ? `Записей: ${game.history.length}` : 'Пока нет записей';
    $('#rewards-count').textContent = game.rewards.length ? `Карт: ${game.rewards.length}` : 'Пока нет наград';
    updateRewardButton($('#reward-button'), game.current.card.id, $('#reward-label'), $('#reward-help'));
    if (occurrence !== game.current.instance_id) {
      stopAudio(); occurrence = game.current.instance_id;
      $('#current-card').classList.remove('flipped'); $('#current-card').setAttribute('aria-pressed', 'false');
      $('#card-front').src = game.current.card.front; $('#card-back').src = game.current.card.back;
      $('#card-front').alt = game.current.card.name + ' — лицевая сторона';
      $('#card-back').alt = game.current.card.name + ' — оборот';
      $('#card-title').textContent = `${game.current.card.name} · ${game.current.card.expansion}`;
      audio.src = game.current.card.audio;
    }
  } else { stopAudio(); occurrence = null; }
  if (dialog.open && dialog.dataset.specialMode === 'true' && game) renderSpecialCards();
  if (dialog.open && dialog.dataset.rewardMode && game) {
    if (dialog.dataset.rewardMode === 'list') renderRewards();
    else if (dialog.dataset.rewardMode === 'card' && !hasReward(dialog.dataset.rewardCardId)) showRewards(true);
    else if (dialog.dataset.rewardMode === 'history') {
      updateRewardButton($('#history-reward-button'), dialog.dataset.rewardCardId);
    }
  }
  updateControls();
}
function uuid() {
  if (globalThis.crypto?.randomUUID) return crypto.randomUUID();
  const bytes = new Uint8Array(16); crypto.getRandomValues(bytes);
  bytes[6] = (bytes[6] & 15) | 64; bytes[8] = (bytes[8] & 63) | 128;
  const h = Array.from(bytes, b => b.toString(16).padStart(2,'0')).join('');
  return `${h.slice(0,8)}-${h.slice(8,12)}-${h.slice(12,16)}-${h.slice(16,20)}-${h.slice(20)}`;
}
function capture() {
  return {expected_revision:snapshot.revision, game_id:snapshot.game?.id || null};
}
function retryBrokenMedia() {
  const card = snapshot?.game?.current.card;
  if (!card) return;
  for (const side of ['front','back']) {
    const image = $(`#card-${side}`);
    if (image.complete && !image.naturalWidth && image.getAttribute('src')) {
      image.src = `${card[side]}?retry=${Date.now()}`;
    }
  }
  if (audio.error) { audio.src = `${card.audio}?retry=${Date.now()}`; audio.load(); }
}
async function command(kind, payload = {}, expected = capture()) {
  if (busy || !connected) return false;
  busy = true; updateControls();
  try {
    const body = {...expected, action_id:uuid()};
    if (kind === 'create') body.tyrant_id = payload.tyrant_id;
    else { body.kind = kind; body.payload = payload; }
    const response = await fetch(kind === 'create' ? '/api/game' : '/api/actions', {
      method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body),
      signal:AbortSignal.timeout(12000),
    });
    const result = await response.json();
    if (!response.ok) {
      if (result.state) applyState(result.state);
      if (response.status === 409 && dialog.dataset.specialMode !== 'true' && !dialog.dataset.rewardMode) dialog.close();
      toast(typeof result.detail === 'string' ? result.detail : 'Проверьте введенные данные.');
      return false;
    }
    applyState(result); return true;
  } catch {
    toast('Нет ответа от сервера. Состояние будет обновлено после подключения; не повторяйте действие, пока не проверите экран.');
    try {
      const response = await fetch('/api/state', {signal:AbortSignal.timeout(5000)});
      if (response.ok) applyState(await response.json());
    } catch { /* reconnect owns recovery */ }
    return false;
  } finally { busy = false; updateControls(); }
}
function connect() {
  socket = new WebSocket(`${location.protocol === 'https:' ? 'wss:' : 'ws:'}//${location.host}/ws`);
  socket.onmessage = event => {
    try {
      const reconnecting = !connected;
      applyState(JSON.parse(event.data));
      if (reconnecting) retryBrokenMedia();
      connected = true; retry = 700; updateControls();
    }
    catch { toast('Не удалось прочитать состояние игры.'); }
  };
  socket.onclose = () => {
    connected = false; updateControls();
    setTimeout(connect, retry); retry = Math.min(retry * 1.7, 10000);
  };
  socket.onerror = () => socket.close();
}
setInterval(() => { if (socket?.readyState === WebSocket.OPEN) socket.send('ping'); },20000);

function openModal(title, wide = false) {
  $('#modal-title').textContent = title; $('#modal-content').replaceChildren(); $('#modal-actions').replaceChildren();
  $('#modal-status').textContent = ''; $('#modal-status').hidden = true;
  delete dialog.dataset.returnMode;
  delete dialog.dataset.specialMode;
  delete dialog.dataset.rewardMode;
  delete dialog.dataset.rewardCardId;
  specialFocus = null;
  rewardFocus = null;
  $('#modal-close').disabled = false;
  dialog.classList.toggle('history-view', wide);
  if (!dialog.open) dialog.showModal();
}
function modalButton(text, handler, primary = false, mutation = false) {
  const button = el('button', 'button ' + (primary ? 'primary' : 'secondary'), text);
  if (mutation) button.dataset.mutation = 'true';
  button.onclick = handler; $('#modal-actions').append(button); updateControls(); return button;
}
function confirmAction(title, description, kind) {
  const expected = capture();
  openModal(title); $('#modal-content').append(el('p','dialog-copy',description));
  modalButton('Отмена', () => dialog.close());
  modalButton('Подтвердить', async () => { if (await command(kind, {}, expected)) dialog.close(); }, true, true);
}
function chooseReturnMode() {
  const expected = capture();
  openModal('Замешать встречу назад');
  dialog.dataset.returnMode = 'true';
  $('#modal-content').append(
    el('p', 'dialog-copy', '+1 день — текущая карта вернётся в основную колоду, которая будет перемешана. День увеличится на 1, затем откроется встреча. Возвращённая карта может выпасть сразу.'),
    el('p', 'dialog-copy', 'тот же день — сначала откроется следующая карта основной колоды, затем прежняя карта будет замешана в остаток. День и прогресс не изменятся. Если колода пуста, действие отменяется без изменений.'),
  );
  const dayHelp = el('p', 'dialog-copy', 'Доступно с дня 4');
  dayHelp.id = 'return-day-help';
  $('#modal-content').append(dayHelp);
  modalButton('+1 день', async () => { if (await command('return', {}, expected)) dialog.close(); }, true, true);
  const sameDay = modalButton('тот же день', async () => { if (await command('return_same_day', {}, expected)) dialog.close(); }, false, true);
  sameDay.dataset.minDay = '4';
  const cancel = modalButton('Отмена', dismissModal);
  cancel.id = 'return-cancel';
  updateControls();
}
function dismissModal(event) {
  event?.preventDefault();
  if (busy && (dialog.dataset.returnMode === 'true' || dialog.dataset.specialMode === 'true' || dialog.dataset.rewardMode)) return;
  dialog.close();
}
$('#modal-close').onclick = dismissModal;
dialog.addEventListener('cancel', dismissModal);
dialog.addEventListener('click', event => { if (event.target === dialog) dismissModal(event); });
$('#next-button').onclick = () => confirmAction('Следующая встреча', 'Текущая карта попадет в историю. День увеличится на 1, и откроется новая встреча.', 'next');
$('#return-button').onclick = chooseReturnMode;
$('#replace-button').onclick = () => confirmAction('Заменить встречу', 'Текущая карта будет сброшена и заменена другой. День останется прежним.', 'replace');
$('#reset-button').onclick = () => confirmAction('Начать новую игру', 'Текущая партия и ее история будут сброшены для всех участников. Вы вернетесь к выбору тирана.', 'reset');
document.querySelectorAll('[data-counter]').forEach(button => button.onclick = () => command('counter', {counter:button.dataset.counter,delta:Number(button.dataset.delta)}));
$('#current-card').onclick = () => {
  const flipped = $('#current-card').classList.toggle('flipped');
  $('#current-card').setAttribute('aria-pressed', String(flipped));
};
$('#audio-button').onclick = async () => {
  if (!audio.paused) stopAudio();
  else { audio.currentTime = 0; try { await audio.play(); updateAudio(); } catch { toast('Не удалось воспроизвести озвучку. Проверьте звук и подключение.'); } }
};
audio.onended = updateAudio; audio.onpause = updateAudio; audio.onplay = updateAudio;

function hasReward(cardId) {
  return snapshot.game.rewards.some(card => card.id === cardId);
}
function updateRewardButton(button, cardId, label = null, help = null) {
  const enabled = hasReward(cardId);
  const text = enabled ? 'Убрать награду' : 'Добавить награду';
  button.setAttribute('aria-label', text); button.title = text;
  button.setAttribute('aria-pressed', String(enabled));
  button.classList.toggle('reward-remove', enabled);
  button.replaceChildren(icon(enabled ? 'rewardRemove' : 'rewardAdd'));
  if (label) label.textContent = text;
  else button.append(el('span', null, text));
  if (help) help.textContent = enabled ? 'Убирает карту встречи из наград' : 'Добавляет карту встречи в качестве награды';
}
async function setReward(cardId, enabled) {
  if (busy || !connected) return;
  $('#modal-status').textContent = ''; $('#modal-status').hidden = true;
  await command('set_reward', {card_id:cardId, enabled});
}
$('#reward-button').onclick = () => {
  const cardId = snapshot?.game?.current.card.id;
  if (cardId) setReward(cardId, !hasReward(cardId));
};

function rememberRewardFocus() {
  const focused = document.activeElement;
  const row = focused?.closest('.reward-row');
  if (row) rewardFocus = {cardId:row.dataset.cardId, action:focused.dataset.rewardAction,
    index:Array.from(row.parentNode.children).indexOf(row)};
}
function renderRewards() {
  const list = $('#rewards-list');
  if (!list) return;
  const cards = [...snapshot.game.rewards].reverse();
  const signature = JSON.stringify(cards.map(card => card.id));
  if (list.dataset.cards === signature) return;
  const scroll = dialog.scrollTop;
  rememberRewardFocus();
  list.dataset.cards = signature; list.replaceChildren();
  if (!cards.length) list.append(el('p', 'muted', 'Пока нет наград'));
  cards.forEach(card => {
    const {title, detail} = cardInfo(card);
    const row = el('div', 'history-row reward-row'); row.dataset.cardId = card.id;
    const open = el('button', 'reward-open'); open.type = 'button';
    open.dataset.rewardAction = 'open'; open.dataset.rewardNavigation = 'true';
    const text = el('span', 'history-text', title); text.append(el('small', null, detail));
    open.append(text); open.onclick = () => showStoredCard(card, 'rewards');
    const remove = el('button', 'special-action reward-remove'); remove.type = 'button';
    remove.dataset.mutation = 'true'; remove.dataset.rewardAction = 'remove'; remove.dataset.action = 'remove';
    remove.setAttribute('aria-label', `Убрать награду: ${title}`);
    remove.title = 'Убрать награду'; remove.append(icon('rewardRemove'));
    remove.onclick = () => setReward(card.id, false);
    row.append(open, remove); list.append(row);
  });
  dialog.scrollTop = scroll;
}
function showRewards(restorePosition = false) {
  if (!snapshot?.game) return;
  const position = restorePosition && rewardListPosition?.gameId === snapshot.game.id ? rewardListPosition : null;
  if (!restorePosition) rewardListPosition = null;
  openModal('Награды'); dialog.dataset.rewardMode = 'list';
  const list = el('div'); list.id = 'rewards-list'; $('#modal-content').append(list);
  renderRewards();
  if (position) {
    dialog.scrollTop = position.scroll;
    rewardFocus = {cardId:position.cardId, index:position.index, action:'open'};
  }
  updateControls();
}
$('#rewards-button').onclick = () => showRewards();

function showStoredCard(card, source) {
  const {title, detail} = cardInfo(card);
  const reward = source === 'rewards';
  if (reward) {
    const rows = Array.from(dialog.querySelectorAll('.reward-row'));
    rewardListPosition = {gameId:snapshot.game.id, cardId:card.id,
      index:rows.findIndex(row => row.dataset.cardId === card.id), scroll:dialog.scrollTop};
  }
  openModal(title, true);
  dialog.dataset.rewardMode = reward ? 'card' : 'history';
  dialog.dataset.rewardCardId = card.id;
  const back = el('button', 'back-link', reward ? '← К списку наград' : '← К списку встреч');
  back.dataset.rewardNavigation = 'true'; back.onclick = reward ? () => showRewards(true) : showHistory;
  const viewer = el('button', 'flip-card'); viewer.id = reward ? 'reward-card' : 'history-card';
  viewer.setAttribute('aria-label', reward ? 'Перевернуть карту награды' : 'Перевернуть карту из истории');
  viewer.setAttribute('aria-pressed', 'false');
  const inner = el('span', 'flip-inner');
  ['front','back'].forEach(side => {
    const image = el('img', 'card-face' + (side === 'back' ? ' card-back' : ''));
    image.src = card[side]; image.alt = title + (side === 'back' ? ' — оборот' : ' — лицо'); inner.append(image);
  });
  viewer.append(inner); viewer.onclick = () => {
    viewer.setAttribute('aria-pressed', String(viewer.classList.toggle('flipped')));
  };
  $('#modal-content').append(back, viewer, el('p', 'join-help', detail + ' · Нажмите на карту для переворота'));
  const action = modalButton(reward ? 'Убрать награду' : '', () => setReward(card.id, reward ? false : !hasReward(card.id)), false, true);
  if (reward) { action.classList.add('reward-remove'); action.prepend(icon('rewardRemove')); }
  if (!reward) { action.id = 'history-reward-button'; updateRewardButton(action, card.id); }
  updateControls();
  dialog.scrollTop = 0; back.focus({preventScroll:true});
}
audio.onerror = () => { if (snapshot?.game) { updateAudio(); toast('Аудиофайл недоступен. Остальные функции игры работают.'); } };
for (const side of ['front','back']) $(`#card-${side}`).onerror = () => toast('Не удалось загрузить изображение карты. Проверьте подключение к ПК.');

function renderSpecialCards() {
  const list = $('#special-list');
  if (!list) return;
  const scroll = dialog.scrollTop;
  const focused = document.activeElement;
  if (focused?.classList.contains('special-action')) {
    specialFocus = {card:focused.closest('.special-row').dataset.cardId, action:focused.dataset.action};
  }
  list.replaceChildren();
  snapshot.game.special_cards.forEach(({card,available,added,removable}) => {
    const row = el('div','special-row'); row.dataset.cardId = card.id;
    const {title,detail} = cardInfo(card);
    const text = el('span','special-copy',title); text.append(el('small',null,detail));
    const current = snapshot.game.current.card.id === card.id;
    const reason = current ? 'Текущая карта — убрать нельзя' : removable ? 'В колоде'
      : !available ? (added ? 'Уже показывалась — отсутствует в колоде' : 'Карта недоступна') : '';
    if (reason) text.append(el('span','special-status',reason));
    const actions = el('span','special-actions');
    const choices = available ? [['shuffle','Замешать в колоду'],['top','Положить сверху']]
      : [['remove','Убрать из колоды']];
    choices.forEach(([action, label]) => {
      const button = el('button','special-action'); button.type = 'button';
      button.dataset.mutation = 'true'; button.dataset.action = action;
      button.dataset.unavailable = String(!available && !removable);
      button.setAttribute('aria-label',`${label}: ${title}`);
      button.title = !available && !removable ? reason : label;
      if (!available && !removable) {
        text.lastChild.id = `special-status-${card.id}`;
        button.setAttribute('aria-describedby',text.lastChild.id);
      }
      button.append(icon(action));
      button.onclick = async () => {
        if (busy || !connected) return;
        $('#modal-status').hidden = true; $('#modal-status').textContent = '';
        const payload = {add_card_ids:action === 'remove' ? [] : [card.id],
          remove_card_ids:action === 'remove' ? [card.id] : []};
        if (action !== 'remove') payload.placement = action;
        await command('update_specials',payload);
      };
      actions.append(button);
    });
    row.append(text,actions); list.append(row);
  });
  dialog.scrollTop = scroll;
}
$('#special-button').onclick = () => {
  if (!snapshot?.game) return;
  openModal('Особые карты'); dialog.dataset.specialMode = 'true';
  const legend = el('div','special-legend');
  [['shuffle','Замешать'],['top','Положить сверху'],['remove','Убрать']].forEach(([name,label]) => {
    const item = el('span'); item.append(icon(name),el('span',null,label)); legend.append(item);
  });
  const list = el('div'); list.id = 'special-list';
  $('#modal-content').append(legend,
    el('p','special-help','Действия сохраняются сразу. Добавление сверху и удаление не перемешивают колоду.'),list);
  renderSpecialCards(); updateControls();
};
function showHistory() {
  if (!snapshot?.game) return;
  openModal('История встреч');
  if (!snapshot.game.history.length) $('#modal-content').append(el('p','muted','Здесь появятся разыгранные, замененные и возвращенные встречи.'));
  [...snapshot.game.history].reverse().forEach(item => {
    const row = el('button','history-row');
    const {title,detail} = cardInfo(item.card);
    const text = el('span','history-text',title); text.append(el('small',null,detail));
    row.append(el('span','history-day',`День ${item.day}`),text,el('span','history-status',statuses[item.status]));
    row.onclick = () => showStoredCard(item.card, 'history');
    $('#modal-content').append(row);
  });
}
$('#history-button').onclick = showHistory;
$('#join-button').onclick = async () => {
  openModal('Подключить устройство');
  const content = $('#modal-content'); const loading = el('p','muted','Определяем адрес локальной сети…'); content.append(loading);
  try {
    const response = await fetch('/api/connection'); if (!response.ok) throw new Error();
    const info = await response.json(); if (!dialog.open || $('#modal-title').textContent !== 'Подключить устройство') return;
    content.replaceChildren();
    if (!info.addresses.length) { content.append(el('p','dialog-copy','Локальный сетевой адрес не найден. Подключите ПК к сети и перезапустите приложение.')); return; }
    const select = el('select'); select.setAttribute('aria-label','Сетевой адрес');
    info.addresses.forEach(address => { const option = el('option',null,`${address.name} · ${address.ip}`); option.value=address.ip; select.append(option); });
    const qr = el('img','join-qr'); qr.id = 'join-qr'; qr.alt = 'QR-код подключения к игре';
    const addressRow = el('div','join-address'); const address = el('input'); address.id = 'join-url'; address.readOnly = true; address.setAttribute('aria-label','Адрес подключения');
    const copy = el('button','button secondary','Копировать');
    copy.onclick = async () => {
      try { if (navigator.clipboard && window.isSecureContext) await navigator.clipboard.writeText(address.value);
        else { address.select(); if (!document.execCommand('copy')) throw new Error(); }
        toast('Адрес скопирован.');
      } catch { address.select(); toast('Выделите и скопируйте адрес вручную.'); }
    };
    addressRow.append(address,copy);
    const update = () => { const selected = info.addresses.find(a => a.ip === select.value); address.value=selected.url; qr.src='/api/connection/qr?ip=' + encodeURIComponent(selected.ip); };
    select.onchange = update; update();
    content.append(el('p','dialog-copy','Откройте камеру телефона и отсканируйте QR-код.'),select,qr,addressRow,el('p','join-help','Устройства должны быть в одной локальной сети. ПК должен оставаться включенным.'));
  } catch { loading.textContent = 'Не удалось получить адрес. Проверьте подключение к серверу.'; }
};

const tyrantPortraits = {
  marrow:'marrow', duster:'daster', goblin:'goblin_king', drellen:'drellen',
  mulmesh:'malmesh', gendricks:'gendriks', nom:'nom',
};

async function loadTyrants() {
  try {
    const response = await fetch('/api/tyrants'); if (!response.ok) throw new Error();
    const tyrants = await response.json(); $('#tyrant-list').replaceChildren();
    tyrants.forEach(tyrant => {
      const button = el('button','tyrant-option'); button.setAttribute('aria-pressed','false');
      const description = el('span','tyrant-description'); description.append(el('span','tyrant-name',tyrant.name));
      const stats = el('span','tyrant-stats');
      const days = el('span',null,'Дней: '); days.append(el('b',null,tyrant.days));
      const progress = el('span',null,'Прогресс: '); progress.append(el('b',null,tyrant.progress));
      stats.append(days,progress); description.append(stats);
      const portrait = el('img','tyrant-portrait');
      portrait.src = `/system/${tyrantPortraits[tyrant.id]}.png`;
      portrait.alt = ''; portrait.width = 96; portrait.height = 96;
      button.append(portrait,description,el('span','selection-dot'));
      button.onclick = () => {
        selectedTyrant = tyrant.id;
        document.querySelectorAll('.tyrant-option').forEach(b => { b.classList.remove('selected'); b.setAttribute('aria-pressed','false'); });
        button.classList.add('selected'); button.setAttribute('aria-pressed','true'); updateControls();
      };
      $('#tyrant-list').append(button);
    });
  } catch { toast('Не удалось загрузить тиранов. Повторяем подключение…'); setTimeout(loadTyrants,4000); }
}
$('#create-button').onclick = () => command('create',{tyrant_id:selectedTyrant});
updateControls(); loadTyrants(); connect();
