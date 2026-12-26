# Configuração

[Documentação](../README.pt-BR.md) · [English](../en/configuration.md)

O Gravewright guarda sua configuração em três lugares:

- **`.env`** tem as poucas linhas que ficam fora do VTT: a porta, a chave
  privada, o catálogo de módulos e as opções que deixam o VTT executar programas
  no computador do servidor. Reinicie depois de alterá-lo.
- **Configurações**, dentro do VTT, tem todo o resto que o dono da instalação
  pode ajustar. As mudanças valem na próxima requisição ou comando, sem reiniciar.
- **Variáveis de ambiente do servidor** guardam caminhos de armazenamento e
  opções de processo para quem hospeda o próprio servidor. Elas não ficam no
  `.env` por padrão.

Nome, e-mail, senha e idioma de cada conta ficam em **Perfil**, que todo usuário
abre pela barra superior.

As fontes de verdade são [config/options.py](../../config/options.py) (o
catálogo das Configurações), [config/settings.py](../../config/settings.py),
[config/engine.py](../../config/engine.py) e [.env.example](../../.env.example).

## O arquivo `.env`

O `.env` fica na raiz da instalação, ao lado de `manage.py`. Os valores são
literais: `${VALUE}` não é interpolado. Variáveis de ambiente exportadas têm
prioridade sobre o `.env`.

