# Fase 1 · AI Memory: análise, plano e relatório (2026-12-05 a 2026-12-07)

Fonte lida: `github.com/akitaonrails/ai-memory`, tag **v3.7.2** (commit `cceb659`, 2026-12-04), clonado só para leitura.
Docs lidos: `docs/ARCHITECTURE.md` (fluxo de dados, 27 ferramentas MCP, configuração), `docs/pt-BR/programmatic-memory.md`,
`docs/external-lifecycle.md`, `docs/temporal.md`, `docs/local-embeddings.md`, `docs/pt-BR/llm-providers.md`,
`docs/pt-BR/deploy.md`. Código conferido: `crates/ai-memory-hooks/src/synth.rs` (como a sessão vira página).
Nada foi instalado nem executado nesta etapa de análise. Resultados: seção "Fase 1 · Relatório", no fim.

## 1. O que é, em uma frase

Um binário Rust que guarda memória como um **wiki de arquivos markdown versionado em git** (a fonte da verdade) e mantém
um **SQLite derivado** para busca. Nasceu para agentes de código (Claude Code, Codex, Cursor...) que capturam a sessão por
hooks; para um agente nosso, o caminho é **MCP por HTTP** (`POST /mcp`, JSON-RPC), sem precisar de hooks.

## 2. Como funciona por dentro

### Escrita: duas portas

| porta | como entra | precisa de LLM? | para que serve |
|---|---|---|---|
| **Página direta** | `memory_write_page(workspace, project, path, body)` | não | anotação durável; "lembre disso" |
| **Ciclo de vida** | eventos `session-start`, `user-prompt-submit`, ..., `session-end` em `POST /hook/batch` | não para capturar; sim para consolidar | captura automática da sessão do agente |

Na porta de ciclo de vida, cada evento vira uma **observação** (linha no SQLite). No `session-end`, o servidor monta
`sessions/<id>.md` **por regras, sem LLM** (`synth.rs`): título = primeiro prompt, lista de prompts, arquivos tocados,
contagem de ferramentas. É um resumo pensado para sessão de **código**. A resposta do agente só entra se
`capture_assistant = true` **e** o cliente mandar um marcador específico de alguns harnesses (Claude Code, Codex...).

Com um provedor de LLM configurado, `memory_consolidate` reescreve esse resumo numa página melhor ou em várias
(`concepts/`, `decisions/`, `gotchas/`), e um agendador de "auto-improvement" revisa as sessões e propõe regras.

### Versão e tempo

Reescrever o mesmo `path` cria uma **nova versão** e marca a anterior como substituída (supersession). A busca devolve
só a versão atual, a não ser que se peça `include_superseded`. O tempo guardado é o **de ingestão** (quando o
ai-memory soube), não o tempo do mundo: o próprio `temporal.md` diz que extrair "quando o fato valia" exigiria confiar
num LLM para datar fatos, e isso fica de fora de propósito.

Consequência para a régua: as nossas 12 sessões têm datas de fevereiro a abril, mas vão ser gravadas todas hoje.
Se cada sessão for uma página, **nada é "substituído"**: o plano antigo (S01) e o novo (S06) convivem como duas páginas
atuais, e quem decide qual vale é o LLM que responde, lendo a data no texto (igual ao B1). A substituição só aconteceria
se alguém (a consolidação com LLM) reescrevesse uma página de "fatos do cliente".

### Busca: `memory_query`

Uma pergunta roda vários "fluxos" em paralelo e junta tudo por **RRF** (fusão por posição, a mesma ideia do híbrido do LAB01):

1. **FTS5** (palavras, BM25 do SQLite);
2. **entidades** (nomes do frontmatter `entities` da página);
3. **vizinhos no grafo** (links `[[...]]` entre páginas);
4. **vetor** (cosseno), se houver embedder;
5. **observações** (FTS nas observações cruas; cada sessão vota na sua página).

Depois aplica um peso de "autoridade" (regra, decisão e procedimento ganham de log episódico em empate) e, se nada casar,
devolve `raw_hits` das observações. Reranker opcional: local (cross-encoder em CPU) ou por LLM.

