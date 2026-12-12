# Procedural dungeons: design direction

[Documentation](../README.md) · [Português](../pt-BR/procedural-dungeons-direction.md) · [Map Builder](map-builder.md) · [Smart Objects direction](smart-objects-direction.md)

## Status and purpose

This document proposes how Map Builder generates dungeons whose layout, doors and
mechanisms are ordinary editable project content, and whose puzzles, gates and
hazards are ordinary Smart Objects. It was drafted on 2026-11-09 from an analysis of
this checkout. The project owner approved the direction on 2026-12-05 with the
changes recorded under [Owner decisions](#owner-decisions); where this document
and those decisions differ, the decisions apply. Stages 0 and 1, the twelve map types of
owner decision 9 and the art-free mechanisms of stage 2 are implemented, refined with
variants and per-type object slots by decision 10;
[Stage 1 as built](#stage-1-as-built), [Stage 2 as built](#stage-2-as-built) and
[Generator version 2 as built](#generator-version-2-as-built) record where the
implementation refines this proposal. The user-facing workflow is in the
[Map Builder guide](map-builder.md#procedural-dungeons).

## Invariants

Every stage preserves these rules:

- **The generator is an authoring assistant, not a runtime system.** Its output is
  an ordinary schema-3 Map Builder document with version-2 blueprints. It adds no
  node type, event, execution rule or live state store. Play uses the existing
  engine, permissions, receipts, automation log and scene-update policy.
- **The document is the source of truth.** Generated content is saved through
  `builder_services.save` and validated by `builder_services.clean_document`, like
  any hand-authored edit. The stored recipe is provenance; nothing requires running
  the generator again to read, render, update or archive a project.
- **Deterministic.** The same recipe, generator version, project ID and asset
  classifications produce the same document. A retry never yields another dungeon.
- **Solvable by construction and verified.** Every generated lock has a reachable
  key; a generation that cannot prove this fails with a diagnostic instead of
  returning a partial or unsolvable map.
- **Independent of RPG systems.** Core patterns use generic nodes: doors, regions,
  messages, dice requests, teleport. Damage, checks, monsters and loot belong to
  system packages through a future authorized contract.
- **Authorized artwork only.** The included free asset packs must permit
  redistribution and retain source, license and credits. Art-dependent patterns
  use images imported into the campaign. Core ships no proprietary artwork,
  monster lists, treasure tables or rulebook text. Decision 14 supersedes the
  original restriction on all bundled artwork.
- **GM-only and bounded.** Generation, recipes and provenance are visible only to
  campaign GMs. Input size, work, object counts and attempts are bounded before
  any expensive operation.

## What already exists

The generator composes existing capabilities rather than adding parallel ones.

| Need | Existing capability |
| --- | --- |
| Editable output, validation and limits | `MapBuilderProject` source schema 3, `builder_services.clean_document`, `LIMITS` |
| Saving, conflicts, retries and undo | Project `save` with `request_id`/`expected_version`, client autosave and undo history |
| Scene creation and later edits | **Generate scene** / **Update scene**, ownership manifest, live-state preservation |
| Rooms and corridors | Floors (rectangles, `shape` contours), walls, independent door segments, wall joins |
| Secret doors | Wall/door `presentation: "secret"` with `discovered: false`, filtered from players; **Reveal** node |
| Gates | Door `locked` state; **Change state** with `players: true`; `interactionEnabled: false` |
| Keys and triggers | Levers, composed torches (image + required light), Empty Objects, presence regions |
| Logic | Condition, Switch, Random, All/Any, Get property, variables, named signals |
| Persistence and time | Counter, Once, Cooldown, Delay, Timer |
| Presentation | Show message, Show handout, Request roll, Camera focus |
| Shortcuts | Same-scene **Teleport** with return gating |
| Reusable behavior with bindings | `BlueprintTemplate` definitions: `blueprint_templates.clean_definition` and `resolve_definition` |
| Proof through the real engine | `blueprint_testing.run_draft`: rehearses an unsaved document, then rolls back |
| Existing preset graphs | `builder/interactive-presets.js` (pressure plate, switch, trap, chest and others) |

Two constraints shape the design. Levers and torches require an image
(`clean_document` rejects them without `assetId`), and a torch also requires a
light. Empty Objects need no image but are GM-layer controllers that players cannot
click; their area events still work. Doors and regions need no artwork. The
builder follows **Settings → Map Builder** and **Settings → Maps**. The default
raster ceiling is 64,000,000 pixels, or the lower configured map ceiling; a
64 px cell permits a square of at most 125 × 125 cells under that default.
See [current limits](map-builder.md#practical-limits) rather than the original proposal below.

## Pipeline

Generation is a chain of pure, separately testable stages. Each stage reads only
its inputs and its own random stream.

```mermaid
flowchart LR
    R["Recipe"] --> M["Mission graph"]
    M --> L["Spatial layout"]
    L --> G["Geometry"]
    G --> P["Mechanism patterns"]
    P --> V["Verification"]
    V --> D["Builder document + report"]
```

| Stage | Input | Output |
| --- | --- | --- |
| Recipe | GM settings | Normalized, bounded recipe |
| Mission graph | Recipe | Rooms with roles; open, gated, secret, one-way and teleport connections |
| Spatial layout | Mission graph, size | Room rectangles, corridors and door sockets on the cell grid |
| Geometry | Layout, theme | Layers, floors, walls, doors, lights |
| Mechanism patterns | Mission gates, sockets, theme | Levers, torches, regions, Empty Objects and their blueprints |
| Verification | Everything above | Proof of solvability and limits, or a diagnostic |
| Emission | Verified result | Schema-3 document, `procedural` provenance and a GM report |

### Recipe

| Field | Meaning |
| --- | --- |
| `seed` | Text of up to 64 characters; the editor offers a random one |
| `type` | `dungeon` (rooms and corridors), `cave` (cellular automaton) or `hybrid` (rooms joined by cave passages) |
| `doors` | Whether connections get doors, and how many of them may be locked |
| `traps` | Whether hazard patterns are allowed, and their maximum count |
| `brief` | Optional theme text for the AI fill step; the deterministic stages never read it |
| `aiFill` | Whether the AI fill step runs after generation |
| `size` | `columns`, `rows`, `cellSize`, checked against builder and pixel limits |
| `rooms` | Minimum and maximum room count |
| `loops` | Number of cycles added to the mission graph |
| `secrets` | Number of secret connections |
| `patterns` | Allowed pattern IDs and their maximum counts |
| `theme` | Project-local asset family names per slot (`floor`, `corridor`, `wall`, `door`, `lever`, `torch`, `chest`), or `null` for the builder default |
| `lighting` | `dark`, `sparse` or `lit` |

The theme refers to families by their project-local names, never to raw asset IDs.
Family names live in the project's own `assets` classifications, so campaign
copies and archives need no new remapping rule. A slot with no remaining family
members disables the patterns that need it and is reported.

**Randomness.** The generator uses its own versioned PRNG (for example PCG32),
not the helpers of Python's `random` module, whose sequences are guaranteed across
Python versions only for `random()`. Each stage draws from a named stream derived
from `seed` and the stage name, so changing the allowed patterns does not move the
rooms. Changing an algorithm increments the generator version.

**Identifiers.** Element, layer and node IDs are UUIDv5 values derived from the
project ID and a stable generation path such as `room/3/door/north`. The same seed
in two projects yields the same layout with distinct identities.

### Mission graph

The mission graph decides what the dungeon asks of players before any geometry
exists.

- Rooms have a role: `entrance`, `goal`, `hub`, `ordinary`, `key`, `secret` or
  `reward`. Connections are `open`, `gated` (by one lock), `secret`, `one-way`
  or `teleport`.
- A main path joins entrance and goal. Side branches hold keys. Loops reconnect
  later rooms to earlier ones, usually through a one-way shortcut, so players
  return without backtracking.
- **Lock-and-key invariant:** every gate's key lies in a room reachable from the
  entrance using only gates that open earlier. A fixed-point search (open what is
  reachable, collect keys, open their gates, repeat) must reach the goal, and its
  order becomes the report's walkthrough.

```mermaid
flowchart LR
    E["Entrance"] --> H["Hall"]
    H --> K["Side room · lever"]
    H -- "Gate 1 · locked" --> C["Crypt"]
    C --> P["Plate room"]
    C -- "Gate 2 · held plate" --> G["Goal"]
    G -. "One-way shortcut" .-> H
```

### Spatial layout and geometry

The first layout is rooms and corridors on the cell grid. Rooms are placed from
the mission graph outward; corridors join them; loop connections route around
existing rooms. Attempts are bounded. When the rooms cannot fit, generation fails
with a diagnostic that names the size and room count instead of dropping rooms.
The algorithm can change between generator versions; the contract is the output:
room rectangles, corridor cells and one door socket per mission connection.

Geometry emission writes:

- Named layers: **Floors**, **Walls and doors**, **Mechanisms**, **Regions** and
  **Lights**, so the GM can hide, lock or select each group.
- One floor per room or corridor run, with one family member chosen per floor.
  One floor per cell wastes the object budget on ordinary maps.
- Merged straight wall segments along the outline, relying on existing wall joins.
- One door segment per socket. Collinear wall intervals under a door are already
  omitted from the raster and native walls.
- Lights according to `lighting`. With torch art, room lights become composed
  torches.

## Mechanism patterns

A pattern turns one mission element (gate, shortcut, hazard, secret or reward) into
scene elements and behaviors. Each pattern declares:

| Part | Content |
| --- | --- |
| `id`, `role` | Stable ID; one of `lock`, `loop`, `secret`, `hazard`, `flavor`, `reward` |
| `requires` | Theme slots it needs, such as `lever` |
| `sockets` | Placements: a door on a gated connection, a wall position in the key room, a floor area |
| `elements` | Element rows to create, with their authored state and interaction setting |
| `behaviors` | `BlueprintTemplate` definitions with typed bindings resolved to socket elements |
| `effect` | The abstract result used by verification, such as “interacting with `key` opens `gate`” |

Behaviors use the existing template format, so built-in patterns are validated by
`clean_definition` and instantiated by `resolve_definition`. Pattern data lives in
the maps domain as JSON; it is not ported from the browser presets. A later stage
may let GMs tag their own campaign templates as patterns.

### Initial catalog

All graphs use existing nodes and fit within 32 nodes and 64 edges per graph.

| Pattern | Role | Art | Elements | Behavior |
| --- | --- | --- | --- | --- |
| One-way shortcut | Loop | None | Locked door; region on the far side | On area enter → Once → Change state: Open on the door Target, with **Players may lock or unlock** |
| Held plate | Lock | None | Closed door with interaction disabled; region | Pressure-plate graphs: entry opens; exit with Event context count = 0 closes |
| Teleport pads | Loop | None | Two regions | On area enter → Teleport to the other region; existing arrival gating prevents bounce |
| Warning trap | Hazard | None | Region | On area enter → Cooldown → Show message (trigger) → Request roll with a configured expression |
| Secret door | Secret | None | Secret door (`discovered: false`) | None; the GM reveals it with native controls |
| Area message | Flavor | None | Region at an entrance or goal | On area enter → Once → Show message |
| Lever gate | Lock | Lever | Locked door; lever in the key room | Lever On interaction → Check state: Off → Change state: On → Change state: Open on the door Target, with **Players may lock or unlock** |
| Counter lever | Lock | Lever | Locked door; lever | On interaction → Counter (target *n*) → Reached → Once → open the door as above |
| Torch trio | Lock | Torch | Three composed torches; locked door | Each torch turns and emits a signal to the door. The door's signal graph checks All over three Get property inputs and opens |
| Torch passage | Secret | Torch | Secret door; torch | Torch On interaction → Change state → Reveal (door Target) → Change state: Open |
| Chest | Reward | Chest | Lever-kind object | Existing chest graph: toggle and Once message; contents remain GM or system content |

The torch trio places its check on the door's signal graph because a graph reads the
state snapshot taken when its own event started. The signal runs as a queued
operation after the torch commits its new state, within the existing chain bounds.

Lock patterns must not be bypassable through direct play. A locked door already
rejects players; a held-plate door sets `interactionEnabled: false`. The GM keeps
native manual override, and automation keeps its authority rules.

## Verification

1. **Mission solvability**, always: the fixed-point search above, producing the
   walkthrough.
2. **Geometric checks**, always: flood fill over cells with walls and door states,
   applying each pattern's declared `effect` in walkthrough order. It proves
   every room and every key's interaction point is reachable, and that elements
   lie inside the map without overlapping sockets.
3. **Budgets**, always: object, presence-area, layer, node and document-size totals,
   with headroom left for the GM's own additions.
4. **Engine proof**, in tests and as an optional GM action: `run_draft` rehearses
   each key's trigger on the unsaved document and confirms that the predicted
   changes match the declared `effect`. Every built-in pattern has such a test, so
   catalog drift is caught by the real engine rather than by a second model of it.

A failed check returns a diagnostic naming the stage and element. It never returns
a document that skipped the failed part.

## Output, provenance and re-roll

The result replaces the content of the current project as one undoable edit and
is saved by the normal autosave. The document gains one optional schema-3 field:

```json
"procedural": {
  "generator": {"id": "gravewright.dungeon", "version": 1},
  "recipe": {},
  "rooms": [{"id": "…", "name": "Hall", "role": "hub", "x": 4, "y": 6, "width": 8, "height": 6}],
  "elements": {"<element id>": {"room": "…", "pattern": "lever-gate", "socket": "key"}},
  "contentDigest": "…"
}
```

- `elements` lets the editor say “Gate 2: opened by the lever in Crypt”. Rows whose
  element the GM deleted are ignored and pruned on the next save.
- Source element IDs survive campaign copies and theme entries are family names, so
  provenance needs no archive remapping.
- `contentDigest` records the generated content. Re-rolling over a project whose
  content changed since generation asks for confirmation in the application modal.
- Re-roll is intended before play. **Update scene** after a re-roll follows the
  existing update rules; tokens already placed are not moved.
- A newer generator may produce another dungeon from an old seed. The stored
  document is unaffected, and the editor shows which version generated it.

## Editor experience

- The **Procedural maps** button in the top bar of the
  redesigned Map Builder opens an application modal with keyboard, focus,
  scrolling and small-viewport support.
- The form offers seed (with a random-seed button), size presets bounded by the
  pixel limit, room count, loops, secrets, allowed patterns and a family picker
  for each theme slot. A pattern whose art is missing stays visible with the slot
  it needs, and cannot be selected.
- **Preview** shows the returned document in the workspace with editing paused,
  like the existing Preview. **Apply**, **Re-roll** and **Back to settings**
  remain available. Discarding writes nothing.
- The report lists rooms, gates and their keys, the walkthrough, skipped patterns
  with reasons, and budget use.
- Text goes through the builder string catalog and host translations for `en`,
  `pt-BR` and `es`. Authored messages from patterns are ordinary editable text.

## Server contract

Proposed layout inside the maps domain:

| Module | Responsibility |
| --- | --- |
| `gravewright/maps/dungeons/recipe.py` | Recipe validation, normalization and limits |
| `gravewright/maps/dungeons/rng.py` | Versioned PRNG, named streams, UUIDv5 derivation |
| `gravewright/maps/dungeons/mission.py` | Mission graph, lock-and-key placement, solvability search |
| `gravewright/maps/dungeons/layout.py` | Rooms, corridors and sockets on the grid |
| `gravewright/maps/dungeons/geometry.py` | Layers, floors, walls, doors and lights as builder rows |
| `gravewright/maps/dungeons/patterns.py` and `patterns/*.json` | Pattern registry, sockets and template resolution |
| `gravewright/maps/dungeons/verify.py` | Reachability, budgets and optional engine proof |
| `gravewright/maps/dungeons/services.py` | GM authority, preview service and report |

`POST /api/containers/<campaign_id>/map-builder/dungeons/preview` accepts
`{projectId, recipe, assets}` and returns `{document, report}`. It checks GM
membership through `builder_services.authority`, verifies that classified assets
belong to the campaign, bounds the request body and work, and writes nothing.
Because it is deterministic and read-only, it needs no receipt. Applying the result
uses the existing project save with its own `request_id` and `expected_version`.
`api/map_builder.py` exports the same preview service for Python callers. The
browser SDK contract in `gravewright/modules/contracts/frontend.json` does not
change until the extension stage.

## Limits

Original proposed values, retained as design history. Current configurable limits
are documented in [Map Builder](map-builder.md#practical-limits) and
[configuration](configuration.md); these proposal numbers are not release defaults:

| Bound | Proposed value |
| --- | --- |
| Recipe body | 16 KB |
| Rooms | 1 to the server-calculated capacity for the dimensions, type and variant (at most 32) |
| Pattern instances | 24 |
| Generated objects | 1,500 of the 2,000 builder objects |
| Generated presence areas | 64 of the 128 allowed per scene |
| Layout attempts | 64 per request |
| Map size | Builder dimension, cell-size and pixel limits |

## Delivery stages

Each stage delivers a reviewable, playable result before the next begins.

| Stage | Delivery | Dependency |
| --- | --- | --- |
| 0 | Map Builder screen redesign that hosts the entry point | Owner approval (given) |
| 1 | Deterministic core: dungeon, cave and hybrid layouts and geometry | Stage 0 |
| 2 | Lock-and-key with art-free patterns | Stage 1 |
| 3 | AI fill: catalog first, validated free Smart Objects, balance from the system and sheets | Stage 2 |
| 4 | Engine proof and provenance inspection | Stage 2 |
| 5 | Art-dependent patterns using the campaign's own art | Stage 2 |
| 6 | Partial re-roll and pinned rooms | Stages 4 and 5 |
| 7 | Extension contracts | Stage 5 |

### Stage 0 — Map Builder redesign

**Scope:** reorganize the existing editor into the owner's layout, without removing
any capability. Top bar: brand, project dropdown (replacing the Projects tab), save
state, **Procedural maps**, Preview and Generate scene (Update scene when the
map already has one), and a ☰ menu with Back to game, Test behavior, Builder tools,
Settings and Review. A second bar holds the Tiles/Painting mode (◇), the brush
choice, brush size, snap to grid, and undo/redo. A left rail holds select, paint,
erase, fill, pan, zoom and rectangle selection. A right panel has Library tabs with
collapsible categories (Floors, Walls, Doors, Objects including Empty Object,
Lights, Effects, Region) and Layers, plus a Selection tab while something is
selected. A bottom bar holds the map size and the zoom controls.

**Acceptance:** every current action remains reachable by pointer and keyboard,
existing shortcuts keep working, and the layout works at desktop and small
widths in English, Portuguese and Spanish.

### Stage 1 — Deterministic core, layout and geometry

The three layout types (`dungeon`, `cave`, `hybrid`) are part of this stage. Cave
floors use `shape` contours and simplified wall outlines within the object limit.

**Scope:** recipe, PRNG streams and ID derivation; mission graph with entrance,
goal, branches and loops but no gates; rooms-and-corridors layout; layers, floors,
walls, closed doors and lights; `procedural` provenance; preview service,
endpoint and Python export; modal with seed, size, rooms, loops and floor, wall and
door families; workspace preview; Apply as one undo step.

**Acceptance:** the same recipe and project produce an identical document; another
project gets the same layout with different IDs. Every output passes
`clean_document`, saves, generates a scene and lets a token reach every room with
doors opened. Oversized recipes fail before layout; an impossible fit fails with a
diagnostic and no document. Players and streamers cannot call the endpoint.

#### Stage 1 as built

- **Code:** `gravewright/maps/dungeons/` (`rng.py`, `recipe.py`, `layout.py`,
  `geometry.py`, `verify.py`, `provenance.py`, `services.py`); the endpoint is
  `POST /api/containers/<campaign_id>/map-builder/dungeons/preview` and
  `api.map_builder.dungeon_preview` is the Python export.
- **Mission graph from the layout.** Rooms are placed first; a minimum spanning
  tree over room centers plus the requested loops (preferring short edges between
  rooms far apart in the tree) forms the graph. Entrance and goal are the two ends
  of its longest path. Stage 2 assigns gates on this graph.
- **One door per connection**, at the room deeper along the route from the
  entrance; the other end is an open doorway. Caves have no doors.
- **Geometry.** Walls follow the closed outline of the walkable cells; caves and
  hybrid passages smooth it (Ramer–Douglas–Peucker, keeping door and room corners
  exact) and retry with less smoothing when verification fails. Cave and passage
  floors are cut from the same outlines, split into blocks to respect floor ring
  limits.
- **Request.** The preview also accepts the project `name`, `background` and
  localized `labels` for room and layer names; materials follow owner decision 8.
- **Verification.** With every door open, a token must be able to walk from the
  entrance to every room across the emitted walls. A Django test repeats this on
  the generated scene with the token movement rule.

### Stage 2 — Lock-and-key with art-free patterns

**Scope:** gated, secret, one-way and teleport connections; one-way shortcut, held
plate, teleport pads, warning trap, secret door and area message; geometric
verification with effects; walkthrough report.

**Acceptance:** a Django test proves each pattern through `run_draft`. A generated
dungeon is solvable in its reported order. Players cannot open a gate by direct
interaction, while the GM's manual override still works. Generation and editing run
no gameplay events.

#### Stage 2 as built

- **Code:** one module per family in `gravewright/maps/dungeons/generators/`
  (`corridors.py`, `caves.py`, `structures.py`, `labyrinth.py`, `ruins.py`,
  `outdoors.py`, `city.py`, `puzzles.py`), shared building blocks in `graphs.py`
  (Delaunay, Kruskal, BSP, Voronoi, Poisson disk, random walk) and `noise.py`
  (simplex and fractal noise), and the mechanisms in `mechanisms.py`.
- **One layout model for every type.** A generator marks walkable cells and gives
  each one a zone. Geometry emits walls on the outline (unless the map is open)
  and on every border between two zones that is not listed as an opening, doors
  on the listed door edges, floors per zone or per outline, painted extra floors
  (thickets, streets, biomes, rubble, rivers), free-standing obstacles (tree
  trunks), province borders that block nothing, lights and mechanism regions.
  Open-air zones (a castle's approach, city streets and yards) get no walls
  between them. Shaped floors are split into blocks so each block's box stays
  close to the area it paints.
- **Patterns built:** warning trap, pressure plate (opens its locked door once;
  the door keeps `interactionEnabled: false`), one-way shortcut and secret door.
  They are region graphs written directly by `mechanisms.py` with the existing
  nodes, not `BlueprintTemplate` definitions; held plates, teleport pads and area
  messages are not built yet. Traps request `1d20` from the triggering player and
  rearm after 30 seconds; the recipe's `traps` flag adds them to any type except
  forests, cities and world maps.
- **Puzzle dungeons.** A traditional layout whose corridors keep one cell apart,
  so the room graph is exactly what players walk. Grammar rules lock up to three
  doors on the tree route to the goal, turn loops that cross a lock into
  one-way shortcuts and hide half of the other loops behind secret doors. A
  backtracking solver with forward checking places each lock's plate in a room
  reachable before that lock (all-different, never the entrance or goal,
  preferring dead ends just before the lock).
- **Verification.** Besides the all-doors-open walk, a puzzle is walked on the
  emitted walls and doors with locked and secret doors closed: the goal must be
  unreachable at first and reachable once every plate found on the way has
  opened its door. The report carries the walkthrough. A Django test places a
  token on a generated plate and checks that its locked door opens in the scene;
  the per-pattern `run_draft` proof is still open.
- **Limits.** Previews keep to 1,500 objects and about 3.5 painted cells per map
  cell; larger requests fail with a diagnostic.

#### Generator version 2 as built

This section records version 2. Decision 12 below supersedes its mandatory
surfaces and port-water exception in version 3.

Decision 10 bumped the generator to version 2 (`recipe.GENERATOR`), so the same
seed gives other maps than version 1; stored version 1 recipes stay valid
provenance and read their missing variant as the type's first.

- **Recipe.** A `variant` field validated against `themes.VARIANTS`. `theme`
  accepts only the slots of `recipe.TYPE_SLOTS[type]`; each slot draws from one
  builder asset role (`recipe.SLOT_ROLES`: floor slots texture painted areas,
  decoration slots place objects). The editor sends only the slots the chosen
  variant uses. `omit` lists the optional slots the GM unchecked (every object
  plus water, thicket and rubble, `recipe.OPTIONAL`); `props.omit` removes them
  after planning, so leaving a feature out never moves anything else. A port's
  harbor is kept (`keep`) even when its water is omitted.
- **Variants** (`themes.py`) are data: palette (floor, background, ground,
  liquid), light color and animation, and knobs read by the generators (room and
  chamber scale, corridor turn penalty, pools, rivers, thickets, tree density,
  lock count, secret share, trap scale, sea level, cold, dryness). The editor's
  lists in `dungeon-generator.js` mirror them, with per-variant slot names and
  slots only some variants use.
- **Organic geometry.** `fields.py` samples scalar fields at cell corners and
  draws their zero contour by marching squares; a cell is walkable when its
  center lies inside that contour and two cells are joined when the step
  between their centers crosses no segment, the token movement test. Caves are a
  field of noisy chamber blobs plus meandering tunnels stroked with a drifting
  width, roughened by fractal noise, with rock pillars in great caverns. Forest
  clearings, trails, streams, high ground and thickets are fields too. Grid
  outlines (hybrid passages, painted cells) are rounded by Chaikin corner
  cutting after splitting long segments, and simplified again. A failed proof or
  an outline over budget retries with less rounding.
- **Objects.** Generators plan props (`props.py`): slot, center, size, rotation,
  room, an optional blocking radius and, for braziers, lamps, candles and some
  crystals and mushrooms, a light. `props.place` keeps one object per cell.
  Thirty-five object slots exist (decision 11); each type offers its own
  (`recipe.TYPE_SLOTS`). Only a prop whose slot has an image or family is drawn:
  it becomes a decoration on an **Objects** layer, sized from the image's real
  proportions (read from the campaign's `MapAsset` rows) and kept inside the map
  with its box and rotated outline; a family gives each prop another member.
  Without art nothing is drawn, no light and no collision. Blocking outlines are
  walls with `artwork: false`; `props.settle` strips them from props that could
  cut a route (not in open floor, beside a room's center or on a mechanism).
  Thicket edges also paint nothing.
- **Types.** Dungeons have rooms of uneven size, colonnades in great halls and
  props; catacombs route galleries by a loop-erased random walk in straight
  stretches, with side galleries, niches holding tombs and sarcophagi in the
  chambers; castles stand in grounds with a moat, a thicker outer wall
  (`layout.outer_zones`), corner towers, named outbuildings, a great hall and a
  throne room; temples get nave columns, an altar and chapel statues;
  labyrinths put the goal in a central fountain plaza, the entrance on the south
  edge with a gate and scale their corridors with the map; ruins are scattered
  WFC buildings in open ground with breaches, collapsed floors, rubble and
  plants; forests add relief with slopes along the high ground, streams along
  the valleys and logs, stumps, flowers and reeds; cities name buildings by
  trade, plant yards, put fountains, stalls and lamps in plazas and streets and,
  as a port, end in a harbor with piers and ships; world maps
  add coastal beaches, latitude, shallow water, rounded biomes that overlap their
  neighbours, smooth rivers and capitals.
- **Limits.** Instead of a fixed painted ratio, the preview measures the paint
  the builder counts (floor and wall boxes plus every floor ring's box) against
  80 % of `maxPaintPixels`. Generation starts from less optional detail on large
  maps and retries with less (`services.DETAIL`) until both the object limit and
  the paint budget fit. Open ground is the document background unless its slot
  has a texture.

### Stage 3 — AI fill

The [MCP assistant](mcp.md) in 0.4.0 already edits projects, applies catalog
behaviors or custom graphs, imports artwork and uses optional ComfyUI workflows.
The system-aware balancing and automatic `aiFill` pipeline below remain proposed;
they must not be inferred from the available map-editing tools.

**Scope:** when `aiFill` is set, the table assistant (the GM's configured CLI) fills
the generated project through new tools: read the dungeon's rooms, roles,
connections and free sockets; read the player characters' sheets and the operations
of the table's system package; place catalog patterns (preferred); add free Smart
Objects whose blueprints pass `clean_definition` and a `run_draft` rehearsal before
they are accepted, with errors returned to the AI; describe rooms (name, read-aloud
text, GM notes, a linked dungeon journal); and run verification. The AI balances
roll expressions, difficulties and consequence text from the table's system and
the sheets; the core stays independent of RPG systems and only validates format.
Traps show the consequence message and request a roll; nothing applies damage yet.
The step edits the project, not the scene, and is undoable per request.

**Acceptance:** an AI-filled dungeon still passes verification; an invalid free
Smart Object is refused with a reason; undo restores the generated project.

### Stage 5 — Art-dependent patterns and theme slots

**Scope:** lever gate, counter lever, torch trio, torch passage and chest; lever,
torch and chest theme slots; availability and skip reasons in the form and report.

**Acceptance:** with art, each pattern is placed, proven and playable at the table;
without it, the pattern is unavailable and the dungeon is still solvable.

### Stage 4 — Engine proof and provenance inspection

**Scope:** a GM **Verify mechanisms** action that rehearses every gate; Selection
panel provenance with a locate action; a mission overview of rooms and gates.

**Acceptance:** verification reports each gate's result without changing the
project or scene. Deleting a key element makes verification report the broken gate.

### Stage 6 — Partial re-roll and pinned rooms

**Scope:** re-roll mechanisms or lighting alone through their streams; pin rooms;
preserve objects that are not in provenance.

**Acceptance:** re-rolling mechanisms leaves geometry and the GM's own objects
unchanged; pinned rooms keep their contents; conflicts are explained, never
resolved silently.

### Stage 7 — Extension contracts

**Scope (pending decision):** GM campaign templates tagged as patterns with role and
sockets; a validated host contract through which system packages contribute
patterns and fill encounter or treasure slots; prefab rooms from **My objects**.

## Owner decisions

Recorded on 2026-12-05; they supersede the earlier pending list.

1. **Entry point.** A **Procedural maps** button in the top bar of a
   redesigned Map Builder (stage 0), inside a project, reusing its library,
   autosave and undo.
2. **Layout types.** Dungeon, cave and hybrid, all in stage 1 (extended by
   decision 9).
3. **AI fill.** The table assistant fills the dungeon with Smart Objects in free
   flow, preferring catalog patterns whenever one fits. Free Smart Objects are
   validated and rehearsed like any blueprint. The deterministic invariants apply to
   the generator; the AI step is an ordinary, undoable assistant request.
4. **Balance.** Gravewright is not tied to one game. The AI balances from the
   table's system and the player characters' sheets; the core keeps no game rules.
5. **Traps.** For now they show the consequence message and request a roll; the GM
   applies any effect. Automatic effects need a later system-package contract.
6. **Textures and sprites by AI.** Postponed.
7. **Provenance** stays in the optional `procedural` document field; **re-roll**
   after manual edits replaces the content after confirmation until stage 6; **no
   bundled art** (superseded by decision 14); **system packages** may contribute patterns in stage 7.
8. **Materials** (added the same day, before stage 1). The generation modal offers,
   for each material slot (floor, wall, door): **Default**, which leaves the
   elements without an image so they use the builder's default appearance (solid
   floor color, plain wall, native door); or an **image**, either already in the
   project's library (image or family) or uploaded right there through the normal
   import. The choice is per slot; Default is preselected. The recipe stores the
   choice as `null`, an asset ID or a family name; campaign archives remap asset IDs
   like any other document reference.
9. **Map types and algorithms** (added on 2026-12-05, after stage 1). The generator
   offers twelve types, each with the algorithms the owner chose: traditional
   dungeons (Delaunay + MST + A*), caves (cellular automata + flood fill), hybrid
   dungeons (BSP + cellular automata + A*), castles (BSP + shape grammar), temples
   (graph grammar + BSP), catacombs (random walk + MST), labyrinths (randomized
   Prim or Kruskal), ruins (WFC + noise), forests (simplex noise + Poisson disk),
   cities (Voronoi + winding avenues + shape grammar), world maps (fractal noise + Voronoi
   + erosion) and puzzle dungeons (graph grammar + constraint solver). Puzzle
   dungeons carry stage 2's locks, plates, traps, secret doors and shortcuts.
10. **Refinement, variants and object slots** (added on 2026-12-06). The owner asked
    to refine the twelve types and their algorithms, with caves visibly more
    organic; to pick the type from a select box; to give every type **variants**
    (subpresets) that are unique to it (a fire cave differs from an ice cave); and
    to give every type its own **material slots**, objects included (a forest takes
    trees, rocks and slopes), each accepting the project's existing asset families
    wherever they fit. This extends decision 8: every slot still offers Default or
    an image or family, and decoration slots without a simple default shape are
    left out until art is chosen.
11. **Optional features, more objects, no art means no object** (added on
    2026-12-06, after decision 10). Every object slot and the water, thickets and
    rubble have a checkbox that includes them or leaves them out. Each type offers
    a wider set of objects (barrels, crates, chests, tables, braziers, webs, logs,
    stumps, flowers, mushrooms, reeds, crystals, stalls, carts, benches, lamps,
    pews, candles, coffins, hay, towns, ships…). The owner then decided that **an
    object with no art provided is not drawn at all**: the map keeps its basic
    layout. This replaces the default object shapes of decision 10 (painted
    canopies, boulders, plain columns, basins, capital markers); surfaces keep
    their default colors.

12. **Optional surfaces, entrances and water coverage** (2026-12-06). Only
    `recipe.BASE_SLOTS[type]` is required. All other materials can be omitted,
    including harbor water, walls, roofs and biomes. `options.py` cuts exterior
    openings and adjusts liquid coverage, with actual coverage and capacity
    warnings in the report. `entrance` accepts none/auto/north/south/east/west;
    `waterPercent` accepts null (variant default) or integers 0–100 of the whole
    map. World maps adjust sea level and keep a base ground surface beneath
    optional biomes. `lighting: "none"` suppresses all lights; `mechanisms`
    controls puzzle locks and their regions independently of plate artwork.
    No doors or walls means no puzzle locks. The editor offers a base-only
    shortcut. Generator metadata is version 3; `RANDOM_VERSION = 2` preserves
    existing layout streams. Existing documents and provenance stay readable.
    See the user guide for cell-area precision and enclosed-terrain limits.

13. **Exterior approaches and natural water** (2026-12-06). Generator metadata
    is version 4; layout randomness remains version 2. `entranceStyle` selects
    a path, stairs or bridge from the opening to the selected map edge. The
    approach follows exterior space and respects emitted walls and decorations.
    `shore.py` rounds liquid boundaries and measures their area, compensating
    the cell selection for smoothing. `waterBanks` and `waterDepth` independently
    enable banks and deeper-water shading. `dryRoutes` reserves connected land
    between room anchors, excludes nearby props and verifies the emitted walls;
    it can reduce attainable water coverage. `waterCrossings` selects none,
    bridges or shallow crossings, routed around walls while retaining door and
    puzzle states. Crossings retain the water underneath. Dry routes and
    crossings do not apply to world maps. These are ordinary editable floors,
    with stable provenance and no system-specific movement penalties. Recipes
    persist all choices. The next requested stage is map manipulation through
    the existing MCP integration, described in [MCP](mcp.md).

14. **Procedural maps and licensed asset packs** (2026-12-12). The owner
    authorized bundling free map assets with credits and requested varied room
    shapes, smoother terrain, editable backgrounds, clearer errors and controls
    appropriate to each map type. The entry point is **Procedural maps**.
    Generator metadata is version 5; layout random streams remain version 2.
    Traditional dungeons include circular, oval, octagonal and cross-shaped
    rooms alongside rectangles, with matching floor and collision geometry.
    Chambers smaller than five cells on either side retain rectangular shapes
    to leave space for door approaches.
    Open-world coasts, banks and biomes use interpolated field contours instead
    of rounded cell steps. Water coverage is calibrated against polygon area;
    constrained indoor and dry-route shores retain their protected boundaries.
    World biomes keep smoothing when water coverage is explicit. The optional
    `backgroundColor` recipe field accepts null (theme default) or `#RRGGBB`;
    it overrides the document background and untextured full-map base layers.
    World maps need no user-supplied room count and skip indoor room-density
    validation. Existing saved geometry and provenance remain readable.
    Bundled art is an optional import into the campaign library, with credits
    and license notices; restricted free downloads are not redistributed.

## Out of scope

- Generation during play or endless dungeons; generation is an authoring step.
- Textures and sprites created by the AI; postponed by the owner.
- Multi-level dungeons; they depend on cross-scene transfer (Smart Objects stage 8B).
- Monsters, damage, checks and loot; they belong to system packages.
