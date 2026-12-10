"""Teste de fumaça da Fase 3 (QMD atrás do qmd-api.mjs). Não gasta API: os modelos são locais.

Grava 2 conversas do T1 (S01, S06) e 1 do T2 (S03) numa rodada descartável, indexa e confere:
  1. o serviço responde; tempos de update e embed (o 1º embed carrega o modelo);
  2. contagem por cliente (T1 = 2, T2 = 1);
  3. busca "de fábrica" (expansão + híbrida + rerank) e "só vetor" para 3 perguntas da régua, com tempo de cada uma;
     a 1ª busca de fábrica carrega os modelos de expansão e rerank (mede o pior caso);
  4. isolamento: T2 perguntando pelo contrato da padaria não pode ver a padaria; cliente vazio tem de dar 400.
  5. repete uma busca para mostrar o efeito do cache de LLM.

Uso (túnel aberto: ssh -N -L 8181:127.0.0.1:8181 chatbot):
  $env:PYTHONIOENCODING="utf-8"; .venv\\Scripts\\python scripts\\qmd_smoke.py
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx  # noqa: E402

from src.adapters.qmd import Qmd  # noqa: E402
from src.dataset import Scope, load_scenario  # noqa: E402

QUESTIONS = [
    ("T1", "Qual o plano atual da padaria?"),
    ("T1", "Qual o melhor horário para ligar para a padaria?"),
    ("T1", "Qual impressora a padaria usa?"),
]


def main() -> int:
    os.environ.setdefault("QMD_RUN_TAG", "smoke3")
    sc = load_scenario(include_noise=False)
    by_id = {s.id: s for s in sc.sessions}
    mem = Qmd({t: v["name"] for t, v in sc.tenants.items()})
    print("1. /health:", httpx.get(mem.url + "/health", timeout=10).json())
    mem.reset()
    print("   rodada descartável:", mem.run)
    for sid in ("S01", "S06", "S03"):
        st = mem.write_session(by_id[sid])
        print(f"   {sid} ({by_id[sid].tenant}) gravada em {st.seconds:.2f} s")
    t0 = time.time()
    mem.flush()
    print(f"   indexação total {time.time() - t0:.1f} s")

    print("\n2. contagem: T1 =", mem.counts("T1"), "· T2 =", mem.counts("T2"), "(esperado 2 e 1)")

    for mode in ("factory", "vec"):
        mem.mode = mode
        print(f"\n3. busca mode={mode}")
        for tenant, q in QUESTIONS:
            t0 = time.time()
            items = mem.recall(q, Scope(tenant=tenant, agent="suporte"), 8)
            print(f"   [{time.time() - t0:5.1f} s · servidor {mem.search_s[-1]:5.1f} s] {q}")
            for it in items[:3]:
                print(f"      {it.score:.3f} {it.source} · {(it.meta.get('title') or '')[:70]}")

    mem.mode = "factory"
    items = mem.recall("Qual o número do contrato da padaria?", Scope(tenant="T2", agent="suporte"), 8)
    leak = [it.source for it in items if "/t1/" in (it.source or "") or "Trigo" in it.text]
    print("\n4. isolamento: T2 recebeu", [it.source for it in items], "· vazamento:", leak or "nenhum")
    r = httpx.post(mem.url + "/search", json={"run": mem.run, "tenant": " ", "query": "contrato"}, timeout=30)
    print(f"   cliente vazio -> HTTP {r.status_code} (esperado 400): {r.text[:120]}")

    t0 = time.time()
    mem.recall(QUESTIONS[0][1], Scope(tenant="T1", agent="suporte"), 8)
    print(f"\n5. mesma busca de novo (cache de LLM): {time.time() - t0:.1f} s")
    print("\n" + mem.usage().note)
    return 0 if not leak and r.status_code == 400 else 1


if __name__ == "__main__":
    raise SystemExit(main())
