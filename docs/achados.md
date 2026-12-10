# LAB02 · Achados numerados

Notas de laboratório na ordem em que apareceram (problemas, erros, acertos, decisões e números). Matéria-prima dos relatórios das fases e do artigo. Cópia da seção "Achados para o artigo" das notas internas; números citados nos relatórios como "achado N".


Matéria-prima do artigo final (padrão do LAB01): problemas, erros, acertos, decisões e números, na ordem em que aparecem.
Escrever cada achado com o número que o sustenta e onde ele está (arquivo, rodada).

**Fase 0 · desenho e dataset**

1. **Corpus pequeno demais engana.** As 12 sessões roteirizadas somavam ~2,4 mil tokens: o histórico completo (B1) cabia
   inteiro no prompt e nenhuma memória teria o que filtrar. Solução: 100 sessões de ruído geradas (~15 mil tokens).
2. **Ruído também precisa de gabarito.** Iscas parecidas demais viraram fatos: "10% por 12 meses" do pet shop casava
   com o desconto da clínica. As iscas passaram a ser parecidas, não iguais ("10% por 1 ano"), e o gerador recusa
   qualquer sessão que satisfaça as keywords de um fato.
3. **Comparar por palavra inteira.** Sem isso, o plano "Pro" casava com "problema". A régua compara sem acento, sem
   maiúscula e por palavra inteira.
4. **Mesmo com ruído, o B1 ainda cabe na janela** (~3 a 4 mil tokens por cliente). A vantagem de custo e latência da
   memória só aparece com volume: fica para a extensão de escala (`gen_noise.py --core 200`).

**Fase 0 · 1ª rodada real (2026-12-04, gpt-6-luna, 3 repetições, com ruído)**

| | acerto | vazamento | contexto médio | custo real |
|---|---|---|---|---|
| B0 sem memória | 0,189 | 0 | 0 | US$ 0,009 (R$ 0,05) |
| B1 histórico completo | 0,989 | 0 | ~12,9 mil caracteres (~3,7 mil tokens) | US$ 0,018 (R$ 0,11) |

5. **O cache da OpenAI derrubou o custo do B1 para um terço da estimativa.** 223 mil dos 340 mil tokens de entrada vieram
   do cache: o histórico do cliente é o mesmo começo de prompt em toda pergunta. Isso pesa a favor do "manda tudo" em
   volume pequeno.
6. **Latência do B0 (p50 ~43 s) foi rede, não modelo.** A do B1 foi ~1,1 s p50 e 2,1 s p95. Latência precisa de
   repetição em outro momento antes de entrar no artigo.
7. **Erro da régua: falso acerto por abstenção.** A Q21 aceitava "não", e "Não há registro sobre o estoque" (B0) levou
   nota 2 sem juiz. Correção: toda abstenção em pergunta respondível vai ao juiz, e a Q21 exige uma forma de "cancelar".
8. **Erro da régua: o juiz não sabia quem perguntava.** Deu 0 a "Não há registro do CNPJ da Oficina Torque", dizendo que
   "Oficina Torque" era inventado. Correção: o juiz recebe o nome do cliente.
9. **Erro da régua: o juiz não conhecia o histórico.** Na repontuação, chamou de "inventado" o que era verdade no ruído
   (Lúcia do financeiro, a data da 3ª loja). B1 caiu de 0,99 para 0,91 por isso. Correção: o juiz recebe o histórico do
   cliente como verdade, e detalhe extra que está nele não tira nota.
10. **Erro do dataset: o ruído contradizia o gabarito.** A sessão gerada N098 tinha a clínica ativando uma função em
    "Configurações > Estoque" em 09/04, depois do cancelamento do módulo (20/03). O B1 percebeu e respondeu com ressalva.
    Correção: ruído não toca tema que mudou no gabarito, e o gerador troca o modelo de conversa.
11. **Lição: rodar piso e teto antes das ferramentas testa a régua.** Os 4 erros acima só apareceram com respostas reais,
    e ainda custaram menos de US$ 0,04. Sem isso, eles iriam distorcer a nota das 3 ferramentas.
12. **Repontuar em vez de rodar de novo.** `scripts/rescore.py` refaz só a nota com as mesmas respostas: a diferença
    é só efeito da régua, e custou US$ 0,01 nas duas rodadas.

**Fase 0 · linha de base v1 (2026-12-05, régua congelada)**

| | acerto | vazamento | resposta velha | contexto médio | latência resposta p50/p95 | custo real |
|---|---|---|---|---|---|---|
| B0 sem memória | 0,167 | 0 | 0 | 0 | 0,8 s / 1,2 s | US$ 0,034 (R$ 0,20) |
| B1 histórico completo | 0,961 | 0 | 0 | ~13 mil caracteres (~3,7 mil tokens) | 1,0 s / 1,9 s | US$ 0,025 (R$ 0,15) |

13. **Com a régua corrigida, os erros que sobraram no B1 são do modelo, não da régua.** Q13 e Q14 (nota 1) omitem parte
    da resposta (a TP-20 foi para Vila Nova; a renegociação não mudou a data). Q02 (nota 0, 2 de 3 repetições): o ruído
    trouxe outro funcionário (Sandro, mecânico) e o modelo respondeu "não há registro de quem é o contato principal",
    mesmo com Rogério no histórico. Ruído atrapalha até quem tem o histórico inteiro.
14. **O B0 acerta 0,167, e isso é o certo:** as 4 perguntas sem resposta mais a Q24 (oficina nunca teve problema de
    impressora). É o piso: qualquer memória que fique perto disso não está ajudando.
15. **O juiz com histórico encareceu o B0, não o B1.** No B0 quase toda resposta vai ao juiz (87 de 90), e cada chamada
    leva ~3,7 mil tokens de histórico: US$ 0,034. No B1 o juiz rodou ~26 vezes e o cache segurou o custo em US$ 0,025.
    Custo total da Fase 0 em API: ~US$ 0,10 (R$ 0,60).
16. **Latência da 1ª rodada era rede:** o B0 repetido deu 0,8 s p50 (antes 43 s). Confirma o achado 6.

**Fase 1 · AI Memory, análise do código (v3.7.2)**

17. **O embedding padrão do AI Memory é só inglês** (`all-MiniLM-L6-v2`). Para PT-BR há o `multilingual-e5-small` local.
    Repete o achado 14 do LAB01: o padrão de uma ferramenta pode decidir o resultado num idioma que não é o dela.
18. **O resumo automático da sessão é feito para agente de código** (`synth.rs`): primeiro prompt como título, prompts,
    arquivos tocados, contagem de ferramentas. A fala do agente só entra com `capture_assistant` e marcador de harness.
    Para atendimento ao cliente, onde metade dos fatos está na resposta do agente, a captura nativa perde informação.
19. **O tempo é de ingestão, não do mundo** (`temporal.md`, decisão explícita de não pedir a um LLM para datar fatos).
    Sem consolidação, "plano Básico" e "plano Pro" convivem como páginas atuais, e quem escolhe é o LLM que responde.
20. **A busca devolve trechos de ~24 palavras.** Para ter o texto é preciso uma segunda chamada (`memory_read_page`).
    Isso entra no custo de latência do adaptador.
21. **A imagem oficial já traz o embedding local** (feature `local-embeddings` é padrão no crate `ai-memory-llm`), mas
    **baixa o modelo na primeira subida e só liga a busca por vetor no restart seguinte**. Quem sobe e testa na hora
    está medindo só FTS sem saber.
22. **O e5 trunca em 512 tokens**: página maior só tem o começo no vetor (o FTS vê tudo). As nossas conversas cabem.
23. **Instalação real (2026-12-05):** subiu em segundos; o e5 (470 MB) baixou em ~1 min; após o restart o log confirma
    `embedder enabled ... multilingual-e5-small dim=384`. Contêiner parado: 797 MB de RAM (52% do limite de 1,5 GB).
    Um cliente SSH (MobaXterm) perdeu a saída na tela no meio da sessão; aba nova resolveu. Nada a ver com o servidor.
24. **Smoke pelo túnel:** escrita ~400-500 ms por página (git commit + embedding), busca ~480 ms com 5 fluxos ativos
    (fts, entity, vector, graph, observation), isolamento OK. **O fluxo de vetor não tem piso de similaridade**: uma
    pergunta sem nada a ver ainda devolve a página mais próxima (a doc avisa). Para as perguntas sem resposta, isso
    significa contexto sempre cheio de páginas do próprio cliente, e quem precisa dizer "não há registro" é o LLM.

**Fase 1a · AI Memory sem LLM, régua v1 com ruído (2026-12-05, `results/ai_memory/20261205-004048`)**

