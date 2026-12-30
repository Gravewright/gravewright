# API de módulos por área: proposta para análise

Escrito em 2026-12-29 sobre o VTT 0.5.2. **Nada disto existe ainda.** Nomes, limites e etapas podem mudar.

A ideia: cada parte da mesa é um objeto. `api.sheet` é a ficha, `api.chat` é o chat, `api.combat` é o combate.
São **26 áreas**, com os **mesmos comandos gerais** em todas e alguns **comandos específicos** em cada uma.

## Índice

1. [Como funciona](#1-como-funciona)
2. [As 26 áreas](#2-as-26-áreas)
3. [Comandos gerais](#3-comandos-gerais)
4. [Onde cada comando geral vale](#4-onde-cada-comando-geral-vale)
5. [Comandos específicos: Mesa](#5-comandos-específicos-mesa)
6. [Comandos específicos: Jogo](#6-comandos-específicos-jogo)
7. [Comandos específicos: Mapa](#7-comandos-específicos-mapa)
8. [Comandos específicos: Conteúdo](#8-comandos-específicos-conteúdo)
9. [Comandos específicos: Ferramentas](#9-comandos-específicos-ferramentas)
10. [Telas próprias: `api.screen`](#10-telas-próprias-apiscreen)
11. [Ao vivo: `api.live`](#11-ao-vivo-apilive)
12. [Apoio](#12-apoio)
13. [Usar outro módulo](#13-usar-outro-módulo)
14. [Permissões](#14-permissões)
15. [Erros e limites](#15-erros-e-limites)
16. [Exemplo: Modo Teatro](#16-exemplo-modo-teatro)
17. [Pacotes que já existem](#17-pacotes-que-já-existem)
18. [Etapas](#18-etapas)
19. [Decisões para você](#19-decisões-para-você)

## 1. Como funciona

Um módulo é uma função que recebe `api`:

```js
export default {
  setup(api) {
    api.sheet.addButton('Falar', ({ actor }) => falar(actor));
    api.chat.command('teatro', abrirTeatro);
    api.toolbar.addButton({ label: 'Teatro', icon: 'game-icons/lorc/drama-masks', run: abrirTeatro });
  },
};
```

- **Não há lista de superfícies para decorar.** Só o nome da área e o comando.
- **Não há limpeza.** Ao desativar o módulo, o VTT tira tudo o que ele pôs.
- **Um módulo com erro não derruba os outros**, a não ser os que o exigem. Hoje derruba todos: se um falha ao iniciar, os demais da mesa param junto.
- **Tudo que é acrescentado pode ser mudado ou tirado depois:**

```js
const botao = api.chat.addButton('Rever', rever);
botao.update({ label: 'Rever tudo', disabled: true });
botao.remove();
```

### Dois níveis de liberdade

| Nível | Exemplo | Quando o VTT muda de visual |
| --- | --- | --- |
| **Comandos prontos** | `addButton`, `addSection`, `addTab` | Continuam funcionando |
| **HTML livre** | `root` | O módulo pode precisar de ajuste |

## 2. As 26 áreas

"Já existe" quer dizer que o objeto está na API de hoje, mas só mexe nos **dados**. Ele ganharia a parte visual, sem mudar o que já faz.

| # | Área | Objeto | Situação | Etapa |
| --- | --- | --- | --- | --- |
| | **Mesa** | | | |
| 1 | Barra do topo | `api.toolbar` | novo | 1 |
| 2 | Barra de baixo e Painéis | `api.dock` | novo | 2 |
| 3 | Busca (Ctrl+K) | `api.search` | novo | 3 |
| 4 | Configurações | `api.settings` | novo | 2 |
| 5 | Jogadores | `api.players` | novo | 3 |
| | **Jogo** | | | |
| 6 | Fichas | `api.sheet` | novo | 1 |
| 7 | Chat | `api.chat` | já existe | 1 |
| 8 | Dados | `api.dice` | já existe | 2 |
| 9 | Combate | `api.combat` | já existe | 2 |
| | **Mapa** | | | |
| 10 | Mapa aberto | `api.map` | novo | 1 |
| 11 | Tokens | `api.tokens` | já existe | 1 |
| 12 | Lista de cenas | `api.scenes` | hoje se chama `api.maps` | 2 |
| 13 | Viagem | `api.travel` | hoje fica em `api.maps` | 3 |
| 14 | Paredes, luzes, efeitos e imagens | `api.objects` | hoje fica em `api.maps` | 3 |
| 15 | Map Builder | `api.mapBuilder` | já existe | 3 |
| | **Conteúdo** | | | |
| 16 | Lista de atores | `api.actors` | já existe | 3 |
| 17 | Lista de itens | `api.items` | já existe | 3 |
| 18 | Diário e missões | `api.journals` | já existe | 2 |
| 19 | Compêndios | `api.compendiums` | já existe | 3 |
| 20 | Biblioteca de arquivos | `api.library` | já existe | 3 |
| | **Ferramentas** | | | |
| 21 | Som | `api.audio` | já existe | 2 |
| 22 | Cartas | `api.cards` | já existe | 3 |
| 23 | Mercadores e tesouro | `api.trade` | já existe | 3 |
| 24 | Relógios | `api.clocks` | já existe | 3 |
| 25 | Pistas | `api.clues` | já existe | 3 |
| 26 | Mapas mentais | `api.mindmaps` | já existe | 3 |

`api.maps` continua funcionando para os pacotes atuais. O nome `api.scenes` evita confundir a **lista de cenas** com o **mapa aberto**.

Fora das áreas existem duas peças que servem a qualquer módulo: `api.screen`, para telas próprias, e `api.live`, para o que todos veem na hora.

Um módulo também pode usar outro, com `api.use`.

## 3. Comandos gerais

Aprendeu em uma área, sabe usar nas outras.

| Comando | O que faz |
| --- | --- |
| `onOpen(fn)` | Chama `fn` quando a área abre. Se já estiver aberta, chama na hora |
| `onClose(fn)` | Chama quando fecha |
| `onChange(fn)` | Chama quando os dados daquela área mudam |
| `open(id)` | Abre a área, ou um documento dela |
| `addButton(...)` | Põe um botão |
| `addMenu(...)` | Põe uma opção no menu do botão direito |
| `addSection(...)` | Põe um bloco seu ali dentro |
| `replace(...)` | Troca o conteúdo pelo seu |
| `root` | O HTML da área |

### Área inteira ou só uma janela

Algumas áreas têm várias janelas abertas ao mesmo tempo, como fichas. O comando vale para onde foi chamado:

```js
api.sheet.addButton('Falar', falar);        // em todas as fichas, agora e depois

api.sheet.onOpen(sheet => {
  if (sheet.actor.name === 'Arin') sheet.addButton('Segredo', contar);   // só nesta
});
```

`root` segue a mesma regra: `api.chat.root` é o chat, que é um só; `sheet.root` é aquela ficha.

### `addButton` e `addMenu`

Forma curta e forma completa:

```js
api.chat.addButton('Rever', rever);

api.tokens.addMenu({
  label: 'Falar',
  icon: 'game-icons/delapouite/chat-bubble',
  run: ({ token }) => falar(token),
  for: 'gm',
  when: ({ token }) => !token.hidden,
  key: 'Shift+F',
});
```

| Campo | O que faz |
| --- | --- |
| `label` | Texto. Obrigatório |
| `run` | O que acontece no clique. Obrigatório |
| `icon` | Ícone do catálogo do VTT ou SVG do pacote |
| `for` | `gm`, `player` ou `everyone`. Padrão: `gm` |
| `when` | Decide se aparece naquele item. Resposta imediata, sem consultar o servidor |
| `key` | Atalho sugerido. O usuário pode trocar em Configurações → Atalhos |
| `active` | Mostra o botão como ligado |
| `badge` | Número pequeno sobre o ícone |
| `danger` | Estilo de ação destrutiva |

`run` e `when` recebem o que foi clicado:

| Área | Recebe |
| --- | --- |
| `sheet` | `{ sheet, actor, token, item }` |
| `chat`, `dice` | `{ message, roll }` |
| `combat` | `{ participant, combat }` |
| `tokens` | `{ token, tokens }`: o clicado e todos os selecionados |
| `map` | `{ point, scene }` |
| `scenes`, `actors`, `items`, `journals`, `library` | O documento clicado, por exemplo `{ actor }` |
| `players` | `{ player }` |
| Outras | O item clicado, com o nome da área no singular |

- Se a tecla sugerida já tiver dono, o comando fica sem atalho até o usuário escolher.
- O espectador não vê botões nem menus de módulos.

### `addSection`

```js
api.combat.addSection(root => desenharClima(root), { title: 'Clima', position: 'top' });
```

Opções: `title`, `position` (`top` ou `bottom`) e `for`. A função recebe o elemento onde desenhar.

### `replace`

```js
api.sheet.replace('character', (root, sheet) => minhaFicha(root, sheet));
```

- Esconde o conteúdo original e entrega o espaço todo.
- A barra da janela, com redefinir, destacar, minimizar e fechar, continua sendo a do VTT.
- Se dois módulos trocarem a mesma área, o mestre escolhe qual vale, como já é hoje.
- Vale em 8 áreas: fichas, chat, dados, combate, cenas, atores, itens e diário. Nas barras e no mapa **não vale**, para um módulo não tirar os controles do mestre.

### `root`

Acesso livre ao HTML: mudar textos, esconder partes, trocar cores, ouvir cliques.

- O VTT redesenha partes da tela. Uma mudança feita uma vez pode sumir, então o lugar certo é dentro de `onOpen` ou `onChange`.
- O módulo não pode depender de um nome de classe durar para sempre.
- `root` só mexe na tela de quem está usando. Para mudar para todos, use os dados da área ou `api.live`.

## 4. Onde cada comando geral vale

✓ vale · – não vale. `onClose` acompanha `onOpen`.

| Área | `onOpen` | `onChange` | `open` | `addButton` | `addMenu` | `addSection` | `replace` | `root` |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `toolbar` | – | ✓ | – | ✓ | – | – | – | ✓ |
| `dock` | – | – | – | ✓ | – | – | – | ✓ |
| `search` | ✓ | – | ✓ | ✓ | – | – | – | ✓ |
| `settings` | ✓ | ✓ | ✓ | – | – | ✓ | – | ✓ |
| `players` | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | – | ✓ |
| `sheet` | ✓ | ✓ | ✓ | ✓ | – | ✓ | ✓ | ✓ |
| `chat` | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `dice` | – | – | – | ✓ | ✓ | ✓ | ✓ | ✓ |
| `combat` | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `map` | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | – | ✓ |
| `tokens` | – | ✓ | – | ✓ | ✓ | ✓ | – | – |
| `scenes` | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `travel` | ✓ | ✓ | ✓ | ✓ | – | ✓ | – | ✓ |
| `objects` | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | – | ✓ |
| `mapBuilder` | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | – | ✓ |
| `actors`, `items`, `journals` | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `compendiums`, `library` | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | – | ✓ |
| `audio`, `cards`, `trade`, `clocks`, `clues`, `mindmaps` | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | – | ✓ |

Casos especiais:

- **`tokens` não tem `root`**, porque o token é desenhado na imagem do mapa e não é HTML. Para pôr algo nele, use `api.tokens.attach`.
- **`map.onOpen`** acontece a cada troca de cena, e **`map.onChange`** a cada zoom ou movimento do mapa.
- **`map.root`** é uma camada transparente sobre o mapa, não a imagem dele.
- **`dice`** é o resultado mostrado no chat. Para saber de uma rolagem, use `onRoll`.
- Chamar um comando onde ele não vale dá um erro claro, com o nome da área.

## 5. Comandos específicos: Mesa

Nas seções 5 a 9, **Novo** é o que esta proposta acrescenta e **Já existe** é o que funciona hoje.

### `api.toolbar`: barra do topo

```js
api.toolbar.addButton({
  label: 'Teatro', icon: 'game-icons/lorc/drama-masks',
  tools: [
    { label: 'Fala',   icon: 'game-icons/delapouite/chat-bubble', run: novaFala },
    { label: 'Limpar', icon: 'comigo/Eraser', run: limpar },
  ],
});
```

| Novo | O que faz |
| --- | --- |
| `tools` em `addButton` | Troca as ferramentas da barra de baixo, como Iluminação faz |
| `tool` | Ferramenta em uso |
| `select(tool)` | Escolhe uma ferramenta |

- O botão entra depois de Iluminação. Em tela pequena, vai para o menu **Mais**, que já existe.
- **Só o mestre tem essa barra.** Para jogadores, use `api.dock`.
- F1 a F8 já são da barra e não são dadas a módulos.

### `api.dock`: barra de baixo e Painéis

| Novo | O que faz |
| --- | --- |
| `pinned` em `addButton` | Sugere aparecer direto na barra. Sem isso, entra em **Painéis** |

O usuário continua podendo esconder ou fixar cada botão.

### `api.search`: busca

| Novo | O que faz |
| --- | --- |
| `query(texto)` | Procura nos documentos que o usuário pode ler |
| `addCommand({ label, run })` | Ação que aparece ao digitar |
| `addSource(fn)` | Acrescenta resultados do módulo |

### `api.settings`: configurações

```js
const config = api.settings.addFields({
  table:    [{ id: 'velocidade', type: 'range', label: 'Velocidade', min: 0, max: 100, default: 40 }],
  personal: [{ id: 'animar', type: 'toggle', label: 'Animar', default: true }],
});
config.get('velocidade');
config.onChange(aplicar);
```

| Novo | O que faz |
| --- | --- |
| `addFields({ table, personal })` | O VTT monta o formulário e guarda os valores |

`table` vale para todos e só o mestre muda; os jogadores **podem ler**, então não serve para segredo. `personal` é de cada um.

### `api.players`: jogadores

| Novo | O que faz |
| --- | --- |
| `list()` | Membros da mesa, papel e quem está conectado |
| `onJoin(fn)`, `onLeave(fn)` | Alguém entrou ou saiu |

## 6. Comandos específicos: Jogo

### `api.sheet`: fichas

Serve para fichas de personagem, token e item.

```js
api.sheet.onOpen(sheet => {
  sheet.addTab('Diário', root => desenhar(root, sheet.data));
}, { types: ['character'] });
```

| Novo | O que faz |
| --- | --- |
| `sheet.kind` | `actor`, `token` ou `item` |
| `sheet.actor`, `sheet.token`, `sheet.item` | De quem é a ficha |
| `sheet.data` | Os dados da ficha |
| `sheet.canEdit` | Se o usuário pode editar |
| `sheet.save(mudancas)` | Salva só o que mudou |
| `sheet.addTab(nome, fn)` | Acrescenta uma aba |
| `sheet.beforeClose(fn)` | Termina de salvar antes de fechar |
| `{ types }` | Limita a certos tipos de ator ou item |

- **Os dados têm o formato do sistema.** Um módulo que lê `data` de uma ficha do DnD precisa conhecer o DnD.
- **A ficha é do pacote do sistema.** `addButton`, `addTab` e `addSection` ficam em volta dela. Dentro do desenho dela, só por `root`.
- Se alguém salvou antes, `save` avisa com `conflict` e a ficha é relida. Nada é sobrescrito em silêncio.

### `api.chat`: chat

```js
api.chat.onMessage(msg => {
  if (msg.roll) msg.addButton('Rever', () => rever(msg.roll));
});
api.chat.command('teatro', ({ text }) => abrirTeatro(text));
api.chat.addCard({ title: 'Arin', text: 'Fujam!', buttons: [{ label: 'Rever', run: rever }] });
```

| Novo | O que faz |
| --- | --- |
| `onMessage(fn)` | Cada mensagem, inclusive as que já estão na tela |
| `msg.text`, `msg.author`, `msg.roll`, `msg.root` | O conteúdo da mensagem |
| `command(nome, fn)` | Cria `/nome` |
| `addCard({ title, text, image, buttons, audience })` | Publica um cartão |
| `send('texto')` | Forma curta do `send` atual |

Já existe: `history`, `send`, `remove`, `clear`.

- O comando roda no navegador de quem digitou e não vira mensagem. `/w`, `/gm` e `/me` não podem ser substituídos.
- O cartão guarda também um texto simples. Com o módulo desativado, a mensagem continua legível.

### `api.dice`: dados

| Novo | O que faz |
| --- | --- |
| `onRoll(fn)` | Cada rolagem que o usuário pode ver, com o resultado |

Já existe: `roll`.

### `api.combat`: combate

| Novo | O que faz |
| --- | --- |
| `onStart(fn)`, `onEnd(fn)` | Combate começou ou acabou |
| `onTurn(fn)` | Mudou de quem é a vez |
| `onRound(fn)` | Mudou a rodada |
| `current` | Participante da vez |

Já existe: `start`, `stop`, `nextTurn`, `previousTurn`, `setTurn`, `nextRound`, `previousRound`, `add`, `remove`, `configure`, `toggle`, `moveUp`, `moveDown`, `setInitiative`, `rollInitiative`, `rollInitiativeBatch`.

## 7. Comandos específicos: Mapa

### `api.map`: mapa aberto

```js
const ponto = await api.map.pick('point');
if (ponto) api.map.attach(ponto, balao);
```

| Novo | O que faz |
| --- | --- |
| `pick('point')`, `pick('token')` | Pede ao usuário para clicar. Esc cancela e devolve `null` |
| `pick('area', { shape, radius })` | Pede uma área: círculo, cone, linha ou quadrado. Etapa 2 |
| `attach(ponto, elemento, opcoes)` | Prende um elemento ao ponto |
| `focus(ponto)` | Leva a tela até ali |
| `scene` | Cena aberta: tamanho, grade e unidade |
| `toScreen(ponto)`, `toMap(ponto)` | Converte posições |

Opções de `attach`:

| Opção | O que faz |
| --- | --- |
| `side` | `top`, `bottom`, `left`, `right` ou `center`. Se não couber, troca de lado |
| `offset` | Distância em pixels |
| `scale` | `screen` mantém o tamanho; `map` cresce com o zoom. Padrão: `screen` |
| `clickable` | Recebe cliques. Padrão: não, para não atrapalhar o mapa |

`addMenu` cria um menu novo no ponto vazio do mapa e não pode atrapalhar os usos atuais do botão direito.

### `api.tokens`: tokens

| Novo | O que faz |
| --- | --- |
| `attach(id, elemento, opcoes)` | Prende um elemento ao token. Acompanha o movimento, **até durante o arraste** |
| `selected` | Tokens selecionados |
| `onSelect(fn)` | Mudou a seleção |
| `onMove(fn)` | Token se movendo |

Já existe: `list`, `get`, `place`, `move`, `remove`, `duplicate`, `setHidden`, `setVision`, `configure`, `addCondition`, `removeCondition`, `setDeathMarker`, `clearDeathMarker`.

Se o token sair da visão do jogador, for escondido ou apagado, o elemento preso some junto.

### `api.scenes`: lista de cenas

Já existe, em `api.maps`: `list`, `get`, `update`, `move`, `delete`, `activate`, `navigate`, `upload`, `importUniversalVtt`, `exportUniversalVtt` e as pastas. Nada novo além dos comandos gerais.

### `api.travel`: viagem

| Novo | O que faz |
| --- | --- |
| `read()`, `update()` | Os atuais `maps.travel` e `maps.updateTravel`, no lugar certo |

### `api.objects`: paredes, luzes, efeitos e imagens

| Novo | O que faz |
| --- | --- |
| `list(tipo)`, `update()` | Os atuais `maps.layers` e `maps.updateObjects`, no lugar certo |

### `api.mapBuilder`: Map Builder

Já existe: `read`, `save`, `generate`, `update`, `sync`, `adopt`, `assetPacks`, `importAssetPack`. Nada novo além dos comandos gerais.

## 8. Comandos específicos: Conteúdo

| Objeto | Novo | Já existe |
| --- | --- | --- |
| `api.actors` | `image(id)`: a imagem do ator | `list`, `get`, `create`, `update`, `delete`, `setPermissions`, `sheet`, `saveSheet`, `uploadImage`, arquivos e pastas |
| `api.items` | – | `list`, `get`, `create`, `update`, `delete`, `duplicate`, `setPermissions` e pastas |
| `api.journals` | `onPage(fn)`: abriu uma página | `list`, `get`, `create`, `update`, `delete`, `present`, `setAccess`, missões, quadros, revisões e pastas |
| `api.compendiums` | – | `create`, `configure`, `read`, `delete`, `add`, `remove`, `import`, `setPermissions` |
| `api.library` | `choose('image')`: abre a biblioteca para escolher um arquivo | `upload`, `download`, `move`, `delete` e pastas |

`api.actors` é a **lista** e os dados. A **janela** da ficha é `api.sheet`.

## 9. Comandos específicos: Ferramentas

| Objeto | Novo | Já existe |
| --- | --- | --- |
| `api.audio` | `onPlay(fn)`, `onStop(fn)` | `play`, `pause`, `stop`, `seek`, `setVolume`, `upload`, listas, composições e som no mapa |
| `api.cards` | – | `create`, `draw`, `shuffle`, `discard`, `return`, `give`, `place`, `take`, `flip`, `move`, `reset` e outros |
| `api.trade` | – | `list`, `get`, `create`, `update`, `delete`, `goods`, `buy`, `sell`, `take`, `takeMoney`, `split` e entradas |
| `api.clocks` | `onComplete(fn)`: relógio cheio | `list`, `get`, `create`, `update`, `advance`, `reset`, `delete` |
| `api.clues` | `onReveal(fn)`: pista revelada | `list`, `get`, `create`, `update`, `advance`, `reset`, `reveal`, `hide`, `delete` |
| `api.mindmaps` | – | `list`, `get`, `read`, `create`, `update`, `node`, `resources`, `resolve`, `delete` |

## 10. Telas próprias: `api.screen`

Para o que não fica dentro de nenhuma área.

| Comando | O que faz | Etapa |
| --- | --- | --- |
| `window({ title, width, render })` | Janela com a moldura do VTT, sem travar a mesa | 1 |
| `modal({ title, render })` | Janela que trava a mesa até fechar | 1 |
| `stage({ source, backdrop, render })` | Tela cheia por cima de tudo | 1 |
| `form({ fields, submit })` | Formulário pronto | 1 |
| `confirm({ title, text })` | Pergunta antes de apagar, na mesma janela que o VTT usa | 1 |
| `panel({ corner, render })` | Quadro fixo num canto | 2 |

```js
const janela = api.screen.window({
  title: 'Falar', width: 420,
  render: root => root.append(api.screen.form({
    fields: [
      { id: 'nome',   type: 'text',     label: 'Nome', max: 80 },
      { id: 'texto',  type: 'textarea', label: 'Fala', max: 1000, required: true },
      { id: 'imagem', type: 'image',    label: 'Imagem' },
    ],
    submit: { label: 'Mostrar', run: mostrar },
  })),
});
janela.open();
```

Tipos de campo: `text`, `textarea`, `number`, `range`, `toggle`, `select`, `color`, `image`, `sound`, `actor` e `token`. Os mesmos servem para `api.settings`.

### Tela cheia

| Opção | O que faz |
| --- | --- |
| `source` | Um `api.live.value`. Abre quando tem valor, fecha quando é limpo |
| `backdrop` | `none`, `dim` (escurece) ou `blur` (desfoca) |
| `cover` | `map` cobre só o mapa; `table` cobre a mesa toda. Padrão: `map` |
| `enter`, `exit` | Tempo de entrada e saída, em milissegundos |

- Só uma por vez. Uma nova substitui a anterior.
- O mestre sempre consegue fechar, mesmo se o módulo falhar.
- Quem pediu menos movimento no sistema vê sem animação. Em computador fraco, o desfoque vira escurecimento.

## 11. Ao vivo: `api.live`

O que um grava, os outros recebem na hora. É o que mais mexe no servidor.

| Comando | Fica salvo | Quem usa | Etapa |
| --- | --- | --- | --- |
| `value(nome)` | sim | mestre grava, todos recebem | 1 |
| `list(nome)` | sim | mestre grava, todos recebem | 1 |
| `send(nome, dados)` | não | recado passageiro do mestre | 2 |
| `request(nome, dados)` | não | pedido do jogador ao mestre | 2 |

```js
const capitulo = api.live.value('capitulo', { audience: 'everyone' });
capitulo.get();
await capitulo.set({ titulo: 'A Queda' });
await capitulo.update(v => ({ ...v, passo: 2 }));
await capitulo.clear();
capitulo.onChange(desenhar);

const baloes = api.live.list('baloes');
const id = await baloes.add({ token, texto }, { audience: { seesToken: token }, expires: 8000 });
await baloes.update(id, b => ({ ...b, texto: 'Fujam!' }));
await baloes.remove(id);
await baloes.clear();
baloes.onChange(({ items, added, changed, removed }) => desenhar(items));
```

### Quem recebe (`audience`)

| Valor | Quem recebe |
| --- | --- |
| `'everyone'` | Todos, inclusive espectador |
| `'gm'` | Só mestres. É o padrão, para um esquecimento não revelar segredo |
| `{ players: [id] }` | Esses jogadores e o mestre |
| `{ scene: id }` | Quem está nessa cena |
| `{ seesToken: id }` | Quem enxerga esse token |

- **O filtro é no servidor.** Quem não deve ver não recebe nada, nem o aviso de que existe algo.
- `seesToken` usa a mesma regra do mapa: luz, paredes, névoa e token escondido. Se o token sai da visão, o item sai da tela.

### Pedido do jogador

```js
await api.live.request('falar', { texto });                         // no jogador
api.live.onRequest('falar', ({ from, data }) => decidir(from, data)); // no mestre
```

O servidor preenche `from`, então ninguém se passa por outro. **Sem mestre conectado, o pedido falha na hora.** Com dois mestres, só um responde.

### Garantias

| Situação | O que acontece |
| --- | --- |
| Recarregar a página, entrar depois ou perder a conexão | Recebe o estado atual |
| Dois mestres mudam ao mesmo tempo | `set` avisa com `conflict`; `update` relê e aplica de novo |
| Muitas mudanças seguidas | Pode chegar só a última |
| Módulo desativado | Os dados ficam guardados, mas não são enviados |

### Imagens

Hoje um jogador não abre a imagem de um personagem ao qual não tem acesso, então um personagem em destaque apareceria **sem imagem** para ele.

```js
await destaque.set({ nome, texto, imagem: api.live.image({ actor: id }) });
```

O servidor libera só aquela imagem, só para quem recebe aquele valor e só enquanto ele existir. A ficha continua fechada, e o nome do arquivo não é enviado.

## 12. Apoio

| Comando | O que faz |
| --- | --- |
| `api.me` | Quem está usando: `id` e `role` (`gm`, `player` ou `streamer`) |
| `api.t(chave)` | Texto traduzido, do catálogo do próprio pacote |
| `api.storage` | Dados salvos que não precisam de aviso, como hoje |
| `api.assets`, `api.styles` | Arquivos e CSS do pacote, como hoje |
| `api.onStop(fn)` | Limpeza de algo criado fora desta API |
| `api.use(id)`, `api.expose({...})`, `api.emit(nome, dados)` | Usar outro módulo, oferecer funções do seu e avisar. Ver a [seção 13](#13-usar-outro-módulo) |

Textos vindos do catálogo trocam junto com o idioma. Os exemplos deste documento usam texto direto só para facilitar a leitura.

## 13. Usar outro módulo

Hoje não existe: um módulo de conteúdo pode exigir um **sistema**, mas nenhum módulo pode exigir ou chamar outro módulo.

### Quem oferece

O módulo declara no manifesto o que os outros podem usar. `exposes` é **opcional**: quem não oferece nada não precisa dele.

```json
"exposes": {
  "functions": {
    "falar": {
      "params": { "token": "token", "texto": "string", "duracao": "number?" },
      "returns": "string",
      "doc": "Mostra um balão de fala preso ao token e devolve o id do balão."
    },
    "abrirCapitulo": {
      "params": { "titulo": "string", "subtitulo": "string?" },
      "doc": "Mostra a tarja de capítulo para todos."
    }
  },
  "events": {
    "capitulo": {
      "params": { "titulo": "string" },
      "doc": "Um capítulo foi aberto."
    }
  }
}
```

| Campo | O que é |
| --- | --- |
| `functions` | Funções que outro módulo pode chamar. Opcional |
| `events` | Avisos que outro módulo pode escutar. Opcional |
| `params` | Nome e tipo de cada dado. `{}` se não houver nenhum |
| `returns` | Tipo do que a função devolve. Opcional, e só em `functions`. Sem ele, a função não devolve nada |
| `doc` | Explicação curta para quem vai usar |

- **Tipos:** `string`, `number`, `boolean`, `object`, `array`, `actor`, `token`, `item`, `scene` e `journal`.
- **`?` no fim** marca o que pode faltar. Os opcionais ficam por último.
- **A ordem dos `params` é a ordem da chamada:** `falar(token, texto, duracao)`.
- **`returns` usa os mesmos tipos.** `"string?"` quer dizer que pode vir `null`.
- **Toda chamada é assíncrona:** use `await` para receber o resultado.
- **Um evento** entrega um objeto com esses nomes: `{ titulo }`.
- Em `actor`, `token` e os outros documentos, serve tanto o objeto quanto o `id`.

E entrega as funções no código, com os mesmos nomes:

```js
// dentro do Teatro
api.expose({ falar, abrirCapitulo });
```

Com a lista no manifesto, o VTT sabe o que cada módulo oferece **sem rodar o código dele**:

- a biblioteca mostra o que cada módulo instalado oferece, mesmo sem ativá-lo. Para mostrar também **antes de instalar**, o catálogo do Marketplace precisaria levar essa lista;
- a atualização avisa quando a versão nova tira uma função ou muda os `params` ou o `returns` dela;
- uma chamada com dado faltando ou de tipo errado é recusada antes de chegar ao outro módulo;
- o autor de outro módulo consulta a lista sem abrir o código.

### Quem usa

O seu módulo diz no manifesto que precisa dele:

```json
"uses": { "gravewright.teatro": ">=1.0.0 <2.0.0" }
```

E usa:

```js
const teatro = api.use('gravewright.teatro');
const balao = await teatro.falar(token, 'Quem ousa entrar?');
```

### Só como extra

Se ele não for obrigatório, vai em `usesOptional`, e `api.use` devolve `null` quando não está ativo:

```js
const teatro = api.use('gravewright.teatro');
if (teatro) api.sheet.addButton('Falar', ({ token }) => teatro.falar(token, frase));
```

### Saber quando algo aconteceu no outro

Os avisos declarados em `events` funcionam assim:

```js
// dentro do Teatro
api.emit('capitulo', { titulo });

// no seu módulo
teatro.on('capitulo', ({ titulo }) => tocarMusica(titulo));
```

O aviso vale só no navegador em que aconteceu. Para chegar a todos, o módulo usa `api.live`.

### Quando algo falta ou muda

| Situação | O que acontece |
| --- | --- |
| O outro não está ativo na mesa | O VTT oferece ativar os dois juntos |
| O outro não está instalado | A ativação para e diz qual falta |
| A versão não serve | A ativação para e diz qual versão é preciso |
| O mestre desativa o outro | O VTT avisa quem depende dele antes de confirmar |
| O outro falha ao iniciar | Quem exige também é desligado. Quem usa como extra continua |
| Um depende do outro em círculo | A ativação é recusada |
| O manifesto promete algo que o código não entrega | O módulo não inicia, e o erro diz o nome que falta |
| O código entrega algo fora do manifesto | O módulo não inicia, e o erro diz o nome a declarar |
| A chamada tem dado faltando ou de tipo errado | Dá `invalid_data`, com o nome do módulo, da função e do dado |
| A função devolve um tipo diferente do `returns` | Dá `invalid_data`, com o nome do módulo e da função que erraram |
| A versão nova tira uma função, ou muda os `params` ou o `returns`, sem subir a versão maior | O VTT avisa antes de atualizar |

### Regras

- O VTT inicia primeiro o módulo usado.
- Só dá para chamar o que está em `exposes`, no manifesto. O resto continua interno e pode mudar sem quebrar ninguém.
- Os dados de cada módulo continuam separados. Para ler algo do outro, ele precisa oferecer uma função.
- A chamada roda com a permissão de quem está usando.
- Tirar algo de `exposes`, ou mudar como funciona, pede uma versão maior do módulo. Acrescentar uma função ou um dado opcional não pede.
- O VTT confere os nomes e os tipos, não se a função faz o que o `doc` promete.
- O nome `on` é do VTT e não pode ser usado em `functions`.
- Chamar algo que o outro não oferece dá `not_found`, com o nome do módulo e da função.

## 14. Permissões

| Pode | Mestre | Jogador | Espectador |
| --- | --- | --- | --- |
| Barra do topo | sim | não | não |
| Botões e menus | conforme `for` | conforme `for` | não |
| Receber `live` | tudo | o seu público | o seu público |
| Gravar `live` | sim | não, só pedir | não |
| Salvar ficha | todas | as que controla | não |
| Mudar configuração da mesa | sim | não | não |

- **O módulo age com a permissão de quem está usando.** Ele não ganha poder extra, e o servidor confere sempre.
- **Esconder um botão não é proteção.**
- **Mexer em `root` não dá acesso a segredo**, porque o servidor já não envia o que o jogador não pode ver.
- **O módulo não é isolado da página**, como hoje. Só se instala pacote de quem se confia.

## 15. Erros e limites

Códigos de hoje: `invalid_data`, `permission_denied`, `not_found`, `conflict`, `unavailable` e `stale_context`. Um novo: `limit`, para excesso de tamanho ou de envios.

Um erro dentro de `run` aparece para quem clicou e não para o módulo. Um erro em `setup` desliga só aquele módulo, e os que o exigem, e aparece na lista de extensões.

Limites propostos, a ajustar medindo com a mesa cheia:

| O quê | Proposta |
| --- | --- |
| Um valor ou item `live` | 16 KB |
| Itens numa `live.list` | 200 |
| Total `live` por módulo e mesa | 1 MB |
| Gravações e recados `live` | 10 por segundo |
| Botões e menus por módulo | 40 |
| Ferramentas num botão da barra do topo | 12 |

## 16. Exemplo: Modo Teatro

Versão reduzida, para ver as peças juntas:

```js
export default {
  setup(api) {
    const baloes   = api.live.list('baloes');
    const capitulo = api.live.value('capitulo', { audience: 'everyone' });

    // Botão ao lado de Iluminação
    api.toolbar.addButton({
      label: 'Teatro', icon: 'game-icons/lorc/drama-masks',
      tools: [
        { label: 'Fala',     icon: 'game-icons/delapouite/chat-bubble', run: falarNoMapa },
        { label: 'Capítulo', icon: 'game-icons/delapouite/spell-book',  run: () => janelaCapitulo.open() },
        { label: 'Limpar',   icon: 'comigo/Eraser', run: limpar },
      ],
    });

    // Falar por um token
    api.tokens.addMenu('Falar', ({ token }) => pedirTexto(texto =>
      baloes.add({ token: token.id, texto }, { audience: { seesToken: token.id }, expires: 8000 })));

    // Falar num ponto do mapa
    async function falarNoMapa() {
      const ponto = await api.map.pick('point');
      if (ponto) pedirTexto(texto =>
        baloes.add({ ponto, texto }, { audience: { scene: api.map.scene.id }, expires: 8000 }));
    }

    // Mostrar os balões na tela de cada um
    const presos = new Map();
    baloes.onChange(({ added, removed }) => {
      for (const b of added) presos.set(b.id, b.token
        ? api.tokens.attach(b.token, criarBalao(b))
        : api.map.attach(b.ponto, criarBalao(b)));
      for (const b of removed) { presos.get(b.id)?.remove(); presos.delete(b.id); }
    });

    // Capítulo: tarja preta no centro e fundo desfocado
    api.screen.stage({ source: capitulo, backdrop: 'blur', cover: 'table', enter: 600, render: desenharTarja });

    async function limpar() { await baloes.clear(); await capitulo.clear(); }

    // pedirTexto, criarBalao, desenharTarja e janelaCapitulo ficam em outros arquivos
  },
};
```

| Ideia | Comandos |
| --- | --- |
| Botão ao lado de Iluminação | `toolbar.addButton` |
| Balão em token | `tokens.addMenu`, `live.list`, `tokens.attach` |
| Balão em área do mapa | `map.pick`, `live.list`, `map.attach` |
| Personagem grande com fala | `live.value`, `live.image`, `screen.stage` |
| Capítulo com tarja e desfoque | `live.value`, `screen.stage` |
| Roteiro preparado | `live.value` só para o mestre |
| Jogador falando (etapa 2) | `live.request` |
| Fala registrada no chat | `chat.addCard` |

## 17. Pacotes que já existem

- **Nenhum pacote publicado muda.** DnD, Savage Worlds, Old Dragon 2, 3D Dice e Translator continuam funcionando com o formato antigo.
- **As 16 superfícies antigas continuam por baixo**, só para eles. Quem faz um módulo novo não precisa saber que existem.
- **O contrato passa de 1.4.0 para 1.5.0**, só com acréscimos. Um módulo novo pede essa versão, e um VTT antigo recusa a instalação, como já faz.
- **Os objetos que já existem mantêm os comandos atuais**, com o mesmo resultado.

O que os pacotes poderiam simplificar depois, numa versão nova deles:

| Pacote | Hoje | Depois |
| --- | --- | --- |
| DnD 5e e Old Dragon 2 | Releem o combate a cada 60 segundos | `live.value` |
| DnD 5e e Old Dragon 2 | Vigiam o HTML do chat para pôr botões | `chat.onMessage` |
| DnD 5e | Montou a própria mira de área | `map.pick('area')` |
| 3D Dice | Cria a própria camada na página | `screen.stage` |

## 18. Etapas

### Etapa 1: 5 áreas e o Modo Teatro

`toolbar`, `sheet`, `chat`, `map` e `tokens`, mais os comandos gerais, `screen` e `live`.

**Pronta quando:**

- mestre, dois jogadores e espectador veem o que devem, e só isso;
- a fala de um token escondido **não chega** ao navegador do jogador, conferido no tráfego e não só na tela;
- recarregar ou reconectar mostra o estado atual;
- desativar o módulo não deixa nada na tela, e um módulo com erro não derruba os outros;
- os pacotes publicados passam nos testes que já têm;
- funciona em tela pequena, só com teclado e em inglês, português e espanhol;
- entrar na mesa e arrastar tokens não ficam mais lentos, medido antes e depois.

### Etapa 2: 7 áreas

`combat`, `dice`, `journals`, `audio`, `scenes`, `dock` e `settings`, mais `live.send`, `live.request`, `screen.panel`, `map.pick('area')` e o uso de um módulo dentro de outro.

### Etapa 3: as outras 14

`search`, `players`, `travel`, `objects`, `mapBuilder`, `actors`, `items`, `compendiums`, `library`, `cards`, `trade`, `clocks`, `clues` e `mindmaps`. Uma a uma, conforme um módulo precisar.

### Etapa 4: servidor

Um pacote com parte de servidor e parte de navegador, que hoje precisa ser dois pacotes. É o que a biblioteca de sons pede. Tem mais risco e merece um documento próprio.

## 19. Decisões para você

| # | Pergunta | Minha recomendação |
| --- | --- | --- |
| 1 | Os nomes `api.map` (mapa aberto) e `api.scenes` (lista de cenas) estão bons? | Sim. O nome antigo `api.maps` continua para quem já usa |
| 2 | `replace` fica só nas 8 áreas da seção 3? | Sim. As outras entram se um módulo precisar |
| 3 | O jogador pode gravar `live` direto? | Não. Só por pedido ao mestre, que precisa estar conectado |
| 4 | Balão num ponto escuro aparece para todos na cena? | Sim. Permite a voz atrás da porta |
| 5 | O jogador pode fechar um capítulo na tela dele? | Não. O mestre fecha para todos |
| 6 | A API nasce experimental? | Sim, na etapa 1, para ainda poder corrigir nomes. Fica estável na etapa 2 |
| 7 | Se faltar um módulo exigido, o VTT deve baixá-lo sozinho? | Não. Ele oferece ativar o que já está instalado e mostra o nome do que falta. Baixar continua sendo escolha do dono |
