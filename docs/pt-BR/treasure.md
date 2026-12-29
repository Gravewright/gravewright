# Baús de tesouro

[Documentação](../README.pt-BR.md) · [English](../en/treasure.md) · [Guia do usuário](user-guide.md)

Um baú guarda itens e dinheiro que os jogadores pegam. Itens, imagem e lugar no mapa funcionam
como nos [mercadores](merchants.md), com qualquer sistema de jogo.

## Criar um baú

Na mesa, abra **Painéis → Tesouro** e escolha **Novo baú**. Somente o mestre cria e altera
baús. Os itens são adicionados como em um [mercador](merchants.md#abastecer), sem preço: cada um
tem uma quantidade de pelo menos 1 e um olho que o esconde dos jogadores.

| Opção | O que os jogadores veem |
| --- | --- |
| Nenhuma | Nada: eles não sabem que o baú existe |
| Visível enquanto fechado | O baú, seu nome e sua imagem, marcado como fechado |
| Aberto aos jogadores | A descrição, o dinheiro e os itens que não estão escondidos |

Um item fica escondido até você mostrá-lo, por exemplo depois de um teste. Os jogadores não são
avisados de que há algo escondido: um baú só com itens escondidos parece vazio para eles.

Mercadores e baús, somados, podem ser até 200 por campanha, com até 300 itens cada.

## Colocar no mapa

Arraste o baú para o mapa ou use **Colocar no mapa**. Ele é movido, dimensionado e removido como
um [mercador](merchants.md#colocar-no-mapa), e dois cliques o abrem. Sem imagem, o desenho mostra
se está fechado, aberto ou vazio. Sob a névoa, em células não exploradas ou na escuridão total,
os jogadores não o veem nem o encontram em **Painéis**. A distância não importa. Um baú sem lugar
é alcançado de qualquer ponto.

## Pegar o tesouro

Cada jogador pega o que quiser, sem aprovação do mestre:

- **Itens**, um ou vários de cada. O que é pego sai do baú, e o último fica com quem pegar
  primeiro.
- **Dinheiro**, qualquer parte dele.
- **Dividir** reparte o dinheiro igualmente. O botão mostra quantas partes são e de quanto; o que
  não divide fica no baú. O mestre também o tem.

O dinheiro é dividido entre um personagem de cada jogador: os que têm token no mapa em que os
jogadores estão ou, se ninguém tiver, todos. Um personagem de dois jogadores conta uma vez. Se as
partes mudaram desde que o jogador as viu, nada é dividido. Tudo o que é pego fica registrado
no chat.

Quando o sistema declara [regras de comércio](modules.md#regras-de-comércio), itens e dinheiro
entram nas fichas junto com o lado do baú, ou nada muda. Sem elas, a mesa ajusta as fichas à mão
e, se não houver personagem no mapa, o dinheiro é dividido entre todos os jogadores.

## Drops de uma criatura

Escolha uma **Ficha** no baú, ou arraste-a de **Atores** para a janela, e o baú se torna a lista
de drops daquela ficha: só uma lista, que os jogadores nunca veem e que não tem lugar no mapa.
Cada ficha tem uma lista de drops.

Quando um token da ficha recebe a [marca de morto](user-guide.md#marcar-um-token-como-morto), um baú aparece no canto dele, e um
clique o abre. A marca vale seja quem for que a coloque: o mestre, o combate, o sistema ou um
módulo.

- **Cada token tem o próprio saque**, copiado da lista na primeira vez em que é marcado. Cinco
  goblins deixam cinco saques, e pegar de um não muda os outros nem a lista.
- **Aberto aos jogadores** vem ligado ao escolher a ficha, para o saque poder ser pego na hora. Só
  com **Visível enquanto fechado**, o baú aparece fechado; sem nenhum dos dois, só o mestre o vê.
- **Itens escondidos** continuam escondidos em cada saque. Para revelar um, abra o baú na criatura
  e use o olho.
- **Tirar a marca** deixa o saque fora de alcance. Marcar o token de novo traz o mesmo saque, sem o
  que já foi pego. Se você excluir o saque, a próxima marca copia a lista outra vez.
- Os jogadores só alcançam o saque enquanto veem o token morto. Ele tem o nome do token, ou nenhum
  quando os jogadores não podem ler esse nome.

Alterar a lista não muda o saque de criaturas já marcadas. Uma lista sem itens e sem dinheiro não
deixa nada. Excluir um token exclui seu saque; excluir a ficha mantém a lista como um baú fechado.
Escolher **Nenhuma ficha** também devolve a lista a um baú fechado.

## Integração

O domínio `trade` da [API pública](api.md#mercadores-e-baús) lê e altera os baús. Exportações,
snapshots e clones de campanha os tratam como os mercadores. O recurso adiciona as migrações
`0002_chests` e `0003_drops` de `gravewright_trade`. Uma exportação sem atores e cenas deixa de fora
o saque dos tokens.
