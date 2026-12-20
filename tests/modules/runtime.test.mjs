import test from "node:test";
import assert from "node:assert/strict";
import { Lifetime } from "../../gravewright/modules/static/gravewright_modules/lifetime.js";
import { ModuleRuntime } from "../../gravewright/modules/static/gravewright_modules/module-runtime.js";
class Element {
  children = [];
  dataset = {};
  className = "";
  parent;
  append(child) {
    this.children.push(child);
    child.parent = this;
  }
  remove() {
    if (this.parent) this.parent.children = this.parent.children.filter((c) => c !== this);
  }
}
Object.assign(globalThis, { location: { origin: "https://example.test" }, document: { createElement: () => new Element() } });
function deferred() {
  let resolve;
  const promise = new Promise(done => { resolve = done; });
  return {promise, resolve};
}
function fixture(modules) {
  const errors = [];
  let ack = "";
  const bridge = {
    context: (_m, _i, life) => ({ signal: life.signal, onDispose: life.onDispose }),
    host: () => ({ call: async () => null }),
    events: () => ({ on: () => () => {
    } }),
    acknowledge: async (rev) => {
      ack = rev;
    }
  };
  const runtime = new ModuleRuntime(bridge, (e) => errors.push(e), async (url) => ({ default: modules[new URL(url).pathname.split("/")[3]] }));
  const state = (ids, revision = "1", replacements = {}) => ({
    tableId: "table",
    moduleSetRevision: revision,
    replacements,
    modules: ids.map((id) => ({ id, version: "1.0.0", baseUrl: `/api/module-packages/${id}/1.0.0/hash/`, entry: "index.js" }))
  });
  return { runtime, state, errors, get ack() {
    return ack;
  } };
}
function surface() {
  const root = new Element();
  const visibility = [];
  return { root, visibility, surface: {
    domain: "actor.directory",
    root,
    context: { tableId: "table", mountId: "mount", moduleSetRevision: "1" },
    defaultVisible: async (v) => {
      visibility.push(v);
    }
  } };
}

test('signed token conditions preserve native controls and dispose on close and module unload', async () => {
  const blocks=[];
  const f=fixture({addon:{start(){},stop(){},register({register}){
    assert.throws(()=>register('token.conditions',{mode:'replace',mount(){}}),{code:'invalid_data'});
    register('token.conditions',{mode:'augment',mount:block=>blocks.push(block)});
  }}});
  const first=surface();first.surface.domain='token.conditions';
  first.surface.context={...first.surface.context,sceneId:'scene',tokenId:'token',actorId:'actor',canEdit:false,token:{name:'',canControl:false}};
  const detach=f.runtime.attach(first.surface);
  await f.runtime.reconcile({...f.state(['addon']),role:'streamer'});
  assert.equal(blocks.length,1);assert.equal(blocks[0].context.role,'streamer');assert.equal(blocks[0].context.canEdit,false);
  assert.ok(first.visibility.every(value=>value===true));assert.throws(()=>{blocks[0].context.token.name='secret';},TypeError);
  detach();assert.equal(blocks[0].signal.aborted,true);
  const second=surface();second.surface={...second.surface,domain:'token.conditions',context:first.surface.context};
  f.runtime.attach(second.surface);await f.runtime.queue;assert.equal(blocks.length,2);
  await f.runtime.reconcile(f.state([],'2'));assert.equal(blocks[1].signal.aborted,true);assert.equal(second.root.children.length,0);
  assert.deepEqual(f.errors,[]);await f.runtime.close();
});

