# Arquitetura do frontend

[Índice da documentação](../README.pt-BR.md) · [English](../en/frontend.md) · [Referência da API](api.md)

O gerenciador de pacotes e a janela de progresso de atualização consultam chaves
em inglês por `createTranslator().t(...)`, como todo texto da interface. O host
contém apenas inglês: as traduções pertencem a pacotes de idioma, como o
Translator oficial, e `config/test_english_core.py` falha quando um idioma é
fixado no código. O texto gerado no servidor é traduzido por
`gravewright_web/messages.js`, que tenta primeiro a mensagem exata e depois a
mensagem com parâmetros que tem mais texto fixo. Ao alterar essas mensagens,
mantenha o inventário e as revisões de autoria do Translator sincronizados. Catálogos de
extensões continuam usando seus próprios namespaces de i18n.

A aplicação renderiza HTML Jinja2 no servidor, usa Datastar para sinais reativos e atualizações de fragmentos e executa controladores JavaScript nos espaços interativos. O tabuleiro usa PixiJS e possui pipeline próprio de fontes/build. Não existe um build único de SPA para toda a aplicação.

Os diretórios de compêndios usam rolagem contínua dentro das pastas e coleções existentes, sem paginação. Busca e filtros de tipo/fonte abrangem todo o índice autorizado. O corpo dos documentos é carregado somente ao abrir a prévia.

## Acompanhe a página pelo template

