LAB02 · Memória para agentes de IA

# Guardar a conversa ou deixar um LLM resumir? Testei 3 memórias open source para agentes de atendimento em português

Mesmas conversas, mesmas 30 perguntas, mesmo modelo de resposta, mesmo juiz. O que muda é só o que a memória guarda e como ela busca.

10 dez 2026 \~15 min de leitura [código e dados no GitHub ↗](#) <!-- link do repo quando publicado -->

**0,989** de acerto do QMD só com busca vetorial, o melhor

**0,778** do TencentDB de fábrica, o pior: o prompt dele descarta o que o atendente fala

**0,05 s × 128 s** a mesma busca do QMD sem e com os modelos locais de expansão e rerank

**~US$ 0,90** o LAB inteiro: régua, três ferramentas, 28 rodadas gravadas

A memória que mais acertou foi a que menos "pensou": guardar a conversa inteira e buscar por similaridade. As duas memórias que usam um LLM para extrair e resumir fatos custaram dinheiro, atrasaram minutos e esqueceram justamente o que foi dito de passagem.

Montei um laboratório para responder uma pergunta prática: **num agente de atendimento feito em LangGraph, com vários clientes e vários agentes (comercial, suporte), que tipo de memória vale a pena?**

## 🎯 Em 30 segundos

- **Guardar a conversa crua e buscar ganhou de extrair fatos com LLM.** Conversa crua: 0,950 a 0,989 de acerto com ruído. Extração: 0,778 a 0,878.
- **Resumir é escolher o que jogar fora, e o LLM não sabe que perguntas virão.** "Fechei com vocês semana passada", dito no meio de outra conversa, sumiu de todas as memórias por extração.
- **O padrão da ferramenta decide.** Um prompt de extração feito para assistente pessoal ignorou o atendente; uma busca feita para agente de código jogou as conversas para o fim da fila; um gerador de consultas treinado em inglês escreveu lixo em português.
- **A peça cara do pipeline foi a que menos importou.** No QMD, expansão de consulta e reranking em CPU levaram de 32 a 128 s por busca e não acrescentaram acerto mensurável ao vetor puro (0,05 s).
- **Zero vazamento entre 8 clientes em todas as rodadas**, mas em uma das ferramentas só porque o isolamento estava no nosso código: ela busca em tudo se ninguém disser o cliente.
- **Com 30 perguntas, só uma diferença entre sistemas é estatisticamente sólida.** A régua serviu para achar *por que* cada um erra, não para ordenar sistemas próximos.

## 🤔 Por que fazer esse teste

Todo agente de atendimento esbarra no mesmo problema: o cliente volta dias depois e espera que o agente lembre. "Com quem eu falo aí?", "qual é mesmo o meu contrato?", "o suporte já resolveu aquele erro?". O LLM não lembra de nada entre conversas; alguém precisa guardar e devolver o que importa.

As soluções open source de "memória para agentes" prometem isso com arquiteturas bem diferentes. Escolhi três que representam três apostas:

| ferramenta | aposta | o que guarda | LLM para gravar? |
| --- | --- | --- | --- |
| **AI Memory** (akitaonrails) | wiki markdown em git, feita para agentes de código | páginas por sessão; opcionalmente consolidadas por LLM | não (opcional) |
| **TencentDB Agent Memory** | memória em camadas: fatos → cenas → persona | fatos extraídos por LLM, cenas e um perfil do usuário | sim |
| **QMD** (tobi) | buscador local de markdown, tudo em CPU | os arquivos que você escreve | não (modelos locais) |

A pergunta não era "qual é a melhor ferramenta", e sim **"qual arquitetura funciona para atendimento em português, com vários clientes, e como plugo isso num agente LangGraph de cliente"**.

## 🧭 A régua: como medir memória

Antes de instalar qualquer coisa, congelei uma régua. Sem ela não dá para comparar nada.

**O cenário.** Uma empresa de software de gestão atende clientes por dois agentes, comercial e suporte, que compartilham a memória. Três clientes principais (uma padaria, uma clínica odontológica, uma oficina) têm 12 conversas roteirizadas que plantam fatos e depois os **mudam**: a padaria troca de plano e de contato, a implantação da clínica é adiada, a oficina adia a filial. Outros cinco clientes existem só como isca de vazamento. Por cima, **100 conversas de rotina** (sangria de caixa, backup, CSV) para a busca ter o que filtrar. Tudo inventado.

**As perguntas.** 30, em cinco categorias: fato simples, fato atualizado (vale o mais novo), entre agentes (o suporte precisa saber o que o comercial combinou), várias sessões (resumos) e isolamento (perguntas-isca sobre outro cliente). Cada cliente tem um código-canário único; se o código de um aparece na resposta de outro, é vazamento.

**A medição.** O mesmo grafo LangGraph para todos: `recall` (a memória devolve até 8 itens) → resposta (gpt-6-luna) → nota de 0 a 2 por regras determinísticas e um juiz (o mesmo modelo, com o histórico do cliente como verdade). 30 perguntas × 3 repetições por rodada. Duas linhas de base: **B0**, sem memória (0,167, o piso: só acerta as perguntas-isca), e **B1**, o histórico completo do cliente no prompt (0,961, o teto prático).

Uma lição que veio antes de qualquer ferramenta: **rodar o piso e o teto primeiro testa a régua.** As primeiras rodadas de B0 e B1 acharam quatro erros meus: o "não há registro" contava como acerto em pergunta que tinha resposta; o juiz não sabia qual cliente perguntava; o juiz chamava de "inventado" um fato verdadeiro do ruído; e uma conversa de ruído contradizia o gabarito. Custou US$ 0,04 descobrir. Teria custado o LAB inteiro descobrir depois.

## 🏗️ Montando o laboratório

Tudo rodou numa VPS de 4 núcleos e 7,8 GB de RAM, sem GPU, que também roda um sistema em produção. Cada ferramenta ganhou um projeto Docker Compose próprio, porta só em `127.0.0.1`, limite de CPU e RAM e acesso por túnel SSH. O harness rodou na minha máquina.

Cada ferramenta passou pelo mesmo ciclo: **ler o código antes de instalar**, propor uma configuração, rodar de fábrica, entender cada erro e só então ajustar, usando apenas recursos oficiais. Ler o código antes compensou nas três: cada uma tinha um padrão que decidiria o resultado em português e que não estava no README.

Um **medidor de gasto próprio** acompanhou tudo. Duas das ferramentas chamam a OpenAI por conta própria e nenhuma tem teto de gasto embutido; para o TencentDB, coloquei um proxy entre ele e a API que conta tokens, calcula dólares e corta no teto.

## 🔎 Ferramenta 1: AI Memory

O AI Memory guarda tudo como páginas markdown num repositório git e busca com texto completo (FTS5), entidades, vizinhos num grafo e, opcionalmente, vetores, tudo fundido por RRF.

**Sem LLM nenhum (1a), ele empatou com o histórico completo: 0,950 contra 0,961**, com 62% menos contexto e zero vazamento. Cada conversa virou uma página, com data e agente no topo, e o modelo de resposta escolheu o fato mais novo lendo as datas. Onde perdeu foi em pergunta ampla: "o que já tratamos com vocês?" trouxe conversas de rotina parecidas no lugar da conversa importante.

Dois detalhes que só o código mostrou: o embedding padrão é só inglês (troquei pelo `multilingual-e5-small`), e **a busca vetorial só liga no segundo boot** da imagem oficial, porque o modelo baixa no primeiro. Quem sobe e testa na hora está medindo só texto sem saber. No fim, a ablação mostrou que aqui o vetor nem fez diferença (só FTS: 0,961): pergunta e conversa estão no mesmo idioma.

**Com LLM (1b), ele ficou pior: 0,867.** A consolidação reescreve as conversas como conhecimento, e três coisas deram errado ao mesmo tempo:

1. **A busca de fábrica pune páginas de sessão** (`retrieval_tuning.rs`: tipo `session` −0,15, camada episódica −0,08). Faz sentido para agente de código, em que a regra vale mais que o diário. No atendimento, o fato do cliente *mora* na conversa. A página certa existia, mas ficou em 11º lugar com k = 8.
2. **O ruído virou conhecimento com mais autoridade.** A taxonomia de fábrica é de software (`concepts/`, `gotchas/`), e as conversas de rotina foram promovidas a páginas que pesam mais que as sessões.
3. **O resumo do cliente parou no tempo** e, por vir fixado em primeiro, fez o modelo responder "não há registro".

Mudar só a busca (filtrar por caminho, 1b') recuperou metade da perda: 0,911. A outra metade **nenhuma busca resolve**: o resumo trocou "Marcos fechou o contrato" por "Marcos tratou da contratação" e guardou "Rogério" sem o sobrenome.

## 🔎 Ferramenta 2: TencentDB Agent Memory

O TencentDB é o mais ambicioso: grava a conversa crua (L0) e um pipeline de LLM extrai fatos atômicos (L1), agrupa em cenas (L2) e escreve um perfil do usuário (L3). Na resposta, entram os fatos mais parecidos, o perfil e o índice das cenas.

**De fábrica (2a), ficou em último: 0,778.** O motivo estava numa linha do prompt de extração, que é em chinês e pensado para assistente pessoal: não extrair "o comportamento ou a saída do assistente de IA". Em atendimento, o *assistant* é o atendente, e é ele quem confirma contrato, plano, desconto e compatibilidade. **Esses fatos nunca entraram na memória**, e cenas e perfil, escritos a partir dos fatos, herdaram o buraco. Para piorar, a busca por palavra usa o segmentador de chinês jieba, que quebra "Básico" em "B á sico", e o perfil, com o gatilho padrão de 50 memórias, foi escrito uma vez e congelou com o contato antigo.

**Ajustado para atendimento (2b), subiu para 0,878**, só com recursos oficiais: um prompt de extração próprio por cliente (modo template, que mantém a regra fixa antes do nosso texto; dizer que o *assistant* é um atendente humano bastou), embedding da OpenAI e perfil atualizado a cada 5 memórias. O mesmo par de conversas passou de 7 para 11 fatos.

O que sobrou é o limite de toda memória por extração. Três dos cinco erros restantes foram fatos ditos de passagem que o extrator não achou importantes. E o ruído **virou fato**: um mecânico que pediu acesso numa conversa avulsa passou a ser "o contato" da oficina.

Outros dois avisos para quem integra: a falha da etapa de cenas é silenciosa, sem nova tentativa e com `/health` respondendo "ok"; e o isolamento não é igual em todas as camadas (cenas e perfil isolam por time e agente e ignoram o `user_id`; usar `user_id` como cliente vazaria).

## 🔎 Ferramenta 3: QMD

O QMD não é memória: é um buscador local de arquivos markdown, com três modelos pequenos rodando em CPU. Não tem API de escrita; para virar memória, escrevi um serviço fino (~140 linhas) que grava cada conversa como um `.md` por cliente, reindexa e busca só na coleção daquele cliente.

A busca de fábrica é o pipeline completo que testei no LAB01, agora embutido: um modelo de 1,7B **expande a pergunta** em palavras-chave, frases e um documento hipotético; BM25 e vetor buscam em paralelo; o RRF funde; e um reranker de 0,6B reordena.

**De fábrica (3a): 0,978. Só vetor (3a'): 0,989.** Empatados no acerto, separados pelo tempo: **32 a 128 s por busca contra 0,05 s**. O motivo aparece no que o expansor escreveu para "Qual o melhor horário para ligar para a padaria?": as palavras-chave `"Qual o horário"` e `"Como escolher o"` (e o BM25 do QMD exige *todas* as palavras), e um documento hipotético em inglês sobre boas práticas de software, com a tag `</think>` vazada. O modelo foi ajustado só com consultas em inglês.

Troquei o expansor pelo próprio gpt-6-luna escrevendo as consultas em português (3b), como o MCP do QMD prevê. As palavras-chave ficaram boas ("horário padaria", "oficina contato"), a um custo de US$ 0,00014 por pergunta, e o acerto **não subiu (0,967)**: nas perguntas de resumo, as consultas extras trouxeram mais conversas de rotina "parecidas". Mais caminhos de busca também são mais caminhos para o ruído.

Por que o vetor puro bastou: cada cliente tem ~14 conversas, as 8 mais parecidas cobrem quase tudo que importa, e o modelo de resposta lê a conversa inteira. O reranker só reordena um conjunto que já cabe no k.

O preço do QMD não é dinheiro, é máquina: ~2,3 GB de RAM com os três modelos carregados, e um estouro de memória (OOM) na primeira rodada, porque o processo da indexação continuava com o modelo de embedding carregado quando a busca carregou os outros dois. E o isolamento **falha aberto**: sem coleção, busca em todas; no HTTP, o parâmetro no singular é ignorado em silêncio; e não há autenticação. Quem isolou foi o nosso serviço.

## 📊 O placar

| sistema | acerto com ruído | sem ruído | contexto (caracteres) | LLM na gravação (112 conversas) |
| --- | --- | --- | --- | --- |
| **QMD só vetor** | **0,989** | 0,989 | 5.075 | 0 |
| QMD de fábrica | 0,978 | 1,0 | 5.113 | 0 |
| QMD com consultas do LLM | 0,967 | 0,989 | 5.354 | 0 (US$ 0,004 de reescrita) |
| *Histórico completo (B1)* | *0,961* | *1,0* | *12.448* | *0* |
| AI Memory sem LLM | 0,950 | 1,0 | 4.877 | 0 |
| AI Memory consolidada + busca filtrada | 0,911 | 0,961 | 5.360 | US$ 0,10 |
| TencentDB ajustado | 0,878 | 0,844 | 5.213 | US$ 0,10 |
| AI Memory consolidada | 0,867 | 0,972 | 4.409 | US$ 0,10 |
| TencentDB de fábrica | 0,778 | 0,883 | 4.313 | US$ 0,09 |
| *Sem memória (B0)* | *0,167* | — | *28* | *0* |

O placar separa os sistemas pelo **que guardam**, não pela marca. Quem guarda a conversa crua e busca ficou entre 0,950 e 0,989, empatado com o histórico completo, usando ~40% do contexto. Quem extrai fatos com LLM ficou entre 0,778 e 0,878.

Por categoria, a extração se denuncia em "entre agentes": a consolidação do AI Memory acertou 0,25, porque guardou o que o comercial combinou num lugar que a busca do suporte não alcançava. Já "fato atualizado" ficou em 1,0 em quase todos: **a data no cabeçalho da conversa basta** para o modelo de resposta escolher o valor novo. Nenhuma ferramenta precisou de lógica de substituição.

## 📏 O que a estatística deixa afirmar

Usei **bootstrap pareado por pergunta**: média das 3 repetições, 10.000 sorteios das 30 perguntas com reposição, intervalo de 95% da diferença.

- **Só uma diferença é sólida: QMD só vetor acima do TencentDB ajustado**, +0,11 (IC [+0,02; +0,22]).
- QMD contra AI Memory sem LLM: +0,04, com o intervalo encostando no zero. Os dois **diferem em 2 das 30 perguntas**.
- Todos os outros pares cruzam o zero.

Uma conta grosseira diz que separar o QMD do AI Memory pediria ~120 perguntas. É a mesma lição do LAB01, com outro tema: **30 perguntas servem para achar mecanismos, não para ordenar sistemas próximos.** O que sustenta a conclusão principal não é um intervalo isolado, é a repetição: em todos os pares "conversa crua contra extração", a diferença tem o mesmo sinal e a mesma causa rastreada pergunta a pergunta.

## ⏱️ Custo e latência

| | AI Memory sem LLM | TencentDB ajustado | QMD só vetor |
| --- | --- | --- | --- |
| LLM para gravar | não | ~US$ 0,001 por conversa | não |
| memória pronta | na hora | ~5 min de pipeline | na hora (após reindexar) |
| RAM do serviço | ~0,8 GB | limite de 1 GB + proxy | ~2,3 GB (pico de 3 GB) |
| isolamento por cliente | nativo (`project`) | `team_id` (cuidado com `user_id`) | **por conta do integrador** |
| teto de gasto | não precisa | **não tem**: proxy nosso | não precisa |

O LAB inteiro custou **~US$ 0,90 (~R$ 5,40)**: régua, três ferramentas, 28 rodadas gravadas de 90 respostas, mais testes de fumaça e uma rodada perdida. Responder e julgar ficou em US$ 0,02 a 0,03 por rodada; o que pesou foi a extração das memórias por LLM.

## 🪤 Tropeços que valem o aviso

- **Um teto checado depois da gravação desperdiça a extração.** A primeira rodada do TencentDB ajustado gravou e extraiu as 112 conversas e só então o harness viu que a estimativa passava do teto. Reaproveitei a memória gravada.
- **Cache de LLM distorce benchmark.** O QMD guarda expansões e reranks; a estimativa de custo do harness roda todas as perguntas antes da rodada real e deixava a rodada medindo só cache (0,7 s). O tempo verdadeiro saiu da primeira passada.
- **Túnel SSH é ponto de falha em rodada longa.** Uma rodada de 40 minutos morreu em 70 de 90 respostas. Túnel que se reconecta, nova tentativa no cliente e cache das consultas resolveram. Serviço de memória remoto precisa de retry no cliente.
- **O juiz também erra.** A mesma resposta certa ("remarcada para 22/03") levou nota 0 em três rodadas diferentes, com o juiz dizendo que a resposta estava em branco. Diferenças de 0,01 a 0,02 são ruído de medição.
- **Dois processos não dividem os modelos do QMD.** O segundo não carrega o llama.cpp: um processo por máquina, e o serviço precisa ser o único dono dos modelos.
- **A métrica de "recall do fato" por palavras-chave é um teto.** Ela deu 1,0 numa resposta errada, porque outra conversa repetia as palavras. A nota do juiz é que mostrou o erro.

## 🚀 O que eu usaria em produção

Para um agente de atendimento em LangGraph, com histórico pequeno por cliente:

- **Guarde a conversa inteira e busque.** QMD só vetor ou AI Memory sem LLM, empatados na estatística. QMD se já existe um serviço seu na frente e RAM sobrando; AI Memory se você quer API pronta, isolamento nativo e menos RAM.
- **Não ponha LLM na gravação** enquanto as conversas do cliente couberem em 8 itens buscados. Extração custa, atrasa e perde o fato dito de passagem.
- **Data e agente no cabeçalho de cada conversa**, e uma linha no prompt de resposta dizendo que a data decide o valor atual. Isso resolveu "fato atualizado" e "entre agentes" melhor que qualquer ferramenta.
- **Isolamento é responsabilidade sua.** O cliente vem do login, é validado, e todo item recuperado é conferido antes de ir para o prompt.
- **Desconfie dos padrões.** Prompt, taxonomia, peso de busca e modelo de expansão vêm feitos para outro caso de uso e outro idioma. Leia o código antes de instalar.
- **Extração e perfil** (TencentDB, consolidação do AI Memory) só quando o histórico não couber mais em busca crua, ou quando o produto for o perfil em si. Sempre com prompt do seu domínio e teto de gasto.

No grafo, a memória é um nó antes da resposta (`recall`) e uma gravação depois (`write_session`). Trocar de ferramenta é trocar o adaptador; o grafo não muda.

### Limitações

- **Cenário pequeno por cliente** (~14 conversas): favorece guardar cru. Com anos de histórico, k = 8 deixa de cobrir, e é aí que extração e perfil deveriam brilhar. Não testei esse caso.
- 30 perguntas: as conclusões fortes são as grandes diferenças e os mecanismos.
- Um único modelo de resposta e juiz (gpt-6-luna), o mesmo para gerar e julgar, mitigado por regras determinísticas.
- Só CPU: o tempo de expansão e rerank do QMD mede uma VPS, não a ferramenta com GPU.
- No TencentDB ajustado, prompt, embedding e perfil entraram juntos; não dá para separar o efeito de cada um.
- Latências medidas de lugares diferentes (túnel SSH, servidor); servem para ordem de grandeza.

## 🔁 Reproduza

Código, cenário, perguntas, gabarito e resultados: [**repositório a publicar**](#) (MIT). O comparativo, as tabelas e os intervalos rodam em segundos a partir dos arquivos publicados (`python scripts/compare.py`), sem servidor, modelo ou API. Os dados são todos inventados.

## 📚 Referências

- [AI Memory](https://github.com/akitaonrails/ai-memory), Fabio Akita.
- [TencentDB Agent Memory](https://github.com/TencentCloud/tencentdb-agent-memory), Tencent Cloud.
- [QMD](https://github.com/tobi/qmd), Tobi Lütke.
- Cormack, Clarke e Buettcher, [Reciprocal Rank Fusion outperforms Condorcet and individual Rank Learning Methods](https://plg.uwaterloo.ca/~gvcormac/cormacksigir09-rrf.pdf), SIGIR 2009.
- LAB01: [BM25, vetor ou híbrido? Testei 5 estratégias de RAG com perguntas em português sobre docs em inglês](https://github.com/wagnerfjr/lab-rag-bm25-vector-hybrid-rerank).
