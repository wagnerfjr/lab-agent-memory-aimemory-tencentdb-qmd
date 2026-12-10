"""Adaptador do AI Memory (github.com/akitaonrails/ai-memory, v3.7.2) para a régua do LAB02. Configuração 1a.

Como conversa com a ferramenta: MCP por HTTP (Streamable HTTP, sem estado), JSON-RPC em POST /mcp, com o token
do servidor no cabeçalho Authorization. Nada de hooks: o nosso agente é LangGraph, não um agente de código.

Mapeamento da régua (ver docs/fase1-ai-memory.md):
  tenant  -> project (t1, t2, ...)  · é a fronteira de isolamento; a busca SEMPRE manda o project de quem pergunta
  agente  -> fica no texto da página  · comercial e suporte do mesmo cliente compartilham a memória (perguntas entre agentes)
  rodada  -> workspace novo a cada reset()  · base limpa sem apagar nada no servidor

  write_session -> memory_write_page(path="conversas/<id>.md", título, transcrição)   (sem LLM)
  recall        -> memory_query(limit=k) e memory_read_page em cada hit                  (a busca só devolve ~24 palavras)

Para plugar num agente de cliente é o mesmo par de chamadas; a aplicação tira o project do login, nunca do usuário.
"""
from __future__ import annotations

import itertools
import json
import time
from datetime import datetime

import httpx

from src.adapters.base import MemoryItem, Usage, WriteStats
from src.config import env
from src.dataset import Scope, Session


class McpError(RuntimeError):
    pass


class McpClient:
    """Cliente MCP mínimo: initialize + tools/call. Aceita resposta JSON ou SSE (text/event-stream)."""

    def __init__(self, url: str, token: str | None, timeout: float = 60.0):
        self.url = url.rstrip("/") + "/mcp"
        headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        self.http = httpx.Client(headers=headers, timeout=timeout)
        self._ids = itertools.count(1)
        self.calls = 0

    def _rpc(self, method: str, params: dict) -> dict:
        body = {"jsonrpc": "2.0", "id": next(self._ids), "method": method, "params": params}
        r = self.http.post(self.url, json=body)
        if r.status_code >= 400:
            raise McpError(f"HTTP {r.status_code} em {method}: {r.text[:300]}")
        if "text/event-stream" in r.headers.get("content-type", ""):
            data = [ln[5:].strip() for ln in r.text.splitlines() if ln.startswith("data:")]
            msg = json.loads(data[-1]) if data else {}
        else:
            msg = r.json()
        if msg.get("error"):
            raise McpError(f"{method}: {msg['error']}")
        return msg.get("result", {})

    def initialize(self) -> dict:
        return self._rpc("initialize", {"protocolVersion": "2024-11-05", "capabilities": {},
                                        "clientInfo": {"name": "lab02-harness", "version": "1.0"}})

    def tool(self, name: str, **arguments) -> dict:
        """Chama uma ferramenta e devolve o JSON que ela põe em result.content[].text."""
        self.calls += 1
        res = self._rpc("tools/call", {"name": name, "arguments": arguments})
        text = "".join(c.get("text", "") for c in res.get("content", []) if c.get("type") == "text")
        if res.get("isError"):
            raise McpError(f"{name}: {text[:300]}")
        try:
            return json.loads(text) if text else {}
        except ValueError:
            return {"text": text}


class AiMemory:
    name = "ai_memory"

    def __init__(self, tenant_names: dict[str, str], url: str | None = None, token: str | None = None,
                 read_max_chars: int = 6000):
        self.tenant_names = tenant_names
        self.client = McpClient(url or env("AI_MEMORY_URL", "http://127.0.0.1:49374"),
                                token if token is not None else env("AI_MEMORY_AUTH_TOKEN"))
        self.client.initialize()
        self.read_max_chars = read_max_chars
        self.workspace = ""
        self.last_query: dict = {}   # resposta crua da última busca (para inspeção/depuração)

    @staticmethod
    def project(tenant: str) -> str:
        return tenant.lower()

    def reset(self) -> None:
        # Workspace novo = memória vazia, sem apagar nada (e sem risco de apagar dado errado no servidor).
        tag = env("AI_MEMORY_RUN_TAG", "e5")
        self.workspace = f"lab02-{tag}-{datetime.now().strftime('%Y%m%d%H%M%S')}"

    def write_session(self, session: Session) -> WriteStats:
        t0 = time.perf_counter()
        title = f"{session.id} · {session.date.isoformat()} · agente {session.agent} · {session.title}"
        self.client.tool("memory_write_page", workspace=self.workspace, project=self.project(session.tenant),
                         path=f"conversas/{session.id}.md", title=title,
                         body=session.transcript(self.tenant_names[session.tenant]))
        return WriteStats(session.id, time.perf_counter() - t0, 1)

    def flush(self) -> None:
        # Sem LLM não há consolidação. O embedding da página é calculado na escrita (docs/local-embeddings.md);
        # a espera curta cobre o caso de a fila de embedding ainda estar ocupada.
        time.sleep(float(env("AI_MEMORY_FLUSH_S", "5")))

    def recall(self, query: str, scope: Scope, k: int) -> list[MemoryItem]:
        project = self.project(scope.tenant)
        res = self.client.tool("memory_query", workspace=self.workspace, project=project, query=query, limit=k)
        self.last_query = res
        items = []
        for h in res.get("hits", [])[:k]:
            page = self.client.tool("memory_read_page", workspace=self.workspace, project=project,
                                    path=h["path"], max_chars=self.read_max_chars)
            items.append(MemoryItem(text=page.get("body") or h.get("snippet", ""), source=h.get("path"),
                                    score=h.get("rank"), meta={"title": h.get("title"), "snippet": h.get("snippet")}))
        return items

    def usage(self) -> Usage:
        return Usage(cost_usd=0.0, note=f"sem LLM; embedding local em CPU; {self.client.calls} chamadas MCP")
