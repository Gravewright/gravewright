# Detectar paredes

[Documentação](../README.md) · [English](../en/wall-training.md)

A varinha da camada **Paredes** abre controles compactos na janela padrão do
sistema (restaurar layout, destacar, minimizar, fechar). A pintura continua
diretamente sobre o mapa da mesa.
A janela tem no máximo 320 pixels de largura, inclusive em layouts restaurados,
com classes e tamanho do pincel em duas colunas. Arrastar o cabeçalho mantém o
mapa parado; mover o cursor do pincel não redesenha a camada de amostras.

**Arquitetura** orienta as linhas centrais: **Reta** favorece segmentos mais longos e
ajusta retas horizontais, verticais e diagonais de 45°, **Orgânica** preserva mais detalhes
das curvas de cavernas e **Híbrida** (padrão) equilibra os dois comportamentos.
A opção também escolhe o perfil de treino: Reta usa descritores
direcionais de linhas a 0°, 45°, 90° e 135°; Orgânica usa descritores de cristas,
curvatura e contraste local independentes da orientação; Híbrida combina ambos.
Cor e textura local são compartilhadas. São características aprendidas, sem
substituir as marcações do mestre. A seleção é mantida ao voltar para **Mais
amostras**; cada nova prévia retreina com o perfil escolhido e as amostras
existentes, sem mudar seus rótulos.
A arquitetura também escolhe um algoritmo de treinamento distinto: **Reta →
Extra Trees**, **Orgânica → Random Forest**, **Híbrida → Gradient Boosting**.
Os perfis de características são mantidos; trocar a arquitetura muda tanto o
modelo quanto os descritores de entrada. Essas associações são padrões de uso,
sem comprovar que um algoritmo seja o melhor para todo mapa desse estilo.
Compare resultados em mapas representativos reservados para avaliação antes de
concluir que um modelo é mais preciso em cavernas ou arquitetura mista.

A detecção exige pelo menos **15 regiões verdes separadas** nas amostras de treino do mapa atual, além de exemplos de **Não parede**. O contador considera regiões pintadas conectadas, não pixels, células de armazenamento ou pinceladas repetidas sobre a mesma região. Marcações encostadas contam como uma. Cada cena tem suas próprias marcações, inclusive cenas que usam a mesma imagem. Amostras de avaliação e Ignorar não contam. Apagar, trocar a classe e Desfazer/Refazer atualizam o total. Essa verificação usa separação geométrica; não identifica se duas marcações pertencem à mesma parede física.


As amostras, a contagem mínima e o treino são isolados por cena e imagem atual. Abrir outro mapa carrega suas próprias marcações salvas (zero em um mapa não marcado); voltar restaura as marcações originais. Trocar de cena fecha a ferramenta e limpa a prévia e o histórico de Desfazer/Refazer. Amostras de treino de outros mapas nunca entram no classificador atual. Somente mapas explicitamente reservados para avaliação podem contribuir com métricas; eles não treinam o modelo nem liberam a detecção. O modelo em cache é vinculado à cena e à imagem; modelos antigos da campanha exigem novo treino, preservando as marcações salvas.

Não há limite de quantidade de amostras. Fechar a ferramenta ou trocar de mapa
mantém as marcações pendentes. Confirmar cria as paredes revisadas e descarta, na
mesma transação, as amostras da cena (inclusive de imagens anteriores), o modelo,
a avaliação e o histórico de treino/prévia do banco. O trabalho pendente de outros
mapas é preservado. Reabrir após confirmar começa em 0/15. Uma falha na confirmação
preserva o trabalho; repetir a mesma requisição não duplica paredes. Fechar a
ferramenta também libera seus canvases e histórico da memória do navegador.

1. Pinte exemplos de **Paredes** ou **Não parede**. A **Borracha** remove apenas
   as marcações tocadas; repintar muda a classe. Cada traço salva suas amostras.
2. **Detectar paredes** treina o classificador selecionado e mostra uma prévia
   dos segmentos no mapa atual. Essa etapa não altera as paredes da cena.
3. Opcionalmente, **Refinar** limpa a prévia atual uma vez, sem treinar novamente
   nem salvar paredes. Confira as linhas atualizadas no mapa.
