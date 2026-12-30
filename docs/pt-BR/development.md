# Desenvolvimento

[Documentação](../README.pt-BR.md) · [English](../en/development.md)

## Encontre a camada responsável

Leia a [arquitetura](architecture.md) e o [mapa do código](code-map.md) antes de alterar fluxos entre domínios. Os arquivos `services.py` concentram autorização, validação e persistência. Views traduzem requisições/respostas HTTP; consumers WebSocket traduzem mensagens recebidas, enquanto o despacho em tempo real publica alterações confirmadas. Mantenha regras nos serviços para que entradas Python e do navegador compartilhem as verificações.

Use a [API](api.md) pública ao integrar com o núcleo. Um contexto Python identifica o chamador, mas não concede autorização. Escritas diretas no ORM servem para migrações/fixtures controladas; no fluxo normal podem ignorar permissões, revisões, limpeza de arquivos e notificações dos serviços.

Em mutações, confira as convenções de transação, ID de requisição e versão esperada. Preserve o comportamento de repetição e publique estado confirmado. Snapshots para jogadores e transmissão devem excluir dados ocultos no servidor, sem depender apenas de escondê-los no DOM.

## Fluxo comum

Este fluxo é interno para colaboradores e testes. Usuários instalam, configuram
e executam pelo [aplicativo nativo](launcher.md). Para trabalhar em um checkout,
use Python 3.14 ou superior e uv, configure primeiro o
[armazenamento local das ferramentas](upgrading.md#armazenamento-local-das-ferramentas)
e preserve qualquer `.env` existente. Um arquivo novo pode ser criado a partir de
`.env.example`; não o publique nem o compartilhe com fixtures.

```bash
uv sync --locked
uv run --locked python manage.py migrate
uv run --locked python main.py
```

Edite o serviço responsável e suas views/templates/frontend conforme necessário. Crie teste de regressão para a regra ou o limite alterado e execute as [suítes pertinentes](testing.md). Alterações apenas documentais geralmente precisam de revisão de links/exemplos e verificações focadas, sem novos testes que repitam o texto.

Para mudanças de modelos:

```bash
uv run --locked python manage.py makemigrations
uv run --locked python manage.py migrate
uv run --locked python manage.py makemigrations --check --dry-run
```

Revise migrações geradas antes de aplicá-las a dados importantes. Labels de apps e nomes de modelos também participam dos arquivos portáveis de campanha. Uma mudança de esquema pode exigir testes de importação/exportação e snapshots além dos testes de modelos.

## Contratos e recursos do navegador

O registro do navegador é gerado de `gravewright/modules/contracts/frontend.json`:

```bash
uv run --locked python scripts/generate_frontend_api.py
```

Inclua no mesmo commit o contrato-fonte e `gravewright/modules/static/gravewright_modules/frontend-contract.js`. O bloco `modules` declara as áreas, os comandos e os limites da [API de módulos](module-api.md); [contracts/schemas/manifest.json](../../gravewright/modules/contracts/schemas/manifest.json) descreve o manifesto de um pacote. Veja [módulos](modules.md) e [frontend](frontend.md) antes de alterá-los.

O frontend usa módulos JavaScript nativos. Deixe explícita a limpeza de listeners, timers, objetos de renderização e tarefas assíncronas. Alguns bundles de terceiros têm metadados próprios de build; reconstruí-los é separado de iniciar o Django. Preserve avisos de licença e atualize os [avisos de terceiros](../../THIRD_PARTY_NOTICES.pt-BR.md) ao trocar um bundle.

## Convenções da documentação

Os guias em inglês ficam em `docs/en/`; os portugueses usam o mesmo nome em `docs/pt-BR/`. Cada guia aponta para o índice e sua tradução. Use links relativos para funcionar em forks e cópias baixadas. Não inclua caminhos absolutos de um desenvolvedor nem presuma uma URL de repositório não configurada.

Explique por que o código existe, suas responsabilidades e restrições. Mantenha comentários próximos do limite explicado. Em funções públicas importantes, documente identificadores/payloads aceitos, retornos, efeitos colaterais e erros do domínio. Preserve explicações úteis; não adicione comentário redundante a cada atribuição.

Os documentos da gramática de dados são mantidos junto à implementação. Os novos guias devem apontar para essas referências sem duplicar regras de sintaxe que possam divergir.

## Identificadores da versão

A versão atual do projeto é **0.6.0**. Os manifests da aplicação e a release usam estes identificadores, seguindo os formatos exigidos por cada ferramenta:

| Local | Identificador |
| --- | --- |
| Nome público completo | `Gravewright 0.6.0 — Alpha` |
| Versão da aplicação e do runtime privado | `0.6.0` |
| Projeto Python e `uv.lock` | `0.6.0` |
| Pacote frontend, package lock e API de atualização | `0.6.0` |
| Tag da release | `v0.6.0` |
| Payload interno de atualização gerenciada | `Gravewright-0.6.0-django.zip` |

[`pyproject.toml`](../../pyproject.toml) é a fonte da versão instalada. [`gravewright/version.py`](../../gravewright/version.py) deriva o identificador público e o rótulo; mantenha os metadados do pacote frontend alinhados ao alterá-la. Versões dos contratos de API/SDK e de módulos de terceiros têm ciclos independentes.

A versão `0.6.0` segue a convenção `stable` de descoberta para identificadores numéricos; o projeto permanece em Alpha. Administração mostra o nome completo da versão, sem seletor de canal. Preferências de canal existentes são preservadas; a compatibilidade da API de módulos muda nesta versão. A versão `0.6.0` é maior que `0.3.10`, mas menor que a antiga `3.0.1`, numerada incorretamente. Instalações que informam `3.0.1` precisam de instalação ou migração manual após backup conjunto de código, configuração, banco e mídias; confira primeiro a compatibilidade do esquema em uma cópia descartável. Não execute código antigo contra um banco mais novo para forçar uma redução de versão. Preserve as notas históricas como histórico. Veja as [notas da 0.6.0](../releases/0.6.0.md) e o [guia de atualização](upgrading.md) para mudanças e migrações necessárias.

O SDK tem um número só: `version` em `gravewright/modules/contracts/frontend.json`.
A SDK atual é **1.0**, representada por `1.0.0` em contratos, manifestos e metadados
de release. Os fundamentos de execução deste checkout pertencem a essa base;
sua consolidação não introduz uma release separada da SDK. Recursos propostos
continuam indisponíveis até serem implementados e refletidos no contrato público.
A API do navegador o informa em `api.version`, e a instalação de pacotes compara
`sdk.requires` de cada manifesto com ele. Quando uma API usada por módulos é
removida ou deixa de funcionar como documentada, muda o primeiro número (`1.x`
para `2.0.0`), e pacotes que declaram `<2.0.0` param. Um acréscimo a uma SDK publicada aumenta o
segundo número. `replaces` traz o último número de uma API que foi refeita e recomeçou a
numeração, como a 1.0.0 fez com a 1.4.0; a release então lista a quebra sem um novo primeiro
número. Regenere o registro do frontend ao alterar o contrato-fonte e revise o diff gerado:

```bash
uv run --locked python scripts/generate_frontend_api.py
git diff -- gravewright/modules/static/gravewright_modules/frontend-contract.js
```

### Lista de mudanças

Cada release tem `docs/releases/<versão>.changes.json`, publicado como
`Gravewright-<versão>-changes.json` ao lado do payload de atualização:

| Campo | Conteúdo |
| --- | --- |
| `format`, `version`, `sdk` | `1`, a release e o número do SDK que ela traz |
| `changes[]` | `id` fixo; `area` (`modules`, `campaign`, `game`, `settings`); `severity` (`breaks`, `changes`); `text` por idioma, inglês obrigatório, até 400 caracteres cada |
| `api.removed`, `api.changed` | Nomes da API de módulos, como `maps.layers` |
| `texts` | Textos em inglês que a release acrescenta à interface; os pacotes de idioma instalados são comparados com eles |

O arquivo pode ter até 256 KiB. Antes de instalar, o VTT confere o SHA-256, junta
as listas das versões puladas e as compara com os pacotes instalados. Uma quebra
na API de módulos aparece pelos módulos que ela atinge. Os textos são mostrados
como texto puro. Código que alcança uma API por nome calculado não é reconhecido.

O `scripts/build_release.py` recusa uma release sem o arquivo. Ele também compara o
contrato de módulos com `gravewright/modules/contracts/released.json`, a API da
release anterior, e recusa uma API removida que não foi listada ou uma quebra sem
novo primeiro número do SDK. Prepare os dois arquivos com:

```bash
# Logo depois de publicar uma release, registre a API de módulos dela.
uv run --locked python scripts/release_changes.py baseline 0.5.2
# Preencha `texts` a partir de dois pacotes do Translator.
uv run --locked python scripts/release_changes.py texts 0.6.0 translator-antigo.zip translator-novo.zip
```

## Gerar o pacote de uma release

Alinhe `pyproject.toml`, `uv.lock`, o `package.json` do frontend e seu lockfile;
adicione notas bilíngues em `docs/releases/VERSÃO.md` e atualize os índices e
READMEs nos dois idiomas. Compile o frontend com
`node gravewright/maps/scripts/build.cjs` e execute as verificações de
[testes](testing.md), incluindo instalação nova e atualização.

Inclua no índice Git os novos fontes, migrações, testes e documentos antes de
empacotar:

```bash
uv run --locked python scripts/build_release.py --check
uv run --locked python scripts/build_release.py
```

O gerador seleciona arquivos públicos rastreados pelo Git, verifica versões e
arquivos obrigatórios e grava `dist/Gravewright-VERSÃO-django.zip` e seu SHA-256.
Ele usa o conteúdo da árvore de trabalho; publique a partir do código revisado
e commitado. `--include-untracked` permite revisar um pacote antes do commit;
arquivos ignorados continuam excluídos. Extensões instaladas, dados locais,
segredos, dependências e launchers específicos da máquina são excluídos nos
dois modos. Use `SOURCE_DATE_EPOCH` com um timestamp Unix fixo para gerar
timestamps reproduzíveis no ZIP.

Teste uma cópia extraída do ZIP final com armazenamento descartável. Publique o
commit correspondente como `vVERSÃO`, com ZIP, checksum e notas bilíngues.
Confira o digest do arquivo publicado e os workflows de CI pertinentes; gerar o pacote
sozinho não valida o funcionamento da aplicação nem publica uma release.

## Antes de enviar

Siga [CONTRIBUTING.pt-BR.md](../../CONTRIBUTING.pt-BR.md). Confira traduções, registro gerado, migrações e avisos de licença conforme o escopo. Descreva a validação exata e eventuais falhas. Não inclua `.env`, dados de execução, uploads privados ou credenciais de navegador de uma implantação real.
