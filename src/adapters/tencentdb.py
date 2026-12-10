"""Adaptador do TencentDB Agent Memory (MemoryCore, tag v2.0.4 / imagem memory-core:1.0.4) para a régua. Config 2a.

Como conversa com a ferramenta: API HTTP v3 (RPC, tudo POST, envelope {code, message, data}), com
  Authorization: Bearer TDAI_GATEWAY_API_KEY   e   x-tdai-service-id: default   (instância única no standalone).

Mapeamento da régua (ver docs/fase2-tencentdb.md, seção 3):
  tenant -> team_id E user_id  · L2 (cenas) e L3 (persona) isolam só por time+agente e IGNORAM o user_id
                                 (core/profile/profile-scope.ts); por isso o cliente tem de ser o time.
  agente -> agent_id fixo "atendimento" · comercial e suporte do mesmo cliente precisam da mesma memória;
                                 o agente real vai no cabeçalho do texto, como na Fase 1.
  rodada -> prefixo novo no team_id a cada reset()  · base limpa sem apagar nada no servidor.

  write_session -> /v3/conversation/add (todas as falas, com timestamp = data da conversa). Cada fala do cliente conta
                   como 1 "rodada"; com o warm-up de fábrica a 1ª rodada da sessão já dispara o L1 (extração por LLM),
                   que agenda o L2 (agente de cenas) 90 s depois; o L3 (persona) vem depois do L2.
  flush         -> espera o pipeline parar: nenhuma chamada de LLM em voo e nenhuma nova por TDAI_FLUSH_QUIET_S,
                   medido pelo proxy de medição (GET /usage). O MemoryCore não expõe o estado da fila.
  recall        -> o mesmo pacote que o cliente oficial (plugin OpenClaw) injeta: L1 top-k (/v3/atomic/search, BM25),
                   persona L3 (/v3/core/read) e navegação das cenas L2 (/v3/scenario/ls: caminho + resumo).
                   TDAI_RECALL=full também lê o texto das cenas (/v3/scenario/read): o OpenClaw deixa o agente ler
                   com ferramenta; o nosso grafo não tem ferramentas, então "full" simula o agente que sempre lê.

Custo: lido do proxy (tokens e US$ reais de todas as camadas). O teto da rodada é aplicado NO PROXY
(POST /admin/limit = gasto atual + TDAI_BUDGET_USD): passou, a OpenAI nem é chamada.
"""
from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone

import httpx

from src.adapters.base import MemoryItem, Usage, WriteStats
from src.config import env
from src.dataset import Scope, Session

AGENT_ID = "atendimento"


class TdaiError(RuntimeError):
    pass


