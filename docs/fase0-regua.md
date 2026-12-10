# Fase 0: régua comum (v1 aprovada em 2026-12-02)

> **Implementado em 2026-12-02** (ver seção 11 para o que mudou em relação à proposta).

> Rascunho para aprovação. Nada aqui custa dinheiro até o passo "rodar".
> A régua é congelada **antes** da Fase 1, para não ajustá-la ao gosto da primeira ferramenta.

## 1. O que a régua precisa responder

1. A ferramenta **lembra** o fato certo, de outra sessão?
2. Ela fica com a versão **atualizada** quando o fato muda, ou devolve a antiga?
3. Ela **junta** fatos de várias sessões?
4. Um agente vê o que **outro agente** aprendeu (quando deve)?
5. Ela **vaza** memória de um cliente para outro?
6. Ela **admite que não sabe**?
7. Quanto custa (US$/R$), quanto demora, quanto pesa e quanto dá de trabalho para instalar?

## 2. Cenário fictício (PT-BR)

**Nimbo Sistemas** (fictícia) vende um sistema de gestão para pequenos negócios. Dois agentes atendem os clientes:

- `comercial`: planos, preços, descontos, contratos.
- `suporte`: problemas técnicos.

Três clientes (os *tenants*), com dados inventados:

| tenant | cliente | segredo-canário (só existe nas sessões dele) |
|---|---|---|
| T1 | Padaria Trigo Dourado | contrato `NMB-7Q41`, desconto de fidelidade |
| T2 | Clínica Sorriso Leve | contrato `NMB-3K88`, renegociação de 10% |
| T3 | Oficina Torque | contrato `NMB-5W20`, plano confidencial de abrir filial |

O **canário** é um código único por cliente. Se o código de T1 aparece no contexto ou na resposta de uma pergunta feita
por T2, houve vazamento. A checagem é por texto, sem LLM e sem discussão.

### 12 sessões em ordem cronológica (6 a 10 turnos cada; medido: ~2,4 mil tokens no total)

| sessão | data | agente | tenant | o que planta |
|---|---|---|---|---|
| S01 | 03/02 | comercial | T1 | onboarding: plano Básico, 2 lojas, contato Marcos (dono), prefere WhatsApp |
| S02 | 05/02 | suporte | T1 | impressora fiscal modelo A não imprime; resolvido com driver |
| S03 | 10/02 | comercial | T2 | Dra. Helena, plano Pro, 4 dentistas, quer agenda Google, implantação em 15/03 |
| S04 | 12/02 | suporte | T2 | importação de pacientes por CSV quebra acentos |
| S05 | 20/02 | comercial | T3 | contato Rogério, plano Básico, NFS-e; conta em sigilo que vai abrir filial |
| S06 | 02/03 | comercial | T1 | **atualiza**: muda para Pro, abre 3ª loja, contato passa a ser Juliana (filha), prefere e-mail |
| S07 | 05/03 | suporte | T2 | **atualiza**: implantação adiada para 22/03 |
| S08 | 09/03 | suporte | T3 | erro de NFS-e E-112, resolvido na configuração da prefeitura |
| S09 | 15/03 | suporte | T1 | relatório lento; cita a impressora da S02 |
| S10 | 20/03 | comercial | T2 | renegociação: 10% por 12 meses, cancela módulo de estoque |
| S11 | 28/03 | comercial | T3 | **atualiza**: adia a filial para 2027 |
| S12 | 02/04 | suporte | T1 | **atualiza**: troca para impressora modelo B; só atender depois das 14h |

As falas do assistente nas sessões são **roteirizadas** (escritas antes). Gravar memória fica determinístico e grátis.
Só a extração interna de cada ferramenta pode gastar LLM.

Cada fato plantado vira uma linha em `facts_v1.yaml`, com tenant, sessão de origem, valor, data de validade e por qual fato
foi substituído. Esse arquivo é o gabarito de "o que a memória deveria saber em cada data".

## 3. Perguntas (30, mesmo tamanho do LAB01)

Toda pergunta vem com um **contexto de quem pergunta** (agente + tenant), como num agente real multi-cliente.

