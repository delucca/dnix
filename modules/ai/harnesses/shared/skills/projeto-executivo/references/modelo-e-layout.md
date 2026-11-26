# Organização do modelo no SketchUp e montagem no LayOut

Ler antes de preparar cenas, gerar o `.layout` ou orientar ajustes no LayOut. Chamadas de script e limites da API estão em `api.md`.

Origem de cada regra: **[O]** ajuda oficial ou notas de versão do SketchUp; **[A]** documentação da API e rastreador de problemas; **[U]** prática relatada por usuários experientes; **[S]** padrão da skill, sem fonte externa. Os nomes de tags, cenas e estilos são [S]: quando o escritório já tem os seus, usar os dele e nunca renomear o que existe sem pedir.

## Conteúdo

- Divisão de trabalho
- Modelo
- Cenas
- Estilos
- LayOut
- O que a skill gera e o que fica para o profissional
- Trabalho manual protegido
- Entrega

## Divisão de trabalho

| Fica no SketchUp, salvo em cena | Fica no LayOut |
|---|---|
| o que aparece (tags), como aparece (estilo), de onde se vê (câmera), onde corta (plano de seção) | escala, posição na folha, cotas, textos, tabelas, carimbo, simbologia |

Uma cena por desenho [O]. A API não muda tags, estilo nem câmera de uma viewport [A], então tudo que a prancha mostra precisa estar resolvido na cena.

## Modelo

- Geometria solta fica sem tag, dentro de grupos ou componentes. A tag vai no grupo ou componente de fora [U].
- Um objeto, uma tag. Nomes de tag são únicos no modelo inteiro, mesmo dentro de pastas: por isso o prefixo de disciplina [U].
- Componente para o que se repete e para o que precisa de nome e atributos que viram texto no LayOut; grupo para peça única [U].
- Um componente por móvel, com nome igual ao código da tabela de marcenaria (MA01, MA02...) [S].
- Modelo leve: limpar itens não usados, estilos sem perfis, componentes baixados conferidos antes de entrar [O].

Tags padrão [S], em pastas:

| Pasta | Tags |
|---|---|
| 00 Base | arq.existente, arq.demolir, arq.construir, arq.estrutura |
| 10 Piso e parede | piso.paginacao, rev.parede, pedras |
| 20 Forro | forro.gesso, forro.sanca |
| 30 Mobiliário | mob.solto, mob.decor |
| 40 Marcenaria | marc.moveis, marc.portas |
| 50 Elétrica | ele.pontos |
| 55 Luminárias | lum.embutidos, lum.pendentes, lum.arandelas |
| 60 Hidráulica | hid.pontos, hid.loucas |
| 65 Ar-condicionado | ar.equipamentos |
| 70 Esquadrias | esq.portas, esq.janelas |
| 90 Anotação | anot.2d |

## Cenas

- Criar todos os planos de seção antes de salvar a primeira cena. Plano criado depois aparece nas cenas antigas [O].
- Toda cena de desenho técnico em projeção paralela: o LayOut só aplica escala a vista ortogonal [O].
- Cada cena salva câmera, tags visíveis, estilo e plano de seção ativo.
- A descrição da cena pode alimentar o título do desenho no LayOut por texto automático [O].
- Alterações de cena dentro de uma operação desfazível [A].

Nomes [S]: `<tipo> <nn> <descrição>`.

| Tipo | Desenho | Como montar |
|---|---|---|
| PL | planta | vista de topo; plano de seção horizontal a 1,50 m do piso, salvo exceção [O para o método] |
| FR | planta de forro | ver abaixo |
| VT | vista interna de uma parede | câmera de frente para a parede; plano de seção paralelo a ela, à frente do que deve aparecer |
| CT | corte | plano de seção vertical; câmera perpendicular |
| DT | detalhe de móvel ou de peça | o móvel isolado por tags, em frente, lado, topo e seções |
| PE | perspectiva | câmera em perspectiva, estilo com texturas; sem escala |

Exemplos: `PL 03 Layout`, `PL 04 Pontos elétricos`, `FR 07 Forro`, `VT 12 Cozinha parede A`, `CT 20 Corte AA`, `DT 31 MA03 frente`.

Plantas de disciplinas diferentes usam a mesma câmera e o mesmo plano de seção, e mudam só as tags visíveis.

Vista de parede [S]: câmera paralela de frente para a parede, plano de seção próprio logo à frente do que deve aparecer, com a normal apontando para o lado mantido. Tags de móvel solto desligadas. Uma vista por parede que tem marcenaria, louça ou revestimento.

Planta ampliada [S]: a mesma cena da planta, com a câmera centrada no ambiente, para caber em 1:25. O alvo da câmera cai no centro da viewport, então ambiente fora do centro pede cena própria.

Planta de forro: não existe comando nativo [U]. Método da skill [S]: cena com câmera olhando de baixo para cima e plano de seção abaixo do forro; no LayOut a viewport é espelhada na horizontal para ficar na mesma orientação da planta. Textos e cotas entram no LayOut, porque texto do modelo sairia espelhado. Confirmar com o escritório se ele já tem outro método.

## Estilos

Estilos padrão [S]:

