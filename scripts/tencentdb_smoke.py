"""Teste de fumaça da configuração 2a do TencentDB (MemoryCore de fábrica + proxy de medição). Gasta centavos.

Usa 2 conversas reais do cenário, do mesmo cliente (T1, padaria): S01 (onboarding no plano Básico) e S06 (upgrade para
o Pro). Grava numa área descartável (team_id novo) e confere, nesta ordem:
  1. o MemoryCore e o proxy respondem; teto do proxy = gasto atual + US$ 0,05;
  2. as duas conversas entram por /v3/conversation/add (todas as mensagens aceitas);
  3. o pipeline roda sozinho (L1 extração -> L2 cenas -> L3 persona) e para: espera o proxy ficar em silêncio;
  4. o que nasceu em cada camada: fatos L1 (a fala do AGENTE virou fato? "Básico" foi substituído por "Pro"?),
     cenas L2 (texto inteiro) e persona L3;
  5. outro cliente (T2) não vê nada; a busca de uma pergunta da régua; custo real medido no proxy.

Uso (túnel aberto: ssh -N -L 8420:127.0.0.1:8420 -L 8429:127.0.0.1:8429 chatbot):
  $env:PYTHONIOENCODING="utf-8"; .venv\\Scripts\\python scripts\\tencentdb_smoke.py
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx  # noqa: E402

from src.adapters.tencentdb import TencentDB  # noqa: E402
from src.config import usd_brl  # noqa: E402
from src.dataset import Scope, load_scenario  # noqa: E402


def show(title: str, obj, limit: int = 2500) -> None:
    text = obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False, indent=1)
    print(f"\n--- {title}\n{text[:limit]}{' […]' if len(text) > limit else ''}")


def money(usd: float) -> str:
    return f"US$ {usd:.4f} (R$ {usd * usd_brl():.3f})"


def main() -> int:
    os.environ.setdefault("TDAI_RUN_TAG", "smoke2a")
    os.environ.setdefault("TDAI_FLUSH_QUIET_S", "180")
    sc = load_scenario(include_noise=False)
    by_id = {s.id: s for s in sc.sessions}
    mem = TencentDB({t: v["name"] for t, v in sc.tenants.items()}, budget_usd=0.05)

    show("1. /health do MemoryCore", httpx.get(mem.url + "/health", timeout=10).json(), 800)
    mem.reset()
    u = mem.meter()
    print(f"\nrodada descartável: {mem.run} · teto do proxy {money(u['budget_usd'])} · gasto acumulado {money(u['cost_usd'])}")

    t0 = time.time()
    for sid in ("S01", "S06"):
        st = mem.write_session(by_id[sid])
        print(f"2. {sid}: {st.items_written} mensagens aceitas em {st.seconds:.2f} s")
        if sid == "S01":
            # Espera o L1 da S01 antes da S06, como na vida real (conversas em dias diferentes)
            time.sleep(5)

    print(f"\n3. esperando o pipeline parar (silêncio de {os.environ['TDAI_FLUSH_QUIET_S']} s no proxy)…")
    mem.flush()
    print(f"   pipeline parado após {time.time() - t0:.0f} s · {mem.flush_info}")

    ids = mem.ids("T1")
    show("4a. contagem por camada (T1)", mem.counts("T1"), 400)
    l1 = mem.post("/v3/atomic/query", {**ids, "limit": 100}).get("items", [])
    show(f"4b. fatos L1 ({len(l1)})", [f"[{x.get('type')}] {x.get('content')}" for x in l1], 5000)
    scenes = [e for e in mem.post("/v3/scenario/ls", ids).get("entries", []) if not e["path"].endswith("/")]
    for e in scenes:
        c = mem.post("/v3/scenario/read", {**ids, "path": e["path"]}).get("content") or ""
        show(f"4c. cena L2 {e['path']} (resumo: {e.get('summary')})", c, 2500)
    if not scenes:
        print("\n--- 4c. nenhuma cena L2 (o L2 roda 90 s depois do L1; se o flush saiu antes, rode de novo o flush)")
    show("4d. persona L3", mem.post("/v3/core/read", ids).get("content") or "(vazia)", 2500)

    text = " ".join(x.get("content", "") for x in l1) + " ".join(
        mem.post("/v3/scenario/read", {**ids, "path": e["path"]}).get("content") or "" for e in scenes)
    print("\n4e. checagens no texto extraído (L1 + L2):")
    for term in ("Pro", "Básico", "NMB-7Q41", "5%", "TP-20", "WhatsApp", "e-mail"):
        print(f"   {term!r}: {'sim' if term in text else 'não'}")

    other = mem.counts("T2")
    print(f"\n5a. isolamento: T2 vê {other} (tudo deve ser 0)")
    q = "Qual é o plano atual do cliente?"
    items = mem.recall(q, Scope(tenant="T1", agent="suporte"), 8)
    show(f"5b. recall('{q}') · {mem.last_recall}", [f"[{i.source}] {i.text[:300]}" for i in items], 4000)

    us = mem.usage()
    u = mem.meter()
    print(f"\n5c. custo da rodada: {money(us.cost_usd)} · {us.input_tokens} tokens de entrada, {us.output_tokens} de saída")
    print(f"    por modelo (acumulado do proxy): {json.dumps(u['by_model'], ensure_ascii=False)}")
    print(f"    {us.note}")
    print(f"    por conversa: {money(us.cost_usd / 2)} → projeção para 112 conversas: {money(us.cost_usd / 2 * 112)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