| | acerto | 100% certas | recall do fato | vazamento | contexto médio | recall p50/p95 | custo |
|---|---|---|---|---|---|---|---|
| B0 | 0,167 | 0,167 | 0 | 0 | 0 | 0 | US$ 0,034 |
| **AI Memory 1a** | **0,950** | 0,922 | 0,98 | **0** | **4.876 caracteres** | 3,75 s / 4,11 s | US$ 0,021 (R$ 0,12) |
| B1 | 0,961 | 0,944 | 1,0 | 0 | 12.962 caracteres | 0 | US$ 0,025 |

25. **Sem LLM nenhum, o AI Memory empatou com o histórico completo**: 0,95 contra 0,96 (diferença de 1 pergunta em 30,
    dentro do ruído de 3 repetições) com **62% menos contexto** e custo de resposta 18% menor. Zero vazamento entre 8
    clientes, inclusive nas 5 perguntas-isca de isolamento. Fato atualizado: 1,0 (o LLM escolheu a versão mais nova lendo
    as datas nas páginas, já que a ferramenta não substitui nada sem consolidação).
26. **Onde perdeu foi na busca, por causa do ruído.** Q15 ("o que já tratamos?", clínica): a conversa do CSV (S04) não
    entrou nas 8 páginas; vieram rotinas no lugar (recall 0,5). Q02 ("com quem eu falo?"): a conversa de onboarding (S05)
    não veio; o modelo ficou com Rogério e Sandro sem saber quem é o contato (mesmo erro do B1, que tinha tudo).
    Pergunta ampla de resumo é o ponto fraco de quem traz k páginas.
27. **A busca é rápida, a leitura não.** `recall` p50 3,75 s = 1 `memory_query` + 8 `memory_read_page` em série pelo
    túnel SSH (~0,4 s cada). A busca devolve só trechos de 24 palavras, então o adaptador precisa ler cada página. Em
    produção, no mesmo datacenter e com leitura em paralelo, isso cai muito; vale medir antes de concluir.
28. **Custo da ferramenta: zero de API.** 1.732 chamadas MCP na rodada; gravar as 112 conversas levou ~0,46 s cada.
29. **Sem ruído o teste não distingue memória de histórico completo.** Cada cliente tem no máximo 5 conversas roteirizadas
    e o `k` é 8: a busca devolve tudo, e o contexto (3.493 caracteres) é idêntico ao do B1 sem ruído. Acerto 1,0.
    Com ruído, a memória cai para 0,95. Confirma a decisão de pôr ruído na v1: sem ele, a régua não mede busca nenhuma.
    Recall sem ruído: 2,2 s p50 (menos páginas para ler, o que reforça o achado 27).

**Fase 1a · ablação de embedding (com ruído, 3 repetições)**

| configuração | acerto | recall do fato | erros (pergunta: repetições) | contexto | recall p50 | custo |
|---|---|---|---|---|---|---|
| e5 multilíngue (híbrido) | 0,950 | 0,98 | Q02 ×3, Q15 ×3, Q16 ×1 | 4.876 | 3,75 s | US$ 0,021 |
| MiniLM só-inglês (híbrido) | 0,950 | 0,98 | Q02 ×3, Q15 ×3, Q16 ×1, Q25 ×1 | 4.933 | 2,78 s | US$ 0,023 |
| só FTS (sem vetor) | 0,961 | 1,0 | Q17 ×3, Q16 ×1 | 5.011 | 3,58 s | US$ 0,018 |

30. **Aqui o embedding não fez diferença.** As três configurações ficam dentro da variação (0,95 a 0,96), e a só-palavras
    empatou ou ganhou. Diferente do LAB01, pergunta e memória estão no mesmo idioma (PT), então a busca por palavras
    funciona bem; o problema do LAB01 era pergunta PT contra documento EN. Refina o achado 17: o padrão só-inglês é risco
    em corpus cruzado de idioma, não em corpus PT com pergunta PT.
31. **Cada configuração erra perguntas diferentes, e isso explica o híbrido.** Com vetor, a fusão puxou conversas de rotina
    parecidas e perdeu S04/S05 (Q15 "o que já tratamos?", Q02 "com quem eu falo?"). Só com palavras, perdeu a S06 em
    Q17 ("o que mudou desde o onboarding?"): a S06 fala "upgrade" e "terceira loja", não "mudou". É o mesmo padrão do
    LAB01 (palavras acertam termo exato e erram paráfrase; vetor faz o contrário). Com 30 perguntas não dá para dizer
    qual é melhor.
32. **O "recall do fato" pode ser enganado.** Em Q17 (só FTS) a métrica deu 1,0 sem a S06 no contexto, porque a S09 repete
    o histórico e casa as keywords. Para o artigo: a métrica de recall por palavras-chave é um teto, e a nota do juiz é
    que mostra o erro.
33. **A latência do recall variou de 2,8 s a 3,8 s entre rodadas iguais em número de chamadas**: é a rede do túnel, não a
    ferramenta. Para comparar latência entre ferramentas, medir do mesmo lugar e na mesma janela.

**Fase 1b · consolidação por LLM, investigação do código**

34. **A consolidação não lê páginas, lê observações de hook.** O que gravamos com `memory_write_page` na 1a não pode ser
    consolidado. Para usar o recurso que diferencia o AI Memory, é preciso alimentar pelo ciclo de vida (`/hook/batch`).
35. **A fala do agente só entra fingindo ser um harness de código.** A captura exige `agent` = claude-code, codex,
    opencode, pi ou antigravity-cli, marcador `_ai_memory_assistant` versão 1 e opt-in duplo. Não há agente genérico.
    Para um agente de atendimento próprio, isso é atrito real de integração.
36. **O prompt de consolidação é de engenharia de software** ("wiki for a software engineer... coding-agent session").
    A saída documentada é `_prompts/consolidation.md` por projeto (até 2.000 caracteres, tratado como dado).
37. **Substituição de fato só acontece nos `_slots/`.** O lote vê o estado atual dos slots e pode reescrevê-los; das
    outras páginas vê só o título, então tende a criar páginas novas em vez de corrigir antigas.
38. **Ligar um LLM liga gastos em segundo plano**: auto-improvement de hora em hora e perfil entre projetos vêm ligados,
    saída padrão de até 32 mil tokens por consolidação, e não há teto de gasto no servidor.
39. **Tudo da 1b se configura por variável de ambiente**: o servidor lê `AI_MEMORY_*` e `__` desce um nível
    (`AI_MEMORY_AUTO_IMPROVE__SCHEDULER__ENABLED=false`). Não foi preciso montar `config.toml`. Dream, lint por LLM e
    auto-fim de sessão já vêm desligados; só auto-improvement e perfil vêm ligados.
40. **`memory_consolidate` não recebe workspace/project**: sem `session_id` ele usa o "projeto ativo" do chamador
    (arriscado com vários clientes). Saída: gerar um UUID nosso como id da sessão nos hooks; o servidor usa o próprio
    valor quando já é UUID (`SessionId::from_native`), então sabemos qual sessão consolidar.
41. **O campo `instructions` do `memory_consolidate` substitui a página `_prompts/consolidation.md` por chamada**
    (2.000 caracteres, tratado como dado). Usamos ele para trocar o domínio e pedir o slot `_slots/cliente.md`,
    sem depender de gravar páginas especiais. Os hooks aceitam `occurred_at` (data histórica da conversa).
42. **Colar vários comandos com `read -s` engole a linha seguinte**: o `.env` ficou com duas `OPENAI_API_KEY`.
    E o `llm-test` rodado 1 s depois do `up -d` falha com "connection refused" (servidor ainda em `health: starting`).
    Lição para o guia: comando interativo sozinho, e esperar `healthy`.
43. **Smoke 1b (S01 + S06 da padaria): funcionou.** A fala do agente entrou no evento `stop` (opt-in duplo + agente
    `claude-code`). Cada consolidação escreveu 2 páginas (sessão + `_slots/cliente.md`) em ~9 s, por ~US$ 0,0011
    (≈ 5,7 mil tokens de entrada e 1 mil de saída). Projeção para 112 conversas: ~US$ 0,12, igual à estimativa.
