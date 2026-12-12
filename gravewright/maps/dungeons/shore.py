"""Bounded shoreline smoothing with measured area and optional terrain shading."""

from .fields import Field
from .geometry import area, boundary_loops, clip, intersect_outlines, organic


def continuous_field(layout, values):
    """Reconstruct a smooth scalar surface from cell-center samples.

    A separable cubic kernel interpolates across several neighboring cells,
    instead of rounding the corners of each individual occupied grid square.
    The padded field lets contours extend to and clip exactly at map edges.
    """
    columns, rows = layout.columns, layout.rows
    weights = ((-2, 1), (-1, 3), (0, 3), (1, 1))
    horizontal = [[sum(values[y * columns + max(0, min(columns - 1, x + offset))] * weight
                       for offset, weight in weights) / 8 for x in range(columns + 1)] for y in range(rows)]
    field = Field(columns + 2, rows + 2)
    for y in range(rows + 1):
        for x in range(columns + 1):
            field.values[(y + 1) * field.width + x + 1] = sum(
                horizontal[max(0, min(rows - 1, y + offset))][x] * weight for offset, weight in weights) / 8
    return field


def field_outlines(layout, field, level=0, epsilon=.035):
    """Interpolate a field's level set and retain exact rectangular map edges."""
    shifted = Field(field.columns, field.rows)
    # Avoid contours landing exactly on sampled vertices. Marching squares
    # quantizes crossings to four decimals; a zero-length saddle segment can
    # otherwise break a closed ring into unrelated open chains.
    shifted.values = [value - level if abs(value - level) >= .0001 else .0001 for value in field.values]
    shifted.seal()
    loops = []
    for loop in shifted.loops(.001):
        rounded = organic(loop, 2, epsilon)
        clipped = clip([(x - 1, y - 1) for x, y in rounded], 0, 0, layout.columns, layout.rows)
        if len(clipped) >= 3 and abs(area(clipped)) > .001:
            loops.append(clipped)
    return loops


def natural_outlines(layout, cells, epsilon=.035):
    """Continuous outlines for open terrain, retaining oriented island/lake rings."""
    values = [1.0 if key in cells else -1.0 for key in range(layout.columns * layout.rows)]
    return field_outlines(layout, continuous_field(layout, values), epsilon=epsilon)


def measured_field(layout, ranked, target):
    """Calibrate the continuous water level against actual emitted polygon area."""
    total = layout.columns * layout.rows
    if target <= 0:
        return set(), [], 0.0
    if target >= total:
        return set(range(total)), [[(0, 0), (layout.columns, 0),
                                   (layout.columns, layout.rows), (0, layout.rows)]], float(total)
    cells = set(ranked[:max(1, min(total - 1, round(target)))])
    values = ([-value for value in layout.elevation] if layout.kind == "world" else
              [1.0 if key in cells else -1.0 for key in range(total)])
    field = continuous_field(layout, values)
    low, high = min(values) - 1e-6, max(values) + 1e-6
    best = None
    # Bisection changes a continuous level, not arbitrary cells from the top
    # row. It preserves coast placement while hitting the requested area.
    for _ in range(16):
        level = (low + high) / 2
        loops = field_outlines(layout, field, level)
        size = sum(area(loop) for loop in loops)
        error = abs(size - target)
        if best is None or error < best[0]:
            best = error, level, loops, size
        if error < .15:
            break
        if size > target:
            low = level
        else:
            high = level
    _, level, loops, size = best
    cells = {key for key in range(total) if field.center(key % layout.columns + 1, key // layout.columns + 1) > level}
    layout.water_field = (field, level)
    return cells, loops, size


def neighbours(layout, key):
    x, y = key % layout.columns, key // layout.columns
    return [ny * layout.columns + nx for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1))
            if layout.inside(nx, ny)]


