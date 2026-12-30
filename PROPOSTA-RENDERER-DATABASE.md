# Gravewright SDK 1.0.0 — Renderer e Database

**Proposta para análise — 29 de dezembro de 2026**

Este documento complementa a proposta de API de módulos por área. **Nada aqui pressupõe que os métodos novos já existam.** Nomes, limites e etapas são sugestões, a validar com a implementação do Gravewright.

A ideia é acrescentar dois objetos ao mesmo `setup(api)`, sem criar um segundo modelo de extensão:

- `api.renderer`: desenhar, animar e gerenciar elementos gráficos no mapa.
- `api.database`: armazenar e consultar registros estruturados de um módulo no servidor.

O primeiro dá mais liberdade aos módulos visuais. O segundo permite módulos com dados maiores e consultas mais elaboradas, sem reinstalar o suporte a módulos Django nem expor o banco interno do VTT.

## Índice

1. [Princípios](#1-princípios)
2. [Renderer: modelo e comandos](#2-renderer-modelo-e-comandos)
3. [Renderer: coordenadas, ciclo de vida e visibilidade](#3-renderer-coordenadas-ciclo-de-vida-e-visibilidade)
4. [Renderer: desempenho e limites](#4-renderer-desempenho-e-limites)
5. [Database: modelo e esquema](#5-database-modelo-e-esquema)
6. [Database: registros e consultas](#6-database-registros-e-consultas)
7. [Database: permissões](#7-database-permissões)
8. [Database: concorrência, transações e migrações](#8-database-concorrência-transações-e-migrações)
9. [Exemplo integrado: zonas de influência](#9-exemplo-integrado-zonas-de-influência)
10. [Etapas e testes de aceitação](#10-etapas-e-testes-de-aceitação)
11. [Decisões sugeridas](#11-decisões-sugeridas)

## 1. Princípios

| Peça | Responsabilidade |
| --- | --- |
| `api.map` e `api.tokens` | Posição, seleção, interação e elementos HTML presos ao mapa |
| `api.screen` | Janelas, formulários, quadros e apresentações |
| `api.renderer` | Elementos gráficos desenhados no mapa |
| `api.storage` | Valores simples e preferências |
| `api.live` | Estado e eventos em tempo real, com audiência |
| `api.database` | Coleções persistentes, consultas, índices e transações |

As duas novas peças são infraestrutura transversal, não precisam entrar como áreas de interface nem implementar artificialmente todos os comandos gerais das 26 áreas. Usam, quando fizer sentido, a mesma linguagem: `create`, `update`, `remove`, `onChange`.

Regras comuns:

- O desenvolvedor usa operações do SDK; não precisa conhecer PIXI, Canvas, WebGL, Django, SQLite ou qualquer outro detalhe interno.
- Nada é registrado fora do escopo do módulo por padrão.
- O VTT remove automaticamente recursos visuais e inscrições ao desativar o módulo; dados persistentes não são apagados ao desativá-lo.
- As chamadas usam a identidade do módulo e do usuário autenticado. Nenhuma função JavaScript de terceiro roda no servidor.
- A API deve priorizar os casos comuns e permitir acréscimos compatíveis após o congelamento dos contratos.
- Não criar uma camada de compatibilidade com a API descartada.

## 2. Renderer: modelo e comandos

### 2.1. Modelo de camadas

Um módulo cria uma camada gráfica lógica e adiciona objetos nela. O objeto retornado é um identificador gerenciado pelo SDK, e não uma instância do motor gráfico.

```js
export default {
  setup(api) {
    const layer = api.renderer.addLayer({
      id: 'auras',
      position: 'aboveTokens'
    });

    const aura = layer.draw({
      shape: 'circle',
      x: 400,
      y: 250,
      radius: 100,
      fill: '#7C3AED',
      opacity: 0.25
    });

    aura.update({ opacity: 0.5 });
  }
};
```

| Posição | Finalidade |
| --- | --- |
| `aboveMap` | Marcadores gráficos sobre o fundo, abaixo dos tokens |
| `belowTokens` | Auras, zonas e detalhes sob as criaturas |
| `aboveTokens` | Indicadores, efeitos e projéteis por cima das criaturas |

Essas posições são semânticas. A equipe do VTT define como elas se encaixam nas camadas internas e nas máscaras de visão. Elas não concedem acesso entre as camadas protegidas de iluminação e fog of war. O HUD, janelas e controles essenciais continuam acima dos efeitos.

### 2.2. API proposta

| Método | O que faz |
| --- | --- |
| `api.renderer.addLayer(options)` | Cria uma camada do módulo |
| `api.renderer.getLayer(id)` | Recupera uma camada própria, ou `null` |
| `api.renderer.onFrame(fn)` | Registra atualização visual por quadro, quando necessário |
| `layer.draw(options)` | Cria uma forma geométrica |
| `layer.addSprite(options)` | Cria uma imagem gráfica a partir de um asset autorizado |
| `layer.addText(options)` | Cria texto desenhado no mapa |
| `layer.clear()` | Remove os objetos da camada |
| `layer.update(options)` | Modifica visibilidade, opacidade ou ordem da camada dentro da posição permitida |
| `layer.remove()` | Remove a camada e seus objetos |
| `object.update(options)` | Altera propriedades do objeto sem recriá-lo |
| `object.attach(target, options)` | Prende um objeto ao token ou ao ponto |
| `object.detach()` | Solta o vínculo, mantendo a posição atual |
| `object.animate(options)` | Anima propriedades suportadas; retorna um controle |
| `object.remove()` | Libera o objeto e seus recursos |

A camada, os objetos, as inscrições e as animações pertencem ao módulo que os criou. Não podem ser manipulados por outro módulo diretamente; se houver necessidade, o dono pode oferecer funções por `api.expose`.

### 2.3. Primitivas e imagens

Tipos iniciais:

- Formas: `circle`, `rect`, `ellipse`, `polygon`, `line`.
- Estilo: `fill`, `stroke`, `strokeWidth`, `opacity`.
- Transformações: posição, rotação, escala e visibilidade.
- Sprites: referência de asset do pacote ou biblioteca autorizada, tamanho e âncora.
- Texto: fonte aprovada ou recurso do pacote, tamanho, cor e alinhamento.

Exemplo:

```js
const layer = api.renderer.addLayer({
  id: 'indicadores',
  position: 'aboveTokens'
});

const sprite = layer.addSprite({
  asset: api.assets.url('images/alerta.svg'),
  x: 0,
  y: 0,
  width: 32,
  height: 32
});

sprite.attach({ token: token.id }, {
  offset: { x: 0, y: -24 },
  scale: 'screen'
});
```

`api.assets.url` é apenas um nome ilustrativo para o resolvedor de arquivos autorizado do SDK; a implementação deve reutilizar o resolvedor existente. URLs arbitrárias, HTML, scripts e SVG ativo não fazem parte deste contrato. O texto é texto, não HTML.

### 2.4. Animações

```js
const animation = aura.animate({
  to: { opacity: 0.7, scale: 1.2 },
  duration: 800,
  easing: 'easeInOut',
  repeat: 2,
  yoyo: true
});

animation.cancel();
```

- A duração é em milissegundos; rotações em graus.
- O SDK controla as interpolações e libera animações quando o objeto deixa de existir.
- O controle pode fornecer `pause()`, `resume()`, `cancel()` e uma Promise `finished` com estado final explícito, inclusive cancelamento.
- A opção de movimento reduzido do usuário deve ser respeitada.
- Animações são locais. Para sincronizar um efeito, o módulo publica os parâmetros e, se necessário, o horário inicial pelo `api.live`; não transmite cada quadro.

### 2.5. Extensões avançadas (depois)

| Possibilidade | Observação |
| --- | --- |
| `layer.addParticles(options)` | Emissores de chuva, neve, fumaça e magia |
| `object.addFilter(options)` | Filtros declarativos, como brilho e desfoque, em objetos próprios |
| `batch(fn)` | Agrupa alterações para reduzir reconstruções e redraws |
| `onFrame(fn)` avançado | Atualização local com delta de tempo e inscrição removível |

Não disponibilizar inicialmente o contexto gráfico bruto, shaders arbitrários, alteração de máscaras ou acesso a objetos internos. Se algum caso real exigir um escape hatch, documentar uma interface experimental separada, sem promessa de estabilidade. A API de alto nível não deve ficar amarrada ao motor gráfico atual.

## 3. Renderer: coordenadas, ciclo de vida e visibilidade

- Coordenadas e distâncias usam o mesmo sistema de `api.map`. A posição em pixels do mapa não se confunde com pés, metros ou células; conversões de grade devem ser feitas por métodos oficiais.
- `scale: 'map'` acompanha o zoom; `scale: 'screen'` mantém o tamanho na tela. Offsets de objetos em tokens podem ser em pixels de tela.
- `object.attach({ token: id })` acompanha o token inclusive durante arraste. Quando o token fica invisível ao usuário, o objeto some. Se ele voltar a ser visível, o vínculo volta a aparecer.
- Objetos são locais à cena carregada. Por padrão, trocar de cena remove os objetos, camadas, animações e inscrições restritas àquela cena. O módulo recria o necessário por `api.map.onOpen`.
- Camadas não capturam cliques na primeira etapa: a interação continua através de `api.map`, `api.tokens` e `api.screen`.
- Desativar o módulo libera tudo o que ele registrou. Se o setup falhar parcialmente, seus recursos também são descartados.
- Se uma função precisar de interação gráfica depois, ela deverá oferecer hit testing controlado e nunca bloquear controles do mestre inadvertidamente.

### Audiência e segurança

O renderer desenha **no navegador atual**, não é um canal de comunicação. Um efeito pode ser mostrado aos usuários autorizados recebendo dados de `api.live`.

```js
const efeitos = api.live.list('efeitos');

await efeitos.add(
  { token: token.id, tipo: 'aura', cor: '#7C3AED' },
  { audience: { seesToken: token.id }, expires: 8000 }
);
```

O renderer deve consumir somente tokens, posições e imagens entregues legitimamente ao navegador. Para conteúdo secreto, a filtragem deve ocorrer no servidor, antes do envio. Esconder um sprite do jogador não protege informações que o navegador já recebeu.

Para efeitos sem token, a camada deve respeitar as máscaras de visibilidade aplicáveis. A regra `audience: { scene: id }` não implica que todo ponto da cena é público. Uma marca secreta precisa de audiência autorizada ou de um vínculo de visão adequado. Não transmitir informações secretas em texto ou coordenadas apenas para depois ocultá-las.

## 4. Renderer: desempenho e limites

Valores iniciais para medir, não garantias:

| Recurso | Proposta inicial |
| --- | --- |
| Camadas por módulo e cena | 8 |
| Objetos gráficos por módulo e cena | 500 |
| Vértices por polígono | 256 |
| Animações concorrentes por módulo | 64 |
| Sprites por módulo | 256 |
| Atualização por quadro | Sem chamadas de rede; inscrição removível |
| Opacidade | 0 a 1 |
| Cores e valores numéricos | Validar; rejeitar valores inválidos e infinitos |

O VTT também deve ter orçamento global para evitar que muitos módulos isoladamente dentro do limite sobrecarreguem uma mesma mesa. Reduzir efeitos nos perfis de desempenho baixo e pausar checagens/efeitos que não precisam continuar em abas inativas.

O erro `limit` é preferível a criar recursos sem controle. O contrato deve medir FPS, uso de memória, custo de troca de cena e arraste. Não prometer quantidade ou velocidade fixa antes de testes em máquinas diferentes.

## 5. Database: modelo e esquema

### 5.1. O que é (e o que não é)

Um serviço de documentos JSON com coleções próprias e persistentes por campanha e por módulo. O VTT decide como implementá-lo internamente.

**Não é acesso a SQL nem a modelos do Django.** Não recebe consultas arbitrárias, código Python ou JavaScript executável no servidor, nomes de tabelas internas, conexões, credenciais ou acesso ao armazenamento de outro pacote.

O módulo declara suas coleções no manifesto, permitindo validação sem executar seu código. Exemplo de fragmento:

```json
{
  "database": {
    "version": 1,
    "collections": {
      "reputacoes": {
        "fields": {
          "faction": { "type": "string", "required": true, "maxLength": 80 },
          "actor": { "type": "actor", "required": true },
          "value": { "type": "number", "required": true, "min": -100, "max": 100 }
        },
        "indexes": [
          { "fields": ["actor"] },
          { "fields": ["faction", "actor"], "unique": true }
        ],
        "read": "gm",
        "write": "gm"
      }
    }
  }
}
```

Tipos iniciais: string, number, boolean, object, array, timestamp, actor, token, item, scene e journal. Referências a documentos guardam IDs, nunca cópias implícitas de dados privados; validar existência e permissão conforme o caso. A leitura de uma referência não concede acesso ao documento referido.

Campos reservados e gerados pelo servidor: `id`, `version`, `createdAt`, `updatedAt`; o campo `ownerId` só existe em coleções que precisem de propriedade e é atribuído/autorizado pelo servidor.

### 5.2. Namespace

A identidade real de uma coleção é composta por campanha, módulo e nome. Um módulo não pode usar o nome de outro para atravessar essa fronteira por meio do SDK.

```js
const reputacoes = api.database.collection('reputacoes');
```

Coleção não declarada gera `not_found`. Os dados não devem depender do nome visual do módulo, do usuário que instalou ou do caminho físico dos arquivos.

## 6. Database: registros e consultas

```js
const reputacoes = api.database.collection('reputacoes');

const r = await reputacoes.insert({
  faction: 'Guilda dos Mercadores',
  actor: actor.id,
  value: 25
});

await reputacoes.update(r.id, {
  value: 35
}, { ifVersion: r.version });

const resultado = await reputacoes.find(
  { actor: actor.id, value: { $gte: 0 } },
  { orderBy: [{ field: 'value', direction: 'desc' }], limit: 20 }
);

for (const registro of resultado.items) {
  console.log(registro.faction, registro.value);
}
```

| Método | Resultado |
| --- | --- |
| `collection.insert(data)` | Registro criado |
| `collection.get(id)` | Registro autorizado ou `null` |
| `collection.find(filter, options)` | Página com `items` e `nextCursor` |
| `collection.count(filter)` | Quantidade autorizada |
| `collection.update(id, patch, options)` | Registro atualizado |
| `collection.remove(id, options)` | Confirmação de exclusão |
| `collection.onChange(fn)` | Inscrição em invalidação de coleção, etapa posterior |

Filtros são objetos declarativos com igualdade, `$in`, `$gt`, `$gte`, `$lt`, `$lte` e combinação AND entre campos. OR, busca textual, agregações e joins só entram se houver necessidade real. Valores devem ser parametrizados, nomes de campos validados contra o esquema e consultas limitadas em custo.

Ordenação e paginação acontecem no servidor. Cursores são vinculados à consulta, identidade e campanha; ordem estável usa `id` como desempate. Não retornar toda a coleção para o navegador por padrão.

`onChange`, se acrescentado, sinaliza que o resultado autorizado mudou; o módulo relê a consulta. Não deve entregar alterações secretas, contagens globais ou IDs de registros invisíveis. Para sincronização automática de um estado pequeno, continuar usando `api.live`.

## 7. Database: permissões

A coleção tem políticas declarativas, validadas no servidor:

| Política de leitura | Significado |
| --- | --- |
| `gm` (padrão) | Só mestres |
| `everyone` | Membros autorizados da campanha, inclusive espectadores se habilitados para essa coleção |
| `owner` | Mestre e proprietário do registro |

| Política de escrita | Significado |
| --- | --- |
| `gm` (padrão) | Só mestres |
| `owner` (etapa posterior) | Mestre e proprietário, limitada aos campos editáveis definidos no esquema |

Na primeira etapa, manter escrita exclusivamente para o mestre. Caso o módulo precise que o jogador solicite uma alteração, usar o fluxo de pedidos de `api.live.request` previsto na SDK. O GM deve validar o pedido; não aceitar qualquer ação só porque veio de um jogador autenticado.

Em coleções com leitura pública, não permitir que campos privados sejam misturados em uma mesma política de registro. Usar coleções separadas ou, posteriormente, políticas por campo bem definidas.

Regras:

- A filtragem de leitura acontece **antes de ordenar, paginar e contar**.
- Para usuário sem permissão, a consulta direta a um registro retorna o mesmo resultado que um registro ausente, evitando revelar sua existência.
- O servidor revalida as permissões em toda operação; esconder botões não é controle de acesso.
- Não há métodos para acessar coleções de outro módulo. Integrações usam `api.expose` e `api.use`, sob a identidade autenticada do chamador e as permissões efetivas aplicáveis.
- Em módulos não isolados no navegador, esse namespace é um contrato e uma fronteira de acesso do servidor, não uma sandbox contra scripts maliciosos. Instalar apenas pacotes confiáveis continua obrigatório.

## 8. Database: concorrência, transações e migrações

### 8.1. Atualização concorrente

Cada registro tem `version`, gerada pelo servidor. `update` e `remove` exigem `ifVersion` quando alteram registros existentes, para que uma atualização não apague silenciosamente a de outro mestre.

Se a versão divergir, devolver `conflict`. O módulo relê o registro autorizado, recalcula e tenta novamente conscientemente. O servidor verifica também índices únicos na mesma operação.

### 8.2. Transações (etapa posterior)

A transação recebe uma lista finita de operações declarativas, não um callback que executaria no backend.

```js
await api.database.transaction([
  {
    collection: 'factions',
    op: 'update',
    id: origem.id,
    ifVersion: origem.version,
    patch: { treasury: origem.treasury - 10 }
  },
  {
    collection: 'factions',
    op: 'update',
    id: destino.id,
    ifVersion: destino.version,
    patch: { treasury: destino.treasury + 10 }
  }
]);
```

Todas as operações são autorizadas, validadas e aplicadas atomicamente, ou nenhuma é aplicada. O exemplo pressupõe um esquema que rejeita saldo negativo e que as duas coleções/registros pertencem ao mesmo módulo e campanha. Não envolve inventário nativo nem transferências entre módulos: operações de recursos nativos continuam usando as APIs de domínio próprias. Usar chaves de idempotência para operações suscetíveis a retries de rede.

### 8.3. Migração de dados

O manifesto deve carregar a versão do esquema do módulo, independente da versão da SDK. A atualização não pode destruir dados automaticamente.

Primeira versão: permitir esquemas novos e alterações aditivas seguras, como campos opcionais. Alterações incompatíveis bloqueiam a atualização de dados até que exista migração explícita.

Etapa posterior: fornecer migrações declarativas limitadas e validadas pelo servidor (adicionar campo/default, renomear campo, reconstruir índice). Executá-las sob autorização administrativa, com backup e atomicidade onde suportada. Operações destrutivas exigem confirmação. Não executar lógica arbitrária do pacote em Python ou JavaScript no servidor. Se a migração falhar, preservar os dados anteriores e informar claramente a falha.

### 8.4. Ciclo de vida e limites

- Desativar mantém os registros; desinstalar mantém os registros órfãos para reinstalação, com remoção definitiva explícita pelo dono.
- Exportar/importar backups de campanha deve incluir as coleções e suas versões de esquema. Importar valida namespaces, referências remapeáveis e esquemas antes de disponibilizá-los. Não incluir dados privados de módulos em exportações destinadas a jogadores.
- Admin pode listar espaço utilizado por módulo e apagar dados com confirmação.
- Erros coerentes com o SDK: `invalid_data`, `permission_denied`, `not_found`, `conflict`, `unavailable`, `stale_context`, `limit`.

| Recurso | Proposta inicial |
| --- | --- |
| Coleções por módulo e campanha | 16 |
| Tamanho máximo de registro | 32 KiB |
| Tamanho total por módulo e campanha | 16 MiB |
| Registros por coleção | 10.000 |
| Índices por coleção | 4 |
| Resultado por página | 50 padrão, 100 máximo |
| Operações em transação | 32 |
| Escritas por módulo e campanha | 10/s, ajustável |

Prever também limites globais da instalação, consultas com prazo máximo e orçamento de índices. Medir antes de congelar. Arquivos binários ficam em `api.library`/assets, não no JSON. O tamanho total deve ser mais restritivo que a multiplicação de tamanho de registro por quantidade.

## 9. Exemplo integrado: zonas de influência

Um módulo de facções pode armazenar zonas descobertas/interesse e renderizar círculos no mapa. Estes dados específicos são públicos por escolha do autor; segredos da campanha devem ir em coleção exclusiva do mestre.

Exemplo abreviado, supondo a coleção pública `zonas` declarada no manifesto, com campos `scene`, `x`, `y`, `radius` e `color`; escrita restrita ao mestre:

```js
export default {
  setup(api) {
    const zonas = api.database.collection('zonas');
    let revision = 0;

    api.map.onOpen(async () => {
      const sceneId = api.map.scene.id;
      const atual = ++revision;
      const layer = api.renderer.addLayer({
        id: 'factions',
        position: 'belowTokens'
      });

      let cursor;
      do {
        const pagina = await zonas.find(
          { scene: sceneId },
          { limit: 50, cursor }
        );

        if (atual !== revision || api.map.scene?.id !== sceneId) return;

        for (const z of pagina.items) {
          layer.draw({
            shape: 'circle',
            x: z.x,
            y: z.y,
            radius: z.radius,
            fill: z.color,
            opacity: 0.2
          });
        }
        cursor = pagina.nextCursor;
      } while (cursor);
    });

    api.map.onClose(() => { revision++; });
    api.onStop(() => { revision++; });
  }
};
```

O exemplo ilustra o carregamento por cena; a coleção deve limitar a quantidade de zonas ativas por cena ao orçamento gráfico. Para atualizar zonas durante a sessão, usar invalidação de coleção quando disponível ou um pequeno estado via `api.live`. A camada é removida pelo VTT ao fechar a cena. Não publicar polígonos ou coordenadas ainda desconhecidos do grupo na coleção pública.

A mesma infraestrutura poderia servir para efeitos de combate, marcadores de exploração, mapas de influência, módulos de territórios, economias regionais e ferramentas de worldbuilding.

## 10. Etapas e testes de aceitação

### Etapa A — Renderer mínimo

- Camadas semânticas, formas, sprite, texto e objetos gerenciados.
- `update`, `remove`, limpeza automática, vínculo a tokens.
- Animação declarativa elementar e respeito à visibilidade.

**Pronta quando:** um módulo desenha uma aura, move o token, altera zoom, troca de cena e é desativado sem deixar objetos nem consumidores de eventos. Token escondido não apresenta indicador ao jogador. Testar grade quadrada e hexagonal, movimento reduzido, dispositivos leves e consumo de memória após ciclos repetidos.

### Etapa B — Database mínimo

- Manifesto e esquemas, namespace por módulo/campanha.
- CRUD de registros, filtros, índices, paginação, versionamento e leitura autorizada.
- Escrita do mestre, backup e restauração, quotas.

**Pronta quando:** módulos independentes não acessam dados um do outro pela API; mestre grava e jogador verifica apenas registros permitidos; duas escritas concorrentes não causam perda silenciosa; um backup restaura o mesmo estado; entradas inválidas e consultas acima dos limites são recusadas. Testar acesso direto aos endpoints do serviço, contagens, cursores e referências entre campanhas, não só a interface.

### Etapa C — Expansões por demanda

- Partículas, filtros, lotes e callbacks por quadro.
- Transações, migrações declarativas e invalidação.
- Escrita por proprietário, se houver necessidade.
- Exemplos e documentação para integração por `api.expose`.

**Não exige concluir todas as extensões antes da primeira SDK estável.** Congele apenas contratos efetivamente implementados e testados; publique o restante quando houver módulo que justifique a necessidade. Recursos experimentais devem ser identificados como tais.

## 11. Decisões sugeridas

| Pergunta | Recomendação |
| --- | --- |
| Expor o motor gráfico diretamente? | Não inicialmente; operações semânticas cobrem a maior parte dos casos |
| Permitir SQL ou código de servidor de módulos? | Não |
| Substituir storage e live? | Não; separar responsabilidades |
| Jogadores gravam dados livremente? | Não; começar com escrita do mestre |
| Banco de dados compartilhado entre módulos? | Não diretamente; contratos públicos por `api.expose` e `api.use` |
| Sincronizar cada quadro ou objeto gráfico pelo servidor? | Não; sincronizar estado/intenção e renderizar localmente |
| Apagar dados ao desativar o módulo? | Não; exclusão explícita autorizada |
| Exigir a implementação completa para o SDK Freeze? | Não; selecionar o núcleo necessário e estabilizar somente o que passou nos testes |

**Resumo:** dois novos objetos, um mesmo modelo de desenvolvimento. A plataforma controla os recursos internos; o desenvolvedor do módulo escolhe o que desenhar, quais dados guardar e como combiná-los com as APIs existentes. A simplicidade da interface pública não elimina o custo de implementação e segurança no núcleo, mas evita distribuir essa complexidade entre todos os autores de módulos.
