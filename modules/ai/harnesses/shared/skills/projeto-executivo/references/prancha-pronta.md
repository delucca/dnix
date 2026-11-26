# Quando uma prancha está pronta

Ler antes de compor qualquer prancha e de novo antes de mostrar o resultado. Uma viewport em escala dentro da moldura não é uma prancha: é a base de uma.

Origem de cada regra: **[E]** observado em caderno executivo de interiores de escritório de arquitetura (um conjunto, 11 folhas A3); **[S]** padrão da skill, tirado do primeiro projeto real. O padrão do escritório e o exemplo que o cliente entregar prevalecem.

## Conteúdo

- Antes de compor
- O que toda prancha traz
- O que cada tipo de prancha traz
- De onde vem cada informação
- O que o modelo não tem
- Composição na folha
- Leitura crítica antes de entregar

## Antes de compor

- Pedir um executivo pronto que o escritório considere bom e ler todas as folhas. Ele define a régua: densidade de cotas, tipo de chamada, tabelas, o que vai junto na mesma folha [S].
- Procurar o que o escritório já tem ao lado do modelo: pasta de estilos do SketchUp, arquivo `.layout` do projeto ou de projetos anteriores, template. Usar os estilos e o formato dele antes de criar outros [S].
- Ler o modelo a fundo com `model_survey`: os nomes dos componentes e dos materiais são a especificação de produto que o projeto já tem [S].

## O que toda prancha traz

| Item | Regra |
|---|---|
| Desenho | uma cena por desenho, em escala, no estilo de documentação do escritório |
| Título do desenho | nome, escala e unidade das cotas, junto do desenho [E] |
| Cotas | cadeias fora do desenho: parciais perto, total por fora; cotas internas só para passagem e eixo [E] |
| Chamadas | texto com linha até o elemento, dizendo produto, material, acabamento e medida que a cota não mostra [E] |
| Legenda ou tabela | código, descrição com o nome do produto, medida e quantidade [E] |
| Notas | o que confirmar no local ou no manual, e o que falta decidir, em vermelho [E] |
| Carimbo | projeto, cliente, nome e número da folha, revisão [E] |

## O que cada tipo de prancha traz

| Prancha | Desenhos | Cotas | Chamadas e tabela |
|---|---|---|---|
| Layout | planta 1:50 | vãos e ambientes nos quatro lados, total, passagens livres entre móveis fixos | nome e área de cada ambiente; linha de corte |
| Demolir e construir, esquadrias | planta 1:50 | paredes, vãos, amarração de parede nova | legenda de existente, demolir e construir; quadro de esquadrias com vão, peitoril e quantidade; vista de cada esquadria [E] |
| Pontos elétricos | planta e vistas das paredes com ponto [E] | eixo de cada ponto a partir de parede acabada; altura na vista | legenda por tipo e altura; equipamento que usa cada ponto; nota do que cabe ao engenheiro |
| Luminotécnico | planta sobre o forro | eixo de cada luminária a partir de duas paredes [E] | tabela com símbolo, produto, modelo, especificação e quantidade; circuitos e comandos |
| Hidráulica | planta; planta ampliada 1:25 de cada área molhada | eixo de cada aparelho a partir de parede acabada | tabela por aparelho: água, esgoto, altura e observação; ralos e registros |
| Forro | planta de forro, espelhada | cada pano de forro, sancas e rebaixos | código por pano, altura do piso, área; fechamentos verticais |
| Piso | planta 1:50 | peça inteira, recortes nas pontas, total | início e sentido da paginação; material, formato, assentamento, área e peças sem perda; rodapé em metros [E] |
| Revestimento de parede | planta com cada parede marcada por código [E] | altura de cada revestimento, na vista | tabela: produto, onde, área sem perda; pintura com cor e código [E] |
| Marcenaria | planta-chave com cada peça numerada e o sentido de cada vista; uma vista 1:25 por parede [E] | largura de cada módulo e total; rodapé, corpo, tampo, vão até o aéreo, total até o forro | material de frente, corpo e tampo; porta, gaveta e prateleira interna; aparelho com modelo; perspectiva ao lado, quando houver [E] |
| Bancadas | planta ampliada e planta das bases [E] | comprimento, profundidade, rebaixo, recorte de cuba e cooktop, eixo da torneira | material, espessura, saia, frontão, lateral |
| Área molhada | planta 1:25 e uma vista por parede com louça [E] | eixo de bacia, lavatório e chuveiro; altura de bancada, espelho e nicho | louça e metal com marca e modelo; revestimento de cada parede |
| Vidros e espelhos | planta ampliada e vista | largura, profundidade, altura; base do espelho | tipo e espessura de vidro, ferragem, sentido de abertura |
| Cortes | corte 1:50 por direção | piso a forro, forro a piso superior, piso a piso | nível de cada piso e forro |

