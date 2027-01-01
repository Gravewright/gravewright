# Andares integrados aos mapas

[Documentação](../README.md) · [English](../en/scene-levels-plan.md)

## Decisão de produto

Andares reaproveitam a árvore de mapas existente. Um andar é uma cena comum, com
imagem, grade, objetos, tokens, ambiente, permissões e projeto do Builder próprios.
`Scene.parent` identifica o mapa base; `Scene.floor` registra limites de altura e
deslocamentos de alinhamento. Vínculo vazio mantém o significado de submapa comum.
Mundo → cidade e prédio → andar superior compartilham o diretório sem receber
artificialmente a mesma relação espacial.

Isso substitui a proposta anterior de contexto separado Scene Levels na barra
superior, inspetor lateral e cor rosa. Esses controles e o atalho F8 foram
removidos. Editar Cena permanece no menu da cena escolhida. Os vínculos são
configurados nas modais compartilhadas, pela aba Cenas.

## Exceção autorizada na estabilização

O responsável incluiu explicitamente neste trabalho a visão por aberturas entre
mapas, a composição das imagens, as escadas automáticas e a ativação local antes
da primeira versão estável. Esse é o escopo da exceção ao congelamento de
funcionalidades registrado no [`AGENTS.md`](../../AGENTS.md). A API não está
congelada; mudanças continuam seguindo os requisitos de contrato, autorização,
compatibilidade e validação. A exceção não autoriza outras expansões do produto.

## Entregue

- Configurar um mapa existente como andar sem copiá-lo ou reamostrar sua imagem.
  Conteúdo, IDs, escala e grade permanecem. Alturas e deslocamentos X/Y são
  metadados; alterá-los não reposiciona silenciosamente o conteúdo autoral.
- Adicionar andar usando um mapa existente ou os fluxos de mapa vazio, upload,
  Map Builder e Universal VTT. Criação e vínculo são atômicos. Base alterada ou
  intervalo conflitante falham sem deixar outro mapa ou arquivos soltos.
- Mostrar alturas na árvore de cenas, ordenadas por elevação. Submapas comuns
  mantêm seu comportamento. Edição, visibilidade, ativação, exportação, permissões,
  desenho e iluminação usam os fluxos normais da cena.
- Transferir tokens pelo diretório. A chegada sugerida considera escala física,
  origem da grade e alinhamento em pixels da base; o mestre pode ajustar a posição
  e escolher acompanhantes. O servidor valida acesso, limites, revisões, ocupação
  e permissões do destino. Formação e identidades dos tokens são preservadas.
- Compartilhar um encontro entre mapas relacionados sem mudar sua identidade,
  rodada, turno ou histórico. Jogadores recebem apenas combatentes visíveis a partir do mapa atual.
  Encontros conflitantes e mudanças de vínculo que deixariam combatentes fora do
  encontro são recusados.
- Remover o vínculo de andar com a confirmação compartilhada, mantendo o mapa
  como submapa comum. Excluir o mapa continua usando a remoção normal de cena.
- Converter conteúdo SceneLevel legado somente após confirmação explícita.
  Objetos, tokens e cartas mantêm IDs; ambiente, exploração, permissões e imagens
  geradas são preservados. Rasters transparentes mantêm o fundo anterior do andar.
  Destinos ativos acompanham a conversão; preferências antigas não puxam alguém
  de outro mapa. Arquivos são desfeitos se a conversão falhar.
- Manter conteúdo não convertido acessível por Ver andar existente no menu da
  cena. Sua API pública e comportamento espacial continuam disponíveis até a
  conversão. Abrir a aplicação não converte dados da campanha.

## Comportamento espacial

- **Aberturas entre andares**, no menu da cena, edita superfícies de piso/teto e suas
  aberturas nas janelas compartilhadas, com prévia da geometria. Coordenadas usam
  pixels daquele mapa; alturas usam a unidade física comum do prédio.
- Paredes, superfícies e volumes de tokens autorizados são transformados para as
  coordenadas do mapa observado, considerando escala física, origem da grade e
  deslocamentos em pixels da base. Cada fronteira atravessada exige uma superfície
  de piso habilitada que permita o raio. Subsolos ficam abaixo da base em zero;
  a base se estende até o próximo andar superior. Seu limite inferior é zero
  quando há subsolos, ou ilimitado quando não há.
- Tokens visíveis de mapas relacionados aparecem sem controle direto. Imagens
  dos mapas inferiores chegam em um PNG autenticado e recortado, sem expor a URL
  original. Pisos sólidos próximos escondem imagens inferiores; suas aberturas
  podem revelá-las. Permissões, neblina, paredes, alcance e andares intermediários
  continuam valendo. Fechar aberturas ou revogar acesso remove a projeção e
  invalida URLs antigas do raster.
- **Escadas** cria duas regiões retangulares de presença de forma atômica, com
  retorno e acompanhamento opcionais. Regiões existentes também podem receber
  vínculos no editor. Entrar numa escada durante um movimento autorizado transfere
  aquele token no primeiro cruzamento. Acesso, escala, limites, paredes e ocupação
  do destino são validados antes da confirmação. A chegada não provoca retorno
  até o token sair e entrar novamente na região.
- Transferências automáticas preservam encontro compartilhado, identidade e
  revisões. Repetir o recibo do movimento não transfere novamente. Streamers
  continuam em leitura. A importação remapeia destinos e registros de chegada;
  referências ausentes ficam inertes e não autorizam transferência.

## Limites na estabilização

O raster usa máscara conservadora limitada e dimensão máxima de 512 pixels;
aberturas muito estreitas podem permanecer ocultas. Tokens usam amostragem do
volume, sem recorte parcial de sua imagem. Imagens posicionadas e efeitos de outros
mapas não são compostos, aberturas não registram exploração adicional e os motores
nativos de luz/som continuam locais, embora consultas espaciais desses canais
possam atravessar mapas relacionados. Ferramentas adicionais de desenho no
tabuleiro e expansão desses contratos ficam fora desta entrega e adiadas durante
o feature freeze.

## Validação e implementação

A implementação fica em `maps/scene_floors.py`, `maps/legacy_floors.py`,
`maps/scene_floor_geometry.py`, `maps/building_visibility.py`,
`maps/building_raster.py`, `maps/floor_transitions.py`, nas janelas de andares e
escadas em `maps/static/gravewright_maps/`,
`combat/scene_context.py` e nos serviços existentes de criação. A migração 0028
apenas adiciona metadados vazios por padrão; não converte dados privados.

As suítes Django focadas cobrem vínculos, fontes de criação, arquivos de campanha,
rollback, conversão, transferência, combate, permissões e invalidação de eventos.
Testes Node cobrem ida/volta das coordenadas e comportamento do diretório. O
cenário isolado `tests/e2e/scene_levels.py` exercita o diretório real, as quatro
fontes, acompanhamento e conversão, com formulários em inglês, português e
espanhol a 1440px e 390px. O cenário isolado `tests/e2e/floor_spatial.py` cobre pixels visíveis,
fechamento de aberturas, escadas nativas, acompanhamento, combate e janelas
traduzidas. Testes espaciais/raster da API continuam em `module_api.py`.

A investigação original usou o checkout `469d7aef`. Suas correções do tabuleiro
permanecem: identidade do andar separa revisões legadas, projeções antigas são
rejeitadas e seleções são limpas ao trocar de contexto.
