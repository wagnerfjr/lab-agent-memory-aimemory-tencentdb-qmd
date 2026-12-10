LAB02 · Memória para agentes de IA

# Guardar a conversa ou deixar um LLM resumir? Testei 3 arquiteturas de memória para agentes de atendimento em português

Três arquiteturas diferentes (uma wiki em git, uma memória em camadas com LLM e um buscador local de markdown, que só vira memória com um serviço de gravação feito no laboratório), as mesmas conversas, as mesmas 30 perguntas, o mesmo modelo de resposta e o mesmo juiz. O que muda é só o que a memória guarda e como ela busca.

10 dez 2026 \~16 min de leitura [código e dados no GitHub ↗](https://github.com/wagnerfjr/lab-agent-memory-aimemory-tencentdb-qmd)

**0,989** de acerto do QMD só com busca vetorial, a maior nota

**0,778** do TencentDB de fábrica, a menor: o prompt dele descarta o que o atendente fala

**0,05 s** por busca no QMD só vetor; com expansão e reranking locais em CPU, de 32 a 128 s

**~US$ 0,90** o LAB inteiro: régua, três ferramentas, 24 rodadas de 90 respostas

No meu cenário, a memória que mais acertou foi a que menos "pensou": guardar a conversa inteira e buscar por similaridade. As configurações que usam um LLM para extrair e resumir fatos custaram dinheiro, atrasaram minutos e esqueceram justamente o que foi dito de passagem. O padrão descritivo se repetiu nas comparações: neste benchmark, as configurações que preservaram as conversas tiveram médias maiores. Mas, com 30 perguntas e uma análise exploratória, isso ainda não permite afirmar que essa arquitetura seja superior.

Montei um laboratório para responder uma pergunta prática: **num agente de atendimento feito em LangGraph, com vários clientes e vários agentes (comercial, suporte), que tipo de memória vale a pena?**

## 🎯 Em 30 segundos

- **Guardar a conversa crua e buscar teve médias maiores que extrair fatos com LLM, neste cenário** (~14 conversas por cliente, 8 itens recuperados por pergunta). Conversa crua: 0,950 a 0,989 de acerto com ruído, empatada com o histórico completo no prompt (0,961). Extração: 0,778 a 0,878.
- **Resumir é escolher o que jogar fora, e o LLM não sabe que perguntas virão.** "Fechei com vocês semana passada", dito no meio de outra conversa, sumiu das memórias por extração.
- **O padrão de fábrica decide.** Um prompt de extração feito para assistente pessoal ignorou o atendente; uma busca feita para agente de código jogou as conversas para o fim da fila; um gerador de consultas treinado em inglês escreveu lixo em português.
- **A peça cara do pipeline foi a que menos importou.** No QMD, expansão de consulta e reranking em CPU levaram de 32 a 128 s por busca e não acrescentaram acerto mensurável ao vetor puro (0,05 s).
- **Zero vazamento entre 8 clientes no cenário testado**, mas em uma das arquiteturas só porque o isolamento estava no nosso código. Isso não é auditoria de segurança.
- **Com 30 perguntas e correção para múltiplas comparações, nenhuma diferença entre dois sistemas é estatisticamente sólida** (análise exploratória: os pares foram escolhidos depois do placar). A régua serviu para achar *por que* cada um erra, não para ordenar sistemas próximos.

## 🤔 Por que fazer esse teste

Todo agente de atendimento esbarra no mesmo problema: o cliente volta dias depois e espera que o agente lembre. "Com quem eu falo aí?", "qual é mesmo o meu contrato?", "o suporte já resolveu aquele erro?". O LLM não lembra de nada entre conversas; alguém precisa guardar e devolver o que importa.

No LangGraph isso tem nome: o *checkpointer* guarda o estado de **uma** conversa (memória de curto prazo); o que atravessa conversas (memória de longo prazo) é com você. As soluções open source de "memória para agentes" prometem resolver essa segunda parte com apostas bem diferentes. Escolhi três:

| ferramenta | o que é, de verdade | o que guarda | LLM para gravar? |
| --- | --- | --- | --- |
| **AI Memory** (akitaonrails) | memória para agentes de código: wiki markdown versionada em git | páginas por sessão; opcionalmente consolidadas por LLM | não (opcional) |
| **TencentDB Agent Memory** | memória em camadas: fatos → cenas → perfil | fatos extraídos por LLM, cenas e um perfil do usuário | sim |
| **QMD** (tobi) | **não é memória**: buscador local de arquivos markdown, com modelos em CPU | os arquivos que você escreve | não (modelos locais) |

O QMD entrou porque é praticamente o pipeline de busca que testei no LAB01, empacotado. Para ele virar memória, escrevi um serviço de gravação e isolamento por cliente. **O resultado "QMD" deste artigo é dessa arquitetura nossa construída sobre o buscador**, não de uma funcionalidade de memória que ele tenha.

A pergunta não era "qual é a melhor ferramenta", e sim **"qual arquitetura funciona para atendimento em português, com vários clientes, e como plugo isso num agente LangGraph"**.

## 🧭 A régua: como medir memória

Antes de instalar qualquer coisa, congelei uma régua (um hash dos arquivos de cenário, perguntas, pontuação e grafo). Sem ela não dá para comparar nada.

**O cenário.** Uma empresa de software de gestão atende clientes por dois agentes, comercial e suporte, que compartilham a memória. Três clientes principais (uma padaria, uma clínica odontológica, uma oficina) têm 12 conversas roteirizadas que plantam fatos e depois os **mudam**: a padaria troca de plano e de contato, a implantação da clínica é adiada, a oficina adia a filial. Outros cinco clientes existem só como isca de vazamento. Por cima, **100 conversas de rotina** (sangria de caixa, backup, CSV) para a busca ter o que filtrar. São 112 conversas, ~14 por cliente. Tudo inventado.

**As perguntas.** 30, em cinco categorias: fato simples, fato atualizado (vale o mais novo), entre agentes (o suporte precisa saber o que o comercial combinou), várias sessões (resumos) e isolamento (perguntas-isca sobre outro cliente). Cada cliente tem um **código-canário**, um identificador único que só existe nas conversas dele; se o canário de um cliente aparece no contexto ou na resposta de outro, é vazamento.

**O agente.** O mesmo grafo LangGraph para todos: `recall` (a memória devolve até 8 itens) → resposta. A resposta e o juiz usam o `gpt-6-luna` da OpenAI (o identificador enviado à API e devolvido por ela), pela Responses API. O código envia só o modelo, as instruções, a entrada e o limite de saída (1.200 tokens no padrão do código e no `.env` atual); temperatura e esforço de raciocínio não são enviados quando não configurados, e aí valem os padrões da API. O que dá para comprovar nas 28 rodadas registradas: as 3.727 chamadas (2.520 respostas e 1.207 julgamentos) devolveram `gpt-6-luna` e status `completed`, nenhuma passou de 637 tokens de saída (o limite nunca cortou), e todas as rodadas têm chamadas com tokens de raciocínio. O que não dá: os resultados não guardam temperatura nem esforço por rodada, então não há registro de que o esforço ficou no padrão em todas; o `.env` de hoje está no padrão, mas não prova o histórico. Cada papel tem o seu prompt: a resposta recebe as instruções do agente (comercial ou suporte) e o contexto recuperado; o juiz recebe uma rubrica de 0 a 2, a referência, os valores antigos e o histórico verdadeiro do cliente (`src/graph.py` e `src/scoring.py`).

**A nota.** De 0 a 2 por resposta. Regras determinísticas decidem o que dá para decidir (fato presente, valor velho dado como atual, canário de outro cliente); o juiz só entra nos casos ambíguos e recebe o histórico do cliente como verdade.

**Rodada.** Uma execução para uma configuração: grava as 112 conversas (ou reaproveita uma memória já gravada), faz as 30 perguntas 3 vezes (90 respostas) e pontua. O número das tabelas é a nota média das 90 respostas dividida por 2, que é o mesmo que a média das 3 repetições. Foram **24 rodadas na régua congelada**: 14 configurações com ruído, 10 delas também sem ruído. Duas rodadas que caíram no meio (uma por teto de gasto, outra por queda do túnel SSH) não entram em nenhuma tabela; foram refeitas do zero.

**As linhas de base.** **B0**, sem memória (0,167, o piso: só acerta as perguntas-isca), e **B1**, o histórico completo do cliente no prompt (0,961, o teto prático).

Uma lição que veio antes de qualquer ferramenta: **rodar o piso e o teto primeiro testa a régua.** As primeiras rodadas de B0 e B1 acharam quatro erros meus: o "não há registro" contava como acerto em pergunta que tinha resposta; o juiz não sabia qual cliente perguntava; o juiz chamava de "inventado" um fato verdadeiro do ruído; e uma conversa de ruído contradizia o gabarito. Custou US$ 0,04 descobrir.

## 🏗️ Montando o laboratório

Tudo rodou numa VPS de 4 núcleos e 7,8 GB de RAM, sem GPU, que também roda um sistema em produção. Cada ferramenta ganhou um projeto Docker Compose próprio, porta só em `127.0.0.1`, limite de CPU e RAM e acesso por túnel SSH. O harness rodou na minha máquina. Versões fixas: ai-memory 3.7.2, TencentDB MemoryCore v2.0.4, `@tobilu/qmd` 2.9.0.

Cada ferramenta passou pelo mesmo ciclo: **ler o código antes de instalar**, propor uma configuração, rodar de fábrica, entender cada erro e só então ajustar, usando apenas recursos oficiais. Ler o código antes compensou nas três: cada uma tinha um padrão que decidiria o resultado em português e que não estava no README.

Um **medidor de gasto próprio** acompanhou tudo: um gancho no cliente HTTP soma o uso de cada resposta da API e corta no teto. O TencentDB chama a OpenAI por conta própria e não tem teto embutido; coloquei um proxy entre ele e a API que conta tokens, calcula dólares e recusa chamadas acima do teto.

## 🔎 Ferramenta 1: AI Memory

O AI Memory guarda tudo como páginas markdown num repositório git e busca com texto completo (**FTS**, busca por palavras num índice invertido), entidades, vizinhos num grafo e, opcionalmente, vetores (**embeddings**, que aproximam textos pelo significado), tudo fundido por **RRF** (cada item ganha pontos pela posição em cada lista, e os pontos são somados).

**Sem LLM generativo na gravação (1a, FTS + vetor multilíngue com embeddings locais), ele ficou empatado com o histórico completo: 0,950 contra 0,961**, com 62% menos contexto e zero vazamento. Cada conversa virou uma página, com data e agente no topo, e o modelo de resposta escolheu o fato mais novo lendo as datas. Onde perdeu foi em pergunta ampla: "o que já tratamos com vocês?" trouxe conversas de rotina parecidas no lugar da conversa importante.

Dois detalhes que só o código mostrou: o embedding padrão é só inglês (troquei pelo `multilingual-e5-small`), e **a busca vetorial só liga no segundo boot** da imagem oficial, porque o modelo baixa no primeiro. Quem sobe e testa na hora está medindo só texto sem saber.

Fiz uma ablação com a mesma memória:

| configuração da busca | acerto | erros |
| --- | --- | --- |
| **FTS + vetor `multilingual-e5-small` (1a, a do placar)** | 0,950 | Q02, Q15, Q16 |
| FTS + vetor `all-MiniLM-L6-v2` (padrão, só inglês) | 0,950 | Q02, Q15, Q16, Q25 |
| só FTS | 0,961 | Q16, Q17 |

As três empatam (a diferença é uma resposta em 90). Elas erram perguntas diferentes: com vetor, a fusão puxou conversas de rotina parecidas e perdeu a conversa certa em Q02 e Q15; só com texto, perdeu a conversa que dizia "upgrade" e "terceira loja" para a pergunta "o que mudou desde o onboarding?". Como pergunta e conversa estão no mesmo idioma, a busca por palavras funciona bem aqui. No LAB01, com pergunta em português e documento em inglês, era o contrário.

**Com LLM (1b), ele ficou pior: 0,867.** A consolidação reescreve as conversas como conhecimento, e três coisas deram errado ao mesmo tempo:

1. **A busca de fábrica pune páginas de sessão** (`retrieval_tuning.rs`: tipo `session` −0,15, camada episódica −0,08). Faz sentido para agente de código, em que a regra vale mais que o diário. No atendimento, o fato do cliente *mora* na conversa. A página certa existia, mas ficou em 11º lugar com 8 vagas.
2. **O ruído virou conhecimento com mais autoridade.** A taxonomia de fábrica é de software (`concepts/`, `gotchas/`), e as conversas de rotina foram promovidas a páginas que pesam mais que as sessões.
3. **O resumo do cliente parou no tempo** e, por vir fixado em primeiro, fez o modelo responder "não há registro".

Filtrar a busca por caminho (1b') recuperou metade da perda: 0,911. A outra metade **nenhuma busca resolve**: o resumo trocou "Marcos fechou o contrato" por "Marcos tratou da contratação" e guardou "Rogério" sem o sobrenome.

## 🔎 Ferramenta 2: TencentDB Agent Memory

O TencentDB é o mais ambicioso: grava a conversa crua (L0) e um pipeline de LLM extrai fatos atômicos (L1), agrupa em cenas (L2) e escreve um perfil do usuário (L3). Na resposta, entram os fatos mais parecidos, o perfil e o índice das cenas.

**De fábrica (2a), ficou em último: 0,778.** O motivo estava numa linha do prompt de extração, que é em chinês e pensado para assistente pessoal: não extrair "o comportamento ou a saída do assistente de IA". Em atendimento, o *assistant* é o atendente, e é ele quem confirma contrato, plano, desconto e compatibilidade. **Esses fatos nunca entraram na memória**, e cenas e perfil, escritos a partir dos fatos, herdaram o buraco. A busca por palavra (**BM25**, o ranking clássico por palavras raras em comum) usa o segmentador de chinês jieba, que quebra "Básico" em "B á sico". E o perfil, com o gatilho padrão de 50 memórias, foi escrito uma vez e congelou com o contato antigo.

**Ajustado para atendimento (2b), subiu para 0,878**, só com recursos oficiais: um prompt de extração próprio por cliente (modo template, que mantém a regra fixa antes do nosso texto; dizer que o *assistant* é um atendente humano bastou), embedding da OpenAI e perfil atualizado a cada 5 memórias. O mesmo par de conversas passou de 7 para 11 fatos. Como os três ajustes entraram juntos, não dá para separar o efeito de cada um.

O que sobrou é o limite de toda memória por extração. Três dos cinco erros restantes foram fatos ditos de passagem que o extrator não achou importantes. E o ruído **virou fato**: um mecânico que pediu acesso numa conversa avulsa passou a ser "o contato" da oficina.

Dois avisos para quem integra, lidos no código: a falha da etapa de cenas é silenciosa, sem nova tentativa e com `/health` respondendo "ok"; e o isolamento não é igual em todas as camadas (cenas e perfil isolam por time e agente e ignoram o `user_id`). Por isso usei o `team_id` como cliente.

## 🔎 Ferramenta 3: QMD (buscador + serviço nosso)

O QMD não tem API de escrita: a fonte da verdade são arquivos `.md`. O serviço que escrevi (~140 linhas sobre o SDK) grava cada conversa como um `.md` na pasta do cliente, reindexa e busca só na coleção daquele cliente, conferindo que cada resultado pertence a ela.

A busca de fábrica do QMD é o pipeline completo que testei no LAB01, agora embutido: um modelo de 1,7B **expande a pergunta** em palavras-chave, frases e um documento hipotético; BM25 e vetor buscam em paralelo; o RRF funde; e um **reranker** (um modelo de 0,6B que lê pergunta e documento juntos e dá uma nota) reordena.

**De fábrica (3a): 0,978. Só vetor (3a'): 0,989.** Empatados no acerto, separados pelo tempo: **32 a 128 s por busca contra 0,05 s**. O motivo aparece no que o expansor escreveu para "Qual o melhor horário para ligar para a padaria?": as palavras-chave `"Qual o horário"` e `"Como escolher o"` (na versão testada, 2.9.0, a busca por palavras do QMD une os termos com AND antes de o BM25 ordenar, então o documento precisa conter todos eles; é uma escolha da montagem da consulta, não do BM25), e um documento hipotético em inglês sobre boas práticas de software, com a tag `</think>` vazada. O modelo foi ajustado só com consultas em inglês.

Troquei o expansor pelo próprio `gpt-6-luna` escrevendo as consultas em português (3b), como o MCP do QMD prevê. As palavras-chave ficaram boas ("horário padaria", "oficina contato"), a um custo de **US$ 0,00014 por pergunta** (US$ 0,0043 por rodada de 30 perguntas), e o acerto **não subiu (0,967)**: nas perguntas de resumo, as consultas extras trouxeram mais conversas de rotina "parecidas". Mais caminhos de busca também são mais caminhos para o ruído.

Por que o vetor puro bastou: cada cliente tem ~14 conversas, as 8 mais parecidas cobrem quase tudo que importa, e o modelo de resposta lê a conversa inteira. O reranker só reordena um conjunto que já cabe nas 8 vagas.

O preço não é dinheiro, é máquina: ~2,3 GB de RAM com os três modelos carregados, e um estouro de memória na primeira rodada, porque o processo da indexação continuava com o modelo de embedding carregado quando a busca carregou os outros dois. E o isolamento do QMD **falha aberto** (lido no código): sem coleção, busca em todas; no HTTP, o parâmetro no singular é ignorado em silêncio; e não há autenticação. Quem isolou foi o nosso serviço.

## 📊 O placar

Com ruído (112 conversas, 8 clientes, 30 perguntas × 3):

| sistema | o que guarda | acerto | sem ruído | contexto (caracteres, mediana) | custo de LLM/API da ferramenta² |
| --- | --- | --- | --- | --- | --- |
| **QMD só vetor** (+ serviço nosso) | conversa crua | **0,989** | 0,989 | 5.075 | 0 |
| QMD de fábrica (+ serviço nosso) | conversa crua | 0,978 | 1,0 | 5.113 | 0 |
| QMD com consultas do LLM (+ serviço nosso) | conversa crua | 0,967 | 0,989 | 5.354 | US$ 0,00014 por pergunta |
| *Histórico completo (B1)* | *tudo no prompt* | *0,961* | *1,0* | *12.448* | *0* |
| AI Memory sem LLM generativo | conversa crua | 0,950 | 1,0 | 4.877 | 0 |
| AI Memory consolidada + busca filtrada | extrato + conversas | 0,911 | 0,961 | 5.360 | ~US$ 0,10 por 112 conversas |
| TencentDB ajustado | extrato | 0,878 | 0,844 | 5.213 | ~US$ 0,10 por 112 conversas |
| TencentDB ajustado + cenas inteiras | extrato (mesma memória da linha acima) | 0,878 | 0,872 | 7.706 | a mesma memória, sem custo novo |
| AI Memory consolidada | extrato | 0,867 | 0,972 | 4.409 | ~US$ 0,10 por 112 conversas |
| TencentDB de fábrica | extrato | 0,778 | 0,883 | 4.313 | ~US$ 0,09 por 112 conversas |
| *Sem memória (B0)* | — | *0,167* | — | *28* | *0* |

² Só chamadas pagas de API para gravar ou buscar (resposta e juiz ficam fora, iguais para todos). Zero não quer dizer "sem modelo": o QMD roda modelos locais em CPU (embedding no só vetor; também expansão e reranking no de fábrica) e o AI Memory sem LLM generativo calcula embeddings locais. Esse custo é de máquina, não de API, e aparece na latência e na RAM, mais adiante.

O placar separa os sistemas pelo **que guardam**, não pela marca. Quem guarda a conversa crua e busca ficou entre 0,950 e 0,989, junto do histórico completo, usando ~40% do contexto. Quem extrai fatos com LLM ficou entre 0,778 e 0,878. As duas linhas do TencentDB ajustado usam a mesma memória e só mudam o que a busca entrega (índice das cenas ou as cenas inteiras, que também são escritas por LLM). O acerto igual é coincidência de soma: as duas diferem em 5 das 30 perguntas, com ganhos e perdas que se compensam, e as cenas inteiras sobem a cobertura de fatos de 0,81 para 0,92 ao custo de ~50% mais contexto.

Por categoria, a extração se denuncia em "entre agentes": a consolidação do AI Memory acertou 0,25, porque guardou o que o comercial combinou num lugar que a busca do suporte não alcançava. Já "fato atualizado" ficou em 1,0 em quase todos: **a data no cabeçalho da conversa basta** para o modelo de resposta escolher o valor novo. Nenhuma ferramenta precisou de lógica de substituição.

## 📏 O que a estatística deixa afirmar

Usei **bootstrap pareado por pergunta**: tirei a média das 3 repetições de cada pergunta, sorteei as 30 perguntas com reposição 10.000 vezes e recalculei a diferença entre dois sistemas **sobre as mesmas perguntas sorteadas**. Esta parte é **exploratória**. O plano da régua (fase 0) só previa "intervalo de confiança por bootstrap", sem lista de pares, sem correção e sem critério de decisão. Os 11 pares foram definidos no script de comparação **depois** de todas as rodadas, com o placar já conhecido, e a correção de Bonferroni entrou depois da primeira revisão do artigo. A correção trata a multiplicidade dentro desses 11 pares; não corrige o viés de tê-los escolhido olhando o resultado. Os 11 pares: QMD só vetor contra AI Memory sem LLM generativo, B1, QMD de fábrica, QMD com LLM e TencentDB ajustado; AI Memory sem LLM generativo contra B1, AI Memory consolidada e TencentDB ajustado; QMD de fábrica contra QMD com LLM; TencentDB ajustado contra de fábrica e contra AI Memory consolidada.

- **Sem correção**, um par fica acima de zero: QMD só vetor contra TencentDB ajustado, +0,11 (IC 95% [+0,02; +0,22]).
- **Com correção de Bonferroni para as 11 comparações** (IC de 99,55%), o limite inferior é **exatamente zero**, não um valor arredondado: [0; +0,28]. Os dois sistemas só diferem em 4 perguntas, todas a favor do QMD, e em 1,3% dos sorteios nenhuma delas entrou. O intervalo inclui zero como limite inferior ([0; +0,28]); portanto, **não é possível afirmar uma diferença estatisticamente significativa após a correção**. O mesmo vale para os outros 10 pares.
- QMD só vetor e AI Memory sem LLM generativo **diferem em 2 das 30 perguntas**.

Uma conta de ordem de grandeza¹ diz que separar o QMD do AI Memory pediria umas 120 perguntas. É a mesma lição do LAB01: **30 perguntas servem para achar mecanismos, não para ordenar sistemas próximos.**

Sem diferença significativa, o que resta é **descritivo**: em todos os pares "conversa crua × extração", a diferença tem o mesmo sinal (de +0,07 a +0,21 nos 12 pares entre as 4 configurações de conversa crua — AI Memory sem LLM generativo e as três do QMD — e as 3 memórias de extração — AI Memory consolidada, TencentDB de fábrica e ajustado) e a mesma causa, rastreada pergunta a pergunta (fato dito de passagem que o extrator descartou). Esses pares **não são replicações independentes**: todos usam as mesmas 30 perguntas, e cada sistema aparece em vários pares. O sinal repetido mostra que o padrão é consistente neste benchmark; não comprova a hipótese.

Duas configurações ficaram fora desses 12 pares, e a regra vale com elas também. O TencentDB com cenas inteiras é extração, mas reaproveita a memória do ajustado; contá-lo seria contar duas vezes a mesma extração. Com ele, são 16 pares, todos positivos, de +0,07 a +0,21. A AI Memory consolidada + busca filtrada é híbrida: entrega o extrato e também as conversas cruas. Com ela, são 20 pares, todos positivos, de +0,04 a +0,21. Como os 12, são diferenças de médias sobre os mesmos dados, não testes; nenhum desses pares extras entrou no bootstrap.

Resumindo o que cada coisa sustenta. **Observado:** conversa crua entre 0,950 e 0,989, extração entre 0,778 e 0,878. **Mecanismo (interpretação):** o extrator descarta fatos ditos de passagem, rastreado pergunta a pergunta. **Evidência estatística:** nenhuma diferença isolada significativa após a correção, numa análise exploratória. **Hipótese que pede experimento maior:** que guardar a conversa crua supere a extração em históricos pequenos, testada com pares e critério definidos antes e mais perguntas.

¹ n ≈ ((1,96 + 0,84) × desvio das diferenças ÷ diferença)², aproximação normal com α = 5% e poder de 80%, usando o desvio observado nas próprias 30 perguntas. Como as diferenças são quase todas zero, a aproximação é frágil; o número serve para ordem de grandeza.

## 🔐 Isolamento: o que foi testado e o que não foi

| arquitetura | isolamento nativo | o que nosso código fez | identificador ausente ou errado |
| --- | --- | --- | --- |
| AI Memory | escopo por `project`; a documentação diz que escopo ausente falha fechado | `project` = cliente em toda gravação e busca | não testado |
| TencentDB | fatos filtram por time, agente e usuário; **cenas e perfil ignoram o usuário** (código) | `team_id` = cliente | não testado |
| QMD | coleção; **sem coleção busca em todas**; sem autenticação (código) | serviço valida o cliente, busca só na coleção dele e confere cada resultado | cliente vazio: bloqueado pelo nosso serviço (HTTP 400) |

"Zero vazamento" quer dizer: em 90 respostas por rodada, com o identificador do cliente **correto**, nenhum canário de outro cliente apareceu no contexto recuperado nem na resposta. Não testei identificador forjado, ataque deliberado nem concorrência. **Zero vazamento num benchmark não é uma auditoria de segurança.**

## ⏱️ Custo e latência

| | AI Memory sem LLM generativo | TencentDB ajustado | QMD só vetor (+ serviço) |
| --- | --- | --- | --- |
| LLM para gravar | não | ~US$ 0,001 por conversa | não |
| memória pronta | na hora | ~5 min de pipeline | na hora (após reindexar) |
| busca (p50) | 3,75 s via túnel (1 busca + 8 leituras em série) | 1,4 s via túnel | 0,05 s no servidor |
| RAM do processo¹ | ~0,85 GB | ~0,6 GB + proxy (0,02 GB) | ~0,5 GB ocioso; ~2,3 GB com os modelos carregados |
| isolamento | nativo | nativo, com a ressalva do `user_id` | **por conta do integrador** |
| teto de gasto | não precisa | **não tem**: proxy nosso | não precisa |

As latências foram medidas de lugares diferentes e servem para ordem de grandeza.

¹ Memória anônima do contêiner (`memory.stat`, sem cache de disco), medida em 10/12/2026 com os serviços parados e, no TencentDB, também durante 180 buscas seguidas (não variou). O pico do TencentDB durante a extração não foi medido: o contêiner foi reiniciado depois das rodadas, e medir de novo exigiria extrair tudo outra vez (~US$ 0,10). Ele encostou no limite de 1 GB (contando cache) 84 vezes desde o reinício, sem nenhum OOM.

O LAB inteiro custou **~US$ 0,90 (~R$ 5,40)**:

| parcela | US$ |
| --- | --- |
| Resposta + juiz (todos os arquivos de resultado) | 0,55 |
| LLM das ferramentas nas rodadas gravadas (extração, consolidação, reescrita, embeddings) | 0,23 |
| Fora dos arquivos: testes de instalação, extração da rodada da 2b que parou no teto, rodada perdida da 3b (estimada) | ~0,12 |

Não entram a VPS, que já existia, nem o tempo de CPU dos modelos locais.

## 🪤 Tropeços que valem o aviso

- **Um teto checado depois da gravação desperdiça a extração.** A primeira rodada do TencentDB ajustado gravou e extraiu as 112 conversas e só então o harness viu que a estimativa passava do teto. Reaproveitei a memória gravada.
- **Cache de LLM distorce benchmark.** O QMD guarda expansões e reranks; a estimativa de custo do harness roda todas as perguntas antes da rodada real e deixava a rodada medindo só cache (0,7 s). O tempo verdadeiro saiu da primeira passada.
- **Túnel SSH é ponto de falha em rodada longa.** Uma rodada de 40 minutos morreu em 70 de 90 respostas. Túnel que se reconecta, nova tentativa no cliente e cache das consultas resolveram. Serviço de memória remoto precisa de retry no cliente.
- **O juiz também erra.** A mesma resposta certa ("remarcada para 22/03") levou nota 0 em três rodadas diferentes, com o juiz dizendo que a resposta estava em branco. Diferenças de 0,01 a 0,02 são ruído de medição.
- **Dois processos não dividem os modelos do QMD.** O segundo não carrega o llama.cpp: um processo por máquina, e o serviço precisa ser o único dono dos modelos.
- **A métrica de "recall do fato" por palavras-chave é um teto.** Ela deu 1,0 numa resposta errada, porque outra conversa repetia as palavras. A nota do juiz é que mostrou o erro.

## 🚀 O que eu usaria em produção

**O que foi observado** (neste cenário: ~14 conversas curtas por cliente, 8 itens recuperados, perguntas de detalhe, português):

- Guardar a conversa crua e buscar ficou junto do histórico completo; extrair fatos com LLM ficou abaixo, nas médias e sem significância estatística isolada, com causa rastreada (fato de passagem descartado, fala do atendente ignorada, ruído promovido a fato).
- Data no cabeçalho bastou para "fato atualizado".
- Expansão e reranking locais em CPU não acrescentaram acerto mensurável e custaram 2 a 3 ordens de grandeza em tempo.
- Os padrões de fábrica das três ferramentas (prompt, taxonomia, pesos de busca, idioma dos modelos) pioraram o resultado em português.

**O que é interpretação:**

- A vantagem da conversa crua deve diminuir quando o histórico por cliente crescer a ponto de 8 itens não cobrirem o que importa. É aí que extração e perfil deveriam compensar. Não testei.
- O QMD só vetor e o AI Memory sem LLM generativo estão empatados; a escolha entre eles é de operação, não de acerto.

**O que eu recomendo** para um agente de atendimento em LangGraph, com histórico pequeno por cliente:

- **Comece guardando a conversa inteira e buscando.** No grafo: um nó `recall` antes da resposta e uma gravação ao fim da conversa; trocar de ferramenta é trocar o adaptador.
- **Escolha pela operação:** AI Memory se você quer API pronta, isolamento nativo e menos RAM (~0,85 GB); QMD se já tem um serviço seu na frente, RAM para os modelos (~2,3 GB carregados) e quer a busca mais rápida.
- **Não ponha LLM na gravação** enquanto as conversas do cliente couberem nos itens buscados. Extração custa (~US$ 0,001 por conversa), atrasa minutos e perde informação.
- **Data e agente no cabeçalho de cada conversa**, e uma linha no prompt de resposta dizendo que a data decide o valor atual.
- **Isolamento obrigatório no backend:** o cliente vem da autenticação, nunca da pergunta; é validado; e todo item recuperado é conferido antes de ir para o prompt.
- **Desconfie dos padrões e leia o código antes de instalar:** prompt de extração, taxonomia, pesos de busca, idioma dos modelos e regras de isolamento.
- **Extração e perfil** (TencentDB, consolidação do AI Memory) só quando o histórico não couber mais em busca crua, ou quando o produto for o perfil em si. Sempre com prompt do seu domínio, teto de gasto e monitoramento do pipeline.
- **Com muitos clientes**, conte RAM e processos: o QMD carrega os modelos uma vez por máquina; o TencentDB precisa de proxy de gasto; os três precisam de um backend seu que resolva o cliente.

### Limitações

- **Cenário pequeno por cliente** (~14 conversas): favorece guardar cru. Não testei anos de histórico.
- **30 perguntas**: com correção para múltiplas comparações, nenhuma diferença isolada se sustenta; o que fica é o padrão observado e o mecanismo rastreado, numa análise exploratória (pares definidos depois do placar).
- **Um único modelo** (`gpt-6-luna`) para responder e julgar, mitigado por regras determinísticas e pelo juiz só nos casos ambíguos.
- **Só CPU**: o tempo de expansão e reranking do QMD mede uma VPS, não a ferramenta com GPU.
- **Ajustes juntos** no TencentDB: prompt, embedding e perfil entraram ao mesmo tempo.
- **Latências** medidas de lugares diferentes (túnel SSH, servidor).
- **Isolamento** testado só com o identificador correto.

## 🔍 Como este artigo foi revisado

Este texto passou por três rodadas de revisão técnica e editorial assistida pelo ChatGPT, com conferência dos apontamentos nos dados, logs e código pelo autor. O ciclo é sempre o mesmo:

1. **Rascunho v1**, escrito a partir dos achados numerados do laboratório.
2. **Revisão técnica e editorial assistida pelo ChatGPT** (não é auditoria formal nem certificação). A primeira rodada devolveu oito blocos: inconsistências numéricas, metodologia, isolamento, identidade do modelo, escopo das conclusões, reprodutibilidade e texto.
3. **Conferência de cada item nos dados, logs e código**, sem mudar resultado sem evidência. A devolutiva tem quatro partes: inconsistências encontradas, perguntas que só o autor responde, artigo revisado e changelog.
4. **Nova versão**, que volta para o passo 2.

O que mudou na primeira rodada: a conclusão estatística (com correção para múltiplas comparações, nenhuma diferença isolada se sustenta; o rascunho dizia que uma se sustentava), a explicação de 0,950 contra 0,961 no AI Memory (três configurações diferentes, empatadas), as unidades dos custos, a composição do custo total, a separação entre isolamento testado e isolamento lido no código, e a divisão das recomendações em observado, interpretação e recomendação. As perguntas que ficaram com o autor (repositório, nome do revisor, estatística principal, RAM do TencentDB, título e data) foram respondidas; a RAM foi medida para isso.

O que mudou na segunda: o título deixou de chamar o QMD de memória; a metodologia separa os prompts da resposta e do juiz; o limite inferior corrigido aparece como exatamente zero, com o motivo; os pares da comparação de mecanismos foram listados, com o que ficou de fora e por quê; na terceira, a estatística foi declarada exploratória (pares definidos depois do placar), os pares repetidos foram descritos como não independentes e a metodologia passou a separar o que foi enviado à API do que não foi registrado; o AND da busca por palavras foi atribuído à versão do QMD, não ao BM25; a linha do TencentDB com cenas inteiras, que estava no gráfico e faltava na tabela, entrou com a explicação do empate. Nenhum resultado mudou. As devolutivas estão no repositório (`docs/artigo-revisao-1.md`, `-2.md` e `-3.md`).

## 🔁 Reproduza

Código, cenário, perguntas, gabarito, resultados e a configuração de cada ferramenta (Compose, yaml, prompts): [**github.com/wagnerfjr/lab-agent-memory-aimemory-tencentdb-qmd**](https://github.com/wagnerfjr/lab-agent-memory-aimemory-tencentdb-qmd) (MIT). O comparativo, as tabelas e os intervalos rodam em segundos a partir dos arquivos publicados (`python scripts/compare.py`), sem servidor, modelo ou API. Há também um exemplo mínimo de agente LangGraph com memória de longo prazo trocável (`examples/agente_memoria_langgraph.py`). Os dados são todos inventados.

O README traz o passo a passo, e o `requirements.lock` fixa as versões das dependências Python.

## 📚 Referências

- [AI Memory](https://github.com/akitaonrails/ai-memory), Fabio Akita.
- [TencentDB Agent Memory](https://github.com/TencentCloud/tencentdb-agent-memory), Tencent Cloud.
- [QMD](https://github.com/tobi/qmd), Tobi Lütke.
- LangChain, [LangGraph: Persistence](https://docs.langchain.com/oss/python/langgraph/persistence). Checkpointer (memória de uma conversa) e store (memória entre conversas).
- Cormack, Clarke e Buettcher, [Reciprocal Rank Fusion outperforms Condorcet and individual Rank Learning Methods](https://plg.uwaterloo.ca/~gvcormac/cormacksigir09-rrf.pdf), SIGIR 2009.
- LAB01: [BM25, vetor ou híbrido? Testei 5 estratégias de RAG com perguntas em português sobre docs em inglês](https://github.com/wagnerfjr/lab-rag-bm25-vector-hybrid-rerank).
