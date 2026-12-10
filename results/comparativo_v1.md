# Comparativo LAB02 · régua v1 (`f4efc40ec7e6661a`)

Gerado por `scripts/compare.py` a partir de `results/`. Não editar à mão.

## Com ruído (112 conversas, 8 clientes, 30 perguntas × 3)

| sistema | acerto | sem ruído | 100% certas | recall do fato | vazamento | contexto (car.) | resposta+juiz | LLM da ferramenta (112 conversas) |
|---|---|---|---|---|---|---|---|---|
| B0 · sem memória | 0,167 | — | 0,167 | 0,00 | 0 | 28 | US$ 0,034 | 0 |
| B1 · histórico completo | 0,961 | — | 0,944 | 1,00 | 0 | 12.448 | US$ 0,025 | 0 |
| AI Memory 1a · conversa crua + busca (sem LLM) | 0,950 | 1,000 | 0,922 | 0,98 | 0 | 4.877 | US$ 0,021 | 0 |
| AI Memory 1b · consolidação por LLM | 0,867 | 0,972 | 0,844 | 0,80 | 0 | 4.409 | US$ 0,026 | US$ 0,100 |
| AI Memory 1b' · consolidada + conversas | 0,911 | 0,961 | 0,889 | 0,94 | 0 | 5.360 | US$ 0,023 | US$ 0,100 |
| TencentDB 2a · de fábrica | 0,778 | 0,883 | 0,744 | 0,83 | 0 | 4.313 | US$ 0,031 | US$ 0,087 |
| TencentDB 2b · prompt de atendimento + embedding | 0,878 | 0,844 | 0,867 | 0,81 | 0 | 5.213 | US$ 0,026 | US$ 0,100 |
| TencentDB 2b' · + cenas inteiras | 0,878 | 0,872 | 0,844 | 0,92 | 0 | 7.706 | US$ 0,030 | US$ 0,100 |
| QMD 3a · de fábrica (expansão + híbrida + rerank) | 0,978 | 1,000 | 0,956 | 0,98 | 0 | 5.113 | US$ 0,021 | 0 |
| QMD 3a' · só vetor | 0,989 | 0,989 | 0,978 | 0,98 | 0 | 5.075 | US$ 0,021 | 0 |
| QMD 3b · consultas escritas pelo LLM | 0,967 | 0,989 | 0,944 | 0,96 | 0 | 5.354 | US$ 0,022 | 0 + US$ 0,0043 de reescrita |

## Acerto por categoria (com ruído)

| sistema | fato_simples | fato_atualizado | entre_agentes | multi_sessao | isolamento |
|---|---|---|---|---|---|
| B0 | 0,000 | 0,000 | 0,000 | 0,000 | 0,200 |
| B1 | 0,889 | 1,000 | 1,000 | 0,900 | 1,000 |
| 1a | 0,861 | 1,000 | 1,000 | 0,867 | 1,000 |
| 1b | 0,944 | 0,889 | 0,250 | 1,000 | 1,000 |
| 1b' | 0,861 | 0,944 | 0,750 | 0,900 | 1,000 |
| 2a | 0,861 | 1,000 | 0,583 | 0,733 | 0,433 |
| 2b | 0,833 | 1,000 | 1,000 | 0,667 | 0,800 |
| 2b' | 0,750 | 1,000 | 1,000 | 0,733 | 0,833 |
| 3a | 0,944 | 1,000 | 1,000 | 0,933 | 1,000 |
| 3a' | 0,972 | 1,000 | 1,000 | 0,967 | 1,000 |
| 3b | 0,944 | 1,000 | 1,000 | 0,867 | 1,000 |

## Bootstrap pareado (com ruído): diferença de acerto A − B, IC 95%

| A | B | diferença | IC 95% | conclusivo sem correção? | IC Bonferroni (11 pares) | conclusivo com correção? | perguntas que diferem |
|---|---|---|---|---|---|---|---|
| 3a' | 1a | 0,039 | [0,000; 0,100] | não | [0,000; 0,133] | não | 2 |
| 3a' | B1 | 0,028 | [-0,006; 0,072] | não | [-0,017; 0,100] | não | 4 |
| 1a | B1 | -0,011 | [-0,056; 0,033] | não | [-0,078; 0,050] | não | 5 |
| 3a' | 3a | 0,011 | [0,000; 0,028] | não | [0,000; 0,039] | não | 2 |
| 3a' | 3b | 0,022 | [-0,011; 0,072] | não | [-0,022; 0,100] | não | 3 |
| 3a | 3b | 0,011 | [-0,017; 0,050] | não | [-0,022; 0,067] | não | 2 |
| 1a | 1b | 0,083 | [-0,039; 0,222] | não | [-0,078; 0,289] | não | 8 |
| 2b | 2a | 0,100 | [-0,017; 0,233] | não | [-0,067; 0,289] | não | 8 |
| 1a | 2b | 0,072 | [-0,017; 0,183] | não | [-0,050; 0,233] | não | 5 |
| 3a' | 2b | 0,111 | [0,017; 0,222] | sim | [0,000; 0,283] | não | 4 |
| 1b | 2b | -0,011 | [-0,178; 0,150] | não | [-0,250; 0,222] | não | 9 |
