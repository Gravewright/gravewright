# Referência da API pública

[Índice da documentação](../README.pt-BR.md) · [English](../en/api.md) · [Guia de módulos](modules.md)

O Gravewright possui três interfaces relacionadas. Elas usam as mesmas verificações nativas de permissão, mas têm marcadores de versão, assinaturas e formatos de resposta diferentes:

| Interface | Entrada | Marcador atual | Uso previsto |
| --- | --- | --- | --- |
| Python | `from api import actors, ...` | `api.API_VERSION == "1.0"` | Integrações confiáveis no servidor com Django inicializado |
| API de domínio no navegador | `window.gravewright` ou `api` do contexto do módulo | `api.version == "1.4.0"` | Frontend nativo e extensões de navegador |
| Operações originais de módulos | `host.call(name, payload, options)` do bloco montado | SDK `1.4.0` | Módulos de navegador instalados e ativos |

A fachada Python reexporta funções selecionadas dos serviços; não descobre plugins nem registra apps Django. As APIs do navegador fazem requisições autenticadas a esses serviços. O registro original do SDK é menor e possui schemas JSON explícitos. Não reutilize payloads entre `api.actors.update(...)` e `host.call("actor.update", ...)` sem conferir seus contratos. O projeto não distribui atualmente SDK npm, especificação OpenAPI nem verificador automático de compatibilidade entre versões. Os marcadores descrevem este checkout, sem garantir estabilidade de detalhes internos não documentados. Consulte o [licenciamento](../../LICENSING.pt-BR.md).

## API de domínio no navegador

O template base carrega [`frontend-api.js`](../../gravewright/modules/static/gravewright_modules/frontend-api.js). Após o carregamento, use a API vinculada à mesa na página de jogo ou selecione uma mesa explicitamente:

```javascript
const table = gravewright.forTable("<uuid-da-campanha>");
const actors = await table.actors.list();
const result = await table.dice.roll("1d20+3", { label: "Teste" });
```

Substitua o UUID por uma campanha da qual o usuário autenticado participe. Rolagens publicam uma mensagem de chat; `dice.roll` não é uma calculadora somente de leitura. Um módulo deve usar sua `api` fornecida para manter as requisições vinculadas à ativação e montagem.

`forTable(tableId, {sceneId})` fixa a cena. Um `sceneId`/`mapId` conflitante em payload posterior gera `stale_context`. Na página de jogo, a API sem cena fixa pode usar o mapa selecionado; integrações que precisam de identidade estável devem fixá-la. Adaptadores globais de conta/campanha/administração/módulos funcionam sem mesa selecionada; operações da mesa exigem contexto.

### Apresentação dos resultados de dados

