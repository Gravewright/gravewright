# Mapas hexagonais e hexcrawl: direção de design

[Documentação](../README.pt-BR.md) · [English](../en/hexcrawl-direction.md) · [Arquitetura](architecture.md)

## Estado e objetivo

Este documento registra as etapas combinadas para cenas hexagonais e para explorar uma
região hexágono a hexágono. Todas as etapas pertencem à 0.5.x e estão
implementadas.

O aplicativo oferece o mapa, o registro do que foi explorado e as ferramentas de
viagem. Regras de um sistema de RPG específico pertencem ao pacote do sistema.

## Regra de coordenadas

As posições continuam em **células**, como na grade quadrada. Na grade hexagonal, uma
célula é a distância entre os centros de dois hexágonos vizinhos, que é também a largura
do hexágono entre dois lados retos opostos. Por isso paredes, visão, luz, névoa, som e o
SDK de módulos mantêm suas unidades.

`gridType`, nas configurações da cena, é `square`, `hex-vertical` (uma ponta para cima)
ou `hex-horizontal` (um lado reto para cima). Uma cena sem essa configuração é quadrada,
então as cenas existentes não precisam de migração.

Um hexágono é identificado por coordenadas axiais `(q, r)`. A origem da grade é o canto
superior esquerdo da caixa em volta do hexágono `(0, 0)`. `gravewright/maps/hexgrid.py` e
`gravewright_maps/hex-grid.js` têm a mesma geometria para o servidor e o navegador, e
`tests/fixtures/hex-grid.json` confere os dois.

## Etapas

| Etapa | Escopo | Estado |
| --- | --- | --- |
| 1. Cena | Tipo de grade na criação e nas configurações, desenho, calibração sobre um mapa impresso | Implementada |
| 2. Tokens e distância | Encaixe, teclado em seis direções, rotas e réguas contadas em hexágonos, tamanhos de token, alcance de portas, névoa manual por hexágono | Implementada |
| 3. Map Builder | Projetos hexagonais e uma versão hexagonal do mapa-múndi procedural; masmorras continuam quadradas | Implementada |
| 4. Conteúdo do mapa | Regiões, nome, notas do mestre, pontos de interesse, ligações com diários, missões e cenas, e mapas dentro de mapas | Implementada |
| 5. Exploração | Células desconhecidas, avistadas e exploradas, em um registro único do grupo | Implementada |
| 6. Viagem | Token do grupo, custo e tempo da rota, confirmados pelo mestre, com registro do percurso | Implementada |
| 7. Encontros | Tabelas de rolagem dos diários por terreno ou região, com o resultado só para o mestre | Implementada |
| 8. Geração e sistemas | Terreno automático e um contrato para os pacotes de sistema acrescentarem suas regras de viagem | Implementada |

## Tokens e distância

- **Encaixe.** Com a grade visível, tokens de tamanho ímpar ficam no centro de um
  hexágono, e os de tamanho par, no encontro de três. Um token cobre os hexágonos cujo
  centro está a menos de meio tamanho do dele: 1, 3, 7 e 12 para os tamanhos 1 a 4. Alt
  mantém a posição livre, e trocar o tipo de grade não move nenhum token.
- **Teclado.** Uma ou duas setas alcançam os seis vizinhos. O eixo sem vizinho em linha
  reta alterna os lados, e segurar a tecla mantém o token na sua linha.
- **Distância.** Rotas de tokens e a linha da régua contam hexágonos e os multiplicam
  pelo valor por célula. Círculos, cones e retângulos continuam geométricos.
- **Portas.** Um token alcança as portas nos lados dos seus hexágonos e dos vizinhos.
- **Teleportes e cópias.** Um teleporte ocupa o primeiro lugar livre dentro da região, e
  uma cópia ocupa um lugar vizinho.
- **Colocação.** O navegador envia o ponto onde o ator foi solto com `snap: true`, e o
  servidor centraliza o token pelo tamanho da ficha.
- **Névoa manual.** A forma **Hexágono** pinta hexágonos inteiros, até 21 de largura.
  Cada pincelada é guardada como polígono, que cenas e ferramentas antigas já leem.
- **Ajuste à grade.** Shift leva as paredes aos cantos dos hexágonos. Imagens e o
  **Ajustar à grade** da régua usam os centros.

## Map Builder

- **Grade do projeto.** O documento do projeto guarda `gridType` só quando a grade não é
  quadrada, então projetos quadrados mantêm o documento de antes. `columns` e `rows`
  continuam sendo o tamanho do mapa em células, e os hexágonos são cortados nas bordas do
  mapa, como em qualquer cena hexagonal.
- **Pintura.** Cada hexágono pintado é um piso comum cuja forma são os seus seis cantos,
  aumentada em 0,015 célula para não deixar emenda entre vizinhos.
