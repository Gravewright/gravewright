# Usando o Gravewright

[Documentação](../README.pt-BR.md) · [English](../en/user-guide.md)

## Contas e campanhas

Crie o primeiro proprietário em `/setup` e entre por `/login`. Outros usuários se cadastram em `/register`. O proprietário administra a instância e cria campanhas em `/inside`. A campanha também aparece como `container` nas rotas HTTP e `table` nas interfaces do navegador/tempo real.

O sistema nativo é **Gravewright PDF System**, com atores `character`. Convide jogadores usando o código da campanha; o mestre da campanha configura validade e máximo de usos e pode revogar códigos. Entradas bem-sucedidas de novos membros incrementam automaticamente o contador de usos. O vínculo permite acessar a campanha, enquanto permissões de documentos e cenas definem o que pode ser visto ou alterado. Um link de transmissão oferece acesso restrito de leitura e não equivale a uma conta de jogador.

Em **Sistemas** e **Módulos**, **Instalar** lista a versão mais recente, compatível e não revogada de cada pacote. Busca, categorias e paginação usam essa seleção.

## Alertas de atualização do VTT

O proprietário da instalação tem um sino ao lado do nome no cabeçalho da biblioteca. Um marcador dourado aparece quando existe uma release mais recente e verificada do VTT. Abra-o para comparar as versões instalada e disponível; **Ver atualização** abre a Administração diretamente na aba de atualizações. A instalação continua exigindo uma ação explícita do proprietário nessa aba.

A consulta não bloqueia a biblioteca. A página visível atualiza o indicador a cada cinco minutos, reaproveitando o cache de releases do servidor por 24 horas. **Verificar atualizações** na Administração força uma consulta nova e atualiza o sino imediatamente. Contas de jogadores não recebem alertas de administração da instância.

A aba de atualizações destaca o nome completo da versão instalada e carrega imediatamente suas notas incluídas no pacote, inclusive sem internet. Ela não possui seletor de canal. Quando há uma versão nova, seu nome e suas notas aparecem junto dos controles de instalação. As notas apresentam títulos, listas, código e links seguros; a interface em português usa a seção em português quando disponível.

## Preparar a mesa

Antes de entrar na partida, escolha **Abrir** no cartão da campanha e depois
**Gerenciar campanha**.
O [espaço do mestre](campaign-management.md) edita os mesmos registros sem iniciar
a conexão da mesa ou criar presença. Prepare painel, planos de sessão,
cronologia/calendário, colunas de missões e pré-requisitos, conexões, prévias de
jogadores e histórico/lixeira de diários. Cenas, fichas, arquivos e outras
ferramentas nativas continuam disponíveis nesse espaço.

1. Crie uma campanha e abra sua mesa.
2. Crie/importe uma cena de mapa e configure grade e visão inicial. **Tipo de grade** oferece quadrados, hexágonos verticais (uma ponta para cima) e hexágonos horizontais (um lado reto para cima). Nos hexágonos, o **Tamanho da grade** é a largura entre dois lados retos opostos. Para acompanhar uma grade impressa, abra **Mapear grade** nas configurações da cena e desenhe uma caixa em volta de três células em linhas e colunas diferentes. Nos hexágonos, os tokens encaixam nos centros, e as rotas e a régua contam hexágonos. **Ativar para jogadores** torna a cena visível e a transmite. Abrir uma cena em particular não a compartilha.
3. Crie atores, anexe fichas PDF quando necessário e coloque seus tokens na cena. Dados do ator e estado do token são relacionados, mas distintos; o token representa o ator em um mapa específico.
4. Prepare diários, materiais e recursos, concedendo acesso intencionalmente. Confira em uma sessão separada de jogador antes de compartilhar.
5. Convide os jogadores, use controles de lobby/prontidão quando habilitados e transmita a cena desejada.

As ferramentas incluem seleção, movimento, desenho, medição, paredes, neblina, iluminação, pings e efeitos. Permissões e ferramenta ativa determinam as ações disponíveis. O mestre pode preparar material oculto sem transmiti-lo. A renderização depende do WebGL do navegador e da complexidade da cena.

### Entrar no Map Builder

Como mestre da campanha, abra **Nova cena**. Escolha o fluxo conforme sua origem:

| Origem e objetivo | Ação | Resultado |
| --- | --- | --- |
| Uma imagem para usar diretamente como cena | **Enviar mapa** | Cena nativa com grade e visibilidade configuradas |
| Um mapa para construir ou continuar editando como projeto | **Map Builder** | Projeto editável; gerar a cena é uma ação separada |
| Uma imagem pronta para receber paredes, objetos ou comportamentos | **Map Builder → Biblioteca → Importar → Importar mapa pronto** | Fundo do projeto com elementos editáveis sobre ele |
| Um arquivo `.uvtt`, `.dd2vtt` ou `.df2vtt` | **Nova cena → Importar Universal VTT**, ou a importação do Builder | Cena nativa exclusiva do mestre; o caminho pelo Builder também cria um projeto editável vinculado |

Importar uma imagem não detecta paredes nem reconstrói suas camadas originais.
O importador do diretório de cenas cria somente a cena nativa. O importador do
Builder também cria o projeto vinculado. Use **Editar Cena** na
barra superior da mesa para abrir ou adotar a cena existente selecionada;
geometria nativa compatível permanece editável sobre o fundo. O
[guia do importador/exportador](universal-vtt.md) explica os campos aceitos e avisos.

Para criar o primeiro projeto no Builder:

1. Escolha **Nova cena → Map Builder** e nomeie o projeto no cabeçalho.
   Entrar no Builder preserva a cena atual dos jogadores.
2. Use **☰ → Configuração do mapa** para dimensões e tamanho da célula. A barra de
   opções abaixo do cabeçalho escolhe **Tiles** ou **Pintura** e reúne as opções do pincel.
3. Importe suas imagens em **Biblioteca → Importar assets** ou escolha um fundo de mapa
   pronto. Ajuste as dimensões da grade para corresponder à imagem.
4. Pinte pisos com o trilho de ferramentas à esquerda e adicione paredes, portas,
   objetos, luzes ou efeitos pelas categorias da biblioteca. A aba **Camadas**
   controla camada ativa, visibilidade, bloqueios e conteúdo. Selecione um elemento
   e use a aba **Seleção** para editar suas propriedades.
5. Aguarde o cabeçalho indicar que o projeto foi salvo. As edições salvam
   automaticamente; o botão de estado e **Ctrl+S** sincronizam imediatamente.
   Reabra o trabalho salvo por **Projetos salvos**, a seta ao lado do nome do mapa.
6. Use **Prévia** para conferir o mapa. Use **☰ → Testar comportamento** para um grafo
   de Objeto Inteligente disponível; o ensaio apresenta previsões sem confirmar
   efeitos na partida. Veja os objetos suportados no [guia do Map Builder](map-builder.md).
7. Escolha **Gerar cena** para criar uma cena nativa privada. Depois do vínculo,
   a ação do cabeçalho passa a **Atualizar cena**, aplicando novas edições à mesma
   cena. Um conflito de revisão interrompe a atualização para recuperação explícita.
8. Em **Cenas**, use **Ativar para jogadores** quando quiser compartilhar a cena.

Essas ações têm efeitos diferentes:

| Ação | O que altera |
| --- | --- |
| Salvamento automático / **Ctrl+S** | O projeto editável |
| **Gerar cena** / **Atualizar cena** | Imagem e recursos gerados da cena nativa |
| **Ativar para jogadores** | Visibilidade da cena e transmissão aos jogadores |

Se o salvamento falhar, mantenha a aba aberta e use os controles de recuperação.
**Recarregar projeto salvo** adota a versão do servidor; **Salvar uma cópia**
preserva o documento local com uma nova identidade de projeto. O rascunho do
navegador serve à recuperação, não substitui um backup. O
[guia do Map Builder](map-builder.md) cobre modos de desenho, remoção de assets,
camadas, Objetos Inteligentes, atalhos, limites e solução de problemas.

### Gerar ou decorar um mapa