test('a token conditions panel detached during asynchronous cleanup cannot be mounted again', async () => {
  const cleaning=deferred(),cleanup=deferred();let mounts=0;
  const f=fixture({addon:{start(){},stop(){},register({register}){
    register('token.conditions',{mount({onDispose}){mounts++;onDispose(async()=>{cleaning.resolve();await cleanup.promise;});}});
  }}});
  const s=surface();s.surface.domain='token.conditions';const detach=f.runtime.attach(s.surface);
  await f.runtime.reconcile(f.state(['addon']));
  const remount=f.runtime.mountSurface(s.surface);await cleaning.promise;detach();cleanup.resolve();await remount;
  assert.equal(mounts,1);assert.equal(f.runtime.surfaces.has(s.surface),false);assert.equal(s.root.children.length,0);
  await f.runtime.close();
});

test('system sheet replaces the whole document and actor registration also serves tokens', async () => {
  const mounted = [];
  const module = id => ({ start(){}, stop(){}, register({register}) {
    register('actor.sheet', { mode: 'replace', mount(block) { mounted.push([id, block.context.tokenId]); } });
  } });
  const f = fixture({ system: module('system'), addon: module('addon') });
  const actor = surface(), token = surface();
  actor.surface.domain = 'actor.sheet'; token.surface.domain = 'token.sheet';
  actor.surface.context.systemId = token.surface.context.systemId = 'system';
  token.surface.context.tokenId = 'token';
  f.runtime.attach(actor.surface); f.runtime.attach(token.surface);
  await f.runtime.reconcile(f.state(['addon', 'system']));
  assert.deepEqual(mounted, [['system', undefined], ['system', 'token']]);
  assert.deepEqual(actor.visibility, [false]);
  assert.deepEqual(token.visibility, [false]);
  await f.runtime.close();
});

test('attaching during reconciliation keeps the first sheet lifetime and pending work alive', async () => {
  const start = deferred(), started = deferred();
  const ack = deferred(), acknowledging = deferred();
  const sourceRead = deferred(), blocks = [];
  const f = fixture({ system: {
    async start() { started.resolve(); await start.promise; },
    stop() {},
    register({register}) {
      register('actor.sheet', {mode:'replace', mount(block) { blocks.push(block); }});
    },
  } });
  const originalAck = f.runtime.bridge.acknowledge;
  f.runtime.bridge.acknowledge = async revision => {
    acknowledging.resolve();
    await ack.promise;
    await originalAck(revision);
  };
  const s = surface(); s.surface.domain = 'actor.sheet'; s.surface.context.systemId = 'system';
  const reconcile = f.runtime.reconcile(f.state(['system']));
  await started.promise;
  const detach = f.runtime.attach(s.surface);
  start.resolve();
  await acknowledging.promise;
  assert.equal(blocks.length, 1);
  const first = blocks[0];
  // A real drop can await source permission/data while the first sheet is
  // visible. Finishing activation must not abort that sheet in the meantime.
  const pendingCopy = (async () => { await sourceRead.promise; return !first.signal.aborted; })();
  ack.resolve();
  await reconcile;
  await f.runtime.queue;
  sourceRead.resolve();
  assert.equal(await pendingCopy, true);
  assert.equal(blocks.length, 1);
  assert.equal(first.signal.aborted, false);
  assert.equal(s.root.children.length, 1);
  assert.deepEqual(s.visibility, [false]);
  assert.deepEqual(f.errors, []);
  detach();
  assert.equal(first.signal.aborted, true);
  await f.runtime.close();
});

test('a default-only surface attached during reconciliation is resolved once', async () => {
  const start = deferred(), started = deferred();
  const f = fixture({ system: {
    async start() { started.resolve(); await start.promise; },
    stop() {}, register() {},
  } });
  const s = surface(); s.surface.domain = 'actor.sheet'; s.surface.context.systemId = 'system';
  const reconcile = f.runtime.reconcile(f.state(['system']));
  await started.promise;
  f.runtime.attach(s.surface);
  start.resolve();
  await reconcile;
  await f.runtime.queue;
  assert.deepEqual(s.visibility, [true]);
  assert.equal(s.root.children.length, 0);
  assert.deepEqual(f.errors, []);
  await f.runtime.close();
});

