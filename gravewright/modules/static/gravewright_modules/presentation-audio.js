// An internal input to the existing native mixer. Modules receive no Audio elements.
const rows = new Map(), listeners = new Set();
const changed = () => { for (const listener of listeners) listener(); };
export const presentationAudio = () => [...rows.values()];
export function onPresentationAudio(listener) { listeners.add(listener); return () => listeners.delete(listener); }
export function createPresentationSound(id, specification) {
  if (rows.has(id)) throw new Error('Duplicate presentation sound.');
  let resolve, reject, ended = false;
  const ready = new Promise((yes, no) => { resolve = yes; reject = no; });
  ready.catch(() => {});
  const status = { ready: false, blocked: false, error: false };
  const row = { id, ...specification, offset: 0, playing: false,
    loaded: () => { status.ready = true; resolve(); },
    failed: () => { status.error = true; reject(new Error('Presentation audio could not be decoded.')); },
    blocked: () => { status.blocked = true; }, started: () => { status.blocked = false; } };
  rows.set(id, row); changed();
  return Object.freeze({ ready, get status() { return Object.freeze({ ...status }); },
    update(value) { if (ended) return; Object.assign(row, value); changed(); },
    remove() { if (ended) return; ended = true; rows.delete(id); reject(new Error('Presentation audio was disposed.')); changed(); },
  });
}