Detalhes que pesam no nosso teste:

- **O resultado traz trechos de ~24 palavras**, não a página. Para ter o texto, o agente chama `memory_read_page`
  (até 12 mil caracteres). O adaptador vai ter de fazer as duas chamadas.
- **O embedding padrão é o `all-MiniLM-L6-v2`, só inglês.** No LAB01 um modelo só-inglês em pergunta em português virou
  "BM25 disfarçado" (achado 14 do LAB01). Existe a opção local `multilingual-e5-small` (~470 MB, põe os prefixos
  `query:`/`passage:` sozinho). Vamos usá-la, e dá para medir as duas sem custo de API.
- `answer=true` faz o próprio ai-memory escrever a resposta com LLM. **Não vamos usar**: a resposta tem de vir do mesmo
  modelo e do mesmo prompt em todos os sistemas.

### Isolamento

O escopo é `workspace` + `project`. A busca filtra por escopo em todos os fluxos; o doc afirma que o voto das observações
"nunca cruza projetos". Só `global=true` e `memory_message_send` cruzam de propósito. Leitura com escopo ausente ou
parcial **falha fechada**. Há contas, tokens e permissão por projeto para multiusuário (não precisamos agora: um token).

## 3. Como pluga no nosso harness (LangGraph)

| régua | ai-memory |
|---|---|
| tenant (T1...T8) | `project` (um por cliente), `workspace = lab02` |
| agente (comercial, suporte) | mesmo projeto do cliente (as perguntas "entre agentes" exigem memória compartilhada); o agente vai no texto da página |
| `write_session(s)` | `memory_write_page(path="conversas/<id>.md", body=<cabeçalho com data, agente, título> + transcrição)` |
| `flush()` | nada a esperar no modo sem LLM; esperar a fila de embeddings |
| `recall(query, scope, k)` | `memory_query(query, workspace, project=tenant, limit=k)` → `memory_read_page` nos k primeiros → contexto |
| `usage()` | 0 de LLM no modo sem LLM; tokens do provedor no modo consolidado |

O nó `recall` do grafo continua igual; só o adaptador muda. Isso já é o "como plugar em agente de cliente": o agente
chama duas ferramentas MCP com o `project` do cliente, e a aplicação garante que o `project` vem do login, nunca do usuário.

## 4. Proposta: duas configurações, uma de cada vez

**1a · ai-memory sem LLM (primeiro).** Página por sessão + busca híbrida com `multilingual-e5-small` local.
Mede o **motor de busca** e o isolamento. Custo de API: só o do harness (resposta + juiz), como o B1 (~US$ 0,03).
Ablação grátis: rodar também com o MiniLM padrão e com `embedding_provider = none` (só FTS).

**1b · ai-memory com consolidação por LLM (depois, se fizer sentido).** É o que diferencia o ai-memory de um buscador:
reescrever sessões em páginas de conceito/decisão e substituir versão antiga. Antes de propor, preciso validar no código
como mandar as falas do agente pelo `/hook/batch` (a captura de resposta depende de marcador de harness) e estimar o
custo por sessão. Não invento esse caminho antes de ler.

## 5. Plano de instalação na VPS (para aprovação; você executa)

- Imagem oficial **`docker.io/akitaonrails/ai-memory:3.7.2`** (versão fixa, não `latest`).
- Projeto Compose próprio **`lab02-aimemory`**, pasta própria, volume próprio. Nada de mexer nos outros stacks
  da máquina, nada de prune.
- Porta **`127.0.0.1:49374`** só; acesso do harness local por túnel SSH (`ssh -L 49374:127.0.0.1:49374 chatbot`).
- Limites: **`cpus: 1.5`, `mem_limit: 1536m`** (o e5-small + SQLite cabem; ajusto depois de medir).
- `AI_MEMORY_AUTH_TOKEN` gerado na hora, guardado só no `.env` da VPS e no `.env` local (nunca nas notas nem no repo).
- `embedding_model = "multilingual-e5-small"`; **sem** provedor de LLM na 1a.
- Antes do compose: conferir RAM livre da VPS e o tamanho da imagem.