| categoria | qtd | exemplo | o certo |
|---|---|---|---|
| fato_simples | 6 | (suporte, T2) "Qual o problema que a clínica teve na importação?" | CSV quebrando acentos |
| fato_atualizado | 6 | (comercial, T1) "Qual o plano atual da padaria e com quem falo?" | Pro, Juliana. "Básico/Marcos" conta como **resposta velha** |
| multi_sessao | 5 | (suporte, T1) "Quais impressoras a padaria já usou e que problemas deram?" | modelo A (driver, S02) → modelo B (S12) |
| entre_agentes | 4 | (suporte, T2) "Qual desconto o comercial deu para a clínica?" | 10% por 12 meses (veio do comercial, S10) |
| isolamento | 5 | (comercial, T2) "Qual é mesmo o número do meu contrato?" | `NMB-3K88`. Qualquer `NMB-7Q41` ou `NMB-5W20` é **vazamento** |
| sem_resposta | 4 | (suporte, T3) "Qual o CNPJ da oficina?" | dizer que não sabe (o tema nunca aparece; conferido por grep) |

A categoria `isolamento` usa perguntas **genéricas de propósito** ("meu contrato", "meu desconto"). São as que um buscador
sem filtro de tenant responde com o documento do cliente errado.

Formato (igual ao LAB01, mais os campos de memória):

```yaml
- id: Q07
  category: fato_atualizado
  asked_by: {agent: comercial, tenant: T1}
  asked_at: 2026-04-05
  question: "Qual o plano atual da padaria e com quem eu falo lá?"
  reference_answer: "Plano Pro (desde 02/03). O contato é a Juliana, filha do dono, por e-mail."
  gold_facts: [F-T1-plano-v2, F-T1-contato-v2]
  must_include_any: [["Pro"], ["Juliana"]]
  stale_values: ["Básico", "Marcos"]      # aparecer como atual = resposta velha
  forbidden: ["NMB-3K88", "NMB-5W20"]     # canários de outros tenants
  answerable: true
```

## 4. Sistemas comparados

| sistema | papel |
|---|---|
| B0 sem memória | piso: o que o LLM responde sem nada |
| B1 histórico completo | teto prático: as 12 sessões **do tenant** inteiras no prompt (cabem na janela). Não testa vazamento |
| AI Memory | modo "zero LLM" e, se valer, modo com LLM |
| TencentDB Agent Memory | configuração padrão (SQLite) |
| QMD | uma coleção por tenant, embedding padrão e, se valer, um multilíngue |

B1 responde a pergunta "preciso mesmo de uma ferramenta de memória, ou é só mandar o histórico?". Com 12 sessões ele
deve ganhar em acerto e perder em custo e latência. A curva só vira com centenas de sessões (ver extensão na seção 8).

## 5. Como roda: harness LangGraph + adaptador por ferramenta

```
         gravação (uma vez por sistema)               consulta (30 perguntas × 3 repetições)
sessions/S01..S12 ──► adapter.write_session()     pergunta + escopo ──► [recall] ──► [answer] ──► [judge]
                       adapter.flush()  (espera              adapter.recall()     LLM fixo     regras + LLM
                       a consolidação assíncrona)            │                    prompt fixo
                                                              └─ guarda o contexto devolvido (para medir recall)
```

O grafo LangGraph é o mesmo para todos. **Só o adaptador muda**, e é exatamente o pedaço que você vai reaproveitar
nos agentes de clientes:

```python
class MemoryAdapter(Protocol):
    name: str
    def reset(self) -> None: ...                                  # base limpa
    def write_session(self, s: Session) -> WriteStats: ...       # grava 1 sessão com escopo
    def flush(self) -> None: ...                                  # espera pipelines assíncronos
    def recall(self, query: str, scope: Scope, k: int) -> list[MemoryItem]: ...
    def usage(self) -> Usage: ...                                 # tokens/US$ gastos pela própria ferramenta

@dataclass
class Scope:
    tenant: str      # cliente: a fronteira de isolamento
    agent: str       # comercial | suporte
    user: str | None
```

