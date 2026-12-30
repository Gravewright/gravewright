# Documentação

[English](README.md) · [Português (Brasil)](README.pt-BR.md) · [Página do projeto](../README.pt-BR.md)

Inglês é o idioma principal da documentação. Cada guia tem uma versão correspondente em português; identificadores, nomes de APIs e comandos permanecem iguais. Os guias descrevem a implementação deste checkout, inclusive suas limitações atuais. Documentos de direção identificam separadamente as capacidades propostas.

| Guia | O que explica |
| --- | --- |
| [Launcher gráfico](pt-BR/launcher.md) | Escolher um pacote por plataforma, preparar, iniciar, encerrar, reparar e atualizar uma instalação portátil |
| [Aplicativo Windows](pt-BR/windows-runner.md) | Preparo gráfico, configurações, início/encerramento e dados privados |
| [Aplicativo Linux](pt-BR/linux-runner.md) | Preparo pelo AppImage, requisitos, configurações e diagnósticos |
| [Aplicativo macOS](pt-BR/macos-runner.md) | Aplicativo Intel/Apple Silicon, preparo, configurações e diagnósticos |
| [Primeiros passos](pt-BR/getting-started.md) | Preparo do aplicativo nativo, configurações pela interface e primeiro acesso |
| [Atualização e recuperação](pt-BR/upgrading.md) | Atualização para a 0.6.0, migrações necessárias, atualização de dependências e recuperação por backup |
| [Guia de uso](pt-BR/user-guide.md) | Campanhas, cenas, fichas, diários e fluxos da mesa |
| [Diários e referências](pt-BR/journals.md) | Inserir vínculos no texto, abrir ferramentas nativas e preservar destinos privados ao editar ou copiar campanhas |
| [Endpoint MCP do mestre](pt-BR/mcp.md) | Configurar o assistente do mestre, editar mapas e Objetos Inteligentes, publicar cenas e gerar assets com ComfyUI opcional |
| [Gerenciamento de campanha](pt-BR/campaign-management.md) | Área do mestre, painel pessoal, planejador de sessões, cronologia, colunas de missões, conexões, prévia de jogador e histórico/lixeira |
| [PDF System](pt-BR/pdf-system.md) | Campos manuais para PDFs não editáveis, barras do token, rolagens salvas, cálculos, mapeamentos reutilizáveis, exportação e diagnósticos |
| [Relógios de progresso](pt-BR/clocks.md) | Progresso compartilhado, público, escopo de cena e relógios fixados na mesa e no gerenciamento |
| [Pistas](pt-BR/clues.md) | Descobertas progressivas, notas privadas do mestre, revelação aos jogadores e mecanismos do MapBuilder |
| [Mercadores](pt-BR/merchants.md) | Lojas com itens vinculados, preços, quantidades, dinheiro e imagem, abertas aos jogadores pelo mestre |
| [Baús de tesouro](pt-BR/treasure.md) | Baús com itens e dinheiro que os jogadores pegam ou dividem, com itens escondidos e lugar no mapa, e drops de criaturas que morrem |
| [Mapas mentais](pt-BR/mindmaps.md) | Grafos colaborativos de tópicos, vínculos autorizados com 37 tipos de recursos nativos e ações do MapBuilder |
| [Map Builder](pt-BR/map-builder.md) | Salas desenhadas, spray de objetos, mapas procedurais, biblioteca e pacotes com créditos, Objetos Inteligentes e atualização de cenas |
| [Importador/exportador Universal VTT](pt-BR/universal-vtt.md) | Fluxos de importação, mapas/paredes/portas/luzes nativos, avisos e recuperação de erros |
| [Direção dos Objetos Inteligentes](pt-BR/smart-objects-direction.md) | Etapas entregues do editor de nós, capacidades dos elementos, referências e extensões propostas |
| [Direção do tempo real](pt-BR/realtime-direction.md) | Etapas aprovadas para faixas do socket, contenção recuperável, um envelope por commit, envio só do que mudou e presença |
| [Direção das masmorras procedurais](pt-BR/procedural-dungeons-direction.md) | Etapas entregues do gerador e doze tipos de mapa, com propostas restantes identificadas separadamente |
| [Direção do hexcrawl](pt-BR/hexcrawl-direction.md) | Regra de coordenadas e etapas das cenas hexagonais, exploração e viagem, com a etapa entregue identificada |
| [Arquitetura](pt-BR/architecture.md) | Requisições, persistência, autorização e tempo real |
| [Mapa do código](pt-BR/code-map.md) | Responsabilidade de cada domínio e onde alterar |
| [Desenvolvimento](pt-BR/development.md) | Fluxo de contribuição, convenções e contratos |
| [API de módulos](pt-BR/module-api.md) | `setup(api)`: áreas da mesa, desenho no mapa, janelas, dados ao vivo, banco de dados e limites |
| [Proposta de evolução da API](pt-BR/module-api-proposal.md) | Estado da SDK 1.0, cobertura de sistemas de RPG e contratos propostos para execução, efeitos, andares e ciclo de vida dos dados |
| [Métodos de dados](pt-BR/api.md) | Segunda parte da API de módulos: ler e mudar os dados da mesa |
| [Pacotes](pt-BR/modules.md) | Manifesto, sistemas, compêndios, imagens, idiomas, confiança, instalação e publicação |
| [Atualizar um pacote antigo](pt-BR/module-upgrade.md) | Para pacotes publicados para o VTT 0.5.2 ou anterior |
| [Porte ético de módulos](pt-BR/ethical-module-porting.md) | Licenças, direitos sobre conteúdo e mapeamento para os domínios nativos |
| [Frontend](pt-BR/frontend.md) | Jinja2, Datastar, JavaScript, renderização e dependências |
| [Configuração](pt-BR/configuration.md) | Variáveis de ambiente, padrões e preferências persistidas |
| [Testes](pt-BR/testing.md) | Verificações Django, Node.js e regressões no navegador |
| [Implantação](pt-BR/deployment.md) | ASGI, Redis, armazenamento privado, backups e releases |

