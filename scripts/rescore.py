"""Repontua uma rodada já feita com a régua atual, SEM gerar as respostas de novo.

Serve para quando a régua muda (regra ou juiz) depois de uma rodada: as respostas e os contextos ficam
iguais, só a nota é refeita. Assim a diferença entre a nota antiga e a nova é só efeito da régua.
  1. Lê results/<sistema>/<run_id>.jsonl (resposta + contexto de cada pergunta×repetição).
  2. Recalcula as regras (src/scoring.rule_checks) e chama o juiz só onde a régua nova pede.
  3. Grava <run_id>-rescore.jsonl e .summary.json ao lado, e mostra as notas que mudaram.

Exemplos:
  .venv/Scripts/python scripts/rescore.py results/none/20261204-161057.jsonl --budget 0.05 --dry-run
  .venv/Scripts/python scripts/rescore.py results/full_history/20261204-230232.jsonl --budget 0.05
"""
from __future__ import annotations

import argparse
import json
import sys
from argparse import Namespace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.run_bench import make_llms, summarize  # noqa: E402
from src.adapters.base import Usage  # noqa: E402
from src.config import usd_brl  # noqa: E402
from src.dataset import load_scenario  # noqa: E402
from src.llm import BudgetExceeded, UsageMeter  # noqa: E402
from src.scoring import final_score, judge, rule_checks  # noqa: E402


class _NoTool:
    def usage(self):
        return Usage()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("jsonl", type=Path)
    ap.add_argument("--budget", type=float, required=True, help="teto em US$ para o juiz")
    ap.add_argument("--dry-run", action="store_true", help="não chama o juiz; mostra o que mudaria nas regras")
    args = ap.parse_args()

    src = args.jsonl.resolve()
    old_summary = json.loads(src.with_suffix(".summary.json").read_text(encoding="utf-8"))
    sc = load_scenario(include_noise=old_summary["noise"])
    qs = {q.id: q for q in sc.questions}
    rows = [json.loads(line) for line in src.read_text(encoding="utf-8").splitlines() if line.strip()]

    meter = UsageMeter()
    _, jud = make_llms(meter, args.budget, args.dry_run)
    out, changed = [], []
    try:
        for r in rows:
            q = qs[r["id"]]
            rules = rule_checks(q, r["answer"], r["context"], sc)
            mode_all = old_summary.get("judge_mode") == "all"
            verdict = judge(q, r["answer"], jud, sc.tenant_name(q.scope.tenant), sc.tenant_history(q.scope.tenant)) \
                if (rules["needs_judge"] or mode_all) else None
            score, stale = final_score(rules, verdict) if not args.dry_run or verdict is None else (None, False)
            new = {**r, **rules, "judge": verdict, "score": score, "stale_as_current": stale, "old_score": r["score"]}
            out.append(new)
            newly_judged = verdict is not None and r.get("judge") is None
            if (args.dry_run and newly_judged) or (not args.dry_run and score != r["score"]):
                changed.append(new)
    except BudgetExceeded as e:
        raise SystemExit(f"PAROU: {e}")

    if args.dry_run:
        for c in changed:
            print(f"  rep{c['rep']} {c['id']} [{c['category']}] nota antiga {c['old_score']} sem juiz -> agora vai ao juiz"
                  f"{' (abstenção)' if c['abstained'] else ''}")
        print(f"juiz seria chamado {sum(r['judge'] is not None for r in out)}x ({len(changed)} novos) · "
              f"estimativa US$ {meter.report()['total_cost_usd']:.4f}")
        return
    for c in changed:
        why = (c["judge"] or {}).get("reason", "regra")
        print(f"  rep{c['rep']} {c['id']} [{c['category']}] {c['old_score']} -> {c['score']} · {why}")
    print(f"{len(changed)} nota(s) mudaram de {len(rows)} · juiz chamado {sum(r['judge'] is not None for r in out)}x")

    run_id = old_summary["run_id"] + "-rescore"
    with open(src.parent / f"{run_id}.jsonl", "w", encoding="utf-8") as f:
        for r in out:
            f.write(json.dumps(r, ensure_ascii=False, default=str) + "\n")
    ns = Namespace(system=old_summary["system"], dry_run=False, no_noise=not old_summary["noise"],
                   reps=old_summary["reps"], k=old_summary["k"], judge=old_summary["judge_mode"])
    summary = summarize(out, [qs[i] for i in old_summary["questions"]], meter, _NoTool(), old_summary["write"], ns, run_id)
    summary["rescored_from"] = old_summary["run_id"]
    summary["latency"] = old_summary["latency"]   # latência é da rodada original
    summary["cost"]["original_run_usd"] = old_summary["cost"]["total_usd"]
    (src.parent / f"{run_id}.summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2, default=str),
                                                       encoding="utf-8")
    o = summary["overall"]
    print(f"[{summary['system']}] acerto {o['accuracy']} · 100% certas {o['fully_correct']} · vazamento "
          f"{o['leak_context_rate']}/{o['leak_answer_rate']}")
    for c, a in summary["by_category"].items():
        print(f"  {c:16s} acerto {a['accuracy']}")
    usd = summary["cost"]["total_usd"]
    print(f"custo do juiz US$ {usd:.4f} (R$ {usd * usd_brl():.2f}) · {src.parent / run_id}.*")


if __name__ == "__main__":
    main()
