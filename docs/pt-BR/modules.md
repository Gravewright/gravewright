# Desenvolvimento e operação de módulos

[Índice da documentação](../README.pt-BR.md) · [English](../en/modules.md) · [Referência da API](api.md)

O Gravewright instala pacotes ZIP assinados com JavaScript para o navegador ou apps Django confiáveis, arquivos auxiliares e um manifesto JSON. O proprietário instala versões; o mestre escolhe módulos de navegador e substituições da interface para uma mesa. Apps Django são ativados separadamente para o servidor inteiro.

A licença de módulos de terceiros está descrita na [política de licenciamento](../../LICENSING.pt-BR.md). O manifesto registra a licença escolhida pelo autor; a instalação não a altera.

## Compatibilidade com o VTT

O VTT **0.2.1** é a primeira release pública com o contrato de provedores
`system.combat`, `content.compendiums` instaláveis, `api.ui.openModal` nativo e
o ciclo de salvamento assíncrono ao fechar fichas documentados abaixo. São
recursos adicionais do host. O SDK tem um número só, o `version` de
[contracts/frontend.json](../../gravewright/modules/contracts/frontend.json), hoje
**1.4.0**. Até o VTT 0.4.5, o host comparava os pacotes com outro número, fixo em
1.0.0; um pacote que também precisa instalar lá mantém uma faixa que o inclua.
A faixa de versão do SDK sozinha não distingue o VTT 0.2.0 do 0.2.1: pacotes
que usam esses recursos devem documentar o VTT 0.2.1 como mínimo e verificar
APIs opcionais do navegador antes de chamá-las. O VTT 0.2.0 já introduziu
catálogos privados em `context.i18n`; o 0.2.1 também resolve os nomes traduzidos
dos tipos de documento nos diretórios nativos.

Regras, escolhas, layouts, automações e traduções de jogos ficam juntos em um
único pacote de sistema instalável. Não exija um complemento Server Rules
instalado separadamente em Módulos. O núcleo valida descritores, autorização e
armazenamento sem interpretar regras de jogos. As versões acima identificam
hosts mínimos históricos; veja os detalhes atuais de atualização nas
[notas da 0.4.1](../releases/0.4.1.md) e os marcadores atuais de Python e navegador
na [referência da API](api.md).

## Confiança e limites da instalação

Módulos instalados executam como módulos ES na página principal da aplicação. Não há sandbox de iframe, Shadow DOM nem isolamento JavaScript por capacidades. O código pode interagir com a página e o ambiente do navegador. A assinatura autentica o publicador configurado e os bytes do arquivo; não comprova que o código é seguro. Configure chaves de publicadores cujo código você aceita executar nas sessões dos usuários.

