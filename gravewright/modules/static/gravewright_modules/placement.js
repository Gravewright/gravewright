// Where an element attached to the map goes. Boxes and points are pixels of the board surface.
const OPPOSITE = { top: 'bottom', bottom: 'top', left: 'right', right: 'left' };

function beside(side, box, size, offset) {
  const middle = { x: box.x + box.width / 2 - size.width / 2, y: box.y + box.height / 2 - size.height / 2 };
  if (side === 'top') return { x: middle.x, y: box.y - size.height - offset };
  if (side === 'bottom') return { x: middle.x, y: box.y + box.height + offset };
  if (side === 'left') return { x: box.x - size.width - offset, y: middle.y };
  if (side === 'right') return { x: box.x + box.width + offset, y: middle.y };
  return middle;
}
const fits = (side, { x, y }, size, bounds) => ({ top: y >= 0, left: x >= 0, bottom: y + size.height <= bounds.height, right: x + size.width <= bounds.width })[side] ?? true;

/** The side asked for, or the opposite one when only that one fits. */
export function placeBeside(side, box, size, bounds, offset = 0) {
  const wanted = beside(side, box, size, offset), other = OPPOSITE[side];
  if (!other || fits(side, wanted, size, bounds)) return { side, ...wanted };
  const flipped = beside(other, box, size, offset);
  return fits(other, flipped, size, bounds) ? { side: other, ...flipped } : { side, ...wanted };
}
