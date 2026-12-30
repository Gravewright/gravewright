# Module API evolution proposal

[Index](../README.md) · [Português (Brasil)](../pt-BR/module-api-proposal.md) · [Current API](module-api.md) · [Data methods](api.md)

**Consolidated design — December 30, 2026. Current SDK: 1.0 (`1.0.0`); implementation status below.**

The proposed names, formats and limits below describe the intended scope; the implementation status distinguishes what is available. This document designs the extensions and their delivery; the current API remains the usage reference.

The recommended SDK evolution has five deliveries: execution foundations, map automation, audiovisual effects, level geometry and level presentation. RPG rules remain in the system package. The server provides coordination, authorization, native operations and persistence; it does not execute JavaScript or Python supplied by modules.

## Implementation status in this checkout

The executable contract is SDK **1.0**, serialized as `1.0.0`. The implemented
execution foundations belong to this baseline. The sections below retain the
complete proposal; they are not an assertion that every proposed feature is available.

| Delivery | Implemented | Still pending |
| --- | --- | --- |
| A — Execution | Committed events, leased workflows, atomic batches, read preconditions, authorized result publication and a durable notification outbox | Additional atomic adapters, package-data lifecycle and system acceptance cases; see sections 14–15 |
| B — Automations | `blueprints.capabilities`, movement gates, parameterized subgraphs, `scene:activate`/`token:configure` triggers, `tokens.transfer` and persistent player destinations | Transfer nodes inside blueprints |
| C — Effects | Managed images/video/atlas sprites, timelines, custom masks, bounded native filters and synchronized audiovisual presentations | `stretchTo` and reference-derived masks remain proposed; sample-exact audio alignment and arbitrary shaders are outside scope |
| D/E — Levels | Persisted levels, surfaces/ceilings/openings, sampled cross-level token sight, server-clipped base-map views and effects spanning authorized floor planes | Cross-level placed artwork, permanent combined exploration and continuous-Z graphics |