As interfaces suportadas verificam no servidor a participação do usuário autenticado na campanha, as permissões dos recursos, a revisão de ativação e o vínculo temporário de montagem, chamado de lease. Esse mecanismo não oferece execução Python, SQL nem carregamento de serviços no servidor. Integrações instaladas separadamente como código Django/Python são código confiável do servidor; veja a [API Python](api.md#interface-python).

Pontos de entrada da implementação:

| Arquivo | Responsabilidade |
| --- | --- |
| [`packages.py`](../../gravewright/modules/packages.py) | Assinaturas, validação ZIP, instalação imutável, revisões e armazenamento JSON |
| [`models.py`](../../gravewright/modules/models.py) | Versões instaladas, ativação por mesa, valores e leases |
| [`views.py`](../../gravewright/modules/views.py) | Rotas de proprietário/mestre, downloads, contexto, arquivos e chamadas validadas |
| [`frontend.py`](../../gravewright/modules/frontend.py) | API de domínio compartilhada e despacho autenticado |
| [`module-runtime.js`](../../gravewright/modules/static/gravewright_modules/module-runtime.js) | Importação, start/register/stop, montagem, substituição e limpeza |
| [`browser-bridge.js`](../../gravewright/modules/static/gravewright_modules/browser-bridge.js) | Arquivos, armazenamento, operações com lease e API de domínio |
| [`workspace.js`](../../gravewright/modules/static/gravewright_modules/workspace.js) | Conexão com as superfícies da mesa e reconciliação da ativação |

## Pacote mínimo para o navegador

Crie esta pasta fora da árvore de fontes ou em um diretório de desenvolvimento ignorado pelo Git:

```text
example.actor-counter/
├── manifest.json
├── main.js
├── styles.css
└── LICENSE.txt
```

`manifest.json`:

```json
{
  "id": "example.actor-counter",
  "name": "Actor counter",
  "version": "1.0.0",
  "sdk": { "requires": ">=1.0.0 <2.0.0", "tested": "1.0.0" },
  "entry": "main.js",
  "description": "Shows the number of actors visible to the current user.",
  "author": "Your name",
  "license": "GPL-3.0-only"
}
```

Escolha sua licença real e inclua seu texto em `LICENSE.txt`. A licença da extensão não precisa corresponder ao valor ilustrativo acima; consulte a política de licenciamento. O schema rejeita campos desconhecidos e exige todos os campos mostrados; um [módulo de compêndio](#compêndios-fornecidos-por-pacotes) ou [módulo de imagens](#módulos-de-imagens-para-o-map-builder) pode omitir `entry`. IDs precisam de pelo menos um ponto ou hífen, começar com letra minúscula e usar letras minúsculas/dígitos em seus componentes. Versões possuem três números, sem sufixos de pré-lançamento/build. Intervalos do SDK aceitam comparações separadas por espaços, como `>=1.0.0 <2.0.0`; não aceitam `^`, `~`, curingas ou `||`. O carregador verifica o SDK **1.0.0**; a API de domínio separada informa **1.2.0**.

O contrato de domínio oferece `api.capabilities()` para descrever métodos explícitos sem conceder permissões. Pacotes de sistema confiáveis registram suas próprias operações com `api.systems.register_api(system_id, operations)` em `AppConfig.ready()`; módulos de navegador descobrem o provedor da campanha atual por `api.system.state()` e o chamam por `api.system.call(operation, data, options)`. Uploads binários recebem `File`/`Blob`; downloads retornam `{blob, name, contentType, size}`. Esses métodos preservam CSRF, autorização nativa, leases de ativação e o ciclo de vida do contexto; o descarte cancela operações pendentes. Veja a [referência da API](api.md) para payloads, revisões e opções de tempo limite.

`main.js`:

```javascript
export default {
  start({ styles }) {
    styles.use("styles.css");
  },

  register({ register }) {
    register("actor.directory", async ({ root, api, signal }) => {
      const label = root.ownerDocument.createElement("p");
      label.className = "example-actor-counter";
      root.append(label);

      const render = actors => {
        if (!signal.aborted) label.textContent = `Atores visíveis: ${actors.length}`;
      };

      render(await api.actors.list());
      api.events.on("actors.changed", snapshot => render(snapshot.actors));
    });
  },

  stop() {
    // O host remove estilos, raízes, assinaturas de eventos e referências de API.
  }
};
```

`styles.css`:

```css
.gw-module-root[data-module-id="example.actor-counter"] .example-actor-counter {
  margin: 0.5rem;
  font-weight: 600;
}
```

Crie o ZIP com os arquivos na raiz, sem uma pasta extra envolvendo o pacote:

```sh
cd example.actor-counter
python -m zipfile -c ../actor-counter-1.0.0.zip manifest.json main.js styles.css LICENSE.txt
```

O pacote está pronto para assinatura. Este repositório não possui endpoint para envio de pacotes sem assinatura nem servidor de desenvolvimento de módulos com recarga automática. Os [testes de módulos](../../gravewright/modules/tests.py) e a [fixture de integração no navegador](../../tests/e2e/frontend_api.py) mostram assinatura/instalação em ambientes isolados.

## Declarar um sistema instalado

Um pacote também pode fornecer um sistema de campanha adicionando `system` ao manifesto:

```json
"system": {
  "actorTypes": [
    { "id": "character", "label": "Personagem" },
    { "id": "npc", "label": "Personagem do mestre" }
  ],
  "itemTypes": [{ "id": "gear", "label": "Equipamento" }]
}
```

Opcionalmente, declare a iniciativa usada pelo gerenciador de combate nativo:

```json
"combat": { "formula": "1d20 + @combat.initiative", "manualInput": "number" }
```

Esse objeto pertence a `system`. A fórmula tem até 120 caracteres e usa a
gramática nativa de dados. Referências `@caminho.do.campo` consultam números
finitos na ficha do ator ou no snapshot independente do token; campos ausentes
valem zero, enquanto valores não numéricos são rejeitados. A ficha do sistema
deve persistir os modificadores calculados. O gerenciador consulta a versão
instalada selecionada para a mesa. `showRoll: false` oculta os controles nativos
de rolar iniciativa. `manualInput` aceita `number` ou `text` e é
usado se a configuração de uma cena desativar a fórmula. Não há execução de
JavaScript ou Python fornecido pelo manifesto.

Opcionalmente, declare como a viagem pelos mapas começa:

```json
"travel": { "pace": 6, "turns": 3, "costs": { "woods": 2, "mountains": 3, "water": 0 } }
```

Esse objeto também pertence a `system`. Veja [regras de viagem](#regras-de-viagem).

`system.trade` diz onde as fichas guardam dinheiro e itens. Veja [regras de
comércio](#regras-de-comércio).
Para regras dinâmicas do sistema, veja [provedores de combate](#provedores-de-combate-do-sistema).

O ID e o título do sistema vêm de `id` e `name` do pacote. Cada pacote declara um sistema e não pode substituir uma identidade registrada por um provedor embutido. Declare pelo menos um tipo de ator; tipos de itens são opcionais. Os IDs dos tipos devem ser únicos em cada lista, começar com letra minúscula e conter apenas letras minúsculas, dígitos, sublinhados ou hífens (máximo de 80 caracteres). Cada lista aceita até 64 entradas, com rótulos de 1–120 caracteres.

Os descritores de tipo aceitam `labelKey` (chave de tradução de até 120 caracteres)
e `icon` (nome de ícone de até 80 caracteres). Os diretórios de atores e itens consultam
`labelKey` no catálogo registrado pelo próprio pacote com `context.i18n.register`;
na ausência da tradução, usam `label`. Os ícones disponíveis para itens incluem `Backpack`,
`Sword`, `ShieldCheck`, `Scroll`, `Sparkle` e `User`; um nome indisponível usa o
ícone padrão. Por exemplo, `{"id":"component","label":"Component",
"labelKey":"types.component","icon":"Backpack"}`. O core não mantém tabelas
de nomes ou ícones por tipo de jogo. Consumidores de `i18n.onChange` também são
atualizados quando o catálogo de seu namespace é registrado ou removido.

Após a instalação assinada, o sistema aparece em Systems, `/api/rulesets` e no formulário de campanha. O catálogo usa a versão instalada compatível e não revogada mais recente de cada pacote, comparando os números da versão. Módulos comuns sem `system` continuam disponíveis em Installed modules. Campanhas existentes podem manter um sistema indisponível ao editar seus detalhes, mas ele não pode ser escolhido para uma nova campanha.

Salvar uma mesa com um sistema instalado seleciona seus tipos e ativa seu pacote de interface. A versão exata já ativa é preservada; trocar o sistema remove o pacote anterior e mantém os demais módulos e preferências de interface. A mesa usa os tipos da versão exata ativada, ou da versão instalada mais recente quando nenhuma está ativada. Os dados dos atores mantêm a estrutura nativa existente; dados específicos do módulo usam as APIs de documentos e armazenamento de módulos. Instalar outra versão substitui a versão instalada e passa para ela as mesas que usavam a anterior; veja a [biblioteca de pacotes](#biblioteca-de-pacotes-e-instalação). A lista Configurações → Extensões da mesa mostra todos os sistemas instalados em Sistema da mesa; o mestre pode trocar a mesa para outro ali (`POST /api/tables/<id>/modules/system` com `{"system": "<id>"}`), com o mesmo efeito de mudar o sistema no formulário da campanha, depois de um clique de confirmação, e a página recarrega com o sistema novo.

## Provedores de combate do sistema

O core não seleciona perfis de regras de jogos. Uma extensão de servidor
confiável registra callbacks para o ID do próprio sistema em `AppConfig.ready()`:

```python
from api.combat import register_provider

register_provider('publisher.starship',
                  prepare_initiative=prepare_initiative,
                  advance_effects=advance_effects)
```

`prepare_initiative(formula, data, *, conditions=())` recebe cópias isoladas e
retorna `(formula, data)`. O parser nativo de dados avalia a fórmula retornada
e valida o resultado numérico; ele não conhece os modificadores do sistema.
`advance_effects(data, event)` altera uma cópia limitada da ficha e retorna
`True` quando precisa persistir. Nomes de campos, ativação de equipamentos,
recursos, condições e relógios de efeitos pertencem ao sistema. Sem provedor,
os efeitos da ficha permanecem intocados. Registrar outro sistema não afeta o
selecionado; registros conflitantes para um mesmo ID impedem a inicialização.

O evento contém `phase` (`start`/`end`), `roundBoundary`, `isCurrent`, `periodic`,
`actorType`, `tokenId`/`actorId`/`conditions` da origem do evento e
`ownerTokenId`/`ownerActorId` do documento recebido. Tokens vinculados compartilham
um documento de ator; tokens independentes recebem seu próprio snapshot.
`documentKey` é uma tupla opaca de identidade; `clockKeys` é um conjunto
compartilhado pelas fases de um comando para o sistema evitar contagem repetida.
Turnos pulados recebem `periodic=False`; voltar no combate não executa esses
callbacks.

O host conserva permissões, limites do encontro, transações, limites de JSON,
revisões, recibos contra repetição e publicação. Falhas no callback desfazem o
comando. Callbacks devem evitar efeitos externos, pois a transação não consegue
desfazê-los. São extensões Python confiáveis, ativadas pelo proprietário através
do mecanismo existente de pacotes Django, sem imports solicitados pelo manifesto
do navegador. Um sistema pode distribuir sua interface e suas regras de servidor
em pacotes separados. Declare `"requiresProvider": true` em `system.combat`
quando precisar desse backend: ações de combate falham claramente se ele estiver
ausente, em vez de usar regras incompletas. O VTT não contém regras substitutas
específicas de jogos.

## Catálogo assinado e ativação

O marketplace usa o catálogo do publicador configurado pelo proprietário do host; não há feed público embutido. Módulos instalados são carregados de `/api/module-packages` independentemente do catálogo remoto e de sua configuração. Atualizar o marketplace descarta os resultados remotos anteriores antes de carregar o catálogo atual e consulta novamente os pacotes instalados após revogações assinadas ou instalação.

`GET /api/marketplace/status`, exclusivo do proprietário, verifica a configuração local sem contatar o publicador nem gravar arquivos de pacotes. Retorna HTTP 200 com `catalogConfigured`, `trustedKeysConfigured`, `ready`, `sdk` e `errors` (lista de `{field, code}`, com `field` igual a `catalog` ou `keys`). Os booleanos indicam configuração local válida, não disponibilidade do publicador. `ready` só é verdadeiro quando a URL HTTPS é válida e o arquivo de confiança contém ao menos uma chave válida. Falhas de configuração retornam HTTP 503 nas consultas ao catálogo e nas instalações, com `{ "error": "<code>" }`:

| Código | Ação do proprietário |
| --- | --- |
| `marketplace_catalog_missing` | Configure a URL HTTPS do catálogo JSON do publicador. |
| `marketplace_catalog_invalid` | Corrija a URL; credenciais, portas inválidas e fragmentos são rejeitados. |
| `marketplace_keys_missing` | Configure o caminho do arquivo de chaves públicas confiáveis. |
| `marketplace_keys_unreadable` | Verifique se o arquivo existe e se o servidor pode lê-lo. |
| `marketplace_keys_invalid` | Corrija o objeto JSON, os IDs ou as chaves públicas Ed25519 em base64. |
| `marketplace_keys_empty` | Adicione ao menos uma chave de publicador confiável. |

Reinicie o host após alterar variáveis de ambiente; edições no arquivo de chaves configurado são lidas na próxima requisição. Falha de rede/publicador continua como `unavailable` (503), dados inválidos de catálogo/pacote como `invalid_data` (400), e assinaturas inválidas ou não confiáveis como `permission_denied` (403). Falhas na configuração de confiança nunca desabilitam a verificação de assinaturas.

Configure `GRAVEWRIGHT_MARKETPLACE_URL` com a URL HTTPS de um catálogo JSON e `GRAVEWRIGHT_MARKETPLACE_KEYS_FILE` com um arquivo JSON no formato `{ "id-da-chave": "chave-publica-Ed25519-de-32-bytes-em-base64" }`. Mantenha chaves privadas fora dos pacotes distribuídos e catálogos públicos. O catálogo é uma lista de registros:

```json
[
  {
    "id": "example.actor-counter",
    "version": "1.0.0",
    "sdk": ">=1.0.0 <2.0.0",
    "download": "https://your-publisher.example/actor-counter-1.0.0.zip",
    "sha256": "<64 caracteres hexadecimais minusculos>",
    "keyId": "publisher-key",
    "signature": "<assinatura Ed25519 em base64>"
  }
]
```

Substitua os exemplos por valores reais. A assinatura abrange todos os campos exceto `signature`, inclusive `status` quando presente, serializados com chaves ordenadas, separadores compactos, escape ASCII e sem NaN. Todos os valores do registro devem ser strings ASCII. Exemplo equivalente em código com Django inicializado:

```python
import base64
import hashlib
from gravewright.modules.packages import canonical

# archive: bytes finais do ZIP; private_key: Ed25519PrivateKey do publicador.
# record: registro acima, sem o campo signature.
record["sha256"] = hashlib.sha256(archive).hexdigest()
record["signature"] = base64.b64encode(private_key.sign(canonical(record))).decode("ascii")
```

Publique o arquivo e o catálogo por HTTPS, configure a chave pública e instale a versão na tela Marketplace do proprietário. Um mestre ativa o módulo em Settings → Extensions da mesa. A rota HTTP de instalação recebe somente `id` e `version`, consulta o catálogo configurado e verifica o ZIP selecionado. Ela não aceita uma URL arbitrária de arquivo enviada na requisição.

Como alternativa inteiramente local, o proprietário pode usar **Instalar de ZIP** na mesma modal. Esse fluxo não consulta o marketplace nem exige catálogo ou chaves de publicador: o envio local é a decisão explícita de confiança do proprietário. O ZIP ainda passa pelas mesmas validações de manifesto, compatibilidade, caminhos, tipos de arquivo, cotas e conteúdo executável. Na seção Sistemas ele deve declarar `system`; na seção Módulos ele não pode declará-lo. Como JavaScript de módulos roda na origem da aplicação, instale somente arquivos confiáveis.

A instalação verifica digest, identidade e intervalo SDK do manifesto, arquivo de entrada, nomes, tipos de entrada e bytes extraídos. Os limites são 64 MiB compactados, 256 MiB expandidos, 4.096 entradas e 64 módulos ativos por mesa. Caminhos não podem atravessar diretórios nem conter barras invertidas, escapes percentuais, pontuação de URL ou NUL. Links simbólicos, entradas criptografadas, nomes duplicados sem distinção de maiúsculas, extensões não permitidas e cabeçalhos reconhecidos de executáveis nativos são rejeitados. As extensões permitidas estão em `ModulePackages.install`; textos de licença precisam de `.txt` ou `.md`, pois arquivos sem extensão são rejeitados.

Por padrão, os arquivos ZIP ficam em `MEDIA_ROOT/modules/archives/` e os pacotes extraídos em `MEDIA_ROOT/modules/packages/<id>/<version>/<digest>/`. Defina, por exemplo, `GRAVEWRIGHT_MODULES_ROOT=/srv/gravewright/modulos` no `.env` para apontar outra pasta; caminhos relativos partem da raiz do projeto e a mudança exige reiniciar o host. O banco guarda manifestos e a origem confiada de cada instalação. Não é possível substituir uma versão com outros bytes. Ativação e acesso autenticado a arquivos verificam novamente o conteúdo; publique uma nova versão em vez de editar arquivos extraídos.

A ativação recebe `{modules, replacements, expectedRevision}`. `modules` relaciona IDs a versões exatas, `replacements` relaciona superfícies a IDs, e `expectedRevision` deve corresponder ao último `moduleSetRevision` lido (`"0"` inicialmente). Uma revisão antiga resulta em `conflict`. Alterações geram nova revisão e notificam a mesa. Clientes também consultam periodicamente e reconciliam ao reconectar.

Um registro assinado com `status: "revoked"` revoga uma versão instalada quando o catálogo é consultado, remove suas ativações e preferências de substituição e altera as revisões afetadas. A revogação depende dessa consulta; não é um push permanente do publicador. Voltar a uma versão anterior exige remover a mais nova e instalar a anterior, sem reverter os dados persistidos do módulo.

## Ciclo de vida e montagem

O arquivo de entrada exporta por padrão um objeto com as funções `start`, `register` e `stop`. O runtime rejeita o membro antigo `execute`.

1. Referências antigas são invalidadas antes da reconciliação de uma revisão nova.
2. O runtime importa cada pacote, executa e aguarda `start(moduleContext)` e chama `register(registrationContext)` uma vez.
3. `register` precisa ser síncrono. Ele declara callbacks de montagem, que podem ser assíncronos. Registrar um domínio duas vezes gera `conflict`; domínio desconhecido ou registro depois do retorno de `register` gera `invalid_data`.
4. Cada superfície correspondente recebe raiz própria, contexto congelado, sinal de cancelamento, API, arquivos/estilos/armazenamento e `onDispose`. Superfícies de cena também recebem identificadores da cena; `scene.overlay` oferece conversão de coordenadas.
5. Remover uma superfície, sair da mesa, trocar cena/substituição/revisão ou perder acesso invalida os ciclos correspondentes. A limpeza cancela o sinal primeiro, executa callbacks em ordem inversa e limita cada limpeza assíncrona a cinco segundos. `stop` acontece depois da limpeza, inclusive quando `start` falha após o registro interno do módulo para encerramento.

O contexto de `start` fornece `api`, `assets`, `styles`, `storage`, `signal` e `onDispose`, sem raiz visual nem cena. Blocos de montagem adicionam `root`, `context`, `host`, `events` e eventualmente `viewport`. O registro recebe `register` e uma API cujo `ui.register` encaminha à mesma fase síncrona. Use o `register` fornecido para declarar superfícies do módulo.

Não reutilize a API de uma montagem na próxima. Operações pendentes ou referências descartadas falham com `stale_context`. Adicione listeners com `{ signal }` e registre a limpeza de timers, observers ou recursos externos em `onDispose`. Cancelar no cliente não desfaz escrita já confirmada no servidor. Falhas de início/registro encerram a ativação e restauram a interface nativa; falhas de montagem são reportadas e restauram a superfície nativa quando a substituição selecionada falha.

## Superfícies disponíveis

O [registro e os schemas de contexto](../../gravewright/modules/contracts/registry.json) definem nomes e formatos:

| Superfície | Finalidade / contexto adicional |
| --- | --- |
| `actor.directory` | Lista de atores |
| `actor.sheet` | Ficha de ator; `actorId` |
| `token.sheet` | Ficha de token; ator/token e contexto da cena |
| `token.conditions` | Controles no editor Condições existente, por token selecionado; somente augment |
| `item.directory` | Lista de itens |
| `item.sheet` | Ficha de item; `itemId` |
| `journal.sheet` | Documento; `journalId` |
| `scene.directory` | Lista de mapas/cenas |
| `scene.controls` | Controles da cena atual |
| `scene.overlay` | Sobreposição limitada à área visível da cena |
| `scene.travel` | Controles na janela **Viagem** da cena atual; somente augment |
| `chat.log` | Área de chat |
| `dice.result` | Corpo de uma rolagem autorizada; resultado confirmado e metadados da mensagem |
| `combat.tracker` | Combate da cena atual |
| `preferences` | Preferências da mesa |
| `table.interface` | Área da mesa |

`augment` é o padrão e mantém o conteúdo nativo. Nas superfícies que o aceitam, `replace` o oculta durante a montagem selecionada. Uma única candidata é escolhida automaticamente; candidatas concorrentes exigem preferência explícita da mesa. Extensões em modo augment continuam sendo montadas. O CSS é compartilhado, portanto prefixe seus seletores. Raízes de sobreposição não interceptam entrada por padrão; habilite-a somente nos elementos interativos do módulo.

Coordenadas usam pixels lógicos da cena: origem superior esquerda, x para direita, y para baixo e âncora dos tokens no centro. `viewport.sceneToViewport({x,y})` e `viewport.viewportToScene({x,y})` convertem pixels CSS da área visível, independentemente da densidade de pixels. Use a identidade da cena montada, não a seleção global de mapas.

A API global `gravewright.ui` também oferece `app.shell` e `inside.content`; são superfícies da página do host, não domínios aceitos pelo runtime de pacotes assinados. Veja a [arquitetura do frontend](frontend.md).

### Regras de viagem

O host cuida do mapa, da rota, da data e do registro. O que um sistema acrescenta tem duas
partes, ambas opcionais, a partir do SDK 1.4.0.

**Valores no manifesto.** `system.travel` aceita:

| Campo | Significado |
| --- | --- |
| `pace` | Movimento por turno de viagem, de 0,1 a 1.000, para os mapas em que a viagem é ligada pela primeira vez |
| `turns` | Turnos de viagem em um dia, de 1 a 24, enquanto a campanha ainda não tem data |
| `costs` | Movimento gasto em uma célula de cada tipo de terreno, de 0,1 a 100; `0` não pode ser atravessado |

Os tipos são `water`, `beach`, `plains`, `woods`, `desert`, `swamp`, `hills`, `mountains` e
`snow`. Um tipo sem custo gasta um. O custo que o mestre dá a um terreno ou a uma região
sempre vence, e ficam os valores do mapa ou da campanha que já os têm.

**Controles e automação.** A superfície `scene.travel` fica dentro da janela **Viagem**,
abaixo da data, para todos que a têm aberta. O contexto traz `sceneId`, `role`, `systemId` e
`canManage`. A montagem dura enquanto a janela está aberta, mesmo quando o conteúdo dela é
redesenhado. Testes de navegação, coleta e provisões ficam ali:

```javascript
register('scene.travel', {
  mode: 'augment',
  async mount({root, context, api, signal}) {
    const read = async () => {
      const state = await api.maps.travel();
      if (signal.aborted || !state.enabled || !context.canManage) return;
      for (const entry of state.log) {
        if (entry.notes.some(note => note.key === 'publisher.wilds:rations')) continue;
        const spent = Math.ceil(entry.days);
        try {
          await api.maps.updateTravel({op: 'note', entryId: entry.id,
            key: 'publisher.wilds:rations', text: `-${spent}`, shown: true});
          await spendRations(api, spent);
        } catch (error) { if (error.code !== 'conflict') throw error; }
      }
    };
    api.events.on('maps.layersChanged', value => {
      if (value.travel?.enabled) read().catch(error => { if (!signal.aborted) throw error; });
    });
    mountOwnControls({root, api, signal});
    await read();
  },
});
```

- **Leitura.** `api.maps.travel()` devolve a viagem com o que o membro conhece, e
  `maps.layersChanged` avisa quando ela muda.
- **Ação.** `api.maps.updateTravel({op, ...})` executa as operações da ferramenta. O servidor
  confere as permissões: um jogador só pode propor uma rota e retirá-la.
- **Notas.** `note` escreve em uma entrada do registro o que uma regra fez, como `{entryId,
  key, text, shown}`. Jogadores só recebem as notas com `shown: true`. Uma chave é escrita uma
  vez por entrada, e a segunda tentativa falha com `conflict`; assim, duas páginas abertas do
  mestre não aplicam a mesma regra duas vezes. Um `text` vazio guarda só a chave. Comece as
  chaves pelo ID do pacote. Uma entrada guarda 8 notas de até 500 caracteres.

### Regras de comércio

Um [mercador](merchants.md) funciona sem elas, e a mesa ajusta as fichas à mão. A partir do
SDK 1.4.0, `system.trade` diz ao servidor onde as fichas guardam dinheiro e itens, e assim uma
compra, uma venda ou o que sai de um [baú](treasure.md) muda os dois lados em uma só transação:

```json
"trade": {
  "currency": "gp",
  "actorTypes": ["character"],
  "coins": [
    { "path": "currency.gp", "value": 100 },
    { "path": "currency.sp", "value": 10 },
    { "path": "currency.cp", "value": 1 }
  ],
  "price": { "path": "cost", "units": { "gp": 100, "sp": 10, "cp": 1 } },
  "lot": "bundle",
  "items": [
    { "path": "weapons", "types": ["weapon"] },
    { "path": "inventory", "types": ["gear", "armor"] }
  ],
  "entry": {
    "id": "$id", "source": "$source", "name": "$name", "type": "$type",
    "data": "$data", "quantity": "$quantity", "equipped": false
  }
}
```

Caminhos são chaves separadas por ponto. Os valores são centésimos inteiros da unidade
principal de moeda do sistema: aqui `gp` é essa unidade, e `value: 100` é uma.

| Campo | Significado |
| --- | --- |
| `coins` | Obrigatório. Os campos numéricos que guardam dinheiro, nos dados do ator, e quanto vale uma moeda de cada. `fraction: true` permite que o campo guarde parte de uma moeda |
| `items` | Obrigatório. As listas de itens possuídos, nos dados do ator. O item vai para a primeira lista que aceita o seu tipo; uma lista sem `types` aceita todos |
| `entry` | Obrigatório. O formato de um item possuído. `$id`, `$source`, `$name`, `$type`, `$data` e `$quantity` são preenchidos; outros valores ficam como escritos. Os itens só podem ser vendidos se `$id`, `$name` e `$type` existirem |
| `price` | Onde os dados do próprio item têm o preço: um número, que vale `value` cada (100 se omitido), ou um texto como `15 gp`, com o valor de cada unidade em `units`. A unidade é comparada primeiro como escrita, então `PP` e `pp` podem diferir. Sem `price`, o host procura um campo de nome usual |
| `lot` | Onde os dados do próprio item dizem quantas unidades o preço compra. Se faltar, é uma |
| `actorTypes` | Os tipos de ator que podem negociar; todos, se omitido |
| `currency` | O que os novos mercadores mostram depois dos valores, até 12 caracteres |

O pagamento usa as maiores moedas que cabem e troca no máximo uma. O troco e os pagamentos
ao personagem usam moedas até a unidade principal. Um valor que as moedas não conseguem
expressar é recusado. Um item comprado se junta a um idêntico da lista, comparando tudo menos
`$id`, `$source` e `$quantity`; por isso um item equipado continua separado. O host grava a
ficha com as verificações e a revisão de sempre, e uma ficha aberta se atualiza como depois de
qualquer outra mudança. Um pacote também pode chamar `api.trade.goods`, `buy` e `sell` na
própria interface; veja a [API](api.md#mercadores-e-baús).

### Editor de condições dos tokens

Registre `token.conditions` na fase síncrona de registro após consultar
`api.capabilities().surfaces?.includes('token.conditions')`. A extensão complementa
a janela **Condições** já aberta pelo menu do token. Não acrescente outra entrada
ao menu nem abra uma segunda janela para os mesmos controles. Os marcadores
nativos continuam disponíveis junto das condições e presets do sistema.

```javascript
register('token.conditions', {
  mode: 'augment',
  mount({root, context, api, signal}) {
    return mountOwnConditions({root, api, signal,
      actorId: context.actorId, tokenId: context.tokenId});
  },
});
```

`mountOwnConditions` pertence à extensão e renderiza dentro de `root`; limpeza e
leituras assíncronas usam o ciclo de vida do mount. Mantenha os textos no catálogo
Translator do módulo. Pacotes assinados e `gravewright.ui.register` aceitam somente
augment; o servidor também rejeita preferências de substituição.

Há um mount por token selecionado. O contexto congelado contém mesa/mount/revisão,
papel, `sceneId`, `tokenId`, `actorId`, `actorType`, `systemId`, `canEdit` e `token`.
Este último contém somente `id`, `actorId`, `actorType`, `name`, `linkMode`,
`version`, `canControl` e `canOpenSheet` da projeção autorizada do token. Nomes
ocultos ficam vazios, e os dois campos `actorId` são `null` quando o membro não pode
saber de que ator é um token de nome escondido; dados de ator, snapshots, barras e condições não são copiados.
Leia a ficha por `api.actors.sheet(actorId, {tokenId})`, com autorização atual. A
operação `token.read` do SDK devolve o mesmo `null`.

Fechar o editor, trocar de cena, perder permissões do token, alterar o vínculo ou
desativar o módulo descarta o mount. Edições normais mantêm a janela aberta;
gravar continua exigindo revisão atual e permissão nos serviços nativos.
Jogadores podem gerenciar marcadores públicos dos tokens controlados; marcadores
ocultos continuam exclusivos do mestre, e streamers permanecem somente leitura.

### Personalizar o visual dos resultados de dados

Registre a superfície `dice.result` para substituir ou complementar **o corpo
completo de uma rolagem**, incluindo nome opcional, fórmula, total, detalhes e
resultados múltiplos. O autor e o botão de exclusão do GM permanecem fora dessa
superfície. Os dois modos de interface e o histórico carregado usam o mesmo
contrato. Detecte suporte com
`api.capabilities().surfaces?.includes('dice.result')`; essa adição não altera
`api.dice.roll` nem a versão do SDK.

```javascript
// main.js de um pacote de navegador ou sistema instalado
export default {
  start({ styles }) { styles.use('rolls.css'); },
  register({ register }) {
    register('dice.result', {
      mode: 'replace', // 'augment' adiciona conteúdo após o resultado nativo
      mount({ root, context, api }) {
        root.classList.add('example-roll');
        if (context.displayLabel) {
          const title = document.createElement('strong');
          title.textContent = context.displayLabel;
          root.append(title);
        }
        if (context.visibility !== 'public') {
          const badge = document.createElement('small');
          badge.textContent = api.i18n.t('GM roll');
          root.append(badge);
        }
        const rows = context.roll.batch ?? [context.roll];
        for (const row of rows) {
          const line = document.createElement('div');
          const formula = document.createElement('code');
          const total = document.createElement('strong');
          formula.textContent = row.expression ?? context.roll.expression;
          const value = row.result.value.value;
          total.textContent = typeof value === 'boolean'
            ? api.i18n.t(value ? 'Yes' : 'No') : String(value);
          line.append(formula, total);
          root.append(line);
        }
      },
    });
  },
  stop() {},
};
```

```css
/* rolls.css: os seletores do pacote ficam dentro da raiz que ele controla. */
.example-roll { display:grid; gap:var(--space-1); font-size:var(--text-base); }
.example-roll > div { display:flex; align-items:center; gap:var(--space-2); }
.example-roll code { flex:1; min-width:0; overflow-wrap:anywhere; }
.example-roll > div > strong { color:var(--accent-bright); font-size:var(--text-2xl); }
.example-roll small { color:var(--text-muted); font-size:var(--text-sm); }
```

O contexto imutável contém a identidade padrão da mesa/montagem e estes campos:

| Campo | Valor |
| --- | --- |
| `messageId` | ID da mensagem de chat como string |
| `sceneId` | ID da cena da mensagem, ou `null` para mensagens da campanha |
| `author` | `{id: string \| null, name: string}` |
| `visibility` | `public`, `gm` ou `whisper`, conforme enviado pelo servidor |
| `createdAt` | Timestamp Unix em milissegundos |
| `label` | Nome original da mensagem/rolagem escrito pelo usuário |
| `displayLabel` | Título exibido pelo host, com títulos de fórmula alinhados à expressão real |
| `roll` | Cópia imutável em profundidade da rolagem confirmada: `expression`, `result`, `batch` opcional e metadados existentes |

`roll.result.value.value` é o total calculado ou booleano. `result.rolls` contém
`sourceSpan`, `plan`, `facts` e `selection` de cada termo; use esses dados para
montar detalhes próprios, sem interpretar o texto exibido nem rolar novamente.
Cada entrada de `batch` tem seu próprio `result` e pode fornecer uma `expression`.
Os dados originais permanecem intactos. O contexto não inclui HTML do transporte
nem listas de destinatários. Somente mensagens já autorizadas e entregues ao
cliente geram essa superfície; ela não concede assinatura adicional, acesso novo
a histórico nem permissão de escrita.

Valem as regras existentes de substituição: um candidato é escolhido
automaticamente; o GM pode escolher entre candidatos concorrentes pelo campo
`replacements`, usando a chave `dice.result`. O renderizador recebe `signal` e
`onDispose`; libere listeners, observers e timers nesse ciclo. Remover uma
mensagem, recarregar o histórico, sair/perder acesso ou alterar o pacote ativo
descarta as montagens. Erros ou rejeições durante a montagem restauram o corpo
nativo. Como nas demais superfícies do SDK, pacotes executam JavaScript confiável
na página, sem sandbox; use `textContent` para valores escritos pelo usuário e o
Translator fornecido para textos da interface.

Integrações da página podem usar
`const unregister = gravewright.ui.register('dice.result', declaration)` e chamar
`unregister()` para remover seu renderizador. Se substituições da página e de
pacotes instalados coexistirem, o corpo nativo volta após a saída da última.
Pacotes instalados usam a fase
síncrona `register` mostrada acima para vincular a limpeza à ativação. Registros
feitos após a chegada das mensagens também montam os cartões existentes. Alterar
a apresentação não repete sons, modifica resultados salvos, envia rolagens nem
muda permissões de moderação.

## Arquivos, persistência e eventos

Use `assets.url(path)`, `assets.text(path)`, `assets.json(path)` ou `assets.bytes(path)` com caminhos relativos ao pacote. `styles.use(path)` instala CSS e retorna um callback de remoção, também chamado automaticamente no descarte. Esses helpers não oferecem acesso arbitrário à rede como parte do SDK suportado.

| Armazenamento | Escopo | Política de escrita |
| --- | --- | --- |
| `storage.local` | Origem do navegador + ID do módulo; sem separação por mesa/usuário | JSON local, 256 KiB por valor |
| `storage.user` | Módulo + mesa + usuário autenticado | JSON persistente do próprio usuário |
| `storage.table` | Módulo + mesa | Membros leem; mestre escreve |

Valores persistentes têm limite de 256 KiB e cada namespace persistente, 4 MiB. Chaves têm no máximo 240 caracteres. `get` retorna `{value, revision}` ou `null`; `list(prefix)` retorna pares chave/revisão. Crie com `expectedRevision: null`; atualize/exclua com a revisão exata retornada por `get` ou `set`:

```javascript
const previous = await storage.user.get("panel-settings");
const saved = await storage.user.set("panel-settings", { collapsed: true }, {
  expectedRevision: previous?.revision ?? null
});
await storage.user.delete("panel-settings", { expectedRevision: saved.revision });
```

Ao receber `conflict`, leia novamente e decida como combinar alterações. Os valores sobrevivem à desativação e atualização; versione e migre seu próprio JSON. Armazenamento local não é apropriado para dados privados em navegador compartilhado, pois o namespace do módulo é comum entre contas.

Prefira `api.events.on("actors.changed", handler)` e outros eventos de domínio para obter estados autorizados. O `events.on` antigo do bloco expõe `actor.created`, `actor.updated`, `actor.deleted` e `scene.viewport.changed`. A ponte atual infere eventos de ator comparando listas visíveis: estados iniciais/repetidos e mudanças de visibilidade podem parecer criação, atualização ou exclusão. São sinais para atualizar dados, não auditoria de mutações. Releia após reconectar e não dependa deles para executar efeitos exatamente uma vez. Cancele a assinatura com o retorno de `on` ou aguarde a limpeza da montagem.

## Verificação

Na raiz do repositório:

```sh
uv run --locked python manage.py test gravewright.modules gravewright.table.tests.test_frontend_api gravewright.table.tests.test_public_api
node --test tests/modules/*.test.mjs
uv run --locked python tests/e2e/frontend_api.py
uv run --locked python tests/e2e/table_modules.py
```

Os testes de navegador precisam das dependências de desenvolvimento e do navegador Playwright instalado; veja [testes](testing.md). Exercite ativação/desativação, falha de montagem, troca de cena, perda de participação, reconexão, revisões antigas de armazenamento e visões de mestre/jogador. Schemas e testes existentes são referências concretas; este checkout não inclui pacote SDK TypeScript nem verificador automático de compatibilidade entre versões principais.

### Pacotes de idioma para a instalação

O manifesto pode declarar `locales`, associando cada idioma a `{ "name": "Português (Brasil)", "path": "locales/pt-BR.json" }`. Cada catálogo é um objeto JSON de textos originais e traduções, preservando marcadores como `{name}`. O inglês pertence ao host e não pode ser sobrescrito; qualquer outro idioma, inclusive os que o host não conhece, vem do seu pacote sem mudança no host. Um pacote não pode combinar `system` e `locales`. Pacotes de idiomas não podem conter Python.

Pacotes de idioma aparecem em Módulos instalados e, como qualquer módulo, na lista Configurações → Extensões de cada mesa, onde o mestre os liga ou desliga para aquela mesa. Um idioma instalado já fica disponível nas páginas fora das mesas, onde cada pessoa escolhe o seu idioma; a página de uma mesa só o oferece enquanto a mesa o mantém ligado. Mesas novas começam com os pacotes de idioma instalados ligados; uma migração liga, em todas as mesas existentes, o pacote de idioma que antes estava ativo para a instalação inteira, então atualizar não muda o idioma de nenhuma mesa. Ligar ou desligar recarrega a página do mestre; as outras pessoas veem a mudança ao recarregar. Não existe chave para a instalação inteira: `POST /api/module-packages/activation` continua só para apps Django e responde `invalid_data` para pacotes de idioma. Ligar um idioma numa mesa verifica o arquivo assinado instalado, como qualquer módulo.

Cada usuário autenticado escolhe seu idioma nas preferências da conta, armazenado em `UserPreference.locale`. Um cookie assinado permite manter o idioma na tela de entrada; outra conta autenticada não herda a preferência desse cookie. Desligar um pacote de idioma numa mesa remove seus idiomas daquela mesa no próximo carregamento, sem desativá-los fora das mesas. Remover ou revogar o pacote retira seus idiomas dos locais onde os fornecia. O host volta ao inglês quando o idioma escolhido está indisponível. Recarregue páginas abertas após alterar a disponibilidade.

A tradução abrange dicionários da aplicação, textos literais dos templates e controles criados no navegador. Rótulos reativos são traduzidos antes do processamento pelo Datastar para evitar disputa entre observadores. Nomes, mensagens, conteúdo editável, PDFs e interfaces arbitrárias de terceiros não são traduzidos.

O app Django do [Translator](https://github.com/Gravewright/translator) extrai e mantém os catálogos e gera o ZIP portátil. Ele não precisa estar instalado no Django após a instalação pelo marketplace. Consulte a documentação desse pacote para seu fluxo de build e validação. O host controla o contrato de ativação de idiomas e os pontos de tradução em execução descritos aqui; versões do pacote e do VTT têm históricos separados.

Após alterar rótulos nativos, execute `python scripts/audit_translations.py --catalogs data/translator-source/gravewright_translator/catalogs` contra um checkout explícito dos fontes do Translator. O auditor verifica paridade dos catálogos, marcadores e chamadas literais `t(...)`, `.t(...)` do adaptador, `gwText`, `modalText`, `text` e `label`. Ele não inventaria toda expressão dinâmica ou template; confira também a interface renderizada. O painel de visibilidade traduz título com ícone, dicas dos modos, estado, rótulos de acessibilidade e título da janela destacada pelo mesmo adaptador do host, inclusive ao trocar o idioma com o painel aberto. As correções revisadas do host também fornecem os novos rótulos aos pacotes Translator já instalados, sem alterar seus arquivos assinados.

### Biblioteca de pacotes e instalação

A área interna possui bibliotecas separadas de **Sistemas** e **Módulos**, com visualização em grade/lista, busca e paginação. **Instalar sistema** ou **Instalar módulo** abre o catálogo configurado em uma janela filtrada por categoria. O sistema PDF integrado continua visível sem configuração remota. A biblioteca instalada não consulta o catálogo; os diagnósticos aparecem ao abrir a janela de instalação. Links antigos com `section=marketplace` levam à biblioteca de módulos.

Uma instalação mantém **uma versão por ID de pacote**, então cada biblioteca
mostra um cartão por pacote. Instalar outra versão de um pacote instalado, pelo
catálogo ou por um ZIP local, substitui a anterior exatamente como **Atualizar**:
as mesas que usavam a versão antiga passam para a nova, substituições de
interface e dados salvos do módulo são mantidos, a ativação dos pacotes de idioma
em cada mesa é preservada e os arquivos antigos são removidos após a gravação.
A resposta lista as versões substituídas em `replaced`. Um app Django ativo só
troca após a reinicialização supervisionada; por isso, a versão em execução
continua instalada até lá e a resposta informa `restartRequired`. O host recusa
uma versão mais antiga enquanto houver uma mais nova utilizável instalada
(`newer_installed`) e uma versão de outro tipo de pacote com o mesmo ID
(`package_type_changed`); remova o pacote instalado antes. Isso também recusa
substituir um pacote de idioma por um módulo comum de navegador, ou o inverso.
Um mesmo ID e versão continuam sem poder ser substituídos por outro conteúdo. Versões revogadas
continuam registradas para que seus arquivos não sejam instalados de novo. A
biblioteca mostra a versão não revogada mais nova ou a revogada mais nova quando
não resta uma utilizável. Na janela de instalação, uma versão mais nova do catálogo
para um pacote instalado aparece no cartão desse pacote como atualização.

Hosts anteriores ao 0.3.9 podiam deixar várias versões de um pacote instaladas. A
lista de Extensões da mesa também mostra uma linha por pacote: a versão que a
mesa usa ou a mais nova. **Atualizar** na versão mais nova substitui as mais
antigas, e **Remover** as retira junto; assim, uma versão anterior nunca volta.
Quando os pacotes de uma mesa mudam, as páginas abertas carregam a versão nova e
leem de novo seus compêndios, tipos de documento e regras, sem recarregar. O
mesmo vale para o sistema da mesa, cujo nome e versão em Configurações acompanham
a atualização. Os idiomas da interface são a exceção: mudam no próximo carregamento da página.

Os cartões instalados também mostram o que o pacote oferece: **Django ·
Servidor** para código confiável de servidor, **Compêndios** quando ele declara
`content.compendiums` e **Para** seguido do nome do sistema exigido por um
módulo de compêndio. Esses rótulos vêm do manifesto instalado e não alteram as
categorias do catálogo.

Novos registros assinados devem incluir `"type": "system"`, `"type": "module"` ou `"type": "django"`. Registros Django exigem tipo explícito e um bloco `django` no manifesto. O campo participa da assinatura e deve corresponder ao manifesto do ZIP: sistemas declaram `system`. Valores inválidos e divergências são rejeitados. Registros antigos sem tipo continuam válidos e são tratados como módulos antes da instalação; depois, o manifesto instalado determina a categoria. Publicadores de sistemas devem incluir o tipo assinado para que o pacote apareça corretamente antes de ser instalado.

Registros do catálogo aceitam `tags`: até 24 textos Unicode únicos, sem espaços nas extremidades, não vazios e com até 64 caracteres. As tags integram a assinatura e geram categorias na modal de instalação, separadas pelo tipo de pacote. Pacotes sem tags continuam aparecendo em Todos os pacotes.

Os rótulos das tags acompanham o idioma da interface selecionado pelo Translator.
O host traduz sua apresentação e reconhece aliases para as tags em português
já existentes no catálogo oficial, como `Tradução` e `Dados`. Esses aliases são
dados que mantêm pacotes publicados funcionando, não texto de interface. IDs de pacotes, valores
originais das tags, registros assinados e filtros de categoria mantêm suas
identidades originais. A busca aceita tags originais e traduzidas.
Tags desconhecidas sem tradução permanecem como fornecidas
pelo publicador. Essa integração do host funciona com o Translator 0.1.2 e não
exige alteração em seu pacote assinado nem no catálogo do Marketplace.

A modal recebe progresso real via NDJSON de `POST /api/marketplace/install`, solicitando `Accept: application/x-ndjson`. As etapas são `catalog`, `download` (bytes recebidos e total quando conhecido), `verify`, `complete` e `error`. A conclusão só é enviada após verificar e instalar o arquivo. Downloads sem tamanho informado exibem progresso indeterminado e contagem de bytes. O retorno JSON tradicional permanece disponível. Desconectar o navegador não desfaz uma instalação em andamento; atualize a biblioteca para conferir o resultado.

### Personalização opcional por usuário

Um módulo ativo pode exportar `customize(context)` junto aos métodos obrigatórios
do ciclo de vida. A lista de extensões mostra **Personalizar** imediatamente antes
de Desativar (ou sozinho para jogadores). O sistema ativo disponibiliza o mesmo
callback em **Configurações → Sistema → Personalizar**, somente para sua versão
exata ativa e não revogada. Isso não libera a troca do sistema selecionado.
O callback recebe os mesmos assets,
armazenamento e ciclo de vida de `start`; não ganha novas permissões. Use
`storage.user` para preferências pessoais e feche as modais e libere os recursos
em `onDispose`. O host fornece apenas o botão; o módulo mantém sua interface,
assets e validação. Módulos sem esse callback continuam funcionando normalmente.

### Apps Django instalados explicitamente

O marketplace também aceita registros assinados com `"type": "django"`. Eles
aparecem em **Módulos**, identificados como **Django · Server**. Também é possível
usar **Instalar de ZIP**. A instalação valida e extrai o pacote; o botão de
ativação executa o código confiável e reinicia o servidor. Esse fluxo exige o
runtime nativo gerenciado e `uv`, sem editar o `.env` manualmente.

Mantenha os campos habituais de identidade, SDK, descrição, autor e licença,
omita `entry`, `system` e `locales`, e acrescente:

```json
"django": {
  "apps": ["my_extension.apps.MyExtensionConfig"],
  "requirements": ["some-library==1.2.3"]
}
```

O ZIP deve conter `my_extension/__init__.py`, fontes Python, migrações, templates
e arquivos estáticos. `requirements` é opcional e aceita apenas `nome==versão`,
sem URLs, caminhos locais, extras ou opções do instalador. As dependências vêm
do índice Python configurado e não podem substituir versões fixadas pelo core.
Use nomes de importação e labels Django exclusivos. Um AppConfig pode declarar
`gravewright_urlconf`; o app deve verificar autenticação, CSRF e permissões.

A ativação prepara outro ambiente Python, valida o Django, salva banco e arquivos,
aplica migrações, coleta arquivos estáticos e reinicia. Em caso de falha, restaura
o ambiente, a seleção de módulos e os dados anteriores. Uma única operação de
servidor pode executar por vez. A seleção fica em
`MEDIA_ROOT/modules/server-apps.json` (ou na pasta de módulos configurada),
continua após atualizações do core e tem suas dependências reinstaladas nelas.
Desativar reinicia sem carregar o app; não desfaz migrações nem apaga seus dados.
Versões revogadas não podem ser ativadas; apps já em execução devem ser
desativados pelo proprietário. Fontes Python não são servidos pela rota de
arquivos de navegador nem oferecidos como módulos por mesa.

A configuração abaixo continua disponível para fontes gerenciados pelo operador:

O operador pode instalar um app Python confiável no ambiente do servidor e definir
`GRAVEWRIGHT_SERVER_APPS` com seu caminho de importação (separado por vírgulas para
vários apps). O AppConfig pode declarar `gravewright_urlconf` para registrar suas
rotas. Cada app deve verificar autenticação, CSRF e permissões nativas. O marketplace
de JavaScript não instala nem ativa código Python por esse mecanismo. Ao recriar o
ambiente Python, reinstale essas dependências gerenciadas separadamente.

As linhas de itens nativas fornecem o formato de arraste
`application/x-gravewright-item`, com `{id, tableId}`. Resolva o identificador pela
API autenticada antes de copiar o item para uma ficha; o conteúdo do arraste não
concede acesso ao documento.

Para apps mantidos em repositórios separados, configure
`GRAVEWRIGHT_SERVER_APP_PATHS` com as pastas raiz dos pacotes (`:` no Linux/macOS,
`;` no Windows). Caminhos relativos partem da raiz do VTT. Esses caminhos
explicitamente confiáveis continuam disponíveis após sincronizar o ambiente;
as dependências dos apps ainda precisam ser instaladas. Os pacotes permanecem
fora do repositório do VTT.

O checkout já traz uma pasta padrão para esses apps: `extensions/django`,
definida por `GRAVEWRIGHT_DJANGO_MODULES_ROOT`. Ela é acrescentada ao `sys.path`
quando existe, de modo que um pacote colocado diretamente nela só precisa do seu
caminho de importação em `GRAVEWRIGHT_SERVER_APPS`; entradas explícitas de
`GRAVEWRIGHT_SERVER_APP_PATHS` têm precedência sobre ela. Os fontes de módulos de
navegador têm a pasta padrão correspondente `extensions/api`
(`GRAVEWRIGHT_API_MODULES_ROOT`), que serve apenas para autoria e documentação —
os pacotes assinados instalados continuam em `MEDIA_ROOT/modules`. Uma pasta
configurada que não existe impede a inicialização; apagar as pastas padrão sem
configurá-las é suportado. O git ignora o conteúdo das duas pastas, para que as
extensões fiquem fora deste repositório.

[Porte ético de módulos](ethical-module-porting.md)

As substituições de `actor.sheet` e `token.sheet` controlam o **corpo inteiro da
janela**. A base fornece a barra de título, mover, destacar, minimizar, fechar,
permissões e identidade do documento. As abas de PDF, Token e Notas pertencem
apenas ao módulo integrado PDF System. Sistemas terceiros não carregam seu
controlador, seus modelos nem seus estilos. O módulo integrado registra sua
definição, implementação de ficha e validação de dados pelo AppConfig. Mesas PDF
existentes mantêm o identificador e os dados, sem conversão.

Pacotes de sistema assinados podem fornecer fichas por tipo de ator:

```js
register("actor.sheet", {
  mode: "replace",
  types: ["hero"],
  mount({ root, context, api, signal }) {
    // Desenhe a ficha inteira, incluindo as abas próprias do sistema.
    // context contém actorId, actorType, systemId e canEdit.
    // Leia com api.actors.sheet(...) e salve com api.actors.saveSheet(...).
  }
});
```

Sem `types`, a ficha atende todos os tipos. Listas de tipos sem sobreposição
permitem várias fichas na mesma superfície. Uma substituição escolhida na mesa
tem prioridade; depois, a ficha do sistema da campanha prevalece sobre outros
módulos. Tokens reutilizam a ficha de ator do sistema, com `tokenId` e `sceneId`
no contexto, salvo quando o pacote registra uma substituição `token.sheet`
compatível com o tipo.

Dados de atores e cópias independentes de tokens de sistemas terceiros mantêm
seu formato JSON próprio. A base verifica tamanho, segurança do JSON, acesso e
revisões sem inserir campos de PDF. As propriedades opcionais `token` e `bars`
continuam fornecendo informações visuais para a cena; sem elas, a cena usa
valores neutros sem modificar os dados armazenados.

Antes de fechar, a janela emite `gravewright:sheet-flush`. O módulo pode chamar
`event.detail.waitUntil(promise)` durante o evento para aguardar gravações. Uma
rejeição mantém a janela aberta e mostra o erro. Registre o evento em
`root.closest('.gw-window')`, usando o `signal` da montagem. Cada ficha controla
as gravações ao trocar suas próprias abas. O módulo PDF continua emitindo
`gravewright:sheet-flush` e `gravewright:sheet-refresh` nas trocas de suas abas.

Fichas de item também preservam a barra de título e emitem
`gravewright:sheet-flush` antes de fechar. Registre o evento em
`root.closest('.item-sheet')`; `event.detail.waitUntil(promise)` aguarda
gravações, inclusive ao pressionar ESC. Uma rejeição mantém o item aberto.
A perda de acesso fecha a janela imediatamente, sem aguardar novas escritas.

## Variantes de sistema para toda a mesa

Um sistema pode declarar `system.variants` para restringir toda a mesa a um
conjunto compatível de documentos e catálogos:

```json
"variants": {
  "storageKey": "rules",
  "selectionPath": "edition",
  "documentPath": "rulesEdition",
  "default": "classic",
  "values": ["classic", "revised"],
  "collections": {"compendiums/classic.json": "classic", "compendiums/revised.json": "revised"}
}
```

O mestre grava a seleção no armazenamento compartilhado já oferecido ao sistema,
com a revisão de compare-and-swap. O host valida o valor e atualiza as projeções
dependentes após o commit. Uma seleção ausente usa `default`; excluir a
configuração restaura esse padrão. Caminhos contêm até quatro chaves de objetos,
sem índices de arrays ou nomes de protótipos. Os caminhos das coleções devem
constar em `content.compendiums`, e todas as variantes devem pertencer a `values`.

Apenas documentos da variante ativa ficam visíveis ou aceitam ações. Marcadores
ausentes, nulos ou vazios são neutros. A troca preserva os documentos e volta a
exibi-los quando sua variante é selecionada. O filtro cobre metadados dos
catálogos, leituras individuais e em lote, importações, documentos existentes,
tokens e combate. Índices nativos oferecem `variant` opcional em pacotes e entradas;
índices personalizados oferecem o campo nas entradas explicitamente marcadas,
sem carregar os corpos. Coleções excluídas pela variante declarada são ignoradas
antes da leitura dos arquivos.

Um módulo de compêndio pode declarar `content.variant` junto de `requiresSystem`
para atribuir todo seu catálogo a uma variante suportada. Documentos importados
e respostas de leitura do catálogo preservam esse marcador, mesmo quando a
entrada original não o traz. Pacotes que usam esses campos exigem um host com
este contrato; hosts anteriores rejeitam os campos desconhecidos do manifesto.
O host não executa regras específicas do sistema, e trocar a seleção nunca
converte os dados dos documentos existentes.

<a id="compêndios-fornecidos-por-um-pacote-de-sistema"></a>

## Compêndios fornecidos por pacotes

Dois tipos de pacote de navegador podem declarar até 16 coleções JSON no
manifesto:

```json
"content": {"compendiums": ["compendiums/entities.json", "compendiums/gear.json"]}
```

- Um **pacote de sistema** fornece compêndios de atores, itens e magias dos
  próprios tipos de documento registrados, além de compêndios de diários.
- Um **módulo de compêndio** é um módulo comum (sem `system`, `django` ou
  `locales`) que declara `content`. Ele pode fornecer compêndios para um sistema
  exigido ou, sem essa exigência, compêndios de diários para qualquer mesa. O
  `entry` é opcional: um módulo sem ele não tem código de navegador e apenas
  fornece conteúdo. Um módulo também pode declarar `entry` para combinar
  compêndios com recursos de navegador.

Um módulo de compêndio para um sistema indica esse sistema em `requiresSystem`,
com uma faixa opcional de versões do pacote do sistema. A faixa usa as mesmas
comparações das faixas de SDK:

```json
{
  "id": "autor.bestiario",
  "name": "Bestiário",
  "version": "1.0.0",
  "sdk": { "requires": ">=1.0.0 <2.0.0", "tested": "1.0.0" },
  "description": "Criaturas para o sistema de exemplo.",
  "author": "Seu nome",
  "license": "CC-BY-4.0",
  "content": {
    "compendiums": ["compendiums/bestiario.json"],
    "requiresSystem": { "id": "autor.sistema-exemplo", "version": ">=1.2.0 <2.0.0" }
  }
}
```

Sem `requiresSystem`, um módulo de compêndio fornece apenas compêndios
`journal_pack` e fica disponível em mesas de qualquer sistema. Um pacote de
sistema não pode declarar `requiresSystem`, e pacotes de idioma e apps Django
não podem declarar `content`. Um sistema integrado não tem versão de pacote;
por isso, um módulo que exige um sistema integrado deve omitir `version`. Um
módulo de compêndio é instalado como módulo comum (`kind: "module"` na instalação
local, tipo `module` no registro assinado do catálogo) e seu cartão na
biblioteca mostra a etiqueta **Compêndios**.

O mestre ativa um módulo de compêndio na mesa como qualquer outro módulo. A
ativação rejeita com `system_required` um módulo que exige outro sistema, ou
cujo sistema exigido não está ativo em uma versão compatível. Ela também valida
cada entrada com os tipos de ator e item registrados pelo sistema ativo e
rejeita divergências com `incompatible_content`. A lista de módulos da mesa
explica o erro até que o mestre altere a seleção de novo. Um módulo que continua selecionado depois que a mesa troca a
versão do sistema mantém a seleção, mas seus compêndios somem até que o mestre
ative uma versão compatível; o log do servidor registra o motivo. Um pacote
indisponível não esconde os compêndios do sistema nem de outros módulos.

Hosts até a 0.3.8 recusam instalar um manifesto que declara `content` sem
`system` e aceitam apenas compêndios de atores, itens e magias de pacotes de
sistema.

Os caminhos devem ser relativos ao pacote e terminar em `.json`. Caminhos
absolutos, travessia de diretórios, URLs e links simbólicos para fora do pacote
aprovado são rejeitados. Cada coleção admite até 8 MiB, 64 compêndios e 20.000
entradas no total. Cada entrada admite 256 KiB; o JSON admite até 24 níveis de
aninhamento. O conteúdo é JSON declarativo, e o campo `data` pertence ao
provedor. O núcleo não executa expressões nem busca recursos externos a partir
desses campos:

```json
{
  "name": "Equipamentos de exemplo",
  "packs": [{
    "id": "equipamentos", "label": "Equipamentos", "type": "item_pack",
    "entries": [{
      "id": "kit-exploracao", "name": "Kit de exploração", "type": "gear",
      "systemId": "autor.sistema-exemplo",
      "data": {"revision": "original", "description": "Texto simples"}
    }]
  }]
}
```

Os tipos de compêndio aceitos são `actor_pack`, `item_pack`, `spell_pack` e
`journal_pack`. Toda entrada de ator, item ou magia deve usar o `systemId` do
fornecedor (o próprio pacote de sistema ou o sistema exigido pelo módulo) e um
tipo registrado em `system.actorTypes` ou `system.itemTypes`. Entradas de
diário não pertencem a nenhum sistema: omitem `systemId`, podem definir `type`
como `diary` (o padrão), `quest`, `quest_board` ou `roll_table` e guardam o
documento em `data`, no mesmo formato de um [diário nativo](journals.md). Uma
entrada `diary` pode, em vez disso, trazer texto simples em `content`, que vira
a primeira página na importação:

```json
{"id": "capitulos", "label": "Capítulos", "type": "journal_pack", "entries": [
  {"id": "prologo", "name": "Prólogo", "content": "A estrada termina num portão em ruínas."}
]}
```

IDs de compêndio são únicos na coleção; IDs de entrada são únicos no compêndio. IDs aceitam letras ASCII,
números, ponto, sublinhado, dois-pontos e hífen, até 120 caracteres, começando
com letra ou número. Nomes e rótulos admitem até 120 caracteres. Mantenha os IDs
e caminhos relativos estáveis nas atualizações para preservar permissões e
referências.

Uma coleção pode declarar `folder`, opcional: uma lista de uma a quatro pastas,
da mais externa para a mais interna, com até 120 caracteres cada. O painel nativo
de compêndios mostra os compêndios da coleção dentro dessas pastas, fechadas por
padrão; coleções com o mesmo caminho compartilham as pastas, e dentro de uma
pasta cada compêndio mostra apenas seu `label`. Buscas e filtros abrem as pastas
que têm resultados sem alterar as pastas que o membro mantém abertas. Um `folder`
inválido rejeita a instalação. A pasta é apenas apresentação: IDs de compêndios,
permissões de leitura, importações e as pastas de atores criadas na importação
não mudam. Os compêndios dessa coleção também trazem `folder`, `label` e
`folderIds` em `api.compendiums.state()`; cada item de `folderIds` é o ID opaco
da pasta correspondente. O mestre define o acesso de jogadores e transmissões
para uma pasta inteira pelo botão **⋯** dela ou pelo tipo de ownership
`compendium-folders`. Isso aplica as permissões a todos os compêndios abaixo da
pasta, incluindo subpastas, em uma operação com revisão; funções mantidas em
**Não alterar** conservam o acesso atual de cada compêndio. Hosts anteriores ao 0.3.8 ignoram o campo e listam os
compêndios sem pastas; assim, um pacote pode declará-lo sem exigir um host mais
novo:

```json
"folder": ["Sistema de exemplo", "Regras básicas"]
```

A instalação valida as declarações e os arquivos. A interface nativa mostra as
coleções de um sistema apenas nas mesas que usam a versão exata, ativa, fixada,
aprovada e não revogada desse sistema, e as coleções de um módulo de compêndio
apenas nas mesas em que sua versão exata está ativa. Cada leitura confere os
arquivos instalados com o ZIP aprovado; editar um arquivo não autoriza novo
conteúdo. A coleção não declara IDs de mesas: a base vincula o acesso
internamente. Por padrão, jogadores podem ler compêndios de itens e magias;
compêndios de atores e diários, que podem conter spoilers, ficam privados do
mestre até serem compartilhados. Transmissões não veem compêndios sem
concessão. As concessões de leitura e os padrões de papel existentes controlam
a visibilidade; importar documentos continua sendo uma ação do mestre.
Documentos importados são cópias: desativar ou remover o pacote os mantém na
campanha. A base trata `data`
como JSON opaco e conserva os campos do fornecedor, sem interpretar revisões
ou regras de jogo. Atualize a base para uma versão com suporte a
`content.compendiums` antes de instalar um pacote com essa declaração opcional.

Os JSON declarados como coleções não são servidos pelas URLs genéricas de
arquivos do pacote. Leia e importe suas entradas pela API de compêndios da
mesa, que verifica os pacotes ativos e as permissões de leitura atuais.

Um pacote instalado a partir de um ZIP local fica nessa instalação. Instalá-lo
não autoriza distribuir seu conteúdo; consulte o
[porte ético de módulos](ethical-module-porting.md) antes de publicar um
compêndio feito a partir de um livro ou de outra fonte de terceiros.

Use `api.compendiums.state()` para obter os IDs de compêndios e entradas
visíveis. `api.compendiums.read({packId, id})` continua retornando uma entrada;
`api.compendiums.read({packId, ids: [id1, id2]})` retorna `{entries: [...]}` com
os mesmos documentos, na ordem pedida. O lote aceita de 1 a 100 IDs únicos;
não combine `id` com `ids`. IDs inválidos ou duplicados geram `invalid_data`;
uma entrada ausente falha o lote inteiro com `not_found`, sem resposta parcial.
Compêndios nativos conservam seus documentos completos; compêndios criados
na mesa conservam o envelope individual com `kind`, `data` e `version`.

Cada leitura revalida a associação à mesa, as permissões e, para coleções
instaladas, a versão ativa e sua integridade. Leitura não cria recibos de
mutação nem publica `compendiums.changed`; reutilizar um ID de requisição não
conserva acesso após revogação. Um papel somente de leitura pode ler quando
possui uma concessão válida, mas continua sem permissão para importar.

O índice inicial contém apenas metadados dos compêndios e os campos `id`,
`name`, `kind`, `type` e `version` de cada entrada. Ele não inclui o corpo dos
documentos nem arquivos de transferência. `type` é o tipo registrado pelo
fornecedor, sem categoria de regras definida pela base; `spell_pack` é um tipo
de compêndio mantido por compatibilidade que encaminha documentos de item,
sem acrescentar regras de magia. Documentos completos são carregados por
leituras individuais ou em lote autorizadas. Coleções instaladas usam o mesmo
cache limitado e verificado para qualquer fornecedor ou tipo de documento.
Permissões, seleção de pacote e revogação são verificadas a cada requisição e
nunca ficam no cache do conteúdo. Importações legadas de atores sem tipo usam
o padrão declarado pelo sistema, como a criação de atores, sem um tipo fixo
definido pela base.

## Modais de módulos

Use `api.ui.openModal(element, {nested = true, canClose = () => true})` para
janelas de módulos. O método monta o componente de modal compartilhado do
Gravewright de forma síncrona e retorna o mesmo elemento, com os métodos
`close()`, `suspend()` e `resume()`. Passe um `section`, `div` ou `form` criado
no documento do host. Elementos HTML nativos `dialog` e elementos de outro
documento são rejeitados. A base adiciona `table-modal-window`, mantém o foco
na modal, desativa o fundo, restaura o foco ao fechar e trata Escape. O módulo
fornece conteúdo, nome acessível, traduções e botão de fechar; a modal não ganha
uma barra de título móvel automaticamente.

```js
mount({root, api, signal}) {
  const doc = root.ownerDocument;
  const panel = doc.createElement('section');
  panel.setAttribute('aria-label', 'Detalhes'); // Use sua tradução.
  const close = doc.createElement('button');
  close.type = 'button';
  close.textContent = 'Fechar'; // Use sua tradução.
  panel.append(close);
  const modal = api.ui.openModal(panel);
  close.addEventListener('click', () => modal.close(), {signal});
}
```

`nested: true` preserva a modal anterior abaixo da nova; fechar a filha restaura
a anterior. Use `nested: false` para solicitar o fechamento da modal anterior.
`canClose` é uma verificação síncrona para Escape; chamadas explícitas a
`close()` continuam sob controle do módulo. `close()` emite
`gravewright:sheet-flush`: registre o evento no elemento retornado e chame
`event.detail.waitUntil(promise)` durante o evento para aguardar gravações
pendentes. Uma rejeição mantém a modal aberta. `suspend()` oculta a modal
temporariamente para interações como escolher um ponto no mapa; `resume()`
restaura sua exibição.

A API pertence ao ciclo de vida da ativação ou superfície. O descarte força
o fechamento da modal, mesmo com uma gravação pendente, e libera o foco e o
estado do fundo. O fechamento normal libera a limpeza do ciclo de vida
imediatamente. Abrir após o descarte gera `stale_context`; abrir um elemento
já montado gera `conflict`. O helper está disponível em `start`, `customize`,
registro e callbacks de superfícies. `api.ui.register` conserva seu
comportamento restrito à fase de registro.

## Módulos de imagens para o Map Builder

Módulos de imagens são pacotes comuns com manifesto, catálogos JSON e imagens
locais PNG/JPEG/WebP. Não precisam de `entry` nem JavaScript; uma entrada opcional
pode fornecer recursos adicionais. Instale o ZIP em **Módulos → Instalar de ZIP**,
ative a versão na campanha e abra **Map Builder → Instalar pacotes de módulos**.
O recurso começa na 0.4.1; versões anteriores rejeitam o novo campo do manifesto.

`manifest.json` mínimo (use a licença real das suas imagens):

```json
{
  "id": "example.overhead-art",
  "name": "Overhead Art",
  "version": "1.0.0",
  "sdk": {"requires": ">=1.0.0 <2.0.0", "tested": "1.0.0"},
  "description": "Top-down textures and objects for Map Builder",
  "author": "Your name",
  "license": "CC0-1.0",
  "mapBuilder": {"packs": ["packs/garden.json"]}
}
```

`packs/garden.json`, com caminhos relativos à raiz do pacote:

```json
{
  "id": "garden",
  "name": "Garden",
  "author": "Your name",
  "license": "CC0-1.0",
  "perspective": "top-down",
  "assets": [
    {"id": "grass", "name": "Grass", "file": "art/grass.png", "role": "floor", "collection": "Garden"},
    {"id": "tree", "name": "Tree", "file": "art/tree.png", "role": "decoration", "collection": "Garden", "family": "Trees"}
  ]
}
```

Inclua `art/grass.png`, `art/tree.png` e o texto da licença no ZIP, junto de
`manifest.json` e `packs/garden.json`. `source` e `licenseUrl` são links HTTP(S)
opcionais de créditos no catálogo. As categorias são `floor` (chão), `wall`
(parede), `door` (porta) e `decoration` (objeto). Coleção e família aceitam até
80 caracteres; cada família contém uma única categoria. As imagens devem ter
vista diretamente de cima, declarada por `perspective: "top-down"`; esse campo
não converte a perspectiva da imagem.

Cada pacote aceita até 16 catálogos, com 1–512 imagens cada. Os limites são 1 MiB
por JSON, 16 MiB/16 milhões de pixels por imagem estática e 256 milhões de pixels
decodificados por catálogo, além dos limites normais do ZIP. `mapBuilder` não pode
ser combinado com `system`, `content`, `locales` ou `django`. O servidor valida
caminhos, formatos decodificados, integridade e ativação na campanha; não aceita
URLs remotas de imagens nem catálogos executáveis.

O mestre importa cópias para a biblioteca da campanha, com créditos e categorias.
Repetir a importação não duplica imagens. Desativar ou remover o módulo não apaga
as cópias em uso. Classificar no projeto é uma edição separada, com revisão;
importar não altera a cena. O instalador integrado adiciona as classificações em
uma única etapa de desfazer.

Um módulo com código usa o `api` recebido do host:

```js
const {packs} = await api.mapBuilder.assetPacks();
const pack = packs.find(pack => pack.moduleId === 'example.overhead-art');
const requestId = crypto.randomUUID(); // Reuse only when retrying this import.
const imported = await api.mapBuilder.importAssetPack(
  {moduleId: pack.moduleId, packId: pack.id}, {requestId}
);
const {project} = await api.mapBuilder.read({projectId});
const known = new Set(project.document.assets.map(asset => asset.assetId));
project.document.assets.push(...imported.classifications.filter(asset => !known.has(asset.assetId)));
await api.mapBuilder.save({
  projectId, expectedVersion: project.version,
  folderId: project.folderId, document: project.document
});
```

Em Python: `api.map_builder.asset_packs(campaign_id, user_id)` e
`api.map_builder.import_asset_pack(campaign_id, user_id, module_id, pack_id,
request_id=uuid)`. As duas chamadas exigem mestre da campanha; chamadas de módulos
montados também mantêm a validação de ativação. Leia o projeto antes de salvar e,
em conflito de revisão, atualize os dados em vez de substituir a versão esperada.