class TencentDB:
    name = "tencentdb"

    def __init__(self, tenant_names: dict[str, str], url: str | None = None, budget_usd: float | None = None):
        self.tenant_names = tenant_names
        self.url = (url or env("TDAI_URL", "http://127.0.0.1:8420")).rstrip("/")
        self.meter_url = env("TDAI_METER_URL", "http://127.0.0.1:8429").rstrip("/")
        key = env("TDAI_GATEWAY_API_KEY")
        if not key:
            raise TdaiError("defina TDAI_GATEWAY_API_KEY no .env local (o mesmo da VPS)")
        self.meter_key = env("METER_CLIENT_KEY")
        self.http = httpx.Client(timeout=120.0, headers={"Authorization": f"Bearer {key}",
                                                          "x-tdai-service-id": "default"})
        self.budget_usd = budget_usd if budget_usd is not None else float(env("TDAI_BUDGET_USD", "0.60"))
        self.recall_mode = env("TDAI_RECALL", "nav")
        self.run = ""
        self.reuse = None
        self.base_usage: dict = {}
        self.calls = 0
        self.writes = 0
        self.flush_info: dict = {}
        self.last_recall: dict = {}

    # ---------- transporte ----------
    def post(self, path: str, body: dict) -> dict:
        self.calls += 1
        r = self.http.post(self.url + path, json=body)
        try:
            j = r.json()
        except ValueError:
            raise TdaiError(f"{path}: HTTP {r.status_code} sem JSON: {r.text[:200]}")
        if r.status_code >= 400 or j.get("code", 0) != 0:
            raise TdaiError(f"{path}: HTTP {r.status_code} code={j.get('code')} {j.get('message')}")
        return j.get("data") or {}

    def meter(self) -> dict:
        return httpx.get(self.meter_url + "/usage", timeout=10).json()

    def set_limit(self, budget_usd: float) -> None:
        if not self.meter_key:
            raise TdaiError("defina METER_CLIENT_KEY no .env local para o harness ajustar o teto no proxy")
        r = httpx.post(self.meter_url + "/admin/limit", json={"budget_usd": round(budget_usd, 6)},
                       headers={"Authorization": f"Bearer {self.meter_key}"}, timeout=10)
        r.raise_for_status()

    # ---------- escopo ----------
    def ids(self, tenant: str) -> dict:
        t = f"{self.run}-{tenant.lower()}"
        return {"team_id": t, "user_id": t, "agent_id": AGENT_ID}

    # ---------- contrato da régua ----------
    def reset(self) -> None:
        self.base_usage = self.meter()
        self.reuse = env("TDAI_REUSE_RUN")
        if self.reuse:
            self.run = self.reuse   # 2a' etc.: mesma memória já extraída, sem LLM novo
            return
        tag = env("TDAI_RUN_TAG", "2a")
        self.run = f"lab02-{tag}-{datetime.now().strftime('%Y%m%d%H%M%S')}"
        self.set_limit(self.base_usage["cost_usd"] + self.budget_usd)
        self.apply_l1_prompt()

    def apply_l1_prompt(self) -> None:
        """2b: troca as regras de extração do L1 pelo nosso template (modo "template" da v2.0.4).

        O template substitui o trecho de regras do prompt de fábrica; o contrato JSON de saída continua do sistema.
        A configuração vale por (time, agente): aplicamos a cada cliente da rodada, então rodadas anteriores
        (2a) continuam com o prompt de fábrica. Sem TDAI_L1_TEMPLATE, nada muda.
        """
        path = env("TDAI_L1_TEMPLATE")
        self.l1_prompt_id = None
        if not path:
            return
        text = open(path, encoding="utf-8").read().strip()
        created = self.post("/v3/memory-prompt/create", {"name": f"{self.run}-l1", "layer": "l1",
                                                         "prompt": text, "mode": "template"})
        self.l1_prompt_id = created["memory_prompt_id"]
        for tenant in self.tenant_names:
            ids = self.ids(tenant)
            self.post("/v3/memory-prompt/set", {"action": "apply", "layer": "l1", "memory_prompt_id": self.l1_prompt_id,
                                                "team_id": ids["team_id"], "agent_ids": [AGENT_ID]})
        print(f"[tencentdb] prompt L1 {self.l1_prompt_id} aplicado a {len(self.tenant_names)} clientes ({path})")

    def messages(self, s: Session) -> list[dict]:
        base = datetime(s.date.year, s.date.month, s.date.day, 12, 0, tzinfo=timezone.utc)
        head = f"[{s.id} · {s.date.isoformat()} · agente {s.agent} · cliente {self.tenant_names[s.tenant]}]"
        out, first_user = [], True
        for i, t in enumerate(s.turns):
            content = t.content
            if t.role == "user" and first_user:
                content, first_user = f"{head}\n{content}", False
            ts = (base + timedelta(minutes=i)).strftime("%Y-%m-%dT%H:%M:%SZ")
            out.append({"role": "user" if t.role == "user" else "assistant", "content": content[:8192],
                        "timestamp": ts, "recorded_at": ts})
        return out

    def write_session(self, session: Session) -> WriteStats:
        t0 = time.perf_counter()
        if self.reuse:
            return WriteStats(session.id, 0.0, 0)
        u = self.meter()
        if u["cost_usd"] >= u["budget_usd"]:
            raise TdaiError(f"teto do proxy atingido (US$ {u['cost_usd']:.4f} de {u['budget_usd']:.4f}); parei de gravar")
        msgs = self.messages(session)
        data = self.post("/v3/conversation/add", {**self.ids(session.tenant), "session_id": f"{self.run}-{session.id}",
                                                  "messages": msgs})
        if data.get("total_count") != len(msgs):
            raise TdaiError(f"{session.id}: servidor aceitou {data.get('total_count')} de {len(msgs)} mensagens")
        self.writes += 1
        return WriteStats(session.id, time.perf_counter() - t0, len(msgs))

    def flush(self) -> None:
        """Espera o pipeline assíncrono (L1 -> L2 -> L3) parar de chamar o LLM."""
        if self.reuse:
            return
        quiet = float(env("TDAI_FLUSH_QUIET_S", "180"))     # > atraso de fábrica do L2 (90 s) com folga
        max_s = float(env("TDAI_FLUSH_MAX_S", "5400"))
        t0 = time.time()
        while True:
            u = self.meter()
            started = u["calls"] > self.base_usage["calls"]
            idle_for = u["now"] - (u["last_call_end"] or t0)
            if u["in_flight"] == 0 and started and idle_for >= quiet:
                break
            if time.time() - t0 > max_s:
                print(f"[tencentdb] flush: desisti após {max_s:.0f} s (pipeline ainda ativo?)")
                break
            if u["cost_usd"] >= u["budget_usd"] and u["in_flight"] == 0 and idle_for >= 30:
                print("[tencentdb] flush: teto do proxy atingido; o pipeline foi cortado (resultado incompleto)")
                break
            time.sleep(10)
        self.flush_info = {"seconds": round(time.time() - t0), "llm_calls": u["calls"] - self.base_usage["calls"],
                           "refused": u["refused"] - self.base_usage.get("refused", 0)}

    def recall(self, query: str, scope: Scope, k: int) -> list[MemoryItem]:
        ids = self.ids(scope.tenant)
        hits = self.post("/v3/atomic/search", {**ids, "query": query[:2048], "limit": k}).get("items", [])
        items = [MemoryItem(text=h.get("content", ""), source=f"L1 {h.get('type', '')}".strip(),
                            score=h.get("score"), meta={"id": h.get("id")}) for h in hits]
        core = self.post("/v3/core/read", ids).get("content")
        if core:
            items.append(MemoryItem(text=core, source="L3 persona"))
        entries = [e for e in self.post("/v3/scenario/ls", ids).get("entries", []) if not e["path"].endswith("/")]
        if entries and self.recall_mode == "full":
            for e in entries:
                c = self.post("/v3/scenario/read", {**ids, "path": e["path"]}).get("content")
                if c:
                    items.append(MemoryItem(text=c, source=f"L2 cena {e['path']}"))
        elif entries:
            nav = "\n".join(f"- {e['path']}: {e.get('summary') or ''}" for e in entries)
            items.append(MemoryItem(text=nav, source="L2 navegação das cenas"))
        self.last_recall = {"l1": len(hits), "persona": bool(core), "scenes": len(entries)}
        return items

    def counts(self, tenant: str) -> dict:
        """Quantos itens há em cada camada para um cliente (para o smoke e o relatório)."""
        ids = self.ids(tenant)
        return {"L0": self.post("/v3/conversation/count", ids).get("total"),
                "L1": self.post("/v3/atomic/count", ids).get("total"),
                "L2": self.post("/v3/scenario/count", ids).get("total"),
                "L3": self.post("/v3/core/count", ids).get("total")}

    def usage(self) -> Usage:
        u, b = self.meter(), self.base_usage
        d = lambda k: u.get(k, 0) - b.get(k, 0)  # noqa: E731
        note = (f"proxy: {d('calls')} chamadas de LLM ({d('errors')} com erro, {d('refused')} recusadas pelo teto), "
                f"{d('cached_tokens')} tokens em cache, {d('reasoning_tokens')} de raciocínio; {self.writes} conversas "
                f"gravadas; flush {self.flush_info}; recall={self.recall_mode}; run={self.run}"
                f"{' (reuso)' if self.reuse else ''}; {self.calls} chamadas HTTP ao MemoryCore")
        return Usage(input_tokens=d("input_tokens"), output_tokens=d("output_tokens"),
                     cost_usd=round(d("cost_usd"), 6), note=note)
