# Atualizar um pacote antigo

[Índice da documentação](../README.pt-BR.md) · [English](../en/module-upgrade.md) · [API de módulos](module-api.md) · [Pacotes](modules.md)

Esta página serve só para quem publicou um pacote para o VTT 0.5.2 ou anterior. O código dele não roda mais e precisa ser
reescrito com a [API de módulos](module-api.md). O manifesto, as traduções, os compêndios e as imagens continuam valendo.

Se a faixa do pacote aceita 1.0.0, ele ainda instala, e **Configurações → Extensões** diz *Written for the previous module
API.* Na versão nova, declare `"requires": ">=1.0.0 <1.1.0"`. O VTT 0.4.6 ao 0.5.2 recusa essa faixa; o 0.4.5 e os
anteriores a aceitariam sem conseguir rodar o código.

| Antes | Agora |
| --- | --- |
| `start`, `register`, `stop` | `setup(api)` e, se preciso, `api.onStop` |
| `register('actor.sheet', {mode: 'replace', types, mount})` | `api.sheet.replace(types, render)` |
| `register('token.sheet' ou 'item.sheet', ...)` | `api.sheet`, com `sheet.kind` |
| `register('actor.directory' ou 'item.directory', ...)` | `api.actors`, `api.items` |
| `register('scene.directory' ou 'journal.sheet', ...)` | `api.scenes`, `api.journals` |
| `register('scene.controls', ...)` | `api.map.addButton`, `api.map.addSection` |
| `register('scene.overlay', ...)` | `api.map.root`, `api.map.attach` |
| `register('scene.travel', ...)` | `api.travel.addSection` |
| `register('token.conditions', ...)` | `api.tokens.addSection` |
| `register('dice.result', ...)` | `api.dice.replace`, `api.dice.addSection` |
| `register('chat.log' ou 'combat.tracker', ...)` | `api.chat`, `api.combat` |
| `register('preferences', ...)`, `customize` | `api.settings.addSection` |
| `api.events.on('actors.changed', fn)` | `api.actors.onChange(fn)` |
| `api.maps.travel`, `updateTravel` | `api.travel.read`, `update` |
| `api.maps.layers`, `updateObjects` | `api.objects.list`, `update` |
| `api.ui.openModal(element)` | `api.screen.modal`, `api.screen.window` |
| `host.call('actor.read', ...)` | `api.actors.sheet(id)` |
| `event.detail.waitUntil` em `gravewright:sheet-flush` | `sheet.beforeClose(fn)` |

Um pacote Django não tem equivalente: ele não é mais aceito. Reescreva a parte de tela com a API de módulos e guarde os
dados em `api.database` ou `api.storage`.
