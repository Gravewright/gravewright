import { FRONTEND_CONTRACT } from './frontend-contract.js';
import { ModuleError } from './lifetime.js';

// What modules draw on the map. This side checks what they ask, counts it, follows tokens and
// runs animations; the board draws. Neither the module nor this file sees the graphics engine.
const { limits } = FRONTEND_CONTRACT.modules;
const POSITIONS = ['aboveMap', 'belowTokens', 'aboveTokens'];
const FAR = 1e6;
const invalid = message => { throw new ModuleError('invalid_data', message); };
const plain = value => !!value && typeof value === 'object' && !Array.isArray(value);

const number = (min, max) => (value, where) =>
  typeof value === 'number' && value >= min && value <= max ? value : invalid(`${where} is a number from ${min} to ${max}.`);
const flag = (value, where) => typeof value === 'boolean' ? value : invalid(`${where} is true or false.`);
const among = (...options) => (value, where) => options.includes(value) ? value : invalid(`${where} is ${options.join(', ')}.`);
const string = max => (value, where) => typeof value === 'string' && value.length <= max ? value : invalid(`${where} is a text of up to ${max} characters.`);
const font = (value, where) => typeof value === 'string' && /^[\p{L}\d _,'"-]{1,200}$/u.test(value) ? value : invalid(`${where} is the name of a font.`);
/** '#RGB', '#RRGGBB' or '#RRGGBBAA', as { color, alpha }; null draws nothing. */
export function readColor(value, where = 'color') {
  if (value === null) return null;
  const digits = typeof value === 'string' && /^#(?:([\da-f]{3})|([\da-f]{6})([\da-f]{2})?)$/i.exec(value);
  if (!digits) invalid(`${where} is a color such as #7C3AED.`);
  const color = digits[2] ?? [...digits[1]].map(digit => digit + digit).join('');
  return { color: parseInt(color, 16), alpha: digits[3] ? parseInt(digits[3], 16) / 255 : 1 };
}
const anchor = (value, where) => {
  const [x, y] = typeof value === 'number' ? [value, value] : [value?.x, value?.y], share = number(0, 1);
  return { x: share(x, where), y: share(y, where) };
};
const points = (value, where) => {
  if (!Array.isArray(value) || value.length < 2) invalid(`${where} is a list of { x, y }.`);
  if (value.length > limits.renderVertices) throw new ModuleError('limit', `${where} takes up to ${limits.renderVertices} points.`);
  return value.flatMap(point => [far(point?.x, where), far(point?.y, where)]);
};
/** An image this site already serves. An SVG only ever gives its picture. */
const asset = (value, where) => {
  let url;
  try { url = new URL(value, location.href); } catch { /* Refused below. */ }
  if (typeof value !== 'string' || !url || !['http:', 'https:'].includes(url.protocol) || url.origin !== location.origin)
    invalid(`${where} is the address of an image of this site, such as api.assets.url('mark.svg').`);
  return url.href;
};
const far = number(-FAR, FAR), size = number(0, FAR);
const PLACE = { x: far, y: far, rotation: far, scale: number(0, 100), opacity: number(0, 1), visible: flag };
const START = { x: 0, y: 0, rotation: 0, scale: 1, opacity: 1, visible: true };
const LINE = { stroke: readColor, strokeWidth: number(0, 1000) }, AREA = { ...LINE, fill: readColor };
const LOOKS = {
  circle: { radius: size, ...AREA },
  ellipse: { width: size, height: size, ...AREA },
  rect: { width: size, height: size, anchor, ...AREA },
  polygon: { points, ...AREA },
  line: { points, ...LINE },
  sprite: { asset, width: size, height: size, anchor },
  text: { text: string(2000), font, size: number(1, 1024), bold: flag, color: readColor, align: among('left', 'center', 'right'), maxWidth: size, anchor, ...LINE },
};
const NEEDS = { circle: ['radius'], ellipse: ['width', 'height'], rect: ['width', 'height'], polygon: ['points'], line: ['points', 'stroke'], sprite: ['asset'], text: ['text'] };
const DEFAULTS = { strokeWidth: 2, anchor: { x: .5, y: .5 } };
const MOVES = ['x', 'y', 'rotation', 'scale', 'opacity'];
const EASINGS = {
  linear: t => t, easeIn: t => t * t, easeOut: t => t * (2 - t), easeInOut: t => t < .5 ? 2 * t * t : 1 - 2 * (1 - t) ** 2,
};

/** Splits { x, fill, ... } into where the object stands and how it looks, both checked. */
export function readObject(kind, options, where) {
  if (!plain(options)) invalid(`${where} takes an object.`);
  const place = {}, look = {}, looks = LOOKS[kind];
  for (const [name, value] of Object.entries(options)) {
    if (value === undefined) continue;
    if (Object.hasOwn(PLACE, name)) place[name] = PLACE[name](value, `${where}: "${name}"`);
    else if (Object.hasOwn(looks, name)) look[name] = looks[name](value, `${where}: "${name}"`);
    else invalid(`${where} has no field "${name}".`);
  }
  return { place, look };
}
function complete(kind, look, where) {
  for (const name of NEEDS[kind]) if (look[name] === undefined || look[name] === null) invalid(`${where} needs "${name}".`);
  if (['circle', 'ellipse', 'rect', 'polygon'].includes(kind) && !look.fill && !look.stroke) invalid(`${where} needs "fill" or "stroke".`);
  if (kind === 'polygon' && look.points.length < 6) invalid(`${where}: a polygon has at least 3 points.`);
  return look;
}

/**
 * Everything modules draw on this page. Layers belong to the open scene: they end with it, and
 * one added while no scene is open waits for the next.
 */
export class MapRenderer {
  constructor({ map, fps = () => 60, calm = () => false, frames = globalThis }) {
    Object.assign(this, { map, fps, calm, frames });
    map.followers.add(this.follow);
  }
  layers = new Set();
  playing = new Set();
  opened = false;
  follow = () => { for (const layer of this.layers) for (const object of layer.objects) if (object.target?.token) this.settle(object); };

  open() {
    this.opened = true;
    const board = this.map.board, mount = () => {
      this.engine = board?.moduleGraphics?.();
      if (this.engine) for (const layer of this.layers) this.mount(layer);
    };
    mount();
    if (!this.engine) void Promise.resolve(board?.ready).then(() => { if (this.opened && !this.engine && this.map.board === board) mount(); });
  }
  closeScene() {
    if (!this.opened) return;
    this.opened = false;
    for (const layer of [...this.layers]) this.removeLayer(layer);
    this.engine = undefined;
  }
  close() { this.opened = true; this.closeScene(); this.map.followers.delete(this.follow); }

  count(module, kind) {
    let own = 0, all = 0;
    for (const layer of this.layers) for (const object of layer.objects) {
      if (kind && object.kind !== kind) continue;
      all++;
      if (layer.module === module) own++;
    }
    return { own, all };
  }
  check(own, all, one, total, what) {
    if (own >= one) throw new ModuleError('limit', `A module draws up to ${one} ${what} in a scene.`);
    if (all >= total) throw new ModuleError('limit', `The modules of this table already draw ${total} ${what}.`);
  }

  mount(layer) {
    const { position, order, visible, opacity, module } = layer;
    layer.engine = this.engine.addLayer({ position, order,
      failed: error => {
        this.removeLayer(layer);
        module.report(Object.assign(new ModuleError('unavailable', `The layer "${layer.id}" could not be drawn and was removed.`), { cause: error }));
      },
      missing: url => module.report(new ModuleError('not_found', `This image could not be loaded: ${url}`)) });
    layer.engine.set({ visible, opacity });
    for (const object of layer.objects) this.mountObject(object);
  }
  mountObject(object) {
    object.engine = object.layer.engine.add(['sprite', 'text'].includes(object.kind) ? object.kind : 'shape');
    object.seen = undefined;
    this.paint(object);
    this.settle(object);
  }
  paint({ engine, kind, look }) { engine?.paint({ shape: kind, ...DEFAULTS, ...look }); }

  /** Puts the object where it stands now: at its own place, beside a point or on its token. */
  settle(object) {
    const { engine, layer, target, values } = object;
    let { x, y } = values, { visible } = values;
    if (target) {
      const at = target.token ? this.map.area(target.token) : target.point;
      // A token this member cannot see is not on the board, and what hangs on it goes too.
      if (at) object.last = { x: at.x + (at.width ?? 0) / 2, y: at.y + (at.height ?? 0) / 2 }; else visible = false;
      ({ x, y } = object.last ?? values);
    }
    if (!engine || !layer.visible) return;
    const next = { x, y, scale: values.scale, rotation: values.rotation, opacity: values.opacity, visible,
      screen: target?.scale === 'screen', offsetX: target?.offset.x ?? 0, offsetY: target?.offset.y ?? 0 };
    const { seen } = object;
    if (seen && (!seen.visible && !visible || Object.keys(next).every(name => seen[name] === next[name]))) return;
    object.seen = next;
    engine.place(next);
  }

  addLayer(module, options) {
    const where = 'api.renderer.addLayer';
    if (!plain(options)) invalid(`${where} takes { id, position }.`);
    const { id, position, ...rest } = options;
    if (typeof id !== 'string' || !/^[A-Za-z0-9_-]{1,40}$/.test(id)) invalid(`${where}: "id" uses letters, numbers, hyphens and underscores.`);
    if (!POSITIONS.includes(position)) invalid(`${where}: "position" is ${POSITIONS.join(', ')}.`);
    const looks = this.readLayer(rest, where);
    if (this.find(module, id)) throw new ModuleError('conflict', `The layer "${id}" already exists.`);
    this.check([...this.layers].filter(layer => layer.module === module).length, this.layers.size, limits.renderLayers, limits.renderTotalLayers, 'layers');
    const layer = { id, position, module, visible: true, opacity: 1, order: 0, ...looks, objects: new Set() };
    this.layers.add(layer);
    layer.unlink = module.life.link(() => this.removeLayer(layer));
    layer.handle = this.layerHandle(layer);
    if (this.engine) this.mount(layer);
    return layer.handle;
  }
  readLayer(options, where) {
    if (!plain(options)) invalid(`${where} takes an object.`);
    const looks = {};
    for (const [name, value] of Object.entries(options)) {
      if (value === undefined) continue;
      if (name === 'order') looks.order = Number.isInteger(value) && Math.abs(value) <= 100 ? value : invalid(`${where}: "order" is a whole number from -100 to 100.`);
      else if (name === 'visible' || name === 'opacity') looks[name] = PLACE[name](value, `${where}: "${name}"`);
      else invalid(`${where} has no field "${name}".`);
    }
    return looks;
  }
  find(module, id) { return [...this.layers].find(layer => layer.module === module && layer.id === id); }
  removeLayer(layer) {
    if (!this.layers.delete(layer)) return;
    for (const object of [...layer.objects]) this.removeObject(object);
    layer.engine?.remove();
    layer.unlink();
  }
  layerHandle(layer) {
    const { module } = layer;
    const live = () => {
      module.life.check();
      if (!this.layers.has(layer)) throw new ModuleError('stale_context', `The layer "${layer.id}" ended with its scene or was removed.`);
    };
    const add = (kind, options, where) => {
      live();
      const { place, look } = readObject(kind, options, where);
      complete(kind, look, where);
      const objects = this.count(module), sprites = this.count(module, 'sprite');
      this.check(objects.own, objects.all, limits.renderObjects, limits.renderTotalObjects, 'objects');
      if (kind === 'sprite') this.check(sprites.own, 0, limits.renderSprites, Infinity, 'images');
      if (kind === 'text') look.font ??= tableFont();
      const object = { kind, layer, look, values: { ...START, ...place } };
      layer.objects.add(object);
      if (layer.engine) this.mountObject(object);
      if (kind === 'text') this.awaitFont(object);
      return this.objectHandle(object);
    };
    return Object.freeze({
      id: layer.id, position: layer.position,
      draw: options => {
        const { shape, ...rest } = plain(options) ? options : invalid('layer.draw takes an object.');
        if (!Object.hasOwn(LOOKS, shape) || shape === 'sprite' || shape === 'text') invalid('layer.draw: "shape" is circle, rect, ellipse, polygon or line.');
        return add(shape, rest, 'layer.draw');
      },
      addSprite: options => add('sprite', options, 'layer.addSprite'),
      addText: options => add('text', { align: 'center', color: '#FFFFFF', size: 24, ...options }, 'layer.addText'),
      clear: () => { live(); for (const object of [...layer.objects]) this.removeObject(object); },
      update: options => {
        live();
        const looks = this.readLayer(options, 'layer.update');
        Object.assign(layer, looks);
        layer.engine?.set(looks);
        if (looks.visible) for (const object of layer.objects) this.settle(object);
      },
      remove: () => this.removeLayer(layer),
    });
  }
  /** A font of the package may still be loading: the text is drawn again when it arrives. */
  awaitFont(object) {
    const fonts = globalThis.document?.fonts, wanted = `16px ${object.look.font}`;
    try {
      if (!fonts || fonts.check(wanted)) return;
      void fonts.load(wanted).then(() => { if (object.layer.objects.has(object)) this.paint(object); }, () => {});
    } catch { /* The browser uses its own font. */ }
  }

  removeObject(object) {
    if (!object.layer.objects.delete(object)) return;
    for (const animation of [...this.playing]) if (animation.object === object) this.finish(animation, 'cancelled');
    object.engine?.remove();
  }
  objectHandle(object) {
    const { layer, values } = object, { module } = layer;
    const live = () => {
      module.life.check();
      if (!layer.objects.has(object)) throw new ModuleError('stale_context', 'This object ended with its scene or was removed.');
    };
    const loose = (changes, where) => {
      if (object.target && ('x' in changes || 'y' in changes)) invalid(`${where}: an attached object moves with its target; use "offset" in attach.`);
    };
    return Object.freeze({
      update: options => {
        live();
        const { place, look } = readObject(object.kind, options, 'object.update');
        loose(place, 'object.update');
        if (Object.keys(look).length) {
          object.look = complete(object.kind, { ...object.look, ...look }, 'object.update');
          this.paint(object);
          if (look.font) this.awaitFont(object);
        }
        this.settleAnimations(object, Object.keys(place));
        Object.assign(values, place);
        this.settle(object);
      },
      attach: (target, options = {}) => {
        live();
        const where = 'object.attach';
        if (!plain(target) || !plain(options)) invalid(`${where} takes { token } or a point, and options.`);
        for (const name of Object.keys(options)) if (!['offset', 'scale'].includes(name)) invalid(`${where} has no option "${name}".`);
        const { offset = { x: 0, y: 0 }, scale = 'map' } = options;
        if (!['map', 'screen'].includes(scale)) invalid(`${where}: "scale" is map or screen.`);
        const token = target.token?.id ?? target.token;
        if (token === undefined ? 'token' in target : typeof token !== 'string') invalid(`${where}: "token" is a token or its id.`);
        const point = token === undefined ? { x: far(target.x, `${where}: "x"`), y: far(target.y, `${where}: "y"`) } : undefined;
        const next = { token, point, scale, offset: { x: far(offset?.x ?? 0, `${where}: "offset"`), y: far(offset?.y ?? 0, `${where}: "offset"`) } };
        this.settleAnimations(object, ['x', 'y']);
        object.target = next; object.last = undefined;
        this.settle(object);
      },
      detach: () => {
        live();
        const { target, last } = object;
        if (!target) return;
        const unit = target.scale === 'screen' ? 1 / (this.map.view?.scale || 1) : 1;
        if (last) Object.assign(values, { x: last.x + target.offset.x * unit, y: last.y + target.offset.y * unit });
        object.target = undefined;
        this.settle(object);
      },
      animate: options => { live(); if (plain(options?.to)) loose(options.to, 'object.animate'); return this.animate(object, options); },
      remove: () => this.removeObject(object),
    });
  }

  /** A newer change to a property ends the animation that was changing it. */
  settleAnimations(object, names) {
    for (const animation of [...this.playing])
      if (animation.object === object && names.some(name => Object.hasOwn(animation.to, name))) this.finish(animation, 'cancelled');
  }
  animate(object, options) {
    const where = 'object.animate';
    if (!plain(options)) invalid(`${where} takes { to, duration }.`);
    for (const name of Object.keys(options)) if (!['to', 'duration', 'easing', 'repeat', 'yoyo'].includes(name)) invalid(`${where} has no option "${name}".`);
    const { to: given, duration, easing = 'easeInOut', repeat = 0, yoyo = false } = options;
    if (!plain(given) || !Object.keys(given).length) invalid(`${where}: "to" lists the properties to change.`);
    const to = {};
    for (const [name, value] of Object.entries(given)) to[name] = MOVES.includes(name) ? PLACE[name](value, `${where}: "${name}"`) : invalid(`${where} changes ${MOVES.join(', ')}.`);
    number(1, 600000)(duration, `${where}: "duration"`);
    if (!Object.hasOwn(EASINGS, easing)) invalid(`${where}: "easing" is ${Object.keys(EASINGS).join(', ')}.`);
    if (repeat !== Infinity && !(Number.isInteger(repeat) && repeat >= 0)) invalid(`${where}: "repeat" is a whole number or Infinity.`);
    flag(yoyo, `${where}: "yoyo"`);
    this.settleAnimations(object, Object.keys(to));
    const { module } = object.layer;
    this.check([...this.playing].filter(animation => animation.object.layer.module === module).length, this.playing.size,
      limits.renderAnimations, limits.renderTotalAnimations, 'animations');
    let resolve;
    const finished = new Promise(done => { resolve = done; });
    const from = Object.fromEntries(Object.keys(to).map(name => [name, object.values[name]]));
    const animation = { object, from, to, duration, ease: EASINGS[easing], repeat, yoyo, elapsed: 0, paused: false, resolve };
    this.playing.add(animation);
    // Without motion a passing effect goes straight to its end, and an endless one stays still.
    if (this.calm()) {
      if (repeat !== Infinity) this.advance(animation, duration * (repeat + 1));
    } else this.wake();
    return Object.freeze({
      finished,
      pause: () => { animation.paused = true; },
      resume: () => { if (!animation.paused) return; animation.paused = false; if (!this.calm()) this.wake(); },
      cancel: () => this.finish(animation, 'cancelled'),
    });
  }
  finish(animation, state) { if (this.playing.delete(animation)) animation.resolve(state); }
  advance(animation, passed) {
    const { object, from, to, duration, ease, repeat, yoyo } = animation;
    animation.elapsed += passed;
    const over = animation.elapsed >= duration * (repeat + 1), turn = over ? repeat : Math.floor(animation.elapsed / duration);
    let share = over ? 1 : animation.elapsed / duration - turn;
    if (yoyo && turn % 2) share = 1 - share;
    for (const name of Object.keys(to)) object.values[name] = share === 1 ? to[name] : from[name] + (to[name] - from[name]) * ease(share);
    this.settle(object);
    if (over) this.finish(animation, 'finished');
  }
  /** One loop for all of them, at the frame rate of the chosen graphics profile. A hidden tab gets no frames. */
  wake() {
    if (this.frame || !this.active()) return;
    let last;
    const step = now => {
      this.frame = undefined;
      last ??= now;
      const passed = now - last;
      if (passed >= 1000 / this.fps() - 2) {
        last = now;
        for (const animation of [...this.playing]) if (!animation.paused && this.playing.has(animation)) this.advance(animation, Math.min(passed, 250));
      }
      if (this.active()) this.frame = this.frames.requestAnimationFrame(step);
    };
    this.frame = this.frames.requestAnimationFrame(step);
  }
  active() { return !this.calm() && [...this.playing].some(({ paused }) => !paused); }

  /** The api.renderer of one module. */
  forModule(id, life, report) {
    const module = { id, life, report };
    return Object.freeze({
      addLayer: options => { life.check(); return this.addLayer(module, options); },
      getLayer: name => { life.check(); return this.find(module, name)?.handle ?? null; },
    });
  }
}

let family;
const tableFont = () => family ??= globalThis.document ? getComputedStyle(document.body).fontFamily : 'sans-serif';
