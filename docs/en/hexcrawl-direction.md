# Hexagonal maps and hexcrawl: design direction

[Documentation](../README.md) · [Português](../pt-BR/hexcrawl-direction.md) · [Architecture](architecture.md)

## Status and purpose

This document records the agreed stages for hexagonal scenes and for exploring a
region hex by hex. Every stage belongs to 0.5.x, and all of them are implemented.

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
| 4. Map contents | Regions, name, GM notes, points of interest, links to journals, quests and scenes, and maps inside maps | Implemented |
| 5. Exploration | Unknown, sighted and explored cells, in one record shared by the party | Implemented |
| 6. Travel | Party token, route cost and time, confirmed by the GM, with a travel log | Implemented |
| 7. Encounters | Journal roll tables by terrain or region, with the result only for the GM | Implemented |
| 8. Generation and systems | Automatic terrain, and a contract for system packages to add their travel rules | Implemented |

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
- **Automatic terrain.** The same generator gives a biome to every cell of a project, and the
  editor paints the ones in the area the GM draws (`builder/auto-terrain.js`). The seed and
  the other settings are in the document's `terrain`.

The controls are described in the [Map Builder guide](map-builder.md#hexagonal-projects).

## Map contents

On every scene the GM has a second column of tools beside the left rail: draw a
region, points of interest, exploration, travel, create a map inside and show or hide the
contents. Players have only travel there, on the maps that use it.

- **Terrain.** It is painted in the Map Builder and reaches the scene in its image. Travel
  reads from the project which terrain each cell has.
- **Regions.** A group of cells with a name, a color, notes and a map. A cell
  belongs to one region only, and drawing over another region reduces it.
- **Cells.** Each hexagon or square may have a name, GM notes and up to 20 points of
  interest, all opened by the point of interest tool. A point
  may open a map and a journal or quest. A cell with nothing written is not stored.
- **Who receives it.** Only the GM. `GET /api/maps/<id>/hexes` answers 404 to everyone
  else, and they are not sent the `maps.hexes` notice. Players read only the names that
  the GM shows on explored cells.
- **Storage.** Cells are stored and sent as runs `[r, first q, last q]`. On a square grid
  `q` is the column and `r` the row, both starting at 0.
  `gravewright/maps/hexcrawl.py` holds the rules and `gravewright_maps/hexcrawl/` the
  interface.
- **Grid changes.** Contents stay attached to their `(q, r)` coordinates. Squares and
  hexagons have separate contents (`square` in `HexRegion` and `HexPlace`): changing the
  kind of grid hides those of the other kind, which return with it.

## Exploration

The GM turns exploration on for each map, square or hexagonal, in the **Exploration**
tool. Each map has one record for the whole party (`gravewright/maps/exploration.py`).

| Cell | What the player receives |
| --- | --- |
| Unexplored | Nothing, not even its part of the map image |
| Sighted | Its part of the map image, dimmed, with the terrain painted on it |
| Explored | Everything: tokens, objects, walls, lights and the names the GM shows |

- **Walking.** A player's character explores the cells it crosses and sights the ones
  within the chosen range, from 0 to 10 cells. The party's token does too (see
  [Travel](#travel)). Hidden tokens and the GM's other tokens do not explore.
  The GM may turn the automatic record off and mark cells only by hand.
- **Correcting.** The GM paints cells as explored, sighted or unexplored, or changes the
  whole map. Hiding a cell also hides the player's token that stands on it, until the GM
  shows the cell again.
- **Names.** Each region, cell and point of interest has a button that shows its name to
  players. The name is sent only when the cell is explored, and a region sends only its
  explored cells. Notes, links and names that are not shown are never sent.
- **Which cells an object is in.** A token is in the cells it covers. An image or a drawing
  is in the cells whose middle it reaches. A wall on a border belongs to both cells.
- **With fog and darkness.** The rules add up: a player receives what exploration, the
  manual fog and sight all let through. In combat, whoever is outside the explored cells is
  absent from the turn order.
- **The GM** sees the whole map, with a veil over what the party does not know.
- **Storage.** The record is in `Exploration`, separate for squares and hexagons, and the
  scene setting `exploration` says whether it is in use. Turning it off keeps the record. It
  is part of a campaign copy, but not of a scene imported from a compendium.

## Travel

The GM turns travel on for each map, square or hexagonal, in the **Travel** tool
(`gravewright/maps/travel.py`). One token stands for the party: at first a player
character's, and the GM may choose another.

- **Route.** Players and the GM click cells, and each click continues the route along the
  cheapest way. Clicking its last cell again, or Backspace, takes back the last stretch.
  The points on the line mark where each travel turn ends.
- **Decision.** A player's route waits for the GM, whose tool shows a mark. The GM walks it
  for one turn or to the end, or refuses it. What is left after one turn keeps waiting.
  Moving the token by hand voids the route. Only the GM moves the party this way.
- **Walking.** The token moves as if it were dragged, so exploration, map regions and
  automations follow. If an automation takes it elsewhere, the rest of the route is
  discarded.
- **Cost.** Entering a cell of open ground takes one of movement. A region may set the cost
  of its cells; otherwise the terrain does. Zero is what cannot be crossed.
- **Terrain.** Each image, or plain color, painted in the Map Builder is one terrain, and
  its cost applies to every map of the campaign (`HexTerrain`). Its type, such as water or
  woods, is known when it comes from a world map or from automatic terrain, and the GM may
  choose it. Without a cost of its own, a terrain has the one the campaign's system gives to
  its type, or one. A cell has the terrain on
  top of its middle (`gravewright/maps/terrain.py`). It is read when travel is turned on,
  when the scene is updated from its project and when its grid changes. A scene without a
  project has no terrain: its costs come from regions.
- **Time.** The movement per turn belongs to the map. The date and the number of turns in a
  day belong to the campaign (`TravelClock`), so they are the same on every map. The GM may
  set the date or let a turn or a day pass.
- **Log.** Each stretch and each rest is recorded with its date, cells and time
  (`TravelEntry`). The campaign keeps the last 500 and the tool shows 50.
- **What players receive.** The costs of the cells they know: on a sighted cell the
  terrain's, on an explored one the region's as well. Names of terrains and regions are not
  sent, and a route through unknown cells is measured as "at least". If something the player
  does not know blocks the route, only the GM is told. In the log, the way and the name of a
  place appear only while the player may see those cells.
- **Copies.** Travel is part of a campaign copy. A scene imported from a compendium brings
  the costs, but not the party, the date or the log.

## Rules of the system

The application has no rule of a system. A system package adds its own in two ways, both
described in [travel rules](modules.md#travel-rules).

- **Values.** The package's manifest gives the movement per turn, the turns in a day and the
  cost of each type of terrain. They are where a campaign starts; what the GM sets wins.
- **Controls.** The package shows its own controls inside the **Travel** window, such as
  navigation checks, foraging and provisions, and writes in the log what they did. Players
  receive only the notes that the package shows them.

## Encounters

While travel is on, the GM may give the map a journal roll table and a chance in percent
(`gravewright/maps/encounters.py`).

- **Where.** A region or a terrain may have its own table and its own chance. Each of the two
  is looked up separately: the region's, then the terrain's, then the map's. A chance of zero
  makes a place safe. A cell without any table has no encounters.
- **When.** The map is checked on every cell entered or at the end of every travel turn. When
  it is checked by turn, resting is checked as well.
- **Interruption.** By default an encounter stops the party in that cell, and the rest of the
  route waits. Otherwise a walk ends at its tenth encounter.
- **By hand.** **Roll encounter** rolls for the cell where the party stands, whatever its
  chance.
- **The roll.** It is the table's own roll, with its weights and its entries already drawn. A
  table that is exhausted or deleted gives no encounter on the way.
- **Only for the GM.** The result goes to the GM's chat and travel log even when the table is
  public. Players do not receive the encounter, the table, the chance or, in a table without
  replacement, that an entry was drawn this way. They do see the party stop.
- **Copies.** Encounters are part of a campaign copy. Rules about what an encounter is belong
  to the system packages.

## Maps inside maps

A map may contain others: a world, a continent, a forest, a dungeon. Every layer is a
scene with its own size, grid, tokens and fog, and any grid type. `Scene.parent` records
the map that contains it (`gravewright/maps/layers.py`).

- **Scene list.** A map and its layers are one entry that expands. The scene menu, like
  the tool column, creates a map inside it; the menu also moves the scene into another map and separates it.
- **Dragging.** In the scene list, a map dropped on another one goes inside it, and one
  dropped on a folder or on the empty part of the list leaves its map. Dropped on the
  board, it goes to the region under the pointer, or becomes a point of interest when
  there is no region or the region already opens a map. What cannot receive the map is
  not marked: the map itself, its own layers and anything beyond the deepest level.
- **Types.** A layer may be an empty map, an image, a Map Builder project or a Universal
  VTT file. The project keeps its destination in `MapBuilderProject.layer`, and the scene
  enters the map when it is generated.
- **Navigation.** Above the map, the trail goes from the largest map to the deepest one
  opened, so going up keeps the way back. Each arrow lists the maps inside the one before
  it. The name of a region opens its map.
- **Changing maps.** The previous map stays on the screen until the next one is drawn, and
  leaves by zooming in on the way down or out on the way up. The map under the pointer or
  the focus is read before the click, and each map returns to the view where the GM left
  it during the visit.
- **Links.** Linking a map to a region or a point makes it a layer, unless it is already
  inside another map. Two regions may open the same map.
- **Limits.** Up to 8 levels, without cycles. Layers share one folder; moving a layer to
  another folder separates it. Deleting a map moves its layers to the map above.
- **Players.** `parentId` exists only in the GM's state. Opening a layer does not change
  the players' scene; activating it is still a separate GM action.
- **Player navigation.** The scene option "Players can navigate to this map"
  (`playerNavigation` in the scene settings, off by default) opens a map to players. From
  an open map a player moves by the trail to the other open maps of the same larger map;
  a closed one has no trail. The state sent to the player has these maps in `layers`, with
  their names, and does not mention closed maps between them. A player still reads one
  scene at a time (`gravewright/maps/audience.py`). Activating a scene, or closing the
  map, brings the player back to the scene the GM chose. A map with "GM only" visibility
  is never open.

## Current limits

- Per map: 200 regions, 5,000 cells with notes and 200,000 known cells.
- A route has up to 500 cells, and a campaign up to 128 terrains; cells of others cost one.
- Terrain ignores decorations, such as a mountain placed as an object over the grass, and
  the transparent parts of a tile image.
- A light on an explored cell may seem to cross a wall that stands on an unknown one,
  because the player does not receive that wall.
- Changing the grid type of a project does not convert what is already drawn.
- Applying a square procedural map to a hexagonal project makes the project square.
- Universal VTT describes only square grids. The export says that the hexagonal grid
  is not included.
- The board draws the grid up to 200,000 hexagons per scene.
- The area effects of the D&D 5e 0.3.0 and Old Dragon 2 0.1.0 packages cover the right
  tokens, but place their origin on square cells. Aligning it needs a change in those
  packages.
