# Especificação, tabelas, memorial e quantitativos

Ler ao codificar materiais, montar tabelas, escrever o memorial, calcular quantitativos ou preparar a entrega.

Origem de cada regra: **[N]** norma ou fonte primária lida; **[P]** prática de escritório ou de obra; **[?]** fonte fraca, confirmar com o escritório ou o fabricante. O padrão do escritório substitui qualquer item [P] ou [?].

## Conteúdo

- Documentos do pacote
- Códigos de material
- Tabelas
- Especificação completa de um item
- Memorial descritivo
- Quantitativos
- Notas gerais
- Entrega e revisões
- Verificações cruzadas

## Documentos do pacote

A NBR 6492:2021 pede, no projeto executivo, além dos desenhos [N]:

| Documento | O que traz |
|---|---|
| Memorial descritivo | Escopo, critérios de execução e especificação por ambiente; aponta para pranchas e tabelas |
| Memorial quantitativo | Somatório de componentes e materiais |
| Planilha quantitativa | Todos os materiais especificados, com informação suficiente para orçar e comprar |
| Planilha orçamentária | Quantidades, custos e etapas de compra |
| Lista de pranchas e documentos | Cada folha com a revisão vigente |

A mesma norma exige que todo acabamento esteja especificado e listado na prancha ou no memorial, e prevê quadro de acabamentos, quadro de esquadrias e quadro de áreas [N]. "Caderno de especificações" e "book de compras" não têm definição em norma: são nomes de escritório para as tabelas com imagem, código de produto e link de compra [P].

## Códigos de material

Nenhuma norma padroniza os códigos. O mecanismo que funciona é prefixo de família mais número de dois dígitos [P]:

| Prefixo | Família | Prefixo | Família |
|---|---|---|---|
| PI | piso | LU | luminária |
| RP | rodapé | LO | louça |
| RV | revestimento de parede | ME | metal sanitário |
| PT | pintura | EL | eletrodoméstico e equipamento |
| FR | forro | ES | espelho |
| PD | pedra | VD | vidro |
| MA | marcenaria (um código por móvel) | MS | mobiliário solto |
| FE | ferragem e puxador | TC | tecido, cortina e persiana |

Esta tabela é o padrão da skill. Usar a do escritório quando houver.

Regras:

1. Emitir a legenda de códigos antes de preencher tabelas e desenhos.
2. Cada código aparece uma vez na tabela, com todos os atributos. O desenho cita só o código.
3. O código não muda depois de emitido. Quando o material muda, muda a descrição; assim nenhuma prancha precisa ser re-etiquetada.
4. Um código retirado não é reaproveitado.
5. Marca ainda indefinida entra como "a definir, referência: ..." em vez de linha vazia.

Como o código amarra os desenhos [P]: a planta mostra a extensão do material e a tag; a vista mostra alturas, terminações e sentido da paginação; o detalhe mostra camadas, perfil e juntas; os três apontam para a mesma linha da tabela. Chamadas de vista, corte e detalhe levam número do desenho e número da prancha.

## Tabelas

Colunas mínimas. As de marcenaria, pedras e espelhos seguem memoriais reais; as demais são composição de prática [P].

| Tabela | Colunas |
|---|---|
| Acabamentos por ambiente | nº, ambiente, piso, rodapé (código e altura), parede (código por face), teto, nível do forro, soleira ou peitoril, observação |
| Marcenaria | código e nome da peça, quantidade, ambiente, descrição (medidas gerais, padrão externo e interno, ferragens), prancha do detalhamento |
| Pedras | código, pedra e cor, acabamento da face, espessura, perfil de borda, saia, frontão, furações (cuba, torneira, cooktop), m², metro linear de borda, móvel associado |
| Vidros e espelhos | código, tipo, espessura, largura x altura, acabamento de borda, fixação, quantidade |
| Luminárias | código, tipo, fabricante e modelo, potência, fluxo, temperatura de cor, IRC, facho, driver e dimerização, acabamento, furo de embutir, quantidade, ambientes, circuito |
| Louças e metais | código, item, fabricante e modelo, acabamento, fixação, pontos exigidos (água fria e quente, esgoto, altura), quantidade, ambiente |
| Eletros e equipamentos | código, item, fabricante e modelo, medidas do produto (L x A x P), medidas do nicho, ventilação, ponto elétrico (tensão, potência, altura, lado), ponto de água ou gás, quem fornece, quantidade |
| Mobiliário solto | código, item, fabricante, modelo, medidas, material, tecido e cor, quantidade, ambiente, quem fornece, prazo |
| Ferragens e puxadores | código, tipo, modelo, acabamento, comprimento ou entre-furos, móvel onde se aplica, quantidade |
| Portas e esquadrias | código (P1, J1 [N]), tipo, largura, altura, material, sentido de abertura, ferragem |
| Tecidos, cortinas e persianas | código, produto, referência, cor, vão (largura x altura), sistema (trilho, varão, motor), quantidade |