4. **Mais amostras** retorna à pintura. **Confirmar** adiciona exatamente os
   segmentos da prévia como paredes comuns e editáveis e descarta os dados temporários
   do treino. As paredes existentes
   são mantidas e duplicatas exatas são ignoradas. Fechar descarta a prévia não
   confirmada.

O refinamento segue esta ordem: remover traços abertos curtos e isolados; colapsar
elos minúsculos e sólidos presos a uma parede em sua linha central; podar ramos
curtos com ponta livre; unir pontas próximas que apontem uma para a outra com
evidência de parede; simplificar conforme a arquitetura. As junções são
recalculadas entre as etapas. Polígonos fechados e soltos, incluindo pilares
pequenos de cavernas, continuam fechados. Elos com interior de não parede ou
marcação explícita de parede não são colapsados. Um elo preso por apenas uma
junção perde seu pequeno ressalto; um prolongamento significativo com suporte
permanece como um traço terminal, preservando a parede. Âncoras verdes e trechos
curtos cortados pelas exclusões são protegidos. A união de vãos usa as mesmas
verificações conservadoras de passagens da detecção. Reta ajusta as direções a
0°/45°/90° e recalcula cantos por interseção; Orgânica preserva curvas e Híbrida
usa simplificação intermediária. Vermelho e roxo cortam as linhas prontas ao
final, sem fechar nem contornar áreas excluídas. Refinar reutiliza o modelo
treinado, calcula o suporte em memória e não grava imagens. A ação substitui a
prévia assinada; somente **Confirmar** altera as paredes da cena. Repetir a mesma
operação não duplica efeitos, e uma prévia já refinada não sofre limpeza cumulativa.

O refinamento reconhece contatos exatos no meio de um segmento e elimina
subdivisões sobrepostas antes de analisar as conexões. Pequenos conjuntos de
polígonos sólidos com diagonais internas podem virar uma linha ou ramificação
conectada; seus limites acompanham a espessura local da parede. Traços abertos
isolados usam um limite de 18–24 pixels do classificador, preservando paredes
conectadas e trechos marcados ou cortados por exclusões. Um atalho sem suporte
impede apenas a simplificação local, não a da parede inteira. Subdivisões
colineares são unidas sem deslocar a parede, inclusive nos trechos pintados,
reduzindo a quantidade de objetos de parede salvos. Essas verificações preservam
pilares fechados e soltos e mantêm o corte final das áreas excluídas.

Pequenas árvores desconectadas também são removidas quando sua extensão é menor
que 24 pixels do classificador e o comprimento total é menor que 48, salvo se
estiverem pintadas ou cortadas por uma exclusão. Os fiapos são podados em passadas
sucessivas com um limite acumulado de 12–18 pixels, conforme a espessura local,
para que revelar outro ramo não permita apagar uma parede indefinidamente.
Um elo sólido curvo com dois lados pode virar uma linha central que acompanha
a curva quando uma ligação reta não tem suporte.
Se a linha central não tiver suporte, fica o lado existente mais curto;
essa alternativa remove o lado redundante sem criar uma nova ligação.

A simplificação de curvas tolera pequenas irregularidades de textura incerta
ao lado de uma parede existente, mas rejeita pixels classificados com segurança
como não parede. Esse suporte serve apenas para reduzir detalhes e colapsar
ruído conectado; não detecta novas paredes nem une vãos. Refinar limita os
desvios a 4 pixels do classificador em Orgânica, 4,5 em Híbrida e 5 em Reta,
exigindo que cada atalho permaneça em pixels com suporte de parede. Traços
verdes contínuos mantêm suas pontas e junções; as subdivisões internas só podem
ser unidas dentro da área pintada. Ciclos pintados mantêm uma dobra em cada lado
para não virarem linhas duplicadas. Ignorar corta o resultado final, sem gerar
vértices extras ao redor da sua borda. A prévia inicial também simplifica
detalhes de textura, com tolerâncias menores que Refinar.

