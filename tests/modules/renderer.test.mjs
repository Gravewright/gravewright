import test from 'node:test';
import assert from 'node:assert/strict';
import { Lifetime } from '../../gravewright/modules/static/gravewright_modules/lifetime.js';
import { MapRenderer, readColor, readObject } from '../../gravewright/modules/static/gravewright_modules/renderer.js';
import { FRONTEND_CONTRACT } from '../../gravewright/modules/static/gravewright_modules/frontend-contract.js';

globalThis.location ??= new URL('https://table.test/game/1');
const { limits } = FRONTEND_CONTRACT.modules;
const code = expected => error => error.code === expected;

/** A board that records what it is told to draw, and frames that advance by hand. */
function stage({ calm = false, fps = 60, tokens = {} } = {}) {
  const drawn = [], queue = [];
  const graphics = { addLayer(options) {
    const layer = { options, objects: [], removed: false, state: {} };
    drawn.push(layer);
    return { set: value => Object.assign(layer.state, value), remove() { layer.removed = true; },
      add(kind) {
        const object = { kind, looks: [], places: [], effects: [], removed: false };
        layer.objects.push(object);
        return { paint: look => object.looks.push(look), place: at => object.places.push(at), effects: (mask, filters) => object.effects.push({mask, filters}), remove() { object.removed = true; } };
      } };
  } };
  const map = { followers: new Set(), tokens, area: id => tokens[id], view: { x: 0, y: 0, scale: 2 }, board: { moduleGraphics: () => graphics, ready: Promise.resolve() } };
  let now = 0;
  const renderer = new MapRenderer({ map, calm: () => calm, fps: () => fps, frames: { requestAnimationFrame(run) { queue.push(run); return queue.length; } } });
  return { map, renderer, drawn, queue, reports: [],
    reducedMotion(value) { calm = value; renderer.preferencesChanged(); },
    frame(ms) { now += ms; for (const run of queue.splice(0)) run(now); },
    module(id = 'a') { const life = new Lifetime(), reports = []; return { life, reports, api: renderer.forModule(id, life, error => reports.push(error)) }; } };
}

test('colors, places and looks are checked before anything is drawn', () => {
  assert.deepEqual(readColor('#f0a'), { color: 0xff00aa, alpha: 1 });
  assert.equal(readColor('#00000080').alpha, 128 / 255);
  assert.equal(readColor(null), null);
  for (const value of ['red', '#12', 7, 'url(x)']) assert.throws(() => readColor(value), code('invalid_data'));
  const bad = [['circle', { radius: Infinity }], ['circle', { x: NaN }], ['circle', { opacity: 2 }], ['circle', { points: [] }], ['rect', { width: -1 }],
    ['polygon', { points: [{ x: 0 }, { x: 1, y: 1 }] }], ['sprite', { asset: 'https://elsewhere.test/a.png' }], ['sprite', { asset: 'data:image/png;base64,AA' }],
    ['sprite', { asset: 'javascript:alert(1)' }], ['text', { text: 5 }], ['text', { font: 'a;}b{' }], ['text', { align: 'justify' }]];
  for (const [kind, options] of bad) assert.throws(() => readObject(kind, options, 'draw'), code('invalid_data'), JSON.stringify([kind, options]));
  assert.throws(() => readObject('line', { points: Array(limits.renderVertices + 1).fill({ x: 0, y: 0 }) }, 'draw'), code('limit'));
  assert.equal(readObject('sprite', { asset: '/media/a.png' }, 'draw').look.asset, `${location.origin}/media/a.png`);
});

test('a layer added in setup waits for the first scene and ends with it', () => {
  const { renderer, drawn, module } = stage(), { api } = module();
  const layer = api.addLayer({ id: 'auras', position: 'aboveTokens', order: 3 });
  const aura = layer.draw({ shape: 'circle', x: 4, y: 5, radius: 10, fill: '#7C3AED', opacity: .25 });
  assert.equal(drawn.length, 0);
  renderer.open();
  assert.equal(drawn[0].options.position, 'aboveTokens'); assert.equal(drawn[0].options.order, 3);
  const [shape] = drawn[0].objects;
  assert.equal(shape.looks[0].radius, 10);
  assert.deepEqual([shape.places[0].x, shape.places[0].y, shape.places[0].opacity], [4, 5, .25]);
  assert.equal(api.getLayer('auras'), layer);
  renderer.closeScene();
  assert.equal(drawn[0].removed, true); assert.equal(shape.removed, true); assert.equal(api.getLayer('auras'), null);
  assert.throws(() => aura.update({ x: 1 }), code('stale_context'));
  assert.throws(() => layer.addText({ text: 'late' }), code('stale_context'));
  aura.remove(); layer.remove();
  renderer.open();
  assert.equal(drawn.length, 1);
});