Medidas de nicho e de ponto de eletrodoméstico vêm do manual do modelo escolhido, nunca de valor típico.

## Especificação completa de um item

Campos: código; descrição; fabricante; linha; modelo ou referência; cor e acabamento; dimensão; unidade; quantidade; local de aplicação; modo de instalação; equivalência permitida; quem fornece (escritório, cliente ou obra); prazo de entrega; prancha e detalhe de referência; situação da amostra.

Campos extras por família [P]:

| Família | Campos extras |
|---|---|
| Piso e revestimento | formato, borda (retificado ou não), junta, cor do rejunte, paginação e ponto de partida, perfil de arremate, tratamento dos cantos |
| Pintura | tipo de tinta, acabamento, cor com código do fabricante, número de demãos, preparo da base |
| Pedra | acabamento, espessura, borda, saia, frontão, cuba, furações |
| Marcenaria | padrão externo, padrão interno, espessuras aparentes, fita de borda, ferragens, puxador |

Ferragem sem marca definida leva especificação funcional. Exemplo de memorial real: dobradiça de caneco 35 mm, abertura 110°, com amortecedor; corrediça telescópica oculta de 350 mm, 20 kg por par, fechamento suave [N].

Exemplos de linha bem escrita [P]:

```
PI01  Porcelanato acetinado 90x90 retificado, junta 2 mm, rejunte cinza claro,
      paginação a partir do eixo da porta.
PT01  Tinta acrílica acetinada, cor Areia (código do fabricante), duas demãos
      sobre massa corrida lixada.
RP01  Rodapé em MDF laqueado branco, h = 10 cm, colado.
```

Redação de equivalência [P]: "ou equivalente técnico aprovado previamente pelo responsável pelo projeto". A equivalência cobre qualidade, resistência e aspecto, e quem propõe a troca é quem comprova.

## Memorial descritivo

Estrutura estável em oito seções [P]:

1. Identificação: projeto, endereço, cliente, responsável técnico, data.
2. Objeto e escopo: o que o projeto cobre e o que fica de fora.
3. Documentos de referência: pranchas, detalhamentos e tabelas, cada um com a revisão. Declarar a precedência entre documentos.
4. Critérios gerais de execução.
5. Especificações por ambiente: piso, rodapé, paredes, teto, iluminação, louças e metais, marcenaria, observações. Soleiras, peitoris e arremates entram no ambiente onde aparecem.
6. Itens fornecidos pelo cliente, com prazo de entrega na obra.
7. Responsabilidades: quem especifica, aprova, compra e executa.
8. Controle de revisões: número, data, autor, o que mudou.

O memorial diz o que o material é e como se aplica. Quantidade fica na planilha.

Memorial em caderno com imagem, em pranchas ou slides [P]:

- Uma linha por item: imagem, item e local, especificação técnica (fabricante, código, medidas, acabamento), fornecedor com link e preço com a data da consulta.
- Cada número da especificação sai do levantamento, de uma prancha ou do manual. O que não tiver fonte sai da linha.
- A imagem que o varejista publica pode ser de outro produto: conferir cada imagem no arquivo exportado.
- Conferir a lista de referências do designer (quadro de inspiração, planilha de compras) contra o modelo. Quando os dois divergem, mostrar as duas versões e perguntar.
- O que a skill propôs no lugar de uma escolha do designer (linha de tinta, marca de lâmpada, ferragem) fica marcado para confirmação.

## Quantitativos