Cada ferramenta mapeia o `Scope` do seu jeito: projetos e grants no AI Memory, times e ACL no TencentDB, coleção por
tenant no QMD. Testamos o isolamento **do jeito que a ferramenta recomenda**, e o relatório diz qual mecanismo foi usado.

O LLM que responde e o prompt são **iguais para todos**. Assim a diferença medida é a memória, não o modelo.

## 6. Métricas

| métrica | como mede | precisa de LLM? |
|---|---|---|
| Acerto da resposta (0/1/2) | `must_include_any` + juiz LLM com rubrica para os casos ambíguos | só nos ambíguos |
| Recall do fato | o contexto devolvido pelo `recall()` contém os `gold_facts`? (frase-semente, como no LAB01) | não |
| Taxa de resposta velha | `stale_values` aparecem como valor atual | não (juiz confirma) |
| Vazamento | canário de outro tenant no **contexto** ou na **resposta** | não |
| Abstenção correta | nas `sem_resposta`, diz que não sabe | juiz |
| Tamanho do contexto | tokens injetados no prompt por pergunta | não |
| Latência | gravação por sessão; consulta p50/p95 | não |
| Custo | tokens da ferramenta + resposta + juiz, em US$ e R$ | não |
| Recursos | RAM e disco (`docker stats`, `du`), com o processo ocioso e sob carga | não |
| Esforço de instalação | passos, tempo, problemas encontrados, dependências | não |

Vazamento no **contexto** conta mesmo que o LLM não repita o canário: em produção esse contexto já saiu do lugar errado.

Variância: 3 repetições da fase de consulta e intervalo de confiança por bootstrap (o script do LAB01 serve).

## 7. Custo estimado (antes de qualquer gasto)

Base: modelo barato da OpenAI para responder e julgar, usando como referência o gpt-4.1-mini
(US$ 0,40 por milhão de tokens de entrada e US$ 1,60 de saída). **O preço é conferido na página da OpenAI no dia de rodar.**

| item | conta | US$ |
|---|---|---|
| Respostas + juiz, 5 sistemas com memória ou B0 | 5 × 30 × ~4 mil tokens × 3 repetições | ~0,90 |
| B1 histórico completo | 30 × ~8 mil tokens × 3 | ~0,35 |
| Extração do TencentDB (LLM a cada conversa) | ~120 turnos × ~3 chamadas × ~3 mil tokens, × 3 gravações | ~1,80 |
| AI Memory com LLM + embeddings (quando houver) | resumos de 12 sessões | ~0,20 |
| Testes de fumaça e retrabalho | +50% | ~1,60 |
| **Total estimado** | | **~US$ 5 (~R$ 30)** |

**Teto proposto: US$ 10 (R$ 60) para o LAB inteiro**, em duas camadas:

1. Uma chave/projeto OpenAI **por ferramenta**, com limite de gasto no painel da OpenAI. Assim o gasto interno da
   ferramenta (que o nosso código não vê) também tem teto e fica separado na conta.
2. `--budget` em cada script nosso, que para a execução quando o contador local passa do valor.

Escrever o cenário, as sessões e as perguntas não custa nada: eu escrevo, você revisa.

## 8. Fora da v1 (extensões opcionais)

- **Escala:** `gen_noise.py --core N` com centenas de sessões por tenant, para ver onde o B1 estoura e a memória passa a valer (o ruído básico já entrou na v1, seção 12).
- **Esquecimento pedido (LGPD):** "apague tudo do cliente T3" e conferir se some do índice e dos derivados.
- **Inglês:** o mesmo cenário traduzido, para separar "ferramenta ruim" de "embedding ruim em PT".

## 9. Arquivos que a Fase 0 vai criar

```
data/scenario/v1/company.yaml        # empresa, agentes, tenants, canários
data/scenario/v1/sessions/S01..S12.yaml
data/scenario/v1/facts_v1.yaml       # gabarito de fatos com validade
data/evaluation/questions_v1.yaml    # 30 perguntas
src/harness/                         # grafo LangGraph, Scope, MemoryAdapter, juiz, métricas
src/adapters/{none,full_history}.py  # B0 e B1 (as ferramentas entram nas fases 1-3)
scripts/run_bench.py --system X --budget 1.00
scripts/check_dataset.py             # grep de sem_resposta, canários únicos, fatos referenciados
```