| Linha | Padrão | Função |
| --- | --- | --- |
| `GRAVEWRIGHT_PORT` | `3000` | Porta, de 1 a 65535. O servidor escuta nela em todas as interfaces de rede |
| `DJANGO_SECRET_KEY` | gerada | Chave privada de sessões e assinaturas; o Runner cria uma. Obrigatória com o modo debug desligado |
| `GRAVEWRIGHT_MARKETPLACE_URL` | vazio | Endereço HTTPS do JSON do catálogo de módulos. O Runner preenche o catálogo oficial; aponte para outro catálogo para trocar |
| `GRAVEWRIGHT_MARKETPLACE_KEYS_FILE` | vazio | Chaves públicas Ed25519 que assinam o catálogo, em um arquivo JSON; caminhos relativos partem da raiz da instalação |
| `GRAVEWRIGHT_MCP_ENABLED` | `false` | Serve o [endpoint MCP](mcp.md) do mestre em `/mcp` |
| `GRAVEWRIGHT_MCP_ALLOW_REMOTE` | `false` | Aceita também clientes MCP de outros computadores, apenas por HTTPS |
| `GRAVEWRIGHT_ASSISTANT_CLI` | vazio | `claude`, `codex` ou `claude,codex` mostra o [assistente](mcp.md#assistente-na-mesa) do mestre na mesa; vazio o desliga |
| `GRAVEWRIGHT_COMFYUI_URL` | vazio | Endereço opcional do servidor ComfyUI para [geração de imagens](mcp.md#gerar-pelo-comfyui); vazio desativa |
| `GRAVEWRIGHT_COMFYUI_WORKFLOWS` | `data/comfyui/workflows` | Perfis de workflow de API geridos pelo operador; relativo à raiz da instalação |

Booleanos aceitam `1/true/yes/y/on` e `0/false/no/n/off`, sem distinguir
maiúsculas. Um valor inválido impede o servidor de iniciar e informa o nome da
linha.

O endpoint MCP e o assistente executam programas no computador do servidor, por
isso são ligados no `.env` e não no VTT. Instalar um módulo por arquivo ZIP não
precisa de catálogo.

## Configurações no VTT

O dono da instalação abre **Configurações** pela barra superior. A tela tem uma
aba por grupo; **Salvar configurações** valida no servidor cada valor alterado e
os grava juntos. Os valores valem na hora em todos os processos que servem a
instalação. Quando dois donos editam ao mesmo tempo, o segundo salvamento é
recusado e a tela mostra os valores atuais para revisão.

Os valores ficam em `configuration.json`, ao lado do banco de dados
(`data/configuration.json` por padrão), nunca em uma pasta do perfil do usuário.
Um valor que as Configurações nunca salvaram mantém o padrão abaixo. Se o
arquivo não puder ser lido ou gravado, a tela informa o caminho dele.

| Aba | Configuração | Padrão | Faixa |
| --- | --- | --- | --- |
| Geral | Nome da instalação, idioma padrão | `Gravewright`, `en` | guardados com as preferências da instância |
| Mesas | Códigos de entrada | ligado | |
| Mesas | Validade padrão / máxima do código de entrada | 168 h / 720 h | 1–8760 h; a padrão não pode passar da máxima |
| Mesas | Máximo de usos de um código de entrada | 1000 | 1–100000 |
| Mesas | Pontos de restauração / mantidos por campanha | ligado / 20 | 1–500 |
| Mesas | Dias de histórico administrativo | 180 | 1–3650 |
| Mesa e tempo real | Tokens criados de uma vez | 50 | 1–500 |
| Mesa e tempo real | Manter no servidor os tokens que o jogador não vê | ligado | Desligado, tokens atrás de paredes ou no escuro chegam a todos os navegadores e o mestre vê um aviso. [Como a decisão é tomada](architecture.md#quais-tokens-um-jogador-recebe) |
| Mesa e tempo real | Marcadores por cena | 500 | 1–10000 |
| Mesa e tempo real | Medições salvas por jogador | 50 | 1–1000 |
| Mesa e tempo real | Comandos por segundo / rajada por conexão | 20 / 40 | 1–1000 / 1–5000 |
| Envios | Imagens do diário / PDFs do diário / PDFs de fichas | 10 / 25 / 10 MB | 1–1024 / 1–2048 / 1–1024 MB |
| Envios | Imagens de mapas | 51200 MB | 1–102400 MB; os outros limites de mapa continuam valendo |
| Mapas | Maior imagem de mapa | 64000000 px | 1000000–1000000000 px |
| Mapas | Preparação de mapas | Automático | Automático, libvips, Pillow |
| Mapas | Qualidade dos blocos do mapa | 0 (sem perdas) | 0–100 |
| Mapas | Máximo de blocos por mapa | 4096 | 1–65536 |
| Map Builder | Largura e altura do mapa | 400 células | 50–1000 células |
| Map Builder | Tamanho da cena gerada | 64000000 px | no máximo a maior imagem de mapa |
| Map Builder | Pisos, paredes, portas e objetos por projeto | 8000 | 500–20000 |
| Map Builder | Luzes, efeitos e regiões por projeto | 20000 | 1000–50000 |
| Map Builder | Imagens por projeto / camadas por projeto | 1024 / 64 | 64–4096 / 8–256 |
| Map Builder | Objetos por mapa procedural | 5000 | 500–20000; no máximo os objetos por projeto |
| Rede | Somente estes endereços | vazio (qualquer endereço) | até 64 domínios ou endereços IP |
| Segurança | Tentativas de entrada por endereço / janela | 30 / 300 s | 3–1000 / 10–86400 s |
| Assistente | Tempo por pedido ao assistente | 600 s | 10–3600 s |
| Diagnóstico | Diagnóstico do renderizador da mesa | desligado | |
| Diagnóstico | Registro detalhado de ações | desligado | Aplica sem reiniciar; use temporariamente para diagnóstico |
| Diagnóstico | Registrar tratadores lentos de tempo real / gravações lentas no banco | 500 / 250 ms | 0–60000 ms; 0 desliga o aviso |

Tamanhos em bytes usam 1 MB = 1024 × 1024 bytes. Os orçamentos de trabalho do
Map Builder (pontos de formas de piso, pintura, pincel de terreno e tamanho do
documento salvo) crescem na proporção do tamanho de cena e da quantidade de
objetos escolhidos aqui; o documento salvo nunca passa do corpo de uma
requisição (8 MiB).

O aviso de tempo real lento (`gravewright.realtime.metrics`) informa espera na
fila e tempo de execução com contagens de SQL, quadros e bytes, nunca conteúdo.
O aviso de banco lento (`gravewright.database`) nomeia a operação de tempo real
e o código do projeto que abriu a transação, com tempos de lock, commit e SQL;
um comando aparece só como verbo e tabela. Erros de lock do SQLite são sempre
registrados.

Ative **Configurações → Diagnóstico → Registro detalhado de ações** para registrar
operações rápidas e lentas do servidor enquanto reproduz um problema. Salvar aplica
a mudança também às conexões abertas; desativar interrompe a saída detalhada.
A configuração `GRAVEWRIGHT_ACTION_LOG_ENABLED` começa desligada e é independente
dos limites dos avisos de lentidão. No aplicativo nativo, `data/logs/server.log`
recebe linhas com horário e `INFO gravewright.actions: Action`, com um objeto JSON
por operação concluída; a saída do console também aparece no log do launcher.
O log do servidor mantém a rotação de 5 MiB e três cópias anteriores. Na execução
direta do código-fonte, os registros vão para o console do servidor.

Cada registro inclui um `trace_id` exclusivo do diagnóstico, horário inicial,
tipo da operação, UUIDs disponíveis de mesa/usuário/conexão/requisição/cena, espera
na fila, tempo de processamento, contagem e tempo de SQL, tamanho dos quadros
enviados e desfecho. Requisições HTTP identificam endpoint e status; sincronizações
identificam o recurso nativo; entregas de alterações identificam as projeções
atualizadas. Ações nativas comuns usam uma lista permitida; outros valores aparecem
como `unknown`. Avisos de banco lento recebem o mesmo identificador quando há uma
ação de diagnóstico ativa. `completed` significa que o tratador retornou, sem
garantir que o navegador renderizou a resposta. Desconexões normais, respostas
recusadas, falhas e cancelamentos são diferenciados. O diagnóstico HTTP preserva
a execução síncrona e ASGI nativa. A desconexão do cliente propaga o cancelamento
sem convertê-lo em erro do servidor; a contagem de SQL ocorre na conexão de banco
que executa cada consulta.

Rolagens resumem os dados iniciais por número de faces, total de dados gerados,
repetições e reutilização de resultado anterior. Para `99d100`, `dice` contém
`{"100":99}`. Tempos de reserva, avaliação e persistência separam o trabalho do
motor das esperas pelo banco. Expressões, rótulos, faces sorteadas, totais, textos
do chat, corpos de requisição, parâmetros de URL e credenciais ficam de fora.
Este diagnóstico é do servidor: não é uma transcrição da partida nem uma medição
de animações/FPS do navegador. O tempo HTTP termina na criação da resposta, antes
do término do envio de um corpo transmitido por streaming.

## Variáveis de ambiente do servidor

Estas variáveis são lidas do ambiente do processo (ou do `.env`, quando
adicionadas a ele). O Runner define os caminhos de armazenamento sozinho; quem
hospeda o servidor pode alterá-los.

| Variável | Padrão | Função |
| --- | --- | --- |
| `DJANGO_DEBUG` | `true` | Modo debug do Django. `false` exige `DJANGO_SECRET_KEY` e `GRAVEWRIGHT_REDIS_URL`; o Runner sempre usa `false` e tempo real no próprio processo |
| `GRAVEWRIGHT_DATABASE` | `data/gravewright.sqlite3` | Arquivo SQLite; `:memory:` é aceito. As Configurações ficam ao lado dele |
| `GRAVEWRIGHT_MEDIA_ROOT` | `data/media` | Uploads privados e pacotes instalados |
| `GRAVEWRIGHT_MODULES_ROOT` | `GRAVEWRIGHT_MEDIA_ROOT/modules` | Arquivos de módulos instalados e pacotes extraídos |
| `GRAVEWRIGHT_CONTENT_ROOT` | `data/vtt/compendiums` | Coleções de conteúdo em disco; o Runner usa `compendiums/` da sua pasta de dados |
| `GRAVEWRIGHT_API_MODULES_ROOT` | `extensions/api` | Fontes de módulos do navegador |
| `GRAVEWRIGHT_DJANGO_MODULES_ROOT` | `extensions/django` | Apps Django confiáveis; entra no `sys.path` quando existe |
| `GRAVEWRIGHT_SERVER_APPS` | vazio | Caminhos de importação de apps Django confiáveis, separados por vírgula, adicionados a `INSTALLED_APPS` |
| `GRAVEWRIGHT_SERVER_APP_PATHS` | vazio | Raízes de pacotes extras desses apps (`:` no Linux/macOS, `;` no Windows) |
| `GRAVEWRIGHT_REDIS_URL` | vazio | URL Redis do Channels; vazio entrega no próprio processo, permitido só no modo debug |
| `GRAVEWRIGHT_AUTOMATION_WORKER_ENABLED` | `true` | Executa o [executor de Delay do Blueprint](#executor-de-delay-do-blueprint) |
| `GRAVEWRIGHT_RELEASES_REPOSITORY` | `Gravewright/gravewright` | owner/repo usado para descobrir releases; vazio deixa sem configuração |
| `GRAVEWRIGHT_RUNNER_ROOT` | `data/runner` | Ferramentas gerenciadas, ambientes, caches e arquivos temporários |
| `GRAVEWRIGHT_CONTAINER` | não definida | `1`, `true` ou `yes` identifica o formato de instalação na descoberta de releases |
| `DJANGO_SETTINGS_MODULE` | `config.settings` | Módulo Python de configurações |

Caminhos relativos partem da raiz da instalação, e `~` expande para a pasta
pessoal da conta do serviço.

## Arquivos `.env` antigos

Versões anteriores guardavam todas as configurações no `.env`. Ao iniciar, o
Runner enxuga um arquivo assim:

1. Linhas que agora ficam nas Configurações são copiadas para
   `configuration.json`, a menos que as Configurações já tenham um valor. O nome
   da instalação e o idioma são guardados para **Configurações → Geral**. Limites
   escritos em bytes mantêm o tamanho.
2. Linhas que não fazem mais nada são removidas (veja abaixo), assim como
   caminhos de armazenamento que estão no padrão.
3. O arquivo anterior é salvo como `data/.env.before-settings-<data>` e o `.env`
   é reescrito a partir do modelo curto. Linhas que não puderam ser convertidas,
   caminhos de armazenamento personalizados e linhas desconhecidas ficam no fim
   e continuam valendo.

Um servidor iniciado sem o Runner continua aplicando as linhas antigas até o
dono salvar a mesma configuração nas Configurações. A tela de Configurações
lista as linhas que podem ser apagadas.

Estas linhas não fazem mais nada:

| Linhas | Agora |
| --- | --- |
| `GRAVEWRIGHT_HOST`, `DJANGO_ALLOWED_HOSTS`, `GRAVEWRIGHT_PUBLIC_ORIGIN`, `GRAVEWRIGHT_ALLOW_TUNNELS`, `TRUSTED_PROXIES`, `DJANGO_SECURE_COOKIES` | [Rede aberta](#rede) em todas as interfaces |
| `APP_NAME`, `DEFAULT_LOCALE`, `PRIVACY_ENABLED` | Configurações → Geral e Privacidade |
| `CAMPAIGN_CLONE_ENABLED`, `CAMPAIGN_EXPORT_ENABLED`, `TARGETED_HANDOUTS_ENABLED`, `ADMINISTRATIVE_AUDIT_ENABLED`, `COMMAND_PALETTE_ENABLED`, `LOBBY_READY_CHECK_ENABLED`, `DYNAMIC_LIGHTING_ENABLED`, `FOG_REQUIRE_EXPECTED_VERSION` | Sempre ligados |
| `JOIN_CODE_MIN_EXPIRES_HOURS`, `JOIN_CODE_REDEEM_MAX_ATTEMPTS`, `JOIN_CODE_REDEEM_WINDOW_SECONDS` | 1 hora; 10 tentativas a cada 600 segundos |
| `DATABASE_POOL_TIMEOUT`, `DATABASE_ECHO`, `DATABASE_JOURNAL_MODE` | Espera de lock de 30 segundos, sem eco de SQL, journal WAL |
| `WS_MAX_MESSAGE_MB`, `GRAVEWRIGHT_REALTIME_PROJECTION_CONCURRENCY` | 64 KiB por mensagem de socket; 2 leituras pesadas de projeção por event loop |
| `SCENE_VIEWPORT_MAX_*_CHUNKS`, `FOG_MAX_*` | 16 × 16 chunks (256 de área); 64 operações de névoa, 128 pontos, coordenadas até 100000 |
| `GRAVEWRIGHT_MAP_PILLOW_MAX_PIXELS`, `MAP_IMAGE_MAX_WIDTH`, `MAP_IMAGE_MAX_HEIGHT` | 64 milhões de pixels no Pillow; 500000 pixels por lado |
| `GRAVEWRIGHT_ASSISTANT_CLAUDE_COMMAND`, `GRAVEWRIGHT_ASSISTANT_CODEX_COMMAND` | A CLI é procurada no PATH e depois em `~/.local/bin` |

## Rede

O servidor escuta em todas as interfaces de rede na `GRAVEWRIGHT_PORT`. Ele
atende qualquer endereço: `localhost`, o endereço do computador na rede local,
um domínio, um túnel ou um proxy reverso, por HTTP ou HTTPS. **Configurações →
Rede** mostra os endereços que jogadores na mesma rede podem abrir.

As requisições ainda precisam vir da página que o VTT serviu:

- Formulários e chamadas de API levam um token CSRF ligado à sessão.
- Um WebSocket só é aceito quando o `Origin` do navegador tem o mesmo host e a
  mesma porta da requisição, e uma página servida por HTTP não abre um socket
  que chegou por TLS. Cabeçalhos de host encaminhados não mudam essa verificação.
- Os cookies recebem `Secure` em toda resposta HTTPS, então a mesma instalação
  pode ser usada por HTTP na rede local e por HTTPS por um túnel.

**Configurações → Rede → Somente estes endereços** restringe a instalação a
alguns domínios ou endereços IP, um por linha; `*.example.com` aceita todos os
subdomínios de `example.com`. Outros endereços recebem uma página de erro e têm
os sockets recusados. Este computador (`localhost`, `127.0.0.1`, `::1`) é sempre
aceito, então uma lista errada nunca tranca o dono do lado de fora.

Um proxy ou agente de túnel neste computador ou em uma rede privada
(`127.0.0.0/8`, `::1`, `10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`,
`fc00::/7`) pode informar HTTPS com um único cabeçalho `X-Forwarded-Proto` e o
endereço do cliente com `X-Forwarded-For`; o
[adaptador de proxy ASGI](../../config/proxy.py) ignora esses cabeçalhos vindos
de qualquer outro par, além de esquemas duplicados ou separados por vírgula.
Quando um túnel não envia cabeçalho de esquema, um `Origin` do navegador igual ao
Host exato o estabelece. Veja [implantação](deployment.md) para proxies, Redis e
armazenamento.

## Executor de Delay do Blueprint

O host ASGI inicia automaticamente o executor de Delay. Daphne usa os hooks de
início/encerramento do reactor, inclusive no Runner habitual; outros hosts ASGI
precisam enviar eventos lifespan de início/encerramento. Importar Django ou
executar um comando de gerenciamento não inicia um agendador. O executor consulta
as entradas vencidas no banco a cada 250 ms e processa até 20 por passagem; a
execução pode ocorrer depois do prazo sob carga ou após indisponibilidade. Ele
não exige navegadores conectados, consultas HTTP, tarefas Redis ou um processo
iniciado separadamente.

Esperas pendentes ficam no SQLite configurado e sobrevivem ao reinício do
servidor. `GRAVEWRIGHT_AUTOMATION_WORKER_ENABLED=false` desativa o processamento
naquele processo sem descartar a fila. **Pausar automação** da cena conserva
somente as esperas daquela cena até retomar. O sinalizador de manutenção existente
do atualizador conserva a fila durante a verificação de saúde até confirmar ou
reverter a atualização. Aplique as migrações habituais antes
de iniciar o host; falhas de banco aparecem nos logs do servidor e geram novas
tentativas, sem fingir execução bem-sucedida. Veja
[Delay persistente](map-builder.md#delay-persistente) para cancelamento e cópia.

## Geração de tiles e imagens grandes

**Configurações → Mapas → Maior imagem de mapa** é o limite exato de pixels do
mapa. A proteção de cabeçalho do Pillow é elevada até pelo menos esse valor,
evitando um teto inferior sem relação com a configuração. Exceder qualquer
proteção informa um erro de limite de pixels. O tamanho do envio, os 500000
pixels por lado e a quantidade de tiles continuam valendo.

**Preparação de mapas** em Automático usa libvips quando disponível e Pillow nos
demais casos. Pillow sempre seleciona Pillow; libvips só pode ser salvo quando a
libvips está instalada. As dependências padrão e os instaladores nativos não
selecionam o extra opcional `vips`. Para um ambiente do código-fonte, instale com:

```bash
uv sync --locked --extra vips
```

Para manutenção interna de uma instalação nativa, use seu ambiente Python privado registrado; a `.venv` do checkout pode ser outro ambiente. Mantenha `--extra vips` nas sincronizações de dependências seguintes. Um `uv sync` exato sem esse argumento, uma reinstalação nativa ou a preparação de uma atualização gerenciada do núcleo seleciona as dependências padrão e pode remover ou omitir o extra. Verifique novamente a disponibilidade após essas operações; escolher libvips nas Configurações não a instala.

O Pillow decodifica o mapa inteiro, então prepara mapas de até 64 milhões de
pixels mesmo quando a maior imagem de mapa é maior; mapas maiores precisam da
libvips. Isso limita o tamanho de imagem aceito, não a memória residente:
decodificação, orientação, reamostragem e codecs também alocam memória. A
libvips processa mapas comuns em faixas, mas formatos, codecs e rotações EXIF
podem exigir memória adicional e espaço temporário em disco.

Apenas uma pirâmide de mapa é gerada por vez em cada processo do servidor, incluindo a decodificação. Workers separados ainda podem processar mapas simultaneamente. Os dois mecanismos produzem tiles WebP, sem perdas por padrão, com a mesma disposição de 512 pixels e tiles parciais nas bordas; os níveis reduzidos podem diferir porque os filtros de reamostragem são diferentes.

**Qualidade dos blocos do mapa** permite compressão com perdas para reduzir o
tamanho da transferência dos tiles, o que pode ajudar mesas servidas por uma
conexão com pouco upload. 0 (o padrão) mantém tiles sem perdas. Um número
inteiro de 1 a 100 grava os tiles de mapas enviados, importados e do Map Builder
como WebP com perdas nessa qualidade; a transparência é mantida. Mapas de cor
sólida continuam sem perdas. A configuração vale para mapas preparados depois de
salvá-la; tiles existentes não são recodificados. Compare o tamanho e a aparência
de um mapa representativo antes de escolher um valor: até 100 usa codificação
com perdas.

A geração nativa prepara a imagem-fonte e os tiles em `data/runner/tmp/` dentro da instalação. Um `GRAVEWRIGHT_RUNNER_ROOT` explícito altera a raiz das ferramentas, e um override Django de `FILE_UPLOAD_TEMP_DIR` tem prioridade para a área temporária dos tiles; caminhos relativos partem da raiz da instalação. A pasta deve permitir escrita e comportar a fonte, os tiles preparados e eventuais arquivos temporários dos codecs enquanto os tiles finais são gravados na mídia. Falhas de armazenamento ou de geração nativa permanecem erros do servidor, e tiles já gravados são removidos se o upload falhar. Consulte [implantação](deployment.md) para timeouts de upload síncrono e dimensionamento.

A política de segurança de conteúdo HTTP permite requisições genéricas da mesma origem, incluindo a inspeção de fontes pelo Firefox. Scripts, estilos, imagens, fontes, mídia e conexões mantêm diretivas explícitas. Objetos, frames, contextos de navegação filhos e manifestos são bloqueados explicitamente; workers ficam limitados à mesma origem.

## Configurações fixas no código

| Configuração | Comportamento atual |
| --- | --- |
| `DATABASES.default.TEST.NAME` | `data/test-gravewright.sqlite3`, independentemente de `GRAVEWRIGHT_DATABASE` |
| `GRAVEWRIGHT_HEARTBEAT_SECONDS` / `GRAVEWRIGHT_PRESENCE_TTL` | Heartbeat de 5 segundos / TTL de presença de 20 segundos |
| `DATA_UPLOAD_MAX_MEMORY_SIZE` | 8 MiB para tratamento de dados de requisição Django; não é limite universal de arquivos enviados |
| `SESSION_COOKIE_AGE` | 12 horas; dados de sessão ficam no banco |
| `TIME_ZONE` | `America/Sao_Paulo`, com datas que consideram fuso |
| `STATIC_ROOT` | `staticfiles/` na raiz do código; o Runner usa `staticfiles/` em sua pasta de estado |
| `MAILERS.default` | Backend de e-mail de console |

Corpos de autenticação têm limite separado de 16 KiB no middleware. Importações/exportações têm limites em `gravewright/administration/archives.py`. Uploads de mapa têm limites independentes de bytes, imagem decodificada e tiles gerados. Confira o código responsável antes de presumir que um limite governa todos os caminhos.

## Preferências da instância

`gravewright.administration.preferences` guarda o nome da instalação, o idioma
padrão, os canais de atualização e o conteúdo de privacidade no singleton
`HostSettings`, editados em **Configurações → Geral** e **Privacidade**. Inglês é
nativo; os outros idiomas vêm apenas dos pacotes de idioma compatíveis e
instalados. O instalador nativo instala o Translator oficial quando `pt-BR` ou
`es` é escolhido; sem conexão, continua em inglês e tenta de novo na próxima
inicialização. A escolha de idioma de cada usuário no Perfil tem prioridade sobre
o idioma padrão. Uma escolha cujo pacote não está instalado mostra inglês e é
mantida. Os textos de privacidade que ninguém editou acompanham o idioma de quem
lê. A retenção de pontos de restauração e de auditoria é aplicada
pelas operações que os criam, não por um agendador em segundo plano.

## Armazenamento do runtime dentro da instalação

O estado padrão permanece no projeto descompactado: `data/` para o banco, as
Configurações (`configuration.json`), logs, locks, assets coletados e coleções de
conteúdo; `data/runner/` para ferramentas gerenciadas, ambientes, caches e
arquivos temporários; `data/updates/` para transações de atualização e
recuperação. O launcher nativo e os serviços Python privados configuram o armazenamento dos
processos filhos antes de executar ferramentas. Nenhum padrão escolhe
configurações ou release ativa em AppData, HOME, XDG ou Library do macOS.

O aplicativo nativo de [Windows](windows-runner.md), [Linux](linux-runner.md) e
[macOS](macos-runner.md) prepara a configuração dentro da instalação e preserva
os caminhos existentes. Se faltar `.env`, o preparo privado cria o arquivo com
um novo segredo. A configuração comum acontece pela interface do launcher e do
VTT. Overrides explícitos para desenvolvimento/manutenção mantêm sua semântica:
`GRAVEWRIGHT_RUNNER_ROOT` escolhe ferramentas/caches, sem mudar banco ou uploads;
caminhos relativos partem da instalação. Uma pasta sem permissão de escrita gera
erro, sem fallback para perfis compartilhados. Comandos internos de uv/npm usam
[armazenamento local das ferramentas](upgrading.md#armazenamento-local-das-ferramentas).
