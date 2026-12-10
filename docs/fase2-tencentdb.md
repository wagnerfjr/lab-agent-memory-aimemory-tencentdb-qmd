# Fase 2 · TencentDB Agent Memory: análise e plano (2026-12-09)

Fonte lida: `github.com/TencentCloud/tencentdb-agent-memory`, tag **v2.0.4** (commit `db13b44`, 2026-11-19), clonado só
para leitura. Docs: `README.md`, `MemoryCore/README.md`, `MemoryCore/v3-api-memorycore-doc.md` (109 endpoints),
`openclaw-plugin/docs/architecture.md`, `CHANGELOG.md`. Código conferido: `utils/pipeline-manager.ts` (gatilhos),
`core/prompts/l1-extraction.ts` (prompt), `core/record/l1-dedup.ts`, `core/scene/scene-extractor.ts`,
`core/profile/profile-scope.ts` (isolamento L2/L3), `core/store/tokenize.ts` (busca), `core/memory-prompt/template.ts`,
`gateway/server.ts`. Nada foi instalado nem executado.

## 1. O que é, em uma frase

Um serviço Node.js (o **MemoryCore**, porta 8420) que guarda a conversa crua (L0) e usa um **LLM obrigatório** para
destilar memória em camadas: **L1** fatos atômicos, **L2** "cenas" (arquivos markdown por assunto) e **L3** uma persona
(`persona.md`). O repositório traz mais três peças (Proxy, Panel, Knowledge) que **não** precisamos: o núcleo roda sozinho
com SQLite e só exige uma API compatível com a OpenAI.

## 2. Como funciona por dentro

### Escrita: L0 → L1 → L2 → L3

| camada | o que é | quem faz | quando |
|---|---|---|---|
| **L0** | mensagens cruas (`/v3/conversation/add`, até 100 por chamada, com `timestamp`) | sem LLM | na hora |
| **L1** | fatos atômicos de 3 tipos: `persona` (atributo estável), `episodic` (evento com data), `instruction` (regra para a IA) | 1 chamada de LLM por lote + 1 de dedup | 1ª conversa da sessão: na hora (warm-up 1→2→4→…→5); depois a cada 5 conversas ou 10 min parada |
| **L2** | arquivos de cena (`scene_blocks/*.md`, ≤1.500 caracteres cada), editados por um **agente LLM com ferramentas** de arquivo | várias chamadas por rodada | 90 s depois do L1, no máximo 1 vez a cada 15 min por sessão |
| **L3** | `persona.md` (≤2.000 caracteres) com navegação para as cenas | LLM | depois do L2 (fila global, 1 por vez) |

Pontos que pesam no nosso teste:

- **O prompt de extração é em chinês e centrado no "usuário"** (memórias "用户（姓名）…"). A saída sai no idioma da
  mensagem (PT), mas a regra **"não extrair o comportamento ou a saída do próprio assistente"** é um risco direto: no
  nosso cenário, metade dos fatos está na fala do agente ("upgrade feito, 5% de desconto", "nova data 22/03").
- **O dedup do L1 só olha a mesma sessão** (`l1-dedup.ts`: "isolation stays session-scoped"). Ele não substitui o fato
  "Básico" (S01) pelo "Pro" (S06). A consolidação entre sessões acontece no **L2**, onde o agente reescreve as cenas
  (o CHANGELOG 2.0.4 diz que o L2 ordena por data da conversa, para "fato mais antigo não sobrescrever o mais novo").
- **O prompt pode ser trocado** (`/v3/memory-prompt/*`, novidade da 2.0.4): em modo template, o nosso texto (até 4.000
  caracteres) substitui as regras de extração do L1 e os modelos de cena (L2) e persona (L3). O contrato de saída
  continua do sistema. É a alavanca para adaptar ao domínio, como o `instructions` do AI Memory.
- Existe um modo `code` (memória de trabalho em equipe: `work_fact`, `work_task`…), mas ele é para times de engenharia.

### Busca

`/v3/atomic/search` busca nos fatos L1. Sem embedding (o padrão), é **só BM25** no SQLite FTS5. O texto é segmentado
com **jieba** (segmentador de chinês) antes de indexar e antes de buscar. Testei o mesmo pacote (`@node-rs/jieba` 2.x)
com frases do cenário: **o jieba quebra a palavra portuguesa em cada letra acentuada**:

| texto | tokens |
|---|---|
| `O usuário (Padaria Pão Dourado) contratou o plano Básico` | `usu` `á` `rio` · `P` `ã` `o` · `B` `á` `sico` |
| `qual o plano básico ou basico?` | `b` `á` `sico` … `basico` |
| `remarcação para 22/03` | `remarca` `ç` `ã` `o` · `22` `/` `03` |
| `liguem somente depois das 14h` | intacto (sem acento) |

Consequências: "basico" sem acento não acha "Básico"; os pedaços soltos (`á`, `ã`, `o`) aparecem em quase todo texto e
viram ruído no BM25; não há stopwords em PT (só uma lista curta em chinês). O FTS5 usa o tokenizador padrão
`unicode61`, que tira acento de cada token, mas isso não junta os pedaços de volta. Com um provedor de embedding compatível com a OpenAI
(`text-embedding-3-small`), a busca vira híbrida (BM25 + vetor por RRF).

O cliente oficial (plugin OpenClaw) monta o contexto assim, em paralelo: **L1 top-k** (`atomic/search`) +
**persona L3** (`core/read`) + **navegação das cenas L2** (`scenario/ls`, caminho e resumo de cada cena). O agente do
OpenClaw ainda tem ferramentas para ler a cena inteira ou buscar no L0 cru; o nosso harness não usa ferramentas, então
o adaptador já entrega o pacote pronto.

### Isolamento: o detalhe que vaza