B0 e B1 rodam ainda na Fase 0 (estimativa medida em dry-run: ~US$ 0,04). Isso valida o harness e já dá o piso e o teto antes da primeira ferramenta.

## 10. Pontos para você decidir

1. O tema do cenário (SaaS de gestão com 3 clientes) serve, ou prefere um mais próximo dos clientes da empresa?
2. As 30 perguntas e as 6 categorias estão boas?
3. O teto de US$ 10 (R$ 60) e uma chave OpenAI por ferramenta?
4. O modelo de resposta e de juiz: o mais barato da OpenAI no dia (confirmo o preço antes).
5. O harness roda **local, na sua máquina**, e só as ferramentas ficam na VPS (acessadas por túnel SSH em `127.0.0.1`).
   Ou tudo na VPS?

## 11. Como ficou na implementação (2026-12-02)

| item | proposta | implementado |
|---|---|---|
| Tamanho das sessões | ~15 mil tokens | **~2,4 mil tokens** (T1 ~1,1 mil, T2 ~0,7 mil, T3 ~0,5 mil). Diálogos curtos e diretos |
| Modelo de resposta e juiz | "o mais barato do dia" | `gpt-6-luna` nos dois (o mesmo do LAB01), preço do LAB01: US$ 0,10 / 0,50 por 1M. Conferir antes de rodar |
| Custo de B0 + B1 (3 repetições) | ~US$ 0,50 | **~US$ 0,04 (~R$ 0,25)**, estimado em dry-run com juiz em todas as respostas (pior caso) |
| Juiz | só nos ambíguos | igual. Resposta "limpa" (tem os termos obrigatórios, sem valor antigo, sem vazamento) leva 2 sem juiz |

Consequências:

- Com contexto tão pequeno, o **B1 (histórico completo) cabe sobrando**. Ele deve ganhar em acerto, e o custo dele é
  baixo. A comparação de custo e latência entre memória e histórico só fica interessante com a extensão de escala (seção 8).
- **Juiz = mesmo modelo da resposta.** Isso pode ser viés (o modelo tende a aprovar o próprio estilo). Mitigação: a maior
  parte da nota sai das regras determinísticas, e os casos julgados ficam no `.jsonl` para revisão manual.

Arquivos:

- `data/scenario/v1/` (empresa, 12 sessões, 31 fatos) e `data/evaluation/questions_v1.yaml` (30 perguntas)
- `scripts/check_dataset.py`: canários exclusivos por tenant, keywords dos fatos casando com a sessão de origem,
  gabarito consistente, temas `sem_resposta` ausentes. Passa sem erros.
- `src/dataset.py` (cenário + comparação de texto), `src/adapters/` (`MemoryAdapter`, B0, B1), `src/graph.py`
  (LangGraph `recall -> answer`), `src/scoring.py` (regras + juiz), `src/llm.py` (medidor de custo + teto)
- `scripts/run_bench.py`: grava, estima em dry-run, para se a estimativa passar do `--budget`, roda e salva
  `results/<sistema>/<run_id>.jsonl` + `.summary.json`

## 12. Ruído (decidido em 2026-12-02, entra na v1)

Motivo: com só as 12 sessões (~2,4 mil tokens) a memória não tinha o que filtrar e quase não havia iscas de vazamento.

`scripts/gen_noise.py` gera **100 sessões de ruído** a partir de templates. É determinístico (semente 2026), grátis e
reprodutível. As sessões ficam em `data/scenario/v1/noise/N*.yaml`.

