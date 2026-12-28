const blocks = wall => wall.door_state !== 'open' && wall.blocks_sight !== 0 && wall.vision_behavior !== 'pass';
const line = wall => `${wall.x1}:${wall.y1}:${wall.x2}:${wall.y2}:${wall.vertical_bottom ?? ''}:${wall.vertical_top ?? ''}`;

/**
 * Whether a new wall snapshot may block a view that was open, so the last completed
 * view must close until the next one is ready.
 *
 * Opening something never does. Neither does a door that arrives as an ordinary wall:
 * the server sends it that way when it leaves the viewer's sight, not when it closes.
 */
export function closesView(previous, next) {
    const known = new Set(previous.filter(blocks).map(line));
    const doors = new Set(previous.filter(wall => wall.kind === 'door').map(wall => wall.id));
    return next.some(wall => blocks(wall) && !known.has(line(wall)) && !(wall.kind === 'wall' && doors.has(wall.id)));
}
