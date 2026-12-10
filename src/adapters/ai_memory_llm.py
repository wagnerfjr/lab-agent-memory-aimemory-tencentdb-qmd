"""Adaptador do AI Memory v3.7.2, configuração 1b: as conversas entram como EVENTOS e um LLM consolida em páginas.

Diferença para a 1a (src/adapters/ai_memory.py):
  1a  memory_write_page com a transcrição crua  -> busca acha a conversa inteira (sem LLM)
  1b  /hook/batch com os eventos da conversa    -> memory_consolidate pede ao LLM para escrever/atualizar páginas
      (a consolidação lê o registro de eventos da sessão, não páginas: por isso o caminho de hooks)

Como cada conversa entra (o mesmo caminho que o importador de histórico do próprio AI Memory usa, backfill.rs):
  session-start
  user-prompt  {prompt}                                   fala do cliente
  stop         {_ai_memory_assistant: {version, excerpt}} fala do agente; só é guardada com
                                                          AI_MEMORY_CAPTURE_ASSISTANT=true no servidor E
                                                          &capture_assistant=1 na URL, e só para agentes de código
                                                          da lista fechada (usamos agent=claude-code)
  session-end
  Cada evento leva occurred_at (data da conversa) e ingest_key (idempotência). O id da sessão é um UUID nosso:
  o servidor usa o próprio valor quando já é UUID, então sabemos qual sessão consolidar.

Depois do session-end: memory_consolidate(session_id, multi_page=true, instructions=...). As instruções trocam o
domínio (o prompt de fábrica é para engenharia de software) e pedem um slot de estado do cliente (_slots/), que é
onde o AI Memory substitui fatos em vez de acumular.

Custo: o servidor não tem teto de gasto. O adaptador lê os tokens que o próprio servidor contabiliza
(/admin/status -> providers.llm_workloads, todas as cargas, não só consolidação) e para antes de consolidar
se o gasto passar de AI_MEMORY_LLM_BUDGET_USD.
"""
from __future__ import annotations

import time
import uuid
from urllib.parse import urlencode
from datetime import datetime, timedelta, timezone

from src.adapters.ai_memory import AiMemory, McpError
from src.adapters.base import MemoryItem, Usage, WriteStats
from src.config import env
from src.dataset import Scope, Session
from src.llm import BudgetExceeded, prices

LLM_MODEL = "gpt-6-luna"   # o mesmo de infra/ai-memory/compose.1b.yml (o servidor não informa o modelo na telemetria)
AGENT = "claude-code"      # o servidor só aceita a fala do agente de 5 harnesses de código; não há agente "genérico"

# Vai no campo instructions do memory_consolidate (limite de 2.000 caracteres; o servidor trata como dado, não ordem).
INSTRUCTIONS = """\
DOMINIO: atendimento ao cliente de uma empresa de software (SaaS). NAO e sessao de engenharia de software.
Cada sessao e uma conversa entre um agente da empresa (comercial ou suporte) e um cliente (outra empresa).
O primeiro prompt comeca com [id · data · agente · cliente]. "Cliente:" e a fala do cliente; a resposta do
agente vem no evento Stop. A memoria serve para qualquer agente responder perguntas futuras sobre este cliente.

REGRAS
1. Mantenha um slot _slots/cliente.md (slot_kind "state") com o ESTADO ATUAL do cliente: plano contratado,
   numero de lojas/unidades, contatos e canal preferido, integracoes, condicoes comerciais (precos, descontos,
   prazos), pendencias abertas. Quando um fato mudar, SUBSTITUA o valor e anote a data e o valor anterior,
   ex.: "Plano: Pro (desde 2026-03-10; antes Basico)". Pendencia resolvida sai da lista de abertas.
2. A pagina da conversa deve trazer a DATA da conversa (do cabecalho), o agente, o que o cliente pediu, o que
   foi decidido ou prometido e por quem, e numeros, valores, nomes e prazos LITERAIS.
3. DATAS SEMPRE ABSOLUTAS (AAAA-MM-DD, a data do cabecalho da conversa). Nunca "hoje", "ontem", "semana que vem".
4. Nao invente nem generalize: preserve datas, valores e nomes exatamente como ditos.
5. Escreva em portugues do Brasil.
"""