Móvel solto entra só na planta de layout. Nas plantas técnicas e nas vistas ele fica fora, para não esconder parede, ponto e marcenaria [S].

## De onde vem cada informação

| Informação | Fonte |
|---|---|
| Medida | caixa do objeto no modelo, lida pelo levantamento; nunca medida na imagem |
| Produto de louça, metal e aparelho | nome do componente e da definição; código de fabricante no nome de um filho |
| Material de frente, corpo e tampo | material das faces, somado por área dentro de cada peça |
| Revestimento de parede | material da face da parede; em face invertida, o material visível é o do verso |
| Formato de peça de piso | nome do material (72x72, 10x10); a textura pode estar esticada no modelo |
| Área e comprimento | soma das faces por material e por orientação, dentro do ambiente |
| Altura de ponto | manual da peça; sem ele, a faixa de `medidas.md`, escrita como referência |

Escrever o nome como está no modelo e dizer isso na tabela ("nome no modelo"). Código lido num componente não garante a linha nem o acabamento: pedir confirmação na nota [S].

## O que o modelo não tem

Modelo de anteprojeto costuma não ter pontos elétricos, ralos e registros, luminárias embutidas, paginação e separação entre parede existente e nova. Para cada falta [S]:

1. Dizer na própria prancha, em vermelho, o que falta e quem define.
2. Entregar o que dá para tirar do modelo: o eixo de cada aparelho já modelado, a área de cada pano, o que cada equipamento pede.
3. Nunca desenhar ponto, luminária ou produto que não esteja no modelo ou em documento do escritório. Proposta só com esse nome escrito e o critério ao lado.
4. Registrar a falta em `projeto.md`, para a profissional decidir entre modelar e anotar no LayOut.

## Composição na folha

Valem para A4 paisagem; em A3 há folga para juntar desenhos [S].

- Planta 1:50 de casa inteira ocupa a folha: legenda no canto livre, notas na faixa livre abaixo, uma planta por folha.
- Vista 1:25: um desenho por folha, com chamadas dos dois lados; duas vistas estreitas cabem juntas.
- Planta ampliada 1:25 por ambiente molhado ou com marcenaria: é onde cabem os nomes dos produtos.
- Duas fileiras de cota por lado, a 5 e a 10 mm do desenho. Parcial menor que 8 mm no papel não cabe: juntar com a vizinha ou dizer na chamada.
- Texto de cota, chamada e tabela em 6 pt; título do desenho em 14 pt; código em círculo de 2 a 2,7 mm de raio.
- Chamada com no máximo 28 a 30 caracteres por linha quando fica na margem.
- Sobre textura escura, texto branco ou caixa branca atrás; cota sobre objeto preto não se lê: mover a linha de cota.
- Nada fora da moldura do carimbo.

## Leitura crítica antes de entregar

Exportar cada página a 170 dpi ou mais e ler uma por uma. Uma conferência que só confirma escala, cena e enquadramento não é revisão.

Para cada prancha, responder:

1. Quem executa por esta folha consegue trabalhar sem perguntar? Se a resposta depende de outra folha, ela está citada?
2. Cada valor de cota devolvido por `layout_build` bate com o modelo e está sobre o elemento certo?
3. Cada chamada termina no elemento que nomeia?
4. Algum texto cruza a moldura, outro texto, uma cota ou o título?
5. Alguma tabela cortou texto?
6. Tudo o que tem nome de produto tem fonte no modelo? Tudo o que falta está escrito em vermelho?
7. Lado a lado com a folha equivalente do exemplo do escritório, o que ela tem e esta não?

Corrigir e gerar de novo até a resposta de cada uma fechar. Relatar à parte o que não deu para conferir daqui.