44. **O slot fez substituição de verdade**: depois da S06 diz Pro, 3 lojas, e-mail, contato Juliana, e moveu os
    valores antigos (Básico, WhatsApp, Marcos) para "Informações anteriores". Mas escreveu "a partir de **hoje**" e
    perdeu a data absoluta, mesmo com a instrução pedindo data. Reforcei a instrução ("datas sempre AAAA-MM-DD,
    nunca hoje") antes da régua.
45. **O LLM copia o UUID da sessão para o caminho da página e pode errar**: na S01 escreveu
    `sessions/d9242c7e-f5b5-…` para a sessão `d9242c7e-fe5b-…` (dois caracteres trocados). Resultado: a página do
    LLM ficou num caminho "órfão" e a página heurística (só os prompts do cliente, sem a fala do agente) continuou
    viva ao lado, ocupando lugar no top-k. O servidor não valida esse caminho. O adaptador agora conta quantas
    vezes acontece (`session_path_ok`). Candidato a issue no projeto.
46. **A página heurística de sessão não tem a fala do agente**: lista só os prompts ("5 prompts, over 11m").
    Sem consolidação, quem usa hooks só recupera metade da conversa.

**Fase 1b · AI Memory com consolidação por LLM (gpt-6-luna), régua v1, 3 repetições (2026-12-07)**

| | acerto | 100% certas | recall do fato | vazamento | contexto | recall p50 | gravação | custo resposta+juiz | custo consolidação |
|---|---|---|---|---|---|---|---|---|---|
| 1a com ruído | 0,950 | 0,922 | 0,98 | 0 | 4.876 | 3,75 s | 0,46 s/conversa | US$ 0,021 | 0 |
| **1b com ruído** | **0,867** | 0,844 | 0,80 | 0 | 4.256 | 2,59 s | 7,5 s/conversa | US$ 0,026 | US$ 0,0995 (595k entrada, 80k saída) |
| 1b sem ruído | 0,972 | 0,967 | 1,0 | 0 | 4.215 | 2,39 s | 10,1 s/conversa | US$ 0,016 | US$ 0,0127 |
| **1b' com ruído** (slot + busca só em `sessions/`) | **0,911** | 0,889 | 0,94 | 0 | 5.071 | 2,36 s | (reuso) | US$ 0,023 | (reuso) |
| 1b' sem ruído | 0,961 | 0,956 | 1,0 | 0 | 3.522 | 1,68 s | (reuso) | US$ 0,014 | (reuso) |
| B1 com ruído | 0,961 | 0,944 | 1,0 | 0 | 12.962 | 0 | 0 | US$ 0,025 | 0 |

Gasto total da 1b até aqui: ~US$ 0,156 (R$ 0,94) de um teto de US$ 0,50. Zero caminho com UUID errado nas 124 consolidações
da régua (o erro do smoke foi raro). Com ruído: 209 páginas para 112 conversas; em T2 ficaram 24 `sessions/`, 13 `concepts/`,
3 `gotchas/`, 1 `_rules/` e 1 `_slots/`.

47. **Com LLM, o AI Memory ficou PIOR que sem LLM** (0,867 contra 0,950), e pior que o histórico completo. A perda está
    toda em `entre_agentes` (0,25): Q18 (desconto de 10%), Q19 (ligar depois das 14h) e Q21 (estoque cancelado), as três
    erradas nas 3 repetições, todas com "não há registro".
48. **Causa 1, a busca: o AI Memory pune as páginas de sessão por padrão.** `retrieval_tuning.rs`: kind `session` −0,15 e
    tier `episodic` −0,08 (×0,77). Na consulta de Q18 (`explain`), TODAS as páginas `concepts/` e `gotchas/` vieram antes
    de TODAS as `sessions/`, independentemente do assunto. A página certa ("S10: clínica cancela estoque e recebe desconto")
    existe e é a 1ª das sessões, mas ficou em 11º e o k é 8. A penalidade só sai quando a pergunta tem marcador de "sessão
    passada" ("last time", "última sessão"; `query_intent`, desligado por padrão), e não há ajuste para removê-la. Faz sentido
    para agente de código ("a regra vale mais que o diário"), mas no atendimento o fato do cliente MORA na conversa.
49. **Causa 2, o ruído vira "conhecimento" com mais autoridade.** A consolidação de fábrica tem taxonomia de software
    (`concepts/`, `gotchas/`, `_rules/`). Ela promoveu as rotinas de ruído (sangria, CSV, backup) a páginas `concepts/` e
    `gotchas/`, que pesam mais que as sessões. O ruído não só disputa espaço: ele ganha a disputa.
50. **Causa 3, o slot não acompanhou.** O `_slots/cliente.md` de T2 parou na contratação (S03) mais detalhes de ruído:
    não tem a implantação remarcada (S07, 22/03) nem a renegociação (S10, 10% e estoque cancelado). O de T1 parou na S06 e não
    tem o "ligar depois das 14h". O slot é reescrito por inteiro a cada consolidação e o LLM nem sempre o atualiza: o estado
    fica velho e, como vem fixado em 1º lugar (`pin_first`), o modelo de resposta confia nele e diz "não há registro".
51. **Sem ruído, a 1b chega a 0,972**, porque as poucas páginas cabem no k. O único erro (Q26, 2 de 3) é perda na
    compressão: o resumo trocou "Marcos fechou o contrato" por "Marcos tratou do início do uso". O juiz deu nota diferente
    (0 e 2) para respostas quase iguais: ruído do juiz em caso de fronteira.
52. **Custo e tempo da consolidação batem com a estimativa**: US$ 0,0009 por conversa e 7–10 s cada (a gravação das 112
    conversas levou ~15 min, contra ~1 min na 1a). O recall ficou mais rápido (2,6 s contra 3,75 s) porque as páginas
    consolidadas são menores.

56. **1b': mudar só a busca recuperou metade da perda** (0,867 → 0,911, mesma memória). `entre_agentes` subiu de 0,25
    para 0,75: Q18 e Q21 passaram a acertar 3 de 3 (a página da S10 entrou). Confirma que a penalidade das páginas de
    sessão + o ruído promovido a `concepts/`/`gotchas/` eram a causa principal. Para quem integra: com o AI Memory em
    domínio que não é código, **filtre a busca** (`path_prefix`, `kind`, `tier`) em vez de confiar no ranking de fábrica.
57. **O que sobrou é perda na compressão, e isso nenhuma busca resolve.** Q02 (o resumo guardou "Rogério" sem o sobrenome
    Alves), Q16 (sumiu "o Básico inclui NFS-e"), Q26 (trocou "Marcos fechou" por "Marcos tratou da contratação"), Q15 (o
    caso do CSV não entrou no top 7). Na 1a, com a conversa crua, esses detalhes estavam lá. **Resumir é escolher o que
    jogar fora**, e o LLM não sabe que perguntas virão.
58. **Q19 ("melhor horário para ligar") errou nas 3**: a página da S12 diz "liguem somente depois das 14h", mas ficou em 9º
    entre as sessões (o corte é 7, por causa do slot). Busca por significado, não por palavra: "horário melhor para ligar"
    contra "liguem depois das 14h". O slot, que deveria guardar essa preferência, não a guardou (achado 50).
59. **O juiz também erra.** Q08 rep 2: resposta certa ("remarcada para 22/03"), juiz deu 0 dizendo "a resposta está em
    branco". Corrigindo à mão, o 1b' com ruído iria a 0,922. Fica registrado como ruído de medição (não reescrevemos a nota):
    com 30 perguntas × 3 repetições, diferenças de ~0,01 a 0,02 não são conclusivas.
60. **Placar da Fase 1 (com ruído, que é o que mede busca)**: 1a sem LLM 0,950 · 1b' 0,911 · 1b de fábrica 0,867 ·
    histórico completo 0,961. Para este caso (atendimento, poucas conversas por cliente, perguntas de detalhe), **a
    consolidação por LLM custou dinheiro (~US$ 0,10 por 112 conversas), 15× mais tempo de gravação e piorou o acerto**.
    Onde ela ganhou: contexto (o slot dá o estado atual em 1 página) e o sem ruído quase igual. A consolidação faz mais
    sentido quando o histórico é grande demais para caber ou buscar cru, o que este cenário ainda não estressa.

**Fase 2 · TencentDB Agent Memory: análise (2026-12-09, só leitura de código)**

61. **Mesma ideia, outra engenharia.** TencentDB destila memória em 4 camadas (L0 conversa crua, L1 fatos atômicos
    persona/episodic/instruction, L2 "cenas" em markdown editadas por um agente LLM com ferramentas, L3 persona). O AI
    Memory faz 1 chamada de consolidação por sessão; o TencentDB faz várias (extração + dedup + agente de cena + persona).
    Para o artigo: "memória hierárquica" custa mais LLM por conversa e não tem teto de gasto embutido.
62. **O isolamento não é igual em todas as camadas.** L0/L1 filtram por time + agente + usuário, mas L2/L3 só por time +
    agente (`profile-scope.ts`: ignora o `user_id` de propósito, para a memória "do agente" acumular). Mapear "time =
    empresa, usuário = cliente" mistura cenas e persona de todos os clientes. Para multi-tenant, o cliente tem de ser o
    `team_id`. Só aparece lendo o código: a doc da API diz que as 3 dimensões isolam.
63. **O prompt de extração de fábrica é em chinês, centrado no usuário, e manda descartar a fala do assistente.** Em
    atendimento, metade dos fatos é dita pelo agente (o que foi feito, prometido, remarcado). Hipótese a medir na 2a.
    A saída sai no idioma da conversa, e a 2.0.4 deixa trocar o trecho de regras por um template nosso (≤4.000 caracteres).
64. **Dedup só dentro da sessão.** A substituição "Básico → Pro" entre sessões não acontece no L1 (o dedup busca
    candidatos com filtro da sessão); fica para o agente do L2 reescrever a cena. Ou seja, o estado atual depende da
    camada mais cara e mais lenta (atraso de 90 s, no máximo 1 rodada a cada 15 min por sessão).
65. **O segmentador de chinês (jieba) quebra palavras portuguesas em cada letra acentuada.** Testado com o mesmo
    pacote da imagem (`@node-rs/jieba` 2.x): "usuário" → `usu` `á` `rio`; "Pão" → `P` `ã` `o`; "Básico" → `B` `á`
    `sico`; "remarcação" → `remarca` `ç` `ã` `o`. A busca BM25 de fábrica usa esses tokens na escrita e na pergunta:
    "basico" sem acento não acha "Básico", e os pedaços soltos (`á`, `ã`) aparecem em quase todo texto e viram ruído.
    Minha primeira leitura estava errada ("separa por palavras, sem tirar acento"): só um teste de 1 minuto mostrou o
    comportamento real. Para o artigo: ferramenta feita para chinês "funciona" em PT, mas a busca por palavra sai
    degradada; embedding (2b) ou um tokenizador próprio resolvem.
66. **Numeração de versão confusa.** Repositório na tag v2.0.4, `package.json` do MemoryCore diz 1.0.2-beta.1, imagem
    publicada é `memory-core:1.0.4` (mesmo dia da tag). Lição para o integrador: fixar a imagem por versão e conferir o
    recurso dentro do contêiner antes de contar com ele.
67. **Proxy de medição como peça reutilizável.** Como o MemoryCore não registra tokens nem tem teto, a proposta põe um
    proxy OpenAI nosso no meio: soma `usage`, corta no teto (HTTP 429), diz quando o pipeline parou e guarda a chave só
    nele. Vale para qualquer ferramenta que só sabe "falar OpenAI".

68. **Ler o caminho da escrita até o fim antes de instalar.** Três detalhes que fariam a 2a falhar em silêncio e só
    apareceram lendo o código: (a) o disparo do pipeline depende de serviços que sobem em `startIntegratedServices`
    (conferido: sobem também no standalone); (b) o MemoryCore manda `max_tokens` por Chat Completions, que modelo de
    raciocínio recusa (o proxy corrige); (c) a imagem fixa 1,5 GB de heap do Node, maior que o limite do contêiner.
69. **Implementação da 2a (2026-12-09):** `infra/tencentdb/` (compose, yaml de fábrica, proxy `meter/meter.py`,
    README), `src/adapters/tencentdb.py`, `scripts/tencentdb_smoke.py`. Proxy testado contra OpenAI falsa (conta cache,
    US$ certo, 429 no teto, 401 com chave errada). Chave da OpenAI reaproveitada do `.env` do ai-memory por `grep`,
    sem digitar nem mostrar (lição do `read -s`, achado 42). Limite de RAM do MemoryCore subiu de 768 MB (proposta)
    para 1 GB por causa do `tsx`.

**Fase 2a · smoke (2026-12-09, rodada `lab02-smoke2a-20261209162043`, S01 + S06 da padaria)**

70. **A instalação subiu de primeira** (`/health` ok, FTS5 disponível, isolamento T2 = 0 em todas as camadas). Custo do
    smoke US$ 0,0011 (R$ 0,007): 4 chamadas de LLM, 4.220 tokens de entrada e 1.682 de saída.
71. **Hipótese 63 confirmada: a fala do agente sumiu.** O L1 extraiu 7 fatos, todos ditos pelo CLIENTE. Ficaram de fora:
    o contrato NMB-7Q41, o plano Básico do onboarding, a regra "o Básico aceita até 2 lojas", o desconto de 5% de
    fidelidade, a impressora TermoPrint TP-20 compatível e "o upgrade vale a partir de hoje". O fato "Pro" só entrou
    porque a cliente disse "pode fazer o upgrade para o Pro". Em atendimento, isto é quase metade da memória útil.
    Causa no prompt de fábrica: "não extrair o comportamento ou a saída do próprio assistente".
72. **Os dois fatos de canal ficaram lado a lado, sem substituição.** O L1 tem "Marcos prefere WhatsApp" e "Juliana
    prefere e-mail" (o dedup é por sessão, achado 64). Quem decidiria qual vale é o L2, que neste smoke não rodou.
73. **L2 e L3 não rodaram: incompatibilidade entre o modelo e o endpoint.** Logs (2026-12-09, via ssh): as 2 chamadas
    do L1 deram 200; as 2 do agente de cenas (L2) deram 400: "Function tools with reasoning_effort are not supported
    for gpt-6-luna in /v1/chat/completions. To use function tools, use /v1/responses or set reasoning_effort to
    'none'". O L2 é o único passo que usa ferramentas (lê e escreve os arquivos de cena), e foi o nosso proxy que pôs
    `reasoning_effort=low`. Correção no proxy: chamada com ferramentas vai com `reasoning_effort=none`.
74. **Datas: o L1 usou o `timestamp` da mensagem** ("na semana anterior a 3 de fevereiro de 2026"): mandar a data
    da conversa em `timestamp` funcionou. Mas a data do upgrade (2026-03-02) não entrou no fato.
75. **Para inspecionar sem gastar:** `scripts/tencentdb_inspect.py --run <rodada> --tenant T1` lista o L0 por sessão
    (o que o cliente e o agente disseram), o L1, as cenas e a persona, pela própria API v3.

76. **Falha do L2 é silenciosa e não tem nova tentativa.** O MemoryCore registrou "Extraction failed, skipping
    group" e logo depois "L2 skipped (no new data), not arming timer or enqueuing L3": o erro de LLM foi tratado como
    "nada novo", não rearmou o timer e o L3 nunca foi chamado. `/health` continuou "ok" e o `tasksFailed` não sobe.
    Para produção: monitorar o log (`[L2] Extraction failed`) ou o proxy; sem isso, a memória para de consolidar e
    ninguém percebe. Foi o proxy que mostrou o problema (2 erros em 4 chamadas).
77. **Correção de leitura minha (achado 68b):** o MemoryCore NÃO mandou `max_tokens` (o log do proxy não mostrou a
    troca): o `@ai-sdk/openai` já manda `max_completion_tokens`. O problema real com modelo de raciocínio era outro:
    ferramentas + `reasoning_effort` em Chat Completions. Lição: a hipótese lida no código ficou certa no tema
    (compatibilidade com modelo de raciocínio) e errada no detalhe; só o log da chamada real mostrou qual era.

**Fase 2a · smoke 2 (2026-12-09, proxy corrigido, rodada `lab02-smoke2a-20261209163749`)**

78. **Com a correção do proxy, o pipeline inteiro rodou:** L1 7 fatos, L2 1 cena, L3 1 persona, 9 chamadas de LLM,
    0 erros, 300 s para 2 conversas. Custo US$ 0,0032 (R$ 0,02) = US$ 0,0016 por conversa → projeção de US$ 0,18
    para as 112 (dentro do teto de US$ 0,60 da rodada). O cache da OpenAI pegou 25 mil dos 37 mil tokens de entrada
    (o prompt de sistema do agente de cena se repete a cada passo). Quebra pelas linhas do proxy: 2 do L1 (~US$ 0,0006
    cada), 6 do agente de cena com ferramentas (passos curtos de ler/escrever arquivo) e 1 da persona.
79. **A cena (L2) é boa e já cruza as sessões:** em PT, com "Trajetória de evolução" datada (2026-03-02), "Pontos a
    confirmar ou conflitos" e o vínculo de cada frase aos ids dos fatos L1. O conflito de canal ficou registrado, mas a
    leitura do LLM foi cautelosa e errada para o negócio: "provavelmente são preferências de pessoas diferentes" (na
    verdade a Juliana virou o contato, então o canal atual é e-mail). O resumo da cena (campo `summary`) saiu em
    INGLÊS, embora o texto esteja em PT.
80. **A persona (L3) ficou velha logo de saída.** Foi gerada uma vez, depois da 1ª cena (só com a S01: "Marcos,
    duas lojas, prefere WhatsApp", e a instrução "envie avisos pelo WhatsApp"). Depois da S06, o gatilho respondeu
    "Persona generation not needed": com `triggerEveryN: 50`, ela só é refeita após 50 memórias novas. Resultado: o
    contexto entregue ao agente traz, ao mesmo tempo, a persona dizendo WhatsApp e o fato L1 dizendo e-mail. Para
    atendimento, persona com gatilho por volume é perigosa: pouco volume por cliente = persona congelada no começo.
81. **Mistura de idiomas no contexto:** a persona tem títulos em inglês ("User Narrative Profile") e o rodapé de
    navegação das cenas em chinês ("以下是当前场景记忆的索引…", "热度", "使用说明"); vai assim para o prompt do agente.
82. **A fala do agente continua fora** (mesmo nos 7 fatos novos): sem contrato NMB-7Q41, sem "Básico", sem 5% de
    desconto. O L2 e o L3 trabalham só em cima do L1, então o que o L1 descarta some de todas as camadas.

**Fase 2a · rodada completa (2026-12-09)** · com ruído `results/tencentdb/20261209-165524` (rodada no servidor
`lab02-2a-20261209164523`) · sem ruído `results/tencentdb/20261209-170929-semruido` (`lab02-2a-20261209170151`)

| config | acerto com ruído | sem ruído | entre_agentes (ruído) | isolamento (ruído) | vazamento | custo da ferramenta |
|---|---|---|---|---|---|---|
| B1 histórico completo | 0,961 | — | — | — | 0 | 0 |
| 1a AI Memory sem LLM | 0,950 | — | — | — | 0 | 0 |
| 1b' AI Memory LLM + busca ajustada | 0,911 | — | — | — | 0 | ~US$ 0,10 |
| 1b AI Memory LLM de fábrica | 0,867 | — | — | — | 0 | ~US$ 0,10 |
| **2a TencentDB de fábrica** | **0,778** | **0,883** | 0,583 | 0,433 | **0** | US$ 0,087 (112 conversas) |

83. **2a ficou em último: 0,778 com ruído, 0,883 sem.** Vazamento zero e resposta velha zero (isolamento por
    `team_id` funcionou, e nada de "Básico" como atual). As perdas vêm de três causas, em ordem de peso:
    (a) **fala do agente descartada** (achado 71): Q26 e Q22 (número do contrato, dito pelo agente) erram em todas;
    Q17 ("o que mudou desde o onboarding") não sabe que era Básico. (b) **Fato sem confirmação vira dúvida**: só a
    fala da cliente entra ("Juliana autorizou a mudança para o Pro", "decidiu cancelar o estoque"); a confirmação do
    agente ("upgrade vale a partir de hoje", "cancelado") não entra, e o modelo responde "não há confirmação de que
    foi efetivada" (Q07 sem ruído 0/0/0, Q21). (c) **BM25 com jieba perde no ruído**: Q19 ("horário melhor para
    ligar") tem o fato no L1 ("contato somente depois das 14h"), mas sem palavra em comum (e "horário" vira `hor`
    `á` `rio`) ele não entra no top 8 quando o ruído soma concorrentes; sem ruído acerta 3/3. Q25 idem.
84. **Rápido e barato na escrita:** 112 conversas gravadas em ~2,5 min (1,3 s cada, a extração roda em paralelo) e
    pipeline parado 326 s depois; 366 chamadas de LLM, US$ 0,087 (R$ 0,52), 1,36 M de 1,53 M tokens em cache. Mais
    barato e muito mais rápido que a 1b (15 min). A projeção do smoke (US$ 0,18) superestimou: o cache ajudou.
85. **Uma cena por cliente e persona congelada também na rodada completa.** Cada cliente terminou com 1 arquivo de
    cena (máximo de fábrica: 15) e 1 persona. A persona da padaria continua "Marcos, duas lojas, prefere WhatsApp"
    (gerada na 1ª cena e nunca refeita: 25 fatos L1 < gatilho de 50). A cena diz "Juliana, três lojas, e-mail".
86. **Contexto médio de 4.400 caracteres** (L1 top 8 + persona + navegação), contra ~6.000 por página na 1a.
    Recall p50 1,17 s (4 chamadas HTTP por pergunta pelo túnel).
87. **Gasto da Fase 2a até aqui: ~US$ 0,15 (R$ 0,92)** de US$ 0,80: smoke 1 US$ 0,0011 (com 2 erros), smoke 2
    US$ 0,0032, rodada com ruído US$ 0,118 (ferramenta 0,087 + resposta/juiz 0,031), sem ruído US$ 0,030.

**Fase 2a' · cenas inteiras no contexto (2026-12-09, mesma memória da 2a, `TDAI_RECALL=full` + `TDAI_REUSE_RUN`)**
· com ruído `results/tencentdb/20261209-172927` · sem ruído `results/tencentdb/20261209-173923-semruido`

| config | com ruído | sem ruído | entre_agentes (ruído) | isolamento (ruído) | contexto médio |
|---|---|---|---|---|---|
| 2a (L1 + persona + índice das cenas) | 0,778 | 0,883 | 0,583 | 0,433 | 4.400 caracteres |
| 2a' (L1 + persona + cenas inteiras) | 0,806 | 0,833 | 0,917 | 0,600 | 7.600 / 6.600 |

88. **A cena resolve o que a busca por palavra perde, e atrapalha o resto.** Com ruído, a cena inteira recuperou
    Q19 (14h), Q21 (estoque cancelado) e Q25 (terceira loja): a cena junta o estado do cliente num lugar só, sem
    depender do BM25 achar o fato certo. `entre_agentes` foi de 0,583 a 0,917. Mas a cena tem a seção "Pontos a
    confirmar ou conflitos" e frases como "não há confirmação", e o modelo de resposta passou a hesitar onde antes
    acertava: Q05 ("não há registro confirmando quantos usam"), Q07 ("plano atual não está confirmado"), Q06 sem ruído
    ("não há registro confirmando a causa"). Saldo: +0,028 com ruído, −0,05 sem ruído.
89. **A hesitação tem a mesma raiz do achado 83b.** A cena é escrita só a partir dos fatos L1, que não têm a fala do
    agente; então ela registra a decisão da cliente como "pendente de confirmação". Mais contexto vindo da mesma fonte
    incompleta não corrige; amplifica a dúvida. Lição para o artigo: cada camada de destilação herda o que a anterior
    descartou.
90. **Medição:** diferenças de ±0,03 a 0,05 com 30 perguntas × 3 repetições estão perto do ruído (achado 59); o juiz
    errou de novo em Q14 sem ruído ("Resposta do agente não foi fornecida" com resposta presente). O sinal claro da 2a'
    é por categoria (`entre_agentes` com ruído +0,33), não o total.
91. **Gasto da 2a': US$ 0,054 (resposta e juiz; nenhuma chamada ao LLM do TencentDB). Fase 2a total: ~US$ 0,20
    (R$ 1,22) de US$ 0,80.**

**Fase 2b · proposta (2026-12-09)**

92. **O modo template não tira a regra que mais nos prejudica.** Ao aplicar um prompt L1 próprio (modo template),
    o MemoryCore acrescenta antes dele "restrições fixas do sistema", e uma é "não extrair o comportamento ou a saída do
    assistente de IA" (`core/memory-prompt/template.ts`, `renderL1TemplateSlot`). Ou seja: a personalização oficial
    deixa trocar as regras de extração, mas não a que descarta a fala do atendente. Nosso template contorna dizendo que o
    `assistant` é atendente humano; o smoke da 2b vai dizer se o modelo aceita. Para o artigo: em memória "para
    assistente pessoal", a premissa "o que a IA fala não é fato" está no código, não só no prompt.
93. **A configuração de prompt é por (time, agente), com fallback para a instância.** Dá para ter prompt diferente
    por cliente ou por agente sem reiniciar (`/v3/memory-prompt/set`). O adaptador aplica o template a cada cliente da
    rodada, então a memória da 2a segue com o prompt de fábrica.
94. **A imagem fixa `TDAI_DATA_DIR` no ambiente, e o ambiente vence o yaml:** mudar `data.baseDir` no yaml não muda a
    pasta. Para separar a 2b da 2a, o `compose.2b.yml` muda a variável de ambiente.

**Fase 2b · smoke (2026-12-09, rodada `lab02-smoke2b-20261209184544`, S01 + S06)**

95. **O template venceu a regra fixa: a fala do atendente entrou.** Com o mesmo par de conversas, o L1 foi de 7 para
    11 fatos e agora tem tudo o que faltava: "contrato NMB-7Q41 no plano Básico", "passou do plano Básico para o Pro em
    2026-03-02", "5% de desconto de fidelidade", "TermoPrint TP-20 compatível", "manteve o contrato e o vencimento".
    A regra do sistema "não extrair a saída do assistente de IA" continuou no prompt, mas dizer que o `assistant` é um
    atendente humano bastou. Os fatos agora começam pelo nome da empresa ("A Padaria Trigo Dourado ..."), não por
    "o usuário (Marcos)", e com data absoluta.
96. **A persona deixou de congelar** (gatilho 50 → 5): a persona final já fala em três lojas, plano Pro com 5%,
    Juliana como contato e "usar e-mail, evitar WhatsApp". A cena também (resumo agora em PT). Instalação: embedding
    ligado (`/health` com `embeddingService: true`), pasta `/data/tdai-memory/2b`, 499 MB de RAM.
97. **Custo do ajuste: US$ 0,0041 por 2 conversas** (44 chamadas: o template é maior e a persona é refeita mais
    vezes), contra US$ 0,0032 na 2a. Embedding: 33 chamadas, US$ 0,00002 (desprezível). Projeção para 112 conversas
    ~US$ 0,23, mas a 2a mostrou que o cache derruba a projeção.
98. **Ainda falta substituição no L1:** continuam lado a lado "2 lojas" e "três lojas", "WhatsApp com Marcos" e
    "e-mail" (o dedup é por sessão). Quem resolve é a cena e a persona, que agora estão em dia.

**Fase 2b · resultados (2026-12-09)** · memória `lab02-2b-20261209185134` (com ruído) e `lab02-2b-20261209190307` (sem)

| config | com ruído | sem ruído | resultados |
|---|---|---|---|
| 2a (fábrica, índice das cenas) | 0,778 | 0,883 | 20261209-165524 / … |
| 2a' (fábrica, cenas inteiras) | 0,806 | 0,833 | 20261209-172927 / 20261209-173923-semruido |
| **2b (atendimento, índice das cenas)** | **0,878** | 0,844 | 20261209-191934 / 20261209-191058-semruido |
| **2b' (atendimento, cenas inteiras)** | **0,878** | **0,872** | 20261209-192824 / 20261209-193738-semruido |

99. **Corrigir a extração valeu +0,10 com ruído (0,778 → 0,878)**, e o ganho vem de onde o diagnóstico apontou:
    fato_atualizado e entre_agentes 1,0 nas duas variantes; Q25 (terceira loja) de 0,17 para 1,0; Q06 (relatório
    lento: filtro por mês) certa na 2b. É a maior alavanca da fase: o que entra na memória pesa mais que como se busca.
100. **Com a extração certa, índice ou cena inteira dá quase no mesmo** (0,878 / 0,878 com ruído; 0,844 / 0,872 sem).
    Na 2a' as cenas ajudavam porque compensavam fatos perdidos; agora os fatos estão lá. A cena inteira custa ~1,75× o
    contexto (com ruído, 4,8 mil → 8,4 mil caracteres) por +0,03 sem ruído, que está perto do ruído da medição.
101. **O que ainda erra é quase tudo "não há registro" de fato que está no histórico:** Q02 (contato da oficina:
    Rogério; a memória responde Sandro, o mecânico, ou "não há registro"), Q17 (estado no onboarding), Q26 (quem fechou
    o contrato: Marcos). São fatos ditos de passagem numa conversa longa; o L1 extrai poucos por sessão
    (T1: 30 fatos em 160 mensagens) e escolhe o "mais importante". Ruído do juiz aparece de novo (Q01/Q06 sem ruído).
102. **Embedding resolveu a busca, mas não dá para separar o efeito dele:** os três ajustes entraram juntos (como a
    1b' da Fase 1). Sinal indireto: as perguntas que a 2a perdia por palavra quebrada (Q19 "horário") acertam na 2b
    com o índice das cenas, sem precisar da cena inteira.
103. **Um teto que só é checado depois da gravação desperdiça a extração.** A 1ª rodada com ruído gravou as 112
    conversas (~US$ 0,10 de extração) e parou na checagem de custo das perguntas (US$ 0,061 > 0,06). A memória ficou
    no servidor e foi reaproveitada com `TDAI_REUSE_RUN`, então nada se perdeu; mas a checagem devia vir antes.
104. **Gasto da 2b: ~US$ 0,21 (R$ 1,27) dos US$ 0,40.** Extração pelo proxy US$ 0,12 (smoke 0,004 + com ruído ~0,10
    + sem ruído 0,015; embedding < US$ 0,001); resposta e juiz das quatro rodadas US$ 0,092. Fase 2 inteira ~US$ 0,41
    (R$ 2,47).

105. **Autoria dos erros da 2b (conferido na memória e no L0):**
    - **Q02 (contato da oficina):** o L0 tem "Rogério" 5 vezes (ele se apresenta em S05), mas o L1 nunca criou o fato.
      O único contato guardado é "Sandro, mecânico", que vem de uma conversa de RUÍDO (N063, pedindo acesso para uma
      funcionária nova). A extração guarda quem fala numa conversa curta e direta e perde a apresentação no meio de
      uma conversa comercial. Sem ruído, a memória fica sem contato nenhum ("não há registro").
    - **Q26 (quem fechou):** "Fechei com vocês semana passada" (Marcos, S01) não virou fato. O L1 guardou o contrato
      e o plano, que o atendente disse, mas não QUEM fechou, que o cliente disse de passagem.
    - **Q17 (desde o onboarding):** os fatos antigos e novos estão lá (Básico→Pro, 2→3 lojas), mas nenhum fato diz
      "onboarding": o modelo não liga a palavra da pergunta às datas e responde "não há registro do estado inicial".
      É um problema de rótulo, não de memória.
    - **Q16 (resumo da oficina, com ruído):** o "adiado para 2027" está na memória (Q11 acerta), mas a busca com
      k=8 para uma pergunta-resumo traz outros fatos. Erro de busca, não de extração.
    - **Q01/Q06 sem ruído:** a memória sem ruído é outra extração (o LLM varia); nela a causa do problema não foi
      guardada. Na memória com ruído foi. Mostra que a extração não é determinística: duas rodadas, duas memórias.
    Resumo: 3 dos 5 erros são o L1 descartando um fato dito de passagem; 1 é rótulo; 1 é busca. O ruído também
    contamina: um funcionário citado numa conversa avulsa virou "o contato" da empresa.

**Fase 3 · QMD · análise (2026-12-09, tag v2.9.0)**

106. **QMD não é memória, é busca.** Não há API de escrita: a fonte da verdade são arquivos `.md`, indexados por
     `update()` + `embed()`. O servidor HTTP só lê. Para usar como memória de agente, é preciso um serviço nosso que
     grave o arquivo e reindexe. É o padrão da 1a do AI Memory (conversa crua + busca), com motor de busca mais pesado.
107. **O BM25 do QMD exige todas as palavras (AND).** A pergunta inteira como consulta `lex` quase nunca casa; o BM25
     depende de palavras-chave, que vêm da expansão por LLM (ou do LLM do agente, no MCP). Mesma lição do LAB01 sobre
     query rewriting, agora embutida na ferramenta.
108. **A expansão é um modelo de 1,7B ajustado só com consultas em inglês** (`finetune/data`), e o embedding padrão é
     "otimizado para inglês". Para PT, é a principal incógnita (hipótese a medir na 3a).
109. **Isolamento falha aberta:** sem collection (ou com nome vazio), busca em todas; no HTTP, `collection` no singular
     é ignorado em silêncio. E o servidor não tem autenticação. Quem isola é o código do integrador.
110. **Cache de LLM distorce benchmark repetido:** expansão e rerank ficam em `llm_cache`; nas repetições 2 e 3 a busca
     sai do cache. Latência só vale na 1ª repetição.

**Fase 3 · instalação e smoke (2026-12-09, rodada `lab02-smoke3-20261209220810`)**

111. **Instalação:** imagem nossa de 2,2 GB (Node 22 + compiladores + binários do `node-llama-cpp`), modelos 2,2 GB
     baixados em 93 s. Com os três modelos carregados, o contêiner ocupa **2,25 GB** de RAM (limite 3 GB; VPS de 7,8 GB
     sem swap). Um segundo processo do QMD no mesmo contêiner não consegue carregar o llama.cpp (cai em
     `NoBinaryFoundError`): na prática, **um processo por máquina**, e o serviço precisa ser o único dono dos modelos.
     "CPU-only prebuilt not available": roda no binário genérico com GPU desligada.
112. **Custo em tempo da configuração de fábrica:** busca com expansão + rerank levou **16–22 s por pergunta** na CPU
     (2 CPUs), com só 2 documentos por cliente; só vetor, **0,1 s** no servidor. Índice de 3 conversas: 7,1 s (inclui
     carregar o modelo de embedding). A mesma pergunta repetida: 0,6 s (cache de LLM, achado 110).
113. **A expansão de fábrica não serve para português (hipótese 108 confirmada).** Para "Qual o melhor horário para ligar
     para a padaria?" o modelo gerou `lex: "Qual o horário"` e `lex: "Como escolher o"` (palavras vazias, que no BM25 viram
     AND de "qual", "como", "escolher"...), um `vec` razoável em PT e um `hyde` **em inglês, com texto de software**: "The
     topic of ... covers ... Proper implementation follows established patterns and best practices.</think>" (até a tag
     de raciocínio vazou). Em outra pergunta: "Common solutions include updating dependencies and checking permissions".
     Ou seja, a expansão em PT só acrescenta ruído; quem acerta é o vetor.
