# Updating an old package

[Documentation index](../README.md) · [Português](../pt-BR/module-upgrade.md) · [Module API](module-api.md) · [Packages](modules.md)

This page is only for those who published a package for VTT 0.5.2 or earlier. Its code no longer runs and has to be written
again with the [module API](module-api.md). Its manifest, translations, compendiums and images stay valid.

If the range of the package accepts 1.0.0, it still installs, and **Settings → Extensions** says *Written for the previous
module API.* In the new release, declare `"requires": ">=1.0.0 <1.1.0"`. VTT 0.4.6 to 0.5.2 refuse that range; 0.4.5 and
earlier would accept it without being able to run the code.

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
| `register('preferences', ...)`, `customize` | `api.settings.addSection` |
| `api.events.on('actors.changed', fn)` | `api.actors.onChange(fn)` |
| `api.maps.travel`, `updateTravel` | `api.travel.read`, `update` |
| `api.maps.layers`, `updateObjects` | `api.objects.list`, `update` |
| `api.ui.openModal(element)` | `api.screen.modal`, `api.screen.window` |
| `host.call('actor.read', ...)` | `api.actors.sheet(id)` |
| `event.detail.waitUntil` on `gravewright:sheet-flush` | `sheet.beforeClose(fn)` |

A Django package has no equivalent: it is no longer accepted. Write its screens again with the module API and keep its data
in `api.database` or `api.storage`.
