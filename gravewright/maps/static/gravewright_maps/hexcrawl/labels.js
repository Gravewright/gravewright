/** Names and markers over the cells of a map; for players, the ones the GM shows on explored cells. */
import { decode, gridOf, heart, middle, outline } from './model.js';

const SVG = 'http://www.w3.org/2000/svg';
export const shape = (tag, attrs = {}, ...children) => {
  const element = document.createElementNS(SVG, tag);
  for (const [name, value] of Object.entries(attrs)) if (value !== undefined) element.setAttribute(name, value);
  element.append(...children);
  return element;
};

/** The marker of one cell: a pin for points of interest, a dot for a name or notes. */
export function placeMark(at, pinned, lines, attrs = {}) {
  const mark = shape('g', { class: 'hex-place', transform: `translate(${at.x},${at.y})`, ...attrs });
  if (pinned) mark.append(shape('path', { class: 'hex-place__pin', d: 'M0 7C-4 1 -6 -1 -6 -5A6 6 0 0 1 6 -5C6 -1 4 1 0 7Z' }), shape('circle', { cy: -5, r: 2 }));
  else mark.append(shape('circle', { class: 'hex-place__note', r: 3 }));
  lines.forEach((line, index) => { const text = shape('text', { y: 20 + index * 14 }); text.textContent = line; mark.append(text); });
  return mark;
}
export function regionLabel(at, size, name, attrs = {}) {
  const label = shape('g', { class: 'hex-region', transform: `translate(${at.x},${at.y - Math.min(18, size / 4)})`, ...attrs });
  const text = shape('text'); text.textContent = name;
  label.append(text);
  return label;
}

/** Screen position and visibility of map places, for the current view. */
export function projector(surface, view) {
  const { width, height } = surface.getBoundingClientRect();
  return {
    screen: point => ({ x: view.x + point.x * view.scale, y: view.y + point.y * view.scale }),
    near: ({ x, y }) => x > -100 && y > -40 && x < width + 100 && y < height + 40,
  };
}

/** What a player reads on the board. The server sends nothing else about the cells. */
export function exploredNames(surface, board, map) {
  const labels = shape('svg', { class: 'hex-labels' }), world = shape('g'), marks = shape('g');
  labels.append(world, marks); surface.append(labels);
  let regions = [], places = [], grid = gridOf(map), received = '', frame = 0, closed = false;
  function draw() {
    world.replaceChildren(...regions.map(row => shape('path', { d: outline(grid, row.keys), fill: row.color, stroke: row.color, 'data-region-id': '' })));
    follow();
  }
  function follow() {
    if (frame || closed) return;
    frame = requestAnimationFrame(() => {
      frame = 0;
      const view = board.viewport();
      if (closed || !view) return;
      world.setAttribute('transform', `translate(${view.x},${view.y}) scale(${view.scale})`);
      world.setAttribute('stroke-width', 2 / view.scale);
      const { screen, near } = projector(surface, view), size = grid.cell * view.scale;
      marks.replaceChildren();
      if (size >= 14) for (const row of places) {
        const at = screen(middle(grid, row));
        if (near(at)) marks.append(placeMark(at, row.points.length, size >= 40 ? [row.name, ...row.points].filter(Boolean) : [], { 'data-place': `${row.q},${row.r}` }));
      }
      for (const row of regions) {
        const at = screen(row.heart ??= heart(grid, row.keys));
        if (near(at)) marks.append(regionLabel(at, size, row.name, { 'data-region-label': '' }));
      }
    });
  }
  window.addEventListener('gravewright:map-viewport', follow);
  return {
    update(exploration) {
      const next = JSON.stringify([exploration?.regions, exploration?.places]);
      if (next === received) return;
      received = next;
      regions = (exploration?.regions ?? []).map(row => ({ ...row, keys: new Set(decode(row.cells)) }));
      places = exploration?.places ?? [];
      draw();
    },
    setMap() { grid = gridOf(map); for (const row of regions) row.heart = undefined; draw(); },
    destroy() { closed = true; cancelAnimationFrame(frame); window.removeEventListener('gravewright:map-viewport', follow); labels.remove(); },
  };
}
