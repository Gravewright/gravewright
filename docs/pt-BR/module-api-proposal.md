# Proposta de evolução da API de módulos

[Índice](../README.pt-BR.md) · [English](../en/module-api-proposal.md) · [API atual](module-api.md) · [Métodos de dados](api.md)

**Desenho consolidado — 30 de dezembro de 2026. SDK atual: 1.0 (`1.0.0`); estado da implementação abaixo.**

Os nomes, formatos e limites propostos abaixo descrevem o escopo pretendido; o estado da implementação distingue o que está disponível. O escopo deste documento é o desenho das extensões e de sua entrega; a referência de uso continua sendo a API atual.

Recomenda-se evoluir a SDK em cinco entregas: fundamentos de execução, automações de mapa, efeitos audiovisuais, geometria de andares e apresentação de andares. As regras de RPG permanecem no pacote do sistema. O servidor oferece coordenação, autorização, operações nativas e persistência; não executa JavaScript ou Python fornecido por módulos.

## Estado da implementação neste checkout

O contrato executável é a SDK **1.0**, serializada como `1.0.0`. Os fundamentos de
execução implementados pertencem a essa base. As seções abaixo conservam a proposta
completa; não indicam que todos os recursos propostos já estejam disponíveis.

| Entrega | Implementado | Ainda pendente |
| --- | --- | --- |
| A — Execução | Eventos confirmados, workflows com concessão, lotes atômicos, precondições de leitura, publicação autorizada de resultados e outbox durável | Adaptadores atômicos adicionais, ciclo de vida dos dados dos pacotes e casos de aceitação de sistemas; veja as seções 14–15 |
| B — Automações | `blueprints.capabilities`, paradas de movimento, subgrafos parametrizados, gatilhos `scene:activate`/`token:configure`, `tokens.transfer` e destinos persistidos dos jogadores | Nós de transferência nos blueprints |
| C — Efeitos | Imagens/vídeos/atlas gerenciados, timelines, máscaras personalizadas, filtros nativos limitados e apresentações audiovisuais sincronizadas | `stretchTo` e máscaras derivadas de referências continuam propostos; alinhamento exato de amostras de áudio e shaders arbitrários estão fora do escopo |
| D/E — Andares | Andares persistidos, superfícies/tetos/aberturas, visão amostrada de tokens entre andares, recortes do mapa base pelo servidor e efeitos em planos de andares autorizados | Arte colocada entre andares, exploração combinada permanente e gráficos com Z contínuo |