**Masmorras Procedurais** cria um dos doze tipos de mapa editáveis. Só o piso
básico é obrigatório; ative ou desative outras superfícies e objetos, escolha uma
entrada externa para mapas fechados e ajuste a porcentagem de água quando a
variante permitir. Confira a prévia antes de aplicar: a aplicação substitui o
conteúdo do projeto atual e pode ser desfeita. Veja os
[mapas procedurais](map-builder.md#mapas-procedurais).

Com o [assistente do mestre](mcp.md) configurado, abra **☰ → Assistente do mestre**
no Builder para adicionar imagens, luzes e efeitos ou configurar Objetos
Inteligentes pelo catálogo e pelos nodes. O ComfyUI pode gerar imagens com
workflows aprovados quando o operador o configura. Gerar a imagem, posicioná-la
e atualizar a cena vinculada são etapas separadas. Confira o mapa antes de pedir
a atualização da cena. Edições concluídas sobrevivem ao tempo limite; peça ao
assistente para verificar o trabalho existente e continuar.

## Durante a partida

Jogadores só veem os controles de portas quando um token que controlam tem visão
da porta. Alcance de visão, paredes, elevação e névoa manual são respeitados; sem
um token apto, nenhum controle de porta aparece. A visibilidade acompanha o
movimento e as mudanças de visão do token. O GM mantém os controles. Para operar
a porta, o token do jogador também precisa estar a até uma célula; portas
trancadas precisam ser destrancadas primeiro.

No editor de uma luz, **Revelar visão** permite que a fonte revele sua área
iluminada aos jogadores, mesmo sem um token ali. O mesmo checkbox aparece em
shaders com **Emitir luz** acima de zero. Ele começa desmarcado, fica salvo na
fonte e respeita paredes que bloqueiam luz, alcance e direção. Desligar a fonte
ou sua emissão remove essa visão compartilhada; a névoa manual continua valendo.
Portas nessa área tornam-se visíveis, mas o alcance para operá-las ainda exige
um token do jogador.

Com a névoa manual, os jogadores não recebem nada do que está sob ela: tokens
(inclusive os próprios), portas, imagens, mapa e participantes do combate. O GM
continua vendo tudo, e um participante coberto aparece esmaecido na ordem de turnos.
O ponteiro do GM também some do tabuleiro dos jogadores enquanto está sobre a névoa.

Na escuridão total, os jogadores só recebem as portas, luzes, imagens e cartas que seus
tokens ou uma luz compartilhada conseguem ver. Enquanto um jogador arrasta um token,
os objetos novos aparecem quando ele o solta.

Como GM, selecione uma luz na camada Iluminação para ver seu raio no mapa.
Arraste a borda do círculo ou sua alça para redimensionar com prévia em tempo
real; soltar salva o raio e Escape cancela. Os alcances de luz forte e fraca
mudam proporcionalmente. A alça focada também aceita as setas (Shift aumenta
o passo). Luzes ilimitadas não têm contorno finito; defina um raio de luz fraca
finito no editor para usar esse controle. O contorno mostra o alcance configurado;
paredes e cones direcionais continuam limitando a iluminação real. Jogadores
não veem esses controles de edição.

O mesmo controle de raio está disponível ao GM para uma fonte selecionada na
camada Som. Arraste a borda ou a alça, solte para salvar ou pressione Escape para
cancelar. No editor da fonte, **Aumentar volume ao se aproximar da origem** ajusta
o volume pela distância dos tokens controlados. Desmarque para manter volume
constante dentro do raio; fora dele a fonte fica inaudível. A atenuação por paredes
continua valendo quando ativada. Fontes existentes preservam seu comportamento.

Abra **Mapas mentais**, **Pistas** e **Relógios** pelos ícones no dock inferior.
Passe o mouse ou foque um ícone para ver sua dica. O gestor de campanha mantém
essas ferramentas na barra lateral.

| Área | Finalidade |
| --- | --- |
| Atores e tokens | Dados de personagem, mapeamento PDF, posicionamento, movimento e estado visual |
| [PDF System](pdf-system.md) | Campos manuais em PDFs não editáveis, ações, fórmulas, modelos de mapeamento e exportação preenchida |
| [Relógios](clocks.md) e [pistas](clues.md) | Progresso e descobertas de campanha/cena, compartilhados com o gestor e mecanismos do MapBuilder |
| [Mercadores](merchants.md) | Uma loja com itens, preços e dinheiro, onde os jogadores compram e vendem |
| [Baús de tesouro](treasure.md) | Itens e dinheiro que os jogadores pegam ou dividem, em baús ou de criaturas mortas |
| [Mapas mentais](mindmaps.md) | Grafos de tópicos móveis, notas, conclusão e vínculos tipados; jogadores editores colaboram na mesa enquanto o mestre controla o acesso |
| Chat e dados | Mensagens, projeções privadas/do mestre suportadas, rolagens e presets |
| [Diários](journals.md) | Diários, missões, quadros de missões, tabelas ponderadas, anexos de imagem/PDF e referências a recursos da campanha |
| Áudio | Faixas, playlists, reprodução sincronizada e controles de som posicional |
| Cartas | Recursos de baralho, compra, mãos e estado das cartas na mesa |
| Combate | Turnos de encontro, iniciativa e efeitos |
| Compêndios | Pacotes reutilizáveis, controle de acesso e importações |
| Módulos | Extensões do navegador e superfícies sobrepostas/substituídas |

Consulte a [referência de notação de dados](../../gravewright/dice/grammar/notation/GRAMMAR.pt-BR.md) para expressões aceitas. O texto rico dos diários é armazenado como documento estruturado; o servidor filtra acesso a seções do mestre e materiais compartilhados. Exportações e capturas podem ter público diferente da mesa ao vivo, então selecione o conteúdo que compartilha.

Diários permitem capítulos vazios e subcapítulos. Cada página pode pertencer a
um capítulo ou a nenhum; remover um capítulo mantém suas páginas e subcapítulos.
Use o índice de páginas para organizar a árvore na mesa ou no gestor de campanha.

No texto editável do diário, digite **/** para inserir blocos ou **@** para abrir
o seletor de referências da campanha. A abertura verifica as permissões atuais
do destino; compartilhar o diário não compartilha um destino privado. Veja o [guia de
diários](journals.md) para destinos de páginas, referências indisponíveis e edição
pelos jogadores.

Áudio no navegador pode exigir uma interação antes de tocar. Se a mesa parar de atualizar, confira a conexão e reconecte; atualizar a página recarrega o estado autorizado. Mudanças nos módulos ativos podem exigir que clientes carreguem o novo conjunto antes de chamar extensões.

### Marcar um token como morto

O mestre clica com o botão direito no token e escolhe **Marcar como morto**, ou usa a mesma ação na lista de iniciativa. O token fica cinza sob uma marca, seu turno é pulado e a marca permanece depois do combate, até **Remover marcador de morte**. Escolha a marca da campanha em **Configurações > Mesa > Marcador de morte**.

## Preservar conteúdo

Exportação/importação, clonagem e snapshots são recursos nativos disponíveis a usuários autorizados. Arquivos completos de campanha incluem preparação, relógios, pistas, mapas mentais, modelos de mapeamento PDF e histórico/lixeira dos diários com seus arquivos retidos. Exportações portáteis removem permissões de usuários e omitem chat; snapshots também preservam acesso/chat para restauração. Exportações de recursos para compêndios omitem preparação e histórico. Esses arquivos não são backups completos da instância. Antes de restaurar snapshot ou substituir conteúdo, siga os procedimentos de [implantação](deployment.md).

Mapas, músicas, PDFs e outros uploads mantêm suas próprias licenças e titularidade. A licença do projeto não autoriza redistribuir livros ou mídias que não sejam seus. Módulos podem usar licenças diferentes; veja [licenciamento](../../LICENSING.pt-BR.md).

## Limitações atuais

- O host inclui o inglês. O pacote oficial Translator acrescenta português do Brasil e espanhol, e outros pacotes podem acrescentar mais idiomas. Inglês é o padrão quando não há preferência salva. Mudar o idioma da interface não traduz nomes, textos ou assets criados pelo usuário; sistemas instalados fornecem suas próprias traduções.
- O sistema PDF nativo não fornece tipos de itens; o backend genérico de itens não representa um editor/catálogo nativo completo.
- O carregador de extensões executa JavaScript na página principal. Instale código confiável; assinaturas não fornecem isolamento.
- O marketplace online exige catálogo e chaves confiáveis. Hosts gerenciados instalam atualizações pela Administração mediante solicitação do proprietário. Apps Django da biblioteca de módulos são ativados para todo o servidor e exigem reinício automático; módulos de navegador continuam vinculados às mesas.

Para desenvolvimento ou integrações, continue nos guias de [API](api.md) e [módulos](modules.md).
