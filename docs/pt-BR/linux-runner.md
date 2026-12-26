# Instalação e uso no Linux

[Documentação](../README.pt-BR.md) · [English](../en/linux-runner.md) · [Launcher](launcher.md)

Use o aplicativo nativo **`Gravewright.AppImage`** para instalar, configurar, iniciar,
encerrar, verificar e reparar o Gravewright. Não é necessário abrir um terminal.

## Requisitos e pacote

- Linux x86_64 com glibc 2.35 ou posterior e FUSE.
- Pasta local gravável e navegador moderno com WebGL.
- Internet na primeira preparação para ferramentas e dependências ausentes.
  Uma instalação preparada reutiliza downloads verificados; dependências novas
  ainda precisam de conexão.

Baixe o pacote **Linux x86_64** (`Gravewright-0.4.6-linux-x86_64.zip`) e seu checksum SHA-256 na
[release 0.4.6](https://github.com/Gravewright/gravewright/releases/tag/v0.4.6).
Extraia a pasta completa com o gerenciador de arquivos. Mantenha o aplicativo
junto de `manage.py`, `pyproject.toml` e dos demais arquivos incluídos.
Python e Node são preparados automaticamente dentro da instalação.

## Preparar e jogar

1. Abra **`Gravewright.AppImage`** pelo gerenciador de arquivos.
2. Em **Configurações** do launcher, escolha idioma, porta e abertura automática
   do navegador. Um VTT novo abre nesse idioma: o inglês já vem incluído, e
   português ou espanhol instala o Translator oficial. Sem conexão, o VTT abre em
   inglês e o Translator é instalado em uma próxima inicialização. A configuração
   da mesa e o idioma do VTT ficam nas suas próprias Configurações após o
   primeiro acesso.
3. Clique em **Preparar e iniciar**. A janela mostra progresso e diagnósticos.
   Aguarde a conclusão; o navegador abre quando o servidor estiver pronto.
4. Crie a primeira conta proprietária no navegador. O endereço padrão é
   **http://127.0.0.1:3000**.
5. Nas próximas sessões, abra o mesmo aplicativo e use **Iniciar VTT**.
   Use **Parar VTT** para encerrar; fechar apenas o navegador mantém o servidor ativo.

O aplicativo mantém uma janela por instalação. Duas pastas extraídas têm
configuração, campanhas, ferramentas e estado independentes.

## Configuração, verificação e reparo

**Configurações** do launcher ajusta sua interface e a porta; as Configurações
do VTT controlam nome, idioma, rede e preferências da instalação. O preparo
preserva segredos e configurações existentes e configura o Marketplace oficial
quando não existe um catálogo personalizado.

**Verificar instalação** confere o ambiente preparado e pode aplicar migrações
e coletar assets. **Reparar instalação** repete o preparo e reaproveita downloads
verificados. Essas ações preservam campanhas, mas escrevem arquivos; faça backup
antes de atualizar ou reparar uma instalação com dados importantes.
**Abrir logs** mostra os diagnósticos sem exigir comandos.

## Dados e atualizações

Os dados permanecem na pasta extraída: `.env` guarda o segredo privado;
`data/gravewright.sqlite3` é o banco padrão; `data/media/` guarda mídias e módulos;
`data/configuration.json` contém configurações; `data/launcher/` e `data/logs/`
guardam logs e preferências. Ferramentas e caches continuam em `data/runner/`.
Não apague `data/updates/` nem `data/.runner-launchers/` durante recuperação.
Caminhos personalizados existentes são preservados.

**A primeira passagem da 0.4.0 ou anterior para a 0.4.1 exige o pacote completo
da plataforma**, com backup conjunto e preservação de `.env`, `data/` e extensões.
O atualizador antigo depende dos instaladores removidos. Veja o
[procedimento de transição](upgrading.md). Depois dessa passagem,
para atualizar, use **Atualizações** no launcher ou **Administração → Atualizações**
no VTT. Mantenha o launcher aberto até terminar. Para substituir o aplicativo
nativo, pare o VTT, feche o launcher e use o pacote completo da plataforma,
preservando `.env`, `data/` e extensões locais. Depois abra o aplicativo novo e
use **Preparar e iniciar**. Ao mover a instalação, mantenha a pasta completa e
prepare o novo local pelo launcher. Veja [atualização e recuperação](upgrading.md).

## Resolver problemas

| Situação | Ação pela interface |
| --- | --- |
| Download ou checksum falha | Confira a conexão, abra os logs e tente o reparo; preserve as verificações de integridade |
| Porta ocupada | Pare a outra instalação ou altere a porta nas Configurações do launcher |
| Ferramenta ausente ou pasta movida | Abra o aplicativo na pasta correta e escolha Reparar instalação |
| Outra janela usa a instalação | Feche a outra janela normalmente antes de tentar novamente |
| Falta de permissão ou espaço | Escolha uma pasta gravável ou libere espaço; não mova dados isoladamente |
| Servidor não inicia | Use Abrir logs e remova informações privadas antes de compartilhar diagnósticos |

O AppImage precisa de permissão para executar; habilite-a nas propriedades do
arquivo no gerenciador quando necessário. Se faltar FUSE, instale o pacote de
compatibilidade FUSE da distribuição pelo gerenciador de software. Este pacote
exige glibc/x86_64; não é uma compilação ARM64 nem Alpine/musl.

Veja [rede e hospedagem](deployment.md) antes de convidar jogadores pela rede ou
internet. O launcher não configura túneis nem HTTPS automaticamente.