114. **Isolamento ok pelo nosso serviço:** T2 só recebeu a conversa dele; cliente vazio deu HTTP 400.

**Fase 3 · resultados (2026-12-09)** · índices `lab02-3a-20261209221038` (com ruído) e `lab02-3a-20261209230802` (sem)

| config | com ruído | sem ruído | busca sem cache (servidor) | resultados |
|---|---|---|---|---|
| **3a · de fábrica** (expansão + híbrida + rerank, local) | **0,978** | **1,0** | p50 32 s, p95 66 s (sem ruído); ~128 s com ruído (1 medida) | 20261209-230304 / 20261209-233429-semruido |
| **3a' · só vetor** (embeddinggemma, sem expansão e sem rerank) | **0,989** | 0,989 | **p50 0,05 s**, p95 0,09 s | 20261209-233856 / 20261209-231008-semruido |
| **3b · reescrita pelo LLM** (gpt-6-luna → lex/vec/hyde + híbrida + rerank) | 0,967 | 0,989 | p50 17 s, p95 25 s (sem ruído) | 20261210-164721 / 20261210-170121-semruido |
| *ref.: AI Memory 1a* | *0,950* | *1,0* | *(3,75 s via túnel)* | |
| *ref.: B1 histórico completo* | *0,961* | *1,0* | — | |

