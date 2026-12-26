# Gravewright Launcher

[Documentação](../README.pt-BR.md) · [English](../en/launcher.md)

O aplicativo nativo é a interface para instalar, configurar, iniciar, parar,
verificar, reparar e atualizar o Gravewright. Escolha **Windows**, **Linux** ou
**macOS** (Apple Silicon ou Intel) no [site](https://gravewright.com/pt-br.html).
Baixe o ZIP completo da plataforma e seu checksum na
[release 0.4.1](https://github.com/Gravewright/gravewright/releases/tag/v0.4.1).
O pacote `*-django.zip` é um payload interno do atualizador, não uma opção de
instalação para jogar.

Extraia a pasta completa em um local gravável. Abra `Gravewright.exe` no Windows,
`Gravewright.AppImage` no Linux ou `Gravewright.app` no macOS. Mantenha o aplicativo
junto de `manage.py`, `pyproject.toml` e dos demais arquivos. Não é necessário
abrir um terminal nem instalar Python ou Node previamente. O preparo usa serviços
Python privados e não executa instaladores shell/batch ou gera launchers Runner.

O Linux exige x86_64, glibc 2.35+ e FUSE. Os pacotes macOS são separados para
Intel e Apple Silicon e exigem macOS 13.5+; Intel também precisa das Command Line
Tools da Apple. O Windows usa x64. Os pacotes ainda não são assinados, e os de
macOS não são notarizados. Veja os guias de [Windows](windows-runner.md),
[Linux](linux-runner.md) e [macOS](macos-runner.md) para requisitos e diagnósticos.

## Preparar, iniciar e configurar

Clique em **Preparar e iniciar**. A janela mostra progresso e diagnósticos
até o servidor estar pronto; depois abre o navegador. Ferramentas e dependências
ausentes precisam de internet; os próximos inícios reutilizam o ambiente
preparado. Crie a primeira conta proprietária no navegador. Use **Iniciar VTT**
nas próximas sessões e **Parar VTT** para encerrar normalmente. Fechar somente
o navegador não para o servidor; ao fechar o launcher, confirme o encerramento
pela janela. Aguarde o preparo terminar antes de fechar.

**Configurações** controla idioma do launcher, porta e abertura automática do
navegador. Idioma do VTT, nome da mesa, rede e outras preferências ficam nas
Configurações do próprio VTT. A porta inicial respeita um `.env` existente;
salvar preferências do launcher não o reescreve. O preparo preserva segredos e
configurações e configura o Marketplace oficial quando não há catálogo personalizado.

Uma janela controla cada instalação. Todas as preferências, ferramentas e dados
ficam na pasta extraída: `data/launcher/` para o launcher, `data/runner/` para
ferramentas e caches, `data/logs/` para logs da aplicação. Duas instalações
permanecem independentes, sem ponteiro global para a versão ativa.

## Verificar, reparar e atualizar

**Verificar instalação** confere o ambiente e pode aplicar migrações e coletar
assets. **Reparar instalação** repete o preparo e reaproveita downloads
verificados. As duas ações preservam campanhas, mas escrevem arquivos. Faça
backup antes de atualizar ou reparar uma instalação importante. **Abrir logs**
abre os diagnósticos pela interface. Depois de mover a pasta, prepare o novo
local pelo launcher.

**A primeira passagem da 0.4.0 ou anterior para a 0.4.1 exige o pacote completo
da plataforma.** O atualizador antigo depende dos instaladores públicos
removidos. Pare o VTT, feche o launcher, faça backup e substitua os arquivos
preservando `.env`, `data/` e extensões; depois abra o aplicativo nativo novo.
Veja [atualização e recuperação](upgrading.md).

Em instalações com o novo runtime, **Atualizações** abre a Administração no
navegador, com autenticação do proprietário. Download, validação, migrações,
reinício e recuperação continuam pelo supervisor privado. Mantenha o launcher
aberto durante a operação. Atualizações de código preservam o binário gráfico;
para substituí-lo, use o pacote completo da plataforma com aplicação e launcher
fechados. Nenhum script ou comando é necessário para o uso normal.

O launcher procura uma versão nova ao abrir, quando o VTT inicia e ao clicar em
**Atualizações**, com o VTT no ar ou parado. Ele mostra ao lado do botão quantos
módulos param, podem parar e mudam; **Ver mudanças** abre a lista. Em uma instalação
que nunca foi preparada, **Atualizações** a prepara antes. A análise é a mesma da
Administração: o launcher executa `manage.py check_updates`, que a grava em
`data/launcher/update.json`.

Esta parte do launcher pertence ao binário nativo. Uma atualização de código preserva
o binário instalado; um launcher anterior só a mostra depois que o pacote completo
da plataforma o substitui.

## Compilação e validação

O workflow [Graphical launcher](../../.github/workflows/launcher.yml) gera Windows
x64, Linux x64 e as duas arquiteturas macOS. Executa em alterações relevantes,
tags de release e acionamento manual. Os artefatos distribuíveis são ZIPs
completos por plataforma e seus arquivos SHA-256; o workflow não publica uma
GitHub Release. As versões vêm dos manifests existentes. O AppImage Linux é um
intermediário privado em `data/launcher-build/`, copiado para o ZIP completo da
plataforma em vez de ser oferecido como download separado.

`python scripts/build_launcher.py` compila para o sistema atual usando apenas
arquivos públicos rastreados pelo Git, selecionados por `scripts/build_release.py`.
Dependências, downloads e temporários ficam em `data/launcher-build/`; resultados
ficam em `dist/launcher/`. `--freeze-only` é uma opção interna de build que prepara
o executável sem criar um ZIP distribuível da plataforma.
O build usa o modo de diretório do PyInstaller, evitando extração de Python em
temporários globais. O AppImage monta sua imagem somente de leitura pelo runtime
da plataforma; dados graváveis continuam ao lado do AppImage. Downloads das
ferramentas/runtime AppImage têm SHA-256 fixado; substituições upstream bloqueiam
o build até a revisão do hash.

O CI abre a interface do executável empacotado antes de disponibilizá-lo e roda
`python tests/launcher/native.py` em instalação descartável: instalação real,
HTTP pronto, encerramento normal, reinício offline, reparo e verificação.
Também verifica o preparo com dependências isoladas no ambiente de um módulo instalado.
`python -m unittest discover -s tests/launcher -v` cobre o controle de sessão,
caminhos, validação de preferências, instalações independentes e exclusões do
atualizador. Os workflows nativos cobrem os contratos de runtime e atualização;
simulações ou verificação de fontes não substituem esses jobs.
