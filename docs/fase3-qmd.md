# Fase 3 · QMD: análise e plano (2026-12-09)

Fonte: `tobi/qmd`, tag **v2.9.0** (pacote npm `@tobilu/qmd@2.9.0`), código lido em clone temporário. Tudo o que
segue foi conferido no código (`src/store.ts`, `src/index.ts`, `src/llm.ts`, `src/mcp/server.ts`) ou no README da tag;
onde é hipótese, está escrito "hipótese".

## 1. O que é, em uma frase

Um **buscador local de arquivos markdown** (BM25 + vetor + expansão da pergunta + rerank, tudo com modelos GGUF na
CPU), não uma memória. Não extrai fatos, não resume, não substitui valor velho por novo: guarda o que você escreve em
arquivo e acha de volta. Como memória de agente, é o padrão da 1a do AI Memory (conversa crua + busca), com um motor
de busca mais pesado.

## 2. Como funciona por dentro

### Escrita: arquivos + reindexação

- **Não há API de escrita.** A fonte da verdade são arquivos `.md` numa pasta; uma *collection* é uma pasta + glob.
  `store.update()` varre o disco, calcula o hash, grava em SQLite (`documents` + FTS5); `store.embed()` corta em
  pedaços de ~900 tokens (15% de sobreposição, cortando em títulos e parágrafos) e gera os vetores (`sqlite-vec`).
- O servidor HTTP (`qmd mcp --http`) só **lê**: `/query` (= `/search`), `/metadata`, `/health` e `/mcp`.
  Para gravar uma conversa, alguém tem de escrever o arquivo e chamar `update` + `embed`.
- Nossas conversas têm 200–1.200 tokens: **cada conversa vira um pedaço só**.

### Busca: dois caminhos

**Pergunta em texto livre** (`search({query})` → `hybridQuery`, o "de fábrica"):
1. Sonda BM25 com a pergunta; se o 1º resultado for muito forte e destacado (≥ 0,85 e 0,15 de vantagem), pula a expansão.
2. **Expansão** por um LLM local de 1,7B (`qmd-query-expansion-1.7B`, ajustado pelo autor): gera linhas `lex:` (palavras
   para o BM25), `vec:` (frases para o vetor) e `hyde:` (um documento hipotético).
3. Cada linha vai ao seu índice; as listas são fundidas por RRF (k=60; a pergunta original pesa 2×; bônus para o 1º lugar).
4. Os 40 melhores candidatos vão ao **rerank** (`qwen3-reranker-0.6B`, sim/não com probabilidade) e a nota final mistura
   RRF e rerank conforme a posição (top 3: 75% RRF).

**Consultas já tipadas** (`search({queries:[{type:'lex'|'vec'|'hyde', query}]})` → `structuredSearch`): pula a
expansão; o resto é igual. É o que o MCP expõe: **o LLM do agente escreve as consultas `lex`/`vec`/`hyde`**, e o QMD
só executa. O rerank pode ser desligado (`rerank:false`).

Detalhes que pesam no nosso caso:
- **`lex` é AND de todos os termos** (`buildFTS5Query`: cada palavra vira `"termo"*`, unidas por AND). Mandar a
  pergunta inteira como `lex` ("Com quem eu falo na oficina?") exige todas as palavras no mesmo documento: quase sempre
  volta vazio. O BM25 só funciona com palavras-chave, que é o trabalho da expansão.
- **FTS5 `porter unicode61`**: tira acentos ("Básico" = "basico"), mas o radical é do inglês (Porter). Busca por
  prefixo (`termo*`) ameniza. Bem melhor que o jieba do TencentDB.
- **Embedding padrão `embeddinggemma-300M`, "otimizado para inglês"** (README). Alternativa multilíngue documentada:
  `Qwen3-Embedding-0.6B` (`QMD_EMBED_MODEL`), ou um endpoint OpenAI-compatível (`models.embed`).
- **O modelo de expansão foi treinado só com consultas em inglês** (`finetune/data/*.jsonl`). Hipótese: em português ele
  gera palavras-chave ruins ou em inglês. É a principal incógnita da fase.
- **Cache de LLM** (`llm_cache`, até 1.000 entradas): expansão e rerank da mesma pergunta são reaproveitados. Nas
  repetições 2 e 3 da régua a busca sai do cache: latência só vale na 1ª repetição, e a variação entre repetições
  some do lado da busca.

### Isolamento: falha aberta