| Estilo | Uso | Configuração |
|---|---|---|
| DOC Linhas | plantas, vistas, cortes, detalhes | arestas sem perfis nem extensões, faces brancas, fundo branco, preenchimento de corte ligado |
| DOC Material | vistas com textura de acabamento | o mesmo, com texturas |
| APR Perspectiva | perspectivas | texturas, sem linhas de construção |

Hachura de corte por material não é nativa de forma confiável [U]. Opções: cor única de preenchimento de corte no estilo; extensão de seção, se o escritório já usa; ou padrão de preenchimento desenhado no LayOut, que não acompanha o modelo.

## LayOut

Renderização da viewport [O]:

| Modo | Resultado | Uso |
|---|---|---|
| Vetorial | linhas nítidas em qualquer escala, sem textura | plantas, vistas, cortes, detalhes |
| Híbrido | linhas vetoriais sobre faces com textura | vistas com acabamento |
| Raster | igual à tela do SketchUp | perspectivas |

- Espessura de linha: a espessura da viewport multiplica a espessura de cada tag [O]. Padrão da skill [S]: viewport em 1,0 e o peso em cada tag, com os valores de `representacao.md`.
- Escala só com a vista ortogonal. "Preservar escala ao redimensionar" ligado [O].
- Não dar duplo clique nem orbitar dentro da viewport: isso solta a câmera da cena e a viewport passa a "modificada". Para mostrar outra área, redimensionar a caixa ou corrigir a cena [U].
- Sobrepor tags por viewport dentro do LayOut quebra o vínculo com a cena: tags novas no modelo passam a aparecer e precisam ser desligadas à mão [U].
- Salvar o modelo no SketchUp antes de atualizar a referência no LayOut [U].
- Cotas e rótulos ligados ao modelo ficam vermelhos quando perdem o vínculo; a correção é reconectar ao modelo [O]. Explodir componente, apagar geometria e mudar a câmera da viewport soltam cotas.
- Cotas, textos e símbolos em camadas próprias, separadas das viewports [U].
- Tabelas aceitam vínculo com planilha; atualizar a referência sobrescreve edição feita na tabela [O].

Template do escritório [O]:

- Uma camada compartilhada para moldura e carimbo, que aparece em todas as páginas.
- Carimbo com textos automáticos: número da página, total, nome da página, e campos personalizados do projeto (cliente, endereço, revisão, data).
- Estilos de cota e de texto já no padrão; scrapbook com norte, marcação de corte, de vista, de detalhe e de nível.
- Tamanho de papel e margens definidos.

Camadas padrão do documento gerado [S]: `Carimbo` (compartilhada, do template), `Viewports`, `IA desenho`, `IA cotas`, `IA textos`, `Cotas`, `Textos`, `Símbolos`. As camadas com prefixo `IA` são as únicas em que a skill escreve além de `Viewports`: `IA desenho` recebe marcas, tabelas e linhas.

Usar como template o `.layout` em que o profissional trabalha traz junto o modelo que ele referencia, mesmo depois de apagar as viewports: o arquivo gerado fica com dois modelos e o dobro do tamanho. Template leve (só moldura e carimbo) evita isso [A].

## O que a skill gera e o que fica para o profissional

| A skill gera por script | O profissional faz no LayOut |
|---|---|
| páginas com nome e ordem do conjunto | ajuste fino de posição e de enquadramento |
| viewports ligadas às cenas, em escala, giradas ou espelhadas | simbologia de scrapbook: norte, níveis, símbolos de elétrica |
| títulos de desenho com escala e unidade | o que o modelo não tem: pontos, luminárias embutidas, ralos |
| cadeias de cotas, com o valor conferido contra o modelo | cotas de detalhe e conferência de todas |
| chamadas com produto e material, como o modelo nomeia | decisão de cada pendência marcada em vermelho |
| tabelas e legendas com quantidade | texto final de notas e memorial |
| marcas de código, linhas de corte, sentido das vistas, malha de paginação | emissão |
| PDF e imagens de conferência | |

As cotas geradas ficam entre pontos da folha, com a escala da viewport: estão certas na geração e não acompanham mudança no modelo. Mudou o modelo, gerar de novo [A].

Limites que mudam o fluxo [A]:

- Nenhum script alcança um documento aberto no LayOut, e salvar por script falha se o arquivo estiver aberto. A skill sempre grava um arquivo novo.
- Não há como trocar por script o modelo de uma viewport nem atualizar referências: isso é feito dentro do LayOut.
- Itens de scrapbook e importação de planilha não são acessíveis por script.

## Trabalho manual protegido

O que o profissional fez à mão nunca é sobrescrito:

1. A primeira geração grava `<projeto>-executivo-R00.layout`.
2. A partir daí o arquivo é do profissional. Mudanças no modelo chegam às viewports pela atualização de referências do próprio LayOut, sem regerar nada.
3. Páginas novas são geradas em arquivo separado (`<projeto>-adendo-<data>.layout`), e o profissional copia as páginas para o arquivo principal.
4. Alterar o arquivo principal por script só com pedido explícito, com o LayOut fechado, escrevendo apenas nas camadas `IA` e salvando com outro nome de revisão.

## Entrega

- PDF em alta resolução para emissão; média para conferência [O].
- Conferir no PDF, não na tela: escala escrita igual à da viewport, nada cortado pela caixa, linhas com a espessura esperada, textos legíveis no tamanho de impressão.
- Exportação para DWG, quando pedida, é feita dentro do LayOut [O].
