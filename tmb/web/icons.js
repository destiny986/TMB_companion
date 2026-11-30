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
export function icon(name) {
  const node = document.createElement('span'); node.className = 'icon';
  const viewBox = name === 'rewardAdd' || name === 'rewardRemove' ? '0 0 28 24' : '0 0 24 24';
  node.innerHTML = `<svg viewBox="${viewBox}" aria-hidden="true"><path d="${paths[name] || paths.cards}"/></svg>`;
  return node;
}