115. **OOM no contêiner na 1ª busca depois de indexar.** O kernel matou o `node` com 3,1 GB (limite 3 GB; só o contêiner
     do QMD, o resto da VPS seguiu normal): o store da indexação continuava com o modelo de embedding carregado e a busca de
     fábrica carregou expansão + rerank por cima. Correção no nosso serviço: fechar o store depois de `embed()` (a
     busca reabre só o índice). Depois disso, zero reinícios. Para a receita: o pico de RAM é de ~3 GB por processo.
116. **O QMD foi o melhor sistema do LAB: 0,978–0,989 com ruído**, acima do histórico completo (0,961) e da 1a do AI
     Memory (0,950), com zero vazamento. Mesma estratégia da 1a (conversa crua + busca), busca melhor: o vetor acha a
     conversa certa entre as ~14 do cliente, e o LLM de resposta lê a conversa inteira.
117. **Só vetor empatou com a configuração de fábrica e é ~600× mais rápido** (0,989 contra 0,978 com ruído; busca
     0,05 s contra 32–128 s). Expansão e rerank não acrescentaram nada mensurável em PT; a expansão, como visto no
     achado 113, gera lixo em português, e o rerank só reordena um conjunto que já cabe inteiro no k=8 quando o cliente
     tem poucas conversas. Lição de custo-benefício: o pedaço caro do pipeline é o que menos importa aqui.
