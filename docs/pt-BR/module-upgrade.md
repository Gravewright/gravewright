# Atualizar um pacote antigo

[Índice da documentação](../README.pt-BR.md) · [English](../en/module-upgrade.md) · [API de módulos](module-api.md) · [Pacotes](modules.md)

Esta página serve só para quem publicou um pacote para o VTT 0.5.2 ou anterior. O código dele não roda mais e precisa ser
reescrito com a [API de módulos](module-api.md). O manifesto, as traduções, os compêndios e as imagens continuam valendo.

A SDK atual é **1.0**, serializada como `1.0.0`. Uma entrada antiga que passa pela faixa declarada da SDK ainda
é identificada como *Written for the previous module API* em **Configurações → Extensões**.
Após portar e testar com esta SDK, use uma faixa testada como
`"requires": ">=1.0.0 <1.1.0"`, com `"tested": "1.0.0"`. Essa faixa aceita a SDK
atual; ela não torna entradas antigas compatíveis. O host não altera manifestos
de pacotes automaticamente.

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
| `register('preferences', ...)`, `customize` | `api.settings.addSection`, ou um botão na área de que ele trata |
| Um leitor de PDF próprio do pacote | `api.pdf`, com `privateFiles` para os arquivos que nem todos podem ler |
| `api.events.on('actors.changed', fn)` | `api.actors.onChange(fn)` |
| `api.maps.travel`, `updateTravel` | `api.travel.read`, `update` |
| `api.maps.layers`, `updateObjects` | `api.objects.list`, `update` |
| `api.ui.openModal(element)` | `api.screen.modal`, `api.screen.window` |
| `host.call('actor.read', ...)` | `api.actors.sheet(id)` |
| `event.detail.waitUntil` em `gravewright:sheet-flush` | `sheet.beforeClose(fn)` |

Um pacote Django não tem equivalente: ele não é mais aceito. Reescreva a parte de tela com a API de módulos e guarde os
dados em `api.database` ou `api.storage`.
