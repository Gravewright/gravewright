"""Pure movement gates run before collision, presence and fog persistence."""
from math import hypot

from .blueprints import evaluate_graph, has_event_path
from .regions import authentic_context, shape, token_filter, token_point, MAX_REGIONS, MAX_PRESENCE_EVENTS
from .services import MapError


def entry(zone, a, b):
    """First strict entrance into a rectangular presence region, as segment t.

    Tangencies and movement along a boundary do not enter. Gates stop a millionth
    of a scene pixel outside, so the ordinary presence pass never enters the gate.
    Region authoring currently accepts rectangles only.
    """
    z = a[2]
    if (zone["vertical_bottom"] is not None and z < zone["vertical_bottom"]
            or zone["vertical_top"] is not None and z > zone["vertical_top"]):
        return None
    g = zone["geometry"]
    if g["shape"] != "rect":
        raise MapError("Invalid presence region.")
    if g["x"] < a[0] < g["x"] + g["width"] and g["y"] < a[1] < g["y"] + g["height"]:
        return None
    lo, hi = 0.0, float("inf")
    for axis, lower, upper in ((0, g["x"], g["x"] + g["width"]),
                                (1, g["y"], g["y"] + g["height"])):
        delta = b[axis] - a[axis]
        if delta == 0:
            if not lower < a[axis] < upper:
                return None
            continue
        first, last = sorted(((lower - a[axis]) / delta, (upper - a[axis]) / delta))
        lo, hi = max(lo, first), min(hi, last)
        if lo >= hi:
            return None
    return lo if 0 <= lo <= 1 and hi > lo else None


def truncate(scene, who, token, points, rows):
    """Return an accepted prefix; rows are reused by the post-move presence pass."""
    if len(rows) > MAX_REGIONS:
        raise MapError("The scene has too many presence regions.")
    gates = [row for row in rows if row.kind == "zones" and row.data.get("enabled")
             and token_filter(row.data["region"].get("filters"))(token)
             and has_event_path(row.data.get("blueprint"), "movement:beforeEnter")]
    if not gates:
        return points
    from .blueprint_runtime import automation_paused
    if automation_paused(scene):
        return points
    decisions, crossings = {}, 0
    for index, (start, end) in enumerate(zip(points, points[1:])):
        a, b = [token_point(scene, token, (*point, token.elevation)) for point in (start, end)]
        candidates = []
        for row in gates:
            t = entry(shape(row.data), a, b)
            if t is not None:
                candidates.append((t, str(row.pk), row))
        for t, _, row in sorted(candidates):
            crossings += 1
            if crossings > MAX_PRESENCE_EVENTS:
                raise MapError("The movement crosses too many presence regions.")
            if row.pk not in decisions:
                result = evaluate_graph(row.data["blueprint"], "movement:beforeEnter", row.data["region"]["state"],
                    event_context=authentic_context(who, row, token, token_id=str(token.pk), presence="enter",
                                                   count=len(row.data["region"].get("occupants", []))))
                decisions[row.pk] = any(action["type"] == "stopMovement" for action in result["actions"])
            if decisions[row.pk]:
                t = max(0, t - 1e-6 / max(hypot(b[0] - a[0], b[1] - a[1]), 1e-6))
                return [*points[:index + 1], tuple(start[i] + (end[i] - start[i]) * t for i in (0, 1))]
    return points
