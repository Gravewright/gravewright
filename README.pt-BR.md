# Gravewright VTT

[English](README.md) · [Português (Brasil)](README.pt-BR.md)

[Site](https://gravewright.com/pt-br.html) · [Demo no navegador](https://gravewright.com/play/) · [Downloads](https://github.com/Gravewright/gravewright/releases/latest) · [Wiki de uso](https://gravewright.com/wiki/pt-BR/)

> **Software em Alpha.** Recomendado para testes, preparação e sessões experimentais.
> Campanhas longas ainda não são recomendadas. Faça backups antes de atualizar.

Gravewright é uma mesa virtual que você pode hospedar para jogar RPG pelo navegador. Este repositório contém a implementação em Django: páginas renderizadas com Jinja2, interações com Datastar, tabuleiro JavaScript/PixiJS e WebSockets com Django Channels.

A versão atual do projeto é **0.4.1**, uma prévia alpha. O código inclui campanhas, mapas e cenas, fichas independentes por sistema e o PDF System integrado, tokens, chat e dados, diários e missões, relógios de progresso e pistas, mapas mentais colaborativos, áudio, cartas, combate, compêndios e módulos de navegador e apps Django confiáveis instaláveis. Regras e tipos de documento pertencem aos provedores de cada sistema. O [guia de uso](docs/pt-BR/user-guide.md) apresenta os principais fluxos e as limitações atuais; consulte os [identificadores da versão](docs/pt-BR/development.md#identificadores-da-versão) para os nomes de pacotes e tags.

## Preparação da campanha e jogo

| Ferramenta | O que permite fazer |
| --- | --- |
| [Diários e referências](docs/pt-BR/journals.md) | Organizar páginas em capítulos e subcapítulos independentes e vincular fichas, diários, missões e outros recursos no texto, respeitando as permissões de cada destino |
| [Gestor de campanha](docs/pt-BR/campaign-management.md) | Abrir **Gerenciar campanha** antes de entrar na mesa. Usar documentos, biblioteca de arquivos, fichas e ferramentas de cena nativos, com painel pessoal, planejador de sessões, cronologia/calendário, colunas de missões, conexões, prévia de jogador e histórico/lixeira de diários |
| [Relógios de progresso](docs/pt-BR/clocks.md) | Acompanhar objetivos por segmentos na mesa e no gestor, com escopo de campanha/cena, controle de público, alteração opcional de progresso por jogadores e exibição fixada |
| [Pistas](docs/pt-BR/clues.md) | Preparar descobertas e notas privadas do mestre; revelar o conteúdo aos jogadores quando o progresso da descoberta for concluído |
| [Mapas mentais](docs/pt-BR/mindmaps.md) | Organizar tópicos na mesa e no gestor, conceder edição a jogadores selecionados e vincular 37 tipos de recursos conforme as permissões atuais |
| [PDF System](docs/pt-BR/pdf-system.md) | Mapear campos de texto, número e checkbox sobre um PDF não editável; vincular campos às barras do token, criar rolagens e cálculos salvos e reutilizar mapeamentos |
| [Map Builder](docs/pt-BR/map-builder.md) | Criar mapas editáveis, adotar cenas existentes compatíveis, sincronizar edições da mesa e conectar mecanismos de Objetos Inteligentes às ferramentas nativas, relógios, pistas e mapas mentais |
| [Universal VTT](docs/pt-BR/universal-vtt.md) | Importar mapas `.uvtt`, `.dd2vtt` e `.df2vtt` como cenas nativas ou projetos editáveis do Builder, com avisos de aproximações e limites do formato |

O gestor e a mesa compartilham os registros da campanha. Preparação exclusiva do
mestre, pistas não descobertas e documentos privados são filtrados no servidor.
Um vínculo com cena ou documento não concede permissão ao destino. Os guias
explicam autorização, edição concorrente e comportamento dos backups.

## Instalar e executar localmente

O Gravewright **0.4.1** amplia o [Map Builder](docs/pt-BR/map-builder.md):

- Desenhe salas com seis formatos, chão e paredes editáveis; espalhe objetos com
  quantidade e espaçamento ajustáveis.
- Gere masmorras com salas curvas, cavernas orgânicas, cidades conectadas e
  florestas distribuídas por toda a grade, com capacidade e opções por tipo.
- Use painéis recolhíveis, modo somente mapa, favoritos, imagens recentes e
  coleções para organizar a biblioteca e os materiais procedurais.
- Instale opcionalmente 985 imagens top-down com créditos, ou pacotes de imagens
  fornecidos por módulos. As licenças ficam no instalador e nos
  [avisos de terceiros](THIRD_PARTY_NOTICES.pt-BR.md); 2-Minute Tabletop permanece
  fora da distribuição enquanto a autorização está pendente.

Veja as [notas completas da 0.4.1](docs/releases/0.4.1.md#português).

Baixe o ZIP completo da plataforma na [release 0.4.1](https://github.com/Gravewright/gravewright/releases/tag/v0.4.1),
confira o SHA-256 e extraia para uma pasta gravável. Abra o launcher ao lado dos
arquivos do projeto e clique em **Preparar e iniciar**.

| Plataforma | Launcher gráfico | Alternativa de terminal |
| --- | --- | --- |
| Windows x64 | `Gravewright.exe` | [Instalador e Runner Windows](docs/pt-BR/windows-runner.md) |
| Linux x64 | `Gravewright.AppImage` | [Instalador e Runner Linux](docs/pt-BR/linux-runner.md), também ARM64 |
| macOS Intel / Apple Silicon | `Gravewright.app`, conforme sua arquitetura | [Instalador e Runner macOS](docs/pt-BR/macos-runner.md) |

O [launcher](docs/pt-BR/launcher.md) mostra progresso, inicia e para o servidor,
abre logs e oferece verificação e reparo. Mantenha a pasta extraída completa.
A primeira preparação precisa de internet para dependências ausentes;
ferramentas, caches, preferências e campanhas ficam dentro dessa pasta.
O AppImage exige glibc 2.35+ e FUSE. O macOS exige 13.5+; a preparação no Intel
exige também as Command Line Tools da Apple. Os pacotes não têm assinatura e
os de macOS ainda não têm notarização.

O ZIP de código **`Gravewright-0.4.1-django.zip`** inclui os três instaladores de
terminal e continua sendo o pacote usado pelo atualizador gerenciado. Instalações
existentes podem usar **Administração → Atualizações**. Pare o VTT e faça backup
conjunto de `.env`, `data/` e extensões locais antes de atualizar; preserve esses
caminhos na substituição manual. Execute o instalador ou a atualização gerenciada
para aplicar a migração de metadados de imagens e as migrações anteriores pendentes.
Depois, recarregue as abas. Veja [atualização e recuperação](docs/pt-BR/upgrading.md).

A maioria das preferências da instalação fica em **Configurações** e
`data/configuration.json`; o Runner migra valores reconhecidos do `.env` antigo
com uma cópia privada para recuperação. As configurações de cada mesa continuam
na própria mesa. O servidor escuta em todas as interfaces; revise as
[configurações de rede e hospedagem](docs/pt-BR/deployment.md) antes de convidar jogadores.

Comece pelo [Map Builder](docs/pt-BR/map-builder.md) para mapas editáveis e pelo
[Universal VTT](docs/pt-BR/universal-vtt.md) para importações suportadas. O
[guia do assistente](docs/pt-BR/mcp.md) explica modelos externos, permissões MCP,
importação de imagens e o fluxo opcional com ComfyUI.

## Executar localmente pelo terminal

Requisitos: **Python 3.14 ou superior**, [uv](https://docs.astral.sh/uv/) e navegador moderno com WebGL. As configurações padrão do servidor exigem Redis quando `DJANGO_DEBUG=false` e sempre que vários processos ASGI precisarem se comunicar. Os Runners gerados usam um perfil local separado; seus instaladores administram Node.js/npm para preparar o frontend. O fluxo de terminal abaixo serve os recursos versionados; recompilá-los ou executar testes JavaScript exige Node.js.

Na pasta do código-fonte, configure primeiro o [armazenamento local das ferramentas](docs/pt-BR/upgrading.md#armazenamento-local-das-ferramentas) no terminal. Os instaladores nativos fazem isso automaticamente.

```bash
uv sync --locked
cp -n .env.example .env
uv run --locked python manage.py migrate
uv run --locked python main.py
```

O comando de cópia preserva um `.env` existente. Acesse **http://127.0.0.1:3000** e use `/setup` para criar o primeiro proprietário do VTT. As contas seguintes são cadastradas como participantes. `createsuperuser` concede privilégios administrativos do Django; não cria o proprietário do VTT.

O banco padrão é `data/gravewright.sqlite3`; uploads privados e módulos instalados ficam em `data/media/`. O `db.sqlite3` na raiz não é o banco padrão configurado. Mantenha `.env` e dados de execução fora do controle de versão.

Veja [primeiros passos](docs/pt-BR/getting-started.md) para requisitos, primeiro acesso e solução de problemas. Para HTTPS público e WebSockets seguros, siga o guia de [implantação e backups](docs/pt-BR/deployment.md), incluindo o exemplo de proxy Nginx e as configurações de rede.

## Para desenvolvedores

Comece pelo [índice da documentação](docs/README.pt-BR.md), pela [arquitetura](docs/pt-BR/architecture.md) e pelo [mapa do código](docs/pt-BR/code-map.md).

| Área | Por onde começar |
| --- | --- |
| Inicialização, configuração e rotas | `main.py`, `manage.py`, `config/` |
| Fachada pública Python | `api/` |
| Regras de negócio e persistência | `gravewright/<domínio>/services.py`, `models.py` |
| Autenticação WebSocket e despacho de comandos | `gravewright/realtime/` |
| Composição da mesa e código do navegador | `gravewright/table/`, `gravewright/maps/frontend/` |
| Módulos, contratos e SDK | `gravewright/modules/` |
| Cenários de regressão no navegador | `tests/e2e/` |

O [guia de APIs](docs/pt-BR/api.md) distingue chamadas Python, rotas HTTP e contratos WebSocket/do navegador. O [guia de módulos](docs/pt-BR/modules.md) explica manifestos, verificação de pacotes, ciclo de vida e exemplos. O [guia de frontend](docs/pt-BR/frontend.md) apresenta os recursos estáticos, a renderização e os contratos gerados.

Sistemas que usam `system.combat`, `content.compendiums` ou a API de modais de módulos exigem **VTT 0.2.1 ou superior**. São capacidades adicionais do host; o SDK de navegador permanece **1.0.0**, e uma faixa de SDK isolada não comprova suporte em versões antigas do VTT. Sistemas e seu conteúdo são distribuídos separadamente. Confira o guia de instalação e os requisitos de host de cada pacote no [Marketplace](https://github.com/Gravewright/marketplace).

Verificação rápida:

```bash
uv run --locked python manage.py check
uv run --locked python manage.py test config gravewright --noinput
node --test tests/modules/*.test.mjs tests/effects/*.test.mjs
```

O executor de testes Django usa `data/test-gravewright.sqlite3`; `--noinput` permite substituir esse banco de testes. Não execute suítes simultâneas contra ele. Veja [testes](docs/pt-BR/testing.md) para a suíte JavaScript completa, ambiente controlado e cenários Playwright.

## Contribuir

Leia [CONTRIBUTING.pt-BR.md](CONTRIBUTING.pt-BR.md) e o [guia de desenvolvimento](docs/pt-BR/development.md). Inglês é o idioma principal da documentação, com guias correspondentes em português. Comentários e docstrings usam inglês. O idioma base da aplicação é inglês; o módulo oficial [Translator](https://github.com/Gravewright/translator) oferece idiomas instaláveis, incluindo português e espanhol. Módulos e sistemas registram seus catálogos privados pela API de tradução do host. Conteúdo criado pelos usuários preserva o texto original.

Relate problemas comuns nas issues do repositório, com passos para reproduzir e versões relevantes. Para vulnerabilidades, siga [SECURITY.pt-BR.md](SECURITY.pt-BR.md).

## Licença

O código próprio e a documentação do Gravewright usam **GNU GPL versão 3 somente (`GPL-3.0-only`)**, com a [permissão para módulos independentes](LICENSE-EXCEPTION.pt-BR.md) prevista na seção 7. Módulos de terceiros escritos de forma independente podem usar **qualquer licença, inclusive proprietária**, utilizando ou não as APIs fornecidas. Cópias e modificações do núcleo continuam sujeitas à GPL-3.0-only; chamar uma cópia do núcleo de módulo não muda sua licença.

Leia a [política de licenciamento](LICENSING.pt-BR.md), o [texto original da GPLv3](LICENSE) e os [avisos de terceiros](THIRD_PARTY_NOTICES.pt-BR.md). Dependências, recursos herdados e conteúdo fornecido pelos usuários preservam seus próprios termos aplicáveis.
