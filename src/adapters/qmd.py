"""Adaptador do QMD (Fase 3) para a régua.

O QMD é um buscador de arquivos markdown, sem API de escrita. Na VPS roda `infra/qmd/qmd-api.mjs`, um serviço
fino sobre o SDK que grava cada conversa como arquivo, reindexa e busca dentro da collection do cliente
(1 collection por cliente; o serviço recusa busca sem cliente).

Configurações (env QMD_MODE):
  factory  3a: pergunta em texto livre -> expansão local (1,7B) + BM25 + vetor + rerank local (0,6B)
  vec      3a': só vetor (embedding local), sem expansão e sem rerank
  agent    3b: o LLM do agente (gpt-6-luna) escreve as consultas lex/vec/hyde em português, como o MCP do QMD prevê;
           o QMD executa BM25 + vetor + RRF + rerank local (sem a expansão local). Teto próprio: QMD_REWRITE_BUDGET_USD.

Reaproveitar um índice já gravado: QMD_REUSE_RUN=<run> (pula gravação e indexação).
"""
from __future__ import annotations

import json
import os
import time
from datetime import datetime

import httpx

from src.adapters.base import MemoryItem, Usage, WriteStats
from src.dataset import Scope, Session
from src.llm import LLM, UsageMeter, parse_json_object

REWRITE_INSTRUCTIONS = """Você prepara buscas num arquivo de conversas de atendimento (empresa de software e seus clientes).
Receba a pergunta de um atendente e devolva SÓ um objeto JSON:
{"lex": [...], "vec": [...], "hyde": "..."}
- lex: 2 ou 3 consultas de palavras-chave para BM25. Cada consulta exige TODAS as suas palavras no documento, então use
  1 a 3 palavras distintivas por consulta (substantivos, nomes, números), sem artigos, preposições ou verbos genéricos.
  Inclua sinônimos prováveis em consultas separadas (ex.: "horário", "ligar", "contato").
- vec: 1 ou 2 frases em português que reformulam a pergunta.
- hyde: um trecho curto (até 2 frases) como a conversa que responde estaria escrita, em português.
Não invente fatos específicos (números, nomes) que não estejam na pergunta."""


def env(name: str, default: str | None = None) -> str | None:
    v = os.environ.get(name)
    return v if v not in (None, "") else default


class QmdError(RuntimeError):
    pass


