# Floors integrated with maps

[Documentation](../README.md) · [Português](../pt-BR/scene-levels-plan.md)

## Product decision

Floors reuse the existing map tree. A floor is an ordinary scene, with its own
raster, grid, objects, tokens, environment, permissions and Builder project.
`Scene.parent` identifies its base map; `Scene.floor` records height bounds and
alignment offsets. An empty placement keeps the existing ordinary-submap meaning.
World → city and building → upper floor therefore share one directory without
pretending they have the same spatial relationship.

This replaces the earlier proposal for a separate Scene Levels top-bar context,
left inspector and rose accent. Those controls and F8 binding have been removed.
Edit Scene remains on the chosen scene's context menu. Relationships are edited
in the existing shared modals from Scenes.

## Authorized stabilization exception

The owner explicitly included cross-map opening visibility, composed map views,
automatic stairs and local activation in this work before the first stable
release. These are the bounded exception to the feature freeze in
[`AGENTS.md`](../../AGENTS.md). The API is not frozen; changes still follow the
contract, authorization, compatibility and validation requirements. This exception
does not authorize further product expansion.

## Delivered

- Configure an existing map as a floor without copying or resampling it. Its
  content, IDs, scale and grid stay unchanged. Height bounds and X/Y offsets are
  metadata; changing them does not silently reposition authored content.
- Add a floor using an existing map or the normal empty, upload, Map Builder and
  Universal VTT flows. New floor creation and attachment are atomic. A changed
  parent or conflicting range fails without leaving an unrelated map or files.
- Display floor elevations in the scene tree, ordered by elevation. Ordinary
  submaps retain their existing behavior. Edit, visibility, activation, export,
  permissions, drawing and lighting all use the normal scene workflows.
- Transfer tokens through the directory. Arrival defaults account for physical
  scale, grid origin and base-pixel alignment; the GM can adjust coordinates and
  choose followers. The server checks ownership, limits, revisions, occupancy and
  destination access. Formation and token identities are preserved.
- Share one encounter across related maps without changing its identity, round,
  turn or history. Players receive only combatants visible from their current map.
  Conflicting encounters and relationship edits that strand combatants are refused.
- Remove a floor relationship with the shared confirmation, keeping the map as
  an ordinary submap. Removing a map itself still uses normal scene removal.
- Convert legacy SceneLevel content only after an explicit confirmation. Objects,
  tokens and cards retain IDs; environment, exploration, permissions and generated
  artwork are preserved. Transparent rasters retain the former floor background.
  Active viewing destinations follow the converted map; old preferences do not
  pull someone away from a different map. Files roll back with failed conversion.
- Keep unconverted levels accessible through View existing floor in the scene
  context menu. Their public API and spatial behavior remain available until
  conversion. Opening the application does not convert campaign data.

## Spatial behavior

- **Floor openings** on the scene context menu edits floor/ceiling surfaces and
  openings in the shared windows, with a geometry preview. Surface coordinates
  use that map's pixels; heights use the building's common physical unit.
- Authorized walls, surfaces and token volumes are transformed into the viewed
  map's coordinates using physical scale, grid origin and base-pixel offsets.
  Every crossed boundary needs an enabled floor surface admitting the ray.
  Basements sort below the base at zero; the base extends to the next upper floor.
  Its lower bound is zero when basements exist, otherwise unbounded.
- Visible tokens on related maps are projected as read-only tokens. Lower-map
  artwork arrives as one authenticated, clipped PNG, never as the original asset
  URL. Solid nearby floors obscure lower artwork; their openings can reveal it.
  Permissions, fog, walls, observer range and intermediate floors remain enforced.
  Closing openings or revoking access removes the projection and invalidates old
  raster URLs.
- **Stairs** creates paired rectangular presence regions atomically, with an
  optional return link and controller following. Existing regions can also be
  linked in their editor. Entering a stair region during an authorized token move
  transfers that token at the first crossing. Destination access, scale, bounds,
  walls and occupancy are checked before committing. Arrival does not trigger a
  return trip until the token leaves and re-enters the landing.
- Automatic transfers preserve the shared encounter, token identity and revision
  rules. Repeating the same movement receipt does not transfer again. Streamers
  remain read-only. Archive import remaps stair references and arrival ledgers;
  missing destinations remain inert and cannot authorize a transfer.

## Stabilization limits

The raster uses a conservative bounded mask and a maximum 512-pixel dimension;
very narrow openings can remain hidden. Tokens use sampled volume visibility,
not partial sprite clipping. Placed images/effects on other maps are not composited,
no new exploration is recorded through an opening, and native light/audio engines
remain local even though spatial channel queries can cross related maps.
Additional canvas authoring tools and expansion of those rendering contracts are
outside this delivery and remain deferred during the feature freeze.

## Validation and implementation

The implementation lives in `maps/scene_floors.py`, `maps/legacy_floors.py`,
`maps/scene_floor_geometry.py`, `maps/building_visibility.py`,
`maps/building_raster.py`, `maps/floor_transitions.py`, the scene-floor/stair
windows under `maps/static/gravewright_maps/`,
`combat/scene_context.py` and the existing map creation services. Migration 0028
adds only the default-empty floor metadata field; it does not convert private data.

Focused Django suites cover relationships, creation sources, archives, rollback,
legacy conversion, transfer, combat, permissions and event invalidation. Node
checks cover coordinate round trips and directory behavior. The isolated browser
scenario `tests/e2e/scene_levels.py` exercises the real directory, all four sources,
player following and conversion, with English, Portuguese and Spanish forms at
1440px and 390px. The isolated `tests/e2e/floor_spatial.py` covers visible pixels, revoked
openings, native stairs, player following, combat and localized windows. Existing
SDK spatial/raster tests remain in `module_api.py`.

Original investigation used checkout `469d7aef`. The board/controller fixes from
that investigation remain: floor identity scopes legacy environment revisions,
old projections are rejected and selection is cleared on context changes.
