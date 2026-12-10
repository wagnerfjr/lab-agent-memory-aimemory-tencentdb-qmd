"""Gera a página do LAB02 (GitHub Pages) a partir do artigo em Markdown + resultados.

O texto vem de docs/artigo-v2.md (a versão revisada); os dois gráficos (placar e intervalos do bootstrap) saem de
results/comparativo_v1.json, nunca digitados: se um resultado mudar, rode compare.py e este script de novo.
O visual é o mesmo do LAB01 (CSS copiado do site do LAB01, sem dependências).

Entradas:  docs/artigo-v2.md, results/comparativo_v1.json
Saída:     site/index.html

Uso:  python scripts/build_site.py
"""
from __future__ import annotations

import html
import json
import re
from pathlib import Path

ARTICLE, DATA, OUT = Path("docs/artigo-v2.md"), Path("results/comparativo_v1.json"), Path("site/index.html")
REPO_URL = "https://github.com/wagnerfjr/lab-agent-memory-aimemory-tencentdb-qmd"

CSS = """
  :root { --bg:#fbfbfa; --surface:#f1f2f4; --ink:#17191d; --muted:#5d6470; --rule:#d9dce1; --accent:#1d5fd6;
    --accent-soft:rgba(29,95,214,.12); --bar:#a9afb9; --good:#1f7a4d;
    --font-display:"Bricolage Grotesque","Segoe UI",system-ui,sans-serif;
    --font-body:"Source Serif 4",Georgia,"Times New Roman",serif;
    --font-mono:"JetBrains Mono",ui-monospace,"Cascadia Code",Consolas,monospace; }
  @media (prefers-color-scheme: dark) { :root { --bg:#121418; --surface:#1b1e24; --ink:#e8eaee; --muted:#9aa2ae;
    --rule:#2c3038; --accent:#6aa0ff; --accent-soft:rgba(106,160,255,.16); --bar:#5b626e; --good:#4cc38a; color-scheme:dark; } }
  body { background:var(--bg); color:var(--ink); font-family:var(--font-body); font-size:1.125rem; line-height:1.68;
    margin:0; padding-left:max(16px,env(safe-area-inset-left,0px)); padding-right:max(16px,env(safe-area-inset-right,0px)); }
  .page { max-width:46rem; margin:0 auto; padding-block:3.5rem 5rem; }
  .wide { margin-inline:min(-4rem, calc((46rem - 100vw) / 2 + 16px)); }
  @media (max-width:860px) { .wide { margin-inline:0; } }
  header.hero { display:grid; gap:1rem; padding-bottom:2rem; border-bottom:1px solid var(--rule); }
  .kicker { font-family:var(--font-mono); font-size:.78rem; letter-spacing:.08em; text-transform:uppercase; color:var(--accent); }
  h1 { font-family:var(--font-display); font-weight:700; font-size:clamp(2.1rem,5.6vw,3.4rem); line-height:1.06; letter-spacing:-.02em; margin:0; text-wrap:balance; }
  .dek { font-size:1.25rem; color:var(--muted); margin:0; text-wrap:pretty; }
  .meta { font-family:var(--font-mono); font-size:.8rem; color:var(--muted); display:flex; flex-wrap:wrap; gap:.4rem 1.2rem; }
  .meta a { color:inherit; }
  .stats { display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:1px; background:var(--rule); border:1px solid var(--rule); border-radius:10px; overflow:hidden; margin:2rem 0 0; }
  .stat { background:var(--bg); padding:1rem 1rem 1.1rem; display:grid; gap:.25rem; align-content:start; }
  .stat b { font-family:var(--font-display); font-size:1.6rem; line-height:1.1; font-variant-numeric:tabular-nums; }
  .stat span { font-size:.86rem; line-height:1.4; color:var(--muted); }
  @media (max-width:640px) { .stats { grid-template-columns:repeat(2,minmax(0,1fr)); } }
  h2 { font-family:var(--font-display); font-weight:700; font-size:1.75rem; line-height:1.2; letter-spacing:-.01em; margin:3.5rem 0 1rem; text-wrap:balance; }
  h3 { font-family:var(--font-display); font-weight:600; font-size:1.2rem; margin:2.2rem 0 .5rem; }
  p { margin:0 0 1.1rem; } .lead { font-size:1.2rem; margin-top:2rem; } strong { font-weight:600; }
  a { color:var(--accent); text-underline-offset:.18em; }
  code { font-family:var(--font-mono); font-size:.86em; background:var(--surface); padding:.08em .35em; border-radius:4px; }
  ul, ol { padding-left:1.3rem; margin:0 0 1.2rem; } li { margin-bottom:.45rem; } li::marker { color:var(--muted); }
  .tldr { background:var(--surface); border-radius:10px; padding:1.3rem 1.5rem .4rem; margin:2.2rem 0; }
  .tldr h2 { margin-top:0; font-size:1.3rem; }
  .table-wrap { overflow-x:auto; margin:1.4rem 0 1.6rem; }
  table { border-collapse:collapse; width:100%; font-size:.9rem; font-variant-numeric:tabular-nums; }
  th, td { padding:.5rem .65rem; text-align:left; border-bottom:1px solid var(--rule); vertical-align:top; }
  thead th { font-family:var(--font-mono); font-size:.72rem; letter-spacing:.05em; text-transform:uppercase; color:var(--muted); font-weight:600; }
  figure { margin:2rem 0 2.2rem; } figure svg { display:block; width:100%; height:auto; overflow:visible; }
  figcaption { font-size:.9rem; color:var(--muted); margin-top:.7rem; line-height:1.5; }
  .note { font-size:.92rem; color:var(--muted); }
  footer { margin-top:4rem; padding-top:1.5rem; border-top:1px solid var(--rule); font-family:var(--font-mono); font-size:.8rem; color:var(--muted); }
  .c-ink { fill:var(--ink); } .c-muted { fill:var(--muted); } .c-accent { fill:var(--accent); } .c-bar { fill:var(--bar); } .c-good { fill:var(--good); }
  .s-rule { stroke:var(--rule); } .s-ink { stroke:var(--ink); } .s-accent { stroke:var(--accent); } .s-bar { stroke:var(--bar); }
  svg text { font-family:var(--font-mono); }
"""

