import { FRONTEND_CONTRACT } from './frontend-contract.js';
import { ModuleError } from './lifetime.js';

const limits = FRONTEND_CONTRACT.modules.limits;
const invalid = () => { throw new ModuleError('invalid_data', 'Invalid renderer media source.'); };
const plain = value => !!value && typeof value === 'object' && !Array.isArray(value);
const closeVideo = video => { video.pause(); video.removeAttribute('src'); video.load(); };

function waitFor(element, event, signal) {
  return new Promise((resolve, reject) => {
    const done = error => {
      element.removeEventListener(event, loaded); element.removeEventListener('error', failed);
      signal.removeEventListener('abort', aborted);
      error ? reject(error) : resolve();
    };
    const loaded = () => done(), failed = () => done(new ModuleError('unavailable', 'The media could not be decoded.'));
    const aborted = () => done(new ModuleError('cancelled'));
    element.addEventListener(event, loaded, { once: true }); element.addEventListener('error', failed, { once: true });
    signal.addEventListener('abort', aborted, { once: true });
    if (signal.aborted) aborted();
  });
}

async function boundedBlob(response, signal) {
  if (!response.ok) throw new ModuleError(response.status === 404 ? 'not_found' : 'unavailable');
  if (Number(response.headers.get('content-length')) > limits.renderMediaBytes) {
    await response.body?.cancel(); throw new ModuleError('limit');
  }
  const reader = response.body?.getReader();
  if (!reader) throw new ModuleError('unavailable');
  const chunks = []; let size = 0;
  try {
    while (true) {
      signal.throwIfAborted();
      const { done, value } = await reader.read();
      if (done) break;
      size += value.byteLength;
      if (size > limits.renderMediaBytes) throw new ModuleError('limit');
      chunks.push(value);
    }
    return new Blob(chunks, { type: response.headers.get('content-type')?.split(';')[0] ?? '' });
  } finally { await reader.cancel().catch(() => {}); reader.releaseLock(); }
}

/** Authenticated bytes, shared between references; no source/decoder escapes to packages. */
export async function decodeMedia(url, type, signal) {
  const response = await fetch(url, { signal, credentials: 'same-origin', redirect: 'error' });
  if (!response.ok) { await response.body?.cancel(); throw new ModuleError(response.status === 404 ? 'not_found' : 'unavailable'); }
  const mime = response.headers.get('content-type')?.split(';')[0]?.toLowerCase();
  const allowed = type === 'video' ? ['video/mp4', 'video/webm', 'video/ogg'] : ['image/png', 'image/jpeg', 'image/webp', 'image/avif', 'image/gif'];
  if (!allowed.includes(mime)) { await response.body?.cancel(); invalid(); }
  const blob = await boundedBlob(response, signal), address = URL.createObjectURL(blob);
  let element;
  try {
    element = document.createElement(type === 'video' ? 'video' : 'img');
    if (type === 'video') { element.muted = true; element.defaultMuted = true; element.playsInline = true; element.preload = 'auto'; }
    const ready = waitFor(element, type === 'video' ? 'loadeddata' : 'load', signal);
    element.src = address;
    await ready;
    const width = type === 'video' ? element.videoWidth : element.naturalWidth;
    const height = type === 'video' ? element.videoHeight : element.naturalHeight;
    const duration = type === 'video' ? element.duration * 1000 : 0;
    if (!width || !height || width > 4096 || height > 4096 || width * height > limits.renderMediaPixels ||
        !Number.isFinite(duration) || duration > 600000) throw new ModuleError('limit');
    signal.throwIfAborted();
    if (type === 'video') closeVideo(element);
    return { address, image: type === 'video' ? null : element, width, height, duration, bytes: blob.size,
      dispose() { URL.revokeObjectURL(address); if (type !== 'video') element.removeAttribute('src'); } };
  } catch (error) {
    if (type === 'video' && element) closeVideo(element);
    URL.revokeObjectURL(address);
    throw error;
  }
}

