import { modalText } from '/static/gravewright_table/form-modal.js';

const glyph = name => document.querySelector('#trade-icons')?.content.querySelector(`[data-icon="${name}"]`)?.firstElementChild.cloneNode(true);

/** A chest at the corner of every creature that died and left something. */
export function lootMarkers(surface, gm) {
  const host = document.createElement('div'), buttons = new Map();
  host.className = 'stock-pins'; surface.append(host);
  let known;
  function build(id) {
    const button = document.createElement('button'); button.type = 'button'; button.dataset.lootToken = id;
    const open = event => { event.preventDefault(); event.stopPropagation(); window.gravewrightStocks?.open('loot', button._loot.stockId); };
    button.addEventListener('click', open); button.addEventListener('contextmenu', open);
    for (const name of ['pointerdown', 'dblclick']) button.addEventListener(name, event => event.stopPropagation());
    return button;
  }
  return {
    /** `place` gives the screen position of the token's lower right corner and its size. */
    update(tokens, place) {
      const rows = tokens.filter(token => token.loot);
      for (const [id, button] of buttons) if (!rows.some(token => token.id === id)) { button.remove(); buttons.delete(id); }
      for (const token of rows) {
        if (!buttons.has(token.id)) { buttons.set(token.id, build(token.id)); host.append(buttons.get(token.id)); }
        const button = buttons.get(token.id), { loot } = token, at = place(token), label = `${modalText('Loot')}: ${token.name}`.replace(/: $/, '');
        button._loot = loot; button.className = 'stock-pin loot-marker';
        button.classList.toggle('is-closed', gm && !loot.open && !loot.shown); button.classList.toggle('is-empty', loot.look === 'empty');
        if (button.title !== label) { button.title = label; button.setAttribute('aria-label', label); }
        const face = loot.look === 'closed' ? 'chest-closed' : 'chest';
        if (button._face !== face) { button._face = face; button.replaceChildren(glyph(face) || ''); }
        const size = Math.max(20, Math.min(44, at.size * .45));
        button.style.setProperty('--stock-size', `${size}px`);
        button.style.transform = `translate(${at.x}px, ${at.y}px) translate(-75%, -75%)`;
      }
      // What a player reaches follows the creatures they see.
      const key = rows.map(token => token.loot.stockId).sort().join();
      if (key !== (known ?? '')) window.dispatchEvent(new CustomEvent('gravewright:stock-pins', { detail: {} }));
      known = key;
    },
    destroy() { host.remove(); buttons.clear(); },
  };
}
