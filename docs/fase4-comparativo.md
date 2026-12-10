# Fase 4 · Comparativo das três ferramentas (2026-12-10)

Tabelas geradas por `scripts/compare.py` a partir de `results/` (sem API, sem servidor). Saídas:
`results/comparativo_v1.md` e `results/comparativo_v1.json`. Régua v1 congelada (`f4efc40ec7e6661a`): 30 perguntas × 3
repetições, 8 clientes, 12 conversas roteirizadas + 100 de ruído, gpt-6-luna como modelo de resposta e como juiz.

## 1. Placar com ruído

| sistema | acerto | sem ruído | recall do fato | vazamento | contexto (car., p50) | LLM da ferramenta (112 conversas) | busca sem cache |
|---|---|---|---|---|---|---|---|
| **QMD 3a' · só vetor** | **0,989** | 0,989 | 0,98 | 0 | 5.075 | 0 | **0,05 s** |
| QMD 3a · de fábrica | 0,978 | 1,0 | 0,98 | 0 | 5.113 | 0 | 32 s (sem ruído) a ~128 s |
| QMD 3b · consultas do LLM | 0,967 | 0,989 | 0,96 | 0 | 5.354 | US$ 0,004 por 30 perguntas | 17 s (sem ruído) |
| *B1 · histórico completo* | *0,961* | *1,0¹* | *1,0* | *0* | *12.448* | *0* | — |
| AI Memory 1a · conversa crua + busca | 0,950 | 1,0 | 0,98 | 0 | 4.877 | 0 | 3,75 s (via túnel) |
| AI Memory 1b' · consolidada + conversas | 0,911 | 0,961 | 0,94 | 0 | 5.360 | US$ 0,10 | — |
| TencentDB 2b / 2b' · prompt de atendimento | 0,878 | 0,844 / 0,872 | 0,81 / 0,92 | 0 | 5.213 / 7.706 | US$ 0,10 | 1,4–1,9 s |
| AI Memory 1b · consolidação por LLM | 0,867 | 0,972 | 0,80 | 0 | 4.409 | US$ 0,10 | 2,6 s |
| TencentDB 2a · de fábrica | 0,778 | 0,883 | 0,83 | 0 | 4.313 | US$ 0,087 | 1,2 s |
| *B0 · sem memória* | *0,167* | — | *0* | *0* | *28* | *0* | — |

¹ B1 sem ruído vem da Fase 0 (não há arquivo dessa rodada em `results/`). Custo de resposta + juiz: US$ 0,021–0,031
por rodada em todos os sistemas. Latências: cada uma medida no seu jeito (túnel SSH nas Fases 1–2, servidor na Fase
3); servem para ordem de grandeza.

## 2. As duas famílias

O placar separa os sistemas pelo que guardam, não pela marca:

| família | sistemas | acerto com ruído | LLM para gravar | o que se perde |
|---|---|---|---|---|
| **guardar a conversa crua e buscar** | 1a, 3a, 3a', 3b | 0,950–0,989 | não | nada; o ruído entra junto e o LLM de resposta filtra |
| **extrair com LLM e guardar o extrato** | 1b, 2a, 2b | 0,778–0,878 | sim (~US$ 0,001 por conversa) | fato dito de passagem, fala do atendente (2a), quem disse o quê |
| híbrido (extrato + conversas) | 1b', 2b' | 0,878–0,911 | sim | recupera parte do perdido, com mais contexto |

Com histórico pequeno por cliente (~14 conversas), **guardar cru e buscar empata com o histórico completo usando
~40% do contexto**. Extrair com LLM custa dinheiro, atrasa a memória (minutos de pipeline) e perde informação.

## 3. Por categoria (com ruído)

| sistema | fato simples | fato atualizado | entre agentes | várias sessões | isolamento |
|---|---|---|---|---|---|
| B1 | 0,889 | 1,000 | 1,000 | 0,900 | 1,000 |
| 1a | 0,861 | 1,000 | 1,000 | 0,867 | 1,000 |
| 1b | 0,944 | 0,889 | **0,250** | 1,000 | 1,000 |
| 2a | 0,861 | 1,000 | 0,583 | 0,733 | **0,433** |
| 2b | 0,833 | 1,000 | 1,000 | 0,667 | 0,800 |
| 3a | 0,944 | 1,000 | 1,000 | 0,933 | 1,000 |
| 3a' | **0,972** | 1,000 | 1,000 | **0,967** | 1,000 |

- **Fato atualizado** quase todos acertam: a data no texto basta para o LLM de resposta escolher o valor novo; nenhuma
  ferramenta precisou de lógica de substituição.
- **Entre agentes** separa extração de conversa crua: a consolidação do AI Memory (1b) guardou por agente e o suporte
  não via o que o comercial combinou (0,25).
- **Isolamento** baixo na 2a não é vazamento (vazamento foi 0 em tudo): é o sistema respondendo "não há registro" de
  forma errada ou sem a ressalva pedida em perguntas-isca, por memória incompleta.
- **Várias sessões** (resumos) é onde a busca com k=8 mais sofre; o vetor do QMD foi o melhor (0,967).

