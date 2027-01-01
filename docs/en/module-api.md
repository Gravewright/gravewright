# Module API

[Documentation index](../README.md) · [Português](../pt-BR/module-api.md) · [Packages and operation](modules.md) · [Data methods](api.md)

A module is a package whose entry exports one function, `setup(api)`. Everything it can do in a
table is in that `api`, grouped by the part of the table it concerns: `api.sheet`, `api.chat`,
`api.map` and so on. This is the only API Gravewright has for modules, and its version is
**1.0.1**. The code runs in the browser, in JavaScript; Python or Django modules are not accepted.

| Page | What it has |
| --- | --- |
| This one | Screens, buttons, menus, drawing on the map, live data, database, PDF and limits |
| [Data methods](api.md) | Reading and changing actors, tokens, scenes, journals, combat and the rest of the table |
| [Packages](modules.md) | The manifest, systems, compendiums, images, languages, installation and publication |

```javascript
export default {
  setup(api) {
    api.sheet.addButton('Greet', async ({ actor }) => {
      await api.chat.send(`Hello, ${actor.name}`);
    });
  },
};
```

Nothing else needs to be exported. The entry is an ES module of the page, without isolation;
read [the trust boundary](modules.md#trust-and-installation-boundaries) before publishing one.

- `setup` may be asynchronous and has 15 seconds to finish.
- Everything a module adds goes away by itself when the GM turns the module off, when the
  table's modules change or when the page closes. `api.onStop(fn)` is only for what the module
  created outside the API, such as a timer. `api.signal` is aborted at the same moment.
- A module whose `setup` fails is turned off on that page alone. The others keep running and
  **Settings → Extensions** shows *Could not start.* next to it.
- Modules start in the order of the table, and each keeps running when another is turned on
  or off.

## Rules every command follows

**Adding returns a handle.** `handle.remove()` undoes the addition. Buttons and menu entries
also have `handle.update({...})`, which changes only the fields given. Everything that shows on
screen has [`handle.style(...)`](#styles).

**Buttons** take a label and a function, or an object:

| Field | Meaning |
| --- | --- |
| `label` | Text, up to 120 characters. Required |
| `run` | What the click does. Receives what was clicked, described in [Areas](#areas) |
| `icon` | `game-icons/<author>/<name>` or `comigo/<name>` from the [catalog](../../gravewright/web/static/gravewright_web/vendor/rpg-icons/catalog.json), or the path of an SVG in the package |
| `for` | Who gets it: `gm` (default), `player` or `everyone` |
| `when` | A function; the button is shown while it answers true |
| `key` | A shortcut such as `Shift+F`. The user can change it in the shortcuts of the table |
| `active`, `badge`, `disabled`, `danger` | Pressed state, small counter, disabled and red |

While `run` works, its button does not accept another click. If it fails, its message is shown
to who clicked. A streamer never gets buttons or menu entries.

**Sections** are space of the module inside a part of the table: `addSection(render, {title,
position, for, types})`. `position` is `top` or `bottom`. `render(root, instance)` draws in
`root` and may return a cleanup function.

**Replacing** draws in the place of the native content: `replace(render)` or, in sheets and
journals, `replace(types, render)`. When several modules replace the same thing, the GM's choice wins, then the
module of the table's system, then the only one left; without any of these the native content
stays. If `render` fails, the native content comes back in that window, and the next one tries again.

**Errors** have a `code`: `not_found`, `permission_denied`, `invalid_data`, `conflict`,
`limit`, `unavailable`, `cancelled` or `stale_context`. A command an area does not have fails
with `unavailable` and names it.

Hiding a button does not protect anything. Every call to the server is checked there with the
permissions of the member using the module.

## Areas

| Area | What it is | `run` and `when` receive |
| --- | --- | --- |
| `api.toolbar` | The GM's top bar and the tool bar | `{}` |
| `api.sheet` | Open sheets of actors, tokens and items | `{sheet, actor, token, item}` |
| `api.chat` | The chat panel; its menu is the one of a message | `{}`; in the menu, `{message, roll}` |
| `api.dice` | The result of each roll in the chat | `{message, roll}` |
| `api.combat` | The combat panel | `{}` |
| `api.map` | The open scene | `{scene, point}` |
| `api.tokens` | Tokens: context menu, and the **Conditions** window for buttons and sections | `{token, tokens}` |
| `api.scenes`, `api.actors`, `api.items` | The panels of scenes, actors and items | `{}` |
| `api.journals` | Open journals | `{journal}` |
| `api.compendiums` | The compendium panel | `{}` |
| `api.travel` | The **Travel** window | `{}` |
| `api.settings` | The preferences of the table | — |
| `api.objects`, `api.cards`, `api.audio`, `api.trade`, `api.clocks`, `api.clues`, `api.mindmaps`, `api.mapBuilder`, `api.blueprints`, `api.library`, `api.system`, `api.ownership` | Data only | — |

The general commands and where each exists:

| Area | `onOpen` `onClose` | `onChange` | `open` | `addButton` | `addMenu` | `addSection` | `replace` | `root` |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `toolbar` | | ✓ | | ✓ | | | | ✓ |
| `sheet` | ✓ | ✓ | ✓ | ✓ | | ✓ | ✓ | in the sheet |
| `chat` | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `dice` | | | | ✓ | ✓ | ✓ | ✓ | ✓ |
| `combat`, `scenes`, `actors`, `items`, `journals` | ✓ | ✓ | ✓ | ✓ | | ✓ | ✓ | ✓ |
| `compendiums` | ✓ | ✓ | ✓ | ✓ | | ✓ | | ✓ |
| `map` | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | | ✓ |
| `tokens` | | ✓ | | ✓ | ✓ | ✓ | | |
| `travel` | ✓ | ✓ | | ✓ | | ✓ | | ✓ |
| `settings` | ✓ | | ✓ | | | ✓ | | ✓ |
| `objects`, `cards`, `audio`, `trade`, `clocks`, `clues`, `mindmaps` | | ✓ | | | | | | |

`onOpen(fn)` runs for what is already open and for what opens later. `onChange(fn)` of an area
with data runs once with the current state and again after each change; it follows the scene
the member has open. For sheets it runs when the document changes, also while the connection was down, and for the map when the
view moves. `root` is the element itself, for what no command covers; its content is not part
of the API and may change.

Each area with data also has its [data methods](api.md#methods-and-payloads), such as
`api.actors.list()`, `api.combat.nextTurn()` and `api.audio.play(...)`.

### Toolbar

```javascript
api.toolbar.addButton('Weather', () => weather.open());

api.toolbar.addButton({
  label: 'Stage', icon: 'game-icons/lorc/drama-masks',
  tools: [
    { id: 'place', label: 'Place', icon: 'icons/place.svg' },
    { id: 'clear', label: 'Clear', icon: 'icons/clear.svg', danger: true, run: () => clearStage() },
  ],
});
api.toolbar.onChange(tool => { root.hidden = tool !== 'place'; });
```

A button with `tools` is a workspace, as Lighting is: choosing it swaps the tools at the bottom.
A tool with `run` acts at once. One without `run` stays chosen, and `api.toolbar.tool` answers
its `id`. Native tools appear as `layer:tool`, such as `game:select`. `api.toolbar.select(tool)`
chooses either kind. Only the GM has this bar; a workspace takes up to 12 tools.

### Sheets

`api.sheet.onOpen(sheet => ...)` receives each sheet as it opens. `{types}` limits a command to
some document types.

| In a sheet | |
| --- | --- |
| `kind`, `actor`, `token`, `item` | `actor`, `token` or `item`, and the documents; those that do not apply are `null` |
| `data` | The content of the sheet, a copy for this module |
| `canEdit`, `save(changes)` | `save` merges the given fields into `data`. Objects merge; lists and other values are replaced |
| `addButton`, `addSection`, `addTab(title, render)`, `replace(render)` | Only in this sheet |
| `onChange(fn)`, `onClose(fn)` | Only of this sheet |
| `beforeClose(fn)` | Runs before the window closes. A promise is awaited and a failure keeps the sheet open |
| `size({width, height})` | The size the window opens with, in pixels. `height: 'content'` follows the content. The size the person gave the window wins |
| `root` | The element |

```javascript
api.sheet.replace('hero', (root, sheet) => {
  const health = document.createElement('input');
  health.type = 'number'; health.disabled = !sheet.canEdit;
  const draw = () => { health.value = sheet.data.health ?? 0; };
  health.onchange = () => sheet.save({ health: Number(health.value) });
  root.append(health); draw();
  sheet.onChange(draw);
});
```

`save` fails with `conflict` when somebody else changed the sheet first; the sheet is read
again, `onChange` runs and the module decides whether to repeat. A sheet the GM only presents
has `canEdit: false` and takes no buttons. `api.sheet.open` takes an actor's id, `{token: id}`
or `{item: id}`.

### Chat and dice

```javascript
await api.chat.send('A bell rings.');
api.chat.command('bell', { label: 'Ring the bell', run: ({ text }) => ring(text) });

api.chat.action('defend', ({ message, data }) => defend(data.tokenId));
await api.chat.addCard({
  title: 'Attack', text: 'The ogre swings its club.', image: { actor: ogreId },
  buttons: [{ label: 'Defend', action: 'defend', data: { tokenId }, for: 'player' }],
});

api.dice.onRoll(({ roll, author }) => { if (roll.total === 20) celebrate(author); });
```

- **Messages.** `api.chat.onMessage(fn)` receives each message on the screen, history included,
  with `id`, `text`, `author`, `roll`, `card`, `visibility`, `sceneId` and `at`. The message has
  its own `addButton` and `addSection`.
- **Rolls.** `api.dice.onRoll(fn)` receives only new rolls. `roll.total` is the number the chat
  shows, or `null` when the result is not one number; `roll.expression`, `roll.result` and
  `roll.batch` have the details.
- **Commands.** `/bell some text` runs the command only in the browser of who typed it and is not
  sent. Names use lowercase letters, digits and hyphens; those of the table (`roll`, `r`, `rs`,
  `gmroll`, `w`, `gm`, `me`) are taken.
- **Cards.** A card is a message, readable also with the module turned off. Its buttons name an
  action and `api.chat.action(name, fn)` says what it does, so they still work after a reload.
  `image` is `{actor: id}`, `{token: id}` or a picture of the package. `audience` is `everyone`,
  `gm` or `{players: [ids]}`. A card takes 6 buttons, a title of 120 characters and a text of
  1,800; the `data` of a button takes 2 KB. `style` is a file of [`api.styles.load`](#styles).

### Map and tokens

Points are `{x, y}` in pixels of the scene.

| Command | |
| --- | --- |
| `api.map.scene` | `{id, name, width, height, grid}` of the open scene, or `null` |
| `api.map.pick('point')`, `pick('token')` | Asks the user to click; answers the choice, or `null` when it is given up |
| `api.map.attach(point, element, options)` | Holds an element at a point as the map moves |
| `api.tokens.attach(token, element, options)` | Holds an element beside a token as it moves. It hides while the token is not visible to this member |
| `api.map.focus(point)` | Centers the view of this page |
| `api.map.toScreen(point)`, `toMap(point)` | Between the scene and the board on the screen |
| `api.map.root` | A transparent layer of this module over the map. It lets clicks through |
| `api.tokens.selected`, `onSelect(fn)` | The selected tokens |
| `api.tokens.onMove(({token}) => ...)` | A token changed cell |

Options of `attach`: `side` (`top`, `bottom`, `left`, `right`, `center`), `offset` in pixels,
`scale` (`screen` keeps the size, `map` follows the zoom) and `clickable`. The other side is used
when the chosen one does not fit. The handle has `update({point, side, offset})`, `style(...)` and `remove()`.

`api.map.addMenu` is the right click on an empty point with the selection tool.
`api.map.addButton` and `addSection` stay in the corner of the map. `api.tokens.deathMarker`
is described with the [data methods](api.md#death-markers).

## Drawing on the map

`api.renderer` draws shapes, text, images, videos and animated sprites inside the board, on the graphics card. Each page draws for
itself: nothing is saved or sent. Send the data with [`api.live`](#live-data) or [`api.database`](#database)
and draw from it on each page.

```javascript
api.map.onOpen(async () => {
  const layer = api.renderer.addLayer({ id: 'auras', position: 'belowTokens' });
  const aura = layer.draw({ shape: 'circle', radius: 100, fill: '#7C3AED40', stroke: '#7C3AED' });
  aura.attach({ token: tokenId });
  aura.animate({ to: { scale: 1.1 }, duration: 900, repeat: Infinity, yoyo: true });
});
```

**Layers** belong to the open scene and end with it, also when its size or grid changes. One added in
`setup` goes to the scene that is open, or to the first that opens. To draw in every scene, add the layers in
`api.map.onOpen`.

| Command | |
| --- | --- |
| `api.renderer.addLayer({id, position, order, visible, opacity})` | A layer of this module. `order` goes from −100 to 100 among the layers of the same position |
| `api.renderer.getLayer(id)` | The layer, or `null` |
| `layer.draw({shape, ...})`, `addText({...})`, `addSprite({...})` | Adds an object |
| `layer.update({order, visible, opacity})`, `clear()`, `remove()` | Changes it, empties it or ends it |

| `position` | Where it is |
| --- | --- |
| `aboveMap` | Over the map and its grid, under the images placed by the GM |
| `belowTokens` | Under the tokens |
| `aboveTokens` | Over the tokens, always inside what the member can see |

The fog and the darkness of the scene cover the three as they cover the map.

**Objects.** `x` and `y` are pixels of the scene and mark the center of circles, ellipses, rectangles, texts
and images; `anchor` (a number or `{x, y}`, from 0 to 1) moves that point in the last three. The points of a polygon or
line are relative to `x`, `y`.

| Object | Fields |
| --- | --- |
| `circle` | `radius` |
| `ellipse`, `rect` | `width`, `height`; `anchor` in `rect` |
| `polygon`, `line` | `points`, a list of `{x, y}` |
| Text | `text`, `font`, `size`, `bold`, `color`, `align`, `maxWidth`, `anchor` |
| Image | `asset`, `width`, `height`, `anchor` |
| Shapes and texts | `fill` (not in lines and texts), `stroke`, `strokeWidth` |
| All | `x`, `y`, `rotation` in degrees, `scale`, `scaleX`, `scaleY`, `opacity`, `visible` |

Colors are `#RGB`, `#RRGGBB` or `#RRGGBBAA`. `asset` is the address of an image of this site, such as
`api.assets.url('icons/skull.svg')`; other sites are refused.

| Command of an object | |
| --- | --- |
| `update({...})` | Changes only the fields given |
| `attach({token: id}, {offset, scale})`, `attach({x, y}, ...)` | Follows the token, while it is dragged too, or stays at a point. `scale` is `map` (default) or `screen`, which keeps the size at any zoom |
| `detach()`, `remove()` | Leaves it where it is, or removes it |
| `animate({to, duration, easing, repeat, yoyo})` | Changes `x`, `y`, `rotation`, `scale`, `scaleX`, `scaleY` and `opacity` over `duration` milliseconds |

What is attached to a token hides while this member does not see the token. An attached object takes no `x`
and `y`: use `offset`.

`easing` accepts the curves listed below; `animate` defaults to `easeInOut`. `repeat` is how many more times it plays, or
`Infinity`; `yoyo` goes back on every other one. The animation has `pause()`, `resume()`, `cancel()` and the
promise `finished`, which answers `finished` or `cancelled`. A newer change to a property cancels the
animation that was changing it. With the reduced motion of the system, an animation goes straight to its end and an
endless one does not move.

A command on something that ended fails with `stale_context`. A layer that cannot be drawn is removed and
reported; the board and the other layers stay. Drawings take no clicks: use `api.map.pick`, `api.map.addMenu`
or `api.map.attach` for them. The module does not receive the graphics engine.

### Timelines and managed media

Feature flags: `renderer.timelines.v1` and `renderer.media.v1` in
`api.capabilities().modules.features`. All times below are milliseconds.

```javascript
const source = api.renderer.load({ type: 'video', url: api.assets.url('effects/beam.webm') });
await source.ready;
const layer = api.renderer.addLayer({ id: 'beam', position: 'aboveTokens' });
const beam = layer.addVideo({ source, x: 200, y: 200, width: 80, loop: false });
await beam.ready;
const sequence = api.renderer.timeline({
  tracks: [{ target: beam, keyframes: [
    { at: 0, opacity: 0, scaleX: 1 },
    { at: 200, opacity: 1, scaleX: 2, easing: 'easeOutCubic' },
    { at: 800, opacity: 0, scaleX: 1 },
  ] }],
  markers: [{ at: 200, name: 'bright' }],
});
await beam.play();
sequence.play();
await sequence.finished;
beam.remove();
source.release();
```

`timeline({tracks, markers?})` starts paused. Tracks run in parallel; each names an
object of this module and at least two strictly increasing keyframes, starting at
zero. Each animated property must occur in the first frame. Frames accept `x`, `y`,
`rotation`, `scale`, `scaleX`, `scaleY` and `opacity`; attached objects cannot animate
`x` or `y`. A property's next explicit stop supplies its interpolation curve.
Curves for timelines and `animate` are `linear`, `easeIn`, `easeOut`, `easeInOut`,
`easeInCubic`, `easeOutCubic`, `easeInOutCubic` and `step`. Per-axis scales multiply `scale`.

The handle has `play()`, `pause()`, `seek(time)`, `cancel()`, `duration`, `position`,
`finished` and `onMarker(handler)` (returns `remove()`). `finished` resolves once to
`finished` or `cancelled`; an ended timeline cannot restart. Seeking samples visuals
without firing markers. Forward playback emits crossed markers; they are local
presentation cues, never receipts for gameplay changes. A conflicting update or
animation, removal of a target, scene/floor change or module shutdown cancels the
whole timeline. Reduced motion settles playing timelines at their final values.

`renderer.load({type, url, ...})` returns `{ready, metadata, release()}`. The resource
belongs to its module. URLs must be authenticated same-origin HTTP(S); redirects
and foreign URLs are refused. Types and consumers:

| Source | Creation and controls |
| --- | --- |
| `image` | `layer.addSprite({source, width?, height?, anchor?, ...placement})`; `ready` |
| `video` | `layer.addVideo({source, loop?, ...})`; `ready`, `play()`, `pause()`, `seek(time)`, `duration`, `position` |
| `atlas` | `layer.addAnimatedSprite({source, clip?, loop?, ...})`; the same playback controls |

An atlas supplies `frames: [{x, y, width, height}]` in integer source pixels,
`fps` (1–60, default 24), and optional `clips: {name: [frameIndices]}`. Without `clip`,
all frames play in order. Playback starts paused. Metadata includes `type`, `width`,
`height`, `duration`, `bytes`, `frames` and clip names; atlas playback duration depends
on the chosen clip. Images support PNG, JPEG, WebP, AVIF and GIF; videos support
WebM, MP4 and Ogg video when the browser supports their codec. Packages may include
`.webm`, `.mp4` and `.ogv`. Decoder failures reject `ready` and remove failed objects.

Videos are muted; audio remains in the table mixer. Hidden layers, hidden token
attachments, hidden tabs and reduced motion suspend playback. Native image/video
elements, blobs and GPU objects never enter the package API. `release()` is
idempotent; displayed objects keep their source until removal. Closing a scene
destroys its objects, decoders and textures; module shutdown also releases sources.

Limits: 8 timelines per module/32 per table; 32 tracks, 128 keyframes per track,
128 markers, and 10 minutes per timeline. Tracks count against the existing
animation quota even while paused. Media permits 16 handles per module/64 per table,
32 MiB per source, 4096 pixels per dimension and 16 Mi decoded pixels per source;
shared decoded sources plus playback canvases have a 64 Mi-pixel budget. Videos
are limited to 4 per module/8 per table and 10 minutes each. Atlases permit 512 frames
and 32 clips of up to 512 indices each. Media objects also count toward image/object
quotas. These timelines are local; shared presentations use `api.live.play`.

### Masks and filters

Features `renderer.masks.v1` and `renderer.filters.v1` provide
`setMask(definition | null)` and `setFilters(definitions)` on every layer object.
Masks use local coordinates before placement, scale and rotation; for sprites,
these are source pixels relative to the anchor. Accepted shapes:

```javascript
object.setMask({shape: 'rect', x: 0, y: 0, width: 100, height: 80});
object.setMask({shape: 'circle', x: 0, y: 0, radius: 40});
object.setMask({shape: 'polygon', points: [{x: 0, y: 0}, {x: 80, y: 0}, {x: 0, y: 80}]});
object.setFilters([{type: 'blur', value: 4}, {type: 'tint', color: '#66AAFF'}]);
object.setMask(null); // Remove the module mask.
object.setFilters([]);
```

`brightness`, `contrast` and `saturation` take `value` from 0 to 4, with 1 neutral;
`hue` takes degrees from -180 to 180; `blur`, 0 to 16; `tint`, a `#RRGGBB` `color`.
Limits are 4 filters per object, 32 per module and 128 per table, and 256 vertices
per mask. Intermediate buffers are bounded by the viewport and approximately
4 million pixels. Filters run before the custom mask; host vision, fog and
permissions still apply afterward. Filters cannot reveal hidden tokens or accept
arbitrary shaders. Removing the object releases its resources.

### Overlapping scene levels

Feature `scenes.levels.v1` exposes `api.scenes.levels` and the current `api.map.level`
(also `api.map.scene.levelId`). `api.map.setLevel(levelId, options)` selects a view;
`null` selects the original base level. A change closes the old map context and
opens the new one, disposing renderer contributions. Use `map.onOpen` to recreate them.
The native **Scene levels** control uses the same server commands and shared modals.
See [level data methods](api.md#scene-levels) for placement, revisions and permissions.

## Styles

```javascript
const style = api.styles.load('styles/greeting.css');

api.chat.addButton('Greet', () => api.chat.send('Hello, adventurers!')).style(style);
api.sheet.addSection(draw).style(style);
api.tokens.addMenu('Make it speak', speak).style({ color: 'var(--accent)' });
```

`.style(...)` takes a file loaded with `api.styles.load`, an object with CSS properties, or both,
and answers the same reference. Any CSS is accepted.

| Where | What `:scope` is |
| --- | --- |
| `addButton`, `addMenu` | The button or the menu entry |
| `addSection`, `addTab`, `replace` | The section, the content of the tab, the replacement |
| `api.toolbar.addButton` | The button in the top bar. Each of its `tools` has a `style` field, with a style, an object or a list of them |
| `api.map.attach`, `api.tokens.attach` | The attached element |
| `api.screen.window`, `modal`, `stage` | The whole window, title bar included, or the stage |
| `api.chat.addCard({style})` | The whole message, on the page of each reader. Only a loaded file |

**A file** reaches only the items it was given to and what is inside them, so its selectors need
no prefix:

```css
:scope { background: #5b2a2a; }
:scope:hover { background: #7a3838; }
.title { font-weight: 700; }
@media (width < 600px) { :scope { font-size: 13px; } }
```

- Addresses in `url()` start from the file. `@import` is refused: load each file.
- The names of `@keyframes` and `@font-face` belong to the page. Start them with a name of the module.
- `load` answers `{path, ready, applyTo, remove}`. `ready` is a promise that fails when the file is
  not in the package. `applyTo(element)` styles an element the module created, such as a form or
  something in `api.map.root`.

**An object** uses property names in camelCase, `--names` as they are, and `hover`, `active`,
`focus` and `disabled` for those states. Values are CSS texts; a number is written without a unit.

```javascript
const button = api.chat.addButton('Whisper', open).style(style, { opacity: 0.8, hover: { opacity: 1 } });
button.style({ opacity: null });
button.style(null);
```

Each call adds to the previous ones. `null` in a property removes it, and `.style(null)` removes
everything. An object wins over a file, and both win over the style of the table. Between files,
the one loaded last wins.

The colors and sizes of the table are variables, such as `--surface`, `--text`, `--text-muted`,
`--border`, `--accent`, `--danger-text`, `--space-2` and `--radius-sm`. They follow its theme.

`api.screen.confirm` has no `.style()`, and [`api.renderer`](#drawing-on-the-map) has its own options.

## Screen

| Command | |
| --- | --- |
| `api.screen.window({title, width, render, canClose, onClose})` | A movable window with the frame of the table. Answers `{open, close, update, style, isOpen}`; it opens with `open()` |
| `api.screen.modal({title, width, render, canClose, onClose})` | The same over a blocked table, opened at once |
| `api.screen.form({fields, values, submit})` | A form element to place anywhere |
| `api.screen.confirm({title, text, name, label})` | The table's question before a removal; answers `true` or `false` |
| `api.screen.stage({...})` | One scene over the map or the table, below |
| `api.screen.aside(run)` | Takes the open sheets, windows and modals off the map while `run` works, and answers what it answers |


`render(body, window)` draws and may return a cleanup.

While `canClose()` answers `false` the window stays open to ×, Escape and `close()`. It may also
answer a promise, such as a save: the window waits for it, and stays open when it answers `false` or
fails. `close()` answers a promise that tells whether the window is gone. `close(true)` closes it
anyway, and so does turning the module off.

```javascript
api.screen.modal({ title: api.t('Notes'), render, canClose: () => saveNotes() });

const point = await api.screen.aside(() => api.map.pick('point'));
```

```javascript
const panel = api.screen.window({
  title: api.t('Weather'),
  render(body) {
    body.append(api.screen.form({
      fields: [
        { id: 'sky', type: 'select', label: api.t('Sky'), options: ['Clear', 'Rain'] },
        { id: 'wind', type: 'range', label: api.t('Wind'), min: 0, max: 10, step: 1 },
      ],
      submit: { label: api.t('Apply'), run: values => sky.set(values) },
    }));
  },
});
```

Field types: `text`, `textarea`, `number`, `range`, `toggle`, `select`, `color`, `image`,
`sound`, `actor` and `token`. The last four list what the member can read: `actor`, `token` and `sound`
answer an id, and `image` answers `{actor: id}`. A field also takes `required`, `min`, `max`,
`step`, `default`, `placeholder` and, for `select`, `options` as texts or `{label, value}`. An
error thrown by `submit.run` appears in the form.

**The stage** shows one thing to everybody. With a `source`, it opens on each page that
receives the value and closes when the value ends:

```javascript
const line = api.live.value('line', { audience: 'everyone' });
api.screen.stage({
  source: line, cover: 'map', backdrop: 'dim', enter: 300, exit: 300,
  render(root, { text }) { root.textContent = text; },
});
await line.set({ text: 'Who goes there?' }, { expires: 8000 });
```

`cover` is `map` or `table`; `backdrop` is `none`, `dim` or `blur`. Only one stage is open at a
time. The GM can always close it, for everybody; a player can close one without a `source`. The
fades respect the reduced motion of the system.

## Live data

What a module writes in `api.live` reaches the pages of its audience at once, and those that open
or reconnect later while it lasts.

```javascript
const speech = api.live.value('speech', { audience: 'everyone', expires: 8000 });
await speech.set({ text: 'Halt!' });
speech.onChange(value => { bubble.hidden = !value; if (value) bubble.textContent = value.text; });

const omens = api.live.list('omens', { audience: { scene: sceneId } });
const id = await omens.add({ name: 'Raven' });
await omens.update(id, omen => ({ ...omen, seen: true }));
await omens.remove(id);
```

| Command | |
| --- | --- |
| `value.get()`, `set(value)`, `update(fn)`, `clear()`, `onChange(fn)` | One value, or `null` |
| `list.items`, `add(value)`, `update(id, fn)`, `remove(id)`, `clear()`, `onChange(fn)` | Up to 200 items, each with its `id`; `onChange` receives `{items, added, changed, removed}` |
| `api.live.image({actor: id})`, `image({token: id})` | A picture inside a value. Whoever receives the value can see it, also without access to the actor |

`audience` is `gm` (the default), `everyone`, `{players: [ids]}`, `{scene: id}` or
`{seesToken: id}`. The last one follows sight: the value reaches a player when the token appears
and leaves when it goes out of sight. A GM receives everything. The server decides, and a member
outside the audience is not told that the value exists.

Only the GM writes. `expires` is in milliseconds, up to 30 days. `update(fn)` reads again and
repeats when somebody else wrote first. A value has 16 KB, a module 1 MB per table and 10 writes
per second.

What must last belongs in storage, or in the [database](#database) when it is many records:

| Storage | Scope | Who writes |
| --- | --- | --- |
| `api.storage.user` | Module, table and user | The user |
| `api.storage.table` | Module and table | The GM; members read |
| `api.storage.local` | Module and browser, shared by its users and tables | Anyone there |

`get(key)` of the first two answers `{value, revision}` or `null`, and `list(prefix)` the keys with their revisions.
`set(key, value, {expectedRevision})` and `delete(key, {expectedRevision})` take the revision that
was read, or `null` to create, and fail with `conflict` when it changed. A value has 256 KB and a
scope 4 MB. `storage.local` has only `get(key)`, `set(key, value)` and `delete(key)` with the value itself.
Stored values outlive turning the module off and updating it.

### Synchronized audiovisual presentations

Feature `live.presentations.v1` adds `api.live.play(definition, options)`,
`api.live.presentations()` and `api.live.clock()`. Only a GM publishes or controls
presentations; players receive authorized projections, and streamers do not send
preparation acknowledgements. Video remains muted; sound uses authorized native
mixer tracks, including master volume, channels and mute.

```javascript
const show = await api.live.play({
  sceneId: api.map.scene.id, levelId: api.map.level, duration: 5000,
  objects: [{id: 'pulse', kind: 'circle', options: {x: 300, y: 300, radius: 40, fill: '#66AAFF'},
    keyframes: [{at: 0, opacity: 0}, {at: 500, opacity: 1}, {at: 5000, opacity: 0}]}],
  sounds: [{trackId, at: 0, until: 5000, gain: 0.3}]
}, {audience: 'everyone', preparationMs: 1000, onUnready: 'start', lateJoin: 'seek'});
await show.pause();
await show.resume();
await show.cancel();
const timing = await api.live.clock();
```

`definition` contains `sceneId`, optional `levelId` (base by default), `duration` in
milliseconds, and `objects`/`sounds`. Each object declares `id`, `kind`, `options`,
and may declare `at`, `until`, `keyframes`, `mask` and `filters`. Kinds: `rect`,
`circle`, `ellipse`, `polygon`, `line`, `text`, `sprite`, `video`, `animatedSprite`.
Media uses `source: {path: 'assets/clip.webm'}` within its own package; atlases also
supply `frames`, `clips` and `fps`. Arbitrary URLs are refused. Sounds use
`{trackId, at?, until?, gain?, loop?}`. Limits per definition are 64 objects, 8 sounds,
64 KiB and 10 minutes, with at most 32 keyframe tracks, 32 filters, 16 media sources
and 4 videos. Each track accepts 64 keyframes, or 63 when a nonzero object start
requires an initial hold frame. Local renderer/media quotas still apply. At most
4 active presentations per module and 16 per campaign are allowed; the campaign
retains at most 128 presentations and 4,096 receipts within the one-day retention
period. A presentation accepts at most 100 readiness memberships.

Audiences follow `api.live`. `preparationMs` accepts 100–10,000 ms. The server fixes
`startsAt` and the deadline; `onUnready: 'start' | 'cancel'` decides what happens
without acknowledgements from all eligible members, including disconnected members.
`lateJoin: 'seek' | 'restart' | 'skip'` controls late arrival; a local restart still
ends with the authoritative presentation lifetime. `play` returns
`{id, state, revision, finished, pause, resume, cancel}`; controls accept
`{expectedRevision?, requestId?}` and reject stale revisions. Reuse `requestId` only
to retry the same command after a lost response. Reconnection restores persisted
transport; scene changes, lost audience and disposal stop local resources.
Descriptions and receipts have one-day retention.

`show.local` and `presentations()[i].local` report preparation, failure and
`audioBlocked`. Blocked autoplay requires interaction with the existing audio
controls. Clock negotiation repeats every 30 seconds during playback and on
reconnection; hidden tabs suspend local playback.

`clock()` negotiates server samples and returns
`{offset, uncertainty, roundTrip, sampledAt}` in milliseconds. Synchronization is
approximate and subject to latency, decoding, hidden tabs and browser autoplay
policy; sample-exact audio alignment is not promised. `presentations()` snapshots
provide authorized state and position calculated at the time of the read.

### Effects spanning floor planes

Feature `live.spatialPresentations.v1` extends `api.live.play` with
`definition.spatial`. All planes share the same objects, XY coordinates, timeline
and sound playback:

```javascript
const column = await api.live.play({
  sceneId: api.map.scene.id, duration: 4000,
  spatial: {
    planes: [{levelId: null, elevation: 0}, {levelId: upperFloorId, elevation: 3}],
    bounds: {x: 180, y: 180, width: 60, height: 60}
  },
  objects: [{id: 'column', kind: 'rect',
    options: {x: 210, y: 210, width: 60, height: 60, fill: '#66AAFF'}}]
}, {audience: 'everyone'});
```

Use one to four distinct authorized floor planes. Elevations use the scene's
physical units; bounds and object coordinates use scene pixels. The server
projects only the area visible from the recipient's selected floor, applying
surfaces, openings, walls, observer range and source/destination fog. Private floors
are excluded before projection. Players receive the selected floor and its
visibility mask, without the authored plane list or private floor identities.
A participant without an authorized observer receives no spatial effect; a
streamer does not borrow a player's observer.

Coverage uses a conservative grid of at most 32 by 32 cells and up to four
authorized observers, with the existing geometry budget. Small openings may be
omitted; this is not exact per-pixel visibility. Cached projections are invalidated
by relevant geometry, fog, floor and observer changes, without recalculating
visibility on each animation frame.

`presentations()` exposes `projection.visible` for a spatial presentation. Closing
an opening or losing visibility clears local graphics and sound. The server mask
also clips authored animation, masks and filters to the authorized bounds. One
presentation creates one playback, even where visible planes overlap. Sound
follows visual eligibility; this contract does not calculate propagation between
floors. These are shared projections onto explicit planes, without a continuous
Z trajectory or a 3D camera.

## Database

Records a module keeps at each table: factions, areas, notes. The collections and their fields are
declared in the manifest:

```json
"database": {
  "version": 1,
  "collections": {
    "factions": {
      "read": "gm",
      "fields": {
        "name": { "type": "string", "required": true, "maxLength": 80 },
        "reputation": { "type": "number", "min": -100, "max": 100 },
        "leader": { "type": "actor" }
      },
      "indexes": [{ "fields": ["name"], "unique": true }]
    }
  }
}
```

```javascript
const factions = api.database.collection('factions');
const guild = await factions.insert({ name: 'Merchants Guild', reputation: 25 });
const { items, nextCursor } = await factions.find(
  { reputation: { $gte: 10 } },
  { orderBy: [{ field: 'reputation', direction: 'desc' }], limit: 25 });
await factions.update(guild.id, { reputation: 35 }, { ifVersion: guild.version });
```

| Command | |
| --- | --- |
| `insert(data, {owner})` | The new record. `owner` is a user's id, only in collections with `read: "owner"` |
| `get(id)` | The record, or `null` |
| `find(filter, {orderBy, limit, cursor})` | `{items, nextCursor}`, 50 records by default and up to 100. Give `nextCursor` back in `cursor` for the next page |
| `count(filter)` | How many the member can read |
| `update(id, patch, {ifVersion, owner})` | The record after the change. Only the given fields change, and `null` empties one |
| `remove(id, {ifVersion})` | Removes it |

A record has every declared field, `null` when empty, and `id`, `version`, `createdAt` and `updatedAt`
(milliseconds); `ownerId` too with `read: "owner"`. `update` and `remove` need the version that was read
and fail with `conflict` when it changed: read again and decide.

**Fields** are `string`, `number`, `boolean`, `timestamp` (milliseconds), `object`, `array`, and the
references `actor`, `token`, `item`, `scene` and `journal`, which keep the id of a document of the table. Each takes
`required`; a text takes `maxLength`, and a number `min` and `max`. A field that is not declared is refused. The only
indexes are `unique`: two records may not repeat those fields, except empty ones.

**Filters** compare fields by equality, or with `$in`, `$gt`, `$gte`, `$lt` and `$lte`; all of them must be true.
`orderBy` takes up to 3 fields, and empty ones come last. Texts are ordered by the code of their first 100 characters:
capitals first, accents last. `object` and `array` are not compared, and references only by equality and `$in`.
A filter has up to about 7,000 characters.

**Who reads** is in the collection: `gm` (the default), `owner` (the GM and the owner of the record) or `everyone`. **Only
the GM writes.** The server decides: to anyone else, a record they may not read does not exist, in
`count` too. A reference to a document this member may not read comes as `null`, and filtering by it finds nothing.
Do not put what players must not know in the other fields of a collection they read.

Changes do not reach the other pages by themselves. After writing, tell them with `api.live`.

**A new release** may add optional fields and collections and widen limits. Other changes make the package install as usual, but the
collection becomes read-only at the tables that already have records of the older format, and writing fails with
`unavailable`. Showing old records to more people is one of those changes.

Records stay when the module is turned off, updated or removed. The owner of the installation deletes them
in **Administration → Campaigns → Module data**. Campaign exports, copies and snapshots carry them, with
`api.storage.table`. In an imported or copied campaign the records have new ids, references point to the new documents and
records have no owner.

## Durable execution

SDK 1.0 includes `api.events`, `api.workflows` and `api.operations`. They use native
permissions and persisted state; package handlers still run in an authorized browser.
Feature names and limits are in `api.capabilities().modules`.

### Committed events

`api.events.read({types, sceneId?, cursor?, limit?})` returns
`{events, cursor, hasMore, baseline?}`. Opening without a cursor captures the authorized
baseline and its continuation together. A scene filter includes token, door and
combat state for the selected types. Document types add `baseline.documents`
(up to 100 revision entries from at most 256 candidates) and
`baseline.documentsPartial: true`. Complete the current state through the resource
APIs and merge revisions while consuming the captured cursor; this bounded list
does not claim to enumerate every document. Campaign-wide workflow subscriptions
also include authorized publications. The type catalog is exposed at
`api.capabilities().modules.eventTypes`: `tokens.moved`, `tokens.created`,
`tokens.removed`, `tokens.changed`, `doors.changed`, `combat.changed`, `sheets.changed`,
`items.changed`, `journals.changed`, `scenes.changed` and `workflows.published`.
Events have `id`, `type`,
`schemaVersion`, `operationId`, `occurredAt`, `resource`, `revision` and `data`.
Movement coordinates use token grid coordinates; the accepted path includes its
start and end. A native teleport reports its final position and `teleported: true`
without presenting the jump as a walked path; only GMs and authorized controllers
receive the stored path. Door and combat facts also filter hidden resources.

`subscribe(filter, async page => {})` drains the same pages in order and returns
`{ready, cursor, remove()}`. The consumer must complete before its cursor advances;
deduplicate event IDs when retrying. Polling resumes persisted facts after reconnection,
including multiple transitions between reads. These events cannot cancel a commit.

The journal starts when a baseline is opened. Retention is bounded by seven days and
10,000 events per campaign; each member/module keeps at most 128 opaque continuation
handles. An expired, evicted or differently scoped cursor returns `stale_context`;
open a new baseline explicitly. Subscriptions never silently skip missing history.
Permissions are checked again on every read. An invisible event changes neither the
returned cursor nor `hasMore` for that reader.

Feature `events.documents.v1` adds document and token-configuration facts. These
carry resource identity and revision metadata; they do not copy sheets, journal
contents, item data or configuration values. Read the resource through its normal
API to obtain its current authorized projection. A retry of the original command
does not publish another fact, and a rolled-back operation publishes none. Native
blueprint triggers have a separate catalog from these committed facts; consult
`api.blueprints.capabilities()` before composing a graph.

| Fact | Resource |
| --- | --- |
| `sheets.changed` | Actor sheet or independent token sheet |
| `items.changed` | Native item document |
| `journals.changed` | Native journal document |
| `scenes.changed` | Scene document |
| `tokens.changed` | Token configuration or conditions |

An event records a confirmed transition, not a grant of access or a snapshot that
can replace the resource's normal API. Granting access later does not disclose
earlier private transitions; losing access also removes those facts from subsequent
reads. Use `onChange` for current projections and committed events when the distinct
operations between reads matter.

Document facts use `data: {change, version, sheetVersion?}`; `change` is `created`,
`updated`, `removed` or `activated`. The metadata baseline is deliberately partial
regardless of how many private resources exist. Capturing a command permits at
most 2,048 recipient projections across its before/after states; exceeding the
budget rejects the command and rolls back its changes. The catalog covers the
declared native document commands, sheet saves (including native trade), token
configuration/conditions and direct permission changes. Bulk imports and folder
cascades do not synthesize per-document facts.

### Atomic operations

`api.operations.commit({commands, preconditions?}, {requestId?, signal?})` is GM-only in this delivery.
Each command has a unique `key`, an `operation` and a native `payload`. The allowlist is
`actors.saveSheet`, `tokens.configure`, `tokens.addCondition`, `tokens.removeCondition`,
`database.insert` and `database.update`. Database payloads include `collection`.
Token commands take one `tokenIds` entry and `expectedVersion`; configuration accepts
only `rotation` and `appearance`. Sheet and record payloads retain their native revisions.

Up to 32 commands and 1 MiB are committed together, including native receipts. Any
failure rolls back the batch. The result contains `id`, keyed `results`, `reversible`
and `revertedBy`. `get(requestId)` resolves a lost response. Retrying the same request
with different content fails with `conflict`; module namespaces remain separate.

`revert(id, {requestId?, signal?})` creates a new operation only if every resource still
has the recorded revision. Sheet saves, supported token configuration and record updates
have inverses; inserts and condition changes currently make a batch non-reversible.
No reversal silently overwrites later work. Rolls, uploads and network actions are not
batch commands.

Receipts are limited to 10,000 records and 64 MiB per module/campaign. Reaching a quota
returns `limit` and rolls back the new operation; it does not discard existing history.


With `operations.preconditions.v1`, up to 64 `preconditions` protect resources read
while calculating a batch, even when the batch does not write them. Each has
`resource: {kind, id}` and `expectedVersion`; kinds are `actor`, `token`, `item`,
`journal` and `scene`. Actor/token guards may also include `expectedSheetVersion`.
Records use `{kind: 'record', collection, id}`. Module storage uses
`{resource: {kind: 'storage', scope: 'table' | 'user', key}, expectedRevision}`,
where a null revision requires absence. The server checks access before revisions,
inside the write transaction. A conflict requires rereading and recalculating with
a new logical request ID. Retrying an already committed batch returns its receipt
without rechecking now-obsolete preconditions.

### Workflows

Declare `workflows` in the package manifest. Each named type declares `version`,
`coordinator` (`owner` or `gm`), an `input` JSON schema, `steps` and optional `timeout`
(seconds, default 3600, maximum 86400). Up to 32 types with 64 named steps each are allowed.
A step declares `kind` (`checkpoint`, `ask`, `roll`, `commit`, `publish`) and optional response/data
`schema`. Schemas accept bounded object/array/scalar constraints, without references or
regular expressions. Input, responses and checkpoints are limited to 64 KiB.

| Method | Result or effect |
| --- | --- |
| `start({provider, name, input}, options)` | Persist a request, with caller retry identity |
| `get(id)`, `list({name?})` | Authorized state, or up to 100 pending executions |
| `subscribe(id, handler)` | State updates; returns `ready` and `remove()` |
| `accept(id, {expectedVersion}, options)` | GM approval of a player's GM-coordinated request |
| `respond(id, {stepId, expectedVersion, value}, options)` | The designated participant answers a declared step |
| `cancel(id, {expectedVersion}, options)` | The owner or GM cancels pending work |
| `register(name, async context => result)` | Register this page's executor; returns `remove()` |

A player's GM-coordinated request waits for `accept`. Registration does not approve it.
Only one page holds the renewable 30-second execution lease. A newer lease generation
fences the previous page, including a different GM. Turning the module off aborts its
browser work; persisted checkpoints remain, and another authorized executor can resume.

The context exposes `id`, `input`, `checkpointValue`, `steps`, `signal`,
`checkpoint(stepId, data)`, `ask(stepId, {recipient, prompt, timeout?})`,
`roll(stepId, expression, payload?)`, `commit(stepId, batch)` and `publish(stepId, data)`. A handler reenters from
its saved state; repeat a completed step with the same data to retrieve its result.
The native roll and step receipt commit together, so changing coordinator does not roll
again. Prompts and replies reach their participant and coordinators; private checkpoints
and results are not automatically published to other players. Timeout is failure, never
approval. An incompatible declaration cannot resume an older execution.


A declared `publish` step uses `context.publish(stepId, {value, audience, references?})`.
Audiences are `{owner: true}`, `{gm: true}` or `{users: [userId, ...]}` (up to 32).
Optional `references` hold up to 32 `{kind, id}` native resources. The immutable
publication is committed with the step receipt and returns `{publicationId}`;
repeating the same step returns the same identity. `get`/`list` expose authorized
`publications: [{id, stepId, schemaVersion: 1, value}]` without exposing private
checkpoints. Current audience membership and referenced-resource access are checked
again on reads and committed `workflows.published` events.
Publication-only recipients discover executions through those events or an execution
ID; `list` retains its existing pending coordinator/participant scope. An initial
event read requesting `workflows.published` without `sceneId` includes authorized
`baseline.publications`, up to the requested page limit.

Control operations retain up to 256 retry identities per execution. Reuse the same
request ID and payload after a lost acceptance, response, cancellation or completion
acknowledgement. A stale event cursor stops its subscription and requires an explicit
new baseline.

Each execution stores at most 1 MiB; the module/campaign limit is 10,000 executions
and 64 MiB. Existing state is preserved when a write exceeds a limit. Full database
backups retain executions and receipts; copying a campaign does not replay pending work.
Restoring a content snapshot invalidates old operation receipts and event cursors and
fails pending workflows. Old receipt IDs remain reserved, so replay fails with
`stale_context` instead of applying the old operation to restored documents.

### Notification recovery

Native mutations persist notification intent in the same transaction. After commit,
the host sends current authorized projections. Reconnection and socket heartbeats
retry pending deliveries; an internal `recover_notifications` management command
supports maintenance recovery. Stable outbox IDs and receipts prevent repeating the
domain mutation; transport delivery is at least once, not exactly once. Clients
must still deduplicate facts and refresh current state. Each pass handles at most
100 entries; automatic retries stop after 20 attempts, with explicit `--force`
recovery available. Pending entries are bounded at 10,000 per campaign and are preserved for explicit
recovery; after seven days they also require `--force`. Delivered history is retained
for seven days. A full queue rejects a new mutation with `limit` and rolls it back.

## PDF

`api.pdf` opens PDFs with the reader the table uses in journals: pages, zoom and search.

```javascript
const pages = api.pdf.open({ title: api.t('Atlas'), source: 'atlas.pdf', page: 12 });

const atlas = await api.pdf.read('atlas.pdf');
root.append(await atlas.draw(1, { width: 600 }));
atlas.close();
```

| Command | What it does |
| --- | --- |
| `open({title, source, page, width, download, onPage, onClose})` | A window with the reader. Answers what `api.screen.window` does, and `{page, pages, ready, goTo(page)}` |
| `show(root, source)` or `show(root, {source, title, page, download, onPage})` | The reader inside an element of the module, which sets its height. Answers `{page, pages, ready, goTo(page), remove()}` |
| `read(source)` | The document, for a module that draws its own reader: `pages`, `text(page)`, `draw(page, {width})`, which answers a canvas, and `close()` |

`source` is a path in the package, an address of this site, such as the PDF of a journal or a
[private file](#private-files), or the bytes as `Blob` or `ArrayBuffer`. `ready` resolves when the
first page is on the screen and fails with `not_found`, `permission_denied` or `invalid_data`; the
reader shows the error by itself. `download: true` adds a button that saves the file.

## The rest

| | |
| --- | --- |
| `api.id`, `api.version`, `api.me` | The module, the API version, and `{id, role}` with `gm`, `player` or `streamer` |
| `api.t(text, params)`, `api.i18n` | The [translations](#translations) of the module |
| `api.assets.url`, `text`, `json`, `bytes` | Files of the package, by relative path |
| `api.assets.private` | The [private files](#private-files) of the package |
| `api.styles.load(path)` | A CSS file of the package, for [`.style()`](#styles) |
| `api.table` | `present`, `presentation`, `search`, `lobby`, `updateLobby` |
| `api.capabilities()` | A copy of the contract. It grants nothing |
| `api.onReady(fn)` | Runs once the table is open and the person is past its entry window; at once when it already is |
| `api.onStop(fn)`, `api.signal` | The end of the module |

### Private files

The files listed in `privateFiles` of the [manifest](modules.md#private-files) reach only who may
read them at this table. `api.assets.private` has the same `url`, `text`, `json` and `bytes`, and
`list()`, which answers the paths this member may read now. The address works wherever the page
takes one:

```javascript
const mine = await api.assets.private.list();
if (mine.includes('art/castle.webp')) image.src = api.assets.private.url('art/castle.webp');
```

A file that the member may not read fails with `not_found`. When it follows a compendium,
`api.compendiums.onChange` tells when to ask for `list()` again.

### Translations

```javascript
setup(api) {
  api.i18n.register({
    en: { 'greeting': 'Welcome, {name}' },
    'pt-BR': { 'greeting': 'Boas-vindas, {name}' },
  });
  title.textContent = api.t('greeting', { name: 'Arin' });
}
```

A text is looked up in the exact language, its base language, English and, at last, the key itself.
English is required, and the placeholders must be the same in every language. A catalog can come from
`await api.assets.json('locales/messages.json')`. `api.i18n` also has `locale`, `has(key)`,
`number(value, options)` and `onChange(fn)`. Catalogs belong to their module and need no
permission. Labels the module gives to buttons, windows and sections are shown as given:
translate them first.

## Limits

40 buttons and menu entries per module over the areas, and 40 more in each window; 12 tools per workspace;
50 fields per form.

| Drawing | A module | All modules of a page |
| --- | --- | --- |
| Layers | 8 | 32 |
| Objects | 500, of them 256 images | 2,000 |
| Animations running | 64 | 256 |
| Points of a polygon or line | 256 | |

| Database | A module at a table |
| --- | --- |
| Collections | 16, with 4 indexes each |
| Records | 10,000 per collection, 32 KB each, 16 MB in all |
| Writes | 10 per second |

A module keeps up to 8 PDFs open.

Above them the command fails with `limit` or `invalid_data`.
