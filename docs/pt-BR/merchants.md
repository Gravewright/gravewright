# Mercadores

[Documentação](../README.pt-BR.md) · [English](../en/merchants.md) · [Guia do usuário](user-guide.md)

Um mercador guarda itens, preços e dinheiro em uma campanha. Funciona com qualquer
sistema de jogo: o core armazena quantidades e valores e nunca lê uma ficha.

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

**Adicionar itens** procura nos itens da campanha e nos compêndios. Você também pode
arrastar um item de **Itens** ou **Compêndios** para a janela. Em cada um, defina:

- **Preço**, que começa em 0.
- **Quantidade**. O campo vazio significa que nunca acaba.
- **O olho**, que esconde o item dos jogadores.

Uma entrada ligada a um item da campanha o acompanha: renomear o item renomeia a
entrada. Excluir o item deixa uma cópia com o mercador. Entradas de compêndio são
copiadas ao serem adicionadas. Quando o sistema tem edições, o mercador mostra os
itens da edição selecionada e guarda os outros para quando ela voltar.

## O que os jogadores recebem

O servidor envia ao jogador somente mercadores abertos: nome, descrição, imagem,
dinheiro, porcentagem paga e os itens à mostra. Nunca envia mercadores fechados,
itens escondidos, quantos estão escondidos, nomes de arquivos de imagem ou os dados
dos itens. O jogador só abre a ficha de um item pela loja se tiver permissão para ler
aquele item. Streamers veem o mesmo que os jogadores.

## Integração

O domínio `trade` da [API pública](api.md#mercadores) lê e altera os mesmos registros.
Exportações, snapshots e clones de campanha incluem os mercadores, e as opções de
clone podem omiti-los com `trade: false`. O recurso adiciona a migração `0001_stocks`
de `gravewright_trade`.
