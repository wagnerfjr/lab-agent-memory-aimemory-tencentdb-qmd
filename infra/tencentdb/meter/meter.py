"""Proxy de medição para APIs compatíveis com a OpenAI (LAB02, Fase 2). Só biblioteca padrão do Python.

Por que existe: o TencentDB MemoryCore chama o LLM sozinho (extração L1, dedup, agente de cena L2, persona L3) e não
registra tokens nem tem teto de gasto. Este proxy fica no meio, no mesmo projeto Compose:

    MemoryCore --(chave do proxy)--> meter:8429/v1 --(chave real)--> api.openai.com/v1

O que ele faz:
  1. Conta o `usage` de cada resposta (entrada, entrada em cache, saída) e calcula US$ pela tabela de preços.
  2. Teto: se o gasto acumulado já passou do limite, responde 429 sem chamar a OpenAI (o MemoryCore registra erro
     e segue; nada de conta surpresa). Chamadas já em voo terminam, então o estouro máximo é o de poucas chamadas.
  3. Guarda a chave real só aqui: o MemoryCore recebe METER_CLIENT_KEY, que não vale nada fora deste proxy.
  4. GET /usage diz quanto foi gasto e quando foi a última chamada (o harness usa para saber se o pipeline parou).
  5. Ajuste de compatibilidade para modelos de raciocínio (gpt-5*, gpt-6*, o*) em Chat Completions: troca
     `max_tokens` por `max_completion_tokens` (se vier), acrescenta `reasoning_effort` configurado e, quando a chamada
     tem ferramentas (agente de cenas L2), força `reasoning_effort=none`, porque a OpenAI recusa ferramentas com
     raciocínio nesse endpoint (erro visto no smoke de 2026-12-09).

O total fica em METER_STATE (volume), para o teto valer mesmo se o contêiner reiniciar.

Rotas:
  POST /v1/...          repassa para METER_UPSTREAM (exige Authorization: Bearer METER_CLIENT_KEY)
  GET  /usage           totais (sem segredo; porta só em 127.0.0.1)
  POST /admin/limit     {"budget_usd": 0.85}  muda o teto acumulado (exige a mesma chave)
  GET  /health
"""
from __future__ import annotations

import json
import os
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

UPSTREAM = os.environ.get("METER_UPSTREAM", "https://api.openai.com/v1").rstrip("/")
UPSTREAM_KEY = os.environ.get("OPENAI_API_KEY", "")
CLIENT_KEY = os.environ.get("METER_CLIENT_KEY", "")
STATE_PATH = os.environ.get("METER_STATE", "/state/usage.json")
REASONING_EFFORT = os.environ.get("METER_REASONING_EFFORT", "").strip()
REASONING_PREFIXES = tuple(p.strip() for p in os.environ.get("METER_REASONING_MODELS", "gpt-5,gpt-6,o1,o3,o4").split(",") if p.strip())
TIMEOUT_S = float(os.environ.get("METER_TIMEOUT_S", "240"))


def parse_prices(raw: str) -> dict[str, tuple[float, float, float]]:
    """"gpt-6-luna=0.10/0.01/0.50;text-embedding-3-small=0.02/0.02/0" -> {modelo: (in, cached, out)} US$/1M."""
    out = {}
    for item in filter(None, (x.strip() for x in raw.split(";"))):
        name, vals = item.split("=", 1)
        i, c, o = (float(v) for v in vals.split("/"))
        out[name.strip()] = (i, c, o)
    return out


PRICES = parse_prices(os.environ.get("METER_PRICES", ""))
LOCK = threading.Lock()


def load_state() -> dict:
    try:
        with open(STATE_PATH, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"budget_usd": float(os.environ.get("METER_BUDGET_USD", "0")), "calls": 0, "errors": 0,
                "refused": 0, "input_tokens": 0, "cached_tokens": 0, "output_tokens": 0, "reasoning_tokens": 0,
                "cost_usd": 0.0, "by_model": {}, "last_call_end": None, "unpriced_calls": 0}


