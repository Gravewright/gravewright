# Data methods

[Documentation index](../README.md) · [Português](../pt-BR/api.md) · [Module API](module-api.md) · [Packages](modules.md)

This page is the second part of the [module API](module-api.md): the methods a module uses to read and
change the data of the table. They are in the same `api` that `setup(api)` receives, in the area of the
same name.

```javascript
export default {
  setup(api) {
    api.actors.addButton('Count', async () => {
      const actors = await api.actors.list();
      await api.chat.send(`${actors.length} actors`);
    });
  },
};
```

Every call goes to the server with the session of the person who has the page open, and the server checks the
permissions and filters what that person may see. A module in a player's browser can only do what that player
could do.

## Methods and payloads

Every area below has `state(payload = {}, options)` and the listed methods, normally with the signature
`(payload = {}, options)`; `travel` and `objects` have only the listed ones. The full registry is
[`contracts/frontend.json`](../../gravewright/modules/contracts/frontend.json), and `api.capabilities()` returns
a copy of it, without a request and without granting anything.

| Area | Methods |
| --- | --- |
| `actors` | `create`, `update`, `delete`, `setPermissions`, `saveSheet`, `createFolder`, `updateFolder`, `deleteFolder`, `deleteAsset` |
| `visibility` | `query`; [surfaces and cross-level visibility](#surfaces-and-cross-level-visibility) |
| `tokens` | `place`, `move`, `transfer`, `remove`, `duplicate`, `setHidden`, `setVision`, `configure`, `addCondition`, `removeCondition`, `setDeathMarker`, `clearDeathMarker`; see [Death markers](#death-markers) |
| `scenes` | `update`, `move`, `delete`, `activate`, `navigate`, `createFolder`, `updateFolder`, `deleteFolder`, `exportUniversalVtt` |
| `objects` | `list`, `update`: walls, lights, images and the rest of the scene layers |
| `travel` | `read`, `update` |
| `journals` | `resources`, `resolve`, `create`, `update`, `delete`, `move`, `setAccess`, `present`, `createFolder`, `updateFolder`, `moveFolder`, `deleteFolder`, `setStatus`, `setObjective`, `assignCharacters`, `createBoardQuest`, `addQuest`, `removeQuest`, `pinQuest`, `reorderQuests`, `roll`, `reset`, `setPrerequisites`, `restoreRevision`, `restoreDeleted`, `purgeDeleted` |
| `items` | `create`, `update`, `delete`, `duplicate`, `setPermissions`, `createFolder`, `updateFolder`, `deleteFolder` |
| `combat` | `add`, `remove`, `configure`, `setInitiative`, `rollInitiative`, `rollInitiativeBatch`, `toggle`, `moveUp`, `moveDown`, `setTurn`, `nextRound`, `previousRound`, `start`, `stop`, `nextTurn`, `previousTurn` |
| `clocks` | `create`, `update`, `advance`, `reset`, `delete` |
| `trade` | `create`, `update`, `delete`, `addEntries`, `updateEntry`, `removeEntry`, `buy`, `sell`, `take`, `takeMoney`, `split`; read `goods` |
| `clues` | `create`, `update`, `advance`, `reset`, `reveal`, `hide`, `delete` |
| `mindmaps` | `read`, `resources`, `resolve`, `create`, `update`, `node`, `delete` |
| `cards` | `define`, `instantiate`, `create`, `draw`, `shuffle`, `reset`, `deleteDeck`, `discard`, `return`, `give`, `place`, `take`, `flip`, `move` |
| `audio` | `updateTrack`, `deleteTrack`, `createPlaylist`, `updatePlaylist`, `deletePlaylist`, `createSpatialSound`, `updateSpatialSound`, `deleteSpatialSound`, `play`, `pause`, `stop`, `seek`, `setVolume`, `startScore`, `pauseScore`, `resumeScore`, `stopScore`, `nextScore`, `previousScore` |
| `compendiums` | `create`, `configure`, `read`, `delete`, `add`, `remove`, `import`, `setPermissions` |
| `mapBuilder` | `read`, `save`, `generate`, `update`, `sync`, `adopt`, `assetPacks`, `importAssetPack` |
| `blueprints` | `capabilities`, `save`, `templates`, `readTemplate`, `saveTemplate`, `deleteTemplate`, `test`, `testDraft`, `control` |
| `library` | `createFolder`, `updateFolder`, `deleteFolder`, `move`, `delete` |
| `ownership` | `read`, `update`; `state`/`read` require `{kind, id}` |
| `system` | `call(operation, data, options)`; see [System operations](#system-operations) |
| `chat` | `history`, `send`, `remove`, `clear` |
| `dice` | `roll` |
| `table` | `search`, `lobby`, `updateLobby`, `present`, `presentation` |

`dice.roll` publishes its result in the chat; it is not a calculator. A `sceneId` or `mapId` that differs from
the scene a method is bound to fails with `stale_context`.

A card's ID changes when it changes zone, owner or scene: after `draw`, `discard`,
`return`, `give`, `place` and `take`, continue with the card in the result or in the
new state. `library.state` gives players the images of their scene named `Image`,
without folders.

Players and streamers receive less than the GM in these fields:

| Field | What they receive |
| --- | --- |
| `actorId` in `tokens.state`, `actor_id` in `combat.state` | `null` when the token hides its name from them, they do not control it and they cannot open its sheet. Identify tokens by `id` |
| `visionEnabled`, `visionRange` in `tokens.state` | Only on tokens they control |
| Scene `name` in `scenes.state` | `Scene`. A quest marker's `sceneName` is empty |
| `tracks`, `score` in `audio.state` | Every sound and composition is named `Sound` |
| `spatialSounds` in `audio.state` | `id`, `version`, `trackId`, `enabled`, `loop` and the calculated `effectiveGain`; no position, radius or falloff |

Additional forms:

| Method | Behavior |
| --- | --- |
| `actors/tokens/scenes/journals/items/clocks/clues/mindmaps/trade.list(payload, options)` | Return the collection from the authorized `state` response |
| `actors/tokens/scenes/journals/items/clocks/clues/mindmaps/trade.get(id, payload, options)` | Find an item in that projected collection, or `not_found` |
| `actors.update(id, changes, options)` | Convenience overload; reads current version if `changes.version` is absent |
| `actors.sheet(id, payload, options)` | Read a sheet; supports token context in payload |
| `objects.list(payload, options)` | Read authorized scene layers. Only the GM receives the authored names of walls, lights, particles, shaders and images, and positional sound sources; players read audible sounds from `audio` |
| `travel.read(payload, options)` | Read the travel of a scene: `{enabled, version, day, turn, pace, turns, cell, costs, route, log}`, with what the member knows. `log` entries have `terrains` (`{kind: cells entered}`) and `notes`. Only the GM receives the party's token, the terrains and the encounter tables |
| `travel.update({op, ...}, options)` | Same operations as the **Travel** tool: `configure`, `terrain`, `clock`, `propose`, `cancel`, `go`, `rest`, `encounter`, `note`, `forget`. Players may only `propose` and `cancel`. See [travel rules](modules.md#travel-rules) |
| `chat.history(payload, options)` | Read visible messages |
| `chat.send(payload, options)` | Send `{text, sceneId?}` through native chat processing |
| `chat.remove(id, options)` / `chat.clear(options)` | Delete one/all visible-domain messages under native moderation rules |
| `compendiums.read({packId, id}, options)` | Read one entry using current table access; retain its compendium document/envelope |
| `compendiums.read({packId, ids}, options)` | Read 1–100 unique IDs and return `{entries: [...]}` in requested order; missing entries fail the whole batch |
| `dice.roll(expression, payload, options)` | Roll and publish; payload supports `repeat`, `label`, `visibility`, scene context |
| `table.search(query, options)` | Search documents with at least read access. Options accept `kind` (`actor`, `item`, `journal`, `quest`, `quest_board`, `scene`, `compendium`) and `recent` (up to 12 `{id, type}` references with an empty query). Results include authorized `snippet`, `kind`, and `actions`; recent references are revalidated on every request. |
| `table.lobby(options)` / `table.updateLobby(payload, options)` | Read/change native lobby state |

`combat.stop` ends the encounter and clears its participants, initiative, turn and round history. Actors and scene tokens are preserved; add participants again before starting another encounter.

## Writing without losing changes

`actors.update` and the six combat transitions (`nextTurn`, `previousTurn`, `nextRound`, `previousRound`, `start` and `stop`) read the current version when you do not send one. Send the version you read to find out whether someone else changed the document first:

```javascript
const current = await api.actors.get("<actor-uuid>");
const requestId = crypto.randomUUID();
await api.actors.update(current.id, {
  name: "Renamed actor",
  version: current.version
}, { requestId });
```

Methods that write send a generated UUID `requestId` unless supplied. Commands using native receipts deduplicate retries with the same ID; reuse it only when retrying the same logical command, and generate a new ID for a new change. A stale entity `version`/`expectedVersion` can still produce `conflict`. Not every method works like that: the lobby and message removal use no receipt.

`options.signal` cancels a pending call and `options.timeoutMs` gives it a deadline. Check `error.code`, not the
text: the codes are in [Errors](#errors). When the server explains a refusal, the explanation is in
`error.message`.

## Following changes

`onChange(fn)` of an area runs once with the current state and again after each change that alters what this member
sees.

| Area | What `fn` receives |
| --- | --- |
| `actors`, `tokens`, `scenes`, `journals`, `objects` | The same as `state()` (`list()` in `objects`), plus `tableId` and `sceneId` |
| `items`, `combat`, `cards`, `audio`, `compendiums`, `trade`, `clocks`, `clues`, `mindmaps` | `{module, state, tableId, sceneId}`, with the same as `state()` in `state` |
| `travel` | The same as `travel.read()` |

- Close changes can arrive together. Compare with what you have instead of counting calls.
- A player is not told that something they cannot read was created, changed or deleted.
- The state arrives again after a reconnection and when the person opens another scene.
- `api.chat.onMessage` and `api.dice.onRoll` receive messages and rolls one by one.

## Batch initiative

`combat.rollInitiativeBatch(payload, options)` atomically rolls package-prepared
expressions, updates initiative, and publishes grouped chat results. It is GM-only
and uses the native dice grammar; RPG-specific preparation stays in the package.

```js
const result = await api.combat.rollInitiativeBatch({
  sceneId,
  version: combat.version,
  selectFirst: true,
  label: "Initiative",
  entries: [{
    tokenId,
    expression: "2d20kh1+(3)",
    visibility: "public",
    source: {
      actorVersion: sheet.version,
      sheetVersion: sheet.sheetVersion,
      tokenVersion: token.version
    }
  }]
}, {requestId, signal});
```

Supply 1–64 unique current participants. Each entry has exactly one `tokenId` or
`actorId`, a concrete expression of 1–512 characters, optional `visibility`
(`public` by default, or `gm`), and `source`. Actor and sheet revisions are always
required; token revision is required only for token participants. For independent
tokens, `actorVersion` still comes from the actor metadata and `sheetVersion`
comes from the token sheet. A linked token uses the actor sheet revision.
The host checks every source and the encounter revision before drawing any dice.
A stale source or encounter rejects the whole request with `conflict`.

Results must be finite numbers between −1,000,000 and 1,000,000. The batch is
limited to 128 KiB of input, 4,096 compiled nodes, 1,024 initial dice, 2,048 generated
dice facts and 1 MiB of serialized dice results; individual grammar limits also
apply. The optional `label` is plain text up to 48 characters, defaulting to
`Initiative`. There is no client-provided result, random source or recipient list.

The host sorts once with stable ties and increments the encounter revision once.
By default the current participant is preserved. `selectFirst: true` selects the
first participant only if combat is already active; it does not start combat,
advance a round, or tick conditions/effects. Round, encounter identity and history
are preserved. Hidden participants/tokens and direct actors with restricted
ownership force GM visibility. Results are stored
in at most two messages, one per audience, consuming one chat allowance per
message. Each `roll.batch` entry supplies its own `expression`, `label` and native
`result`; existing homogeneous dice batches remain supported.

The return value is the current authorized combat projection plus
`batch: {requestId, version, replayed, results, messageIds}`. Each result identifies
the token or actor and includes `initiative` and `messageId`. `batch.version` is
the revision accepted by this operation; the top-level `version` describes the
current projection and can be newer on replay. A dedicated private receipt binds
the UUID to its original payload and scene. Replaying requires current GM access,
returns the original outcomes and current projection, and does not roll, consume
quota or publish again. Reusing the UUID with a different payload is rejected.
All persistent outcomes commit together, or all roll back. A retry after a lost
response must keep the same UUID and payload; do not switch to individual rolls
or allocate a new UUID unless an explicit rejection proves no batch committed.

## Death markers

`api.tokens.deathMarker` shows a mark over scene tokens. The core never decides that somebody died: the GM, the system or a module does, by any rule. The marker is the only record of a token's defeat, so combat reports that token as `defeated` and skips its turn; it stays until removed, also after combat ends.

| Call | Result |
| --- | --- |
| `get(tokenIds)` | `{[tokenId]: state or null}` for tokens the caller can see |
| `set(tokenIds, options?)` | `{markers, changed}`; `changed` lists the tokens this call altered |
| `clear(tokenIds)` | `{markers, changed}` |

`tokenIds` is one ID or 1 to 100 IDs. A call applies to every token or to none. `set` replaces the whole state: an omitted option returns to its default. Repeating a call changes nothing and announces nothing. No version is sent: the last call wins.

| Option | Accepts | Default |
| --- | --- | --- |
| `icon` | `"icon:<id>"` from the [icon catalog](../../gravewright/web/static/gravewright_web/vendor/rpg-icons/catalog.json) or `"icon:phosphor/skull-bold"`, or `"asset:<id>"` from the campaign's map library. URLs are refused. | The mark the GM chose for the campaign |
| `scale` | 0.2 to 1, relative to the token | `0.6` |
| `grayscale` | `true` or `false`; `false` also keeps the token's brightness | `true` |
| `label` | 1 to 80 characters, shown as written | "Dead" in each reader's language; the state holds `null` |

A state has `icon`, `iconUrl`, `scale`, `grayscale` and `label`; `tokens.state()` rows carry it as `deathMarker`. Players may read it for tokens they see and can never change it. Library images used as a mark are readable by players only while a visible token in their scene shows them. Errors are `invalid_data`, `not_found` (missing, hidden or foreign token), `permission_denied` and `stale_context` (inactive module or another scene).

To follow it, use `api.tokens.onChange`: each token carries its current `deathMarker`.

A module acts with the permission of the member whose browser runs it, so it must be active at the table and running in the GM's page.

```javascript
await api.tokens.deathMarker.set([tokenId], { label: 'Destroyed', scale: 0.5 });
api.tokens.onChange(({ tokens }) => {
  const dead = tokens.filter(token => token.deathMarker);
});
```

[example.wound-death](../examples/example.wound-death/main.js) is a complete module with its own rule. It is source only: nothing installs or activates it.

## Movement gates and scene transfer

SDK 1.0 includes `blueprints.capabilities({})`, returning native event/node types and
limits for the campaign GM. `movement:beforeEnter` is a region event. Its graph
accepts `event`, `stopMovement`, `condition`, `sequence`, `property`, `compare`,
`all`, `any`, `compareValue` and `eventContext`; it cannot mutate resources or wait.
A connected `stopMovement` stops the token centre just outside the first rectangular
region boundary. Segments, intersection distances and stable region IDs determine
order. Heights, filters, disabled regions and paused automation are respected.

Both drag preview and committed `tokens.move` use the gate. Only the accepted
prefix is collision-checked, saved, passed to presence graphs and explored. A
wall before the stop still blocks movement. A stopped acknowledgement includes
`stopped: true`. Tangency does not enter; a token already inside can leave. Gates
use scene pixels for regions and native grid coordinates for token paths, on square
and hexagonal grids. This event is distinct from ordinary post-move presence events.

```javascript
await api.tokens.transfer({
  mapId: sourceSceneId,
  destinationSceneId,
  destinationLevelId: upperFloorId,
  tokens: [{ id: tokenId, expectedVersion }],
  gridX: 2, gridY: 3,
  formation: 'preserve',
  followUsers: [playerUserId],
}, { requestId });
```

Only the GM can transfer 1–100 controlled, unlocked tokens. All must be on the
GM's selected floor of the source scene with the supplied versions.
`destinationLevelId` explicitly selects a floor in the destination scene; `null`
selects its base floor. Omitting this optional field preserves the existing
cross-scene behavior: the destination uses the GM's selected floor there. To travel
between floors of one scene, pass the same scene ID for `mapId` and
`destinationSceneId`, with a different `destinationLevelId`. The same source and
destination floor is rejected.

The first token anchors the destination; formation offsets are preserved in grid
coordinates for unrelated scenes and in physical units for related floor maps.
UUIDs, actor links/snapshots, conditions and ownership stay intact.
Elevation becomes the destination floor's `bottom`, or `0` for the base floor.
Bounds, walls and occupied cells on the destination floor are checked for the
entire group. Any failure rolls back tokens and navigation. Travel between floors
of the same scene preserves its encounter, initiative and turn. Maps linked as
floors of the same building also share the encounter; their destination elevation
uses `floor.bottom`. Conflicting encounters are rejected. Travel between unrelated
scenes is refused if either scene has an active encounter or a selected token
remains in either roster; remove those participants explicitly first.

`followUsers` contains campaign player user IDs; `[]` moves no viewers. Selected
players' scene and floor destinations persist in the same transaction; other
players and the GM keep their viewing selections. A private scene or floor cannot
receive following players. Departure/arrival presence runs within the transaction;
conflicting departure mutations abort instead of being overwritten. Retrying the
same `requestId` and payload returns the original
`{sourceSceneId, sourceLevelId, destinationSceneId, destinationLevelId, transferredIds, versions}`
without moving or running presence again, even after the GM changes their viewing
floor. Floor IDs are `null` for the base floor; different retry payloads conflict.
The explicit destination fields permit this operation to cross scenes and floors;
they do not relax ordinary `sceneId`/`mapId` scoping.

## Parameterized blueprint subgraphs

`blueprints.subgraphs.v1` adds template definition version 2 and the `invoke`
authoring node. The blueprint itself remains version 2. `saveTemplate` and
`readTemplate` retain their signatures; the saved template's `version` is its
optimistic revision, distinct from `definition.version`.

```javascript
const definition = {
  version: 2, bindings: [],
  subgraph: {
    graph: {nodes: [{id: 'message', type: 'showMessage', x: 0, y: 0,
      text: 'The gate responds.', audience: {scope: 'players'}}], edges: []},
    parameters: [{id: 'text', label: 'Message', type: 'text',
      default: 'The gate responds.', path: ['nodes', 0, 'text']}],
    inputs: [{id: 'input', kind: 'execution', targets: [{node: 'message', input: 'input'}]}],
    outputs: [{id: 'next', kind: 'execution', sources: [{node: 'message', output: 'next'}]}]
  }
};
const {template} = await api.blueprints.saveTemplate({
  templateId: crypto.randomUUID(), expectedVersion: 0,
  name: 'Gate message', description: '', definition
});
const invocation = {
  id: 'call', type: 'invoke', x: 200, y: 100,
  templateId: template.id, templateVersion: template.version,
  definition: template.definition, bindings: {}, parameters: {text: 'The gate opens.'}
};
// Add invocation to an event graph and connect execution to its input port.
```

Each input maps to internal targets; each output maps to internal sources. A port
has `kind: 'execution' | 'data'`; data ports also require a compatible native
`type`. Parameters are `boolean`, `number` or `text` and target permitted scalar
positions, without changing graph topology. Native typed resource bindings remain
explicit UUID substitutions. `api.blueprints.capabilities().subgraphs` lists the
formats, supported data types and limits.

Execution edges name the destination port with `input` when it differs from
`'input'`. Data outputs have exactly one source; inputs and execution outputs may
fan out. Version 2 bindings do not declare `self`: native nodes retain their
implicit Self target. An outer parameter may explicitly delegate to a nested
call's parameter through `['nodes', index, 'parameters', parameterId]`.

The server validates the supplied snapshot and expands calls before persistence.
Saved graphs contain ordinary native nodes and an informational `instances` list
with event, invocation ID, template ID/revision and materialized node IDs. Template
identity is provenance, not an authorization claim or a live lookup. Updating or
removing the library template does not rewrite existing instances. To use a new
revision, read it explicitly and save a new invocation under the object's normal
revision checks. The native editor edits the expanded graph; there is no hidden
executable source that can overwrite those edits.

Version 1 whole-element templates remain compatible. Version 2 subgraphs are
authored through the SDK and are not listed in the native whole-element template
picker. Authored variable names and signal names keep their native scope; only
node identities and their control/continuation memory are isolated per call.

Limits: 32 invocations per blueprint, nesting depth 8, 16 ports per direction and
256 KiB per definition. Expansion remains within the native 32 nodes/64 edges per
graph and 128 nodes per blueprint, counting calls as well as expanded primitives.
Recursion, including an indirect call back to
the same template/revision, is rejected. Each invocation has independent native
node identities for counters, once gates and delayed continuations. Movement gates
still accept only their existing pure primitives after expansion.

`blueprints.nativeEvents.v1` adds `scene:activate` and `token:configure` to the
capability catalog. They start native graphs within the triggering command's
transaction and receipt; failure rolls back the command, and retries do not run
the graphs again. Token configuration supplies the existing token/actor context.
Native dispatch permits at most 32 initial element/context invocations per command and
retains the normal graph limits. These triggers are separate from committed facts
consumed through `api.events`.

## Map Builder, automations, library and permissions

| Operation | Payload |
| --- | --- |
| `mapBuilder.state` / `read` | `{}` / `{projectId}` |
| `mapBuilder.save` | `{projectId, expectedVersion, document, folderId?}`; use a new project UUID and `expectedVersion: 0` when creating |
| `mapBuilder.generate` | `{projectId, expectedVersion}`; creates a private scene |
| `mapBuilder.update` / `sync` | `{projectId, expectedVersion, expectedSceneVersion}` |
| `mapBuilder.adopt` | `{sceneId, expectedSceneVersion}` |
| `mapBuilder.assetPacks` | `{}` → `{packs}`; active image modules for the campaign GM |
| `mapBuilder.importAssetPack` | `{moduleId, packId}` → `{assets, classifications, pack}`; campaign copies and credits, no project/scene mutation; reuse `options.requestId` for retries |
| `blueprints.state` | `{sceneId}`; authorized automation network |
| `blueprints.save` | `{sceneId, elementId, expectedVersion, expectedProjectVersion, blueprint}` |
| `blueprints.templates` / `readTemplate` | `{}` / `{templateId}` |
| `blueprints.saveTemplate` / `deleteTemplate` | `{templateId, expectedVersion, name, description, definition}` / `{templateId, expectedVersion}` |
| `blueprints.test` | `{sceneId, elementId, expectedVersion, event, tokenId?, blueprint?}` |
| `blueprints.testDraft` | `{document, elementId, event, actorId?, projectId?}`; an authorized linked project supplies the original scene scope for clock, clue and mind-map bindings in the temporary rehearsal |
| `blueprints.control` | `{sceneId, elementId, expectedVersion, action, value?}` |
| `scenes.exportUniversalVtt` | `{sceneId}`; native interchange JSON |
| `scenes.navigate` | `{mapId}`; explicit `mapId: null` resumes following the broadcast in an unbound context |
| `scenes.activate` | `{mapId, playerIds?}`; GM-only. Omit `playerIds` to activate for everyone and clear individual destinations. A nonempty unique array of campaign player user IDs changes only those players' destinations. GM map state includes `players: [{id, name, color, sceneId}]`; other roles never receive this roster. |
| `library.createFolder` | `{name}`; returns `{ok, id}` |
| `library.updateFolder` / `deleteFolder` | `{folderId, name}` / `{folderId}` |
| `library.move` / `delete` | `{assetId, folderId}` / `{assetId}`; native snake_case aliases remain accepted |
| `ownership.read` / `state` | `{kind, id}`; GM-only revision, levels, grants and current members |
| `ownership.update` | `{kind, id, version, permissions, reset?}`; preserves the native bulk-folder/page rules |

Ownership kinds are `actors`, `items`, `journals`, `scenes`, `cards`,
`compendiums`, `tokens`, `pages`, and the `actor-folders`, `item-folders`,
`journal-folders`, `scene-folders` and `compendium-folders` groups. A page ID is
`journalUUID:sectionId`; a compendium folder ID is one of a pack's `folderIds`.
Document folder groups change only documents directly inside the folder, while a
compendium folder changes every pack beneath it, subfolders included. Bulk folder
revisions are opaque strings. A supplied
revision is never replaced by another. Builder updates also verify their generated scene against
an authoritative scene. Rehearsals retain native rollback semantics.

Generating and updating scenes, UVTT export and rehearsals have no client deadline unless `options.timeoutMs`
sets one.

## Merchants and chests

`api.trade` serves [merchants](merchants.md) and [chests](treasure.md). `state()`
returns `{stocks, types, sheets, isGM}`; every stock has `kind`: `"merchant"`, `"chest"`, `"drops"` (the list of a sheet, only for the GM)
or `"loot"` (what a dead token left). `sheets` is
`{actorTypes}` when the system declares [trade rules](modules.md#trade-rules), or `null`. Amounts are whole
hundredths of one unit of currency: `1250` is 12.5. `quantity: null` never runs out.
Players receive open stocks without hidden entries, `assetId` or `version`.
A chest has `open`, no `rate` and `split`, `{count, each}` or `null`; players do not receive the
prices of its entries. One that is `shown` but closed reaches them only as `{id, kind, name, image, open}`.

| Method | Payload |
| --- | --- |
| `create` | `name` and any of `kind`, `description`, `assetId`, `money`, `currency`, `open`; `kind` is `merchant` or `chest`; `rate` for a merchant, `shown` and `actorId` for a chest |
| `update` | `id`, `version` and the fields to change |
| `delete` | `id`, `version` |
| `addEntries` | `id`, `sources` (1–100 of `{itemId}`, `{packId, id}` or `{name, type?}` for an item written there) and optional `price`, `quantity`, `hidden` |
| `updateEntry` | `id`, `entryId`, the entry's `version` and any of `price`, `quantity`, `hidden` |
| `removeEntry` | `id`, `entryId`, `version` |
| `buy` | `id`, `entryId`, `quantity`, `price` and `actorId` |
| `sell` | `id`, `quantity`, `price` and, with trade rules, `actorId` and `itemId`; without them, `name` and an optional `actorId` |
| `take` | `id`, `entryId`, `quantity` and `actorId`, for a chest |
| `takeMoney` | `id`, `amount` and `actorId`, for a chest |
| `split` | `id` and the `count` and `each` that the chest showed |
| `goods` | `id`, `actorId`; read |

`buy`, `sell`, `take` and `takeMoney` are open to every member who can edit the character and reach
the open stock, and `split` to every member who reaches it. `actorId` is optional in `take` and
`takeMoney` without trade rules. `split` returns `conflict` when the shares are different now.
The other changes are GM-only. Without `price`, `addEntries` uses the price that the
item states, as the system declares it or in a field with a usual name such as `price` or `cost`. Changes return identifiers, versions and, for a trade, `quantity` and
`total`, never the stock itself.

Without `actorId`, `goods` returns to the GM what can be added to that stock: `{id, items}`, each with
`{name, from, type, price, source}`, only equipment. With it, `goods` requires trade rules and returns `{id, actorId, money, step, items}`. Each item has
`{id, name, type, quantity, lot, price}`: `quantity` counts whole lots of `lot` pieces, and
`price` is what the merchant's share is taken from, or `null` when it cannot be sold. In a
trade, `price` is always the price of one as the member saw it: a different current price
returns `conflict`. `actorId` is optional in `buy` without trade rules. The merchant pays
`price × quantity × rate / 100`, rounded down to a multiple of `step`.

`actorId` turns a chest into the `drops` of that sheet, and `null` turns it back into a closed chest.
A sheet with drops already returns `conflict`. Setting a [death marker](#death-markers) creates the
token's `loot`, and the token's own projection then has `loot: {stockId, look}`, for the GM also with
`open` and `shown`. `take`, `takeMoney` and `split` work on it like on a chest.

Merchants and chests on a map are the `stockPins` of `objects.list()`: `{id, kind, stockId, x, y, size,
label, image}`, with `size` in grid cells, `look` (`closed`, `open` or `empty`) for a chest, and for
the GM also `version`, `open`, `shown` and `covered`. The GM
changes them with `objects.update({area: "stockPins", action, data})`: `create` takes `{stockId, x,
y, size?}`, `update` takes `{id, version}` with any of `x`, `y` and `size`, and `delete` takes
`{id, version}`. For players, `state()`, `goods` and every trade leave out a placed stock
that they do not see.

## Progress clocks

`api.clocks` serves the same persistent records in the table and campaign
manager. `state({sceneId})` returns campaign clocks plus clocks in that authorized
scene, filtered by current membership. Streamers read the public clocks.

Create accepts `{name, description?, segments?, value?, color?, visibility?, playersCanEdit?,
pinned?, scopeSceneId?}`. Defaults are 4 segments, value 0, `#c9a44c`, `gm`,
false, false and campaign scope. Segments are integers 2–24; progress is 0–segments;
there are at most 128 clocks per campaign. Update accepts those configuration
fields plus the existing `id` and `version`. `advance({id, version, delta})`
accepts an integer delta from -24 to 24 and clamps progress to its valid range.
Reset and delete accept `{id, version}`. Only GMs configure, reset or delete;
players advance only public clocks with an effective `owner` grant (falling back
to `playersCanEdit: true` when no explicit permissions exist). Streamers remain
read-only. Returned clocks expose `canEdit`, `canConfigure` and their saved
scope as `sceneId`.

`description` is optional authored text, defaults to `""`, and must be a string
of at most 4,000 characters. Only GM configuration writes can change it. Omitted
updates preserve it; readers receive it only when the clock is visible to them.

`scopeSceneId: null` persists campaign scope; a scene UUID persists scene scope.
The request's `sceneId`/`mapId` is the viewing context and never relocates a clock.
A method bound to a scene rejects a different non-null `scopeSceneId`. Existing-clock
writes require the saved version; conflicts require reviewing fresh state.
See the
[clock guide](clocks.md) for visibility, pinning and synchronization.

## Clue discoveries

`api.clues` shares persistent discoveries between the table and campaign
manager. `state({sceneId})` returns campaign clues and clues in that authorized
scene. Players and streamers receive only clues with `visibility: "players"`
and `value === segments`; undiscovered clues have no public record, title,
content, ID or placeholder. `gmNotes` is absent from every public projection,
including completed clues. All direct mutations require current GM authority.

Create accepts `{name, content?, gmNotes?, segments?, value?, color?, visibility?,
pinned?, scopeSceneId?}`. Defaults are empty content and notes, 4 steps, value 0,
`#c9a44c`, `players`, false and campaign scope. Names have at most 120 characters;
content and GM notes each have at most 4000. Steps are integers 1–24; value is
0–segments. A single step supports immediate discovery. Each campaign can hold
at most 128 clues, independently of clocks.

Update accepts those fields plus `{id, version}`. `advance({id, version, delta})`
accepts integer -24–24 and clamps progress. `reset({id, version})` clears progress
and preserves visibility; `hide({id, version})` selects GM visibility and preserves
progress; `reveal({id, version})` completes discovery and selects player visibility.
Delete accepts `{id, version}`. Revisions and retry UUIDs follow native receipts;
a former GM cannot replay a private receipt after losing authority.

`scopeSceneId` controls saved scope; `sceneId`/`mapId` supplies viewing context,
as for clocks. The MapBuilder `clueControl` node delegates only its authored effect and
does not grant players direct clue writes. Rehearsals roll back its changes and
notifications. See [clues](clues.md) for usage and node actions.

## Collaborative mind maps and typed resource links

`api.mindmaps` reads shared campaign graphs through each member's current
permissions. It has no implicit current-scene default: `state({})` lists every
accessible map; `state({sceneId})` selects campaign maps plus maps in that scene.
A method bound to a scene keeps that context.

| Method | Payload and result |
| --- | --- |
| `state` / `read` | `{sceneId?}` / `{id, sceneId?}`; the collection envelope / one projected map |
| `resources` | `{query?, kinds?, limit?, sceneId?}`; `{kinds:[{id,label}], resources:[...], truncated}` |
| `resolve` | `{reference}`; one live authorized display row or `null` for missing/denied targets |
| `create` | `{name, visibility?, editorIds?, scopeSceneId?, document?}`; GM-only, defaults to private campaign scope |
| `update` | `{id, version, name?, document?, visibility?, editorIds?, scopeSceneId?}` |
| `node` | `{id, version, nodeId, patch}`; update a topic's supplied fields |
| `delete` | `{id, version}`; GM-only |

`visibility` is `gm` or `players`. `editorIds` contains current campaign player
UUIDs; selected editors can read/edit even a private map when no explicit
document permissions override them. All GMs can edit, and
public visibility grants other participants reading only. Players can change
`name`, `document` and topic fields; configuring scope/access remains GM-only.
Streamers cannot write. Writes return `{id, version, mindmap}` (delete returns
`{id}`), use a dedicated retry receipt and require the saved version for existing
maps. Conflicts require reviewing current state, without replacing the draft's
expected version silently.

A document is `{nodes, edges}`. Topics have UUID `id`, optional `parentId`,
`label`, `notes`, hex `color`, `x`, `y`, `collapsed`, `completed`, and `links`.
Parent links form an acyclic forest. Additional edges are
`{id, from, to, label?}` between existing topics. Topic patches accept these topic
fields except `id`. Limits are 64 maps per campaign, 500 topics/1,000 edges per
map, 16 links per topic/2,048 overall, and 1 MiB per document. Labels have 240
characters, notes 8,000, and coordinates are bounded to ±100,000.

Canonical resource references are exactly `{kind, id, pageId?}`. The
[resource registry](../../gravewright/table/resource_links.py) defines 37 types,
including native numeric IDs, installed compendium entries (`packId/entryId`),
journal pages (`id: journalId` plus `pageId`) and drawings (`sceneId/drawingId`).
Discover kind IDs through `resources`, rather than inferring them from labels.
Search accepts up to 120 characters; `limit` defaults to 80 and is bounded to
1–200. Labels come from current native projections. Authored labels stay literal;
optional `labelKey`/`descriptionKey` identify generated text for Translator.

Missing and denied links are both projected as `{unavailable:true, key}` without
hidden kind/ID/name/URL. Return that opaque placeholder unchanged when editing
other content, or omit it to remove the link. It cannot authorize a new hidden
reference. Reopening resolves permissions again; naming a target or sharing a
map does not grant target access. See [Mind maps](mindmaps.md) for resource types,
collaboration, MapBuilder nodes and typed archive remapping.

## Journal resource links

`api.journals.resources({query?, kinds?, limit?, sceneId?}, options)` searches the
same typed campaign catalog used by mind maps. `api.journals.resolve({reference},
options)` returns `{resource: row | null}` after checking current target access.
Both are read methods, available to authorized players and streamers. Unbound
reads do not inherit the table's broadcast scene; an explicitly mounted scene
remains authoritative.

Rich text retains `gw-journal-doc-v1`, version 1. A reference is an inline atom:

```json
{"type":"gwResourceLink","attrs":{"reference":{"kind":"journal-page","id":"<journalUUID>","pageId":"page_main"}}}
```

Stored references contain only `kind`, `id` and optional `pageId`. Recipient
projections add current display metadata and an opaque `key`; an inaccessible
target becomes `{unavailable:true,key}` without its identity or title. Return
that placeholder unchanged to preserve it during an authorized edit. It is
bound to the source journal and cannot create a new private connection. A
journal accepts up to 512 reference atoms; normal document size and depth limits
also apply. Saving uses the existing journal version and operation UUID.

Resource lookup never changes table presence or navigation. See
[Journals and references](journals.md) for editing, access and portable copies.

## Diary chapters and pages

Diary updates use the existing journal command, expected version and operation
UUID. The `data` payload can include independent chapters, including empty ones:

```json
{
  "chapters": [
    {"id":"chapter_main", "name":"Chapter one", "parentId":null, "sortOrder":10},
    {"id":"chapter_child", "name":"A subchapter", "parentId":"chapter_main", "sortOrder":10}
  ],
  "sections": [
    {"id":"page_main", "title":"A page", "kind":"text", "chapterId":"chapter_child"},
    {"id":"page_loose", "title":"An ungrouped page", "kind":"text", "chapterId":null}
  ]
}
```

Each page belongs to zero or one chapter. Each chapter has zero or one parent
and can contain zero to many pages and subchapters. IDs are local to the journal;
copying a campaign preserves them and does not treat them as resource UUIDs.
Chapter IDs are unique, 1–40 ASCII letters/digits/underscores/hyphens; names are
1–80 characters. The server allows up to 128 chapters, eight hierarchy levels
and the existing 64 pages. Missing parents, cycles and dangling page assignments
are rejected before saving. Chapter sorting uses `sortOrder` within each parent.

Authorized diary projections expose `chapters` alongside `sections`. Private
pages remain filtered, together with chapter branches containing only unreadable
pages. Ancestors of readable pages and genuinely empty branches remain visible.
Page-scoped presentations contain only their page's chapter path. Updates preserve
server-owned hidden pages and the chapter structure those pages require.

Legacy `sections[].category` names receive stable chapter IDs on normalization;
`category` remains a compatibility name mirror. An explicit `chapterId: null`
removes a page's assignment. Older updates omitting `chapters` retain existing
chapters, including empty ones. History and campaign archives retain the tree.

## Journal prerequisites, history and trash

| `api.journals` method | Payload |
| --- | --- |
| `setPrerequisites` | `{journal_id, version, prerequisites: [questId, ...]}`; GM-only, quests of the same campaign, rejects cycles |
| `restoreRevision` | `{journal_id, revision_id, version}`; `version` is the journal's current one |
| `restoreDeleted` / `purgeDeleted` | `{revision_id}`; the ID of the trash entry, not the old journal UUID |

The list of versions and the comparison are in [campaign management](campaign-management.md#preparation-tools);
the module API does not read them. A restoration checks access, prerequisites and attachments again, and a
failure preserves the journal and the trash.

## System operations

`api.system.call(name, data, options)` runs an operation that the campaign's system offers on the server, and
`await api.system.state()` lists the existing ones. The name and the data cannot select another system. Only systems
that come with the VTT have server operations; a system installed as a package does its work in the browser, with
`api.sheet`, `api.database` and the other methods of this page.

The PDF System offers:

| Operation | Data and behavior |
| --- | --- |
| `pdf.read` | `{actorId, tokenId?}`; authorized native sheet plus active `source` |
| `pdf.configure` | `{actorId, tokenId?, source, version, sheetVersion, changes}`; GM-only partial layout configuration |
| `pdf.exportMapping` | `{actorId, tokenId?, source?}`; GM-only portable bundle without PDFs or character values |
| `pdf.applyMapping` | `{actorId, tokenId?, source, version, sheetVersion, bundle}`; GM-only application to an actor or independent token |
| `pdf.diagnostics` | `{actorId, tokenId?, source?, document?}`; saved metadata/calculation diagnostics without writes |
| `preparation.diagnostics` | `{}`; GM-only saved-sheet problems for the preparation dashboard, without reading PDF bytes |
| `pdf.roll` | `{actorId, tokenId?, field, source?, visibility?, sceneId?}`; authorized saved action through native dice/chat receipts |
| `pdf.templates.list` / `read` / `export` | `{}` / `{id}` / `{id}`; GM-only campaign library |
| `pdf.templates.create` / `update` | `{name, bundle}` / `{id, revision, name, bundle}` |
| `pdf.templates.delete` / `import` | `{id, revision}` / `{name, bundle}`; import accepts original JSON text or an existing object |
| `pdf.templates.apply` | `{id, revision, targets:[{actorId, version, sheetVersion, source}]}`; atomic batch, up to 100 actors |

`changes` accepts source-free `manualFields`, `fieldActions`, `fieldBindings`,
`calculatedFields`, token `bindings` and expected `document` metadata. Omitted
sections and current values are preserved. Native calculated-field validation
and cycle protection still apply. Snapshot operations retain the snapshot's
name, permissions and values. JSON imports retain their 1 MB file limit and
reject duplicate keys/nonfinite numbers when supplied as original text.

```javascript
const capabilities = await api.system.state();
const sheet = await api.system.call('pdf.read', { actorId });
const bundle = await api.system.call('pdf.exportMapping', { actorId, source: sheet.source });
const template = await api.system.call('pdf.templates.create', {
  name: 'Reusable mapping', bundle,
}, { requestId: crypto.randomUUID() });
```

PDF.js document inspection, flattened PDF rendering, selection and undo history
remain browser work. Server diagnostics inspect saved bindings/calculations and
an optional caller-observed page descriptor; they do not claim to parse PDF bytes.
See [PDF System](pdf-system.md) for the mapping, calculation and export workflow.

## Files

The methods below take a `File` or `Blob` in `payload.file` and answer what they created, with its `id`.
The ones that download return `{blob, name, contentType, size}`.

| Method | Additional payload |
| --- | --- |
| `scenes.upload` | `{name, settings?, activate?}` |
| `scenes.importUniversalVtt` | `{name, folderId?, builderEditable?}`; use `options.requestId` for native import retries |
| `library.upload` | `{purpose?, folderId?}`; native image/audio/PDF library uploader |
| `library.download` | `{id, kind?: "image" | "audio" | "pdf"}` |
| `actors.uploadAsset` / `downloadAsset` | `{folderId?}` / `{id}`; current system's native asset provider and authorized download |
| `actors.uploadImage` | `{id, kind: "portrait" | "token"}` |
| `audio.upload` | `{name?, purpose?, folderId?}` |
| `cards.uploadAsset` | `{purpose: "card_front" | "card_back"}` |
| `journals.uploadAsset` / `downloadAsset` | `{journalId}` / `{id}` |

Native format, size and complexity limits still apply. Uploads create new files
and have no retry receipt except UVTT import. Persist returned IDs before starting
another import. `onProgress` reports completed bytes, and `signal` cancels work;
disposing a context prevents later progress callbacks. File operations default
to no deadline, with optional `timeoutMs`. Cross-campaign asset IDs are rejected
even when the user belongs to both campaigns.

## Temporary document presentations

`api.table.present({kind: 'actor' | 'item' | 'clock' | 'clue' | 'mindmap', id, tokenId?, targets?}, options)`
requires the GM and an operation UUID. `tokenId` selects an actor's token snapshot;
`targets: null` broadcasts to players, while an explicit player-ID list requires
targeted handouts. A retry reuses its UUID and cannot change recipients.

`api.table.presentation(ticket)` returns `{kind, view, tokenId, expiresIn}`. Tickets last 90 seconds; reads recheck membership,
issuer authority, current document availability and active system variant. The
projection sets `canEdit: false`, omits permissions and scopes actor image access
to the ticket. It never changes document grants or versions. A module sees a presented sheet
with `canEdit: false`, reads only the presented document and cannot add buttons to it. A presented token context may omit scene geometry, so a
private scene need not be exposed to show its sheet. Existing journal presentation
routes and page-audience rules remain in place.

## Per-player access to clocks, clues and mind maps

`api.ownership` also accepts the `clocks`, `clues` and `mindmaps` kinds. Only the GM can read or update their permission settings. Native windows
provide a **Permissions** button with a default for all players and individual
exceptions. `none` removes the document from HTTP state, realtime state, resource
links and open readers; `read` permits viewing only. Clocks and mind maps also
accept `owner`, allowing clock progress or graph editing without GM configuration
powers. Streamers always remain read-only.

Clock visibility and scene access still apply. Clues additionally require completed
discovery and player visibility; notes for the GM never enter player projections.
Mind-map owners may access private graphs, as legacy selected editors could.
Before explicit grants are saved, existing visibility, `playersCanEdit` and
`editorIds` determine access. Saved document grants override those legacy editing
defaults; they do not expose hidden scenes or bypass clue discovery. Changes
increment the document version and use the existing post-commit resource updates.

Existing editing controls stay synchronized with document permissions: changing
mind-map editors or general clock editing updates the policy while preserving
individual exceptions that were not changed.

Tool presentations reuse native read-only windows and recheck the recipient’s existing
permissions on each read. They do not grant tool access. Undiscovered clues, GM
notes and unauthorized mind-map links remain hidden. Revocation closes the window.

## Errors

| Code | Interpretation |
| --- | --- |
| `not_found` | Resource missing or unavailable to this context |
| `permission_denied` | Authenticated user cannot perform the action |
| `invalid_data` | Payload/schema/path/value validation failed |
| `conflict` | Entity, storage, live data or activation revision conflict, or a name already in use |
| `limit` | More than the [module API](module-api.md#limits) or the server accepts |
| `unavailable` | An operation that does not exist here, an incompatible version, or a service failure |
| `cancelled` | Caller cancelled live work |
| `stale_context` | The module was turned off, or the scene or activation is no longer valid |

## Map floor relationships

`api.scenes.setFloor(payload, {requestId?, signal?})` configures an existing map:
`{mapId, parentId, expectedVersion, expectedParentVersion?, floor}`. `floor` is
`{bottom, top, offsetX?: 0, offsetY?: 0}`; finite values are bounded to ±1,000,000,
`bottom < top`, and explicit floor intervals cannot overlap. A base supports up
to 64 directly related floor maps. A floor cannot itself be a base. Offsets use
base-raster pixels; heights use the declared physical units. The map's grid,
objects, artwork and token positions are unchanged. `floor: null` removes only
the physical relationship, retaining the ordinary parent link. Return value is
`{map, floorChanged: true}`. Both operations are GM-only and retry-safe; stale
revisions require a fresh read, never a forced version replacement.

GM scene projections include `floor` (empty object for ordinary maps) and
`parentId`; other roles do not receive this private relationship metadata. Scene
permissions and activation remain authoritative. A building shares one encounter;
ambiguous encounters or relationship changes that would strand combatants fail.
Token transfer between floors scales formation by physical units and uses the
destination's lower elevation. Its arrival coordinates remain explicit.

Map creation accepts optional `layer: {parentId, floor, expectedParentVersion?}`:
JSON for empty maps and Builder projects, serialized JSON in multipart `layer`
for uploads and Universal VTT. A floor destination is validated and committed in
the same transaction as creation. Builder/UVTT inherit base measurement units
while retaining their own raster and grid dimensions. Ordinary layer payloads
remain compatible.

`api.scenes.convertLevels({mapId, expectedVersion}, {requestId?, signal?})` performs
the explicit legacy conversion, returning `{mapId, version, levels: true,
layers: true, convertedLevels: [{levelId, mapId}]}`. Native UI uses one removal
confirmation before replacing legacy entries. It preserves content identities,
environment, permissions and artwork, and redirects active viewers only. It does
not run as a schema migration. Converted surface data participates in the map
relationship's spatial visibility. A family containing unconverted legacy levels
retains its legacy spatial behavior until those levels are explicitly converted.

`api.scenes.createStairs(payload, {requestId?, signal?})` is GM-only and creates two
presence regions in one transaction:

```javascript
await api.scenes.createStairs({
  mapId: sourceSceneId, name: 'Main stairs',
  geometry: {shape: 'rect', x: 70, y: 70, width: 140, height: 140},
  destinationSceneId,
  destinationGeometry: {shape: 'rect', x: 210, y: 70, width: 140, height: 140},
  expectedSourceVersion, expectedDestinationVersion,
  bidirectional: true, followController: true, enabled: true
});
```

Coordinates are local map pixels. Both maps must belong to the same building,
use compatible physical units and accept the region within their bounds. The
response is `{source, destination, mapVersions, floorTransitions: true}`; each
region projection includes `sceneId`. Reusing the same receipt and payload does
not create duplicate landings. A stale map revision rejects the whole pair.

Existing rectangular presence zones can set
`region.transition: {destinationSceneId, destinationRegionId, followController}`
through the normal zone update; `null` removes the link. `enabled` controls the
zone. Links are directional: a return trip requires a link on the destination.
A validated controlled-token move stops at the first entered stair region and
atomically transfers that token, preserving the shared encounter. The destination
must be accessible, enabled and accept the token under its filters, elevation,
bounds, walls and occupancy. Controller following changes only the moving
player's persistent destination. Arrival gates prevent immediate return until
that token leaves and re-enters the landing.

Movement responses include the projected `mapId` and, when traversal occurs,
`floorTransition: {sourceSceneId, destinationSceneId, sourceLevelId: null,
destinationLevelId: null, transferredIds, versions, followedController}`. A client
must not apply destination `tokens` to its old source board. Retrying the original
movement receipt remains safe after the viewer changes maps. This does not grant
players access to the GM-only explicit transfer command.

For related maps without legacy levels, `visibility.query` also accepts an
authorized target in the same building. XY geometry is transformed by physical
scale and base-pixel alignment; Z uses the common physical unit. Each intervening
floor boundary must admit the ray through an enabled surface, and private or
incompatible-unit floors block it. Both maps' fog, walls and range apply.
Read-only cross-map tokens include `originSceneId`, `crossLevel: true` and
`canControl: false`, with coordinates and footprint expressed on the viewed map.
`crossLevelRaster` supplies one authenticated, revision-bound PNG compositing
visible lower maps in that same coordinate frame. Solid nearer floors hide deeper
artwork, openings may reveal it, and old URLs fail after relevant state changes.
No original map-asset URL or private floor configuration is sent to the player.

## Scene levels

This compatibility API serves unconverted legacy content. New native floors are
ordinary maps configured through the relationship contract above.

`api.scenes.levels` provides `state`/`list`, `create`, `update`, `remove`, `select`
and `assign`. These methods use `(payload, {requestId?, signal?})`; reuse a request
ID only to retry the same command. They return `{sceneId, version, selected, levels}`.
`levels` contains authorized `{id, name, bottom, top, visibility, version}` entries;
`selected` is a level ID or `null` for the implicit base. `version` at the top is
**the scene revision**, while each entry has its own revision. `list` and `state`
are authenticated GET reads, including for streamers.

| Method | Payload in addition to `sceneId` |
| --- | --- |
| `create` | `{expectedVersion: sceneVersion, name, bottom, top, visibility?: 'gm'}` |
| `update` | `{levelId, expectedVersion: levelVersion, name?, bottom?, top?, visibility?}` |
| `select` | `{levelId}`; `null` returns to the base level |
| `assign` | `{levelId, objects?: [{id, expectedVersion}], tokens?: [{id, expectedVersion}]}` |
| `remove` | `{levelId, expectedVersion: levelVersion, destinationId, discardState?: false}` |

Only GMs create, edit, assign or remove levels. Players may select published levels
(`visibility: 'players'`); private levels and their names are excluded on the server.
Streamers read projections and cannot change the persisted selection. A selection
belongs to a campaign member and scene, survives reconnection, and never moves a
token or grants access to a scene. Creating and editing a level refreshes the scene
revision. Refresh state after a conflict; do not substitute a newer revision silently.

A scene permits 32 explicit levels, with finite, nonoverlapping `[bottom, top)`
intervals within ±1,000,000, in the same elevation units as tokens and walls. Their
XY coordinates, dimensions and grid are shared. Membership in a level is explicit;
changing a token's elevation does not automatically transfer it. Assignment handles
up to 128 object/token references atomically, preserves IDs, moves tokens to the
destination's bottom elevation (zero for base), and establishes presence baselines
without replaying enter/exit automation. Composed torches must move with all children.

Each level has separate lighting, manual fog, drawings and exploration cells. Native
spatial commands target the selected level; object/token projections include `levelId`.
Walls, vision, token movement, spatial audio, scene cards and pointer delivery use
that level. The server filters objects and protected assets before delivery. The
base raster belongs only to the base level; place ordinary images on upper levels
as their artwork. Levels remain opaque by default; authorized surfaces can open
sight between them under the contract below. Graphics spanning several levels and
a free 3D camera are not implemented. Other
scene/campaign documents retain their existing permissions and scopes.

Removal requires the existing removal confirmation and an explicit destination
(`null` means base). Objects, tokens and cards retain their identities. Nonempty
fog, lighting, drawings or exploration also require `discardState: true`; confirm
that loss first. Campaign archives preserve levels, geometry and environment and
remap references when copied; personal viewing selections are not campaign content.
UVTT exports only the selected level and reports the omission of other levels;
use a campaign archive for a complete transfer. Automatic raster wall detection
continues to operate on the base level.

Old scenes remain the implicit base level and need no conversion of their content.
The normal host migration adds nullable memberships and empty level tables; it does
not move existing objects. Switching levels invalidates map layers, tokens, cards,
combat, spatial audio and module views after commit. Reloading obtains the current
recipient-filtered state.

## Surfaces and cross-level visibility

Features `scenes.surfaces.v1` and `visibility.volumes.v1` add generic geometry to
SDK 1.0. The GM uses `api.objects.update({area: 'surfaces', action, data})` in the
selected scene and level. `create` takes the definition below; `update` and `delete`
require `id` and `expectedVersion`. `api.objects.list()` includes `surfaces` for GMs.

```javascript
const result = await api.objects.update({area: 'surfaces', action: 'create', data: {
  kind: 'floor', polygon: [[0, 0], [1000, 0], [1000, 1000], [0, 1000]],
  bottom: 3, top: 3.2, openings: [[[200, 200], [400, 200], [400, 400], [200, 400]]],
  channels: {vision: 'block', light: 'block', sound: 'pass', movement: 'block'}, enabled: true
}});
const sight = await api.visibility.query({observerId, targetId, channel: 'vision'});
```

`kind` is `floor` or `ceiling`. Polygons are convex and simple, with at most 64 vertices;
up to 16 openings have at most 32 vertices each, lie strictly inside the surface
and do not overlap. `bottom <= top` allows a zero-thickness plane. The scene limit
is 128 surfaces; omitted channels default to `block`, and `enabled` defaults to `true`.
Crossing a level boundary requires a `floor` surface on that level to span its
lower elevation and admit the ray through an opening or its channel. Image
transparency alone never authorizes sight.

`tokens.configure({tokenIds: [id], expectedVersion, values: {bodyHeight, observerHeight}})` sets
body and eye height above `elevation`, in existing vertical units. Both default to
zero, with `0 <= observerHeight <= bodyHeight`. Level membership remains explicit.
Queries require a controlled observer on the selected level and an authorized
target; arbitrary-coordinate probes are refused. Hidden tokens, private levels and
missing IDs return the same `not_found` to an unauthorized reader.

Results include `visible`, `blocked`, `distance`, `unit`, `samples`, `visibleSamples`,
`obstruction` and `algorithm: 'volume-samples-v1'`. Five target footprint points are
sampled on one plane for zero height or three planes for positive height (15 rays).
Distance converts the grid using `measureValue`; `obstruction` is the fraction of
blocked samples, without RPG rule semantics. Walls, surfaces, openings, range and
authorized visibility participate in the query. `light`, `sound` and `movement` may
also be queried; these facts do not automatically modify native lighting, audio
or movement.

Board projections include visible tokens on other public levels with
`crossLevel: true` and `canControl: false`; editing requires selecting their level.
Once sampled visibility authorizes an entity, its whole token is drawn; this is
not partial sprite clipping against the target level's fog or geometry.
Budgets are 32 observers, 256 candidates and 500,000 obstacle tests per read. Base-map
art seen through openings arrives only as a server-clipped PNG, at most 512 pixels
per dimension, with hidden RGB zeroed. The client receives no original map URL.
Cutouts use conservative cells and a bounded budget; narrow regions may remain
hidden. Related ordinary maps additionally compose lower-map artwork as described
above; placed images and effects remain isolated. Building geometry is bounded
to 2,048 objects; raster sampling uses at most four observers. No new
persistent exploration is recorded through openings: existing fog and exploration
on both levels still apply.
