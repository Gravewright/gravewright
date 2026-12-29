# Atualização e recuperação

[Documentação](../README.pt-BR.md) · [English](../en/upgrading.md)

Este guia cobre a **Gravewright 0.5.2 — Alpha**. Usuários instalam e atualizam
pelo aplicativo nativo e pelos pacotes completos de Windows, Linux ou macOS.
O `Gravewright-0.5.2-django.zip` é payload interno de atualizações compatíveis,
não um instalador público. Veja as [notas da release](../releases/0.5.2.md).

## Antes de atualizar

1. Registre a versão em execução e os caminhos configurados. Interrompa escritas
   da mesa e do gestor de campanha; depois pare o VTT pelo launcher e todos os processos
   ASGI/de manutenção que usam a instalação. Fechar apenas o navegador não para
   o servidor.
2. Faça backup conjunto de `.env`, banco configurado, seu `configuration.json`
   adjacente e mídias privadas. Inclua
   pastas externas de módulos/conteúdo, `extensions/` local, chaves de confiança e
   estado de recuperação do runtime privado/atualizador. Por padrão, `.env` e `extensions/`
   ficam na raiz da instalação; banco, mídias e estado de execução/recuperação
   ficam em `data/`. Proteja esse backup: contém contas, segredos de mestre,
   fichas privadas e anexos retidos de documentos excluídos.
3. Guarde o código da versão correspondente e os lock files com o backup. Teste
   a recuperação em outra pasta, com configuração de banco/mídia separada, antes
   de usar uma campanha importante como primeira verificação da atualização.
4. Use o pacote completo e seu SHA-256 correspondente. Nunca reutilize o
   checksum de outro ZIP nem substitua somente o executável nativo.

Não redirecione padrões para um perfil compartilhado do sistema operacional
para reparar uma instalação. Uma pasta sem permissão de escrita deve informar o
caminho que falhou. Caminhos explicitamente configurados pelo operador continuam
suportados e também precisam de backup.

## Caminhos de atualização

### Primeira passagem para a interface nativa da 0.4.1

O atualizador da **0.4.0 e versões anteriores** exige os instaladores públicos
que deixaram de fazer parte da distribuição. **Não use Administração → Atualizações
para essa primeira passagem.** Use o pacote completo da plataforma:

1. Clique em **Parar VTT**, feche o launcher e faça o backup conjunto descrito acima.
2. Baixe o ZIP de Windows, Linux ou macOS para sua arquitetura e confira o checksum.
3. Substitua os arquivos da aplicação com o conteúdo do pacote completo, preservando
   `.env`, `data/`, extensões locais e qualquer armazenamento externo configurado.
4. Abra `Gravewright.exe`, `Gravewright.AppImage` ou `Gravewright.app` na pasta
   atualizada e clique em **Preparar e iniciar**. O preparo privado aplica as
   migrações e mantém os dados existentes.
5. Confira a versão na Administração e recarregue as abas dos jogadores.

Não mova apenas o executável nem use um pacote de código-fonte como instalador.
Ao mover a instalação inteira, prepare o novo local pelo launcher antes de jogar.

### Atualizações depois da transição

Instalações que já usam o runtime nativo compatível oferecem **Atualizações** no
launcher e **Administração → Atualizações → Instalar atualização** no VTT.
A partir da 0.4.6, essa página lista antes o que para de funcionar, o que pode parar
e o que muda, com o nome de cada módulo e das mesas dele. Quando algo para, a
instalação pede confirmação e a cópia para rollback é sempre guardada.
Mantenha **Manter cópia .old para rollback** ativa se quiser reter a recuperação
após o sucesso. O supervisor privado baixa, valida, prepara dependências, faz
snapshots, aplica migrações, substitui arquivos e reinicia. Deixe o launcher aberto
até concluir e não inicie outro servidor com o mesmo banco.

O binário gráfico é preservado nas atualizações de código. Para substituí-lo,
pare o VTT, feche o launcher e instale o pacote completo da plataforma preservando
configuração e dados. O payload `*-django.zip` é consumido pelo atualizador;
não exige que o usuário abra scripts. Veja [launcher](launcher.md).

Procedimentos Python para contribuidores e manutenção de servidores ficam em
[desenvolvimento](development.md) e [implantação](deployment.md); não são o fluxo
de instalação ou operação do aplicativo para jogar.

### Numeração e pacotes da mesma versão

