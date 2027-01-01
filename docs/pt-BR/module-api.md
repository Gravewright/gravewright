# API de módulos

[Índice da documentação](../README.pt-BR.md) · [English](../en/module-api.md) · [Pacotes e operação](modules.md) · [Métodos de dados](api.md)

Um módulo é um pacote cuja entrada exporta uma função, `setup(api)`. Tudo o que ele pode fazer em
uma mesa está nessa `api`, separado pela parte da mesa a que se refere: `api.sheet`, `api.chat`,
`api.map` e assim por diante. Esta é a única API do Gravewright para módulos, e a versão dela é
**1.0.1**. O código roda no navegador, em JavaScript; módulos em Python ou Django não são aceitos.

| Página | O que traz |
| --- | --- |
| Esta | Telas, botões, menus, desenho no mapa, dados ao vivo, banco de dados, PDF e limites |
| [Métodos de dados](api.md) | Ler e mudar atores, tokens, cenas, diários, combate e o restante da mesa |
| [Pacotes](modules.md) | O manifesto, sistemas, compêndios, imagens, idiomas, instalação e publicação |

```javascript
export default {
  setup(api) {
    api.sheet.addButton('Cumprimentar', async ({ actor }) => {
      await api.chat.send(`Olá, ${actor.name}`);
    });
  },
};
```