Use **W** para paredes, **E** para borracha, **G** para não parede e **I** para ignorar. **A** ou **−**
reduz a espessura; **D** ou **+** aumenta. O slider ajusta a espessura do pincel e
da linha entre 1 e 64 pixels. Os atalhos funcionam apenas com a ferramenta ativa,
respeitando campos de texto e outras modais. A borracha sempre usa pincel circular
com tamanho próprio. Ao selecioná-la, o tamanho da borracha é restaurado e Forma
fica travada em Pincel; ao voltar para Paredes, Não parede ou Ignorar, a forma e a
espessura da pintura são restauradas. O slider e os atalhos de tamanho alteram
apenas o tamanho da ferramenta ativa.

Os botões com ícones **Desfazer** e **Refazer**, à direita de Arquitetura, restauram
pintura, troca de classe, Ignorar e borracha, em até 50 passos enquanto a
ferramenta permanece aberta. Um novo traço que altere marcações descarta Refazer.
Os botões ficam desativados durante traços, requisições e prévia, ou quando não há
histórico disponível. Forma e espessura não são alteradas. Fechar ou recarregar
limpa o histórico da janela, mantendo as marcações salvas. O servidor registra
alterações numéricas compactadas nos recibos das operações, sem imagens. A
restauração verifica usuário, cena, imagem, revisão e marcações atuais; tentativas
repetidas reutilizam o recibo, e conflitos recarregam as marcações mais recentes
sem sobrescrever o trabalho de outro mestre. Desfazer não remove paredes já
confirmadas na cena.

O treino/detecção e o refino exibem uma barra de atividade indeterminada até
a requisição terminar ou falhar. O estado traduzido identifica a operação;
nenhuma porcentagem é estimada. A preferência por movimento reduzido desativa
a animação.

Escolha **Pincel**, **Retângulo**, **Polígono** ou **Linha**. Arraste para pintar,
preencher um retângulo ou traçar uma linha espessa. Clique nos vértices do polígono
e conclua com duplo clique, Enter ou clicando no primeiro vértice; Backspace remove
o último vértice. Escape cancela a forma em andamento antes de fechar a janela.
Todas as formas permitem marcar as duas classes e ignorar; apagar sempre usa o pincel. Arraste com o botão
direito para mover o mapa; a roda controla o zoom. O limite do mestre é 12,8×;
o dos jogadores continua em 3,2×.

## Modelo, armazenamento e consistência

O servidor usa `ExtraTreesClassifier` do scikit-learn em Reta e
`RandomForestClassifier` em Orgânica: 64 árvores, pesos balanceados por classe,
semente determinística, profundidade máxima 12 e 128 folhas por árvore. Híbrida
usa `GradientBoostingClassifier`: 64 árvores de regressão sequenciais,
profundidade 3, até 8 folhas por árvore, taxa de aprendizado 0,1 e a mesma semente
determinística. Os pesos das amostras aplicam o mesmo balanceamento de classes
usado pelas florestas. Na detecção, o peso de não parede é multiplicado por 1,25;
áreas negativas maiores não dominam os exemplos de parede. São necessários
exemplos das duas classes de treino. O treino legado mantém pesos iguais
entre classes. As árvores são
salvas como vetores numéricos em JSON; não são gravados arquivos pickle, imagens
de amostras, recortes ou caches de imagens.
Os modelos usam o formato versionado `wall-ensemble-pixels-v4` e registram o
algoritmo, a arquitetura e a quantidade de atributos (25 em Reta, 26 em Orgânica, 34 em
Híbrida). Treino, avaliação em mapas reservados e previsão usam o mesmo perfil
em todos os mapas; vetores com dimensões incompatíveis são recusados. Os atributos
compartilhados de cor e textura usam cálculo estável de variância. Os descritores
direcionais abrangem 9 e 17 pixels; os orgânicos usam autovalores da Hessiana
normalizados por escala e contraste local nas escalas 1, 2 e 4. A previsão das
florestas calcula a média das probabilidades das folhas. O boosting armazena o
logaritmo inicial da razão de chances, a taxa de aprendizado e os valores das
folhas de regressão, aplicando a função logística à pontuação acumulada. A
avaliação individual e a previsão em lotes são comparadas às probabilidades do
scikit-learn após a serialização em JSON. Modelos Extra Trees v1 por blocos, v2
por pixels e v3 com perfis continuam legíveis; a próxima detecção treina
automaticamente o modelo v4 escolhido.
Rótulos, identificadores de origem,
coordenadas, sequências compactas de pixels e descritores numéricos ficam no banco
da campanha. Os blocos originais do mapa são lidos em memória para calcular
características de cor, contraste, bordas e luminosidade.