test('sheet types select distinct presentations and a token sheet overrides actor fallback', async () => {
  const mounted = [];
  const f = fixture({ system: { start(){}, stop(){}, register({register}) {
    for (const type of ['hero', 'creature']) register('actor.sheet', { mode: 'replace', types: [type], mount(){ mounted.push(type); } });
    register('token.sheet', { mode: 'replace', types: ['hero'], mount(){ mounted.push('token-hero'); } });
  } } });
  for (const [domain, actorType] of [['actor.sheet','hero'], ['token.sheet','hero'], ['token.sheet','creature'], ['actor.sheet','other']]) {
    const s = surface(); s.surface.domain = domain;
    Object.assign(s.surface.context, { systemId: 'system', actorType });
    f.runtime.attach(s.surface);
  }
  await f.runtime.reconcile(f.state(['system']));
  assert.deepEqual(mounted, ['hero', 'token-hero', 'creature']);
  await f.runtime.close();
});

test('explicit sheet preference wins and failed mount restores the system default', async () => {
  const mounted = [];
  const f = fixture(Object.fromEntries(['system', 'addon'].map(id => [id, {
    start(){}, stop(){}, register({register}) { register('actor.sheet', { mode:'replace', mount(){ mounted.push(id); if(id === 'addon') throw Error('failed'); } }); },
  }])));
  const s = surface(); s.surface.domain = 'actor.sheet'; s.surface.context.systemId = 'system';
  f.runtime.attach(s.surface);
  await f.runtime.reconcile(f.state(['system','addon'], '1', { 'actor.sheet':'addon' }));
  assert.deepEqual(mounted, ['addon']);
  assert.deepEqual(s.visibility, [false, true]);
  assert.equal(s.root.children.length, 0);
  await f.runtime.close();
});
test("all cleanups drain and pending operations reject when their scope closes", async () => {
  const failures = [];
  const life = new Lifetime((e) => failures.push(e));
  let cleaned = 0;
  life.onDispose(() => {
    cleaned++;
  });
  life.onDispose(() => {
    throw new Error("broken cleanup");
  });
  const wait = life.wait(() => new Promise(() => {
  }));
  const rejection = assert.rejects(wait, { code: "stale_context" });
  await life.close();
  await rejection;
  await life.close();
  assert.equal(cleaned, 1);
  assert.equal(failures.length, 1);
  assert.throws(() => life.check(), { code: "stale_context" });
});
test("multiple replace registrations do not mount until a preference selects one", async () => {
  const mounted = [];
  const stopped = [];
  const mod = (id) => ({ start() {
  }, register(ctx) {
    ctx.register("actor.directory", { mode: "replace", mount(block) {
      mounted.push(id);
      block.onDispose(() => {
        stopped.push(id);
      });
    } });
  }, stop() {
  } });
  const f = fixture({ a: mod("a"), b: mod("b") }), s = surface();
  const release = f.runtime.attach(s.surface);
  await f.runtime.reconcile(f.state(["a", "b"]));
  assert.deepEqual(mounted, []);
  assert.equal(s.visibility.at(-1), true);
  await f.runtime.reconcile(f.state(["a", "b"], "2", { "actor.directory": "b" }));
  assert.deepEqual(mounted, ["b"]);
  assert.equal(s.visibility.at(-1), false);
  assert.equal(s.root.children.length, 1);
  await f.runtime.reconcile(f.state(["a"], "3"));
  assert.deepEqual(stopped, ["b"]);
  assert.deepEqual(mounted, ["b", "a"]);
  assert.equal(f.ack, "3");
  release();
  await f.runtime.close();
  assert.deepEqual(stopped, ["b", "a"]);
  assert.equal(s.root.children.length, 0);
});
test("async register is rejected and start resources are disposed", async () => {
  let disposed = 0, stopped = 0;
  const f = fixture({ bad: { start(ctx) {
    ctx.onDispose(() => {
      disposed++;
    });
  }, async register() {
  }, stop() {
    stopped++;
  } } });
  await assert.rejects(f.runtime.reconcile(f.state(["bad"])), { code: "invalid_data" });
  assert.equal(disposed, 1);
  assert.equal(stopped, 1);
  assert.equal(f.ack, "");
  await f.runtime.close();
});
test("failed replacement restores native content and removes its root", async () => {
  const f = fixture({ bad: { start() {
  }, register(ctx) {
    ctx.register("actor.directory", { mode: "replace", mount() {
      throw new Error("mount failed");
    } });
  }, stop() {
  } } });
  const s = surface();
  f.runtime.attach(s.surface);
  await f.runtime.reconcile(f.state(["bad"]));
  assert.equal(s.visibility.at(-1), true);
  assert.equal(s.root.children.length, 0);
  assert.equal(f.errors.length, 1);
  await f.runtime.close();
});
test("every registration completes before any mount; instances are isolated and revoke independently", async () => {
  const order = [];
  const blocks = [];
  const f = fixture({ a: { start() {
    order.push("start");
  }, register(ctx) {
    order.push("register");
    ctx.register("actor.directory", (block) => {
      order.push("mount");
      blocks.push(block);
    });
  }, stop() {
    order.push("stop");
  } }, b: { start() {
  }, register() {
    order.push("registered-b");
  }, stop() {
  } } });
  const a = surface(), b = surface();
  const detach = f.runtime.attach(a.surface);
  f.runtime.attach(b.surface);
  await f.runtime.reconcile(f.state(["a", "b"]));
  assert.deepEqual(order, ["start", "register", "registered-b", "mount", "mount"]);
  assert.notEqual(blocks[0].context.mountId, blocks[1].context.mountId);
  assert.notEqual(blocks[0].root, blocks[1].root);
  detach();
  assert.equal(blocks[0].signal.aborted, true);
  assert.equal(blocks[1].signal.aborted, false);
  await f.runtime.close();
  assert.equal(blocks[1].signal.aborted, true);
});
test("pending mounting cannot retain a scene after a revision change", async () => {
  let count = 0;
  const signals = [];
  const f = fixture({ a: { start() {
  }, register(ctx) {
    ctx.register("actor.directory", (block) => {
      signals.push(block.signal);
      return ++count === 1 ? new Promise(() => {
      }) : void 0;
    });
  }, stop() {
  } } });
  const s = surface();
  f.runtime.attach(s.surface);
  const first = f.runtime.reconcile(f.state(["a"]));
  while (!signals.length) await new Promise((resolve) => setTimeout(resolve, 0));
  const next = f.runtime.reconcile(f.state(["a"], "2"));
  await Promise.allSettled([first, next]);
  assert.equal(signals[0].aborted, true);
  assert.equal(signals[1].aborted, false);
  assert.equal(f.ack, "2");
  await f.runtime.close();
});
test("failed start and stop still permit a clean subsequent activation", async () => {
  let disposed = 0;
  const f = fixture({ bad: { start(ctx) {
    ctx.onDispose(() => {
      disposed++;
    });
    throw new Error("start");
  }, register() {
  }, stop() {
    throw new Error("stop");
  } }, good: { start() {
  }, register() {
  }, stop() {
  } } });
  await assert.rejects(f.runtime.reconcile(f.state(["bad"])));
  assert.equal(disposed, 1);
  await f.runtime.reconcile(f.state(["good"], "2"));
  assert.equal(f.ack, "2");
  await f.runtime.close();
});
test("scene transforms and nested context are immutable and revoked with the surface", async () => {
  let saved;
  const f = fixture({ a: { start() {
  }, register(ctx) {
    ctx.register("scene.overlay", (block) => {
      saved = block;
    });
  }, stop() {
  } } });
  const s = surface();
  s.surface.domain = "scene.overlay";
  s.surface.viewport = { sceneToViewport: (p) => ({ x: p.x * 2 + 10, y: p.y * 2 + 20 }), viewportToScene: (p) => ({ x: (p.x - 10) / 2, y: (p.y - 20) / 2 }) };
  s.surface.context = { tableId: "table", mountId: "", moduleSetRevision: "1", sceneId: "scene", width: 100, height: 100, grid: { size: 10, distance: 1, unit: "m", offsetX: 0, offsetY: 0 } };
  const detach = f.runtime.attach(s.surface);
  await f.runtime.reconcile(f.state(["a"]));
  assert.deepEqual(saved.viewport.sceneToViewport({ x: 5, y: 7 }), { x: 20, y: 34 });
  assert.deepEqual(saved.viewport.viewportToScene({ x: 20, y: 34 }), { x: 5, y: 7 });
  assert.throws(() => {
    saved.context.grid.size = 999;
  }, TypeError);
  detach();
  assert.throws(() => saved.viewport.sceneToViewport({ x: 0, y: 0 }), { code: "stale_context" });
  await f.runtime.close();
});

