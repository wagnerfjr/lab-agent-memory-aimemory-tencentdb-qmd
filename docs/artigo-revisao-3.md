# Revisão 3 do artigo LAB02: devolutiva

Esta é a terceira rodada de revisão técnica e editorial assistida pelo ChatGPT sobre `docs/artigo-v2.md`: quatro pontos, conferidos em 10 dez 2026. A revisão foi pontual, sem reescrever o artigo. Nenhum resultado mudou. Nada foi publicado.

## 1. Evidências por ponto

### 1.1 Seleção dos 11 pares (prioridade máxima)

| pergunta | evidência | conclusão |
|---|---|---|
| Quando a lista `PAIRS` foi definida? | O registro da sessão de trabalho mostra a criação de `scripts/compare.py`, com `PAIRS`, em 2026-12-10 às 21:16 UTC. A última rodada de resultados (`results/qmd/20261210-170121-semruido`) terminou às 17:05 (horário de Brasília), ou 20:05 UTC. | Os pares foram definidos **depois** de todas as rodadas. |
| Antes ou depois de ver o placar? | O placar de cada ferramenta já estava nos relatórios das fases 1 a 3, escritos ao fim de cada fase. | **Depois.** A escolha foi feita com o placar conhecido. |
| Existe registro datado da definição prévia? | O único plano estatístico prévio é `docs/fase0-regua.md:155`: "Variância: 3 repetições da fase de consulta e intervalo de confiança por bootstrap (o script do LAB01 serve)." Ele não traz lista de pares, correção nem critério de decisão. O repositório não tem commits (o git nunca foi usado), então também não há commit que prove o contrário. | **Não existe.** A frase "regra fixada antes", da v2, não tinha base documental e foi removida. |
| Bonferroni só nas 11? | `scripts/compare.py:70` chama `bootstrap(..., m=11)`; o nível usado é 1 − 0,05/11. A correção entrou depois da revisão 1 (achado 131). | Sim. A correção trata a multiplicidade **dentro** dos 11 pares e não corrige o viés de seleção. |

Ação: o artigo declara a análise como **exploratória**. Ele explica que os pares foram definidos depois do placar, que a correção entrou depois da revisão 1 e que Bonferroni não corrige o viés de seleção.

Trecho do código (`scripts/compare.py:44-45` e `:70-87`):

```python
PAIRS = [("3a'", "1a"), ("3a'", "B1"), ("1a", "B1"), ("3a'", "3a"), ("3a'", "3b"), ("3a", "3b"),
         ("1a", "1b"), ("2b", "2a"), ("1a", "2b"), ("3a'", "2b"), ("1b", "2b")]

def bootstrap(a, b, n=10_000, seed=2026, m=11):
    qs = sorted(set(a) & set(b))
    d = [a[q] - b[q] for q in qs]                      # média das 3 repetições por pergunta, A − B
    rnd = random.Random(seed)
    means = sorted(sum(rnd.choice(d) for _ in d) / len(d) for _ in range(n))
    lo, hi = means[int(0.025 * n)], means[int(0.975 * n) - 1]
    alpha = 0.05 / m
    blo, bhi = means[int(alpha / 2 * n)], means[int((1 - alpha / 2) * n) - 1]
```

### 1.2 Os 12, 16 e 20 pares não são replicações independentes