- Não há usuários nem times: o recorte é por *collection*. Faremos **uma collection por cliente**.
- **Sem collection, busca em todas.** Coleção vazia ou só espaços vira "todas" (`scopedCollectionNames`); no HTTP,
  `collection` no singular é ignorado em silêncio e cai no padrão (todas). Um erro de digitação vaza o histórico de
  todos os clientes. Quem isola é o nosso código, não o QMD.
- **O servidor HTTP não tem autenticação**: só checa Origin/Host contra DNS rebinding. Porta só em `127.0.0.1`.

### Custo e recursos

- **Zero API**: três modelos locais (~2 GB em disco, baixados do HuggingFace no 1º uso): embedding 300 MB, rerank
  640 MB, expansão 1,1 GB. O custo vira CPU e RAM.
- Rerank na CPU foi o gargalo do LAB01 (72 s por pergunta com outro modelo). Aqui são até 40 candidatos curtos por
  pergunta, num modelo de 0,6B; precisa medir.
- Não há imagem Docker oficial: construímos a nossa (Node 22 + `@tobilu/qmd@2.9.0`, `node-llama-cpp` em CPU).

## 3. Como pluga no nosso harness (LangGraph)

Como não há escrita por API, colocamos um **serviço fino nosso** (`infra/qmd/qmd-api.mjs`, ~120 linhas, SDK do QMD)
entre o harness e o QMD, no mesmo contêiner:

| adaptador (`src/adapters/qmd.py`) | serviço | QMD |
|---|---|---|
| `reset()` | `POST /reset {run}` | nova pasta e novo índice por rodada |
| `write_session(tenant, sessão)` | `POST /write` | grava `<run>/<tenant>/<sid>.md` (cabeçalho com data, agente, cliente) |
| `flush()` | `POST /index` | `addCollection` por cliente, `update()` + `embed()` |
| `recall(query, tenant, k)` | `POST /search` | `search({..., collections:[run-tenant], limit:k})` e devolve o **documento inteiro** |

O serviço **recusa busca sem cliente** (falha fechada) e confere que todo resultado é da collection pedida. O LLM de
resposta recebe as k=8 conversas inteiras, como na 1a do AI Memory.

## 4. Proposta: três configurações, uma de cada vez (aprovada e rodada: ver relatório)

| config | busca | LLM na ferramenta | o que mede |
|---|---|---|---|
| **3a · de fábrica** | `search({query})`: expansão local + BM25 + vetor (embeddinggemma) + rerank local | 3 modelos locais | o QMD como o autor entrega |
| **3a' · só vetor** | mesmo índice; `queries:[{vec: pergunta}]`, `rerank:false` | só embedding | quanto expansão + rerank acrescentam (e custam em tempo) |
| 3b · consultas do agente (se a 3a mostrar expansão ruim em PT) | o gpt-6-luna escreve `lex`/`vec`/`hyde` em português (como o MCP prevê) + rerank local | embedding + rerank local | o uso pretendido pelo MCP |

Troca do embedding para `Qwen3-Embedding-0.6B` só se a 3a' mostrar busca vetorial fraca em português.

## 5. Estimativa de custo

