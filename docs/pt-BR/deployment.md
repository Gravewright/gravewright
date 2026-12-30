# Implantação e backups

[Documentação](../README.pt-BR.md) · [English](../en/deployment.md)

Este guia reúne referências técnicas para desenvolvedores e administradores de
servidores: proxy, armazenamento, diagnóstico e recuperação interna. A instalação,
configuração e operação para jogar usam o [aplicativo nativo](launcher.md).
Veja [Windows](windows-runner.md), [Linux](linux-runner.md) ou [macOS](macos-runner.md)
e leia [atualização e recuperação](upgrading.md) antes de atualizar para a 0.6.0.

## Rede, HTTPS e WebSockets

O Gravewright escuta em todas as interfaces de rede na `GRAVEWRIGHT_PORT` e atende qualquer endereço: um domínio, um IP da rede local, um túnel ou um proxy reverso. Páginas, formulários e sockets ainda precisam vir do endereço que os serviu: tokens CSRF ficam ligados à sessão, e o [SameOriginWebSocketMiddleware](../../gravewright/realtime/security.py) só aceita um socket quando o `Origin` do navegador tem o mesmo host e a mesma porta efetiva da requisição, e recusa uma página HTTP abrindo um socket que chegou por TLS. Isso também funciona com Daphne **4.2.3**, cujo escopo WebSocket omite `scheme`. O dono da instalação pode restringir os endereços aceitos em **Configurações → Rede**; este computador é sempre aceito. Veja [configuração](configuration.md#rede).

Atrás de um proxy reverso ou agente de túnel que termina TLS, o [TrustedProxySchemeMiddleware](../../config/proxy.py) restaura o esquema HTTP/HTTPS ou WS/WSS antes de encaminhar a requisição pelo roteador ASGI. Aceita exatamente um cabeçalho `X-Forwarded-Proto: http` ou `https` apenas quando o par conectado está neste computador ou numa rede privada (`127.0.0.0/8`, `::1`, `10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`, `fc00::/7`). Valores de origem não confiável, duplicados, separados por vírgula ou malformados mantêm o esquema original. Assim, Django reconhece HTTPS nas verificações CSRF, e os cookies passam a ser marcados como `Secure`.

WebSockets da mesa continuam exigindo uma origem válida e correspondente, sessão válida e autorização na campanha. Deixe a porta do Daphne acessível só ao proxy quando a instalação deve ser usada apenas por ele, ou liste o domínio público em **Configurações → Rede**.

## Configuração de execução

Use um checkout versionado e uma conta com escrita no banco e no armazenamento privado. Configure `DJANGO_SECRET_KEY` persistente e privada, `DJANGO_DEBUG=false` e a URL do Redis. As configurações da instalação, inclusive os endereços aceitos, são editadas no VTT pelo dono e ficam em `configuration.json`, ao lado do banco.

Antes de executar uv, configure o [armazenamento das ferramentas dentro da instalação](upgrading.md#armazenamento-local-das-ferramentas) no mesmo terminal. Gere a chave localmente e guarde em configuração protegida, mantendo-a entre reinicializações:

```bash
uv run --locked python -c 'import secrets; print(secrets.token_urlsafe(64))'
```

Não publique o valor gerado em issue, commit ou log compartilhado. Veja [configuração](configuration.md) para limites, caminhos e prioridade das variáveis.

```bash
uv sync --locked --no-dev
uv run --locked --no-dev python manage.py migrate --noinput
uv run --locked --no-dev python manage.py collectstatic --noinput
uv run --locked --no-dev python manage.py check --deploy
uv run --locked --no-dev daphne -b 127.0.0.1 -p 3000 config.asgi:application
```

Esses comandos pressupõem os valores de produção configurados e pastas existentes. `check --deploy` pode indicar decisões pendentes de configuração. Ele aponta como desligados o `Secure` dos cookies de sessão e CSRF e o HSTS: o Gravewright marca os cookies como `Secure` em cada resposta HTTPS, e o HSTS pertence ao endpoint TLS (veja o exemplo Nginx). Verifique também o endereço público conforme descrito abaixo. O último comando usa HTTP em loopback atrás do proxy TLS. A execução normal de `main.py` inicia o supervisor gerenciado e o Daphne; `main.py --dev` usa o `runserver` de desenvolvimento. A execução direta do Daphne acima deixa supervisão de processos e atualizações com o operador. `config.wsgi` não atende WebSockets. Mantenha o `--websocket-max-message-size` do Daphne no padrão de 1 MiB ou acima: mensagens de tempo real acima de 512 KiB viajam em partes que cabem nele (consulte a [arquitetura](architecture.md#comandos-tentativas-repetidas-e-revisões)).

## Proxy reverso Nginx

Para Nginx e Daphne no mesmo servidor, defina estes valores na configuração protegida da aplicação, junto com sua `DJANGO_SECRET_KEY` privada:

```dotenv
DJANGO_DEBUG=false
GRAVEWRIGHT_REDIS_URL=redis://127.0.0.1:6379/0
```

Para aceitar só o domínio público, adicione `vtt.example.com` em **Configurações → Rede → Somente estes endereços** depois do primeiro acesso.

Use o comando Daphne em loopback acima **sem `--proxy-headers`**. Essa opção substitui o endereço do par conectado antes da verificação do Gravewright e conflita com a confiança em proxies controlada pela aplicação. Endereços de cliente e esquemas encaminhados só são aceitos de pares neste computador ou numa rede privada, o que cobre um proxy no mesmo servidor ou numa rede de contêineres. Mantenha a porta interna do Daphne privada, para que só o proxy consiga se conectar a ela.

O exemplo Nginx abaixo pertence ao contexto `http`. Substitua domínio, arquivos existentes de certificado/chave e caminho absoluto do checkout antes de ativá-lo. O limite de 100 MiB no corpo da requisição é um exemplo operacional; ajuste aos uploads e à capacidade do servidor. As diretivas TLS e o upgrade WebSocket seguem o [guia HTTPS do Nginx](https://nginx.org/en/docs/http/configuring_https_servers.html) e o [guia de proxy WebSocket](https://nginx.org/en/docs/http/websocket.html).

```nginx
map $http_upgrade $gravewright_connection_upgrade {
    default upgrade;
    ''      close;
}

server {
    listen 80;
    server_name vtt.example.com;
    return 308 https://vtt.example.com$request_uri;
}

server {
    listen 443 ssl;
    server_name vtt.example.com;

    ssl_certificate /etc/letsencrypt/live/vtt.example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/vtt.example.com/privkey.pem;
    ssl_protocols TLSv1.2 TLSv1.3;

    client_max_body_size 100m;

    location /static/ {
        alias /srv/gravewright/staticfiles/;
    }

    location / {
        proxy_pass http://127.0.0.1:3000;
        proxy_http_version 1.1;
        proxy_set_header Host $http_host;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection $gravewright_connection_upgrade;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header Forwarded "";
        proxy_set_header X-Forwarded-Host "";
        proxy_set_header X-Forwarded-Port "";
        proxy_buffering off;
        proxy_read_timeout 300s;
        proxy_send_timeout 300s;
        add_header Strict-Transport-Security "max-age=31536000" always;
    }
}
```

`Host $http_host` preserva a porta usada pelo navegador; Nginx encaminha `Origin` sem alterações. O proxy substitui os valores de encaminhamento confiáveis, sem acrescentar dados enviados pelo cliente. Consulte a [configuração de cabeçalhos do proxy Nginx](https://nginx.org/en/docs/http/ngx_http_proxy_module.html#proxy_set_header). Para uma porta pública diferente de 443, inclua-a no listener TLS e no destino do redirecionamento; `Host $http_host` a repassa, então as origens continuam batendo. Adicione HSTS só para um domínio que nunca é servido por HTTP simples.

Nginx redireciona HTTP para HTTPS; este checkout não ativa o redirecionamento SSL global do Django. Instale um certificado válido e configure sua renovação, valide a configuração com `nginx -t` e recarregue Nginx pelo gerenciador de serviços. Após alterações, confira login, cookies de sessão/CSRF com Secure, o cabeçalho HSTS vindo do proxy e conexão autenticada da mesa com status `101` por WSS. Verifique duas sessões e a rejeição de origem WebSocket externa. O teste automatizado de TLS direto e proxy está descrito em [testes](testing.md).

## Arquivos estáticos e armazenamento privado

Sirva `/static/` a partir de `staticfiles/`, gerado por `collectstatic`. Recursos atendidos por views próprias, inclusive módulos de frontend, continuam dependendo das rotas da aplicação. Com debug desativado, o Django não serve automaticamente os arquivos coletados pelo handler estático de desenvolvimento.

Mantenha `MEDIA_ROOT` privado: mapas, PDFs, diários, áudio, cartas e pacotes de módulos são atendidos por rotas protegidas. Um alias público `/media/` ignoraria as verificações. Faça backup do armazenamento junto com o banco, incluindo anexos retidos pelo histórico de diários excluídos. Coleções opcionais no `GRAVEWRIGHT_CONTENT_ROOT` configurado também precisam de backup: configurações padrão usam `data/vtt/compendiums/`, enquanto o runtime nativo usa `data/compendiums/`.

Configure limites de upload e timeouts do servidor externo. O limite padrão de bytes de mapa é 50 GiB, enquanto pixels decodificados, dimensões e quantidade de tiles têm limites separados; aceitar muitos bytes não significa que haverá memória suficiente para processar o arquivo.

### Uploads de mapas grandes

A geração do mapa continua síncrona dentro da requisição de upload. Ela executa fora do loop de eventos, mas um mapa grande ou a espera por outro mapa pode ultrapassar o timeout de resposta do proxy reverso. Dimensione `proxy_read_timeout` com base nos tempos de processamento observados; os `300s` do exemplo não garantem o processamento de qualquer imagem. Um timeout do proxy pode desconectar quem enviou o arquivo enquanto o servidor continua processando; confira a lista de cenas antes de tentar novamente.

Para mapas maiores, instale as dependências opcionais do libvips no ambiente que executa o servidor e aumente **Configurações → Mapas → Maior imagem de mapa** somente conforme necessário. Nos comandos de implantação por código-fonte acima, use `uv sync --locked --no-dev --extra vips`; mantenha o extra nas sincronizações seguintes. Os instaladores nativos e a preparação de atualizações gerenciadas selecionam as dependências padrão sem esse extra. Escolha **Preparação do mapa → libvips** somente após instalá-lo; as Configurações rejeitam libvips indisponível. **Automático** recorre ao Pillow, cujo teto separado é de 64 milhões de pixels. Consulte [configuração](configuration.md#geração-de-tiles-e-imagens-grandes) antes de aumentar qualquer teto.

A geração é serializada por processo; vários workers ASGI ainda podem somar uso de memória e disco. Libvips processa mapas comuns em faixas, enquanto rotações e alguns codecs exigem recursos adicionais. Reserve espaço com permissão de escrita em `data/runner/tmp/` dentro da instalação para a fonte codificada, o conjunto completo de tiles preparados e os arquivos temporários nativos, além do armazenamento final de mídia. Overrides explícitos da raiz do Runner ou da pasta temporária de uploads Django mantêm a prioridade documentada. Meça formatos, transparências e orientações representativos no servidor de destino antes de elevar limites; essa mudança não acrescenta processamento em segundo plano nem uma cota global de memória.

## Esperas persistentes do Blueprint

A aplicação ASGI inicia automaticamente o executor de Delay quando o reactor do
Daphne começa. Isso inclui o aplicativo nativo; não exige comando separado nem
navegador conectado. Outros hosts ASGI precisam ativar lifespan de início e
encerramento. WSGI não fornece esse ciclo de vida. Comandos comuns de
gerenciamento do Django não iniciam o executor. O sinalizador de manutenção
existente do atualizador conserva a fila durante a verificação de saúde do
servidor até confirmar ou reverter a atualização.

Aplique as migrações antes da inicialização. Continuações pendentes ficam no
mesmo banco privado da cena, sobrevivem ao reinício dos processos e ficam
disponíveis ao vencer o prazo. Automação pausada na cena as conserva pendentes
até retomar. O executor consulta a cada 250 ms, em lotes de 20; a execução depende
da carga e da disponibilidade. O encerramento aguarda a transação atual terminar.
Se o processo terminar durante uma transação, a continuação não gravada permanece
pendente para uma tentativa futura. Consulte os logs do servidor para falhas de
banco e **Automação → Aguardando** para trabalho pendente.

Cada processo ASGI pode manter seu executor; transações do banco serializam a
tomada das tarefas e os efeitos, evitando aplicação duplicada entre executores
concorrentes. `GRAVEWRIGHT_AUTOMATION_WORKER_ENABLED=false` desativa o executor
daquele processo sem apagar esperas. Exportações, snapshots e clones de campanha
omitem continuações pendentes; um backup completo do banco as inclui. Assim, um
banco restaurado pode retomar trabalho vencido na inicialização. Use a opção de
executor desativado ao inspecionar uma cópia de recuperação, antes de ativar sua
automação de forma intencional. Veja
[configuração](configuration.md#executor-de-delay-do-blueprint) e
[Delay persistente](map-builder.md#delay-persistente).

## Vários processos

Todos os workers precisam compartilhar banco, arquivos, chave secreta, configuração de confiança dos módulos e camada Redis. As configurações padrão do servidor exigem `GRAVEWRIGHT_REDIS_URL` com debug desativado, mesmo em um único processo. O executor local possui um perfil separado e não pode ser usado para essa implantação. Channels em memória não entrega eventos entre workers.

SQLite é o banco configurado e usa transações `IMMEDIATE`. O log de escrita antecipada (`DATABASE_JOURNAL_MODE=wal`, o padrão) deixa os leitores continuarem enquanto um escritor confirma; os escritores continuam se revezando. Uma transação que segura o lock de escrita, ou espera por ele, por `GRAVEWRIGHT_DATABASE_SLOW_MS` ou mais registra um aviso em `gravewright.database` com a operação e o código que a abriu, para que o escritor por trás das esperas de outras operações apareça no log do servidor. O WAL mantém arquivos `-wal` e `-shm` ao lado do banco: eles fazem parte dele, então mantenha-os junto com o arquivo do banco sempre que ele for copiado ou movido, e nunca os apague com um servidor rodando. O WAL exige um sistema de arquivos local; para um banco numa pasta de rede, defina `DATABASE_JOURNAL_MODE=delete`. Redis entrega eventos; não substitui o banco nem mantém um registro durável da partida. Vários processos ainda compartilham a disputa por escrita do SQLite; o código não fornece configuração PostgreSQL nem afirma suportar armazenamento distribuído horizontalmente. Dimensione com base em cargas observadas.

Use um gerenciador de serviços para supervisionar ASGI e Redis, guardar logs e encerrar processos adequadamente. Após mudanças de hospedagem, teste duas sessões, visibilidade de mestre/jogador, uploads, reconexão WebSocket e reinício de workers.

## Backup e restauração

Exportações são pacotes portáveis de conteúdo; snapshots são pontos de recuperação da campanha. Exportações completas, cópias e snapshots incluem relógios, pistas, preparação de sessões, cronologia, metadados do painel, histórico/lixeira de diários com anexos retidos e o que os módulos guardam na mesa (`api.storage.table` e as coleções deles). Importações portáveis remapeiam referências, sem criar membros na campanha nem restaurar permissões dos usuários de origem. Snapshots restauram painéis somente de mestres atuais. Pacotes antigos sem metadados de preparação ou dados de módulos preservam o que já existe no destino. Consulte [gestão de campanha](campaign-management.md) para as regras de seleção/painel e [archives.py](../../gravewright/administration/archives.py) para o grafo de conteúdo.

Nenhum formato é um backup completo da instância: contas de usuário, configurações do host, pacotes instalados, armazenamento de cada usuário nos módulos, recibos de comandos e esperas pendentes do Blueprint ficam fora dos pacotes portáveis. Um backup completo de banco/mídia os inclui. Anexos da lixeira continuam ocupando armazenamento privado até serem liberados pela limpeza do histórico; não remova esses arquivos manualmente.

Para um backup completo consistente:

1. Interrompa escritas, incluindo todos os processos ASGI e processos de manutenção.
2. Copie o banco SQLite configurado e arquivos journal/WAL associados, se existirem, o arquivo de Configurações `configuration.json` ao lado dele, toda a mídia privada, coleções opcionais e configurações/chaves de confiança necessárias. Também é possível usar a operação de backup do SQLite, coordenada com a cópia dos arquivos.
3. Registre a versão correspondente do código, o lock file e as licenças. Proteja segredos separadamente e restrinja acesso ao backup.
4. Restaure primeiro em uma pasta separada, ajustando os caminhos. Verifique login, uma campanha, uploads representativos e módulos antes de direcionar usuários para ela.

Não copie somente `db.sqlite3` da raiz nem restaure código antigo sobre banco já migrado para uma versão nova. Teste rollback com banco e arquivos correspondentes, sem presumir que migrações sejam reversíveis.

## Atualizações e serviços opcionais

Ao atualizar o pacote publicado 0.1.1 pela Administração, o supervisor antigo
continua executando. Para essa versão histórica, consulte as notas da 0.1.2; para a versão atual,
execute o novo instalador usando a mesma pasta de dados pessoais. Essa troca
única habilita a nova substituição de arquivos. Preserve os dados
pessoais e a pasta `updates` durante a transição.

A descoberta usa `GRAVEWRIGHT_RELEASES_REPOSITORY`, com padrão `Gravewright/gravewright`; um valor vazio a desativa. Artefatos Django compatíveis exigem metadados SHA-256. Depois da transição obrigatória para o runtime nativo, instalações gerenciadas aplicam atualizações compatíveis pela Administração, com substituição de arquivos, migrações, reinício e recuperação. Servidores ASGI iniciados diretamente exigem atualização pelo operador.

O marketplace usa catálogo HTTPS e arquivo local de chaves públicas Ed25519 confiáveis. URL vazia deixa a descoberta online sem configuração. Revise autores e código antes de instalar módulos, pois executam na origem da aplicação. Veja [módulos](modules.md).

O e-mail usa o backend de console do Django. Texto e publicação da política de privacidade são administrados pelo operador; ativar uma opção não fornece política preenchida nem serviço de e-mail. Considere também licenças das dependências, servidor Redis, navegador e imagem de contêiner efetivamente distribuídos; consulte [avisos de terceiros](../../THIRD_PARTY_NOTICES.pt-BR.md).

### Atualizações pela interface: Windows, Linux e macOS

A primeira passagem da 0.4.0 ou anterior para a 0.4.1 exige o pacote completo da
plataforma, com backup conjunto e preservação dos dados: o atualizador antigo
exige os instaladores públicos removidos. Siga [atualização](upgrading.md).
Depois da transição, inicie pelo launcher nativo. Seu runtime Python privado
ativa o supervisor de atualização e recuperação; não há launcher Runner gerado.
O binário gráfico é preservado nas atualizações de código e só é substituído
com o pacote completo e o aplicativo fechado.

Em Administração → Atualizações, verifique a versão e clique
em **Instalar atualização**. O download, validação SHA-256,
preparação de dependências, backup, migrações, reinício e recuperação são
controlados por essa tela nos três sistemas operacionais. A modal de progresso
mostra a etapa confirmada e o tempo decorrido. A porcentagem do download usa
os bytes recebidos; as outras etapas usam um indicador de atividade.
Mantenha o launcher nativo aberto durante a instalação. As conexões de mesa são
interrompidas durante a troca; as consultas ficam mais espaçadas enquanto
o servidor está indisponível e pausam com a página oculta ou sem conexão.
A página recarrega após o servidor confirmar que a versão esperada está rodando.

O payload interno `Gravewright-VERSAO-django.zip` deve ter digest SHA-256 publicado no
GitHub, versão superior e os arquivos do supervisor. O repositório padrão é
`Gravewright/gravewright`; uma configuração explicitamente vazia desabilita a
consulta. A release inicial `0.1.0-alpha.0`, anterior ao supervisor, não pode
aplicar atualizações: é necessário distribuir este inicializador atualizado
para habilitar o fluxo da interface nessa instalação antiga.

A atualização substitui os arquivos na pasta original do projeto, incluindo serviços Python privados e assets. Arquivos da versão anterior que não existem na release nova são removidos. `.env`, ambientes Python, caches e diretórios de dados/extensões locais são preservados. As dependências da versão nova são preparadas isoladamente antes da substituição.

A opção **Manter cópia .old para rollback** vem marcada. Após o sucesso, a pasta `retained/` do atualizador guarda o código anterior e os snapshots correspondentes em `.gravewright-rollback`. O nome vem da pasta de instalação: por exemplo, `data/updates/retained/gravewright.old` para uma instalação nativa extraída como `gravewright`; colisões acrescentam um identificador único. A execução normal por `main.py` usa `data/updates/<installation-hash>/retained/`. Use o caminho real registrado pela instalação, em vez de construí-lo pela versão de destino. Desmarcar elimina a cópia temporária após o sucesso. Durante a instalação sempre existe recuperação temporária: falhas de migração, substituição ou inicialização restauram código, inicializadores e dados. Uma transação interrompida é recuperada na próxima inicialização.

Somente para manutenção interna, pare o VTT pelo launcher e use o Python
registrado da instalação para restaurar uma cópia retida. Este é um procedimento
de recuperação para desenvolvedores, não um comando de instalação ou execução:

```bat
"CAMINHO_DO_PYTHON\python.exe" -X utf8 scripts\rollback_update.py "data\updates\retained\gravewright.old"
```

A restauração também retorna banco e mídia ao momento do backup; alterações feitas depois dele serão perdidas. Preserve a pasta de estado e os ambientes de atualização junto da cópia `.old`, pois ela referencia o Python anterior. Checkouts Git com alterações locais continuam bloqueados contra atualização. Não execute outro servidor contra o mesmo banco durante atualização ou restauração.

O runtime nativo guarda versões, backups e `update.log` em `data/updates/` dentro da
pasta descompactada. O inicializador por `main.py` também mantém seu estado em
`data/updates/` dentro do projeto, no Windows, Linux e macOS. Nenhum estado padrão
do atualizador é compartilhado em AppData, HOME ou XDG. Preserve `data/` e reserve
espaço para os ambientes e as cópias `.old` retidas.

O workflow `Automatic updates` testa Windows, Linux e macOS nativamente.
Para reproduzir, execute `uv run python tests/e2e/automatic_updates.py` e
`uv run python tests/e2e/automatic_updates.py --runner`; ambos usam dados
temporários, HTTPS local e falhas deliberadas de migração e inicialização.
