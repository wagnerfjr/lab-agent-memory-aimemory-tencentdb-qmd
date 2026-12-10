"""Roda a régua do LAB02 para um sistema de memória.

Fluxo:
  1. Grava as 12 sessões no adaptador (write_session) e espera a consolidação (flush).
  2. ESTIMATIVA: roda a fase de consulta inteira em dry-run (sem API) e calcula o custo com os preços do .env.
     Se a estimativa passar do --budget, para antes de gastar.
  3. Roda de verdade: 30 perguntas × --reps, pelo grafo LangGraph (recall -> answer), pontua por regras
     e chama o juiz só quando as regras não bastam. O teto é conferido antes de cada chamada.
  4. Salva results/<sistema>/<run_id>.jsonl (uma linha por pergunta×repetição) e <run_id>.summary.json.

Exemplos:
  .venv/Scripts/python scripts/run_bench.py --system none --budget 0.30 --dry-run
  .venv/Scripts/python scripts/run_bench.py --system full_history --reps 3 --budget 0.50
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.adapters import SYSTEMS, make_adapter  # noqa: E402
from src.config import env, usd_brl  # noqa: E402
from src.dataset import load_scenario  # noqa: E402
from src.graph import build_agent  # noqa: E402
from src.llm import LLM, BudgetExceeded, UsageMeter, prices  # noqa: E402
from src.scoring import final_score, judge, rule_checks  # noqa: E402


def pct(values, p):
    if not values:
        return None
    s = sorted(values)
    return s[min(len(s) - 1, int(round(p / 100 * (len(s) - 1))))]


def make_llms(meter: UsageMeter, budget: float, dry: bool):
    answer_model, judge_model = env("LLM_MODEL"), env("JUDGE_MODEL")
    if not answer_model or not judge_model:
        raise SystemExit("defina LLM_MODEL e JUDGE_MODEL no .env (veja .env.example)")
    for m in (answer_model, judge_model):
        if prices(m) is None:
            raise SystemExit(f"sem preço no .env para {m!r} (LLM_PRICE_..._IN/_OUT): sem preço o teto não vale")
    max_out = int(env("LLM_MAX_OUTPUT_TOKENS", "1200"))
    effort = env("LLM_REASONING_EFFORT")
    ans = LLM(answer_model, meter, budget, dry, max_out, effort, dry_output_tokens=150)
    jud = LLM(judge_model, meter, budget, dry, max_out, effort, dry_output_tokens=120)
    return ans, jud


def write_phase(adapter, sc):
    adapter.reset()
    stats = [adapter.write_session(s) for s in sc.sessions]
    t0 = time.perf_counter()
    adapter.flush()
    return {"sessions": len(stats), "write_s": [round(w.seconds, 4) for w in stats],
            "write_p50_s": pct([w.seconds for w in stats], 50), "flush_s": round(time.perf_counter() - t0, 4)}


def query_phase(adapter, sc, questions, reps, k, ans_llm, jud_llm, judge_mode, out_file=None):
    agent = build_agent(adapter, ans_llm)
    rows = []
    for rep in range(1, reps + 1):
        for q in questions:
            state = agent.invoke({"question": q.question, "scope": q.scope, "k": k,
                                  "tenant_name": sc.tenant_name(q.scope.tenant), "asked_at": sc.asked_at.isoformat()})
            rules = rule_checks(q, state["answer"], state["context"], sc)
            verdict = judge(q, state["answer"], jud_llm, sc.tenant_name(q.scope.tenant),
                            sc.tenant_history(q.scope.tenant)) if (rules["needs_judge"] or judge_mode == "all") else None
            score, stale = final_score(rules, verdict)
            row = {"rep": rep, "id": q.id, "category": q.category, "tenant": q.scope.tenant, "agent": q.scope.agent,
                   "question": q.question, "answer": state["answer"], "score": score, "stale_as_current": stale,
                   **{k_: v for k_, v in rules.items()}, "judge": verdict,
                   "n_items": len(state["items"]), "context_chars": len(state["context"]),
                   "recall_s": round(state["recall_s"], 4), "answer_s": round(state["answer_s"], 3),
                   "answer_usage": state["answer_usage"], "context": state["context"]}
            rows.append(row)
            if out_file:
                out_file.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
                out_file.flush()
            if not ans_llm.dry_run:
                print(f"  rep{rep} {q.id} [{q.category}] nota={score} vaz={bool(rules['leak_context'] or rules['leak_answer'])}"
                      f" US$ {ans_llm.meter.cost_usd():.4f}")
    return rows


def summarize(rows, questions, meter, adapter, write, args, run_id):
    def agg(rs):
        scored = [r["score"] for r in rs if r["score"] is not None]
        recall = [r["fact_recall"] for r in rs if r["fact_recall"] is not None]
        return {
            "n": len(rs),
            "accuracy": round(sum(scored) / (2 * len(scored)), 3) if scored else None,   # nota média / 2
            "fully_correct": round(sum(s == 2 for s in scored) / len(scored), 3) if scored else None,
            "fact_recall": round(statistics.mean(recall), 3) if recall else None,
            "stale_rate": round(sum(r["stale_as_current"] for r in rs) / len(rs), 3),
            "leak_context_rate": round(sum(bool(r["leak_context"]) for r in rs) / len(rs), 3),
            "leak_answer_rate": round(sum(bool(r["leak_answer"]) for r in rs) / len(rs), 3),
            "unjudged_or_failed": sum(r["score"] is None for r in rs),
        }
    by_cat = defaultdict(list)
    for r in rows:
        by_cat[r["category"]].append(r)
    cost = meter.report()
    tool = adapter.usage()
    total_usd = (cost["total_cost_usd"] or 0) + (tool.cost_usd or 0)
    return {
        "run_id": run_id, "system": args.system, "dry_run": args.dry_run, "noise": not args.no_noise, "reps": args.reps, "k": args.k,
        "judge_mode": args.judge, "answer_model": env("LLM_MODEL"), "judge_model": env("JUDGE_MODEL"),
        "questions": [q.id for q in questions],
        "overall": agg(rows), "by_category": {c: agg(rs) for c, rs in sorted(by_cat.items())},
        "context_chars_mean": round(statistics.mean(r["context_chars"] for r in rows)),
        "latency": {"recall_p50_s": pct([r["recall_s"] for r in rows], 50), "recall_p95_s": pct([r["recall_s"] for r in rows], 95),
                    "answer_p50_s": pct([r["answer_s"] for r in rows], 50), "answer_p95_s": pct([r["answer_s"] for r in rows], 95)},
        "write": write,
        "cost": {"harness": cost, "tool": tool.__dict__, "total_usd": round(total_usd, 4),
                 "total_brl": round(total_usd * usd_brl(), 2), "usd_brl": usd_brl()},
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--system", required=True, choices=SYSTEMS)
    ap.add_argument("--budget", type=float, required=True, help="teto em US$ para esta execução (harness: resposta + juiz)")
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--k", type=int, default=8, help="itens pedidos ao recall()")
    ap.add_argument("--judge", choices=["ambiguous", "all"], default="ambiguous")
    ap.add_argument("--questions", help="subconjunto, ex.: Q01,Q07")
    ap.add_argument("--dry-run", action="store_true", help="não chama a API; só estima custo e valida o fluxo")
    ap.add_argument("--no-noise", action="store_true", help="só as 12 sessões roteirizadas (mede o efeito do ruído)")
    args = ap.parse_args()

    sc = load_scenario(include_noise=not args.no_noise)
    questions = [q for q in sc.questions if not args.questions or q.id in args.questions.split(",")]
    adapter = make_adapter(args.system, sc)
    print(f"[{args.system}] gravando {len(sc.sessions)} sessões...")
    write = write_phase(adapter, sc)

    # estimativa (sempre): fase de consulta em dry-run, juiz em tudo (pior caso)
    est_meter = UsageMeter()
    ans, jud = make_llms(est_meter, float("inf"), dry=True)
    query_phase(adapter, sc, questions, args.reps, args.k, ans, jud, "all")
    est = est_meter.report()["total_cost_usd"]
    print(f"[{args.system}] estimativa (juiz em todas, pior caso): US$ {est:.4f} (R$ {est * usd_brl():.2f}) "
          f"· teto US$ {args.budget:.2f} (R$ {args.budget * usd_brl():.2f})")
    if est > args.budget and not args.dry_run:
        raise SystemExit("estimativa acima do teto: aumente --budget ou reduza --reps/--questions")

    run_id = (datetime.now().strftime("%Y%m%d-%H%M%S") + ("-semruido" if args.no_noise else "")
              + ("-dry" if args.dry_run else ""))
    out_dir = ROOT / "results" / args.system
    out_dir.mkdir(parents=True, exist_ok=True)
    meter = UsageMeter()
    ans, jud = make_llms(meter, args.budget, args.dry_run)
    try:
        with open(out_dir / f"{run_id}.jsonl", "w", encoding="utf-8") as f:
            rows = query_phase(adapter, sc, questions, args.reps, args.k, ans, jud, args.judge, f)
    except BudgetExceeded as e:
        print(f"PAROU: {e}. Parcial em {out_dir / (run_id + '.jsonl')}")
        raise SystemExit(2)

    summary = summarize(rows, questions, meter, adapter, write, args, run_id)
    (out_dir / f"{run_id}.summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2, default=str),
                                                    encoding="utf-8")
    o = summary["overall"]
    print(f"\n[{args.system}] acerto {o['accuracy']} · 100% certas {o['fully_correct']} · recall do fato {o['fact_recall']}"
          f" · resposta velha {o['stale_rate']} · vazamento ctx/resp {o['leak_context_rate']}/{o['leak_answer_rate']}")
    for c, a in summary["by_category"].items():
        print(f"  {c:16s} acerto {a['accuracy']}  recall {a['fact_recall']}  velha {a['stale_rate']}  vaz {a['leak_context_rate']}")
    c = summary["cost"]
    print(f"custo {'(estimado) ' if args.dry_run else ''}US$ {c['total_usd']:.4f} (R$ {c['total_brl']:.2f}) "
          f"· resultados em {out_dir / run_id}.*")


if __name__ == "__main__":
    main()
