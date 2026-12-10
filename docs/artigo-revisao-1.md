# Revisão 1 do artigo do LAB02 · devolutiva (2026-12-10)

Ciclo de revisão: **rascunho v1** (`docs/artigo-rascunho.md`) → **auditoria por outro modelo** (pedido de revisão
técnica e editorial, 8 blocos) → **conferência de cada item nos dados, logs e código** (esta devolutiva) → **artigo v2**
(`docs/artigo-v2.md`). O próximo ciclo começa por aqui: o autor responde a seção 2 e um novo revisor audita a v2.

Formato pedido pelo revisor: (1) auditoria das inconsistências, (2) perguntas que dependem do autor, (3) artigo
revisado em `.md`, (4) changelog.

Fontes conferidas: `results/*/*.summary.json` e `.jsonl` (28 arquivos), `results/comparativo_v1.json`,
`scripts/run_bench.py`, `scripts/compare.py`, `src/llm.py`, `src/graph.py`, `src/scoring.py`, `.env.example`,
`docs/achados.md` (achados 1–134), relatórios das Fases 0–4.

---

## 1. Auditoria das inconsistências

### 1.1 AI Memory: 0,950 ou 0,961? · **confirmada como problema de apresentação** (os números estão certos)

São três rodadas diferentes, todas sem LLM, com ruído, 30 perguntas × 3:

| rodada | configuração da busca | acerto | perguntas com erro |
|---|---|---|---|
| `ai_memory/20261205-004048` | **1a: FTS + vetor `multilingual-e5-small`** (a configuração principal) | **0,950** | Q02, Q15, Q16 |
| `ai_memory/20261205-013133` | FTS + vetor `all-MiniLM-L6-v2` (padrão de fábrica, só inglês) | 0,950 | Q02, Q15, Q16, Q25 |
| `ai_memory/20261205-014647` | só FTS (vetor desligado) | 0,961 | Q16, Q17 |

- A tabela final usa a 1a (0,950), que é a configuração escolhida antes da ablação. Está correto, mas o rascunho citava
  o 0,961 da ablação sem dizer que era outra configuração.
- "Retirar o vetor melhorou": não há melhora demonstrada. 0,961 contra 0,950 é 1 resposta em 90 de diferença, e as
  duas erram perguntas diferentes: com vetor, a fusão RRF puxou conversas de rotina parecidas e perdeu a conversa
  certa em Q02 e Q15; só com texto, perdeu a S06 em Q17 ("o que mudou desde o onboarding?"), porque a S06 fala
  "upgrade" e "terceira loja", não "mudou" (achado 31). Pergunta e conversa estão no mesmo idioma, então o FTS funciona
  bem aqui; no LAB01 (pergunta PT, documento EN) era o contrário (achado 30).
- **Correção:** a v2 nomeia as três configurações, diz qual entra no placar e por quê, e trata 0,950 × 0,961 como empate.

### 1.2 Custo das consultas do QMD (US$ 0,00014 × US$ 0,004) · **confirmada como falta de unidade**

- US$ 0,0043454 = custo da reescrita das **30 perguntas** numa rodada (`qmd/20261210-164721`, 6.609 tokens de entrada
  e 7.369 de saída). As repetições 2 e 3 reaproveitam a reescrita (cache por pergunta no adaptador).
- US$ 0,0043 ÷ 30 = **US$ 0,00014 por pergunta**.
- A rodada sem ruído (`-170121-semruido`) custou US$ 0 de reescrita: leu as 30 reescritas do cache em disco.
- **Correção:** a v2 escreve sempre "por pergunta" ou "por rodada de 30 perguntas".

### 1.3 Custo total ~US$ 0,90 · **confirmado, com composição**

| parcela | US$ | fonte |
|---|---|---|
| Resposta + juiz, 28 arquivos de resultado | 0,548 | soma de `cost.harness` nos `summary.json` |
| LLM da própria ferramenta nas rodadas gravadas (extração, consolidação, reescrita, embedding) | 0,233 | soma de `cost.tool` |
| **Subtotal medido em arquivo** | **0,781** | |
| Fora dos arquivos: smokes de instalação, extração da 1ª tentativa da 2b (parou na estimativa depois de gravar, ~US$ 0,10), rodada perdida da 3b (~US$ 0,02, estimado) | ~0,12 | relatórios das fases |
| **Total** | **~0,90 (~R$ 5,40)** | Fase 0 ~0,10 + Fase 1 ~0,27 + Fase 2 ~0,41 + Fase 3 ~0,13 |