Use a superfície de UI `dice.result` para substituir ou complementar cartões sem
alterar o cálculo dos dados nem as permissões do chat. O [guia de módulos](modules.md#personalizar-o-visual-dos-resultados-de-dados)
contém o exemplo completo, os campos de contexto e as regras de limpeza.
Descubra a superfície em `api.capabilities().surfaces`.

### Editor de condições dos tokens

`token.conditions` acrescenta controles à janela Condições existente, com um mount
por token selecionado. Detecte suporte em `api.capabilities().surfaces`.
Somente augment é permitido; os marcadores nativos continuam disponíveis.
O [guia de módulos](modules.md#editor-de-condições-dos-tokens) documenta contexto,
permissões e limpeza. Fechar o editor invalida seus mounts e APIs.

### Métodos e payloads

O mapeamento de métodos para comandos está em [`contracts/frontend.json`](../../gravewright/modules/contracts/frontend.json); [`domain-api.js`](../../gravewright/modules/static/gravewright_modules/domain-api.js) acrescenta atalhos. Validação e projeção de permissões pertencem aos serviços nativos. O contrato é um registro de métodos, não um schema completo de payloads. Exemplos estão nos [testes de API frontend](../../gravewright/table/tests/test_frontend_api.py), [testes dos domínios](../../gravewright/table/tests/test_modules.py) e testes de cada app.

Todo domínio abaixo possui `state(payload = {}, options)` e os métodos listados, normalmente com assinatura `(payload = {}, options)`:

| Domínio | Métodos de comando |
| --- | --- |
| `actors` | `create`, `update`, `delete`, `setPermissions`, `saveSheet`, `createFolder`, `updateFolder`, `deleteFolder`, `deleteAsset` |
| `tokens` | `place`, `move`, `remove`, `duplicate`, `setHidden`, `setVision`, `configure`, `addCondition`, `removeCondition`, `setDeathMarker`, `clearDeathMarker` |
| `maps` | `update`, `move`, `delete`, `activate`, `navigate`, `updateObjects`, `updateTravel`, `createFolder`, `updateFolder`, `deleteFolder`, `exportUniversalVtt` |
| `journals` | `resources`, `resolve`, `create`, `update`, `delete`, `move`, `setAccess`, `present`, `createFolder`, `updateFolder`, `moveFolder`, `deleteFolder`, `setStatus`, `setObjective`, `assignCharacters`, `createBoardQuest`, `addQuest`, `removeQuest`, `pinQuest`, `reorderQuests`, `roll`, `reset`, `setPrerequisites`, `restoreRevision`, `restoreDeleted`, `purgeDeleted` |
| `items` | `create`, `update`, `delete`, `duplicate`, `setPermissions`, `createFolder`, `updateFolder`, `deleteFolder` |
| `combat` | `add`, `remove`, `configure`, `setInitiative`, `rollInitiative`, `rollInitiativeBatch`, `toggle`, `moveUp`, `moveDown`, `setTurn`, `nextRound`, `previousRound`, `start`, `stop`, `nextTurn`, `previousTurn` |
| `clocks` | `create`, `update`, `advance`, `reset`, `delete` |
| `trade` | `create`, `update`, `delete`, `addEntries`, `updateEntry`, `removeEntry`, `buy`, `sell`, `take`, `takeMoney`, `split`; leitura `goods` |
| `clues` | `create`, `update`, `advance`, `reset`, `reveal`, `hide`, `delete` |
| `mindmaps` | `read`, `resources`, `resolve`, `create`, `update`, `node`, `delete` |
| `cards` | `define`, `instantiate`, `create`, `draw`, `shuffle`, `reset`, `deleteDeck`, `discard`, `return`, `give`, `place`, `take`, `flip`, `move` |
| `audio` | `updateTrack`, `deleteTrack`, `createPlaylist`, `updatePlaylist`, `deletePlaylist`, `createSpatialSound`, `updateSpatialSound`, `deleteSpatialSound`, `play`, `pause`, `stop`, `seek`, `setVolume`, `startScore`, `pauseScore`, `resumeScore`, `stopScore`, `nextScore`, `previousScore` |
| `compendiums` | `create`, `configure`, `read`, `delete`, `add`, `remove`, `import`, `setPermissions` |
| `mapBuilder` | `read`, `save`, `generate`, `update`, `sync`, `adopt`, `assetPacks`, `importAssetPack` |
| `blueprints` | `save`, `templates`, `readTemplate`, `saveTemplate`, `deleteTemplate`, `test`, `testDraft`, `control` |
| `library` | `createFolder`, `updateFolder`, `deleteFolder`, `move`, `delete` |
| `ownership` | `read`, `update`; `state`/`read` exigem `{kind, id}` |
| `system` | `call(operation, data, options)`; `state` descreve as operações do sistema da campanha |

O ID de uma carta muda quando ela muda de zona, dono ou cena: depois de `draw`,
`discard`, `return`, `give`, `place` e `take`, continue com a carta do resultado ou do
novo estado. `library.state` entrega aos jogadores as imagens da cena deles com o nome
`Image`, sem pastas.

Jogadores e streamers recebem menos que o mestre nestes campos:

| Campo | O que eles recebem |
| --- | --- |
| `actorId` em `tokens.state`, `actor_id` em `combat.state` | `null` quando o token esconde o nome deles, eles não o controlam e não podem abrir a ficha. Identifique tokens por `id` |
| `visionEnabled`, `visionRange` em `tokens.state` | Só nos tokens que controlam |
| `name` da cena em `maps.state` | `Scene`. O `sceneName` de um marcador de missão fica vazio |
| `tracks`, `score` em `audio.state` | Todo som e toda composição têm o nome `Sound` |
| `spatialSounds` em `audio.state` | `id`, `version`, `trackId`, `enabled`, `loop` e o `effectiveGain` calculado; sem posição, raio nem atenuação |

Formas adicionais:

| Método | Comportamento |
| --- | --- |
| `actors/tokens/maps/journals/items/clocks/clues/mindmaps/trade.list(payload, options)` | Retorna a coleção da resposta autorizada de `state` |
| `actors/tokens/maps/journals/items/clocks/clues/mindmaps/trade.get(id, payload, options)` | Procura na coleção projetada ou gera `not_found` |
| `actors.update(id, changes, options)` | Atalho que lê a versão atual se `changes.version` não foi fornecido |
| `actors.sheet(id, payload, options)` | Lê ficha, inclusive com contexto de token no payload |
| `maps.layers(payload, options)` | Lê camadas autorizadas da cena. Só o mestre recebe os nomes de paredes, luzes, partículas, shaders e imagens e as fontes de som posicional; jogadores leem os sons audíveis em `audio` |
| `maps.travel(payload, options)` | Lê a viagem de uma cena: `{enabled, version, day, turn, pace, turns, cell, costs, route, log}`, com o que o membro conhece. As entradas de `log` têm `terrains` (`{tipo: células em que entrou}`) e `notes`. Só o mestre recebe o token do grupo, os terrenos e as tabelas de encontro |
| `maps.updateTravel({op, ...}, options)` | Mesmas operações da ferramenta **Viagem**: `configure`, `terrain`, `clock`, `propose`, `cancel`, `go`, `rest`, `encounter`, `note`, `forget`. Jogadores só podem usar `propose` e `cancel`. Veja [regras de viagem](modules.md#regras-de-viagem) |
| `chat.history(payload, options)` | Lê mensagens visíveis |
| `chat.send(payload, options)` | Envia `{text, sceneId?}` pelo processamento nativo |
| `chat.remove(id, options)` / `chat.clear(options)` | Exclui uma/todas as mensagens conforme regras nativas de moderação |
| `compendiums.read({packId, id}, options)` | Lê uma entrada com o acesso atual da mesa; conserva o documento/envelope do compêndio |
| `compendiums.read({packId, ids}, options)` | Lê de 1 a 100 IDs únicos e retorna `{entries: [...]}` na ordem pedida; não retorna resultados parciais se alguma entrada faltar |
| `dice.roll(expression, payload, options)` | Rola e publica; suporta `repeat`, `label`, `visibility` e cena |
| `table.search(query, options)` | Busca documentos com acesso mínimo de leitura. As opções aceitam `kind` (`actor`, `item`, `journal`, `quest`, `quest_board`, `scene`, `compendium`) e `recent` (até 12 referências `{id, type}` com consulta vazia). Os resultados incluem `snippet` autorizado, `kind` e `actions`; as referências recentes são revalidadas a cada consulta. |
| `table.lobby(options)` / `table.updateLobby(payload, options)` | Lê/altera a sala de espera nativa |

`combat.stop` encerra o encontro e limpa os participantes, a iniciativa e o histórico de turnos e rodadas. Os atores e tokens da cena são preservados; adicione participantes novamente antes de iniciar outro encontro.

`combat.rollInitiativeBatch(payload, options)` rola expressões preparadas pelo
pacote, atualiza a iniciativa e publica resultados agrupados no chat atomicamente.
É exclusivo do GM e usa a gramática nativa de dados; a preparação específica do
RPG permanece no pacote. Detecte
`typeof api.combat.rollInitiativeBatch === "function"` antes de escolher esse
caminho em hosts com catálogos de métodos antigos.

```js
const result = await api.combat.rollInitiativeBatch({
  sceneId,
  version: combat.version,
  selectFirst: true,
  label: "Iniciativa",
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

Envie de 1 a 64 participantes atuais sem duplicações. Cada entrada contém
exatamente um `tokenId` ou `actorId`, uma expressão concreta de 1 a 512 caracteres,
`visibility` opcional (`public` por padrão, ou `gm`) e `source`. As revisões do
ator e da ficha são obrigatórias; a revisão do token é obrigatória apenas para
participantes token. Em tokens independentes, `actorVersion` ainda vem dos
metadados do ator e `sheetVersion` vem da ficha do token. Um token vinculado usa
a revisão da ficha do ator. O host verifica todas as fontes e a revisão do
encontro antes de rolar qualquer dado. Fonte ou encontro desatualizado rejeita
a requisição inteira com `conflict`.

Os resultados devem ser números finitos entre −1.000.000 e 1.000.000. O lote
aceita até 128 KiB de entrada, 4.096 nós compilados, 1.024 dados iniciais, 2.048
fatos de dados gerados e 1 MiB de resultados serializados; os limites individuais
da gramática também se aplicam. `label` é texto simples opcional de até 48
caracteres, com padrão `Initiative`. O cliente não fornece resultados, fonte
aleatória nem lista de destinatários.

O host ordena uma vez com desempates estáveis e incrementa a revisão do encontro
uma vez. Por padrão, preserva o participante atual. `selectFirst: true` seleciona
o primeiro participante apenas se o combate já estiver ativo; não inicia combate,
avança rodada nem aplica condições/efeitos. Rodada, identidade do encontro e
histórico são preservados. Participantes/tokens ocultos e atores diretos com
permissões restritas forçam visibilidade GM.
Os resultados ficam em até duas mensagens, uma por audiência, consumindo uma
unidade da quota de chat por mensagem. Cada entrada de `roll.batch` fornece sua
própria `expression`, `label` e `result` nativo; lotes homogêneos anteriores
continuam compatíveis.

O retorno é a projeção atual autorizada do combate mais
`batch: {requestId, version, replayed, results, messageIds}`. Cada resultado
identifica o token ou ator e inclui `initiative` e `messageId`. `batch.version`
é a revisão aceita pela operação; `version` no topo descreve a projeção atual e
pode ser maior na repetição. Um recibo privado separado vincula o UUID ao payload
e à cena originais. Repetir exige acesso GM atual, devolve os resultados originais
e a projeção atual, sem novos dados, quota ou publicação. Reutilizar o UUID com
outro payload é rejeitado. Todos os resultados persistentes são confirmados
juntos, ou todos são desfeitos. Após perder uma resposta, mantenha o mesmo UUID
e payload; não troque para rolagens individuais nem gere outro UUID sem uma
rejeição explícita que comprove que nenhum lote foi confirmado.

Os seis atalhos de transição de combate (`nextTurn`, `previousTurn`, `nextRound`, `previousRound`, `start`, `stop`) também buscam a versão atual quando omitida. Fornecer versões explicitamente permite detectar alterações concorrentes:

```javascript
const current = await table.actors.get("<uuid-do-ator>");
const requestId = crypto.randomUUID();
await table.actors.update(current.id, {
  name: "Ator renomeado",
  version: current.version
}, { requestId });
```

Mutações geram um UUID `requestId` quando ele não é fornecido. Comandos que usam recibos nativos deduplicam tentativas com o mesmo ID; reutilize-o apenas ao repetir o mesmo comando lógico. Uma nova alteração exige novo ID. `version`/`expectedVersion` desatualizada ainda pode gerar `conflict`. Não presuma idempotência em todos os endpoints: alterações da sala de espera e moderação do chat possuem outras assinaturas de serviço.

`options.signal` cancela operações pendentes. Um contexto descartado resulta em `stale_context`; cancelamento explícito resulta em `cancelled` nas operações com escopo do módulo. Trate `error.code`, não textos traduzidos. Falhas autorizadas dos serviços nativos também podem fornecer uma mensagem em `error.message`; exiba-a como texto pelo Translator. Adaptadores HTTP globais também podem expor erros de transporte/autenticação dos endpoints.

### Marcadores de morte

`api.tokens.deathMarker` mostra uma marca sobre tokens da cena. O núcleo nunca decide que alguém morreu: isso é do mestre, do sistema ou de um módulo, com qualquer regra. O marcador é o único registro da derrota de um token; por isso o combate informa esse token como `defeated` e pula seu turno. Ele fica até ser removido, inclusive depois do fim do combate.

| Chamada | Resultado |
| --- | --- |
| `get(tokenIds)` | `{[tokenId]: estado ou null}` dos tokens que quem chama pode ver |
| `set(tokenIds, options?)` | `{markers, changed}`; `changed` lista os tokens alterados por esta chamada |
| `clear(tokenIds)` | `{markers, changed}` |

`tokenIds` é um ID ou de 1 a 100 IDs. A chamada vale para todos os tokens ou para nenhum. `set` substitui o estado inteiro: uma opção omitida volta ao padrão. Repetir uma chamada não altera nem anuncia nada. Nenhuma versão é enviada: vale a última chamada.

| Opção | Aceita | Padrão |
| --- | --- | --- |
| `icon` | `"icon:<id>"` do [catálogo de ícones](../../gravewright/web/static/gravewright_web/vendor/rpg-icons/catalog.json), `"icon:phosphor/skull-bold"` ou `"asset:<id>"` da biblioteca de mapas da campanha. URLs são recusadas. | A marca que o mestre escolheu para a campanha |
| `scale` | 0,2 a 1, em relação ao token | `0.6` |
| `grayscale` | `true` ou `false`; `false` também mantém o brilho do token | `true` |
| `label` | 1 a 80 caracteres, exibidos como escritos | "Morto" no idioma de cada leitor; o estado guarda `null` |

O estado tem `icon`, `iconUrl`, `scale`, `grayscale` e `label`; as linhas de `tokens.state()` o trazem como `deathMarker`. Jogadores podem lê-lo nos tokens que veem e nunca alterá-lo. Imagens da biblioteca usadas como marca só podem ser lidas por jogadores enquanto um token visível na cena deles as mostrar. Os erros são `invalid_data`, `not_found` (token inexistente, oculto ou de outra campanha), `permission_denied` e `stale_context` (módulo inativo ou outra cena).

`tokens.deathMarker.changed` executa uma vez por token alterado com `{tokenId, sceneId, state, origin, tableId}`; `state` é `null` depois de um `clear`. `origin.type` é `gm`, `system` ou `module`; o mestre também recebe `moduleId`. A origem é informativa: código no navegador do mestre pode usar a sessão dele. O evento só chega a quem pode ler o token, não é reenviado após uma reconexão e não executa quando o mestre troca a marca da campanha. Consulte `get` ou `tokens.state()` para o estado atual.

Um módulo age com a permissão de quem o executa no navegador; portanto, precisa estar ativo na mesa e montado pelo mestre. Os métodos do catálogo por trás destes atalhos são `deathMarkers`, `setDeathMarker` e `clearDeathMarker`.

```javascript
await api.tokens.deathMarker.set([tokenId], { label: 'Destruído', scale: 0.5 });
api.events.on('tokens.deathMarker.changed', ({ tokenId, state }) => console.log(tokenId, state));
```

Em Python, use `api.tokens.death_marker` com `get`, `set` e `clear`. Um sistema passa `system_id` para agir quando a ação de um jogador causou a morte; ele precisa ser o sistema ativo da campanha, e nenhuma rota do navegador aceita esse argumento. O resultado dessa chamada pode incluir tokens ocultos para o jogador: não o devolva ao navegador sem filtrar.

```python
from api import tokens

tokens.death_marker.set(campaign_id, user_id, [token_id], {"label": "Destruído"},
                        request_id=request_id, system_id="example.system")
```

[example.wound-death](../examples/example.wound-death/main.js) é um módulo completo com uma regra própria. É somente código-fonte: nada o instala nem ativa.

### Descoberta de capacidades e domínios adicionais

`api.capabilities()` retorna uma cópia independente do contrato local do
navegador, incluindo métodos, leituras, transportes binários e operações
demoradas. A seção `global` lista os adaptadores exclusivos da página para
contas, campanhas e administração; não os concede a uma montagem de módulo.
Não faz requisições nem concede permissões. Em Python,
`api.capabilities()` retorna `{pythonVersion, browser}` sem acessar o banco.
As operações do sistema atual são descobertas por `await api.system.state()`.

Os novos domínios mantêm campanha, verificações de mestre, UUIDs de operações e
revisões esperadas dos serviços nativos. Os payloads públicos usam estes nomes:

| Operação | Payload |
| --- | --- |
| `mapBuilder.state` / `read` | `{}` / `{projectId}` |
| `mapBuilder.save` | `{projectId, expectedVersion, document, folderId?}`; na criação, use UUID novo e `expectedVersion: 0` |
| `mapBuilder.generate` | `{projectId, expectedVersion}`; cria uma cena privada |
| `mapBuilder.update` / `sync` | `{projectId, expectedVersion, expectedSceneVersion}` |
| `mapBuilder.adopt` | `{sceneId, expectedSceneVersion}` |
| `mapBuilder.assetPacks` | `{}` → `{packs}`; módulos de imagens ativos para o mestre da campanha |
| `mapBuilder.importAssetPack` | `{moduleId, packId}` → `{assets, classifications, pack}`; cópias e créditos na campanha, sem alterar projeto/cena; reutilize `options.requestId` ao repetir a mesma operação |
| `blueprints.state` | `{sceneId}`; rede de automações autorizada |
| `blueprints.save` | `{sceneId, elementId, expectedVersion, expectedProjectVersion, blueprint}` |
| `blueprints.templates` / `readTemplate` | `{}` / `{templateId}` |
| `blueprints.saveTemplate` / `deleteTemplate` | `{templateId, expectedVersion, name, description, definition}` / `{templateId, expectedVersion}` |
| `blueprints.test` | `{sceneId, elementId, expectedVersion, event, tokenId?, blueprint?}` |
| `blueprints.testDraft` | `{document, elementId, event, actorId?, projectId?}`; um projeto vinculado autorizado fornece o escopo da cena original para vínculos de relógios, pistas e mapas mentais no ensaio temporário |
| `blueprints.control` | `{sceneId, elementId, expectedVersion, action, value?}` |
| `maps.exportUniversalVtt` | `{sceneId}`; JSON nativo de intercâmbio |
| `maps.navigate` | `{mapId}`; `mapId: null` explícito volta a seguir a transmissão em contexto sem cena fixa |
| `maps.activate` | `{mapId, playerIds?}`; exclusivo do mestre. Omita `playerIds` para ativar para todos e remover destinos individuais. Um array não vazio de IDs de usuários jogadores da campanha, sem duplicatas, muda somente esses destinos. O estado de mapas do mestre inclui `players: [{id, name, color, sceneId}]`; os demais papéis não recebem essa lista. |
| `library.createFolder` | `{name}`; retorna `{ok, id}` |
| `library.updateFolder` / `deleteFolder` | `{folderId, name}` / `{folderId}` |
| `library.move` / `delete` | `{assetId, folderId}` / `{assetId}`; aliases nativos snake_case continuam aceitos |
| `ownership.read` / `state` | `{kind, id}`; revisão, níveis, permissões e membros para o mestre |
| `ownership.update` | `{kind, id, version, permissions, reset?}`; mantém as regras nativas de lote/páginas |

Os tipos de ownership são `actors`, `items`, `journals`, `scenes`, `cards`,
`compendiums`, `tokens`, `pages` e os grupos `actor-folders`, `item-folders`,
`journal-folders`, `scene-folders` e `compendium-folders`. A página usa ID
`journalUUID:sectionId`; uma pasta de compêndios usa um dos `folderIds` do
compêndio. Pastas de documentos alteram apenas os documentos diretamente nelas,
enquanto uma pasta de compêndios altera todos os compêndios abaixo dela, incluindo
subpastas. Revisões de pastas em lote são strings opacas. Nenhum método novo substitui
silenciosamente uma revisão fornecida. Atualizações do Builder também conferem
a cena gerada com a cena autoritativa da montagem. Ensaios mantêm o rollback nativo.

Renderização e criação de tiles ocorrem fora de uma transação global do
transporte; cada serviço mantém seus próprios limites de commit e limpeza.
Geração, atualização de cenas, exportação UVTT e ensaios começam sem prazo
artificial no cliente. `options.timeoutMs` define um prazo; `null` o desativa.
As coleções do Builder usam as invalidações existentes de mapas. Relógios e
pistas possuem os eventos de coleção descritos abaixo.

### Mercadores e baús

O domínio `trade`, adicionado no SDK 1.4.0, fornece os [mercadores](merchants.md) e os
[baús](treasure.md). `state()` retorna `{stocks, types, sheets, isGM}`; todo estoque tem `kind`:
`"merchant"`, `"chest"`, `"drops"` (a lista de uma ficha, só para o mestre) ou `"loot"` (o que um token
morto deixou).
`sheets` é `{actorTypes}` quando o sistema declara [regras de
comércio](modules.md#regras-de-comércio), ou `null`. Os valores são centésimos inteiros de uma unidade de moeda: `1250` é 12,5.
`quantity: null` nunca acaba. Jogadores recebem estoques abertos, sem entradas
escondidas, `assetId` ou `version`. Um baú tem `open`, não tem `rate` e tem `split`, `{count, each}` ou
`null`; os jogadores não recebem os preços das suas entradas. O que está `shown`, mas fechado, chega a
eles somente como `{id, kind, name, image, open}`.

| Método | Dados |
| --- | --- |
| `create` | `name` e qualquer um de `kind`, `description`, `assetId`, `money`, `currency`, `open`; `kind` é `merchant` ou `chest`; `rate` para um mercador, `shown` e `actorId` para um baú |
| `update` | `id`, `version` e os campos a alterar |
| `delete` | `id`, `version` |
| `addEntries` | `id`, `sources` (1 a 100 de `{itemId}`, `{packId, id}` ou `{name, type?}` para um item escrito ali) e, opcionais, `price`, `quantity`, `hidden` |
| `updateEntry` | `id`, `entryId`, a `version` da entrada e qualquer um de `price`, `quantity`, `hidden` |
| `removeEntry` | `id`, `entryId`, `version` |
| `buy` | `id`, `entryId`, `quantity`, `price` e `actorId` |
| `sell` | `id`, `quantity`, `price` e, com regras de comércio, `actorId` e `itemId`; sem elas, `name` e um `actorId` opcional |
| `take` | `id`, `entryId`, `quantity` e `actorId`, para um baú |
| `takeMoney` | `id`, `amount` e `actorId`, para um baú |
| `split` | `id` e os `count` e `each` que o baú mostrou |
| `goods` | `id`, `actorId`; leitura |

`buy`, `sell`, `take` e `takeMoney` valem para todo membro que pode editar o personagem e alcança o
estoque aberto, e `split` para todo membro que o alcança. `actorId` é opcional em `take` e `takeMoney`
sem regras de comércio. `split` retorna `conflict` quando as partes agora são outras. As
outras alterações são exclusivas do mestre. Sem `price`, `addEntries` usa o preço que o
item informa, como o sistema declara ou em um campo de nome usual, como `price` ou `cost`. As alterações retornam identificadores, versões e, em uma
troca, `quantity` e `total`, nunca o estoque.

Sem `actorId`, `goods` retorna ao mestre o que pode entrar naquele estoque: `{id, items}`, cada um com
`{name, from, type, price, source}`, só equipamentos. Com ele, `goods` exige regras de comércio e retorna `{id, actorId, money, step, items}`. Cada item tem
`{id, name, type, quantity, lot, price}`: `quantity` conta lotes completos de `lot` unidades,
e `price` é o valor sobre o qual o mercador paga a sua parte, ou `null` quando não pode ser
vendido. Em uma troca, `price` é sempre o preço de um, como o membro o viu: se o preço atual
for outro, retorna `conflict`. `actorId` é opcional em `buy` sem regras de comércio. O
mercador paga `price × quantity × rate / 100`, arredondado para baixo até um múltiplo de
`step`.

`actorId` transforma um baú nos `drops` daquela ficha, e `null` o devolve a um baú fechado. Uma ficha
que já tem drops retorna `conflict`. Colocar uma [marca de morto](#marcadores-de-morte) cria o `loot` do
token, e a projeção do próprio token passa a ter `loot: {stockId, look}`, para o mestre também com
`open` e `shown`. `take`, `takeMoney` e `split` funcionam nele como em um baú.

Assine com `trade.changed`.

Os mercadores e baús em um mapa são os `stockPins` de `maps.layers()`: `{id, kind, stockId, x, y, size,
label, image}`, com `size` em células da grade, `look` (`closed`, `open` ou `empty`) em um baú, e para o
mestre também `version`, `open`, `shown` e `covered`. O mestre os altera com `maps.updateObjects({area: "stockPins", action, data})`: `create`
recebe `{stockId, x, y, size?}`, `update` recebe `{id, version}` com qualquer um de `x`, `y` e
`size`, e `delete` recebe `{id, version}`. Para jogadores, `state()`, `goods` e todas as
trocas deixam de fora um estoque com lugar que eles não veem.

### Relógios de progresso

O domínio `clocks` fornece os mesmos registros persistentes na mesa e no gestor
de campanha. `state({sceneId})` retorna os relógios da campanha e daquela cena
autorizada, filtrados pela participação atual. O adaptador nativo da página usa
a rota GET de estado dos recursos para espectadores visualizarem relógios públicos.

Criar aceita `{name, description?, segments?, value?, color?, visibility?, playersCanEdit?,
pinned?, scopeSceneId?}`. Os padrões são 4 segmentos, valor 0, `#c9a44c`, `gm`,
false, false e escopo da campanha. Segmentos são inteiros de 2 a 24; o progresso
vai de 0 ao total de segmentos; cada campanha comporta até 128 relógios. Atualizar
aceita os campos de configuração e o `id` e a `version` existentes.
`advance({id, version, delta})` aceita delta inteiro de -24 a 24 e limita o
progresso ao intervalo válido. Reiniciar e excluir aceitam `{id, version}`.
Somente mestres configuram, reiniciam ou excluem; jogadores avançam apenas
relógios públicos com permissão efetiva `owner` (usando `playersCanEdit: true`
quando não existem permissões explícitas). Espectadores continuam somente
com leitura. Os relógios retornados expõem `canEdit`, `canConfigure` e o escopo
salvo em `sceneId`.

`description` é texto autoral opcional com padrão `""` e exige string de até
4.000 caracteres. Somente configurações do mestre o alteram. Atualizações que
omitem o campo o preservam; leitores só o recebem quando podem ver o relógio.
O campo é adicional, sem novo método de navegador ou versão do SDK.

`scopeSceneId: null` salva o escopo da campanha; um UUID de cena salva o escopo
da cena. O `sceneId`/`mapId` da requisição é o contexto de visualização e nunca
move o relógio. Uma API vinculada a cena rejeita outro `scopeSceneId` não nulo.
Alterações de relógios existentes exigem a versão salva; conflitos exigem revisar
o estado atualizado. O evento `clocks.changed` usa o envelope de estado de
recursos descrito abaixo. Consulte [o guia de relógios](clocks.md) para
visibilidade, fixação e sincronização.

### Descoberta de pistas

O domínio `clues` compartilha as descobertas persistentes entre a mesa e o gestor
de campanha. `state({sceneId})` retorna as pistas da campanha e daquela cena
autorizada. Jogadores e espectadores recebem somente pistas com
`visibility: "players"` e `value === segments`; pistas não descobertas não têm
registro, título, conteúdo, ID ou marcador público. `gmNotes` fica ausente de
todas as projeções públicas, inclusive após a descoberta. Toda alteração direta
exige a autoridade atual de mestre.

Criar aceita `{name, content?, gmNotes?, segments?, value?, color?, visibility?,
pinned?, scopeSceneId?}`. Os padrões são conteúdo e notas vazios, 4 etapas,
valor 0, `#c9a44c`, `players`, false e escopo da campanha. Nomes têm até 120
caracteres; conteúdo e notas do mestre têm até 4000 cada. Etapas são inteiros
de 1 a 24; o valor vai de 0 ao total. Uma etapa permite descoberta imediata.
Cada campanha comporta até 128 pistas, independentemente dos relógios.

Atualizar aceita esses campos e `{id, version}`. `advance({id, version, delta})`
aceita inteiro de -24 a 24 e limita o progresso. `reset({id, version})` zera o
progresso e preserva a visibilidade; `hide({id, version})` restringe a mestres
e preserva o progresso; `reveal({id, version})` completa a descoberta e permite
visibilidade aos jogadores. Excluir aceita `{id, version}`. Versões e UUIDs de
tentativa seguem os recibos nativos; um antigo mestre não pode reutilizar um
recibo privado após perder a autoridade.

`scopeSceneId` controla o escopo salvo; `sceneId`/`mapId` fornece o contexto de
visualização, como nos relógios. Leituras nativas usam a rota GET compatível com
espectadores. Assinaturas de `clues.changed` releem o estado projetado no envelope
de recursos abaixo. O nó `clueControl` do MapBuilder delega somente o efeito
configurado e não concede alterações diretas aos jogadores. Ensaios desfazem
suas alterações e notificações. Veja [pistas](clues.md) para uso e ações do nó.

### Mapas mentais colaborativos e vínculos tipados

O domínio `mindmaps` lê grafos compartilhados pelas permissões atuais de cada
pessoa. Não usa a cena atual implicitamente: `state({})` lista todos os mapas
acessíveis; `state({sceneId})` seleciona mapas de campanha e daquela cena.
Módulos vinculados explicitamente a uma cena mantêm esse contexto autoritativo.

| Método | Payload e resultado |
| --- | --- |
| `state` / `read` | `{sceneId?}` / `{id, sceneId?}`; envelope da coleção / um mapa projetado |
| `resources` | `{query?, kinds?, limit?, sceneId?}`; `{kinds:[{id,label}], resources:[...], truncated}` |
| `resolve` | `{reference}`; exibição autorizada atual de um recurso ou `null` para destinos ausentes/negados |
| `create` | `{name, visibility?, editorIds?, scopeSceneId?, document?}`; exclusivo do mestre, padrão privado e escopo de campanha |
| `update` | `{id, version, name?, document?, visibility?, editorIds?, scopeSceneId?}` |
| `node` | `{id, version, nodeId, patch}`; altera os campos informados de um tópico |
| `delete` | `{id, version}`; exclusivo do mestre |

`visibility` é `gm` ou `players`. `editorIds` contém UUIDs de jogadores atuais da
campanha; selecionados leem/editam mesmo mapas privados enquanto não houver
permissões explícitas do documento que substituam esses padrões. Todos os mestres editam,
e a visibilidade pública concede somente leitura aos demais. Jogadores alteram
`name`, `document` e campos dos tópicos; escopo/acesso continuam exclusivos dos
mestres. Streamers não escrevem. Escritas retornam `{id, version, mindmap}`
(excluir retorna `{id}`), usam recibo separado e exigem a versão salva para mapas
existentes. Conflitos exigem revisão do estado atual sem trocar silenciosamente
a versão esperada do rascunho. `mindmaps.changed` usa o envelope de recursos.

O documento é `{nodes, edges}`. Tópicos têm UUID `id`, `parentId` opcional,
`label`, `notes`, `color` hexadecimal, `x`, `y`, `collapsed`, `completed` e `links`.
Vínculos de pais formam uma floresta sem ciclos. Arestas adicionais são
`{id, from, to, label?}` entre tópicos existentes. Patches aceitam esses campos
dos tópicos, exceto `id`. Os limites são 64 mapas por campanha, 500 tópicos/1.000
arestas por mapa, 16 vínculos por tópico/2.048 no total e 1 MiB por documento.
Títulos têm 240 caracteres, notas 8.000 e coordenadas ficam entre ±100.000.

Referências canônicas são exatamente `{kind, id, pageId?}`. O
[registro de recursos](../../gravewright/table/resource_links.py) define 37 tipos,
incluindo IDs numéricos nativos, entradas de compêndios instalados
(`packId/entryId`), páginas (`id: journalId` com `pageId`) e desenhos
(`sceneId/drawingId`). Descubra os tipos por `resources`, sem inferi-los pelos
rótulos. A busca aceita até 120 caracteres; `limit` tem padrão 80 e intervalo
1–200. Rótulos vêm das projeções nativas atuais. Nomes autorais ficam literais;
`labelKey`/`descriptionKey` opcionais identificam textos gerados para o Translator.

Vínculos ausentes e negados são projetados igualmente como `{unavailable:true,
key}`, sem tipo/ID/nome/URL ocultos. Devolva o marcador opaco intacto ao editar
outros conteúdos ou omita-o para remover o vínculo. Ele não autoriza criar uma
referência oculta. Abrir novamente revalida as permissões; nomear o destino ou
compartilhar um mapa não concede acesso ao recurso. Veja [Mapas mentais](mindmaps.md)
para tipos, colaboração, nós do MapBuilder e remapeamento tipado dos arquivos.

### Vínculos de recursos nos diários

`api.journals.resources({query?, kinds?, limit?, sceneId?}, options)` busca no
mesmo catálogo tipado de campanha dos mapas mentais.
`api.journals.resolve({reference}, options)` devolve `{resource: row | null}` após
verificar o acesso atual ao destino. Ambos são métodos de leitura disponíveis
a jogadores e streamers autorizados. Leituras sem cena vinculada não herdam a
cena transmitida; uma cena explicitamente vinculada continua sendo a autoridade.

O texto mantém `gw-journal-doc-v1`, versão 1. A referência é um átomo inline:

```json
{"type":"gwResourceLink","attrs":{"reference":{"kind":"journal-page","id":"<journalUUID>","pageId":"page_main"}}}
```

O vínculo salvo contém apenas `kind`, `id` e `pageId` opcional. A projeção de
cada destinatário acrescenta metadados atuais e uma `key` opaca; destinos sem
acesso tornam-se `{unavailable:true,key}`, sem identidade ou título. Devolva o
marcador intacto para preservá-lo numa edição autorizada. Ele está vinculado ao
diário de origem e não cria uma conexão privada nova. Cada diário aceita até
512 referências; os limites normais de tamanho e profundidade também se aplicam.
O salvamento usa a versão e o UUID de operação existentes do diário.

As leituras nativas usam `GET /api/containers/{campaign}/journals/resources` com
parâmetros `query`, `kinds` (array JSON), `limit` e `sceneId` opcional, e
`GET /api/containers/{campaign}/journals/resolve?reference=<JSON>`. As respostas
são privadas e não ficam em cache. Pacotes Python usam
`api.journals.resources(campaign_id, user_id, *, query='', kinds=None, limit=80,
scene_id=None)` e `api.journals.resolve(campaign_id, user_id, reference)`.
A busca não muda a presença ou navegação na mesa. Veja
[Diários e referências](journals.md) para edição, acesso e cópias portáteis.

### Capítulos e páginas dos diários

Atualizações usam o comando existente do diário, a versão esperada e o UUID de
operação. O payload `data` pode incluir capítulos independentes, inclusive vazios:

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

Cada página pertence a nenhum ou a um capítulo. Cada capítulo tem nenhum ou um
pai e pode conter de zero a várias páginas e subcapítulos. Os IDs são locais ao
diário; copiar uma campanha os preserva sem tratá-los como UUIDs de recursos.
IDs de capítulos são únicos, com 1–40 letras ASCII, números, sublinhados ou
hífens; nomes têm 1–80 caracteres. O servidor permite até 128 capítulos, oito
níveis e as 64 páginas existentes. Pais ausentes, ciclos e vínculos de página
para capítulos inexistentes são rejeitados antes de salvar. `sortOrder` ordena
capítulos dentro de cada pai.

A projeção autorizada expõe `chapters` junto com `sections`. Páginas privadas
continuam filtradas, assim como os ramos compostos apenas de páginas sem acesso.
Ancestrais de páginas legíveis e ramos realmente vazios permanecem visíveis.
Apresentações de uma página incluem apenas seu caminho de capítulos. Atualizações
preservam as páginas ocultas protegidas pelo servidor e a estrutura necessária
para esses vínculos.

Nomes legados de `sections[].category` recebem IDs estáveis na normalização;
`category` permanece como espelho do nome para compatibilidade. Um
`chapterId: null` explícito remove o vínculo da página. Atualizações antigas que
omitem `chapters` mantêm os capítulos existentes, inclusive vazios. O histórico
e os arquivos portáteis da campanha preservam a árvore.

### Operações dos sistemas e PDF System

O host encaminha `api.system.call(name, data, options)` somente ao provedor do
sistema atual da campanha. Nome ou payload não selecionam outro sistema.
Pacotes confiáveis de servidor registram callbacks no `AppConfig.ready()` com
`api.systems.register_api(system_id, operations)`. Cada entrada declara
`{effect: "read" | "write", handler, description?}`, sem consultar o banco no
registro. O handler recebe `(campaign_id, user_id, payload, request_id, scene_id)`
e controla validação dos recursos, transações, revisões, recibos e notificações.
O host verifica participação atual, limita o JSON, impede trocar a cena montada
e rejeita escritas de streamers antes de chamar o handler.

O provedor PDF integrado expõe estes nomes pela API genérica:

| Operação | Dados e comportamento |
| --- | --- |
| `pdf.read` | `{actorId, tokenId?}`; ficha nativa autorizada com `source` atual |
| `pdf.configure` | `{actorId, tokenId?, source, version, sheetVersion, changes}`; configuração parcial exclusiva do mestre |
| `pdf.exportMapping` | `{actorId, tokenId?, source?}`; pacote portátil sem PDF ou valores, exclusivo do mestre |
| `pdf.applyMapping` | `{actorId, tokenId?, source, version, sheetVersion, bundle}`; aplicação em ator ou token independente pelo mestre |
| `pdf.diagnostics` | `{actorId, tokenId?, source?, document?}`; diagnóstico de metadados/cálculos sem gravação |
| `preparation.diagnostics` | `{}`; problemas de fichas salvas para o painel de preparação, exclusivos do mestre, sem ler bytes do PDF |
| `pdf.roll` | `{actorId, tokenId?, field, source?, visibility?, sceneId?}`; ação salva autorizada com dados/chat e recibos nativos |
| `pdf.templates.list` / `read` / `export` | `{}` / `{id}` / `{id}`; biblioteca da campanha para o mestre |
| `pdf.templates.create` / `update` | `{name, bundle}` / `{id, revision, name, bundle}` |
| `pdf.templates.delete` / `import` | `{id, revision}` / `{name, bundle}`; importação aceita JSON original ou objeto existente |
| `pdf.templates.apply` | `{id, revision, targets:[{actorId, version, sheetVersion, source}]}`; lote atômico de até 100 atores |

`changes` aceita `manualFields`, `fieldActions`, `fieldBindings`,
`calculatedFields` sem origem, `bindings` das barras e metadados esperados em
`document`. Seções omitidas e valores atuais são preservados. A validação de
cálculos e ciclos continua nativa. Snapshots mantêm nome, permissões e valores
da própria cópia. Importações conservam o limite de 1 MB por arquivo e rejeitam
chaves duplicadas/números não finitos quando recebem o texto original.

```javascript
const capabilities = await api.system.state();
const sheet = await api.system.call('pdf.read', { actorId });
const bundle = await api.system.call('pdf.exportMapping', { actorId, source: sheet.source });
const template = await api.system.call('pdf.templates.create', {
  name: 'Mapeamento reutilizável', bundle,
}, { requestId: crypto.randomUUID() });
```

Inspeção com PDF.js, renderização achatada, seleção e histórico permanecem no
navegador. O diagnóstico do servidor usa vínculos/cálculos salvos e um descritor
opcional observado pelo cliente; não afirma interpretar bytes do PDF.
Veja o fluxo de mapeamento, cálculo e exportação no [guia do PDF System](pdf-system.md).

### Métodos binários dos domínios

Métodos binários recebem `File`/`Blob` real em `payload.file`, usam multipart com
CSRF e conservam a identidade da ativação/montagem do módulo. Downloads retornam
`{blob, name, contentType, size}`. Arquivos não são codificados no corpo JSON.

| Método | Payload adicional |
| --- | --- |
| `maps.upload` | `{name, settings?, activate?}` |
| `maps.importUniversalVtt` | `{name, folderId?, builderEditable?}`; use `options.requestId` ao repetir a importação |
| `library.upload` | `{purpose?, folderId?}`; uploader nativo de imagens/áudio/PDF |
| `library.download` | `{id, kind?: "image" | "audio" | "pdf"}` |
| `actors.uploadAsset` / `downloadAsset` | `{folderId?}` / `{id}`; provedor de arquivos do sistema e download autorizado |
| `actors.uploadImage` | `{id, kind: "portrait" | "token"}` |
| `audio.upload` | `{name?, purpose?, folderId?}` |
| `cards.uploadAsset` | `{purpose: "card_front" | "card_back"}` |
| `journals.uploadAsset` / `downloadAsset` | `{journalId}` / `{id}` |

Valem os limites nativos de formato, tamanho e complexidade. Uploads criam
arquivos e não têm recibos de repetição, exceto UVTT. Guarde os IDs retornados
antes de iniciar outra importação. `onProgress` informa bytes concluídos e
`signal` cancela trabalho; descartar o contexto impede callbacks posteriores.
Transferências começam sem prazo artificial, com `timeoutMs` opcional. IDs de
outra campanha são rejeitados mesmo quando o usuário participa das duas.
Os handlers continuam verificando propriedade e visibilidade das páginas;
a URL ou o adaptador não concedem acesso por si mesmos.

### Adaptadores de conta, campanha, proprietário e módulos

Disponíveis no objeto global `gravewright`, não na API restrita a domínios do módulo:

| Adaptador | Métodos |
| --- | --- |
| `accounts` | `status`, `session`, `login(payload)`, `register(payload)`, `setup(payload)`, `logout`, `update(payload)`, `home(kind)`, `privacy` |
| `campaigns` | `list`, `management(id)`, `create(payload)`, `update(id, payload)`, `join(code)`, `remove(id, code)`, `invite(id, payload)`, `removalCode(id, payload)`, `invitationStatus(id)`, `revokeInvitation(id)`, `banMember(id, payload)`, `onboarding(id)`, `configureOnboarding(id, payload)`, `claimCharacter(id)`, `streamerLink(id)`, `revokeStreamer(id)`, `rulesets`, `preparation(id)`, `prepare(id, action, payload, requestId)`, `references(id, type, documentId)`, `viewAs(id, userId)`, `journalHistory(id, journalId)`, `journalRevision(id, revisionId)`, `journalTrash(id)` |
| `administration` | `status`, `diagnostics`, `settings`, `updateSettings(section, payload)`, `snapshots(id)`, `createSnapshot(id, payload)`, `snapshotAction(id, snapshotId, action, payload)`, `previewSnapshot(id, snapshotId)`, `restoreSnapshot(id, snapshotId, payload)`, `deleteSnapshot(id, snapshotId, payload)`, `clonePreview(id, payload)`, `clone(id, payload)`, `exportCampaign(id)`, `importCampaign(file, payload)` |
| `administration.updates` | `check`, `notification`, `channel(payload)`, `apply(payload)` |
| `modules` | `list`, `catalog`, `catalogLatest`, `status`, `install(payload)`, `state(tableId)`, `configure(tableId, payload)`, `activation(payload)`, `update(payload)`, `removalPreview(payload)`, `remove(payload)`, `defaultMarketplace`, `configureDefaultMarketplace`, `acknowledge(tableId, payload)`, `localInstallationInfo`, `installLocal(file, payload)` |

Todo método aceita um argumento final `options` opcional com `signal` e `timeoutMs`; transferências de arquivos também aceitam `onProgress`. As assinaturas e os nomes nativos dos campos estão documentados em [`global-api.js`](../../gravewright/modules/static/gravewright_modules/global-api.js). Ações de snapshots preservam `{confirm}` fornecido pelo chamador, e a remoção de pacotes preserva `confirmedTables`; os adaptadores não preenchem aprovações automaticamente. A exportação retorna `{blob, name, contentType, size}`. A importação de campanha recebe um ZIP como `File`/`Blob` e `{title}` opcional; a instalação local de pacote recebe um ZIP e `{kind: "module" | "system"}`. Não existe endpoint nativo de download de snapshot. Criar a referência da API não executa ações administrativas.

`campaigns.management(id, options)` lê o resumo da campanha exclusivo do mestre sem carregar a mesa nem entrar em sua presença. A [área de gerenciamento](campaign-management.md) usa os mesmos serviços nativos de documentos e verifica o vínculo atual de mestre daquela campanha.

As [ferramentas de preparação](campaign-management.md#ferramentas-de-preparação) usam outros métodos exclusivos do mestre. `preparation(id)` lê planos de sessão, eventos da cronologia, o painel de quem chama, pendências e o diagnóstico de fichas do sistema. `prepare(id, action, payload, requestId)` executa um comando: `session-create`, `session-update`, `session-finish`, `session-reopen`, `session-delete`, `event-create`, `event-update`, `event-delete` ou `board-update`. Repetir o mesmo comando reutiliza seu UUID de requisição. Alterações e exclusões enviam a `revision` atual do registro; uma revisão desatualizada é recusada com HTTP 409. `references(id, type, documentId)` lista os vínculos e usos de um personagem, item, diário ou cena. `viewAs(id, userId)` devolve as projeções nativas de diários, atores, itens e cenas que um jogador recebe. `journalHistory(id, journalId)`, `journalRevision(id, revisionId)` e `journalTrash(id)` leem versões de diários, uma comparação linha a linha com a versão atual e os diários excluídos. Requisições de preparação recusadas informam o motivo no campo JSON `error`.

Payloads de preparação usam estes campos nativos. Criar retorna `{id, revision}`;
alterar o painel retorna `{revision}`. Campos omitidos em atualizações preservam
seus valores atuais.

| Ação | Payload |
| --- | --- |
| `session-create` / `session-update` | `{title, scheduledFor?, steps?, checklist?, notes?, summaryPublic?}`; atualizar também exige `{id, revision}` |
| `session-finish` | `{id, revision, summary, summaryPublic?, pending?}`; pendências usam itens de checklist; `summaryPublic` (padrão `false`) mostra título, data e resumo aos jogadores |
| `session-reopen` / `session-delete` | `{id, revision}` |
| `event-create` / `event-update` | `{title, worldDate?, position?, date?, upcoming?, description?, links?}`; atualizar também exige `{id, revision}` |
| `event-delete` | `{id, revision}` |
| `board-update` | `{revision, pins?, widgets?}`; altera somente o painel de quem chama |

Uma etapa usa `{id, kind, refId, label, done}`; `kind` pode ser `actor`, `item`,
`journal`, `scene`, `encounter`, `track`, `playlist` ou `note` (notas usam
`refId: null`). Um item de checklist usa `{id, text, done}`. Vínculos de eventos e
itens fixados usam `{type, id}` para os mesmos tipos, exceto `note`. Datas usam
`YYYY-MM-DD` ou `null`; datas do mundo continuam texto. IDs dos painéis são
`pins`, `session`, `pending`, `diagnostics`, `events`, na ordem desejada e sem
repetições. O serviço valida campanha e [limites da preparação](campaign-management.md).

Escritas no histórico usam a API `journals` vinculada à mesa e UUIDs de operação:

| Método | Payload |
| --- | --- |
| `setPrerequisites` | `{journal_id, version, prerequisites: [questId, ...]}`; exclusivo do mestre, missões da mesma campanha, rejeita ciclos |
| `restoreRevision` | `{journal_id, revision_id, version}`; `version` deve ser o `current.version` devolvido pela comparação exibida |
| `restoreDeleted` / `purgeDeleted` | `{revision_id}`; ID da entrada excluída, em vez do antigo UUID do diário |

Restaurações revalidam acesso padrão, pré-requisitos e anexos físicos. Uma falha
preserva o diário/lixeira atual. Após um conflito, obtenha outra comparação antes
de restaurar; substituir a versão esperada sem revisão descartaria edições de
outro mestre. Leituras e escritas de histórico/lixeira verificam novamente o
vínculo atual de mestre, inclusive ao repetir recibos.

Permissões de proprietário e gerenciamento da campanha continuam verificadas no servidor. Os métodos usam cookies de sessão e enviam o token CSRF nas escritas; cada cliente lê o token uma vez, o reaproveita e o lê de novo uma vez quando o servidor o recusa. Não há autenticação por chave de API nessa interface. Views e testes dos apps definem os payloads; não coloque credenciais no código de módulos.

O cabeçalho da biblioteca usa `POST /api/admin/updates/notification`, exclusivo do proprietário, com JSON vazio e o token CSRF normal. A resposta compacta inclui `status`, `available`, versões instalada/disponível e seus rótulos, `channel`, `checkedAt` e a URL interna de Atualizações. Ela reaproveita o cache de consulta por 24 horas; consultas simultâneas com cache expirado recebem `checking` enquanto uma requisição atualiza os metadados. A rota não inicia instalação nem expõe artefatos da release ou erros internos.

`GET /api/marketplace?latest=1`, exclusivo do proprietário, retorna uma release compatível e não revogada por ID de pacote, escolhendo a maior versão numérica `X.Y.Z` após validar o catálogo assinado completo e aplicar suas revogações. Sistemas e Módulos usam essa seleção na instalação. Sem `latest=1`, a rota continua retornando todas as releases compatíveis e não revogadas; a instalação por versão exata continua disponível.

`GET /api/admin/status` inclui `updates.installedRelease` com `version`, `name` completo, `notes`, `url` canônica do GitHub e `source` (`bundled`, `published` ou `metadata`). Respostas de verificação explícita incluem a mesma apresentação. As notas locais estão disponíveis sem consulta ou acesso à rede e não são gravadas no cache de atualização. As notas têm limite de 128 KiB em UTF-8; a versão numérica e as regras de comparação são independentes do nome exibido.

### Eventos de domínio

Use `api.events.on(name, handler)`, que retorna uma função para cancelar a assinatura. Assinaturas são removidas junto com o ciclo de vida da API. Nomes suportados:

```text
actors.changed       tokens.changed       maps.changed
maps.layersChanged   journals.changed     items.changed
combat.changed       cards.changed        audio.changed
compendiums.changed  chat.changed         chat.message
table.presence       table.lobbyChanged   clocks.changed   clues.changed
mindmaps.changed     tokens.deathMarker.changed                trade.changed
```

Assinaturas de mudanças em coleções fazem leitura HTTP autorizada inicialmente, após invalidações correspondentes do socket e na reconexão. Para tokens, camadas do mapa e combate da cena que a página mostra, a invalidação entrega uma cópia da projeção que essa mesma página acabou de receber, no mesmo formato; outra cena, uma apresentação de documento ou uma página sem projeção atual continuam lendo por HTTP. Um movimento de token ou uma mudança de objeto do mapa, combate, carta ou áudio que deixou essa projeção igual para este membro não chama o callback de novo. A página de um jogador não é avisada de que ela aconteceu, nem de que um token ou ator que esse jogador não pode ler foi criado, alterado ou apagado. Invalidações concorrentes são agrupadas; não representam todas as mutações intermediárias. Callbacks de ator/token/mapa/documento recebem o estado projetado e a identidade da mesa/cena; callbacks de item/combate/cartas/áudio/compêndio/relógio/pista/mapa mental recebem `{module, state, tableId, sceneId?}`. `chat.changed`, `chat.message`, presença e sala de espera encaminham payloads do socket sem ler automaticamente o estado inicial. Consulte esse estado separadamente quando necessário. `chat.changed` traz o histórico visível completo quando ele difere do último que o socket enviou, após uma troca de escopo do chat e após uma mensagem ao vivo; uma atualização de cena que não o altera não envia nada.

Assinaturas usam o socket da página atual. Uma API criada com `forTable` em `/inside`, ou apontando para outra mesa, faz requisições HTTP, mas não cria socket para essa mesa. Não presuma atualizações contínuas. Callbacks devem ser síncronos; inicie tarefas assíncronas explicitamente com tratamento de erro. O `events` antigo do bloco usa outros nomes e possui ressalvas descritas no [guia de módulos](modules.md#arquivos-persistência-e-eventos).

## Operações originais validadas por schema

Use `host.call` do bloco montado ou do contexto de ciclo de vida/personalização. Schemas de entrada/saída/eventos/contexto estão relacionados em [`contracts/registry.json`](../../gravewright/modules/contracts/registry.json); semântica de ciclo de vida e armazenamento, em [`contracts/api.json`](../../gravewright/modules/contracts/api.json).

| Operação | Escopo | Finalidade |
| --- | --- | --- |
| `actor.list`, `actor.read` | Mesa | Ler resumos/documentos de atores visíveis |
| `actor.create`, `actor.update`, `actor.delete` | Mesa | Criar, alterar campos fornecidos ou excluir logicamente com revisão |
| `actor.data.read`, `actor.data.update` | Mesa | Ler/substituir todos os dados do sistema |
| `token.read`, `token.move` | Cena | Ler token ou mover seu centro em pixels da cena |
| `token.data.read`, `token.data.update` | Cena | Ler/substituir dados do ator vinculado ou snapshot do token |
| `asset.list`, `asset.upload`, `asset.download` | Mesa | Listar/enviar/baixar modelos PDF do sistema atual; jogadores só alcançam os usados por uma ficha que podem ler |
| `actor.image.upload` | Mesa | Enviar retrato/imagem do ator com validação nativa |
| `card.asset.upload` | Mesa | Enviar imagem reutilizável de frente/verso de carta; apenas mestre |
| `locale.apply` | Local | Aplicar catálogo de idioma durante a montagem |

```javascript
const actor = await host.call("actor.read", { id: actorId });
const data = await host.call("actor.data.read", { id: actorId });
// Consulte os campos de revisão e substituição do schema antes de escrever.
```

Operações de cena exigem uma cena montada; um ID arbitrário no payload não cria essa autorização. `actor.data.update` e `token.data.update` substituem objetos completos, inclusive arrays/objetos internos; `null` é valor, não instrução de exclusão. `actor.update` altera apenas campos fornecidos. Confira cada campo de revisão: revisões do SDK não equivalem às versões de entidade da API de domínio.

Uploads recebem `File`/`Blob` real em `payload.file`, usam multipart autenticado e derivam metadados no servidor. Envio de modelo PDF é exclusivo do mestre e limitado a 10 MiB. Downloads retornam `{blob, name, contentType, size}`. `options.onProgress` informa conclusão nesse transporte SDK por fetch, não progresso contínuo. `options.signal` é suportado; cancelamento não desfaz mutação confirmada.

`card.asset.upload` é uma adição ao SDK 1.0 disponível no Gravewright 0.2.3 ou posterior. Recebe `purpose: "card_front" | "card_back"` e `File`/`Blob`, valida PNG/JPEG/WebP de até 10 MiB e 16 megapixels pelo uploader nativo de cartas e retorna `{assetId}`. O arquivo pertence ao mestre autenticado e à mesa atual. Reutilize o ID em `api.cards.define` como `front_asset_id` ou `default_back_asset_id`; as instâncias do baralho referenciam a mesma imagem armazenada. Cada upload cria um novo arquivo e não possui recibo de repetição: guarde os IDs retornados antes de iniciar outra importação. Não exige migração de banco nem alteração da versão principal do SDK.

```javascript
const { assetId } = await context.host.call("card.asset.upload", {
  file: new File([await context.assets.bytes("cards/front.png")], "front.png", { type: "image/png" }),
  purpose: "card_front",
});
const definition = await context.api.cards.define({
  name: "Meu baralho", cards: [{ name: "Um", front_asset_id: assetId }],
});
await context.api.cards.instantiate({ deck_definition_id: definition.deck.id });
```

| Erro público do módulo | Significado |
| --- | --- |
| `not_found` | Recurso ausente ou indisponível nesse contexto |
| `permission_denied` | Usuário sem permissão para a ação |
| `invalid_data` | Falha de validação de payload/schema/caminho/valor |
| `conflict` | Conflito de revisão de entidade, armazenamento, ativação ou registro |
| `unavailable` | Operação desconhecida, SDK incompatível ou falha do serviço (HTTP 503), incluindo um provedor obrigatório do sistema que não está habilitado |
| `cancelled` | Cancelamento de operação pelo chamador |
| `stale_context` | Montagem/cena/revisão deixou de ser válida |

## Interface Python

Inicialize Django antes de importar fachadas de domínio. `manage.py shell`, views e inicialização de apps já fazem isso. Em scripts independentes, defina `DJANGO_SETTINGS_MODULE=config.settings` e chame `django.setup()` primeiro. Não consulte o banco durante imports ou `AppConfig.ready()`.

`Context(campaign_id, user_id)` normaliza UUIDs e é imutável; construí-lo não autoriza ações. `Context.from_request(request, campaign_id)` verifica autenticação e participação. Serviços continuam verificando permissões atuais. Use a identidade autenticada, não um ID de usuário fornecido pelo cliente.

```python
from uuid import uuid4
from api import Context, actors

# Dentro de uma view Django autenticada; campaign_id vem da rota.
context = Context.from_request(request, campaign_id)
visible = actors.state(context.campaign_id, context.user_id)
created = actors.command(
    context.campaign_id,
    context.user_id,
    "actor.create",
    {"name": "Ator de exemplo"},
    uuid4(),
)
```

Imports e assinaturas públicas; `campaign_id`/`user_id` representam identificadores mesmo onde a implementação usa nomes de parâmetros mais curtos:

| Import | Assinaturas |
| --- | --- |
| `api` | `API_VERSION == "1.0"`, `capabilities()`; o marcador Python é independente do SDK `1.4.0`. [Implementação do catálogo](../../api/__init__.py) |
| `api.campaigns` | `management(campaign_id, user_id)`; [resumo da campanha exclusivo do mestre](../../gravewright/campaigns/management.py) e [guia de gerenciamento](campaign-management.md) |
| `api.actors` | `state(campaign_id, user_id)`, `command(campaign_id, user_id, action, data, request_id)`, `sheet(campaign_id, user_id, actor_id, token_id=None)` |
| `api.tokens` | `state(campaign_id, user_id, map_id)`, `command(campaign_id, user_id, action, data, request_id)` |
| `api.maps` | `state(campaign_id, user_id)`, `command(campaign_id, user_id, action, data, request_id)`, `layer_state(campaign_id, user_id, scene_id)` |
| `api.map_builder` | Catálogo de projetos editáveis, revisões, geração, atualização de cenas, adoção e prévias somente leitura de masmorras procedurais; [exports públicos](../../api/map_builder.py), [assinaturas dos projetos](../../gravewright/maps/builder_services.py), [assinatura de adoção](../../gravewright/maps/builder_import.py), [assinatura da prévia de masmorra](../../gravewright/maps/dungeons/services.py) |
| `api.map_blueprints` | Templates de campanha, redes de cenas, controles e ensaios; [exports públicos e referências às assinaturas dos serviços](../../api/map_blueprints.py) |
| `api.universal_vtt` | Importação/exportação nativa de mapas; [exports públicos](../../api/universal_vtt.py) e [assinaturas](../../gravewright/maps/universal_vtt.py) |
| `api.pdf_system` | Fichas, configuração de mapeamento, diagnósticos, rolagens salvas e templates; [exports públicos](../../api/pdf_system.py) e [assinaturas](../../gravewright/pdf_system/public.py) |
| `api.systems` | `capabilities(campaign_id, user_id)`, `call(campaign_id, user_id, operation, payload, request_id=None, *, scene_id=None)`, `register_api(system_id, operations)`; [contrato de provedores](../../gravewright/campaigns/system_api.py) |
| `api.library` | `state(campaign_id, user_id)`, `command(campaign_id, user_id, action, payload, request_id)`; [serviço nativo da biblioteca](../../gravewright/maps/library_services.py) |
| `api.ownership` | `state(campaign_id, user_id, kind, resource_id)`, `command(campaign_id, user_id, kind, resource_id, payload, request_id)`; [serviço do mestre para documentos, pastas e páginas](../../gravewright/table/permission_services.py) |
| `api.journals` | `state(campaign_id, user_id)`, `command(campaign_id, user_id, action, data, request_id)`, `resources(campaign_id, user_id, **search)`, `resolve(campaign_id, user_id, reference)` |
| `api.clocks` | `state(campaign_id, user_id, scene_id=None)`, `command(campaign_id, user_id, action, data, request_id)`; ações `create`, `update`, `advance`, `reset`, `delete` |
| `api.trade` | `state(campaign_id, user_id, scene_id=None)`, `command(campaign_id, user_id, action, data, request_id)`; ações `create`, `update`, `delete`, `entry-add`, `entry-update`, `entry-remove`, `buy`, `sell`, `take`, `take-money`, `split`; `goods(campaign_id, user_id, stock_id, actor_id)` |
| `api.clues` | `state(campaign_id, user_id, scene_id=None)`, `command(campaign_id, user_id, action, data, request_id)`; ações `create`, `update`, `advance`, `reset`, `reveal`, `hide`, `delete` |
| `api.mindmaps` | `state(campaign_id, user_id, scene_id=None)`, `read(campaign_id, user_id, mindmap_id, scene_id=None)`, `resources(campaign_id, user_id, *, query='', kinds=None, limit=80, scene_id=None)`, `resolve(campaign_id, user_id, reference)`, `command(campaign_id, user_id, action, data, request_id)`; ações `create`, `update`, `node`, `delete` |
| `api.items`, `api.combat`, `api.cards`, `api.audio`, `api.compendiums` | `state(campaign_id, user_id, scene_id=None)`, `command(campaign_id, user_id, action, data, request_id)` |
| `api.combat.register_provider` | Registro de callbacks pelo sistema em `AppConfig.ready()`; veja [provedores de combate](modules.md#provedores-de-combate-do-sistema) |
| `api.resources` | `state(campaign_id, user_id, name, scene_id=None, preview_token_id=None)`, `command(campaign_id, user_id, name, action, data, request_id)` |
| `api.chat` | `history(campaign_id, user_id, map_id=None)`, `send(campaign_id, user_id, text, request_id, map_id=None)`, `remove(campaign_id, user_id, message_id=None)` |
| `api.dice` | `evaluate(expression, repeat=1, *, random_source=None)`, `roll(campaign_id, user_id, expression, request_id, *, repeat=1, label="", visibility="public", map_id=None)` |
| `api.table` | `search(campaign_id, user_id, query)`, `lobby(campaign_id, user_id)`, `update_lobby(campaign_id, user_id, payload)` |
| `api.events` | `Change`, `resource_changed` |
| `api.errors` | `AuthError`, `JournalError`, `MapError`, `RollError` |

As entradas de assets dos projetos do Map Builder aceitam `defaultSize` opcional
(número finito entre 0,05 e 100 células para o maior lado). A omissão preserva o
comportamento de posicionamento existente; alterar o valor não redimensiona
objetos já criados. As receitas de prévia procedural aceitam `collection`
opcional (null ou nome de coleção de até 80 caracteres). As imagens e os membros
das famílias devem pertencer à coleção escolhida. Os tamanhos iniciais dos objetos
preservam as proporções dentro dos limites nativos e do mapa; posicionamentos
impossíveis são omitidos. O projeto retornado mantém o catálogo completo de
assets. Veja o [guia do Map Builder](map-builder.md).

Use argumentos posicionais como no exemplo quando nomes de parâmetros diferirem. `resources` seleciona `items`, `combat`, `cards`, `audio`, `compendiums`, `clocks`, `clues`, `mindmaps` ou `trade` pelo nome. `dice.evaluate` calcula localmente; `dice.roll` salva/publica uma rolagem. Exceções Python preservam tipos/códigos dos serviços originais, sem a normalização de sete códigos do navegador.

### Transações e hooks do servidor

Wrappers públicos preservam transações, permissões, versões, recibos de deduplicação onde implementados e notificações após commit. Reverter uma transação externa descarta a escrita e suas notificações pendentes. Escritas ORM diretas não equivalem a essa API de mutação.

Conecte hooks confiáveis ao sinal Django:

```python
from api.events import resource_changed

def observe_change(sender, change, **kwargs):
    # sender é o nome do recurso; change contém IDs, não um snapshot.
    print(change.resource, change.action, change.request_id)

resource_changed.connect(
    observe_change,
    dispatch_uid="example.observe-change",
    weak=False,
)
```

Registre receivers uma vez em `AppConfig.ready()` de seu app explicitamente instalado. `Change` contém `campaign_id`, `user_id`, `resource`, `action` e `request_id`. O sinal ocorre após commit por `send_robust`; falhas de receivers são registradas e não revertem comandos confirmados. Ele executa no processo servidor, sem fila durável nem log reproduzível. Mantenha handlers curtos e não envie IDs/dados privados a públicos de navegador sem filtragem. Chat e dados possuem notificações próprias com controle de audiência; não há garantia de `resource_changed` para toda escrita.

## Transporte e manutenção

O endpoint de domínio do host é `POST /api/tables/<table_id>/api`; módulos instalados usam `POST /api/tables/<table_id>/modules/<module_id>/api`. Recebem `{domain, method, payload, requestId?}` e retornam `{value}`. Módulos também enviam `mountId`, `moduleSetRevision` e `sceneId` opcional; a ponte abre o lease antes. Uma chamada só estende o lease de 30 minutos na segunda metade da validade, então chamadas comuns não fazem escrita. Métodos binários usam o sufixo `/files` correspondente, com metadados JSON no campo multipart `metadata` e o arquivo em `file`; downloads retornam bytes. O SDK antigo usa o mesmo prefixo do módulo com `/call` e envelope `{name, payload, ...context}`. As URLs descrevem a implementação para mantenedores; módulos devem usar as APIs fornecidas.

Depois de alterar o registro de métodos:

```sh
uv run --locked python scripts/generate_frontend_api.py
uv run --locked python manage.py test gravewright.table.tests.test_frontend_api gravewright.table.tests.test_public_api gravewright.modules
node --test tests/modules/*.test.mjs
```

`frontend-contract.js` é gerado a partir de `frontend.json`; altere o registro fonte primeiro. Preserve consistência de autorização, payloads e pós-commit entre frontend nativo, módulos e Python. Ao adicionar operação no SDK original, atualize schemas, registro, constantes de operações, dispatcher e testes em conjunto; não existe gerador genérico para todos esses arquivos.

## Tradu??es de m?dulos (Translator)

Os m?dulos recebem `context.i18n` e `context.api.i18n`. Registre os cat?logos em
`start(context)` e use a API fornecida ? superf?cie para traduzir seus controles:

```javascript
export default {
  start({ i18n }) {
    i18n.register({
      en: { 'sheet.title': 'Character sheet', 'sheet.greeting': 'Welcome, {name}' },
      'pt-BR': { 'sheet.title': 'Ficha de personagem', 'sheet.greeting': 'Boas-vindas, {name}' },
      es: { 'sheet.title': 'Ficha de personaje', 'sheet.greeting': 'Bienvenido, {name}' },
    });
  },
  register({ register }) {
    register('actor.directory', async ({ root, api }) => {
      root.setAttribute('translate', 'no');
      root.textContent = api.i18n.t('sheet.greeting', { name: 'Arin' });
    });
  },
};
```

Tamb?m ? poss?vel carregar os cat?logos com
`await context.assets.json('locales/messages.json')`. `locale` segue o idioma da
interface escolhido pelo usu?rio. A busca usa o idioma exato, o idioma base, o
ingl?s e, por ?ltimo, a pr?pria chave. `t(chave, par?metros)` substitui par?metros
nomeados ou num?ricos como texto simples; use `textContent` ao exibir o resultado.
`has(chave)` verifica a cobertura; `number(valor, op??es)` usa `Intl.NumberFormat`;
`onChange(callback)` acompanha eventos de idioma e registro/remoção de catálogos
do mesmo namespace, devolvendo uma função para cancelar a assinatura. A troca de
idioma recarrega a página preservando a URL da mesa.

Os cat?logos s?o isolados pelo ID do m?dulo e compartilhados entre seus contextos
na p?gina. `register` devolve uma fun??o de remo??o; o descarte do contexto que fez
o registro tamb?m remove o cat?logo. Tradu??es parciais s?o aceitas, com um texto
em ingl?s para cada chave e os mesmos par?metros em todos os idiomas. Registre
durante a ativa??o para que as superf?cies reutilizem o cat?logo. N?o ? necess?ria
permiss?o HTTP nem servi?o externo de tradu??o. Sem Translator/pacotes de idioma,
a interface usa ingl?s. O adaptador nativo `gravewright.i18n` consulta o cat?logo
da interface; m?dulos instalados devem usar o contexto recebido.

[Formato e exemplo completo de módulo de imagens](modules.md#módulos-de-imagens-para-o-map-builder).

### Apresentações temporárias de documentos

`api.table.present({kind: 'actor' | 'item' | 'clock' | 'clue' | 'mindmap', id, tokenId?, targets?}, options)`
exige mestre e UUID de operação. `tokenId` seleciona a cópia do token do personagem;
`targets: null` envia aos jogadores, enquanto uma lista explícita de IDs exige
apresentações direcionadas. Uma repetição reutiliza seu UUID e não pode alterar os
destinatários. A entrega usa `gravewright:handout.presented`, com `resource_type`
e um ticket vinculado ao destinatário.

`api.table.presentation(ticket)` retorna `{kind, view, tokenId, expiresIn}` por
GET autenticado sem cache. Tickets duram 90 segundos; leituras verificam novamente
participação, autoridade do emissor, disponibilidade do documento e variante ativa
do sistema. A projeção define `canEdit: false`, omite permissões e limita o acesso
às imagens do personagem ao ticket. Não altera permissões nem versões. Montagens
de módulos apresentadas recebem `presentationTicket`; sua API de domínios lê o
documento apresentado e rejeita mutações. O contexto de token apresentado pode
omitir a geometria da cena, permitindo mostrar sua ficha sem expor uma cena privada.
As rotas existentes de apresentação de diários e regras de público das páginas
permanecem em vigor.

### Acesso por jogador a relógios, pistas e mapas mentais

O serviço existente de permissões aceita os tipos `clocks`, `clues` e `mindmaps`.
Somente o mestre consulta ou altera suas configurações de acesso. As janelas
nativas oferecem **Permissões**, com padrão para todos os jogadores e exceções
individuais. `none` remove o documento do estado HTTP, das atualizações em tempo
real, dos vínculos de recursos e das visualizações abertas; `read` permite apenas
consultar. Relógios e mapas mentais também aceitam `owner`, permitindo avançar
relógios ou editar o grafo sem conceder configurações exclusivas do mestre.
Espectadores permanecem somente para leitura.

Visibilidade do relógio e acesso à cena continuam obrigatórios. Pistas também
exigem descoberta concluída e visibilidade para jogadores; notas do mestre nunca
entram nas projeções dos jogadores. Proprietários de mapas mentais podem acessar
grafos privados, como os editores selecionados anteriormente. Antes de salvar
permissões explícitas, valem a visibilidade, `playersCanEdit` e `editorIds`
existentes. As permissões salvas substituem esses padrões antigos de edição; não
expõem cenas privadas nem ignoram a descoberta de pistas. Alterações incrementam
a versão do documento e usam as atualizações de recursos após a confirmação da
transação.

Os controles de edição existentes continuam sincronizados com as permissões: alterar
os editores de um mapa mental ou a edição geral de um relógio atualiza a política,
preservando exceções individuais que não foram alteradas.

Apresentações de ferramentas reutilizam as janelas nativas em leitura e conferem
as permissões existentes do destinatário a cada acesso. Não concedem acesso às
ferramentas. Pistas não descobertas, notas do mestre e links sem permissão em
mapas mentais permanecem ocultos. A revogação fecha a janela.