test("optional customization uses the active module lifetime and stops after deactivation", async () => {
  let context;
  const f = fixture({ configurable: { start(){}, register(){}, stop(){}, customize(ctx){ context=ctx; } }, plain: {start(){},register(){},stop(){}} });
  await f.runtime.reconcile(f.state(['configurable','plain']));
  assert.equal(f.runtime.canCustomize('configurable'),true);
  assert.equal(f.runtime.canCustomize('plain'),false);
  await f.runtime.customize('configurable');
  assert.equal(context.signal.aborted,false);
  await f.runtime.reconcile(f.state([], '2'));
  assert.equal(context.signal.aborted,true);
  assert.equal(f.runtime.canCustomize('configurable'),false);
  await assert.rejects(f.runtime.customize('configurable'),{code:'stale_context'});
});

test("compendium modules without browser code stay selected but load nothing", async () => {
  const imported = [];
  const f = fixture({ plain: { start(){}, register(){}, stop(){} } });
  const importer = f.runtime.importer;
  f.runtime.importer = async (url) => { imported.push(new URL(url).pathname); return importer(url); };
  const value = f.state(['plain']);
  value.modules.push({ id: 'book', version: '1.0.0', baseUrl: '/api/module-packages/book/1.0.0/hash/' });
  await f.runtime.reconcile(value);
  assert.deepEqual(imported, ['/api/module-packages/plain/1.0.0/hash/index.js']);
  assert.deepEqual(f.errors, []);
  assert.equal(f.ack, '1');
  assert.deepEqual(f.runtime.state.modules.map(module => module.id), ['plain', 'book']);
  await f.runtime.close();
});

test('signed dice.result replacement receives frozen roll data and restores native cards after deactivation', async () => {
  const mounted=[],disposed=[];
  const f=fixture({dice:{start(){},stop(){},register({register}){
    register('dice.result',{mode:'replace',mount(block){
      mounted.push(block);
      block.onDispose(()=>disposed.push(block.context.messageId));
      assert.throws(()=>{block.context.roll.result.value.value=999},TypeError);
    }});
  }}});
  const card=surface();card.surface.domain='dice.result';
  Object.assign(card.surface.context,{messageId:'roll-1',roll:{expression:'1d4',result:{value:{value:3}}}});
  const detach=f.runtime.attach(card.surface);
  await f.runtime.reconcile(f.state(['dice']));
  assert.equal(mounted.length,1);assert.equal(mounted[0].context.roll.result.value.value,3);
  assert.equal(card.visibility.at(-1),false);
  await f.runtime.reconcile(f.state([],'2'));
  assert.equal(card.visibility.at(-1),true);assert.deepEqual(disposed,['roll-1']);
  assert.equal(mounted[0].signal.aborted,true);assert.deepEqual(f.errors,[]);
  detach();await f.runtime.close();
});
