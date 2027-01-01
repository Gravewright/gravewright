/** Maps inside maps, as the scene list shows them (gravewright/maps/layers.py). */

/** As in gravewright/maps/layers.py. */
export const MAX_LAYERS = 8;

/** The maps from the largest one to this one. */
export function layerPath(maps, id) {
  const byId = new Map(maps.map(map => [map.id, map])), path = [];
  for (let map = byId.get(id); map && !path.includes(map); map = byId.get(map.parentId)) path.unshift(map);
  return path;
}

/** Every map below this one. */
export function layersBelow(maps, id) {
  const found = [], pending = [id];
  while (pending.length) {
    const parent = pending.pop();
    for (const map of maps) if (map.parentId === parent && map.id !== id && !found.includes(map)) { found.push(map); pending.push(map.id); }
  }
  return found;
}

/** Whether a map may go inside another one: never inside itself, nor beyond the deepest level. */
export function canContain(maps, parentId, id) {
  const below = layersBelow(maps, id), path = layerPath(maps, parentId);
  if (!path.length || parentId === id || below.some(map => map.id === parentId)) return false;
  const top = layerPath(maps, id).length;
  return path.length + Math.max(top, ...below.map(map => layerPath(maps, map.id).length)) - top + 1 <= MAX_LAYERS;
}

/** Maps in list order, each one followed by the maps inside it, with their depth. */
export function layerOrder(maps) {
  const known = new Set(maps.map(map => map.id)), rows = [];
  const add = (map, depth) => { rows.push({ map, depth }); for (const child of maps) if (child.parentId === map.id) add(child, depth + 1); };
  for (const map of maps) if (!known.has(map.parentId)) add(map, 0);
  return rows;
}

/** Map a cell position through the building's physical frame without moving artwork. */
export function alignedPosition(source, target, base, token) {
  const cell = map => (map.gridSize ?? 70) * (map.imageScale ?? 1);
  const scale = map => (map.measureValue ?? 1) / cell(map) * (base.gridSize ?? 70) / (base.measureValue ?? 1);
  const point = axis => {
    const offset = `gridOffset${axis}`, align = `offset${axis}`, coord = `grid${axis}`;
    const world = ((source[offset] ?? 0) * (source.imageScale ?? 1) + token[coord] * cell(source)) * scale(source) + (source.floor?.[align] ?? 0);
    return ((world - (target.floor?.[align] ?? 0)) / scale(target) - (target[offset] ?? 0) * (target.imageScale ?? 1)) / cell(target);
  };
  return { x: point('X'), y: point('Y') };
}
