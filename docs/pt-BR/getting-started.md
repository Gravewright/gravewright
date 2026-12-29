# Primeiros passos

[Documentação](../README.pt-BR.md) · [English](../en/getting-started.md)

Para jogar localmente, baixe o **ZIP completo da sua plataforma na 0.5.2** pela
[página da release](https://github.com/Gravewright/gravewright/releases/tag/v0.5.2)
e confira o arquivo `.sha256` correspondente. Extraia em uma pasta gravável,
mantenha os arquivos do projeto juntos e abra o [launcher gráfico](launcher.md):

| Plataforma | Pacote | Abrir |
| --- | --- | --- |
| Windows x64 | `Gravewright-0.5.2-windows-x64.zip` | `Gravewright.exe` |
| Linux x86_64 | `Gravewright-0.5.2-linux-x86_64.zip` | `Gravewright.AppImage` |
| macOS Apple Silicon | `Gravewright-0.5.2-macos-arm64.zip` | `Gravewright.app` |
| macOS Intel | `Gravewright-0.5.2-macos-x86_64.zip` | `Gravewright.app` |

Clique em **Preparar e iniciar**. As ferramentas e dependências ausentes são
baixadas; depois o VTT abre em `http://127.0.0.1:3000` por padrão. As próximas
execuções reutilizam o ambiente preparado. Use **Parar VTT** para encerrar o
servidor; fechar apenas o navegador o mantém ativo. Não é preciso instalar
Python ou Node antes.

O pacote Linux exige x86_64, glibc 2.35+ e FUSE. O AppImage e os arquivos da
aplicação são distribuídos juntos no ZIP completo da plataforma; mantenha a
pasta extraída completa.
O macOS exige 13.5 ou superior; o preparo no Intel também exige as Command Line
Tools da Apple. Os pacotes nativos não têm assinatura e os de macOS não têm
notarização. Consulte [Linux](linux-runner.md), [macOS](macos-runner.md) ou
[Windows](windows-runner.md) para requisitos e fluxos pela interface gráfica.

**Atualizar da 0.4.0 ou anterior exige o pacote completo da plataforma**, pois
o atualizador antigo depende dos instaladores removidos.

Para uma instalação existente, siga [atualização](upgrading.md) antes de
substituir arquivos. As [notas da 0.5.2](../releases/0.5.2.md) listam o que
muda; as [notas da 0.5.1](../releases/0.5.1.md) cobrem mercadores
e baús; as [notas da 0.5.0](../releases/0.5.0.md) cobrem mapas hexagonais, exploração e
viagem; as [notas da 0.4.6](../releases/0.4.6.md) cobrem o que os
jogadores recebem, a marca de morte e idiomas em pacotes; as [notas da 0.4.5](../releases/0.4.5.md) cobrem variantes de
sistema para toda a mesa, o botão Revelar e permissões por jogador; as [notas da 0.4.4](../releases/0.4.4.md)
cobrem a correção do treino de paredes; as [notas da 0.4.3](../releases/0.4.3.md) cobrem detecção de paredes, terreno explorado e movimento de tokens.

## Primeiro acesso

Abra `http://127.0.0.1:3000`. Antes de existir um proprietário, `/setup` cria essa conta e inicia a sessão. Escolha nome, e-mail e senha com pelo menos 12 caracteres. Depois da configuração, `/register` cria participantes e `/login` autentica contas existentes.

O proprietário pode criar campanhas em `/inside`, convidar jogadores e entrar na mesa. Um mestre também pode escolher **Abrir** no cartão da campanha e depois **Gerenciar campanha** para preparar sessões, diários, missões, relógios e pistas sem entrar na mesa. Os vínculos na campanha determinam permissões de mestre/jogador. Consulte o [guia do usuário](user-guide.md) e a [gestão de campanha](campaign-management.md).

## Arquivos e configuração

O proprietário altera as opções da instalação em **Configurações**, salvas em
`data/configuration.json` ao lado do banco padrão. Elas se aplicam sem reiniciar.
Idioma e identidade da conta ficam em **Perfil**. O `.env` preserva o segredo
privado e integrações existentes; o launcher o prepara automaticamente. Consulte a
[referência de configuração](configuration.md).

O launcher prepara o runtime privado e preserva os caminhos existentes do
banco e das mídias. Todos os padrões ficam na pasta extraída: `data/` para
campanhas, estado e logs, e `data/runner/` para ferramentas e caches. Use as
Configurações do launcher para a porta e as Configurações do VTT para opções da
instalação. Faça backup conjunto de banco, mídias, configuração e extensões.

| Caminho | Finalidade |
| --- | --- |
| `.env` | Porta, segredo privado e integrações opcionais |
| `data/configuration.json` | Configurações da instalação; acompanha a pasta do banco quando seu caminho muda |
| `data/launcher/` | Preferências e logs do launcher gráfico |
| `data/gravewright.sqlite3` | Banco padrão da aplicação |
| `data/media/` | Uploads privados e pacotes de módulos instalados |
| `data/compendiums/` | Coleções locais de conteúdo |
| `data/staticfiles/` | Assets coletados |
| `data/runner/` | Ferramentas gerenciadas, ambientes, caches e arquivos temporários |
| `data/updates/` | Transações de atualização, releases e cópias de recuperação retidas |
| `data/test-gravewright.sqlite3` | Banco de testes Django |
| `test-results/` | Logs, relatórios e capturas de testes no navegador |

Se alterar os caminhos do banco ou dos arquivos, crie as pastas necessárias e conceda escrita à conta do serviço. O desenvolvimento local usa um processo ASGI e Channels em memória. Hospedagem pública e múltiplos processos precisam de configuração adicional; veja [implantação](deployment.md).

## Problemas comuns

| Sintoma | Verificação |
| --- | --- |
| Tabela ausente / `no such table` | Use Verificar instalação e confira o caminho do banco informado |
| Campanhas antigas não aparecem | Confira o caminho; `db.sqlite3` na raiz não é o banco padrão configurado |
| Inicialização rejeita um valor | Confira a variável indicada; booleanos e limites são validados |
| Inicialização exige chave ou Redis | As configurações padrão do servidor com `DJANGO_DEBUG=false` exigem chave persistente e URL do Redis; o aplicativo nativo prepara seu runtime local automaticamente |
| Ferramenta preparada ausente | Use Reparar instalação no launcher nativo |
| Aplicativo nativo não abre | Confira permissões do arquivo e requisitos no guia da plataforma |
| Login ou WebSocket falha atrás de um proxy | Preserve o host e a porta usados pelo navegador; encaminhe o esquema pelo proxy confiável e confira **Configurações → Rede**. Veja [implantação](deployment.md) |
| Opções antigas de rede no `.env` não têm efeito | Use **Configurações → Rede**; endereços aceitos e cookies HTTPS não usam mais `GRAVEWRIGHT_PUBLIC_ORIGIN` ou `DJANGO_SECURE_COOKIES` |
| Porta 3000 ocupada | Altere a porta nas **Configurações** do launcher |
| Alterações não chegam a outro processo | Configure todos os processos com a mesma camada Redis |
| Tabuleiro vazio ou falha de renderização | Confira console, disponibilidade de WebGL e erros de recursos/rede |

Para verificações de desenvolvimento e preparo do navegador, continue em [testes](testing.md).