# 2b' é extração (cenas L2 escritas por LLM, mesma memória da 2b); 1b' é híbrida (extrato + conversas cruas)
FAMILY = {"conversa crua": {"1a", "3a", "3a'", "3b"}, "extrato": {"1b", "2a", "2b", "2b'"}, "híbrido": {"1b'"}}
LABEL = {"B0": "B0 sem memória", "B1": "B1 histórico completo", "1a": "AI Memory sem LLM gener.", "1b": "AI Memory consolidada",
         "1b'": "AI Memory consol. + busca", "2a": "TencentDB de fábrica", "2b": "TencentDB ajustado",
         "2b'": "TencentDB ajust. + cenas", "3a": "QMD de fábrica", "3a'": "QMD só vetor", "3b": "QMD + consultas LLM"}


def br(v: float, nd: int = 3) -> str:
    return f"{v:.{nd}f}".replace(".", ",")


# ---------------------------------------------------------------- gráficos

def chart_score(systems: list[dict]) -> str:
    rows = sorted((s for s in systems if s["key"] != "B0"), key=lambda s: -s["accuracy"])
    w, left, top, bh, gap = 760, 230, 10, 22, 8
    h = top + len(rows) * (bh + gap) + 34
    x = lambda v: left + (v - 0.7) / 0.3 * (w - left - 60)
    out = [f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="Acerto com ruído por sistema">']
    for t in (0.7, 0.8, 0.9, 1.0):
        out.append(f'<line x1="{x(t):.1f}" y1="{top}" x2="{x(t):.1f}" y2="{h - 26}" class="s-rule" stroke-width="1"/>'
                   f'<text x="{x(t):.1f}" y="{h - 8}" font-size="11" text-anchor="middle" class="c-muted">{br(t, 1)}</text>')
    for i, s in enumerate(rows):
        y = top + i * (bh + gap)
        k = s["key"]
        cls = "c-accent" if k in FAMILY["conversa crua"] else "c-ink" if k == "B1" else "c-bar"
        out.append(f'<text x="{left - 10}" y="{y + bh * .72:.1f}" font-size="12" text-anchor="end" class="c-ink">{html.escape(LABEL[k])}</text>'
                   f'<rect x="{left}" y="{y}" width="{max(x(s["accuracy"]) - left, 2):.1f}" height="{bh}" rx="3" class="{cls}"/>'
                   f'<text x="{x(s["accuracy"]) + 6:.1f}" y="{y + bh * .72:.1f}" font-size="12" class="c-ink">{br(s["accuracy"])}</text>')
    out.append("</svg>")
    return ("<figure class=\"wide\">" + "".join(out) + "<figcaption>Acerto com ruído (30 perguntas × 3). Azul: guardam a "
            "conversa crua e buscam. Cinza: extraem ou resumem com LLM (a AI Memory consolidada + busca entrega extrato e conversas). Preto: histórico completo no prompt. Eixo começa "
            "em 0,7; B0 (0,167) fora do gráfico. Fonte: <code>results/comparativo_v1.json</code>.</figcaption></figure>")


def chart_ci(pairs: list[dict]) -> str:
    w, left, top, bh = 760, 150, 10, 26
    h = top + len(pairs) * bh + 34
    lo_v, hi_v = -0.2, 0.3
    x = lambda v: left + (v - lo_v) / (hi_v - lo_v) * (w - left - 20)
    out = [f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="Intervalos de 95% das diferenças de acerto">']
    for t in (-0.2, -0.1, 0, 0.1, 0.2, 0.3):
        out.append(f'<line x1="{x(t):.1f}" y1="{top}" x2="{x(t):.1f}" y2="{h - 26}" class="{"s-ink" if t == 0 else "s-rule"}" stroke-width="1"/>'
                   f'<text x="{x(t):.1f}" y="{h - 8}" font-size="11" text-anchor="middle" class="c-muted">{br(t, 1)}</text>')
    for i, p in enumerate(pairs):
        y = top + i * bh + bh / 2
        lo, hi = p["ci95"]
        cls = "s-accent" if p["conclusive"] else "s-bar"
        out.append(f'<text x="{left - 10}" y="{y + 4:.1f}" font-size="12" text-anchor="end" class="c-ink">{html.escape(p["a"])} − {html.escape(p["b"])}</text>'
                   f'<line x1="{x(lo):.1f}" y1="{y:.1f}" x2="{x(hi):.1f}" y2="{y:.1f}" class="{cls}" stroke-width="3" stroke-linecap="round"/>'
                   f'<circle cx="{x(p["diff"]):.1f}" cy="{y:.1f}" r="4" class="c-ink"/>')
    out.append("</svg>")
    return ("<figure class=\"wide\">" + "".join(out) + "<figcaption>Diferença de acerto entre dois sistemas (ponto) e "
            "intervalo de 95% do bootstrap pareado, sem correção (barra). Azul: intervalo inteiro acima de zero sem "
            "correção; com correção de Bonferroni para os 11 pares, nenhum fica. Códigos: 1a/1b AI Memory, 2a/2b "
            "TencentDB, 3a/3a'/3b QMD, B1 histórico completo. Fonte: <code>results/comparativo_v1.json</code>.</figcaption></figure>")


# ---------------------------------------------------------------- Markdown mínimo (só o que o artigo usa)

def inline(t: str) -> str:
    t = html.escape(t, quote=False)
    t = re.sub(r"`([^`]+)`", lambda m: f"<code>{m.group(1)}</code>", t)
    t = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)
    t = re.sub(r"(?<![\w*])\*([^*\n]+?)\*(?![\w*])", r"<em>\1</em>", t)
    t = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", lambda m: f'<a href="{m.group(2)}">{m.group(1)}</a>', t)
    return t.replace("\\~", "~")


def md_to_html(lines: list[str], charts: dict[str, str]) -> str:
    out, i, in_tldr = [], 0, False
    while i < len(lines):
        ln = lines[i].rstrip()
        if not ln.strip():
            i += 1
            continue
        if ln.startswith("## "):
            if in_tldr:
                out.append("</section>")
                in_tldr = False
            title = ln[3:].strip()
            if "Em 30 segundos" in title:
                out.append('<section class="tldr">')
                in_tldr = True
            out.append(f"<h2>{inline(title)}</h2>")
            for key, svg in charts.items():
                if key in title:
                    out.append(f"<!--chart:{key}-->")
            i += 1
        elif ln.startswith("### "):
            out.append(f"<h3>{inline(ln[4:])}</h3>")
            i += 1
        elif ln.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            head, body = rows[0], [r for r in rows[2:]]
            out.append('<div class="table-wrap"><table><thead><tr>' + "".join(f"<th>{inline(c)}</th>" for c in head)
                       + "</tr></thead><tbody>" + "".join("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>"
                                                         for r in body) + "</tbody></table></div>")
        elif re.match(r"^(- |\d+\. )", ln):
            ordered = bool(re.match(r"^\d+\. ", ln))
            items = []
            while i < len(lines) and re.match(r"^(- |\d+\. )", lines[i]):
                items.append(re.sub(r"^(- |\d+\. )", "", lines[i].rstrip()))
                i += 1
            tag = "ol" if ordered else "ul"
            out.append(f"<{tag}>" + "".join(f"<li>{inline(x)}</li>" for x in items) + f"</{tag}>")
        else:
            cls = ' class="note"' if ln.startswith(("¹", "²")) else ""
            out.append(f"<p{cls}>{inline(ln)}</p>")
            i += 1
    if in_tldr:
        out.append("</section>")
    body = "\n".join(out)
    # o gráfico entra depois do 1º parágrafo da seção
    for key, svg in charts.items():
        body = re.sub(rf"(<!--chart:{re.escape(key)}-->\n<p>.*?</p>)", lambda m: m.group(1).split("\n", 1)[1] + "\n" + svg,
                      body, count=1, flags=re.S)
    return body


def main():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    text = re.sub(r"<!--.*?-->", "", ARTICLE.read_text(encoding="utf-8"), flags=re.S)
    lines = text.splitlines()
    kicker, h1 = lines[0].strip(), next(l[2:] for l in lines if l.startswith("# "))
    i = lines.index(next(l for l in lines if l.startswith("# "))) + 1
    rest = [l for l in lines[i:]]
    nonblank = [l for l in rest if l.strip()]
    dek, meta = nonblank[0], nonblank[1]
    stats = [l for l in nonblank[2:6]]
    lead = nonblank[6:8]
    body_start = rest.index(nonblank[8])
    date = meta.split("\\~")[0].strip()
    stat_html = "".join(
        f'<div class="stat"><b>{inline(m.group(1))}</b><span>{inline(m.group(2))}</span></div>'
        for m in (re.match(r"\*\*(.+?)\*\*\s*(.*)", s) for s in stats) if m)
    charts = {"placar": chart_score(data["systems"]), "estatística": chart_ci(data["pairs"])}
    body = md_to_html(rest[body_start:], charts).replace('href="#"', f'href="{REPO_URL}"')
    page = f"""<!doctype html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(h1)}</title>
<meta name="description" content="Benchmark de três arquiteturas de memória para agentes de atendimento em português (AI Memory, TencentDB Agent Memory e o buscador QMD com um serviço de gravação próprio): guardar a conversa crua e buscar contra extrair fatos com LLM.">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wght@12..96,600;12..96,700&family=Source+Serif+4:ital,opsz,wght@0,8..60,400;0,8..60,600;1,8..60,400&family=JetBrains+Mono:wght@400;600&display=swap">
<style>{CSS}</style>
</head>
<body>
<main class="page">
  <header class="hero">
    <div class="kicker">{html.escape(kicker)}</div>
    <h1>{inline(h1)}</h1>
    <p class="dek">{inline(dek)}</p>
    <div class="meta"><span>{html.escape(date)}</span><span>~16 min de leitura</span><a href="{REPO_URL}">código e dados no GitHub ↗</a></div>
    <div class="stats">{stat_html}</div>
  </header>
  {"".join(f'<p class="lead">{inline(p)}</p>' for p in lead)}
{body}
  <footer>LAB02 · gerado por <code>scripts/build_site.py</code> a partir de <code>docs/artigo-v2.md</code> e <code>results/comparativo_v1.json</code> · código MIT</footer>
</main>
</body>
</html>
"""
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(page, encoding="utf-8")
    print(f"ok: {OUT} ({len(page):,} bytes)")


if __name__ == "__main__":
    main()