As marcações vencem a previsão após a suavização: pixels vermelhos de **Não
parede** são zerados e verdes de **Paredes** são forçados na máscara de detecção.
A limpeza protege paredes marcadas explicitamente. O último traço substitui o
rótulo anterior.

**Ignorar (I)**, em roxo, é opcional: não tem rótulo de classe nem descritores e
não fornece exemplos ao treino ou à avaliação. A máscara usada para traçar as
linhas centrais permanece intacta nessa área. Depois da simplificação e do
alinhamento, as linhas prontas são recortadas exatamente nas bordas dos pixels
ignorados. Paredes atravessando a área param nessas bordas, sem fechar o vão ou
contornar a área. Isso não ensina que áreas semelhantes são negativas: use **Não
parede** em rochas, logos e outras texturas indesejadas para ensinar essa diferença.
**Mais amostras** permite corrigir degraus e desníveis ambíguos. Ignorar é salvo
como rótulo nulo pela migração `0019`, preservando os rótulos booleanos existentes.

O treino usa um nível da pirâmide de imagem com até 1024 pixels no maior lado.
As marcações são agrupadas por classe em células de 32 pixels, com limite de
2.000 amostras por campanha. A detecção seleciona até 32 pixels pintados por
célula/classe e usa os mesmos descritores de cor, contraste em múltiplas escalas,
gradientes e cristas por pixel no treino e na previsão. As matrizes de atributos
ficam na memória. Marcações existentes são reaproveitadas; **Detectar paredes**
retreina automaticamente os modelos antigos por blocos. As rotas legadas de
treino/prévia mantêm a compatibilidade com o formato por blocos.

