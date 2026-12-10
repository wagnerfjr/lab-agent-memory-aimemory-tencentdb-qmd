"""Teste de fumaça do AI Memory pelo túnel SSH. Não chama a OpenAI; grava só numa área descartável.

Confere, nesta ordem:
  1. o servidor responde e aceita o token (initialize + memory_status);
  2. memory_write_page grava em dois projects diferentes (a e b) do mesmo workspace descartável;
  3. memory_query no project a acha a página de a, e memory_read_page devolve o texto inteiro;
  4. a mesma busca no project a NUNCA traz a página de b (isolamento), nem com a palavra que só existe em b.
Mostra também o JSON cru de uma busca, para conferirmos os campos que o adaptador usa.

Uso (com o túnel aberto: ssh -N -L 49374:127.0.0.1:49374 chatbot):
  .venv/Scripts/python scripts/ai_memory_smoke.py
"""
from __future__ import annotations

import json
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.adapters.ai_memory import McpClient, McpError  # noqa: E402
from src.config import env  # noqa: E402


def main() -> int:
    url, token = env("AI_MEMORY_URL", "http://127.0.0.1:49374"), env("AI_MEMORY_AUTH_TOKEN")
    if not token:
        raise SystemExit("defina AI_MEMORY_AUTH_TOKEN no .env local (o mesmo da VPS)")
    c = McpClient(url, token)
    t0 = time.perf_counter()
    info = c.initialize()
    print(f"1. servidor OK: {info.get('serverInfo')} · {1000 * (time.perf_counter() - t0):.0f} ms")

    ws = f"lab02-smoke-{datetime.now().strftime('%Y%m%d%H%M%S')}"
    a = "# Conversa de teste A\nCliente: o forno da padaria Alfa queima o pão de queijo.\nAgente: ajuste para 180 graus."
    b = "# Conversa de teste B\nCliente: a impressora da oficina Beta trava no boleto.\nAgente: troque o driver zebrafino."
    for proj, body in (("a", a), ("b", b)):
        t0 = time.perf_counter()
        w = c.tool("memory_write_page", workspace=ws, project=proj, path="conversas/teste.md",
                   title=f"teste {proj}", body=body)
        print(f"2. gravou {ws}/{proj}: {w.get('path')} · {1000 * (time.perf_counter() - t0):.0f} ms")

    time.sleep(3)   # dá tempo ao embedding da escrita
    ok = True
    t0 = time.perf_counter()
    q = c.tool("memory_query", workspace=ws, project="a", query="forno queimando pão de queijo", limit=5,
               explain=True)
    ms = 1000 * (time.perf_counter() - t0)
    print(f"3. busca em a: {len(q.get('hits', []))} hit(s) · {ms:.0f} ms · fluxos {q.get('streams_active')}")
    print("   JSON cru (corte):", json.dumps(q, ensure_ascii=False)[:1200])
    if q.get("hits"):
        page = c.tool("memory_read_page", workspace=ws, project="a", path=q["hits"][0]["path"])
        print(f"   read_page: {len(page.get('body', ''))} caracteres · contém 'Alfa'? {'Alfa' in page.get('body', '')}")
    else:
        ok = False
        print("   ERRO: a busca em a não achou a própria página")

    for query in ("impressora travando no boleto", "zebrafino"):
        q = c.tool("memory_query", workspace=ws, project="a", query=query, limit=5)
        text = json.dumps(q, ensure_ascii=False)
        leaked = "Beta" in text or "zebrafino" in text
        ok &= not leaked
        print(f"4. busca em a por {query!r}: {len(q.get('hits', []))} hit(s) · vazou b? {leaked}")

    try:
        st = c.tool("memory_status", workspace=ws, project="a")
        print("   memory_status (corte):", json.dumps(st, ensure_ascii=False)[:600])
    except McpError as e:
        print("   memory_status falhou:", e)
    print("\nOK" if ok else "\nFALHOU (veja acima)")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