O identificador da release é **0.5.2**, depois da **0.5.1**. O atualizador compara
números de versão; a primeira transição do runtime antigo exige o pacote
completo da plataforma descrito acima. O projeto continua em Alpha.
APIs opcionais exigem verificação de capacidade. Notas
históricas preservam seus identificadores.

Uma instalação que informa a versão anterior numerada incorretamente como
**3.0.1** considera a 0.5.2 uma versão inferior e não a recebe pela descoberta
automática. Faça backup do código, banco e mídias correspondentes, depois siga
a instalação manual com o pacote completo da 0.5.2 e seu checksum. Isso corrige
a numeração da release; não tente fazer downgrade do banco apenas sobrepondo
código antigo. Se precisar recuperar a instalação, restaure juntos código,
banco e mídias correspondentes.

Um host que já informa **0.5.2** não recebe uma reedição da 0.5.2 pela descoberta
de versões. Siga a atualização manual com o ZIP substituto e seu próprio
checksum. Não faça downgrade de um banco apenas sobrepondo código antigo;
recuperação exige código, banco e mídias correspondentes.

## Atualização da 0.5.2 para a próxima versão

- O código dos módulos e sistemas publicados até a 0.5.2 não roda: atualize cada pacote assim que a versão nova dele sair.
  Os dados, compêndios e traduções deles continuam valendo. Quem publica pacotes lê
  [Atualizar um pacote antigo](module-upgrade.md).
- Módulos Django não são mais aceitos nem carregados. O que estava ativo para de rodar, aparece em Módulos como **Not
  accepted** e pode ser removido; as tabelas dele no banco e os arquivos em `extensions/django` não são apagados. As linhas
  `GRAVEWRIGHT_DJANGO_MODULES_ROOT`, `GRAVEWRIGHT_SERVER_APPS` e `GRAVEWRIGHT_SERVER_APP_PATHS` do `.env` deixam de valer.

## Atualização da 0.5.1 para a 0.5.2

Aplique a atualização compatível pelo aplicativo nativo ou pela Administração, só no
computador que roda o Gravewright. Não há migrações nem dependências novas. Recarregue
as abas da mesa depois de atualizar. A flag do Chrome para origens inseguras não é mais
necessária em rede local ou VPN.

## Atualização da 0.5.0 para a 0.5.1

Aplique a atualização compatível pelo aplicativo nativo ou pela Administração. Não há
migrações nem dependências novas. Itens postos em mercadores na 0.5.0 mantêm o preço,
inclusive 0: corrija ali, ou remova e adicione de novo. Recarregue as abas da mesa
depois de atualizar.

## Atualização da 0.4.6 para a 0.5.0

Faça backup da instalação e aplique a atualização compatível pelo aplicativo
nativo ou pela Administração. Ela aplica migrações aditivas de mapas, campanhas e
comércio; não há dependências novas. As cenas existentes continuam quadradas. A
névoa manual já pintada passa a esconder dos jogadores tudo o que está sob ela.
Atualize o Translator para a 0.2.0 para ter os textos novos em português e
espanhol. Recarregue as abas da mesa depois de atualizar.

## Atualização da 0.4.5 para a 0.4.6

Faça backup da instalação e aplique a atualização compatível pelo aplicativo
nativo ou pela Administração. A atualização aplica migrações aditivas de combate,
tokens e administração; não há dependências novas. Tokens de um combate em
andamento entram na lista de cada jogador quando ele voltar a vê-los. Atualize o
Translator para a 0.1.8 para ter os textos novos em português e espanhol. O
atualizador da 0.4.5 não lista o que muda antes de instalar; leia antes as
[notas da release](../releases/0.4.6.md). Recarregue as abas da mesa.

## Atualização da 0.4.4 para a 0.4.5

Faça backup da instalação e aplique a atualização compatível pelo aplicativo
nativo ou pela Administração. Não há novas migrações nem dependências. O acesso
atual a relógios, pistas e mapas mentais é mantido até o mestre salvar permissões
explícitas para um documento. Atualize o VTT antes de instalar um sistema que
declara `system.variants`, como o DnD 5e SRD 0.2.3; hosts anteriores rejeitam esse
manifesto. Recarregue as abas abertas da mesa depois de atualizar.

## Atualização da 0.4.3 para a 0.4.4

Faça backup da instalação e aplique a atualização compatível pelo aplicativo
nativo ou pela Administração. Não há novas migrações nem dependências. O treino
de paredes não tem mais cota de amostras, então uma campanha que havia atingido o
limite da 0.4.3 pode continuar a partir das marcações salvas. Confirmar uma
detecção agora descarta os dados temporários de treino daquela cena; faça backup
do banco antes se quiser guardar essas amostras. Recarregue as abas da mesa.