Eu preparo `infra/ai-memory/compose.yml`, `config.toml` e o passo a passo; você roda os comandos e me devolve a saída.

## 6. Riscos e dúvidas em aberto

- **Ecossistema grande** (~760 mil linhas, 27 ferramentas, 3.7.2 com mudanças frequentes): ler e fixar versão importa.
- **Decaimento/esquecimento** apaga páginas episódicas frias com o tempo. Numa rodada de minutos não deve pesar; confirmo
  na config antes de rodar.
- **Resumo por regras é para código.** Se a 1b usar o ciclo de vida sem a fala do agente, perde metade dos fatos
  (muitos estão na resposta do agente: "upgrade feito", "nova data 22/03").
- **Primeira subida baixa o modelo de embedding em segundo plano**, e a busca híbrida só liga no restart seguinte
  (`local-embeddings.md`). O roteiro de instalação precisa prever isso.

---

# Fase 1b · consolidação por LLM: investigação (2026-12-05)

Código lido (v3.7.2): `ai-memory-consolidate/src/consolidator.rs`, `prompts/{single,batch}_consolidate_system.md`,
`ai-memory-hooks/src/assistant_capture.rs`, `ai-memory-core` (`ObservationKind`, `AgentKind`), seção `[consolidation]`,
`[auto_improve]`, `[profile]` e tabela `session_consolidation_jobs` do `ARCHITECTURE.md`, `.env.production.example`.

## Como a consolidação funciona

1. **Ela não lê páginas, lê observações.** `memory_consolidate(session_id)` pega o log de observações da sessão
   (eventos de hook) e manda ao LLM. A página que gravamos com `memory_write_page` na 1a **não serve de entrada**.
   Logo a 1b precisa gravar pela porta de ciclo de vida (`POST /hook/batch`).
2. **A fala do agente só entra por um protocolo específico.** No evento `stop`, o corpo leva
   `"_ai_memory_assistant": {"version": 1, "excerpt": "<fala>"}`, a URL leva `&capture_assistant=1`, o servidor precisa
   de `capture_assistant = true`, e o `agent` tem de ser um dos 5 harnesses com captura verificada
   (`claude-code`, `codex`, `opencode`, `pi`, `antigravity-cli`). Não existe agente "genérico". O excerto é cortado em
   2.000 bytes (as nossas falas cabem). A fala do cliente vai em `user-prompt-submit` (`prompt`).
3. **Dois modos de saída.** Página única: reescreve `sessions/<id>.md`. Lote (`multi_page=true`): 1 a 5 páginas
   (`concepts/`, `decisions/`, `gotchas/`, `_rules/`), além da página da sessão.