- Inclui: extração de memórias, consolidação, reescrita de consultas, embeddings da OpenAI (2b), respostas, juiz,
  smokes e rodadas perdidas.
- Não inclui: VPS (custo fixo, já existente), tempo de CPU dos modelos locais.
- Limite: os ~US$ 0,12 fora dos arquivos vêm dos relatórios de fase; a parte da rodada perdida é estimativa.

### 1.4 Organização das rodadas · **confirmada como falta de explicação**

- **Rodada** = uma execução do `run_bench.py` para uma configuração: grava as conversas (ou reaproveita uma memória
  já gravada), faz 30 perguntas × 3 repetições = 90 respostas, pontua e grava `jsonl` + `summary.json`.
- Os 28 arquivos são: **24 rodadas na régua v1 congelada** (14 configurações com ruído + 10 também sem ruído) e 4 da
  Fase 0 antes do congelamento (2 rodadas de B0/B1 e 2 **repontuações** das mesmas respostas com a régua corrigida,
  `-rescore`, que não fazem perguntas novas).
- 14 configurações com ruído: B0, B1, 1a (e5), 1a MiniLM, 1a só FTS, 1b, 1b', 2a, 2a', 2b, 2b', 3a, 3a', 3b.
- Todas usam as mesmas 30 perguntas, o mesmo cenário e o mesmo hash de régua (`f4efc40ec7e6661a`).
- Rodadas interrompidas (2b e 3b): não geraram arquivo; foram refeitas do zero; não entram em nenhuma tabela. Na 2b a
  memória gravada foi reaproveitada (`TDAI_REUSE_RUN`); na 3b, o índice e as reescritas.
- **Número da tabela** = média da nota (0 a 2) das 90 respostas dividida por 2, o que é igual à média das 3
  repetições. "100% certas" = fração das 90 com nota 2.
- O juiz roda no modo `ambiguous`: só é chamado quando as regras determinísticas não decidem (abstenção em pergunta
  respondível, fato não encontrado por palavra-chave etc.).

### 1.5 Bootstrap e múltiplas comparações · **confirmada; muda a conclusão estatística**

1. Comparações: **11 pares** (lista em `scripts/compare.py`, `PAIRS`), escolhidos antes de olhar o resultado do
   bootstrap, mas depois de ver o placar.
2. Correção para múltiplas comparações: **não foi aplicada** no rascunho.
3. Agregação: sim, as 3 repetições viram a média por pergunta antes do bootstrap.
4. Pareamento: sim, as mesmas 30 perguntas para os dois sistemas em cada sorteio (semente 2026, 10.000 sorteios).
5. **Com Bonferroni (11 comparações, IC de 99,55%), nenhuma diferença se sustenta.** O par 3a' − 2b (+0,111) tem
   p ≈ 0,027 pelo bootstrap e IC corrigido [0,000; +0,283], que encosta no zero.
- **Correção:** a v2 diz que nenhuma diferença entre sistemas é estatisticamente sólida com correção, e que a
  conclusão principal se apoia na consistência do padrão (mesmo sinal e mesma causa rastreada em todos os pares
  conversa crua × extração), não num teste isolado. Não reforça nem enfraquece além disso.

### 1.6 "~120 perguntas" · **confirmada como estimativa grosseira, não cálculo de poder**

- Fórmula usada: n ≈ ((1,96 + 0,84) × dp / diferença)², aproximação normal para teste pareado, α = 5% bilateral,
  poder de 80%, com o desvio-padrão das diferenças por pergunta observado nas 30 perguntas (3a' − 1a: diferença 0,039,
  dp 0,150 → ~116).
- Limites: as diferenças são discretas e quase todas zero (os dois sistemas diferem em 2 das 30 perguntas), o que
  viola a aproximação normal; e o dp vem da própria amostra pequena.
- **Correção:** a v2 diz "conta de ordem de grandeza", com a fórmula numa nota.

### 1.7 Isolamento · **confirmada a necessidade de separar o testado do lido no código**

