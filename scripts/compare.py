"""Fase 4: comparativo consolidado das 3 ferramentas na régua v1.

Lê os resultados gravados (results/<sistema>/<run>.jsonl e .summary.json), sem API e sem servidor:
qualquer pessoa confere os números a partir dos arquivos.

Saídas:  results/comparativo_v1.json  (tudo, para gráficos e para o site)
         results/comparativo_v1.md    (tabelas prontas para o artigo)

Estatística: bootstrap pareado por pergunta (média das 3 repetições), 10.000 sorteios das 30 perguntas com
reposição, intervalo de 95% da diferença de acerto. Se o intervalo cruza o zero, os dados não separam os dois.

Uso:  python scripts/compare.py
"""
from __future__ import annotations

import json
import random
import statistics as st
from pathlib import Path

R = Path("results")

# (chave, nome, família, run com ruído, run sem ruído). Runs citados nos relatórios das fases.
SYSTEMS = [
    ("B0", "B0 · sem memória", "linha de base", "none/20261204-235713", None),
    ("B1", "B1 · histórico completo", "linha de base", "full_history/20261205-000208", None),
    ("1a", "AI Memory 1a · conversa crua + busca (sem LLM)", "AI Memory", "ai_memory/20261205-004048",
     "ai_memory/20261205-010649-semruido"),
    ("1b", "AI Memory 1b · consolidação por LLM", "AI Memory", "ai_memory_llm/20261207-215810",
     "ai_memory_llm/20261207-221116-semruido"),
    ("1b'", "AI Memory 1b' · consolidada + conversas", "AI Memory", "ai_memory_llm/20261207-222825",
     "ai_memory_llm/20261207-223739-semruido"),
    ("2a", "TencentDB 2a · de fábrica", "TencentDB", "tencentdb/20261209-165524", "tencentdb/20261209-170929-semruido"),
    ("2b", "TencentDB 2b · prompt de atendimento + embedding", "TencentDB", "tencentdb/20261209-191934",
     "tencentdb/20261209-191058-semruido"),
    ("2b'", "TencentDB 2b' · + cenas inteiras", "TencentDB", "tencentdb/20261209-192824",
     "tencentdb/20261209-193738-semruido"),
    ("3a", "QMD 3a · de fábrica (expansão + híbrida + rerank)", "QMD", "qmd/20261209-230304",
     "qmd/20261209-233429-semruido"),
    ("3a'", "QMD 3a' · só vetor", "QMD", "qmd/20261209-233856", "qmd/20261209-231008-semruido"),
    ("3b", "QMD 3b · consultas escritas pelo LLM", "QMD", "qmd/20261210-164721", "qmd/20261210-170121-semruido"),
]
# Pares que o artigo discute: melhor de cada família contra os outros e contra as linhas de base.
PAIRS = [("3a'", "1a"), ("3a'", "B1"), ("1a", "B1"), ("3a'", "3a"), ("3a'", "3b"), ("3a", "3b"),
         ("1a", "1b"), ("2b", "2a"), ("1a", "2b"), ("3a'", "2b"), ("1b", "2b")]
# Custo de LLM da ferramenta para montar a memória das 112 conversas. Rodadas de reuso (1b', 2b, 2b') não pagam
# de novo; o valor vem da rodada que gravou (relatórios das fases: 1b US$ 0,0995; 2a US$ 0,087; 2b ~US$ 0,10,
# da 1ª tentativa que parou na estimativa, achado 103). 3b paga a reescrita por pergunta, não por conversa.
TOOL_BUILD_USD = {"B0": 0, "B1": 0, "1a": 0, "1b": 0.0995, "1b'": 0.0995, "2a": 0.087, "2b": 0.10, "2b'": 0.10,
                  "3a": 0, "3a'": 0, "3b": 0}
CATS = ["fato_simples", "fato_atualizado", "entre_agentes", "multi_sessao", "isolamento"]


def load(run: str | None):
    if not run:
        return None
    rows = [json.loads(l) for l in open(R / f"{run}.jsonl", encoding="utf-8") if l.strip()]
    summ = json.load(open(R / f"{run}.summary.json", encoding="utf-8"))
    return rows, summ


def per_question(rows) -> dict[str, float]:
    by: dict[str, list[int]] = {}
    for r in rows:
        if r.get("score") is not None:
            by.setdefault(r["id"], []).append(r["score"])
    return {q: sum(v) / (2 * len(v)) for q, v in by.items()}


