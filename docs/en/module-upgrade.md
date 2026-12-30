# Updating an old package

[Documentation index](../README.md) · [Português](../pt-BR/module-upgrade.md) · [Module API](module-api.md) · [Packages](modules.md)

This page is only for those who published a package for VTT 0.5.2 or earlier. Its code no longer runs and has to be written
again with the [module API](module-api.md). Its manifest, translations, compendiums and images stay valid.

The current SDK is **1.0**, serialized as `1.0.0`. A legacy entry that passes its declared SDK range is still
identified as *Written for the previous module API* in **Settings → Extensions**.
After porting and testing against this SDK, use a tested range such as
`"requires": ">=1.0.0 <1.1.0"`, with `"tested": "1.0.0"`. This range accepts the
current SDK; it does not make legacy entry points compatible. The host does not
alter package manifests automatically.

| Before | Now |
| --- | --- |
| `start`, `register`, `stop` | `setup(api)` and, if needed, `api.onStop` |
| `register('actor.sheet', {mode: 'replace', types, mount})` | `api.sheet.replace(types, render)` |
| `register('token.sheet' or 'item.sheet', ...)` | `api.sheet`, with `sheet.kind` |
| `register('actor.directory' or 'item.directory', ...)` | `api.actors`, `api.items` |
| `register('scene.directory' or 'journal.sheet', ...)` | `api.scenes`, `api.journals` |
| `register('scene.controls', ...)` | `api.map.addButton`, `api.map.addSection` |
| `register('scene.overlay', ...)` | `api.map.root`, `api.map.attach` |
| `register('scene.travel', ...)` | `api.travel.addSection` |
| `register('token.conditions', ...)` | `api.tokens.addSection` |
| `register('dice.result', ...)` | `api.dice.replace`, `api.dice.addSection` |
| `register('chat.log' or 'combat.tracker', ...)` | `api.chat`, `api.combat` |
| `register('preferences', ...)`, `customize` | `api.settings.addSection`, or a button in the area it concerns |
| A PDF reader of the package's own | `api.pdf`, with `privateFiles` for the files not everybody may read |
| `api.events.on('actors.changed', fn)` | `api.actors.onChange(fn)` |
| `api.maps.travel`, `updateTravel` | `api.travel.read`, `update` |
| `api.maps.layers`, `updateObjects` | `api.objects.list`, `update` |
| `api.ui.openModal(element)` | `api.screen.modal`, `api.screen.window` |
| `host.call('actor.read', ...)` | `api.actors.sheet(id)` |
| `event.detail.waitUntil` on `gravewright:sheet-flush` | `sheet.beforeClose(fn)` |

A Django package has no equivalent: it is no longer accepted. Write its screens again with the module API and keep its data
in `api.database` or `api.storage`.