## Atualização da 0.4.2 para a 0.4.3

Faça backup da instalação e aplique a atualização compatível pelo aplicativo
nativo ou pela Administração. A atualização instala as dependências de aprendizado
de máquina fixadas no lock e aplica as migrações aditivas de mapas 0017–0019 para
treinos privados, máscaras compactas e regiões ignoradas opcionais. Paredes
existentes são preservadas. A detecção gera uma prévia; só a confirmação cria
paredes. Recortes de imagens das amostras não são gravados. Backups completos do
banco incluem as amostras; exportações de campanha e pontos de restauração ainda
não incluem os dados de treino. A memória de exploração é pessoal ao navegador.
Recarregue as abas da mesa. Veja [detecção de paredes](wall-training.md) para o
fluxo e seus limites de acerto.

## Atualização da 0.4.1 para a 0.4.2

Use o aplicativo nativo ou a atualização compatível da Administração depois de
fazer backup da instalação. O pacote completo da plataforma continua necessário
para sair da 0.4.0 ou anterior e entrar no runtime nativo.

A migração `gravewright_campaigns.0006_onboarding_entry_settings_dismissed` salva
a opção de ocultar os ajustes de entrada separadamente das boas-vindas antigas.
Participantes existentes veem a nova modal até salvar explicitamente a opção de
ocultá-la. Conteúdo da campanha e preferências anteriores de interface são
preservados. Recarregue as abas da mesa depois da atualização.

## Migração de banco e configurações na 0.4.1

Em comparação com a 0.4.0, esta release acrescenta:

| Migração | Capacidade armazenada |
| --- | --- |
| [maps/0016_mapasset_builder_metadata.py](../../gravewright/maps/migrations/0016_mapasset_builder_metadata.py) | Campo JSON `MapAsset.builder_metadata` para tipos, coleções, famílias e créditos das imagens importadas de módulos |

Imagens existentes recebem metadados vazios; a migração não instala pacotes nem
altera os posicionamentos salvos. Imagens de módulos já importadas continuam na
campanha com seus créditos quando o módulo é desativado ou removido. A biblioteca
incluída é opcional e só adiciona imagens quando o mestre instala um pacote.

### Migrações anteriores da 0.4.0

Ao atualizar de uma versão anterior à 0.4.0, preserve também estas migrações,
introduzidas depois da 0.3.10:

| Migração | Capacidade armazenada |
| --- | --- |
| [assistant/0001_initial.py](../../gravewright/assistant/migrations/0001_initial.py) | Autorizações do assistente limitadas à campanha |
| [assistant/0002_assistant_session.py](../../gravewright/assistant/migrations/0002_assistant_session.py) | Sessões e mensagens do assistente |
| [assistant/0003_assistant_changes.py](../../gravewright/assistant/migrations/0003_assistant_changes.py) | Alterações do mapa e estado para desfazer |
| [assistant/0004_image_uploads.py](../../gravewright/assistant/migrations/0004_image_uploads.py) | Uploads de imagens pelo assistente |
| [assistant/0005_comfy_image_jobs.py](../../gravewright/assistant/migrations/0005_comfy_image_jobs.py) | Trabalhos opcionais de geração pelo ComfyUI |
| [modules/0003_language_in_tables.py](../../gravewright/modules/migrations/0003_language_in_tables.py) | Idiomas antes globais ativados nas mesas existentes, preservando seleções explícitas |

Execute o comando normal de migração; o Django ordena as dependências e inclui
as migrações anteriores pendentes. ComfyUI e assinaturas de IA não são
necessários para migrar nem usar o VTT. Ative integrações separadamente conforme
[MCP e ComfyUI](mcp.md).

Na inicialização pelo aplicativo, configurações reconhecidas do `.env` antigo passam
para `configuration.json`, ao lado do banco. Valores já salvos têm prioridade;
caminhos personalizados e valores desconhecidos do operador são preservados.
A cópia privada `data/.env.before-settings-*` mantém o arquivo anterior. Revise
**Configurações → Rede** após atualizar: o servidor escuta em todas as interfaces,
e a lista de endereços aceitos pertence às Configurações. Veja
[configuração](configuration.md).

Guarde juntos código, banco, configurações e mídias anteriores à atualização.
Não suponha que código antigo possa abrir o banco migrado com segurança.

## Pacotes de campanha e backups da instância