def bootstrap(a: dict, b: dict, n: int = 10_000, seed: int = 2026, m: int = 11) -> dict:
    """IC 95% sem correção e IC com Bonferroni para m comparações (nível 1 - 0,05/m). Limites sem arredondar em *_raw."""
    qs = sorted(set(a) & set(b))
    d = [a[q] - b[q] for q in qs]
    rnd = random.Random(seed)
    means = sorted(sum(rnd.choice(d) for _ in d) / len(d) for _ in range(n))
    lo, hi = means[int(0.025 * n)], means[int(0.975 * n) - 1]
    alpha = 0.05 / m
    blo, bhi = means[int(alpha / 2 * n)], means[int((1 - alpha / 2) * n) - 1]
    return {"diff": round(sum(d) / len(d), 3), "ci95": [round(lo, 3), round(hi, 3)], "n_questions": len(qs),
            "conclusive": lo > 0 or hi < 0,
            "ci_bonferroni": [round(blo, 3), round(bhi, 3)], "ci_bonferroni_raw": [blo, bhi], "bonferroni_m": m,
            "conclusive_bonferroni": blo > 0 or bhi < 0,
            "n_questions_differ": sum(1 for x in d if x != 0)}


def system_row(key, name, family, noise_run, clean_run) -> dict:
    rows, s = load(noise_run)
    o, c = s["overall"], s.get("cost", {})
    tool = (c.get("tool") or {}).get("cost_usd") or 0.0
    clean = load(clean_run)
    return {
        "key": key, "name": name, "family": family, "run": noise_run, "run_clean": clean_run,
        "accuracy": o["accuracy"], "fully_correct": o["fully_correct"], "fact_recall": o["fact_recall"],
        "stale_rate": o["stale_rate"], "leak_context": o["leak_context_rate"], "leak_answer": o["leak_answer_rate"],
        "accuracy_clean": clean[1]["overall"]["accuracy"] if clean else None,
        "by_category": {k: s["by_category"][k]["accuracy"] for k in CATS if k in s.get("by_category", {})},
        "context_chars_p50": int(st.median(r["context_chars"] for r in rows)),
        "recall_s_p50_harness": round(st.median(r["recall_s"] for r in rows), 2) if rows[0].get("recall_s") is not None else None,
        "cost_answer_judge_usd": round(c["harness"]["total_cost_usd"], 4),
        "cost_tool_run_usd": round(tool, 4),
        "cost_tool_build_usd": TOOL_BUILD_USD[key],
        "per_question": per_question(rows),
    }


def br(v, nd=3):
    return "—" if v is None else f"{v:.{nd}f}".replace(".", ",")


def main():
    data = {k: system_row(k, n, f, a, b) for k, n, f, a, b in SYSTEMS}
    pairs = []
    for x, y in PAIRS:
        res = bootstrap(data[x]["per_question"], data[y]["per_question"])
        pairs.append({"a": x, "b": y, **res})
    out = {"ruler": "v1 f4efc40ec7e6661a", "bootstrap": "pareado por pergunta, 10.000 sorteios, semente 2026",
           "systems": list(data.values()), "pairs": pairs}
    (R / "comparativo_v1.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")

    md = ["# Comparativo LAB02 · régua v1 (`f4efc40ec7e6661a`)", "",
          "Gerado por `scripts/compare.py` a partir de `results/`. Não editar à mão.", "",
          "## Com ruído (112 conversas, 8 clientes, 30 perguntas × 3)", "",
          "| sistema | acerto | sem ruído | 100% certas | recall do fato | vazamento | contexto (car.) | resposta+juiz | LLM da ferramenta (112 conversas) |",
          "|---|---|---|---|---|---|---|---|---|"]
    for r in data.values():
        ctx = f"{r['context_chars_p50']:,}".replace(",", ".")
        tb = r["cost_tool_build_usd"]
        extra = f" + US$ {br(r['cost_tool_run_usd'], 4)} de reescrita" if r["key"] == "3b" else ""
        md.append(f"| {r['name']} | {br(r['accuracy'])} | {br(r['accuracy_clean'])} | {br(r['fully_correct'])} | "
                  f"{br(r['fact_recall'], 2)} | {br(r['leak_context'], 0)} | {ctx} | US$ {br(r['cost_answer_judge_usd'], 3)} | "
                  f"{'US$ ' + br(tb, 3) if tb else '0'}{extra} |")
    md += ["", "## Acerto por categoria (com ruído)", "",
           "| sistema | " + " | ".join(CATS) + " |", "|---" * (len(CATS) + 1) + "|"]
    for r in data.values():
        md.append(f"| {r['key']} | " + " | ".join(br(r["by_category"].get(c)) for c in CATS) + " |")
    md += ["", "## Bootstrap pareado (com ruído): diferença de acerto A − B, IC 95%", "",
           "| A | B | diferença | IC 95% | conclusivo sem correção? | IC Bonferroni (11 pares) | conclusivo com correção? | perguntas que diferem |",
           "|---|---|---|---|---|---|---|---|"]
    for p in pairs:
        md.append(f"| {p['a']} | {p['b']} | {br(p['diff'])} | [{br(p['ci95'][0])}; {br(p['ci95'][1])}] | "
                  f"{'sim' if p['conclusive'] else 'não'} | [{br(p['ci_bonferroni'][0])}; {br(p['ci_bonferroni'][1])}] | "
                  f"{'sim' if p['conclusive_bonferroni'] else 'não'} | {p['n_questions_differ']} |")
    (R / "comparativo_v1.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()