A [API atual](module-api.md#execução-persistente) e os [métodos de dados](api.md#paradas-de-movimento-e-transferência-entre-cenas)
descrevem assinaturas, limites e permissões entregues. Lotes atômicos e transferências
entre cenas exigem mestre nesta entrega. Uma faixa de pacote como `>=1.0.0 <1.1.0`
aceita esta versão da SDK; a compatibilidade ainda exige testes dos métodos usados.
Manifestos instalados não são reescritos. O número da SDK é independente das
versões de release do VTT e dos pacotes de sistemas.
Nenhuma migração de campanha ou publicação de pacote foi aplicada aos dados do operador.

## 1. Resultado pretendido

| Caso de referência | Resultado que a proposta deve permitir | Limite de escopo |
| --- | --- | --- |
| [Midi-QOL](https://github.com/tposney/midi-qol) | Fluxos de ações, escolhas e reações, resultados persistidos, aplicação em vários alvos e reversão controlada | Mecânicas dentro do pacote do sistema; nenhuma regra de D&D no núcleo |
| [Sequencer](https://github.com/fantasycalendar/FoundryVTT-Sequencer/blob/master/docs/api/effect.md) | Sequências com imagens animadas e vídeo, efeitos presos a tokens, máscaras, filtros e reprodução compartilhada | Contratos gráficos próprios; sem dependência pública de PixiJS ou compatibilidade com macros Foundry |
| [Levels](https://wiki.theripper93.com/free/levels) | Andares sobrepostos, pisos e tetos, visão entre alturas, exploração por andar e transições | Visibilidade calculada e filtrada pelo servidor; não é uma proposta de câmera 3D livre |
| [Monk's Active Tile Triggers](https://github.com/ironmonk108/monks-module-wiki/wiki/MATT-Actions) | Gatilhos exatos, interrupção do trajeto, transferência entre cenas e automações reutilizáveis | Novas ações nativas ou composição declarativa; nenhum executor arbitrário no servidor |

Esses projetos orientam cenários de aceitação. Não constituem promessa de copiar seus dados, recursos visuais, código ou todas as suas integrações.

## 2. Base existente e lacunas

| Já existe | Falta para o resultado pretendido |
| --- | --- |
| `onChange`, ressincronização, catálogo explícito de eventos confirmados e outbox nativo durável | Outros domínios exigem adaptadores próprios de eventos autorizados |
| Recibos, revisões, lotes atômicos de fichas/tokens/registros e precondições de leitura | Adaptadores explícitos para outros domínios transacionais |
| Fichas, chat, dados, combate, storage, workflows duráveis e resultados autorizados | Políticas prévias de autorização da mesa e ciclo de vida das versões de execução |
| Blueprints de regiões, paradas de movimento, consulta de capacidades, subgrafos fixados e gatilhos nativos de cena/configuração | Nós de transferência nos blueprints |
| Renderer de formas, textos, mídia gerenciada, timelines, máscaras e filtros limitados | Novos tipos de filtros nativos somente quando justificados |
| `api.live` com audiência, apresentações com início pelo servidor, preparação e política de entrada tardia | Alinhamento exato de amostras de áudio está fora do escopo |
| Elevação/volumes de tokens, paredes verticais e superfícies/aberturas horizontais | Outras primitivas geométricas exigem contratos explícitos |
| Andares sobrepostos, exploração por andar e recortes conservadores do mapa base por aberturas | Arte colocada entre andares e exploração combinada permanente |

`api.system.call` chama operações dos sistemas incorporados ao host. Ele não registra operações de um pacote instalado. `api.live` permite escrita pelo mestre. `onChange` não é um histórico de operações. As camadas de `api.renderer` são locais à página e à cena; não representam andares físicos.

## 3. Fronteiras e convenções

- A entrada permanece `setup(api)`. Um sistema continua sendo um único pacote instalável, com regras, fichas, traduções e automações juntas.
- As novas superfícies são genéricas. Mecânicas como resistência a dano, concentração e cobertura de um jogo são calculadas no pacote; o host não conhece seus nomes nem fórmulas.
- Identidade de campanha, sessão, usuário, módulo e cena vem do host. Payloads não podem trocar o chamador nem conceder privilégios.
- Novas escritas usam `requestId`; revisões esperadas são obrigatórias onde há concorrência. Repetição da mesma operação reutiliza o ID e o payload. Reutilização com conteúdo diferente falha.
- Falhas de conflito devolvem estado autorizado suficiente para uma releitura explícita. Não se substitui a revisão esperada para forçar a gravação.
- Novos nomes de erro seguem o catálogo oficial e Translator. Exemplos deste documento são dados de contrato, não mensagens de interface.
- Janelas, confirmações de remoção, foco e controles seguem os componentes existentes. Interfaces novas usam Translator, inclusive validação e acessibilidade.
- Arquivos, caches de mídia, logs e filas persistentes ficam na instalação. Desativar um módulo encerra recursos e suspende seus executores; não apaga seus dados.

## 4. Eventos confirmados e recuperáveis

**Superfície: `api.events.subscribe(filter, handler)` e `api.events.read(filter)`.** Sua implementação inicial está disponível na SDK 1.0. A semântica pretendida abaixo orienta a evolução; ela não restaura a antiga API de eventos.

`filter` contém tipos registrados, escopo autorizado e cursor opcional. O retorno da inscrição oferece `ready`, `cursor` e `remove()`. A leitura paginada retorna `{events, cursor, hasMore}`. Na abertura sem cursor, entrega-se uma base autorizada com cursor consistente antes dos eventos seguintes. A captura dessa base e a posição no histórico não podem deixar uma janela de perda.

| Campo de evento | Semântica proposta |
| --- | --- |
| `id`, `type`, `schemaVersion` | Identidade estável e tipo versionado |
| `operationId`, `occurredAt` | Operação confirmada de origem e horário do servidor |
| `resource`, `revision` | Referência autorizada e revisão resultante |
| `data` | Fatos mínimos do tipo: trajeto aceito, transição de turno ou estado de porta, por exemplo |

O catálogo inicial cobre movimento confirmado, criação/remoção de tokens, mudanças de portas, início/fim de encontro e transições de turno/rodada. Tipos de efeitos ou ataques pertencem aos fluxos publicados pelo sistema, não ao catálogo mecânico do núcleo.

Entrega pelo menos uma vez, em ordem no escopo da inscrição; consumidores deduplicam por `id`. Não se promete execução exatamente uma vez de callbacks. Regras dependentes de cada transição usam esses eventos, não contagem de chamadas de `onChange`.

Cursores são opacos e vinculados a público, filtros e escopo; não expõem contadores globais. Retomada revalida permissões e filtra cada evento, incluindo referências, dados anteriores e trajetos. Um token que desaparece não revela seu destino privado. Eventos secretos não deixam lacunas numéricas observáveis.

Retenção expirada exige ressincronização explícita; o consumidor não presume que processou eventos perdidos. Mudança de permissão pode invalidar o cursor e exigir nova base. O tamanho/tempo de retenção será definido após medição, publicado em capacidades e limitado por campanha.

**Separação necessária:** eventos descrevem commits. Cancelar um movimento ou pausar uma ação antes da aplicação usa os contratos das seções 5 e 7, nunca o retorno de um callback de evento.

## 5. Fluxos de ações e comunicação entre pacotes

**Proposta: `api.workflows`.** Serve para coordenar trabalho que continua pertencendo ao JavaScript do pacote.

| Método proposto | Responsabilidade |
| --- | --- |
| `register(name, handler)` | Registra nesta página o executor de um tipo declarado pelo pacote |
| `start({provider, name, input}, options)` | Cria uma solicitação persistente; não concede permissão para suas consequências |
| `get(id)` | Lê a projeção autorizada da execução |
| `subscribe(id, handler)` | Acompanha seu estado e recupera a projeção após reconexão |
| `respond(id, {stepId, expectedVersion, value}, options)` | Responde a uma escolha ainda aberta para aquele participante |
| `cancel(id, {expectedVersion}, options)` | Encerra a execução conforme a política declarada |

O manifesto declararia tipos com namespace do pacote, versão, esquemas de entrada/resposta, etapas permitidas, política de coordenação (`owner` ou `gm`) e prazos. A extensão do schema do manifesto já foi implementada; a API atual descreve seus campos exatos. A descoberta de tipos disponíveis seria incluída em capacidades, sem revelar dados de execuções privadas.

O handler recebe um contexto gerenciado com `checkpoint`, `ask`, `roll`, `commit` e `publish`. A etapa entregue `publish` expõe um resultado validado por schema a uma audiência explícita, revalidando o acesso aos recursos. `checkpoint` persiste uma etapa; `ask` abre uma espera por respostas autorizadas; `roll` executa uma rolagem nativa vinculada à etapa; `commit` submete um lote da seção 6 vinculado à etapa. Esses métodos não permitem instalar código no servidor. Antes de chamar o handler, o host atribui uma concessão temporária de coordenação e a SDK a renova enquanto a página está ativa.

Somente uma página coordena a mesma execução por vez, inclusive com dois mestres conectados. A concessão tem geração: uma página antiga não pode concluir trabalho depois que outra assumiu. Recuperação reentra no handler a partir do checkpoint; etapas já confirmadas retornam seus recibos. Efeitos externos ao contrato não têm garantia de deduplicação.

Estados mínimos: `pending`, `running`, `waiting`, `completed`, `cancelled`, `failed`. A ausência de um executor autorizado deixa o fluxo pendente ou em espera até o prazo; não cria um processo invisível com privilégios do mestre. Recusa, expiração e desconexão são resultados distintos. Ausência de resposta nunca equivale a aprovação.

Uma solicitação de jogador é intenção não confiável. A execução pelo mestre exige participação explícita ou uma política prévia da mesa para aquele tipo de ação; não existe `runAsGM` genérico. O executor autorizado relê documentos e calcula consequências; a resposta do jogador não é uma lista de gravações privilegiadas. O servidor valida permissões e estrutura, não a correção das regras de RPG escritas pelo pacote.

Integrações entre pacotes chamam tipos publicados e versionados, passando dados serializáveis. Um provedor não expõe objetos internos, fichas secretas ou funções arbitrárias. As regras permanecem no pacote do sistema; módulos visuais podem consumir resultados publicados por ele. Extensões de etapas exigem adesão explícita do provedor, com ordem e prazo declarados; não podem interceptar qualquer comando da mesa. Cada execução conserva a versão do tipo e do schema; um executor incompatível não retoma checkpoints antigos sem migração explícita.

**Exemplo de fluxo:** declarar ataque → obter escolhas → rolar → abrir reação → recalcular no pacote → aplicar alterações → publicar resultado visual. D&D define quais escolhas, fórmulas e reações existem; o host conserva estado, autoridade e recibos.

## 6. Alterações atômicas e reversão

**Proposta: `api.operations.commit(batch, options)`, `get(id)` e `revert(id, options)`.**

`batch` contém `commands`, precondições e, quando aplicável, a referência de workflow/etapa. Cada comando possui chave local, operação tipada, alvo, dados e revisões esperadas. Não aceita SQL, caminhos de modelo, nomes de funções internas ou callbacks.

A primeira lista permitida deve ser pequena: salvar fichas, configurar tokens, adicionar/remover condições e inserir/atualizar registros do próprio módulo. Cada operação precisa de adaptador transacional explícito no domínio. Comandos existentes não se tornam transacionais apenas por serem colocados numa lista. Uploads, envio de rede, exclusões em cascata e outras operações sem reversão definida ficam fora dessa primeira lista.

O servidor verifica o lote inteiro, bloqueia recursos em ordem estável, aplica todos os comandos e grava o recibo na mesma transação. Uma falha desfaz todas as gravações do lote. Publicações usam uma fila persistida no mesmo commit e são entregues depois dele, com IDs estáveis. A recuperação repete a entrega sem repetir a mutação.

O resultado identifica recursos alterados, novas revisões e possibilidade de reversão. O identificador público usado por `get` e `revert` é o `requestId` original, resolvido no contexto autorizado do host. O mesmo `requestId` retorna o recibo original, condicionado ao acesso atual; não reaplica efeitos. Um timeout de transporte significa resultado desconhecido, resolvido por `get` ou repetição com o mesmo ID, não por um novo lote.

**Rolagens são uma etapa separada.** A primeira entrega não inclui `dice.roll` no lote: ele já pode ter publicado uma mensagem. O novo `context.roll` precisa de um adaptador nativo que vincule resultado, recibo e conclusão da etapa na mesma transação. A identidade da etapa pertence ao workflow e permanece estável quando outro mestre assume; uma repetição autorizada recupera o resultado original. Fazer uma chamada comum de dados e depois gravar um checkpoint não oferece essa garantia. Cancelar a aplicação não apaga a rolagem nem finge que toda a ação foi revertida. Uma futura rolagem preparada e não publicada exigiria contrato próprio, fora deste escopo inicial.

`revert` cria uma nova operação, verifica acesso atual e exige que os recursos ainda estejam nas revisões produzidas pelo lote. Não restaura uma campanha inteira nem sobrescreve alterações posteriores. Só operações com inverso declarado são reversíveis; nenhuma reversão remove revelações já vistas por pessoas. Não há desfazer parcial silencioso. Remoções eventualmente incluídas continuam usando a confirmação comum da mesa.

Limites iniciais implementados: 32 comandos e 1 MiB por lote, com limites de cada domínio preservados. São limites de recursos, não metas de desempenho medidas. Um efeito maior deve ser dividido explicitamente, perdendo a garantia de atomicidade entre lotes.

## 7. Movimento, transferência e blueprints

| Contrato | Comportamento e estado |
| --- | --- |
| Novos eventos/nós declarativos de movimento em blueprints | Avaliam entrada/saída durante a validação do trajeto, antes de confirmar o trecho restante |
| Nó `movementControl` | `stopBefore`, `stopInside` ou `cancelRemaining`, com posição de parada determinada pelo motor |
| `api.tokens.transfer(payload, options)` | Transfere tokens entre níveis ou cenas numa operação nativa |
| `api.blueprints.capabilities()` | Informa eventos, tipos de nós, portas, limites e recursos disponíveis |
| Definição v2 de `saveTemplate` e nós `invoke` | Implementado: parâmetros/portas tipados e snapshots fixados, compilados em primitivas permitidas ao salvar |

O movimento processa o trajeto autoritativo em ordem, calcula a primeira interseção e aplica apenas o prefixo aceito. Regiões simultâneas têm ordem determinística, desempate estável e orçamento de execução. Colisão, controle do token, altura e grade são revalidados. Uma interrupção não é um movimento completo seguido de retorno; áreas além da parada não são exploradas nem disparadas.

Paradas e transferências encadeadas têm semântica explícita: uma transferência encerra o trajeto de origem. Condições de blueprints usam dados declarados e validados, nunca uma função JavaScript recebida pelo servidor. Reações humanas no meio do caminho exigem parar, criar uma espera e retomar por uma nova operação autorizada; uma transação de banco não fica aberta esperando alguém.

`transfer` recebe tokens/revisões, cena/nível de destino, posição, política de formação e indicação de quais jogadores devem acompanhar. O servidor valida acesso de origem e destino sem permitir que o módulo troque arbitrariamente seu contexto. Trata-se de uma exceção de escopo específica desse comando, não relaxamento geral de `sceneId`.

Preservar UUIDs, vínculo com ator ou snapshot independente, condições e propriedade. Colisão ou destino inacessível cancela o lote inteiro. A mudança persistida de destino dos jogadores participa da transação; a navegação dos clientes ocorre depois do commit e pode ser recuperada. Participação em combate exige política explícita; a primeira versão recusa transferência incompatível com um encontro ativo, sem apagar sua iniciativa.

Novos nós genéricos, como transferir, controlar elevação e interromper movimento, pertencem ao host. Pacotes podem compor subgrafos com parâmetros e portas tipadas, sem registrar executores arbitrários. Recursão é recusada; expansão conta no orçamento global e não permite contornar limites com milhares de invocações. Atualizar um template não muda instâncias existentes silenciosamente.

## 8. Renderer e apresentações sincronizadas

Mídia gerenciada, timelines locais, máscaras geométricas, filtros de catálogo e apresentações audiovisuais compartilhadas estão implementados; consulte a [referência atual](module-api.md#timelines-e-mídia-gerenciada) para assinaturas e limites exatos. `stretchTo` e máscaras derivadas de referências autorizadas continuam propostos. Vídeos tocam sem som; áudio usa faixas separadas do mixer nativo.

| Contrato | Comportamento e estado |
| --- | --- |
| `api.renderer.load(source)` | Prepara imagem, vídeo ou atlas autorizado; retorna recurso com `ready`, metadados e `release()` |
| `layer.addVideo(options)` | Usa uma fonte de vídeo gerenciada, com `play`, `pause`, `seek` e propriedade `duration` |
| `layer.addAnimatedSprite(options)` | Reproduz quadros de um atlas, com clipes e repetição |
| Extensão de `animate` e `api.renderer.timeline(definition)` | Quadros-chave, curvas adicionais, escala por eixo, trilhas paralelas e marcadores |
| `object.stretchTo(target, options)` | Proposto: liga origem e destino com política explícita para movimento e perda de visibilidade |
| `object.setMask(definition)` | Implementado para geometria rect/circle/polygon; máscaras derivadas de referências continuam propostas |
| `object.setFilters(definitions)` | Aplica filtros declarativos de um catálogo, como cor, brilho e desfoque |
| `api.live.play(presentation, options)` | Publica uma apresentação validada com audiência e início atribuído pelo servidor |

Fontes não expõem texturas nem objetos do motor. Decodificação verifica MIME, dimensões, duração, quadros, tamanho e origem; falhas de codec produzem diagnóstico; substituição automática da fonte continua proposta. O carregamento usa referências compartilhadas, orçamento de memória e descarte ao encerrar o módulo. Vídeos com áudio não criam um segundo mixer oculto: suas trilhas passam pelo contrato de áudio e pelas preferências do participante.

Máscaras do módulo são sempre intersectadas com visão, neblina e nível autorizados pelo host. Filtros e fontes próprias não substituem a máscara de segurança. Referências a tokens ocultos não entregam posição nem imagem. Um filtro que amplia pixels deve ser recortado também depois de aplicado. A primeira entrega não aceita GLSL ou acesso a PixiJS; acrescentar filtros ao catálogo exige validação e teste nativos.

Uma timeline contém somente dados, referências autorizadas, durações e trilhas suportadas. Seu handle oferece `play`, `pause`, `seek`, `cancel` e `finished`. `seek` reposiciona a apresentação; não repete alterações mecânicas. Marcadores visuais não são gatilhos confiáveis para dano, movimentação ou consumo de recursos. Sons referenciam assets/trilhas autorizados e usam o mixer existente.

`live.play` mantém a política atual: o mestre publica para a audiência permitida. Jogadores solicitam apresentações por um workflow autorizado. O servidor escolhe `startsAt`; o cliente estima a diferença de relógio e sua incerteza por uma negociação pública da SDK. A opção de preparação espera confirmações até um prazo e aplica a política declarada de iniciar ou cancelar, sem aguardar indefinidamente. A substituição automática por outra definição continua proposta.

Entrada tardia e reconexão escolhem explicitamente `seek`, `restart` ou `skip`. A pausa e a retomada compartilhadas produzem nova revisão e referência temporal. Persistência guarda a descrição da apresentação, nunca objetos gráficos; desligar o módulo encerra a reprodução e reativá-lo respeita a política de retomada. Não prometer sincronização exata entre máquinas: medir desvio, latência de decodificação e recuperação em redes reais.

Limites atuais de 8 camadas, 500 objetos e 64 animações por módulo não são aumentados automaticamente. Novos limites incluem vídeos simultâneos, pixels decodificados, memória estimada e filtros. Instalações podem anunciar um perfil menor, com fallback explícito e movimento reduzido respeitado. Nada envia posições por rede a cada quadro.

## 9. Andares, superfícies e visibilidade

Andares sobrepostos, seleção individual, superfícies/aberturas e visão amostrada de tokens entre andares estão implementados. O andar selecionado continua sendo o contexto de edição, complementado por recortes autorizados do mapa base inferior. Arte arbitrária colocada entre andares e exploração permanente por aberturas continuam propostas.

Modelos e serviços nativos validam a geometria por trás da fachada JavaScript. Cenas existentes permanecem válidas como um único nível implícito.

| Contrato | Responsabilidade e estado |
| --- | --- |
| `api.scenes.levels.list/create/update/remove` | Níveis identificados, nomes, intervalos e referências autorizadas |
| Área `surfaces` em `api.objects.list/update` | Pisos, tetos, aberturas e canais de bloqueio |
| `api.map.setLevel(id)` e `api.map.level` | Nível observado nesta página, sem conceder visão adicional |
| `api.visibility.query(request)` | Consulta autorizada de visibilidade, distância e obstrução geométrica |
| `api.live.play({spatial: {planes, bounds}, ...})` | Efeitos compartilhados implementados em até quatro planos autorizados, recortados pela visibilidade do servidor |
| Extensão de `api.tokens.configure` | Altura/volume e ponto de observação genéricos, quando não derivados pelo pacote |
| `api.scenes.levels.exploration.read/reset` | Fachada específica proposta; a exploração existente por andar continua nativa |

O modelo precisa distinguir nível administrativo, posição física e ordem de desenho. `z_index` e as três posições do renderer não viram altitude. Objetos podem atravessar mais de um nível; alterar o nível observado não move o token. Níveis possuem IDs estáveis, e exclusão exige destino explícito para seus objetos e confirmação comum.

Coordenadas horizontais continuam em pixels da cena; alturas usam a unidade física declarada pela cena e sua conversão de grade. Conversões devem ser públicas e compartilhadas por cliente e servidor. Definir espessura, bordas, plano de referência, alturas negativas, volumes de token, ponto de visão e comportamento nas fronteiras. Um piso com buraco usa geometria explícita; transparência de uma imagem não vira geometria autoritativa sem uma importação validada e reproduzível.

A consulta calcula obstrução entre origem e volume de destino, considerando paredes, superfícies e aberturas em três dimensões. Expõe fatos genéricos; o sistema decide se isso representa meia cobertura, vantagem ou outra regra. O algoritmo e a amostragem devem ser documentados e compartilhados, com fixtures iguais no servidor e no navegador.

Somente observadores controlados/autorizados e destinos permitidos podem ser consultados. Pedidos de IDs secretos retornam indisponibilidade indistinguível de inexistência. Não oferecer varredura de coordenadas que permita descobrir conteúdo oculto ou ignorar bloqueadores secretos. Respostas não incluem geometria privada de obstáculos. O servidor filtra a projeção por observador/nível antes de enviá-la; esconder no DOM não é suficiente.

Iluminação, som espacial e efeitos respeitam os níveis e canais que ocupam. Fog/exploração são identificados por cena, nível e audiência, sem misturar o conhecimento de andares diferentes. Uma varanda pode mostrar parte do nível inferior sem conceder acesso ao restante dele. A visualização agregada de múltiplos tokens precisa de política explícita e testada.

A implementação atual preserva andares, ambiente e vínculos nos arquivos de campanha; cenas antigas permanecem no andar base implícito, sem conversão de conteúdo. UVTT exporta somente o andar selecionado. Aberturas agora autorizam visão amostrada de tokens e recortes do mapa base; exploração permanente entre andares continua pendente. Dois mapas na árvore atual continuam sendo cenas distintas, não são transformados automaticamente em pisos sobrepostos.

## 10. Sequência de entrega

| Etapa | Conteúdo | Dependência | Critério para avançar |
| --- | --- | --- | --- |
| A — Fundamentos | Eventos confirmados, workflows e lotes transacionais | Contratos, schemas e autorização | Dois mestres, jogador e reconexão não duplicam consequências nem perdem respostas |
| B — Automações | Interrupção de trajeto, transferência e subgrafos | A; serviços de tokens/blueprints | Travessia dispara uma vez, para no ponto correto e transfere sem perda de estado |
| C — Efeitos | Mídia animada, filtros, máscaras e apresentações | A para pedidos; renderer/live/áudio existentes | Efeitos compartilhados respeitam visão, retomada, descarte e movimento reduzido |
| D — Geometria | Modelo de níveis/superfícies, visão e projeções | A/B; migrações de mapas/tokens | Cenários de escada, varanda, teto e buraco coincidem no servidor e navegador |
| E — Andares na mesa | Edição, exploração, renderização e intercâmbio | D e integração com C | Campanhas antigas preservadas; jogadores em andares diferentes recebem dados corretos |

B e C podem avançar independentemente depois dos fundamentos necessários. D começa por uma prova de geometria e projeção, antes do editor de andares. Não estimar prazo nem multiplicador de desempenho sem esses protótipos.

O primeiro caso vertical de A deve ser um fluxo sintético com dois alvos, escolha de um jogador, falha de conexão e recuperação. Depois, validar no pacote D&D uma atividade real, conservando suas variantes de mesa. O primeiro caso de C deve combinar projétil, máscara, som e reconexão; o de D, dois tokens em alturas diferentes separados por parede baixa e por piso com abertura.

## 11. Compatibilidade e versionamento

- Preservar `onChange`, `onMove`, `dice.roll`, `system.call`, armazenamento e renderer existentes. Não alterar seus significados para simular os novos contratos.
- Acrescentar descritores versionados de recursos e limites a `api.capabilities()`, por exemplo `events.committed.v1`, `workflows.v1`, `operations.atomic.v1`, `renderer.media.v1` e `scenes.levels.v1`. Capacidade não é autorização.
- Propor requisitos opcionais/obrigatórios de recursos no manifesto. Recursos obrigatórios ausentes impedem ativação com diagnóstico; os opcionais exigem fallback declarado. Não inferir suporte apenas da versão do VTT.
- A SDK atual permanece **1.0 (`1.0.0`)**. Este desenho não atribui outra versão de SDK ou VTT às pendências. A próxima publicação de cada repositório segue o incremento de patch sobre seu baseline publicado; o contrato SDK tem sua própria política de compatibilidade em desenvolvimento.
- Uma faixa como `>=1.0.0 <1.1.0` aceita a SDK atual. Mudanças futuras em um contrato publicado precisam revisar as faixas reais e a compatibilidade dos pacotes. Não ampliar manifestos automaticamente, ignorar a validação ou presumir que a coincidência de versões comprova recursos ainda não implementados.
- Editar `contracts/frontend.json` e os schemas necessários e gerar `frontend-contract.js` pelo script oficial. Documentação e exemplos bilíngues acompanham cada entrega, distinguindo propostas de métodos implementados.
- Migrações de dados devem aceitar campanhas anteriores, preservar dados inativos de variantes e ser testadas por exportação/importação e restauração. Não alterar migrações publicadas.

## 12. Validação e responsabilidade

| Área responsável | Implementação principal | Evidência exigida |
| --- | --- | --- |
| `gravewright/modules/`, `gravewright/realtime/` | Eventos, concessões de execução, schemas, cursores e transporte | Reconexão, retenção expirada, mudança de papel, duas abas e ausência de executor |
| Domínios de atores, tokens e módulos | Adaptadores de lote e recibos | Falha no meio do lote, resultado perdido após commit, repetição e reversão em conflito |
| `gravewright/maps/`, `gravewright/tokens/` | Movimento, transferência, blueprints e geometria | Grades quadrada/hexagonal, cruzamento rápido, parada, elevador, combate e destino inválido |
| Renderer de módulos, frontend de mapas e áudio | Decodificação, timeline, máscaras e apresentações | GPU real, codecs, redução de movimento, canais de áudio, perda de contexto e descarte |
| Pacote do sistema | Mecânicas e estados de atividades | Ataque/salvaguarda/reação, variantes, efeitos por turno, propriedade e snapshots independentes |

Ampliar as suítes existentes, especialmente `gravewright.modules.test_database`, `gravewright.modules.test_live`, testes de blueprints e visão em `gravewright/maps/tests/`, `tests/modules/renderer.test.mjs` e `tests/e2e/module_api.py`. Novos casos de transação/workflow terão testes próprios; não presumir que já existem.

Verificação no navegador com mestre, dois jogadores e streamer, incluindo inglês, português e espanhol, conteúdo longo, estados vazios e viewport pequeno. Conferir que eventos, filtros, consultas geométricas e áudio não revelem recursos fora da audiência. Usar dados sintéticos e armazenamento isolado.

Medir antes/depois: atraso entre commit e evento, tempo de lotes sob contenção, desvio audiovisual entre clientes, memória após ciclos de montagem/desmontagem e custo de visão com várias alturas. Publicar configuração do cenário e resultados medidos; definir orçamentos de entrega após a linha de base. Não atualizar quotas apenas para fazer um teste passar.

## 13. Decisões recomendadas e pontos em aberto

Recomenda-se adotar a sequência A–E, manter o executor de regras no pacote e oferecer apenas operações nativas/declarativas no servidor. Workflows coordenam participantes; blueprints automatizam eventos nativos; timelines apresentam resultados. Os três não se substituem.

Antes de implementar, fechar o catálogo inicial de comandos transacionais, a política de coordenação automática autorizada pela mesa, o período de retenção de eventos, codecs/perfis gráficos suportados e a semântica geométrica de visão agregada. Os métodos e limites deste documento são uma base concreta para essas decisões, não um contrato congelado.

A proposta permite equivalentes dos comportamentos avaliados. Não garante compatibilidade direta com APIs Foundry, todas as macros existentes, execução offline de código arbitrário nem acesso irrestrito ao motor gráfico. Recursos além dos catálogos declarados continuam exigindo uma extensão pública específica.

## 14. Cobertura arquitetural de sistemas de RPG

Esta avaliação compara a SDK **1.0** implementada com a evolução pretendida acima.
Examina pacotes de sistemas completos em dez responsabilidades, incluindo decisões
humanas exigidas pelas regras. Não certifica todos os suplementos nem autoriza
distribuir textos, ilustrações ou catálogos dos livros. Nenhum sistema de RPG é
implementado por este documento. Cada um permanece um pacote de navegador com `setup(api)`.

| Código | Classificação |
| --- | --- |
| A | Viável com a SDK atual |
| P | Viável com a proposta de evolução |
| L | Viável com limitações |
| I | Dependente de um contrato público ainda inexistente |

Na coluna de evolução, A significa que a capacidade atual continua suficiente. L
indica que a proposta não elimina explicitamente todas as limitações. A seção 15
registra requisitos de contratos ausentes sem afirmar sua implementação ou congelar assinaturas.

A base atual inclui JSON próprio nas fichas, faces individuais em `roll.result`,
permissões nativas de documentos e workflows recuperáveis. O histórico de eventos
cobre tokens, portas, combate, revisões de fichas/itens/diários/cenas e publicações
autorizadas de workflows. Bases de documentos são explicitamente parciais e
limitadas; a [referência atual](module-api.md#eventos-confirmados) define o catálogo.
Handlers executam em um navegador
autorizado; a coordenação pelo mestre de um pedido de jogador exige aceite explícito.
Há até 64 etapas declaradas por tipo de workflow e prazo máximo de execução de
24 horas. Uma investigação de campanha deve ser dado persistente com workflows
curtos, não uma única execução que aguarda indefinidamente.

### 14.1 Rastro de Cthulhu / GUMSHOE

Escopo: o modelo clássico de Rastro, distinguindo informação investigativa de ações
incertas. A editora descreve pistas essenciais independentemente de uma rolagem
bem-sucedida e benefícios adicionais por gastos investigativos.
[Fundamentos de GUMSHOE](https://pelgranepress.com/2015/04/21/toy-gumshoe-part-one/),
[gastos investigativos](https://pelgranepress.com/2016/02/01/investigative-spends-in-demo-scenarios/).

| Requisito | Atual | Evolução | Modelo do pacote e limite |
| --- | --- | --- | --- |
| 1. Fichas e modelos de dados | A | A | Separar valores permanentes e reservas disponíveis; guardar recursos pessoais e relações no JSON da ficha. |
| 2. Resolução e rolagens | A | A | Calcular modificadores no pacote e usar os dados nativos; ações investigativas podem terminar sem rolagem. |
| 3. Recursos individuais e compartilhados | A | A | Guardar reservas nas fichas; coordenar gastos de cooperação em lote pelo mestre. |
| 4. Combate, iniciativa e ações narrativas | A | A | O pacote controla ordem e consequências usando o combate nativo ou uma interface própria. |
| 5. Progressão | A | A | Calcular escolhas e custos no pacote e persistir alterações versionadas na ficha. |
| 6. Cartas, equipamentos e habilidades | A | A | Usar tipos de itens, dados de ficha e compêndios autorizados; um baralho não é necessário. |
| 7. Investigação e informações privadas | A | A | Usar pistas, diários e mapas mentais com permissões individuais e informações separadas do mestre. |
| 8. Automações, eventos e workflows | L | L | Escolhas e gastos são suportados; gastar e revelar uma pista nativa não cabe no mesmo lote atômico atual. |
| 9. Permissões, persistência e sincronização | L | L | Acesso e revisões nativos funcionam; publicações duráveis e ciclo de vida dos dados dependem da seção 15. |
| 10. Interfaces personalizadas | A | A | Fichas, visão das habilidades do grupo e painéis investigativos usam superfícies existentes. |

Não exigir um teste aleatório para toda descoberta. Pistas nativas permitem
descoberta imediata com um segmento, mas têm limite de 128 registros por campanha.
Investigações maiores podem organizar informações em diários e registros do módulo.
Um contador e o conteúdo que ele eventualmente revela não precisam ser o mesmo objeto.

### 14.2 Daggerheart

Escopo: SRD oficial 2.0. Dados de Dualidade distinguíveis, recursos assimétricos,
foco narrativo e disponibilidade de cartas de domínio orientam os requisitos.
[Página oficial do SRD](https://www.daggerheart.com/srd/),
[documento oficial](https://www.daggerheart.com/wp-content/uploads/2026/08/DH_SRD_2_2026_08_25.pdf).

| Requisito | Atual | Evolução | Modelo do pacote e limite |
| --- | --- | --- | --- |
| 1. Fichas e modelos de dados | A | A | Representar traços, experiências, limiares e escolhas em JSON próprio do sistema. |
| 2. Resolução e rolagens | A | A | Distinguir dados pelos resultados estruturados e interpretar seus papéis no pacote. |
| 3. Recursos individuais e compartilhados | A | A | Guardar recursos pessoais nas fichas e os administrados pelo mestre em registros do módulo; agrupar alterações relacionadas. |
| 4. Combate, iniciativa e ações narrativas | A | A | O foco narrativo é estado do pacote; a iniciativa numérica nativa é opcional. |
| 5. Progressão | A | A | Apresentar escolhas de progressão e validar pré-requisitos no pacote. |
| 6. Cartas, equipamentos e habilidades | A | A | Representar cartas de domínio por referências estáveis a itens, com conjunto ativo/reserva na ficha. |
| 7. Investigação e informações privadas | A | A | Usar permissões de documentos e audiências autorizadas de mensagens. |
| 8. Automações, eventos e workflows | L | L | Reações finitas cabem nas etapas declaradas; cadeias extensas e operações atômicas com baralhos nativos exigem desenho adicional. |
| 9. Permissões, persistência e sincronização | L | L | Revisões coordenam escritas compartilhadas; permanecem os limites de entrega e ciclo de vida. |
| 10. Interfaces personalizadas | A | A | Painéis de cartas, controles de recursos e foco narrativo cabem em fichas e janelas existentes. |

Uma carta de habilidade não precisa ser uma carta de baralho nativo. IDs de cartas
nativas mudam em certas transferências de zona/dono/cena e não devem identificar
uma habilidade permanentemente. Quando estado das cartas ativas e custo são dados
da ficha, já podem ser salvos juntos. Mídia gerenciada e efeitos sincronizados são
capacidades opcionais já disponíveis, não pré-requisitos.

### 14.3 Vampiro: A Máscara, quinta edição

Escopo: V5, com categorias distintas de dados, interpretação de resultados especiais,
recursos pessoais e informação assimétrica.
[Recurso oficial de mecânicas básicas](https://www.paradoxinteractive.com/games/world-of-darkness/news/vampire-the-masquerade-basic-mechanics),
[referência da editora para V5](https://renegadegamestudios.com/pdf-vampire-the-masquerade/?revpage=1).

| Requisito | Atual | Evolução | Modelo do pacote e limite |
| --- | --- | --- | --- |
| 1. Fichas e modelos de dados | A | A | Guardar características, poderes, relações e trilhas distintas de dano/recursos em JSON do sistema. |
| 2. Resolução e rolagens | A | A | Interpretar faces comuns/de Fome no pacote; rerrolagens seletivas podem ser etapas registradas separadamente. |
| 3. Recursos individuais e compartilhados | A | A | Usar fichas de personagens e um tipo de ator compartilhado para a coterie, com permissões nativas. |
| 4. Combate, iniciativa e ações narrativas | A | A | Coordenar testes opostos e conflitos físicos/sociais por workflows do pacote. |
| 5. Progressão | A | A | Calcular gastos de experiência e escolhas no pacote, com salvamento versionado. |
| 6. Cartas, equipamentos e habilidades | A | A | Definir itens e poderes sem comandos do host específicos de disciplinas. |
| 7. Investigação e informações privadas | A | A | Guardar segredos em registros ou documentos autorizados separadamente, não em campos ocultos de fichas compartilhadas. |
| 8. Automações, eventos e workflows | L | L | Etapas existentes conservam rolagens originais e substitutas; preparar dados, gastar e publicar o resultado final não tem um contrato nativo único. |
| 9. Permissões, persistência e sincronização | L | L | Isolamento e revisões existem; histórico de execução e transições de schema/versão precisam de regras de ciclo de vida. |
| 10. Interfaces personalizadas | A | A | Seleção de dados, trilhas e painéis de relações usam a API de interface existente. |

Uma rerrolagem seletiva não precisa editar ou apagar a rolagem original. O pacote
pode conservar faces originais, substituições escolhidas e interpretação resultante.
Uma rolagem preparada, ainda não publicada, é requisito opcional separado,
detalhado na seção 15.5.

### 14.4 City of Mist

Escopo: as regras de City of Mist baseadas em Moves. Tags e statuses descrevem
estado narrativo; o combate usa a mesma estrutura narrativa de outras cenas.
[Tags e statuses](https://sonofoak.com/blogs/news/tags-and-statuses-in-city-of-mist-ttrpg),
[combate](https://sonofoak.com/blogs/news/how-to-run-city-of-mist-combat).

| Requisito | Atual | Evolução | Modelo do pacote e limite |
| --- | --- | --- | --- |
| 1. Fichas e modelos de dados | A | A | Modelar temas, tags, statuses e relações como dados estruturados, sem atributos numéricos ou PV obrigatórios. |
| 2. Resolução e rolagens | A | A | Coletar tags escolhidas, calcular modificadores e interpretar rolagens nativas no pacote. |
| 3. Recursos individuais e compartilhados | A | A | Persistir recursos de ações e estado da equipe em fichas ou registros, com revisões para uso concorrente. |
| 4. Combate, iniciativa e ações narrativas | A | A | Apresentar Moves, consequências e foco narrativo sem exigir o controle nativo de turnos. |
| 5. Progressão | A | A | Modelar melhoria, substituição e histórico de temas sem campo obrigatório de nível linear. |
| 6. Cartas, equipamentos e habilidades | A | A | Equipamento pode ser tag ou item; cartas de temas podem ser interface sem baralho embaralhado. |
| 7. Investigação e informações privadas | A | A | Persistir perguntas, respostas e conhecimentos adquiridos com audiências separadas. |
| 8. Automações, eventos e workflows | L | L | Escolhas cabem em workflows; negociações repetidas respeitam limites de etapas declaradas, e relevância narrativa continua uma decisão humana. |
| 9. Permissões, persistência e sincronização | L | L | Revisões protegem recursos da equipe; permanecem os requisitos comuns de entrega e ciclo de vida. |
| 10. Interfaces personalizadas | A | A | Cartas de temas, seleção de tags, statuses e painéis investigativos cabem nas superfícies existentes. |

Transformação de temas é dado do pacote, não um algoritmo de progressão do core.
Clues como recurso consumível de investigação não precisam ser registros de
`api.clues`; separar o recurso/contexto dos documentos autorizados de respostas.
[Progressão](https://sonofoak.com/blogs/news/leveling-up-in-city-of-mist-ttrpg),
[investigação](https://sonofoak.com/blogs/news/city-of-mist-in-action-6-investigation).

### 14.5 Conclusão de cobertura e casos de aceitação

A arquitetura acomoda os quatro paradigmas sem regras específicas no host.
Essa conclusão cobre pacotes de sistemas jogáveis, incluindo decisões humanas;
não estabelece automação integral, validação de produção ou direitos sobre catálogos.
As etapas C–E melhoram apresentação e mapas, mas não precisam bloquear esses sistemas.
Concluir os requisitos operacionais abaixo antes de afirmar automação integrada
completa e manutenção segura entre versões dos pacotes.

Os cenários abaixo são requisitos de aceitação, não testes executados por esta
análise. Usar conteúdo sintético, dois mestres, dois jogadores e um streamer
somente de leitura, incluindo reconexão e revogação de permissões:

| Cenário | Evidência necessária |
| --- | --- |
| Descoberta investigativa com gasto opcional | Informação essencial dispensa teste aleatório; tentativas repetidas não duplicam o gasto; leitores sem acesso não recebem dados da pista. |
| Dados distinguíveis com recursos pessoais e da mesa | Papéis dos dados sobrevivem à persistência; coordenadores concorrentes aplicam cada consequência uma vez. |
| Substituição de dados escolhidos | Faces originais continuam auditáveis; escolha pendente e custo sobrevivem à reconexão sem rerrolagens silenciosas. |
| Uso concorrente de recurso da equipe e resposta privada | Revisões impedem consumo duplicado; somente a audiência prevista recebe a resposta. |
| Atualização de pacote com registros antigos e uma escolha pendente | Compatibilidade, migração ou cancelamento seguem a política declarada; nenhum executor incompatível retoma um checkpoint. |

As matrizes acima conservam as categorias da análise dos sistemas; os contratos
de notificação, precondições e resultados entregues abaixo substituem as ressalvas
anteriores de entrega compartilhada. Adaptadores atômicos e ciclo de vida dos pacotes
continuam sendo lacunas.

## 15. Contratos genéricos necessários para fechar as lacunas

Estes são requisitos de desenho. A documentação não acrescenta métodos à SDK 1.0.
P identifica uma evolução já descrita acima; I identifica um contrato ausente cujo
schema público e descritor de capacidade ainda precisam ser definidos.

| Requisito | Estado | Necessidade |
| --- | --- | --- |
| Publicações duráveis, precondições de leitura e resultados autorizados de workflows | A | Entregue na SDK 1.0; limites de adaptadores/catálogos nativos continuam explícitos. |
| Adaptadores atômicos de outros domínios | I | Necessários quando uma ação combina fichas/registros com operações nativas de pistas, permissões, relógios, itens ou baralhos. |
| Migração incompatível de schemas e política de versões de execução | I | Necessária quando uma atualização altera estruturas salvas ou a declaração de um workflow pendente. |
| Política de retenção e intercâmbio do histórico de execução | I | Necessária para operação sustentável além das quotas atuais e comportamento explícito de arquivos de campanha. |
| Rolagens preparadas e não publicadas | I, condicional | Necessárias apenas para ações que exijam publicação adiada integrada a escolhas/aplicação posteriores. |

### 15.1 Publicações, precondições de leitura e resultados

Persistir a intenção de entrega com o commit do domínio e repetir a entrega sem
reaplicar a mutação. Revalidar audiências e acesso aos recursos na entrega e retomada.
`onChange` continua sendo projeção do estado atual; não vira contador implícito de
eventos. Eventos nativos adicionais precisam de catálogo explícito, enquanto a
semântica de jogo permanece em workflows versionados publicados pelos pacotes.

Precondições do lote devem cobrir recursos autorizados lidos, mas não escritos,
como item ou configuração usados para calcular uma ação. Conferir revisões esperadas
na mesma transação da aplicação; devolver conflito para recálculo explícito. O lote
implementado aceita `preconditions` junto com `commands`; documentos, registros e
storage são conferidos antes da aplicação na mesma transação.

A etapa entregue `publish` valida o schema declarado do resultado, persiste sua
identidade estável e filtra cada leitura/retomada pela audiência e pelo acesso atual
aos recursos referenciados. O outbox conserva intenções pendentes até a recuperação;
somente o histórico já entregue expira após sete dias. Esses contratos não tornam
outros comandos nativos transacionais nem introduzem rolagens preparadas sem publicação.
Veja os payloads exatos na [referência atual](module-api.md#execução-persistente).

### 15.2 Adaptadores atômicos adicionais

O primeiro caso de aceitação é gasto de recurso com descoberta nativa e sua política
de acesso. Acrescentar adaptadores explícitos somente para domínios que uma ação
real precisa combinar. Cada adaptador declara campos permitidos, permissões,
proteções por revisão, recibos e existência de inverso. Alterações de propriedade
não podem dar ao chamador autoridade adicional para executar comandos seguintes.
Revelar informação não reverte conhecimento, mesmo quando a visibilidade salva
pode ser alterada depois.

Estado modelado inteiramente em fichas/registros do módulo já pode ser confirmado
em conjunto por um mestre. Não exigir um novo adaptador apenas para armazenar um
campo específico de jogo.

### 15.3 Migração de dados e versões de workflows

Hoje, declarações incompatíveis de coleções tornam as coleções existentes somente
de leitura; uma declaração incompatível de workflow não retoma uma execução antiga.
Definir um protocolo público de migração com versões de origem/destino, plano,
progresso limitado e estados explícitos de conclusão/falha. O pacote transforma
dados autorizados no navegador; o servidor valida schema de destino, permissões
e revisões. Python, SQL ou JavaScript fornecidos por pacotes não executam no servidor.

Preservar dados originais até a conclusão, suportar interrupção/repetição e definir
backup/reversão e remapeamento de referências. Revalidar permissões; mudar um schema
não pode ampliar audiências silenciosamente. Antes de substituir um executor de
workflow, escolher uma política explícita: conclusão compatível, migração validada
de checkpoints ou cancelamento informado. Dados de variantes inativas são preservados.

### 15.4 Histórico, quotas e intercâmbio de campanhas

Operações e workflows possuem, cada um, limites de 10.000 registros e 64 MiB por
módulo/campanha. Exceder um limite recusa novas gravações sem descartar dados.
Definir retenção, arquivamento e limpeza administrativa mantendo identidade de
repetição suficiente para impedir reaplicação de pedidos antigos; identidades
expiradas devem falhar explicitamente, sem se tornar operações novas.

Distinguir backups completos do banco, snapshots de conteúdo, exportações/cópias
de campanha, histórico concluído e trabalho pendente. Backups completos do banco
preservam registros de execução; cópias de campanhas não reexecutam workflows
pendentes. Definir qual histórico pode ser exportado, como referências/donos são
remapeados e o destino de pendências na importação. Restaurar conteúdo invalida
recibos/cursores antigos e faz execuções pendentes falharem no contrato atual;
preservar essa proteção.

### 15.5 Rolagens preparadas condicionais

Manter `dice.roll` e `context.roll` como operações que publicam. Resultados
estruturados atuais já permitem interpretar papéis dos dados e substituir faces
seletivamente por etapas posteriores do pacote. Isso não exige dados específicos
de um jogo no core.

Se publicação adiada virar requisito, definir protocolo limitado e separado para
resultados preparados imutáveis, leitores autorizados, proveniência, expiração,
cancelamento e publicação final. Vincular o resultado escolhido à sua operação
e recibo. Uma ação interrompida não pode gerar novas faces silenciosamente ou
apagar uma rolagem publicada. Isso permanece fora da lista transacional inicial.

## 16. Referências

Base local: [API de módulos](module-api.md), [dados](api.md), [pacotes](modules.md), [arquitetura](architecture.md), [desenvolvimento](development.md), [testes](testing.md) e [contrato atual](../../gravewright/modules/contracts/frontend.json). Os rascunhos históricos de renderer/database não são usados como prova de métodos implementados.

Casos externos consultados em 30 de dezembro de 2026: [Midi-QOL](https://github.com/tposney/midi-qol), [Sequencer — efeitos](https://github.com/fantasycalendar/FoundryVTT-Sequencer/blob/master/docs/api/effect.md), [Levels — documentação do autor](https://wiki.theripper93.com/free/levels) e [MATT — ações](https://github.com/ironmonk108/monks-module-wiki/wiki/MATT-Actions). A proposta deriva requisitos desses comportamentos, sem incorporar recursos dos projetos.
