# Mercadores

[Documentação](../README.pt-BR.md) · [English](../en/merchants.md) · [Guia do usuário](user-guide.md)

Um mercador guarda itens, preços e dinheiro em uma campanha, e os jogadores compram dele
e vendem para ele. Funciona com qualquer sistema de jogo. Quando o pacote do sistema
descreve onde suas fichas guardam dinheiro e itens, a troca também muda a ficha.

## Criar um mercador

Na mesa, abra **Painéis → Mercadores** e escolha **Novo mercador**. Somente o mestre
cria e altera mercadores. Cada campo é salvo quando você sai dele.

| Campo | Significado |
| --- | --- |
| Imagem | Uma imagem da campanha, escolhida na biblioteca ou enviada para ela |
| Dinheiro | Quanto o mercador tem. Os valores guardam duas casas decimais |
| Moeda | Até 12 caracteres exibidos depois de cada valor, como `PO` |
| Compra por (%) | A parte do preço do item que o mercador paga, 50 por padrão |
| Aberto aos jogadores | Os jogadores só veem o mercador enquanto isto estiver ligado |

Uma campanha pode ter até 200 mercadores, com até 300 itens cada.

## Abastecer

**Adicionar itens**, já aberto em um mercador vazio, procura nos equipamentos da campanha
e dos compêndios, com o preço de cada um. Classes, magias e ataques de criaturas ficam de
fora. Você também pode arrastar um item de **Itens** ou **Compêndios** para a janela, ou
escrever um ali mesmo, com nome e preço, em qualquer sistema. Em cada um, defina:

- **Preço**. Começa com o preço do próprio item, como `15 gp` ou `1.500 PO`, ou em 0 quando
  ele não tem. Acompanha o item da campanha até você escrever outro.
- **Quantidade**. O campo vazio significa que nunca acaba.
- **O olho**, que esconde o item dos jogadores.

Uma entrada ligada a um item da campanha o acompanha: renomear o item renomeia a
entrada. Excluir o item deixa uma cópia com o mercador. Entradas de compêndio são
copiadas ao serem adicionadas. Quando o sistema tem edições, o mercador mostra os
itens da edição selecionada e guarda os outros para quando ela voltar.

## Colocar no mapa

Arraste um mercador da janela, pelo cartão ou pela imagem, para o mapa. **Colocar no mapa**, o
alfinete na barra da loja, o põe no meio da tela. Um mercador pode ter vários lugares.

- **Dois cliques**, ou Enter no teclado, abrem a loja.
- O mestre o arrasta para mover. O clique direito tem o tamanho em células, **Aberto aos
  jogadores** e **Remover do mapa**; Delete também remove. O mercador continua existindo.
- O mestre vê um mercador fechado em cinza, com borda tracejada, e com opacidade reduzida
  aquele que os jogadores não veem por causa da névoa ou de células não exploradas.

O jogador só alcança um mercador que tem lugar onde o vê: no mapa em que está, aberto, e fora
da névoa, das células não exploradas e da escuridão total. Fora disso, o mercador também não
aparece em **Painéis**, e trocas com ele são recusadas. A distância não importa. Um mercador
sem lugar é alcançado de qualquer ponto.

## Comprar e vender

O jogador abre o mercador e vê duas colunas: **Comprar**, com o que está à venda, e
**Vender**, com o que o seu personagem pode vender. Quem tem mais de um personagem escolhe
qual deles negocia. O mestre vê **Venda**, para abastecer e definir os preços, e **Compra**,
para comprar os itens do personagem escolhido. Em uma janela estreita, uma coluna fica
abaixo da outra. Cada troca acontece na hora, sem aprovação do mestre, e fica
registrada no chat com personagem, item, quantidade e total.

- **Comprar** tira a quantidade do mercador e soma o preço ao dinheiro dele. O último item
  fica com quem comprar primeiro.
- **Vender** paga a parte do preço que o mercador oferece, arredondada para baixo. O
  mercador recusa o que não pode pagar. O item entra à mostra pelo preço cheio, junto com um
  idêntico, se houver. Em 0%, o mercador não compra.
- A troca só acontece pelo preço que o jogador viu. Se ele mudou, nada é trocado.

O que acontece com a ficha depende do sistema:

| Sistema | Compra | Venda |
| --- | --- | --- |
| Declara [regras de comércio](modules.md#regras-de-comércio) | O dinheiro sai da ficha e o item entra nela, junto com o lado do mercador, ou nada muda | O jogador escolhe entre os itens da ficha; o item sai e o dinheiro entra |
| Não declara | A ficha fica como está; a mesa a ajusta à mão | O jogador escreve o item, o preço e a quantidade; a mesa ajusta a ficha à mão |

Com regras de comércio, um item sem preço não pode ser vendido, e o que é vendido em
pacotes, como 20 flechas, sai pelo pacote completo. Trocas feitas por um mestre pela API são
registradas só para mestres. A ficha própria de um token desvinculado não negocia; a do
personagem, sim.

## O que os jogadores recebem

O servidor envia ao jogador somente mercadores abertos e ao alcance: nome, descrição, imagem,
dinheiro, porcentagem paga e os itens à mostra. Nunca envia mercadores fechados,
itens escondidos, quantos estão escondidos, nomes de arquivos de imagem ou os dados
dos itens. O jogador só abre a ficha de um item pela loja se tiver permissão para ler
aquele item. Streamers veem o mesmo que os jogadores.

## Integração

O domínio `trade` da [API pública](api.md#mercadores-e-baús) lê e altera os mesmos registros.
Exportações, snapshots e clones de campanha incluem os mercadores, e as opções de
clone podem omiti-los com `trade: false`. O recurso adiciona a migração `0001_stocks`
de `gravewright_trade`. Os lugares nos mapas são objetos de cena do tipo `stockPins` e não
exigem migração.
