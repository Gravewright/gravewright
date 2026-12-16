import test from 'node:test';
import assert from 'node:assert/strict';
import { createSoundPlayer, createDoorSoundTracker, createRollSoundTracker } from './sound-effects.js';

function fixture(playError) {
  const audio = [], timers = new Map(), errors = [];
  let nextTimer = 0;
  const player = createSoundPlayer({
    createAudio(url) {
      const row = { url, paused: false, loaded: false, removed: false,
        play: () => playError ? Promise.reject(playError) : Promise.resolve(), pause() { this.paused = true; },
        removeAttribute(name) { assert.equal(name, 'src'); this.removed = true; },
        load() { this.loaded = true; } };
      audio.push(row); return row;
    },
    schedule(fn, ms) { assert.equal(ms, 2000); timers.set(++nextTimer, fn); return nextTimer; },
    cancel(id) { timers.delete(id); }, report(error) { errors.push(error); },
  });
  const configure = (overrides = {}) => player.configure({ enabled: true, volume: 0.8, sfx: 0.5, ...overrides });
  return { player, audio, timers, errors, configure };
}

test('effects obey device enable, master and Effects volume, including live mute', () => {
  const f = fixture();
  f.player.play('dice-roll'); assert.equal(f.audio.length, 0);
  f.configure(); f.player.play('dice-roll');
  assert.match(f.audio[0].url, /\/sounds\/dice-roll\.mp3$/);
  assert.equal(f.audio[0].volume, 0.4);
  f.configure({ volume: 0.5 }); assert.equal(f.audio[0].volume, 0.25);
  f.configure({ enabled: false });
  assert.equal(f.audio[0].paused && f.audio[0].removed && f.audio[0].loaded, true);
  assert.equal(f.timers.size, 0);
  f.configure({ sfx: 0 }); f.player.play('door-open'); assert.equal(f.audio.length, 1);
});

test('effects release on completion, cap overlaps and expire after two seconds', () => {
  const f = fixture(); f.configure();
  for (let i = 0; i < 7; i++) f.player.play('door-locked');
  assert.equal(f.audio[0].paused, true); assert.equal(f.timers.size, 6);
  f.audio[1].onended(); assert.equal(f.timers.size, 5);
  for (const expire of [...f.timers.values()]) expire();
  assert.equal(f.timers.size, 0);
  assert.ok(f.audio.every(a => a.paused && a.removed && a.loaded));
  f.player.play('constructor'); assert.equal(f.audio.length, 7);
  f.player.dispose(); f.player.play('dice-roll'); assert.equal(f.audio.length, 7);
});

test('autoplay rejection is dropped and actual media failures are reported', async () => {
  const denied = new Error('autoplay'); denied.name = 'NotAllowedError';
  const f = fixture(denied); f.configure();
  f.player.play('dice-roll'); await Promise.resolve(); await Promise.resolve();
  assert.equal(f.audio.at(-1).paused, true); assert.equal(f.errors.length, 0);
  assert.equal(f.timers.size, 0); f.player.dispose();
  const broken = fixture(); broken.configure(); broken.player.play('dice-roll');
  broken.audio[0].error = new Error('decode'); broken.audio[0].onerror();
  assert.equal(broken.errors.length, 1); assert.equal(broken.timers.size, 0);
});

const door = (id, state) => ({ id, kind: 'door', door_state: state });
test('only confirmed open/close transitions of existing doors emit feedback', () => {
  const tracker = createDoorSoundTracker([door('a', 'closed')]);
  assert.deepEqual(tracker.update([door('a', 'open')]), ['door-open']);
  assert.deepEqual(tracker.update([door('a', 'open')]), []);
  assert.deepEqual(tracker.update([door('a', 'locked')]), ['door-close']);
  assert.deepEqual(tracker.update([door('a', 'closed')]), []);
  assert.deepEqual(tracker.update([door('a', 'locked')]), []);
});

test('new/revealed doors, removals and reconnect projections are silent', () => {
  const tracker = createDoorSoundTracker();
  assert.deepEqual(tracker.update([door('hidden-before', 'open')]), []);
  assert.deepEqual(tracker.update([]), []);
  assert.deepEqual(tracker.update([door('hidden-before', 'closed')]), []);
  tracker.reset();
  assert.deepEqual(tracker.update([door('hidden-before', 'open')]), []);
  assert.deepEqual(tracker.update([door('hidden-before', 'closed')]), ['door-close']);
});

test('a roll sounds once across ack/broadcast delivery; history and stale retries stay silent', () => {
  const check = createRollSoundTracker(), now = 100000;
  const roll = { id: '1', roll: { expression: '1d20' }, at: now };
  assert.equal(check(roll, true, now), true);
  assert.equal(check(roll, true, now), false);
  assert.equal(check({ ...roll, id: '2' }, false, now), false);
  assert.equal(check({ ...roll, id: '2' }, true, now), false);
  assert.equal(check({ ...roll, id: '3', at: 0 }, true, now), false);
  assert.equal(check({ ...roll, id: '4', deleted: true }, true, now), false);
  assert.equal(check({ ...roll, id: '5', roll: null }, true, now), false);
});
