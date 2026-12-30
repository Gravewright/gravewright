import { ModuleError } from './lifetime.js';
import { styler } from './styles.js';
import { followTokens, moduleMenu } from './table-hooks.js';
import { make } from './elements.js';
import { placeBeside } from './placement.js';
import { registerEscapeClose } from '/static/gravewright_web/escape.js';
import { getPath } from '/static/gravewright_web/vendor/datastar-1.0.3.js';

const SIDES = new Set(['top', 'bottom', 'left', 'right', 'center']);
const OPTIONS = new Set(['side', 'offset', 'scale', 'clickable', 'scene']);
const copy = row => row && structuredClone(row);

/** The open map: modules' layer over it, what they attach to points and tokens, and picking. */
export class MapArea {
  constructor({ table, translate, scene }) {
    Object.assign(this, { table, t: translate, current: scene });
    this.layer = make(document, 'div', { class: 'gw-map-layer' });
    this.controls = make(document, 'div', { class: 'gw-map-controls' });
    this.sizes = new ResizeObserver(records => {
      for (const { target } of records) { const row = target.gravewrightAttachment; if (row) { row.size = undefined; this.draw(row); } }
    });
    this.stopTokens = followTokens(frame => {
      this.frame = frame;
      this.boxes = undefined;
      for (const row of this.attached) if (row.token) this.draw(row);
      for (const follower of this.followers) follower(frame);
    });
  }
  attached = new Set();
  followers = new Set();
  frame = null;
  get board() { return window.gravewrightMaps?.board; }
  get view() { return this.board?.viewport?.() ?? undefined; }

  /** Moves the layer to the surface of the scene that opened. */
  open(surface) {
    this.surface = surface;
    surface.append(this.layer, this.controls);
    this.unmenu?.();
    const menu = event => this.menu(event);
    let from;
    const pressed = event => { from = event.button === 2 ? { x: event.clientX, y: event.clientY } : undefined; };
    // The board also moves by dragging with the right button; that is not a click.
    const clicked = event => { if (!from || Math.hypot(event.clientX - from.x, event.clientY - from.y) < 5) menu(event); };
    surface.addEventListener('pointerdown', pressed, true);
    surface.addEventListener('contextmenu', clicked);
    this.unmenu = () => { surface.removeEventListener('pointerdown', pressed, true); surface.removeEventListener('contextmenu', clicked); };
    this.moved();
  }
  closeScene() { this.cancelPick?.(); this.unmenu?.(); this.unmenu = undefined; this.surface = undefined; this.moved(); }
  close() {
    this.closeScene();
    this.stopTokens(); this.sizes.disconnect();
    this.layer.remove(); this.controls.remove();
  }
  moved() { for (const row of this.attached) this.draw(row); }

  toScreen(point) {
    const { x, y } = checkPoint(point), view = this.view;
    if (!view) throw new ModuleError('unavailable', 'No scene is open.');
    return { x: x * view.scale + view.x, y: y * view.scale + view.y };
  }
  toMap(point) {
    const { x, y } = checkPoint(point), view = this.view;
    if (!view) throw new ModuleError('unavailable', 'No scene is open.');
    return { x: (x - view.x) / view.scale, y: (y - view.y) / view.scale };
  }
  focus(point) {
    if (!this.board) throw new ModuleError('unavailable', 'No scene is open.');
    this.board.ping(checkPoint(point), true);
  }

  tokens() { return this.frame && this.frame.sceneId === this.current()?.id ? this.frame.rows : []; }
  row(id) {
    this.boxes ??= new Map(this.tokens().map(token => [token.id, token]));
    return this.boxes.get(id);
  }
  box(id) { const token = this.row(id); return token && this.frame.place(token); }
  /** The token's box in map pixels; undefined when this member does not see it. */
  area(id) { const token = this.row(id); return token && this.frame.area(token); }