A prévia reduz as regiões previstas como parede a linhas centrais únicas usando
o [afinamento de Zhang–Suen](https://doi.org/10.1145/357994.358023), implementado com
as dependências NumPy/SciPy existentes. Encontros compartilham exatamente as mesmas
extremidades; as paredes de uma sala formam um único circuito, sem duplicar a
borda interna e a externa. Pequenos fragmentos isolados e ramificações terminais
curtas são removidos. A limpeza de componentes considera área, extensão,
distância de componentes maiores e marcações explícitas de parede; uma parede
curta conectada a outra maior não é tratada como fragmento isolado. A poda compara
a espessura do ramo com a parede à qual ele está preso, preserva ramos curtos
substanciais e marcações verdes explícitas e nunca remove um circuito fechado.
Manchas compactas que se reduzem a um ponto não geram um segmento de parede.

Pontas livres próximas podem ser unidas quando ambas apontam para o vão, as
espessuras são compatíveis e o classificador sustenta uma interrupção curta e
incerta. A busca é limitada a 24 pixels do classificador; os trechos sem apoio
somam no máximo 8 pixels, com limites menores para paredes finas. Pixels com forte
indicação de não parede, aberturas maiores, pontas desalinhadas e qualquer marca
vermelha ou roxa impedem a união. Uma ponta isolada não é estendida em direção a
uma passagem. Vãos maiores e ambíguos ficam para amostras verdes ou paredes manuais;
a proximidade, sozinha, não justifica fechar uma porta.

A prévia tem até 1.024 segmentos. A simplificação aumenta conforme a arquitetura:
3–6 pixels do classificador em Híbrida, 1,5–6 em Orgânica e 4–8 em Reta. Cada reta
simplificada é verificada contra a região prevista como parede para não cortar
pixels classificados como não parede. Reta ajusta linhas a múltiplos de 45° e
recalcula os cantos pelas interseções, movendo coordenadas em até 6 pixels do
classificador por eixo. O deslocamento de cada canto também precisa permanecer
dentro da parede, impedindo que o ajuste salte sobre uma passagem classificada.
Os encontros permanecem conectados. Movimentos sem apoio
na parede ou excessivos são recusados; exclusões pintadas têm prioridade sobre
o alinhamento. O recorte final não cria paredes nas bordas. Geometrias que ainda ultrapassem o limite são
recusadas antes da confirmação; nunca são truncadas para caber. Omissões e falsos
positivos ainda precisam de mais exemplos ou correção manual. O zoom não aumenta
a resolução do modelo. Nenhum arquivo de imagem ou cache de atributos é gravado.

Coletar amostras não transmite recarga da cena nem busca a imagem novamente.
A confirmação usa uma prévia assinada, vinculada à imagem, à revisão do treino e
ao estado da cena. Uma prévia alterada ou expirada exige nova detecção. Repetir a
mesma operação não duplica paredes. Somente a confirmação transmite alterações
das camadas da cena, sem recarregar os blocos da imagem. Todas as operações são
exclusivas do mestre.

As marcações quadradas anteriores continuam utilizáveis até confirmar. Backups
completos do banco incluem o treino pendente; exportações portáteis e pontos de
restauração da campanha não o incluem. Backups anteriores não são reescritos ao
descartar um treino.

## A meta de 70%

A meta continua sendo 70% de acurácia balanceada média em mapas reservados, não
um resultado garantido. O servidor mantém divisões independentes de avaliação e
calcula a média dos acertos de cada classe por mapa, depois a média entre mapas
aptos, com pesos iguais. Imagens idênticas não podem entrar no treino e na
avaliação. Mapas com menos de dois exemplos de qualquer classe são excluídos.
Os controles compactos omitem esses diagnósticos; a avaliação permanece disponível
no serviço para testes e análise. Testes sintéticos validam o funcionamento, não
a acurácia em mapas reais representativos.

Validação: `gravewright.maps.tests.test_wall_training`, testes Node de zoom e
atalhos e `tests/e2e/wall_training.py` cobrem modelo, isolamento, prévia/confirmação,
repetição segura, ausência de gravação de imagens de amostras, ausência de recargas
ao pintar, zoom, atalhos e janela padrão em en/pt-BR/es.

## Transações do banco

Leitura da imagem, máscaras e atributos das amostras, treino, previsão, refino e
montagem da resposta acontecem antes da transação de escrita. A transação final
confere novamente o acesso do mestre, a revisão original do treino, os metadados
da cena/imagem de cada mapa usado e a revisão da cena vinculada à prévia. Só então
grava amostras/modelo, paredes confirmadas e recibo da operação juntos. Um resultado
desatualizado retorna conflito; nunca sobrescreve amostras recentes nem adota sua
revisão silenciosamente. Entregas simultâneas da mesma requisição reutilizam o
recibo, sem duplicar edições ou paredes. A resposta do recibo também é montada fora
do bloqueio. Assim, o cálculo demorado não mantém o bloqueio de escrita do SQLite
nem atrasa a renovação de presença. O tempo do cálculo ainda depende do mapa e do
modelo selecionado.

`gravewright.maps.tests.test_wall_training_transactions` verifica a renovação de
presença por outra conexão ao banco durante as etapas pesadas, alterações
concorrentes de amostras/cena/imagem, revogação de permissões e repetição simultânea
da mesma requisição.

## Traduções da interface

A ferramenta usa o adaptador oficial do Translator nos controles, guia, progresso,
rótulos de acessibilidade e erros do servidor. `wall_training_messages.json` reúne
as frases-fonte em inglês para o fluxo de autoria do Translator; não fornece
traduções em execução. As traduções revisadas ficam nos catálogos `en`, `pt-BR`
e `es` do Translator e em seu `scripts/reviewed.json`. As correções do host mantêm
a compatibilidade com versões instaladas do Translator sem reescrever arquivos
assinados. Erros abertos e indicadores de progresso são traduzidos novamente ao
trocar o idioma da interface. O guia descreve uma tentativa de detecção, sem
garantir o resultado.

`tests/e2e/wall_training_translations.py` verifica controles, guia, progresso,
erros do servidor e troca de idioma em en/pt-BR/es, nas larguras de 1440px e
320px. As respostas de detecção/refino são simuladas para isolar os estados da
interface; o modelo é verificado pelos testes de treino citados acima.
