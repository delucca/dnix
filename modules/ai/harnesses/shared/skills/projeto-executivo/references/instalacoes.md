# Pontos elétricos, luminotécnico, hidráulica e ar-condicionado

Ler ao desenhar ou revisar as plantas de pontos elétricos, de iluminação, de pontos hidráulicos e de ar-condicionado. Alturas de pontos estão em `medidas.md`.

Origem de cada regra: **[N]** norma, lida só por terceiros (os textos são pagos); **[F]** manual de fabricante lido; **[P]** prática de escritório; **[?]** fonte fraca ou divergente. Nunca escrever "conforme NBR" numa prancha a partir desta referência: quem atesta norma é o engenheiro responsável.

## Conteúdo

- Limite do projeto de interiores
- Planta de pontos elétricos
- Comandos de iluminação
- Luminotécnico
- Pontos hidráulicos e gás
- Ar-condicionado
- Coifa

## Limite do projeto de interiores

A planta do projeto de interiores define onde fica cada ponto, a que altura e quem comanda o quê. Carga, bitola, disjuntor, proteção diferencial e quadro são do projeto elétrico, feito por engenheiro eletricista. O mesmo vale para água, esgoto e gás: o projeto de interiores posiciona, o projeto de instalações dimensiona. Prumadas, shafts e colunas de esgoto e de gás não mudam de lugar. Escrever na prancha quem responde pelo dimensionamento.

## Planta de pontos elétricos

Mostra:

- tomadas de uso geral (baixa, média, alta e de bancada) e de uso específico, com o equipamento;
- interruptores simples, paralelos e intermediários, dimmers, e a letra do circuito que cada um comanda;
- pontos de dados, televisão, som, USB, campainha, automação, câmeras;
- ponto de força para iluminação de marcenaria, com o local do acendimento;
- quadro de distribuição;
- situação de cada ponto: existente, novo, deslocar, remover.

Convenções [P]:

- Símbolos clássicos, com legenda própria na prancha. Triângulo vazado, meio cheio e cheio para tomada baixa, média e alta.
- Legenda com a altura de cada tipo de ponto; altura fora do padrão recebe chamada no desenho.
- Cada ponto cotado pelo eixo, a partir de uma parede acabada.
- Tomadas em marcenaria e em bancada aparecem também nas vistas e no detalhamento do móvel.
- Orientação da caixa (vertical ou horizontal) e modelo e cor do acabamento na legenda.

Um formato de prancha que funcionou numa obra nova [P]:

- Planta com uma seta por ponto, na parede, apontando para dentro do ambiente, com uma cor por altura de montagem; seta dupla para caixa com duas tomadas. A legenda dá cor, altura e uso de cada uma (0,45 uso geral; 0,70 lava-louças, lavadora e cooktop; 1,10 bancadas e TV; 2,20 coifa).
- Vistas das paredes que recebem pontos, com cada caixa 4x2 desenhada, a altura cotada a partir do piso e uma corrente de cotas a partir de uma parede de referência.
- Equipamento de ligação direta, como cooktop de indução, com chamada de tensão e "circuito exclusivo". Carga e disjuntor vêm do manual e ficam com o eletricista.

Quantidade mínima de tomadas da norma de instalações [N]:

| Ambiente | Mínimo |
|---|---|
| Sala e dormitório | 1 a cada 5 m de perímetro |
| Cozinha, copa, área de serviço | 1 a cada 3,5 m de perímetro, com pelo menos 2 sobre a bancada |
| Banheiro | 1 junto ao lavatório |
| Varanda | 1 |
| Cada cômodo | 1 ponto de luz no teto com interruptor |

A norma não fixa máximo: acrescentar pontos pelo uso real (cabeceira, bancada de trabalho, televisão, carregadores). Equipamento de corrente acima de 10 A tem circuito próprio [N]: ar-condicionado, chuveiro, torneira elétrica, forno, cooktop elétrico, lava-louças, secadora. Em banheiro, tomada e interruptor longe do box; o engenheiro fecha as zonas de proteção.

## Comandos de iluminação

- Uma letra por circuito, repetida na luminária e no interruptor, com arco ligando os dois [P].
- Dois pontos de comando: interruptores paralelos. Três ou mais: paralelos nas pontas e intermediários no meio.
- Dimmer exige luminária e driver dimerizáveis: marcar na tabela.
- Tabela de circuitos: letra, ambiente, luminárias comandadas, tipo de comando, dimerizável, potência total.

## Luminotécnico

Referências de mercado, não exigência normativa para residência [?]:

| Ambiente | Iluminância | Temperatura de cor |
|---|---|---|
| Sala de estar e jantar | 100 a 200 lux | 2700 a 3000 K |
| Dormitório | 100 a 150 lux | 2700 a 3000 K |
| Cozinha, sobre a bancada | 300 a 500 lux | 3000 a 4000 K |
| Banheiro, no espelho | 300 a 500 lux | 3000 a 4000 K |
| Home office, sobre a mesa | 500 lux | 4000 K |
| Área de serviço | 300 lux | 4000 K |
| Circulação | 100 lux | 3000 K |

- Índice de reprodução de cor de 80 como base; 90 ou mais em cozinha, espelho e junto de arte [?].
- Facho [?]: fechado (até 24°) para destaque; médio (36° a 60°) para luz geral; aberto (acima de 60°) em plafons.
- Embutidos de luz geral [?]: espaçamento de 0,7 a 1 vez o pé-direito, o que dá 1,0 a 1,5 m em pé-direito de 2,60 a 2,80 m. Diâmetro do círculo de luz no piso = 2 x altura x tangente de meio facho.
- Luz geral, de tarefa, de destaque e decorativa em circuitos separados.
- Pendente sobre mesa com a base a 70 a 90 cm do tampo; luminária em passagem com 2,10 m livres [?].