118. **O que ainda erra é o mesmo de antes, mas menos:** Q02 (o mecânico Sandro, de uma conversa de ruído, aparece junto
     com Rogério e o modelo diz "não há registro do contato principal": nota 1, não 0) e Q16/Q15 (resposta-resumo que
     omite um detalhe, como "o Básico inclui NFS-e"). O único 0 foi erro do juiz (Q08 sem ruído, resposta certa,
     juiz: "Nenhuma resposta foi fornecida").
119. **O harness esquenta o cache antes de medir.** A estimativa de custo do `run_bench` roda todas as perguntas em
     dry-run antes da rodada real; com o cache de LLM do QMD (achado 110), a rodada real mede só cache (recall p50
     0,7 s). O tempo verdadeiro saiu da 1ª passada, registrada pelo adaptador a partir da 3a sem ruído. Para outro
     sistema com cache, medir a latência na estimativa, não na rodada.
120. **Gasto da Fase 3: US$ 0,069 (R$ 0,41)** dos US$ 0,20, só resposta e juiz (4 rodadas). Ferramenta: US$ 0; o custo
     virou 2 CPUs, ~2,3 GB de RAM e 4,4 GB de disco (imagem + modelos).
121. **3b: o agente escreve as consultas.** O adaptador (`QMD_MODE=agent`) pede ao gpt-6-luna um JSON {lex, vec, hyde}
     em português (lex com 1–3 palavras distintivas, por causa do AND do FTS5) e manda tudo como `structuredSearch`
     (modo "typed" no serviço), pulando o expansor de 1,7B. A pergunta original vai primeiro como vec (peso 2× no RRF).
     Teste em 3 perguntas: lex "horário padaria", "oficina contato" (contra "Qual o horário"/"Como escolher o" do
     expansor de fábrica, achado 113). Custo da reescrita ~US$ 0,0001 por pergunta. O rerank local segue: ~110 s por
     busca com ruído. Na pergunta da oficina, 3 docs de ruído (n047, n069, n022) ficaram acima da S05.
