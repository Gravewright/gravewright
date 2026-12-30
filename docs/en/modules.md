# Packages: format, installation and operation

[Documentation index](../README.md) · [Português](../pt-BR/modules.md) · [Module API](module-api.md) · [Data methods](api.md)

A package is a ZIP file with a `manifest.json` and the files it declares. The owner installs it, and the GM turns each
one on or off at their table. The code of a package runs in the browser, with the [module API](module-api.md). A package
with Python or Django code is refused.

| Package | What the manifest declares |
| --- | --- |
| Module | `entry`, the JavaScript that receives the API |
| [System](#systems) | `system`, with the sheet types and declared rules, and usually `entry` |
| [Compendiums](#compendiums) | `content`, with ready actors, items, spells or journals |
| [Private files](#private-files) | `privateFiles`, which only members of a table with the module on receive |
| [Map Builder images](#images-for-the-map-builder) | `mapBuilder`, with textures and objects |
| [Languages](#languages) | `locales`, with the translated interface |

The license of third-party modules is in the [licensing policy](../../LICENSING.md). The manifest records the license the
author chose, and installation does not change it.

## Minimal package

Create this directory outside the source tree, or in an ignored development directory:

```text
example.actor-counter/
├── manifest.json
├── main.js
├── styles.css
└── LICENSE.txt
```

`manifest.json`:

```json
{
  "id": "example.actor-counter",
  "name": "Actor counter",
  "version": "1.0.0",
  "sdk": { "requires": ">=1.0.0 <1.1.0", "tested": "1.0.0" },
  "entry": "main.js",
  "description": "Shows the number of actors visible to the current user.",
  "author": "Your name",
  "license": "GPL-3.0-only"
}
```

Choose your actual license and include its text in `LICENSE.txt`. An extension's license need not match this illustrative value; see the licensing policy. The manifest schema rejects unknown keys and requires every field shown; a [compendium](#compendiums), [image](#images-for-the-map-builder) or [language](#languages) module may omit `entry`. IDs must contain at least one dot or hyphen, begin with a lowercase letter, and use lowercase letters/digits in their components. Versions use three numeric components, without prerelease/build suffixes. SDK ranges support whitespace-separated comparisons such as `>=1.0.0 <2.0.0`; `^`, `~`, wildcards, and `||` are not supported.

`main.js`:

```javascript
export default {
  setup(api) {
    const style = api.styles.load('styles.css');
    api.actors.addSection(root => {
      const label = document.createElement('p');
      root.append(label);
      const watch = api.actors.onChange(({ actors }) => {
        label.textContent = api.t('Visible actors: {count}', { count: actors.length });
      });
      return () => watch.remove();
    }, { for: 'everyone' }).style(style);
  },
};
```

`styles.css`:

```css
p {
  margin: var(--space-2);
  font-weight: 600;
}
```

The [module API](module-api.md) describes every command, and the [data methods](api.md) every read and write.

Create the ZIP with files at its root, not under an extra package directory:

```sh
cd example.actor-counter
python -m zipfile -c ../actor-counter-1.0.0.zip manifest.json main.js styles.css LICENSE.txt
```

To test it, the owner installs the file in **Modules → Install from ZIP**, and the GM turns it on in the table's **Settings →
Extensions**. To change the code, raise the `version`, build another ZIP and install it again: the new release replaces the
previous one. To publish it in a catalog, [sign the file](#signed-catalog-and-activation).

## API version

The module API has one number, the `version` of
[contracts/frontend.json](../../gravewright/modules/contracts/frontend.json), now **1.0.0**. Declare
`"requires": ">=1.0.0 <1.1.0"`: the VTT refuses to install a package whose range does not accept its version.

The code of a package published for VTT 0.5.2 or earlier has to be written again;
[Updating an old package](module-upgrade.md) lists what changes. Its data, compendiums, images and translations stay
valid.

SDK **1.0** is serialized as `1.0.0`. Its current implementation includes durable
events, workflows and atomic operations; see the [module API](module-api.md#durable-execution).
A range such as `>=1.0.0 <1.1.0` accepts this SDK version. Authors still need to test
the methods and limits their packages use. The host does not rewrite installed
manifests, and proposed capabilities are not made available by a version label.

## Trust and installation boundaries

The code of a module runs as an ES module in the application's page, with no iframe, Shadow DOM or isolation. It reaches
the whole page and the session of whoever opened it. A signature proves who published it and that the bytes did not
change; it does not prove that the code is safe. Configure only the keys of publishers whose code you are willing to run.

On every call the server checks campaign membership, document permissions and whether the module is on at the table. No
package runs Python or SQL on the server.

## Systems

The rules, sheets, automations, items and translations of a game stay together in a single package. The VTT checks the
declared data, the permissions and the storage, and does not interpret the rules of any game. What the manifest does not
cover, the package does in the browser with the [module API](module-api.md).

A package can also provide a campaign system by adding `system` to its manifest:

```json
"system": {
  "actorTypes": [
    { "id": "character", "label": "Character" },
    { "id": "npc", "label": "Non-player character" }
  ],
  "itemTypes": [{ "id": "gear", "label": "Gear" }]
}
```

Optionally declare initiative for the native combat manager:

```json
"combat": { "formula": "1d20 + @combat.initiative", "manualInput": "number" }
```

This object belongs inside `system`. The formula accepts up to 120 characters
using the native dice grammar. `@field.path` references read finite numeric
values from the actor sheet or independent token snapshot; missing fields are
zero, while nonnumeric values are rejected. The system sheet must persist its
calculated modifiers. Combat uses the table's selected installed release.
`showRoll` optionally hides native initiative roll controls when `false`.
`manualInput` accepts `number` or `text` and applies if scene configuration
disables the formula. A manifest cannot supply executable JavaScript or Python.

Optionally declare how travel over maps starts:

```json
"travel": { "pace": 6, "turns": 3, "costs": { "woods": 2, "mountains": 3, "water": 0 } }
```

This object also belongs inside `system`. See [travel rules](#travel-rules).

`system.trade` says where sheets keep money and items. See [trade rules](#trade-rules).

The system ID and title come from the package's `id` and `name`. Each package declares one system; it cannot replace an identity registered by a bundled provider. Declare at least one actor type; item types are optional. Type IDs must be unique within each list, start with a lowercase letter, and contain only lowercase letters, digits, underscores or hyphens (80 characters maximum). Each list supports up to 64 entries with labels of 1–120 characters.

Type descriptors optionally accept `labelKey` (a translation key up to 120
characters) and `icon` (an icon name up to 80 characters). Actor and item directories
resolve `labelKey` in the package's own catalog registered with
`api.i18n.register`, falling back to `label`. Available item icons include
`Backpack`, `Sword`, `ShieldCheck`, `Scroll`, `Sparkle` and `User`; unavailable
names use the default icon. For example, `{"id":"component","label":"Component",
"labelKey":"types.component","icon":"Backpack"}`. The host keeps no game-type
label or icon mappings. `i18n.onChange` consumers also update when their namespace
catalog is registered or disposed.

After a signed installation, the system appears in Systems, `/api/rulesets`, and the campaign form. The catalog uses the newest compatible, non-revoked installed version per package, ordered by numeric version. Ordinary modules without `system` remain available under Installed modules. Existing campaigns can retain an unavailable system when editing their details, but it cannot be selected for a new campaign.

Saving a campaign with an installed system selects its document types and activates its browser package. The existing exact release is retained when already active; switching systems removes the previous system package while preserving unrelated modules and replacement preferences. Tables use the document types of that exact activated release, or the latest installed version if none is activated. Actor data keeps the existing native document structure; module-specific data uses the supported module storage and document APIs. Installing another version replaces the installed release and moves the tables that used it to the new one; see [library](#library-and-installation). The table's Settings → Extensions list shows every installed system under Table system; the GM can switch the table to another one there (`POST /api/tables/<id>/modules/system` with `{"system": "<id>"}`), with the same effect as changing the system in the campaign form, after a confirming click, and the page reloads with the new system.

### System sheets

A system draws the whole window of the sheet of each type it declares. The VTT only provides the title bar, the window
controls, the permissions and the identity of the document. The PDF, Token and Notes tabs belong to the PDF System and do
not appear in other systems.

```js
api.sheet.replace('hero', (root, sheet) => {
  // Render the entire sheet, including any navigation your system needs.
  // sheet.data, sheet.save({...}) and sheet.onChange(...) are its document.
  // sheet.kind tells an actor, a token or an item; sheet.canEdit, who may write.
});
```

Without a type, the replacement applies to every sheet. The GM's choice for the table wins;
otherwise the campaign's system takes precedence over other modules. A token uses the sheet of
its actor's type and saves to its own copy when it is independent.
Actor and snapshot-token data for external systems retain their own JSON shape;
the host enforces size, JSON safety, ownership and revision checks without
injecting PDF fields. Optional `token` and `bars` presentation hints still work;
missing hints use neutral scene defaults without changing stored sheet data.

`sheet.beforeClose(fn)` runs before the window closes, also with ESC: a promise is awaited, and a rejection keeps the
window open and shows the error. Losing access closes the window at once, without waiting for writes.

The item rows of the table can be dragged to a sheet: the drag carries `application/x-gravewright-item` with
`{id, tableId}`. Read the item with `api.items.get(id)` before copying it; the content of the drag gives no access to
it.

### Travel rules

The host keeps the map, the route, the date and the log. What a system adds has two parts,
both optional.

**Values in the manifest.** `system.travel` accepts:

| Field | Meaning |
| --- | --- |
| `pace` | Movement per travel turn, from 0.1 to 1,000, for maps where travel is turned on for the first time |
| `turns` | Travel turns in a day, from 1 to 24, while the campaign has no date yet |
| `costs` | Movement spent on a cell of each kind of terrain, from 0.1 to 100; `0` cannot be crossed |

The kinds are `water`, `beach`, `plains`, `woods`, `desert`, `swamp`, `hills`, `mountains`
and `snow`. A kind without a cost takes one. A cost the GM gives to a terrain or a region
always wins, and the values of a map or campaign that already has them stay.

**Controls and automation.** `api.travel` is the **Travel** window: `addSection` draws below the
date and `onChange` tells what changed in the journey. Navigation checks, foraging or provisions
belong there:

```javascript
setup(api) {
  if (api.me.role !== 'gm') return;
  const KEY = 'publisher.wilds:rations';
  api.travel.onChange(async state => {
    if (!state.enabled) return;
    for (const entry of state.log) {
      if (entry.notes.some(note => note.key === KEY)) continue;
      const spent = Math.ceil(entry.days);
      try {
        await api.travel.update({op: 'note', entryId: entry.id, key: KEY, text: `-${spent}`, shown: true});
        await spendRations(api, spent);
      } catch (error) { if (error.code !== 'conflict') throw error; }
    }
  });
}
```

- **Reading.** `api.travel.read()` returns the travel with what the member knows, and
  `api.travel.onChange(fn)` runs with it now and after each change.
- **Acting.** `api.travel.update({op, ...})` runs the operations of the tool. The server
  checks the permissions: a player may only propose a route and take it back.
- **Notes.** `note` writes in an entry of the log what a rule did, as `{entryId, key, text,
  shown}`. Players receive only notes with `shown: true`. A key is written once per entry and
  the second attempt fails with `conflict`, so two open GM pages do not apply the same rule
  twice. An empty `text` records only the key. Prefix keys with the package's ID. An entry
  holds 8 notes of up to 500 characters.

### Trade rules

A [merchant](merchants.md) works without them, and the table then adjusts sheets by hand.
`system.trade` tells the server where the sheets keep money and items, so a
purchase, a sale or loot from a [chest](treasure.md) changes both sides in one transaction:

```json
"trade": {
  "currency": "gp",
  "actorTypes": ["character"],
  "coins": [
    { "path": "currency.gp", "value": 100 },
    { "path": "currency.sp", "value": 10 },
    { "path": "currency.cp", "value": 1 }
  ],
  "price": { "path": "cost", "units": { "gp": 100, "sp": 10, "cp": 1 } },
  "lot": "bundle",
  "items": [
    { "path": "weapons", "types": ["weapon"] },
    { "path": "inventory", "types": ["gear", "armor"] }
  ],
  "entry": {
    "id": "$id", "source": "$source", "name": "$name", "type": "$type",
    "data": "$data", "quantity": "$quantity", "equipped": false
  }
}
```

Paths are dotted keys. Worth is a whole number of hundredths of the system's main unit of
currency: here `gp` is that unit, and `value: 100` is one.

| Field | Meaning |
| --- | --- |
| `coins` | Required. The number fields that hold money, in the actor's data, and what one of each is worth. `fraction: true` lets a field hold a part of its coin |
| `items` | Required. The lists of owned items, in the actor's data. An item goes to the first list that accepts its type; a list without `types` accepts all |
| `entry` | Required. What an owned item looks like. `$id`, `$source`, `$name`, `$type`, `$data` and `$quantity` are filled in; other values are kept as written. Items can be sold only if `$id`, `$name` and `$type` are present |
| `price` | Where an item's own data has its price: a number, worth `value` each (100 when omitted), or text such as `15 gp`, with the worth of each unit in `units`. A unit is first compared as written, so `PP` and `pp` can differ. Without `price`, the host looks for a field with a usual name |
| `lot` | Where an item's own data has how many pieces its price buys. Missing means one |
| `actorTypes` | The actor types that can trade; all when omitted |
| `currency` | What new merchants show after amounts, up to 12 characters |

Payment uses the largest coins that fit and breaks at most one for change. Change and
payments to the character use coins up to the main unit. An amount that the coins cannot
express is refused. A bought item joins an identical one in the list, comparing everything
except `$id`, `$source` and `$quantity`; an equipped item therefore stays apart. The host
writes the sheet with its usual checks and revision, so an open sheet refreshes as after any
other change. A package can also call `api.trade.goods`, `buy` and `sell` from its own
interface; see the [methods](api.md#merchants-and-chests).

### Table-wide system variants

A system can declare `system.variants` to restrict the whole table to one
compatible set of documents and catalogs:

```json
"variants": {
  "storageKey": "rules",
  "selectionPath": "edition",
  "documentPath": "rulesEdition",
  "default": "classic",
  "values": ["classic", "revised"],
  "collections": {"compendiums/classic.json": "classic", "compendiums/revised.json": "revised"}
}
```

The GM writes the selection to `api.storage.table`, at the `storageKey` key, with
the revision that was read. The host validates the selected value and refreshes
dependent projections after commit. A missing selection uses `default`; deleting
the setting restores that default. Paths contain at most four object keys, never
array indices or prototype names. Collection paths must be declared in
`content.compendiums`, and all variant values must belong to `values`.

Only documents matching the active variant are visible or actionable. Missing,
null and empty document tags are neutral. Switching preserves stored documents
and reveals them again when their variant is selected. Filtering applies to
catalog metadata, single and batch reads, imports, existing documents, tokens
and combat. Native catalog indexes expose optional `variant` on packs and entries;
custom indexes expose it on explicitly tagged entries without loading bodies.
Collections excluded by their declared variant are skipped before file reads.

A compendium addon can declare `content.variant` alongside `requiresSystem` to
assign its entire catalog to one supported variant. Imported documents and
catalog read payloads retain that tag even when source entries were untagged.
Packages using these fields require a host that implements this contract; older
hosts reject the unknown manifest fields. No system-specific rules run in the
host, and changing the selection never converts existing document data.

<a id="compendiums-supplied-by-a-system-package"></a>

## Compendiums

Two kinds of package may declare up to 16 JSON collections in their
manifest:

```json
"content": {"compendiums": ["compendiums/entities.json", "compendiums/gear.json"]}
```

- A **system package** supplies actor, item and spell packs of its own
  registered document types, plus journal packs.
- A **compendium module** is an ordinary module (no `system` or
  `locales`) that declares `content`. It may supply packs for one required
  system or, without that requirement, journal packs for any table. Its `entry`
  is optional: a module without one has no browser code and only supplies
  content. A module may also declare `entry` to combine compendiums with
  browser features.

A compendium module for one system names it in `requiresSystem`, optionally with
a range of that system's package releases. The range uses the same comparisons
as SDK ranges:

```json
{
  "id": "author.bestiary",
  "name": "Bestiary",
  "version": "1.0.0",
  "sdk": { "requires": ">=1.0.0 <2.0.0", "tested": "1.0.0" },
  "description": "Creatures for the Example system.",
  "author": "Your name",
  "license": "CC-BY-4.0",
  "content": {
    "compendiums": ["compendiums/bestiary.json"],
    "requiresSystem": { "id": "author.example-system", "version": ">=1.2.0 <2.0.0" }
  }
}
```

Without `requiresSystem`, a compendium module supplies only `journal_pack`
packs and is available in tables of every system. A system package cannot
declare `requiresSystem`, and language packages cannot declare
`content`. A built-in system has no package release, so a module requiring one
must omit `version`. A compendium module is installed as an ordinary module
(`kind: "module"` for local installation, type `module` in a signed catalog
record) and its library card shows the **Compendiums** tag.

The GM activates a compendium module for a table like any other module.
Activation rejects a module that requires another system, or whose required
system is not active at a matching release, with `system_required`. It also
validates every entry against the active system's registered actor and item
types and rejects a mismatch with `incompatible_content`. The table's module
list explains either error until the GM changes the selection again. A module that stays selected after the table changes system release
keeps its selection, but its packs disappear until the GM activates a matching
release; the server log records why. One unavailable package does not hide the
packs of the system or of other modules.

Hosts up to 0.3.8 refuse to install a manifest that declares `content`
without `system`, and accept only actor, item and spell packs from system
packages.

Paths must be relative package paths ending in `.json`. Absolute paths, traversal,
URLs and symlinks outside the approved package are rejected. Each collection is
limited to 8 MiB, 64 packs and 20,000 entries in total. An entry is limited to
256 KiB; JSON nesting is limited to 24 levels. Collections contain declarative
JSON, and each entry's `data` belongs to its provider. The core does not execute
expressions or fetch external assets from those fields:

```json
{
  "name": "Example equipment",
  "packs": [{
    "id": "gear", "label": "Equipment", "type": "item_pack",
    "entries": [{
      "id": "survey-kit", "name": "Survey kit", "type": "gear",
      "systemId": "author.example-system",
      "data": {"revision": "original", "description": "Plain text"}
    }]
  }]
}
```

Supported pack kinds are `actor_pack`, `item_pack`, `spell_pack` and
`journal_pack`. Every actor, item and spell entry must use the provider's
`systemId` (the system package itself or the module's required system) and a
type registered in its `system.actorTypes` or `system.itemTypes`. Journal
entries belong to no system: they omit `systemId`, may set `type` to `diary`
(the default), `quest`, `quest_board` or `roll_table`, and keep their document in
`data` with the same shape as a [native journal](journals.md). A diary entry may instead give
plain text in `content`, which becomes its first page on import:

```json
{"id": "chapters", "label": "Chapters", "type": "journal_pack", "entries": [
  {"id": "prologue", "name": "Prologue", "content": "The road ends at a ruined gate."}
]}
```

Pack IDs must be unique within the collection; entry IDs must be unique within
their pack. IDs accept ASCII
letters, digits, dots, underscores, colons and hyphens, up to 120 characters,
and must start with a letter or digit. Names and labels are limited to 120
characters. Keep IDs and relative paths stable across updates so permissions
and entry references remain stable.

A collection may declare an optional `folder`: a list of one to four folder
names, outermost first, each up to 120 characters. The native compendium panel
shows the collection's packs inside those folders, closed by default; collections
that share a path share the folders, and inside a folder each pack shows only its
`label`. Searches and filters open folders that contain matches without changing
the folders a member keeps open. A malformed `folder` rejects the installation.
The folder is display metadata only: pack IDs, read grants, imports and the
actor folders created on import do not change. Packs from such a collection also
carry `folder`, `label` and `folderIds` in `api.compendiums.state()`; each
`folderIds` entry is the opaque ID of the matching enclosing folder. GMs can set
player and streamer access for a whole folder from its **⋯** button or through
the `compendium-folders` ownership kind. That applies the grants to every pack
beneath the folder, subfolders included, in one revisioned operation; roles left
at **No change** keep each pack's current access. Hosts before 0.3.8
ignore the field and list the packs without folders, so a package can declare it
without requiring a newer host:

```json
"folder": ["Example system", "Core rules"]
```

Installation validates the declarations and files. The native compendium UI
exposes a system's collections only in campaigns using that system's exact
active, pinned, approved and non-revoked package version, and a compendium
module's collections only in campaigns where its exact release is active.
Every read checks installed bytes against the approved archive; changing a file
does not authorize new content. Collections do not declare campaign IDs. The
host binds access internally. Item and spell packs are readable by players by
default; actor and journal packs, which can hold spoilers, stay private to the GM
until shared. Streamers see no pack without a grant. Existing compendium read
grants and role defaults control visibility; importing documents remains a GM
action. Imported documents are copies: deactivating or removing the package
leaves them in the campaign. The host treats `data` as opaque JSON and retains
the provider's fields; it does not interpret revisions or game rules. Update the
VTT base to a version supporting `content.compendiums` before installing a
package that uses this optional declaration.

Declared collection JSON files are not served by generic package asset URLs.
Read and import their entries through the table-scoped compendium API, which
checks the active packages and the user's current read grants.

A package installed from a local ZIP stays in that installation. Installing it
does not authorize distributing its content; see
[ethical module porting](ethical-module-porting.md) before you publish a
compendium built from a book or another third-party source.

Use `api.compendiums.state()` to discover visible pack and entry IDs.
`api.compendiums.read({packId, id})` still returns one entry;
`api.compendiums.read({packId, ids: [id1, id2]})` returns `{entries: [...]}`
containing the same documents in requested order. A batch accepts 1–100 unique
IDs; do not combine `id` with `ids`. Invalid or duplicate IDs produce
`invalid_data`. A missing entry fails the entire batch with `not_found`,
without partial results. Native packs retain full source documents; packs
created in a table retain their individual `kind`, `data` and `version` envelope.

Every read rechecks table membership and current grants, plus the active
version and integrity of installed collections. Reads create no mutation
receipts and publish no `compendiums.changed` event. Reusing a request ID does
not retain access after revocation. A read-only role may read under a valid
grant and still cannot import documents.

The root index contains only pack metadata and each entry's `id`, `name`,
`kind`, `type` and `version`. It does not include document bodies or archives.
`type` is the provider's registered document type, not a host rules category;
`spell_pack` is a compatibility pack kind that routes to item documents without
adding spell rules. Full documents are loaded through authorized individual or
batch reads. Installed collections share the same bounded, verified content
cache regardless of provider or document type; permissions, package selection
and revocation are checked on each request and are never cached with content.
Legacy actor imports without a type use the system's declared actor default,
the same contract as actor creation, instead of a built-in actor type.

## Private files

The files of a package have an address that any account of the installation can open. Up to 256 of
them, of any accepted type, may be listed in `privateFiles` instead:

```json
"content": {"compendiums": ["compendiums/lore.json"]},
"privateFiles": [
  {"path": "art/castle.webp"},
  {"path": "books/bestiary.pdf", "pack": {"compendium": "compendiums/lore.json", "id": "creatures"}}
]
```

Only members of a table with the module on receive such a file, through
[`api.assets.private`](module-api.md#private-files). With `pack`, which names one of the declared
compendiums and one of its packs, it follows that pack, including the permission the GM gives and
the edition of the table. The entry, the manifest and the compendiums cannot be listed. The
installation fails when a listed file is missing.

## Images for the Map Builder

Image modules are ordinary browser packages containing a manifest, one or more
JSON image catalogs and local PNG/JPEG/WebP artwork. They need no `entry` or
JavaScript. An optional entry may supply additional browser features. Install the
ZIP through **Modules → Install from ZIP**, activate its exact version for the
campaign, then open **Map Builder → Install module packs**. This host capability
starts in 0.4.1; older hosts reject the new manifest field.

Minimal `manifest.json` (choose the actual license of your artwork):

```json
{
  "id": "example.overhead-art",
  "name": "Overhead Art",
  "version": "1.0.0",
  "sdk": {"requires": ">=1.0.0 <2.0.0", "tested": "1.0.0"},
  "description": "Top-down textures and objects for Map Builder",
  "author": "Your name",
  "license": "CC0-1.0",
  "mapBuilder": {"packs": ["packs/garden.json"]}
}
```

`packs/garden.json`, with paths relative to the package root:

```json
{
  "id": "garden",
  "name": "Garden",
  "author": "Your name",
  "license": "CC0-1.0",
  "perspective": "top-down",
  "assets": [
    {"id": "grass", "name": "Grass", "file": "art/grass.png", "role": "floor", "collection": "Garden"},
    {"id": "tree", "name": "Tree", "file": "art/tree.png", "role": "decoration", "collection": "Garden", "family": "Trees"}
  ]
}
```

Include `art/grass.png`, `art/tree.png` and your license text in the ZIP alongside
`manifest.json` and `packs/garden.json`. `source` and `licenseUrl` are optional
HTTP(S) credit links at catalog level. Roles are `floor`, `wall`, `door` and
`decoration`; collection/family names have at most 80 characters. A family uses a
single role. Artwork must be directly overhead; the required perspective value
is `top-down`. Declaring this value does not automatically convert perspective.

A package can declare at most 16 catalogs, each with 1–512 images. JSON is capped
at 1 MiB, individual static images at 16 MiB/16 million pixels, and a catalog at
256 million decoded pixels. Normal archive quotas still apply. `mapBuilder`
cannot be combined with `system`, `content` or `locales` in one package.
Paths, decoded formats, release integrity and campaign activation are validated
on the server; remote image URLs and executable catalogs are not supported.

The GM imports copies into the campaign library. Imports preserve author/license
metadata and classification defaults, and retry safely without duplicating images.
Disabling or removing the module does not remove copies already in use. Project
classification is a separate revisioned edit; importing alone does not alter a
scene. The built-in installer adds the classifications as one undo step.

A module with browser code uses its supplied `api`:

```js
const {packs} = await api.mapBuilder.assetPacks();
const pack = packs.find(pack => pack.moduleId === 'example.overhead-art');
const requestId = crypto.randomUUID(); // Reuse only when retrying this import.
const imported = await api.mapBuilder.importAssetPack(
  {moduleId: pack.moduleId, packId: pack.id}, {requestId}
);
const {project} = await api.mapBuilder.read({projectId});
const known = new Set(project.document.assets.map(asset => asset.assetId));
project.document.assets.push(...imported.classifications.filter(asset => !known.has(asset.assetId)));
await api.mapBuilder.save({
  projectId, expectedVersion: project.version,
  folderId: project.folderId, document: project.document
});
```

Both calls require the GM. Read the project before saving and, on a `conflict`, read it again instead of replacing the
expected version.

## Languages

A manifest may declare `locales`, mapping locale IDs to `{ "name": "Português (Brasil)", "path": "locales/pt-BR.json" }`. Catalog files are nonempty JSON objects mapping original UI strings to translations, preserving `{name}`-style placeholders. English is built into the host and cannot be overridden; every other language, including ones the host has never seen, comes from its package without a host change. A package cannot combine `system` and `locales`.

Language packages appear in Installed modules and, like every module, in each table's Settings → Extensions list, where the GM turns them on or off for that table. An installed language is offered at once on pages outside tables, where each person chooses their language; a table page offers it only while the table has it on. New tables start with the installed language packages on; a migration turns on the language package that was previously active installation-wide in every existing table, so updating does not change any table's language. Turning one on or off reloads the GM's page; other people see the change on their next page load. There is no installation-wide switch. Turning a language on in a table verifies its installed signed archive like any module.

Each authenticated user chooses a language in their account preferences. The choice is stored in `UserPreference.locale`; a signed cookie supports the anonymous login screen. A different signed-in account does not inherit the previous account's cookie preference. Turning a language package off in a table removes its languages from that table on the next page load; it does not disable them outside tables. Removing or revoking the package removes its languages wherever it supplied them. The host falls back to English when the chosen locale is unavailable. Reload existing pages after changing availability.

The host translates application dictionaries and literal template text. Reactive template labels are translated before Datastar processes them to avoid conflicting DOM observers. Browser-created controls use the static catalog; user-authored names, chat and editable content are excluded. This does not translate PDFs, rule content or arbitrary third-party interfaces.

[Translator](https://github.com/Gravewright/translator) maintains the official catalogs and builds their ZIP; the documentation of that repository describes the workflow. Package and VTT versions are independent.

After changing native labels, run `python scripts/audit_translations.py --catalogs data/translator-source/gravewright_translator/catalogs` against an explicit Translator source checkout. The audit checks catalog parity, placeholders and literal `t(...)`, adapter `.t(...)`, `gwText`, `modalText`, `text` and `label` calls. It does not inventory every dynamic expression or template, so also check the rendered interface. The visibility panel translates its icon title, mode hints, status, accessibility labels and detached-window title through the same host adapter, including locale changes while open. Reviewed host corrections also supply its new labels to already installed Translator packages without modifying their signed archives.

## Signed catalog and activation

The marketplace uses the publisher catalog configured by the host owner; there is no built-in public feed. Installed modules load from `/api/module-packages` independently of the remote catalog and its configuration. Refreshing the marketplace discards previous remote results before loading the current catalog, and re-reads installed packages after signed revocations or installation.

The owner-only `GET /api/marketplace/status` checks local configuration without contacting the publisher or writing package files. It returns HTTP 200 with `catalogConfigured`, `trustedKeysConfigured`, `ready`, `sdk`, and `errors` (an array of `{field, code}`, where `field` is `catalog` or `keys`). The booleans indicate valid local configuration, not publisher availability. `ready` is true only when the HTTPS URL is valid and the trust store contains at least one valid key. Configuration failures return HTTP 503 from catalog and installation requests with `{ "error": "<code>" }`:

| Code | Owner action |
| --- | --- |
| `marketplace_catalog_missing` | Set the publisher's HTTPS JSON catalog URL. |
| `marketplace_catalog_invalid` | Correct the URL; credentials, invalid ports and fragments are rejected. |
| `marketplace_keys_missing` | Set the trusted public keys file path. |
| `marketplace_keys_unreadable` | Check that the file exists and the server can read it. |
| `marketplace_keys_invalid` | Correct its JSON object, key IDs or base64 Ed25519 public keys. |
| `marketplace_keys_empty` | Add at least one trusted publisher key. |

Restart the host after changing environment settings; edits to the configured keys file are read on the next request. Publisher/network failure remains `unavailable` (503), invalid catalog/package data is `invalid_data` (400), and untrusted or invalid signatures remain `permission_denied` (403). Failed trust configuration never disables signature verification.

Set `GRAVEWRIGHT_MARKETPLACE_URL` to an HTTPS JSON catalog, and `GRAVEWRIGHT_MARKETPLACE_KEYS_FILE` to a JSON file containing `{ "key-id": "base64-encoded-32-byte-Ed25519-public-key" }`. Keep private signing keys outside distributed packages and public catalogs. The catalog is an array of records:

```json
[
  {
    "id": "example.actor-counter",
    "version": "1.0.0",
    "sdk": ">=1.0.0 <2.0.0",
    "download": "https://your-publisher.example/actor-counter-1.0.0.zip",
    "sha256": "<64 lowercase hexadecimal characters>",
    "keyId": "publisher-key",
    "signature": "<base64 Ed25519 signature>"
  }
]
```

Replace the placeholders with real values. The signature covers every field except `signature`, including optional `status`, serialized with sorted keys, compact separators, ASCII escaping, and no NaN. All record values must be ASCII strings. An equivalent signer in initialized Django code is:

```python
import base64
import hashlib
from gravewright.modules.packages import canonical

# archive: the final ZIP bytes; private_key: publisher's Ed25519PrivateKey.
# record: the record above without its signature field.
record["sha256"] = hashlib.sha256(archive).hexdigest()
record["signature"] = base64.b64encode(private_key.sign(canonical(record))).decode("ascii")
```

Publish the archive and catalog over HTTPS, configure the public key, then use the owner's Marketplace screen to install the release. A GM activates it under the table's Settings → Extensions. The HTTP installation route takes only `id` and `version`, looks up the configured catalog, and verifies the selected archive. It does not accept an arbitrary archive URL from the request.

As a fully local alternative, the owner can use **Install from ZIP** in the same modal. This flow does not contact the marketplace or require a catalog or publisher keys: the local upload is the owner's explicit trust decision. The ZIP still undergoes the same manifest, compatibility, path, file-type, quota, and executable-content validation. In Systems it must declare `system`; in Modules it must not. Because module JavaScript runs on the application origin, install only trusted files.

Installation checks the archive digest, manifest identity and SDK range, entry-file presence, filenames, entry types, and extracted bytes. Limits are 64 MiB compressed, 256 MiB expanded, 4,096 entries, and 64 active modules per table. Paths cannot traverse directories or contain backslashes, percent escapes, URL punctuation, or NUL. Symlinks, encrypted entries, case-insensitive duplicate paths, disallowed extensions, and recognized native executable headers are rejected. Supported file extensions are listed in `ModulePackages.install`; license texts should use `.txt` or `.md` because extensionless files are not accepted.

By default, installed archives live under `MEDIA_ROOT/modules/archives/`; extracted packages live under `MEDIA_ROOT/modules/packages/<id>/<version>/<digest>/`. Set, for example, `GRAVEWRIGHT_MODULES_ROOT=/srv/gravewright/modules` in `.env` to choose another folder; relative paths start at the source root and changing it requires a host restart. The database stores manifests and the trusted origin of each installation. A release ID/version cannot be replaced with different bytes. Activation and authenticated asset access recheck stored content; do not edit extracted files to develop an update. Publish a new version instead.

Activation uses `{modules, replacements, expectedRevision}`. `modules` maps IDs to exact versions, `replacements` maps [areas](module-api.md#areas) such as `sheet` or `chat` to module IDs, and `expectedRevision` must equal the last read `moduleSetRevision` (`"0"` initially). A stale revision produces `conflict`. Successful changes issue a fresh revision and notify table clients. Clients also poll and reconcile on reconnect, so activation does not depend solely on socket delivery.

A signed catalog record with `status: "revoked"` revokes an installed release when that catalog is fetched, removes it from affected tables, clears its replacement preferences, and changes their revisions. This is catalog-fetch-driven revocation, not an always-connected publisher push. Returning to an older release means removing the newer one and installing the older one; stored module data is not reverted.

## Library and installation

Inside now has separate **Systems** and **Modules** libraries, with a tile/list view preference, search and pagination. **Install system** or **Install module** opens the configured catalog in a dialog filtered to that category. The native PDF system remains visible without remote configuration. Installed libraries never require a catalog fetch; catalog diagnostics appear when opening the installation browser. The old `section=marketplace` link resolves to Modules for compatibility.

An installation keeps **one release per package ID**, so each library shows one
card per package. Installing another version of an installed package, from the
catalog or from a local ZIP, replaces it exactly as **Update** does: tables using
the old release switch to the new one, interface replacements and module storage
are kept, language-package activation in each table is preserved, and the old files are removed
after commit. The response lists the replaced versions in `replaced`. The host
refuses an older version while a newer usable one is installed
(`newer_installed`) and a release whose package kind differs from the installed
one under the same ID (`package_type_changed`); remove the installed package
first. This also rejects replacing a language package with an ordinary
module, or the reverse. A release ID/version still cannot be replaced with different bytes.
Revoked releases stay recorded so their bytes cannot be installed again. The
library shows the newest non-revoked release, or the newest revoked release
when none remains usable. In the installation browser, a newer catalog release
of an installed package appears on that package's card as an update.

Hosts before 0.3.9 could leave several releases of a package installed. The
table's Extensions list also shows one row per package: the release that table
uses, or the newest one. **Update** on the newest release replaces the older
ones, and **Remove** takes them away with it, so an earlier version never
returns. When a table's packages change, open pages load the new release and
read its compendiums, document types and rules again without a reload. The same
applies to the table's system, whose name and version in Settings follow the update. Interface
languages are the exception: they change on the next page load.

Installed cards also show what a package provides: **Compendiums** when it declares `content.compendiums`, and
**For** followed by the required system's name for a compendium module. These
labels are derived from the installed manifest and do not affect catalog
categories.

New signed catalog records should include `"type": "system"` or `"type": "module"`. This field participates in the signature and must match the ZIP manifest (`system` means the manifest declares `system`). Invalid values and mismatches are rejected. Legacy records without a type remain valid and default to modules when not yet installed; installed manifests determine their actual category. Publishers of system packages must include the signed type for correct discovery before installation.

Catalog records may also declare `tags`: up to 24 unique, trimmed, nonempty Unicode strings of at most 64 characters. They participate in the canonical signature and form creator-defined categories in the installation modal. Categories are scoped to the selected package type. Missing tags remain valid and packages still appear under All packages.

Tag labels follow the interface language selected through Translator. The host
translates their presentation and recognizes aliases for Portuguese tags already
in the official catalog, such as `Tradução` and `Dados`. Those aliases are data
that keeps published packages working, not interface text. Package IDs, original
tag values, signed records and category filters retain their original identities.
Search accepts both original and translated tags. Unknown tags without a
translation remain as provided by the publisher. This host integration works
with Translator 0.1.2 and requires no change to its signed
package or the Marketplace catalog.

The installation modal receives NDJSON progress from `POST /api/marketplace/install` when `Accept: application/x-ndjson` is sent. Events have `stage` values `catalog`, `download` (actual `received` bytes and nullable `total`), `verify`, `complete` (manifest), or `error` (code). Completion is emitted only after archive verification, extraction and database installation. Without a known Content-Length, download progress is indeterminate with a byte count. The ordinary JSON endpoint remains compatible. Disconnecting a browser does not roll back an installation already running; refresh the installed library to check its result.

Django packages are not accepted: installation answers `django_module`, and the catalog leaves out records of that type. One
left by a VTT up to 0.5.2 is no longer loaded, appears in the library as **Not accepted** and can be removed. The tables it
created in the database and the files in `extensions/django` are not deleted.

## Where the code is

| File | Responsibility |
| --- | --- |
| [`packages.py`](../../gravewright/modules/packages.py) | Signatures, archive validation, immutable installation, activation revisions, JSON storage |
| [`models.py`](../../gravewright/modules/models.py) | Installed releases, table activation, stored values, live data |
| [`views.py`](../../gravewright/modules/views.py) | Owner/GM routes, downloads, assets, storage |
| [`frontend.py`](../../gravewright/modules/frontend.py) | Data calls of a module, checked and sent to the domain |
| [`live.py`](../../gravewright/modules/live.py), [`cards.py`](../../gravewright/modules/cards.py) | Live data and its audience; chat cards |
| [`database.py`](../../gravewright/modules/database.py) | Declared collections: format, readers, queries and limits |
| [`private_files.py`](../../gravewright/modules/private_files.py) | Private files of a package and who reads each one |
| [`module-runtime.js`](../../gravewright/modules/static/gravewright_modules/module-runtime.js) | Import, `setup(api)`, status and end of each module |
| [`module-api.js`](../../gravewright/modules/static/gravewright_modules/module-api.js) | The `api` a module receives |
| [`areas.js`](../../gravewright/modules/static/gravewright_modules/areas.js) | Buttons, menus, sections, tabs and replacements in each part of the table |
| [`renderer.js`](../../gravewright/modules/static/gravewright_modules/renderer.js) | What modules draw on the map: checks, limits, attachments and animations |
| [`browser-bridge.js`](../../gravewright/modules/static/gravewright_modules/browser-bridge.js) | Requests of a module: domains, storage, database, live data, cards and package files |
| [`workspace.js`](../../gravewright/modules/static/gravewright_modules/workspace.js) | Finds the open sheets and panels, runs the modules of the table and lists them in Settings |

The `extensions/api` folder (`GRAVEWRIGHT_API_MODULES_ROOT`) is for the sources of the modules you write. Nothing is
loaded from it, and git ignores its content. A configured folder that does not exist prevents startup.

Before porting a module from another platform, read [ethical module porting](ethical-module-porting.md).

## Verification

From the repository root:

```sh
uv run --locked python manage.py test gravewright.modules gravewright.table.tests.test_frontend_api gravewright.table.tests.test_public_api
node --test tests/modules/*.test.mjs
uv run --locked python tests/e2e/frontend_api.py
uv run --locked python tests/e2e/module_api.py
```

Browser tests require the development dependencies and installed Playwright browser; see [testing](testing.md). Exercise activation/deactivation, a failed `setup`, scene changes, membership loss, reconnect, stale storage revisions, and the GM/player views of any new operation.