Fita e perfil de LED:

| Item | Regra | Origem |
|---|---|---|
| Tensão | 12 V ou 24 V com fonte; 24 V dimeriza e automatiza melhor | [?] |
| Comprimento por alimentação | até 5 m em 12 V; até 10 m em 24 V; acima disso, nova alimentação | [?] |
| Fluxo por potência | 4,8 W/m: cerca de 400 lm/m; 9,6 W/m: 1.100 a 1.300 lm/m; 19,2 W/m: até 2.600 lm/m | [F] |
| Fonte | potência por metro x metros + 20% de folga | [F] |
| Perfil de alumínio | em toda a fita; obrigatório acima de cerca de 10 W/m | [F] |
| Proteção | IP65 ou mais em banheiro, área gourmet e externa | [?] |

A fonte fica em local ventilado e acessível (nicho na marcenaria ou alçapão no forro): marcar onde.

### Prancha de luminotécnico

- Planta sobre a base do forro, com o código de cada luminária e os eixos cotados a partir de duas paredes.
- Fita com perfil, metragem, lado de alimentação e local da fonte.
- Letras de circuito e interruptores.
- Tabela: código, tipo, fabricante e modelo, fonte de luz, potência, fluxo, temperatura de cor, índice de reprodução de cor, facho, proteção, dimerizável, furo de embutir, quantidade.
- Cortes típicos de sanca e de rasgo de luz.
- Conferir contra forro, sancas, grelhas e evaporadoras, cortineiro, vigas e a marcenaria que chega ao teto.

Duas pranchas dividem bem o conteúdo [P]: a primeira com a planta dos circuitos e a legenda (representação, produto com código, especificação, quantidade, potência e total); a segunda com as cotas de cada luminária e um quadro de iluminância por ambiente.

Iluminância média pelo método dos lúmens [?]: E = fluxo total x Fu x Fm / área. Fm de 0,8 para ambiente limpo; Fu estimado pelo tamanho e pela forma do ambiente quando não há curva fotométrica. Pendente conta o fluxo da lâmpada especificada. Escrever na prancha o método e os fatores e chamar o resultado de estimativa. Comparar com a tabela de referências de mercado acima sem chamá-la de norma: a NBR ISO/CIE 8995-1 trata de ambientes de trabalho.

## Pontos hidráulicos e gás

Mostra: água fria, água quente, esgoto, ralos, registros, pontos de gás e dreno do ar-condicionado, cada um cotado pelo eixo e com altura. Caimentos indicados com seta e percentual. Ralo, caixa sifonada e esgoto do vaso exigem altura de enchimento ou forro no andar de baixo: tubo de vaso de 100 mm com caimento mínimo de 2% [P]. Conferir antes de mover qualquer peça sanitária.

Antes de cotar, ter em mãos a ficha da louça, do metal e do aparelho especificados.

Prancha [P]: planta com cada ponto numerado e um símbolo por tipo (água fria, água quente, esgoto, saída do chuveiro, ralo sifonado, caixa sifonada); vistas das paredes molhadas com a altura de cada ponto; e um quadro de pontos com número, ponto, tipo e altura. Água quente sem aquecedor definido entra como ponto, e o sistema fica com o projeto de instalações.

Aquecedor a gás [?]: precisa de chaminé até o exterior e de ventilação permanente; não se instala em banheiro nem em dormitório. Seguir o manual, a concessionária e o regulamento do condomínio.

## Ar-condicionado

Folgas de um manual de evaporadora de parede [F]. Variam por marca: escrever na prancha "conforme manual do modelo".

| Item | Valor |
|---|---|
| Evaporadora ao teto | 15 cm no mínimo |
| Evaporadora às laterais | 12 cm no mínimo |
| Altura da evaporadora | 2,30 m ou mais do piso |
| Dreno | tubo de 3/4" no mínimo, com caimento contínuo até o destino |
| Linha de cobre | 9.000 BTU: 3/8" e 1/4"; 12.000 e 18.000: 1/2" e 1/4"; 24.000: 5/8" e 3/8" |
| Limites | 25 m de comprimento equivalente e 10 m de desnível |

- Ponto elétrico dedicado a 200 a 225 cm [P].
- Estimativa de capacidade [?]: 600 BTU/h por m², mais 600 por pessoa além da primeira e 600 por equipamento; 800 por m² com sol direto. Serve para conversa inicial: quem dimensiona é o instalador ou o projetista.
- Evaporadora embutida em forro (cassete ou duto) pede rebaixo para o corpo, a tubulação e o dreno, e alçapão de manutenção.
- Não apontar o jato para cama, sofá ou mesa de trabalho [P].

Prancha de ar-condicionado: evaporadoras e condensadoras com modelo e capacidade, cotas de amarração e altura, ponto elétrico, percurso e destino do dreno, percurso da linha de cobre, recorte ou alçapão no forro. Conferir contra cortineiro, sanca, marcenaria alta e a abertura das portas.

## Coifa

Altura sobre o cooktop pelo manual da coifa (faixa comum de 65 a 75 cm sobre gás). Ponto elétrico a 200 a 225 cm. Coifa com exaustão precisa de duto até o exterior (saída usual de 150 mm): conferir se o condomínio permite; se não, usar depurador.