function specification(given) {
  if (!plain(given) || Object.keys(given).some(key => !['type', 'url', 'frames', 'clips', 'fps'].includes(key))) invalid();
  const { type, url } = given;
  if (!['image', 'video', 'atlas'].includes(type) || typeof url !== 'string') invalid();
  let source;
  try { source = new URL(url, location.href); } catch { invalid(); }
  if (!['https:', 'http:'].includes(source.protocol) || source.origin !== location.origin || source.username || source.password) invalid();
  if (type !== 'atlas') {
    if (['frames', 'clips', 'fps'].some(key => key in given)) invalid();
    return { type, url: source.href };
  }
  const { frames, clips = {}, fps = 24 } = given;
  if (!Array.isArray(frames) || !frames.length || !plain(clips) || !Number.isFinite(fps) || fps < 1 || fps > 60) invalid();
  if (frames.length > limits.renderAtlasFrames || Object.keys(clips).length > 32) throw new ModuleError('limit');
  const clean = Array.from(frames, frame => {
    if (!plain(frame) || Object.keys(frame).length !== 4 || !['x', 'y', 'width', 'height'].every(key => Object.hasOwn(frame, key) && Number.isInteger(frame[key]))) invalid();
    if (frame.x < 0 || frame.y < 0 || frame.width < 1 || frame.height < 1 || frame.x + frame.width > 4096 || frame.y + frame.height > 4096) invalid();
    return Object.freeze({ ...frame });
  });
  const names = {};
  for (const [name, indices] of Object.entries(clips)) {
    if (!/^[a-zA-Z0-9_-]{1,40}$/.test(name) || ['__proto__', 'prototype', 'constructor'].includes(name) || !Array.isArray(indices) ||
        !indices.length || indices.length > limits.renderAtlasFrames || !Array.from(indices).every(index => Number.isInteger(index) && index >= 0 && index < frames.length)) invalid();
    names[name] = Object.freeze([...indices]);
  }
  return { type, url: source.href, fps, frames: Object.freeze(clean), clips: Object.freeze(names) };
}

export class RenderMedia {
  constructor(loader = decodeMedia) { this.loader = loader; }
  pool = new Map();
  records = new Set();
  handles = new WeakMap();
  pixels = 0;
  reserve(pixels) {
    if (this.pixels + pixels > limits.renderMediaTotalPixels) throw new ModuleError('limit');
    this.pixels += pixels;
    let released = false;
    return () => { if (!released) { released = true; this.pixels -= pixels; } };
  }
  load(module, given) {
    const spec = specification(given);
    if ([...this.records].filter(record => record.module === module).length >= limits.renderMedia || this.records.size >= limits.renderTotalMedia)
      throw new ModuleError('limit');
    const key = `${spec.type === 'video' ? 'video' : 'image'}:${spec.url}`;
    let entry = this.pool.get(key);
    if (!entry) {
      const controller = new AbortController();
      entry = { key, controller, references: 0 };
      this.pool.set(key, entry);
      const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(15000)]);
      entry.ready = Promise.resolve().then(() => this.loader(spec.url, spec.type === 'video' ? 'video' : 'image', signal)).then(data => {
        if (signal.aborted || !entry.references) { data.dispose(); throw new ModuleError('cancelled'); }
        const pixels = data.width * data.height;
        if (this.pixels + pixels > limits.renderMediaTotalPixels) { data.dispose(); throw new ModuleError('limit'); }
        entry.data = data; entry.pixels = pixels; this.pixels += pixels;
        return data;
      }).catch(error => { throw error instanceof ModuleError ? error : new ModuleError(signal.aborted ? 'cancelled' : 'unavailable'); });
    }
    entry.references++;
    const record = { module, spec, entry, owner: this, references: 1, released: false };
    this.records.add(record);
    record.ready = entry.ready.then(data => {
      if (record.released && record.references === 0) throw new ModuleError('stale_context');
      if (spec.type === 'atlas' && spec.frames.some(frame => frame.x + frame.width > data.width || frame.y + frame.height > data.height)) invalid();
      return record.metadata = Object.freeze({ type: spec.type, width: data.width, height: data.height, duration: data.duration,
        bytes: data.bytes, frames: spec.frames?.length ?? 1, clips: Object.freeze(Object.keys(spec.clips ?? {})) });
    });
    // Callers may await ready later. Observe failures without suppressing that rejection.
    record.ready.catch(() => {});
    const release = () => { if (!record.released) { record.released = true; unlink(); this.drop(record); } };
    const unlink = module.life.link(release);
    const handle = Object.freeze({ ready: record.ready, get metadata() { return record.metadata ?? null; }, release });
    this.handles.set(handle, record);
    return handle;
  }
  retain(module, handle, type) {
    const record = this.handles.get(handle);
    if (!record || record.module !== module || record.released || record.spec.type !== type) invalid();
    record.references++;
    return { record, release: () => this.drop(record) };
  }
  drop(record) {
    if (--record.references) return;
    this.records.delete(record);
    const entry = record.entry;
    if (--entry.references) return;
    this.pool.delete(entry.key); entry.controller.abort();
    if (entry.data) { this.pixels -= entry.pixels; entry.data.dispose(); }
  }
}