class Qmd:
    name = "qmd"

    def __init__(self, tenant_names: dict[str, str], url: str | None = None):
        self.tenant_names = tenant_names
        self.url = (url or env("QMD_URL", "http://127.0.0.1:8181")).rstrip("/")
        self.mode = env("QMD_MODE", "factory")
        self.http = httpx.Client(timeout=float(env("QMD_TIMEOUT_S", "900")))
        self.reuse = env("QMD_REUSE_RUN")
        self.run = self.reuse or ""
        self.calls = 0
        self.index_stats: dict = {}
        self.search_s: list[float] = []
        self.rewrites: dict[str, list[dict]] = {}   # pergunta -> consultas (a 2ª passada do run_bench reaproveita)
        self.rewrite_meter = UsageMeter()
        self.rewriter = None
        # cache persistente opcional: a reexecução usa as mesmas consultas (e acerta o cache de rerank do QMD)
        self.rewrite_cache = env("QMD_REWRITE_CACHE")
        if self.rewrite_cache and os.path.exists(self.rewrite_cache):
            with open(self.rewrite_cache, encoding="utf-8") as f:
                self.rewrites = json.load(f)
        self.rewrites_loaded = len(self.rewrites)
        if self.mode == "agent":
            self.rewriter = LLM(env("LLM_MODEL"), self.rewrite_meter, float(env("QMD_REWRITE_BUDGET_USD", "0.02")),
                                max_output_tokens=int(env("LLM_MAX_OUTPUT_TOKENS", "1200")),
                                reasoning_effort=env("LLM_REASONING_EFFORT"))
        h = self.http.get(f"{self.url}/health").json()
        if h.get("status") != "ok":
            raise QmdError(f"qmd-api fora do ar: {h}")

    def post(self, path: str, body: dict) -> dict:
        self.calls += 1
        for attempt in range(6):   # túnel SSH pode cair: espera e tenta de novo (achado 122)
            try:
                r = self.http.post(f"{self.url}{path}", json=body)
                break
            except httpx.TransportError as e:
                if attempt == 5:
                    raise
                print(f"[qmd] {path}: {type(e).__name__}, nova tentativa em 20 s")
                time.sleep(20)
        if r.status_code != 200:
            raise QmdError(f"{path}: HTTP {r.status_code} {r.text[:300]}")
        return r.json()

    @staticmethod
    def tenant_id(tenant: str) -> str:
        return tenant.lower()

    def reset(self) -> None:
        if self.reuse:
            print(f"[qmd] reaproveitando o índice {self.reuse} (sem gravar)")
            return
        tag = env("QMD_RUN_TAG", "3a")
        self.run = f"lab02-{tag}-{datetime.now().strftime('%Y%m%d%H%M%S')}"
        self.post("/reset", {"run": self.run})

    def markdown(self, session: Session) -> str:
        title = f"{session.id} · {session.date.isoformat()} · agente {session.agent} · {session.title}"
        return f"# {title}\n\n{session.transcript(self.tenant_names[session.tenant])}\n"

    def write_session(self, session: Session) -> WriteStats:
        if self.reuse:
            return WriteStats(session.id, 0.0, 0)
        t0 = time.perf_counter()
        self.post("/write", {"run": self.run, "tenant": self.tenant_id(session.tenant), "sid": session.id.lower(),
                             "markdown": self.markdown(session)})
        return WriteStats(session.id, time.perf_counter() - t0, 1)

    def flush(self) -> None:
        if self.reuse:
            return
        self.index_stats = self.post("/index", {"run": self.run})
        print(f"[qmd] índice {self.run}: update {self.index_stats.get('update_s')} s · "
              f"embed {self.index_stats.get('embed_s')} s · {self.index_stats.get('embed')}")

    def rewrite(self, query: str) -> list[dict]:
        """3b: o LLM escreve as consultas. A pergunta original vai primeiro (peso 2× no RRF do QMD)."""
        if query in self.rewrites:
            return self.rewrites[query]
        text, _ = self.rewriter.complete(REWRITE_INSTRUCTIONS, query)
        obj = parse_json_object(text) or {}
        searches = [{"type": "vec", "query": query}]
        searches += [{"type": "lex", "query": q} for q in obj.get("lex", []) if isinstance(q, str) and q.strip()][:3]
        searches += [{"type": "vec", "query": q} for q in obj.get("vec", []) if isinstance(q, str) and q.strip()][:2]
        if isinstance(obj.get("hyde"), str) and obj["hyde"].strip():
            searches.append({"type": "hyde", "query": obj["hyde"]})
        self.rewrites[query] = searches
        if self.rewrite_cache:
            with open(self.rewrite_cache, "w", encoding="utf-8") as f:
                json.dump(self.rewrites, f, ensure_ascii=False, indent=1)
        return searches

    def recall(self, query: str, scope: Scope, k: int) -> list[MemoryItem]:
        body = {"run": self.run, "tenant": self.tenant_id(scope.tenant), "mode": "typed" if self.mode == "agent"
                else self.mode, "query": query, "k": k}
        if self.mode == "agent":
            body["searches"] = self.rewrite(query)
        res = self.post("/search", body)
        self.search_s.append(res.get("took_s", 0.0))
        return [MemoryItem(text=it["body"], source=it["file"], score=it.get("score"), meta={"title": it.get("title")})
                for it in res.get("items", [])[:k]]

    def counts(self, tenant: str) -> int:
        return self.post("/counts", {"run": self.run, "tenant": self.tenant_id(tenant)})["docs"]

    def usage(self) -> Usage:
        s = sorted(self.search_s)
        p50 = s[len(s) // 2] if s else None
        # As 30 primeiras buscas são a 1ª passada (a estimativa do run_bench), ainda sem cache de LLM: é o tempo real.
        f = sorted(self.search_s[:30])
        if f:
            p50 = f"{p50} (1ª passada, sem cache: p50 {f[len(f) // 2]} s, p95 {f[int(len(f) * 0.95) - 1]} s, máx {f[-1]} s)"
        rw = self.rewrite_meter.report()
        if self.mode == "agent":
            m = rw["models"]
            return Usage(input_tokens=sum(v["input_tokens"] for v in m.values()),
                         output_tokens=sum(v["output_tokens"] for v in m.values()), cost_usd=rw["total_cost_usd"],
                         note=(f"reescrita por LLM: {len(self.rewrites)} perguntas ({self.rewrites_loaded} do cache em disco), US$ {rw['total_cost_usd']}; "
                               f"mode=agent (typed + rerank local); run={self.run}; busca no servidor p50 {p50} s; "
                               f"{self.calls} chamadas HTTP"))
        return Usage(cost_usd=0.0, note=(f"sem API: modelos locais em CPU; mode={self.mode}; run={self.run}"
                                         f"{' (reuso)' if self.reuse else ''}; busca no servidor p50 {p50} s "
                                         f"(repetições 2-3 saem do cache de LLM); índice {self.index_stats}; "
                                         f"{self.calls} chamadas HTTP"))
