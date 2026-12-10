"""Chamadas à OpenAI com medidor de tokens/custo e teto de gasto.

- UsageMeter (mesma ideia do LAB01): um hook no cliente httpx soma o campo `usage` de toda resposta da API,
  por modelo. Preços NÃO são inventados: vêm do .env (LLM_PRICE_<MODELO>_IN/_OUT/_CACHED, US$ por 1M tokens).
- Budget: antes de cada chamada confere o gasto acumulado; passou do teto, levanta BudgetExceeded e o script para.
- dry_run: não chama a API. Estima os tokens (caracteres / 3,5, conservador para PT-BR) e registra no medidor
  com o nome do modelo real, para a estimativa de custo usar os preços reais.
"""
from __future__ import annotations

import json
import re
import threading
from collections import defaultdict

import httpx

from src.config import env

CHARS_PER_TOKEN = 3.5


class BudgetExceeded(RuntimeError):
    pass


def prices(model: str) -> tuple[float, float, float] | None:
    """(entrada, entrada em cache, saída) em US$/token. Sem _CACHED, cobra o cache como entrada cheia."""
    for name in (model, re.sub(r"-\d{4}-\d{2}-\d{2}$", "", model)):
        key = "LLM_PRICE_" + "".join(c if c.isalnum() else "_" for c in name).upper()
        p_in, p_out, p_cached = env(key + "_IN"), env(key + "_OUT"), env(key + "_CACHED")
        if p_in and p_out:
            return float(p_in) / 1e6, float(p_cached or p_in) / 1e6, float(p_out) / 1e6
    return None


class UsageMeter:
    def __init__(self):
        self._lock = threading.Lock()
        self.by_model = defaultdict(lambda: {"calls": 0, "input_tokens": 0, "cached_tokens": 0, "output_tokens": 0})

    def add(self, model: str, tin: int, tout: int, tcached: int = 0):
        with self._lock:
            m = self.by_model[model]
            m["calls"] += 1
            m["input_tokens"] += tin
            m["output_tokens"] += tout
            m["cached_tokens"] += tcached

    def _record(self, body: bytes):
        try:
            data = json.loads(body)
        except (ValueError, UnicodeDecodeError):
            return
        usage = data.get("usage") or {}
        if not usage:
            return
        details = usage.get("input_tokens_details") or usage.get("prompt_tokens_details") or {}
        self.add(data.get("model", "?"),
                 usage.get("input_tokens", usage.get("prompt_tokens", 0)) or 0,
                 usage.get("output_tokens", usage.get("completion_tokens", 0)) or 0,
                 details.get("cached_tokens", 0) or 0)

    def http_client(self) -> httpx.Client:
        def hook(response: httpx.Response):
            response.read()
            self._record(response.content)
        return httpx.Client(timeout=120, event_hooks={"response": [hook]})

    def cost_usd(self) -> float:
        total = 0.0
        for model, m in self.by_model.items():
            p = prices(model)
            if p is None:
                raise BudgetExceeded(f"sem preço no .env para o modelo {model!r}: teto não pode ser garantido")
            total += (m["input_tokens"] - m["cached_tokens"]) * p[0] + m["cached_tokens"] * p[1] + m["output_tokens"] * p[2]
        return total

    def report(self) -> dict:
        out = {}
        for model, m in self.by_model.items():
            p = prices(model)
            cost = None if p is None else \
                (m["input_tokens"] - m["cached_tokens"]) * p[0] + m["cached_tokens"] * p[1] + m["output_tokens"] * p[2]
            out[model] = dict(m, cost_usd=cost)
        known = all(v["cost_usd"] is not None for v in out.values())
        return {"models": out, "total_cost_usd": sum(v["cost_usd"] or 0 for v in out.values()) if known else None}


class LLM:
    def __init__(self, model: str, meter: UsageMeter, budget_usd: float, dry_run: bool = False,
                 max_output_tokens: int = 1200, reasoning_effort: str | None = None,
                 dry_output_tokens: int = 150):
        self.model, self.meter, self.budget_usd, self.dry_run = model, meter, budget_usd, dry_run
        self.max_output_tokens, self.reasoning_effort = max_output_tokens, reasoning_effort
        self.dry_output_tokens = dry_output_tokens
        self._client = None
        if not dry_run:
            from openai import OpenAI  # import tardio: o dry-run não precisa de chave
            if not env("OPENAI_API_KEY"):
                raise RuntimeError("OPENAI_API_KEY ausente no .env")
            self._client = OpenAI(api_key=env("OPENAI_API_KEY"), http_client=meter.http_client())

    def complete(self, instructions: str, prompt: str) -> tuple[str, dict]:
        spent = self.meter.cost_usd()
        if spent >= self.budget_usd:
            raise BudgetExceeded(f"teto de US$ {self.budget_usd:.2f} atingido (gasto US$ {spent:.4f})")
        if self.dry_run:
            tin = int((len(instructions) + len(prompt)) / CHARS_PER_TOKEN)
            self.meter.add(self.model, tin, self.dry_output_tokens)
            return "[dry-run]", {"input_tokens": tin, "output_tokens": self.dry_output_tokens, "status": "dry-run"}
        kwargs = {"reasoning": {"effort": self.reasoning_effort}} if self.reasoning_effort else {}
        resp = self._client.responses.create(model=self.model, instructions=instructions, input=prompt,
                                             max_output_tokens=self.max_output_tokens, **kwargs)
        u = resp.usage
        return resp.output_text or "", {
            "model": resp.model, "status": resp.status,
            "input_tokens": getattr(u, "input_tokens", None), "output_tokens": getattr(u, "output_tokens", None),
            "reasoning_tokens": getattr(getattr(u, "output_tokens_details", None), "reasoning_tokens", None),
        }


def parse_json_object(text: str) -> dict | None:
    """Primeiro objeto JSON do texto (o juiz às vezes cerca com ```json)."""
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except ValueError:
        return None
