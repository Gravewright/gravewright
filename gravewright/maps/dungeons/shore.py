"""Bounded shoreline smoothing with measured area and optional terrain shading."""

from .geometry import area, boundary_loops, organic


def neighbours(layout, key):
    x, y = key % layout.columns, key // layout.columns
    return [ny * layout.columns + nx for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1))
            if layout.inside(nx, ny)]


def outlines(layout, cells, allowed):
    """Round shore corners while retaining map edges and forbidden terrain exactly."""
    loops = boundary_loops(layout, lambda x, y: y * layout.columns + x in cells, cells)
    fixed = set()
    for loop in loops:
        for x, y in loop:
            if any(not layout.inside(nx, ny) or ny * layout.columns + nx not in allowed
                   for nx, ny in ((x - 1, y - 1), (x, y - 1), (x - 1, y), (x, y))):
                fixed.add((x, y))
    return [organic(loop, 3, .035, fixed) for loop in loops]


def measured(layout, ranked, target, allowed):
    """Compensate corner rounding by adjusting the ranked cell mask, at most eight times.

    The selected surface stays within one cell of the requested area. Report
    the actual polygon area, not the pre-smoothing cell count.
    """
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
    if recipe['waterBanks']:
        bank = {other for cell in cells for other in neighbours(layout, cell) if other in allowed} - cells
        if bank:
            paint = '#857666' if liquid == 'lava' else '#c2d0cd' if liquid == 'ice' else '#b6a175'
            # Share the exact water boundary so diagonal banks have no gaps.
            bank_outlines = outlines(layout, cells | bank, allowed) + [list(reversed(loop)) for loop in polygons]
            layout.extra_floors.append({'polygons': bank_outlines, 'paint': paint,
                                       'path': 'water/bank', 'label': 'bank', 'order': 'over', 'feature': 'water'})
    layout.extra_floors.append({'polygons': polygons, 'paint': color, 'label': liquid,
                               'path': 'water/surface', 'order': 'over', 'slot': 'water', 'opacity': look.get('liquidOpacity', 1)})
    if recipe['waterDepth']:
        deep = {cell for cell in cells if all(other in cells for other in neighbours(layout, cell))}
        if deep:
            layout.extra_floors.append({'polygons': outlines(layout, deep, cells), 'paint': tint(color, -.32),
                                       'path': 'water/deep', 'label': 'deepWater', 'order': 'over', 'opacity': .45, 'feature': 'water'})