test('layers belong to one module, and turning it off removes only its own', () => {
  const { renderer, drawn, module } = stage(), a = module('a'), b = module('b');
  renderer.open();
  a.api.addLayer({ id: 'x', position: 'aboveMap' }); b.api.addLayer({ id: 'x', position: 'aboveMap' });
  assert.throws(() => a.api.addLayer({ id: 'x', position: 'aboveMap' }), code('conflict'));
  for (const options of [undefined, { id: 'y' }, { id: 'a b', position: 'aboveMap' }, { id: 'y', position: 'top' }, { id: 'y', position: 'aboveMap', color: 1 }])
    assert.throws(() => a.api.addLayer(options), code('invalid_data'));
  a.life.close();
  assert.deepEqual(drawn.map(layer => layer.removed), [true, false]);
  assert.throws(() => a.api.getLayer('x'), code('stale_context'));
  assert.ok(b.api.getLayer('x'));
});

test('limits count per module and for the whole table', () => {
  const { renderer, module } = stage(), { api } = module('m');
  renderer.open();
  for (let index = 0; index < limits.renderLayers; index++) api.addLayer({ id: `l${index}`, position: 'aboveMap' });
  assert.throws(() => api.addLayer({ id: 'more', position: 'aboveMap' }), code('limit'));
  const layer = api.getLayer('l0'), dot = { shape: 'circle', radius: 1, fill: '#fff' };
  for (let index = 0; index < limits.renderObjects; index++) (index % 2 ? layer : api.getLayer('l1')).draw(dot);
  assert.throws(() => layer.draw(dot), code('limit'));
  layer.clear(); layer.draw(dot);
  for (const id of ['n', 'o', 'p']) {
    const other = module(id).api.addLayer({ id: 'x', position: 'aboveMap' });
    for (let index = 0; index < limits.renderObjects; index++) other.draw(dot);
  }
  const last = module('q').api.addLayer({ id: 'x', position: 'aboveMap' });
  assert.throws(() => { for (let index = 0; index < limits.renderObjects; index++) last.draw(dot); }, code('limit'));
});

test('masks and filters survive mounting, reject unsafe definitions and preserve token concealment', () => {
  const {renderer, drawn, map, module} = stage({tokens:{t:{x:40,y:40,width:20,height:20}}}), {api} = module();
  const object = api.addLayer({id:'effects',position:'aboveTokens'}).draw({shape:'rect',width:60,height:60,fill:'#fff'});
  const mask = {shape:'polygon',points:[{x:0,y:0},{x:60,y:0},{x:0,y:60}]};
  object.setMask(mask); object.setFilters([{type:'blur',value:4},{type:'tint',color:'#FF0000'}]);
  mask.points[0].x = 999;
  renderer.open(); const state = drawn[0].objects[0], valid = state.effects.at(-1);
  assert.equal(valid.mask.points[0].x, 0);
  assert.deepEqual(valid.filters, [{type:'blur',value:4},{type:'tint',color:0xff0000}]);
  for (const invalid of [{shape:'rect',width:1,height:1,invert:true},{shape:'texture',url:'/secret.png'},{shape:'polygon',points:[{x:0,y:0}]}])
    assert.throws(() => object.setMask(invalid), code('invalid_data'));
  for (const invalid of [[{type:'shader',value:'arbitrary'}],[{type:'blur',value:Infinity}],[{type:'blur',value:17}],[{type:'brightness',value:-1}],[{type:'tint',color:'url(x)'}],Array(1)])
    assert.throws(() => object.setFilters(invalid), code('invalid_data'));
  assert.equal(state.effects.at(-1), valid);
  object.attach({token:'t'}); delete map.tokens.t;
  for (const run of map.followers) run();
  object.setFilters([{type:'brightness',value:2}]);
  assert.equal(state.places.at(-1).visible, false);
  object.setMask(null); object.setFilters([]);
  assert.deepEqual(state.effects.at(-1), {mask:null,filters:[]});
  renderer.closeScene(); assert.equal(state.removed,true);
  assert.throws(() => object.setFilters([]), code('stale_context'));
});

