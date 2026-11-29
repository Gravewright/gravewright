# Documentação

[English](README.md) · [Português (Brasil)](README.pt-BR.md) · [Página do projeto](../README.pt-BR.md)

Inglês é o idioma principal da documentação. Cada guia tem uma versão correspondente em português; identificadores, nomes de APIs e comandos permanecem iguais. Os guias descrevem a implementação deste checkout, inclusive suas limitações atuais. Documentos de direção identificam separadamente as capacidades propostas.

| Guia | O que explica |
| --- | --- |
| [Executor Windows](pt-BR/windows-runner.md) | Instalação com dois cliques, execução local, atalho com ícone e dados pessoais |
| [Executor Linux](pt-BR/linux-runner.md) | Detecção da distribuição, ferramentas privadas, execução local e verificações sem perguntas |
| [Executor macOS](pt-BR/macos-runner.md) | Instalação Intel/Apple Silicon, launcher pelo Finder, ferramentas privadas e execução local |
| [Primeiros passos](pt-BR/getting-started.md) | Dependências, configuração, migrações e primeiro acesso |
| [Atualização e recuperação](pt-BR/upgrading.md) | Preparação para a 0.3.3, migrações necessárias, atualização de dependências e recuperação por backup |
| [Guia de uso](pt-BR/user-guide.md) | Campanhas, cenas, fichas, diários e fluxos da mesa |
| [Diários e referências](pt-BR/journals.md) | Inserir vínculos no texto, abrir ferramentas nativas e preservar destinos privados ao editar ou copiar campanhas |
| [Gerenciamento de campanha](pt-BR/campaign-management.md) | Área do mestre, painel pessoal, planejador de sessões, cronologia, colunas de missões, conexões, prévia de jogador e histórico/lixeira |
| [PDF System](pt-BR/pdf-system.md) | Campos manuais para PDFs não editáveis, barras do token, rolagens salvas, cálculos, mapeamentos reutilizáveis, exportação e diagnósticos |
| [Relógios de progresso](pt-BR/clocks.md) | Progresso compartilhado, público, escopo de cena e relógios fixados na mesa e no gerenciamento |
| [Pistas](pt-BR/clues.md) | Descobertas progressivas, notas privadas do mestre, revelação aos jogadores e mecanismos do MapBuilder |
| [Mapas mentais](pt-BR/mindmaps.md) | Grafos colaborativos de tópicos, vínculos autorizados com 37 tipos de recursos nativos e ações do MapBuilder |
| [Map Builder](pt-BR/map-builder.md) | Primeiro projeto, Tiles/Pintura, fundo de mapa pronto, camadas, salvamento, Objetos Inteligentes e atualização de cenas |
| [Importador/exportador Universal VTT](pt-BR/universal-vtt.md) | Fluxos de importação, mapas/paredes/portas/luzes nativos, avisos e recuperação de erros |
| [Direção dos Objetos Inteligentes](pt-BR/smart-objects-direction.md) | Etapas entregues do editor de nós, capacidades dos elementos, referências e extensões propostas |
| [Direção do tempo real](pt-BR/realtime-direction.md) | Etapas aprovadas para faixas do socket, contenção recuperável, um envelope por commit, envio só do que mudou e presença |
| [Direção das masmorras procedurais](pt-BR/procedural-dungeons-direction.md) | Gerador proposto de masmorras no Map Builder, com fechaduras, chaves e perigos feitos de Objetos Inteligentes |
| [Arquitetura](pt-BR/architecture.md) | Requisições, persistência, autorização e tempo real |
| [Mapa do código](pt-BR/code-map.md) | Responsabilidade de cada domínio e onde alterar |
| [Desenvolvimento](pt-BR/development.md) | Fluxo de contribuição, convenções e contratos |
| [API](pt-BR/api.md) | Fachada Python, API do navegador e transportes |
| [Módulos](pt-BR/modules.md) | Manifestos, confiança, ciclo de vida e exemplos |
| [Porte ético de módulos](pt-BR/ethical-module-porting.md) | Licenças, direitos sobre conteúdo e mapeamento para os domínios nativos |
| [Frontend](pt-BR/frontend.md) | Jinja2, Datastar, JavaScript, renderização e dependências |
| [Configuração](pt-BR/configuration.md) | Variáveis de ambiente, padrões e preferências persistidas |
| [Testes](pt-BR/testing.md) | Verificações Django, Node.js e regressões no navegador |
| [Implantação](pt-BR/deployment.md) | ASGI, Redis, armazenamento privado, backups e releases |

Políticas: [contribuição](../CONTRIBUTING.pt-BR.md), [segurança](../SECURITY.pt-BR.md), [licenciamento](../LICENSING.pt-BR.md), [permissão para módulos](../LICENSE-EXCEPTION.pt-BR.md), [avisos de terceiros](../THIRD_PARTY_NOTICES.pt-BR.md).

Para a implementação de dados, consulte os documentos existentes de [arquitetura da gramática](../gravewright/dice/grammar/ARCHITECTURE.pt-BR.md) e [notação](../gravewright/dice/grammar/notation/GRAMMAR.pt-BR.md).

Os contratos de módulos processáveis por máquina ficam em [contracts/](../gravewright/modules/contracts/), acompanhados da [nota de transporte](../gravewright/modules/contracts/transport.pt-BR.md).

Versão atual do projeto: [Gravewright 0.3.10 — Alpha](releases/0.3.10.md). Esta versão divide mensagens de tempo real acima de 512 KiB em partes abaixo do limite de frame do Daphne, guarda diretórios de compêndio no navegador entre visitas e recusa comandos grandes demais sem o loop de reconexão que eles causavam. Cada entrega em tempo real resolve o acesso do membro uma vez, leituras do armazenamento de módulos não pegam mais o lock de escrita do banco e o Runner grava em `data/logs/server.log` avisos do servidor, erros HTTP e diagnósticos do lock do banco com data e hora. Não há novas migrações de banco em relação à 0.3.9. Veja [atualização e recuperação](pt-BR/upgrading.md) antes de atualizar uma instalação existente.

As notas históricas permanecem: [0.3.9](releases/0.3.9.md) cobre módulos de compêndio, compêndios de diários e atualizações independentes das camadas da cena; [0.3.8](releases/0.3.8.md) cobre iniciativa em lote, dock pessoal e medições compartilhadas; [0.3.7](releases/0.3.7.md) cobre desempenho em tempo real e leituras limitadas de projeções; [0.3.2](releases/0.3.2.md) cobre preparação de campanha, histórico/lixeira de diários, relógios, pistas, mapas mentais e mapeamento PDF; [0.3.1](releases/0.3.1.md) cobre formulários, modelos de objetos e sincronização de cenas; [0.3.0](releases/0.3.0.md) cobre o Map Builder original e o suporte a Universal VTT; [0.2.3](releases/0.2.3.md) preserva o histórico anterior. A numeração e as informações de migração históricas descrevem aquelas releases, não a versão atual.