Políticas: [contribuição](../CONTRIBUTING.pt-BR.md), [segurança](../SECURITY.pt-BR.md), [licenciamento](../LICENSING.pt-BR.md), [permissão para módulos](../LICENSE-EXCEPTION.pt-BR.md), [avisos de terceiros](../THIRD_PARTY_NOTICES.pt-BR.md).

Para a implementação de dados, consulte os documentos existentes de [arquitetura da gramática](../gravewright/dice/grammar/ARCHITECTURE.pt-BR.md) e [notação](../gravewright/dice/grammar/notation/GRAMMAR.pt-BR.md).

Os contratos de módulos processáveis por máquina ficam em [contracts/](../gravewright/modules/contracts/).

Versão atual do projeto: [Gravewright 0.6.0 — Alpha](releases/0.6.0.md). Módulos usam `setup(api)`, com dados ao vivo, registros persistentes e um leitor de PDF compartilhado. As [notas da 0.5.1](releases/0.5.1.md) cobrem mercadores e baús em qualquer sistema; as [notas da 0.5.0](releases/0.5.0.md) cobrem mapas hexagonais, mapas dentro de mapas, exploração e viagem. Veja [atualização e recuperação](pt-BR/upgrading.md) antes de atualizar.

As notas históricas permanecem: [0.4.4](releases/0.4.4.md) cobre o treino de paredes sem cota de amostras; [0.4.3](releases/0.4.3.md) cobre treino e refino de paredes, terreno explorado, câmera que acompanha tokens e movimento diagonal; [0.4.0](releases/0.4.0.md) cobre o launcher gráfico, assistente e migração das configurações; [0.3.9](releases/0.3.9.md) cobre módulos de compêndio, compêndios de diários e atualizações independentes das camadas da cena; [0.3.8](releases/0.3.8.md) cobre iniciativa em lote, dock pessoal e medições compartilhadas; [0.3.7](releases/0.3.7.md) cobre desempenho em tempo real e leituras limitadas de projeções; [0.3.2](releases/0.3.2.md) cobre preparação de campanha, histórico/lixeira de diários, relógios, pistas, mapas mentais e mapeamento PDF; [0.3.1](releases/0.3.1.md) cobre formulários, modelos de objetos e sincronização de cenas; [0.3.0](releases/0.3.0.md) cobre o Map Builder original e o suporte a Universal VTT; [0.2.3](releases/0.2.3.md) preserva o histórico anterior. A numeração e as informações de migração históricas descrevem aquelas releases, não a versão atual.
