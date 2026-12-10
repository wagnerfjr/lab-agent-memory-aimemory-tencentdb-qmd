# LAB02 — Memória para agentes de IA: AI Memory vs TencentDB Agent Memory vs QMD

Laboratório reproduzível que compara três arquiteturas de memória para **agentes de atendimento em português**, com
vários clientes (multi-tenant) e vários agentes (comercial e suporte) compartilhando a memória:

| sistema | arquitetura | o que guarda | LLM para gravar? |
|---|---|---|---|
| [AI Memory](https://github.com/akitaonrails/ai-memory) 3.7.2 | wiki markdown em git, feita para agentes de código | páginas por conversa; opcionalmente consolidadas por LLM | não (opcional) |
| [TencentDB Agent Memory](https://github.com/TencentCloud/tencentdb-agent-memory) v2.0.4 | memória em camadas: fatos → cenas → perfil | fatos extraídos por LLM | sim |
| [QMD](https://github.com/tobi/qmd) 2.9.0 + serviço nosso | buscador local de markdown (não é memória); o serviço `infra/qmd/qmd-api.mjs` grava, isola e reindexa | a conversa crua | não (modelos locais em CPU) |

O cenário, as perguntas, o grafo LangGraph, o modelo de resposta, o juiz (`gpt-6-luna`) e o limite de recuperação (k = 8)
foram mantidos constantes. As configurações específicas de gravação e busca variam conforme a arquitetura.

📝 **Artigo:** [wagnerfjr.github.io/lab-agent-memory-aimemory-tencentdb-qmd](https://wagnerfjr.github.io/lab-agent-memory-aimemory-tencentdb-qmd/)
(gerado de `docs/artigo-v2.md` e `results/comparativo_v1.json` por `scripts/build_site.py`).

## Resultados (régua v1, hash `f4efc40ec7e6661a`)

112 conversas fictícias (12 roteirizadas + 100 de ruído), 8 clientes, 30 perguntas × 3 repetições por rodada.

| sistema | o que guarda | acerto com ruído | sem ruído | contexto (car.) | custo de LLM/API da ferramenta* |
|---|---|---|---|---|---|
| QMD só vetor | conversa crua | **0,989** | 0,989 | 5.075 | 0 |
| QMD de fábrica (expansão + híbrida + rerank) | conversa crua | 0,978 | 1,0 | 5.113 | 0 |
| QMD + consultas escritas pelo LLM | conversa crua | 0,967 | 0,989 | 5.354 | US$ 0,00014 por pergunta |
| *B1 histórico completo* | *tudo no prompt* | *0,961* | *1,0* | *12.448* | *0* |
| AI Memory sem LLM generativo | conversa crua | 0,950 | 1,0 | 4.877 | 0 |
| AI Memory consolidada + busca filtrada | extrato + conversas | 0,911 | 0,961 | 5.360 | ~US$ 0,10 / 112 conversas |
| TencentDB ajustado (prompt de atendimento + embedding) | extrato | 0,878 | 0,844 | 5.213 | ~US$ 0,10 / 112 conversas |
| TencentDB ajustado + cenas inteiras (mesma memória) | extrato | 0,878 | 0,872 | 7.706 | sem custo novo |
| AI Memory consolidada | extrato | 0,867 | 0,972 | 4.409 | ~US$ 0,10 / 112 conversas |
| TencentDB de fábrica | extrato | 0,778 | 0,883 | 4.313 | ~US$ 0,09 / 112 conversas |
| *B0 sem memória* | — | *0,167* | — | *28* | *0* |

\* Só API paga; zero não é "sem modelo": QMD e AI Memory sem LLM generativo rodam modelos locais (custo de máquina).

Zero vazamento entre clientes em todas as rodadas (com o identificador correto; não é auditoria de segurança).
Tabela completa, categorias e bootstrap: [`results/comparativo_v1.md`](results/comparativo_v1.md).

**O que se observou:** guardar a conversa crua e buscar ficou junto do histórico completo; extrair fatos com LLM
ficou abaixo nas médias, com a mesma causa rastreada (fato dito de passagem descartado). Com 30 perguntas e
correção de Bonferroni para 11 comparações, **nenhuma diferença isolada entre dois sistemas é estatisticamente
sólida** (bootstrap pareado por pergunta, 10.000 sorteios; análise exploratória, com os pares definidos depois do placar). Vale para o cenário testado: ~14 conversas por cliente.

## Estrutura

```text
src/graph.py                 agente da régua: LangGraph recall -> answer, igual para todos
src/adapters/                um adaptador por sistema (reset, write_session, flush, recall, usage) + linhas de base
src/scoring.py               regras determinísticas + juiz só nos casos ambíguos
src/llm.py                   cliente OpenAI com medidor de tokens/US$ e teto de gasto
src/dataset.py               cenário, sessões, perguntas, escopo (cliente, agente)
data/scenario/v1/            empresa, fatos, 12 conversas roteirizadas, 100 de ruído (fictícias)
data/evaluation/             30 perguntas e gabarito
scripts/run_bench.py         uma rodada: grava, estima custo, pergunta 30 × 3, pontua
scripts/compare.py           comparativo consolidado e bootstrap (sem API)
scripts/build_site.py        página do GitHub Pages
scripts/gen_noise.py         gerador do ruído (semente 2026)
infra/ai-memory|tencentdb|qmd   Compose, configurações, prompt de extração (2b), proxy de medição, serviço do QMD
examples/agente_memoria_langgraph.py   exemplo mínimo de agente com memória de curto e longo prazo
docs/                        régua (fase 0), relatório de cada fase, comparativo, achados numerados, artigo e revisões
results/                     respostas, notas e resumos de cada rodada (jsonl + summary.json)
site/index.html              artigo publicado
```

## Reproduzir

**Sem servidor nem API** (confere todos os números a partir dos arquivos publicados):

```bash
python -m venv .venv && .venv/bin/pip install -r requirements.lock
python scripts/compare.py        # results/comparativo_v1.md e .json
python scripts/build_site.py     # site/index.html
```

**Rodar de novo** (Python 3.12, chave da OpenAI com preço no `.env`, ver `.env.example`):

1. Linhas de base: `python scripts/run_bench.py --system none --budget 0.10` e `--system full_history`.
2. Suba uma ferramenta com o Compose e o README de `infra/<ferramenta>/` (porta em `127.0.0.1`, limites de CPU/RAM),
   abra o túnel SSH se ela estiver em outra máquina e rode `python scripts/run_bench.py --system <sistema> --budget <US$>`
   (com e sem `--no-noise`). Sistemas: `ai_memory`, `ai_memory_llm`, `tencentdb`, `qmd`; variações por variável de
   ambiente, documentadas em cada adaptador.
3. `python scripts/compare.py` (atualize os nomes das rodadas em `SYSTEMS`).

Toda rodada estima o custo antes e para no teto (`--budget`). O LAB inteiro custou ~US$ 0,90.

**Exemplo de agente** (memória local, sem servidor; < US$ 0,001):

```bash
python examples/agente_memoria_langgraph.py            # ou --memoria qmd, ou --dry-run
```

## Como o artigo foi revisado

Rascunho (`docs/artigo-rascunho.md`) → revisão técnica e editorial assistida por outro modelo (ChatGPT, três rodadas) → conferência de cada item nos dados
(`docs/artigo-revisao-1.md` e `docs/artigo-revisao-2.md`, `-3.md`: evidência, decisão e changelog de cada apontamento) → versão publicada (`docs/artigo-v2.md`).

## Licença

MIT. Os dados (empresa, clientes, conversas) são inventados. As ferramentas testadas têm as licenças delas.
