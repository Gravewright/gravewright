import { ModuleError } from './lifetime.js';

const invalid = () => { throw new ModuleError('invalid_data', 'Invalid renderer timeline.'); };
const plain = value => !!value && typeof value === 'object' && !Array.isArray(value);
export const CURVES = Object.freeze({
  linear: t => t, easeIn: t => t * t, easeOut: t => t * (2 - t),
  easeInOut: t => t < .5 ? 2 * t * t : 1 - 2 * (1 - t) ** 2,
  easeInCubic: t => t ** 3, easeOutCubic: t => 1 - (1 - t) ** 3,
  easeInOutCubic: t => t < .5 ? 4 * t ** 3 : 1 - (-2 * t + 2) ** 3 / 2,
  step: t => t < 1 ? 0 : 1,
});

/** Local visual tracks. Seeking never dispatches markers or game commands. */
export class RenderTimeline {
  constructor(renderer, module, definition, properties, limits) {
    if (!plain(definition) || Object.keys(definition).some(key => !['tracks', 'markers'].includes(key))) invalid();
    const { tracks, markers = [] } = definition;
    if (!Array.isArray(tracks) || !tracks.length || !Array.isArray(markers)) invalid();
    if (tracks.length > limits.renderTimelineTracks || markers.length > limits.renderTimelineMarkers)
      throw new ModuleError('limit');
    this.renderer = renderer; this.module = module;
    const claimed = new Map();
    this.tracks = Array.from(tracks, track => {
      if (!plain(track) || Object.keys(track).some(key => !['target', 'keyframes'].includes(key))) invalid();
      const object = renderer.handles.get(track.target), frames = track.keyframes;
      if (!object || object.layer.module !== module || !object.layer.objects.has(object)) invalid();
      if (!Array.isArray(frames) || frames.length < 2) invalid();
      if (frames.length > limits.renderTimelineKeyframes) throw new ModuleError('limit');
      let last = -1;
      const names = new Set();
      const keyframes = Array.from(frames, frame => {
        if (!plain(frame) || !Number.isFinite(frame.at) || frame.at <= last || frame.at < 0 || frame.at > 600000) invalid();
        last = frame.at;
        const easing = frame.easing ?? 'linear';
        if (!Object.hasOwn(CURVES, easing)) invalid();
        const values = {};
        for (const [name, value] of Object.entries(frame)) {
          if (name === 'at' || name === 'easing') continue;
          if (!Object.hasOwn(properties, name)) invalid();
          if (object.target && ['x', 'y'].includes(name)) invalid();
          values[name] = properties[name](value, `timeline: ${name}`);
          names.add(name);
        }
        if (!Object.keys(values).length) invalid();
        return { at: frame.at, ease: CURVES[easing], values };
      });
      if (keyframes[0].at !== 0) invalid();
      const used = claimed.get(object) ?? new Set();
      for (const name of names) {
        if (used.has(name) || !(name in keyframes[0].values)) invalid();
        used.add(name);
      }
      claimed.set(object, used);
      // Each property has its own stops; an omitted value holds until its next stop.
      const channels = [...names].map(name => ({ name, stops: keyframes.filter(frame => name in frame.values) }));
      return { object, names: [...names], channels, duration: last };
    });
    this.duration = Math.max(...this.tracks.map(track => track.duration));
    this.markers = Array.from(markers, marker => {
      if (!plain(marker) || Object.keys(marker).some(key => !['at', 'name'].includes(key)) ||
          !Number.isFinite(marker.at) || marker.at < 0 || marker.at > this.duration ||
          typeof marker.name !== 'string' || !marker.name.length || marker.name.length > 80) invalid();
      return Object.freeze({ at: marker.at, name: marker.name });
    }).sort((a, b) => a.at - b.at);
    renderer.animationRoom(module, this.tracks.length);
    this.finished = new Promise(resolve => { this.resolve = resolve; });
    this.unlink = module.life.link(() => this.end('cancelled'));
  }
  elapsed = 0;
  paused = true;
  ended = false;
  listeners = new Set();
  check() {
    this.module.life.check();
    if (this.ended) throw new ModuleError('stale_context');
  }
  claim() {
    for (const track of this.tracks) this.renderer.settleAnimations(track.object, track.names, this);
  }
  sample(time) {
    for (const { object, channels } of this.tracks) {
      for (const { name, stops } of channels) {
        let left = stops[0], right;
        for (const stop of stops.slice(1)) {
          if (stop.at > time) { right = stop; break; }
          left = stop;
        }
        object.values[name] = right ? left.values[name] + (right.values[name] - left.values[name]) *
          right.ease((time - left.at) / (right.at - left.at)) : left.values[name];
      }
      this.renderer.settle(object);
    }
    this.elapsed = time;
  }
  advance(passed) {
    const before = this.elapsed, time = Math.min(this.duration, before + passed);
    const initial = !this.started && before === 0;
    this.started = true;
    this.sample(time);
    for (const marker of this.markers) if ((marker.at > before || initial && marker.at === 0) && marker.at <= time)
      for (const listener of [...this.listeners]) {
        if (this.ended) break;
        try { listener(marker); } catch (error) { this.module.report(error); }
      }
    if (time === this.duration) this.end('finished');
  }
  end(state) {
    if (this.ended) return;
    this.ended = true;
    this.renderer.timelines.delete(this);
    this.listeners.clear();
    this.unlink?.();
    this.resolve(state);
    this.renderer.sleep();
  }
  handle() {
    const timeline = this;
    return Object.freeze({
      duration: this.duration, finished: this.finished,
      get position() { return timeline.elapsed; },
      play: () => {
        this.check(); this.claim(); this.paused = false; this.sample(this.elapsed);
        if (this.renderer.calm()) this.advance(this.duration - this.elapsed);
        else this.renderer.wake();
      },
      pause: () => { this.check(); this.paused = true; this.renderer.sleep(); },
      seek: time => {
        this.check();
        if (!Number.isFinite(time) || time < 0 || time > this.duration) invalid();
        this.started = true;
        this.claim(); this.sample(time);
      },
      cancel: () => this.end('cancelled'),
      onMarker: listener => {
        this.check(); if (typeof listener !== 'function') invalid();
        if (this.listeners.size >= 32) throw new ModuleError('limit');
        this.listeners.add(listener);
        return Object.freeze({ remove: () => this.listeners.delete(listener) });
      },
    });
  }
}