| Material de recuperação | O que preserva |
| --- | --- |
| Exportação completa ou cópia de campanha | Conteúdo selecionado, relógios/pistas, mapas mentais, preparação, cronologia, metadados portáveis do painel e histórico/lixeira; referências tipadas são remapeadas |
| Snapshot de campanha | Dados de recuperação da campanha, incluindo preparação/histórico; restauração de painéis se aplica aos vínculos atuais de mestre |
| Backup completo e coordenado da instância | Banco, arquivos privados, contas, permissões, estado do host/módulos e automações pendentes, junto da configuração e do código correspondente |

A seleção `preparation` controla planos de sessão, eventos e metadados do painel.
A seleção `journals` controla histórico/lixeira. Importações portáveis não
recriam usuários de origem nem vínculos na campanha; permissões individuais são
removidas. Um snapshot completo pode preservar permissões, mas não transforma
um usuário ausente em membro atual. A importação portável atribui metadados
adequados do painel ao mestre importador; mesclagem preserva um painel existente.

Documentos na lixeira podem reter anexos físicos. Exportações completas, cópias e
snapshots incluem esses arquivos; uma exportação sem arquivos é rejeitada quando
eles são necessários para preservar a lixeira. Não exclua manualmente arquivos
retidos das mídias. A restauração valida disponibilidade dos arquivos,
propriedade dos recursos, revisões e pré-requisitos das missões antes de confirmar.

Pacotes antigos continuam importáveis. Quando não possuem metadados de
preparação, restaurá-los preserva preparação/histórico existentes, em vez de
apagar dados que nunca estiveram no pacote. Pacotes de campanha continuam sem
incluir continuações Blueprint pendentes e recibos de comandos; um backup
completo do banco os inclui. Consulte [gestão de campanha](campaign-management.md)
para as regras detalhadas de seleção.

## Verificação e recuperação

Depois de iniciar, confira se a Administração informa **0.5.2**. Entre como mestre
e jogador em uma campanha sintética ou copiada. Verifique gestor e mesa, PDF
mapeado, upload de mapa/importação Universal VTT, relógio e pista cujo conteúdo
continua oculto até completar. Confira visibilidade de diários privados,
gravação/reabertura de sessão, restauração de histórico/lixeira e um ciclo
representativo de backup/restauração. Confira um [mapa mental](mindmaps.md) com
um jogador editor: vínculos sem acesso ficam indisponíveis, edições comuns
preservam esses vínculos e grafos copiados apontam aos recursos copiados da
campanha. O [guia de testes](testing.md) descreve cenários automatizados isolados.
Confira também as cenas individuais por jogador, o grid salvo do mapa vazio, as
preferências do cursor, os públicos das barras dos tokens e um objeto reutilizável
do Builder. Ensaie uma ação de shader de Objeto Inteligente antes de aplicá-la à
cena em uso. Gere e desfaça um mapa procedural, reabra um projeto do Builder e
confira a arte das portas. Desenhe e desfaça uma sala, teste o spray de objetos
e confira os créditos de uma imagem de módulo importada. Se o assistente estiver
ativo, teste uma pequena
edição e desfaça; verifique a importação de trabalhos ComfyUI separadamente
quando configurado. Confira se o launcher para e reinicia a mesma instalação
com as preferências salvas.

Se a instalação gerenciada falhar, preserve transações, backups e logs; o
supervisor tenta recuperar e trata transações interrompidas na próxima
inicialização. Guarde juntos `.env`, `data/`, ambientes e cópias imutáveis dos
inicializadores. Não apague pastas de recuperação para suprimir uma falha.

Uma pasta `.old` retida guarda o código anterior e dados correspondentes em
`.gravewright-rollback`. Preserve a pasta inteira, os ambientes e os logs com o
backup. O supervisor recupera transações interrompidas na próxima inicialização.
Para recuperação manual, restaure o backup conjunto correspondente com todas
as instâncias fechadas; não misture código antigo com banco migrado. A interface
não oferece um botão adicional de rollback. Procedimentos internos de manutenção
estão em [implantação](deployment.md). Recuperar o backup descarta alterações
feitas depois dele.

Ao inspecionar um banco completo restaurado, use
`GRAVEWRIGHT_AUTOMATION_WORKER_ENABLED=false` antes de iniciar se esperas Blueprint
vencidas precisarem permanecer pausadas durante a inspeção. Reative somente
quando a cópia de recuperação tiver de executar sua automação. Um pacote apenas
da campanha não restaura essa fila pendente.

## Armazenamento local das ferramentas