test('filter quotas are shared across layers and released on object disposal', () => {
  const {module} = stage(), filters = Array.from({length:limits.renderFiltersPerObject},()=>({type:'blur',value:1}));
  const layers = Array.from({length:5},(_,index)=>module(`m${index}`).api.addLayer({id:'a',position:'aboveMap'}));
  const populated = [];
  for (let index=0; index<4; index++) {
    for(let count=0; count<limits.renderFilters/filters.length; count++) {
      const object = layers[index].draw({shape:'circle',radius:4,fill:'#fff'}); object.setFilters(filters); populated.push(object);
    }
    assert.throws(()=>layers[index].draw({shape:'circle',radius:4,fill:'#fff'}).setFilters([{type:'blur',value:1}]),code('limit'));
  }
  const last=layers[4].draw({shape:'circle',radius:4,fill:'#fff'});
  assert.throws(()=>last.setFilters(filters),code('limit'));
  populated[0].remove(); last.setFilters(filters);
  assert.throws(()=>last.setFilters([...filters,filters[0]]),code('limit'));
  layers[0].clear(); layers[0].draw({shape:'circle',radius:4,fill:'#fff'}).setFilters(filters);
});

test('an object on a token follows it, hides with it and comes back', () => {
  const { renderer, map, drawn, module } = stage({ tokens: { t: { x: 100, y: 50, width: 40, height: 20 } } }), { api } = module();
  renderer.open();
  const mark = api.addLayer({ id: 'x', position: 'aboveTokens' }).draw({ shape: 'circle', radius: 4, fill: '#fff' });
  mark.attach({ token: 't' }, { offset: { x: 0, y: -24 }, scale: 'screen' });
  const { places } = drawn[0].objects[0], follow = () => { for (const run of map.followers) run(); };
  assert.deepEqual([places.at(-1).x, places.at(-1).y, places.at(-1).offsetY, places.at(-1).screen], [120, 60, -24, true]);
  const before = places.length;
  follow();
  assert.equal(places.length, before);
  map.tokens.t = { x: 200, y: 50, width: 40, height: 20 }; follow();
  assert.equal(places.at(-1).x, 220);
  assert.throws(() => mark.update({ x: 1 }), code('invalid_data'));
  assert.throws(() => mark.animate({ to: { x: 1 }, duration: 10 }), code('invalid_data'));
  const token = map.tokens.t;
  delete map.tokens.t; follow();
  assert.equal(places.at(-1).visible, false);
  const hidden = places.length;
  mark.update({ opacity: .5 }); follow();
  assert.equal(places.length, hidden);
  map.tokens.t = token; follow();
  assert.deepEqual([places.at(-1).visible, places.at(-1).opacity], [true, .5]);
  mark.detach();
  assert.deepEqual([places.at(-1).x, places.at(-1).y, places.at(-1).screen, places.at(-1).offsetY], [220, 48, false, 0]);
  mark.attach({ x: 7, y: 8 });
  assert.deepEqual([places.at(-1).x, places.at(-1).y], [7, 8]);
  for (const target of [undefined, {}, { token: 5 }, { token: undefined }, { x: 1 }]) assert.throws(() => mark.attach(target), code('invalid_data'));
});