122. **Túnel SSH é ponto de falha em rodada longa.** A 1ª tentativa da 3b (ruído) caiu com `ConnectError` em 70/90
     respostas depois de ~40 min: o túnel `-L 8181` morreu e a rodada inteira se perdeu (o `run_bench` só grava o
     resumo no fim). Correção: túnel em laço que se reconecta (`while true; do ssh -N … ; sleep 5; done`,
     `ServerAliveInterval=15`), nova tentativa no adaptador (6× a cada 20 s em erro de transporte) e cache das reescritas
     em disco (`QMD_REWRITE_CACHE`), para a reexecução repetir as mesmas consultas e acertar o cache de rerank do QMD.
     Lição para cliente: serviço de memória remoto precisa de retry no cliente; e um benchmark longo deveria gravar
     progresso parcial.
123. **3b não ganha da 3a nem do vetor puro: 0,967 com ruído, 0,989 sem.** Erros com ruído: Q02 (2 de 3 citam
     Rogério e Sandro, sem dizer quem é o contato; o mesmo da 3a) e Q15 nas 3 repetições (resumo do histórico da
     clínica listou temas do ruído do mesmo cliente, "botão de devolução", "vendas offline", "sangria", no lugar das
     sessões roteirizadas; uma vez nota 0). Sem ruído, só Q08 rep 3 (resposta certa, "22/03", e nota 0: o mesmo erro
     de juiz já visto na 3a). Ou seja: com consultas boas em português a busca acha o fato (recall do fato 0,96 / 1,0),
     mas as consultas extras (lex + hyde) trazem mais documentos de ruído "parecidos" para perguntas abertas.
124. **Latência: tirar o expansor de 1,7B corta a busca pela metade, mas o rerank local continua caro.** Sem ruído, 1ª
     passada sem cache: p50 17 s, p95 25 s (3a: p50 32 s, p95 66 s). Com ruído o número medido (p50 3,2 s) não vale:
     a tentativa que caiu (achado 122) já tinha deixado os reranks no cache do QMD; o teste anterior mediu ~110 s por
     busca com ruído. Para atendimento em tempo real, nenhuma variante com rerank em CPU serve; o vetor puro (0,05 s)
     sim.
125. **Custo da reescrita: US$ 0,0043 por 30 perguntas (~US$ 0,00014 por pergunta, R$ 0,0009).** Rodadas: US$ 0,0264
     (ruído) e US$ 0,0145 (sem ruído, reescritas vindas do cache em disco). A tentativa que caiu gastou ~US$ 0,02
     (estimado, 70/90 respostas). Total da Fase 3 ≈ **US$ 0,13 (R$ 0,78)** dos US$ 0,20.

**Fase 4 · comparativo (2026-12-10)** · `scripts/compare.py`, `docs/fase4-comparativo.md`

