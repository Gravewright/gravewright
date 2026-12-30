import { ModuleError } from './lifetime.js';
import { createPresentationSound } from './presentation-audio.js';
import { projectPresentationLayer } from './renderer.js';

const clone = value => structuredClone(value);
const ignoreStale = error => ['stale_context', 'cancelled'].includes(error?.code);
const localNow = () => globalThis.performance?.timeOrigin + globalThis.performance?.now() || Date.now();

/** Four-timestamp negotiation; the lowest round-trip sample bounds network uncertainty. */
export class PresentationClock {
  constructor({ now = localNow } = {}) { this.local = now; }
  offset = 0;
  uncertainty = Infinity;
  roundTrip = Infinity;
  sampledAt = null;
  now = () => this.local() + this.offset;
  async negotiate(send, samples = 3) {
    let best;
    for (let index = 0; index < samples; index++) {
      const before = this.local(), result = await send({ action: 'clock' }), after = this.local();
      if (![result?.receivedAt, result?.sentAt].every(Number.isFinite) || result.sentAt < result.receivedAt || after < before)
        throw new ModuleError('unavailable', 'Invalid presentation clock sample.');
      const roundTrip = Math.max(0, after - before - (result.sentAt - result.receivedAt));
      const sample = { offset: ((result.receivedAt - before) + (result.sentAt - after)) / 2,
        uncertainty: roundTrip / 2, roundTrip, sampledAt: after };
      if (!best || sample.roundTrip < best.roundTrip) best = sample;
    }
    Object.assign(this, best);
    return Object.freeze({ ...best });
  }
}

/** Pure transport position, shared by graphics and the native mixer. */
export function presentationPosition(row, now, restart = 0) {
  return Math.min(row.definition.duration, Math.max(0, (restart ? 0 : row.position) +
    (row.state === 'playing' ? Math.max(0, now - row.startsAt - restart) : 0)));
}

