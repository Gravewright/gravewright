# Classic Mode — disposable prototype

Abra `index.html` no navegador. Para abrir em português, use
`index.html?lang=pt-BR`; a opção de idioma também está na engrenagem inferior
esquerda. Não é necessário instalar dependências, executar o Django ou compilar.

Tudo está contido nesta pasta. O protótipo não usa APIs, banco de dados, sessões,
WebSockets, cookies ou armazenamento da aplicação. Os dados são fictícios e
ficam na memória da página; recarregar restaura o exemplo. Nenhuma alteração do
protótipo é enviada para uma campanha.

## Para experimentar

- As abas à direita abrem Chat, Personagens, Combate, Cenas, Diários e Itens.
- Arraste a divisória da lateral ou use as setas com a divisória focada.
- Os painéis laterais não têm cabeçalho de janela. O botão de minimizar fica
  junto às abas; a seta no mapa reabre a lateral na mesma aba.
- A logo abre uma cópia local da modal original do Gravewright, com Mesa,
  Sistema (somente leitura), Extensões, Preferências, Interface, Interação,
  Bandeja de dados e Atalhos. Configurações não ocupam a lateral.
- Arraste o mapa e os tokens. A roda aproxima/afasta no ponto do cursor.
- `V` seleciona, `R` mede, `B` desenha. Clique nas portas para abrir/fechar.
- Troque de camada no topo para experimentar paredes, portas e luzes locais.
- Envie mensagens e use a bandeja de dados. O comando `/r 1d20 + 4` também funciona.
- A rolagem demonstrativa aceita `NdM` e `NdF`, com um modificador inteiro opcional.
  Não replica toda a gramática de dados do produto. “Para o mestre” apenas marca
  uma mensagem no exemplo; não existe comunicação com outros participantes.
- Crie e renomeie registros fictícios, filtre diretórios e avance o combate.
- Na logo ou engrenagem, altere idioma, largura, ordem/visibilidade das
  ferramentas e painéis, atalhos e seleção de dados da bandeja.
- Compêndios também aparecem nas abas da lateral, com estado vazio.
- Visibilidade, cartas, áudio, imagens e bandeja de dados continuam em janelas
  próprias. Importe uma imagem local e clique nela para inseri-la no mapa.

A modal reutiliza o HTML renderizado e o CSS do menu real, com um adaptador
local. Preferências duram apenas até recarregar a página. Recursos que dependem
do servidor, como transmissão, instalação de extensões, permissões, sincronização
e compartilhamento de ponteiros, não são executados. Os controles de qualidade
visual e condições apenas demonstram a seleção; o canvas sintético não usa os
renderizadores da aplicação. As ferramentas usam os mesmos nomes, ícones,
agrupamentos e atalhos da distribuição, com operações locais demonstrativas.

O mapa é desenhado em canvas com geometria sintética. Os tokens, ícones,
definições de ferramentas e integração do Translator vêm de cópias locais da
distribuição. Não são importados arquivos do restante da instalação em execução.
`assets/catalogs.js` contém os catálogos oficiais existentes, sem dicionário de
tradução paralelo. Os textos de campanha e mensagens são conteúdo fictício.

## English

Open `index.html` directly in a browser; no dependencies, server or build needed.
Use `?lang=pt-BR` or the Interface tab in the logo menu for Portuguese;
English is the fallback.
This folder is self-contained. All sample state is in memory and resets on reload.
There are no application API, database, WebSocket or browser-storage writes.
Sidebar tabs/resizing, map navigation, drawing, doors, lights, chat, simple dice,
directories and combat controls work on synthetic data only. The dice demo
accepts `NdM` and `NdF` with an optional signed integer modifier. It does not implement the
host's full dice language or multiplayer/private-message delivery.

Sidebar panels have no window heading; minimize is beside their tabs. Only the
original dock directories become sidebar tabs, including an empty Compendiums
directory. The logo opens a local rendering of the existing eight-tab house menu;
System remains read-only. Visibility, cards, audio, images and dice remain separate
windows. A local image can be added to the sample map. Menu language, width,
tool/panel visibility and order, shortcuts and dice selection affect the prototype.
All preferences reset on reload. Server operations, package installation, sharing
and permission checks are not connected. Quality and condition choices only
demonstrate selection; the synthetic canvas does not use the host renderers.

Delete this folder when the study is no longer needed. It is not connected to
the production interface. See `assets/NOTICES.md` for reused assets.
