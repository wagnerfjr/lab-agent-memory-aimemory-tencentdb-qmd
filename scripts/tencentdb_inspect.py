"""Mostra o que o TencentDB guardou para um cliente numa rodada, camada por camada. Só leitura, não gasta LLM.

  L0  conversas cruas (agrupadas por sessão, com data e quem falou)
  L1  fatos atômicos extraídos pelo LLM (tipo + texto)
  L2  cenas (arquivo markdown inteiro)
  L3  persona

O nome da rodada (run) sai no começo do smoke e do run_bench ("rodada descartável: lab02-..."), e também no campo
`note` do summary.json de cada resultado.

Uso (túnel aberto):
  .venv\\Scripts\\python scripts\\tencentdb_inspect.py --run lab02-smoke2a-20261209162043 --tenant T1
  .venv\\Scripts\\python scripts\\tencentdb_inspect.py --run <run> --tenant T2 --layers L1,L2
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.adapters.tencentdb import TencentDB  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True, help="nome da rodada, ex.: lab02-smoke2a-20261209162043")
    ap.add_argument("--tenant", default="T1")
    ap.add_argument("--layers", default="L0,L1,L2,L3")
    a = ap.parse_args()
    layers = set(a.layers.upper().split(","))

    mem = TencentDB({}, budget_usd=0)
    mem.run = a.run
    ids = mem.ids(a.tenant)
    print(f"rodada {a.run} · cliente {a.tenant} · team_id={ids['team_id']} · contagem {mem.counts(a.tenant)}")

    if "L0" in layers:
        msgs, off = [], 0
        while True:
            page = mem.post("/v3/conversation/query", {**ids, "limit": 100, "offset": off})
            msgs += page.get("messages", [])
            off += 100
            if off >= (page.get("total") or 0):
                break
        by_s: dict[str, list] = {}
        for m in msgs:
            by_s.setdefault(m.get("session_id") or "?", []).append(m)
        print(f"\n===== L0 · {len(msgs)} mensagens em {len(by_s)} sessões")
        for sid, ms in sorted(by_s.items(), key=lambda kv: min(x.get("timestamp") or "" for x in kv[1])):
            ms.sort(key=lambda x: x.get("timestamp") or "")
            print(f"\n--- sessão {sid} · {ms[0].get('timestamp')}")
            for m in ms:
                quem = "Cliente" if m["role"] == "user" else "Agente "
                print(f"  {quem}: {m['content']}")

    if "L1" in layers:
        items = mem.post("/v3/atomic/query", {**ids, "limit": 100}).get("items", [])
        print(f"\n===== L1 · {len(items)} fatos")
        for x in sorted(items, key=lambda x: x.get("created_at") or ""):
            print(f"  [{x.get('type')}] {x.get('content')}")

    if "L2" in layers:
        entries = [e for e in mem.post("/v3/scenario/ls", ids).get("entries", []) if not e["path"].endswith("/")]
        print(f"\n===== L2 · {len(entries)} cenas")
        for e in entries:
            c = mem.post("/v3/scenario/read", {**ids, "path": e["path"]}).get("content")
            print(f"\n--- {e['path']} (resumo: {e.get('summary')})\n{c}")

    if "L3" in layers:
        print(f"\n===== L3 · persona\n{mem.post('/v3/core/read', ids).get('content') or '(vazia)'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
