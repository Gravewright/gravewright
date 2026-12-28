# Mapas hexagonais e hexcrawl: direção de design

[Documentação](../README.pt-BR.md) · [English](../en/hexcrawl-direction.md) · [Arquitetura](architecture.md)

## Estado e objetivo

Este documento registra as etapas combinadas para cenas hexagonais e para explorar uma
região hexágono a hexágono. Todas as etapas pertencem à 0.5.x. As etapas 1 a 3 estão
implementadas; as outras estão planejadas.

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
| 4. Conteúdo dos hexágonos | Terreno, nome, notas do mestre, pontos de interesse e ligações com diários, missões e cenas | Planejada |
| 5. Exploração | Hexágonos desconhecidos, avistados e explorados, em um registro único do grupo | Planejada |
| 6. Viagem | Token do grupo, custo e tempo da rota, confirmados pelo mestre, com registro do percurso | Planejada |
| 7. Encontros | Tabelas de rolagem dos diários por terreno ou região, com o resultado só para o mestre | Planejada |
| 8. Geração e sistemas | Terreno automático e um contrato para os pacotes de sistema acrescentarem suas regras de viagem | Planejada |

Na etapa 5, o servidor não envia nada sobre um hexágono desconhecido, e de um avistado
envia só o terreno.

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

Os controles estão no [guia do Map Builder](map-builder.md#projetos-hexagonais).

## Limites atuais

- Trocar o tipo de grade de um projeto não converte o que já está desenhado.
- Aplicar um mapa procedural quadrado em um projeto hexagonal deixa o projeto quadrado.
- O Universal VTT só descreve grades quadradas. A exportação avisa que a grade hexagonal
  não foi incluída.
- O tabuleiro desenha a grade até 200.000 hexágonos por cena.
- As áreas de efeito dos pacotes D&D 5e 0.3.0 e Old Dragon 2 0.1.0 atingem os tokens
  certos, mas encaixam a origem em células quadradas. Alinhá-la exige mudar os pacotes.