- Os números se confirmam:
  - **12 pares:** {1a, 3a, 3a', 3b} × {1b, 2a, 2b}, de +0,072 a +0,211.
  - **16 pares:** os 12 mais a 2b', na mesma faixa.
  - **20 pares:** os 16 mais a 1b'. O mínimo cai para +0,039.
  - Em todos, a diferença é positiva. São diferenças das médias de `results/comparativo_v1.json` (`systems[].accuracy`).
- Eles **não** são independentes:
  - todos usam as mesmas 30 perguntas;
  - cada sistema aparece em 4 ou 5 pares (na conta de 20);
  - 2b e 2b' compartilham a mesma memória.
- Ação: o artigo diz que esses pares são **descritivos** e "não são replicações independentes", e que o sinal repetido mostra que o padrão é consistente neste benchmark, sem comprovar a hipótese. Um parágrafo novo separa quatro níveis:
  - **observado:** as faixas de acerto;
  - **mecanismo (interpretação):** fato de passagem descartado, rastreado pergunta a pergunta;
  - **evidência estatística:** nenhuma diferença significativa, numa análise exploratória;
  - **hipótese que pede experimento maior:** pares e critério definidos antes, com mais perguntas.
- A seção "O que foi demonstrado" passou a se chamar "O que foi observado". O primeiro bullet dela e o resumo inicial passaram a falar em "médias".

### 1.3 Parâmetros do modelo

O que o código envia (`src/llm.py:112-114`):

```python
kwargs = {"reasoning": {"effort": self.reasoning_effort}} if self.reasoning_effort else {}
resp = self._client.responses.create(model=self.model, instructions=instructions, input=prompt,
                                     max_output_tokens=self.max_output_tokens, **kwargs)
```

De onde vêm os valores (`scripts/run_bench.py:51-54`): `max_out = int(env("LLM_MAX_OUTPUT_TOKENS", "1200"))` e `effort = env("LLM_REASONING_EFFORT")`. Os dois papéis usam os mesmos `max_out` e `effort`.

| item | situação | fonte |
|---|---|---|
| Modelo | **comprovado:** as 3.727 chamadas das 28 rodadas (2.520 respostas e 1.207 julgamentos) devolveram `model = gpt-6-luna` | `answer_usage.model` e `judge.usage.model` em `results/*/*.jsonl` |
| Status | **comprovado:** as 3.727 chamadas terminaram `completed`; nenhuma ficou `incomplete` | os mesmos campos |
| Limite de saída | 1.200 tokens no padrão do código e no `.env` atual. O valor de cada rodada **não está registrado**. **Comprovado** que o limite nunca cortou: a maior saída foi de 637 tokens. | `output_tokens` |
| Enviados explicitamente | modelo, instruções, entrada e `max_output_tokens`; `reasoning.effort` só quando configurado | `src/llm.py` |
| Deixados no padrão da API | temperatura (nunca enviada pelo código) e esforço de raciocínio quando vazio | `src/llm.py` |
| Esforço de raciocínio por rodada | **não comprovado.** O `.env` atual está vazio (padrão), mas os resumos não guardam esse valor. Todas as 28 rodadas têm chamadas com tokens de raciocínio (de 16% a 86% das respostas), o que é compatível com o padrão e não prova o valor. | `reasoning_tokens` |

Observação: o `reasoning_effort=low` citado nos achados 73 e 77 é o LLM de **extração** das ferramentas (consolidação do AI Memory, pipeline do TencentDB), não a resposta nem o juiz.

Ação: a metodologia separa o modelo, o que é enviado, o que fica no padrão, o que foi comprovado nos registros e o que não foi. A frase "mesmos parâmetros" foi removida.

### 1.4 Clareza do intervalo

- Cálculo sem arredondar (`results/comparativo_v1.json`, par 3a'−2b): `ci_bonferroni_raw = [0.0, 0.2833333333333333]`.
- O limite inferior é exatamente zero:
  - os dois sistemas diferem em 4 perguntas, todas a favor do 3a';
  - em 1,33% dos sorteios nenhuma das quatro entrou.

| pergunta | 3a' | 2b |
|---|---|---|
| Q02 | 0,833 | 0 |
| Q16 | 0,833 | 0,333 |
| Q17 | 1,0 | 0 |
| Q26 | 1,0 | 0 |

- Ação: o texto adotou a formulação sugerida: "O intervalo inclui zero como limite inferior ([0; +0,28]); portanto, não é possível afirmar uma diferença estatisticamente significativa após a correção."

## 2. O que foi comprovado e o que não foi

**Comprovado:**
- os pares foram definidos depois do placar;
- não há plano prévio de pares nem de critério;
- Bonferroni cobre só os 11 pares;
- os números dos 12, 16 e 20 pares conferem;
- o modelo e o status das 3.727 chamadas;
- o limite de saída nunca cortou;
- o limite inferior corrigido é 0,0 exato.

**Não comprovado (pendência):**
- temperatura e esforço de raciocínio efetivos em cada rodada;
- o valor do limite de saída em cada rodada (só se sabe que não cortou).

Para a próxima régua: gravar no `summary.json` os parâmetros enviados e registrar o plano estatístico (pares, correção e critério) antes de rodar.

## 3. Alterações pontuais no artigo (`docs/artigo-v2.md`)

1. **Metodologia:** troca de "mesmos parâmetros" pela separação entre o que é enviado, o que fica no padrão, o que foi comprovado nas 3.727 chamadas e o que não foi registrado.
2. **Estatística, primeiro parágrafo:** a análise passa a ser declarada exploratória, com a origem dos pares e o limite do Bonferroni.
3. **Estatística, intervalo:** entra a formulação sugerida; sai "regra fixada antes".
4. **Estatística, pares descritivos:** "o que sustenta a conclusão [...] é a repetição" vira "o que resta é descritivo", e o texto diz que os pares não são replicações independentes.
5. **Estatística, novo parágrafo:** observado / mecanismo / evidência estatística / hipótese.
6. **Resumo, conclusões e limitações:** "foi melhor" vira "teve médias maiores"; "O que foi demonstrado" vira "O que foi observado"; o primeiro bullet ganha "sem significância estatística isolada"; as limitações e o resumo citam a análise exploratória.
7. **Seção de revisão:** registra a terceira passada.

Arquivos derivados: `site/index.html` (gerado de novo) e o `README.md` ("O que se observou", análise exploratória).

## 4. Changelog (acumulado para a próxima revisão independente)

- **Revisão 1:** ver `docs/artigo-revisao-1.md`.
- **Revisão 2:** ver `docs/artigo-revisao-2.md`.
- **Revisão 3:**
  1. A estatística passa a ser declarada exploratória: os pares foram definidos depois do placar e a correção entrou depois da revisão 1. Sai a frase sem base "regra fixada antes".
  2. Os 12, 16 e 20 pares passam a ser descritos como descritivos e não independentes. A conclusão separa o que foi observado, o mecanismo, a evidência estatística e a hipótese.
  3. A metodologia distingue o modelo (comprovado), o limite de saída (não cortou), os parâmetros enviados, os parâmetros no padrão e os parâmetros históricos sem registro.
  4. O intervalo corrigido usa a formulação sugerida, conferida contra o valor bruto `[0.0, 0.2833…]`.
  5. A seção "O que foi demonstrado" vira "O que foi observado". O resumo e o README falam em médias e em análise exploratória.

Nenhum número de acerto, custo, latência, par ou intervalo mudou.

---

## 5. Complemento: 5 ajustes finais do verificador (10 dez 2026)

| # | apontamento | conferência | ação |
|---|---|---|---|
| 1 | A introdução exagera ("o que sustenta a conclusão é o mesmo padrão [...] em todos os pares") | Procede: contradiz a seção de estatística (pares descritivos, não independentes) | A frase foi trocada pela sugerida ("O padrão descritivo se repetiu [...] ainda não permite afirmar que essa arquitetura seja superior"). "As duas configurações" virou "As configurações" (são 4 de extração e 1 híbrida). |
| 2 | Contagem de rodadas inconsistente | Procede: a seção dizia "duas rodadas" e listava três devolutivas | Agora diz "três rodadas de revisão técnica e editorial assistida pelo ChatGPT, com conferência dos apontamentos nos dados, logs e código pelo autor". O README já dizia três. |
| 3 | A coluna "LLM da ferramenta" com 0 no QMD | Procede: o QMD roda embedding (3a') e também expansão e rerank locais (3a); o AI Memory 1a calcula embeddings locais (`multilingual-e5-small`, `infra/ai-memory/README.md`) | A coluna virou "custo de LLM/API da ferramenta", com nota ²: zero = nenhuma API paga; os modelos locais custam máquina (latência e RAM). O mesmo vale no README. |
| 4 | "Sem LLM nenhum" | Procede: a 1a usa embeddings | Agora diz "Sem LLM generativo na gravação". O rótulo "AI Memory sem LLM" virou "sem LLM generativo" no artigo, no README e no gráfico. |
| 5 | README: "Tudo o mais fica constante" | Procede: gravação e busca variam por arquitetura | Usei a frase sugerida (constantes: cenário, perguntas, grafo, modelo de resposta, juiz, k = 8; as configurações de gravação e busca variam). |

Nenhum número mudou.
