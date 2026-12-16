// Short, installation-local feedback sounds share the table's device mixer.
const SOUND_FILES = Object.freeze({
  'dice-roll': 'dice-roll.mp3',
  'door-open': 'door-open.mp3',
  'door-close': 'door-close.mp3',
  'door-locked': 'door-locked.mp3',
});
const clamp = value => Number.isFinite(value) ? Math.max(0, Math.min(1, value)) : 0;

export function createSoundPlayer({
  createAudio = url => new Audio(url),
  schedule = setTimeout, cancel = clearTimeout,
  report = error => console.warn('Table sound playback failed:', error),
} = {}) {
  const active = new Set();
  let enabled = false, gain = 1, disposed = false;
  function release(row) {
    if (!active.delete(row)) return;
    cancel(row.timer);
    row.audio.onended = row.audio.onerror = null;
    row.audio.pause();
    row.audio.removeAttribute('src');
    row.audio.load();
  }
  function stop() { for (const row of active) release(row); }
  return {
    configure({ enabled: nextEnabled, volume, sfx }) {
      enabled = Boolean(nextEnabled);
      gain = clamp(volume) * clamp(sfx);
      if (!enabled || !gain) stop();
      else for (const row of active) row.audio.volume = gain;
    },
    play(name) {
      if (disposed || !enabled || !gain || !Object.hasOwn(SOUND_FILES, name)) return;
      // Bound overlaps, including repeated clicks and batches of live rolls.
      if (active.size >= 6) release(active.values().next().value);
      const audio = createAudio(new URL(`./sounds/${SOUND_FILES[name]}`, import.meta.url).href);
      const row = { audio, timer: null };
      active.add(row);
      audio.volume = gain;
      audio.loop = false;
      audio.onended = () => release(row);
      audio.onerror = () => { report(audio.error); release(row); };
      // Never queue a stale effect behind loading or the browser's autoplay gate.
      row.timer = schedule(() => release(row), 2000);
      try {
        Promise.resolve(audio.play()).catch(error => {
          if (!active.has(row)) return;
          if (!['NotAllowedError', 'AbortError'].includes(error?.name)) report(error);
          release(row);
        });
      } catch (error) { report(error); release(row); }
    },
    dispose() { disposed = true; stop(); },
  };
}

let player;
function tablePlayer() {
  if (!player) {
    player = createSoundPlayer();
    const dispose = () => player.dispose();
    window.addEventListener('pagehide', dispose, { once: true });
    window.addEventListener('gravewright:access-revoked', dispose, { once: true });
  }
  return player;
}
export const configureTableSounds = settings => tablePlayer().configure(settings);
export const playTableSound = name => tablePlayer().play(name);

// Baselines are silent: loading, reconnecting and newly revealed doors must not
// disclose past actions. Only transitions of already visible doors make sounds.
export function createDoorSoundTracker(initial = []) {
  let states = new Map(initial.filter(w => w.kind === 'door').map(w => [w.id, w.door_state]));
  return {
    reset() { states = null; },
    update(walls) {
      const next = new Map(walls.filter(w => w.kind === 'door').map(w => [w.id, w.door_state]));
      const sounds = new Set();
      for (const [id, state] of next) {
        const previous = states?.get(id);
        if (!previous || previous === state) continue;
        if (state === 'open') sounds.add('door-open');
        else if (previous === 'open') sounds.add('door-close');
      }
      states = next;
      return [...sounds];
    },
  };
}

export function createRollSoundTracker() {
  const seen = new Set();
  return (message, live = false, now = Date.now()) => {
    if (!message?.roll || message.deleted || !message.id) return false;
    const duplicate = seen.has(message.id);
    seen.add(message.id);
    if (seen.size > 1000) seen.delete(seen.values().next().value);
    // Retries can acknowledge a roll long after it happened; do not replay it.
    return live && !duplicate && Number.isFinite(message.at) && Math.abs(now - message.at) <= 10000;
  };
}