- **Imagens de tile.** Uma imagem cuja parte desenhada tem os quatro cantos vazios é um
  tile: ela se repete nos hexágonos, e não em quadrados, sem a margem transparente.
  `tileArtBounds` (`builder/hex-tiles.js`) e `_tile_bounds` (`builder_render.py`) têm a
  mesma regra.
- **Cena.** Gerar ou atualizar uma cena aplica nela o tipo de grade do projeto. Um tipo
  trocado só na cena é mantido enquanto o do projeto não mudar.
- **Mapa-múndi.** A receita aceita `gridType` apenas no tipo `world`. O gerador trabalha
  em quadrados, e cada hexágono recebe o terreno que está no seu meio. Biomas, costas,
  rios e fronteiras seguem hexágonos inteiros (`gravewright/maps/dungeons/hexes.py`).
- **Terreno automático.** O mesmo gerador dá um bioma a cada célula do projeto, e o editor
  pinta os da área que o mestre desenha (`builder/auto-terrain.js`). A semente e as outras
  configurações ficam em `terrain`, no documento.

Os controles estão no [guia do Map Builder](map-builder.md#projetos-hexagonais).

## Conteúdo do mapa

Em qualquer cena, o mestre tem uma segunda coluna de ferramentas ao lado da barra
esquerda: desenhar região, pontos de interesse, exploração, viagem, criar um mapa dentro e
mostrar ou esconder o conteúdo. Os jogadores têm ali só a viagem, nos mapas que a usam.

- **Terreno.** É pintado no Map Builder e chega à cena na imagem dela. A viagem lê no
  projeto qual terreno cada célula tem.
- **Regiões.** Um grupo de células com nome, cor, notas e um mapa. Uma célula
  pertence a uma só região, e desenhar sobre outra a reduz.
- **Células.** Cada hexágono ou quadrado pode ter nome, notas do mestre e até 20 pontos de
  interesse, tudo aberto pela ferramenta de pontos de interesse. Um
  ponto pode abrir um mapa e um diário ou missão. Uma célula sem nada escrito não é
  guardada.
- **Quem recebe.** Só o mestre. `GET /api/maps/<id>/hexes` responde 404 aos outros, e o
  aviso `maps.hexes` não é enviado a eles. Os jogadores leem só os nomes que o mestre
  mostra nas células exploradas.
- **Armazenamento.** As células são guardadas e enviadas em faixas
  `[r, primeiro q, último q]`. Na grade quadrada, `q` é a coluna e `r` é a linha, a partir
  de 0. `gravewright/maps/hexcrawl.py` tem as regras, e
  `gravewright_maps/hexcrawl/` tem a interface.
- **Troca de grade.** O conteúdo continua ligado às coordenadas `(q, r)`. Quadrados
  e hexágonos têm conteúdos separados (`square` em `HexRegion` e `HexPlace`): mudar o tipo
  de grade esconde o do outro tipo, que volta junto com ele.

## Exploração

O mestre liga a exploração em cada mapa, quadrado ou hexagonal, na ferramenta
**Exploração**. Há um registro por mapa, para o grupo inteiro
(`gravewright/maps/exploration.py`).

| Célula | O que o jogador recebe |
| --- | --- |
| Inexplorada | Nada: nem a parte da imagem do mapa |
| Avistada | A parte da imagem do mapa, escurecida, com o terreno pintado nela |
| Explorada | Tudo: tokens, objetos, paredes, luzes e os nomes que o mestre mostra |

- **Andar.** Um personagem de jogador explora as células por onde passa e avista as que
  estão até o alcance escolhido, de 0 a 10 células. O token do grupo também (veja
  [Viagem](#viagem)). Tokens ocultos e os outros tokens do mestre não exploram. O mestre pode desligar o registro automático e marcar só à mão.
- **Corrigir.** O mestre pinta células como exploradas, avistadas ou inexploradas, ou
  muda o mapa inteiro. Uma célula escondida esconde também o token do jogador que está
  nela, até o mestre mostrá-la de novo.
- **Nomes.** Cada região, célula e ponto de interesse tem um botão que mostra o nome aos
  jogadores. O nome só é enviado quando a célula está explorada, e de uma região vão só as
  células exploradas. Notas, ligações e nomes não mostrados nunca são enviados.
- **A quem pertence um objeto.** Um token está nas células que ocupa. Uma imagem ou um
  desenho está nas células cujo meio alcança. Uma parede na borda pertence às duas células.
- **Com névoa e escuridão.** As regras se somam: o jogador recebe o que a exploração, a
  névoa manual e a visão deixam passar. No combate, quem está fora das células exploradas
  não aparece na ordem de turnos.
- **O mestre** vê o mapa todo, com um véu sobre o que o grupo não conhece.
- **Armazenamento.** O registro fica em `Exploration`, separado para quadrados e
  hexágonos, e a configuração `exploration` da cena diz se ele está em uso. Desligar mantém
  o registro. Ele vai na cópia da campanha, mas não em uma cena importada de um compêndio.

## Viagem

O mestre liga a viagem em cada mapa, quadrado ou hexagonal, na ferramenta **Viagem**
(`gravewright/maps/travel.py`). Um token representa o grupo: no início, o de um personagem
de jogador, e o mestre pode escolher outro.

- **Rota.** Jogadores e mestre clicam nas células, e cada clique continua a rota pelo
  caminho mais barato. Clicar de novo na última célula, ou Backspace, desfaz o último
  trecho. Os pontos na linha marcam onde cada turno de viagem termina.
- **Decisão.** A rota do jogador espera pelo mestre, cuja ferramenta mostra uma marca. O
  mestre percorre um turno ou até o fim, ou recusa. O que sobra depois de um turno continua
  esperando. Mover o token à mão anula a rota. Só o mestre move o grupo por aqui.
- **Andar.** O token se move como se fosse arrastado, então a exploração, as regiões do mapa
  e as automações acompanham. Se uma automação o leva para outro lugar, o resto da rota é
  descartado.
- **Custo.** Entrar em uma célula de terreno aberto gasta um de movimento. Uma região pode
  definir o custo das suas células; sem isso, vale o do terreno. Zero é o que não pode ser
  atravessado.
- **Terreno.** Cada imagem, ou cor lisa, pintada no Map Builder é um terreno, e o custo dele
  vale em todos os mapas da campanha (`HexTerrain`). O tipo dele, como água ou bosque, é
  conhecido quando vem de um mapa-múndi ou do terreno automático, e o mestre pode escolher.
  Sem um custo próprio, o terreno tem o que o sistema da campanha dá ao tipo dele, ou um. Uma célula tem o terreno que está por
  cima no seu meio (`gravewright/maps/terrain.py`). Ele é lido ao ligar a viagem, ao
  atualizar a cena pelo projeto e quando a grade muda. Uma cena sem projeto não tem terreno:
  os custos vêm das regiões.
- **Tempo.** O movimento por turno é do mapa. A data e o número de turnos em um dia são da
  campanha (`TravelClock`), então são os mesmos em todos os mapas. O mestre pode definir a
  data ou deixar passar um turno ou um dia.
- **Registro.** Cada trecho e cada descanso é guardado com data, células e tempo
  (`TravelEntry`). A campanha guarda os últimos 500, e a ferramenta mostra 50.
- **O que o jogador recebe.** Os custos das células que conhece: em uma avistada, o do
  terreno; em uma explorada, também o da região. Nomes de terrenos e regiões não são
  enviados, e uma rota por células desconhecidas é medida como "pelo menos". Se algo que o
  jogador não conhece bloqueia a rota, só o mestre fica sabendo. No registro, o caminho e o
  nome de um lugar só aparecem enquanto o jogador pode ver aquelas células.
- **Cópias.** A viagem vai na cópia da campanha. Uma cena importada de um compêndio traz os
  custos, mas não o grupo, a data nem o registro.

## Regras do sistema

O aplicativo não tem regra de sistema. Um pacote de sistema acrescenta as suas de duas
formas, descritas em [regras de viagem](modules.md#regras-de-viagem).

- **Valores.** O manifesto do pacote dá o movimento por turno, os turnos em um dia e o custo
  de cada tipo de terreno. É de onde a campanha parte; o que o mestre define vence.
- **Controles.** O pacote mostra controles próprios dentro da janela **Viagem**, como testes
  de navegação, coleta e provisões, e escreve no registro o que eles fizeram. Jogadores só
  recebem as notas que o pacote mostra a eles.

## Encontros

Com a viagem ligada, o mestre pode dar ao mapa uma tabela de rolagem dos diários e uma
chance em porcentagem (`gravewright/maps/encounters.py`).

- **Onde.** Uma região ou um terreno pode ter a sua tabela e a sua chance. Cada uma das duas é
  procurada em separado: a da região, depois a do terreno, depois a do mapa. Chance zero torna
  o lugar seguro. Uma célula sem nenhuma tabela não tem encontros.
- **Quando.** O mapa é verificado a cada célula em que o grupo entra ou no fim de cada turno
  de viagem. Quando é por turno, o descanso também é verificado.
- **Interrupção.** Por padrão, um encontro para o grupo naquela célula, e o resto da rota
  espera. Sem isso, uma caminhada termina no décimo encontro.
- **À mão.** **Rolar encontro** rola para a célula onde o grupo está, qualquer que seja a
  chance.
- **A rolagem.** É a da própria tabela, com os seus pesos e as entradas já sorteadas. Uma
  tabela esgotada ou apagada não gera encontro no caminho.
- **Só para o mestre.** O resultado vai para o chat e o registro de viagem do mestre, mesmo
  quando a tabela é pública. O jogador não recebe o encontro, a tabela, a chance nem, em uma
  tabela sem reposição, que uma entrada saiu desse modo. Ele vê o grupo parar.
- **Cópias.** Os encontros vão na cópia da campanha. As regras sobre o que é um encontro
  pertencem aos pacotes de sistema.

## Mapas dentro de mapas

Um mapa pode conter outros: um mundo, um continente, uma floresta, uma masmorra. Cada
camada é uma cena, com tamanho, grade, tokens e névoa próprios, e qualquer tipo de grade.
`Scene.parent` registra qual mapa a contém (`gravewright/maps/layers.py`).

- **Lista de cenas.** Um mapa e suas camadas formam uma só entrada, que se expande. O
  menu da cena, como a coluna de ferramentas, cria um mapa dentro dela; o menu também move a cena para outro mapa e a separa.
- **Arrastar.** Na lista de cenas, um mapa solto sobre outro entra nele, e solto sobre uma
  pasta ou na parte vazia da lista sai do mapa em que está. Solto no tabuleiro, vai para a
  região sob o ponteiro, ou vira um ponto de interesse quando não há região ou ela já abre
  um mapa. O que não pode receber o mapa não é marcado: ele mesmo, as camadas dele e o que
  passaria do nível mais fundo.
- **Tipos.** Uma camada pode ser um mapa vazio, uma imagem, um projeto do Map Builder ou
  um arquivo Universal VTT. O projeto guarda o destino em `MapBuilderProject.layer`, e a
  cena entra no mapa quando é gerada.
- **Navegação.** Acima do mapa, o caminho vai do maior ao mais fundo já aberto, então
  subir não perde o caminho de volta. Cada seta lista os mapas dentro do anterior a ela.
  O nome de uma região abre o mapa dela.
- **Troca.** O mapa anterior fica na tela até o próximo ser desenhado, e some aproximando
  ao descer ou afastando ao subir. O mapa sob o ponteiro ou o foco é lido antes do
  clique, e cada mapa volta ao enquadramento em que o mestre o deixou na visita.
- **Ligação.** Ligar um mapa a uma região ou a um ponto faz dele uma camada, se ele ainda
  não estiver dentro de outro. Duas regiões podem abrir o mesmo mapa.
- **Limites.** Até 8 níveis, sem ciclos. As camadas ficam na mesma pasta; mover uma camada
  para outra pasta a separa. Excluir um mapa passa as camadas dele para o mapa de cima.
- **Jogadores.** `parentId` só existe no estado do mestre. Abrir uma camada não muda a
  cena dos jogadores; ativá-la continua sendo uma ação do mestre.
- **Navegação do jogador.** A opção da cena "Jogadores podem navegar até este mapa"
  (`playerNavigation` nas configurações, desligada por padrão) abre um mapa aos jogadores.
  De um mapa aberto, o jogador vai pelo caminho aos outros mapas abertos do mesmo mapa
  maior; em um fechado, não há caminho. O estado enviado ao jogador traz esses mapas em
  `layers`, com os nomes, e não menciona os fechados entre eles. O jogador continua lendo
  uma cena por vez (`gravewright/maps/audience.py`). Ativar uma cena, ou fechar o mapa,
  leva o jogador de volta à cena que o mestre escolheu. Um mapa com visibilidade "Somente o mestre"
  nunca fica aberto.

## Limites atuais

- Por mapa: 200 regiões, 5.000 células com anotações e 200.000 células conhecidas.
- Uma rota tem até 500 células, e uma campanha, até 128 terrenos; as células dos outros
  custam um.
- O terreno ignora decorações, como uma montanha posta como objeto sobre a grama, e as
  partes transparentes da imagem de um tile.
- Uma luz de uma célula explorada pode parecer atravessar uma parede que está em outra
  ainda desconhecida, porque o jogador não recebe essa parede.
- Trocar o tipo de grade de um projeto não converte o que já está desenhado.
- Aplicar um mapa procedural quadrado em um projeto hexagonal deixa o projeto quadrado.
- O Universal VTT só descreve grades quadradas. A exportação avisa que a grade hexagonal
  não foi incluída.
- O tabuleiro desenha a grade até 200.000 hexágonos por cena.
- As áreas de efeito dos pacotes D&D 5e 0.3.0 e Old Dragon 2 0.1.0 atingem os tokens
  certos, mas encaixam a origem em células quadradas. Alinhá-la exige mudar os pacotes.