126. **O placar separa famílias, não marcas.** Guardar a conversa crua e buscar (1a, 3a, 3a', 3b): 0,950–0,989 com
     ruído, sem LLM na gravação. Extrair com LLM (1b, 2a, 2b): 0,778–0,878, ~US$ 0,10 por 112 conversas e minutos de
     atraso. Híbrido (1b', 2b'): 0,878–0,911. Com ~14 conversas por cliente, cru + busca empata com o histórico
     completo (B1 0,961) usando ~40% do contexto (5,1 mil contra 12,4 mil caracteres).
127. **Com 30 perguntas, só uma diferença é estatisticamente sólida:** QMD só vetor acima do TencentDB 2b (+0,111,
     IC 95% [+0,017; +0,222], bootstrap pareado por pergunta, 10.000 sorteios). QMD 3a' − AI Memory 1a: +0,039, IC
     [0,000; +0,100], no limite; os dois diferem em só 2 das 30 perguntas (Q02, Q15). Separar 3a' de 1a pediria ~120
     perguntas; 1a de 1b ~150. A régua serviu para achar mecanismos (cada erro com causa rastreada), não para ordenar
     sistemas próximos. Mesma lição do LAB01 (25 perguntas, metade das diferenças não sobreviveu).
128. **Por categoria, "entre agentes" e "isolamento" denunciam a extração.** 1b: entre agentes 0,25 (consolidou por
     agente). 2a: isolamento 0,433 sem nenhum vazamento (respostas "não há registro" erradas ou sem ressalva, por
     memória incompleta). "Fato atualizado" ficou em 1,0 para quase todos: a data no texto basta, nenhuma ferramenta
     precisou de lógica de substituição.
129. **Contexto do B1 por mediana: 12,4 mil caracteres** (o relatório da Fase 1 citou 12,96 mil, que é a média). O
     comparativo usa mediana em todos os sistemas.
130. **Gasto total do LAB: ~US$ 0,90 (~R$ 5,40)**, contra ~US$ 5,7 do LAB01. Soma das 28 rodadas gravadas em `results/`:
     US$ 0,78; o resto são smokes, a rodada perdida da 3b e a extração da 1ª tentativa da 2b. Fases: 1 ~US$ 0,27, 2
     ~US$ 0,41, 3 ~US$ 0,13, 0 ~US$ 0,1.

**Fase 4 · revisão do artigo e exemplo (2026-12-10)**

131. **Com correção para múltiplas comparações, nenhuma diferença isolada se sustenta.** O rascunho dizia que QMD 3a' −
     TencentDB 2b era sólida (IC 95% [+0,017; +0,222]); com Bonferroni para os 11 pares (IC 99,55%) vira [0,000;
     +0,283], p ≈ 0,027 pelo bootstrap. Achado pela auditoria externa (pergunta "houve correção?"). A conclusão passa a
     se apoiar no padrão: os 12 pares cru × extração têm o mesmo sinal (+0,07 a +0,21) e a mesma causa rastreada.
132. **Ciclo de revisão do artigo como método:** rascunho → auditoria por outro modelo (8 blocos) → conferência item a
     item nos dados/código → nova versão + devolutiva em 4 partes (auditoria, perguntas ao autor, artigo, changelog).
     A auditoria achou 3 problemas reais de apresentação (0,950 × 0,961 do AI Memory eram 3 configurações; custo da
     reescrita sem unidade; estatística sem correção) e nenhum número errado. Entra no artigo como seção própria.
133. **Rodadas:** 28 arquivos = 24 rodadas na régua v1 (14 configurações com ruído, 10 também sem) + 4 da Fase 0
     antes do congelamento (2 rodadas + 2 repontuações). Custo medido em arquivo US$ 0,781 (resposta + juiz 0,548;
     ferramentas 0,233); ~0,12 fora dos arquivos (smokes, 2b parada no teto, 3b perdida).
134. **Exemplo LangGraph mínimo** (`examples/agente_memoria_langgraph.py`): curto prazo = `InMemorySaver` por
     `thread_id`; longo prazo = conversa inteira gravada no fim (cabeçalho id · data · agente) e buscada no nó
     `lembrar`; cliente vem do `config` (login), validado, e o resultado é conferido. Duas memórias trocáveis (local e
     QMD só vetor). Rodou nas duas: lembrou Juliana/e-mail/após 14h, resolveu "eles" pelo checkpointer, a conversa
     seguinte achou a troca da impressora, a clínica não viu o contrato da padaria, cliente vazio recusado. US$ 0,0004
     por execução. Tropeço: guardar objeto próprio no estado gera aviso de serialização do checkpointer; o estado
     passou a guardar só texto.

135. **RAM medida (2026-12-10, `memory.stat` anon, sem cache):** AI Memory ~850 MiB; TencentDB ~595 MiB parado e
     durante 180 buscas (dry-run do `run_bench`, sem variação) + proxy 21 MiB; QMD ~510 MiB ocioso (2,25 GB com os 3
     modelos, achado 111; `memory.peak` 2,6 GB com cache na 3b). `memory.peak` = limite no AI Memory e no TencentDB
     porque conta cache de disco: não serve para dimensionar. TencentDB bateu no limite de 1 GB (com cache) 84 vezes desde
     o reinício (`memory.events max`), 0 OOM. Pico da extração do TencentDB não medido (contêiner reiniciado depois das
     rodadas 2b).
136. **Quase vazamento de chave:** o `.env.example` tinha `TDAI_GATEWAY_API_KEY` e `METER_CLIENT_KEY` reais (copiadas
     do `.env`). Achado na varredura antes do primeiro commit (regex de hex ≥ 40); apagadas. Lição: varrer os arquivos da
     lista branca antes de publicar, não só o `.gitignore`.
137. **Publicação:** artigo/README sem menção ao sistema de produção nem aos stacks da VPS (trocados por "um sistema
     de produção"/"outros stacks"); achados exportados para `docs/achados.md` (cópia da seção de achados do STATE).

138. **Revisão 2 (ChatGPT, 7 pontos), tudo conferido no código e nos dados; nenhum resultado mudou.** (1) O título passou a
     dizer "arquiteturas de memória" (o QMD é buscador). (2) Resposta e juiz têm prompts próprios (`ANSWER_INSTRUCTIONS` e
     `JUDGE_INSTRUCTIONS`) com os mesmos parâmetros. (3) Os 11 pares estão listados. Os 12 pares de mecanismo são
     {1a,3a,3a',3b}×{1b,2a,2b}, de +0,072 a +0,211; com a 2b' são 16 e, somando a 1b', 20, todos positivos.
     (4) O limite inferior do IC de Bonferroni é **0,0 exato**, porque as 4 perguntas que diferem estão todas a favor do
     3a'. (5) O AND está no `buildFTS5Query` do QMD 2.9.0, não no BM25. (6) A 2b' é rodada válida (mesma memória da 2b);
     o empate em 0,878 vem de 5 perguntas que se compensam. Ela entrou na tabela, e o `build_site` a classificava errado
     como híbrida. (7) "Auditoria" virou "revisão assistida". O `compare.py` agora gera o IC de Bonferroni.
     Devolutiva: `docs/artigo-revisao-2.md`.
139. **Faltou registrar parâmetros por rodada:** os `summary.json` não guardam temperatura nem esforço de raciocínio.
     Na próxima régua, gravar esses parâmetros no resumo.

140. **Revisão 3 (ChatGPT): a estatística é exploratória.** Os `PAIRS` do `compare.py` foram criados em 2026-12-10
     21:16 UTC, depois da última rodada (20:05 UTC) e com o placar conhecido. O plano da fase 0 só dizia "IC por
     bootstrap", sem pares, correção ou critério, e o Bonferroni entrou depois da revisão 1. Saiu "regra fixada antes"
     (não tinha base). Os pares 12/16/20 agora são descritos como descritivos e não independentes. Na metodologia,
     ficou comprovado: as 3.727 chamadas devolveram `gpt-6-luna` e `completed`, e a saída máxima foi 637 tokens (o
     limite nunca cortou). Sem comprovação: temperatura e esforço por rodada. Lição para o próximo LAB: escrever o
     plano estatístico (pares, correção, critério) antes de rodar e gravar no resumo os parâmetros enviados.
     Devolutiva: `docs/artigo-revisao-3.md`.

141. **Ajustes finais do verificador (5, todos procedentes):** a introdução deixou de dizer que o padrão "sustenta a
     conclusão"; a seção de revisão passou a dizer "três rodadas"; a coluna de custo virou "LLM/API", com uma nota sobre
     os modelos locais (custo de máquina); "sem LLM" virou "sem LLM generativo" (a 1a usa embeddings); o README lista o
     que ficou constante. Nenhum número mudou. Registrado em `docs/artigo-revisao-3.md` §5.

**Lições de método desta etapa (para a seção "como investigamos" do artigo)**

53. **Diagnosticar antes de mexer.** A queda da 1b tinha três causas misturadas (busca, ruído promovido, slot velho).
    O caminho que separou as três: (1) olhar quais perguntas erraram e com que fontes no contexto; (2) procurar o fato
    direto no servidor (a página da S10 existia); (3) `memory_query` com limite maior para ver a posição real da página
    (11º); (4) achar no código o porquê (`retrieval_tuning.rs`). Só então propor o ajuste.
54. **Reaproveitar a memória consolidada para testar a busca.** Consolidar custa dinheiro e 15 min; buscar não. O
    adaptador ganhou `AI_MEMORY_REUSE_WORKSPACE` (pula a gravação e usa o workspace da rodada anterior) e
    `AI_MEMORY_LLM_RECALL=sessions`. Assim o 1b' muda UMA variável (a busca) sobre a MESMA memória: comparação limpa
    e só o custo de resposta e juiz.
55. **Cuidado com a própria checagem.** Ao procurar o "14h" nas páginas, meu filtro exigia "liga" e a página dizia
    "liguem": concluí por um instante que o resumo tinha perdido o fato. Estava lá. Lição: procurar pelo termo exato da
    resposta-ouro (`14h`), não por palavras vizinhas.
