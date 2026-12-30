# Pacotes: formato, instalação e operação

[Índice da documentação](../README.pt-BR.md) · [English](../en/modules.md) · [API de módulos](module-api.md) · [Métodos de dados](api.md)

Um pacote é um arquivo ZIP com um `manifest.json` e os arquivos que ele declara. O proprietário o instala, e o mestre
liga ou desliga cada um em sua mesa. O código de um pacote roda no navegador, com a [API de módulos](module-api.md). Um
pacote com código Python ou Django é recusado.

| Pacote | O que o manifesto declara |
| --- | --- |
| Módulo | `entry`, o JavaScript que recebe a API |
| [Sistema](#sistemas) | `system`, com os tipos de ficha e as regras declaradas, e normalmente `entry` |
| [Compêndios](#compêndios) | `content`, com atores, itens, magias ou diários prontos |
| [Arquivos privados](#arquivos-privados) | `privateFiles`, que só quem participa de uma mesa com o módulo ligado recebe |
| [Imagens do Map Builder](#imagens-para-o-map-builder) | `mapBuilder`, com texturas e objetos |
| [Idiomas](#idiomas) | `locales`, com a interface traduzida |

A licença de módulos de terceiros está na [política de licenciamento](../../LICENSING.pt-BR.md). O manifesto registra a
licença escolhida pelo autor, e a instalação não a altera.

## Pacote mínimo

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
  "sdk": { "requires": ">=1.0.0 <1.1.0", "tested": "1.0.0" },
  "entry": "main.js",
  "description": "Shows the number of actors visible to the current user.",
  "author": "Your name",
  "license": "GPL-3.0-only"
}
```

Escolha sua licença real e inclua seu texto em `LICENSE.txt`. A licença da extensão não precisa corresponder ao valor ilustrativo acima; consulte a política de licenciamento. O schema rejeita campos desconhecidos e exige todos os campos mostrados; um [módulo de compêndio](#compêndios), [de imagens](#imagens-para-o-map-builder) ou [de idioma](#idiomas) pode omitir `entry`. IDs precisam de pelo menos um ponto ou hífen, começar com letra minúscula e usar letras minúsculas/dígitos em seus componentes. Versões possuem três números, sem sufixos de pré-lançamento/build. Intervalos do SDK aceitam comparações separadas por espaços, como `>=1.0.0 <2.0.0`; não aceitam `^`, `~`, curingas ou `||`.

`main.js`:

```javascript
export default {
  setup(api) {
    const style = api.styles.load('styles.css');
    api.actors.addSection(root => {
      const label = document.createElement('p');
      root.append(label);
      const watch = api.actors.onChange(({ actors }) => {
        label.textContent = api.t('Visible actors: {count}', { count: actors.length });
      });
      return () => watch.remove();
    }, { for: 'everyone' }).style(style);
  },
};
```

`styles.css`:

```css
p {
  margin: var(--space-2);
  font-weight: 600;
}
```

A [API de módulos](module-api.md) descreve cada comando, e os [métodos de dados](api.md) cada leitura e escrita.

Crie o ZIP com os arquivos na raiz, sem uma pasta extra envolvendo o pacote:

```sh
cd example.actor-counter
python -m zipfile -c ../actor-counter-1.0.0.zip manifest.json main.js styles.css LICENSE.txt
```

Para testar, o proprietário instala o arquivo em **Módulos → Instalar de ZIP**, e o mestre o liga em **Configurações →
Extensões** da mesa. Para mudar o código, aumente a `version`, gere outro ZIP e instale de novo: a versão nova substitui a
anterior. Para publicar em um catálogo, [assine o arquivo](#catálogo-assinado-e-ativação).

## Versão da API

A API de módulos tem um número só, o `version` de
[contracts/frontend.json](../../gravewright/modules/contracts/frontend.json), hoje **1.0.0**. Declare
`"requires": ">=1.0.0 <1.1.0"`: o VTT recusa instalar um pacote cuja faixa não aceita a versão dele.

O código de um pacote publicado para o VTT 0.5.2 ou anterior precisa ser reescrito;
[Atualizar um pacote antigo](module-upgrade.md) traz o que muda. Os dados, compêndios, imagens e traduções dele continuam
valendo.

A SDK **1.0** é serializada como `1.0.0`. Sua implementação atual inclui eventos
persistentes, workflows e operações atômicas; veja a [API de módulos](module-api.md#execução-persistente).
Uma faixa como `>=1.0.0 <1.1.0` aceita esta versão da SDK. Os autores ainda precisam
testar os métodos e limites usados pelos pacotes. O host não reescreve manifestos
instalados, e uma indicação de versão não disponibiliza capacidades propostas.

## Confiança e limites da instalação

O código de um módulo roda como módulo ES na página da aplicação, sem iframe, Shadow DOM nem isolamento. Ele alcança a
página inteira e a sessão de quem a abriu. A assinatura prova quem publicou e que os bytes não mudaram; não prova que o
código é seguro. Configure só as chaves de publicadores cujo código você aceita executar.

O servidor confere, em cada chamada, a participação na campanha, as permissões do documento e se o módulo está ligado na
mesa. Nenhum pacote executa Python ou SQL no servidor.

## Sistemas

As regras, fichas, automações, itens e traduções de um jogo ficam juntas em um único pacote. O VTT confere os dados
declarados, as permissões e o armazenamento, e não interpreta regras de jogo nenhum. O que o manifesto não cobre, o pacote
faz no navegador com a [API de módulos](module-api.md).

Um pacote fornece um sistema de campanha quando o manifesto declara `system`:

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
usado se a configuração de uma cena desativar a fórmula. O manifesto não executa
código.

Opcionalmente, declare como a viagem pelos mapas começa:

```json
"travel": { "pace": 6, "turns": 3, "costs": { "woods": 2, "mountains": 3, "water": 0 } }
```

Esse objeto também pertence a `system`. Veja [regras de viagem](#regras-de-viagem).

`system.trade` diz onde as fichas guardam dinheiro e itens. Veja [regras de
comércio](#regras-de-comércio).

O ID e o título do sistema vêm de `id` e `name` do pacote. Cada pacote declara um sistema e não pode substituir uma identidade registrada por um provedor embutido. Declare pelo menos um tipo de ator; tipos de itens são opcionais. Os IDs dos tipos devem ser únicos em cada lista, começar com letra minúscula e conter apenas letras minúsculas, dígitos, sublinhados ou hífens (máximo de 80 caracteres). Cada lista aceita até 64 entradas, com rótulos de 1–120 caracteres.

Os descritores de tipo aceitam `labelKey` (chave de tradução de até 120 caracteres)
e `icon` (nome de ícone de até 80 caracteres). Os diretórios de atores e itens consultam
`labelKey` no catálogo registrado pelo próprio pacote com `api.i18n.register`;
na ausência da tradução, usam `label`. Os ícones disponíveis para itens incluem `Backpack`,
`Sword`, `ShieldCheck`, `Scroll`, `Sparkle` e `User`; um nome indisponível usa o
ícone padrão. Por exemplo, `{"id":"component","label":"Component",
"labelKey":"types.component","icon":"Backpack"}`. O core não mantém tabelas
de nomes ou ícones por tipo de jogo. Consumidores de `i18n.onChange` também são
atualizados quando o catálogo de seu namespace é registrado ou removido.

Após a instalação assinada, o sistema aparece em Systems, `/api/rulesets` e no formulário de campanha. O catálogo usa a versão instalada compatível e não revogada mais recente de cada pacote, comparando os números da versão. Módulos comuns sem `system` continuam disponíveis em Installed modules. Campanhas existentes podem manter um sistema indisponível ao editar seus detalhes, mas ele não pode ser escolhido para uma nova campanha.

Salvar uma mesa com um sistema instalado seleciona seus tipos e ativa seu pacote de interface. A versão exata já ativa é preservada; trocar o sistema remove o pacote anterior e mantém os demais módulos e preferências de interface. A mesa usa os tipos da versão exata ativada, ou da versão instalada mais recente quando nenhuma está ativada. Os dados dos atores mantêm a estrutura nativa existente; dados específicos do módulo usam as APIs de documentos e armazenamento de módulos. Instalar outra versão substitui a versão instalada e passa para ela as mesas que usavam a anterior; veja a [biblioteca](#biblioteca-e-instalação). A lista Configurações → Extensões da mesa mostra todos os sistemas instalados em Sistema da mesa; o mestre pode trocar a mesa para outro ali (`POST /api/tables/<id>/modules/system` com `{"system": "<id>"}`), com o mesmo efeito de mudar o sistema no formulário da campanha, depois de um clique de confirmação, e a página recarrega com o sistema novo.

### Fichas do sistema

Um sistema desenha a janela inteira da ficha de cada tipo que declara. O VTT fornece só a barra de título, os controles da
janela, as permissões e a identidade do documento. As abas de PDF, Token e Notas são do PDF System e não aparecem em
outros sistemas.

```js
api.sheet.replace('hero', (root, sheet) => {
  // Desenhe a ficha inteira, incluindo as abas próprias do sistema.
  // sheet.data, sheet.save({...}) e sheet.onChange(...) são o documento dela.
  // sheet.kind diz se é ator, token ou item; sheet.canEdit, quem pode escrever.
});
```

Sem um tipo, a substituição vale para todas as fichas. A escolha do mestre para a mesa tem
prioridade; depois, o sistema da campanha prevalece sobre outros módulos. Um token usa a ficha do
tipo do ator dele e salva na própria cópia quando é independente.

Dados de atores e cópias independentes de tokens de sistemas terceiros mantêm
seu formato JSON próprio. A base verifica tamanho, segurança do JSON, acesso e
revisões sem inserir campos de PDF. As propriedades opcionais `token` e `bars`
continuam fornecendo informações visuais para a cena; sem elas, a cena usa
valores neutros sem modificar os dados armazenados.

`sheet.beforeClose(fn)` roda antes de a janela fechar, inclusive com ESC: uma promessa é aguardada, e uma rejeição mantém a
janela aberta e mostra o erro. A perda de acesso fecha a janela na hora, sem aguardar escritas.

As linhas de itens da mesa podem ser arrastadas para uma ficha: o arraste traz
`application/x-gravewright-item` com `{id, tableId}`. Leia o item com `api.items.get(id)` antes de copiá-lo; o conteúdo do
arraste não dá acesso a ele.

### Regras de viagem

O host cuida do mapa, da rota, da data e do registro. O que um sistema acrescenta tem duas
partes, ambas opcionais.

**Valores no manifesto.** `system.travel` aceita:

| Campo | Significado |
| --- | --- |
| `pace` | Movimento por turno de viagem, de 0,1 a 1.000, para os mapas em que a viagem é ligada pela primeira vez |
| `turns` | Turnos de viagem em um dia, de 1 a 24, enquanto a campanha ainda não tem data |
| `costs` | Movimento gasto em uma célula de cada tipo de terreno, de 0,1 a 100; `0` não pode ser atravessado |

Os tipos são `water`, `beach`, `plains`, `woods`, `desert`, `swamp`, `hills`, `mountains` e
`snow`. Um tipo sem custo gasta um. O custo que o mestre dá a um terreno ou a uma região
sempre vence, e ficam os valores do mapa ou da campanha que já os têm.

**Controles e automação.** `api.travel` é a janela **Viagem**: `addSection` desenha abaixo da data
e `onChange` avisa o que mudou na jornada. Testes de navegação, coleta e provisões ficam ali:

```javascript
setup(api) {
  if (api.me.role !== 'gm') return;
  const KEY = 'publisher.wilds:rations';
  api.travel.onChange(async state => {
    if (!state.enabled) return;
    for (const entry of state.log) {
      if (entry.notes.some(note => note.key === KEY)) continue;
      const spent = Math.ceil(entry.days);
      try {
        await api.travel.update({op: 'note', entryId: entry.id, key: KEY, text: `-${spent}`, shown: true});
        await spendRations(api, spent);
      } catch (error) { if (error.code !== 'conflict') throw error; }
    }
  });
}
```

- **Leitura.** `api.travel.read()` devolve a viagem com o que o membro conhece, e
  `api.travel.onChange(fn)` roda com ela agora e a cada mudança.
- **Ação.** `api.travel.update({op, ...})` executa as operações da ferramenta. O servidor
  confere as permissões: um jogador só pode propor uma rota e retirá-la.
- **Notas.** `note` escreve em uma entrada do registro o que uma regra fez, como `{entryId,
  key, text, shown}`. Jogadores só recebem as notas com `shown: true`. Uma chave é escrita uma
  vez por entrada, e a segunda tentativa falha com `conflict`; assim, duas páginas abertas do
  mestre não aplicam a mesma regra duas vezes. Um `text` vazio guarda só a chave. Comece as
  chaves pelo ID do pacote. Uma entrada guarda 8 notas de até 500 caracteres.

### Regras de comércio

Um [mercador](merchants.md) funciona sem elas, e a mesa ajusta as fichas à mão.
`system.trade` diz ao servidor onde as fichas guardam dinheiro e itens, e assim uma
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
própria interface; veja os [métodos](api.md#mercadores-e-baús).

### Variantes de sistema para toda a mesa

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

O mestre grava a seleção em `api.storage.table`, na chave `storageKey`, com a
revisão que leu. O host valida o valor e atualiza as projeções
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

## Compêndios

Dois tipos de pacote podem declarar até 16 coleções JSON no
manifesto:

```json
"content": {"compendiums": ["compendiums/entities.json", "compendiums/gear.json"]}
```

- Um **pacote de sistema** fornece compêndios de atores, itens e magias dos
  próprios tipos de documento registrados, além de compêndios de diários.
- Um **módulo de compêndio** é um módulo comum (sem `system` ou
  `locales`) que declara `content`. Ele pode fornecer compêndios para um sistema
  exigido ou, sem essa exigência, compêndios de diários para qualquer mesa. O
  `entry` é opcional: um módulo sem ele não tem código e apenas
  fornece conteúdo. Um módulo também pode declarar `entry` para combinar
  compêndios com código.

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
sistema não pode declarar `requiresSystem`, e pacotes de idioma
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

## Arquivos privados

Os arquivos de um pacote têm um endereço que qualquer conta da instalação consegue abrir. Até 256
deles, de qualquer tipo aceito, podem ser listados em `privateFiles`:

```json
"content": {"compendiums": ["compendiums/lore.json"]},
"privateFiles": [
  {"path": "art/castle.webp"},
  {"path": "books/bestiary.pdf", "pack": {"compendium": "compendiums/lore.json", "id": "creatures"}}
]
```

Só quem participa de uma mesa com o módulo ligado recebe um arquivo desses, por
[`api.assets.private`](module-api.md#arquivos-privados). Com `pack`, que indica um dos compêndios
declarados e um dos pacotes dele, o arquivo segue esse pacote, incluindo a permissão dada pelo
mestre e a edição da mesa. A entrada, o manifesto e os compêndios não podem ser listados. A
instalação falha quando um arquivo listado falta.

## Imagens para o Map Builder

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
ser combinado com `system`, `content` ou `locales`. O servidor valida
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

As duas chamadas exigem o mestre. Leia o projeto antes de salvar e, em um `conflict`, leia de novo em vez de trocar a versão
esperada.

## Idiomas

O manifesto pode declarar `locales`, associando cada idioma a `{ "name": "Português (Brasil)", "path": "locales/pt-BR.json" }`. Cada catálogo é um objeto JSON de textos originais e traduções, preservando marcadores como `{name}`. O inglês pertence ao host e não pode ser sobrescrito; qualquer outro idioma, inclusive os que o host não conhece, vem do seu pacote sem mudança no host. Um pacote não pode combinar `system` e `locales`.

Pacotes de idioma aparecem em Módulos instalados e, como qualquer módulo, na lista Configurações → Extensões de cada mesa, onde o mestre os liga ou desliga para aquela mesa. Um idioma instalado já fica disponível nas páginas fora das mesas, onde cada pessoa escolhe o seu idioma; a página de uma mesa só o oferece enquanto a mesa o mantém ligado. Mesas novas começam com os pacotes de idioma instalados ligados; uma migração liga, em todas as mesas existentes, o pacote de idioma que antes estava ativo para a instalação inteira, então atualizar não muda o idioma de nenhuma mesa. Ligar ou desligar recarrega a página do mestre; as outras pessoas veem a mudança ao recarregar. Não existe chave para a instalação inteira. Ligar um idioma numa mesa verifica o arquivo assinado instalado, como qualquer módulo.

Cada usuário autenticado escolhe seu idioma nas preferências da conta, armazenado em `UserPreference.locale`. Um cookie assinado permite manter o idioma na tela de entrada; outra conta autenticada não herda a preferência desse cookie. Desligar um pacote de idioma numa mesa remove seus idiomas daquela mesa no próximo carregamento, sem desativá-los fora das mesas. Remover ou revogar o pacote retira seus idiomas dos locais onde os fornecia. O host volta ao inglês quando o idioma escolhido está indisponível. Recarregue páginas abertas após alterar a disponibilidade.

A tradução abrange dicionários da aplicação, textos literais dos templates e controles criados no navegador. Rótulos reativos são traduzidos antes do processamento pelo Datastar para evitar disputa entre observadores. Nomes, mensagens, conteúdo editável, PDFs e interfaces arbitrárias de terceiros não são traduzidos.

O [Translator](https://github.com/Gravewright/translator) mantém os catálogos oficiais e gera o ZIP deles; a documentação do repositório descreve esse fluxo. As versões do pacote e do VTT são independentes.

Após alterar rótulos nativos, execute `python scripts/audit_translations.py --catalogs data/translator-source/gravewright_translator/catalogs` contra um checkout explícito dos fontes do Translator. O auditor verifica paridade dos catálogos, marcadores e chamadas literais `t(...)`, `.t(...)` do adaptador, `gwText`, `modalText`, `text` e `label`. Ele não inventaria toda expressão dinâmica ou template; confira também a interface renderizada. O painel de visibilidade traduz título com ícone, dicas dos modos, estado, rótulos de acessibilidade e título da janela destacada pelo mesmo adaptador do host, inclusive ao trocar o idioma com o painel aberto. As correções revisadas do host também fornecem os novos rótulos aos pacotes Translator já instalados, sem alterar seus arquivos assinados.

## Catálogo assinado e ativação

Módulos instalados são carregados de `/api/module-packages` independentemente do catálogo remoto e de sua configuração. Atualizar o marketplace descarta os resultados remotos anteriores antes de carregar o catálogo atual e consulta novamente os pacotes instalados após revogações assinadas ou instalação.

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

A ativação recebe `{modules, replacements, expectedRevision}`. `modules` relaciona IDs a versões exatas, `replacements` relaciona [áreas](module-api.md#áreas), como `sheet` ou `chat`, a IDs, e `expectedRevision` deve corresponder ao último `moduleSetRevision` lido (`"0"` inicialmente). Uma revisão antiga resulta em `conflict`. Alterações geram nova revisão e notificam a mesa. Clientes também consultam periodicamente e reconciliam ao reconectar.

Um registro assinado com `status: "revoked"` revoga uma versão instalada quando o catálogo é consultado, remove suas ativações e preferências de substituição e altera as revisões afetadas. A revogação depende dessa consulta; não é um push permanente do publicador. Voltar a uma versão anterior exige remover a mais nova e instalar a anterior, sem reverter os dados persistidos do módulo.

## Biblioteca e instalação

A área interna possui bibliotecas separadas de **Sistemas** e **Módulos**, com visualização em grade/lista, busca e paginação. **Instalar sistema** ou **Instalar módulo** abre o catálogo configurado em uma janela filtrada por categoria. O sistema PDF integrado continua visível sem configuração remota. A biblioteca instalada não consulta o catálogo; os diagnósticos aparecem ao abrir a janela de instalação. Links antigos com `section=marketplace` levam à biblioteca de módulos.

Uma instalação mantém **uma versão por ID de pacote**, então cada biblioteca
mostra um cartão por pacote. Instalar outra versão de um pacote instalado, pelo
catálogo ou por um ZIP local, substitui a anterior exatamente como **Atualizar**:
as mesas que usavam a versão antiga passam para a nova, substituições de
interface e dados salvos do módulo são mantidos, a ativação dos pacotes de idioma
em cada mesa é preservada e os arquivos antigos são removidos após a gravação.
A resposta lista as versões substituídas em `replaced`. O host recusa
uma versão mais antiga enquanto houver uma mais nova utilizável instalada
(`newer_installed`) e uma versão de outro tipo de pacote com o mesmo ID
(`package_type_changed`); remova o pacote instalado antes. Isso também recusa
substituir um pacote de idioma por um módulo comum, ou o inverso.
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

Os cartões instalados também mostram o que o pacote oferece: **Compêndios** quando ele declara
`content.compendiums` e **Para** seguido do nome do sistema exigido por um
módulo de compêndio. Esses rótulos vêm do manifesto instalado e não alteram as
categorias do catálogo.

Novos registros assinados devem incluir `"type": "system"` ou `"type": "module"`. O campo participa da assinatura e deve corresponder ao manifesto do ZIP: sistemas declaram `system`. Valores inválidos e divergências são rejeitados. Registros antigos sem tipo continuam válidos e são tratados como módulos antes da instalação; depois, o manifesto instalado determina a categoria. Publicadores de sistemas devem incluir o tipo assinado para que o pacote apareça corretamente antes de ser instalado.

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

Pacotes Django não são aceitos: a instalação responde `django_module`, e o catálogo deixa de fora os registros desse tipo. Um que
tenha ficado de um VTT até o 0.5.2 não é mais carregado, aparece na biblioteca como **Not accepted** e pode ser removido. As
tabelas que ele criou no banco e os arquivos em `extensions/django` não são apagados.

## Onde fica o código

| Arquivo | Responsabilidade |
| --- | --- |
| [`packages.py`](../../gravewright/modules/packages.py) | Assinaturas, validação ZIP, instalação imutável, revisões e armazenamento JSON |
| [`models.py`](../../gravewright/modules/models.py) | Versões instaladas, ativação por mesa, valores guardados e dados ao vivo |
| [`views.py`](../../gravewright/modules/views.py) | Rotas de proprietário/mestre, downloads, arquivos e armazenamento |
| [`frontend.py`](../../gravewright/modules/frontend.py) | Chamadas de dados de um módulo, conferidas e encaminhadas ao domínio |
| [`live.py`](../../gravewright/modules/live.py), [`cards.py`](../../gravewright/modules/cards.py) | Dados ao vivo e o público deles; cartões do chat |
| [`database.py`](../../gravewright/modules/database.py) | Coleções declaradas: formato, leitores, consultas e limites |
| [`private_files.py`](../../gravewright/modules/private_files.py) | Arquivos privados de um pacote e quem lê cada um |
| [`module-runtime.js`](../../gravewright/modules/static/gravewright_modules/module-runtime.js) | Importação, `setup(api)`, situação e fim de cada módulo |
| [`module-api.js`](../../gravewright/modules/static/gravewright_modules/module-api.js) | A `api` que um módulo recebe |
| [`areas.js`](../../gravewright/modules/static/gravewright_modules/areas.js) | Botões, menus, seções, abas e substituições em cada parte da mesa |
| [`renderer.js`](../../gravewright/modules/static/gravewright_modules/renderer.js) | O que os módulos desenham no mapa: verificações, limites, objetos presos e animações |
| [`browser-bridge.js`](../../gravewright/modules/static/gravewright_modules/browser-bridge.js) | Requisições de um módulo: domínios, armazenamento, banco de dados, dados ao vivo, cartões e arquivos do pacote |
| [`workspace.js`](../../gravewright/modules/static/gravewright_modules/workspace.js) | Encontra as fichas e os painéis abertos, roda os módulos da mesa e os lista nas Configurações |

A pasta `extensions/api` (`GRAVEWRIGHT_API_MODULES_ROOT`) serve para guardar os fontes dos módulos que você escreve. Nada
é carregado dela, e o git ignora o conteúdo. Uma pasta configurada que não existe impede a inicialização.

Antes de portar um módulo de outra plataforma, leia o [porte ético de módulos](ethical-module-porting.md).

## Verificação

Na raiz do repositório:

```sh
uv run --locked python manage.py test gravewright.modules gravewright.table.tests.test_frontend_api gravewright.table.tests.test_public_api
node --test tests/modules/*.test.mjs
uv run --locked python tests/e2e/frontend_api.py
uv run --locked python tests/e2e/module_api.py
```

Os testes de navegador precisam das dependências de desenvolvimento e do navegador Playwright instalado; veja [testes](testing.md). Exercite ativação/desativação, falha em `setup`, troca de cena, perda de participação, reconexão, revisões antigas de armazenamento e visões de mestre/jogador.