O aplicativo nativo configura caches e temporários em `data/runner/`
automaticamente. Os comandos abaixo são exclusivos de colaboradores e
manutenção interna com uv/npm; não são necessários para instalar ou jogar.
Na raiz gravável da instalação, use um terminal
novo e mantenha essas variáveis limitadas a esse terminal.

No Bash de Linux/macOS:

```bash
export GRAVEWRIGHT_RUNNER_ROOT="$PWD/data/runner"
mkdir -p "$GRAVEWRIGHT_RUNNER_ROOT/tmp"
export UV_CACHE_DIR="$GRAVEWRIGHT_RUNNER_ROOT/cache"
export UV_PYTHON_INSTALL_DIR="$GRAVEWRIGHT_RUNNER_ROOT/python"
export UV_PYTHON_BIN_DIR="$GRAVEWRIGHT_RUNNER_ROOT/python-bin"
export UV_PYTHON_INSTALL_BIN=0 UV_PYTHON_INSTALL_REGISTRY=0 UV_PYTHON_NO_REGISTRY=1
export npm_config_cache="$GRAVEWRIGHT_RUNNER_ROOT/npm-cache"
export CARGO_HOME="$GRAVEWRIGHT_RUNNER_ROOT/cargo"
export RUSTUP_HOME="$GRAVEWRIGHT_RUNNER_ROOT/rustup"
export XDG_CACHE_HOME="$GRAVEWRIGHT_RUNNER_ROOT/xdg-cache"
export XDG_DATA_HOME="$GRAVEWRIGHT_RUNNER_ROOT/xdg-data"
export XDG_CONFIG_HOME="$GRAVEWRIGHT_RUNNER_ROOT/xdg-config"
export TEMP="$GRAVEWRIGHT_RUNNER_ROOT/tmp" TMP="$GRAVEWRIGHT_RUNNER_ROOT/tmp" TMPDIR="$GRAVEWRIGHT_RUNNER_ROOT/tmp"
```

No PowerShell do Windows:

```powershell
$env:GRAVEWRIGHT_RUNNER_ROOT = Join-Path (Get-Location).Path 'data/runner'
$gravewrightTools = $env:GRAVEWRIGHT_RUNNER_ROOT
New-Item -ItemType Directory -Force -Path (Join-Path $gravewrightTools 'tmp') | Out-Null
$gravewrightPaths = @{
    UV_CACHE_DIR = 'cache'; UV_PYTHON_INSTALL_DIR = 'python'; UV_PYTHON_BIN_DIR = 'python-bin'
    npm_config_cache = 'npm-cache'; CARGO_HOME = 'cargo'; RUSTUP_HOME = 'rustup'
    XDG_CACHE_HOME = 'xdg-cache'; XDG_DATA_HOME = 'xdg-data'; XDG_CONFIG_HOME = 'xdg-config'
    TEMP = 'tmp'; TMP = 'tmp'; TMPDIR = 'tmp'; LOCALAPPDATA = 'profile/local'; APPDATA = 'profile/roaming'
}
foreach ($entry in $gravewrightPaths.GetEnumerator()) {
    $gravewrightPath = Join-Path $gravewrightTools $entry.Value
    New-Item -ItemType Directory -Force -Path $gravewrightPath | Out-Null
    [Environment]::SetEnvironmentVariable($entry.Key, $gravewrightPath, 'Process')
}
$env:UV_PYTHON_INSTALL_BIN = '0'
$env:UV_PYTHON_INSTALL_REGISTRY = '0'
$env:UV_PYTHON_NO_REGISTRY = '1'
```

Esses comandos não alteram HOME nem a configuração permanente do sistema. Uma
raiz de ferramentas explícita do operador pode substituir `data/runner/`; use
caminho absoluto ou relativo a esta instalação, nunca o estado ativo de outra.
Para duas instalações independentes, prepare cada uma em seu próprio terminal
e raiz.

## Avisos de atualização

O sininho da página Inside do proprietário verifica versões do VTT e dos
módulos e sistemas instalados disponíveis no Marketplace. Ele lista a versão
instalada e a nova versão de cada pacote, com acesso a Módulos ou Sistemas.
A consulta de pacotes usa cache de cinco minutos e só oferece versões
verificadas, compatíveis, não revogadas e do mesmo tipo de pacote. ZIPs locais
sem uma entrada correspondente no Marketplace não podem ser verificados
automaticamente. Uma falha na consulta de pacotes não oculta uma atualização
do VTT, e uma falha na consulta do VTT não oculta atualizações de pacotes.
Abrir o aviso nunca instala uma atualização.