class Playback {
  constructor(owner, row, continuing) {
    this.owner = owner; this.row = row; this.closed = false; this.sources = []; this.objects = []; this.sounds = [];
    this.content = JSON.stringify([row.definition.objects, row.definition.sounds]);
    const late = owner.clock.now() > row.startsAt + 250;
    this.skipped = continuing?.skipped ?? (late && row.lateJoin === 'skip');
    this.restart = continuing?.restart ?? (late && row.lateJoin === 'restart' ? owner.clock.now() - row.startsAt : 0);
    this.prepare().catch(error => { if (!this.closed) { owner.report(error); this.fail(); } });
  }
  async prepare() {
    const { row, owner } = this;
    if (this.skipped) return;
    const pending = [], tracks = [];
    try {
      this.layer = owner.renderer.addLayer({ id: `p-${row.id}`, position: 'aboveTokens', visible: false });
      if (row.projection) owner.project(this.layer, row.projection.mask);
      for (const item of row.definition.objects ?? []) {
        let object;
        const options = { ...item.options, visible: false };
        if (item.source) {
          const { path, ...spec } = item.source;
          const source = owner.renderer.load({ type: item.kind === 'video' ? 'video' : item.kind === 'animatedSprite' ? 'atlas' : 'image', ...spec });
          this.sources.push(source); pending.push(source.ready);
          object = this.layer[{ sprite: 'addSprite', video: 'addVideo', animatedSprite: 'addAnimatedSprite' }[item.kind]]({ ...options, source });
          pending.push(object.ready);
        } else object = item.kind === 'text' ? this.layer.addText(options) : this.layer.draw({ shape: item.kind, ...options });
        if (item.mask !== undefined) object.setMask(item.mask);
        if (item.filters !== undefined) object.setFilters(item.filters);
        if (item.keyframes) {
          const start = item.at ?? 0;
          const keyframes = item.keyframes.map(frame => ({ ...frame, at: frame.at + start }));
          if (start) keyframes.unshift({ ...item.keyframes[0], at: 0 });
          tracks.push({ target: object, keyframes });
        }
        this.objects.push({ item, object });
      }
      if (tracks.length) this.timeline = owner.renderer.timeline({ tracks });
      for (const [index, item] of (row.definition.sounds ?? []).entries()) {
        const sound = owner.sound(`${owner.module}:${row.id}:${index}`, { src: item.src, channel: item.channel, gain: item.gain, loop: item.loop ?? false });
        this.sounds.push({ item, sound }); pending.push(sound.ready);
      }
      let timer;
      try {
        await Promise.race([Promise.all(pending), new Promise((_, reject) => { timer = owner.schedule(() => reject(new ModuleError('unavailable', 'Presentation preparation timed out.')), 15000); })]);
      } finally { owner.cancel(timer); }
      if (this.closed) return;
      this.prepared = true;
      await this.acknowledge(true);
      this.frame();
    } catch (error) {
      await this.acknowledge(false);
      throw error;
    }
  }
  async acknowledge(ready) {
    if (this.acknowledged || !this.row.canAcknowledge || this.closed || this.owner.clock.now() >= this.row.prepareUntil) return;
    try { await this.owner.send({ action: 'ready', id: this.row.id, ready, requestId: this.owner.uuid() }); this.acknowledged = true; }
    // Another tab of this participant may have acknowledged the same preparation.
    catch (error) { if (error?.code === 'conflict') this.acknowledged = true; else if (!ignoreStale(error) && !this.closed) this.owner.report(error); }
  }
  fail() { this.failed = true; this.dispose(); }
  update(row) {
    if (row.projection?.key !== this.row.projection?.key && this.layer) this.owner.project(this.layer, row.projection?.mask ?? null);
    if (this.row.revision !== row.revision) this.restart = 0;
    this.row = row;
  }
  frame() {
    if (this.closed || !this.prepared || this.skipped) return;
    const { owner, row } = this, now = owner.clock.now();
    if (row.state === 'cancelled' || row.state === 'finished' || row.onUnready === 'cancel' && now >= row.prepareUntil && !row.prepared) {
      this.waitingForDecision = row.state === 'playing' && !row.prepared;
      this.dispose(); return;
    }
    const position = presentationPosition(row, now, this.restart), started = now >= row.startsAt;
    if (position >= row.definition.duration) { this.dispose(); return; }
    const hidden = globalThis.document?.hidden === true;
    this.layer.update({ visible: started && !hidden });
    const playing = started && row.state === 'playing' && !hidden;
    for (const entry of this.objects) {
      const { item, object } = entry, at = item.at ?? 0, until = item.until ?? row.definition.duration;
      const visible = started && !hidden && position >= at && position < until && item.options.visible !== false;
      object.update({ visible });
      const elapsed = Math.max(0, position - at);
      if (object.play) {
        if (playing && visible) {
          const target = item.options.loop && object.duration ? elapsed % object.duration : Math.min(elapsed, object.duration || elapsed);
          if (!entry.playing || Math.abs(object.position - target) > 250) object.seek(target);
          if (!entry.playing) { entry.playing = true; Promise.resolve(object.play()).catch(error => { if (!this.closed) { owner.report(error); this.fail(); } }); }
        } else if (entry.playing) { entry.playing = false; object.pause(); }
      }
    }
    if (this.timeline && !hidden) this.timeline.seek(owner.calm() ? this.timeline.duration : Math.min(position, this.timeline.duration));
    for (const { item, sound } of this.sounds) {
      const at = item.at ?? 0, until = item.until ?? row.definition.duration;
      sound.update({ playing: playing && position >= at && position < until, offset: Math.max(0, position - at) / 1000 });
    }
  }
  dispose() {
    if (this.closed) return;
    this.closed = true;
    for (const { sound } of this.sounds) sound.remove();
    this.timeline?.cancel();
    try { this.layer?.remove(); } catch (error) { if (!ignoreStale(error)) this.owner.report(error); }
    for (const source of this.sources) source.release();
  }
  status() {
    return { prepared: !!this.prepared, skipped: !!this.skipped, failed: !!this.failed,
      audioBlocked: this.sounds.some(({ sound }) => sound.status?.blocked),
      audioError: this.sounds.some(({ sound }) => sound.status?.error) };
  }
}

