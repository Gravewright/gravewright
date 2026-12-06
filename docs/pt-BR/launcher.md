# Gravewright Launcher

[Documentação](../README.pt-BR.md) · [English](../en/launcher.md)

Escolha **Windows**, **macOS** (Apple Silicon ou Intel), **Linux** ou
**Código-fonte** no [site](https://gravewright.com/pt-br.html). O ZIP completo
da plataforma inclui o launcher e a aplicação. Confira o arquivo `.sha256`
correspondente na [release 0.4.0](https://github.com/Gravewright/gravewright/releases/tag/v0.4.0).
O ZIP de código-fonte contém instaladores de terminal, sem o binário gráfico.

Extraia o pacote completo em uma pasta gravável. Abra `Gravewright.exe` no
Windows, `Gravewright.AppImage` no Linux ou `Gravewright.app` no macOS.
Mantenha o launcher ao lado de `manage.py`, `pyproject.toml` e dos demais arquivos.
Ele inclui seu próprio Python e Tk; não exige Python ou Node previamente
instalados. A primeira preparação precisa de internet para baixar dependências
ausentes. O AppImage atende Linux x86_64/glibc 2.35+ e exige FUSE; o instalador
de terminal continua disponível para outras configurações Linux suportadas.
Os pacotes macOS são separados para Intel e Apple Silicon e exigem macOS 13.5
ou posterior. O Windows usa x64. Os pacotes ainda não são assinados ou notarizados.

Clique em **Preparar e iniciar**. A janela mostra as sete etapas do instalador
nativo e os diagnósticos, depois abre o VTT quando o Runner confirma que está
pronto. Crie a primeira conta proprietária no navegador. As próximas execuções
reutilizam o ambiente preparado. **Parar VTT** faz o encerramento normal do Runner.
Fechar a janela pergunta se deseja encerrar o servidor; fechar apenas o navegador
mantém o servidor ativo. É preciso aguardar o preparo terminar antes de fechar.

O preparo inicial também configura o Marketplace oficial assinado, preservando catálogos personalizados.

**Configurações** controla o idioma do launcher (inglês, português ou espanhol),
a porta usada em suas execuções e a abertura automática do navegador. A porta
inicial respeita o `.env` existente; salvar as preferências do launcher não o
reescreve. Idioma do VTT, nome da mesa e configurações da instalação continuam
dentro do VTT. O acesso segue as configurações de rede do VTT. Preferências e
logs do launcher ficam em `data/launcher/`; ferramentas/caches, em `data/runner/`.
Uma janela gráfica controla cada instalação. Duas pastas extraídas mantêm estados
independentes, sem usar um ponteiro global para a versão ativa.

**Verificar instalação** executa as verificações do Runner, incluindo migrações
e coleta de assets quando necessário. **Reparar instalação** repete o preparo
nativo, reutiliza downloads verificados e regenera o Runner. Nenhuma ação apaga
campanhas, mas elas não são verificações somente de leitura. **Abrir logs** abre
a pasta de `launcher.log`; os logs da aplicação continuam em `data/logs/`.
Mantenha backups antes de atualizações ou reparos que envolvam novas migrações.
Ao mover a pasta, o launcher prepara o novo local antes de iniciar.

Com o VTT em execução, **Atualizações** abre sua tela de atualização no navegador, com a autenticação normal do proprietário. O launcher
não cria outra fonte de atualizações nem ignora backups e recuperação. Os
binários (`Gravewright.exe`, `Gravewright.AppImage`, `Gravewright.app/`, `launcher/`)
são preservados nas atualizações de código. Para substituir o próprio launcher,
use o pacote da plataforma com a aplicação fechada. O arquivo `*-django.zip`
continua sendo o artefato usado pelo atualizador gerenciado.

Instaladores de terminal e Runners gerados continuam disponíveis para automação
e recuperação: [Windows](windows-runner.md), [Linux](linux-runner.md),
[macOS](macos-runner.md). `--check` do instalador não espera uma tecla em nenhum
sistema. Caminhos relativos partem da instalação, mesmo ao abrir de outra pasta.

## Compilação e validação

O workflow [Graphical launcher](../../.github/workflows/launcher.yml) gera Windows
x64, Linux x64 e as duas arquiteturas macOS. Executa em alterações relevantes,
tags de release e acionamento manual. Produz ZIPs por plataforma, SHA-256 e
AppImage separado como artefatos do Actions; não publica uma GitHub Release.
As versões dos pacotes vêm dos manifests existentes. O AppImage separado precisa
ficar ao lado do código extraído do VTT.

`python scripts/build_launcher.py` compila para o sistema atual usando apenas
arquivos públicos rastreados pelo Git, selecionados por `scripts/build_release.py`.
Dependências, downloads e temporários ficam em `data/launcher-build/`; resultados
ficam em `dist/launcher/`. `--freeze-only` gera o executável sem empacotar o código.
O build usa o modo de diretório do PyInstaller, evitando extração de Python em
temporários globais. O AppImage monta sua imagem somente de leitura pelo runtime
da plataforma; dados graváveis continuam ao lado do AppImage. Downloads das
ferramentas/runtime AppImage têm SHA-256 fixado; substituições upstream bloqueiam
o build até a revisão do hash.

O CI abre a interface do executável empacotado antes de disponibilizá-lo e roda
`python tests/launcher/native.py` em instalação descartável: instalação real,
HTTP pronto, encerramento normal, reinício offline e verificação.
`python -m unittest discover -s tests/launcher -v` cobre o controle de sessão,
caminhos, validação de preferências, instalações independentes e exclusões do
atualizador. Os workflows nativos anteriores continuam cobrindo Runner e
atualizações; simulações ou verificação de fontes não substituem esses jobs.