test('animations play, repeat, pause and tell how they ended', async () => {
  const { renderer, drawn, queue, frame, module } = stage(), { api } = module();
  renderer.open();
  const object = api.addLayer({ id: 'x', position: 'aboveMap' }).draw({ shape: 'circle', radius: 4, fill: '#fff' });
  const { places } = drawn[0].objects[0], x = () => places.at(-1).x;
  const run = object.animate({ to: { x: 100 }, duration: 100, easing: 'linear', repeat: 1, yoyo: true });
  frame(20); frame(50);
  assert.equal(x(), 50);
  run.pause(); assert.equal(queue.length, 1); frame(500); assert.equal(x(), 50); assert.equal(queue.length, 0);
  run.resume(); frame(20); frame(100);
  assert.equal(x(), 50);
  frame(50);
  assert.equal(x(), 0); assert.equal(await run.finished, 'finished'); assert.equal(queue.length, 0);
  const endless = object.animate({ to: { x: 10, opacity: 0 }, duration: 100, repeat: Infinity }), other = object.animate({ to: { rotation: 90 }, duration: 100 });
  object.update({ opacity: 1 });
  assert.equal(await endless.finished, 'cancelled');
  object.remove();
  assert.equal(await other.finished, 'cancelled');
  assert.throws(() => object.animate({ to: { x: 1 }, duration: 10 }), code('stale_context'));
});

test('an animation is checked and counted', () => {
  const { renderer, module } = stage(), { api } = module();
  renderer.open();
  const layer = api.addLayer({ id: 'x', position: 'aboveMap' }), dot = () => layer.draw({ shape: 'circle', radius: 1, fill: '#fff' }), one = dot();
  for (const options of [undefined, {}, { to: {}, duration: 1 }, { to: { fill: '#fff' }, duration: 1 }, { to: { x: 1 } }, { to: { x: 1 }, duration: 0 }, { to: { x: 1 }, duration: 9, easing: 'bounce' }, { to: { x: 1 }, duration: 9, repeat: -1 }, { to: { opacity: 3 }, duration: 9 }])
    assert.throws(() => one.animate(options), code('invalid_data'), JSON.stringify(options));
  for (let index = 0; index < limits.renderAnimations; index++) dot().animate({ to: { x: 1 }, duration: 10 });
  assert.throws(() => one.animate({ to: { x: 1 }, duration: 10 }), code('limit'));
});

test('reduced motion goes straight to the end and leaves endless effects still', async () => {
  const { renderer, drawn, queue, module } = stage({ calm: true }), { api } = module();
  renderer.open();
  const object = api.addLayer({ id: 'x', position: 'aboveMap' }).draw({ shape: 'circle', radius: 4, fill: '#fff' }), { places } = drawn[0].objects[0];
  assert.equal(await object.animate({ to: { x: 10 }, duration: 100 }).finished, 'finished');
  assert.equal(places.at(-1).x, 10);
  const pulse = object.animate({ to: { opacity: 0 }, duration: 100, repeat: Infinity, yoyo: true });
  assert.equal(queue.length, 0); assert.equal(places.at(-1).opacity, 1);
  pulse.cancel(); assert.equal(await pulse.finished, 'cancelled');
});

test('the frame rate follows the graphics profile', () => {
  const { renderer, drawn, frame, module } = stage({ fps: 15 }), { api } = module();
  renderer.open();
  api.addLayer({ id: 'x', position: 'aboveMap' }).draw({ shape: 'circle', radius: 4, fill: '#fff' }).animate({ to: { x: 10 }, duration: 5000 });
  const { places } = drawn[0].objects[0], before = places.length;
  for (let index = 0; index < 60; index++) frame(1000 / 60);
  assert.ok(places.length - before >= 13 && places.length - before <= 15, String(places.length - before));
});

test('a layer the board could not draw is removed and only its module hears of it', () => {
  const { renderer, drawn, module } = stage(), a = module('a'), b = module('b');
  renderer.open();
  a.api.addLayer({ id: 'x', position: 'aboveMap' }); b.api.addLayer({ id: 'x', position: 'aboveMap' });
  drawn[0].options.failed(Error('GPU'));
  assert.equal(a.api.getLayer('x'), null); assert.equal(a.reports[0].code, 'unavailable'); assert.equal(a.reports[0].cause.message, 'GPU');
  assert.ok(b.api.getLayer('x')); assert.equal(b.reports.length, 0);
});