| ferramenta | mecanismo nativo | o que nosso código fez | o que foi testado | sem/errado identificador |
|---|---|---|---|---|
| AI Memory | escopo `workspace` + `project`; doc diz que escopo ausente falha fechado | `project` = cliente em toda gravação e busca | canários nas 90 respostas de cada rodada + 5 perguntas-isca; smoke | **não testado** por nós (falha fechada é leitura de doc/código) |
| TencentDB | `team_id`/`agent_id`/`user_id`; L0/L1 filtram pelos três, **L2/L3 ignoram `user_id`** (`profile-scope.ts`) | `team_id` = cliente (para não depender de `user_id`) | canários + iscas | **não testado**; o problema do `user_id` é leitura de código |
| QMD | coleção; **sem coleção busca em todas**; `collection` no singular é ignorado no HTTP; sem autenticação | serviço `qmd-api`: cliente validado por regex, coleção `c-<cliente>`, conferência de que todo resultado é da coleção (senão HTTP 500) | canários + iscas; smoke: cliente vazio → HTTP 400, cliente T2 só recebe T2 | cliente vazio testado (bloqueado pelo nosso serviço); falha aberta do QMD é leitura de código |

- O que o "zero vazamento" mede: nenhum código-canário de outro cliente apareceu no contexto recuperado nem na resposta,
  em 90 respostas por rodada, com o identificador **correto** sempre informado.
- O que **não** mede: identificador ausente, errado ou forjado; ataque deliberado; concorrência. Zero vazamento no
  benchmark não é auditoria de segurança.
- **Correção:** a v2 traz essa tabela resumida e a recomendação: isolamento obrigatório no backend, cliente vindo da
  autenticação, validação, e conferência dos itens recuperados.

### 1.8 Modelo `gpt-6-luna` · **verificado**

- É o identificador enviado à API da OpenAI (Responses API, `responses.create(model=...)`), lido de `LLM_MODEL` e
  `JUDGE_MODEL` no `.env`. O campo `model` devolvido pela API em cada resposta gravada também é `gpt-6-luna` (exemplo:
  `answer_usage` em `qmd/20261209-233856.jsonl`). Não é alias nosso.
- Provedor: OpenAI. Resposta e juiz: o mesmo modelo (`answer_model` = `judge_model` em todos os `summary.json`).
- Parâmetros: temperatura não definida (padrão da API); esforço de raciocínio não definido (padrão do modelo);
  `max_output_tokens` = 1.200. As respostas gravadas mostram 0 tokens de raciocínio.
- Preço usado: US$ 0,10 / 0,50 / 0,01 por 1M tokens (entrada / saída / entrada em cache), do `.env`, conferido no dia.
- As ferramentas que chamam LLM por conta própria (AI Memory 1b, TencentDB, reescrita da 3b) também usaram o
  `gpt-6-luna`; a 2b usou ainda `text-embedding-3-small`.

### 1.9 Conclusões técnicas · **ajustes de escopo, sem mudar resultado**

- **Cru × extração:** a v2 amarra a conclusão às condições do teste: ~14 conversas por cliente (112 conversas, 8
  clientes, dos quais 3 com roteiro), k = 8 itens, conversas curtas, perguntas de detalhe, B1 como teto prático.
- **QMD não é memória:** a v2 diz desde a introdução que o resultado "QMD" é de uma arquitetura nossa (serviço de
  gravação, coleção por cliente, reindexação) construída sobre o buscador, e que não é comparável em funcionalidade ao
  AI Memory e ao TencentDB.
- **Produção:** a v2 separa "demonstrado", "interpretação" e "recomendação" e acrescenta volume, RAM, latência, custo,
  segurança e operação.

### 1.10 Reprodutibilidade · **inventário**

| item | está no repositório local? |
|---|---|
| Compose e Dockerfile de cada ferramenta (`infra/ai-memory`, `infra/tencentdb`, `infra/qmd`) | sim |
| Configurações (yaml do TencentDB, overrides 1b/2b, `.env.example`) | sim (sem segredos) |
| Versões fixas (ai-memory 3.7.2, MemoryCore v2.0.4 / imagem 1.0.4, `@tobilu/qmd@2.9.0`, `requirements.txt`) | sim; **falta lockfile do Python** (o LAB01 tinha `requirements.lock`) |
| Prompt de extração da 2b (`infra/tencentdb/prompts/l1-atendimento.md`) e instruções de consolidação da 1b (`src/adapters/ai_memory_llm.py`) | sim |
| Prompt de resposta (`src/graph.py`) e do juiz (`src/scoring.py`) | sim |
| Cenário, ruído, perguntas e gabarito (`data/scenario/v1`, `scripts/gen_noise.py`) | sim |
| Resultados brutos (`results/`) e comparativo (`scripts/compare.py`) | sim |
| Cálculo de custo (`src/llm.py`, `UsageMeter`; proxy de medição do TencentDB) | sim |
| README com instruções de reprodução | **pendente** |
| Repositório público | **pendente** (só com OK do autor) |

