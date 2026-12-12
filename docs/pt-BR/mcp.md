# Endpoint MCP do mestre

[Documentação](../README.pt-BR.md) · [English](../en/mcp.md) · [Configuração](configuration.md)

O Gravewright pode oferecer ferramentas de campanha a aplicativos de IA pelo
[Model Context Protocol](https://modelcontextprotocol.io/) (MCP). O mestre de uma
campanha conecta um aplicativo como o Claude Code ou o Codex com um token pessoal
e pede, em linguagem comum, que ele prepare conteúdo: por exemplo, "crie uma
missão chamada O Sino Afogado, dada pelo prefeito, com 300 peças de ouro de
recompensa". O aplicativo chama as ferramentas do Gravewright, e o resultado
aparece na mesa para todos os conectados, como se o mestre tivesse feito a mudança.

O Gravewright não inclui nem chama um modelo de IA. O aplicativo conectado traz o
modelo e a cobrança, seja por uma assinatura desse aplicativo, seja por uma chave
de API configurada nele. O endpoint vem desligado.

## Assistente na mesa

O jeito mais simples de usar estas ferramentas dispensa terminal e token. No
computador que roda o Gravewright, instale a ferramenta de linha de comando do
[Claude Code](https://code.claude.com/docs) ou do [Codex](https://developers.openai.com/codex)
e entre nela uma vez com a sua assinatura ou chave de API. Depois defina no `.env`
e reinicie:

```ini
GRAVEWRIGHT_ASSISTANT_CLI=claude,codex   # ou só um deles
```

O mestre da campanha ganha um botão **Assistente do mestre** no dock (atalho
`Ctrl+I`, que pode ser trocado nas configurações de atalhos). Ele abre um chat em
que o mestre escreve o pedido. O Gravewright roda a CLI no computador do servidor
com um token temporário daquela campanha, passado numa variável de ambiente, e a
CLI só altera a campanha pelas ferramentas abaixo. O token é revogado assim que o
pedido termina. A conversa continua entre os pedidos até o mestre escolher **Nova
conversa**. Jogadores nunca veem o botão, e a rota recusa quem não for mestre da
campanha.

Uma lista embaixo da caixa de texto escolhe a CLI e o modelo: o padrão de cada CLI,
os apelidos `opus`, `sonnet`, `haiku` e `fable` do Claude, e os modelos que o Codex
lista para o seu login (lidos de `codex debug models` e atualizados a cada dez
minutos). Trocar o modelo mantém a conversa; trocar a CLI começa outra, porque uma
CLI não consegue retomar a sessão da outra. A escolha fica guardada por mestre e
campanha.

Cada resposta lista o que aquele pedido criou ou alterou, com **Abrir** para
diários, missões e NPCs. **Desfazer este pedido** (clique duas vezes para
confirmar) reverte tudo, do mais novo ao mais antigo: diários e missões criados vão
para a lixeira de diários, de onde podem ser restaurados; pastas, relógios, pistas
e NPCs criados são apagados; missões colocadas num quadro saem dele; diários e
missões editados voltam à versão salva antes da edição, a não ser que alguém os
tenha alterado depois, caso em que aquele item é pulado e citado no resultado.

- A CLI usa o próprio login e as próprias configurações da sua conta de usuário,
  como num terminal. Instale-a no PATH do servidor ou em `~/.local/bin`, onde o
  servidor a procura.
- O Claude Code roda com as ferramentas próprias desligadas e só com as ferramentas
  MCP deste servidor. O Codex roda com sandbox somente leitura e sem pedidos de
  aprovação, orientado a usar só estas ferramentas. Cada execução, inclusive ao
  retomar uma conversa, define
  `mcp_servers.gravewright.default_tools_approval_mode="approve"` para a conexão
  restrita à campanha. Isso autoriza as edições pedidas sem liberar gravações pelo
  shell nem alterar as configurações globais do Codex. Sem essa política separada
  do MCP, as ferramentas de gravação exigem uma pergunta que a execução não
  interativa não consegue exibir. Veja a [configuração MCP do Codex](https://learn.chatgpt.com/docs/extend/mcp).
- A pasta de trabalho da CLI é `data/runner/assistant/`, dentro da instalação.
- Um pedido roda por vez por mestre e campanha. O proprietário ajusta **Tempo
  por pedido ao assistente** em **Configurações → Assistente** (600 segundos por
  padrão, de 10 a 3600). Ao atingir o limite, o pedido para e mantém as mudanças
  concluídas. A antiga variável `.env` `GRAVEWRIGHT_ASSISTANT_TIMEOUT_SECONDS`
  migra para as configurações salvas; faça ajustes posteriores pela interface.
- O mestre precisa rodar o Gravewright num computador com a CLI instalada,
  normalmente o aplicativo nativo na própria máquina.

Configurar o assistente também liga o endpoint abaixo para clientes do mesmo
computador; `GRAVEWRIGHT_MCP_ENABLED` só é necessário para conectar outros
aplicativos.

## Ligar o endpoint

Defina estes valores no `.env` da instalação e reinicie o Gravewright:

```ini
GRAVEWRIGHT_MCP_ENABLED=true
GRAVEWRIGHT_MCP_ALLOW_REMOTE=false
```

O endpoint é `http://127.0.0.1:<GRAVEWRIGHT_PORT>/mcp` (porta 3000, se você não a
mudou); `localhost` também funciona. Com `GRAVEWRIGHT_MCP_ALLOW_REMOTE=false`, só
aplicativos do mesmo computador podem se conectar, que é o uso normal quando o
mestre usa o aplicativo nativo.

## Criar um token

Esta é uma integração técnica opcional para clientes MCP externos, separada
da instalação gráfica e da operação normal do VTT.

Os tokens são criados num terminal aberto na pasta da instalação. Antes, configure
o [armazenamento local de ferramentas](upgrading.md#armazenamento-local-das-ferramentas)
nesse terminal. Se o `uv` não estiver no PATH, use a cópia que o instalador colocou
em `data/runner/uv/`.

```bash
uv run --locked --no-dev python manage.py mcp_token create --campaign "Nome da campanha" --name "Claude Code"
```

`--campaign` aceita o nome exato da campanha ou o ID dela, o UUID no endereço do
jogo `/game/<id>`. O comando mostra o token uma única vez; copie-o na hora. Outras
opções:

| Comando | Efeito |
| --- | --- |
| `mcp_token create ... --days 30` | Validade de 1 a 365 dias (padrão 90) |
| `mcp_token create ... --user mestre@example.com` | Escolhe o mestre quando a campanha tem vários |
| `mcp_token list [--campaign ...]` | Mostra prefixo, estado, campanha, mestre, validade e último uso, nunca o token |
| `mcp_token revoke <prefixo ou id>` | Desativa um token na hora |

Cada token pertence a um mestre e a uma campanha. Toda requisição confere se o
usuário ainda é mestre ativo daquela campanha, então remover ou rebaixar o mestre
desativa o token na hora. Trate-o como uma senha: quem o tiver pode alterar aquela
campanha como mestre. Só um resumo com chave fica salvo, então mudar o
`DJANGO_SECRET_KEY` invalida todos os tokens, como acontece com os links de
streamer. Os tokens não entram em exportações, snapshots nem cópias de campanha.

## Conectar um aplicativo

Claude Code:

```bash
claude mcp add --transport http gravewright http://127.0.0.1:3000/mcp \
  --header "Authorization: Bearer <token>"
```

Codex (`~/.codex/config.toml`), com o token na variável de ambiente
`GRAVEWRIGHT_MCP_TOKEN` do terminal ou aplicativo que inicia o Codex:

```toml
[mcp_servers.gravewright]
url = "http://127.0.0.1:3000/mcp"
bearer_token_env_var = "GRAVEWRIGHT_MCP_TOKEN"
```

Confira a documentação de MCP do seu cliente se essas chaves forem diferentes na
sua versão.

Clientes que só iniciam programas locais (servidores stdio) podem usar a ponte em
[`scripts/mcp_stdio.py`](../../scripts/mcp_stdio.py). Ela funciona com qualquer
Python 3.10 ou mais novo, sem pacotes extras, repassa cada mensagem ao servidor em
execução e não grava arquivos:

```json
{
  "mcpServers": {
    "gravewright": {
      "command": "python3",
      "args": ["/caminho/para/gravewright/scripts/mcp_stdio.py", "--url", "http://127.0.0.1:3000/mcp"],
      "env": {"GRAVEWRIGHT_MCP_TOKEN": "<token>"}
    }
  }
}
```

No Windows, use `py` como comando e um caminho do Windows para o script. O
Gravewright precisa estar rodando: a ponte nunca executa ferramentas sozinha, e é
isso que permite aos jogadores conectados verem as mudanças na hora.

## Ferramentas

| Ferramenta | O que faz |
| --- | --- |
| `campaign_overview` | Nome, descrição e sistema da campanha, idioma da interface do mestre, pastas de diários e até 100 missões |
| `search_documents` | Busca atores, itens, diários, missões, quadros, cenas e compêndios que o mestre vê |
| `read_quest` | Uma missão com notas e segredos do mestre, objetivos, recompensas e versão |
| `create_quest` | Cria uma missão completa de uma vez: resumo, descrição, local, quem oferece, estado, tags, objetivos, recompensas, notas e segredos do mestre |
| `update_quest` | Muda só os campos informados de uma missão, depois de conferir a versão que o aplicativo leu |
| `read_journal` | Um diário: texto de capa, páginas de texto com seus IDs, notas, segredos e versão |
| `create_journal` | Cria um diário com texto de capa, páginas de texto (cada uma pública ou só do mestre), notas e segredos |
| `update_journal` | Muda título, texto de capa, notas ou segredos de um diário, edita páginas de texto pelo ID e acrescenta páginas; nunca apaga páginas |
| `create_folder` | Cria uma pasta de diários, opcionalmente dentro de outra |
| `create_clock` | Cria um relógio de progresso visível só para o mestre |
| `create_clue` | Cria uma pista não descoberta; os jogadores só a veem depois que o mestre a avança ou revela |
| `create_npc` | Cria um ator com a ficha padrão do sistema da campanha e sem acesso de jogadores; `campaign_overview` lista os tipos de ator |
| `add_quest_to_board` | Coloca uma missão num quadro de missões; se os jogadores veem o quadro, recusa até o mestre confirmar na conversa |

Tudo o que estas ferramentas criam começa privado para o mestre. Missões e
diários novos ficam privados até o mestre compartilhá-los no Gravewright.
Objetivos e recompensas ficam visíveis para os jogadores por padrão quando a missão
é compartilhada; o aplicativo pode marcar qualquer um deles como só do mestre. O
servidor pede aos aplicativos que escrevam no idioma da interface do mestre, salvo
pedido em contrário.

Descrição, notas e segredos do mestre são escritos como texto simples. Uma linha
em branco começa um parágrafo; `#`, `##` e `###` começam títulos; `- ` e `1. `
começam itens de lista; `**negrito**` e `*itálico*` são mantidos. Substituir um
desses campos a partir de texto remove imagens e links de documentos daquele campo;
`read_quest` lista os campos que os têm.

As escritas em diários passam pelos mesmos comandos que o navegador usa. Antes de
`update_quest` mudar uma missão, a versão substituída é salva no histórico do
diário, de onde o mestre pode restaurá-la na gestão da campanha. Uma mudança feita
sobre uma versão desatualizada é recusada com um conflito; o aplicativo precisa ler
a missão de novo. Cada escrita aceita um `requestId` opcional: repetir a escrita
com o mesmo ID depois de uma resposta perdida devolve o resultado original em vez
de aplicá-la duas vezes. A missão é criada e preenchida numa única transação, então
um pedido recusado não deixa missão vazia para trás.

## Edição de mapas e Smart Objects

A mesma conexão MCP pode editar projetos salvos do Map Builder. No Builder,
abra **Menu do Builder → Assistente do mestre** quando a CLI do assistente estiver
configurada. Cada pedido salva primeiro o rascunho atual e envia a revisão do
projeto e os IDs dos elementos selecionados. O servidor resolve esses IDs; uma
seleção de uma conversa anterior não é considerada a seleção atual. A edição
fica pausada naquela aba durante o pedido e o projeto é atualizado pela
sincronização existente, com proteção contra conflitos. **Abrir** numa mudança
de mapa seleciona os elementos afetados. **Desfazer este pedido** reverte as
edições do mapa da mais recente para a mais antiga.

Clientes MCP externos podem descobrir projetos com `list_map_resources` e
informar o ID explicitamente. Eles não recebem automaticamente a seleção do
navegador. O Builder aberto atualiza edições externas ao retornar ou receber
foco; um rascunho conflitante é preservado e precisa ser conciliado antes de salvar.

| Ferramenta | Finalidade |
| --- | --- |
| `import_map_image` | Recebe imagens reais de um cliente capaz em partes limitadas e repetíveis e cria um asset na biblioteca |
| `cancel_map_image_import` | Descarta uma transferência incompleta pertencente a este mestre |
| `list_map_resources` | Projetos, imagens, modelos, conjuntos de objetos salvos, atores, sons, documentos, usuários, relógios, pistas e mapas mentais, com paginação |
| `read_map_context` | Revisão, dimensões, camadas, salas procedurais e resumos dos elementos; `elementId` lê um elemento completo |
| `map_behavior_capabilities` | Eventos, estados, campos dos nós, conexões tipadas, limites, propriedades editáveis e exemplo válido de grafo |
| `read_map_catalog` | Presets nativos de luzes, partículas e shaders; contrato GLSL; Smart Objects com vínculos e parâmetros; conjuntos de objetos salvos |
| `read_behavior_template` | Um modelo da campanha com seus vínculos e parâmetros |
| `preview_map_asset` | Miniatura de até 384 × 384 pixels como imagem MCP; análise visual depende do suporte do cliente conectado |
| `preview_map_changes` | Valida um lote proposto e devolve elementos afetados e `previewHash`, sem salvar |
| `test_map_behavior` | Ensaia o comportamento salvo ou proposto no motor real, numa cena temporária revertida ao terminar |
| `apply_map_changes` | Salva a prévia exata usando sua revisão, hash e identificador único de pedido |
| `update_map_scene` | Atualiza explicitamente a cena vinculada com as versões do projeto e da cena; preserva conteúdo manual e recusa conflitos |
| `undo_map_change` | Desfaz uma edição pelo `editId`; recusa um desfazer conflitante para preservar mudanças manuais posteriores |

Um lote contém até 100 operações `properties`, `template`, `preset`, `asset`, `createElement` ou `createDecoration`.
Propriedades são incorporadas ao elemento escolhido; um blueprint fornecido
substitui a definição daquele elemento, então o assistente deve ler e preservar
eventos não relacionados. Objetos comuns podem receber uma configuração de
alavanca antes do comportamento. Modelos resolvem os vínculos tipados nativos.
Assets podem ser substituídos por ID ou por família do projeto, preservando
geometria, IDs dos elementos e referências de comportamento.
Escolher uma imagem remove a cor sólida do piso, mantendo sua opacidade, e ativa
a aparência de paredes ou portas usadas apenas como barreiras. O contexto inclui
pintura e visibilidade da aparência, distinguindo terrenos de barreiras invisíveis.
Uma aplicação sem mudanças é recusada, em vez de registrada como edição.

`createDecoration` coloca uma imagem existente da campanha em uma camada visível
e desbloqueada, inclusive em projetos ainda sem objetos. Informe um novo `id`,
`assetId`, `layerId`, `x`, `y`, `width` e `height` em células da grade; `name` e
`rotation` são opcionais. A validação nativa verifica tipo e origem da imagem,
geometria e limites. Prévia, repetição e desfazer abrangem os novos objetos junto
das outras edições do lote. Essas ferramentas aceitam imagens da biblioteca e
imagens importadas de clientes capazes de produzi-las.

Imagens por estado
são configuradas no blueprint. Uma imagem já classificada com outro tipo naquele
projeto é recusada. Camadas bloqueadas precisam ser desbloqueadas primeiro no
Builder. Mover um elemento para fora de uma camada bloqueada também é recusado.

`createElement` recebe `kind` (floors, walls, doors, decorations, lights, particles,
shaders ou regions) e os dados em `element`. Consulte `map_behavior_capabilities`
para os campos editáveis e exemplos mínimos; acrescente um UUID novo em `id` e
uma camada existente, visível e desbloqueada em `layerId`. As coordenadas usam
células da grade. Propriedades também aceitam geometria, materiais, iluminação,
configurações dos efeitos e código do shader.

Para um Smart Object do catálogo, crie uma decoração e aplique `preset` com
`elementId`, `presetId`, `bindings` e `parameters` opcionais no mesmo lote.
`read_map_catalog` com `kind: smartObjects` lista os 14 modelos nativos;
`catalogId` retorna suas definições. Consulte os vínculos exigidos antes de aplicar.
Interruptores com porta opcional expõem `withoutDoor`; omita o vínculo da porta
para usar essa definição e seus parâmetros.
Para nodes próprios, forneça `lever: {state: "off"}` e um `blueprint` conectado;
um controlador invisível usa `empty: true` e nenhuma imagem. Componentes de tochas
e comportamentos de regiões também são aceitos. Nodes novos podem referenciar
outros elementos do mesmo lote, inclusive luzes e shaders. Ensaie antes de salvar;
o relatório inclui alterações nos parâmetros dos efeitos. Conjuntos salvos são
lidos com `kind: objectPresets`; cópias precisam de novos IDs e referências internas
remapeadas.

Shaders aceitam URIs dos presets nativos ou GLSL novo conforme o contrato retornado.
Criar código de shader não exige geração de imagens. A compilação na GPU ocorre
no navegador; a prévia do servidor valida os dados nativos, não a compilação.
O catálogo é gerado das implementações existentes do navegador com
`node scripts/generate_assistant_catalog.mjs`; use `--check` para verificar a paridade.

### Imagens produzidas pelo cliente conectado

Quando o cliente dispõe de uma ferramenta de geração de imagens e o mestre pede
arte nova, ele pode gerar a imagem e importar o arquivo real com `import_map_image`.
O servidor MCP também pode delegar ao ComfyUI configurado, mas não inclui modelos nem configura um provedor pago. Os adaptadores
CLI não acrescentam ferramentas de geração a clientes que não as possuem. Se a
geração ou transferência estiver indisponível, o assistente deve informar isso.

`map_behavior_capabilities.mapAuthoring.imageGuidelines` descreve a arte para
cada superfície. Portas nativas ajustam a imagem inteira ao comprimento da
abertura × espessura e depois a giram ao longo do segmento. Gere uma faixa
ortográfica vista de cima, horizontal da dobradiça ao trinco, com a proporção
correspondente (abertura de 1 célula e espessura de 0,2 célula pedem arte 5:1).
Uma ilustração frontal será achatada; redimensionar ou girar não corrige sua
perspectiva. Confira o asset antes de aplicar e substitua arte inadequada sem
alterar a abertura, colisões ou comportamento. São instruções ao assistente,
não uma validação visual automática nem conversão de imagens existentes.

A importação aceita PNG, JPEG, WebP e TIFF de até 25 MiB e 40 milhões de pixels.
O decodificador nativo compartilhado converte para PNG, mantendo a transparência.
Cada transferência usa um novo `uploadId`, `name`, `totalBytes` e `sha256` em
minúsculas do arquivo original inteiro. Envie base64 em partes de exatamente
147456 bytes decodificados, exceto a última, menor. Comece com `offset` zero e
continue com `nextOffset`. Os metadados permanecem iguais; repetir partes idênticas
não duplica o asset. Somente `complete: true` devolve um `assetId` utilizável.
Aplique esse ID pelas operações normais de material ou objeto com prévia e
gravação. O limite de 256 KiB por mensagem MCP permanece igual. A ferramenta não
aceita caminhos do servidor nem URLs remotas de imagens.

Para clientes com execução local, `scripts/mcp_import_image.py` transfere o arquivo
sem colocar seu base64 na conversa do modelo. Ele lê apenas o arquivo indicado e
usa `GRAVEWRIGHT_MCP_TOKEN`; `GRAVEWRIGHT_MCP_URL` ou `--url` define o endpoint.
Exemplo, com credenciais já no ambiente:

```sh
python scripts/mcp_import_image.py --upload-id <novo-UUID> /caminho/arvore-gerada.png
```

Reutilize o UUID apenas para repetir a mesma transferência. O adaptador CLI fornece
o comando absoluto desse utilitário ao Codex e Claude; a execução continua
dependendo das ferramentas disponíveis no cliente. Não exponha credenciais nem
leia arquivos não relacionados.

As partes ficam em registros privados do banco, isolados por campanha e mestre.
Há no máximo quatro transferências incompletas por campanha; a próxima transferência
remove registros incompletos com mais de 24 horas. `cancel_map_image_import`
descarta uma transferência incompleta imediatamente. Ao concluir, as partes
binárias são removidas e um recibo permite repetir o envio. Desfazer a colocação no
mapa mantém a imagem na biblioteca; remova imagens sem uso pelos controles da
biblioteca. A migração `0004_image_uploads` cria essas tabelas privadas.

### Gerar pelo ComfyUI

A conexão MCP existente do Gravewright oferece ComfyUI aos dois adaptadores CLI
e a clientes externos; não é necessário um segundo conector. O ComfyUI deve
estar rodando com os modelos e nodes exigidos por um workflow autorizado pelo
operador. O Gravewright usa sua [API HTTP](https://docs.comfy.org/development/comfyui-server/comms_routes).

1. Defina `GRAVEWRIGHT_COMFYUI_URL=http://127.0.0.1:8188` no `.env`, usando o
   endereço acessível **pelo servidor do VTT**. Vazio desativa a geração. Este
   adaptador usa a API do servidor ComfyUI sem autenticação, redirecionamentos
   ou proxies HTTP herdados; não é um adaptador da API Comfy Cloud.
2. Crie `data/comfyui/workflows/` dentro da instalação. Copie
   [`comfyui-basic.json.example`](../examples/comfyui-basic.json.example) para lá
   como `basic.json`, substituindo o nome do checkpoint por um modelo compatível
   com os nodes nativos do exemplo. Ele não instala modelos, remove fundos ou
   garante texturas sem emendas.
3. Para um workflow próprio, use **Export (API)** no ComfyUI. Coloque esse grafo
   no campo `workflow` do perfil. Mapeie `inputs` como `["ID do node", "nome da entrada"]`:
   `prompt` é obrigatório; `negativePrompt`, `width`, `height` e `seed` são opcionais.
   Liste em `outputNodes` os nodes cujas imagens podem ser importadas. Os nomes
   dos arquivos de perfil aceitam letras, números, sublinhados e hífens. O
   assistente só executa esses perfis geridos pelo operador, não grafos, caminhos
   ou URLs arbitrários.
4. Use Verificar instalação e reinicie o VTT pelo launcher nativo para carregar o endereço e aplicar `0005_comfy_image_jobs`.
   Os perfis são relidos a cada envio. `GRAVEWRIGHT_COMFYUI_WORKFLOWS` altera sua
   pasta; caminhos relativos partem da raiz da instalação.
5. Peça ao assistente para conferir os workflows, gerar uma imagem adequada,
   inspecionar e aplicar. Para portas, siga o contrato de vista superior acima.
   Objetos transparentes precisam de um workflow que produza alpha real;
   superfícies sem emendas precisam de um workflow próprio para repetição.

| Ferramenta | Resultado |
| --- | --- |
| `list_comfyui_workflows` | Estado da conexão, perfis autorizados, parâmetros e problemas de configuração |
| `start_comfyui_image` | Envia uma vez com novo `requestId` e devolve imediatamente um `jobId` persistente |
| `get_comfyui_job` | Atualiza o estado pela fila/histórico; trabalhos concluídos informam `imageCount` |
| `list_comfyui_jobs` | Recupera os trabalhos deste mestre e campanha após timeout ou nova conversa |
| `import_comfyui_image` | Baixa uma saída para a biblioteca nativa e retorna `assetId`; repetir reutiliza o asset |

Cada trabalho pertence a uma campanha e mestre. Só parâmetros mapeados são
expostos. Dimensões aceitam 64–2048 pixels em múltiplos de oito; seed é um inteiro
de 32 bits sem sinal. Os limites são oito trabalhos recentes não concluídos por
campanha, dezesseis imagens por trabalho, 25 MiB e 40 milhões de pixels por imagem
importada. O servidor verifica referências de arquivos e decodifica as imagens.

A geração roda no ComfyUI independentemente do timeout do chat. O assistente
consulta no máximo uma vez a cada cinco segundos e pode informar que o trabalho
ficou pendente para outro pedido. Não há porcentagem em tempo real nem importação
automática em segundo plano: peça para continuar e consultar os trabalhos salvos.
Fechar o chat, desfazer o mapa ou reiniciar o Gravewright não cancela o ComfyUI.
Gerencie cancelamentos no ComfyUI; a integração não interrompe trabalhos de outros
usuários. Uma resposta de envio perdida retorna `unknown`; uma queda pode deixar
`submitting`. O ComfyUI pode já ter aceitado ambos, portanto o mesmo ID nunca é
reenviado. Confira o ComfyUI antes de iniciar explicitamente uma substituição.
Apagar seu histórico/arquivos impede recuperar resultados ainda não importados.

Importar não posiciona a arte nem publica a cena. O posicionamento usa as
ferramentas existentes de prévia/aplicação; `update_map_scene` continua dependendo
do pedido do mestre. Imagens importadas permanecem na biblioteca após desfazer.

Exemplos: “Conecte esta alavanca à porta de saída e teste”, “Use a família de
pedra nestas paredes” ou “Use estas duas imagens nos estados desligado/ligado do
baú”. As ferramentas verificam a campanha e usam a validação nativa do documento.
Um lote recusado não deixa edição parcial. Repetir o mesmo identificador de
pedido devolve o resultado original; revisão ou prévia alterada exige nova leitura
e prévia. Os registros de desfazer pertencem ao mestre e à campanha que fizeram
o pedido, inclusive por clientes externos, e são separados do histórico local do
navegador.

Ensaios não entregam sons, mensagens, movimento de tokens nem efeitos em tempo
real aos jogadores. Os relatórios incluem mudanças previstas e páginas de passos;
cada chamada é um novo ensaio. Delay e Temporizador não avançam o tempo, e o teste
usa a autoridade do mestre, sem simular as permissões de um jogador. Dano e
condições de RPG continuam sob responsabilidade do pacote de sistema.
**Aplicar mudanças salva o projeto; não atualiza a cena em jogo.** Quando o mestre
pede para atualizar a cena, o assistente pode usar `update_map_scene` com
`projectId`, `expectedVersion`, `expectedSceneId`, `expectedSceneVersion` e um novo
`requestId`. Leia `sceneId`, `sceneVersion` e `canUpdateScene` do contexto atualizado
do mapa. A publicação usa o serviço nativo de **Atualizar cena**, preserva conteúdo
manual e recusa versões antigas ou conflitos na geometria nativa. Após perda de
resposta, repita o mesmo pedido e identificador; não substitua versões para forçar
a gravação. A ferramenta não cria uma cena substituta nem troca a cena ativa.
Para um projeto ainda sem cena vinculada, use **Gerar cena** no Builder.
Atualizações da cena aparecem no histórico, mas não são revertidas pelo desfazer
do chat/projeto. Restaure o projeto e peça explicitamente uma nova atualização da
cena para publicar essa restauração.

Implementação: `assistant/map_tools.py` expõe as ferramentas;
`maps/assistant_editing.py` prepara mudanças nativas delimitadas. Os serviços
existentes do Builder cuidam da validação, transações e recibos. Não há novo
provedor de IA, credenciais ou motor de automação separado.

## Recuperar um pedido incompleto

| O que aconteceu | Próxima ação |
| --- | --- |
| O assistente atingiu o tempo limite após criar imagens ou alterar objetos | Confira as alterações registradas e o projeto atual. Peça para continuar desses resultados; repetir toda a criação pode gerar duplicatas. O proprietário pode aumentar **Configurações → Assistente → Tempo por pedido ao assistente** para pedidos futuros. |
| A imagem foi criada, mas nada mudou no mapa | Importar adiciona a imagem à biblioteca. Peça ao assistente para posicioná-la ou aplicá-la a uma superfície existente e confira o projeto. |
| O projeto mudou, mas a cena de jogo não | Use **Atualizar cena** ou peça explicitamente ao assistente para atualizar a cena vinculada. A primeira geração da cena continua sendo uma ação do Builder. |
| O ComfyUI continua gerando depois que o chat para | Peça ao assistente para listar os jobs existentes, consultar seu estado e importar o resultado concluído. Não é necessário iniciar outra geração. |
| A imagem da porta ficou achatada | Substitua a ilustração frontal por uma vista de cima na proporção comprimento da abertura ÷ espessura. O editor manual do asset e as propriedades da porta selecionada mostram uma prévia ajustada. |
| Salvar ou atualizar informa conflito de versão | Releia o contexto atual e concilie as mudanças antes de preparar outra prévia. Não force edições antigas sobre o trabalho de outro editor. |

## Segurança

- Só tokens Bearer são aceitos. O cookie de sessão do navegador nunca autoriza este
  endpoint, e é só por isso que ele fica fora da proteção CSRF.
- Requisições com cabeçalho `Origin` são recusadas, a menos que a origem seja uma
  página de loopback ou a página do VTT no mesmo endereço e esquema da requisição,
  o que impede DNS rebinding a partir de páginas web.
- Por padrão, tanto o endereço do cliente quanto o host pedido precisam ser de
  loopback. Clientes atrás de um proxy ou de um túnel contam como remotos. `GRAVEWRIGHT_MCP_ALLOW_REMOTE=true` os aceita, e só por HTTPS. O
  endpoint não suporta OAuth, então aplicativos que exigem OAuth, como conectores
  web, não conseguem usá-lo.
- Os resultados das ferramentas incluem texto escrito por jogadores, como títulos
  ou notas de missões. O servidor orienta os aplicativos a tratá-lo como dado, mas
  um aplicativo ainda pode ser enganado por ele. Mantenha ligadas as confirmações do
  seu aplicativo para ferramentas marcadas como alteradoras.
- O servidor registra o nome, a campanha e o código de resultado de cada chamada no
  nível INFO, em `gravewright.assistant.tools`, nunca os argumentos ou o conteúdo.

## Protocolo

O endpoint implementa o transporte Streamable HTTP com respostas JSON únicas. Ele
atende clientes que abrem com `initialize` (revisões 2025-03-26 a 2025-11-25) e
clientes da revisão 2026-07-28, que chamam `server/discover` e mandam a versão em
toda requisição. Não há sessões, streams de eventos, recursos, prompts nem
notificações, e cada mensagem tem limite de 256 KiB. A implementação fica em
[`gravewright/assistant/`](../../gravewright/assistant): `tools.py` define as
ferramentas, `protocol.py` as mensagens e `views.py` as verificações HTTP.
