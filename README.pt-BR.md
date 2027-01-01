# Gravewright VTT

[English](README.md) · [Português (Brasil)](README.pt-BR.md)

[Site](https://gravewright.com/pt-br.html) · [Demo no navegador](https://gravewright.com/play/) · [Downloads](https://github.com/Gravewright/gravewright/releases/latest) · [Wiki de uso](https://gravewright.com/wiki/pt-BR/)

> **Software em Alpha.** Recomendado para testes, preparação e sessões experimentais.
> Campanhas longas ainda não são recomendadas. Faça backups antes de atualizar.

Gravewright é uma mesa virtual que você pode hospedar para jogar RPG pelo navegador. Este repositório contém a implementação em Django: páginas renderizadas com Jinja2, interações com Datastar, tabuleiro JavaScript/PixiJS e WebSockets com Django Channels.

A versão atual do projeto é **0.6.1**, uma prévia alpha. O código inclui campanhas, mapas e cenas, fichas independentes por sistema e o PDF System integrado, tokens, chat e dados, diários e missões, relógios de progresso e pistas, mapas mentais colaborativos, áudio, cartas, combate, compêndios e módulos instaláveis. Regras e tipos de documento pertencem aos provedores de cada sistema. O [guia de uso](docs/pt-BR/user-guide.md) apresenta os principais fluxos e as limitações atuais; consulte os [identificadores da versão](docs/pt-BR/development.md#identificadores-da-versão) para os nomes de pacotes e tags.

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

## Novidades da 0.6.1

- Reutilize mapas alinhados como andares, com ferramentas na lista de cenas, aberturas e escadas automáticas. Campanhas existentes só são convertidas por ação explícita.
- A travessia preserva identidades dos tokens, permissões e o combate compartilhado. A SDK 1.0.1 adiciona operações compatíveis de andares.
- Atualize o Translator para 0.2.1 para os novos textos. As funcionalidades estão congeladas para a primeira versão estável; a API continua em desenvolvimento.

## Novidades da 0.6.0

- Módulos e sistemas usam `setup(api)`: áreas, janelas, dados ao vivo, registros persistentes e um leitor de PDF compartilhado. Pacotes da API anterior precisam de versões compatíveis.
- Arquivos de pacotes podem seguir as permissões dos compêndios. Atualize o Translator para 0.2.1 para os textos novos.

## Novidades da 0.5.2

- Mesas abertas por HTTP na rede local ou em uma VPN abrem as fichas de todos os sistemas, sem flag no navegador.

## Novidades da 0.5.1

- Mercadores e baús funcionam em todo sistema: a lista tem só equipamentos, o preço vem do item e dá para escrever um item na hora.
- Compra e venda ficam lado a lado na janela do mercador.

## Novidades da 0.5.0

- Cenas e projetos do Map Builder em hexágonos, com tiles, névoa e mapas-múndi gerados em hexágonos inteiros.
- Mapas dentro de mapas: regiões e pontos de interesse abrem um continente, uma floresta ou uma masmorra, e uma trilha leva de volta.
- Exploração célula a célula e viagem com rotas, custo por terreno, datas, encontros e registro.
- Mercadores que compram e vendem, baús de tesouro e saque que aparece em criaturas marcadas como mortas.
- A névoa manual e a escuridão total são aplicadas pelo servidor: os jogadores não recebem nada do que está escondido.

## Novidades da 0.4.6

- Jogadores e streamers recebem só os tokens, combatentes, sons e objetos do mapa que podem ver ou ouvir. Portas secretas não descobertas chegam como paredes comuns.
- Marque um token como morto pelo menu dele ou pela lista de iniciativa; módulos e sistemas podem usar a mesma API.
- Antes de instalar uma atualização, o proprietário vê quais módulos param de funcionar e em quais mesas.
- Português, espanhol e qualquer outro idioma vêm de pacotes, como o Translator.

## Novidades da 0.4.5

- **Revelar** nas janelas de diários, personagens, fichas de token, itens, relógios, pistas e mapas mentais abre uma visualização temporária e somente para leitura para os jogadores escolhidos, sem alterar as permissões salvas.
- Defina o acesso padrão e exceções por jogador para relógios, pistas e mapas mentais.
- Sistemas podem aplicar uma variante de regras à mesa inteira; documentos da outra variante ficam armazenados e ocultos até que ela seja selecionada de novo.
- O sino de atualizações do proprietário também lista módulos e sistemas mais novos do Marketplace.
- Compêndios usam rolagem contínua e carregam um documento só ao abrir a prévia.

## Novidades da 0.4.4

- O treino de paredes não para mais em uma cota de amostras dividida por todos os mapas da campanha.
- Confirmar uma detecção mantém as paredes revisadas e descarta os dados temporários de treino daquele mapa; o trabalho pendente em outros mapas é preservado.

## Novidades da 0.4.3

- Pinte amostras de paredes, não paredes e áreas ignoradas diretamente no mapa; veja a prévia com modelos de treino por arquitetura.
- Refine os traços centrais, edite nós individuais e remova paredes ou portas selecionadas.
- Mantenha o terreno explorado visível em cinza, teste colisões do GM com paredes e acompanhe tokens com a câmera.
- Mova tokens na diagonal com o mouse ou combinando as setas.
- Treino e refino liberam o banco durante o cálculo para não atrasar a presença na mesa.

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

Veja as [notas completas da 0.6.1](docs/releases/0.6.1.md#português).

Baixe o ZIP completo da plataforma na [release 0.6.1](https://github.com/Gravewright/gravewright/releases/tag/v0.6.1),
confira o SHA-256 e extraia para uma pasta gravável. Abra o launcher ao lado dos
arquivos do projeto e clique em **Preparar e iniciar**.

| Plataforma | Aplicativo nativo | Guia |
| --- | --- | --- |
| Windows x64 | `Gravewright.exe` | [Instalação Windows](docs/pt-BR/windows-runner.md) |
| Linux x86_64 | `Gravewright.AppImage` | [Instalação Linux](docs/pt-BR/linux-runner.md) |
| macOS Intel / Apple Silicon | `Gravewright.app`, conforme sua arquitetura | [Instalação macOS](docs/pt-BR/macos-runner.md) |

O [launcher](docs/pt-BR/launcher.md) mostra progresso, inicia e para o servidor,
abre logs e oferece verificação e reparo. Mantenha a pasta extraída completa.
A primeira preparação precisa de internet para dependências ausentes;
ferramentas, caches, preferências e campanhas ficam dentro dessa pasta.
O AppImage exige glibc 2.35+ e FUSE. O macOS exige 13.5+; a preparação no Intel
exige também as Command Line Tools da Apple. Os pacotes não têm assinatura e
os de macOS ainda não têm notarização.

A instalação, configuração e execução acontecem pela interface gráfica.
**A primeira atualização da 0.4.0 ou anterior para a 0.4.1 exige o pacote completo
da plataforma**: o atualizador antigo depende dos instaladores que foram
removidos. Pare o VTT, feche o launcher e faça backup conjunto de `.env`, `data/`
e extensões locais. Preserve esses caminhos ao substituir os arquivos e abra
o aplicativo nativo novo em **Preparar e iniciar**. Recarregue as abas depois.
O novo runtime mantém as próximas atualizações e a recuperação pela interface.
Veja [atualização e recuperação](docs/pt-BR/upgrading.md).

A maioria das preferências da instalação fica em **Configurações** e
`data/configuration.json`; a aplicação migra valores reconhecidos do `.env` antigo
com uma cópia privada para recuperação. As configurações de cada mesa continuam
na própria mesa. O servidor escuta em todas as interfaces; revise as
[configurações de rede e hospedagem](docs/pt-BR/deployment.md) antes de convidar jogadores.

Comece pelo [Map Builder](docs/pt-BR/map-builder.md) para mapas editáveis e pelo
[Universal VTT](docs/pt-BR/universal-vtt.md) para importações suportadas. O
[guia do assistente](docs/pt-BR/mcp.md) explica modelos externos, permissões MCP,
importação de imagens e o fluxo opcional com ComfyUI.

## Para desenvolvedores

Contribuidores podem usar o [ambiente de desenvolvimento](docs/pt-BR/development.md)
e seus comandos Python internos. A instalação para jogar usa os aplicativos
nativos acima.

Comece pelo [índice da documentação](docs/README.pt-BR.md), pela [arquitetura](docs/pt-BR/architecture.md) e pelo [mapa do código](docs/pt-BR/code-map.md).

| Área | Por onde começar |
| --- | --- |
| Inicialização, configuração e rotas | `main.py`, `manage.py`, `config/` |
| Regras de negócio e persistência | `gravewright/<domínio>/services.py`, `models.py` |
| Autenticação WebSocket e despacho de comandos | `gravewright/realtime/` |
| Composição da mesa e código do navegador | `gravewright/table/`, `gravewright/maps/frontend/` |
| Módulos, contratos e SDK | `gravewright/modules/` |
| Cenários de regressão no navegador | `tests/e2e/` |

Para escrever um módulo, comece pela [API de módulos](docs/pt-BR/module-api.md); os [métodos de dados](docs/pt-BR/api.md) e o [guia de pacotes](docs/pt-BR/modules.md) a completam. O [guia de frontend](docs/pt-BR/frontend.md) apresenta os recursos estáticos, a renderização e os contratos gerados.

Sistemas e seu conteúdo são distribuídos separadamente. Confira o guia de instalação e os requisitos de host de cada pacote no [Marketplace](https://github.com/Gravewright/marketplace).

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
