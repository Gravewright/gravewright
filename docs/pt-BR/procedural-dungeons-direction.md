# Masmorras procedurais: direção de design

[Documentação](../README.pt-BR.md) · [English](../en/procedural-dungeons-direction.md) · [Map Builder](map-builder.md) · [Direção dos Objetos Inteligentes](smart-objects-direction.md)

## Situação e objetivo

Este documento propõe como o Map Builder gera masmorras cujo layout, portas e
mecanismos são conteúdo comum e editável do projeto, e cujos enigmas, portões e
perigos são Objetos Inteligentes comuns. Ele foi redigido em 2026-11-09 a partir de
uma análise deste checkout. O responsável pelo projeto aprovou a direção em
2026-12-05 com as mudanças registradas em
[Decisões do responsável](#decisões-do-responsável); onde este documento e essas
decisões divergem, valem as decisões. As etapas 0 e 1, os doze tipos de mapa da
decisão 9 e os mecanismos sem arte da etapa 2 estão implementados, refinados com
variantes e campos de objetos por tipo pela decisão 10;
[Etapa 1 como construída](#etapa-1-como-construída),
[Etapa 2 como construída](#etapa-2-como-construída) e
[Gerador versão 2 como construído](#gerador-versão-2-como-construído) registram
onde a implementação refina esta proposta. O fluxo para o usuário está no
[guia do Map Builder](map-builder.md#masmorras-procedurais).

## Invariantes

Toda etapa preserva estas regras:

- **O gerador é um assistente de autoria, não um sistema de execução.** Sua saída
  é um documento comum do Map Builder no esquema 3, com blueprints versão 2. Ele não
  acrescenta tipo de nó, evento, regra de execução nem armazenamento de estado ao
  vivo. O jogo usa o motor, as permissões, os recibos, o registro de automação e a
  política de atualização de cena existentes.
- **O documento é a fonte da verdade.** O conteúdo gerado é salvo por
  `builder_services.save` e validado por `builder_services.clean_document`, como
  qualquer edição feita à mão. A receita armazenada é proveniência; nada exige
  executar o gerador de novo para ler, renderizar, atualizar ou arquivar um projeto.
- **Determinístico.** A mesma receita, versão do gerador, ID do projeto e
  classificações de assets produzem o mesmo documento. Uma nova tentativa nunca
  resulta em outra masmorra.
- **Solucionável por construção e verificado.** Toda fechadura gerada tem uma chave
  alcançável; uma geração que não consegue provar isso falha com um diagnóstico em
  vez de devolver um mapa parcial ou insolúvel.
- **Independente de sistemas de RPG.** Os padrões do núcleo usam nós genéricos:
  portas, regiões, mensagens, pedidos de rolagem, teletransporte. Dano, testes,
  monstros e tesouro pertencem aos pacotes de sistema, por meio de um futuro
  contrato autorizado.
- **Somente arte autorizada.** Os pacotes gratuitos incluídos precisam permitir
  redistribuição e preservar origem, licença e créditos. Padrões que dependem
  de arte usam imagens importadas na campanha. O núcleo não distribui arte
  proprietária, listas de monstros, tabelas de tesouro nem texto de livros de
  regras. A decisão 14 substitui a restrição original a toda arte embutida.
- **Somente para o mestre e limitado.** Geração, receitas e proveniência ficam
  visíveis apenas para os mestres da campanha. Tamanho da entrada, trabalho,
  contagem de objetos e tentativas são limitados antes de qualquer operação cara.

## O que já existe

O gerador compõe capacidades existentes em vez de criar equivalentes paralelos.

| Necessidade | Capacidade existente |
| --- | --- |
| Saída editável, validação e limites | Esquema 3 da fonte de `MapBuilderProject`, `builder_services.clean_document`, `LIMITS` |
| Salvamento, conflitos, novas tentativas e desfazer | `save` do projeto com `request_id`/`expected_version`, salvamento automático e histórico de desfazer no cliente |
| Criação de cena e edições posteriores | **Gerar cena** / **Atualizar cena**, manifesto de propriedade, preservação do estado ao vivo |
| Salas e corredores | Pisos (retângulos, contornos em `shape`), paredes, segmentos de porta independentes, junções de parede |
| Portas secretas | `presentation: "secret"` com `discovered: false` em paredes/portas, filtradas dos jogadores; nó **Revelar** |
| Portões | Estado `locked` da porta; **Mudar estado** com `players: true`; `interactionEnabled: false` |
| Chaves e gatilhos | Alavancas, tochas compostas (imagem + luz obrigatória), Objetos Vazios, regiões de presença |
| Lógica | Condição, Switch, Aleatório, All/Any, Obter propriedade, variáveis, sinais nomeados |
| Persistência e tempo | Counter, Once, Cooldown, Delay, Timer |
| Apresentação | Mostrar mensagem, Mostrar handout, Pedir rolagem, Foco da câmera |
| Atalhos | **Teletransporte** na mesma cena, com bloqueio de retorno |
| Comportamento reutilizável com bindings | Definições de `BlueprintTemplate`: `blueprint_templates.clean_definition` e `resolve_definition` |
| Prova pelo motor real | `blueprint_testing.run_draft`: ensaia um documento não salvo e depois desfaz |
| Grafos de presets existentes | `builder/interactive-presets.js` (placa de pressão, interruptor, armadilha, baú e outros) |

Duas restrições moldam o design. Alavancas e tochas exigem uma imagem
(`clean_document` as rejeita sem `assetId`), e uma tocha também exige uma luz.
Objetos Vazios não precisam de imagem, mas são controladores na camada do mestre
que os jogadores não conseguem clicar; seus eventos de área continuam funcionando.
Portas e regiões não precisam de arte. O builder segue **Configurações → Map Builder**
e **Configurações → Mapas**. O teto padrão do raster é 64.000.000 pixels, ou o
limite configurado de mapas, se menor; uma célula de 64 px permite um quadrado
de até 125 × 125 células nesse padrão. Consulte os
[limites atuais](map-builder.md#limites-práticos), em vez da proposta original abaixo.

## Pipeline

A geração é uma cadeia de etapas puras, testáveis separadamente. Cada etapa lê
apenas suas entradas e seu próprio fluxo aleatório.

```mermaid
flowchart LR
    R["Receita"] --> M["Grafo de missão"]
    M --> L["Layout espacial"]
    L --> G["Geometria"]
    G --> P["Padrões de mecanismo"]
    P --> V["Verificação"]
    V --> D["Documento do Builder + relatório"]
```

| Etapa | Entrada | Saída |
| --- | --- | --- |
| Receita | Configurações do mestre | Receita normalizada e limitada |
| Grafo de missão | Receita | Salas com papéis; conexões abertas, com portão, secretas, de mão única e de teletransporte |
| Layout espacial | Grafo de missão, tamanho | Retângulos de sala, corredores e encaixes de porta na grade de células |
| Geometria | Layout, tema | Camadas, pisos, paredes, portas, luzes |
| Padrões de mecanismo | Portões da missão, encaixes, tema | Alavancas, tochas, regiões, Objetos Vazios e seus blueprints |
| Verificação | Tudo acima | Prova de solucionabilidade e de limites, ou um diagnóstico |
| Emissão | Resultado verificado | Documento no esquema 3, proveniência `procedural` e um relatório para o mestre |

### Receita

| Campo | Significado |
| --- | --- |
| `seed` | Texto de até 64 caracteres; o editor oferece um aleatório |
| `type` | `dungeon` (salas e corredores), `cave` (autômato celular) ou `hybrid` (salas ligadas por passagens de caverna) |
| `doors` | Se as conexões recebem portas, e quantas delas podem ser trancadas |
| `traps` | Se padrões de perigo são permitidos, e a quantidade máxima |
| `brief` | Texto de tema opcional para a etapa de preenchimento pela IA; as etapas determinísticas nunca o leem |
| `aiFill` | Se a etapa de preenchimento pela IA roda depois da geração |
| `size` | `columns`, `rows`, `cellSize`, conferidos contra os limites do builder e de pixels |
| `rooms` | Quantidade mínima e máxima de salas |
| `loops` | Número de ciclos acrescentados ao grafo de missão |
| `secrets` | Número de conexões secretas |
| `patterns` | IDs de padrões permitidos e suas quantidades máximas |
| `theme` | Nomes de famílias de assets locais ao projeto por slot (`floor`, `corridor`, `wall`, `door`, `lever`, `torch`, `chest`), ou `null` para o padrão do builder |
| `lighting` | `dark`, `sparse` ou `lit` |

O tema se refere às famílias pelos nomes locais ao projeto, nunca por IDs brutos de
assets. Os nomes de família ficam nas próprias classificações `assets` do projeto,
então cópias e arquivos da campanha não precisam de nova regra de remapeamento. Um
slot sem membros restantes na família desativa os padrões que dependem dele, e isso
aparece no relatório.

**Aleatoriedade.** O gerador usa seu próprio PRNG versionado (por exemplo, PCG32),
e não os auxiliares do módulo `random` do Python, cujas sequências só são garantidas
entre versões do Python para `random()`. Cada etapa sorteia de um fluxo nomeado,
derivado de `seed` e do nome da etapa, para que mudar os padrões permitidos não
mova as salas. Mudar um algoritmo incrementa a versão do gerador.

**Identificadores.** IDs de elementos, camadas e nós são UUIDv5 derivados do ID do
projeto e de um caminho de geração estável, como `room/3/door/north`. A mesma seed
em dois projetos produz o mesmo layout com identidades distintas.

### Grafo de missão

O grafo de missão decide o que a masmorra exige dos jogadores antes que exista
qualquer geometria.

- As salas têm um papel: `entrance`, `goal`, `hub`, `ordinary`, `key`, `secret` ou
  `reward`. As conexões são `open`, `gated` (por uma fechadura), `secret`,
  `one-way` ou `teleport`.
- Um caminho principal liga a entrada ao objetivo. Ramos laterais guardam chaves.
  Ciclos religam salas posteriores a anteriores, normalmente por um atalho de mão
  única, para que os jogadores voltem sem refazer o caminho.
- **Invariante de fechadura e chave:** a chave de cada portão fica em uma sala
  alcançável a partir da entrada usando apenas portões que abrem antes. Uma busca de
  ponto fixo (abrir o que é alcançável, coletar chaves, abrir seus portões, repetir)
  precisa chegar ao objetivo, e sua ordem vira o passo a passo do relatório.

```mermaid
flowchart LR
    E["Entrada"] --> H["Salão"]
    H --> K["Sala lateral · alavanca"]
    H -- "Portão 1 · trancado" --> C["Cripta"]
    C --> P["Sala da placa"]
    C -- "Portão 2 · placa mantida" --> G["Objetivo"]
    G -. "Atalho de mão única" .-> H
```

### Layout espacial e geometria

O primeiro layout é de salas e corredores na grade de células. As salas são
posicionadas a partir do grafo de missão para fora; corredores as ligam; conexões de
ciclo contornam as salas existentes. As tentativas são limitadas. Quando as salas
não cabem, a geração falha com um diagnóstico que informa o tamanho e a quantidade
de salas, em vez de descartar salas. O algoritmo pode mudar entre versões do
gerador; o contrato é a saída: retângulos de sala, células de corredor e um encaixe
de porta por conexão da missão.

A emissão de geometria grava:

- Camadas nomeadas: **Pisos**, **Paredes e portas**, **Mecanismos**, **Regiões** e
  **Luzes**, para que o mestre possa ocultar, travar ou selecionar cada grupo.
- Um piso por sala ou trecho de corredor, com um membro da família escolhido por
  piso. Um piso por célula desperdiça o orçamento de objetos em mapas comuns.
- Segmentos retos de parede mesclados ao longo do contorno, contando com as junções
  de parede existentes.
- Um segmento de porta por encaixe. Os intervalos de parede colineares sob uma
  porta já são omitidos do raster e das paredes nativas.
- Luzes conforme `lighting`. Com arte de tocha, as luzes das salas viram tochas
  compostas.

## Padrões de mecanismo

Um padrão transforma um elemento da missão (portão, atalho, perigo, segredo ou
recompensa) em elementos de cena e comportamentos. Cada padrão declara:

| Parte | Conteúdo |
| --- | --- |
| `id`, `role` | ID estável; um entre `lock`, `loop`, `secret`, `hazard`, `flavor`, `reward` |
| `requires` | Slots do tema de que precisa, como `lever` |
| `sockets` | Posicionamentos: uma porta numa conexão com portão, uma posição de parede na sala da chave, uma área de piso |
| `elements` | Linhas de elementos a criar, com estado autoral e configuração de interação |
| `behaviors` | Definições de `BlueprintTemplate` com bindings tipados resolvidos para os elementos dos encaixes |
| `effect` | O resultado abstrato usado pela verificação, como “interagir com `key` abre `gate`” |

Os comportamentos usam o formato de template existente, então os padrões embutidos
são validados por `clean_definition` e instanciados por `resolve_definition`. Os
dados dos padrões ficam no domínio de mapas como JSON; não são portados dos presets
do navegador. Uma etapa posterior pode permitir que o mestre marque seus próprios
templates da campanha como padrões.

### Catálogo inicial

Todos os grafos usam nós existentes e cabem em 32 nós e 64 arestas por grafo.

| Padrão | Papel | Arte | Elementos | Comportamento |
| --- | --- | --- | --- | --- |
| Atalho de mão única | Ciclo | Nenhuma | Porta trancada; região do lado de lá | Ao entrar na área → Once → Mudar estado: Aberta no Alvo porta, com **Jogadores podem trancar ou destrancar** |
| Placa mantida | Fechadura | Nenhuma | Porta fechada com interação desativada; região | Grafos de placa de pressão: a entrada abre; a saída com contagem do Contexto do evento = 0 fecha |
| Plataformas de teletransporte | Ciclo | Nenhuma | Duas regiões | Ao entrar na área → Teletransporte para a outra região; o bloqueio de chegada existente impede o ricochete |
| Armadilha de aviso | Perigo | Nenhuma | Região | Ao entrar na área → Cooldown → Mostrar mensagem (gatilho) → Pedir rolagem com expressão configurada |
| Porta secreta | Segredo | Nenhuma | Porta secreta (`discovered: false`) | Nenhum; o mestre a revela pelos controles nativos |
| Mensagem de área | Ambientação | Nenhuma | Região na entrada ou no objetivo | Ao entrar na área → Once → Mostrar mensagem |
| Portão de alavanca | Fechadura | Alavanca | Porta trancada; alavanca na sala da chave | Alavanca Ao interagir → Verificar estado: Off → Mudar estado: On → Mudar estado: Aberta no Alvo porta, com **Jogadores podem trancar ou destrancar** |
| Alavanca com contador | Fechadura | Alavanca | Porta trancada; alavanca | Ao interagir → Counter (alvo *n*) → Atingido → Once → abrir a porta como acima |
| Trio de tochas | Fechadura | Tocha | Três tochas compostas; porta trancada | Cada tocha gira e emite um sinal para a porta. O grafo de sinal da porta verifica All sobre três entradas de Obter propriedade e abre |
| Passagem da tocha | Segredo | Tocha | Porta secreta; tocha | Tocha Ao interagir → Mudar estado → Revelar (Alvo porta) → Mudar estado: Aberta |
| Baú | Recompensa | Baú | Objeto do tipo alavanca | Grafo de baú existente: alternar e mensagem com Once; o conteúdo continua sendo do mestre ou do sistema |

O trio de tochas coloca sua verificação no grafo de sinal da porta porque um grafo lê
o snapshot de estado tirado quando seu próprio evento começou. O sinal roda como uma
operação enfileirada depois que a tocha grava seu novo estado, dentro dos limites
de cadeia existentes.

Padrões de fechadura não podem ser contornados pelo jogo direto. Uma porta trancada
já rejeita jogadores; a porta de uma placa mantida usa `interactionEnabled: false`.
O mestre mantém o controle manual nativo, e a automação mantém suas regras de
autoridade.

## Verificação

1. **Solucionabilidade da missão**, sempre: a busca de ponto fixo acima, que produz
   o passo a passo.
2. **Verificações geométricas**, sempre: preenchimento por inundação sobre as
   células com paredes e estados de porta, aplicando o `effect` declarado de cada
   padrão na ordem do passo a passo. Isso prova que toda sala e todo ponto de
   interação de chave são alcançáveis, e que os elementos ficam dentro do mapa sem
   sobrepor encaixes.
3. **Orçamentos**, sempre: totais de objetos, áreas de presença, camadas, nós e
   tamanho do documento, deixando folga para os acréscimos do próprio mestre.
4. **Prova pelo motor**, nos testes e como ação opcional do mestre: `run_draft`
   ensaia o gatilho de cada chave no documento não salvo e confirma que as mudanças
   previstas correspondem ao `effect` declarado. Todo padrão embutido tem um teste
   assim, então divergências no catálogo são detectadas pelo motor real, e não por
   um segundo modelo dele.

Uma verificação que falha devolve um diagnóstico que nomeia a etapa e o elemento.
Ela nunca devolve um documento que pulou a parte que falhou.

## Saída, proveniência e nova rolagem

O resultado substitui o conteúdo do projeto atual como uma única edição desfazível e
é salvo pelo salvamento automático normal. O documento ganha um campo opcional do
esquema 3:

```json
"procedural": {
  "generator": {"id": "gravewright.dungeon", "version": 1},
  "recipe": {},
  "rooms": [{"id": "…", "name": "Hall", "role": "hub", "x": 4, "y": 6, "width": 8, "height": 6}],
  "elements": {"<element id>": {"room": "…", "pattern": "lever-gate", "socket": "key"}},
  "contentDigest": "…"
}
```

- `elements` permite que o editor diga “Portão 2: aberto pela alavanca na Cripta”.
  Linhas cujo elemento o mestre excluiu são ignoradas e removidas no próximo
  salvamento.
- Os IDs dos elementos da fonte sobrevivem a cópias da campanha e as entradas do
  tema são nomes de família, então a proveniência não precisa de remapeamento em
  arquivos.
- `contentDigest` registra o conteúdo gerado. Rolar de novo sobre um projeto cujo
  conteúdo mudou desde a geração pede confirmação no modal da aplicação.
- A nova rolagem é pensada para antes do jogo. **Atualizar cena** depois de uma nova
  rolagem segue as regras de atualização existentes; tokens já posicionados não são
  movidos.
- Um gerador mais novo pode produzir outra masmorra a partir de uma seed antiga. O
  documento armazenado não é afetado, e o editor mostra qual versão o gerou.

## Experiência no editor

- O botão **Mapas Procedurais** na barra superior do Map Builder refeito abre
  um modal da aplicação com suporte a teclado, foco, rolagem e telas menores.
- O formulário oferece seed (com botão de seed aleatória), predefinições de tamanho
  limitadas pelo teto de pixels, quantidade de salas, ciclos, segredos, padrões
  permitidos e um seletor de família para cada slot do tema. Um padrão sem a arte
  necessária continua visível, com o slot de que precisa, e não pode ser selecionado.
- **Prévia** mostra o documento devolvido no espaço de trabalho com a edição pausada,
  como a Prévia existente. **Aplicar**, **Rolar de novo** e **Voltar às
  configurações** continuam disponíveis. Descartar não grava nada.
- O relatório lista salas, portões e suas chaves, o passo a passo, padrões pulados
  com os motivos e o uso dos orçamentos.
- Os textos passam pelo catálogo de strings do builder e pelas traduções do host
  para `en`, `pt-BR` e `es`. Mensagens autorais dos padrões são texto editável comum.

## Contrato do servidor

Organização proposta dentro do domínio de mapas:

| Módulo | Responsabilidade |
| --- | --- |
| `gravewright/maps/dungeons/recipe.py` | Validação, normalização e limites da receita |
| `gravewright/maps/dungeons/rng.py` | PRNG versionado, fluxos nomeados, derivação de UUIDv5 |
| `gravewright/maps/dungeons/mission.py` | Grafo de missão, posicionamento de fechaduras e chaves, busca de solucionabilidade |
| `gravewright/maps/dungeons/layout.py` | Salas, corredores e encaixes na grade |
| `gravewright/maps/dungeons/geometry.py` | Camadas, pisos, paredes, portas e luzes como linhas do builder |
| `gravewright/maps/dungeons/patterns.py` e `patterns/*.json` | Registro de padrões, encaixes e resolução de templates |
| `gravewright/maps/dungeons/verify.py` | Alcance, orçamentos e prova opcional pelo motor |
| `gravewright/maps/dungeons/services.py` | Autoridade do mestre, serviço de prévia e relatório |

`POST /api/containers/<campaign_id>/map-builder/dungeons/preview` aceita
`{projectId, recipe, assets}` e devolve `{document, report}`. Ele verifica a
participação como mestre por `builder_services.authority`, confirma que os assets
classificados pertencem à campanha, limita o corpo da requisição e o trabalho, e não
grava nada. Por ser determinístico e somente leitura, não precisa de recibo. Aplicar
o resultado usa o salvamento de projeto existente, com seu próprio `request_id` e
`expected_version`. `api/map_builder.py` exporta o mesmo serviço de prévia para
chamadas em Python. O contrato do SDK do navegador em
`gravewright/modules/contracts/frontend.json` não muda até a etapa de extensões.

## Limites

Valores originalmente propostos, preservados como histórico de design. Os limites
configuráveis atuais estão no [Map Builder](map-builder.md#limites-práticos) e em
[configuração](configuration.md); estes números da proposta não são os padrões da release:

| Limite | Valor proposto |
| --- | --- |
| Corpo da receita | 16 KB |
| Salas | 1 até a capacidade calculada pelo servidor para as dimensões, tipo e variante (no máximo 32) |
| Instâncias de padrões | 24 |
| Objetos gerados | 1.500 dos 2.000 objetos do builder |
| Áreas de presença geradas | 64 das 128 permitidas por cena |
| Tentativas de layout | 64 por requisição |
| Tamanho do mapa | Limites de dimensão, tamanho de célula e pixels do builder |

## Etapas de entrega

Cada etapa entrega um resultado revisável e jogável antes que a próxima comece.

| Etapa | Entrega | Dependência |
| --- | --- | --- |
| 0 | Refatoração da tela do Map Builder que recebe o ponto de entrada | Aprovação do responsável (dada) |
| 1 | Núcleo determinístico: layouts e geometria de masmorra, caverna e híbrida | Etapa 0 |
| 2 | Fechadura e chave com padrões sem arte | Etapa 1 |
| 3 | Preenchimento pela IA: catálogo primeiro, Objetos Inteligentes livres validados, balanceamento pelo sistema e pelas fichas | Etapa 2 |
| 4 | Prova pelo motor e inspeção da proveniência | Etapa 2 |
| 5 | Padrões dependentes de arte usando a arte da própria campanha | Etapa 2 |
| 6 | Nova rolagem parcial e salas fixadas | Etapas 4 e 5 |
| 7 | Contratos de extensão | Etapa 5 |

### Etapa 0 — Refatoração do Map Builder

**Escopo:** reorganizar o editor atual no layout do responsável, sem remover
nenhuma capacidade. Barra superior: marca, dropdown do projeto (no lugar da aba
Projetos), estado de salvamento, **Mapas Procedurais**, Prévia e Gerar cena
(Atualizar cena quando o mapa já tem cena) e um menu ☰ com Voltar ao jogo, Testar
comportamento, Ferramentas do Builder, Configurações e Revisão. Uma segunda barra
traz o modo Tiles/Pintura (◇), a escolha do pincel, o tamanho do pincel, aderir à
grade e desfazer/refazer. Um trilho à esquerda traz selecionar, pintar, apagar,
balde, mão, zoom e seleção em retângulo. Um painel à direita tem as abas Biblioteca,
com categorias recolhíveis (Chão, Paredes, Portas, Objetos com Objeto vazio, Luzes,
Efeitos, Região), e Camadas, além de uma aba Seleção enquanto algo está
selecionado. Uma barra inferior traz o tamanho do mapa e os controles de zoom.

**Aceitação:** toda ação atual continua alcançável por ponteiro e teclado, os
atalhos existentes continuam funcionando e o layout funciona em desktop e telas
pequenas, em inglês, português e espanhol.

### Etapa 1 — Núcleo determinístico, layout e geometria

Os três tipos de layout (`dungeon`, `cave`, `hybrid`) fazem parte desta etapa. Os
pisos de caverna usam contornos `shape` e paredes simplificadas dentro do limite de
objetos.

**Escopo:** receita, fluxos do PRNG e derivação de IDs; grafo de missão com entrada,
objetivo, ramos e ciclos, mas sem portões; layout de salas e corredores; camadas,
pisos, paredes, portas fechadas e luzes; proveniência `procedural`; serviço de
prévia, endpoint e exportação em Python; modal com seed, tamanho, salas, ciclos e
famílias de piso, parede e porta; prévia no espaço de trabalho; Aplicar como um
único passo de desfazer.

**Aceite:** a mesma receita e o mesmo projeto produzem um documento idêntico; outro
projeto recebe o mesmo layout com IDs diferentes. Toda saída passa por
`clean_document`, é salva, gera uma cena e permite que um token alcance todas as
salas com as portas abertas. Receitas grandes demais falham antes do layout; um
encaixe impossível falha com diagnóstico e sem documento. Jogadores e streamers não
conseguem chamar o endpoint.

#### Etapa 1 como construída

- **Código:** `gravewright/maps/dungeons/` (`rng.py`, `recipe.py`, `layout.py`,
  `geometry.py`, `verify.py`, `provenance.py`, `services.py`); o endpoint é
  `POST /api/containers/<campaign_id>/map-builder/dungeons/preview` e
  `api.map_builder.dungeon_preview` é o export Python.
- **Grafo da missão a partir do layout.** As salas são posicionadas primeiro; uma
  árvore geradora mínima sobre os centros das salas mais os ciclos pedidos
  (preferindo ligações curtas entre salas distantes na árvore) forma o grafo.
  Entrada e objetivo são as duas pontas do seu caminho mais longo. A etapa 2
  distribui os portões sobre esse grafo.
- **Uma porta por conexão**, na sala mais funda no caminho a partir da entrada; a
  outra ponta é uma passagem aberta. Cavernas não têm portas.
- **Geometria.** As paredes seguem o contorno fechado das células caminháveis;
  cavernas e passagens do híbrido suavizam esse contorno (Ramer–Douglas–Peucker,
  mantendo exatos as portas e os cantos das salas) e tentam de novo com menos
  suavização quando a verificação falha. Os pisos de caverna e passagem são
  recortados dos mesmos contornos, divididos em blocos para respeitar os limites
  de anéis de piso.
- **Requisição.** A prévia também aceita o `name` e o `background` do projeto e
  `labels` traduzidos para nomes de salas e camadas; os materiais seguem a decisão
  8 do responsável.
- **Verificação.** Com todas as portas abertas, um token precisa conseguir andar da
  entrada até cada sala atravessando as paredes geradas. Um teste Django repete
  isso na cena gerada com a regra de movimento de tokens.

### Etapa 2 — Fechadura e chave com padrões sem arte

**Escopo:** conexões com portão, secretas, de mão única e de teletransporte; atalho
de mão única, placa mantida, plataformas de teletransporte, armadilha de aviso,
porta secreta e mensagem de área; verificação geométrica com efeitos; relatório com
passo a passo.

**Aceite:** um teste Django prova cada padrão por `run_draft`. Uma masmorra gerada é
solucionável na ordem relatada. Jogadores não conseguem abrir um portão por
interação direta, enquanto o controle manual do mestre continua funcionando. Gerar
e editar não executa eventos de jogo.

#### Etapa 2 como construída

- **Código:** um módulo por família em `gravewright/maps/dungeons/generators/`
  (`corridors.py`, `caves.py`, `structures.py`, `labyrinth.py`, `ruins.py`,
  `outdoors.py`, `city.py`, `puzzles.py`), blocos comuns em `graphs.py`
  (Delaunay, Kruskal, BSP, Voronoi, disco de Poisson, caminhada aleatória) e
  `noise.py` (ruído simplex e fractal), e os mecanismos em `mechanisms.py`.
- **Um só modelo de layout para todos os tipos.** O gerador marca as células
  caminháveis e dá a cada uma uma zona. A geometria emite paredes no contorno
  (exceto em mapas abertos) e em toda borda entre duas zonas que não esteja
  listada como abertura, portas nas bordas de porta listadas, pisos por zona ou
  por contorno, pisos extras pintados (matagais, ruas, biomas, entulho, rios),
  obstáculos soltos (troncos de árvore), fronteiras de províncias que não
  bloqueiam nada, luzes e regiões de mecanismo. Zonas ao ar livre (o acesso de um
  castelo, ruas e quintais da cidade) não recebem paredes entre si. Pisos com
  formato são divididos em blocos para a caixa de cada bloco ficar perto da área
  que ele pinta.
- **Padrões construídos:** armadilha de aviso, placa de pressão (abre sua porta
  trancada uma vez; a porta mantém `interactionEnabled: false`), atalho de mão
  única e porta secreta. São grafos de região escritos diretamente por
  `mechanisms.py` com os nós existentes, não definições de `BlueprintTemplate`;
  placa mantida, teleportes e mensagem de área ainda não foram construídos.
  Armadilhas pedem `1d20` ao jogador que as acionou e rearmam depois de 30
  segundos; a opção `traps` da receita as acrescenta a qualquer tipo, exceto
  florestas, cidades e mapas-múndi.
- **Masmorras com enigmas.** Um layout tradicional cujos corredores ficam a uma
  célula de distância entre si, para o grafo de salas ser exatamente o que os
  jogadores percorrem. Regras de gramática trancam até três portas no caminho da
  árvore até o objetivo, transformam ciclos que cruzam uma tranca em atalhos de
  mão única e escondem metade dos outros ciclos atrás de portas secretas. Um
  resolvedor com retrocesso e verificação adiante coloca a placa de cada tranca
  numa sala alcançável antes dela (todas diferentes, nunca a entrada nem o
  objetivo, preferindo becos sem saída logo antes da tranca).
- **Verificação.** Além do percurso com todas as portas abertas, um enigma é
  percorrido sobre as paredes e portas emitidas com as portas trancadas e
  secretas fechadas: o objetivo precisa estar fora de alcance no início e
  alcançável depois que cada placa encontrada pelo caminho abrir sua porta. O
  relatório traz a solução. Um teste Django coloca um token numa placa gerada e
  confere que a porta trancada abre na cena; a prova por padrão com `run_draft`
  continua pendente.
- **Limites.** Prévias ficam em até 1.500 objetos e cerca de 3,5 células pintadas
  por célula do mapa; pedidos maiores falham com um diagnóstico.

#### Gerador versão 2 como construído

Esta seção registra a versão 2. A decisão 12 abaixo substitui as superfícies
obrigatórias e a exceção da água do porto na versão 3.

A decisão 10 subiu o gerador para a versão 2 (`recipe.GENERATOR`), então a mesma
semente gera mapas diferentes dos da versão 1; receitas da versão 1 guardadas
continuam sendo procedência válida e leem a variante ausente como a primeira do
tipo.

- **Receita.** Um campo `variant` validado contra `themes.VARIANTS`. `theme` aceita
  só os campos de `recipe.TYPE_SLOTS[type]`; cada campo usa um papel de asset do
  Builder (`recipe.SLOT_ROLES`: campos de piso texturizam áreas pintadas, campos de
  decoração colocam objetos). O editor envia só os campos que a variante escolhida
  usa. `omit` lista os campos opcionais que o mestre desmarcou (todos os objetos
  mais água, matagal e entulho, `recipe.OPTIONAL`); `props.omit` os remove depois
  do planejamento, então deixar um elemento de fora nunca move mais nada. O porto
  de uma cidade portuária é mantido (`keep`) mesmo quando a água é omitida.
- **Variantes** (`themes.py`) são dados: paleta (chão, fundo, terreno, líquido),
  cor e animação da luz e parâmetros lidos pelos geradores (escala de salas e
  câmaras, custo de curva dos corredores, poças, rios, matagais, densidade de
  árvores, número de trancas, fração de portas secretas, escala de armadilhas,
  nível do mar, frio, secura). As listas do editor em `dungeon-generator.js` as
  espelham, com nomes de campo por variante e campos que só algumas variantes
  usam.
- **Geometria orgânica.** `fields.py` amostra campos escalares nos cantos das
  células e desenha o contorno zero por marching squares; uma célula é caminhável
  quando seu centro fica dentro desse contorno, e duas células se ligam quando o
  passo entre os centros não cruza nenhum segmento, o mesmo teste do movimento
  de tokens. Cavernas são um campo de câmaras com borda ruidosa mais túneis
  sinuosos traçados com largura variável, rugosos por ruído fractal, com pilares
  de rocha nas grandes cavernas. Clareiras, trilhas, riachos, terreno alto e
  matagais da floresta também são campos. Contornos da grade (passagens da
  híbrida, células pintadas) são arredondados por corte de cantos de Chaikin
  depois de dividir segmentos longos, e simplificados de novo. Uma prova que
  falha ou um contorno acima do orçamento tenta de novo com menos
  arredondamento.
- **Objetos.** Os geradores planejam objetos (`props.py`): campo, centro, tamanho,
  rotação, sala, um raio de bloqueio opcional e, para braseiros, postes, velas e
  alguns cristais e cogumelos, uma luz. `props.place` mantém um objeto por célula.
  Existem trinta e cinco campos de objeto (decisão 11); cada tipo oferece os seus
  (`recipe.TYPE_SLOTS`). Só é desenhado o objeto cujo campo tem imagem ou família:
  ele vira uma decoração numa camada **Objetos**, dimensionada pelas proporções
  reais da imagem (lidas das linhas `MapAsset` da campanha) e mantida dentro do
  mapa com sua caixa e seu contorno girado; uma família dá a cada objeto outro
  membro. Sem arte nada é desenhado, sem luz e sem colisão. Contornos que
  bloqueiam são paredes com `artwork: false`; `props.settle` os remove de objetos
  que poderiam cortar um caminho (fora de chão aberto, ao lado do centro de uma
  sala ou sobre um mecanismo). Bordas de matagal também não pintam nada.
- **Tipos.** Masmorras têm salas de tamanhos variados, colunatas nos grandes
  salões e objetos; catacumbas traçam galerias por uma caminhada aleatória com
  remoção de ciclos em trechos retos, com galerias laterais, nichos com túmulos e
  sarcófagos nas câmaras; castelos ficam em campos com fosso, muralha externa mais
  grossa (`layout.outer_zones`), torres nos cantos, construções anexas nomeadas,
  grande salão e sala do trono; templos ganham colunas na nave, altar e estátuas
  nas capelas; labirintos põem o objetivo numa praça com fonte no centro, a
  entrada na borda sul com portão e ajustam os corredores ao tamanho do mapa;
  ruínas são construções de WFC espalhadas em terreno aberto, com brechas, pisos
  desabados, entulho e plantas; florestas ganham relevo com encostas na borda do
  terreno alto, riachos pelos vales e troncos, tocos, flores e juncos; cidades
  nomeiam edifícios pelo ofício, arborizam quintais, põem fontes, barracas e
  postes nas praças e ruas e, como porto, terminam num cais com navios;
  mapas-múndi ganham praias, latitude, águas rasas,
  biomas arredondados que se sobrepõem aos vizinhos, rios suaves e capitais.
- **Limites.** Em vez de uma razão fixa de área pintada, a prévia mede a pintura
  que o Builder conta (caixas de pisos e paredes mais a caixa de cada anel de
  piso) contra 80 % de `maxPaintPixels`. Mapas grandes começam com menos detalhe
  opcional e tentam de novo com menos (`services.DETAIL`) até o limite de objetos
  e o orçamento de pintura caberem. Terreno aberto é o fundo do documento, a
  menos que seu campo tenha uma textura.

### Etapa 3 — Preenchimento pela IA

O [assistente MCP](mcp.md) da 0.4.0 já edita projetos, aplica comportamentos do
catálogo ou grafos personalizados, importa imagens e usa workflows opcionais do
ComfyUI. O balanceamento pelo sistema e o fluxo automático `aiFill` abaixo
continuam propostos; não são capacidades implícitas das ferramentas de edição.

**Escopo:** com `aiFill` ligado, o assistente da mesa (a CLI configurada pelo
mestre) preenche o projeto gerado por ferramentas novas: ler salas, papéis,
conexões e encaixes livres da masmorra; ler as fichas dos personagens dos jogadores
e as operações do pacote do sistema da mesa; colocar padrões do catálogo
(preferidos); acrescentar Objetos Inteligentes livres cujos blueprints passem por
`clean_definition` e por um ensaio `run_draft` antes de serem aceitos, com os erros
devolvidos à IA; descrever salas (nome, texto de leitura em voz alta, notas do
mestre, um diário da masmorra vinculado); e rodar a verificação. A IA balanceia
expressões de rolagem, dificuldades e textos de consequência pelo sistema da mesa e
pelas fichas; o núcleo continua independente de sistemas de RPG e só valida o
formato. Armadilhas mostram a mensagem de consequência e pedem uma rolagem; nada
aplica dano ainda. A etapa edita o projeto, não a cena, e pode ser desfeita por
pedido.

**Aceitação:** uma masmorra preenchida pela IA continua passando na verificação; um
Objeto Inteligente livre inválido é recusado com o motivo; desfazer restaura o
projeto gerado.

### Etapa 5 — Padrões dependentes de arte e slots do tema

**Escopo:** portão de alavanca, alavanca com contador, trio de tochas, passagem da
tocha e baú; slots de tema para alavanca, tocha e baú; disponibilidade e motivos de
omissão no formulário e no relatório.

**Aceite:** com arte, cada padrão é posicionado, provado e jogável na mesa; sem ela,
o padrão fica indisponível e a masmorra continua solucionável.

### Etapa 4 — Prova pelo motor e inspeção da proveniência

**Escopo:** uma ação do mestre **Verificar mecanismos** que ensaia cada portão;
proveniência no painel Seleção com ação de localizar; uma visão geral da missão com
salas e portões.

**Aceite:** a verificação relata o resultado de cada portão sem alterar o projeto
nem a cena. Excluir um elemento de chave faz a verificação apontar o portão quebrado.

### Etapa 6 — Nova rolagem parcial e salas fixadas

**Escopo:** rolar de novo apenas mecanismos ou iluminação por meio de seus fluxos;
fixar salas; preservar objetos que não estão na proveniência.

**Aceite:** rolar de novo os mecanismos deixa a geometria e os objetos do próprio
mestre inalterados; salas fixadas mantêm seu conteúdo; conflitos são explicados,
nunca resolvidos em silêncio.

### Etapa 7 — Contratos de extensão

**Escopo (decisão pendente):** templates da campanha marcados pelo mestre como
padrões, com papel e encaixes; um contrato validado do host pelo qual pacotes de
sistema contribuem padrões e preenchem espaços de encontro ou tesouro; salas
pré-montadas a partir de **Meus objetos**.

## Decisões do responsável

Registradas em 2026-12-05; substituem a lista de pendências anterior.

1. **Ponto de entrada.** Um botão **Mapas Procedurais** na barra superior de um
   Map Builder refeito (etapa 0), dentro de um projeto, reaproveitando biblioteca,
   salvamento automático e desfazer.
2. **Tipos de layout.** Masmorra, caverna e híbrida, todos na etapa 1 (ampliados
   pela decisão 9).
3. **Preenchimento pela IA.** O assistente da mesa preenche a masmorra com Objetos
   Inteligentes em fluxo livre, preferindo padrões do catálogo sempre que um
   servir. Objetos Inteligentes livres são validados e ensaiados como qualquer
   blueprint. Os invariantes determinísticos valem para o gerador; a etapa da IA é
   um pedido comum do assistente, que pode ser desfeito.
4. **Balanceamento.** O Gravewright não é preso a um jogo. A IA balanceia pelo
   sistema da mesa e pelas fichas dos personagens dos jogadores; o núcleo não guarda
   regras de jogo.
5. **Armadilhas.** Por enquanto mostram a mensagem de consequência e pedem uma
   rolagem; o mestre aplica qualquer efeito. Efeitos automáticos exigem um contrato
   posterior com pacotes de sistema.
6. **Texturas e sprites pela IA.** Adiados.
7. A **proveniência** fica no campo opcional `procedural` do documento; a **nova
   rolagem** após edições manuais substitui o conteúdo depois de confirmação até a
   etapa 6; **nenhuma arte embutida** (substituído pela decisão 14); **pacotes de sistema** podem contribuir com
   padrões na etapa 7.
8. **Materiais** (acrescentado no mesmo dia, antes da etapa 1). A modal de geração
   oferece, para cada material (chão, parede, porta): **Padrão**, que deixa os
   elementos sem imagem para usarem a aparência padrão do Builder (cor sólida do
   chão, parede simples, porta nativa); ou uma **imagem**, já existente na
   biblioteca do projeto (imagem ou família) ou enviada ali mesmo pela importação
   normal. A escolha é por material; Padrão vem selecionado. A receita guarda a
   escolha como `null`, um ID de asset ou um nome de família; arquivos de campanha
   remapeiam IDs de assets como qualquer outra referência do documento.
9. **Tipos de mapa e algoritmos** (acrescentado em 2026-12-05, depois da etapa 1). O
   gerador oferece doze tipos, cada um com os algoritmos escolhidos pelo
   responsável: masmorras tradicionais (Delaunay + MST + A*), cavernas (autômatos
   celulares + flood fill), masmorras híbridas (BSP + autômatos celulares + A*),
   castelos (BSP + gramática de formas), templos (gramática de grafos + BSP),
   catacumbas (caminhada aleatória + MST), labirintos (Prim ou Kruskal aleatório),
   ruínas (WFC + ruído), florestas (ruído simplex + disco de Poisson), cidades
   (Voronoi + avenidas sinuosas + gramática de formas), mapas-múndi (ruído fractal +
   Voronoi + erosão) e masmorras com enigmas (gramática de grafos + resolvedor de
   restrições). As masmorras com enigmas trazem as trancas, placas, armadilhas,
   portas secretas e atalhos da etapa 2.
10. **Refinamento, variantes e campos de objetos** (acrescentado em 2026-12-06). O
    responsável pediu para refinar os doze tipos e seus algoritmos, com cavernas
    visivelmente mais orgânicas; escolher o tipo numa caixa de seleção; dar a todo
    tipo **variantes** (subpresets) exclusivas dele (uma caverna de fogo difere de
    uma de gelo); e dar a todo tipo seus próprios **campos de material**, objetos
    incluídos (uma floresta recebe árvores, pedras e encostas), cada um aceitando
    as famílias de assets que o projeto já tem sempre que couberem. Isso amplia a
    decisão 8: todo campo continua oferecendo Padrão ou uma imagem ou família, e
    campos de decoração sem forma padrão simples ficam de fora até uma arte ser
    escolhida.
11. **Elementos opcionais, mais objetos, sem arte não há objeto** (acrescentado em
    2026-12-06, depois da decisão 10). Todo campo de objeto e a água, os matagais
    e o entulho têm uma caixa de seleção que os inclui ou deixa de fora. Cada tipo
    oferece um conjunto maior de objetos (barris, caixotes, baús, mesas,
    braseiros, teias, troncos, tocos, flores, cogumelos, juncos, cristais,
    barracas, carroças, bancos, postes, bancos de igreja, velas, caixões, feno,
    vilarejos, navios…). O responsável decidiu então que **um objeto sem arte
    fornecida não é desenhado**: o mapa fica com o layout básico. Isso substitui
    as formas padrão de objetos da decisão 10 (copas pintadas, pedras, colunas
    simples, bacias, marcadores de capital); superfícies mantêm suas cores
    padrão.

12. **Superfícies opcionais, entradas e cobertura de água** (2026-12-06).
    Somente `recipe.BASE_SLOTS[type]` é obrigatório. Os demais materiais podem
    ser omitidos, incluindo água do porto, paredes, telhados e biomas.
    `options.py` abre entradas externas e ajusta a cobertura de líquido, com
    cobertura efetiva e avisos de capacidade no relatório. `entrance` aceita
    none/auto/north/south/east/west; `waterPercent` aceita null (padrão da
    variante) ou inteiros de 0–100 do mapa inteiro. Mapas-múndi ajustam o nível
    do mar e mantêm terreno básico sob os biomas opcionais. `lighting: "none"`
    elimina todas as luzes; `mechanisms` controla fechaduras e regiões de
    enigmas independentemente da arte das placas. Sem portas ou paredes, não
    há fechaduras de enigmas. O editor oferece um atalho para somente piso.
    A versão do gerador é 3; `RANDOM_VERSION = 2` preserva os fluxos aleatórios
    anteriores do layout. Documentos e procedência existentes continuam
    legíveis. O guia do usuário explica a precisão por célula e os limites
    de terreno fechado.

13. **Acessos externos e água natural** (2026-12-06). A versão do gerador é 4;
    a aleatoriedade do layout permanece na versão 2. `entranceStyle` seleciona
    caminho, escadaria ou ponte da abertura até a borda escolhida do mapa. O
    acesso segue o espaço externo e respeita paredes e objetos emitidos.
    `shore.py` arredonda os limites do líquido e mede sua área, compensando a
    seleção de células pela suavização. `waterBanks` e `waterDepth` ativam,
    independentemente, margens e sombreamento de águas profundas. `dryRoutes`
    reserva terreno conectado entre os centros das salas, exclui objetos
    próximos e verifica as paredes emitidas; isso pode reduzir a cobertura de
    água possível. `waterCrossings` seleciona nenhuma travessia, pontes ou
    passagens rasas, desviando das paredes e preservando os estados das portas
    e enigmas. As travessias mantêm a água por baixo. Caminhos secos e travessias
    não se aplicam a mapas-múndi. São pisos comuns editáveis, com procedência
    estável e sem penalidades de movimento específicas de sistemas. A receita
    salva todas as escolhas. A próxima etapa solicitada é manipular mapas pela
    integração MCP existente, descrita em [MCP](mcp.md).

14. **Mapas Procedurais e pacotes de assets licenciados** (2026-12-12).
    O responsável autorizou incluir assets gratuitos com créditos e pediu
    salas de formatos variados, terreno mais suave, fundo editável, erros
    claros e controles apropriados a cada tipo de mapa. O botão passa a ser
    **Mapas Procedurais**. A versão do gerador é 5; os fluxos aleatórios do
    layout continuam na versão 2. Masmorras tradicionais incluem salas
    circulares, ovais, octogonais e em cruz junto de retângulos, com pisos e
    colisões correspondentes. Salas menores que cinco células em qualquer lado
    permanecem retangulares para acomodar os acessos das portas. Biomas
    mantêm a suavização com porcentagem explícita de água. Costas, margens e
    biomas abertos usam contornos de campos interpolados em vez de degraus
    arredondados da grade. A cobertura de água é calibrada pela área dos
    polígonos; limites internos e caminhos secos mantêm suas bordas protegidas.
    O campo opcional `backgroundColor` aceita null (padrão
    do tema) ou `#RRGGBB`; substitui o fundo e as camadas básicas sem textura
    que cobrem todo o mapa. Mapas-múndi não exigem quantidade de salas e não
    passam pela validação de densidade de salas internas. Geometria e
    procedência já salvas continuam legíveis. A arte incluída é uma importação
    opcional para a biblioteca da campanha, com créditos e licenças; downloads
    gratuitos com restrição de redistribuição ficam de fora.

## Fora do escopo

- Geração durante o jogo ou masmorras infinitas; a geração é uma etapa de autoria.
- Texturas e sprites criados pela IA; adiados pelo responsável.
- Masmorras de vários níveis; dependem da transferência entre cenas (etapa 8B dos
  Objetos Inteligentes).
- Monstros, dano, testes e tesouro; pertencem aos pacotes de sistema.