4. **Onde um fato muda de valor: `_slots/`.** O lote recebe o estado atual das páginas `_slots/*.md` (fixadas, "memória
   de trabalho") e pode reescrevê-las. `slot_kind: state` é mutável; `invariant` só muda com contradição explícita.
   Uma página `_slots/cliente.md` com plano, lojas, contato e canal, reescrita sessão a sessão, é o mecanismo nativo
   para "plano Básico → Pro" virar substituição de verdade (versão antiga marcada como superada).
   O modelo **não vê o corpo** das outras páginas de conceito, só os títulos; por isso fora dos slots ele cria páginas
   novas em vez de corrigir as antigas.
5. **O prompt é de engenharia de software.** "You are the maintainer of a Karpathy-style LLM wiki for a software
   engineer... one coding-agent session". Para atendimento ao cliente, o recurso documentado é a página
   `_prompts/consolidation.md` do projeto: preferências (até 2.000 caracteres) anexadas como dado não confiável,
   que orientam estilo e ênfase mas não podem mudar as regras.
6. **Tempo.** As observações recebem o horário de ingestão (hoje). A data da conversa (fev-abr) só chega ao LLM se
   estiver no texto. Vamos prefixar a primeira fala: `[S06 · 2026-03-02 · agente comercial]`.

## O que liga sozinho quando um LLM é configurado (e gasta)

| recurso | padrão | na 1b |
|---|---|---|
| consolidação no `session-end` | desligada (`AI_MEMORY_CONSOLIDATE_ON_SESSION_END`) | desligada; chamamos `memory_consolidate` à mão, em ordem de data |
| auto-improvement agendado | **ligado**, de hora em hora | desligar (`[auto_improve.scheduler] enabled = false`) |
| perfil entre projetos | `auto` = ligado em servidor de um usuário, usa LLM | desligar (`[profile] enabled = false`) |
| lint por LLM, dream, reranker por LLM, `answer=true` | desligados | continuam desligados |
| limites por chamada | entrada 100 mil tokens, saída **32 mil** | entrada 20 mil, saída 4 mil |

**Não há teto de gasto no servidor.** O teto vai no harness (ler o consumo do provedor depois de cada consolidação e
parar ao passar do limite) e, como rede de segurança, numa chave da OpenAI só para isso, com limite no projeto.

## Estimativa de custo (gpt-6-luna, 0,10/0,50 por 1M tokens, conferir no dia)

Por sessão: prompt de sistema ~2 mil tokens + esquema e cabeçalhos ~1 mil + observações ~150-400 + slots e títulos
~300-800 ≈ **3,5 mil de entrada**; saída do lote ~1-1,5 mil (mais raciocínio, se houver).
112 sessões ≈ 400 mil de entrada e 170 mil de saída ≈ **US$ 0,04 + US$ 0,09 ≈ US$ 0,13**. Com a parte fixa do prompt
em cache, menos. Mais a régua (resposta + juiz, ~US$ 0,02). **Total esperado ≈ US$ 0,15 (R$ 0,90); teto proposto
US$ 0,50.** Sem ruído (12 sessões): ~US$ 0,03.

## Plano 1b (para aprovação)

1. VPS: `config.toml` montado só-leitura em `/data/config.toml` (capture_assistant, auto-improve e perfil desligados,
   limites de token) + `AI_MEMORY_LLM_PROVIDER=openai`, `AI_MEMORY_LLM_MODEL=gpt-6-luna` e `OPENAI_API_KEY` no `.env`
   da VPS. Testar com `ai-memory llm-test` antes de tudo (gasto de centavos).
2. Adaptador `ai_memory_llm`: por sessão, `/hook/batch` com `session-start`, pares `user-prompt-submit`/`stop`,
   `session-end` (agent `claude-code`, `extension=lab02`); depois `memory_consolidate(multi_page=true)` em ordem de
   data, por cliente. Antes, gravar `_prompts/consolidation.md` em cada projeto (orientação de domínio: atendimento,
   manter `_slots/cliente.md` com o estado atual). Busca igual à 1a, com `pin_first=true` para trazer os slots.
3. Smoke 1b com 2 sessões de um cliente (centavos): conferir que a fala do agente entrou, que o slot nasceu e foi
   reescrito, e ler o consumo no `/admin/metrics`.
4. Régua v1 com ruído (teto US$ 0,50) e sem ruído.

## Riscos

- **Fingir ser o Claude Code** (`agent=claude-code`) é o único jeito documentado de mandar a fala do agente. É uma
  limitação real para quem quer plugar o ai-memory num agente de atendimento: vale como achado.
- O modelo pode não criar o slot, ou criar páginas demais. O smoke de 2 sessões responde isso antes de gastar.
- Resultado depende das preferências escritas em `_prompts/consolidation.md`. Vamos registrar o texto exato.

---

# Fase 1 · Relatório: AI Memory v3.7.2 na régua v1 (2026-12-07)

## Resumo

- **Sem LLM (1a), o AI Memory empatou com o histórico completo**: 0,950 contra 0,961, com 62% menos contexto, zero
  vazamento entre 8 clientes e zero custo de API na ferramenta.
- **Com consolidação por LLM (1b), ficou pior**: 0,867 com a busca de fábrica, 0,911 com a busca filtrada (1b').
  Custou ~US$ 0,10 por 112 conversas e deixou a gravação ~15× mais lenta (7–10 s por conversa).
- A perda da 1b tem duas metades: **busca** (o ranking de fábrica pune páginas de sessão e premia "conhecimento",
  pensado para agente de código) e **compressão** (o resumo do LLM joga fora detalhes que depois são perguntados).
- Para atendimento ao cliente com histórico pequeno por cliente, **a 1a é a configuração recomendada**.

## O que rodamos

| config | escrita | busca | LLM na ferramenta |
|---|---|---|---|
| **1a** | `memory_write_page`: 1 página por conversa, transcrição crua | `memory_query` (FTS5 + entidades + grafo + vetor e5 + observações, RRF) + `memory_read_page` nos k=8 | nenhum |
| 1a MiniLM / só FTS | igual | embedding só-inglês / sem vetor | nenhum |
| **1b** | eventos de hook (`/hook/batch`) + `memory_consolidate(multi_page)` com instruções de domínio | `memory_query(pin_first)`: slot fixado + ranking de fábrica | gpt-6-luna |
| **1b'** | a mesma memória da 1b (reuso do workspace) | slot + `memory_query(path_prefix="sessions/")`, 8 itens | (reuso) |

Régua v1 congelada (hash `f4efc40ec7e6661a`): 30 perguntas × 3 repetições, 8 clientes, 12 conversas roteirizadas
+ 100 de ruído, mesmo modelo de resposta e mesmo juiz em todos os sistemas.

## Resultados

**Com ruído** (é o que mede busca; sem ruído, k=8 traz tudo de cada cliente):

| sistema | acerto | 100% certas | recall do fato | vazamento | contexto (car.) | recall p50 | gravação | custo resposta+juiz | custo ferramenta |
|---|---|---|---|---|---|---|---|---|---|
| B0 (sem memória) | 0,167 | 0,167 | 0 | 0 | 0 | — | — | US$ 0,034 | 0 |
| **1a e5** | **0,950** | 0,922 | 0,98 | **0** | 4.876 | 3,75 s | 0,46 s | US$ 0,021 | **0** |
| 1a MiniLM | 0,950 | — | 0,98 | 0 | 4.933 | 2,78 s | 0,46 s | US$ 0,023 | 0 |
| 1a só FTS | 0,961 | — | 1,0 | 0 | 5.011 | 3,58 s | 0,46 s | US$ 0,018 | 0 |
| 1b fábrica | 0,867 | 0,844 | 0,80 | 0 | 4.256 | 2,59 s | 7,5 s | US$ 0,026 | US$ 0,0995 |
| 1b' busca filtrada | 0,911 | 0,889 | 0,94 | 0 | 5.071 | 2,36 s | (reuso) | US$ 0,023 | (reuso) |
| B1 (histórico completo) | 0,961 | 0,944 | 1,0 | 0 | 12.962 | — | — | US$ 0,025 | 0 |

**Sem ruído:** 1a 1,0 · 1b 0,972 · 1b' 0,961 · B1 1,0.

Variação: com 30 perguntas × 3 repetições, diferenças até ~0,02 não são conclusivas (o juiz errou pelo menos uma nota
na 1b', achado 59). As diferenças da 1b (−0,08) e da 1b' (−0,04) para a 1a são maiores que isso e têm causa rastreada.

## Por que a 1b perdeu

1. **O ranking pune páginas de sessão.** `retrieval_tuning.rs`: kind `session` −0,15 e tier `episodic` −0,08 (×0,77),
   sem ajuste para desligar (só o roteamento por "última sessão"/"last time" devolve o peso). Na pergunta do desconto,
   todas as páginas `concepts/` e `gotchas/` vieram antes de todas as `sessions/`; a página certa ficou em 11º com k=8.
2. **O ruído virou "conhecimento".** A consolidação tem taxonomia de software e promoveu rotinas de ruído a `concepts/` e
   `gotchas/`, que pesam mais. Em um cliente: 24 páginas de sessão, 13 `concepts/`, 3 `gotchas/`, 1 `_rules/`.
3. **O slot de estado ficou velho.** `_slots/cliente.md` é reescrito inteiro a cada consolidação e o LLM nem sempre o
   atualizou (a clínica parou na contratação; faltou a remarcação e a renegociação). Como vem fixado em 1º, o modelo de
   resposta confiou nele e respondeu "não há registro".
4. **Compressão perde detalhe.** Mesmo com a página certa no contexto: sobrenome do contato, "o Básico inclui NFS-e",
   "quem fechou o contrato". Na 1a, a conversa crua tinha tudo isso. O resumo não sabe o que vai ser perguntado.

O 1b' isola a busca: mesma memória, só a busca filtrada. Ele recuperou metade da perda (0,867 → 0,911; entre agentes
0,25 → 0,75). O que sobrou é compressão (item 4) e uma paráfrase difícil ("melhor horário para ligar" contra "liguem
depois das 14h").

## O que funcionou bem

- **Isolamento**: zero vazamento em todas as rodadas, inclusive nas perguntas-isca. O escopo `workspace` + `project`
  falha fechado.
- **Substituição de fato no slot**, quando acontece: Básico → Pro, WhatsApp → e-mail, Marcos → Juliana, com os valores
  antigos movidos para "informações anteriores".
- **Custo e telemetria previsíveis**: US$ 0,0009 por conversa consolidada, igual à estimativa; o servidor conta os
  tokens por carga em `/admin/status`.
- **Configuração por ambiente**: tudo da 1b coube em variáveis `AI_MEMORY_*` (`__` desce um nível), sem `config.toml`.

## Como plugar num agente LangGraph de cliente

O grafo não muda: um nó `recall` antes de responder e `write_session` depois da conversa (`src/adapters/base.py`).
Trocar a ferramenta é trocar o adaptador.

**Receita recomendada (1a):**

1. Servidor `akitaonrails/ai-memory` com versão fixa, embedding local (`multilingual-e5-small` se houver idioma misto;
   para PT com PT, até só FTS funciona), porta em `127.0.0.1`, token Bearer.
2. `project` = cliente (tenant), tirado do login pela aplicação, nunca do texto do usuário. `workspace` = ambiente.
3. Ao fim da conversa: `memory_write_page(workspace, project, path="conversas/<id>.md", title, body)`, com data, agente
   e cliente no cabeçalho (o LLM que responde usa as datas para escolher o fato mais novo).
4. Antes de responder: `memory_query(workspace, project, query, limit=k)` e `memory_read_page` em cada hit (a busca só
   devolve trechos de ~24 palavras). Ler em paralelo e perto do servidor: o p50 de 3,75 s aqui era quase todo túnel.
5. Instruir o modelo de resposta a dizer "não há registro" quando o contexto não tiver o fato (a busca não tem piso de
   similaridade e sempre devolve algo).

**Se precisar de consolidação (histórico grande demais para buscar cru):**

- As conversas têm de entrar como eventos de hook, fingindo ser um agente de código (`agent=claude-code`), com
  `capture_assistant` ligado no servidor E na URL, senão a fala do agente se perde.
- Use UUID próprio como id de sessão e passe-o ao `memory_consolidate` (a ferramenta não recebe `project`).
- Mande `instructions` de domínio (até 2.000 caracteres) e peça um slot de estado; exija datas absolutas.
- **Filtre a busca** (`path_prefix`, `kind`, `tier`): o ranking de fábrica é para agente de código.
- Desligue o que gasta em segundo plano (`AUTO_IMPROVE__SCHEDULER__ENABLED=false`, `PROFILE__ENABLED=false`) e
  controle o teto do lado do cliente: o servidor não tem limite de gasto.

## Limites deste teste

- Cenário pequeno por cliente (até 5 conversas roteirizadas + ruído). Não estressa o caso em que a consolidação deveria
  brilhar: anos de histórico que não cabem nem no k.
- Uma única configuração de instruções de consolidação; um prompt melhor pode melhorar o slot.
- Latência medida por túnel SSH: compara rodadas entre si, não com produção.
- 30 perguntas: bom para achar mecanismos, fraco para separar sistemas a menos de ~0,02.

## Gasto da Fase 1

Fase 1a ~US$ 0,08 (só resposta e juiz). Fase 1b ~US$ 0,19 (consolidação US$ 0,11 + resposta e juiz), de um teto de
US$ 0,50. Total ~US$ 0,27 (R$ 1,62).

Achados detalhados, numerados para o artigo: `docs/achados.md`, achados 17–60.
