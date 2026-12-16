"""Server-owned reach for direct player door gestures, in scene grid cells."""

from .services import MapError


def segment_rectangle_distance_squared(ax, ay, bx, by, left, top, right, bottom):
    """Shortest distance from the whole door segment to the token footprint."""
    low, high = 0.0, 1.0
    for start, delta, minimum, maximum in (
        (ax, bx - ax, left, right), (ay, by - ay, top, bottom),
    ):
        if delta == 0:
            if not minimum <= start <= maximum:
                break
        else:
            enter, leave = sorted(((minimum - start) / delta, (maximum - start) / delta))
            low, high = max(low, enter), min(high, leave)
            if low > high:
                break
    else:
        return 0.0

    def point_rectangle(x, y):
        return max(left - x, 0, x - right) ** 2 + max(top - y, 0, y - bottom) ** 2

    dx, dy = bx - ax, by - ay
    length = dx * dx + dy * dy

    def point_segment(x, y):
        t = max(0, min(1, ((x - ax) * dx + (y - ay) * dy) / length)) if length else 0
        return (x - ax - t * dx) ** 2 + (y - ay - t * dy) ** 2

    return min(point_rectangle(ax, ay), point_rectangle(bx, by),
               *(point_segment(x, y) for x, y in ((left, top), (right, top), (right, bottom), (left, bottom))))


def require_door_reach(scene, who, door):
    if who.role == 'gm':
        return
    from gravewright.tokens.services import control, geometry, presentation
    from gravewright.audio.geometry import height_blocked

    cell, ox, oy, _, _ = geometry(scene)
    ax, ay = (door['x1'] - ox) / cell, (door['y1'] - oy) / cell
    bx, by = (door['x2'] - ox) / cell, (door['y2'] - oy) / cell
    # Read committed token placement/ownership, never coordinates supplied by a client.
    for token in scene.tokens.filter(hidden=False, actor__campaign_id=scene.campaign_id).select_related('actor'):
        if not control(token, who) or not height_blocked(door, token.elevation):
            continue
        size = presentation(token)['token']['size']
        distance = segment_rectangle_distance_squared(
            ax, ay, bx, by, token.grid_x, token.grid_y, token.grid_x + size, token.grid_y + size)
        if distance <= 1 + 1e-9:
            return
    raise MapError('Move a token you control within one cell of the door.', 'door_out_of_reach')
