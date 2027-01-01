# Métodos de dados

[Índice da documentação](../README.pt-BR.md) · [English](../en/api.md) · [API de módulos](module-api.md) · [Pacotes](modules.md)

Esta página é a segunda parte da [API de módulos](module-api.md): os métodos com que um módulo lê e muda
os dados da mesa. Eles ficam na mesma `api` que `setup(api)` recebe, na área de mesmo nome.

```javascript
export default {
  setup(api) {
    api.actors.addButton('Contar', async () => {
      const actors = await api.actors.list();
      await api.chat.send(`${actors.length} atores`);
    });
  },
};
```

Toda chamada vai ao servidor com a sessão de quem está com a página aberta, e é ele que confere as permissões
e filtra o que essa pessoa pode ver. Um módulo no navegador de um jogador consegue só o que esse jogador
conseguiria.

## Métodos e payloads

Toda área abaixo tem `state(payload = {}, options)` e os métodos listados, normalmente com a assinatura
`(payload = {}, options)`; `travel` e `objects` têm só os listados. O registro completo está em
[`contracts/frontend.json`](../../gravewright/modules/contracts/frontend.json), e `api.capabilities()` devolve
uma cópia dele sem fazer requisição nem conceder permissão.

| Área | Métodos |
| --- | --- |
| `actors` | `create`, `update`, `delete`, `setPermissions`, `saveSheet`, `createFolder`, `updateFolder`, `deleteFolder`, `deleteAsset` |
| `visibility` | `query`; [superfícies e visão entre andares](#superfícies-e-visão-entre-andares) |
| `tokens` | `place`, `move`, `transfer`, `remove`, `duplicate`, `setHidden`, `setVision`, `configure`, `addCondition`, `removeCondition`, `setDeathMarker`, `clearDeathMarker`; veja [Marcadores de morte](#marcadores-de-morte) |
| `scenes` | `update`, `move`, `delete`, `activate`, `navigate`, `createFolder`, `updateFolder`, `deleteFolder`, `exportUniversalVtt` |
| `objects` | `list`, `update`: paredes, luzes, imagens e o restante das camadas da cena |
| `travel` | `read`, `update` |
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
| `blueprints` | `capabilities`, `save`, `templates`, `readTemplate`, `saveTemplate`, `deleteTemplate`, `test`, `testDraft`, `control` |
| `library` | `createFolder`, `updateFolder`, `deleteFolder`, `move`, `delete` |
| `ownership` | `read`, `update`; `state`/`read` exigem `{kind, id}` |
| `system` | `call(operation, data, options)`; veja [Operações do sistema](#operações-do-sistema) |
| `chat` | `history`, `send`, `remove`, `clear` |
| `dice` | `roll` |
| `table` | `search`, `lobby`, `updateLobby`, `present`, `presentation` |

`dice.roll` publica o resultado no chat; não é uma calculadora. Um `sceneId` ou `mapId` diferente da cena em
que o método está preso falha com `stale_context`.

O ID de uma carta muda quando ela muda de zona, dono ou cena: depois de `draw`,
`discard`, `return`, `give`, `place` e `take`, continue com a carta do resultado ou do
novo estado. `library.state` entrega aos jogadores as imagens da cena deles com o nome
`Image`, sem pastas.

Jogadores e streamers recebem menos que o mestre nestes campos:

| Campo | O que eles recebem |
| --- | --- |
| `actorId` em `tokens.state`, `actor_id` em `combat.state` | `null` quando o token esconde o nome deles, eles não o controlam e não podem abrir a ficha. Identifique tokens por `id` |
| `visionEnabled`, `visionRange` em `tokens.state` | Só nos tokens que controlam |
| `name` da cena em `scenes.state` | `Scene`. O `sceneName` de um marcador de missão fica vazio |
| `tracks`, `score` em `audio.state` | Todo som e toda composição têm o nome `Sound` |
| `spatialSounds` em `audio.state` | `id`, `version`, `trackId`, `enabled`, `loop` e o `effectiveGain` calculado; sem posição, raio nem atenuação |

Formas adicionais:

| Método | Comportamento |
| --- | --- |
| `actors/tokens/scenes/journals/items/clocks/clues/mindmaps/trade.list(payload, options)` | Retorna a coleção da resposta autorizada de `state` |
| `actors/tokens/scenes/journals/items/clocks/clues/mindmaps/trade.get(id, payload, options)` | Procura na coleção projetada ou gera `not_found` |
| `actors.update(id, changes, options)` | Atalho que lê a versão atual se `changes.version` não foi fornecido |
| `actors.sheet(id, payload, options)` | Lê ficha, inclusive com contexto de token no payload |
| `objects.list(payload, options)` | Lê camadas autorizadas da cena. Só o mestre recebe os nomes de paredes, luzes, partículas, shaders e imagens e as fontes de som posicional; jogadores leem os sons audíveis em `audio` |
| `travel.read(payload, options)` | Lê a viagem de uma cena: `{enabled, version, day, turn, pace, turns, cell, costs, route, log}`, com o que o membro conhece. As entradas de `log` têm `terrains` (`{tipo: células em que entrou}`) e `notes`. Só o mestre recebe o token do grupo, os terrenos e as tabelas de encontro |
| `travel.update({op, ...}, options)` | Mesmas operações da ferramenta **Viagem**: `configure`, `terrain`, `clock`, `propose`, `cancel`, `go`, `rest`, `encounter`, `note`, `forget`. Jogadores só podem usar `propose` e `cancel`. Veja [regras de viagem](modules.md#regras-de-viagem) |
| `chat.history(payload, options)` | Lê mensagens visíveis |
| `chat.send(payload, options)` | Envia `{text, sceneId?}` pelo processamento nativo |
| `chat.remove(id, options)` / `chat.clear(options)` | Exclui uma/todas as mensagens conforme regras nativas de moderação |
| `compendiums.read({packId, id}, options)` | Lê uma entrada com o acesso atual da mesa; conserva o documento/envelope do compêndio |
| `compendiums.read({packId, ids}, options)` | Lê de 1 a 100 IDs únicos e retorna `{entries: [...]}` na ordem pedida; não retorna resultados parciais se alguma entrada faltar |
| `dice.roll(expression, payload, options)` | Rola e publica; suporta `repeat`, `label`, `visibility` e cena |
| `table.search(query, options)` | Busca documentos com acesso mínimo de leitura. As opções aceitam `kind` (`actor`, `item`, `journal`, `quest`, `quest_board`, `scene`, `compendium`) e `recent` (até 12 referências `{id, type}` com consulta vazia). Os resultados incluem `snippet` autorizado, `kind` e `actions`; as referências recentes são revalidadas a cada consulta. |
| `table.lobby(options)` / `table.updateLobby(payload, options)` | Lê/altera a sala de espera nativa |

`combat.stop` encerra o encontro e limpa os participantes, a iniciativa e o histórico de turnos e rodadas. Os atores e tokens da cena são preservados; adicione participantes novamente antes de iniciar outro encontro.

## Escrever sem perder mudanças

`actors.update` e as seis transições do combate (`nextTurn`, `previousTurn`, `nextRound`, `previousRound`, `start` e `stop`) leem a versão atual quando você não a envia. Envie a versão que você leu para saber se outra pessoa mudou o documento antes:

```javascript
const current = await api.actors.get("<uuid-do-ator>");
const requestId = crypto.randomUUID();
await api.actors.update(current.id, {
  name: "Ator renomeado",
  version: current.version
}, { requestId });
```

Métodos que escrevem geram um UUID `requestId` quando ele não é fornecido. Comandos que usam recibos nativos deduplicam tentativas com o mesmo ID; reutilize-o apenas ao repetir o mesmo comando lógico. Uma nova alteração exige novo ID. `version`/`expectedVersion` desatualizada ainda pode gerar `conflict`. Nem todo método é assim: a sala de espera e a exclusão de mensagens não usam recibo.

`options.signal` cancela uma chamada pendente, e `options.timeoutMs` dá um prazo a ela. Trate `error.code`, e não o
texto: os códigos estão em [Erros](#erros). Quando o servidor explica a recusa, a explicação vem em
`error.message`.

## Acompanhar as mudanças

`onChange(fn)` de uma área roda uma vez com o estado atual e de novo a cada mudança que altera o que este membro vê.

| Área | O que `fn` recebe |
| --- | --- |
| `actors`, `tokens`, `scenes`, `journals`, `objects` | O mesmo de `state()` (em `objects`, de `list()`), mais `tableId` e `sceneId` |
| `items`, `combat`, `cards`, `audio`, `compendiums`, `trade`, `clocks`, `clues`, `mindmaps` | `{module, state, tableId, sceneId}`, com o mesmo de `state()` em `state` |
| `travel` | O mesmo de `travel.read()` |

- Mudanças próximas podem chegar juntas. Compare com o que você já tem em vez de contar chamadas.
- Um jogador não é avisado de que algo que ele não pode ler foi criado, mudado ou apagado.
- Uma cópia do estado chega de novo depois de uma reconexão e quando a pessoa abre outra cena.
- `api.chat.onMessage` e `api.dice.onRoll` recebem mensagens e rolagens uma a uma.

## Iniciativa em lote

`combat.rollInitiativeBatch(payload, options)` rola expressões preparadas pelo
pacote, atualiza a iniciativa e publica resultados agrupados no chat atomicamente.
É exclusivo do mestre e usa a gramática nativa de dados; a preparação específica do
RPG permanece no pacote.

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

## Marcadores de morte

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

Para acompanhar, use `api.tokens.onChange`: cada token traz o `deathMarker` atual.

Um módulo age com a permissão de quem o executa no navegador; portanto, precisa estar ativo na mesa e rodando na página do mestre.

```javascript
await api.tokens.deathMarker.set([tokenId], { label: 'Destruído', scale: 0.5 });
api.tokens.onChange(({ tokens }) => {
  const dead = tokens.filter(token => token.deathMarker);
});
```

[example.wound-death](../examples/example.wound-death/main.js) é um módulo completo com uma regra própria. É somente código-fonte: nada o instala nem ativa.

## Paradas de movimento e transferência entre cenas

A SDK 1.0 inclui `blueprints.capabilities({})`, com eventos, tipos de nós e
limites nativos para o mestre da campanha. `movement:beforeEnter` é um evento de
região. Seu grafo aceita `event`, `stopMovement`, `condition`, `sequence`, `property`,
`compare`, `all`, `any`, `compareValue` e `eventContext`; não altera recursos nem espera.
Um `stopMovement` conectado para o centro do token imediatamente antes da primeira
borda de região retangular. A ordem segue segmentos, distância da interseção e IDs
estáveis de região. Alturas, filtros, regiões desativadas e automação pausada são respeitados.

A prévia do arraste e `tokens.move` confirmado usam a mesma parada. Somente o prefixo
aceito passa pela colisão, gravação, presença e exploração. Uma parede antes da parada
continua bloqueando. A confirmação interrompida inclui `stopped: true`. Tangência não
entra na região; um token já dentro pode sair. Regiões usam pixels da cena e trajetos
usam coordenadas nativas da grade, quadrada ou hexagonal. Esse evento é distinto dos
eventos comuns de presença posteriores ao movimento.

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

Somente o mestre transfere de 1 a 100 tokens controlados e desbloqueados. Todos devem
estar no andar selecionado pelo mestre na cena de origem, nas revisões indicadas.
`destinationLevelId` escolhe explicitamente um andar da cena de destino; `null`
escolhe seu piso base. Omitir esse campo opcional preserva o comportamento existente
entre cenas: o destino usa o andar selecionado pelo mestre naquela cena. Para viajar
entre andares de uma cena, informe o mesmo ID em `mapId` e `destinationSceneId`,
com outro `destinationLevelId`. Origem e destino no mesmo andar são recusados.

O primeiro token ancora o destino; os deslocamentos da formação são preservados em
coordenadas da grade entre cenas não relacionadas e em unidades físicas entre
mapas vinculados como andares. UUIDs, vínculos/snapshots de ator, condições e propriedade
permanecem. A elevação passa a ser o `bottom` do andar de destino, ou `0` no piso
base. Limites, paredes e células ocupadas no andar de destino são validados para o
grupo inteiro. Qualquer falha desfaz tokens e navegação. A viagem entre andares da
mesma cena preserva seu encontro, iniciativa e turno. Mapas vinculados como andares
do mesmo prédio também compartilham o encontro; a elevação usa `floor.bottom`.
Encontros conflitantes são recusados. A transferência entre cenas não relacionadas
é recusada se alguma delas tiver encontro ativo ou se um token selecionado ainda
estiver em qualquer um dos rastreadores; remova esses participantes explicitamente
antes.

`followUsers` contém IDs de usuário dos jogadores da campanha; `[]` não move
observadores. A cena e o andar de destino dos jogadores escolhidos são persistidos
na mesma transação; os demais jogadores e o mestre mantêm suas seleções de
visualização. Uma cena ou andar privado não recebe jogadores acompanhantes.
Presença de saída/entrada executa na transação; alterações conflitantes na saída
abortam em vez de serem sobrescritas. Repetir o mesmo `requestId` e payload retorna
o resultado original
`{sourceSceneId, sourceLevelId, destinationSceneId, destinationLevelId, transferredIds, versions}`
sem mover ou executar presença novamente, mesmo depois de o mestre trocar o andar
visualizado. IDs de andar são `null` para o piso base; payload diferente na repetição
conflita. Os campos explícitos de destino permitem atravessar cenas e andares nesta
operação; não relaxam o escopo normal de `sceneId`/`mapId`.

## Subgrafos parametrizados de blueprints

`blueprints.subgraphs.v1` acrescenta definições de template na versão 2 e o nó de
autoria `invoke`. O blueprint continua na versão 2. `saveTemplate` e `readTemplate`
mantêm as assinaturas; `version` do template salvo é sua revisão otimista, distinta
de `definition.version`.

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

Cada entrada aponta para destinos internos; cada saída aponta para fontes internas.
Uma porta tem `kind: 'execution' | 'data'`; portas de dados também exigem um `type`
nativo compatível. Parâmetros são `boolean`, `number` ou `text` e apontam para posições
escalares permitidas, sem mudar a topologia. Vínculos de recursos nativos continuam
sendo substituições explícitas de UUIDs tipados.
`api.blueprints.capabilities().subgraphs` informa formatos, tipos de dados e limites.

Conexões de execução indicam a porta de destino em `input` quando ela difere de
`'input'`. Saídas de dados têm exatamente uma fonte; entradas e saídas de execução
podem ter vários destinos/fontes. Vínculos da versão 2 não declaram `self`: os nós
nativos mantêm o destino Self implícito. Um parâmetro externo pode delegar
explicitamente ao parâmetro de uma chamada aninhada pelo caminho
`['nodes', index, 'parameters', parameterId]`.

O servidor valida o snapshot recebido e expande as chamadas antes de persistir.
Grafos salvos contêm nós nativos comuns e uma lista informativa `instances` com
evento, ID da invocação, ID/revisão do template e IDs dos nós materializados. A
identidade do template registra a origem; não concede autorização nem consulta a
biblioteca durante a execução. Atualizar ou remover o template não altera instâncias
existentes. Para usar outra revisão, leia-a explicitamente e salve uma nova invocação
com a revisão atual do objeto. O editor nativo edita o grafo expandido; não existe
fonte executável oculta que possa sobrescrever essas edições.

Templates de elementos inteiros na versão 1 continuam compatíveis. Subgrafos da
versão 2 são criados pela SDK e não aparecem no seletor nativo de templates de
elementos inteiros. Nomes autorais de variáveis e sinais mantêm o escopo nativo;
somente os IDs de nós e suas memórias de controle/continuação são isolados por chamada.

Limites: 32 invocações por blueprint, profundidade 8, 16 portas por direção e 256 KiB
por definição. A expansão respeita os limites nativos de 32 nós/64 conexões por grafo
e 128 nós por blueprint, contando chamadas e primitivas expandidas.
Recursão, inclusive chamada indireta ao mesmo template/revisão,
é recusada. Cada invocação tem IDs nativos independentes para contadores, execução
única e continuações adiadas. Paradas de movimento continuam aceitando somente as
primitivas puras já permitidas após a expansão.

`blueprints.nativeEvents.v1` acrescenta `scene:activate` e `token:configure` ao
catálogo de capacidades. Eles iniciam grafos nativos na transação e no recibo do
comando de origem; falhas desfazem o comando e repetições não executam os grafos de
novo. Configuração de token fornece o contexto existente de token/ator. O despacho
nativo permite até 32 invocações iniciais de elemento/contexto por comando e mantém os limites
normais de grafos. Esses gatilhos são distintos dos fatos confirmados de `api.events`.

## Map Builder, automações, biblioteca e permissões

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
| `scenes.exportUniversalVtt` | `{sceneId}`; JSON nativo de intercâmbio |
| `scenes.navigate` | `{mapId}`; `mapId: null` explícito volta a seguir a transmissão em contexto sem cena fixa |
| `scenes.activate` | `{mapId, playerIds?}`; exclusivo do mestre. Omita `playerIds` para ativar para todos e remover destinos individuais. Um array não vazio de IDs de usuários jogadores da campanha, sem duplicatas, muda somente esses destinos. O estado de mapas do mestre inclui `players: [{id, name, color, sceneId}]`; os demais papéis não recebem essa lista. |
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
subpastas. Revisões de pastas em lote são strings opacas. Uma revisão
enviada nunca é trocada por outra. Atualizações do Builder também conferem
a cena gerada com a cena autoritativa da montagem. Ensaios mantêm o rollback nativo.

Gerar e atualizar cenas, exportar UVTT e ensaiar automações não têm prazo no cliente, a menos que
`options.timeoutMs` dê um.

## Mercadores e baús

`api.trade` fornece os [mercadores](merchants.md) e os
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

Os mercadores e baús em um mapa são os `stockPins` de `objects.list()`: `{id, kind, stockId, x, y, size,
label, image}`, com `size` em células da grade, `look` (`closed`, `open` ou `empty`) em um baú, e para o
mestre também `version`, `open`, `shown` e `covered`. O mestre os altera com `objects.update({area: "stockPins", action, data})`: `create`
recebe `{stockId, x, y, size?}`, `update` recebe `{id, version}` com qualquer um de `x`, `y` e
`size`, e `delete` recebe `{id, version}`. Para jogadores, `state()`, `goods` e todas as
trocas deixam de fora um estoque com lugar que eles não veem.

## Relógios de progresso

`api.clocks` fornece os mesmos registros persistentes na mesa e no gestor
de campanha. `state({sceneId})` retorna os relógios da campanha e daquela cena
autorizada, filtrados pela participação atual. Espectadores leem os relógios públicos.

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

`scopeSceneId: null` salva o escopo da campanha; um UUID de cena salva o escopo
da cena. O `sceneId`/`mapId` da requisição é o contexto de visualização e nunca
move o relógio. Um método preso a uma cena rejeita outro `scopeSceneId` não nulo.
Alterações de relógios existentes exigem a versão salva; conflitos exigem revisar
o estado atualizado. Consulte [o guia de relógios](clocks.md) para
visibilidade, fixação e sincronização.

## Descoberta de pistas

`api.clues` compartilha as descobertas persistentes entre a mesa e o gestor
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
visualização, como nos relógios. O nó `clueControl` do MapBuilder delega somente o efeito
configurado e não concede alterações diretas aos jogadores. Ensaios desfazem
suas alterações e notificações. Veja [pistas](clues.md) para uso e ações do nó.

## Mapas mentais colaborativos e vínculos tipados

`api.mindmaps` lê grafos compartilhados pelas permissões atuais de cada
pessoa. Não usa a cena atual implicitamente: `state({})` lista todos os mapas
acessíveis; `state({sceneId})` seleciona mapas de campanha e daquela cena.
Um método preso a uma cena mantém esse contexto.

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
a versão esperada do rascunho.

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

## Vínculos de recursos nos diários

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

A busca não muda a presença ou navegação na mesa. Veja
[Diários e referências](journals.md) para edição, acesso e cópias portáteis.

## Capítulos e páginas dos diários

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

## Pré-requisitos, histórico e lixeira dos diários

| Método de `api.journals` | Payload |
| --- | --- |
| `setPrerequisites` | `{journal_id, version, prerequisites: [questId, ...]}`; exclusivo do mestre, missões da mesma campanha, rejeita ciclos |
| `restoreRevision` | `{journal_id, revision_id, version}`; `version` é a atual do diário |
| `restoreDeleted` / `purgeDeleted` | `{revision_id}`; ID da entrada na lixeira, e não o antigo UUID do diário |

A lista de versões e a comparação ficam no [gerenciamento da campanha](campaign-management.md#ferramentas-de-preparação);
a API de módulos não as lê. Uma restauração confere de novo o acesso, os pré-requisitos e os anexos, e uma falha
preserva o diário e a lixeira.

## Operações do sistema

`api.system.call(name, data, options)` executa uma operação que o sistema da campanha oferece no servidor, e
`await api.system.state()` lista as que existem. O nome e os dados não escolhem outro sistema. Só sistemas que vêm com o
VTT têm operações no servidor; um sistema instalado como pacote faz o trabalho dele no navegador, com `api.sheet`,
`api.database` e os outros métodos desta página.

O PDF System oferece:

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

## Arquivos

Os métodos abaixo recebem um `File` ou `Blob` em `payload.file` e respondem o que criaram, com o `id`.
Os que baixam devolvem `{blob, name, contentType, size}`.

| Método | Payload adicional |
| --- | --- |
| `scenes.upload` | `{name, settings?, activate?}` |
| `scenes.importUniversalVtt` | `{name, folderId?, builderEditable?}`; use `options.requestId` ao repetir a importação |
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

## Apresentações temporárias de documentos

`api.table.present({kind: 'actor' | 'item' | 'clock' | 'clue' | 'mindmap', id, tokenId?, targets?}, options)`
exige mestre e UUID de operação. `tokenId` seleciona a cópia do token do personagem;
`targets: null` envia aos jogadores, enquanto uma lista explícita de IDs exige
apresentações direcionadas. Uma repetição reutiliza seu UUID e não pode alterar os
destinatários.

`api.table.presentation(ticket)` retorna `{kind, view, tokenId, expiresIn}`. Tickets duram 90 segundos; leituras verificam novamente
participação, autoridade do emissor, disponibilidade do documento e variante ativa
do sistema. A projeção define `canEdit: false`, omite permissões e limita o acesso
às imagens do personagem ao ticket. Não altera permissões nem versões. Um módulo
vê uma ficha apresentada com `canEdit: false`, lê só o documento apresentado e não
acrescenta botões a ela. O contexto de token apresentado pode
omitir a geometria da cena, permitindo mostrar sua ficha sem expor uma cena privada.
As rotas existentes de apresentação de diários e regras de público das páginas
permanecem em vigor.

## Acesso por jogador a relógios, pistas e mapas mentais

`api.ownership` aceita também os tipos `clocks`, `clues` e `mindmaps`.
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

## Erros

| Código | Significado |
| --- | --- |
| `not_found` | Recurso ausente ou indisponível nesse contexto |
| `permission_denied` | Usuário sem permissão para a ação |
| `invalid_data` | Falha de validação de payload/schema/caminho/valor |
| `conflict` | Conflito de revisão de entidade, armazenamento, dados ao vivo ou ativação, ou nome já em uso |
| `limit` | Mais do que a [API de módulos](module-api.md#limites) ou o servidor aceita |
| `unavailable` | Operação que não existe aqui, versão incompatível ou falha do serviço |
| `cancelled` | Cancelamento de operação pelo chamador |
| `stale_context` | O módulo foi desligado, ou a cena ou a ativação deixou de valer |

## Vínculos de andar entre mapas

`api.scenes.setFloor(payload, {requestId?, signal?})` configura um mapa existente:
`{mapId, parentId, expectedVersion, expectedParentVersion?, floor}`. `floor` é
`{bottom, top, offsetX?: 0, offsetY?: 0}`; valores finitos ficam em ±1.000.000,
`bottom < top` e intervalos explícitos não podem se sobrepor. Uma base aceita até
64 mapas de andar diretamente vinculados. Um andar não pode ser também uma base.
Deslocamentos usam pixels da imagem base; alturas usam as unidades físicas
configuradas. Grade, objetos, imagem e posição dos tokens permanecem.
`floor: null` remove apenas o vínculo físico, mantendo o mapa como submapa comum.
Retorno: `{map, floorChanged: true}`. Operações são exclusivas do mestre e seguras
para repetição; conflitos exigem releitura, sem substituir versões silenciosamente.

Projeções de cena do mestre incluem `floor` (objeto vazio nos mapas comuns) e
`parentId`; outros papéis não recebem esses metadados privados. Permissões e
ativação da cena continuam obrigatórias. Um prédio compartilha um encontro;
conflitos entre encontros e vínculos que deixariam combatentes fora dele são
recusados. Transferências entre andares ajustam a formação pela escala física e
usam a altura inferior do destino. As coordenadas de chegada continuam explícitas.

A criação aceita `layer: {parentId, floor, expectedParentVersion?}` opcional:
JSON em mapas vazios/projetos Builder; JSON serializado no campo multipart
`layer` em upload e Universal VTT. O destino é validado e confirmado na mesma
transação da criação. Builder/UVTT herdam unidades de medida da base, mantendo
imagem e grade próprias. Os payloads de submapas comuns continuam compatíveis.

`api.scenes.convertLevels({mapId, expectedVersion}, {requestId?, signal?})` executa
a conversão explícita, retornando `{mapId, version, levels: true, layers: true,
convertedLevels: [{levelId, mapId}]}`. A interface usa uma confirmação antes de
substituir os registros antigos. Preserva identidades, ambiente, permissões e
imagens, redirecionando apenas quem está vendo o andar. Não é uma migração de
dados automática. Superfícies convertidas participam da visão espacial dos mapas
vinculados. Uma família com níveis legados ainda não convertidos mantém o
comportamento espacial legado até sua conversão explícita.

`api.scenes.createStairs(payload, {requestId?, signal?})` é exclusiva do mestre e
cria duas regiões de presença numa única transação:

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

Coordenadas usam pixels locais de cada mapa. Ambos precisam pertencer ao mesmo
prédio, usar unidades físicas compatíveis e comportar a região dentro dos limites.
O retorno é `{source, destination, mapVersions, floorTransitions: true}`; cada
região inclui `sceneId`. Repetir recibo e payload não duplica regiões. Revisão
desatualizada de qualquer mapa recusa o par inteiro.

Zonas retangulares de presença existentes aceitam
`region.transition: {destinationSceneId, destinationRegionId, followController}`
na atualização normal; `null` remove o vínculo. `enabled` controla a zona.
Vínculos têm direção: retornar exige um vínculo no destino. O movimento validado
de um token controlado para na primeira entrada de escada e transfere aquele
token atomicamente, preservando o encontro compartilhado. O destino precisa estar
acessível e habilitado e aceitar filtros, altura, limites, paredes e ocupação.
O acompanhamento muda somente o destino persistente do jogador que moveu o token.
Registros de chegada impedem retorno imediato até o token sair e entrar novamente.

A resposta do movimento inclui o `mapId` projetado e, quando há travessia,
`floorTransition: {sourceSceneId, destinationSceneId, sourceLevelId: null,
destinationLevelId: null, transferredIds, versions, followedController}`. O cliente
não deve aplicar `tokens` do destino ao tabuleiro antigo. Repetir o recibo original
continua seguro após a troca de mapa. Isso não dá ao jogador acesso ao comando de
transferência explícita reservado ao mestre.

Em mapas relacionados sem níveis legados, `visibility.query` também aceita um
alvo autorizado no mesmo prédio. Geometria XY considera escala física e alinhamento
em pixels da base; Z usa a unidade física comum. Cada fronteira intermediária
precisa admitir o raio por uma superfície habilitada; andares privados ou com
unidade incompatível o bloqueiam. Neblina, paredes e alcance de ambos os mapas
continuam valendo. Tokens projetados incluem `originSceneId`, `crossLevel: true`
e `canControl: false`, com coordenadas e tamanho no mapa observado.
`crossLevelRaster` fornece um PNG autenticado vinculado à revisão, compondo mapas
inferiores visíveis nesse mesmo referencial. Pisos próximos sólidos escondem
imagens profundas, aberturas podem revelá-las e URLs antigas falham após mudanças
relevantes. URLs originais e configurações privadas dos andares não são enviadas
ao jogador.

## Andares da cena

Esta API de compatibilidade atende conteúdo legado não convertido. Novos andares
nativos são mapas comuns configurados pelo contrato de vínculos acima.

`api.scenes.levels` oferece `state`/`list`, `create`, `update`, `remove`, `select`
e `assign`. Esses métodos usam `(payload, {requestId?, signal?})`; reutilize um ID
somente para repetir o mesmo comando. Retornam `{sceneId, version, selected, levels}`.
`levels` contém entradas autorizadas `{id, name, bottom, top, visibility, version}`;
`selected` é um ID ou `null` para o andar base implícito. A `version` externa é
**a revisão da cena**; cada entrada tem sua própria revisão. `list` e `state`
são leituras GET autenticadas, inclusive para streamers.

| Método | Payload além de `sceneId` |
| --- | --- |
| `create` | `{expectedVersion: sceneVersion, name, bottom, top, visibility?: 'gm'}` |
| `update` | `{levelId, expectedVersion: levelVersion, name?, bottom?, top?, visibility?}` |
| `select` | `{levelId}`; `null` volta ao andar base |
| `assign` | `{levelId, objects?: [{id, expectedVersion}], tokens?: [{id, expectedVersion}]}` |
| `remove` | `{levelId, expectedVersion: levelVersion, destinationId, discardState?: false}` |

Somente mestres criam, editam, atribuem ou removem andares. Jogadores podem selecionar
andares publicados (`visibility: 'players'`); andares privados e seus nomes são
excluídos pelo servidor. Streamers leem projeções e não alteram a seleção persistida.
A seleção pertence ao participante e à cena, sobrevive à reconexão e não move tokens
nem concede acesso à cena. Criar ou editar um andar atualiza a revisão da cena.
Após conflito, releia o estado; não substitua silenciosamente a revisão esperada.

Uma cena aceita 32 andares explícitos com intervalos finitos `[bottom, top)` sem
sobreposição, entre ±1.000.000, nas mesmas unidades de elevação dos tokens e paredes.
Compartilham coordenadas XY, dimensões e grade. O vínculo com um andar é explícito;
mudar a elevação do token não o transfere automaticamente. A atribuição processa
até 128 referências de objetos/tokens atomicamente, preserva IDs, posiciona tokens
na elevação inferior do destino (zero na base) e estabelece ocupação inicial sem
reexecutar automações de entrada/saída. Tochas compostas devem levar todos os filhos.

Cada andar tem iluminação, neblina manual, desenhos e células de exploração próprios.
Comandos espaciais nativos usam o andar selecionado; projeções de objetos/tokens
incluem `levelId`. Paredes, visão, movimento, áudio espacial, cartas na cena e
entrega de ponteiros usam esse andar. O servidor filtra objetos e assets protegidos
antes do envio. O raster original pertence somente à base; use imagens comuns nos
andares superiores como sua arte. Andares permanecem opacos por padrão; superfícies
autorizadas podem abrir visão entre eles conforme o contrato abaixo. Objetos
gráficos atravessando vários andares e câmera 3D livre não são implementados. Outros documentos da cena/campanha mantêm seus escopos e permissões.

A remoção exige a confirmação compartilhada e um destino explícito (`null` significa
base). Objetos, tokens e cartas preservam suas identidades. Neblina, iluminação,
desenhos ou exploração não vazios também exigem `discardState: true`; confirme essa
perda antes. Arquivos de campanha preservam andares, geometria e ambiente e remapeiam
referências ao copiar; seleções pessoais de visualização não são conteúdo da campanha.
UVTT exporta somente o andar selecionado e informa a omissão dos demais; use um
arquivo de campanha para transferência completa. A detecção automática de paredes
no raster continua operando no andar base.

Cenas antigas permanecem no andar base implícito, sem conversão de conteúdo.
A migração normal do host acrescenta vínculos anuláveis e tabelas de andares vazias;
não move objetos existentes. A troca invalida camadas, tokens, cartas, combate,
áudio espacial e visualizações de módulos após o commit. Recarregar obtém o estado
atual filtrado para o destinatário.

## Superfícies e visão entre andares

As flags `scenes.surfaces.v1` e `visibility.volumes.v1` acrescentam geometria genérica
à SDK 1.0. O mestre usa `api.objects.update({area: 'surfaces', action, data})` na cena
e no andar selecionados. `create` recebe a definição abaixo; `update` e `delete`
exigem `id` e `expectedVersion`. `api.objects.list()` inclui `surfaces` para o mestre.

```javascript
const result = await api.objects.update({area: 'surfaces', action: 'create', data: {
  kind: 'floor', polygon: [[0, 0], [1000, 0], [1000, 1000], [0, 1000]],
  bottom: 3, top: 3.2, openings: [[[200, 200], [400, 200], [400, 400], [200, 400]]],
  channels: {vision: 'block', light: 'block', sound: 'pass', movement: 'block'}, enabled: true
}});
const sight = await api.visibility.query({observerId, targetId, channel: 'vision'});
```

`kind` é `floor` ou `ceiling`. Polígonos são convexos, simples e têm até 64 vértices;
as até 16 aberturas têm até 32 vértices cada, ficam estritamente dentro da superfície
e não se sobrepõem. `bottom <= top` admite um plano sem espessura. São até 128
superfícies por cena; canais omitidos usam `block`, e `enabled` usa `true`.
Para atravessar a fronteira de um andar, uma superfície `floor` desse andar deve
abranger sua cota inferior e autorizar a passagem pela abertura ou pelo canal.
Uma imagem transparente sozinha nunca autoriza visão.

`tokens.configure({tokenIds: [id], expectedVersion, values: {bodyHeight, observerHeight}})` define
altura do corpo e dos olhos acima de `elevation`, nas unidades verticais existentes.
Ambas têm padrão zero, e `0 <= observerHeight <= bodyHeight`. A associação ao andar
continua explícita. A consulta exige observador controlado no andar selecionado e
alvo autorizado; não aceita coordenadas arbitrárias como sondas. Token oculto,
andar privado e ID inexistente devolvem o mesmo `not_found` ao leitor sem acesso.

O resultado inclui `visible`, `blocked`, `distance`, `unit`, `samples`,
`visibleSamples`, `obstruction` e `algorithm: 'volume-samples-v1'`. São cinco pontos
na área do alvo, em um plano para altura zero ou três planos para altura positiva
(15 raios). Distância usa a grade convertida por `measureValue`; `obstruction`
é a fração de amostras bloqueadas, sem significado de regra de RPG. Paredes,
superfícies, aberturas, alcance e visibilidade autorizada participam da consulta.
Também é possível consultar `light`, `sound` ou `movement`; esses fatos não alteram
automaticamente a iluminação, o áudio ou a movimentação nativos.

A projeção do tabuleiro inclui tokens visíveis de outros andares públicos com
`crossLevel: true` e `canControl: false`; editar exige selecionar seu andar.
Quando a visibilidade por amostras autoriza uma entidade, seu token inteiro é
desenhado; não há recorte parcial do sprite pela névoa ou geometria do andar alvo. São
até 32 observadores, 256 candidatos e 500.000 testes de obstáculos por leitura.
A imagem do mapa base vista por aberturas chega somente como PNG recortado no
servidor, com até 512 pixels por dimensão e RGB oculto zerado. O cliente não recebe
a URL original desse mapa. O recorte usa células conservadoras e orçamento limitado;
regiões estreitas podem permanecer ocultas. Mapas comuns relacionados também
compõem a imagem de mapas inferiores como descrito acima; imagens posicionadas
e efeitos ficam isolados. A geometria do prédio é limitada a 2.048 objetos;
a amostragem do raster usa no máximo quatro observadores. Não há exploração permanente nova através das
aberturas: névoa e exploração existentes dos dois andares continuam sendo respeitadas.