Guardar três colunas separadas: quantidade líquida, percentual de perda e quantidade a comprar.

| Item | Como medir | Perda e arredondamento |
|---|---|---|
| Piso | área do ambiente (m²) | 10% em paginação reta; 15 a 20% em diagonal ou espinha de peixe; até 30% em banheiro pequeno ou peça grande em ambiente pequeno [?]. Arredondar para caixa fechada, mesmo lote |
| Revestimento de parede | área de cada face revestida, descontando vãos | mesma lógica do piso |
| Rodapé | perímetro menos largura das portas (m) | cerca de 10% para cortes [?]; arredondar para barras inteiras. Rodapé cerâmico sai de peças do piso: somar ao piso |
| Soleira, peitoril, baguete | unidade, com comprimento do vão e largura da parede | sem perda |
| Pintura de parede | perímetro x pé-direito, menos vãos | declarar a regra de desconto de vãos (ver abaixo) |
| Pintura de teto e forro | área de projeção (m²) | sancas e tabicas em metro linear |
| Pedra | m² de cada peça (tampo, saia e frontão como faixas separadas), metro linear de borda por perfil, número de recortes | o marmorista orça por consumo de chapa |
| Marcenaria | m² de frente e metro linear por código | dar os dois: marceneiros orçam por m², por metro linear ou por projeto fechado [?] |
| Papel de parede | faixas = largura da parede / largura do rolo; faixas por rolo = comprimento do rolo / (altura + repetição do desenho) | rolo usual 0,53 x 10 m [?]; um rolo extra, mesmo lote |
| Luminárias e pontos | contagem por código, por ambiente e total | conferir total = soma dos ambientes |

Desconto de vãos em pintura: cadernos de obra pública não descontam vão de até 2 m² e divergem acima disso (descontar só o excedente ou o vão inteiro) [N]. Escrever na planilha qual regra foi usada. Para compra de tinta, usar área líquida, demãos e o rendimento da embalagem do fabricante.

Consumo de argamassa e de rejunte vem da embalagem do fabricante. Não usar fórmula genérica.

Lista de compras [P]: código, descrição, fabricante e modelo, fornecedor, unidade, quantidade de projeto, perda, quantidade a comprar, valor unitário, total, prazo de entrega, data limite do pedido (data em que a obra precisa menos o prazo de entrega menos folga), situação, quem compra.

## Notas gerais

Texto-base, composto a partir de memoriais reais [N]. Ajustar ao escritório:

```
1. Cotas em centímetros, salvo indicação. Detalhes de marcenaria em milímetros.
2. Níveis referidos ao piso acabado (N.A.).
3. As cotas prevalecem sobre as medidas tomadas em escala.
4. Conferir todas as medidas no local antes de produzir ou comprar.
5. Desenhos, tabelas e memorial se completam. Em caso de divergência, consultar
   o autor do projeto antes de executar.
6. Nenhuma alteração sem autorização por escrito do autor do projeto.
7. Material equivalente só com aprovação prévia do autor do projeto.
8. Em caso de dúvida, consultar o autor do projeto.
```

A NBR 6492:2021 exige uma única unidade por desenho e não fixa qual; por isso a nota 1 é obrigatória [N].

## Entrega e revisões

- Carimbo no canto inferior direito, com os campos da norma (ver `representacao.md`).
- Lista de pranchas com a revisão de cada folha.
- Registro de revisão em cada documento: número, data, o que mudou.
- Nome de arquivo [P]: `<projeto>_<disciplina>_<nº da prancha>_<título>_R<nn>.pdf`.
- Pacote por prestador [P]: as pranchas que ele executa, o trecho do memorial e a tabela filtrada. Marceneiro, marmorista, vidraceiro, serralheiro, gesseiro, eletricista e encanador recebem cada um o seu.

## Verificações cruzadas

Rodar antes de emitir:

- Todo código usado em desenho existe na tabela, e toda linha de tabela aparece em pelo menos um desenho.
- Todo código de marcenaria cita a prancha do detalhamento; toda pedra cita o móvel a que pertence.
- Quantidade total por código igual à soma por ambiente.
- Revisão citada no memorial e nas tabelas igual à revisão das pranchas.