The [current API](module-api.md#durable-execution) and [data methods](api.md#movement-gates-and-scene-transfer)
document the delivered signatures, limits and permissions. Atomic batches and scene
transfers are GM-only in this delivery. A package range such as `>=1.0.0 <1.1.0`
accepts this SDK version; compatibility still requires tests of the methods used.
Installed manifests are not rewritten. The SDK number is independent of the VTT
and system-package release numbers.
No campaign migration or package publication is performed on the operator's data.

## 1. Intended outcome

| Reference case | Outcome the proposal should enable | Scope boundary |
| --- | --- | --- |
| [Midi-QOL](https://github.com/tposney/midi-qol) | Action, choice and reaction workflows, persisted results, application to multiple targets and controlled reversal | Mechanics inside the system package; no D&D rules in the core |
| [Sequencer](https://github.com/fantasycalendar/FoundryVTT-Sequencer/blob/master/docs/api/effect.md) | Sequences with animated images and video, effects attached to tokens, masks, filters and shared playback | Native graphics contracts; no public PixiJS dependency or Foundry macro compatibility |
| [Levels](https://wiki.theripper93.com/free/levels) | Overlapping levels, floors and ceilings, sight across elevations, exploration per level and transitions | Server calculation and filtering of visibility; this is not a free-camera 3D proposal |
| [Monk's Active Tile Triggers](https://github.com/ironmonk108/monks-module-wiki/wiki/MATT-Actions) | Precise triggers, path interruption, transfers between scenes and reusable automation | New native actions or declarative composition; no arbitrary server executor |

These projects guide acceptance scenarios. They are not a promise to copy their data, visual assets, code or every integration.

## 2. Existing foundation and gaps

| Already available | Missing for the intended outcome |
| --- | --- |
| `onChange`, resynchronization, explicit committed-event catalog and durable native outbox | Additional domains require their own authorized event adapters |
| Receipts, revisions, atomic sheet/token/record batches and read-only preconditions | Explicit adapters for further transactional domains |
| Sheets, chat, dice, combat, storage, durable workflows and authorized results | Prior table authorization policies and execution-version lifecycle |
| Region blueprints, movement gates, capability discovery, pinned subgraphs and native scene/configuration triggers | Transfer nodes inside blueprints |
| Renderer with shapes, text, managed media, timelines, masks and bounded filters | New native filter types only when justified |
| `api.live` audiences and presentations with server start, preparation and late-join policy | Sample-exact audio alignment is outside scope |
| Token elevation/volumes, vertical walls and horizontal surfaces/openings | Further geometric primitives require explicit contracts |
| Overlapping levels, per-floor exploration and conservative base-map views through openings | Cross-level placed artwork and persistent combined exploration |

`api.system.call` calls operations of systems bundled with the host. It does not register operations from an installed package. `api.live` permits GM writes. `onChange` is not an operation history. The layers in `api.renderer` are local to the page and scene; they do not represent physical levels.

## 3. Boundaries and conventions

- The entry point remains `setup(api)`. A system remains one installable package containing its rules, sheets, translations and automation.
- New surfaces are generic. Mechanics such as damage resistance, concentration and a game's cover rules are calculated in the package; the host does not know their names or formulas.
- Campaign, session, user, module and scene identity come from the host. Payloads cannot replace the caller or grant privileges.
- New writes use `requestId`; expected revisions are required where concurrent changes are possible. Retrying the same operation reuses its ID and payload. Reuse with different content fails.
- Conflicts return enough authorized state for an explicit reread. Expected revisions are not replaced to force a write.
- New error names follow the official catalog and Translator. Examples in this document are contract data, not interface messages.
- Windows, removal confirmations, focus and controls follow existing components. New interfaces use Translator, including validation and accessibility.
- Files, media caches, logs and persistent queues stay inside the installation. Disabling a module releases resources and suspends its executors; it does not erase its data.

## 4. Committed and recoverable events

**Surface: `api.events.subscribe(filter, handler)` and `api.events.read(filter)`.** Its initial implementation is available in SDK 1.0. The intended semantics below guide further delivery; this does not restore the old event API.

`filter` contains registered types, an authorized scope and an optional cursor. The subscription handle offers `ready`, `cursor` and `remove()`. Paginated reads return `{events, cursor, hasMore}`. Opening without a cursor delivers an authorized baseline with a consistent cursor before subsequent events. Capturing that baseline and its history position must not leave a gap where events can be lost.

| Event field | Proposed semantics |
| --- | --- |
| `id`, `type`, `schemaVersion` | Stable identity and versioned type |
| `operationId`, `occurredAt` | Originating committed operation and server timestamp |
| `resource`, `revision` | Authorized reference and resulting revision |
| `data` | Minimal facts for the type: an accepted path, turn transition or door state, for example |

The initial catalog covers committed movement, token creation/removal, door changes, encounter start/end and turn/round transitions. Effect or attack types belong to workflows published by the system, not a core mechanics catalog.

Delivery is at least once, ordered within the subscription scope; consumers deduplicate by `id`. Exactly-once callback execution is not promised. Rules that depend on every transition use these events, not the number of `onChange` callbacks.

Cursors are opaque and bound to audience, filters and scope; they do not expose global counters. Resumption revalidates permissions and filters each event, including references, previous data and paths. A disappearing token does not reveal its private destination. Secret events leave no observable numeric gaps.

Expired retention requires explicit resynchronization; a consumer must not assume it processed missing events. Permission changes may invalidate a cursor and require a new baseline. Retention size/duration will be defined after measurement, published through capabilities and bounded per campaign.

**Required separation:** events describe commits. Canceling movement or pausing an action before application uses the contracts in sections 5 and 7, never the return value of an event callback.

## 5. Action workflows and communication between packages

**Proposal: `api.workflows`.** It coordinates work that remains in the package's JavaScript.

| Proposed method | Responsibility |
| --- | --- |
| `register(name, handler)` | Registers this page's executor for a type declared by the package |
| `start({provider, name, input}, options)` | Creates a persistent request; it does not grant permission for its consequences |
| `get(id)` | Reads the authorized projection of the execution |
| `subscribe(id, handler)` | Observes its state and recovers the projection after reconnection |
| `respond(id, {stepId, expectedVersion, value}, options)` | Answers a choice still open to that participant |
| `cancel(id, {expectedVersion}, options)` | Ends the execution according to its declared policy |

The manifest would declare types with a package namespace, version, input/response schemas, permitted steps, coordination policy (`owner` or `gm`) and deadlines. The manifest schema extension is now implemented; see the current API for its exact fields. Discovery of available types would be included in capabilities without revealing private execution data.

The handler receives a managed context with `checkpoint`, `ask`, `roll`, `commit` and `publish`. The delivered `publish` step exposes a schema-validated result to an explicit audience while rechecking resource access. `checkpoint` persists a step; `ask` opens a wait for authorized responses; `roll` performs a native roll bound to the step; `commit` submits a batch from section 6 bound to the step. These methods do not install server code. Before calling the handler, the host assigns a temporary coordination lease, which the SDK renews while the page is active.

Only one page coordinates an execution at a time, including when two GMs are connected. The lease has a generation: an old page cannot finish work after another page has taken over. Recovery reenters the handler from its checkpoint; already committed steps return their receipts. Effects outside the contract have no deduplication guarantee.

Minimum states: `pending`, `running`, `waiting`, `completed`, `cancelled`, `failed`. Without an authorized executor, the workflow remains pending or waiting until its deadline; it does not create an invisible process with GM privileges. Refusal, expiration and disconnection are distinct outcomes. No response never means approval.

A player request is untrusted intent. GM execution requires explicit participation or a prior table policy for that action type; there is no generic `runAsGM`. The authorized executor rereads documents and calculates consequences; a player's response is not a list of privileged writes. The server validates permissions and structure, not the correctness of RPG rules written by the package.

Integrations between packages call published, versioned types with serializable data. A provider does not expose internal objects, secret sheets or arbitrary functions. Rules remain in the system package; visual modules can consume results it publishes. Step extensions require explicit provider participation with declared order and deadlines; they cannot intercept every table command. Each execution retains its type and schema version; an incompatible executor cannot resume old checkpoints without explicit migration.

**Example workflow:** declare attack → obtain choices → roll → open reaction → recalculate in the package → apply changes → publish visual result. D&D defines the choices, formulas and reactions; the host retains state, authority and receipts.

## 6. Atomic changes and reversal

**Proposal: `api.operations.commit(batch, options)`, `get(id)` and `revert(id, options)`.**

`batch` contains `commands`, preconditions and, when applicable, a workflow/step reference. Each command has a local key, typed operation, target, data and expected revisions. It accepts no SQL, model paths, internal function names or callbacks.

The initial allowlist should be small: saving sheets, configuring tokens, adding/removing conditions and inserting/updating the module's own records. Each operation needs an explicit transactional adapter in its domain. Existing commands do not become transactional simply by placing them in a list. Uploads, network sends, cascading deletions and other operations without defined reversal are outside this first list.

The server validates the whole batch, locks resources in a stable order, applies every command and writes the receipt in the same transaction. A failure rolls back all writes in the batch. Publications use a queue persisted in the same commit and are delivered afterward with stable IDs. Recovery repeats delivery without repeating the mutation.

The result identifies changed resources, new revisions and reversal availability. The public identifier used by `get` and `revert` is the original `requestId`, resolved in the authorized host context. The same `requestId` returns the original receipt, subject to current access; it does not reapply effects. A transport timeout means an unknown outcome, resolved through `get` or retrying with the same ID, not a new batch.

**Rolls are a separate step.** The first delivery does not include `dice.roll` in the batch: it may already have published a message. The new `context.roll` needs a native adapter that links the result, receipt and step completion in the same transaction. The step identity belongs to the workflow and remains stable when another GM takes over; an authorized retry retrieves the original result. Making an ordinary dice call and then saving a checkpoint does not provide that guarantee. Canceling application does not erase the roll or pretend the entire action was reversed. A future prepared, unpublished roll would need its own contract, outside this initial scope.

`revert` creates a new operation, checks current access and requires resources to remain at the revisions produced by the batch. It does not restore an entire campaign or overwrite later changes. Only operations with a declared inverse are reversible; no reversal removes information people have already seen. There is no silent partial undo. Any removals included still use the table's common confirmation.

Implemented initial limits: 32 commands and 1 MiB per batch, retaining each domain's limits. These are resource bounds, not measured performance targets. A larger effect must be split explicitly, losing atomicity between batches.

## 7. Movement, transfer and blueprints

| Contract | Behavior and status |
| --- | --- |
| New declarative movement events/nodes in blueprints | Evaluate entry/exit during path validation, before committing the remaining segment |
| `movementControl` node | `stopBefore`, `stopInside` or `cancelRemaining`, with the stopping position determined by the engine |
| `api.tokens.transfer(payload, options)` | Transfers tokens between levels or scenes in a native operation |
| `api.blueprints.capabilities()` | Reports available events, node types, ports, limits and features |
| `saveTemplate` definition v2 and `invoke` nodes | Implemented: typed parameters/ports and pinned snapshots, compiled to permitted primitives on save |

Movement processes the authoritative path in order, calculates the first intersection and applies only the accepted prefix. Simultaneous regions have deterministic ordering, stable tie-breaking and an execution budget. Collision, token control, height and grid constraints are revalidated. An interruption is not a complete movement followed by a return; areas beyond the stop are neither explored nor triggered.

Chained stops and transfers have explicit semantics: a transfer ends the source path. Blueprint conditions use declared, validated data, never a JavaScript function received by the server. Human reactions along the way require stopping, creating a wait and resuming through a new authorized operation; a database transaction does not remain open waiting for a person.

`transfer` receives tokens/revisions, destination scene/level, position, formation policy and which players should follow. The server validates source and destination access without letting the module arbitrarily change its context. This is a scope exception specific to this command, not a general relaxation of `sceneId`.

Preserve UUIDs, actor linkage or independent snapshots, conditions and ownership. Collision or an inaccessible destination cancels the whole batch. The persisted change to players' destinations participates in the transaction; client navigation happens after commit and can be recovered. Combat participation needs an explicit policy; the first version rejects a transfer incompatible with an active encounter without deleting its initiative.

New generic nodes, such as transfer, elevation control and movement interruption, belong to the host. Packages can compose subgraphs with typed parameters and ports without registering arbitrary executors. Recursion is rejected; expansion counts toward the global budget and cannot bypass limits through thousands of invocations. Updating a template does not silently change existing instances.

## 8. Renderer and synchronized presentations

Managed media, local timelines, geometric masks, catalog filters and shared audiovisual presentations are implemented; see the [current reference](module-api.md#timelines-and-managed-media) for exact signatures and limits. `stretchTo` and masks derived from authorized references remain proposed. Videos play muted; sound uses separate native mixer tracks.

| Contract | Behavior and status |
| --- | --- |
| `api.renderer.load(source)` | Prepares an authorized image, video or atlas; returns a resource with `ready`, metadata and `release()` |
| `layer.addVideo(options)` | Uses a managed video source with `play`, `pause`, `seek` and a `duration` property |
| `layer.addAnimatedSprite(options)` | Plays atlas frames with clips and looping |
| Extension of `animate` and `api.renderer.timeline(definition)` | Keyframes, additional curves, per-axis scale, parallel tracks and cues |
| `object.stretchTo(target, options)` | Proposed: connects source and destination with an explicit policy for movement and lost visibility |
| `object.setMask(definition)` | Implemented for rect/circle/polygon geometry; reference-derived masks remain proposed |
| `object.setFilters(definitions)` | Applies declarative catalog filters, such as color, brightness and blur |
| `api.live.play(presentation, options)` | Publishes a validated presentation with an audience and a server-assigned start |

Sources do not expose textures or engine objects. Decoding checks MIME type, dimensions, duration, frames, size and origin; codec failures produce diagnostics; an automatic alternative-source fallback remains proposed. Loading uses shared references, a memory budget and disposal when the module stops. Videos with audio do not create a second hidden mixer: their tracks use the audio contract and participant preferences.

Module masks are always intersected with host-authorized vision, fog and level masks. Filters and custom sources do not replace the security mask. References to hidden tokens provide neither position nor image. A filter that expands pixels must also be clipped after application. The first delivery accepts no GLSL or PixiJS access; extending the filter catalog requires native validation and testing.

A timeline contains only data, authorized references, durations and supported tracks. Its handle offers `play`, `pause`, `seek`, `cancel` and `finished`. `seek` repositions the presentation; it does not repeat mechanical changes. Visual cues are not reliable triggers for damage, movement or resource consumption. Sounds reference authorized assets/tracks and use the existing mixer.

`live.play` preserves the current policy: the GM publishes to the permitted audience. Players request presentations through an authorized workflow. The server chooses `startsAt`; the client estimates clock offset and uncertainty through a public SDK negotiation. Preparation waits for acknowledgments until a deadline and applies the declared start or cancel policy without waiting indefinitely. An automatic alternative-definition fallback remains proposed.

Late joins and reconnections explicitly choose `seek`, `restart` or `skip`. Shared pause and resume produce a new revision and time reference. Persistence stores the presentation description, never graphics objects; disabling the module ends playback, and reactivation follows its resumption policy. Do not promise exact synchronization across machines: measure skew, decoding latency and recovery on real networks.

Current limits of 8 layers, 500 objects and 64 animations per module are not automatically increased. New limits include simultaneous videos, decoded pixels, estimated memory and filters. Installations may advertise a smaller profile with explicit fallback and respect for reduced motion. Nothing sends positions over the network every frame.

## 9. Levels, surfaces and visibility

Overlapping floors, individual selection, surfaces/openings and sampled cross-floor token visibility are implemented. The selected floor remains the editing context; certified lower-floor base-map cutouts supplement it. Arbitrary placed artwork spanning floors and permanent exploration through openings remain proposed.

Native models and services validate the geometry behind the JavaScript facade. Existing scenes remain valid as a single implicit level.

| Contract | Responsibility and status |
| --- | --- |
| `api.scenes.levels.list/create/update/remove` | Identified levels, names, intervals and authorized references |
| `surfaces` area in `api.objects.list/update` | Floors, ceilings, openings and blocking channels |
| `api.map.setLevel(id)` and `api.map.level` | The level viewed on this page, without granting additional sight |
| `api.visibility.query(request)` | Authorized query for visibility, distance and geometric obstruction |
| `api.live.play({spatial: {planes, bounds}, ...})` | Implemented shared effects across up to four authorized planes, clipped by server visibility |
| Extension of `api.tokens.configure` | Generic height/volume and observation point, when not derived by the package |
| `api.scenes.levels.exploration.read/reset` | Proposed dedicated facade; existing per-level exploration remains native |

The model must distinguish administrative level, physical position and draw order. `z_index` and the renderer's three positions do not become altitude. Objects may span several levels; changing the viewed level does not move the token. Levels have stable IDs, and deletion requires an explicit destination for their objects and the common confirmation.

Horizontal coordinates remain scene pixels; heights use the scene's declared physical unit and grid conversion. Conversions must be public and shared by client and server. Define thickness, edges, reference plane, negative heights, token volumes, observation point and boundary behavior. A floor with a hole uses explicit geometry; image transparency does not become authoritative geometry without a validated, reproducible import.

The query calculates obstruction between the source and destination volume, considering walls, surfaces and openings in three dimensions. It exposes generic facts; the system decides whether those mean half cover, advantage or another rule. The algorithm and sampling must be documented and shared, with matching fixtures on server and browser.

Only controlled/authorized observers and permitted targets can be queried. Requests for secret IDs return unavailability indistinguishable from absence. Do not offer coordinate scanning that can discover hidden content or ignore secret blockers. Responses do not include private obstacle geometry. The server filters projections by observer/level before sending them; hiding data in the DOM is insufficient.

Lighting, spatial sound and effects respect the levels and channels they occupy. Fog/exploration is identified by scene, level and audience without mixing knowledge of different levels. A balcony may show part of the level below without granting access to the rest. Combined views from multiple tokens need an explicit, tested policy.

The current implementation preserves floors, environment and relationships in campaign archives; old scenes remain an implicit base floor without content conversion. UVTT exports only the selected floor. Surface openings now authorize sampled token visibility and clipped base-map views; permanent cross-floor exploration remains pending. Two maps in the current tree remain separate scenes; they are not automatically converted into overlapping floors.

## 10. Delivery sequence

| Stage | Content | Dependency | Criterion for advancing |
| --- | --- | --- | --- |
| A — Foundations | Committed events, workflows and transactional batches | Contracts, schemas and authorization | Two GMs, a player and reconnection do not duplicate consequences or lose responses |
| B — Automation | Path interruption, transfer and subgraphs | A; token/blueprint services | Crossing triggers once, stops at the correct point and transfers without losing state |
| C — Effects | Animated media, filters, masks and presentations | A for requests; existing renderer/live/audio | Shared effects respect sight, resumption, disposal and reduced motion |
| D — Geometry | Level/surface model, vision and projections | A/B; map/token migrations | Stair, balcony, ceiling and opening scenarios agree between server and browser |
| E — Levels at the table | Editing, exploration, rendering and interchange | D and integration with C | Old campaigns are preserved; players on different levels receive the correct data |

B and C can progress independently after their required foundations. D starts with a geometry and projection proof before a level editor. Do not estimate delivery dates or performance multipliers without these prototypes.

The first end-to-end case for A should be a synthetic workflow with two targets, a player choice, connection failure and recovery. Then validate a real activity in the D&D package while preserving its table variants. The first C case should combine a projectile, mask, sound and reconnection; the first D case should have two tokens at different heights separated by a low wall and a floor with an opening.

## 11. Compatibility and versioning

- Preserve existing `onChange`, `onMove`, `dice.roll`, `system.call`, storage and renderer behavior. Do not change their meanings to simulate the new contracts.
- Add versioned feature and limit descriptors to `api.capabilities()`, for example `events.committed.v1`, `workflows.v1`, `operations.atomic.v1`, `renderer.media.v1` and `scenes.levels.v1`. Capability is not authorization.
- Propose optional/required feature requirements in the manifest. Missing required features prevent activation with a diagnostic; optional ones require a declared fallback. Do not infer support solely from the VTT version.
- The current SDK remains **1.0 (`1.0.0`)**. This design does not assign another SDK or VTT release number to pending work. Each repository's next publication follows a patch increment over its published baseline; SDK contract versioning has its own compatibility policy in development.
- A range such as `>=1.0.0 <1.1.0` accepts the current SDK. Future changes to a published contract must review actual package ranges and compatibility. Do not automatically broaden manifests, bypass validation or assume a version match proves that unimplemented features exist.
- Edit `contracts/frontend.json` and the necessary schemas, then generate `frontend-contract.js` through the official script. Bilingual documentation and examples accompany each delivery, distinguishing proposals from implemented methods.
- Data migrations must accept older campaigns, preserve inactive variant data and be tested through export/import and restoration. Do not modify published migrations.

## 12. Validation and ownership

| Owning area | Main implementation | Required evidence |
| --- | --- | --- |
| `gravewright/modules/`, `gravewright/realtime/` | Events, execution leases, schemas, cursors and transport | Reconnection, expired retention, role changes, two tabs and absent executor |
| Actor, token and module domains | Batch adapters and receipts | Failure midway through a batch, lost result after commit, retries and reversal conflicts |
| `gravewright/maps/`, `gravewright/tokens/` | Movement, transfer, blueprints and geometry | Square/hex grids, fast crossing, stopping, elevators, combat and invalid destination |
| Module renderer, map frontend and audio | Decoding, timeline, masks and presentations | Real GPU, codecs, reduced motion, audio channels, context loss and disposal |
| System package | Mechanics and activity state | Attacks/saves/reactions, variants, per-turn effects, ownership and independent snapshots |

Extend existing suites, particularly `gravewright.modules.test_database`, `gravewright.modules.test_live`, blueprint and vision tests in `gravewright/maps/tests/`, `tests/modules/renderer.test.mjs` and `tests/e2e/module_api.py`. New transaction/workflow cases will need their own tests; do not assume they already exist.

Verify in the browser with a GM, two players and a streamer, including English, Portuguese and Spanish, long content, empty states and a small viewport. Check that events, filters, geometry queries and audio do not reveal resources outside their audience. Use synthetic data and isolated storage.

Measure before/after: commit-to-event delay, batch time under contention, audiovisual skew between clients, memory after mount/unmount cycles and vision cost with several heights. Publish scenario configuration and measured results; define delivery budgets after establishing the baseline. Do not raise quotas just to make a test pass.

## 13. Recommended decisions and open points

Adopt the A–E sequence, keep the rules executor in the package and offer only native/declarative operations on the server. Workflows coordinate participants; blueprints automate native events; timelines present results. They do not replace one another.

Before implementation, settle the initial transactional command catalog, table-authorized automatic coordination policy, event retention period, supported codecs/graphics profiles and the geometric semantics of combined vision. This document's methods and limits are a concrete starting point for those decisions, not a frozen contract.

The proposal enables equivalents of the evaluated behaviors. It does not guarantee direct Foundry API compatibility, support for every existing macro, offline execution of arbitrary code or unrestricted graphics engine access. Features beyond the declared catalogs still require a specific public extension.

## 14. Architectural coverage across RPG systems

This assessment compares the implemented SDK **1.0** with the intended evolution
above. It examines complete system packages across ten responsibilities, including
human decisions required by their rules. It is not certification of every supplement
or permission to distribute rulebook text, artwork or catalogs. No RPG system is
implemented by this document. Each remains one browser package exporting `setup(api)`.

| Code | Classification |
| --- | --- |
| A | Feasible with the current SDK |
| P | Feasible with the proposed evolution |
| L | Feasible with limitations |
| I | Requires a public contract that has not yet been defined |

In the evolution column, A means the current capability remains sufficient. L means
the proposal does not explicitly close every limitation. Section 15 records missing
contract requirements without claiming their implementation or freezing signatures.

The current foundation includes arbitrary system sheet JSON, individual dice facts
in `roll.result`, native document permissions and recoverable workflows. The event
journal includes tokens, doors, combat, sheet/item/journal/scene revisions and
authorized workflow publications. Document baselines are explicitly partial and
bounded; the [current reference](module-api.md#committed-events) defines the catalog.
Workflow handlers run in an
authorized browser; GM coordination of a player's request requires explicit acceptance.
There are at most 64 declared steps per workflow type, with a maximum execution
timeout of 24 hours. A campaign investigation should therefore be persistent data
with short workflows, not a single indefinitely waiting execution.

### 14.1 Trail of Cthulhu / GUMSHOE

Scope: the classic Trail model, distinguishing investigative information from uncertain
actions. The publisher describes essential clues independently of a successful roll
and additional benefits from investigative spends. [GUMSHOE fundamentals](https://pelgranepress.com/2015/04/21/toy-gumshoe-part-one/),
[investigative spends](https://pelgranepress.com/2016/02/01/investigative-spends-in-demo-scenarios/).

| Requirement | Current | Evolution | Package design and boundary |
| --- | --- | --- | --- |
| 1. Sheets and data models | A | A | Separate ratings and available pools; store personal resources and relationships in sheet JSON. |
| 2. Resolution and rolls | A | A | Compute modifiers in the package and use native dice; investigative actions can complete without a roll. |
| 3. Individual and shared resources | A | A | Store individual pools in sheets; coordinate cooperative spending with a GM batch. |
| 4. Combat, initiative and narrative actions | A | A | The package controls order and consequences, using native combat or a dedicated interface. |
| 5. Advancement | A | A | Calculate choices and costs in the package and persist versioned sheet changes. |
| 6. Cards, equipment and abilities | A | A | Use item types, sheet data and authorized compendiums; a card deck is not required. |
| 7. Investigation and private information | A | A | Use clues, journals and mind maps with individual permissions and separate GM information. |
| 8. Automation, events and workflows | L | L | Choices and spending are supported; spending plus revealing a native clue cannot share the current atomic batch. |
| 9. Permissions, persistence and synchronization | L | L | Native access and revisions work; durable publications and package-data lifecycle need the work in section 15. |
| 10. Custom interfaces | A | A | Sheets, party ability views and investigation panels use existing surfaces. |

Do not require a random test for every discovery. Native clues support immediate
discovery with one segment, but have a campaign limit of 128 records. Larger
investigations can organize information in journals and module records. A counter
and the content it eventually reveals need not be the same object.

### 14.2 Daggerheart

Scope: the official SRD 2.0. Distinguishable Duality dice, asymmetric resources,
spotlight and domain-card availability drive the architectural requirements.
[Official SRD page](https://www.daggerheart.com/srd/),
[official document](https://www.daggerheart.com/wp-content/uploads/2026/08/DH_SRD_2_2026_08_25.pdf).

| Requirement | Current | Evolution | Package design and boundary |
| --- | --- | --- | --- |
| 1. Sheets and data models | A | A | Represent traits, experiences, thresholds and choices in system-owned JSON. |
| 2. Resolution and rolls | A | A | Distinguish dice through structured results and interpret their roles in the package. |
| 3. Individual and shared resources | A | A | Store personal resources in sheets and GM-managed resources in module records; batch related changes. |
| 4. Combat, initiative and narrative actions | A | A | Spotlight is package state; native numeric initiative is optional. |
| 5. Advancement | A | A | Present advancement choices and validate prerequisites in the package. |
| 6. Cards, equipment and abilities | A | A | Represent domain cards as stable item references, with loadout/vault state on the sheet. |
| 7. Investigation and private information | A | A | Use existing document permissions and authorized message audiences. |
| 8. Automation, events and workflows | L | L | Finite reactions fit declared steps; extended chains and atomic use of native deck operations require additional design. |
| 9. Permissions, persistence and synchronization | L | L | Revisions coordinate shared writes; delivery and lifecycle limitations remain. |
| 10. Custom interfaces | A | A | Card panels, resource controls and spotlight displays fit existing sheets and windows. |

An ability card does not have to be a native deck card. Native card IDs change on
certain zone/owner/scene transfers and must not serve as permanent ability identity.
When active-card state and its cost are sheet data, they can already be saved together.
Managed media and synchronized effects are now available optional capabilities, not prerequisites.

### 14.3 Vampire: The Masquerade, fifth edition

Scope: V5, with distinct dice categories, special result interpretation, personal
resources and asymmetric information. [Official basic mechanics resource](https://www.paradoxinteractive.com/games/world-of-darkness/news/vampire-the-masquerade-basic-mechanics),
[V5 publisher reference](https://renegadegamestudios.com/pdf-vampire-the-masquerade/?revpage=1).

| Requirement | Current | Evolution | Package design and boundary |
| --- | --- | --- | --- |
| 1. Sheets and data models | A | A | Store traits, powers, relationships and distinct damage/resource tracks in system JSON. |
| 2. Resolution and rolls | A | A | Interpret ordinary/Hunger dice facts in the package; selective rerolls can be separate recorded steps. |
| 3. Individual and shared resources | A | A | Use character sheets and a shared coterie actor type with native grants. |
| 4. Combat, initiative and narrative actions | A | A | Coordinate opposed tests and physical/social conflicts through package workflows. |
| 5. Advancement | A | A | Calculate experience spending and choices in the package with versioned saves. |
| 6. Cards, equipment and abilities | A | A | Define items and powers without introducing discipline-specific host commands. |
| 7. Investigation and private information | A | A | Put secrets in separately authorized records or documents, not hidden fields of shared sheets. |
| 8. Automation, events and workflows | L | L | Existing steps retain original and replacement rolls; prepared rolls plus spending and final publication lack a single native contract. |
| 9. Permissions, persistence and synchronization | L | L | Isolation and revisions exist; execution history and schema/version transitions need lifecycle rules. |
| 10. Custom interfaces | A | A | Build dice selection, tracks and relationship panels through the existing UI API. |

A selective reroll need not edit or delete the original roll. The package can retain
the original facts, selected replacements and resulting interpretation. A prepared,
unpublished roll is a separate optional requirement, detailed in section 15.5.

### 14.4 City of Mist

Scope: City of Mist's Moves-based rules. Tags and statuses describe narrative state;
combat uses the same narrative structure as other scenes. [Tags and statuses](https://sonofoak.com/blogs/news/tags-and-statuses-in-city-of-mist-ttrpg),
[combat](https://sonofoak.com/blogs/news/how-to-run-city-of-mist-combat).

| Requirement | Current | Evolution | Package design and boundary |
| --- | --- | --- | --- |
| 1. Sheets and data models | A | A | Model themes, tags, statuses and relationships as structured data, without mandatory numeric attributes or HP. |
| 2. Resolution and rolls | A | A | Collect selected tags, calculate modifiers and interpret native rolls in the package. |
| 3. Individual and shared resources | A | A | Persist action resources and crew state in sheets or module records, with revisions for concurrent use. |
| 4. Combat, initiative and narrative actions | A | A | Present Moves, consequences and spotlight without requiring the native turn tracker. |
| 5. Advancement | A | A | Model theme improvement, replacement and history without a mandatory linear level field. |
| 6. Cards, equipment and abilities | A | A | Equipment may be a tag or item; theme cards can be UI without a shuffled deck. |
| 7. Investigation and private information | A | A | Persist questions, answers and acquired knowledge with separate audiences. |
| 8. Automation, events and workflows | L | L | Choices fit workflows; repeated negotiation must respect declared-step limits, while narrative relevance remains a human decision. |
| 9. Permissions, persistence and synchronization | L | L | Revisions protect crew resources; the common delivery and lifecycle requirements remain. |
| 10. Custom interfaces | A | A | Theme cards, tag selection, statuses and investigation panels fit existing surfaces. |

Theme transformation is package data rather than a core progression algorithm.
Investigation Clues as a spendable resource need not be `api.clues` records; keep
the resource/context separately from authorized answer documents.
[Advancement](https://sonofoak.com/blogs/news/leveling-up-in-city-of-mist-ttrpg),
[investigation](https://sonofoak.com/blogs/news/city-of-mist-in-action-6-investigation).

### 14.5 Coverage conclusion and acceptance cases

The architecture accommodates all four paradigms without game-specific host rules.
This conclusion covers playable system packages, including human adjudication;
it does not establish complete automation, production validation or catalog rights.
Stages C–E improve presentation and maps but need not block these systems. Complete
the operational requirements below before claiming full integrated automation and
safe maintenance across package versions.

The following are required acceptance scenarios, not tests executed by this analysis.
Use synthetic content, two GMs, two players and a read-only streamer, including
reconnection and permission revocation:

| Scenario | Evidence required |
| --- | --- |
| Investigative discovery with an optional spend | Essential information needs no random test; retries do not duplicate the spend; unauthorized readers receive no clue data. |
| Distinguishable dice with personal and table resources | Dice roles survive persistence; competing coordinators apply each consequence once. |
| Selected dice replacements | Original facts remain auditable; a pending choice and its cost survive reconnection without silent rerolls. |
| Concurrent use of a crew resource and a private answer | Revisions prevent duplicate consumption; only the intended audience receives the answer. |
| Package update with old records and a pending choice | Compatibility, migration or cancellation follows the declared policy; no checkpoint is resumed by an incompatible executor. |

The coverage matrices above retain the system audit categories; the delivered
notification, precondition and result contracts below supersede their earlier
shared-delivery caveats. Additional atomic adapters and package lifecycle remain gaps.

## 15. Generic contracts required to close the gaps

These are design requirements. They do not add methods to SDK 1.0 by documentation
alone. P identifies an evolution already described above; I identifies a missing
contract whose public schema and capability descriptor still need definition.

| Requirement | Status | Necessity |
| --- | --- | --- |
| Durable publications, read preconditions and authorized workflow results | A | Delivered in SDK 1.0; native adapter/catalog limits remain explicit. |
| Further atomic domain adapters | I | Required when one action must couple sheet/record changes with native clue, permission, clock, item or deck operations. |
| Incompatible package-schema migration and execution-version policy | I | Required when an update changes stored structures or a pending workflow declaration. |
| Execution-history retention and interchange policy | I | Required for sustainable operation beyond existing quotas and explicit archive behavior. |
| Prepared, unpublished rolls | I, conditional | Needed only for an action that requires delayed publication integrated with later choices/application. |

### 15.1 Publications, read preconditions and results

Persist delivery intent with the domain commit and retry delivery without repeating
the mutation. Revalidate audiences and resource access on delivery and replay.
`onChange` remains a current-state projection; it must not become an implicit event
counter. Additional native events need an explicit catalog, while game semantics
remain versioned workflows published by packages.

Batch preconditions must cover authorized resources read but not written, such as
the item or configuration used to calculate an action. Check expected revisions in
the same transaction as application; return a conflict for explicit recalculation.
The implemented batch accepts `preconditions` alongside `commands`; document, record
and storage guards are checked before application in the same transaction.

The delivered `publish` step validates a declared result schema, persists its stable
identity and filters every read/replay by current audience and referenced-resource
access. The outbox retains pending native delivery intent until recovery; delivered
history alone expires after seven days. These contracts do not make additional
native domain commands transactional or introduce prepared unpublished rolls.
See the [current reference](module-api.md#durable-execution) for exact payloads.

### 15.2 Additional atomic adapters

The first acceptance case is a resource spend plus a native discovery and its access
policy. Add explicit adapters only for domains that a real action must combine.
Each adapter declares allowed fields, permissions, revision guards, receipts and
whether an inverse exists. Ownership changes must not grant the caller additional
authority to execute subsequent commands. Revealing information is not reversible
knowledge, even if the stored visibility can later change.

Existing state modeled entirely in sheets/module records can already be committed
together by a GM. Do not require a new adapter just to store a game-specific field.

### 15.3 Package-data and workflow-version migration

Today, incompatible collection declarations make existing collections read-only;
an incompatible workflow declaration cannot resume an old execution. Define a
public migration protocol with source/target schema versions, a plan, bounded
progress and explicit completion/failure states. The package transforms authorized
data in the browser; the server validates the target schema, permissions and revisions.
No package-supplied Python, SQL or JavaScript executes on the server.

Preserve original data until completion, support interruption/retry and define
backup/rollback and reference remapping. Revalidate permissions; changing a schema
must not silently broaden audiences. Before replacing a workflow executor, choose
an explicit policy: compatible completion, validated checkpoint migration, or
informed cancellation. Inactive rules-variant data remains preserved.

### 15.4 History, quotas and campaign interchange

Operations and workflows currently each have limits of 10,000 records and 64 MiB
per module/campaign. Exceeding a limit rejects new writes without discarding data.
Define retention, archive and administrative cleanup while retaining enough retry
identity to prevent an old request from applying again; expired identities must
fail explicitly rather than becoming new operations.

Distinguish full database backups, content snapshots, campaign exports/copies,
completed execution history and pending work. Full database backups preserve
execution records; campaign copies do not replay pending workflows. Define which
history can be exported, how references/owners are remapped and what happens to
pending work on import. Restoring content invalidates old receipts/cursors and
fails pending executions under the current contract; preserve that protection.

### 15.5 Conditional prepared rolls

Keep `dice.roll` and `context.roll` as publishing operations. Current structured
results already permit role-sensitive dice interpretation and selective replacement
by subsequent package steps. Do not add game-specific dice to the core for this.

If delayed publication becomes a requirement, define a separate bounded protocol
for immutable prepared results, authorized readers, provenance, expiration,
cancellation and final publication. Tie the selected outcome to its operation and
receipt. An interrupted action must not silently generate new facts or erase a
published roll. This remains outside the initial transactional allowlist.

## 16. References

Local basis: [module API](module-api.md), [data](api.md), [packages](modules.md), [architecture](architecture.md), [development](development.md), [testing](testing.md) and [current contract](../../gravewright/modules/contracts/frontend.json). Historical renderer/database drafts are not evidence of implemented methods.

External reference cases consulted on December 30, 2026: [Midi-QOL](https://github.com/tposney/midi-qol), [Sequencer — effects](https://github.com/fantasycalendar/FoundryVTT-Sequencer/blob/master/docs/api/effect.md), [Levels — author documentation](https://wiki.theripper93.com/free/levels) and [MATT — actions](https://github.com/ironmonk108/monks-module-wiki/wiki/MATT-Actions). The proposal derives requirements from these behaviors without incorporating project assets.