  attach(target, element, options = {}, { life, styles }) {
    if (!(element instanceof Element) || element.isConnected && element.closest('.gw-map-attached'))
      throw new ModuleError('invalid_data', 'attach takes an element that is not attached yet.');
    for (const name of Object.keys(options)) if (!OPTIONS.has(name)) throw new ModuleError('invalid_data', `attach has no option "${name}".`);
    const { side = 'top', offset = 8, scale = 'screen', clickable = false } = options;
    if (!SIDES.has(side) || !Number.isFinite(offset) || !['screen', 'map'].includes(scale)) throw new ModuleError('invalid_data', 'Unknown attach option.');
    const root = make(document, 'div', { class: 'gw-map-attached', 'data-clickable': clickable }, element);
    const row = { root, side, offset, scale, ...target, scene: options.scene ?? this.current()?.id };
    root.gravewrightAttachment = row;
    this.attached.add(row);
    this.layer.append(root);
    this.sizes.observe(root);
    this.draw(row);
    const remove = () => { if (!this.attached.delete(row)) return; this.sizes.unobserve(root); root.remove(); look.close(); unlink(); };
    const unlink = life.link(remove), look = styles.look();
    look.dress(element);
    const handle = Object.freeze({ element, remove, style: styler(look, () => handle), update: changes => {
      life.check();
      if (changes.point) row.point = checkPoint(changes.point);
      if (changes.side && SIDES.has(changes.side)) row.side = changes.side;
      if (Number.isFinite(changes.offset)) row.offset = changes.offset;
      this.draw(row);
    } });
    return handle;
  }
  draw(row) {
    const view = this.view, scene = this.current()?.id;
    // Attached before the first scene opened: it belongs to the one that did.
    row.scene ??= scene;
    let box;
    if (view && this.surface) {
      if (row.token) box = this.box(row.token);
      else if (row.scene === scene) box = { ...this.toScreen(row.point), width: 0, height: 0 };
    }
    if (row.root.hidden === !!box) row.root.hidden = !box;
    if (!box) return;
    row.size ??= { width: row.root.offsetWidth, height: row.root.offsetHeight };
    const zoom = row.scale === 'map' ? view.scale : 1, size = { width: row.size.width * zoom, height: row.size.height * zoom };
    this.bounds = { width: this.surface.clientWidth, height: this.surface.clientHeight };
    const { side, x, y } = placeBeside(row.side, box, size, this.bounds, row.offset * zoom);
    row.root.style.transform = `translate(${Math.round(x)}px, ${Math.round(y)}px)${zoom === 1 ? '' : ` scale(${zoom})`}`;
    if (row.root.dataset.side !== side) row.root.dataset.side = side;
  }

