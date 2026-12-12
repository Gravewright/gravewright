"""Optional roof planes viewed directly overhead, without projected walls."""

from .shore import tint


def add(layout, building_box, zone, color, detail=1.0):
    """Add at most three painted definitions inside a building's footprint.

    The existing roof remains the eaves and triangular hip ends. Two inset
    slopes and a narrow ridge give the roof its top-down form. Every definition
    uses the roof material slot, so a selected texture replaces these fallback
    colors and omitting roofs removes the details as well. Global floor tiling
    can split a definition at a block boundary, as for other painted polygons.

    Detail levels keep three, two, one or zero definitions. No random stream,
    walkable cell, door, wall or prop is changed by this decoration.
    """
    if detail <= 0:
        return
    x, y, width, height = building_box
    if min(width, height) < 1:
        return
    vertical = height > width or height == width and zone % 2 == 0
    length, breadth = (height, width) if vertical else (width, height)
    inset = min(.16, breadth * .05)
    left, right, top, bottom = inset, length - inset, inset, breadth - inset
    center = breadth / 2
    hip = min((right - left) * .28, (bottom - top) * .4)
    ridge_start, ridge_end = left + hip, right - hip

    def paint(name, points, shade):
        polygon = ([(x + across, y + along) for along, across in reversed(points)] if vertical
                   else [(x + along, y + across) for along, across in points])
        layout.extra_floors.append({"polygons": [polygon], "paint": tint(color, shade), "slot": "roof",
                                    "order": "over", "path": f"city/roof/{zone}/{name}"})

    if detail >= .35:
        paint("light", [(left, top), (right, top), (ridge_end, center), (ridge_start, center)], .14)
        paint("shade", [(ridge_start, center), (ridge_end, center), (right, bottom), (left, bottom)], -.20)
    if detail >= .6 or detail < .35:
        half = min(.07, breadth * .02)
        paint("ridge", [(ridge_start, center - half), (ridge_end, center - half),
                        (ridge_end, center + half), (ridge_start, center + half)], -.35)