def outlines(layout, cells, allowed):
    """Round shore corners while retaining map edges and forbidden terrain exactly."""
    boundary = ([organic(loop, 3, .04 if layout.kind == "cave" else .12) for loop in layout.field.loops()]
                if layout.field is not None else None)
    if boundary is not None and all(not floor or key in cells for key, floor in enumerate(layout.floor)):
        # At full flooding the liquid reaches the same continuous edge as the
        # cavern, including partial boundary cells and all its interior holes.
        return boundary
    loops = boundary_loops(layout, lambda x, y: y * layout.columns + x in cells, cells)
    fixed = set()
    for loop in loops:
        for x, y in loop:
            if any(not layout.inside(nx, ny) or ny * layout.columns + nx not in allowed
                   for nx, ny in ((x - 1, y - 1), (x, y - 1), (x - 1, y), (x, y))):
                fixed.add((x, y))
    result = [organic(loop, 3, .035, fixed) for loop in loops]
    return intersect_outlines(result, boundary) if boundary is not None else result


def measured(layout, ranked, target, allowed):
    """Measure water after smoothing, with bounded level or cell-mask adjustment.

    Open terrain uses a continuous level. Constrained rooms and reserved dry
    routes keep their allowed cell boundaries and try at most eight masks.
    Report the polygon area, not the pre-smoothing cell count.
    """
    if layout.kind in ("world", "forest") and len(allowed) == layout.columns * layout.rows:
        return measured_field(layout, ranked, target)
    count = min(len(ranked), max(0, round(target)))
    best, seen = None, set()
    for _ in range(8):
        if count in seen:
            break
        seen.add(count)
        cells = set(ranked[:count])
        loops = outlines(layout, cells, allowed) if cells else []
        size = sum(area(loop) for loop in loops)
        error = abs(size - target)
        if best is None or error < best[0]:
            best = error, cells, loops, size
        if error <= .25:
            break
        count = min(len(ranked), max(0, count + round(target - size)))
    return best[1:]


def tint(color, amount):
    values = [int(color[index:index + 2], 16) for index in (1, 3, 5)]
    return '#' + ''.join(f'{round(value + (255 - value) * amount) if amount >= 0 else round(value * (1 + amount)):02x}'
                         for value in values)


def surfaces(layout, recipe, look, cells, polygons, allowed):
    """Paint banks, shallow water and a deeper interior; no new movement rules."""
    if not polygons:
        return
    color = look.get('sea') if layout.kind == 'world' else look['liquid']
    liquid = look.get('liquidLabel', 'water')
    field, level = layout.water_field or (None, 0)
    band = ((max(layout.elevation) - min(layout.elevation)) / min(layout.columns, layout.rows)
            if layout.kind == 'world' else .45)
    if recipe['waterBanks']:
        bank = {other for cell in cells for other in neighbours(layout, cell) if other in allowed} - cells
        if bank:
            paint = '#857666' if liquid == 'lava' else '#c2d0cd' if liquid == 'ice' else '#b6a175'
            # Share the exact water boundary so diagonal banks have no gaps.
            outer = field_outlines(layout, field, level - band) if field is not None else outlines(layout, cells | bank, allowed)
            bank_outlines = outer + [list(reversed(loop)) for loop in polygons]
            layout.extra_floors.append({'polygons': bank_outlines, 'paint': paint,
                                       'path': 'water/bank', 'label': 'bank', 'order': 'over', 'feature': 'water'})
    layout.extra_floors.append({'polygons': polygons, 'paint': color, 'label': liquid,
                               'path': 'water/surface', 'order': 'over', 'slot': 'water', 'opacity': look.get('liquidOpacity', 1)})
    if recipe['waterDepth']:
        deep = {cell for cell in cells if all(other in cells for other in neighbours(layout, cell))}
        if deep:
            deep_outlines = field_outlines(layout, field, level + band) if field is not None else outlines(layout, deep, cells)
            if layout.field is not None:
                # The depth tint is a continuous interior, not another grid
                # mask with fixed corners. Keep it inside the actual liquid.
                deep_outlines = intersect_outlines(natural_outlines(layout, deep), polygons)
            layout.extra_floors.append({'polygons': deep_outlines, 'paint': tint(color, -.32),
                                       'path': 'water/deep', 'label': 'deepWater', 'order': 'over', 'opacity': .45, 'feature': 'water'})