## 4. O que a estatística deixa afirmar

Bootstrap pareado por pergunta (média das 3 repetições), 10.000 sorteios das 30 perguntas, IC 95% da diferença:

| A − B | diferença | IC 95% | conclusivo? | perguntas em que diferem |
|---|---|---|---|---|
| 3a' − 2b | +0,111 | [+0,017; +0,222] | **sim** | — |
| 3a' − 1a | +0,039 | [0,000; +0,100] | não (no limite) | 2 (Q02, Q15) |
| 3a' − B1 | +0,028 | [−0,006; +0,072] | não | 4 |
| 1a − B1 | −0,011 | [−0,056; +0,033] | não | — |
| 3a' − 3a | +0,011 | [0,000; +0,028] | não | — |
| 1a − 1b | +0,083 | [−0,039; +0,222] | não | 8 |
| 2b − 2a | +0,100 | [−0,017; +0,233] | não | 8 |
| 1a − 2b | +0,072 | [−0,017; +0,183] | não | 5 |

- **Sem correção, só uma diferença fica acima de zero: QMD só vetor acima do TencentDB 2b.** Com correção de Bonferroni
  para os 11 pares (IC 99,55%), nenhuma: o limite inferior desse par vira exatamente 0 (revisão 2; tabela completa com as
  duas colunas em `results/comparativo_v1.md`).
- O QMD e a 1a do AI Memory diferem em **2 das 30 perguntas**. A vantagem do QMD é real nessas duas (o vetor achou a
  conversa que o FTS não achou), mas 2 perguntas não sustentam "melhor" com segurança.
- Conta grosseira (poder de 80%, desvio das diferenças pareadas): separar 3a' de 1a pediria ~120 perguntas; 1a de 1b,
  ~150; 2b de 2a, ~95. A régua de 30 perguntas serviu para achar **mecanismos** (cada erro tem causa rastreada), não
  para ordenar sistemas próximos.
- As diferenças de 0,1 entre famílias (cru contra extração) aparecem em vários pares com o mesmo sinal e a mesma
  causa (fato de passagem perdido); a direção é consistente mesmo sem significância em cada par isolado.

## 5. Custo, tempo e operação

| | AI Memory 1a | TencentDB 2b | QMD 3a' |
|---|---|---|---|
| LLM para gravar | não | sim, ~US$ 0,001/conversa | não |
| memória pronta após a conversa | imediata | ~5 min (pipeline L1→L2→L3) | imediata (após `/index`) |
| busca | FTS + vetor (e5-small) | BM25 jieba + vetor OpenAI | vetor (embeddinggemma) |
| RAM do serviço (memória anônima, medida em 10/12) | ~0,85 GB (limite 1,5 GB) | ~0,6 GB parado e em busca (limite 1 GB) + proxy 0,02 GB; pico da extração não medido | ~0,5 GB ocioso, ~2,3 GB com os modelos |
| isolamento por cliente | `project`, nativo | `team_id` (atenção a `user_id`, achado 62) | **nosso serviço** (QMD falha aberto) |
| autenticação | token | chave do gateway | **nenhuma** (serviço na frente obrigatório) |
| teto de gasto | n/a (sem LLM) | não tem: proxy nosso | n/a (sem LLM) |
| escrita | API (MCP/HTTP) | API (`/v3/conversation/add`) | arquivos `.md` + reindexação |

## 6. Recomendação para agentes LangGraph de clientes (atendimento, histórico pequeno por cliente)

1. **Comece por "guardar a conversa crua e buscar".** QMD só vetor ou AI Memory 1a, empatados na estatística. QMD se
   já existe um serviço nosso na frente e RAM sobrando; AI Memory se se quer API pronta, isolamento nativo e menos RAM.
2. **Não ponha LLM na gravação** enquanto o histórico por cliente couber em k=8 conversas. Extração custa, atrasa e
   perde o fato dito de passagem.
3. **Data e agente no cabeçalho de cada conversa** e uma instrução no prompt de resposta: é isso que resolve "fato
   atualizado" e "entre agentes", não a ferramenta.
4. **Isolamento é responsabilidade do integrador**: cliente vindo do login, validado, e conferência de que todo item
   recuperado pertence ao cliente.
5. **Extração/perfil (TencentDB 2b, AI Memory 1b)** só quando o histórico não couber mais em busca crua (anos de
   conversa) ou quando o produto for o perfil em si; sempre com prompt de domínio e teto de gasto.

## 7. O que falta na Fase 4

| item | status |
|---|---|
| Comparativo consolidado (`scripts/compare.py`, este documento) | ✅ 2026-12-10 |
| Artigo no padrão do LAB01 (markdown, a partir dos achados 1–125) | ⬜ próximo |
| Protótipo LangGraph de referência (grafo recall → resposta → gravação, adaptador trocável) | ⬜ o harness já é isso; falta um exemplo mínimo legível |
| Gráficos e página (GitHub Pages, como `build_site.py` do LAB01) | ⬜ |
| Repo público separado | ⬜ só com OK explícito |
| Desligar containers e revogar a `OPENAI_API_KEY` da VPS | ⬜ no fim |
