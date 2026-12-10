# Revisão 2 do artigo LAB02: devolutiva

Revisão técnica e editorial assistida pelo ChatGPT sobre `docs/artigo-v2.md` (7 apontamentos), conferida em 10 dez 2026
contra código, resultados e o código instalado do QMD na VPS. Regra: nenhum resultado, métrica ou conclusão muda sem
evidência. Nada foi publicado; a publicação não está aprovada.

## 1. Apontamentos, evidência, decisão e ação

| # | apontamento | evidência encontrada | decisão | ação |
|---|---|---|---|---|
| 1 | Título chama o QMD de "memória" | O QMD 2.9.0 é um buscador local de markdown; gravar, isolar e reindexar é feito pelo nosso `infra/qmd/qmd-api.mjs` (fase 3, achados 106–110). O artigo já dizia isso no corpo. | Procede | Título: "Testei 3 **arquiteturas de memória** para agentes de atendimento em português". O subtítulo agora diz que o buscador "só vira memória com um serviço de gravação feito no laboratório". README e meta description da página foram alinhados. |
| 2 | "mesmo prompt" para resposta e juiz | `src/graph.py:22` `ANSWER_INSTRUCTIONS` (persona do agente + contexto recuperado) ≠ `src/scoring.py:22` `JUDGE_INSTRUCTIONS` (rubrica 0–2, referência, valores antigos, histórico verdadeiro). Mesmos parâmetros: `scripts/run_bench.py:52-54` cria os dois `LLM` com o mesmo `max_out` e `effort`; no `.env`, `LLM_REASONING_EFFORT` vazio (= padrão) e `LLM_MAX_OUTPUT_TOKENS=1200`; `src/llm.py` não envia temperatura. As 28 rodadas registram `answer_model` e `judge_model` = `gpt-6-luna`. | Procede: redação errada | Metodologia: "os mesmos parâmetros [...]. Cada papel tem o seu prompt", com o conteúdo de cada um e os arquivos. |
| 3 | 11 pares × 12 pares; qual extração entrou | `scripts/compare.py` `PAIRS` = 11 pares (listados abaixo). Os "12 pares" são diferenças de médias, fora do bootstrap: conversa crua {1a, 3a, 3a', 3b} × extração {1b, 2a, 2b}. Faixa real: +0,072 (1a−2b) a +0,211 (3a'−2a). **Ficaram de fora:** 1b' (AI Memory consolidada + busca filtrada), híbrida porque entrega extrato **e** conversas cruas; 2b' (TencentDB ajustado + cenas inteiras), que é extração (cenas L2 escritas por agente LLM, fase 2 linha 25) mas reaproveita a memória da 2b, então contá-la duplicaria a mesma extração. Com 2b': 16 pares, +0,072 a +0,211. Com 1b' também: 20 pares, +0,039 a +0,211. Todos positivos. | Procede: faltava documentar | O artigo lista os 11 pares e os membros de cada grupo, e diz por que 1b' e 2b' ficaram fora e o que acontece com eles dentro. O número de comparações do bootstrap continua 11. |
| 4 | O "0,00" corrigido é zero ou arredondamento? | Recalculado sem arredondar (seed 2026, 10.000 sorteios, nível 1 − 0,05/11): **limite inferior = 0.0 exato**, superior 0,2833. 3a' e 2b diferem em 4 perguntas (Q02 +0,83, Q16 +0,50, Q17 +1,0, Q26 +1,0), todas a favor do 3a'. Nenhuma média de sorteio pode ser negativa; em 1,33% dos sorteios nenhuma das 4 entrou (média = 0). O intervalo encosta no zero e não o cruza. | Procede | O texto diz "exatamente zero, não um valor arredondado: [0; +0,28]", com o motivo e com a regra fixada antes (intervalo inteiro acima de zero). `compare.py` ganhou as colunas do IC de Bonferroni, dos limites sem arredondar e das perguntas que diferem. |
| 5 | "o BM25 do QMD exige todas as palavras" | Código instalado (`@tobilu/qmd` 2.9.0, `dist/store.js`): `buildFTS5Query` transforma cada termo simples em `"termo"*` e faz `positive.join(' AND ')` (comentário "Join positive terms with AND"); depois `searchFTS` roda `MATCH` e ordena por `bm25(documents_fts, 1.5, 4.0, 1.0)`. O AND é da montagem da consulta; o BM25 só ordena o que casou. | Procede: generalização indevida | O texto diz que, na versão 2.9.0, a busca por palavras do QMD une os termos com AND antes de o BM25 ordenar, e que isso é escolha da montagem da consulta, não do BM25. |
| 6 | "TencentDB ajust. + cenas — 0,878" no gráfico e não na tabela | Rodada válida: `results/tencentdb/20261209-192824` (com ruído) e `-193738-semruido`, mesma memória da 2b (`-191934`), muda só o recall (cenas inteiras no lugar do índice). Não é duplicata: difere da 2b em 5 perguntas (Q06, Q13, Q16, Q25, Q26) que se compensam; cobertura de fatos 0,92 contra 0,81; totalmente certas 0,844 contra 0,867; contexto 7.706 contra 5.213; sem ruído 0,872 contra 0,844. O gráfico estava certo; faltava a linha na tabela. Erro extra encontrado: `build_site.py` classificava a 2b' como "híbrida". | Válida: entra na tabela | Linha nova na tabela do artigo e no README, com a explicação do empate (coincidência de soma, 5 perguntas diferentes) tirada dos dados. A família da 2b' foi corrigida para "extrato" no gerador da página (a cor do gráfico não muda). |
| 7 | "Auditoria pelo ChatGPT" | O que houve foi revisão por outro modelo, sem método formal nem certificação. | Procede | "Revisão técnica e editorial assistida pelo ChatGPT (não é auditoria formal nem certificação)", também no README. A seção agora descreve as duas rodadas. |