/** One silent video/atlas playback. Native audio remains the table mixer’s responsibility. */
export class MediaPlayback {
  constructor(resource, options, changed, calm) {
    this.resource = resource; this.changed = changed; this.calm = calm;
    this.clip = options.clip; this.loop = options.loop ?? false;
    if (typeof this.loop !== 'boolean' || (this.clip !== undefined && typeof this.clip !== 'string')) invalid();
    this.ready = resource.ready.then(async () => {
      if (this.closed) throw new ModuleError('stale_context');
      const { spec, entry } = resource, data = entry.data;
      const pixels = spec.type === 'atlas' ? Math.max(...spec.frames.map(frame => frame.width * frame.height)) : data.width * data.height;
      this.releasePixels = resource.owner.reserve(pixels);
      this.canvas = document.createElement('canvas');
      if (spec.type === 'video') {
        if (this.clip !== undefined) invalid();
        this.video = document.createElement('video');
        Object.assign(this.video, { muted: true, defaultMuted: true, playsInline: true, preload: 'auto', loop: this.loop });
        const ready = waitFor(this.video, 'loadeddata', AbortSignal.any([this.abort.signal, AbortSignal.timeout(15000)]));
        this.video.src = data.address;
        await ready;
        this.canvas.width = data.width; this.canvas.height = data.height;
        this.duration = data.duration;
        this.video.addEventListener('seeked', this.draw);
      } else if (spec.type === 'atlas') {
        this.indices = this.clip === undefined ? spec.frames.map((_, index) => index) : spec.clips[this.clip];
        if (!this.indices) invalid();
        this.duration = this.indices.length / spec.fps * 1000;
      } else {
        this.canvas.width = data.width; this.canvas.height = data.height;
      }
      this.draw();
    });
    this.ready.catch(() => {});
  }
  abort = new AbortController();
  elapsed = 0;
  duration = 0;
  paused = true;
  visible = true;
  closed = false;
  check() { if (this.closed) throw new ModuleError('stale_context'); }
  draw = () => {
    if (this.closed || !this.canvas) return;
    const { spec, entry } = this.resource;
    if (this.video) {
      if (this.video.readyState < 2) return;
      this.canvas.getContext('2d').drawImage(this.video, 0, 0);
    } else if (spec.type === 'atlas') {
      const index = Math.min(this.indices.length - 1, Math.floor(this.elapsed / 1000 * spec.fps));
      if (index === this.drawn) return;
      this.drawn = index;
      const frame = spec.frames[this.indices[index]];
      this.canvas.width = frame.width; this.canvas.height = frame.height;
      this.canvas.getContext('2d').drawImage(entry.data.image, frame.x, frame.y, frame.width, frame.height, 0, 0, frame.width, frame.height);
    } else {
      this.canvas.getContext('2d').drawImage(entry.data.image, 0, 0);
    }
    this.changed(this.canvas);
  };
  async play() {
    this.check(); await this.ready; this.check();
    this.paused = false;
    await this.visibility(this.visible);
  }
  pause() { this.check(); this.paused = true; this.video?.pause(); }
  async seek(time) {
    this.check(); await this.ready; this.check();
    if (!Number.isFinite(time) || time < 0 || time > this.duration) invalid();
    this.elapsed = time;
    if (this.video) this.video.currentTime = time / 1000;
    else this.draw();
  }
  async visibility(visible) {
    this.visible = visible;
    if (!this.video) return;
    if (this.closed || this.paused || !visible || this.calm()) this.video.pause();
    else {
      try { await this.video.play(); } catch { this.paused = true; throw new ModuleError('unavailable', 'Video playback is unavailable.'); }
    }
  }
  advance(ms) {
    if (this.closed || this.paused || !this.visible || this.calm() || !this.canvas) return;
    if (this.video) {
      this.elapsed = this.video.currentTime * 1000;
      if (this.video.ended) this.paused = true;
    } else {
      this.elapsed += ms;
      if (this.elapsed >= this.duration) {
        if (this.loop) this.elapsed %= this.duration;
        else { this.elapsed = this.duration; this.paused = true; }
      }
    }
    this.draw();
  }
  close() {
    if (this.closed) return;
    this.closed = true; this.abort.abort();
    if (this.video) { this.video.removeEventListener('seeked', this.draw); closeVideo(this.video); }
    if (this.canvas) { this.canvas.width = 1; this.canvas.height = 1; }
    this.releasePixels?.();
  }
}