/** One module's shared effects. Scene changes, lost audience and disposal stop local playback. */
export function createPresentations({ store, send, renderer, module, life, scene, report = console.error,
  clock = new PresentationClock(), sound = createPresentationSound, uuid = () => crypto.randomUUID(),
  schedule = (work, delay) => globalThis.setTimeout(work, delay), cancel = id => globalThis.clearTimeout(id),
  calm = () => globalThis.matchMedia?.('(prefers-reduced-motion: reduce)').matches === true,
  project = projectPresentationLayer,
} = {}) {
  const owner = { store, send, renderer, module, life, scene, report, clock, sound, uuid, schedule, cancel, calm, project };
  const playbacks = new Map(), controllers = new Map();
  let ended = false, timer, refreshTimer, syncing, clockSync, started = false, calibrated = false, sampledAt = 0, observed = 0;
  const rows = () => [...(store.presentations?.values() ?? [])].filter(row => row.module === module);
  const receive = values => {
    if (!store.presentations) store.presentations = new Map();
    for (const [id, row] of store.presentations) if (row.module === module) store.presentations.delete(id);
    for (const row of values) store.presentations.set(row.id, clone(row));
    reconcile();
  };
  const matches = row => {
    const current = scene?.();
    return current && (typeof current === 'string' ? current : current.id ?? current.sceneId) === row.definition.sceneId &&
      (typeof current === 'string' ? null : current.levelId ?? null) === (row.definition.levelId ?? null);
  };
  const reconcile = () => {
    if (ended) return;
    if (!started || !calibrated) { if (rows().length) start(); return; }
    const current = new Map(rows().map(row => [row.id, row]));
    for (const [id, playback] of playbacks) if (!current.has(id) || !matches(current.get(id))) { playback.dispose(); playbacks.delete(id); }
    for (const row of current.values()) {
      const controller = controllers.get(row.id);
      if (controller) { controller.row = row; controller.unavailable = false; if (['cancelled', 'finished'].includes(row.state)) controller.done(row.state); }
      if (!matches(row) || ['cancelled', 'finished'].includes(row.state)) { playbacks.get(row.id)?.dispose(); continue; }
      const existing = playbacks.get(row.id);
      const changed = existing && existing.row !== row && (existing.row.definition.levelId !== row.definition.levelId ||
        existing.row.definition.sceneId !== row.definition.sceneId || existing.content !== JSON.stringify([row.definition.objects, row.definition.sounds]));
      if (changed) { existing.dispose(); playbacks.set(row.id, new Playback(owner, row, existing)); }
      else if (existing?.closed && existing.waitingForDecision && row.prepared) playbacks.set(row.id, new Playback(owner, row));
      else if (existing) existing.update(row);
      else playbacks.set(row.id, new Playback(owner, row));
    }
    for (const [id, controller] of controllers) if (!current.has(id)) { controller.unavailable = true; controller.done('unavailable'); }
  };
  const tick = () => {
    if (ended) return;
    reconcile();
    for (const playback of playbacks.values()) {
      try { playback.frame(); }
      catch (error) { if (!ignoreStale(error)) report(error); playback.dispose(); playbacks.delete(playback.row.id); }
    }
    for (const controller of controllers.values()) if (controller.row.state === 'playing' && presentationPosition(controller.row, clock.now()) >= controller.row.definition.duration) controller.done('finished');
    const active = [...playbacks.values()].some(playback => !playback.closed);
    if (active && clock.local() - sampledAt > 30000) { sampledAt = clock.local(); void negotiate().catch(report); }
    timer = schedule(tick, active && globalThis.document?.hidden !== true ? 25 : 1000);
  };
  const refresh = async () => {
    if (ended || syncing) return;
    syncing = true;
    const before = observed;
    try { const values = await send({ action: 'list' }); if (!ended && observed === before) receive(values); }
    catch (error) { if (!ended && !ignoreStale(error)) report(error); }
    finally { syncing = false; if (!ended) refreshTimer = schedule(refresh, rows().some(row => ['playing', 'paused'].includes(row.state)) ? 2000 : 30000); }
  };
  const negotiate = () => {
    life.check();
    if (!clockSync) clockSync = clock.negotiate(send).then(result => { calibrated = true; sampledAt = clock.local(); return result; }).finally(() => { clockSync = null; });
    return clockSync;
  };
  const start = () => {
    if (started || ended) return;
    started = true;
    if (calibrated) { tick(); void refresh(); return; }
    void negotiate().then(() => { if (!ended) { calibrated = true; sampledAt = clock.local(); tick(); void refresh(); } }).catch(error => {
      if (!ended) { report(error); started = false; timer = schedule(start, 2000); }
    });
  };
  const stop = store.read(() => { observed++; reconcile(); });
  const reconnect = () => { if (started || rows().length) { void negotiate().catch(report); cancel(refreshTimer); void refresh(); } };
  const visibility = () => { if (started && calibrated) { cancel(timer); tick(); } };
  globalThis.window?.addEventListener('gravewright:connected', reconnect);
  globalThis.window?.addEventListener('gravewright:module-scene', visibility);
  globalThis.document?.addEventListener('visibilitychange', visibility);
  life.link(() => {
    ended = true; stop(); cancel(timer); cancel(refreshTimer);
    globalThis.window?.removeEventListener('gravewright:connected', reconnect);
    globalThis.window?.removeEventListener('gravewright:module-scene', visibility);
    globalThis.document?.removeEventListener('visibilitychange', visibility);
    for (const playback of playbacks.values()) playback.dispose();
    for (const controller of controllers.values()) controller.done('disposed');
    playbacks.clear(); controllers.clear();
  });
  // Unused modules create no timers or requests. Existing/reconnecting effects start
  // only after calibration; unknown latency must not start effects early.
  if (rows().length) start();
  return Object.freeze({
    clock: negotiate,
    presentations() { life.check(); return rows().map(row => ({ ...clone(row), local: playbacks.get(row.id)?.status() ?? null })); },
    async play(definition, options = {}) {
      life.check();
      if (!options || typeof options !== 'object' || Array.isArray(options)) throw new ModuleError('invalid_data');
      const { requestId = uuid(), ...policy } = options;
      if (!calibrated) await negotiate();
      let row = await send({ action: 'play', definition: clone(definition), options: policy, requestId });
      life.check();
      const known = store.presentations?.get(row.id);
      if (known && known.revision >= row.revision) row = known;
      let controller = controllers.get(row.id);
      if (controller) return controller.handle;
      let done;
      const finished = new Promise(resolve => { done = resolve; });
      controller = { row, done };
      const change = async (action, options = {}) => {
        life.check();
        if (!options || Object.keys(options).some(key => !['requestId', 'expectedRevision'].includes(key))) throw new ModuleError('invalid_data');
        const saved = await send({ action, id: row.id, expectedRevision: options.expectedRevision ?? controller.row.revision, requestId: options.requestId ?? uuid() });
        life.check(); observed++;
        const known = store.presentations?.get(saved.id);
        // Receipts describe the original commit. A newer authorized projection,
        // or explicit removal from that projection, must win for local playback.
        if (known || !controller.unavailable) {
          const current = known && known.revision >= saved.revision ? known : saved;
          controller.row = current;
          store.presentations ??= new Map(); store.presentations.set(current.id, clone(current)); reconcile();
        }
        return clone(saved);
      };
      controller.handle = Object.freeze({ id: row.id, get state() { return controller.unavailable ? 'unavailable' : controller.row.state; }, get revision() { return controller.row.revision; }, get local() { return playbacks.get(row.id)?.status() ?? null; }, finished,
        pause: options => change('pause', options), resume: options => change('resume', options), cancel: options => change('cancel', options) });
      controllers.set(row.id, controller); observed++;
      store.presentations ??= new Map(); store.presentations.set(row.id, clone(row)); start(); reconcile();
      return controller.handle;
    },
  });
}