Nada mais precisa ser exportado. A entrada é um módulo ES da página, sem isolamento; leia os
[limites de confiança](modules.md#confiança-e-limites-da-instalação) antes de publicar.

- `setup` pode ser assíncrona e tem 15 segundos para terminar.
- Tudo o que o módulo acrescenta some sozinho quando o mestre desliga o módulo, quando os módulos
  da mesa mudam ou quando a página fecha. `api.onStop(fn)` serve só para o que o módulo criou fora
  da API, como um temporizador. `api.signal` é cancelado no mesmo momento.
- Um módulo cuja `setup` falha é desligado só naquela página. Os outros continuam, e
  **Configurações → Extensões** mostra *Could not start.* ao lado dele.
- Os módulos começam na ordem da mesa, e cada um continua rodando quando outro é ligado ou
  desligado.

## Regras que valem para todo comando

**Acrescentar devolve uma referência.** `handle.remove()` desfaz. Botões e entradas de menu têm
também `handle.update({...})`, que muda só os campos informados. Tudo o que aparece na tela tem
[`handle.style(...)`](#estilos).

**Botões** recebem um rótulo e uma função, ou um objeto:

| Campo | Significado |
| --- | --- |
| `label` | Texto, até 120 caracteres. Obrigatório |
| `run` | O que o clique faz. Recebe o que foi clicado, descrito em [Áreas](#áreas) |
| `icon` | `game-icons/<autor>/<nome>` ou `comigo/<nome>` do [catálogo](../../gravewright/web/static/gravewright_web/vendor/rpg-icons/catalog.json), ou o caminho de um SVG do pacote |
| `for` | Para quem é: `gm` (padrão), `player` ou `everyone` |
| `when` | Uma função; o botão aparece enquanto ela responde verdadeiro |
| `key` | Um atalho como `Shift+F`. A pessoa pode trocá-lo nos atalhos da mesa |
| `active`, `badge`, `disabled`, `danger` | Estado pressionado, contador pequeno, desabilitado e vermelho |

Enquanto `run` trabalha, o botão não aceita outro clique. Se ela falhar, a mensagem aparece para
quem clicou. Um streamer nunca recebe botões nem entradas de menu.

**Seções** são um espaço do módulo dentro de uma parte da mesa: `addSection(render, {title,
position, for, types})`. `position` é `top` ou `bottom`. `render(root, instance)` desenha em `root`
e pode devolver uma função de limpeza.

**Substituir** desenha no lugar do conteúdo nativo: `replace(render)` ou, nas fichas e nos
diários, `replace(types, render)`. Quando vários módulos substituem a mesma coisa, vale a escolha
do mestre, depois o módulo do sistema da mesa, depois o único que sobrar; sem nada disso, fica o
conteúdo nativo. Se `render` falhar, o conteúdo nativo volta naquela janela, e a próxima tenta de novo.

**Erros** têm um `code`: `not_found`, `permission_denied`, `invalid_data`, `conflict`, `limit`,
`unavailable`, `cancelled` ou `stale_context`. Um comando que a área não tem falha com
`unavailable` e diz qual é.

Esconder um botão não protege nada. Toda chamada ao servidor é conferida lá, com as permissões de
quem está usando o módulo.

## Áreas

| Área | O que é | O que `run` e `when` recebem |
| --- | --- | --- |
| `api.toolbar` | A barra de cima do mestre e a barra de ferramentas | `{}` |
| `api.sheet` | Fichas abertas de atores, tokens e itens | `{sheet, actor, token, item}` |
| `api.chat` | O painel do chat; o menu é o de uma mensagem | `{}`; no menu, `{message, roll}` |
| `api.dice` | O resultado de cada rolagem no chat | `{message, roll}` |
| `api.combat` | O painel de combate | `{}` |
| `api.map` | A cena aberta | `{scene, point}` |
| `api.tokens` | Tokens: menu de contexto e, para botões e seções, a janela **Condições** | `{token, tokens}` |
| `api.scenes`, `api.actors`, `api.items` | Os painéis de cenas, atores e itens | `{}` |
| `api.journals` | Diários abertos | `{journal}` |
| `api.compendiums` | O painel de compêndios | `{}` |
| `api.travel` | A janela **Viagem** | `{}` |
| `api.settings` | As preferências da mesa | — |
| `api.objects`, `api.cards`, `api.audio`, `api.trade`, `api.clocks`, `api.clues`, `api.mindmaps`, `api.mapBuilder`, `api.blueprints`, `api.library`, `api.system`, `api.ownership` | Só dados | — |

Os comandos gerais e onde cada um existe:

| Área | `onOpen` `onClose` | `onChange` | `open` | `addButton` | `addMenu` | `addSection` | `replace` | `root` |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `toolbar` | | ✓ | | ✓ | | | | ✓ |
| `sheet` | ✓ | ✓ | ✓ | ✓ | | ✓ | ✓ | na ficha |
| `chat` | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `dice` | | | | ✓ | ✓ | ✓ | ✓ | ✓ |
| `combat`, `scenes`, `actors`, `items`, `journals` | ✓ | ✓ | ✓ | ✓ | | ✓ | ✓ | ✓ |
| `compendiums` | ✓ | ✓ | ✓ | ✓ | | ✓ | | ✓ |
| `map` | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | | ✓ |
| `tokens` | | ✓ | | ✓ | ✓ | ✓ | | |
| `travel` | ✓ | ✓ | | ✓ | | ✓ | | ✓ |
| `settings` | ✓ | | ✓ | | | ✓ | | ✓ |
| `objects`, `cards`, `audio`, `trade`, `clocks`, `clues`, `mindmaps` | | ✓ | | | | | | |

`onOpen(fn)` roda para o que já está aberto e para o que abrir depois. O `onChange(fn)` de uma área
com dados roda uma vez com o estado atual e de novo a cada mudança; ele acompanha a cena que a
pessoa tem aberta. Nas fichas, roda quando o documento muda, também durante uma queda de conexão; no mapa, quando a visão se move.
`root` é o próprio elemento, para o que nenhum comando cobre; o conteúdo dele não faz parte da API
e pode mudar.

Cada área com dados tem também os [métodos de dados](api.md#métodos-e-payloads) dela, como
`api.actors.list()`, `api.combat.nextTurn()` e `api.audio.play(...)`.

### Barra de ferramentas

```javascript
api.toolbar.addButton('Clima', () => weather.open());

api.toolbar.addButton({
  label: 'Palco', icon: 'game-icons/lorc/drama-masks',
  tools: [
    { id: 'place', label: 'Colocar', icon: 'icons/place.svg' },
    { id: 'clear', label: 'Limpar', icon: 'icons/clear.svg', danger: true, run: () => clearStage() },
  ],
});
api.toolbar.onChange(tool => { root.hidden = tool !== 'place'; });
```

Um botão com `tools` é um espaço de trabalho, como a Iluminação: escolhê-lo troca as ferramentas
de baixo. Uma ferramenta com `run` age na hora. Sem `run`, ela fica escolhida, e `api.toolbar.tool`
responde o `id` dela. As ferramentas nativas aparecem como `camada:ferramenta`, por exemplo
`game:select`. `api.toolbar.select(tool)` escolhe qualquer uma delas. Só o mestre tem essa barra;
um espaço de trabalho tem até 12 ferramentas.

### Fichas

`api.sheet.onOpen(sheet => ...)` recebe cada ficha quando ela abre. `{types}` limita um comando a
alguns tipos de documento.

| Em uma ficha | |
| --- | --- |
| `kind`, `actor`, `token`, `item` | `actor`, `token` ou `item`, e os documentos; os que não se aplicam são `null` |
| `data` | O conteúdo da ficha, uma cópia para este módulo |
| `canEdit`, `save(changes)` | `save` junta os campos informados a `data`. Objetos se juntam; listas e outros valores são trocados |
| `addButton`, `addSection`, `addTab(title, render)`, `replace(render)` | Só nesta ficha |
| `onChange(fn)`, `onClose(fn)` | Só desta ficha |
| `beforeClose(fn)` | Roda antes de a janela fechar. Uma promessa é aguardada, e uma falha mantém a ficha aberta |
| `size({width, height})` | O tamanho com que a janela abre, em pixels. `height: 'content'` acompanha o conteúdo. Vale antes o tamanho que a pessoa deu à janela |
| `root` | O elemento |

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

`save` falha com `conflict` quando outra pessoa mudou a ficha antes; a ficha é lida de novo,
`onChange` roda e o módulo decide se repete. Uma ficha que o mestre só apresenta tem
`canEdit: false` e não recebe botões. `api.sheet.open` recebe o id de um ator, `{token: id}` ou
`{item: id}`.

### Chat e dados

```javascript
await api.chat.send('Um sino toca.');
api.chat.command('sino', { label: 'Tocar o sino', run: ({ text }) => ring(text) });

api.chat.action('defend', ({ message, data }) => defend(data.tokenId));
await api.chat.addCard({
  title: 'Ataque', text: 'O ogro brande o porrete.', image: { actor: ogreId },
  buttons: [{ label: 'Defender', action: 'defend', data: { tokenId }, for: 'player' }],
});

api.dice.onRoll(({ roll, author }) => { if (roll.total === 20) celebrate(author); });
```

- **Mensagens.** `api.chat.onMessage(fn)` recebe cada mensagem que está na tela, inclusive o
  histórico, com `id`, `text`, `author`, `roll`, `card`, `visibility`, `sceneId` e `at`. A mensagem
  tem seus próprios `addButton` e `addSection`.
- **Rolagens.** `api.dice.onRoll(fn)` recebe só rolagens novas. `roll.total` é o número que o chat
  mostra, ou `null` quando o resultado não é um número só; `roll.expression`, `roll.result` e
  `roll.batch` trazem os detalhes.
- **Comandos.** `/sino algum texto` roda o comando só no navegador de quem digitou e não é enviado.
  Nomes usam letras minúsculas sem acento, dígitos e hífens; os da mesa (`roll`, `r`, `rs`,
  `gmroll`, `w`, `gm`, `me`) já estão ocupados.
- **Cartões.** Um cartão é uma mensagem, legível também com o módulo desligado. Os botões dizem o
  nome de uma ação, e `api.chat.action(nome, fn)` diz o que ela faz; por isso continuam funcionando
  depois de recarregar. `image` é `{actor: id}`, `{token: id}` ou uma imagem do pacote. `audience`
  é `everyone`, `gm` ou `{players: [ids]}`. Um cartão tem até 6 botões, título de 120 caracteres e
  texto de 1.800; o `data` de um botão tem até 2 KB. `style` é um arquivo do
  [`api.styles.load`](#estilos).

### Mapa e tokens

Pontos são `{x, y}` em pixels da cena.

| Comando | |
| --- | --- |
| `api.map.scene` | `{id, name, width, height, grid}` da cena aberta, ou `null` |
| `api.map.pick('point')`, `pick('token')` | Pede um clique à pessoa; responde a escolha, ou `null` se ela desistir |
| `api.map.attach(point, element, options)` | Prende um elemento a um ponto enquanto o mapa se move |
| `api.tokens.attach(token, element, options)` | Prende um elemento ao lado de um token enquanto ele se move. Some enquanto este membro não vê o token |
| `api.map.focus(point)` | Centraliza a visão desta página |
| `api.map.toScreen(point)`, `toMap(point)` | Entre a cena e o tabuleiro na tela |
| `api.map.root` | Uma camada transparente deste módulo sobre o mapa. Os cliques passam por ela |
| `api.tokens.selected`, `onSelect(fn)` | Os tokens selecionados |
| `api.tokens.onMove(({token}) => ...)` | Um token mudou de célula |

Opções de `attach`: `side` (`top`, `bottom`, `left`, `right`, `center`), `offset` em pixels, `scale`
(`screen` mantém o tamanho, `map` acompanha o zoom) e `clickable`. O lado oposto é usado quando o
escolhido não cabe. A referência tem `update({point, side, offset})`, `style(...)` e `remove()`.

`api.map.addMenu` é o clique direito em um ponto vazio com a ferramenta de seleção.
`api.map.addButton` e `addSection` ficam no canto do mapa. `api.tokens.deathMarker` está descrito
com os [métodos de dados](api.md#marcadores-de-morte).

## Desenho no mapa

`api.renderer` desenha formas, textos, imagens, vídeos e sprites animados dentro do tabuleiro, na placa de vídeo. Cada página desenha
para si: nada é salvo nem enviado. Envie os dados com [`api.live`](#dados-ao-vivo) ou
[`api.database`](#banco-de-dados) e desenhe a partir deles em cada página.

```javascript
api.map.onOpen(async () => {
  const layer = api.renderer.addLayer({ id: 'auras', position: 'belowTokens' });
  const aura = layer.draw({ shape: 'circle', radius: 100, fill: '#7C3AED40', stroke: '#7C3AED' });
  aura.attach({ token: tokenId });
  aura.animate({ to: { scale: 1.1 }, duration: 900, repeat: Infinity, yoyo: true });
});
```

**As camadas** pertencem à cena aberta e acabam com ela, também quando o tamanho ou a grade dela muda. Uma camada
criada em `setup` vai para a cena que está aberta, ou para a primeira que abrir. Para desenhar em todas as
cenas, crie as camadas em `api.map.onOpen`.

| Comando | |
| --- | --- |
| `api.renderer.addLayer({id, position, order, visible, opacity})` | Uma camada deste módulo. `order` vai de −100 a 100 entre as camadas da mesma posição |
| `api.renderer.getLayer(id)` | A camada, ou `null` |
| `layer.draw({shape, ...})`, `addText({...})`, `addSprite({...})` | Acrescenta um objeto |
| `layer.update({order, visible, opacity})`, `clear()`, `remove()` | Muda, esvazia ou encerra a camada |

| `position` | Onde fica |
| --- | --- |
| `aboveMap` | Sobre o mapa e a grade, sob as imagens colocadas pelo mestre |
| `belowTokens` | Sob os tokens |
| `aboveTokens` | Sobre os tokens, sempre dentro do que o membro enxerga |

A névoa e a escuridão da cena cobrem as três como cobrem o mapa.

**Objetos.** `x` e `y` são pixels da cena e marcam o centro de círculos, elipses, retângulos, textos e
imagens; `anchor` (um número ou `{x, y}`, de 0 a 1) muda esse ponto nos três últimos. Os pontos de um polígono ou linha são
relativos a `x`, `y`.

| Objeto | Campos |
| --- | --- |
| `circle` | `radius` |
| `ellipse`, `rect` | `width`, `height`; `anchor` em `rect` |
| `polygon`, `line` | `points`, uma lista de `{x, y}` |
| Texto | `text`, `font`, `size`, `bold`, `color`, `align`, `maxWidth`, `anchor` |
| Imagem | `asset`, `width`, `height`, `anchor` |
| Formas e textos | `fill` (não em linhas e textos), `stroke`, `strokeWidth` |
| Todos | `x`, `y`, `rotation` em graus, `scale`, `scaleX`, `scaleY`, `opacity`, `visible` |

As cores são `#RGB`, `#RRGGBB` ou `#RRGGBBAA`. `asset` é o endereço de uma imagem deste site, como
`api.assets.url('icons/skull.svg')`; outros sites são recusados.

| Comando de um objeto | |
| --- | --- |
| `update({...})` | Muda só os campos dados |
| `attach({token: id}, {offset, scale})`, `attach({x, y}, ...)` | Acompanha o token, também durante o arraste, ou fica em um ponto. `scale` é `map` (o padrão) ou `screen`, que mantém o tamanho em qualquer zoom |
| `detach()`, `remove()` | Deixa onde está, ou remove |
| `animate({to, duration, easing, repeat, yoyo})` | Muda `x`, `y`, `rotation`, `scale`, `scaleX`, `scaleY` e `opacity` ao longo de `duration` milissegundos |

O que está preso a um token some enquanto este membro não vê o token. Um objeto preso não aceita `x` e `y`: use
`offset`.

`easing` aceita as curvas listadas abaixo; `animate` usa `easeInOut` por padrão. `repeat` é quantas vezes mais ela toca, ou
`Infinity`; `yoyo` volta a cada segunda vez. A animação tem `pause()`, `resume()`, `cancel()` e a promessa
`finished`, que responde `finished` ou `cancelled`. Uma mudança mais nova em uma propriedade cancela a animação que a
mudava. Com a redução de movimento do sistema, a animação vai direto ao fim, e uma sem fim não se move.

Um comando em algo que já acabou falha com `stale_context`. Uma camada que não pode ser desenhada é removida
e informada; o tabuleiro e as outras camadas continuam. Os desenhos não recebem cliques: use `api.map.pick`,
`api.map.addMenu` ou `api.map.attach`. O módulo não recebe o motor gráfico.

### Timelines e mídia gerenciada

Flags: `renderer.timelines.v1` e `renderer.media.v1` em
`api.capabilities().modules.features`. Todos os tempos abaixo usam milissegundos.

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

`timeline({tracks, markers?})` começa pausada. As trilhas são paralelas; cada uma
referencia um objeto deste módulo e pelo menos dois quadros-chave em ordem crescente,
começando em zero. Toda propriedade animada precisa aparecer no primeiro quadro.
Os quadros aceitam `x`, `y`, `rotation`, `scale`, `scaleX`, `scaleY` e `opacity`;
objetos presos a tokens não podem animar `x` ou `y`. A próxima parada explícita de
cada propriedade fornece a curva de interpolação. Timelines e `animate` aceitam
`linear`, `easeIn`, `easeOut`, `easeInOut`, `easeInCubic`, `easeOutCubic`,
`easeInOutCubic` e `step`. As escalas por eixo multiplicam `scale`.

O handle oferece `play()`, `pause()`, `seek(time)`, `cancel()`, `duration`, `position`,
`finished` e `onMarker(handler)` (retorna `remove()`). `finished` resolve uma vez como
`finished` ou `cancelled`; uma timeline encerrada não reinicia. A busca reposiciona
os elementos sem disparar marcadores. A reprodução emite os marcadores atravessados;
eles são sinais locais de apresentação, não recibos de alterações mecânicas.
Atualização ou animação conflitante, remoção de um alvo, troca de cena/andar ou
desativação do módulo cancela a timeline inteira. A redução de movimento leva as
timelines em reprodução aos valores finais.

`renderer.load({type, url, ...})` retorna `{ready, metadata, release()}`. O recurso
pertence ao módulo. URLs precisam usar HTTP(S) autenticado da mesma origem;
redirecionamentos e URLs externas são recusados. Tipos e consumidores:

| Fonte | Criação e controles |
| --- | --- |
| `image` | `layer.addSprite({source, width?, height?, anchor?, ...placement})`; `ready` |
| `video` | `layer.addVideo({source, loop?, ...})`; `ready`, `play()`, `pause()`, `seek(time)`, `duration`, `position` |
| `atlas` | `layer.addAnimatedSprite({source, clip?, loop?, ...})`; os mesmos controles de reprodução |

Um atlas fornece `frames: [{x, y, width, height}]` em pixels inteiros da imagem,
`fps` (1–60, padrão 24) e, opcionalmente, `clips: {name: [frameIndices]}`. Sem `clip`,
todos os quadros tocam em ordem. A reprodução começa pausada. Os metadados incluem
`type`, `width`, `height`, `duration`, `bytes`, `frames` e nomes dos clipes; a duração
da reprodução do atlas depende do clipe escolhido. Imagens aceitam PNG, JPEG, WebP,
AVIF e GIF; vídeos aceitam WebM, MP4 e Ogg vídeo quando o navegador suporta seu codec.
Pacotes podem incluir `.webm`, `.mp4` e `.ogv`. Falhas de decodificação rejeitam
`ready` e removem o objeto que falhou.

Vídeos ficam sem som; o áudio continua no mixer da mesa. Camadas ocultas, anexos a
tokens ocultos, abas ocultas e redução de movimento suspendem a reprodução.
Elementos nativos, blobs e objetos da GPU não entram na API do pacote. `release()`
é idempotente; objetos em uso retêm sua fonte até a remoção. Fechar a cena destrói
objetos, decodificadores e texturas; desativar o módulo também libera as fontes.

Limites: 8 timelines por módulo/32 por mesa; 32 trilhas, 128 quadros-chave por trilha,
128 marcadores e 10 minutos por timeline. As trilhas consomem a cota existente de
animações mesmo pausadas. Mídia aceita 16 handles por módulo/64 por mesa, 32 MiB por
fonte, 4096 pixels por dimensão e 16 Mi pixels decodificados por fonte; fontes
compartilhadas e canvases de reprodução têm orçamento total de 64 Mi pixels.
Vídeos: 4 por módulo/8 por mesa, até 10 minutos cada. Atlases: 512 quadros e 32
clipes de até 512 índices cada. Objetos de mídia também consomem as cotas de
imagens/objetos. Estas timelines são locais; apresentações compartilhadas usam `api.live.play`.

### Máscaras e filtros

As flags `renderer.masks.v1` e `renderer.filters.v1` habilitam, em qualquer objeto
retornado por uma camada, `setMask(definition | null)` e `setFilters(definitions)`.
A máscara usa coordenadas locais, antes da posição, escala e rotação; em sprites,
essas coordenadas são pixels da fonte relativos à âncora. Formatos aceitos:

```javascript
object.setMask({shape: 'rect', x: 0, y: 0, width: 100, height: 80});
object.setMask({shape: 'circle', x: 0, y: 0, radius: 40});
object.setMask({shape: 'polygon', points: [{x: 0, y: 0}, {x: 80, y: 0}, {x: 0, y: 80}]});
object.setFilters([{type: 'blur', value: 4}, {type: 'tint', color: '#66AAFF'}]);
object.setMask(null); // Remove a máscara do módulo.
object.setFilters([]);
```

`brightness`, `contrast` e `saturation` aceitam `value` entre 0 e 4, com 1 neutro;
`hue`, graus entre -180 e 180; `blur`, 0 a 16; `tint`, `color` no formato `#RRGGBB`.
São até 4 filtros por objeto, 32 por módulo e 128 por mesa, e até 256 vértices por
máscara. Buffers intermediários ficam limitados ao viewport e a aproximadamente
4 milhões de pixels. Os filtros agem antes da máscara personalizada; visão, névoa
e permissões do host continuam sendo aplicadas depois. Nenhum filtro revela um
token oculto ou recebe shaders arbitrários. Remover o objeto libera seus recursos.

### Andares sobrepostos

A flag `scenes.levels.v1` expõe `api.scenes.levels` e o andar atual `api.map.level`
(também `api.map.scene.levelId`). `api.map.setLevel(levelId, options)` seleciona a
visualização; `null` seleciona o andar base original. A troca fecha o contexto do
mapa anterior e abre o novo, descartando contribuições do renderer. Use `map.onOpen`
para recriá-las. O controle nativo **Andares da cena** usa os mesmos comandos do
servidor e os modais compartilhados. Veja os [métodos de andares](api.md#andares-da-cena)
para posicionamento, revisões e permissões.

## Estilos

```javascript
const style = api.styles.load('estilos/cumprimento.css');

api.chat.addButton('Cumprimentar', () => api.chat.send('Olá, aventureiros!')).style(style);
api.sheet.addSection(draw).style(style);
api.tokens.addMenu('Fazer falar', speak).style({ color: 'var(--accent)' });
```

`.style(...)` recebe um arquivo carregado com `api.styles.load`, um objeto com propriedades CSS, ou
os dois, e responde a mesma referência. Qualquer CSS é aceito.

| Onde | O que é `:scope` |
| --- | --- |
| `addButton`, `addMenu` | O botão ou a entrada do menu |
| `addSection`, `addTab`, `replace` | A seção, o conteúdo da aba, a substituição |
| `api.toolbar.addButton` | O botão da barra de cima. Cada uma das `tools` tem um campo `style`, com um estilo, um objeto ou uma lista deles |
| `api.map.attach`, `api.tokens.attach` | O elemento preso |
| `api.screen.window`, `modal`, `stage` | A janela inteira, com a barra de título, ou o palco |
| `api.chat.addCard({style})` | A mensagem inteira, na página de cada leitor. Só um arquivo carregado |

**Um arquivo** alcança só os itens que o receberam e o que está dentro deles; por isso os seletores
não precisam de prefixo:

```css
:scope { background: #5b2a2a; }
:scope:hover { background: #7a3838; }
.titulo { font-weight: 700; }
@media (width < 600px) { :scope { font-size: 13px; } }
```

- Endereços em `url()` partem do arquivo. `@import` é recusado: carregue cada arquivo.
- Os nomes de `@keyframes` e `@font-face` valem para a página. Comece-os com um nome do módulo.
- `load` responde `{path, ready, applyTo, remove}`. `ready` é uma promessa que falha quando o arquivo
  não está no pacote. `applyTo(element)` aplica o estilo a um elemento que o módulo criou, como um
  formulário ou algo em `api.map.root`.

**Um objeto** usa os nomes das propriedades em camelCase, `--nomes` como são, e `hover`, `active`,
`focus` e `disabled` para esses estados. Os valores são textos CSS; um número é escrito sem unidade.

```javascript
const button = api.chat.addButton('Sussurrar', open).style(style, { opacity: 0.8, hover: { opacity: 1 } });
button.style({ opacity: null });
button.style(null);
```

Cada chamada soma às anteriores. `null` em uma propriedade a remove, e `.style(null)` remove tudo.
Um objeto vence um arquivo, e os dois vencem o estilo da mesa. Entre arquivos, vence o carregado por
último.

As cores e medidas da mesa são variáveis, como `--surface`, `--text`, `--text-muted`, `--border`,
`--accent`, `--danger-text`, `--space-2` e `--radius-sm`. Elas acompanham o tema.

`api.screen.confirm` não tem `.style()`, e o [`api.renderer`](#desenho-no-mapa) tem as próprias opções.

## Tela

| Comando | |
| --- | --- |
| `api.screen.window({title, width, render, canClose, onClose})` | Uma janela móvel com a moldura da mesa. Responde `{open, close, update, style, isOpen}`; abre com `open()` |
| `api.screen.modal({title, width, render, canClose, onClose})` | O mesmo sobre a mesa bloqueada, aberto na hora |
| `api.screen.form({fields, values, submit})` | Um formulário para colocar em qualquer lugar |
| `api.screen.confirm({title, text, name, label})` | A pergunta da mesa antes de remover; responde `true` ou `false` |
| `api.screen.stage({...})` | Uma cena só sobre o mapa ou a mesa, abaixo |
| `api.screen.aside(run)` | Tira as fichas, janelas e modais abertos de cima do mapa enquanto `run` trabalha, e responde o que ele responder |


`render(body, window)` desenha e pode devolver uma limpeza.

Enquanto `canClose()` responde `false`, a janela continua aberta ao ×, ao Escape e a `close()`. Ele
também pode responder uma promessa, como uma gravação: a janela espera, e continua aberta se ela
responder `false` ou falhar. `close()` responde uma promessa que diz se a janela saiu. `close(true)`
fecha mesmo assim, e desativar o módulo também.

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

Tipos de campo: `text`, `textarea`, `number`, `range`, `toggle`, `select`, `color`, `image`,
`sound`, `actor` e `token`. Os quatro últimos listam o que o membro pode ler: `actor`, `token` e `sound`
respondem um id, e `image` responde `{actor: id}`. Um campo aceita ainda `required`, `min`, `max`,
`step`, `default`, `placeholder` e, no `select`, `options` como textos ou `{label, value}`. Um erro
lançado por `submit.run` aparece no formulário.

**O palco** mostra uma coisa a todos. Com um `source`, ele abre em cada página que recebe o valor
e fecha quando o valor acaba:

```javascript
const line = api.live.value('line', { audience: 'everyone' });
api.screen.stage({
  source: line, cover: 'map', backdrop: 'dim', enter: 300, exit: 300,
  render(root, { text }) { root.textContent = text; },
});
await line.set({ text: 'Quem vem lá?' }, { expires: 8000 });
```

`cover` é `map` ou `table`; `backdrop` é `none`, `dim` ou `blur`. Só um palco fica aberto por vez.
O mestre sempre pode fechá-lo, para todos; um jogador pode fechar o que não tem `source`. As
transições respeitam a redução de movimento do sistema.

## Dados ao vivo

O que um módulo escreve em `api.live` chega na hora às páginas do público dele, e às que abrirem ou
reconectarem depois enquanto durar.

```javascript
const speech = api.live.value('speech', { audience: 'everyone', expires: 8000 });
await speech.set({ text: 'Alto lá!' });
speech.onChange(value => { bubble.hidden = !value; if (value) bubble.textContent = value.text; });

const omens = api.live.list('omens', { audience: { scene: sceneId } });
const id = await omens.add({ name: 'Corvo' });
await omens.update(id, omen => ({ ...omen, seen: true }));
await omens.remove(id);
```

| Comando | |
| --- | --- |
| `value.get()`, `set(value)`, `update(fn)`, `clear()`, `onChange(fn)` | Um valor, ou `null` |
| `list.items`, `add(value)`, `update(id, fn)`, `remove(id)`, `clear()`, `onChange(fn)` | Até 200 itens, cada um com seu `id`; `onChange` recebe `{items, added, changed, removed}` |
| `api.live.image({actor: id})`, `image({token: id})` | Uma imagem dentro de um valor. Quem recebe o valor pode vê-la, também sem acesso ao ator |

`audience` é `gm` (o padrão), `everyone`, `{players: [ids]}`, `{scene: id}` ou `{seesToken: id}`. O
último acompanha a visão: o valor chega ao jogador quando o token aparece e some quando ele sai da
vista. O mestre recebe tudo. Quem decide é o servidor, e um membro fora do público não fica sabendo
que o valor existe.

Só o mestre escreve. `expires` é em milissegundos, até 30 dias. `update(fn)` lê de novo e repete
quando outra pessoa escreveu antes. Um valor tem até 16 KB, um módulo até 1 MB por mesa e 10
escritas por segundo.

O que precisa durar fica no armazenamento, ou no [banco de dados](#banco-de-dados) quando são muitos registros:

| Armazenamento | Alcance | Quem escreve |
| --- | --- | --- |
| `api.storage.user` | Módulo, mesa e usuário | O próprio usuário |
| `api.storage.table` | Módulo e mesa | O mestre; os membros leem |
| `api.storage.local` | Módulo e navegador, comum a usuários e mesas dele | Qualquer um ali |

Nos dois primeiros, `get(key)` responde `{value, revision}` ou `null`, e `list(prefix)` as chaves com
suas revisões. `set(key, value, {expectedRevision})` e `delete(key, {expectedRevision})` recebem a
revisão que foi lida, ou `null` para criar, e falham com `conflict` se ela mudou. Um valor tem até
256 KB, e um alcance até 4 MB. `storage.local` tem só `get(key)`, `set(key, value)` e `delete(key)`,
com o próprio valor. Os valores guardados continuam depois de desligar ou atualizar o módulo.

### Apresentações audiovisuais sincronizadas

A flag `live.presentations.v1` adiciona `api.live.play(definition, options)`,
`api.live.presentations()` e `api.live.clock()`. Somente o mestre publica ou controla
apresentações; jogadores recebem a projeção autorizada, e streamers não enviam
confirmações de preparação. Vídeos permanecem mudos; sons usam faixas autorizadas
do mixer nativo, incluindo volume principal, canais e mute.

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

`definition` contém `sceneId`, `levelId` opcional (base por padrão), `duration` em
milissegundos e `objects`/`sounds`. Cada objeto declara `id`, `kind`, `options`, e
pode declarar `at`, `until`, `keyframes`, `mask` e `filters`. Tipos: `rect`, `circle`,
`ellipse`, `polygon`, `line`, `text`, `sprite`, `video`, `animatedSprite`.
Mídia usa `source: {path: 'assets/clip.webm'}` dentro do próprio pacote; atlas também
informa `frames`, `clips` e `fps`. URLs arbitrárias não são aceitas. Sons usam
`{trackId, at?, until?, gain?, loop?}`. São até 64 objetos, 8 sons, 64 KiB e 10 minutos
por definição, com até 32 trilhas de keyframes, 32 filtros, 16 fontes de mídia e
4 vídeos. Cada trilha aceita 64 keyframes, ou 63 quando um início diferente de
zero exige um quadro inicial de espera. Cotas locais de renderer e mídia continuam
valendo. Há até 4 apresentações ativas por módulo e 16 por campanha; a campanha
retém até 128 apresentações e 4.096 recibos no período de retenção de um dia.
Uma apresentação aceita até 100 membros para confirmação de preparação.

As audiências seguem `api.live`. `preparationMs` aceita 100–10.000 ms. O servidor
fixa `startsAt` e o prazo; `onUnready: 'start' | 'cancel'` decide o que ocorre sem
todas as confirmações dos membros elegíveis, inclusive os desconectados.
`lateJoin: 'seek' | 'restart' | 'skip'` define a entrada tardia; um reinício local
ainda termina com o período de execução definido pelo servidor. `play` retorna
`{id, state, revision, finished, pause, resume, cancel}`; os controles aceitam
`{expectedRevision?, requestId?}` e rejeitam revisão obsoleta. Reuse `requestId`
apenas para repetir o mesmo comando após perder a resposta. Reconexão recupera o
transporte persistido; troca de cena, perda de audiência e descarte encerram os
recursos locais. As descrições e recibos têm retenção de um dia.

`show.local` e `presentations()[i].local` informam preparação, falha e
`audioBlocked`. Autoplay bloqueado exige a interação com os controles de áudio
existentes. A negociação do relógio é repetida a cada 30 segundos durante a
apresentação e na reconexão; abas ocultas suspendem a execução local.

`clock()` negocia amostras com o servidor e retorna
`{offset, uncertainty, roundTrip, sampledAt}` em milissegundos. É sincronização
aproximada, sujeita à latência, decodificação, aba oculta e política de autoplay
do navegador; não promete alinhamento exato de amostras de áudio. O snapshot de
`presentations()` informa o estado autorizado e a posição calculada na leitura.

### Efeitos atravessando planos de andares

O recurso `live.spatialPresentations.v1` estende `api.live.play` com
`definition.spatial`. Todos os planos compartilham objetos, coordenadas XY,
timeline e reprodução de som:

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

Use de um a quatro planos de andares autorizados e distintos. Elevações usam as
unidades físicas da cena; limites e coordenadas dos objetos usam pixels da cena.
O servidor projeta somente a área visível a partir do andar selecionado pelo
destinatário, considerando superfícies, aberturas, paredes, alcance do observador e
névoa de origem/destino. Andares privados são excluídos antes da projeção. Jogadores
recebem o andar selecionado e sua máscara de visibilidade, sem a lista autoral de
planos nem identidades de andares privados. Um participante sem observador
autorizado não recebe o efeito espacial; o streamer não usa o observador de outro
jogador.

A cobertura usa uma grade conservadora de até 32 por 32 células e até quatro
observadores autorizados, com o orçamento existente de geometria. Aberturas
pequenas podem ser omitidas; não é visibilidade exata por pixel. Mudanças relevantes
de geometria, névoa, andar e observador invalidam o cache da projeção, sem
recalcular a visibilidade a cada quadro da animação.

`presentations()` expõe `projection.visible` para apresentações espaciais. Fechar
uma abertura ou perder visibilidade remove gráficos e som locais. A máscara do
servidor também recorta animação, máscaras e filtros autorais aos limites
autorizados. Uma apresentação cria uma única reprodução, mesmo onde planos
visíveis se sobrepõem. O som acompanha a elegibilidade visual; esse contrato não
calcula propagação entre andares. São projeções compartilhadas em planos
explícitos, sem trajetória Z contínua nem câmera 3D.

## Banco de dados

Registros que um módulo guarda em cada mesa: facções, áreas, anotações. As coleções e os campos são
declarados no manifesto:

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
const guild = await factions.insert({ name: 'Guilda dos Mercadores', reputation: 25 });
const { items, nextCursor } = await factions.find(
  { reputation: { $gte: 10 } },
  { orderBy: [{ field: 'reputation', direction: 'desc' }], limit: 25 });
await factions.update(guild.id, { reputation: 35 }, { ifVersion: guild.version });
```

| Comando | |
| --- | --- |
| `insert(data, {owner})` | O registro novo. `owner` é o id de um usuário, só em coleções com `read: "owner"` |
| `get(id)` | O registro, ou `null` |
| `find(filter, {orderBy, limit, cursor})` | `{items, nextCursor}`, 50 registros por padrão e até 100. Devolva `nextCursor` em `cursor` para a próxima página |
| `count(filter)` | Quantos o membro pode ler |
| `update(id, patch, {ifVersion, owner})` | O registro depois da mudança. Só mudam os campos dados, e `null` esvazia um campo |
| `remove(id, {ifVersion})` | Remove |

Um registro tem todos os campos declarados, com `null` nos vazios, e `id`, `version`, `createdAt` e
`updatedAt` (em milissegundos); com `read: "owner"`, também `ownerId`. `update` e `remove` precisam da versão que foi lida
e falham com `conflict` se ela mudou: leia de novo e decida.

**Os campos** são `string`, `number`, `boolean`, `timestamp` (milissegundos), `object`, `array` e as referências
`actor`, `token`, `item`, `scene` e `journal`, que guardam o id de um documento da mesa. Cada um aceita `required`; um texto
aceita `maxLength`, e um número, `min` e `max`. Um campo não declarado é recusado. Os únicos índices são os `unique`: dois
registros não podem repetir aqueles campos, exceto os vazios.

**Os filtros** comparam campos por igualdade, ou com `$in`, `$gt`, `$gte`, `$lt` e `$lte`; todos precisam ser verdadeiros.
`orderBy` aceita até 3 campos, e os vazios vêm por último. Textos são ordenados pelo código dos 100 primeiros
caracteres: maiúsculas antes, acentos depois. `object` e `array` não são comparados, e referências só por igualdade e `$in`.
Um filtro tem até cerca de 7.000 caracteres.

**Quem lê** está na coleção: `gm` (o padrão), `owner` (o mestre e o dono do registro) ou `everyone`. **Só o mestre
escreve.** Quem decide é o servidor: para os outros, um registro que não podem ler não existe, também em `count`. Uma
referência a um documento que este membro não pode ler chega como `null`, e filtrar por ela não encontra nada. Não
coloque o que os jogadores não podem saber nos outros campos de uma coleção que eles leem.

As mudanças não chegam sozinhas às outras páginas. Depois de escrever, avise com `api.live`.

**Uma versão nova** pode acrescentar campos opcionais e coleções e aumentar limites. Com outras mudanças, o pacote é
instalado normalmente, mas a coleção fica só para leitura nas mesas que já têm registros do formato antigo, e escrever falha
com `unavailable`. Mostrar registros antigos a mais pessoas é uma dessas mudanças.

Os registros continuam quando o módulo é desligado, atualizado ou removido. O dono da instalação os apaga em
**Administração → Campanhas → Dados de módulos**. Exportações, cópias e snapshots da campanha os levam, junto
com `api.storage.table`. Em uma campanha importada ou copiada, os registros têm ids novos, as referências apontam para os
documentos novos e os registros ficam sem dono.

## Execução persistente

A SDK 1.0 inclui `api.events`, `api.workflows` e `api.operations`. Elas usam
permissões nativas e estado persistido; os handlers do pacote continuam no navegador
de um participante autorizado. Recursos e limites estão em `api.capabilities().modules`.

### Eventos confirmados

`api.events.read({types, sceneId?, cursor?, limit?})` retorna
`{events, cursor, hasMore, baseline?}`. Abrir sem cursor captura a base autorizada e sua
continuação juntas. Com filtro de cena, a base inclui tokens, portas e combate
dos tipos selecionados. Tipos de documentos acrescentam `baseline.documents`
(até 100 revisões de no máximo 256 candidatos) e `baseline.documentsPartial: true`.
Complete o estado atual pelas APIs dos recursos e combine as revisões enquanto
consome o cursor capturado; essa lista limitada não enumera necessariamente todos
os documentos. Inscrições de workflows da campanha inteira também incluem
publicações autorizadas. O catálogo está em
`api.capabilities().modules.eventTypes`: `tokens.moved`, `tokens.created`,
`tokens.removed`, `tokens.changed`, `doors.changed`, `combat.changed`, `sheets.changed`,
`items.changed`, `journals.changed`, `scenes.changed` e `workflows.published`.
Eventos têm `id`, `type`, `schemaVersion`,
`operationId`, `occurredAt`, `resource`, `revision` e `data`. Coordenadas de movimento
usam a grade dos tokens; o trajeto aceito inclui início e fim. Um teleporte nativo
informa a posição final e `teleported: true`, sem representar o salto como caminhada; apenas mestres e controladores autorizados recebem o trajeto
armazenado. Fatos de portas e combate também filtram recursos ocultos.

`subscribe(filter, async page => {})` percorre essas mesmas páginas em ordem e retorna
`{ready, cursor, remove()}`. O consumidor deve terminar antes que seu cursor avance;
deduplique IDs ao repetir a leitura. A consulta periódica recupera fatos persistidos
após reconexão, inclusive várias transições entre leituras. Esses eventos não cancelam
um commit.

O diário começa quando uma base é aberta. A retenção tem limites de sete dias e
10.000 eventos por campanha; cada membro/módulo mantém até 128 continuações opacas.
Cursor expirado, removido por limite ou de outro escopo retorna `stale_context`;
abra uma nova base explicitamente. Inscrições não pulam histórico perdido em silêncio.
Permissões são verificadas a cada leitura. Um evento invisível não muda o cursor
retornado nem `hasMore` para aquele leitor.

O recurso `events.documents.v1` acrescenta fatos de documentos e configuração de
tokens. Eles contêm identidade e revisões do recurso, sem copiar fichas, conteúdo
de diários, dados de itens ou valores de configuração. Consulte a API normal do
recurso para obter sua projeção autorizada atual. Repetir o comando original não
publica outro fato; uma operação revertida por falha não publica nenhum. Gatilhos
nativos de blueprints têm um catálogo separado desses fatos confirmados; consulte
`api.blueprints.capabilities()` antes de compor um grafo.

| Fato | Recurso |
| --- | --- |
| `sheets.changed` | Ficha de ator ou ficha independente de token |
| `items.changed` | Documento nativo de item |
| `journals.changed` | Documento nativo de diário |
| `scenes.changed` | Documento de cena |
| `tokens.changed` | Configuração ou condições de token |

Um evento registra uma transição confirmada; não concede acesso nem substitui a
API normal do recurso por uma cópia de seu estado. Receber acesso depois não
revela transições privadas anteriores; perder acesso também retira esses fatos
das leituras seguintes. Use `onChange` para projeções atuais e eventos confirmados
quando as operações distintas entre leituras importarem.

Fatos de documentos usam `data: {change, version, sheetVersion?}`; `change` é
`created`, `updated`, `removed` ou `activated`. A base de metadados é parcial
independentemente da quantidade de recursos privados. A captura de um comando
permite no máximo 2.048 projeções de destinatários entre os estados anterior e
posterior; exceder o orçamento recusa o comando e desfaz suas alterações. O
catálogo cobre os comandos nativos declarados de documentos, gravações de fichas
(inclusive comércio nativo), configuração/condições de tokens e alterações diretas
de permissões. Importações em lote e cascatas de pastas não geram fatos por documento.

### Operações atômicas

`api.operations.commit({commands, preconditions?}, {requestId?, signal?})` é exclusivo do mestre nesta
entrega. Cada comando tem `key` única, `operation` e `payload` nativo. A lista permitida
é `actors.saveSheet`, `tokens.configure`, `tokens.addCondition`, `tokens.removeCondition`,
`database.insert` e `database.update`. Payloads do banco incluem `collection`.
Comandos de token recebem um único `tokenIds` e `expectedVersion`; configuração aceita
apenas `rotation` e `appearance`. Fichas e registros conservam suas revisões nativas.

Até 32 comandos e 1 MiB são confirmados juntos, incluindo recibos nativos. Qualquer
falha desfaz o lote. O resultado contém `id`, `results` por chave, `reversible` e
`revertedBy`. `get(requestId)` resolve uma resposta perdida. Repetir o mesmo pedido
com conteúdo diferente falha com `conflict`; os namespaces dos módulos são separados.

`revert(id, {requestId?, signal?})` cria uma nova operação apenas se todos os recursos
conservarem as revisões registradas. Gravação de ficha, configuração de token suportada
e atualização de registro têm inversos; inserções e condições tornam o lote não reversível
nesta entrega. Reversões não sobrescrevem mudanças posteriores silenciosamente.
Rolagens, uploads e ações de rede não são comandos de lote.

Recibos têm limites de 10.000 registros e 64 MiB por módulo/campanha. Atingir uma cota
retorna `limit` e desfaz a nova operação; não descarta o histórico existente.


Com `operations.preconditions.v1`, até 64 `preconditions` protegem recursos lidos
para calcular o lote, mesmo sem alterá-los. Cada uma informa
`resource: {kind, id}` e `expectedVersion`; os tipos são `actor`, `token`, `item`,
`journal` e `scene`. Actor/token também aceitam `expectedSheetVersion`.
Registros usam `{kind: 'record', collection, id}`. Storage do módulo usa
`{resource: {kind: 'storage', scope: 'table' | 'user', key}, expectedRevision}`,
com revisão nula exigindo ausência. O servidor verifica acesso antes das revisões,
dentro da transação de escrita. Um conflito exige reler e recalcular com um novo
ID de operação lógica. Repetir um lote já confirmado retorna seu recibo sem
reavaliar precondições que ficaram antigas após o commit.

### Workflows

Declare `workflows` no manifesto do pacote. Cada tipo nomeado declara `version`,
`coordinator` (`owner` ou `gm`), schema JSON de `input`, `steps` e `timeout` opcional
(segundos, padrão 3600, máximo 86400). São permitidos até 32 tipos com 64 etapas nomeadas
cada. A etapa declara `kind` (`checkpoint`, `ask`, `roll`, `commit`, `publish`) e `schema` opcional
para resposta/dados. Schemas aceitam restrições limitadas de objetos, arrays e escalares,
sem referências ou expressões regulares. Entradas, respostas e checkpoints têm até 64 KiB.

| Método | Resultado ou efeito |
| --- | --- |
| `start({provider, name, input}, options)` | Persiste um pedido, com identidade de repetição do chamador |
| `get(id)`, `list({name?})` | Estado autorizado ou até 100 execuções pendentes |
| `subscribe(id, handler)` | Atualizações de estado; retorna `ready` e `remove()` |
| `accept(id, {expectedVersion}, options)` | Mestre aprova pedido de jogador que exige sua coordenação |
| `respond(id, {stepId, expectedVersion, value}, options)` | Participante designado responde a uma etapa declarada |
| `cancel(id, {expectedVersion}, options)` | Dono ou mestre cancela o trabalho pendente |
| `register(name, async context => result)` | Registra o executor desta página; retorna `remove()` |

Um pedido de jogador que exige mestre aguarda `accept`. Registrar um executor não o
aprova. Apenas uma página detém a concessão renovável de 30 segundos. Uma nova geração
impede escritas da página anterior, inclusive de outro mestre. Desligar o módulo aborta
seu trabalho no navegador; checkpoints permanecem, e outro executor autorizado pode retomar.

O contexto expõe `id`, `input`, `checkpointValue`, `steps`, `signal`,
`checkpoint(stepId, data)`, `ask(stepId, {recipient, prompt, timeout?})`,
`roll(stepId, expression, payload?)`, `commit(stepId, batch)` e `publish(stepId, data)`. O handler reentra a partir
do estado salvo; repetir uma etapa concluída com os mesmos dados recupera seu resultado.
A rolagem nativa e o recibo da etapa são confirmados juntos, por isso trocar o coordenador
não rola novamente. Perguntas e respostas chegam ao participante e aos coordenadores;
checkpoints e resultados privados não são publicados automaticamente aos demais jogadores.
Expiração é falha, nunca aprovação. Uma declaração incompatível não retoma execução antiga.


Uma etapa declarada `publish` usa `context.publish(stepId, {value, audience, references?})`.
Audiências: `{owner: true}`, `{gm: true}` ou `{users: [userId, ...]}` (até 32).
`references` opcional contém até 32 recursos nativos `{kind, id}`. A publicação
imutável é confirmada junto com o recibo da etapa e retorna `{publicationId}`;
repetir a mesma etapa conserva a identidade. `get`/`list` expõem
`publications: [{id, stepId, schemaVersion: 1, value}]` autorizadas, sem revelar
checkpoints privados. Participação na audiência e acesso aos recursos referenciados
são reavaliados nas leituras e nos eventos confirmados `workflows.published`.
Destinatários apenas da publicação descobrem execuções por esses eventos ou pelo ID
da execução; `list` conserva seu escopo de pendências do coordenador/participante.
Uma leitura inicial de eventos que solicita `workflows.published` sem `sceneId`
inclui `baseline.publications` autorizadas, até o limite de página solicitado.

Operações de controle conservam até 256 identidades de repetição por execução. Reutilize
o mesmo ID e payload após perder a confirmação de aprovação, resposta, cancelamento
ou conclusão. Um cursor de evento expirado encerra a inscrição e exige nova base explícita.

Cada execução armazena até 1 MiB; o limite por módulo/campanha é de 10.000 execuções
e 64 MiB. O estado existente é preservado quando uma escrita excede o limite. Backups
completos do banco conservam execuções e recibos; copiar uma campanha não repete trabalho pendente.
Restaurar um snapshot de conteúdo invalida recibos e cursores antigos e encerra como
falha os workflows pendentes. IDs de recibo continuam reservados: a repetição falha
com `stale_context` em vez de reaplicar a operação aos documentos restaurados.

### Recuperação de notificações

Mutações nativas persistem a intenção de notificar na mesma transação. Após o commit,
o host envia projeções autorizadas atuais. Reconexão e heartbeats do socket repetem
entregas pendentes; o comando interno `recover_notifications` permite recuperação
de manutenção. IDs estáveis e recibos evitam repetir a mutação do domínio; a entrega
é pelo menos uma vez, sem promessa de entrega única. Clientes ainda devem deduplicar
fatos e atualizar o estado. Cada passagem processa até 100 entradas; tentativas
automáticas param após 20 falhas, com recuperação explícita por `--force`.
O limite é de 10.000 entradas pendentes por campanha, preservadas para recuperação
explícita; após sete dias elas também exigem `--force`. O histórico já entregue é
retido por sete dias. Uma fila cheia rejeita a nova mutação com `limit` e a desfaz.

## PDF

`api.pdf` abre PDFs com o leitor que a mesa usa nos diários: páginas, zoom e pesquisa.

```javascript
const pages = api.pdf.open({ title: api.t('Atlas'), source: 'atlas.pdf', page: 12 });

const atlas = await api.pdf.read('atlas.pdf');
root.append(await atlas.draw(1, { width: 600 }));
atlas.close();
```

| Comando | O que faz |
| --- | --- |
| `open({title, source, page, width, download, onPage, onClose})` | Uma janela com o leitor. Responde o mesmo que `api.screen.window`, e `{page, pages, ready, goTo(page)}` |
| `show(root, source)` ou `show(root, {source, title, page, download, onPage})` | O leitor dentro de um elemento do módulo, que define a altura. Responde `{page, pages, ready, goTo(page), remove()}` |
| `read(source)` | O documento, para um módulo que desenha o próprio leitor: `pages`, `text(page)`, `draw(page, {width})`, que responde um canvas, e `close()` |

`source` é um caminho no pacote, um endereço deste site, como o PDF de um diário ou um
[arquivo privado](#arquivos-privados), ou os bytes em `Blob` ou `ArrayBuffer`. `ready` termina
quando a primeira página está na tela e falha com `not_found`, `permission_denied` ou
`invalid_data`; o próprio leitor mostra o erro. `download: true` acrescenta um botão que salva o
arquivo.

## O restante

| | |
| --- | --- |
| `api.id`, `api.version`, `api.me` | O módulo, a versão da API e `{id, role}` com `gm`, `player` ou `streamer` |
| `api.t(text, params)`, `api.i18n` | As [traduções](#traduções) do módulo |
| `api.assets.url`, `text`, `json`, `bytes` | Arquivos do pacote, por caminho relativo |
| `api.assets.private` | Os [arquivos privados](#arquivos-privados) do pacote |
| `api.styles.load(path)` | Um arquivo CSS do pacote, para o [`.style()`](#estilos) |
| `api.table` | `present`, `presentation`, `search`, `lobby`, `updateLobby` |
| `api.capabilities()` | Uma cópia do contrato. Não concede nada |
| `api.onReady(fn)` | Roda uma vez, com a mesa aberta e a janela de entrada já fechada; na hora, se já estiver |
| `api.onStop(fn)`, `api.signal` | O fim do módulo |

### Arquivos privados

Os arquivos listados em `privateFiles` no [manifesto](modules.md#arquivos-privados) só chegam a quem
pode lê-los nesta mesa. `api.assets.private` tem os mesmos `url`, `text`, `json` e `bytes`, e
`list()`, que responde os caminhos que a pessoa pode ler agora. O endereço vale onde a página aceita
um:

```javascript
const mine = await api.assets.private.list();
if (mine.includes('art/castle.webp')) image.src = api.assets.private.url('art/castle.webp');
```

Um arquivo que a pessoa não pode ler falha com `not_found`. Quando ele segue um compêndio,
`api.compendiums.onChange` avisa a hora de consultar `list()` de novo.

### Traduções

```javascript
setup(api) {
  api.i18n.register({
    en: { 'greeting': 'Welcome, {name}' },
    'pt-BR': { 'greeting': 'Boas-vindas, {name}' },
  });
  title.textContent = api.t('greeting', { name: 'Arin' });
}
```

Um texto é procurado no idioma exato, no idioma base, em inglês e, por fim, vale a própria chave. O
inglês é obrigatório, e os marcadores precisam ser os mesmos em todos os idiomas. O catálogo pode vir
de `await api.assets.json('locales/messages.json')`. `api.i18n` tem ainda `locale`, `has(key)`,
`number(value, options)` e `onChange(fn)`. Catálogos pertencem ao seu módulo e não pedem permissão.
Os rótulos que o módulo dá a botões, janelas e seções aparecem como foram dados: traduza antes.

## Limites

40 botões e entradas de menu por módulo nas áreas, e mais 40 em cada janela; 12 ferramentas por
espaço de trabalho; 50 campos por formulário.

| Desenho | Um módulo | Todos os módulos de uma página |
| --- | --- | --- |
| Camadas | 8 | 32 |
| Objetos | 500, dos quais 256 imagens | 2.000 |
| Animações em andamento | 64 | 256 |
| Pontos de um polígono ou linha | 256 | |

| Banco de dados | Um módulo em uma mesa |
| --- | --- |
| Coleções | 16, com 4 índices cada |
| Registros | 10.000 por coleção, 32 KB cada, 16 MB ao todo |
| Escritas | 10 por segundo |

Um módulo mantém até 8 PDFs abertos.

Acima disso, o comando falha com `limit` ou `invalid_data`.