Os 11 pares do bootstrap (`scripts/compare.py`, `PAIRS`): 3a'−1a, 3a'−B1, 1a−B1, 3a'−3a, 3a'−3b, 3a−3b, 1a−1b,
2b−2a, 1a−2b, 3a'−2b, 1b−2b. Sem correção, só 3a'−2b fica acima de zero ([+0,017; +0,222]); com Bonferroni, nenhum.

## 2. O que não pôde ser comprovado (fica como pendência)

- **Temperatura efetiva.** O código não envia `temperature`; "padrão da API" vem do código e não de um registro por
  rodada. Os `summary.json` não guardam esforço de raciocínio nem temperatura; o `.env` atual tem esforço vazio, mas não
  há registro de que estava igual em cada uma das 28 rodadas. Para a próxima régua, gravar esses parâmetros no resumo.
- **Por que 2b e 2b' empatam em 0,878.** Os dados mostram que é soma de diferenças opostas em 5 perguntas; não há
  evidência de mecanismo único, e o artigo não inventa um.
- **Pico de RAM do TencentDB na extração.** Continua sem medida (já registrado na revisão 1).

## 3. Artigo atualizado

`docs/artigo-v2.md` (fonte), `site/index.html` (gerado por `scripts/build_site.py`), `README.md`,
`results/comparativo_v1.md` e `.json` (gerados por `scripts/compare.py`), `docs/fase4-comparativo.md`.

## 4. Changelog para a próxima revisão independente

1. Título: "3 memórias open source" → "3 arquiteturas de memória"; subtítulo explica que o QMD só vira memória com o serviço do laboratório.
2. Metodologia: resposta e juiz usam o mesmo modelo e os mesmos parâmetros, mas prompts próprios (conteúdo e arquivos citados).
3. Placar: linha nova "TencentDB ajustado + cenas inteiras" (0,878 / 0,872 / 7.706 caracteres), com a explicação do empate com a 2b.
4. Estatística: os 11 pares estão listados; o limite inferior corrigido aparece como 0 exato, com o motivo (4 perguntas, todas a favor, 1,3% de sorteios sem nenhuma delas).
5. Mecanismo: os grupos de cada lado dos 12 pares estão nomeados; o texto explica por que 1b' (híbrida) e 2b' (mesma memória da 2b) ficam fora, e os resultados com elas: 16 pares (+0,07 a +0,21) e 20 pares (+0,04 a +0,21), todos positivos e fora do bootstrap.
6. QMD: "o BM25 exige todas as palavras" virou "a busca por palavras do QMD 2.9.0 une os termos com AND antes de o BM25 ordenar".
7. Revisão: "Auditoria pelo ChatGPT" virou "Revisão técnica e editorial assistida pelo ChatGPT"; a seção descreve as duas rodadas.
8. Artefatos: `compare.py` passou a gerar o IC de Bonferroni (arredondado e bruto), a coluna "conclusivo com correção" e a contagem de perguntas que diferem; `build_site.py` passou a classificar a 2b' como extração; `fase4-comparativo.md` foi corrigido (estatística e RAM medida); README e meta description foram alinhados.

Nenhum número de acerto, custo ou latência mudou.