class AiMemoryLLM(AiMemory):
    name = "ai_memory_llm"

    def __init__(self, tenant_names: dict[str, str], url: str | None = None, token: str | None = None,
                 read_max_chars: int = 6000, budget_usd: float | None = None):
        super().__init__(tenant_names, url, token, read_max_chars)
        self.client.http.timeout = 300.0   # consolidação é síncrona e chama o LLM (timeout do servidor: 300 s)
        self.base = self.client.url[: -len("/mcp")]
        self.budget_usd = budget_usd if budget_usd is not None else float(env("AI_MEMORY_LLM_BUDGET_USD", "0.25"))
        self.baseline = self._llm_counters()
        self.consolidations: list[dict] = []
        self.session_uuid: dict[str, str] = {}

    # ------------------------------------------------------------------ custo (contado pelo servidor)

    def _llm_counters(self) -> dict:
        r = self.client.http.get(self.base + "/admin/status")
        r.raise_for_status()
        rows = (r.json().get("providers") or {}).get("llm_workloads") or []
        tot = {"calls": 0, "errors": 0, "in": 0, "out": 0, "est_in": 0, "est_out": 0, "by_workload": {}}
        for w in rows:
            tot["calls"] += w.get("calls", 0)
            tot["errors"] += w.get("errors", 0)
            tot["in"] += w.get("reported_input_tokens", 0)
            tot["out"] += w.get("reported_output_tokens", 0)
            tot["est_in"] += w.get("estimated_input_tokens", 0)
            tot["est_out"] += w.get("estimated_output_tokens", 0)
            if w.get("calls"):
                tot["by_workload"][w.get("workload", "?")] = w.get("calls", 0)
        return tot

    def _spent(self) -> dict:
        now, b = self._llm_counters(), self.baseline
        d = {k: now[k] - b[k] for k in ("calls", "errors", "in", "out", "est_in", "est_out")}
        # Quando o provedor não devolve usage, cai para a estimativa do servidor (4 caracteres por token).
        tin = d["in"] or d["est_in"]
        tout = d["out"] or d["est_out"]
        p = prices(LLM_MODEL)
        if p is None:
            raise BudgetExceeded(f"sem preço no .env para {LLM_MODEL}: teto da consolidação não pode ser garantido")
        d.update(input_tokens=tin, output_tokens=tout, cost_usd=tin * p[0] + tout * p[2],
                 by_workload=now["by_workload"])
        return d

    # ------------------------------------------------------------------ gravação

    def reset(self) -> None:
        super().reset()
        # 1b': reaproveita uma memória já consolidada (sem gastar LLM de novo) para testar só outra forma de busca.
        self.reuse = env("AI_MEMORY_REUSE_WORKSPACE")
        if self.reuse:
            self.workspace = self.reuse
        self.baseline = self._llm_counters()
        self.consolidations = []
        self.session_uuid = {}

    def _item(self, project: str, event: str, sid: str, body: dict, capture: bool = False) -> dict:
        q = {"event": event, "agent": AGENT, "workspace": self.workspace, "project": project,
             "project_src": "marker", "session_id": sid, "ingest_key": uuid.uuid4().hex}
        if capture:
            q["capture_assistant"] = "1"
        url = self.base + "/hook?" + urlencode(q)
        return {"url": url, "body": {"session_id": sid, **body}}

    def _events(self, session: Session, sid: str) -> list[dict]:
        project = self.project(session.tenant)
        t0 = datetime.combine(session.date, datetime.min.time(), tzinfo=timezone.utc) + timedelta(hours=12)
        ts = (lambda i: (t0 + timedelta(minutes=i)).strftime("%Y-%m-%dT%H:%M:%SZ"))
        head = (f"[{session.id} · {session.date.isoformat()} · agente {session.agent} · "
                f"cliente {self.tenant_names[session.tenant]}]")
        items = [self._item(project, "session-start", sid, {"occurred_at": ts(0)})]
        first = True
        for i, turn in enumerate(session.turns, start=1):
            if turn.role == "user":
                text = f"{head}\nCliente: {turn.content}" if first else f"Cliente: {turn.content}"
                first = False
                items.append(self._item(project, "user-prompt", sid, {"prompt": text, "occurred_at": ts(i)}))
            else:
                marker = {"version": 1, "excerpt": f"Agente: {turn.content}"}
                items.append(self._item(project, "stop", sid,
                                        {"_ai_memory_assistant": marker, "occurred_at": ts(i)}, capture=True))
        items.append(self._item(project, "session-end", sid, {"occurred_at": ts(len(session.turns) + 1)}))
        return items

    def write_session(self, session: Session) -> WriteStats:
        t0 = time.perf_counter()
        if getattr(self, "reuse", None):
            return WriteStats(session.id, 0.0, 0)   # memória já consolidada: nada a gravar
        sid = str(uuid.uuid4())
        self.session_uuid[session.id] = sid
        items = self._events(session, sid)
        r = self.client.http.post(self.base + "/hook/batch", json=items)
        if r.status_code >= 400:
            raise McpError(f"/hook/batch HTTP {r.status_code}: {r.text[:300]}")
        ack = r.json()
        if ack.get("accepted") != len(items):
            raise McpError(f"/hook/batch aceitou {ack.get('accepted')} de {len(items)} eventos: {str(ack)[:300]}")

        spent = self._spent()
        if spent["cost_usd"] >= self.budget_usd:
            raise BudgetExceeded(f"consolidação parou no teto: US$ {spent['cost_usd']:.4f} >= {self.budget_usd:.2f}")
        tc = time.perf_counter()
        res = self.client.tool("memory_consolidate", session_id=sid, multi_page=True, instructions=INSTRUCTIONS)
        # O LLM escreve o caminho da página da sessão copiando o UUID; no smoke ele errou 2 caracteres e a página
        # heurística (só prompts) ficou viva ao lado. Medimos quantas vezes isso acontece.
        paths = [o.get("path") for o in res.get("outcomes", [])]
        self.consolidations.append({"session": session.id, "uuid": sid, "seconds": round(time.perf_counter() - tc, 2),
                                    "pages": paths, "session_path_ok": f"sessions/{sid}.md" in paths, "result": res})
        return WriteStats(session.id, time.perf_counter() - t0, len(items))

    def flush(self) -> None:
        time.sleep(float(env("AI_MEMORY_FLUSH_S", "5")))   # embeddings das páginas novas

    # ------------------------------------------------------------------ leitura

    def _read(self, project: str, path: str | None, hit: dict | None = None) -> MemoryItem | None:
        hit = hit or {}
        body = ""
        if path:
            try:
                body = self.client.tool("memory_read_page", workspace=self.workspace, project=project,
                                        path=path, max_chars=self.read_max_chars).get("body") or ""
            except McpError:
                body = ""
        if not body and not hit.get("snippet"):
            return None
        return MemoryItem(text=body or hit.get("snippet", ""), source=path, score=hit.get("rank"),
                          meta={"title": hit.get("title"), "snippet": hit.get("snippet")})

    def recall(self, query: str, scope: Scope, k: int) -> list[MemoryItem]:
        project = self.project(scope.tenant)
        mode = env("AI_MEMORY_LLM_RECALL", "default")
        if mode == "sessions":
            # 1b': o slot de estado + busca SÓ nas páginas de sessão (path_prefix). Contorna a penalidade de autoridade
            # que o AI Memory aplica a sessions/ (x0,77) e o ruído promovido a concepts/ e gotchas/. Total: k itens.
            slot = self._read(project, "_slots/cliente.md")
            res = self.client.tool("memory_query", workspace=self.workspace, project=project, query=query,
                                   limit=k - 1 if slot else k, path_prefix="sessions/")
            self.last_query = res
            items = [slot] if slot else []
            items += [it for h in res.get("hits", []) if (it := self._read(project, h.get("path"), h))]
            return items[:k]
        # 1b padrão: pin_first põe o slot (página fixada) antes dos resultados da busca.
        res = self.client.tool("memory_query", workspace=self.workspace, project=project, query=query,
                               limit=k, pin_first=True)
        self.last_query = res
        # +3: folga para as páginas fixadas que o pin_first antepõe
        return [it for h in res.get("hits", [])[: k + 3] if (it := self._read(project, h.get("path"), h))]

    def usage(self) -> Usage:
        s = self._spent()
        return Usage(input_tokens=s["input_tokens"], output_tokens=s["output_tokens"], cost_usd=round(s["cost_usd"], 5),
                     note=(f"consolidação no servidor ({LLM_MODEL}): {s['calls']} chamadas LLM, {s['errors']} erros, "
                           f"cargas {s['by_workload']}; {len(self.consolidations)} sessões consolidadas, "
                           f"{sum(len(c['pages']) for c in self.consolidations)} páginas escritas, "
                           f"{sum(not c['session_path_ok'] for c in self.consolidations)} com UUID errado no caminho; "
                           f"{self.client.calls} chamadas MCP; recall={env('AI_MEMORY_LLM_RECALL', 'default')}"
                           f"{'; reuso de ' + self.reuse if getattr(self, 'reuse', None) else ''}"))
