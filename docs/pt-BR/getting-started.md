# Primeiros passos

[Documentação](../README.pt-BR.md) · [English](../en/getting-started.md)

Para jogar localmente, baixe o **ZIP completo da sua plataforma na 0.4.1** pela
[página da release](https://github.com/Gravewright/gravewright/releases/tag/v0.4.1)
e confira o arquivo `.sha256` correspondente. Extraia em uma pasta gravável,
mantenha os arquivos do projeto juntos e abra o [launcher gráfico](launcher.md):

| Plataforma | Pacote | Abrir |
| --- | --- | --- |
| Windows x64 | `Gravewright-0.4.1-windows-x64.zip` | `Gravewright.exe` |
| Linux x86_64 | `Gravewright-0.4.1-linux-x86_64.zip` | `Gravewright.AppImage` |
| macOS Apple Silicon | `Gravewright-0.4.1-macos-arm64.zip` | `Gravewright.app` |
| macOS Intel | `Gravewright-0.4.1-macos-x86_64.zip` | `Gravewright.app` |
| Código-fonte / instalação manual | `Gravewright-0.4.1-django.zip` | Instalador da plataforma ou o fluxo de terminal abaixo |

Clique em **Preparar e iniciar**. As ferramentas e dependências ausentes são
baixadas; depois o VTT abre em `http://127.0.0.1:3000` por padrão. As próximas
execuções reutilizam o ambiente preparado. Use **Parar VTT** para encerrar o
servidor; fechar apenas o navegador o mantém ativo. Não é preciso instalar
Python ou Node antes.

O AppImage Linux exige x86_64, glibc 2.35+ e FUSE. O AppImage avulso também
precisa do código extraído ao lado dele; o ZIP da plataforma já contém ambos.
O instalador de terminal suporta outras configurações Linux, incluindo ARM64.
O macOS exige 13.5 ou superior; o preparo no Intel também exige as Command Line
Tools da Apple. Os pacotes nativos não têm assinatura e os de macOS não têm
notarização. Consulte [Linux](linux-runner.md), [macOS](macos-runner.md) ou
[Windows](windows-runner.md) para requisitos e alternativas pelo terminal.

Para uma instalação existente, siga [atualização](upgrading.md) antes de
substituir arquivos. As [notas da 0.4.1](../releases/0.4.1.md) cobrem desenho de salas,
spray de objetos, mapas procedurais, assets com créditos, a biblioteca e a
migração de metadados de imagens.

## Instalação manual pelo código-fonte

Use Python 3.14 ou superior, conforme [pyproject.toml](../../pyproject.toml). O código usa sintaxe do Python 3.14; interpretadores antigos não são suportados. Instale uv pelas [instruções oficiais](https://docs.astral.sh/uv/getting-started/installation/). Execute os comandos na pasta que contém `manage.py`, depois de definir o [armazenamento local das ferramentas](upgrading.md#armazenamento-local-das-ferramentas) nesse terminal. Os instaladores nativos fazem essa configuração automaticamente.

```bash
uv sync --locked
cp -n .env.example .env
uv run --locked python manage.py migrate
uv run --locked python main.py
```

`uv sync` inclui o grupo de dependências de desenvolvimento. O lock file fornece as versões reproduzíveis. Esse fluxo de terminal serve os recursos JavaScript e CSS existentes. Para recompilá-los, use o projeto npm em `gravewright/maps/frontend`, conforme [frontend](frontend.md); os instaladores de cada plataforma fazem essa preparação automaticamente. No CMD do Windows, substitua a cópia por `if not exist .env copy .env.example .env`.

## Primeiro acesso

Abra `http://127.0.0.1:3000`. Antes de existir um proprietário, `/setup` cria essa conta e inicia a sessão. Escolha nome, e-mail e senha com pelo menos 12 caracteres. Depois da configuração, `/register` cria participantes e `/login` autentica contas existentes.

O proprietário pode criar campanhas em `/inside`, convidar jogadores e entrar na mesa. Um mestre também pode escolher **Gerenciar campanha** no cartão da campanha para preparar sessões, diários, missões, relógios e pistas sem entrar na mesa. Os vínculos na campanha determinam permissões de mestre/jogador. Consulte o [guia do usuário](user-guide.md) e a [gestão de campanha](campaign-management.md).

Para acessar a administração separada do Django em `/admin/`:

```bash
uv run --locked python manage.py createsuperuser
```

Isso cria uma conta administrativa, não o proprietário do VTT. Não substitui `/setup`.

## Arquivos e configuração

O proprietário altera as opções da instalação em **Configurações**, salvas em
`data/configuration.json` ao lado do banco padrão. Elas se aplicam sem reiniciar.
Idioma e identidade da conta ficam em **Perfil**. O `.env` guarda porta, segredo
privado e integrações opcionais; reinicie após editá-lo. Variáveis do processo
têm prioridade; `${NAME}` no `.env` permanece literal. Consulte a
[referência de configuração](configuration.md).

O Runner gerado usa o `.env` do projeto e seus caminhos de banco/mídia, impondo seu perfil local de rede. Todo armazenamento padrão fica na pasta descompactada do projeto no Windows, Linux e macOS: `data/` para estado, logs e assets coletados, e `data/runner/` para ferramentas gerenciadas, ambientes e caches. O estado não é compartilhado pelo perfil do usuário do sistema operacional. `--data-dir` muda estado/logs/assets coletados; altere o `.env` para mudar o banco ou uploads. Antes de atualizar, faça backup conjunto do banco configurado, `configuration.json`, mídias, `.env` e extensões locais.

| Caminho | Finalidade |
| --- | --- |
| `.env` | Porta, segredo privado e integrações opcionais |
| `data/configuration.json` | Configurações da instalação; acompanha a pasta do banco quando seu caminho muda |
| `data/launcher/` | Preferências e logs do launcher gráfico |
| `data/gravewright.sqlite3` | Banco padrão da aplicação |
| `data/media/` | Uploads privados e pacotes de módulos instalados |
| `data/compendiums/` | Coleções do Runner em disco; configurações padrão do código-fonte usam `data/vtt/compendiums/` |
| `data/staticfiles/` | Assets coletados do Runner; implantação padrão do código-fonte usa `staticfiles/` na raiz |
| `data/runner/` | Ferramentas gerenciadas, ambientes, caches e arquivos temporários |
| `data/updates/` | Transações de atualização, releases e cópias de recuperação retidas |
| `data/test-gravewright.sqlite3` | Banco de testes Django |
| `test-results/` | Logs, relatórios e capturas de testes no navegador |

Se alterar os caminhos do banco ou dos arquivos, crie as pastas necessárias e conceda escrita à conta do serviço. O desenvolvimento local usa um processo ASGI e Channels em memória. Hospedagem pública e múltiplos processos precisam de configuração adicional; veja [implantação](deployment.md).

## Problemas comuns

| Sintoma | Verificação |
| --- | --- |
| Tabela ausente / `no such table` | Execute migrações no `GRAVEWRIGHT_DATABASE` correto |
| Campanhas antigas não aparecem | Confira o caminho; `db.sqlite3` na raiz não é o banco padrão configurado |
| Inicialização rejeita um valor | Confira a variável indicada; booleanos e limites são validados |
| Inicialização exige chave ou Redis | As configurações padrão do servidor com `DJANGO_DEBUG=false` exigem chave persistente e URL do Redis; os Runners gerados possuem um perfil local separado |
| Instalador ou Runner informa ferramentas preparadas ausentes | Execute novamente o instalador na pasta completa do projeto; o Runner gerado não instala ferramentas |
| Script Linux/macOS não abre | Execute o nome entre aspas com `bash` no terminal; veja no guia as permissões de execução e restrições de downloads do macOS |
| Login ou WebSocket falha atrás de um proxy | Preserve o host e a porta usados pelo navegador; encaminhe o esquema pelo proxy confiável e confira **Configurações → Rede**. Veja [implantação](deployment.md) |
| Opções antigas de rede no `.env` não têm efeito | Use **Configurações → Rede**; endereços aceitos e cookies HTTPS não usam mais `GRAVEWRIGHT_PUBLIC_ORIGIN` ou `DJANGO_SECURE_COOKIES` |
| Porta 3000 ocupada | Altere a porta nas **Configurações** do launcher; pelo terminal, use `GRAVEWRIGHT_PORT` |
| Alterações não chegam a outro processo | Configure todos os processos com a mesma camada Redis |
| Tabuleiro vazio ou falha de renderização | Confira console, disponibilidade de WebGL e erros de recursos/rede |

Para verificações de desenvolvimento e preparo do navegador, continue em [testes](testing.md).
