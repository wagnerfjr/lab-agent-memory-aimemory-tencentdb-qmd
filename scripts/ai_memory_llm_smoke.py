"""Teste de fumaça da configuração 1b do AI Memory (consolidação por LLM). Gasta centavos de API.

Usa 2 conversas reais do cenário, do mesmo cliente (T1, padaria): S01 (onboarding no plano Básico) e
S06 (upgrade para o Pro). Grava numa área descartável e confere, nesta ordem:
  1. o servidor está com LLM ligado (telemetria em /admin/status);
  2. S01 entra por /hook/batch (todos os eventos aceitos) e a fala do AGENTE foi guardada no evento Stop;
  3. memory_consolidate escreve páginas (lista o que nasceu e o custo da chamada);
  4. S06 entra e consolida: o slot _slots/cliente.md deve dizer Pro (substituição), e não Básico e Pro lado a lado;
  5. a busca com pin_first traz o slot na frente; e o gasto total contado pelo servidor.

Uso (túnel aberto: ssh -N -L 49374:127.0.0.1:49374 chatbot):
  .venv/Scripts/python scripts/ai_memory_llm_smoke.py
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.adapters.ai_memory import McpError  # noqa: E402
from src.adapters.ai_memory_llm import AiMemoryLLM  # noqa: E402
from src.config import usd_brl  # noqa: E402
from src.dataset import Scope, load_scenario  # noqa: E402


def show(title: str, obj, limit: int = 1500) -> None:
    text = obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False, indent=1)
    print(f"\n--- {title}\n{text[:limit]}{' […]' if len(text) > limit else ''}")


def money(usd: float) -> str:
    return f"US$ {usd:.4f} (R$ {usd * usd_brl():.3f})"


def main() -> int:
    os.environ["AI_MEMORY_RUN_TAG"] = "smoke1b"
    sc = load_scenario(include_noise=False)
    by_id = {s.id: s for s in sc.sessions}
    mem = AiMemoryLLM({t: v["name"] for t, v in sc.tenants.items()}, budget_usd=0.05)

    status = mem.client.http.get(mem.base + "/admin/status").json()
    prov = status.get("providers") or {}
    show("1. provedores no servidor (llm deve estar configurado)", {k: v for k, v in prov.items() if k != "llm_workloads"}, 800)

    mem.reset()
    print(f"\nworkspace descartável: {mem.workspace}")
    for sid in ("S01", "S06"):
        st = mem.write_session(by_id[sid])
        c = mem.consolidations[-1]
        print(f"\n2/3. {sid}: {st.items_written} eventos aceitos · consolidação {c['seconds']} s · gasto até aqui "
              f"{money(mem._spent()['cost_usd'])}")
        show(f"resultado do memory_consolidate ({sid})", c["result"], 1200)
        if sid == "S01":
            try:
                obs = mem.client.tool("memory_read_session_observations", session_id=c["uuid"], limit=20, order="asc")
                kinds = [(o.get("kind"), (o.get("body") or "")[:70]) for o in obs.get("observations", [])]
                show("observações de S01 (o 'stop' precisa ter a fala do Agente)", kinds, 1500)
            except McpError as e:
                print(f"(não deu para ler as observações: {e})")

    project = mem.project("T1")
    pages = mem.client.tool("memory_recent", workspace=mem.workspace, project=project, limit=30)
    show("4. páginas do cliente T1 depois das 2 consolidações", [h.get("path") for h in pages.get("hits", pages.get("pages", []))], 1500)
    try:
        slot = mem.client.tool("memory_read_page", workspace=mem.workspace, project=project, path="_slots/cliente.md")
        show("_slots/cliente.md (deve dizer Pro, com a data e o valor anterior)", slot.get("body", slot), 2500)
    except McpError as e:
        print(f"\n_slots/cliente.md não existe: {e}")

    items = mem.recall("Qual é o plano atual da padaria?", Scope(tenant="T1", agent="suporte"), k=4)
    show("5. recall com pin_first (fontes na ordem)", [(i.source, (i.meta or {}).get("title")) for i in items], 1000)

    u = mem.usage()
    print(f"\nGASTO TOTAL (contado pelo servidor): {u.input_tokens} tokens de entrada, {u.output_tokens} de saída · "
          f"{money(u.cost_usd or 0)}\n{u.note}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
