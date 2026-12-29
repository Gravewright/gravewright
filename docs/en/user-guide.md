# Using Gravewright

[Documentation](../README.md) · [Português](../pt-BR/user-guide.md)

## Accounts and campaigns

Create the first VTT owner at `/setup`, then sign in at `/login`. Other users register at `/register`. The owner manages the host and creates campaigns from `/inside`. A campaign is also called a `container` in HTTP routes and a `table` in browser/realtime interfaces.

The native ruleset is **Gravewright PDF System**, with `character` actors. Invite players using a campaign join code; the campaign GM configures expiration and maximum uses and can revoke codes. Successful first-time joins increment the usage count automatically. Membership gives a player access to a campaign, while document and scene permissions determine what they can actually see or change. A streamer link provides a restricted read-only view and is not a player account.

In **Systems** and **Modules**, **Install** lists the newest compatible, non-revoked version of each package. Search, categories and pagination operate on that selection.

## VTT update alerts

The installation owner has a bell next to their name in the library header. A gold marker appears when a newer verified VTT release is available. Open it to compare installed and available versions; **View update** opens Administration directly on the Updates tab. Installation still requires the owner's explicit action there.

Discovery runs without blocking the library. The visible page refreshes the indicator every five minutes, reusing the host's 24-hour release cache. **Check for updates** in Administration performs an explicit fresh check and updates the bell immediately. Player accounts do not receive host administration alerts.

The Updates tab highlights the full installed release name and loads its bundled notes immediately, including offline. It has no release-channel selector. When a newer version is available, its name and notes appear with the installation controls. Notes support readable headings, lists, code and safe links; Portuguese notes are selected when available for a Portuguese interface.

## Prepare the table

Before entering play, choose **Open** on the campaign card and then
**Manage campaign**. Its
[GM workspace](campaign-management.md) edits the same campaign records without
starting the table connection or joining presence. Prepare the dashboard, session
plans, timeline/calendar, quest columns and prerequisites, connections, player
previews and journal history/trash there. Scenes, character sheets, files and
other native tools remain available from that workspace.

1. Create a campaign and open its table.
2. Create/import a map scene and configure its grid and initial view. **Grid type** offers squares, vertical hexagons (a corner points up) and horizontal hexagons (a flat side faces up). For hexagons, **Grid size** is the width between two opposite flat sides. To match a printed grid, open **Map grid** in the scene settings and draw a box around three cells in different rows and columns. On hexagons, tokens rest on the centers, and routes and the ruler count hexagons. **Activate for players** makes that scene player-visible and broadcasts it. Opening a scene privately does not share it.
3. Create actors, attach PDF sheets when needed, and place their tokens in the scene. Actor data and placed token state are related but distinct; a token represents an actor on a particular map.
4. Prepare journals, handouts and resources, granting access intentionally. Check with a separate player session before sharing.
5. Invite players, use the lobby/readiness controls where enabled, and broadcast the intended scene.

Board tools include selection, movement, drawing, measurement, walls, fog, lighting, map pings and effects. Permissions and the active tool determine available actions. The GM can prepare hidden material without broadcasting it. Rendering depends on browser WebGL capability and the scene's complexity.

### Enter Map Builder

As the campaign GM, open **New scene**. Choose the workflow that matches your source:

| Source and goal | Action | Result |
| --- | --- | --- |
| An image you want to use directly as a scene | **Upload map** | A native scene with its configured grid and visibility |
| A map you want to build or keep editing as a project | **Map Builder** | An editable project; generating a scene is a separate action |
| A finished image you want to add walls, objects or behaviors over | **Map Builder → Library → Import → Import ready-made map** | A project background with editable elements above it |
| A `.uvtt`, `.dd2vtt` or `.df2vtt` file | **New scene → Import Universal VTT**, or the Builder's import action | A GM-only native scene; the Builder path also creates a linked editable project |

Importing an image does not detect walls or reconstruct its original layers.
The scene-directory importer creates only a native scene. The Builder importer
also creates a linked project. Use **Edit Scene** in the table's
top bar to open or adopt the selected existing scene; compatible native geometry
remains editable over its background. The
[importer/exporter guide](universal-vtt.md) explains supported fields and warnings.

For a first Builder project:

1. Choose **New scene → Map Builder** and name the project in the header.
   Entering the Builder preserves the players' current scene.
2. Use **☰ → Map settings** for map dimensions and cell size. The tool options bar
   below the header chooses **Tiles** or **Painting** and holds the active brush options.
3. Import your own images through **Library → Import assets**, or choose a ready-made
   map background. Set the grid dimensions to match the image.
4. Paint floors with the left tool rail and add walls, doors, objects, lights or
   effects from the library categories. The **Layers** tab controls the active
   layer, visibility, locks and contents. Select an element and use the
   **Selection** tab for its properties.
5. Wait for the header to report that the project is saved. Edits save
   automatically; the status button and **Ctrl+S** synchronize immediately.
   Reopen saved work through **Saved projects**, the arrow beside the map name.
6. Use **Preview** to inspect the map. Use **☰ → Test behavior** for an available
   Smart Object graph; rehearsal reports predictions without committing gameplay
   effects. See the [Map Builder guide](map-builder.md) for supported objects.
7. Choose **Generate scene** to create a private native scene. After linking,
   the header action becomes **Update scene** to apply later project edits to
   that same scene. A revision conflict stops the update for explicit recovery.
8. In **Scenes**, use **Activate for players** when the scene is ready to share.

These actions have different effects:

| Action | What it changes |
| --- | --- |
| Automatic saving / **Ctrl+S** | The editable project |
| **Generate scene** / **Update scene** | Native scene artwork and generated resources |
| **Activate for players** | Scene visibility and the players' broadcast |

If saving fails, keep the tab open and use the recovery controls. **Reload saved
project** adopts the server version; **Save a copy** preserves the local document
under a new project identity. A browser draft is recovery storage, not a backup.
The [Map Builder guide](map-builder.md) covers drawing modes, asset removal,
layer operations, Smart Objects, shortcuts, limits and troubleshooting.

### Generate or decorate a map