- Ferramenta: **US$ 0** (modelos locais).
- Resposta e juiz: ~US$ 0,03 por rodada × 4 (3a e 3a', com e sem ruído) ≈ US$ 0,12.
- 3b, se houver: + ~US$ 0,01 de reescrita + US$ 0,06 de resposta e juiz.
- **Teto proposto: US$ 0,20 (R$ 1,20)** para 3a + 3a'.

## 6. Plano de instalação na VPS (para aprovação; você executa)

- Antes: `nproc; free -h; df -h /opt` para dimensionar. Se a RAM livre for < 3,5 GB, parar o `lab02-tencentdb`
  (`docker compose down`, sem `-v`: a memória fica no volume).
- Compose próprio `lab02-qmd` em `/opt/lab02-qmd`: imagem construída por nós (`node:22-slim` + `@tobilu/qmd@2.9.0`
  fixo), `127.0.0.1:8181`, volumes `qmd-models` (cache dos GGUF) e `qmd-data` (arquivos + SQLite), `QMD_FORCE_CPU=1`,
  limite de RAM 3 GB e CPU conforme o `nproc` (proposta: metade dos núcleos).
- 1º uso baixa ~2 GB do HuggingFace; fazemos isso num passo separado (`qmd pull` no contêiner) para medir.
- Smoke: 2 conversas do T1, índice, 3 buscas (uma por cliente errado tem de voltar vazia), tempo de cada etapa.

## 7. Riscos e dúvidas em aberto

1. **Expansão treinada em inglês** pode gerar palavras-chave ruins em PT. A 3a' e o log das expansões mostram.
2. **Tempo na CPU**: expansão (1,7B) + rerank de 40 candidatos por pergunta pode passar de 30 s. 90 perguntas por
   rodada, mas o cache derruba as repetições 2 e 3.
3. **Isolamento falha aberta** no QMD: depende do nosso serviço. Testado no smoke e nas perguntas-isca.
4. **Sem substituição de fato**: como na 1a, quem escolhe o valor mais novo é o LLM de resposta, pelas datas do cabeçalho.
5. **RAM**: três modelos carregados + Node podem passar de 2,5 GB; a VPS também roda um sistema de produção (intocável).
6. Compilação do `node-llama-cpp` e da extensão `sqlite-vec` na imagem slim: se o binário pronto não servir, a imagem
   precisa de `build-essential` (imagem maior, build mais lento).

---

# Fase 3 · Relatório: QMD v2.9.0 na régua v1 (2026-12-10)

## Resumo

- **O QMD foi o melhor sistema do LAB até aqui: 0,967–0,989 com ruído**, acima do histórico completo (B1, 0,961) e da
  1a do AI Memory (0,950), com zero vazamento entre os 8 clientes nas 6 rodadas.
- **QMD não é memória, é busca local em arquivos markdown.** Cada conversa vira um `.md`; quem grava, reindexa e isola
  por cliente é um serviço fino nosso (`infra/qmd/qmd-api.mjs`). É a mesma estratégia da 1a (conversa crua + busca),
  com um motor de busca melhor.
- **O vetor puro bastou: 0,989 com ruído, busca de 0,05 s.** A configuração de fábrica (expansão por LLM local +
  BM25 + vetor + rerank local) deu 0,978 e levou 32 s por busca sem ruído e ~128 s com ruído, em CPU. A peça cara do
  pipeline foi a que menos importou.
- **A expansão de fábrica gera lixo em português** (modelo de 1,7B ajustado só em inglês): palavras vazias no BM25 e
  um texto hipotético em inglês sobre software. Trocar pela reescrita do gpt-6-luna (3b) gerou consultas boas em PT,
  mas não subiu o acerto (0,967): as consultas extras trouxeram mais ruído "parecido" nas perguntas-resumo.
- Custo da ferramenta: **US$ 0** em API (tudo local); o preço é ~2,3 GB de RAM (pico de 3 GB), 2 CPUs e 4,4 GB de
  disco. A reescrita da 3b custa ~US$ 0,00014 por pergunta.
- **Para atendimento com histórico pequeno por cliente: QMD só vetor, 1 collection por cliente, conversa inteira no
  contexto.** Os modelos locais de expansão e rerank só valem com GPU, ou fora do caminho em tempo real.

## O que rodamos

| config | busca | LLM na ferramenta |
|---|---|---|
| **3a · de fábrica** | `search({query})`: expansão local (1,7B) → BM25 (FTS5, AND) + vetor (embeddinggemma-300M) → RRF → rerank (qwen3-reranker-0.6B) | 3 modelos locais |
| **3a' · só vetor** | mesmo índice; `queries:[{type:"vec", query: pergunta}]`, `rerank:false` | só embedding |
| **3b · consultas do agente** | gpt-6-luna escreve `lex`/`vec`/`hyde` em PT → `structuredSearch` (sem o expansor) → RRF → rerank local | embedding + rerank local + reescrita na API |

Instalação: Compose próprio `lab02-qmd` em `/opt/lab02-qmd`, imagem nossa (Node 22 + `@tobilu/qmd@2.9.0`, 2,2 GB),
modelos 2,2 GB, `127.0.0.1:8181`, limite 3 GB de RAM e 2 CPUs, `QMD_FORCE_CPU=1`. Um índice com ruído
(`lab02-3a-20261209221038`) e um sem (`lab02-3a-20261209230802`); 3a' e 3b reaproveitaram esses índices
(`QMD_REUSE_RUN`), então as três configurações buscam exatamente nos mesmos documentos.

Régua v1 congelada (hash `f4efc40ec7e6661a`), a mesma das Fases 1 e 2: 30 perguntas × 3 repetições, 8 clientes,
12 conversas roteirizadas + 100 de ruído, mesmo modelo de resposta e mesmo juiz (gpt-6-luna).

## Resultados

**Com ruído:**

| sistema | acerto | 100% certas | recall do fato | vazamento | contexto (car., p50) | busca sem cache | custo resposta+juiz | custo ferramenta |
|---|---|---|---|---|---|---|---|---|
| **3a de fábrica** | 0,978 | 0,956 | 0,98 | **0** | 5.113 | ~128 s (1 medida) | US$ 0,022 | 0 |
| **3a' só vetor** | **0,989** | **0,978** | 0,98 | 0 | 5.075 | **0,05 s** | US$ 0,021 | 0 |
| 3b reescrita LLM | 0,967 | 0,944 | 0,96 | 0 | 5.354 | ~110 s (teste) | US$ 0,022 | US$ 0,004 |
| *ref.: AI Memory 1a* | *0,950* | *0,922* | *0,98* | *0* | *4.876* | *3,75 s (túnel)* | *US$ 0,021* | *0* |
| *ref.: TencentDB 2b* | *0,878* | *0,867* | *0,81* | *0* | *4.825* | *1,43 s (túnel)* | *US$ 0,026* | *~US$ 0,10* |
| *ref.: B1 histórico completo* | *0,961* | *0,944* | *1,0* | *0* | *12.962* | — | *US$ 0,025* | *0* |

**Sem ruído:** 3a 1,0 · 3a' 0,989 · 3b 0,989 (AI Memory 1a 1,0 · B1 1,0). Busca sem cache, sem ruído: 3a p50 32 s /
p95 66 s; 3b p50 17 s / p95 25 s; 3a' 0,05 s.

Variação: diferenças até ~0,03 não são conclusivas (30 perguntas; o juiz deu 0 a uma resposta certa da Q08 duas
vezes). As três configurações do QMD estão empatadas no acerto; o que as separa é o tempo, por 2 a 3 ordens de
grandeza. A distância para o AI Memory 1a (+0,03 a +0,04) e para o TencentDB (+0,09 a +0,11) é a mais firme.

Tempo: a busca é medida no servidor, na 1ª passada (a estimativa do `run_bench`), porque o QMD guarda expansão e
rerank em cache e as repetições seguintes saem dele (achados 110, 119). O índice (`update` + `embed`) é síncrono: a conversa
fica buscável assim que o `/index` volta (3 conversas: 7,1 s no smoke; o tempo das 112 não ficou registrado).

## Por que o QMD foi bem

1. **A unidade de memória é a conversa inteira.** Nada é extraído, então nada se perde: o fato dito de passagem
   ("fechei com vocês semana passada", Rogério se apresentando), que derrubou a 1b e a 2b, está no `.md` e chega ao
   LLM de resposta.
2. **O vetor acha a conversa certa entre as ~14 do cliente.** Com 1 collection por cliente, a busca roda num conjunto
   pequeno, e k=8 conversas inteiras cobrem quase tudo que importa. O embeddinggemma, mesmo "otimizado para inglês",
   aproximou bem pergunta e conversa em português.
3. **O cabeçalho de cada `.md` carrega data e agente** (`# S06 · 2026-03-02 · agente suporte · …`), e o LLM de resposta
   usa a data para escolher o valor mais novo: fatos atualizados 100% em todas as configurações, sem nenhuma lógica de
   substituição na ferramenta.

## Por que expansão e rerank não ajudaram

1. **A expansão de fábrica não sabe português** (achado 113): "Qual o melhor horário para ligar para a padaria?" virou
   `lex: "Qual o horário"` e `lex: "Como escolher o"`. Como o BM25 do QMD exige todas as palavras (AND), isso é ruído
   ou nada. O `hyde` saiu em inglês, com texto genérico de software e até a tag `</think>` vazada.
2. **O rerank reordena um conjunto que já cabe no k=8.** Com poucas conversas por cliente, as certas já estão entre as
   8 do vetor; reordenar não muda o que o LLM lê, só custa ~15–100 s de CPU por pergunta.
3. **Consultas melhores não bastaram (3b).** O gpt-6-luna escreveu palavras-chave boas ("horário padaria",
   "oficina contato"), mas nas perguntas abertas (Q15, "o que já tratamos com a clínica?") as consultas extras puxaram
   conversas de ruído do mesmo cliente, e o resumo listou temas do ruído no lugar das sessões do roteiro. Mais caminhos
   de busca também são mais caminhos para o ruído.

## O que ainda erra

- **Q02 (quem é o contato da oficina):** Rogério (roteiro) e Sandro, um mecânico de uma conversa de ruído, chegam
  juntos; o modelo diz que não há contato principal registrado (nota 1, não 0). É o mesmo ruído que virou "o contato"
  na 2b do TencentDB; aqui ele não substitui o fato, só cria dúvida.
- **Perguntas-resumo (Q15, Q16):** omitem um detalhe ou misturam temas do ruído. k=8 conversas é pouco para "tudo que
  já tratamos" quando o cliente tem ~14.
- **Juiz:** a Q08 sem ruído levou 0 com a resposta certa ("22/03") na 3a e na 3b.

## O que funcionou bem

- **Isolamento**: zero vazamento em 6 rodadas, mas **só porque o nosso serviço isola**. O QMD falha aberto (sem
  collection, busca em todas; no HTTP, `collection` no singular é ignorado) e não tem autenticação (achado 109). O
  serviço recusa cliente vazio (HTTP 400) e confere que todo resultado começa por `qmd://c-<cliente>/` (senão, 500).
- **Custo zero de API e dados fora da nuvem**: embedding, expansão e rerank rodam na própria VPS.
- **Fonte da verdade legível**: a memória é uma pasta de `.md` por cliente. Dá para auditar, corrigir à mão, apagar
  um cliente (LGPD) ou reindexar do zero sem perder nada.
- **SDK simples**: `createStore`, `update`, `embed`, `search`, `close` cobriram tudo; o serviço tem ~150 linhas.

## Como plugar num agente LangGraph de cliente

Mesmo grafo das fases anteriores (`recall` antes de responder, `write_session` depois); muda só o adaptador
(`src/adapters/qmd.py`), que fala com o serviço `qmd-api`.

**Receita (3a', a recomendada):**

1. Imagem com versão fixa (`@tobilu/qmd@2.9.0`), modelos baixados no build ou num passo separado (`qmd pull`),
   porta em `127.0.0.1`, limite de RAM ≥ 3 GB. **Um processo por máquina**: um segundo processo não carrega o
   llama.cpp (achado 111).
2. Um serviço fino na frente (o nosso: `infra/qmd/qmd-api.mjs`) com `/write`, `/index` e `/search`. **É ele quem
   isola**: cliente tirado do login pela aplicação, validado por regex, collection `c-<cliente>`, e conferência de que
   todo resultado pertence ao cliente. Nunca exponha o servidor HTTP do QMD direto.
3. Ao fim da conversa: grave `docs/<cliente>/<sessão>.md` com cabeçalho `# id · data · agente · título` e a conversa
   inteira; chame `/index` (`update()` + `embed()`). **Feche o store depois do `embed()`**: senão o modelo de embedding
   fica na RAM e a próxima busca estoura o limite (OOM, achado 115).
4. Antes de responder: `search({queries:[{type:"vec", query: pergunta}], collections:["c-<cliente>"], limit:8,
   rerank:false})`. Os resultados já trazem o `body`: passe as conversas inteiras, com o cabeçalho, ao LLM.
5. No prompt de resposta, diga que a data do cabeçalho decide o valor atual quando duas conversas divergem.
6. Use expansão e rerank locais só com GPU ou fora do tempo real. Se o cliente tem milhares de conversas e a busca
   precisa de palavra exata (contrato, código de erro), deixe o agente escrever as consultas `lex` em português (3b):
   o expansor de fábrica não serve.
7. No cliente do serviço (o adaptador), ponha timeout longo e nova tentativa em erro de transporte: o serviço é
   remoto e um túnel ou rede caindo não pode derrubar o atendimento (achado 122).

## Limites deste teste

- **Cenário pequeno por cliente** (~14 conversas por cliente com ruído): o vetor acha tudo e o rerank não tem o que
  fazer. Com centenas de conversas por cliente, k=8 deixa de cobrir e o ranking passa a importar.
- **Só CPU**: o tempo de 3a e 3b mede uma VPS de 4 núcleos (2 para o QMD), não o QMD com GPU.
- **Com ruído, a latência da 3b não foi medida limpa**: a tentativa que caiu deixou os reranks no cache (achado 124).
- Um único embedding (o padrão); não testamos o `Qwen3-Embedding` porque o vetor já estava no teto.
- 30 perguntas: as três configurações ficam dentro da variação entre si.

## Gasto da Fase 3

Resposta e juiz das 6 rodadas: US$ 0,105; reescrita da 3b: US$ 0,004; a tentativa da 3b que caiu: ~US$ 0,02
(estimado). Total ≈ **US$ 0,13 (R$ 0,78)** de um teto de US$ 0,20. Ferramenta: US$ 0 em API.

Achados detalhados, numerados para o artigo: `docs/achados.md`, achados 106–125.