STATE = load_state()
IN_FLIGHT = 0


def save_state() -> None:
    os.makedirs(os.path.dirname(STATE_PATH) or ".", exist_ok=True)
    tmp = STATE_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(STATE, f, indent=1)
    os.replace(tmp, STATE_PATH)


def price_for(model: str) -> tuple[float, float, float] | None:
    if model in PRICES:
        return PRICES[model]
    # a OpenAI devolve o modelo com data (gpt-6-luna-2026-xx-xx): casa pelo prefixo mais longo
    best = max((m for m in PRICES if model.startswith(m)), key=len, default=None)
    return PRICES[best] if best else None


def record(model: str, usage: dict, ok: bool) -> float:
    inp = int(usage.get("prompt_tokens") or usage.get("input_tokens") or 0)
    out = int(usage.get("completion_tokens") or usage.get("output_tokens") or 0)
    cached = int((usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0)
    reasoning = int((usage.get("completion_tokens_details") or {}).get("reasoning_tokens") or 0)
    p = price_for(model)
    cost = ((inp - cached) * p[0] + cached * p[1] + out * p[2]) / 1e6 if p else 0.0
    with LOCK:
        s = STATE
        s["calls"] += 1
        s["errors"] += 0 if ok else 1
        s["unpriced_calls"] += 0 if (p or not (inp or out)) else 1
        s["input_tokens"] += inp
        s["cached_tokens"] += cached
        s["output_tokens"] += out
        s["reasoning_tokens"] += reasoning
        s["cost_usd"] += cost
        m = s["by_model"].setdefault(model or "?", {"calls": 0, "input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0})
        m["calls"] += 1
        m["input_tokens"] += inp
        m["output_tokens"] += out
        m["cost_usd"] += cost
        s["last_call_end"] = time.time()
        save_state()
    return cost


def adapt_body(body: dict) -> list[str]:
    """Ajustes mínimos para modelos de raciocínio em Chat Completions. Devolve o que mudou (vai para o log)."""
    changes = []
    model = str(body.get("model", ""))
    if model.startswith(REASONING_PREFIXES):
        if "max_tokens" in body:
            body["max_completion_tokens"] = body.pop("max_tokens")
            changes.append("max_tokens->max_completion_tokens")
        if "temperature" in body and body["temperature"] not in (None, 1):
            body.pop("temperature")
            changes.append("-temperature")
        if body.get("tools") and "messages" in body:
            # A OpenAI recusa ferramentas + raciocínio em Chat Completions para estes modelos ("use /v1/responses or
            # set reasoning_effort to 'none'"). O agente de cenas (L2) usa ferramentas: vai sem raciocínio.
            if body.get("reasoning_effort") != "none":
                body["reasoning_effort"] = "none"
                changes.append("reasoning_effort=none(tools)")
        elif REASONING_EFFORT and "reasoning_effort" not in body and "messages" in body:
            body["reasoning_effort"] = REASONING_EFFORT
            changes.append(f"reasoning_effort={REASONING_EFFORT}")
    return changes


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # o log por chamada é feito em _proxy, em uma linha
        pass

    def _send(self, status: int, payload: dict | bytes, ctype: str = "application/json") -> None:
        data = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _authorized(self) -> bool:
        return bool(CLIENT_KEY) and self.headers.get("Authorization", "") == f"Bearer {CLIENT_KEY}"

    def _body(self) -> bytes:
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n) if n else b""

    def do_GET(self):
        if self.path == "/health":
            return self._send(200, {"status": "ok"})
        if self.path == "/usage":
            with LOCK:
                snap = dict(STATE, in_flight=IN_FLIGHT, now=time.time())
            return self._send(200, snap)
        return self._send(404, {"error": "not found"})

    def do_POST(self):
        if self.path == "/admin/limit":
            if not self._authorized():
                return self._send(401, {"error": "unauthorized"})
            try:
                budget = float(json.loads(self._body() or b"{}")["budget_usd"])
            except (ValueError, KeyError, TypeError):
                return self._send(400, {"error": "body: {\"budget_usd\": number}"})
            with LOCK:
                STATE["budget_usd"] = budget
                save_state()
            print(f"[meter] teto ajustado para US$ {budget:.4f} (gasto US$ {STATE['cost_usd']:.4f})", flush=True)
            return self._send(200, {"budget_usd": budget, "cost_usd": STATE["cost_usd"]})
        if self.path.startswith("/v1/"):
            return self._proxy()
        return self._send(404, {"error": "not found"})

    def _proxy(self):
        global IN_FLIGHT
        if not self._authorized():
            return self._send(401, {"error": {"message": "meter: chave do cliente inválida", "type": "auth"}})
        raw = self._body()
        try:
            body = json.loads(raw or b"{}")
        except ValueError:
            return self._send(400, {"error": {"message": "meter: corpo não é JSON", "type": "invalid_request"}})
        if body.get("stream"):
            # O MemoryCore usa generateText (sem streaming) por padrão; recusar deixa explícito que nada passa sem contar.
            return self._send(400, {"error": {"message": "meter: streaming não suportado", "type": "invalid_request"}})
        with LOCK:
            spent, budget = STATE["cost_usd"], STATE["budget_usd"]
            if spent >= budget:
                STATE["refused"] += 1
                save_state()
                refuse = True
            else:
                refuse = False
                IN_FLIGHT += 1
        model = str(body.get("model", "?"))
        if refuse:
            print(f"[meter] RECUSADO {self.path} {model}: teto US$ {budget:.4f} atingido (gasto US$ {spent:.4f})", flush=True)
            return self._send(429, {"error": {"message": f"meter: teto de US$ {budget:.4f} atingido",
                                              "type": "insufficient_quota", "code": "budget_exceeded"}})
        changes = adapt_body(body)
        t0 = time.time()
        req = urllib.request.Request(UPSTREAM + self.path[3:], data=json.dumps(body).encode(), method="POST",
                                     headers={"Content-Type": "application/json", "Authorization": f"Bearer {UPSTREAM_KEY}"})
        status, data, ok = 502, b"", False
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
                status, data, ok = r.status, r.read(), True
        except urllib.error.HTTPError as e:
            status, data = e.code, e.read()
        except Exception as e:  # rede, timeout
            data = json.dumps({"error": {"message": f"meter: falha ao chamar upstream: {type(e).__name__}"}}).encode()
        finally:
            with LOCK:
                IN_FLIGHT -= 1
        usage, resp_model = {}, model
        try:
            j = json.loads(data)
            usage, resp_model = j.get("usage") or {}, j.get("model") or model
        except ValueError:
            pass
        cost = record(resp_model, usage, ok)
        detail = "" if ok else " erro=" + data[:200].decode("utf-8", "replace").replace("\n", " ")
        print(f"[meter] {status} {self.path} {resp_model} in={usage.get('prompt_tokens', 0)} "
              f"out={usage.get('completion_tokens', 0)} US$ {cost:.5f} total US$ {STATE['cost_usd']:.4f} "
              f"{time.time() - t0:.1f}s {','.join(changes)}{detail}", flush=True)
        return self._send(status, data)


def main() -> None:
    if not UPSTREAM_KEY or not CLIENT_KEY:
        raise SystemExit("defina OPENAI_API_KEY e METER_CLIENT_KEY")
    if not PRICES:
        raise SystemExit("defina METER_PRICES (sem preço não há teto)")
    if "METER_BUDGET_USD" in os.environ and not os.path.exists(STATE_PATH):
        STATE["budget_usd"] = float(os.environ["METER_BUDGET_USD"])
    save_state()
    port = int(os.environ.get("METER_PORT", "8429"))
    print(f"[meter] ouvindo :{port} -> {UPSTREAM} · teto US$ {STATE['budget_usd']:.4f} · gasto US$ "
          f"{STATE['cost_usd']:.4f} · preços {sorted(PRICES)}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
