/**
 * Prepared artwork for the death marker, shared by the board and the combat tracker.
 *
 * Project icons are flat black or white silhouettes; they are painted ivory with a
 * dark outline so they read over light and dark tokens. Campaign images keep their
 * own colors. Each address is prepared once and an image that cannot be read, such
 * as a deleted asset, falls back to the default skull.
 */
const SIZE = 256, INSET = 14, OUTLINE = 7;
const FALLBACK = '/static/gravewright_web/vendor/rpg-icons/game-icons/sbed/death-skull.svg';
const prepared = new Map();

const isIcon = url => url.startsWith('/static/') || new URL(url, location.href).pathname.endsWith('.svg');

async function loadImage(url) {
  const response = await fetch(url, { credentials: 'same-origin' });
  if (!response.ok) throw new Error('Death marker image unavailable.');
  let blob = await response.blob();
  if (isIcon(url)) {
    // Some browsers refuse to rasterize an SVG without its own pixel size.
    const svg = new DOMParser().parseFromString(await blob.text(), 'image/svg+xml').documentElement;
    const [, , width, height] = (svg.getAttribute('viewBox') || `0 0 ${SIZE} ${SIZE}`).trim().split(/[\s,]+/).map(Number);
    svg.setAttribute('width', width / Math.max(width, height) * SIZE);
    svg.setAttribute('height', height / Math.max(width, height) * SIZE);
    blob = new Blob([new XMLSerializer().serializeToString(svg)], { type: 'image/svg+xml' });
  }
  const address = URL.createObjectURL(blob);
  try {
    const image = new Image();
    image.src = address;
    await image.decode();
    return image;
  } finally { URL.revokeObjectURL(address); }
}

function layer(draw) {
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = SIZE;
  draw(canvas.getContext('2d'));
  return canvas;
}

function paint(image, recolor) {
  const space = SIZE - 2 * INSET, ratio = space / Math.max(image.naturalWidth, image.naturalHeight);
  const width = image.naturalWidth * ratio, height = image.naturalHeight * ratio;
  const shape = color => layer(context => {
    context.drawImage(image, (SIZE - width) / 2, (SIZE - height) / 2, width, height);
    if (!color) return;
    context.globalCompositeOperation = 'source-in';
    context.fillStyle = color;
    context.fillRect(0, 0, SIZE, SIZE);
  });
  const outline = shape('#14100c'), face = shape(recolor ? '#fbf4e4' : '');
  return layer(context => {
    for (let step = 0; step < 16; step++) {
      const angle = step / 16 * Math.PI * 2;
      context.drawImage(outline, Math.cos(angle) * OUTLINE, Math.sin(angle) * OUTLINE);
    }
    context.drawImage(face, 0, 0);
  });
}

function prepare(url) {
  let entry = prepared.get(url);
  if (!entry) {
    entry = {};
    entry.ready = loadImage(url).then(image => paint(image, isIcon(url)))
      .catch(() => { if (url === FALLBACK) throw new Error('Death marker image unavailable.'); return prepare(FALLBACK).ready; })
      .then(canvas => (entry.canvas = canvas));
    entry.ready.catch(() => prepared.delete(url));
    prepared.set(url, entry);
  }
  return entry;
}

/** The board's canvas once ready; ``changed`` runs when a pending one arrives. */
export function markerArt(marker, changed) {
  const entry = prepare(marker.iconUrl);
  if (entry.canvas) return { art: entry.canvas, ready: true };
  entry.ready.then(changed, () => {});
  return { ready: false };
}

/** An ``<img>`` for lists, filled as soon as its artwork is ready. */
export function markerImage(marker, ownerDocument = document) {
  const image = ownerDocument.createElement('img');
  void prepare(marker?.iconUrl || FALLBACK).ready.then(canvas => { image.src = canvas.toDataURL(); }, () => {});
  return image;
}

/** Authored labels are shown as written; the default one follows the reader's language. */
export const markerLabel = (marker, t) => marker?.label || t('Dead');