**Procedural dungeons** creates one of twelve editable map types. Only the base
floor is required; turn other surfaces and objects on or off, choose an exterior
entrance for enclosed maps and set water coverage where the variant supports it.
Review the preview before applying it: application replaces the current project
contents and can be undone. See [procedural maps](map-builder.md#procedural-maps).

With the [GM assistant](mcp.md) configured, use **☰ → GM assistant** in the Builder
to add artwork, lights and effects or configure Smart Objects from the catalog
and nodes. ComfyUI can generate images through approved workflows when the
operator configures it. Image generation, placement and updating the linked scene
are separate steps. Review the map before asking to update the scene. Completed
edits survive a timeout; ask the assistant to inspect existing work and continue.

## During a game

Players see door controls only when a token they control has vision of the door.
Sight range, blocking walls, elevation and manual fog apply; without an eligible
token, no door controls appear. Visibility updates as tokens move or their vision
changes. The GM retains the door controls. Operating a door also requires the
player's token to be within one cell; locked doors must be unlocked first.

In a light's editor, **Reveal vision** lets that source reveal its illuminated
area to players even without a token there. The same checkbox appears for a
shader with **Emit light** above zero. It starts unchecked, is saved with the
source and respects light-blocking walls, reach and direction. Turning off the
source or its emission removes the shared sight; manual fog remains authoritative.
Doors inside that shared sight become visible, but their interaction reach still
requires a player's token.

With manual fog, players receive nothing that is under it: tokens (their own too),
doors, images, map and combat participants. The GM keeps seeing everything, and a
covered participant appears dimmed in the turn order. The GM's pointer also leaves the
players' boards while it is over the fog.

In total darkness, players receive only the doors, lights, images and cards their tokens
or a shared light can see. While a player drags a token, new objects appear when the
token is released.

As GM, select a light in the Lighting layer to see its radius on the map. Drag
the circle's edge or its handle to resize it with a live preview; releasing saves
the radius, while Escape cancels. Bright and dim ranges scale together. A focused
handle also accepts arrow keys (Shift for larger steps). Unlimited lights have
no finite outline; set a finite dim radius in the editor to use this control.
The outline shows the configured reach; walls and directional cones still limit
the actual illumination. Players do not see these editing controls.

The same radius control is available to the GM for a selected source in the
Sound layer. Drag its edge or handle, release to save, or press Escape to cancel.
In the source editor, **Increase volume near the source** enables distance-based
volume for controlled tokens. Uncheck it for constant volume inside the radius;
outside the radius the source is silent. Wall attenuation still applies when
enabled. Existing sources retain their volume behavior.

Open **Mind maps**, **Clues** and **Clocks** from their icons in the lower dock.
Hover or focus an icon to read its tooltip. The campaign manager keeps these
tools in its sidebar.

| Area | Purpose |
| --- | --- |
| Actors and tokens | Character data, PDF field mapping, placed tokens, movement and visual state |
| [PDF System](pdf-system.md) | Manual fields on noneditable PDFs, field actions, formulas, mapping templates and filled-PDF export |
| [Clocks](clocks.md) and [clues](clues.md) | Campaign/scene progress and discoveries, shared with the manager and MapBuilder mechanisms |
| [Merchants](merchants.md) | A shop with items, prices and money, where players buy and sell |
| [Treasure chests](treasure.md) | Items and money that players take or split, in chests or from dead creatures |
| [Mind maps](mindmaps.md) | Movable topic graphs, notes, completion and typed campaign links; selected player editors collaborate on the table while the GM manages access |
| Chat and dice | Shared messages, supported private/GM projections, rolls and presets |
| [Journals](journals.md) | Diaries, quests, quest boards, weighted roll tables, image/PDF attachments and campaign resource references |
| Audio | Uploaded tracks, playlists, synchronized playback and positional sound controls |
| Cards | Deck assets, drawing, hands and table card state |
| Combat | Encounter turns, initiative and effects |
| Compendiums | Reusable content packs, access controls and imports |
| Modules | Optional browser extensions and replacement/overlay surfaces |

Use the [dice notation reference](../../gravewright/dice/grammar/notation/GRAMMAR.md) for supported expressions. Journal rich text is stored as structured documents; access to GM sections and handouts is filtered by the server. An export or screenshot may have a different audience from the live table, so select what you share deliberately.

Diaries support empty chapters and nested subchapters. Each page can belong to
one chapter or none; removing a chapter keeps its pages and subchapters. Use the
page index to organize the tree in the table or campaign manager.

In editable journal text, type **/** to insert blocks or **@** to open the
campaign reference picker. Opening a reference checks the target's current
permissions; sharing the journal does not share a private target. See the [journal guide](journals.md)
for page destinations, unavailable references and player editing.

Browser audio may require a user interaction before playback. If the table stops updating, check connection status and reconnect; refreshing a page reloads authorized state. Module activation changes may require clients to load the new module set before issuing extension calls.

### Mark a token as dead

The GM right-clicks a token and chooses **Mark as dead**, or uses the same action in the initiative list. The token turns grey under a mark, its turn is skipped, and the mark stays after combat ends until **Remove death marker**. Choose the campaign's mark under **Settings > Table > Death marker**.

## Preserve content

Campaign export/import, cloning and snapshots are built-in features available to authorized users. Full campaign archives include preparation, clocks, clues, mind maps, PDF mapping templates and journal history/trash with their retained files. Portable exports remove user-specific permissions and omit chat; snapshots also preserve access/chat for restoration. Resource-only compendium exports omit preparation and history. These files are not full instance backups. Before restoring a snapshot or replacing campaign contents, use the recovery procedures in [deployment](deployment.md).

Maps, music, PDFs and other uploads retain their own licenses and ownership. The project license does not authorize redistribution of game books or media you do not own. Modules may use different licenses; see [licensing](../../LICENSING.md).

## Current limits

- The host includes English. The official Translator package adds Portuguese (Brazil) and Spanish, and other packages can add more languages. English is the default when no preference is saved. Changing the interface language does not translate authored names, text or assets; installed systems provide their own translations.
- The native PDF ruleset does not provide item types; the generic item backend should not be read as a complete native item editor/catalog.
- The provided extension loader runs JavaScript in the main page. Install code you trust; signatures do not provide isolation.
- Online marketplace discovery requires a catalog and trusted publisher keys. Managed hosts install core updates from Administration after the owner requests them. Django packages in Modules activate for the entire server and restart it automatically; browser modules remain table-specific.

For development or integrations, continue with the [API](api.md) and [module](modules.md) guides.