---

## 2. Perguntas que dependem do autor

1. **Repositório público:** nome e URL (a v2 mantém o placeholder).
2. **Revisor:** citar no artigo qual modelo fez a auditoria, ou só "outro modelo de IA"?
3. **Estatística principal:** concorda em apresentar o resultado corrigido (nenhuma diferença sólida) como o principal,
   com o sem correção em nota?
4. **RAM do TencentDB:** não foi medida durante as rodadas. Medir agora (`docker stats`, ocioso) ou deixar como
   "não medido"? A v2 deixa "não medido".
5. **Título:** a v2 mantém o título. O revisor perguntou se ele representa o experimento; minha leitura é que sim
   (a tese é cru × resumo), com o subtítulo deixando claro que são três arquiteturas.
6. **Assinatura e data de publicação** para a página e o LinkedIn.

## 3. Artigo revisado

`docs/artigo-v2.md` (versão completa em Markdown).

## 4. Changelog v1 → v2

| mudança | por quê |
|---|---|
| AI Memory: as três configurações nomeadas; 0,950 (FTS + e5) no placar; 0,961 (só FTS) como ablação; empate | 1.1 |
| Custo da reescrita sempre com unidade (US$ 0,00014 por pergunta; US$ 0,0043 por rodada de 30) | 1.2 |
| Tabela de composição do custo total | 1.3 |
| Metodologia explica rodada, repetição, média, modo do juiz, rodadas interrompidas, 24 rodadas v1 | 1.4 |
| Estatística: 11 comparações; com Bonferroni nenhuma diferença se sustenta; "Em 30 segundos" e destaque atualizados | 1.5 |
| "~120 perguntas" vira conta de ordem de grandeza, com a fórmula | 1.6 |
| Tabela de isolamento: nativo × nosso × testado; "zero vazamento ≠ auditoria de segurança" | 1.7 |
| Modelo: identificador real da API, mesmo modelo para resposta e juiz, parâmetros | 1.8 |
| Conclusão amarrada às condições do teste; QMD apresentado como arquitetura sobre um buscador | 1.9 |
| Produção dividida em demonstrado / interpretação / recomendação, com volume, RAM, latência, custo, segurança, operação | 5.4 do pedido |
| Nova seção "Como este artigo foi revisado" (ciclo rascunho → auditoria → conferência → nova versão) | pedido do autor |
| Seção de reprodutibilidade lista o que já existe e o que está pendente | 1.10 |
| Termos explicados na 1ª ocorrência (RRF, FTS, BM25, embedding, rerank, bootstrap, canário) | 7 do pedido |

---

## 5. Respostas do autor (2026-12-10) e o que mudou na v2

| pergunta | resposta | efeito na v2 |
|---|---|---|
| 1. Repositório | mesmo padrão do LAB01 | links para `github.com/wagnerfjr/lab-agent-memory-aimemory-tencentdb-qmd`; README, LICENSE MIT, `requirements.lock`, lista branca, GitHub Pages |
| 2. Revisor | ChatGPT | seção "Como este artigo foi revisado" nomeia o ChatGPT |
| 3. Estatística corrigida como principal | sim | mantido |
| 4. RAM do TencentDB | medir agora | medida em 10/12/2026 (memória anônima do contêiner): AI Memory ~0,85 GB; TencentDB ~0,6 GB parado e durante 180 buscas seguidas (sem variação), mais o proxy (0,02 GB); QMD ~0,5 GB ocioso e ~2,3 GB com os modelos carregados. O pico do TencentDB na extração continua sem medida (o contêiner reiniciou depois das rodadas; medir de novo custaria ~US$ 0,10 de extração). |
| 5. Título | manter, com o selo "LAB02 · Memória para agentes de IA" | mantido |
| 6. Assinatura e data | só a data de publicação | 10 dez 2026, sem assinatura |

Correção encontrada na preparação do repositório: o `.env.example` local tinha a chave do gateway do TencentDB e a
chave do proxy de medição preenchidas (copiadas do `.env`). Foram apagadas antes de qualquer commit; nada foi publicado
com elas.
