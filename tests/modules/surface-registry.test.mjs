import test from 'node:test';
import assert from 'node:assert/strict';
import { SurfaceRegistry } from '../../gravewright/modules/static/gravewright_modules/surface-registry.js';

class Element {
  children = []; hidden = false; className = '';
  ownerDocument = { createElement: () => new Element() };
  classList = { contains: name => this.className.split(' ').includes(name) };
  append(child) { child.parent = this; this.children.push(child); }
  remove() { if (this.parent) this.parent.children = this.parent.children.filter(child => child !== this); }
}
const tick = () => new Promise(resolve => setImmediate(resolve));

test('type-specific host sheet registrations only mount matching actors', async () => {
  const registry = new SurfaceRegistry(() => ({}));
  const mounted = [];
  for (const type of ['hero', 'creature']) registry.register('actor.sheet', {
    mode: 'replace', types: [type], mount(){ mounted.push(type); },
  });
  for (const actorType of ['hero', 'creature', 'other']) registry.attach(new Element(), 'actor.sheet', { actorType });
  await tick();
  assert.deepEqual(mounted, ['hero', 'creature']);
  assert.throws(() => registry.register('actor.sheet', { mode: 'replace', types: ['hero'], mount(){} }), {code:'conflict'});
  assert.throws(() => registry.register('actor.sheet', { types: [], mount(){} }), {code:'invalid_data'});
  registry.close();
});

test('registration handles current and future surfaces; disposal revokes the captured API', async () => {
  const registry = new SurfaceRegistry((context,life) => ({check:()=>life.check()}));
  const first = new Element(), second = new Element(), blocks = [];
  const detach = registry.attach(first,'actor.sheet',{actorId:'first'});
  const release = registry.public.register('actor.sheet', block => blocks.push(block));
  registry.attach(second,'actor.sheet',{actorId:'second'});
  await tick();
  assert.equal(blocks.length,2);
  assert.equal(blocks[0].context.actorId,'first');
  detach();
  assert.throws(blocks[0].api.check,{code:'stale_context'});
  blocks[1].api.check();
  release();
  assert.throws(blocks[1].api.check,{code:'stale_context'});
  assert.equal(first.children.length,0);
  assert.equal(second.children.length,0);
  registry.close();
});

test('failed replacement restores native visibility and rejects competing replacements', async () => {
  const errors = [], element = new Element(), native = new Element(), originalHidden = new Element();
  originalHidden.hidden = true;
  element.append(native); element.append(originalHidden);
  const registry = new SurfaceRegistry(()=>({}), error=>errors.push(error));
  registry.attach(element,'actor.sheet',{});
  registry.public.register('actor.sheet',{mode:'replace',mount(){throw Error('broken');}});
  assert.equal(native.hidden,true);
  await tick();
  assert.equal(native.hidden,false);
  assert.equal(originalHidden.hidden,true);
  assert.equal(element.children.length,2);
  assert.equal(errors.length,1);
  assert.throws(()=>registry.public.register('actor.sheet',{mode:'replace',mount(){}}),{code:'conflict'});
  registry.close();
  assert.throws(()=>registry.public.register('actor.sheet',()=>{}),{code:'stale_context'});
});

test('token conditions registrations only augment native controls and freeze their projected context', async () => {
  const registry = new SurfaceRegistry((context, life) => ({check:()=>life.check()}));
  const menu = new Element(), native = new Element(), blocks = [];
  menu.append(native);
  assert.throws(() => registry.register('token.conditions', {mode:'replace',mount(){}}), {code:'invalid_data'});
  const unregister = registry.register('token.conditions', block => blocks.push(block));
  const context = {sceneId:'scene',tokenId:'token',actorId:'actor',canEdit:false,token:{name:'Visible name',canControl:false}};
  const detach = registry.attach(menu, 'token.conditions', context); await tick();
  assert.equal(native.hidden, false); assert.equal(blocks[0].context.canEdit, false);
  assert.throws(() => {blocks[0].context.token.canControl=true;}, TypeError);
  context.token.name='Changed outside'; assert.equal(blocks[0].context.token.name,'Visible name');
  detach(); assert.equal(blocks[0].signal.aborted,true); assert.throws(blocks[0].api.check,{code:'stale_context'});
  assert.deepEqual(menu.children,[native]);unregister();registry.close();
});