  /** Asks for a point or a token. Escape, another request or a change of scene answers null. */
  pick(kind, life) {
    if (!['point', 'token'].includes(kind)) return Promise.reject(new ModuleError('invalid_data', 'api.map.pick takes point or token.'));
    if (!this.surface || !this.view) return Promise.reject(new ModuleError('unavailable', 'No scene is open.'));
    this.cancelPick?.();
    const surface = this.surface, previous = document.activeElement;
    const cover = make(document, 'div', { class: 'gw-map-pick', 'data-pick': kind, tabindex: '0', role: 'application', 'aria-modal': 'true',
      'aria-label': this.t(kind === 'token' ? 'Choose a token' : 'Choose a point on the map') });
    const cursor = make(document, 'i', { class: 'gw-map-pick__cursor', hidden: true, 'aria-hidden': 'true' });
    const name = make(document, 'span', { class: 'gw-map-pick__name', 'aria-live': 'polite' });
    cover.append(cursor, name);
    return new Promise(resolve => {
      let index = -1, at = { x: surface.clientWidth / 2, y: surface.clientHeight / 2 };
      const finish = value => {
        if (this.cancelPick !== cancel) return;
        this.cancelPick = undefined;
        for (const type of Object.keys(pointer)) view.removeEventListener(type, onPointer, true);
        unlink(); stopEscape(); cover.remove();
        if (previous?.isConnected) previous.focus({ preventScroll: true });
        resolve(value);
      };
      const cancel = this.cancelPick = () => finish(null);
      const unlink = life.link(cancel);
      const place = event => { const box = surface.getBoundingClientRect(); return { x: event.clientX - box.left, y: event.clientY - box.top }; };
      const under = point => [...this.tokens()].reverse().find(token => {
        const box = this.frame.place(token);
        return point.x >= box.x && point.x <= box.x + box.width && point.y >= box.y && point.y <= box.y + box.height;
      });
      const show = box => {
        cursor.hidden = !box;
        if (box) Object.assign(cursor.style, { left: `${box.x}px`, top: `${box.y}px`, width: `${box.width ?? 0}px`, height: `${box.height ?? 0}px` });
      };
      const answer = point => {
        if (kind === 'point') { finish(this.toMap(point)); return; }
        const token = under(point);
        if (token) finish(copy(token));
      };
      let pressed;
      // The tools of the map take pointers on their way down to the surface, so the pick reads them on the window first.
      const pointer = {
        pointerdown(event) { if (event.button !== 0) return; event.stopPropagation(); event.preventDefault(); pressed = event.pointerId; cover.focus({ preventScroll: true }); },
        pointerup(event) { if (event.button !== 0 || pressed !== event.pointerId) return; event.stopPropagation(); pressed = undefined; answer(place(event)); },
        pointermove(event) {
          if (kind !== 'token') return;
          const token = under(place(event));
          show(token && this.frame.place(token)); name.textContent = token?.name ?? '';
        },
        click(event) { event.stopPropagation(); }, dblclick(event) { event.stopPropagation(); },
        contextmenu(event) { event.stopPropagation(); event.preventDefault(); },
      };
      const onPointer = event => { if (cover.contains(event.target)) pointer[event.type].call(this, event); };
      const view = cover.ownerDocument.defaultView;
      for (const type of Object.keys(pointer)) view.addEventListener(type, onPointer, true);
      cover.addEventListener('keydown', event => {
        const step = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[event.key];
        if (!step && event.key !== 'Enter' && event.key !== ' ') return;
        event.preventDefault(); event.stopPropagation();
        const tokens = this.tokens();
        if (kind === 'token') {
          if (step && tokens.length) {
            index = (index + (step[0] + step[1]) + tokens.length + (index < 0 && step[0] + step[1] < 0 ? 1 : 0)) % tokens.length;
            show(this.frame.place(tokens[index])); name.textContent = tokens[index].name ?? '';
          } else if (!step && tokens[index]) finish(copy(tokens[index]));
          return;
        }
        if (!step) { finish(this.toMap(at)); return; }
        const far = event.shiftKey ? 50 : 10;
        at = { x: Math.max(0, Math.min(surface.clientWidth, at.x + step[0] * far)), y: Math.max(0, Math.min(surface.clientHeight, at.y + step[1] * far)) };
        show(at);
      });
      surface.append(cover);
      const stopEscape = registerEscapeClose(cover, cancel);
      cover.focus({ preventScroll: true });
    });
  }

  /** A right click no other part of the map used (they stop the event), with the selection tool. */
  menu(event) {
    if (!this.view || (getPath('_tool') || 'select') !== 'select') return;
    if (event.target.closest('.gw-map-attached,.gw-map-controls,button,input,select,textarea,[role=menu]')) return;
    const box = this.surface.getBoundingClientRect(), scene = this.current();
    const point = this.toMap({ x: event.clientX - box.left, y: event.clientY - box.top });
    const entries = moduleMenu('map', { point, scene });
    if (!entries.length) return;
    event.preventDefault();
    const at = { clientX: event.clientX, clientY: event.clientY, preventDefault() {}, stopPropagation() {} };
    void import('/static/gravewright_actors/workspace.js').then(({ context }) =>
      context(at, entries.map(entry => ({ ...entry, icon: entry.glyph })), this.t('Map')));
  }
}

export function checkPoint(point) {
  if (!point || !Number.isFinite(point.x) || !Number.isFinite(point.y)) throw new ModuleError('invalid_data', 'A point is { x, y }.');
  return { x: point.x, y: point.y };
}