test('timelines seek parallel tracks without replaying markers and finish once', async () => {
  const { renderer, drawn, module, frame } = stage(), { api } = module();
  renderer.open();
  const layer = api.addLayer({ id: 'sequence', position: 'aboveMap' });
  const a = layer.draw({ shape: 'circle', radius: 2, fill: '#fff' });
  const b = layer.draw({ shape: 'circle', radius: 2, fill: '#fff' });
  const timeline = api.timeline({ tracks: [
    { target: a, keyframes: [{ at: 0, x: 0, scaleX: 1 }, { at: 100, x: 100, scaleX: 2 }, { at: 200, x: 0 }] },
    { target: b, keyframes: [{ at: 0, opacity: 0 }, { at: 200, opacity: 1 }] },
  ], markers: [{ at: 100, name: 'impact' }] });
  const markers = []; timeline.onMarker(value => markers.push(value.name));
  timeline.seek(150);
  assert.equal(drawn[0].objects[0].places.at(-1).x, 50);
  assert.equal(drawn[0].objects[1].places.at(-1).opacity, .75);
  assert.deepEqual(markers, []);
  timeline.seek(0); timeline.play(); frame(20); frame(100);
  assert.deepEqual(markers, ['impact']); assert.equal(timeline.position, 100);
  timeline.pause(); frame(1000); assert.equal(timeline.position, 100);
  timeline.play(); frame(20); frame(100);
  assert.equal(await timeline.finished, 'finished'); assert.equal(timeline.position, 200);
  assert.throws(() => timeline.play(), code('stale_context'));
});

test('timelines reject foreign targets and competing channels before changing objects', async () => {
  const { renderer, module } = stage(), a = module('a'), b = module('b'); renderer.open();
  const make = api => api.addLayer({ id: 'x', position: 'aboveMap' }).draw({ shape: 'circle', radius: 1, fill: '#fff' });
  const one = make(a.api), foreign = make(b.api);
  const track = target => ({ target, keyframes: [{ at: 0, x: 0 }, { at: 100, x: 10 }] });
  assert.throws(() => a.api.timeline({ tracks: [track(foreign)] }), code('invalid_data'));
  assert.throws(() => a.api.timeline({ tracks: [track(one), track(one)] }), code('invalid_data'));
  assert.equal(renderer.timelines.size, 0);
  const first = a.api.timeline({ tracks: [track(one)] }); first.play();
  one.update({ x: 4 }); assert.equal(await first.finished, 'cancelled');
  const second = a.api.timeline({ tracks: [track(one)] });
  renderer.closeScene(); assert.equal(await second.finished, 'cancelled');
  assert.equal(renderer.timelines.size, 0);
});

test('reduced-motion timelines settle all tracks and release their animation quota', async () => {
  const { renderer, module, drawn, queue } = stage({ calm: true }), { api } = module(); renderer.open();
  const target = api.addLayer({ id: 'x', position: 'aboveMap' }).draw({ shape: 'circle', radius: 1, fill: '#fff' });
  const timeline = api.timeline({ tracks: [{ target, keyframes: [{ at: 0, scaleY: 1 }, { at: 100, scaleY: 3 }] }] });
  timeline.play(); assert.equal(await timeline.finished, 'finished');
  assert.equal(drawn[0].objects[0].places.at(-1).scaleY, 3);
  assert.equal(renderer.timelines.size, 0); assert.equal(queue.length, 0);
});

test('changing reduced motion completes finite tracks and suspends endless animations without invalid positions', async () => {
  const { renderer, drawn, frame, module, reducedMotion } = stage(), { api } = module();
  renderer.open();
  const object = api.addLayer({ id: 'motion', position: 'aboveMap' }).draw({ shape: 'circle', radius: 2, fill: '#fff' });
  const forever = object.animate({ to: { x: 100 }, duration: 100, repeat: Infinity });
  const finite = object.animate({ to: { opacity: 0 }, duration: 1000 });
  frame(20); frame(50);
  const before = drawn[0].objects[0].places.at(-1).x;
  reducedMotion(true);
  assert.equal(await finite.finished, 'finished');
  assert.equal(drawn[0].objects[0].places.at(-1).x, before);
  assert.ok(Number.isFinite(before)); assert.equal(renderer.playing.size, 1);
  forever.cancel(); assert.equal(await forever.finished, 'cancelled');
  renderer.close();
});
