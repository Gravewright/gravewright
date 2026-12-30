import { ModuleError } from './lifetime.js';
import { FRONTEND_CONTRACT } from './frontend-contract.js';

const limits = FRONTEND_CONTRACT.modules.limits;
const invalid = () => { throw new ModuleError('invalid_data', 'Invalid renderer mask or filter.'); };
const plain = value => value && typeof value === 'object' && !Array.isArray(value);
const number = (value, low, high) => {
  if (!Number.isFinite(value) || value < low || value > high) invalid();
  return value;
};

/** Object-local geometry only. The host's authorization masks are never replaced. */
export function readMask(value) {
  if (value === null) return null;
  if (!plain(value)) invalid();
  const fields = { rect: ['x', 'y', 'width', 'height'], circle: ['x', 'y', 'radius'], polygon: ['points'] }[value.shape];
  if (!Array.isArray(fields) || Object.keys(value).some(key => key !== 'shape' && !fields.includes(key))) invalid();
  const result = { shape: value.shape };
  for (const field of fields) {
    if (field === 'points') {
      if (!Array.isArray(value.points) || value.points.length < 3) invalid();
      if (value.points.length > limits.renderVertices) throw new ModuleError('limit');
      result.points = Array.from(value.points, point => {
        if (!plain(point) || Object.keys(point).length !== 2) invalid();
        return Object.freeze({ x: number(point.x, -1e6, 1e6), y: number(point.y, -1e6, 1e6) });
      });
      Object.freeze(result.points);
    } else result[field] = number(value[field] ?? (['x', 'y'].includes(field) ? 0 : undefined), ['x', 'y'].includes(field) ? -1e6 : 0, 1e6);
  }
  return Object.freeze(result);
}

/** A small native catalog, with no shader programs or engine-specific options. */
export function readFilters(value) {
  if (!Array.isArray(value)) invalid();
  if (value.length > limits.renderFiltersPerObject) throw new ModuleError('limit');
  return Object.freeze(Array.from(value, filter => {
    if (!plain(filter) || Object.keys(filter).length !== 2 || !Object.hasOwn(filter, 'type')) invalid();
    const range = { brightness: [0, 4], contrast: [0, 4], saturation: [0, 4], hue: [-180, 180], blur: [0, 16] }[filter.type];
    if (Array.isArray(range)) return Object.freeze({ type: filter.type, value: number(filter.value, ...range) });
    if (filter.type === 'tint' && typeof filter.color === 'string' && /^#[\da-fA-F]{6}$/.test(filter.color))
      return Object.freeze({ type: 'tint', color: parseInt(filter.color.slice(1), 16) });
    invalid();
  }));
}