[`base.html`](../../gravewright/web/jinja2/gravewright_web/base.html) carrega CSS compartilhado, Datastar distribuído localmente e `gravewright_modules/frontend-api.js`, que cria o [cliente interno](#cliente-interno-das-telas). O ambiente `/inside` e a mesa de jogo estendem essa estrutura. [`table/page.html`](../../gravewright/table/jinja2/gravewright_table/page.html) compõe templates e carrega controladores de mesa, mapa, documentos, atores, dados e módulos.

Áreas úteis para começar:

| Local | Finalidade |
| --- | --- |
| `gravewright/web/jinja2/` | Estrutura compartilhada, páginas Inside e HTML reutilizável |
| `gravewright/accounts/jinja2/` | Templates de autenticação e configuração inicial da conta |
| `gravewright/web/static/gravewright_web/css/` | Variáveis visuais, estilos base e componentes |
| `gravewright/web/static/gravewright_web/inside/` | Controladores/estilos de contas, campanhas e administração |
| `gravewright/web/static/gravewright_web/windows.js` | Janelas móveis e redimensionáveis |
| `gravewright/web/static/gravewright_web/plain-http.js` | `crypto.randomUUID`, `crypto.subtle.digest` SHA-256 e `navigator.clipboard.writeText` para páginas abertas por HTTP fora do localhost, onde o navegador os remove; carregado antes de qualquer outro script, inclusive para os pacotes |
| `gravewright/web/static/gravewright_web/resource-cache.js` | Cópias no IndexedDB de projeções da mesa em cache; `signed-out.js` as apaga na página de entrada |
| `gravewright/table/static/gravewright_table/realtime.js` | Socket, assinaturas, fragmentos autenticados e eventos |
| `gravewright/modules/static/gravewright_modules/` | API de módulos, o que a executa e o cliente interno das telas |
| `gravewright/maps/frontend/` | Fontes editáveis de tabuleiro, paredes, tokens, iluminação, seleção e ferramentas |
| `gravewright/maps/static/gravewright_maps/workspace.js` | Integração do espaço de mapas |
| `gravewright/pdf_system/frontend/` | Fontes editáveis de mapeamento/controlador PDF |
| `jinja2/`, `static/` e `messages.json` de cada app | Interface, estilos e textos do domínio |

IDs e atributos `data-*` dos templates conectam controladores nativos e superfícies de extensão. Alterá-los pode afetar o controlador, sinais Datastar e montagem de módulos. Confira os três ao renomear seletores ou substituir painéis inteiros.

Mantenha os textos da interface focados em ações e estado. Não acrescente
introduções decorativas, descrições que repetem um título ou detalhes de
implementação, como os algoritmos dos mapas procedurais. Mantenha instruções dos
controles, permissões, erros e consequências de ações destrutivas onde necessários.
Estados vazios devem indicar o que falta e oferecer a ação correspondente.
Preserve descrições escritas pelos usuários e conteúdos de pacotes instalados.

Não acrescente parágrafos explicativos fixos ou avisos de tutorial às telas do
host ou dos sistemas. Prefira rótulos, contadores e resultados.

`modules/static/gravewright_modules/domain-api.js` expõe o contrato gerado às
páginas e aos módulos. `file-api.js` mantém bytes em
requisições multipart e retorna blobs autenticados; `global-api.js` reúne os
adaptadores de conta, campanha, administração e pacotes no ciclo de vida da página.
Cancelamento e permissões nativas são preservados. Veja o
[cliente interno](#cliente-interno-das-telas).

### Campos manuais no PDF

Veja o fluxo completo de jogadores e mestres no [guia do PDF System](pdf-system.md).
Esta seção identifica a implementação e seus limites de validação.

Na ficha do Gravewright PDF System, o mestre pode abrir um PDF e escolher
**Mapear campos**. Selecione texto, número, checkbox ou texto de várias linhas e
arraste um retângulo sobre a área da página. **Adicionar campo** cria um retângulo
pelo teclado. Selecione um retângulo para renomeá-lo, alterar seus limites em
porcentagens, arrastá-lo ou redimensionar seu canto inferior direito. As setas
movem a seleção um pixel de exibição (Shift: dez); Delete remove o campo e Esc
cancela um gesto. **Concluir mapeamento** retorna ao preenchimento. As alterações
são salvas automaticamente.

O mapeamento pertence ao personagem ou à cópia independente do token, à origem
do PDF e à página. Os campos acompanham o zoom e a exibição de páginas duplas e
convivem com os formulários nativos do PDF. Jogadores autorizados podem preencher
os campos; somente o mestre pode alterar suas definições. A sobreposição mantém
o arquivo PDF original intacto, inclusive ao baixá-lo. Excluir um retângulo
preserva seu valor armazenado. Campos de número e texto de uma linha também
podem ser escolhidos para as barras do token.

`pdf_system/frontend/manual-fields.js` contém identidades estáveis e geometria
normalizada da página exibida; `frontend/controller.js` combina as definições
manuais com os campos nativos. `static/gravewright_pdf_system/manual-editor.js`
cuida dos gestos, seleção e descarte. `pdf_system/manual_fields.py` valida até
256 definições entre as origens, limites, nomes, tipos e valores e restringe a
edição do mapeamento ao mestre pelo serviço normal de salvamento da ficha.
Mapeamentos omitidos são preservados para clientes anteriores. O controlador
gerado segue o pipeline existente de build dos assets de mapas.

O mestre pode dar dois cliques em um campo nativo ou mapeado manualmente, ou
focá-lo e pressionar F2, para abrir **Ações do campo** na modal existente da
aplicação. Escolha um valor do token, informe a fórmula e o nome da rolagem ou
use um dos seis modelos: d20, maior ou menor de dois d20, 2d6, d6 explosivo e
4dF. `@value` referencia o valor numérico atual do campo; um valor vazio vale
zero e caixas de seleção usam zero ou um. Fórmulas sem `@value` também funcionam
em campos de texto. Limpe a fórmula para remover a ação de rolagem. Vincular ou
desvincular uma barra do token preserva o valor atual do campo. Salvar valida o
candidato completo antes de atualizar a ficha exibida; Cancelar e Esc descartam
o rascunho.

As ações salvas aparecem como botões acima do PDF para editores autorizados.
Jogadores também podem dar dois cliques em um campo configurado; Alt+Enter
rola o campo focado. Para o mestre, o duplo clique continua abrindo a configuração,
onde **Rolar ação salva** executa a fórmula salva sem aplicar o rascunho. As
rolagens usam a [notação de dados](../../gravewright/dice/grammar/notation/GRAMMAR.pt-BR.md)
nativa, publicam no chat no contexto da cena atual e mantêm os recibos e as
tentativas de reconexão normais. Configurar uma ação não consome aleatoriedade.

`pdf.fieldActions` é opcional e contém até 256 definições de rolagem vinculadas à
origem e ao campo, com fórmula de 512 caracteres e nome de 48 caracteres. O
servidor compila as fórmulas pelo parser e compilador de dados, preserva ações
omitidas e rejeita alterações de quem não é mestre. `frontend/field-actions.js`
monta candidatos isolados para salvamento, preserva valores canônicos das barras
e expande a referência numérica limitada `@value`.
`static/gravewright_pdf_system/field-actions-editor.js` cuida do rascunho e do
descarte da modal.

**Campo de referência** insere `@{chave-do-campo}` em uma fórmula de rolagem ou
cálculo. O seletor mostra nomes legíveis; chaves manuais permanecem estáveis ao
renomear campos, e referências nativas mantêm o nome exato do formulário PDF.
O seletor escapa chaves e barras invertidas nesses nomes. Os valores das
referências são numéricos e seguem o limite existente de ±1.000.000.
**Fórmula do valor calculado** aceita aritmética determinística, comparações e
funções numéricas nativas com referências a outros campos. Limpe-a para voltar
à edição normal. Campos calculados são somente leitura e atualizam na ordem de
dependência. O servidor recalcula resultados a cada salvamento, rejeita ciclos,
inclusive por aliases das barras, e mantém o resultado canônico anterior quando
uma entrada fica temporariamente não numérica ou o cálculo falha.

`pdf.fieldBindings` registra endereços originais validados para as referências;
as substituições por barras usam o mapeamento atual do token. Somente o mestre
altera os vínculos ou `pdf.calculatedFields`. `formulas.py` e
`calculated_fields.py` validam e calculam no servidor; `frontend/formulas.js`
espelha o subconjunto determinístico para resposta imediata. Valores e vínculos
arquivados continuam disponíveis após remover um retângulo; o diagnóstico
identifica referências cujo campo visível desapareceu.

Durante o mapeamento, Shift/Ctrl+clique ou arraste um retângulo de seleção para
selecionar vários campos na página. A barra de ferramentas permite copiar,
colar, duplicar, usar seis alinhamentos, distribuir horizontal/verticalmente e
ativar encaixe em grade de cinco pontos. Ctrl+C/V/D e Ctrl+Z/Shift+Z oferecem as
mesmas operações. A barra fica em **Ferramentas de disposição**, inicialmente
recolhida em fichas estreitas e expansível por teclado ou toque.
Cada gesto é uma etapa do histórico, limitado a 50 etapas no
PDF atual. Desfazer restaura definições e mantém os valores atuais do personagem;
trocar de documento limpa o histórico. Cópias recebem novos UUIDs e remapeiam
fórmulas internas da seleção. `frontend/layout-editor.js` contém a geometria;
`layout-history.js` contém os estados das definições e identidades das cópias.

**Biblioteca de mapeamentos** abre os modelos da campanha para mestres. Salve ou
substitua o mapeamento atual, aplique um modelo à ficha aberta ou a atores
selecionados e importe ou exporte JSON versionado. Modelos contêm retângulos,
ações, cálculos, vínculos e geometria opcional do documento, sem PDFs, valores,
nomes de personagens ou mídia. Valores existentes são mantidos pela identidade
do campo e pelas barras canônicas; modelos não mesclam campos distintos pelo
nome visível. Snapshots independentes de tokens mantêm o próprio mapeamento,
exceto ao aplicar explicitamente um modelo àquela ficha aberta. A aplicação em
lote valida as revisões de todos os atores antes de gravar qualquer alteração.
IDs manuais já usados por outro PDF da mesma ficha geram erro de validação,
preservando os campos daquele PDF.

`MappingTemplate` e sua migração inicial pertencem ao `pdf_system`. As rotas
`/api/containers/<id>/pdf-mappings` verificam mestre, campanha, revisões e recibos
de operações. Os limites são 128 modelos por campanha, 100 atores por lote e
1 MB por importação JSON, além dos limites da ficha. Arquivos de campanha
incluem os modelos e validam seus pacotes portáteis na restauração. Alterar um
modelo exige nova aplicação para atualizar o personagem.

**PDF preenchido** baixa uma cópia separada e achatada de todas as páginas com
os valores atuais, incluindo campos nativos repetidos entre páginas. Usa o
PDF.js distribuído para renderizar a 144 dpi e grava
imagens JPEG em um contêiner PDF mínimo, preservando texto Unicode conforme
exibido pelo navegador. O original continua disponível separadamente. A cópia
não contém widgets editáveis nem conteúdo executável do PDF. A exportação
rejeita texto que não cabe no retângulo, complexidade excessiva ou resultado
acima de 100 MB e baixa somente após concluir todas as páginas. Aceita até
100 páginas, 16 milhões de pixels por página e 128 milhões por operação.
Fechar ou trocar o documento cancela o trabalho. O contêiner segue a estrutura
de imagens XObject e endereços em bytes do [ISO 32000-1](https://opensource.adobe.com/dc-acrobat-sdk-docs/pdfstandards/PDF32000_2008.pdf).

O botão **Diagnóstico do mapeamento PDF** verifica campos ou referências
ausentes, erros de cálculo, páginas inexistentes e diferenças de tamanho,
rotação ou identificação do documento. `pdf.sourceMetadata` mantém o descritor
esperado ao aplicar um modelo; abrir o PDF não o substitui silenciosamente.
O diagnóstico exibe rótulos autorais como texto e permite navegar até campos
ainda presentes. Exportar e diagnosticar não modificam o PDF original.

`node --test gravewright/pdf_system/frontend/*.test.js` cobre o modelo dos
campos; `manage.py test gravewright.pdf_system.test_manual_fields` cobre
persistência e autorização. O cenário isolado
`tests/e2e/pdf_manual_fields.py` exercita desenho, preenchimento, navegação,
campos nativos, cópias de tokens, papéis e Translator em inglês, português e
espanhol.
`manage.py test gravewright.pdf_system.test_field_actions` e
`tests/e2e/pdf_field_actions.py` cobrem configuração de rolagens, preservação de
valores das barras, entrega ao chat, rascunhos cancelados ou inválidos, permissões
e modais responsivas e traduzidas.
`manage.py test gravewright.pdf_system` também cobre modelos, cálculos,
metadados e restauração de arquivos de campanha. `tests/e2e/pdf_workbench.py`
exercita o fluxo combinado e abre/renderiza o PDF gerado pelo próprio PDF.js.

### Área do Map Builder

`GET /game/<campaign_id>/map-builder` renderiza
[`maps/builder.html`](../../gravewright/maps/jinja2/gravewright_maps/builder.html)
por `maps/builder.py`. A rota confere o vínculo atual de mestre e valida a
consulta opcional `folder` contra a campanha. O seletor de nova cena usa
navegação normal na mesma aba; o builder usa a estrutura base com controladores
próprios em `static/gravewright_maps/builder/`, sem montar o runtime da mesa,
assinaturas de cena ou a área de jogo da mesa. Os efeitos nativos usam a prévia
dedicada descrita abaixo.

O diretório de cenas da mesa lê o campo opcional `builderProjectId` da projeção
de mestre em `maps.services.state()`. Uma consulta de IDs limitada à campanha
resolve o vínculo atual do projeto com a cena; projeções de outros papéis não
incluem esse campo. A cena vinculada mantém a linha compacta e o mesmo ícone de
mapa, colorido com `--danger`, e oferece **Editar Cena** no menu de contexto.
**Configurações da cena** abre o formulário existente; a edição abre o Map Builder
para a linha escolhida. Shift+F10 ou a tecla de menu de contexto abre
o menu da cena focada. O menu usa o documento do diretório, inclusive em janelas
destacadas; a ação abre o editor na aba principal do jogo. O endpoint do projeto
confere novamente o papel de mestre e a campanha
ao carregar.

A entrada é uma operação de leitura. O `workspace.js` do Estúdio compõe os
controladores do editor, a navegação e os gestos de desenho. Seus módulos
vizinhos, servidos diretamente, possuem estas responsabilidades:

| Módulo em `static/gravewright_maps/builder/` | Responsabilidade |
| --- | --- |
| `project-persistence.js` | Recuperação/armazenamento de rascunhos, HTTP/CSRF, identidade dos recibos e fila de salvamento |
| `workspace-library.js` | Catálogo de assets da campanha, escolha de pincéis e controles de material |
| `workspace-import.js` | Modais de importação/edição de assets e ciclo de vida dos listeners |
| `inspector-controller.js` | Campos compartilhados da seleção, modais por seção e configuração de regiões/tochas |
| `object-menu.js` | Menu de contexto dos objetos, navegação por teclado e submenu de modelos |
| `interactive-presets.js` | Blueprints genéricos configuráveis e modal do catálogo de objetos |
| `shader-control.js` | Propriedades tipadas de shaders para edição, simulação e registros de Blueprints |
| `layer-controller.js` | Controles, conteúdo e seleção de camadas e listeners de arraste |
| `productivity.js`, `productivity-model.js` | Agrupamento, alinhamento atômico, modelos da campanha, áreas e pincel de objetos |
| `player-test.js`, `player-test-model.js` | Ensaio separado como jogador, passagem por áreas e solicitações de teste com rollback |
| `canvas-renderer.js` | Arte SVG, marcações de seleção e caches descartáveis de terreno/parede |

Os controladores recebem estado e callbacks explícitos, sem importar o workspace
nem compartilhar globais. Os testes de persistência importam sua factory pública,
sem extrair texto de funções do `workspace.js`. Um salvamento cujo dono foi
descartado não sobrescreve um rascunho recuperado ao receber confirmação tardia.
`model.js` possui a geometria em células e o histórico de desfazer, e
`viewport.js` possui a câmera SVG independente.
Listeners, captura de ponteiro, requisições e observação de tamanho terminam em
`pagehide`; a restauração pelo histórico remonta o editor. `builder_services.py`
possui as revisões de projeto por campanha, recibos de repetição, validação e
geração e atualização de cenas. Consulte [Map Builder](map-builder.md) para o formato do
projeto, a geometria nativa e os limites da imagem.

`newDocument()` cria uma camada genérica vazia com um UUID novo; o controlador
traduz seu nome inicial **Camada 1**. Não cria camadas por tipo de objeto.
A normalização da versão 3 preserva as camadas originais, inclusive uma lista
vazia após remover a última camada vazia. O servidor aceita essa lista apenas
sem objetos, e a geração do mapa vazio renderiza somente o fundo. Projetos de
versões 1/2 mantêm a conversão existente para a camada Base.

O seletor de modo no cabeçalho respeita `editingMode: "tiles" | "paint"`
opcional; a ausência usa Tiles sem mudar o projeto. Tiles e Pintura de terreno
compartilham camadas, objetos nativos, câmera e histórico. Cor/opacidade
existentes em `floor.paint` continuam renderizadas independentemente pelo SVG
e pelo raster, multiplicando cobertura da forma, transparência da textura e
opacidade. Escolher o novo pincel de terreno não reinterpreta esses estilos
anteriores nem converte a geometria existente. O chão mantém seus contratos de
camada e transformação.
SVG e Pillow usam antialiasing diferente em bordas coincidentes de contorno e
recorte; comparações de pixels mantêm o interior exato e isolam essa faixa da borda.

`floor-painter.js` controla gestos temporários de chão e aplica uma edição
completa por vez. `model.js` fornece a área percorrida pelo pincel, preenchimento
por família, captura de material e recorte atômico do chão. Fragmentos da prévia
mantêm UUIDs estáveis; gestos sem alteração não ocupam etapas de desfazer.
`floor-geometry.js` fornece contornos contínuos e recortes com o encaixe desligado,
seleção pela forma real e limites de complexidade do projeto e do raster.
O servidor valida o mesmo contrato opcional de forma do chão e gera a máscara
da união dos contornos menos os recortes, com antialiasing limitado.
`layer-model.js` conta o conteúdo das camadas e o move ou mescla preservando
identidades dos objetos e ordem de pintura.
Duplicar uma camada reutiliza a duplicação atômica de objetos com deslocamento
exato de uma célula em cada eixo, novos IDs e referências internas de Objetos
Inteligentes remapeadas. Limites do mapa, sobreposição global de portas e limites
do projeto podem recusar a cópia inteira. O isolamento é um filtro do editor;
a visibilidade do projeto e a geração nativa mantêm sua semântica existente.
Os controles de desenho ficam na barra de opções da ferramenta abaixo do
cabeçalho, e o canvas mantém seu espaço entre o trilho de ferramentas e o painel lateral.

Todos os tipos de elemento aceitam `name` autoral de até 120 caracteres. Nomes
opcionais continuam ausentes nos elementos antigos sem nome; regiões e shaders
mantêm nomes obrigatórios. O inspetor usa o rótulo Objeto vazio nos controladores
antigos sem nome. `element_names.py` valida tipo,
espaços, tamanho e NUL no servidor. Edições nativas, geração e atualização
vinculada preservam os rótulos sem trocar UUIDs ou alvos do Blueprint. Chão
estático continua na imagem rasterizada; superfícies dinâmicas levam o nome da
origem para a imagem nativa. O inspetor de Seleção possui um campo de nome por
elemento selecionado, e camadas, catálogos de comportamento e escolhas de
luz/porta priorizam os nomes definidos pelo autor.

As categorias da biblioteca são botões `data-builder-role` (mais o botão
`data-builder-dock-tool` de Região) que funcionam como um acordeão com uma única
categoria aberta: abrir uma arma sua ferramenta, e a lista compartilhada de
assets é movida para logo depois do cabeçalho aberto, de modo que a leitura e a
ordem do Tab a acompanham. Trocar de ferramenta aplica a propriedade em foco
antes de devolver o foco ao canvas. Busca, filtro, categorias e rodapé de
importação mantêm o layout estável quando a biblioteca de luzes/efeitos nativos
substitui os cards de imagens.

As abas do painel lateral (Biblioteca, Camadas e, enquanto há algo selecionado,
Seleção) são vinculadas aos seus tabpanels. Cada aba mantém sua posição de
rolagem; setas, Home e End navegam pelas abas visíveis. Configuração do mapa e
Revisão da cena abrem no mesmo painel sob um cabeçalho com botão de fechar;
fechar volta à aba anterior e devolve o foco a quem abriu (o menu ☰ ou o tamanho
do mapa na barra de status). Os ajustes do pincel ativo ficam na barra de opções,
e a ajuda detalhada do pincel é uma seção expansível ao lado dos botões de
histórico. Navegar ou rolar os painéis não altera o projeto salvo nem seu histórico.

A repintura Tiles compara o material de chão visível por cima antes de substituir
a cobertura. Uma célula igual ou um traço livre inteiramente igual preserva os
registros de origem, sem sortear novamente variações válidas da família nem
adicionar histórico. A cobertura considera a união de vários pisos e seus
recortes; outro material acima deles impede a correspondência. Gestos com
encaixe filtram cada célula igual individualmente. Gestos livres mistos
substituem toda sua área, preservando a geometria fora dela. A prova de cobertura
tem um orçamento limitado de trabalho geométrico e recusa a operação inteira
quando ele é excedido. A Pintura de terreno usa sua própria representação de
pincel radial em vez da composição uniforme anterior de `floor.paint`.

### Pintura de terreno no Map Builder

`terrain-painter.js` controla um gesto circular temporário, carimbos espaçados
por distância e acúmulo parado a cada 50 ms. Aplica uma entrada `floor.brush` por
gesto concluído e encerra o timer ao cancelar, concluir ou descartar. O workspace
possui a captura de ponteiro, tamanho compartilhado, controles de modo,
histórico e renderização; trocar de ferramenta ou modo cancela o traço ativo.
Tiles continua usando `floor-painter.js` e sua semântica de substituição e
gestos sem alteração.

`terrain-brush.js` e `maps/terrain_brush.py` calculam o mesmo kernel radial nos
centros absolutos dos pixels. A dureza define um centro uniforme com queda
linear até o raio; a transparência dos carimbos acumula com arredondamento
inteiro limitado na composição. A origem guarda pontos normalizados locais,
raios horizontal/vertical, dureza e operação paint/erase na caixa do chão.
A textura mantém a fase e a rotação existentes no espaço do mapa; o pincel
fornece a cobertura.

Uma entrada de borracha aplica destination-out somente aos pisos anteriores da
mesma camada. O SVG envolve a camada acumulada na máscara; o Pillow mantém uma
superfície RGBA separada para a camada. Pintura posterior fica fora do alcance
da borracha anterior. Mesclar uma camada superior com borrachas sobre outra
inferior com pisos é recusado, mantendo esse isolamento.
`terrain-render.js` guarda imagens temporárias de máscara
pela assinatura da origem e libera o cache na limpeza/descarte; elas não são
assets de imagem da campanha. Limites restringem carimbos por traço/projeto e o
trabalho real de pixels por carimbo antes da alocação do raster, recusando
operações grandes demais de forma atômica.

As referências oficiais [TerrainBrush do Dungeondraft](https://megasploot.github.io/DungeondraftModdingAPI/reference/TerrainBrush/)
e [Terrain](https://megasploot.github.io/DungeondraftModdingAPI/reference/Terrain/)
orientaram a separação entre tamanho/intensidade do pincel e superfície de
terreno. O Gravewright implementa e salva seu próprio contrato de pincel radial.

Shift e arrastar com o botão esquerdo redimensionam o pincel de chão usando a
distância horizontal na tela (40 pixels por célula). A guia ancorada acompanha
o encaixe Tiles ou o raio contínuo do terreno. Concluir atualiza apenas
preferências do editor; Escape restaura o tamanho anterior sem gravar origem
ou histórico.

`native-effects.js` adapta o builder aos mesmos catálogos de luz, partículas e
shaders da mesa. O bundle pequeno `builder-catalog.js` fornece predefinições sem
iniciar WebGL; `builder-native.js` é carregado quando há fontes visíveis. As
entradas editáveis são `frontend/native/builder-catalog.js` e
`frontend/native/builder-preview.js`. A última reutiliza `PixiBoardRenderer` e
`SceneLayers` numa camada transparente sincronizada com a câmera SVG e a
geometria das paredes. Camadas ocultas/vazias, página oculta e descarte liberam
recursos de renderização e animação. Os efeitos nativos ficam separados do raster
gerado.

`frontend/native/builder-editors.js` hospeda os mesmos widgets `LightEditor` e
`EffectEditor` usados no jogo sobre um rascunho separado do builder. Seu
adaptador `builder-editor-model.js` converte os nomes dos raios de luz e resolve
referências compactas de presets para editar GLSL sem expandir uma origem
inalterada. Os rodapés transacionais dos widgets ficam ativos somente nesse
host; o salvamento automático do jogo continua disponível em seu host normal.
Validação e prévia do rascunho nunca chamam comandos de cena. Salvar devolve um
candidato ao `workspace.js`, que verifica se o objeto permite edição e aplica
uma etapa ao histórico do projeto. Cancelar/fechar libera timers da prévia,
validação de shader e qualquer prompt interno, preservando projeto e cena ativa.

`static/gravewright_maps/wall-editor.js` e o template `wall_editor.html`
compartilham a janela de configuração com o controlador de paredes da mesa.
Seu host no builder grava os ajustes nativos opcionais de
aparência, canais, elevação e descoberta na parede/porta de origem. As janelas
de comportamento de Objetos Inteligentes de portas e alavancas continuam
separadas da configuração da barreira física.

`builder/torch-model.js` vincula uma decoração às luzes e efeitos nativos do
projeto. Mecanismo e chama são independentes; a prévia aplica o quarto de volta
e controla os componentes ativos sem reescrever coordenadas de autoria.
`model.js` expande a seleção composta uma vez nas transformações e cópias;
`object-removal.js` concilia vínculos e referências de luz dos Blueprints de
forma atômica. Botões de componente reutilizam `builder-editors.js` e conservam
a seleção da tocha. Na mesa, `lever-controls.js` atende alavancas e tochas;
`image-components.js` projeta os objetos vinculados nas prévias de imagem e
seleção sem recriar recursos da GPU. O domínio `torches.py` valida propriedade
na cena, aplica transformações e estado da chama e mantém as operações do
conjunto nas transações dos comandos de mapa.

Os nós V2 `all`/`any` são valores booleanos puros com entradas `a`–`d` e saída
`result`. Entradas conectadas são avaliadas em ordem fixa sem interrupção
antecipada; menos de duas retorna Falso. Valores compartilhados são memorizados
somente no evento atual. Python e JavaScript validam tipos booleanos, uma origem
por entrada e limites de ciclo/tamanho. O catálogo agrupa os nós em Lógica e o
cartão mostra a quantidade de conexões; simulação e registro do mestre mostram
os resultados avaliados.

`builder/region-model.js` cria retângulos nomeados em células e a predefinição
explícita de placa ligada à porta. Regiões participam da seleção, camadas,
cópias e histórico do projeto, mas não da imagem ou prévia do jogador.
`regions.py` deriva a ocupação privada dos comandos validados de token na mesma
transação; `zones.py` estabelece a ocupação sem eventos durante edição. A modal
nativa em `features/regions` mostra estado/quantidade ao mestre e edita a zona.

`blueprint-editor.js` edita um rascunho privado de porta, alavanca, tocha ou região por meio do helper
compartilhado `mountModal`; `blueprint-model.js` valida conexões e simula o evento
selecionado localmente. O editor usa DOM/SVG nativos, sem biblioteca de grafos:
os nós continuam elementos focáveis sobre um plano deslocado e escalado, e a
rolagem nativa causada pelo foco é incorporada a essa câmera. Seu histórico de
desfazer próprio cobre somente o rascunho aberto e termina com a modal. Salvar
aplica uma operação de desfazer ao projeto. Portas
geradas mantêm o `door_state` nativo, e imagens de alavanca mantêm `lever.state`;
`blueprint_runtime.py` executa efeitos dentro
da transação e do recibo do comando de mapa existente, que também registra uma
execução só para o mestre exibida por `automation-log.js`, a janela Automação da mesa. Luzes e sons usam seus
domínios e transporte em tempo real atuais. A projeção do público inclui somente
a aparência ativa, mantendo grafos e imagens inativas privados para o mestre.

`blueprint-templates.js` captura modelos reutilizáveis da campanha, substituindo
somente campos de recursos tipados por vínculos e expondo parâmetros escalares
permitidos. Aplicar uma cópia resolvida é uma operação no histórico do rascunho,
sem dependência futura do modelo. `scene-network.js` deriva relações dos mesmos
grafos de cada elemento, mostra até 40 cartões por página e abre o editor já
existente. `blueprint_network.py` salva regras nativas com revisões de objeto e
projeto e recibo vinculado ao conteúdo, traduzindo referências para a fonte do
Builder na mesma transação. A visão da rede não executa regras.

`builder_dynamic.py` promove pisos/paredes marcados explicitamente a planos de
imagem nativos com máscaras; mapas comuns continuam incorporados à imagem.
Grupos ordenados de pintura/borracha preservam o alfa do piso;
`surface-material.js` amostra materiais substitutos no referencial original da
textura e `surface-group.js` compõe os planos quando mudam, fora do loop de
quadros. As imagens geradas pertencem à cena e ficam fora da biblioteca.
Visibilidade e material mudam o estado durante o jogo sem criar arquivos.
Limites controlam superfícies promovidas, pixels, bytes e trabalho de cache.
A preparação serializa o trabalho dos rasters dinâmicos/base e libera cada
buffer PNG após gravar o artefato da operação, antes de abrir a transação de escrita.
Ações repetidas de material de parede compartilham um cache limitado por comando.
A importação valida os novos metadados, o orçamento agregado de buffers e a
propriedade da cena sobre arte/máscaras geradas. A entrega de arquivos revalida
essa propriedade para quem não é mestre; o renderer calcula o orçamento de todos
os grupos antes de alocar buffers.

`blueprint_world.py` valida públicos de apresentação e transporte na mesma cena
dentro da transação do comando existente. Eventos `automation.presentation`
filtrados por destinatário são enviados após o commit e revalidados na entrega.
`automation-presentation.js` exibe texto autorado com `textContent`, abre a janela
nativa de diário e elimina repetições de IDs recentes. O foco de câmera só atua
na cena visualizada e exige uma preferência por perfil/dispositivo, desativada
inicialmente. O teleporte usa o token original do gatilho autenticado, valida
espaço livre para toda sua área na região de destino e processa a presença de
chegada depois de persistir os objetos da ação atual. Uma trava de chegada
persistente impede voltas até o token sair da região; navegação de cenas e
composição do grupo permanecem as mesmas.

Imagens enviadas como **Objeto** podem virar Smart Objects diretamente: escolha
**Editar nós** no menu de contexto ou **Objeto inteligente** nas propriedades de
Comportamento. Dois cliques com o botão esquerdo também abrem o editor, tanto em
Seleção quanto em Objetos, sem colocar outro objeto. Arrastar continua usando a
ferramenta ativa.
A primeira abertura cria um Blueprint vazio que herda a imagem, preservando a
identidade, a imagem, a camada e a geometria do objeto. Estados e nós podem ser
configurados livremente, com os fluxos existentes de salvamento automático e
geração da cena. Reabrir um Smart Object mantém seu comportamento autoral.
Os modelos prontos continuam opcionais.

O **Catálogo de objetos interativos** na seleção do Builder, **Modelos prontos**
no menu de contexto do objeto e o **Catálogo de objetos** do editor de nós
compartilham 14 Blueprints editáveis de mecanismos genéricos. Os modelos cobrem
interruptores, baús, passagens secretas, livros, altares, armadilhas de aviso,
sinos, placas de pressão, pedidos de dados, ativação/conclusão de missões,
placas de entrada, interruptores temporizados e botões de porta. A modal de
configuração oferece som/volume e imagem do estado ativo opcionais; opções
desmarcadas não geram nós de som nem substituição de imagem. As imagens de estado
vêm apenas de assets de Objeto e o estado inativo restaura a imagem original.
Aplicar um modelo preserva a identidade e a geometria; substituir um
comportamento autorado exige confirmação na modal da aplicação e pode ser
desfeito. A armadilha avisa na entrada enquanto armada, sem aplicar dano
específico de um sistema de RPG. As opções de Comportamento no inspetor abrem a
mesma configuração. As modais de propriedades reutilizam os controles do
inspetor e salvam pelas operações e pelo histórico existentes.

O nó `requestRoll` do Blueprint V2 armazena uma `expression` de dados validada
(até 512 caracteres), `label` (até 48), `visibility` (`public` ou `gm`) e
`audience`. O público pode ser quem interagiu, todos os jogadores, um jogador ou
usuários escolhidos. Um jogador usa o escopo compatível `users` com um UUID.
Os destinatários autorizados recebem uma modal nativa e escolhem **Rolar**;
o serviço normal de dados valida e publica o resultado no chat. O UUID do evento
identifica a mesma rolagem por usuário entre tentativas e abas, mantendo a cena
de origem. Streamers não recebem pedidos de rolagem. A ação continua
imediatamente: ela não cria ramificações com base no resultado.

**Abrir diário** usa o contrato existente `showHandout` para diários, missões e
quadros de missões, sem conceder acesso de leitura. `setQuestStatus` armazena o
`journalId` de uma missão e um dos estados `draft`, `available`, `active`,
`completed`, `failed` ou `archived`. O servidor valida campanha e tipo e aplica
a ação fixa autorada pelo mestre pelo serviço de diários, dentro da transação
do mapa; os jogadores não recebem permissão de edição do diário. Ensaios mostram
alterações de missão e pedidos de dados sem persistir diários nem abrir janelas
para jogadores. Modelos, referências adiadas e arquivos de exportação preservam
esses vínculos e os rótulos de rolagem autorados.

Blueprint V2 `elementGroup` é um conjunto puro tipado e ordenado: `name` (1–80
caracteres), `memberType` (`element`, `light`, `sound`) e de 1 a 32 UUIDs únicos
em `targetIds`. A saída `targets` se torna `elementset`, `lightset` ou `soundset`.
`lightReference.targetId` produz `light: light`; `soundReference.trackId` produz
`sound: sound`. O `reference` legado conserva o ID de saída `door: element` e
também alcança imagens nativas comuns, cujo estado é null. Paredes/chão
incorporados à imagem ficam fora do contrato. `acceptsDataType(port, type)` usa
`acceptedTypes` nas portas Alvo: ações de elemento aceitam elemento/conjunto,
ações de luz/som aceitam o recurso/conjunto correspondente, e transformações
aceitam elemento/luz ou seus conjuntos. Ler propriedade continua individual.
Um Alvo conectado substitui o vínculo de recurso legado ou o próprio elemento;
UUIDs ausentes ficam conectados e são ignorados/registrados, sem redirecionamento.
A ordem é explícita e cada ação expandida conta no limite de ações existente.

`move` guarda `dx`/`dy` finitos em células, limitados a ±1.000; `rotate` guarda
`degrees` relativo finito de até ±36.000. `blueprint_actions.py` usa validadores
nativos de imagem, porta, luz e região dentro da transação do comando. O giro
usa o centro de cada alvo, e retângulos de presença exigem múltiplos de 90 graus.
Componentes de tocha acompanham a imagem. Transformações autorizadas reconhecem
a geometria pertencente ao projeto sem mudar a fonte; atualizar a cena reaplica
transformações autoradas e mantém conflitos de outras edições manuais.
`setInteraction.enabled` e `setRegion.enabled` são booleanos estritos. O primeiro
controla requisições diretas e controles de ponteiro/teclado/chama de jogadores,
conservando a operação manual pelo mestre, sem bloquear automações autoradas.
A projeção pública nativa inclui `interactionEnabled`; omitir a configuração
autorada mantém o padrão habilitado. Interação durante o jogo sobrevive à
atualização quando seu padrão autorado não muda; uma alteração explícita
de autoria vence. A ativação de região é conservada enquanto ativação/camada
autoradas não mudam; mudanças de autoria vencem e recalculam a base de ocupação
silenciosamente. Cópias nativas e arquivos de campanha conservam a configuração;
o remapeamento toca referências/membros tipados, sem alterar textos escalares.
Excluir uma ação de recurso legada conecta somente seus fios de execução;
fios de dados nunca se tornam execução, e novas referências/grupos ausentes
permanecem inertes.

A importação usa `remap_omitted_bindings` para novas referências/grupos de som
e IDs de atores/tokens dos filtros quando seus registros são omitidos. Uma
tabela por modelo/UUID cria um UUID inerte novo para cada identidade ausente e
o reutiliza nos documentos do projeto, dados nativos e manifestos de geração.
Vínculos importados ficam inertes até escolher recursos substitutos; nomes, rótulos
de evento/grupo e textos escalares autorados são preservados, inclusive textos
que se parecem com UUIDs.

`eventContext.property` seleciona um `value` tipado de leitura. Propriedades de
texto são `event`, `sourceId`, `userId`, `userName`, `tokenId`, `actorId` e
`presence`; `count` é um inteiro de 0 a 1.000.000, `hasToken` é booleano e
`state`/`previous` transportam Estado. `blueprint_context.py` monta os dados
originais com usuários autenticados e regiões/tokens validados. Sinais e tarefas
persistentes os conservam. Evento/estado/anterior sempre vêm do avaliador para
o retrato do grafo atual; Delay conserva o retrato salvo, enquanto Temporizador
lê estado novo com a identidade original. Sem token/ator, IDs são vazios, a
contagem começa em zero e hasToken deriva da presença do token. Campos
arbitrários de dados/papel são recusados. A fixture opcional
`context.eventContext` da simulação é privada e não grava identidade no servidor
nem dispara efeitos.

Filtros de presença ficam em `region.filters` opcional na fonte e
`zone.region.filters` nativo: `tokenIds`/`actorIds` (até 64 UUIDs únicos por lista),
`dispositions` (`friendly`, `neutral`, `hostile`, `unknown`) e `visibility`
(`any`, `visible`, `hidden`). Listas usam OU e critérios usam E; listas vazias
não restringem. A visibilidade é a configuração de token oculto, independente
de controle ou visão. O modelo puro compartilhado
`static/gravewright_maps/region-filters.js` é reexportado pelos modelos nativo e
do Builder. `normalizeRegionFilters` completa padrões de edição sem mudar a
fonte; documentos antigos conservam a ausência de filtros. `regions.py` valida
propriedade das identidades e calcula ocupação/eventos pelos comandos de token
aceitos. Configurar ou habilitar/transformar uma região durante o jogo estabelece
uma base silenciosa, sem presença artificial. Desabilitar presença não cancela
sinais nomeados ou tarefas agendadas independentes. O editor nativo usa o
catálogo atual de tokens e uma requisição cancelável de atores do mestre,
descartando resultados posteriores ao fechamento. Filtros e identidades dos
ocupantes continuam privados.
Objetos podem usar uma área de ativação circular nas propriedades de
Comportamento do Builder. `decoration.presenceRadius` é o raio em células
(0,05–200), convertido em pixels no `presenceRadius` da imagem nativa. O círculo
acompanha o centro do objeto independentemente do tamanho e da rotação da arte.
O círculo e sua alça aparecem no editor quando o objeto está selecionado; o raio
é privado dos mestres e não é incorporado à imagem do mapa. Conecte
`presence:enter` ou `presence:exit` para executar efeitos nas travessias
confirmadas de tokens sem clicar. Sem raio, permanece a caixa orientada da arte;
alterar a área recalcula a ocupação silenciosamente.

Blueprint V2 também implementa `getVariable`, `setVariable`, `compareValue` e
`emitEvent`. Nós de variável guardam `scope` (`element`/`scene`), `name`,
`valueType` (`boolean`/`number`/`text`) e `default` ou `value` tipado; comparações
guardam `valueType`, `operator` e `expected`. `dataInputs`/`dataOutputs` derivam
o tipo da porta Value do nó. Mudar o tipo remove conexões incompatíveis em uma
etapa de desfazer. Chaves de grafo `signal:<name>` são eventos receptores nomeados;
emissores os enfileiram para o próprio elemento, um Alvo Elemento ou receptores
da mesma cena. Sinais não carregam dados personalizados. Os grafos continuam na
versão 2, sem declarações de variável nem memória de execução no nível superior.

`blueprint_variables.py` valida nomes, tipos, definições e memória privada:
64 entradas por escopo, nomes ASCII de até 64 caracteres começando com letra,
números finitos entre ±1.000.000, textos de até 256 caracteres e 16 grafos
receptores por blueprint. Elementos usam `SceneObject.data.automationVariables`;
cenas usam `Scene.settings.automationVariables`, ambos `{name: {type, value}}`.
Conflitos de tipo recusam o comando, sem converter valores salvos. Cada evento
lê seu retrato inicial; atribuições enfileiradas ficam visíveis ao próximo evento,
inclusive receptores de sinais. Falhas revertem memória e demais efeitos juntos.

`simulateGraph` aceita um sexto argumento opcional
`{variables: {element: {...}, scene: {...}}}`. Ele valida a memória privada de
prévia e retorna atribuições/emissões como ações sem gravá-la nem executar
receptores. Os controles Variáveis da simulação configuram somente essa prévia.
A resposta de automação exclusiva do mestre inclui `variables`; a visão Variáveis
envia `automation/reset-variable` pelo serviço de comandos existente com escopo,
nome, `elementId` quando aplicável e o `{type, value}` exibido como `expected`.
Redefinir compara aquela entrada, remove somente ela e não dispara grafos;
conflitos exigem atualização. Projeções normais de cena, jogador e streamer
omitem a memória privada. Atualizações vinculadas e arquivos de campanha
preservam a memória; duplicar um elemento nativo limpa só sua própria memória,
sem limpar os valores compartilhados da cena.

Blueprint V2 `switch` e `random` são controles de execução com portas dinâmicas,
sem `automationMemory` por nó. Escolher caminho guarda `valueType`, `value`
tipado de reserva e de um a quatro casos exatos `{id, value}`. IDs dos casos são
únicos entre `case1`–`case4`, e seus valores são únicos dentro do tipo escolhido
booleano/número/texto; booleanos permitem no máximo dois. Os limites dos valores
são os mesmos das variáveis. O tipo da entrada Value deriva de `valueType`.
Igualdade estrita seleciona o ID de um caso configurado ou `default`, usando a
reserva somente sem conexão em Value. Leituras conectadas usam o retrato inicial
do evento. Mudar o tipo redefine os valores e remove fios de Value incompatíveis
e casos descartados em uma etapa de desfazer; remover um caso conserva os IDs
e fios dos restantes.

Aleatório guarda de dois a quatro `weights`: inteiros de 0 a 1.000 com soma
positiva. Suas portas são `branch1` até a quantidade configurada. O sorteio usa
o peso total de todas as saídas configuradas, inclusive desconectadas. Peso zero
nunca é escolhido; um caminho escolhido sem conexão encerra o ramo sem novo
sorteio. `executionOutputs(node)` retorna descritores dinâmicos e
`nodeOutputs(node)` deriva seus IDs. Nós de escolha executam uma vez por percurso
do grafo, e `decisions` registra strings das portas escolhidas junto às decisões
booleanas existentes. O registro do mestre mostra tipo/valor lido/saída de
Escolher caminho e saída/peso escolhido/soma de Aleatório. Projeções de público
não expõem escolhas privadas.

O runtime deriva cada sorteio usando HMAC sob a chave privada do servidor da
instalação, com UUID da requisição, posição do evento raiz, posição do sorteio na cadeia, elemento,
evento e ID do nó; depois usa um gerador isolado para o peso total configurado.
Não consome nem reinicia o estado global de RNG do processo. Repetir um recibo
não executa de novo; repetir um comando lógico revertido usa a mesma identidade
de sorteio. Continuações de Delay preservam saídas escolhidas e nós já visitados;
Delay e Temporizador carregam as posições privadas `budget.randomRoot` e
`budget.randomDraws` entre trechos; tarefas antigas usam zero para ambos.
Movimento de tokens e exclusão de personagem/pasta conservam o contexto do
comando original, distinguindo eventos raiz de presença sem reiniciar a sequência
em chamadas aninhadas. Estado privado inválido
é recusado, e permissões, reversão de transação e limites da cadeia continuam
valendo. Os valores autorados de reserva/casos de Escolher caminho sobrevivem
à geração, cópia nativa e reescrita de referências de arquivo como conteúdo,
inclusive textos semelhantes a UUIDs.

O `simulateGraph` local aceita `context.randomDraw(nodeId, total)`, retornando
um inteiro em `[0, total)`, ou usa `Math.random` para essa prévia. Somente nós
Aleatório alcançados sorteiam; resultados convertidos ou fora do intervalo são
recusados. Escolhas da prévia não consomem a sequência do servidor nem gravam
memória de execução; também não executam receptores de sinais ou retomam tarefas
agendadas.

Blueprint V2 `counter`, `once` e `cooldown` são controles de execução com uma
Entrada e ramos `true`/`false`, sem portas de valor. O `target` inteiro do Contador
vai de 1 a 1.000.000; a contagem incrementa antes da comparação e para em
1.000.000. Uma vez guarda somente `true` depois da primeira visita. O `seconds`
finito de Recarga vai de 0,1 a 86.400; uma visita permitida guarda milissegundos
UTC inteiros `now + ceil(seconds * 1000)`, e uma visita bloqueada conserva o prazo.
O runtime fornece a hora do servidor; a avaliação pura usa zero por padrão.
A passagem do tempo não inicia um evento; a continuação agendada usa o nó Delay
separado.

`blueprint_memory.py` valida e reconcilia a memória privada em
`SceneObject.data.automationMemory`, no formato
`{event: {nodeId: {type, value}}}` e com até 128 entradas. Essa memória é distinta
das variáveis tipadas e pertence a um elemento. Remover evento/nó ou mudar seu
tipo descarta o progresso; editar parâmetros, posição e conexões o conserva.
Uma nova duração de Recarga vale na próxima ativação permitida, mantendo o prazo
atual. O progresso participa da transação e do recibo: falhas o revertem e
repetições não o duplicam. Atualizações vinculadas e arquivos de campanha o
preservam; cópias nativas o limpam. Projeções de público omitem a memória para
todos os papéis fora da resposta de automação exclusiva do mestre.

`validateBlueprintMemory` e `reconcileBlueprintMemory` espelham essas regras no
modelo puro. `simulateGraph` também aceita `{memory, now}` no sexto argumento,
copia/reconcilia essa memória e retorna `memory` e `decisions` dos ramos nos
grafos de controle. Os campos Prévia dos nós persistentes da modal fornecem valores iniciais
temporários para cada simulação. `memory.elements` na resposta de automação
alimenta a visão Memória dos nós do mestre; `automation/reset-memory` recebe
`elementId`, `event`, `nodeId` e o `{type, value}` exibido em `expected`.
A redefinição compara e remove a entrada sem emitir eventos; conflitos exigem
atualização antes de tentar novamente.

Blueprint V2 `delay` é um controle de execução com Entrada e Próximo, `seconds`
finito de 0,1 a 86.400 e sem portas de valor ou entrada em `automationMemory`.
`simulateGraph` retorna `delay: {nodeId, seconds}` na primeira espera alcançada
e interrompe todo o restante do evento, incluindo ramos posteriores de
Sequência. A trilha inclui Delay e as ações incluem somente efeitos anteriores;
o navegador não agenda trabalho nem simula uma continuação.

O servidor guarda uma continuação privada em `AutomationDelay` na transação que
grava os efeitos anteriores. Pilha de execução em profundidade, nós já visitados,
valores puros já calculados e retratos originais do evento sobrevivem a reinícios,
preservando a ordem de Sequência e evitando repetir nós convergentes. Estado,
estado anterior, estados referenciados e variáveis tipadas conservam os valores
do início do evento mesmo na primeira leitura após uma espera; a memória dos
controles é consultada no momento da retomada. Tomada da tarefa, efeitos,
conclusão e recibo da continuação são gravados juntos. Os limites atravessam
todos os trechos: 32 operações de elemento, 256 entregas de sinal de cena,
quatro operações por elemento,
1.024 ações e 32 retomadas temporizadas. Delay e Temporizador compartilham 64
tarefas pendentes por cena e 256 por campanha.
Retomar uma continuação não consome outra operação de elemento.

`blueprint_delays.py` valida a identidade do comportamento e os alvos/recursos
referenciados, confere a participação e o acesso atual sem promover o papel
original e registra
cancelamentos/falhas. Elementos alvo ausentes usados pela continuação cancelam a
espera; referências ausentes de luz, som ou imagem em qualquer parte do blueprint
também cancelam, mesmo quando usadas somente antes da suspensão. Mudar o
comportamento do blueprint
cancela o trabalho pendente; mover cartões em x/y não cancela. Pausar a cena conserva esperas
vencidas até retomar. Um executor em segundo plano no servidor processa as
entradas vencidas sem depender de HTTP ou atividade do navegador; nenhuma
transação fica aberta durante a espera. Continuações não entram em arquivos de
conteúdo ou cópias de campanha nem nas projeções de público.
A fila conserva no máximo 50 entradas encerradas por cena para diagnóstico
privado.

A lista `delays` da resposta de automação exclusiva do mestre alimenta a visão
Aguardando. O comando normal `automation/cancel-delay` envia `delayId` e o
`expectedDueAt` exibido, compara a entrada pendente e cancela sem mudar o estado
do jogo nem disparar um grafo. Conflitos exigem atualização.

Blueprint V2 `timer` é um controle de execução com Entrada/Próximo, sem portas
de valor nem entrada em `automationMemory`. Seus campos autorados exatos são
`name` e `action` (`start`, `stop` ou `restart`), com `seconds` finito de 0,1 a
86.400 obrigatório somente em start/restart e ausente em stop. Nomes usam o
formato ASCII dos sinais/variáveis, com distinção entre maiúsculas e minúsculas.
`simulateGraph` enfileira uma cópia da ação e segue imediatamente por Próximo;
não avança uma contagem nem executa seu receptor. Temporizadores alcançados
antes de Delay continuam enfileirados; os posteriores aguardam a continuação
no servidor. A modal oculta a duração em Parar e avisa quando não há grafo
receptor `signal:nome` no blueprint proprietário, sem recusar essa configuração.

`AutomationDelay` também guarda temporizadores com `kind="timer"` e `name`.
Uma restrição de banco permite um temporizador pendente por elemento/nome;
nós e grafos distintos desse elemento controlam a mesma tarefa nomeada.
`control_timer` aplica as ações na ordem autorada dentro da transação do comando.
Iniciar conserva identidade, prazo, autor e limites de uma entrada existente;
Parar cancela sem emitir; Reiniciar cria uma substituta sob o autor e os limites
do evento atual. Cada ação continua o grafo imediatamente. Falhas de capacidade
ou de ações posteriores revertem as operações de temporizador com os demais
efeitos.

O mesmo executor persistente entrega o vencimento como um novo `signal:nome`
no proprietário, lendo estado, referências e variáveis atuais em vez do retrato
de um evento salvo. Sem receptor, conclui sem efeitos. Acesso/autor, cancelamento
por edição de comportamento ou recursos ausentes, pausa/retomada, projeções
privadas e exclusão de arquivos/cópias seguem a política de Delay. Efeitos,
conclusão e recibo são gravados juntos, conservando os limites da cadeia entre
execuções do servidor. Vencer um Temporizador consome uma operação de elemento;
retomar uma continuação de Delay não. Ambos consomem o limite compartilhado de
32 retomadas temporizadas, e os limites por elemento restringem grafos que
reiniciam a contagem. Não existe modo recorrente/global.

A projeção `delays` do mestre identifica temporizadores com `kind: "timer"` e
`name`. Aguardando mostra linhas com nome e vencimento e os controles Parar
temporizador e Reiniciar temporizador. Parar usa `automation/cancel-delay`;
`automation/restart-timer` recebe `delayId` e `expectedDueAt`, confere a entrada
pendente exibida e cria uma substituta com prazo após sua duração salva. Esse
reinício pelo mestre conserva autor original, limite do papel e limites da
cadeia. Ambos exigem atualização diante de trabalho desatualizado e não emitem
um evento imediato de jogo.

Decorações de alavanca compartilham o registro de adaptadores e referências
tipadas de elemento. `features/images/ui/lever-controls.js` trata os dois
cliques nativos antes da seleção mista, com verificações de papel, ferramenta e
camada, bloqueio de comandos simultâneos e descarte de listeners. Edições de
geometria/configuração não executam seus grafos.

`floor-painter.js` coordena gestos de pincel livre, retângulo, círculo e polígono
sem registrar eventos. Ele captura o documento e as opções do pincel no início,
mantendo a imagem e o ID do objeto de cada célula entre prévias. `model.js` enumera
as células da forma e aplica a substituição do chão de forma atômica;
`workspace.js` trata a entrada e registra cada gesto concluído uma vez no histórico
de desfazer. Cancelamento ou falha por limite de objetos preserva o documento original.

O Estúdio organiza cabeçalho, barra de opções da ferramenta, trilho de
ferramentas à esquerda, canvas com sua barra de status e painel lateral em uma
grade CSS; em 900 px ou menos o painel lateral passa para baixo do canvas e pode
ser recolhido até a barra de abas. O cabeçalho reúne o campo rápido de nome do
mapa com o popover Projetos salvos, o estado do salvamento, Prévia, Gerar/Atualizar
cena e o menu ☰ (Voltar ao jogo, Testar comportamento, Ferramentas do Builder,
Rede da cena, Configuração do mapa, Revisão da cena). Menus e popovers aceitam
Escape, cliques fora e navegação por setas. Os botões `data-builder-quick-tool`
do trilho são Selecionar, Pintar, Apagar, Preenchimento, Mover vista, Zoom e
Seleção retangular. Pintar restaura o pincel livre de chão e a operação de
pintura e abre a categoria Chão; Preenchimento arma a mesma ferramenta no modo
de preenchimento e fica desativado em Pintura. Zoom é uma ferramenta do viewport:
um clique aproxima em torno do ponteiro, e Alt/Shift+clique ou o botão direito
afasta. Seleção retangular mantém a ferramenta Selecionar, mas sempre inicia uma
caixa de seleção, mesmo sobre um objeto. A barra de opções reúne o modo de
edição, o campo único de tamanho do pincel (`data-builder-brush=floorSize`,
1–20 células com encaixe ou 0,05–20 sem encaixe, atalhos de colchetes),
material, camada ativa, encaixe e os demais campos do pincel, seguidos de
desfazer/refazer; ela rola na horizontal quando necessário. A seleção mantém
Shift-clique e seleção por caixa. Prévia e requisições pendentes desativam esses
controles de edição. O nome rápido espelha a Configuração do mapa: Enter ou sair
do campo aplica uma operação de histórico, Escape cancela o rascunho e Ctrl+S
aplica o nome atual antes de salvar. Os atalhos do histórico continuam Ctrl+Z,
Ctrl+Shift+Z e Ctrl+Y.
A biblioteca mantém busca, filtro de coleção, categorias e, num rodapé fixo,
Importar assets com as Configurações da biblioteca. As categorias começam
recolhidas; escolher a categoria Chão, Parede, Porta ou Objeto também ativa sua
ferramenta de desenho, e importar abre a categoria do tipo importado. Escolher um
preset de luz/efeito nativo ativa sua ferramenta de posicionamento. O seletor de
material na barra de opções acompanha o pincel ativo e inclui imagens
individuais, famílias de assets e sua aparência padrão. Cards de famílias também
aparecem na biblioteca. A importação usa a modal padrão da aplicação para
escolher arquivos, tipo de imagem e família opcional; dois cliques no card de
uma imagem abrem seu editor de tipo e família. Luzes mostram instruções de
posicionamento sem se tornarem uma classificação de asset de imagem.
Os formulários
existentes de propriedades e configuração permanecem nesses painéis. As propriedades
dos objetos ficam em Seleção; esta interface não acrescenta uma modal de propriedades.
Componentes permanece planejado. Revisão mostra resumo, geração e atualização da
cena vinculada. Controles de visualização e dimensões em células ficam na parte inferior da
área de desenho. O estado do painel, da biblioteca e da visualização pertence ao
editor e não ao documento do projeto; esses controles não devem alterar a cena
gerada. Camadas nomeadas do projeto são
distintas: ordem, nomes, visibilidade e bloqueio persistem na versão 3 do formato,
junto com orientação do chão, decorações, luzes e metadados locais dos assets.
Alças permitem reordenar camadas por arraste, além das setas. Listas de conteúdo
expansíveis selecionam objetos individuais sem alterar o layout da área de desenho.
O campo opcional `family` do asset permanece na versão 3; seus membros compartilham
um tipo de imagem. A pintura de chão salva um `assetId` específico por célula de
1 × 1, mantendo as variações escolhidas na prévia, em desfazer/refazer, na reabertura
e na geração.
Visibilidade e bloqueio controlam seleção e edição; a geração inclui todas as
camadas do projeto. `model.js` aplica movimentos de grupo, duplicação e rotação
de forma atômica, preservando giros exatos de 90 graus e pontos de portas antigas.
A prévia desativa a edição, oculta suas
guias e mostra temporariamente todas as camadas, restaurando a visibilidade
anterior ao sair. Ela não altera a câmera ou o documento do projeto; salvar e
gerar cena continuam disponíveis. A imagem contém chão e faixas de parede;
imagens nativas, luzes e aparência de portas permanecem objetos durante o jogo.
A ordem das camadas mantém as etapas existentes do raster: todo o chão é
desenhado antes das faixas de parede. Objetos nativos mantêm seus contratos de
renderização do VTT.
A geração registra a propriedade dos recursos no projeto. Atualizar a cena
vinculada substitui apenas esses recursos e as fatias, preservando conteúdo manual
e estado das portas durante o jogo. Revisões do projeto/cena e os dados originais
dos objetos são conferidos novamente na transação; edições conflitantes no VTT
interrompem a atualização.
A mesa recarrega o documento restaurado do cache de histórico em
`pageshow.persisted`, pois o renderizador e os ciclos dos módulos já foram
encerrados.

### Redes de paredes no Map Builder

`builder/wall-edit.js` controla movimentos atômicos de nós, divisões,
prolongamentos e conexões de pontas nos eixos de parede da versão três do
projeto. Nós compartilhados são derivados de pontas coincidentes em uma mesma
camada editável, independentemente de material ou espessura. Adicionar ou
prolongar uma parede sobre uma borda editável divide essa borda e forma um nó em
T. Portas continuam sendo objetos independentes. Falhas de limites do mapa,
comprimento mínimo ou recursos deixam o documento e os IDs de fragmentos intactos.

`builder/wall-controls.js` controla os gestos de ponteiro e teclado da parede
selecionada. A área de trabalho confirma cada operação concluída uma única vez;
cancelar restaura o documento anterior ao gesto. Controles SVG de ponta, meio e
prolongamento mantêm seu tamanho na tela ao mudar o zoom. O foco é restaurado
após renderizações; Prévia, estado ocupado e permissões da camada desativam a
edição. O prolongamento armado usa um marcador próprio e devolve o foco ao canvas.

`builder/wall-joins.js` e `maps/wall_joins.py` derivam a mesma malha visual após
remover os intervalos ocupados por portas. Cantos usam uma junta limitada a
quatro vezes a maior meia-espessura, com chanfro como alternativa. Trechos
colineares contíguos compatíveis compartilham um referencial canônico; paredes
isoladas mantêm seu referencial autoral. Trechos antigos colineares compatíveis são
deduplicados na renderização. Os polígonos de cada parede formam uma única
máscara de cobertura, preservando o alfa sem aplicá-lo duas vezes em seus próprios
encontros. Camadas permanecem separadas, e encontros não fecham aberturas de
portas. A malha pertence à apresentação: coordenadas, IDs e eixos de colisão
nativos mantêm seu contrato de persistência.

## Dimensões compartilhadas e tokens visuais

[`tokens.css`](../../gravewright/web/static/gravewright_web/css/tokens.css) define os valores visuais compartilhados. Tokens dimensionais fixos usam valores simples em `px`. Reutilize os tokens existentes quando forem adequados ao componente e introduza um novo valor compartilhado somente quando ele for necessário entre componentes. A escala Fibonacci e seu script de auditoria foram retirados; o CSS do núcleo usa as regras de espaçamento, raio e tipografia abaixo em vez de `--fib-*` ou `--step-*`.

Use `--space-*` para padding, margens e gaps, incluindo suas formas abreviadas, lógicas e de linha/coluna. Ao migrar uma dimensão fixa, escolha o valor mais próximo desta escala; em caso de empate, escolha o menor. Preserve o sinal de margens negativas. O sufixo do token conta passos de quatro pixels, com nomes separados para zero, um e dois pixels:

| Token | Valor |
| --- | --- |
| `--space-0` | `0` |
| `--space-px` | `1px` |
| `--space-half` | `2px` |
| `--space-1` | `4px` |
| `--space-2` | `8px` |
| `--space-3` | `12px` |
| `--space-4` | `16px` |
| `--space-5` | `20px` |
| `--space-6` | `24px` |
| `--space-7` | `28px` |
| `--space-8` | `32px` |
| `--space-10` | `40px` |
| `--space-12` | `48px` |
| `--space-14` | `56px` |
| `--space-16` | `64px` |

O antigo valor de 34px de `--space-9` é substituído por `--space-8` com 32px. Os raios de borda usam estes nomes compartilhados:

| Token | Valor |
| --- | --- |
| `--radius-sm` | `4px` |
| `--radius-md` | `4px` |
| `--radius-lg` | `4px` |
| `--radius-xl` | `4px` |
| `--radius-pill` | `4px` |
| `--radius-circle` | `50%` |

O CSS da interface do host deve renderizar textos com **12px ou mais**. Confira os tamanhos efetivos vindos de estilos herdados, unidades relativas e formas abreviadas de fonte, além de `font-size` explícito. Os nomes existentes `--text-3xs`, `--text-2xs` e `--text-xs` continuam disponíveis com 12px. Textos de PDFs e desenhos, assim como rótulos de cena escalados pela câmera, preservam os tamanhos definidos pelo autor.

Larguras, alturas e demais geometrias dos componentes mantêm as dimensões necessárias. Um valor específico de um único componente pode usar um literal local em `px`; reserve tokens `--size-*` compartilhados para valores reutilizados entre componentes. A geometria responsiva ainda pode usar unidades relativas e expressões de layout como `calc()` e `clamp()` quando necessário.

### Controles de formulário

O `base.css` compartilhado fornece padrões escuros com baixa especificidade para
campos e botões nativos, botões de seleção de arquivos, caixas de seleção, sliders e
amostras de cor, incluindo formulários montados após o carregamento. Use `gw-field`
para rótulo, controle e ajuda; caixas de seleção, opções, sliders e cores mantêm
suas dimensões próprias em vez de herdar as de campos de texto. Campos nativos
inválidos e `aria-invalid="true"` usam o tratamento de erro do campo. Associe ajudas
e erros com `aria-describedby`.

Seletores de escolha única herdam sua seta dos estilos base. Altere a superfície
com `background-color`, pois o atalho `background` remove essa imagem, e reserve
espaço no final para a seta. Seletores múltiplos ou com lista visível não usam seta.
Áreas personalizadas de upload devem manter o campo de arquivo acessível pelo
teclado, exibir seu foco e impedir o arraste da janela pelo alvo de upload.
Verifique os estados vazio, selecionado, desabilitado e de erro em telas estreitas
com dados sintéticos; a escolha de arquivos do sistema operacional continua nativa.

## Estado nativo e tempo real

As telas usam o [cliente interno](#cliente-interno-das-telas) e mantêm adaptadores HTTP/socket próprios para uploads, assinaturas do tabuleiro e fragmentos renderizados.

O controlador de tempo real conecta o WebSocket autenticado da mesa atual, gerencia assinaturas/reconexão e dispara eventos `gravewright:*`. `realtime-state.js` guarda o último `tokens.state`, `maps.layers` e `resources.state.state` de áudio completos de cada cena, aplica os frames `delta` sobre eles e dispara os mesmos eventos com payloads completos, então o tabuleiro e os módulos nunca veem um delta; um delta sem estado-base pede a projeção completa, e a reconexão descarta esse cache. Ele junta frames `frame.part` na mensagem que dividem antes de tratá-la, e guarda o diretório de compêndios mais recente no IndexedDB, para que o `resources.sync` informe seu digest e uma resposta `unchanged` entregue essa cópia; os consumidores recebem o mesmo payload nos dois casos (consulte a [arquitetura](architecture.md#comandos-tentativas-repetidas-e-revisões)). O arquivo também dá prazo de 45 segundos aos comandos que terminam em confirmação e repete respostas `busy` com o mesmo ID de requisição. O servidor envia projeções autorizadas por usuário e HTML renderizado; dados privados, audiência do chat e visibilidade da cena são filtrados antes do envio. Insira texto de usuário com `textContent`. A inserção de fragmentos HTML existente destina-se ao HTML dos templates confiáveis do servidor, não a texto arbitrário de chat ou módulo.

`gravewright:api-event` é o evento interno que alimenta as assinaturas; notificações `api.changed` provocam novas leituras autorizadas. Assinaturas não são um fluxo durável: reconecte e releia o estado. Um módulo usa `onChange` da [API de módulos](api.md#acompanhar-as-mudanças).

Os diretórios nativos de itens e compêndios ordenam cópias das entradas visíveis
pelo nome exibido, usando o idioma ativo; a ordem armazenada e os IDs dos
documentos permanecem intactos. Compêndios listam todos os resultados em
rolagem contínua; busca e filtros usam o índice autorizado completo. Selecionar uma prévia
carrega o documento. O leitor nativo preserva parágrafos, títulos, listas e
tabelas, mantendo HTML e links autorais inertes. Dados genéricos e seções nomeadas
evitam expor payloads técnicos. Limites de conteúdo e DOM controlam documentos
muito grandes; fechar cancela leituras pendentes, e mudanças de permissão fecham
prévias antigas. Pacotes, filtros e prévias usam linhas compactas e janelas
ajustadas ao conteúdo, com rolagem interna. O usuário mantém os controles compartilhados de
mover, redimensionar, minimizar e redefinir janelas. Mestres podem criar o
primeiro compêndio no diretório vazio; acesso de leitura não exibe controles de
importação ou permissões. Os editores de itens de cada sistema permanecem em
seus pacotes e usam os contratos existentes do host. Projeções de itens repetidas
preservam menus de ações abertos e foco; alterações de documento ou permissão
invalidam esses menus.

## Cliente interno das telas

As telas do VTT leem e mudam dados por `frontend-api.js`, que o template base carrega em `window.gravewright`. Isto não é
uma API para módulos: muda sem aviso junto com as telas. Módulos usam só a [API de módulos](module-api.md).

`gravewright.forTable(tableId, {sceneId})` prende as chamadas a uma mesa e, se informada, a uma cena. Os nomes são os do
registro [`contracts/frontend.json`](../../gravewright/modules/contracts/frontend.json); o domínio `maps` é o que a API de
módulos mostra como `scenes`, `objects` e `travel`. As páginas fora da mesa usam ainda estes adaptadores, de
[`global-api.js`](../../gravewright/modules/static/gravewright_modules/global-api.js):

| Adaptador | Métodos |
| --- | --- |
| `accounts` | `status`, `session`, `login(payload)`, `register(payload)`, `setup(payload)`, `logout`, `update(payload)`, `home(kind)`, `privacy` |
| `campaigns` | `list`, `management(id)`, `create(payload)`, `update(id, payload)`, `join(code)`, `remove(id, code)`, `invite(id, payload)`, `removalCode(id, payload)`, `invitationStatus(id)`, `revokeInvitation(id)`, `banMember(id, payload)`, `onboarding(id)`, `configureOnboarding(id, payload)`, `claimCharacter(id)`, `streamerLink(id)`, `revokeStreamer(id)`, `rulesets`, `preparation(id)`, `prepare(id, action, payload, requestId)`, `references(id, type, documentId)`, `viewAs(id, userId)`, `journalHistory(id, journalId)`, `journalRevision(id, revisionId)`, `journalTrash(id)` |
| `administration` | `status`, `diagnostics`, `settings`, `updateSettings(section, payload)`, `snapshots(id)`, `createSnapshot(id, payload)`, `snapshotAction(id, snapshotId, action, payload)`, `previewSnapshot(id, snapshotId)`, `restoreSnapshot(id, snapshotId, payload)`, `deleteSnapshot(id, snapshotId, payload)`, `clonePreview(id, payload)`, `clone(id, payload)`, `exportCampaign(id)`, `importCampaign(file, payload)` |
| `administration.updates` | `check`, `notification`, `channel(payload)`, `apply(payload)` |
| `modules` | `list`, `catalog`, `catalogLatest`, `status`, `install(payload)`, `state(tableId)`, `configure(tableId, payload)`, `update(payload)`, `removalPreview(payload)`, `remove(payload)`, `defaultMarketplace`, `configureDefaultMarketplace`, `localInstallationInfo`, `installLocal(file, payload)` |

Todo método aceita um argumento final `options` opcional com `signal` e `timeoutMs`; transferências de arquivos também aceitam `onProgress`. As assinaturas e os nomes nativos dos campos estão documentados em [`global-api.js`](../../gravewright/modules/static/gravewright_modules/global-api.js). Ações de snapshots preservam `{confirm}` fornecido pelo chamador, e a remoção de pacotes preserva `confirmedTables`; os adaptadores não preenchem aprovações automaticamente. A exportação retorna `{blob, name, contentType, size}`. A importação de campanha recebe um ZIP como `File`/`Blob` e `{title}` opcional; a instalação local de pacote recebe um ZIP e `{kind: "module" | "system"}`. Não existe endpoint nativo de download de snapshot.

`campaigns.management(id, options)` lê o resumo da campanha exclusivo do mestre sem carregar a mesa nem entrar em sua presença. A [área de gerenciamento](campaign-management.md) usa os mesmos serviços nativos de documentos e verifica o vínculo atual de mestre daquela campanha.

As [ferramentas de preparação](campaign-management.md#ferramentas-de-preparação) usam outros métodos exclusivos do mestre. `preparation(id)` lê planos de sessão, eventos da cronologia, o painel de quem chama, pendências e o diagnóstico de fichas do sistema. `prepare(id, action, payload, requestId)` executa um comando: `session-create`, `session-update`, `session-finish`, `session-reopen`, `session-delete`, `event-create`, `event-update`, `event-delete` ou `board-update`. Repetir o mesmo comando reutiliza seu UUID de requisição. Alterações e exclusões enviam a `revision` atual do registro; uma revisão desatualizada é recusada com HTTP 409. `references(id, type, documentId)` lista os vínculos e usos de um personagem, item, diário ou cena. `viewAs(id, userId)` devolve as projeções nativas de diários, atores, itens e cenas que um jogador recebe. `journalHistory(id, journalId)`, `journalRevision(id, revisionId)` e `journalTrash(id)` leem versões de diários, uma comparação linha a linha com a versão atual e os diários excluídos. Requisições de preparação recusadas informam o motivo no campo JSON `error`.

Payloads de preparação usam estes campos nativos. Criar retorna `{id, revision}`;
alterar o painel retorna `{revision}`. Campos omitidos em atualizações preservam
seus valores atuais.

| Ação | Payload |
| --- | --- |
| `session-create` / `session-update` | `{title, scheduledFor?, steps?, checklist?, notes?, summaryPublic?}`; atualizar também exige `{id, revision}` |
| `session-finish` | `{id, revision, summary, summaryPublic?, pending?}`; pendências usam itens de checklist; `summaryPublic` (padrão `false`) mostra título, data e resumo aos jogadores |
| `session-reopen` / `session-delete` | `{id, revision}` |
| `event-create` / `event-update` | `{title, worldDate?, position?, date?, upcoming?, description?, links?}`; atualizar também exige `{id, revision}` |
| `event-delete` | `{id, revision}` |
| `board-update` | `{revision, pins?, widgets?}`; altera somente o painel de quem chama |

Uma etapa usa `{id, kind, refId, label, done}`; `kind` pode ser `actor`, `item`,
`journal`, `scene`, `encounter`, `track`, `playlist` ou `note` (notas usam
`refId: null`). Um item de checklist usa `{id, text, done}`. Vínculos de eventos e
itens fixados usam `{type, id}` para os mesmos tipos, exceto `note`. Datas usam
`YYYY-MM-DD` ou `null`; datas do mundo continuam texto. IDs dos painéis são
`pins`, `session`, `pending`, `diagnostics`, `events`, na ordem desejada e sem
repetições. O serviço valida campanha e [limites da preparação](campaign-management.md).

Permissões de proprietário e gerenciamento da campanha continuam verificadas no servidor. Os métodos usam cookies de sessão e enviam o token CSRF nas escritas; cada cliente lê o token uma vez, o reaproveita e o lê de novo uma vez quando o servidor o recusa. As views e os testes de cada app definem os payloads.

O cabeçalho da biblioteca usa `POST /api/admin/updates/notification`, exclusivo do proprietário, com JSON vazio e o token CSRF normal. A resposta compacta inclui `status`, `available`, versões instalada/disponível e seus rótulos, `channel`, `checkedAt` e a URL interna de Atualizações. Ela reaproveita o cache de consulta por 24 horas; consultas simultâneas com cache expirado recebem `checking` enquanto uma requisição atualiza os metadados. A rota não inicia instalação nem expõe artefatos da release ou erros internos.

`GET /api/marketplace?latest=1`, exclusivo do proprietário, retorna uma release compatível e não revogada por ID de pacote, escolhendo a maior versão numérica `X.Y.Z` após validar o catálogo assinado completo e aplicar suas revogações. Sistemas e Módulos usam essa seleção na instalação. Sem `latest=1`, a rota continua retornando todas as releases compatíveis e não revogadas; a instalação por versão exata continua disponível.

`GET /api/admin/status` inclui `updates.installedRelease` com `version`, `name` completo, `notes`, `url` canônica do GitHub e `source` (`bundled`, `published` ou `metadata`). Respostas de verificação explícita incluem a mesma apresentação. As notas locais estão disponíveis sem consulta ou acesso à rede e não são gravadas no cache de atualização. As notas têm limite de 128 KiB em UTF-8; a versão numérica e as regras de comparação são independentes do nome exibido.

### Eventos internos

`events.on(name, handler)` retorna uma função que cancela a assinatura. Nomes:

```text
actors.changed       tokens.changed       maps.changed
maps.layersChanged   journals.changed     items.changed
combat.changed       cards.changed        audio.changed
compendiums.changed  chat.changed         chat.message
table.presence       table.lobbyChanged   clocks.changed   clues.changed
mindmaps.changed     tokens.deathMarker.changed                trade.changed
```

Assinaturas de mudanças em coleções fazem leitura HTTP autorizada inicialmente, após invalidações correspondentes do socket e na reconexão. Para tokens, camadas do mapa e combate da cena que a página mostra, a invalidação entrega uma cópia da projeção que essa mesma página acabou de receber, no mesmo formato; outra cena, uma apresentação de documento ou uma página sem projeção atual continuam lendo por HTTP. Um movimento de token ou uma mudança de objeto do mapa, combate, carta ou áudio que deixou essa projeção igual para este membro não chama o callback de novo. A página de um jogador não é avisada de que ela aconteceu, nem de que um token ou ator que esse jogador não pode ler foi criado, alterado ou apagado. Invalidações concorrentes são agrupadas; não representam todas as mutações intermediárias. Callbacks de ator/token/mapa/documento recebem o estado projetado e a identidade da mesa/cena; callbacks de item/combate/cartas/áudio/compêndio/relógio/pista/mapa mental recebem `{module, state, tableId, sceneId?}`. `chat.changed`, `chat.message`, presença e sala de espera encaminham payloads do socket sem ler automaticamente o estado inicial. Consulte esse estado separadamente quando necessário. `chat.changed` traz o histórico visível completo quando ele difere do último que o socket enviou, após uma troca de escopo do chat e após uma mensagem ao vivo; uma atualização de cena que não o altera não envia nada.

Assinaturas usam o socket da página atual. Uma API criada com `forTable` em `/inside`, ou apontando para outra mesa, faz requisições HTTP, mas não cria socket para essa mesa. Não presuma atualizações contínuas. Callbacks devem ser síncronos; inicie tarefas assíncronas explicitamente com tratamento de erro. `api.<área>.onChange`, da API de módulos, é feito sobre essas assinaturas.

### Rotas e registro de métodos

O endpoint de domínio do host é `POST /api/tables/<table_id>/api`; módulos instalados usam `POST /api/tables/<table_id>/modules/<module_id>/api`. Recebem `{domain, method, payload, requestId?}` e retornam `{value}`. Módulos também enviam `moduleSetRevision`: o servidor recusa com `stale_context` um módulo que não está ativo na mesa nessa revisão. Métodos binários usam o sufixo `/files` correspondente, com metadados JSON no campo multipart `metadata` e o arquivo em `file`; downloads retornam bytes. No mesmo prefixo do módulo, `/live` escreve e lê dados ao vivo, `/card` publica um cartão no chat e `/storage` guarda valores. Os dados ao vivo viajam no socket da mesa como `live.state`, inteiros e já filtrados para quem os lê; as imagens deles são servidas por `/api/tables/<table_id>/live-images/<entrada>/<imagem>` ao mesmo público. Consultas a `/database` são GET, e escritas, POST.

Depois de alterar o registro de métodos:

```sh
uv run --locked python scripts/generate_frontend_api.py
uv run --locked python manage.py test gravewright.table.tests.test_frontend_api gravewright.table.tests.test_public_api gravewright.modules
node --test tests/modules/*.test.mjs
```

`frontend-contract.js` é gerado a partir de `frontend.json`; altere o registro fonte primeiro. As telas e os módulos chegam aos mesmos serviços: mantenha iguais a autorização, os payloads e o que acontece após o commit.

## Fontes e arquivos gerados

A maioria dos JavaScripts de cada app em `static/` é fonte servida diretamente. Alguns arquivos são resultados de build versionados. [`maps/scripts/build.cjs`](../../gravewright/maps/scripts/build.cjs) gera:

| Entrada/fonte editável | Destino gerado |
| --- | --- |
| `maps/frontend/widgets/game-board/ui/board.js` | `maps/static/gravewright_maps/vendor/board.js` e módulos nomeados em `runtime/` |
| `maps/frontend/shared/rendering/render-profile.js` | `maps/static/gravewright_maps/render-profile.js` |
| `maps/frontend/native/tools.js` | `maps/static/gravewright_maps/tools.js` |
| `maps/frontend/native/builder-catalog.js`, `builder-preview.js` | `maps/static/gravewright_maps/builder-catalog.js`, `builder-native.js` |
| `maps/frontend/native/builder-editors.js` | `maps/static/gravewright_maps/builder-editors.js` |
| `maps/frontend/native/table-modules.js` | `table/static/gravewright_table/media-workspace.js` |
| `maps/frontend/features/walls/{ui,model}/walls.js` | `maps/static/gravewright_maps/walls/` |
| Fontes de camadas e perfis de iluminação | `maps/static/gravewright_maps/sources/` |
| `maps/frontend/calibration.js`, `directory.js` | Modelos/controladores estáticos correspondentes |
| `maps/frontend/shared/lib/dom/tree-drag.js` | `actors/static/gravewright_actors/tree-drag.js` |
| `maps/frontend/features/tokens/ui/controller.js` | `tokens/static/gravewright_tokens/controller.js` |
| `pdf_system/frontend/controller.js` | `pdf_system/static/gravewright_pdf_system/controller.js` |

Os caminhos da tabela são relativos a `gravewright/`. Edite fontes e reconstrua os destinos. Evite correções isoladas em chunks minificados ou bibliotecas de terceiros.

Imports de módulos do host usam URLs canônicas sem valores manuais de `?v=`.
O mapa compartilhado de imports fornece hashes do conteúdo para imports diretos,
relativos e dinâmicos, incluindo preparação de cenas, tabuleiro e espaço/controlador
de tokens. Versões fixas na URL ignoram esse mapa e podem combinar um espaço novo
com um controlador antigo sem os exports necessários. Reinicie o servidor após
substituir assets da aplicação: o índice de hashes fica em cache durante a vida
do processo. `tests/e2e/token_asset_versions.py` verifica abertura, troca e recarga
de cenas enquanto URLs antigas retornam deliberadamente código incompatível.


Ferramentas, tabuleiro, catálogos, editores e prévia do Builder mantêm suas URLs
públicas de entrada e importam módulos ES nomeados de `gravewright_maps/runtime/`,
seguindo os caminhos de cada recurso nas fontes. Módulos compartilhados têm uma
única identidade no navegador; PixiJS e seu adaptador unsafe-eval são emitidos
uma vez em `vendor/pixi.js`. Prévia e editores continuam com imports sob demanda,
e o worker de visibilidade mantém a URL relativa do recurso e sua entrada pública
existente. O manifesto do Runner inclui cada módulo e aviso de licença emitido.
Distribua o grafo gerado completo. Essa organização usa mais requisições pequenas
e evita cópias repetidas nos bundles; tamanhos de arquivos, sozinhos, não demonstram
melhora de desempenho no navegador.

Na raiz do repositório:

```sh
npm ci --include=dev --prefix gravewright/maps/frontend
npm run build --prefix gravewright/maps/frontend
npm test --prefix gravewright/maps/frontend
```

O build usa PixiJS/esbuild fixados em [`maps/frontend/package-lock.json`](../../gravewright/maps/frontend/package-lock.json), gera ES2022 e mantém imports `/static/*` externos. O módulo compartilhado de perfil de renderização permanece externo para todos os recursos usarem a mesma instância. O build também copia licenças/avisos das dependências e escreve `vendor/packages.json`; preserve esses arquivos na redistribuição. Ele rejeita a inclusão de pacotes Vue.

### Preparação pelo launcher nativo

O [launcher](launcher.md) chama seu bootstrap Python privado em
[`scripts/launcher/bootstrap.py`](../../scripts/launcher/bootstrap.py). Ele
reutiliza ferramentas verificadas em `data/runner/` e chama
[`scripts/prepare_frontend.py`](../../scripts/prepare_frontend.py) para validar
Node/npm, dependências, fontes e saídas. Quando necessário, o helper instala as
dependências npm e executa o build existente. Nenhum arquivo em lote ou shell
intermedeia esse fluxo.

Os modos `--plan` e `--record` continuam como interfaces internas do helper para
testes e ferramentas de desenvolvimento. A aplicação gráfica usa o preparo
completo; o usuário acompanha progresso e erros na janela.

O projeto npm continua em `gravewright/maps/frontend`, com `node_modules/`
ignorado. Saídas estáticas e avisos são gravados nos destinos descritos acima;
revise e inclua os arquivos gerados ao contribuir mudanças de frontend.
O estado fica em `data/runner/frontend/<hash-local-do-código>/state.json`.
O manifesto `GRAVEWRIGHT_BUILD_MANIFEST` registra as saídas, incluindo licenças.
Entradas e saídas válidas são reutilizadas; falhas interrompem o preparo em vez
de iniciar com recursos não verificados. `collectstatic` copia os assets para
`data/staticfiles/` dentro da instalação.

O registro de métodos de domínio possui geração própria:

```sh
uv run --locked python scripts/generate_frontend_api.py
```

O script gera somente `modules/static/gravewright_modules/frontend-contract.js` a partir de `contracts/frontend.json`. `collectstatic` reúne arquivos para implantação, mas não executa builds JavaScript.

## Camadas do tabuleiro e ciclo dos recursos

`pixi-application.js` inicializa diretamente o contexto WebGL real do tabuleiro ou da prévia do construtor. As texturas vazia/branca compartilhadas usam pixels inicializados e pré-multiplicados. Após a restauração do contexto, o tabuleiro recria texturas de texto reutilizadas e agenda uma renderização sem esperar interação do usuário. A compilação mantém ajustes explícitos de compatibilidade para a detecção de contexto e os vínculos de texturas restaurados do Pixi; ela falha se o código upstream deixar de corresponder aos ajustes.

A compilação também preserva contagens explícitas de zero no sistema de
geometria WebGL do Pixi. Lotes vazios não podem virar desenhos do buffer inteiro
a partir de um deslocamento diferente de zero; isso causa `GL_INVALID_OPERATION`
durante a iluminação animada. `node --test tests/effects/pixi-geometry.test.mjs`
verifica desenhos indexados, não indexados e instanciados no bundle distribuído,
incluindo contagens omitidas e positivas.

O cenário independente `tests/web/firefox_webgl_browser.py` serve recursos compilados e gráficos sintéticos sem dados de campanha. Verifica inicialização sem avisos, transparência e pixels opacos; depois provoca perda/restauração do contexto da GPU e compara a imagem renderizada completa. Requer o Firefox do Playwright.

O seletor **Nova cena** inclui **Mapa Vazio**. O formulário pede o nome da cena,
a cor de fundo e a largura e a altura em pixels. Também oferece as mesmas opções
de criação de um mapa de imagem: tipo de grade (quadrada, hexágonos verticais ou
horizontais), tamanho da grade, escala, distância por célula,
unidade, visibilidade/cor/opacidade da grade, pasta e visibilidade para jogadores
ou somente GM. A pasta atual vem selecionada e pode ser trocada ou removida.
Ambos os fluxos usam a validação compartilhada de configurações de cena.
Com a ativação ao criar desmarcada,
somente o criador visualiza a nova cena; os jogadores continuam na cena ativa.
O servidor gera tiles comuns sem
perda de qualidade, respeitando os limites configurados de imagem e quantidade
de tiles. Renderização, permissões, ferramentas e arquivos de campanha seguem
os fluxos existentes.

A lista de cenas do mestre mostra bolinhas com a cor de identificação salva de
cada jogador e a marca **GM** na cena visualizada. As dicas das bolinhas identificam
os jogadores, incluindo participantes desconectados com destino persistido.
**Ativar para jogadores selecionados**, no menu de contexto, abre uma lista para
selecionar um ou mais jogadores. **Ativar para jogadores** continua ativando para
todos e remove destinos individuais. Alterar a cor atualiza as bolinhas sem recarregar.
A marca **GM** também identifica a visualização privada, sem o texto adicional
**Preparando**. Os ponteiros dos outros participantes aparecem como bolinhas
translúcidas com seus nomes, usando a cor de ping salva de cada remetente. O próprio
mouse mantém o cursor nativo. O movimento remoto é interpolado em coordenadas da
cena e projetado pela câmera de quem vê, com tamanho constante no pan e no zoom.
As posições são transitórias, enviadas no máximo dez vezes por segundo e removidas
ao sair, desconectar ou trocar de cena. Um ponteiro parado permanece visível
mesmo com atualizações atrasadas; o silêncio sozinho não indica saída. As camadas
das ferramentas da cena também transmitem posições, exceto controles da interface.
Trocar de janela ou aba pausa a transmissão e preserva a última posição
compartilhada. A remoção ocorre ao sair da cena, desconectar ou receber uma ordem
explícita para ocultar; perder o foco da janela não representa uma saída.
Preferências → Ponteiros do mouse oferece controles independentes para ver os
ponteiros dos participantes e compartilhar o próprio. Ambos começam habilitados,
são salvos por perfil neste dispositivo e sincronizados entre abas. Ocultar os
ponteiros recebidos mantém suas posições disponíveis para reexibição imediata,
sem renderizá-los. Desabilitar o compartilhamento oculta imediatamente o ponteiro
para os demais e interrompe a transmissão; não afeta pings nem preferências alheias.

O mesmo menu possui o tópico **Atalhos do teclado** para ferramentas e janelas
executáveis do dock, incluindo a busca da campanha. `table/shortcuts.js` obtém
os padrões do dock renderizado, grava combinações nos campos em foco, atualiza
atalhos acessíveis/dicas e aciona os botões existentes. As configurações são
salvas por perfil/dispositivo em `gravewright.shortcuts.<profile>` e sincronizadas
entre abas. Cada camada possui seu escopo de ferramentas; atalhos de janelas
conflitam em todas as camadas. A precedência dos padrões existentes é preservada.
É possível remover atalhos ou restaurar todos os padrões. Escape cancela a
gravação; edição de texto, composição, navegação em modais e combinações
reservadas ao navegador/edição mantêm seu comportamento nativo. Gestos
específicos das ferramentas não são remapeados neste tópico.

Esses recursos usam o contrato de chaves-fonte em inglês do Translator instalado:
`tr(...)` no Jinja, o adaptador nativo `gwText(...)` e `createTranslator().t(...)`
nos controles do navegador. Complementos revisados do host para pt-BR/es cobrem
as novas chaves sem alterar arquivos assinados de idiomas já instalados. Sem um
pacote de idioma ativo, o host usa inglês e preserva o idioma escolhido no perfil.
Nomes de jogadores, cenas e títulos autorais de medições usam `translate="no"`;
combinações de teclas e IDs de ações também permanecem iguais.
O cenário `tests/e2e/table_translator.py` aceita
`GRAVEWRIGHT_TRANSLATOR_CATALOG_ROOT` com catálogos reais `en.json`, `pt-BR.json`
e `es.json`. Ele instala um pacote descartável e verifica os novos controles,
Smart Objects enviados pelo usuário, áreas circulares, valores autorais e fallback.
Somente destinatários autorizados na mesma cena recebem as posições. Streamers
apenas recebem ponteiros, e a camada GM não transmite o movimento do mouse.

**Configurações da mesa → Preferências → Personalizar a dock** controla a ordem
das ferramentas em cada camada e dos painéis na dock e no menu de painéis.
Ferramentas podem aparecer ou ficar ocultas; painéis podem ser fixados na dock,
colocados no menu ou ocultados. As mudanças são imediatas e ficam salvas por
perfil e campanha neste dispositivo em `gravewright.dock.<perfil>.<campanha>`,
com sincronização entre abas. Restaurar a dock padrão redefine esse layout sem
alterar os atalhos. Controles ocultos mantêm seus atalhos; permissões, capacidades
nativas e a camada ativa continuam sendo respeitadas. O logotipo da mesa sempre
abre as configurações. Falhas de armazenamento preservam o último layout salvo
e exibem um erro. Apenas controles renderizados para o papel do usuário podem
ser personalizados; controles indisponíveis de pacotes continuam indisponíveis.
`table/dock-preferences.js` move os controles existentes preservando suas ações
e libera observadores e listeners com a página. Seu modelo valida os IDs salvos
contra a dock atual, permitindo que controles novos usem seus padrões.

O dock da mesa oferece desenho pelo Mini Paint (`Desenhar`, atalho `B`).
Retângulos e elipses pertencem a esse editor; não há ferramenta Formas separada
nem atalho `T`. Os marcadores de área compartilhados existentes continuam
visíveis, com os dados salvos e as APIs públicas compatíveis. `Medir` compartilha
medições concluídas e títulos com quem tem acesso à cena e os salva na campanha.
Jogadores editam suas próprias medições; GMs podem editar todas. Medições criadas
na aba GM são omitidas das projeções dos jogadores e streamers. Streamers recebem
alterações públicas sem permissão de edição. Ative **Título** para editar um rótulo
acima das dimensões; ele acompanha movimento e zoom e permanece ao fechar a
ferramenta. Cada marcador tem sua revisão, evitando sobrescrever alterações de
outros participantes. Conflitos atualizam a cena e exibem erro sem forçar a gravação.

O Mini Paint segue as mesmas regras para todos os participantes, exceto streamers.
Desenhos feitos na aba Jogo chegam a todos que veem a cena; desenhos de um GM na
aba GM ficam só com os GMs. O servidor registra o autor e a revisão de cada
desenho: jogadores apagam, movem, alteram o estilo e limpam apenas os próprios
desenhos (**Limpar meus desenhos**), enquanto GMs editam todos e **Limpar camada**
remove todos os desenhos da aba ativa. O Mini Paint e a seleção do GM enviam só os
desenhos alterados (`drawings` `patch`), permitindo desenhar ao mesmo tempo. Desfazer
e refazer restauram apenas os desenhos do próprio autor. Desenhos de outros
participantes recebidos durante um gesto aparecem quando ele termina. O comando
`drawings` `replace`, exclusivo do GM, continua disponível para quem substitui o
documento inteiro e preserva autores e revisões. Desenhos salvos antes da 0.3.8 não
têm autor registrado e só GMs podem editá-los.

Os controles de portas no mapa mostram uma porta aberta verde, uma porta fechada
dourada ou um cadeado coral conforme o estado. Não há legenda abaixo dos ícones;
tooltips e nomes acessíveis traduzidos identificam o estado. Clique/Enter continua
operando portas destrancadas. Uma porta trancada permanece assim até para o mestre:
primeiro clique com o botão direito para destrancar, depois clique ou Enter para
abrir. O servidor também recusa o gesto comum do mestre se a porta tiver sido
trancada nesse intervalo. Edições explícitas de estado e interações programadas
para jogadores mantêm seus contratos.
Localizar um elemento pela Automação centraliza-o suavemente e aproxima o zoom
até pelo menos 150%. Um zoom maior escolhido pelo usuário é preservado; pings
comuns de foco mantêm o zoom atual. O GM pode afastar até 10% para enxergar uma
área maior do mapa; os demais perfis mantêm o mínimo de 35%. Todos mantêm o
máximo de 320%.

Ações da dock que alteram dados compartilhados usam as projeções existentes do
servidor: desenhos, tokens, imagens, paredes e portas, iluminação, efeitos, cartas
e áudio. O domínio responsável filtra conteúdo privado do GM. Selecionar ferramenta,
mover a câmera, abrir diretórios ou a mão privada e personalizar a dock continuam
sendo ações pessoais da interface. `tests/e2e/dock_broadcast.py` verifica clientes
GM, jogador e streamer conectados, incluindo medições e desenhos privados.
`tests/e2e/shared_drawings.py` verifica quatro jogadores, um GM e um streamer
compartilhando medições e desenhos.

`maps/frontend/` separa modelos de entidades, modelos/UI de funcionalidades, utilitários e widget do tabuleiro. O widget coordena renderização, entrada, agendamento/cache/pré-carregamento de tiles, camadas nativas, polígonos de visão, luzes e shaders. As funcionalidades incluem paredes, tokens, desenhos, medidas, efeitos e seleção. Testes de algoritmos ficam ao lado dos modelos e são empacotados por `maps/scripts/test_models.cjs` para o executor de testes do Node.

Mantenha um sistema de coordenadas consistente: pixels lógicos da cena, origem superior esquerda e centro dos tokens como âncora. Pan/zoom convertem posições em coordenadas CSS da área visível; a densidade de pixels altera a resolução de renderização. Misturar unidades desalinha seleção, tokens e luzes. A API de sobreposição oferece conversão explícita em vez de expor o renderer PixiJS.

Operações assíncronas pertencem a uma página, tabuleiro, ativação ou montagem. [`Lifetime`](../../gravewright/modules/static/gravewright_modules/lifetime.js) cancela chamadas e remove assinaturas; os fontes de mapas possuem utilitários próprios. Adicione/remova listeners e observers com seu proprietário. Libere recursos gráficos e tarefas pendentes ao encerrar o tabuleiro ou trocar de cena. Listener ou API que sobrevive ao contexto pode atualizar a próxima cena com dados antigos.

Atualizações da cena atual preservam posição/zoom da câmera, imagens dos tokens
e camadas montadas, inclusive revisões causadas por automações de teleporte.
Somente a troca de cena redefine a câmera. Revisões do mapa atualizam os tiles
existentes pela URL e mantêm os tiles anteriores decodificados visíveis até os
substitutos estarem prontos; requisições superadas não podem desenhar uma revisão
antiga. Uma falha na substituição mantém a imagem atual durante as tentativas
limitadas de recuperação. Ocupação e geometria das regiões atualizam sua própria
sobreposição, mantendo montados os recursos de piso, luz e shader não afetados.

Nomes de tokens, iniciais sem imagem e indicadores de condições são rasterizados
com densidade ajustada ao zoom da câmera e à resolução do renderizador. Faixas de
densidade em potências de dois, limitadas a oito, mantêm o texto ampliado nítido
sem recriar texturas ao mover a câmera ou dentro da mesma faixa de zoom. Os textos
externos usam fonte sem serifa, alinhamento central, contorno fino e espaçamento
entre linhas para as condições abaixo do nome. O cenário
`tests/e2e/token_text_resolution.py` verifica zoom, telas comuns e de alta densidade,
alterações de nomes e descarte do renderizador.

**Configurar token** permite ao mestre escolher a cor e o público de cada barra:
todos, dono e mestre ou somente mestre. O servidor omite as barras restritas do
estado enviado a cada participante. As opções de exibição da ficha continuam
como padrão até serem substituídas. Essas configurações pertencem ao token da
cena, são preservadas ao duplicar e não alteram o esquema da ficha do sistema.
As barras mantêm distância de 5px acima/abaixo do token; nome e indicadores de
condições reservam espaço para elas. Não são adicionados valores numéricos às barras.
O nome pode aparecer sempre, somente ao selecionar, somente ao passar o mouse ou
ao selecionar/passar o mouse (padrão de compatibilidade). Uma opção por token controla
o indicador de turno: contorno verde estático no turno atual e contorno tracejado
discreto no próximo. `tests/e2e/token_appearance.py` verifica salvamento pela interface,
permissões por destinatário, cores, indicadores e a janela em telas grandes/pequenas.

Confirmações de tokens e estados em tempo real podem conter metadados nativos
`teleports: [{id, version}]`, filtrados pelos tokens visíveis ao destinatário e
suas revisões exatas. A área de tokens conserva cada revisão de teleporte aceita
nas leituras normais. O movimento não é interpolado e somente o objeto Pixi
daquele token é recriado no destino; entregas repetidas mantêm a mesma recriação.
Identidade lógica, seleção e dados da ficha são preservados, e cargas de imagens
antigas não podem restaurar um objeto anterior.

Comandos de tokens bem-sucedidos aplicam o estado autorizado recebido na
confirmação. Eles não repetem o GET de tokens nem solicitam novamente as camadas;
mudanças confirmadas da cena chegam pela assinatura existente em tempo real.
Falhas e conflitos de versão continuam recarregando o estado autorizado. Um
movimento sem deslocamento e sem caminho percorrido não grava nem entra no
estado ocupado. Caminhos que saem e retornam à mesma posição continuam sendo
operações reais para preservar a automação de entrada/saída de regiões.

A seleção, colocação, edição e movimentação nas ferramentas não exibem avisos
de instrução nem parágrafos de tutorial contextual. Mantenha controles, progresso
numérico, validações e erros de operação disponíveis. As instruções ficam na
documentação e na ajuda aberta explicitamente, em vez de mensagens recorrentes
sobre a área de trabalho.

A área de tokens salva silenciosamente, inclusive quando a confirmação demora.
Comandos pendentes mantêm a proteção de interação para edições concorrentes.
Erros continuam imediatos; instruções e progresso rotineiros de movimento não
exibem avisos no canto. Resumos de rota, unidades padrão e a ação de usar a rota
sugerida passam pelo Translator, incluindo números no formato do idioma; nomes
de unidades personalizados da cena permanecem como conteúdo autoral.
Textos de estado que não mudaram não são reescritos a cada renderização.

Prévias locais de tokens reutilizam as chaves das camadas da cena e a atualização
de imagens enquanto suas entradas imutáveis continuam iguais. Elas não percorrem
todas as transformações das imagens nativas nem reconstroem o índice de origens
dos componentes a cada quadro. Um novo estado de imagens continua atualizando
suas transformações e arte; mudanças de paredes, efeitos, identidade da cena e
papel continuam invalidando os recursos correspondentes.

Notificações de movimento atualizam camadas e tokens sem reconstruir o diretório
de atores ou painel de combate que não mudaram. Edições de atores/combate e outros
comandos de tokens mantêm as notificações correspondentes. Notificações pareadas
de camadas/tokens entregam o áudio espacial uma vez pela atualização de tokens;
edições independentes de camadas continuam atualizando o áudio. Autorização atual
e eventos de mudança para extensões são preservados.

O teleporte na mesma cena avança a revisão do token, não a dos metadados da cena
ou do raster. Suas notificações de camadas/tokens entregam mudanças de região e
aparência sem solicitar outro manifesto nem alterar as URLs dos tiles existentes.
Portais repetidos preservam os pisos decodificados e as texturas do mapa já carregadas.

A arte de uma peça é uma pequena malha no formato do token: a elipse em pé,
recortada ao retângulo da arte, com UVs que giram a arte dentro dela
(`model/piece-disc.js`). Ela preserva a posição e o recorte da arte, ficando abaixo
do limite de 100 vértices do agrupamento do Pixi, o que permite às peças dividir
chamadas de desenho sem um passe de stencil para cada uma. A textura da arte
pertence ao pool compartilhado de assets; liberar uma peça destrói seus objetos
visuais e sua geometria sem destruir a textura compartilhada. Os glifos das condições só são recriados quando o conjunto
de condições ou a sua disposição muda, não ao passar o mouse ou selecionar.

### Atualizações de imagens nativas

`SceneImageArt` atualiza texturas de imagens comuns independentemente das demais
chaves das camadas da cena. Uma troca de origem mantém o sprite e sua imagem anterior até
decodificar a nova textura; resultados atrasados não substituem estados mais
novos nem uma cena encerrada. Efeitos, paredes, desenhos e cartas nunca tocam as
camadas de imagens; uma mudança no conjunto de imagens, superfícies ou marcadores
vincula a arte atual de forma síncrona a partir dos recursos retidos. Superfícies
compostas e pisos agrupados usam um cache separado com o mesmo ciclo de vida.
Composições inalteradas também são vinculadas de forma síncrona; trocas de material mantêm a
imagem atual até terminar a decodificação. Mudanças de máscara, geometria,
componentes do grupo ou visibilidade revogam imediatamente a cobertura antiga.
A composição fecha todos os bitmaps de entrada, inclusive em falhas e
cancelamentos, e não publica pisos parciais. Cada cache de imagens conserva no
máximo oito texturas ociosas e 16 MiB de dados RGBA decodificados ociosos,
removendo as entradas usadas há mais tempo. Trocar de cena/papel ou encerrar o tabuleiro
cancela tarefas pendentes e libera texturas/bitmaps. Apenas imagens da projeção
autorizada são solicitadas; aparências inativas não são pré-carregadas.

Referências de imagens de tokens aguardam o descarregamento pendente da mesma
URL antes de carregar novamente. Caso contrário, o loader do Pixi pode devolver
a textura antiga do cache enquanto o descarregamento está prestes a destruí-la.
URLs diferentes continuam concorrentes. Descarte aplicações com as opções
explícitas `removeView: true, releaseGlobalResources: false`: o booleano `true`
também libera pools globais ainda usados por outros tabuleiros e prévias.
Texturas da cena e recursos do renderizador continuam sendo liberados pelo dono.

Imagens privadas do GM e marcadores de Objetos vazios continuam visíveis com 55%
de opacidade em todas as abas; seleção e interação ficam restritas a GM. Desenhos
privados multiplicam sua opacidade original pelo mesmo fator. As projeções do
servidor continuam excluindo elementos privados de jogadores/streamers.

A entrega em tempo real envia `maps.layers` e `tokens.state` confirmados antes
das atualizações dependentes de áudio/combate. Cada entrega mantém sua própria
verificação de autorização. Mudanças disparadas por tokens podem compartilhar
a revisão da cena; não descarte estados apenas porque essa revisão é igual.

### Trabalho de iluminação e visão

`SceneLayers` mantém uma chave para cada parte da cena (`SceneRenderKey.layers`).
Somente outra cena, bloco, papel, tamanho da cena, tamanho da célula ou perfil de
qualidade remonta todas as camadas. Imagens, arte de portas, desenhos, cartas,
zonas, névoa e efeitos (luzes, partículas, shaders e o buffer de luz) são
atualizados a partir da própria chave; sons espaciais não desenham nada e não
mudam nenhuma chave. Desenhos e cartas são reconciliados por linha: um traço novo
acrescenta um nó, e uma carta movida ou girada mantém o seu nó. Os efeitos mantêm
o relógio da animação nessas atualizações.

`LightPolygons` guarda um polígono de oclusão por luz e o reutiliza nas máscaras,
no atlas de luz e na penumbra do mestre. O polígono só é recalculado quando a luz
se move ou muda de alcance, cone ou elevação, ou quando muda uma parede dentro do
seu alcance; abrir uma porta recalcula apenas as luzes que a alcançam. Uma luz
desligada conserva o seu polígono. Cenas com pelo menos 128 segmentos de parede
que bloqueiam luz calculam os polígonos que faltam em um worker de visibilidade
quando disponível; cenas menores e workers indisponíveis usam a mesma geometria
de forma síncrona. Enquanto isso, a luz
mantém o polígono anterior (deslocado, se ela se moveu) e uma luz nova aparece
quando o polígono fica pronto. Nós das luzes e carimbos do atlas são mantidos para
luzes cuja linha e polígono não mudaram. `createVisibilityContext` compartilha os índices de paredes e mantém no máximo
oito subconjuntos para alcance finito ou elevação. Preserve a aritmética dos
raios e a composição das paredes: trocar a BVH pode mudar o arredondamento em
extremidades coincidentes.

Quadros de tocha e pulso atualizam sprites aditivos do Pixi sobre texturas de
atenuação imutáveis. Shaders recebem uma textura renderizada na GPU; apenas
partículas que reagem à luz pedem amostras na CPU, limitadas a oito por segundo.
Os perfis mantêm suas taxas de animação. A cena possui o pool de texturas e o
libera depois dos vínculos dos shaders, do atlas e das camadas de sprites.

Mudanças de visão são agrupadas uma vez por quadro de animação. Cenas com pelo
menos 128 segmentos de parede usam o worker de módulo da mesma origem gerado em
`vendor/visibility-worker.js`; cenas menores ou sem worker usam a mesma geometria
de forma síncrona. O worker mantém uma tarefa ativa e o último estado pendente,
transferindo buffers de coordenadas. Observadores nativos levam um `sourceId`
para que o movimento preserve a última visão concluída enquanto calcula a
seguinte. Trocas de seleção, alcance, elevação, cone ou prévia revogam essa visão
imediatamente. Uma mudança de paredes envia as paredes novas ao mesmo worker
e revoga respostas calculadas com as antigas. O véu restrito só fecha até chegar a nova
visão quando algo novo bloqueia a vista (`model/sight-walls.js`): uma porta que entra ou
sai da visão não conta, embora o servidor passe a enviá-la como porta ou como parede
comum. Uma troca de cena encerra o worker. Enquanto o worker ainda deve
polígonos de luz, o véu irrestrito do mestre mantém os pixels atuais e é repintado
uma vez quando eles chegam. Não
reutilize a visão entre esses limites nem arredonde o alcance configurado ou as
posições dos tokens para células.
Movimento pendente preserva a textura do véu até o resultado chegar; a visão do
mestre sem prévia reutiliza o véu estático sem repintar ao mover tokens.

Ao medir, compare quadros completos e tarefas de worker concluídas. Enfileirar
não equivale a concluir, e WebGL por software em navegador headless não comprova
desempenho de uma GPU física. Gere as entradas do tabuleiro e do worker juntas
pelo build normal de arquivos.

### O que os módulos desenham

[`module-graphics.js`](../../gravewright/maps/frontend/widgets/game-board/lib/module-graphics.js)
guarda as camadas de `api.renderer`. `aboveMap` e `belowTokens` são grupos de renderização dentro
do mundo do tabuleiro. Os tokens são SVG sobre o canvas, então `aboveTokens` usa um segundo canvas
transparente sobre eles, criado com a primeira camada desse tipo e removido com a última; cópias
das máscaras de visão, névoa e células recortam dele o que o membro não pode ver. Uma falha ao
desenhar uma dessas camadas remove a camada e refaz o quadro sem ela (`model/render-guard.js`).

## Estendendo a interface

Os módulos completam a mesa pela [API de módulos](module-api.md); não há outro registro.
[`areas.js`](../../gravewright/modules/static/gravewright_modules/areas.js) conhece as *instâncias*
de cada área (uma ficha aberta, o painel do chat, uma mensagem na tela) e o que os módulos
acrescentaram a ela, e aplica um ao outro quando qualquer dos dois aparece.
[`workspace.js`](../../gravewright/modules/static/gravewright_modules/workspace.js) encontra as
instâncias na página.

O código nativo não importa o motor. Ele publica o que desenha e pede entradas de menu, comandos e
atalhos por
[`table-hooks.js`](../../gravewright/modules/static/gravewright_modules/table-hooks.js), que não faz
nada sem módulos. Para abrir uma parte nova da mesa aos módulos, declare a área em
`contracts/frontend.json`, regenere o contrato e ligue as instâncias em `workspace.js`. Um elemento
substituído mantém na página o conteúdo nativo, escondido com `data-gw-covered`.

## Verificação do frontend

Execute as verificações afetadas pela alteração:

```sh
node --test tests/modules/*.test.mjs tests/effects/*.test.mjs
npm test --prefix gravewright/maps/frontend
uv run --locked python tests/e2e/frontend_api.py
```

Para renderização/interação, use cenários relevantes de `tests/e2e/`, incluindo `mixed_selection.py`, `token_routes.py`, `light_rendering.py`, `effect_geometry.py`, `effect_pixels.py`, `map_prefetch.py` e `realtime.py`. O ambiente de navegador está descrito em [testes](testing.md). Verifique sessões de mestre e jogador quando houver permissões distintas e valide limpeza/reconexão de assinaturas novas. Mantenha textos e catálogos alinhados aos idiomas suportados pela aplicação.

A seleção da cena respeita a aba ativa: Jogo seleciona tokens de jogo e cartas; Paredes seleciona paredes; Iluminação seleciona luzes; Efeitos seleciona efeitos; Som seleciona fontes de som; Imagens seleciona imagens públicas. GM seleciona tokens privados, imagens privadas e regiões. Desenhos e medições são editados pelas ferramentas próprias. Clique, seleção por área, menus de contexto e Selecionar tudo respeitam esse limite; trocar de aba cancela gestos de seleção pendentes.

Em **Paredes → Selecionar**, arraste uma ponta para aumentar, reduzir ou mudar a direção dos segmentos retos de paredes e portas. Pontas unidas se movem juntas; Shift arrasta somente uma ponta. Arrastar o meio do segmento apenas o seleciona. Clique duas vezes em uma parede para inserir um nó; Escape cancela o gesto. Delete/Backspace e **Remover seleção** excluem as paredes e portas selecionadas imediatamente, sem confirmação. A ação separada **Limpar todas as paredes da cena** mantém sua confirmação para a cena inteira.

Ao desenhar paredes manualmente, o botão direito encerra o traçado atual e
descarta apenas a prévia inacabada. Segmentos concluídos, inclusive um que já
esteja sendo salvo, permanecem. O clique de cancelamento não abre o menu de
contexto nem move o mapa; o próximo clique esquerdo começa um novo traçado.
Fora de um traçado em andamento, o menu do botão direito continua disponível.

Seleções com mais de 500 paredes/portas são removidas em lotes sequenciais de no
máximo 500 IDs, respeitando os limites do servidor e do WebSocket. Cada lote tem
seu próprio recibo para repetição; objetos não selecionados nunca são incluídos.
A ferramenta permanece ocupada até terminar. Se um lote falhar, os próximos
param, a cena é atualizada e os objetos restantes continuam selecionados com o
diagnóstico do servidor. Lotes concluídos permanecem aplicados. Fechar o espaço
de trabalho interrompe os lotes que ainda não foram enviados.


A barra superior usa F1–F7 na ordem visual: Jogo, Mestre, Imagens, Som, Efeitos, Paredes e Iluminação. Esses atalhos globais aparecem nas configurações e podem ser alterados. F5 seleciona Efeitos em vez de recarregar quando a mesa aceita atalhos; Ctrl+R continua disponível para recarregar. Ações ocultas ou indisponíveis não são acionadas, e digitar ou usar um modal não troca de aba.

A barra inferior separa, por padrão, as ferramentas da camada atual dos botões com nome de Chat, Personagens e Combate. O botão Painéis lista os diretórios de cenas e conteúdo, busca, configurações e ferramentas da campanha. As preferências pessoais permitem ordenar, ocultar ou fixar esses controles. As ações e os atalhos originais são preservados: os atalhos funcionam com o menu fechado, e controles indisponíveis continuam indisponíveis. Escape devolve o foco ao botão Painéis; clicar fora ou mover o foco para fora fecha o menu. Em telas estreitas, os controles fixados ocupam linhas adicionais e a lista de painéis permite rolagem.

O cabeçalho do chat separa as ações próprias dos controles padrão de Restaurar disposição, Minimizar/Restaurar e Fechar. O botão de minimizar participa do contrato compartilhado de janelas, evitando a duplicação do controle. Em telas estreitas, o cabeçalho fica abaixo da barra superior; o chat destacado mantém Limpar histórico para o GM e Fechar.

O menu da mesa segue a ordem Mesa, Sistema, Extensões, Preferências, Interface,
Interação, Bandeja de dados e Atalhos. A aba de configuração da Bandeja de dados
é exclusiva do mestre.
Sistema é somente leitura: mostra nome, identificador, versão e disponibilidade
do sistema selecionado, sem controles para trocar, desativar ou personalizar.
A antiga rota de troca de sistema pela mesa rejeita mudanças, e a rota de módulos
preserva a versão selecionada do sistema. A edição da campanha fora desse menu
mantém o comportamento existente. Outros sistemas continuam nos catálogos globais.

Extensões lista os módulos comuns instalados, incluindo Translator, com controles
de ativação para o mestre. A configuração do Marketplace também fica nessa aba.
Preferências reúne qualidade visual, exibição de condições e ajustes fornecidos
por módulos. Interface contém idioma e configuração da dock; Interação contém
pings, ponteiros e foco da câmera; Bandeja de dados contém a seleção de dados
compartilhada. Cada seção tem uma aba própria com acesso direto aos controles.
As abas aceitam setas, Home e End e informam
a seleção às tecnologias assistivas. `tests/e2e/house_menu.py` cobre mestre,
jogador e streamer, nomes longos, en/pt-BR/es e telas desktop/mobile com dados
descartáveis.

O Inside inclui a seção Tema para proprietários e jogadores, com as paletas
Clássico, Oceano, Floresta e Ametista. As cores compartilhadas da interface mudam
imediatamente, inclusive na mesa. A escolha é local ao navegador
(`gravewright.interface-theme`), não aos dados da campanha. Uma escolha ausente ou
inválida usa Clássico; se o armazenamento estiver indisponível, a seleção continua
funcionando e um aviso informa que ela não foi salva.

Criar uma subpasta em Cenas, Personagens, Diários ou Itens abre a pasta-mãe após a
confirmação do servidor. O estado aberto usa a preferência existente do diretório
no navegador, mantendo a nova pasta visível após recarregar. Uma criação que falha
não altera o estado aberto ou fechado da pasta-mãe.

### Ajustes de entrada da mesa

GMs e jogadores veem **Ajustes de entrada** ao entrar na mesa: modo de interface,
estilo de condições e qualidade de renderização, usando os controles existentes.
**Não mostrar novamente ao entrar na mesa** fica salvo no servidor para o vínculo
daquele participante com a campanha, independentemente da ocultação dos primeiros passos do GM. Começa desmarcado; apenas abrir ou cancelar a
modal não impede sua exibição nas próximas entradas. **Aplicar** salva as escolhas
e o checkbox. Interface/condições/qualidade mantêm seus escopos atuais de
armazenamento no dispositivo. O participante pode reabrir a modal em **Interface →
Ajustes de entrada** (jogadores também podem usar **Primeiros passos**) e desmarcar a opção para voltar a
exibi-la ao entrar. Streamers e janelas de chat destacadas não recebem a modal.

Selecionar um modo de interface muda a mesa imediatamente, sem recarregar a
página nem salvar a prévia. **Aplicar** confirma a escolha; Cancelar, Escape ou
fechar a modal restaura o modo anterior.

A modal usa o formulário e o cabeçalho compartilhados e o Translator. Falhas de
leitura ou gravação exibem um erro; falhas ao salvar mantêm a modal aberta. Sair
da página ou perder acesso cancela o trabalho pendente.
`tests/e2e/entry_preferences.py` cobre novas entradas, ocultação em outro contexto
de navegador, reabertura, fechamento pelo teclado, falhas de armazenamento/rede
e en/pt-BR/es em desktop, 390px e 320px.

### Preferências e composição da bandeja de dados

Em **Bandeja de dados** da mesa, o mestre seleciona os atalhos de
dados exibidos para todos os participantes. Os 18 tipos ficam selecionados até o
mestre salvar uma escolha; pelo menos um deve permanecer selecionado. Essa é uma
configuração da campanha armazenada no servidor, com autorização de mestre,
conflitos de revisão e recibos de operações. Clientes conectados atualizam após a
confirmação da transação e ao reconectar. A seleção não restringe a gramática de
dados: **Outras faces** e expressões digitadas continuam disponíveis. Exportações
de campanha que incluem configurações levam essa seleção; restaurar um arquivo
antigo sem ela preserva a seleção atual. Mesclar conteúdo mantém a seleção da
campanha de destino.

A bandeja preserva o rascunho ao fechar e reabrir. **Manter aberta** é uma preferência
pessoal do navegador, separada por perfil e campanha. Os controles de quantidade
ajustam diretamente cada grupo de dados; as opções de seleção, descarte e explosão
se expandem para o grupo selecionado. Selecionar ou ajustar uma fórmula pronta
atualiza imediatamente a expressão final; apenas trocar de aba preserva uma
expressão editada manualmente. Campos inválidos de uma fórmula pronta impedem a
rolagem até serem corrigidos ou a expressão final ser editada explicitamente.

A janela mantém as dimensões escolhidas entre abas e usa duas colunas quando sua
própria largura permite. O rodapé fixo mantém explícitos os destinos público e
mestre. **Mais opções** contém o nome da rolagem e as repetições independentes,
com um resumo dos valores ativos quando recolhido. Favoritos e expressões recentes
ficam disponíveis nas duas abas e mantêm as chaves existentes de armazenamento no
navegador. Os novos textos usam a integração do Translator e os catálogos revisados.

`tests/e2e/dice_tray_ui.py` verifica a interface com sessões descartáveis de mestre,
jogador e streamer, atualização compartilhada da seleção, escritas negadas,
conflitos de revisão, composição manual e por fórmulas, favoritos, rolagens públicas
e privadas, janelas destacadas e inglês, português e espanhol em 1440, 390 e 320px.
No Linux, use um caminho de saída curto e novo dentro da instalação, por exemplo
`--output data/du-check`, junto de `--browser-executable` apontando para um Chromium
existente. A cobertura específica de serviços e arquivos de campanha fica em
`gravewright.dice.tests.test_preferences`.

### Cabeçalhos compartilhados e dimensões

Janelas flutuantes e modais da aplicação usam os mesmos controles no cabeçalho,
na ordem **Restaurar layout → Destacar janela → Minimizar → Fechar**. Os fluxos
nativos de fechamento e as proteções durante salvamentos continuam ativos. A
moldura compartilhada não força a altura pelo conteúdo nem desativa o ajuste
vertical. Cada componente mantém suas dimensões normais, com rolagem limitada
pela tela. O formulário da bandeja ocupa a altura escolhida e mantém os botões
de ação no rodapé.

Isso inclui Medição e Mini Paint: as paletas usam a mesma moldura compartilhada.
Os cabeçalhos têm altura, tipografia, dimensões dos controles, fundo e bordas
padronizados. Os widgets nativos atualizam seu conteúdo preservando os controles
da moldura, seus eventos e o estado minimizado. Widgets destacados mantêm a
identidade de seu portal, para que as atualizações cheguem à mesma janela no
documento atual. Escape cancela a edição de texto ou o gesto ativo antes de
fechar a ferramenta. `tests/e2e/tool_window_frames.py` exercita as ferramentas
reais nos dois modos, incluindo atualizações, restauração, minimização,
destaque/retorno, fechamento e telas estreitas traduzidas;
`tests/e2e/drawing_text.py` cobre edição e cancelamento de texto.

As páginas iniciais em `/inside` definem `data-window-controls="close"` no documento:
suas janelas mantêm a mesma barra de título, com **Fechar** como único controle, e não
podem ser redimensionadas. A janela da campanha, o convite, a remoção e a entrada por
código usam um único layout montado no servidor em `inside/dialog.html`;
`tests/e2e/inside_windows.py` compara essas janelas.

As remoções na mesa passam por `confirmRemoval({title, name, text, action})` ou
`confirmSelectionRemoval(count, action)`, de `gravewright_table/form-modal.js`.
As duas abrem a mesma janela: Cancelar recebe o foco e o botão vermelho à direita
faz a remoção. `tests/e2e/removal_confirmation.py` percorre essas remoções.

Seletores e editores de paredes, luzes, partículas e shaders também usam essa
moldura, incluindo os editores do construtor de mapas e a biblioteca da mesa.
Os cabeçalhos dos seletores vêm antes das prévias e das opções com rolagem.
A movimentação pertence ao controlador compartilhado; atualizar uma prévia não
pode sobrescrever a posição da janela. Editores incorporados fornecem seu
cabeçalho à modal que os contém, sem criar outra moldura.
`tests/e2e/source_window_frames.py` verifica essas janelas, seus controles e
seu ciclo de abertura e fechamento nos dois modos de interface.

Chat, Personagens, Combate e os demais diretórios da mesa mantêm a altura normal
dos painéis e redimensionamento nos dois eixos. As dimensões encolhidas salvas
pela implementação anterior de altura automática recuperam a altura original
uma vez, preservando a largura e mantendo a posição dentro da tela. Os tamanhos
escolhidos depois, inclusive menores, persistem ao fechar, minimizar e reabrir.

Janelas reativas destacadas liberam seus vínculos antes de voltar à aplicação.
O foco da modal e a interação com o fundo acompanham o documento atual e o estado
minimizado. `tests/e2e/window_frames.py` verifica dimensões, ordem dos
controles, painéis nativos, proteção de salvamentos, retorno da janela destacada e
Preferências reativas com dados isolados. No Linux, use um diretório novo e curto,
como `--output data/f1`.

### Modos de interface da mesa

**Logo → Interface → Modo de interface** permite escolher **Gravewright Mode**
(o padrão), preservando as preferências existentes, ou **Classic Mode**. A escolha
e a largura da lateral Classic são preferências pessoais do navegador, separadas
por perfil e campanha. Trocar o layout mantém o tabuleiro e os componentes nativos.

Classic mantém o menu superior e os botões originais das ferramentas de cada
camada à esquerda, centralizados verticalmente sobre o mapa em uma dock escura
com borda discreta, cantos externos arredondados e sombra suave. Os ícones mantêm
seus tamanhos atuais e os botões de 36px; a ferramenta ativa usa fundo suave e
borda interna na cor da camada. O foco pelo teclado clareia e amplia o ícone.
A seta abaixo das ferramentas recolhe ou expande a barra; essa escolha é salva
nas preferências pessoais de layout. A lateral direita recebe os diretórios reais de Chat,
Personagens, Cenas, Diários, Itens, Combate e Compêndios. Mapas mentais, Pistas e
Relógios de progresso mantêm suas modais originais, tanto por botões fixados quanto
pelo menu Painéis. A disponibilidade continua respeitando recursos do sistema,
permissões e dados. A barra tem uma única linha e respeita a posição e a ordem
escolhidas pelo usuário na dock. O padrão do GM é Chat, Cenas, Personagens, Diários
e Combate. No Classic, jogadores começam com Chat, Personagens, Combate, Diários,
Itens e Busca; no Gravewright, mantêm Chat, Personagens e Combate. Itens e Busca
seguem a disponibilidade nativa. Personalizações salvas
têm prioridade sobre esses padrões. Entradas fixadas que não couberem vão para
Painéis e voltam à barra quando houver espaço. Abas e controles dividem toda a
largura da barra em espaços iguais. Painéis vem logo após a última aba visível
e reúne o excedente e as entradas configuradas para o menu. Uma seta para a direita
na extremidade recolhe a lateral, usando o mesmo estilo do controle das ferramentas
à esquerda. Restaurar, destacar e
fechar janela não aparecem nesse menu. O botão original de limpar histórico do GM
fica ao lado de Enviar no Classic e retorna ao cabeçalho no Gravewright.
Entradas ocultas continuam ocultas. Pesquisa, assistente e configurações
mantêm suas ações originais na posição escolhida. Ocultar uma entrada preserva
seu atalho. A logo abre a mesma modal nos dois modos, com Sistema somente leitura.

Muda apenas a posição dos diretórios. Mini Paint, medição, visibilidade, cartas,
áudio, imagens, dados, fichas, configuração de cena e editores de mapa mental
mantêm suas implementações e janelas. Editores internos preservam foco modal e
proteções de salvamento. Relógios e pistas fixados continuam no mapa. A lateral
não tem cabeçalho de janela; minimizar e restaurar preservam painel e rascunho.
Arraste a divisória ou use as setas com ela focada para redimensionar. As dimensões
Classic não sobrescrevem as posições salvas das janelas flutuantes, que reaparecem
ao voltar ao Gravewright.

`tests/e2e/classic_mode.py` verifica esses fluxos com campanha e sistema sintéticos
isolados, incluindo desenhos salvos, conteúdo privado para jogadores, troca de
modo, preservação de rascunhos e telas pequenas traduzidas. Use um `--output` novo
dentro da instalação e `--browser-executable`, conforme a documentação de testes.
O estudo independente em `exemplo/` não é importado pela aplicação.

### Menu superior compartilhado da mesa

Os dois modos de interface usam o mesmo menu superior de 36px (`menubar.html`,
`menubar.css` e `menubar.js`). As camadas usam rótulos sem caixa alta forçada e
um indicador discreto na cor de cada contexto. Editar Cena fica no menu de
contexto do diretório de cenas. O menu de
excedentes mantém uma única linha, os controles originais e seus atalhos
configurados, sempre preservando a camada ativa visível. O nome da campanha
é truncado no desktop e cede espaço em telas estreitas. Biblioteca, áudio
individual, configurações, participantes e Sair continuam disponíveis; as ações
excedentes acionam seus manipuladores originais com as mesmas permissões.

O popover de áudio hospeda o componente nativo existente, incluindo a persistência
de mudo, volume e mixer de canais. A logo e Configurações abrem a mesma modal
House. A geometria do Classic deriva o deslocamento superior de
`--game-menubar-height`. `tests/e2e/menubar.py` exercita os dois modos, permissões
de GM/jogador, ações reais, nomes longos de campanha e rótulos traduzidos em
diferentes larguras, usando uma campanha descartável.

As paletas de Medição e Mini Paint podem ser arrastadas pelos cabeçalhos compartilhados
nos dois modos de interface. Suas posições usam as preferências compartilhadas de
janelas por perfil e campanha e persistem ao fechar ou recarregar. Os controles
mantêm seu comportamento original; os cabeçalhos ficam abaixo do menu superior.

Toda superfície ou controle retangular usa cantos de 4px, nas páginas iniciais e
nos dois modos da mesa, incluindo ferramentas flutuantes, menus e janelas destacadas.
Todos os tokens de raio retangular em `css/tokens.css` têm esse valor;
indicadores e controles circulares mantêm sua geometria circular.

As paletas mantêm a tipografia, os ícones, os espaçamentos e os controles de
janela compartilhados. A medição usa manipulação direta: arraste no mapa para
criar, mova a origem para reposicionar, arraste a extremidade para redimensionar
e use a alça lateral para ajustar a abertura ou largura do cone. A roda do mouse
sobre uma alça gira em passos de 5° (Shift: 15°); fora dela, continua controlando
o zoom. As setas ajustam uma alça de tamanho focada em um pixel da tela
(Shift: dez); Escape cancela o arrasto. Shift restringe criação/redimensionamento,
Alt ignora o ajuste à grade e Ctrl adiciona pontos durante o desenho de uma linha.
**Dimensões exatas** começa recolhida e preserva a edição numérica. Os ângulos
exibidos são arredondados para uma casa decimal; mudar somente a cor preserva a
geometria original. O Mini Paint mantém ferramenta, cor e espessura visíveis,
com opacidade e preenchimento de formas em **Aparência**. As configurações
acompanham a ferramenta/seleção; os textos são editados no mapa.
`tests/e2e/tool_gestures.py` cobre gestos, cancelamento, persistência, ajustes
opcionais e layouts compactos em inglês, português e espanhol.


A Medição tem uma única ação de remoção na paleta, **Limpar**, exibida somente
quando existem medições editáveis. Delete/Backspace remove a medição selecionada
no mapa. A paleta não tem botão Nova, aviso de instrução nem contador.
Medição e Mini Paint declaram `data-window-sizing="content"`: a altura acompanha
o conteúdo, inclusive ao recolher ajustes opcionais. Posição e largura salvas
são restauradas, mas alturas fixas antigas são ignoradas. O redimensionamento
manual altera apenas a largura; as outras janelas mantêm seu dimensionamento.

### Mini Paint e texto no mapa

O Mini Paint mantém sua paleta móvel nos dois modos de interface e mostra as
configurações da ferramenta ou seleção ativa. Pincel, linha, seta, retângulo,
elipse, seleção e borracha de traços mantêm suas ações de desenho. Os controles
de traço e preenchimento atualizam diretamente os desenhos selecionados.
**Excluir seleção** aparece somente quando existe uma seleção; Delete remove
esses desenhos. A borracha remove traços editáveis individualmente sob o cursor.

Escolha Texto e clique no mapa para escrever diretamente nessa posição. Dê
duplo clique em um texto editável para reabri-lo. Enter insere uma nova linha;
Ctrl+Enter, **Aplicar texto** ou um clique fora confirmam a edição, e Escape a
cancela. Os controles contextuais oferecem família de fonte, tamanho, cor,
negrito, itálico, alinhamento, largura de quebra de linha, rotação, contorno e
fundo com opacidade. As alças movem o texto, ajustam sua largura e o giram.
As fontes usam as famílias sem serifa, com serifa e monoespaçada disponíveis no
sistema, sem acesso à rede; sua aparência exata pode variar entre dispositivos.

**Limpar desenhos** abre a modal de confirmação da aplicação com a quantidade
de desenhos editáveis na camada atual. Confirmar remove o conjunto registrado
ao abrir a modal, preservando desenhos adicionados enquanto ela estava aberta.
Jogadores limpam somente seus próprios desenhos; o GM pode limpar todos os
desenhos da camada selecionada. Cancelar os preserva, e Desfazer ou Ctrl+Z
restaura uma limpeza confirmada. A limpeza afeta desenhos e textos, nunca
mapas, tokens, paredes ou outros objetos da cena. Permissões e revisões
continuam sendo validadas pelo servidor a cada alteração.

### Seleção de ícones da mesa

A dock compartilhada, as abas Classic e os painéis correspondentes usam os
ícones Game-icons.net incluídos: Poker Hand para cartas, Dice Twenty Faces
Twenty para ações de dados, Treasure Map para cenas, Spell Book para diários,
Crossed Swords para combate e Locked Chest para inventário. Os controles gerais
de edição e janelas mantêm seus símbolos; os atalhos de dados individuais
preservam os formatos de cada dado. Os ícones semânticos `Rpg*` dos templates
renderizam a geometria SVG original com `currentColor`, preservando estilos
escopados e a clonagem dos componentes nativos. Os ícones RPG em JavaScript
usam a mesma seleção pelo helper de máscaras existente. Os arquivos permanecem
locais, com seus créditos e licenças já incluídos. A navegação da mesa usa caixas
de ícones de 22px, e a dock/barra de ferramentas usa 24px. `table-icons.css`
compensa o espaço vazio medido em cada desenho; cartas e diários recebem um
ajuste óptico adicional. As cores preservam o estado de camada/seleção, e o
destaque pelo teclado se combina com essa escala. Os controles SVG nas demais
áreas mantêm o tamanho mínimo de 20px.

### Sons de dados e portas

Os dois modos de interface usam os mesmos efeitos locais, com menos de dois
segundos, em `table/static/gravewright_table/sounds/`. Cada entrada na mesa começa
com o áudio ligado, inclusive após recarregar ou sair com o som silenciado. Volume
geral positivo e níveis dos canais são preservados; volume geral zerado começa em
100%. O controle de alto-falante permite silenciar durante a visita, e o canal
Efeitos do mixer controla esses sons. Restrições de reprodução automática do
navegador continuam valendo até uma interação. A reprodução não acessa serviços externos.

Mensagens de rolagens ao vivo tocam uma vez por mensagem; rolagens privadas tocam
somente para os destinatários autorizados pelo servidor. Histórico, transmissões
e confirmações duplicadas e confirmações antigas de retentativas ficam em silêncio.
Abrir e fechar portas acompanha as transições confirmadas de portas já visíveis
na cena atual. Carregamento de cena, portas recém-reveladas e a primeira projeção
após reconectar ficam em silêncio. Trancar e destrancar não tocam abertura ou
fechamento; uma tentativa bloqueada de abrir porta trancada toca somente no
dispositivo de quem tentou. Permissões e interações configuradas continuam valendo.

`sound-effects.js` limita efeitos simultâneos, descarta reprodução bloqueada pelo
navegador sem repeti-la depois e libera áudio e temporizadores ao terminar,
silenciar, sair da página ou perder acesso. Os avisos dos sons preservam créditos
e licenças das fontes.

### Alcance das portas e retorno de porta trancada

Uma interação direta do jogador com uma porta exige pelo menos um token visível
que ele controle na mesma cena, a até uma célula de distância do segmento da
porta. O alcance usa o ponto mais próximo da área do token, considerando tamanho
da cópia, escala e deslocamentos da grade; também funciona com a grade oculta.
Tokens fora dos limites verticais da porta não concedem alcance. Na grade hexagonal, o
alcance cobre as portas nos lados dos hexágonos do token e dos vizinhos. O servidor lê
posições salvas e permissões do personagem dentro da transação do comando.
Seleção e coordenadas enviadas pelo cliente não concedem permissão. O GM continua
sem limite de distância; streamers continuam somente leitura.

A mesma validação precede a interação configurada da porta para jogadores,
independentemente do estado solicitado. Automações que operam outra porta
indiretamente mantêm seu comportamento. Comandos já confirmados preservam as
regras de repetição por recibo. Tentativas fora do alcance exibem um aviso curto
traduzido junto ao mapa.

Tentar abrir uma porta trancada produz som local e um tremor de apenas 2px no
ícone, usando o token de movimento de 160ms. A área de clique e a posição no mapa
não se movem, cliques repetidos não acumulam animações e movimento reduzido usa
somente opacidade. Fechar a cena cancela animações e temporizadores desse retorno.

### Cartões de rolagem no chat

`/roll 2d6+1` (ou `/r 2d6+1`) publica uma rolagem para toda a campanha,
independentemente do mapa que cada participante está vendo. `/rs 2d6+1` publica
no mapa atual de quem enviou e exige um mapa selecionado e autorizado. Rolagens
de cena acompanham o histórico daquele mapa; as da campanha permanecem ao trocar
de mapa. O servidor aplica esses escopos no envio ao vivo e no histórico.
`/gmroll`, a bandeja de dados e as chamadas existentes da API mantêm seu
comportamento anterior de destinatários e cena. As sugestões dos comandos
descrevem os dois escopos pelo Translator.

`tests/e2e/chat_roll_scope.py` verifica os comandos em dois clientes em mapas
diferentes, navegação, recarga, os dois modos de interface e descrições em
inglês/português/espanhol com dados isolados. `gravewright.dice.tests.test_scope`
cobre filtragem no socket, destinos padrão, validação e repetição de requisições.

Mensagens de dados usam uma única superfície no chat, com autor discreto, nome
opcional escrito pelo usuário, expressão e total em destaque. O template
compartilhado mantém os dados individuais em detalhes expansíveis pelo teclado;
dados descartados ou rerrolados preservam suas marcações. Resultados múltiplos
se organizam em colunas conforme o espaço. Os dois modos de interface compartilham
a apresentação, incluindo indicação de rolagem privada e detalhes traduzidos.

Os ícones seguem o plano confirmado da rolagem: dados poliédricos comuns usam o
ícone correspondente do pacote existente, termos repetidos do mesmo tipo usam
esse mesmo ícone, e conjuntos mistos ou personalizados usam um grupo neutro de
dados. Um título que seja uma fórmula válida mostra a expressão realmente usada;
nomes personalizados são preservados. Isso também vale para o histórico, sem
alterar mensagens salvas nem rolar os dados novamente.

## Experimento de classificação de paredes

A varinha da camada Paredes abre [Detectar paredes](wall-training.md): controles compactos no padrão do sistema, pintura sobre o mapa, detecção local com modelo e perfil de características conforme a arquitetura e confirmação explícita da prévia. O zoom do mestre alcança 12,8×.

## Opções de iluminação dinâmica

A janela compartilhada Visibilidade oferece duas configurações da cena no modo
dinâmico, ambas desmarcadas por padrão. **Manter áreas exploradas** conserva em
cinza escuro o terreno já visto; tokens, portas, desenhos e efeitos fora da visão
atual continuam cobertos. A exploração acompanha a visão dos tokens do usuário
e das fontes de visão compartilhada ativadas, respeitando paredes. A visão livre
do GM nunca registra exploração; a prévia de visão de token do GM tem memória
própria. Acender a luz da cena oculta temporariamente a névoa sem adicionar o mapa
inteiro à exploração.

Na escuridão total, o servidor deixa de enviar as imagens fora da visão.
`model/remembered-images.js` guarda as que já foram vistas, como estavam na última vez, e
só o terreno em cinza as desenha. Uma imagem é esquecida quando seu lugar volta a ser
visto sem ela. Essa memória dura até a página recarregar ou a cena mudar; depois disso,
uma área explorada volta a mostrar suas imagens quando elas voltam a ser vistas.

A exploração é um estado pessoal do navegador, separado por conta, campanha,
mapa, dimensões e papel de prévia. Uma máscara numérica de cobertura (até 1024
pixels no lado maior, um bit por célula) sobrevive à recarga no armazenamento
local; nenhuma imagem do mapa é salva. São mantidos os oito mapas salvos mais
recentemente. Não há sincronização entre navegadores; desmarcar a opção oculta
sem apagar o histórico. Falhas no armazenamento mantêm apenas a memória da
visualização atual.

**Tokens do GM respeitam paredes** aplica as regras existentes de colisão aos
comandos e prévias de arraste do GM, incluindo teclado e rotas. Portas abertas,
paredes atravessáveis e elevação mantêm o comportamento existente. A validação
ocorre no servidor e no cliente. Fora do modo dinâmico ou com a opção desmarcada,
o movimento do GM continua livre; a colisão dos jogadores não muda. Clientes
antigos que omitem essas duas configurações preservam os valores salvos.

`tests/e2e/dynamic_exploration.py` verifica pixels reais da névoa, ocultação de
criaturas, recarga, colisão do GM por arraste/teclado e controles EN/PT-BR/ES com
dados isolados.

## Acompanhamento de token pela câmera

Mover um token selecionado e controlado mantém seu centro dentro da área útil do
mapa, reservando espaço para a barra superior, a dock e a lateral Classic. O
acompanhamento desloca apenas o eixo necessário e preserva o zoom; tokens parados
e mudanças de seleção não reenquadram a câmera. A seleção múltipla mantém um alvo
estável em vez de alternar entre tokens. A execução de rotas e movimentos
confirmados por outro cliente seguem a mesma regra para o dono que selecionou o
token.

O acompanhamento pelo teclado usa a posição exibida do token sem acrescentar
animação ou ciclo de aceleração à câmera. A preferência por movimento reduzido
preserva, portanto, o comportamento instantâneo existente. Durante o arraste, o
token permanece preso ao cursor até ser solto, quando o acompanhamento retorna.
Pan manual, zoom pela roda e foco explícito têm prioridade. Requisições de câmera
são agrupadas por quadro; o carregamento do terreno usa o intervalo existente de
80 ms da câmera. Trabalho pendente é cancelado ao trocar cena ou seleção e ao
fechar o mapa. A câmera de outros usuários não é alterada.

`tests/e2e/token_camera.py` verifica teclado, os dois layouts de interface, pan e
zoom manuais, fim do arraste, movimento do dono e limpeza ao trocar cena com dados
isolados. A geometria e as regras de seleção têm testes Node específicos.

## Movimento diagonal de tokens

Segure duas setas perpendiculares para mover os tokens selecionados na diagonal.
Os dois eixos avançam uma célula em uma única operação, com as mesmas verificações
de paredes e portas usadas no arraste. Setas opostas anulam seu eixo; a repetição
usa as setas ainda pressionadas. Soltar uma seta mantém o outro eixo na próxima
repetição. O arraste com o mouse e as rotas com Ctrl+clique aceitam segmentos
diagonais, preservando o encaixe na grade e a exceção com Alt.

Na grade hexagonal, as mesmas teclas alcançam os seis vizinhos, e as rotas e a régua
contam hexágonos: veja a [direção do hexcrawl](hexcrawl-direction.md#tokens-e-distância).

O teclado combina eventos por quadro e guarda no máximo uma repetição enquanto
um movimento é salvo. Perder foco, focar um editor, trocar ferramenta/seleção e
encerrar o controle limpam teclas e passos pendentes. `token-arrows.test.js` cobre
combinações, soltura e salvamentos pendentes; `tests/e2e/token_diagonal.py` verifica
diagonais pelo teclado e mouse, grade/movimento livre e colisões com portas
fechadas/abertas usando dados descartáveis.

### Revelar nas janelas de documentos

As janelas do mestre para diários, personagens, fichas de token e itens usam o
botão de texto **Revelar** (**Show Players** em inglês) no cabeçalho compartilhado. Ele abre o seletor de
destinatários existente. Páginas dos diários mantêm os filtros de público e as
opções de permissões existentes. Personagens e itens abrem temporariamente como
fichas do sistema somente para leitura, sem alterar as permissões salvas. Tokens
independentes apresentam sua própria cópia. A janela fecha quando o acesso de
90 segundos expira ou é revogado.

O cenário isolado `tests/e2e/show_players.py` exercita as duas sessões de navegador,
os quatro documentos, a preservação das permissões e uma tela estreita.

Diretórios de relógios, pistas e mapas mentais oferecem ao mestre o editor
compartilhado de **Permissões**. Mapas mentais mantêm os demais ajustes em
**Configurar**. Botões do dock dos jogadores aparecem somente quando o servidor
retorna algum documento acessível; remover o acesso também limpa o conteúdo
fixado e fecha sua visualização ou editor. A modal de permissões usa Translator
e abre sobre o diretório, preservando a janela de origem.
`tests/e2e/tool_permissions.py` verifica concessões e revogação ao vivo com dois jogadores.

### Andares no diretório de cenas

Um andar é uma cena comum vinculada ao mapa base por `Scene.parent` e
`Scene.floor`. A árvore, imagem, grade, permissões, objetos e projeto do Map
Builder existentes continuam sendo a fonte dos dados. Submapas comuns mantêm
semântica independente; aninhar um mapa não o transforma automaticamente em andar.

O menu de contexto oferece **Configurar como andar**, **Configurações do andar**
e **Adicionar andar**. A adição aceita um mapa existente ou cria um mapa pelos
fluxos de mapa vazio, upload, Map Builder e Universal VTT. Criação e vínculo são
confirmados juntos: revisão desatualizada da base ou alturas sobrepostas desfazem
o novo mapa e seus arquivos. O contexto superior Scene Levels, seu dock e o
atalho F8 foram removidos. **Editar Cena** continua no menu da cena escolhida.
Todos os formulários usam as modais compartilhadas.

O vínculo contém alturas inferior/superior e alinhamento X/Y em pixels do mapa
base. Vincular não altera imagem, grade, posição dos tokens nem identidade dos
objetos. **Transferir tokens para cá** calcula a chegada pelas grades, escalas
físicas e deslocamentos, permite editar a posição e escolher acompanhantes.
Tokens mantêm IDs e formação; o prédio compartilha um encontro. Encontros
existentes conflitantes são recusados, sem mesclar ordens de iniciativa.
Jogadores veem apenas participantes visíveis a partir do mapa atual. Acompanhamento continua
exigindo destino público e as permissões de cena existentes.

**Remover vínculo de andar** mantém o mapa e seu conteúdo como submapa comum,
após confirmação. **Converter andares existentes em mapas** é uma operação
explícita e confirmada: preserva identidades de objetos/tokens/cartas, ambientes,
permissões e imagens geradas ao substituir os registros antigos por mapas filhos.
**Ver andar existente** mantém acesso ao conteúdo ainda não convertido. Abrir a
aplicação não converte campanhas automaticamente.

O tabuleiro continua rejeitando projeções atrasadas dos andares legados. A API
`levels` permanece compatível com conteúdo não convertido. **Aberturas entre
andares** gerencia superfícies e aberturas com prévia da geometria; **Escadas** cria
regiões de presença pareadas, com retorno e acompanhamento opcionais. Ambas usam
modais compartilhadas. Regiões retangulares existentes também permitem configurar
um destino automático. Entrar na escada transfere o token controlado atomicamente
e preserva o combate; a chegada não provoca retorno até sair e entrar novamente.

A visão entre mapas transforma a geometria pela escala física e alinhamento.
Tokens são projeções sem controle direto e imagens inferiores chegam em um PNG
recortado pelo servidor; mapas privados, neblina e paredes continuam obrigatórios.
Mudanças retiram projeções não autorizadas e invalidam URLs antigas. Famílias com
níveis legados não convertidos mantêm o comportamento espacial legado até a
conversão explícita. Consulte o
[plano de implementação](scene-levels-plan.md) e a [API](api.md#vínculos-de-andar-entre-mapas).