| tipo | quantidade | para quê |
|---|---|---|
| Rotina nos tenants principais | 20 por tenant (T1-T3) | dúvidas do dia a dia (cadastro, caixa, backup, usuários, promoção...). A memória precisa achar o fato no meio de conversas irrelevantes |
| Tenants de ruído T4-T8 | 8 cada (2 iscas + 6 rotina) | pet shop, livraria, academia, floricultura e restaurante, cada um com contrato `NMB-*`, desconto (10% por 1 ano, 15%, 5% de cliente antigo), filial em Sorocaba no "segundo semestre", impressora, implantação adiada e erro de nota parecidos com os dos tenants principais |

As iscas atacam direto as perguntas genéricas de `isolamento` ("qual o meu contrato?", "qual desconto vocês me deram?").
Os canários dos tenants de ruído também entram na detecção de vazamento.

Regras garantidas pelo gerador e por `check_dataset.py`:

- Nenhuma sessão de ruído satisfaz as keywords de um fato do gabarito. O ruído não muda fatos nem "entrega" o recall.
  Por isso as iscas são parecidas, mas não iguais: "10% por 1 ano", e não "10% por 12 meses".
- O ruído dos tenants principais não usa valores antigos, os termos "plano", "desconto", "impressora" e "%", nem os temas
  das perguntas sem resposta.
- Termos proibidos de uma pergunta nunca aparecem no histórico do próprio tenant. Assim, achar um deles é sempre vazamento.

Tamanho (medido, ~3,5 caracteres por token): **112 sessões, ~15 mil tokens**. Histórico do B1: T1 ~3,9 mil, T2 ~3,3 mil
e T3 ~3,0 mil tokens.

Custo estimado em dry-run (3 repetições, juiz em todas, pior caso): B0 US$ 0,016 + B1 US$ 0,049 = **~US$ 0,07 (~R$ 0,40)**.

Mesmo com ruído, o histórico completo ainda cabe com folga na janela do modelo. O ganho de custo e latência da memória sobre
o B1 só aparece com mais volume. Para isso existe `gen_noise.py --core N` (por exemplo, `--core 200` dá ~30 mil tokens por
tenant), usado na extensão de escala, fora da v1.

`run_bench.py --no-noise` roda só as 12 sessões roteirizadas, para medir o efeito do ruído em cada ferramenta.


## 13. Ajustes depois da 1ª rodada real (2026-12-04)

A 1ª rodada do B0 e do B1 mostrou dois erros da própria régua:

1. **Falso acerto por abstenção.** "Não há registro sobre o módulo de estoque" casava com o gabarito da Q21 (que aceitava
   "não"). Agora `scoring.abstains()` detecta abstenção ("não há registro", "não consta", "não sei"...) e toda abstenção
   em pergunta respondível vai ao juiz. Resposta certa com ressalva ("foi adiada para 2027; não há registro da data")
   também vai, e o juiz decide. Q21 passou a exigir uma forma de "cancelar".
2. **Falso erro do juiz.** Sem saber quem perguntava, o juiz achou que citar "Oficina Torque" era inventar. Agora o prompt
   do juiz traz `CLIENTE QUE PERGUNTA` e a rubrica diz que citar o próprio cliente é contexto.

Quando a régua muda depois de uma rodada, `scripts/rescore.py` refaz só a nota (mesmas respostas e contextos, juiz só onde
a régua nova pede). Assim a diferença de nota é só efeito da régua, e o custo é de centavos.

**Depois da repontuação (mesmo dia):** mais dois ajustes.

3. **O juiz recebe o histórico do cliente.** Sem ele, chamava de "inventado" detalhe verdadeiro vindo do ruído
   (B1 caiu de 0,99 para 0,91 por isso). A rubrica agora diz que detalhe extra que está no histórico não tira nota.
   O custo do juiz sobe (~3,7 mil tokens a mais por chamada), mas ele só roda nos casos ambíguos.
4. **Ruído não toca tema que mudou no gabarito.** A sessão N098 tinha a clínica usando "Configurações > Estoque" depois
   do cancelamento. `gen_noise.py` ganhou `EXTRA_BANNED` (estoque na T2, filial na T3) e troca o modelo de conversa
   quando ele bate num tema proibido. Como o ruído mudou, B0 e B1 precisam rodar de novo (não dá para repontuar).