A API v3 exige três dimensões: `team_id`, `agent_id`, `user_id` (ausente cai no balde `default`). L0 e L1 filtram pelas
três. Mas **L2 e L3 são por time + agente e ignoram o `user_id`** (`profile-scope.ts`: "profiles intentionally ignore
userId… so one team's agent memory can accumulate across multiple users").

Consequência: o mapeamento "natural" (time = nossa empresa, user = cliente) **mistura as cenas e a persona de todos os
clientes**. Para isolar, o cliente precisa ser o `team_id`. Este é o tipo de armadilha que só aparece lendo o código.

Os endpoints antigos (`/recall`, `/seed`, `/capture`) são de um usuário só: o `/recall` nem recebe `user_id`.
Não vamos usá-los.

### Custo e controle

- Cada conversa custa pelo menos L1 + dedup + uma rodada de agente L2 (várias chamadas) + parte de um L3. É bem mais
  caro por conversa que a consolidação do AI Memory (1 chamada).
- **Não há teto de gasto nem registro de tokens** no MemoryCore (o log de geração não guarda uso).
- O LLM é chamado por Chat Completions sem streaming (`@ai-sdk/openai`, `generateText`): a resposta traz `usage`.

## 3. Como pluga no nosso harness (LangGraph)

| régua | TencentDB (API v3) |
|---|---|
| tenant (T1…T8) | **`team_id`** = tenant e `user_id` = tenant (L2/L3 só isolam por time) |
| agente (comercial, suporte) | `agent_id` = `atendimento` (único: as perguntas "entre agentes" exigem memória comum); o agente real vai no texto |
| `write_session(s)` | `/v3/conversation/add` com as mensagens da sessão, `session_id` próprio e `timestamp` = data da conversa; 1ª mensagem com o cabeçalho `[Sxx · data · agente · cliente]` |
| `flush()` | esperar o pipeline esvaziar: nenhum gasto de LLM por N minutos (medido pelo nosso proxy, abaixo) e contagens de L1/L2 estáveis |
| `recall(query, scope, k)` | `atomic/search(query, limit=k)` + `core/read` + `scenario/ls` (+ ler as cenas, se couber) → contexto |
| `usage()` | tokens contados pelo proxy de medição |

## 4. Proposta: proxy de medição + duas configurações, uma de cada vez

**Proxy de medição (peça nossa, ~80 linhas de Python sem dependências).** O MemoryCore aponta o `baseUrl` do LLM para
um contêiner nosso, no mesmo projeto Compose, que repassa para a OpenAI, soma o `usage` de cada resposta, **recusa
chamadas (HTTP 429) quando o gasto passa do teto** e responde `GET /usage` (tokens, US$, hora da última chamada).
Ganhos: teto de verdade, custo exato por rodada, sinal de "pipeline parado" para o `flush()`, e **a chave da OpenAI fica
só no proxy** (o MemoryCore recebe uma chave falsa). Serve também para qualquer ferramenta futura que fale OpenAI.

**2a · de fábrica (primeiro).** Prompts de fábrica, só BM25, mapeamento isolado (time = cliente). Mede o que um
integrador ganha sem ajustar nada, como fizemos com a 1b. Hipótese a testar: perde fatos ditos pelo agente.

**2b · ajustada (depois, se a 2a mostrar a perda).** Prompt L1 em modo template com o domínio de atendimento (extrair
também o que o agente confirmou ou prometeu, datas absolutas) e embedding `text-embedding-3-small` para busca híbrida.

## 5. Estimativa de custo (gpt-6-luna, 0,10/0,50 por 1M tokens)

Não dá para estimar bem lendo código: o L2 é um agente com ferramentas e o número de chamadas varia. Faixa de chute
por conversa: L1+dedup ~5 mil tokens; L2 ~15–30 mil; L3 diluído. **~US$ 0,002 a 0,005 por conversa → US$ 0,25 a 0,55
para as 112 conversas**, mais ~US$ 0,03 de resposta e juiz. Por isso o primeiro passo é um **smoke de 2 conversas**,
que mede o custo real por conversa antes de qualquer rodada completa.

Tetos propostos (controlados pelo proxy): smoke US$ 0,05; rodada 2a com ruído US$ 0,60; sem ruído US$ 0,10.
**Teto da Fase 2a: US$ 0,80 (R$ 4,80)**. A 2b é outra aprovação.

## 6. Plano de instalação na VPS (para aprovação; você executa)

- Imagem oficial **`docker.io/agentmemory/memory-core:1.0.4`** (publicada em 2026-11-19, mesmo dia da tag v2.0.4;
  ~250 MB). A numeração da imagem não bate com a do repositório: confiro dentro do contêiner se o modo template existe
  antes de contar com ele.
- Projeto Compose próprio **`lab02-tencentdb`** em `/opt/lab02-tencentdb`, volume próprio, nada de mexer nos outros
  stacks da máquina, nada de prune.
- Porta **`127.0.0.1:8420`** (MemoryCore) e `127.0.0.1:8429` (leitura do proxy), acesso por túnel SSH.
- Limites: MemoryCore `cpus: 1.0`, `mem_limit: 768m`; proxy `cpus: 0.25`, `mem_limit: 64m`. Ajusto depois de medir.
- `TDAI_GATEWAY_API_KEY` gerado na hora; `OPENAI_API_KEY` só no `.env` do proxy. Nada nas notas nem no repo.
- Antes: conferir RAM livre (o ai-memory segue rodando, ~800 MB).

## 7. Riscos e dúvidas em aberto

- **Fala do agente descartada** pelo prompt de fábrica (é a hipótese principal da 2a).
- **Tempo do pipeline**: L2 com atraso de 90 s e fila serial; 112 sessões podem levar bem mais que os 15 min da 1b.
- **Imagem 1.0.4 × tag v2.0.4**: confirmar que é o mesmo código.
- **BM25 quebra palavras acentuadas** (jieba): "basico" na pergunta não casa com "Básico" na memória, e os pedaços
  soltos poluem o ranking.

## 8. Implementação da 2a (aprovada em 2026-12-09)

| arquivo | o que é |
|---|---|
| `infra/tencentdb/compose.yml` | projeto `lab02-tencentdb`: MemoryCore + proxy de medição; segredos por `${...}` do `.env` |
| `infra/tencentdb/tdai-gateway.yaml` | config de fábrica (standalone), só com host, pasta de dados e LLM trocados |
| `infra/tencentdb/meter/meter.py` | proxy de medição (~200 linhas, só biblioteca padrão) |
| `infra/tencentdb/README.md` | passo a passo para a VPS |
| `src/adapters/tencentdb.py` | adaptador da régua (`make_adapter("tencentdb")`) |
| `scripts/tencentdb_smoke.py` | smoke com S01 + S06 da padaria, teto US$ 0,05 |

Detalhes conferidos no código antes de escrever (para não errar na VPS):

- **O pipeline dispara mesmo no standalone.** `/v3/conversation/add` só chama `notifyPipeline` quando os serviços
  integrados sobem (`startIntegratedServices`), e eles sobem sempre, com fila em memória no standalone. Cada fala com
  `role=user` conta como 1 rodada; com o warm-up de fábrica, a 1ª rodada de uma sessão já dispara o L1.
- **Cabeçalhos obrigatórios:** `Authorization: Bearer` (mesmo sem chave configurada) e `x-tdai-service-id` (no
  standalone, `default`). Na v3, `team_id`, `agent_id` e `user_id` são obrigatórios (422 se faltar); `session_id` não.
- **`timestamp` e `recorded_at`** precisam ser ISO com fuso (`2026-02-03T12:00:00Z`). Mandamos a data da conversa nos
  dois, para o L1 calcular datas absolutas e o L2 ordenar pela data da conversa, não pela hora da gravação.
- **Modelo de raciocínio por Chat Completions:** o MemoryCore usa `@ai-sdk/openai` em modo "compatible" e manda
  `max_tokens`, que modelos de raciocínio recusam. O proxy troca por `max_completion_tokens` e põe
  `reasoning_effort=low` (o mesmo da 1b). Sem isso, toda extração falharia com 400.
- **Heap do Node:** a imagem fixa 1.536 MB de heap; com limite de contêiner menor, o Node seria morto antes de liberar
  memória. O compose baixa para 640 MB e o limite fica em 1 GB (a proposta dizia 768 MB; a imagem roda TypeScript
  direto com `tsx`, que pesa na partida).
- **`flush()`** não tem como perguntar à fila se acabou: espera o proxy ficar 180 s sem chamadas (o L2 tem 90 s de
  atraso de fábrica).
- **Recall:** L1 top-k + persona + navegação das cenas (como o plugin oficial). `TDAI_RECALL=full` também lê o texto
  das cenas, e `TDAI_REUSE_RUN` reaproveita a memória já extraída (como o 1b'), sem gastar LLM de novo.

Testado localmente: o proxy contra uma OpenAI falsa (conta tokens com cache, calcula US$ certo, troca `max_tokens`,
recusa com 429 ao passar do teto, 401 com chave errada, teto ajustável) e o adaptador montando as mensagens do
cenário. Falta o teste real na VPS (smoke).
- **Projeto grande e novo** (~1.300 arquivos, CHANGELOG com mudanças semanais, docs técnicos em chinês): fixar versão.

## 9. Proposta da 2b · ajustada para atendimento (2026-12-09, aprovada e rodada: ver relatório)

O que a 2a e a 2a' mostraram (achados 71, 80, 83, 88 e 89): a perda principal é a **fala do atendente
descartada no L1**, e ela se propaga para cenas e persona; depois vem a **busca por palavra quebrada pelo jieba** e a
**persona congelada**. A 2b ataca as três, de uma vez, como a 1b' fez na Fase 1 (configuração "o melhor que um
integrador consegue sem mexer no código").

| alavanca | como | arquivo |
|---|---|---|
| 1. prompt L1 de atendimento | modo template da v2.0.4 (`/v3/memory-prompt/create` + `set`), aplicado por cliente da rodada; diz que `assistant` é atendente humano e que o que ele confirma é fato do cliente; data absoluta; valor novo e anterior | `infra/tencentdb/prompts/l1-atendimento.md` (1.895 de 4.000 caracteres; passou nas regras de validação do código) |
| 2. busca híbrida | `embedding.provider: openai`, `text-embedding-3-small`, pelo proxy (BM25 + vetor, RRF) | `infra/tencentdb/tdai-gateway.2b.yaml` |
| 3. persona viva | `persona.triggerEveryN: 50 → 5` | idem |

Instalação: `compose.2b.yml` (complemento) troca só o MemoryCore: outro yaml e outra pasta de dados no mesmo volume
(`/data/tdai-memory/2b`), então a memória da 2a fica intacta. Voltar à 2a = `docker compose -f compose.yml up -d`.

**Risco principal, achado no código:** no modo template, o sistema acrescenta "restrições fixas" antes do nosso texto,
e uma delas é **"não extrair o comportamento ou a saída do próprio assistente de IA"** (`renderL1TemplateSlot`). Não dá
para remover sem mexer no código. O nosso template argumenta que o `assistant` é um atendente humano, não a IA; se o
modelo obedecer à regra fixa mesmo assim, o smoke mostra (procura NMB-7Q41, 5% e TP-20 nos fatos). Plano B, só com
nova aprovação: o adaptador manda a conversa inteira como uma mensagem `user` ("Cliente: … / Atendente: …").

Custo estimado (gpt-6-luna 0,10/0,01/0,50; embedding 0,02 por 1M):
- extração: ~US$ 0,09 da 2a + ~10% pelo prompt maior + persona refeita ~4× por cliente (~US$ 0,02) ≈ **US$ 0,12**
- embedding: ~1.000 textos curtos ≈ **< US$ 0,001**
- resposta e juiz: com e sem ruído ≈ US$ 0,05; 2b' (cenas inteiras, mesma memória) ≈ US$ 0,05
- **total ≈ US$ 0,23; teto proposto US$ 0,40 (R$ 2,40)**, com smoke de 2 conversas (teto US$ 0,05) antes.

Comandos (após aprovação): enviar `compose.2b.yml`, `tdai-gateway.2b.yaml` e `prompts/`; `up -d` com os dois arquivos;
smoke com `TDAI_L1_TEMPLATE=infra/tencentdb/prompts/l1-atendimento.md TDAI_RUN_TAG=smoke2b`; depois `run_bench.py`.

---

# Fase 2 · Relatório: TencentDB Agent Memory (MemoryCore v2.0.4) na régua v1 (2026-12-09)

## Resumo

- **De fábrica (2a), o TencentDB ficou bem abaixo do AI Memory**: 0,778 com ruído contra 0,950 da 1a, e abaixo até da
  consolidação do AI Memory (1b, 0,867). Zero vazamento entre os 8 clientes.
- **A causa principal está na extração (L1), não na busca**: o prompt de fábrica é de assistente pessoal e descarta o
  que o `assistant` fala. Em atendimento, quem confirma contrato, plano, desconto e compatibilidade é o atendente;
  esses fatos nunca entravam na memória, e cenas e persona herdavam o buraco.
- **Ajustada para atendimento (2b), subiu para 0,878** com ruído (+0,10), usando só recursos oficiais: prompt L1 próprio
  (modo template), embedding e persona mais frequente. Empatou com a 1b do AI Memory e ainda ficou 0,07 abaixo da 1a.
- **O que sobra é o limite de toda memória por extração**: fato dito de passagem (quem é o contato, quem fechou) não
  vira memória, e o ruído pode virar fato ("Sandro, mecânico" virou o contato da oficina).
- Custo da ferramenta: ~US$ 0,09 a 0,10 de LLM por 112 conversas, igual à 1b; gravação assíncrona (1–3 s por conversa,
  mais ~5 min de pipeline até a memória ficar pronta).
- **Para atendimento com histórico pequeno por cliente, a 1a do AI Memory (conversa crua + busca) continua melhor.** O
  TencentDB faz sentido quando o histórico é grande demais para buscar cru e se quer um perfil pronto do cliente
  (persona e cenas), com prompt de domínio obrigatório.

## O que rodamos

| config | extração (L1) | busca no recall | outros |
|---|---|---|---|
| **2a** | prompt de fábrica (chinês, assistente pessoal) | `atomic/search` k=8 (BM25 jieba) + persona + índice das cenas | persona a cada 50 memórias, sem embedding |
| 2a' | a mesma memória da 2a (reuso) | fatos + persona + **cenas inteiras** | — |
| **2b** | **template de atendimento** (`/v3/memory-prompt`, por cliente) | k=8 híbrida (BM25 + `text-embedding-3-small`, RRF) + persona + índice | persona a cada 5 |
| 2b' | a mesma memória da 2b (reuso) | fatos + persona + cenas inteiras | — |

Instalação: Compose próprio (`lab02-tencentdb`), MemoryCore 1 GB / 1 CPU, porta em `127.0.0.1`, e um **proxy de medição
nosso** entre o MemoryCore e a OpenAI (conta tokens, calcula US$, corta em HTTP 429 no teto e adapta parâmetros que o
gpt-6-luna recusa). O MemoryCore não tem teto de gasto próprio.

Régua v1 congelada (hash `f4efc40ec7e6661a`), a mesma da Fase 1: 30 perguntas × 3 repetições, 8 clientes,
12 conversas roteirizadas + 100 de ruído, mesmo modelo de resposta e mesmo juiz.

## Resultados

**Com ruído:**

| sistema | acerto | 100% certas | recall do fato | vazamento | contexto (car.) | recall p50 | custo resposta+juiz | custo ferramenta |
|---|---|---|---|---|---|---|---|---|
| B0 (sem memória) | 0,167 | 0,167 | 0 | 0 | 0 | — | US$ 0,034 | 0 |
| 2a | 0,778 | 0,744 | 0,83 | **0** | 4.356 | 1,17 s | US$ 0,031 | US$ 0,087 |
| 2a' cenas inteiras | 0,806 | 0,767 | 0,83 | 0 | 7.584 | 1,62 s | US$ 0,035 | (reuso) |
| **2b** | **0,878** | **0,867** | 0,81 | 0 | 4.825 | 1,43 s | US$ 0,026 | ~US$ 0,10 |
| 2b' cenas inteiras | 0,878 | 0,844 | 0,92 | 0 | 8.427 | 1,88 s | US$ 0,030 | (reuso) |
| *ref.: AI Memory 1a* | *0,950* | *0,922* | *0,98* | *0* | *4.876* | *3,75 s* | *US$ 0,021* | *0* |
| *ref.: AI Memory 1b* | *0,867* | *0,844* | *0,80* | *0* | *4.256* | *2,59 s* | *US$ 0,026* | *US$ 0,10* |
| B1 (histórico completo) | 0,961 | 0,944 | 1,0 | 0 | 12.962 | — | US$ 0,025 | 0 |

**Sem ruído:** 2a 0,883 · 2a' 0,833 · 2b 0,844 · 2b' 0,872 (AI Memory 1a 1,0 · B1 1,0).

Variação: diferenças até ~0,03 não são conclusivas (o juiz errou notas na 2a e na 2a', achado 90; e duas extrações
das mesmas conversas dão memórias diferentes, achado 105). O salto 2a → 2b (+0,10 com ruído) é maior que isso e tem
causa rastreada pergunta a pergunta. "Sem ruído" piorar na 2b (0,883 → 0,844) cai dentro da variação.

Latência: recall p50 1,2–1,9 s (via túnel SSH, como na Fase 1); gravação p50 1,3 s (2a) a 2,7 s (2b, com embedding),
mas a memória só fica pronta depois do pipeline assíncrono (~5 min ocioso até L1 → L2 → L3).

## Por que a 2a perdeu

1. **A fala do atendente é descartada no L1.** O prompt de fábrica manda não extrair "o comportamento ou a saída do
   assistente de IA". Em atendimento, o `assistant` é o atendente: contrato NMB-7Q41, plano Básico, desconto de 5%,
   TP-20 compatível só existiam na fala dele e nunca viraram fato (achado 71).
2. **Sem a confirmação, o pedido vira dúvida.** "A cliente pediu o upgrade" fica registrado como pendente ("não
   confirmado"), e o modelo de resposta hesita (achado 83b).
3. **Cada camada herda o buraco.** Cenas (L2) e persona (L3) são escritas a partir dos fatos do L1, não da conversa:
   por isso dar a cena inteira (2a') resolveu as perguntas que a busca perdia (entre agentes 0,58 → 0,92) e, ao mesmo
   tempo, trouxe as seções "a confirmar" que fizeram o modelo hesitar onde antes acertava (achados 88–89).
4. **A busca por palavra quebra em português.** O BM25 usa o segmentador chinês jieba, que parte palavras acentuadas
   ("Básico" → "B á sico"); "horário para ligar" não encontra "depois das 14h" (achado 65).
5. **A persona congela.** Com o gatilho de fábrica (a cada 50 memórias), a persona de um cliente com ~30 fatos foi
   escrita uma vez, na primeira conversa, e ficou com o contato e o canal antigos (achado 80).

## O que a 2b corrigiu e o que sobrou

- **O template venceu a regra fixa** (achados 92, 95): o modo template mantém a restrição "não extrair a saída do
  assistente de IA" antes do nosso texto; dizer que o `assistant` é um atendente humano bastou para o modelo extrair
  o que ele confirma. O mesmo par de conversas passou de 7 para 11 fatos, todos começando pelo nome da empresa e com
  data absoluta.
- **Fatos atualizados e entre agentes: 100%** nas duas variantes; a terceira loja, o relatório lento e o "ligar depois
  das 14h" passaram a acertar.
- **Índice ou cena inteira deixou de importar** (achado 100): com os fatos certos, a cena inteira custa ~1,75× o
  contexto por um ganho dentro da variação.
- **O que ainda erra** (achado 105): 3 de 5 erros são fatos ditos de passagem que o L1 não guardou (Rogério se
  apresentando no meio de uma conversa comercial; "fechei com vocês semana passada"); 1 é rótulo (nenhum fato diz
  "onboarding"); 1 é busca (pergunta-resumo com k=8). E o ruído contaminou: um mecânico que pediu acesso numa conversa
  avulsa virou "o contato" da oficina.

## O que funcionou bem

- **Isolamento**: zero vazamento em todas as rodadas, com `team_id` = cliente. Atenção: L2 e L3 isolam por
  time + agente e ignoram `user_id` (achado 62); usar `user_id` como cliente vazaria cenas e persona.
- **Personalização sem mexer no código**: prompt por time/agente via API, sem reiniciar (achado 93); embedding e
  gatilhos no yaml.
- **Persona e cenas legíveis**: o perfil do cliente em markdown é um produto em si (resumo de conta para o atendente),
  coisa que o AI Memory 1a não entrega.
- **Custo previsível**: ~US$ 0,001 por conversa com o template; embedding desprezível (US$ 0,00002 por 33 textos).

## Como plugar num agente LangGraph de cliente

Mesmo grafo da Fase 1 (`recall` antes de responder, `write_session` depois); muda só o adaptador
(`src/adapters/tencentdb.py`).

**Receita (2b):**

1. MemoryCore `agentmemory/memory-core` com versão fixa, modo standalone (SQLite), porta em `127.0.0.1`, chave do
   gateway. Coloque um **proxy próprio** entre ele e o provedor de LLM: é o único jeito de ter teto de gasto,
   contagem por chamada e correção de parâmetros.
2. `team_id` = cliente (tenant), tirado do login pela aplicação; `agent_id` = o tipo de agente (aqui, um só,
   `atendimento`, para comercial e suporte compartilharem a memória); `user_id` = o mesmo cliente.
3. **Antes de gravar, aplique um prompt L1 de domínio** (`/v3/memory-prompt/create` com `mode: "template"` e
   `/v3/memory-prompt/set` por time): diga quem é o `assistant`, que o que ele confirma é fato, datas absolutas,
   valor novo e anterior. O texto vai em `infra/tencentdb/prompts/l1-atendimento.md` (1,9 mil de 4 mil caracteres).
4. Ao fim da conversa: `/v3/conversation/add` com as mensagens e timestamps reais (o L1 calcula datas por elas) e um
   cabeçalho com data, agente e cliente na primeira mensagem.
5. Antes de responder: `/v3/atomic/search` (k=8) + `/v3/core/read` (persona) + `/v3/scenario/ls` (índice das cenas).
   Ligue o embedding no yaml: a busca só por palavra usa jieba.
6. Ajuste `persona.triggerEveryN` para a escala do seu cliente (5 aqui; o padrão 50 congela o perfil de quem tem
   poucas conversas).
7. Monitore o pipeline: falha no L2 não tem nova tentativa e `/health` continua "ok" (achado 76). A memória só está
   pronta minutos depois da conversa; para a próxima conversa logo em seguida, mande também as últimas mensagens cruas.

## Limites deste teste

- Os três ajustes da 2b entraram juntos: não dá para separar o efeito do embedding do efeito do prompt (achado 102).
- Um único texto de template, escrito por nós; outro texto pode guardar mais fatos de passagem.
- Cenário pequeno por cliente: não testa o caso em que extração e persona deveriam brilhar (anos de histórico).
- Extração não determinística: as memórias com e sem ruído são duas extrações diferentes, então "com" contra "sem"
  mistura o efeito do ruído com a variação do LLM.
- 30 perguntas: bom para achar mecanismos, fraco para separar sistemas a menos de ~0,03.

## Gasto da Fase 2

Fase 2a e 2a' ~US$ 0,20 (extração US$ 0,10 + resposta e juiz), de um teto de US$ 0,80. Fase 2b ~US$ 0,21 (extração
US$ 0,12 + resposta e juiz US$ 0,09), de um teto de US$ 0,40. Total ~US$ 0,41 (R$ 2,47).

Achados detalhados, numerados para o artigo: `docs/achados.md`, achados 61–105.
