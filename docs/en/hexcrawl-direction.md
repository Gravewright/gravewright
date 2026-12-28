# Hexagonal maps and hexcrawl: design direction

[Documentation](../README.md) · [Português](../pt-BR/hexcrawl-direction.md) · [Architecture](architecture.md)

## Status and purpose

This document records the agreed stages for hexagonal scenes and for exploring a
region hex by hex. Every stage belongs to 0.5.x. Stages 1 to 3 are implemented; the
others are planned.

The application provides the map, the record of what was explored and the travel
tools. Rules of a specific RPG system belong to its system package.

## Coordinate rule

Positions stay in **cells**, as on a square grid. On a hexagonal grid one cell is the
distance between the centers of two neighboring hexagons, which is also the width of
a hexagon between two opposite flat sides. Walls, sight, light, fog, sound and the
module SDK therefore keep their units.

`gridType` in the scene settings is `square`, `hex-vertical` (a corner points up) or
`hex-horizontal` (a flat side faces up). A scene without the setting is square, so
existing scenes need no migration.

A hexagon is identified by axial coordinates `(q, r)`. The grid origin is the top left
corner of the box around hexagon `(0, 0)`. `gravewright/maps/hexgrid.py` and
`gravewright_maps/hex-grid.js` hold the same geometry for the server and the browser,
and `tests/fixtures/hex-grid.json` checks both.

## Stages

| Stage | Scope | Status |
| --- | --- | --- |
| 1. Scene | Grid type at creation and in the settings, drawing, calibration over a printed map | Implemented |
| 2. Tokens and distance | Snapping, keyboard in six directions, routes and rulers counted in hexagons, token sizes, door reach, manual fog by hexagon | Implemented |
| 3. Map Builder | Hexagonal projects, and a hexagonal version of the procedural world map; dungeons stay square | Implemented |
| 4. Hex contents | Terrain, name, GM notes, points of interest and links to journals, quests and scenes | Planned |
| 5. Exploration | Unknown, sighted and explored hexagons, in one record shared by the party | Planned |
| 6. Travel | Party token, route cost and time, confirmed by the GM, with a travel log | Planned |
| 7. Encounters | Journal roll tables by terrain or region, with the result only for the GM | Planned |
| 8. Generation and systems | Automatic terrain, and a contract for system packages to add their travel rules | Planned |

In stage 5 the server sends nothing about an unknown hexagon, and only the terrain of a
sighted one.

## Tokens and distance

- **Resting place.** With the grid visible, tokens of an odd size rest on the center of
  a hexagon, and tokens of an even size where three hexagons meet. A token covers the
  hexagons whose center is closer to its own than half its size: 1, 3, 7 and 12 for
  sizes 1 to 4. Alt keeps the free place, and changing the grid type moves no token.
- **Keyboard.** One arrow or two reach the six neighbors. The axis without a straight
  neighbor alternates sides, so holding a key keeps the token on its line.
- **Distance.** Token routes and the ruler's line count hexagons and multiply them by
  the value per cell. Circles, cones and rectangles stay geometric.
- **Doors.** A token reaches the doors on the sides of its hexagons and of their
  neighbors.
- **Teleports and copies.** A teleport takes the first free resting place inside the
  region, and a copy takes a neighboring one.
- **Placement.** The browser sends the drop point with `snap: true`, and the server
  centers the token by the size on its sheet.
- **Manual fog.** The **Hexagon** shape paints whole hexagons, up to 21 across. Each
  stroke is stored as a polygon, so older scenes and tools read it.
- **Snapping.** Shift takes walls to the corners of the hexagons. Images and the ruler's
  **Snap to grid** use their centers.

## Map Builder

- **Project grid.** The project document stores `gridType` only when it is not square, so
  square projects keep their earlier document. `columns` and `rows` stay the map size in
  cells, and hexagons are cut at the edges of the map, as in any hexagonal scene.
- **Painting.** Each painted hexagon is an ordinary floor whose shape is its six corners,
  grown by 0.015 cell so that neighbors leave no seam.
- **Tile images.** An image whose drawn part has four empty corners is a tile: it repeats
  on the hexagons instead of in squares, without its padding. `tileArtBounds`
  (`builder/hex-tiles.js`) and `_tile_bounds` (`builder_render.py`) hold the same rule.
- **Scene.** Generating or updating a scene gives it the project's grid type. A grid type
  changed only in the scene is kept while the project's stays the same.
- **World map.** The recipe accepts `gridType` for the type `world` only. The generator
  runs on squares, and each hexagon takes the terrain found at its middle. Biomes, coasts,
  rivers and borders then follow whole hexagons (`gravewright/maps/dungeons/hexes.py`).

The controls are described in the [Map Builder guide](map-builder.md#hexagonal-projects).

## Current limits

- Changing the grid type of a project does not convert what is already drawn.
- Applying a square procedural map to a hexagonal project makes the project square.
- Universal VTT describes only square grids. The export says that the hexagonal grid
  is not included.
- The board draws the grid up to 200,000 hexagons per scene.
- The area effects of the D&D 5e 0.3.0 and Old Dragon 2 0.1.0 packages cover the right
  tokens, but place their origin on square cells. Aligning it needs a change in those
  packages.
