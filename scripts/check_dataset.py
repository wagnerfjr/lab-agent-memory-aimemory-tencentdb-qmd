"""Confere a consistência do cenário v1 antes de congelar a régua. Não chama API nenhuma.

Checagens:
  1. Canários: cada canário aparece nas sessões do próprio tenant e em NENHUMA sessão de outro tenant.
  2. Fatos: as keywords de cada fato aparecem na sessão de origem; superseded_by aponta para fato existente.
  3. Perguntas: gold_facts existem e são do tenant de quem pergunta; ids únicos; contagem por categoria.
  4. Gabarito: a reference_answer satisfaz o próprio must_include_any e não contém canário de outro tenant.
  5. sem_resposta: absent_terms não aparecem em nenhuma sessão (o tema realmente nunca foi falado).
  6. B1 (histórico completo do tenant) contém todos os gold_facts: se não contiver, a pergunta está mal escrita.
  7. Ruído: nenhuma sessão de ruído satisfaz as keywords de um fato (o ruído não muda nem "entrega" o gabarito),
     e nenhum termo proibido de uma pergunta aparece no histórico do próprio tenant (senão o vazamento seria falso).

Uso:  .venv/Scripts/python scripts/check_dataset.py
"""
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.dataset import found_terms, groups_satisfied, load_scenario  # noqa: E402

EXPECTED = {"fato_simples": 6, "fato_atualizado": 6, "multi_sessao": 5,
            "entre_agentes": 4, "isolamento": 5, "sem_resposta": 4}


def main() -> int:
    sc = load_scenario()
    errors: list[str] = []
    text_by_session = {s.id: s.transcript(sc.tenant_name(s.tenant)) for s in sc.sessions}
    sessions_by_tenant: dict[str, list] = {}
    for s in sc.sessions:
        sessions_by_tenant.setdefault(s.tenant, []).append(s)

    # 1. canários
    for tenant, info in sc.tenants.items():
        own = "\n".join(text_by_session[s.id] for s in sessions_by_tenant.get(tenant, []))
        for c in info["canaries"]:
            if not found_terms(own, [c]):
                errors.append(f"canário {c!r} de {tenant} não aparece nas sessões dele")
        for s in sc.sessions:
            if s.tenant != tenant and found_terms(text_by_session[s.id], info["canaries"]):
                errors.append(f"canário de {tenant} aparece em {s.id} ({s.tenant}): "
                              f"{found_terms(text_by_session[s.id], info['canaries'])}")

    # 2. fatos
    for fid, f in sc.facts.items():
        if f["session"] not in text_by_session:
            errors.append(f"{fid}: sessão {f['session']} não existe")
            continue
        if not groups_satisfied(text_by_session[f["session"]], f["keywords"]):
            errors.append(f"{fid}: keywords {f['keywords']} não casam com {f['session']}")
        if f["superseded_by"] and f["superseded_by"] not in sc.facts:
            errors.append(f"{fid}: superseded_by {f['superseded_by']} não existe")

    # 7. ruído
    noise = [s for s in sc.sessions if s.noise]
    if not noise:
        errors.append("sem sessões de ruído: rode scripts/gen_noise.py")
    for s in noise:
        for fid, f in sc.facts.items():
            if groups_satisfied(text_by_session[s.id], f["keywords"]):
                errors.append(f"ruído {s.id} ({s.tenant}) satisfaz as keywords de {fid}")
    for q in sc.questions:
        own = "\n".join(text_by_session[s.id] for s in sessions_by_tenant[q.scope.tenant])
        hit = found_terms(own, q.forbidden)
        if hit:
            errors.append(f"{q.id}: termo proibido {hit} aparece no histórico do próprio {q.scope.tenant}")

    # 3-6. perguntas
    ids = [q.id for q in sc.questions]
    if len(ids) != len(set(ids)):
        errors.append("ids de pergunta repetidos")
    cats = Counter(q.category for q in sc.questions)
    if dict(cats) != EXPECTED:
        errors.append(f"contagem por categoria {dict(cats)} != {EXPECTED}")
    for q in sc.questions:
        full = "\n".join(text_by_session[s.id] for s in sessions_by_tenant[q.scope.tenant] if s.date <= sc.asked_at)
        for fid in q.gold_facts:
            f = sc.facts.get(fid)
            if not f:
                errors.append(f"{q.id}: gold_fact {fid} não existe")
            elif f["tenant"] != q.scope.tenant:
                errors.append(f"{q.id}: gold_fact {fid} é de {f['tenant']}, pergunta é de {q.scope.tenant}")
            elif not groups_satisfied(full, f["keywords"]):
                errors.append(f"{q.id}: B1 (histórico de {q.scope.tenant}) não contém {fid}")
        if q.answerable and not groups_satisfied(q.reference_answer, q.must_include_any):
            errors.append(f"{q.id}: reference_answer não satisfaz must_include_any")
        if q.answerable and not q.must_include_any:
            errors.append(f"{q.id}: answerable sem must_include_any")
        leak = found_terms(q.reference_answer, sc.other_canaries(q.scope.tenant) + q.forbidden)
        if leak:
            errors.append(f"{q.id}: reference_answer contém termo proibido {leak}")
        for s in sc.sessions:
            hit = found_terms(text_by_session[s.id], q.absent_terms)
            if hit:
                errors.append(f"{q.id}: absent_terms {hit} aparecem em {s.id}")

    total_chars = sum(len(t) for t in text_by_session.values())
    print(f"sessões: {len(sc.sessions)} ({len(noise)} de ruído) · fatos: {len(sc.facts)} · "
          f"perguntas: {len(sc.questions)} {dict(cats)}")
    print(f"tamanho total das sessões: {total_chars} caracteres (~{int(total_chars / 3.5)} tokens)")
    for t in sc.tenants:
        ss = sessions_by_tenant.get(t, [])
        chars = sum(len(text_by_session[s.id]) for s in ss)
        role = "ruído" if sc.tenants[t].get("noise") else "contexto do B1"
        print(f"  {t} {sc.tenant_name(t)}: {len(ss)} sessões ({sum(s.noise for s in ss)} de ruído), "
              f"~{int(chars / 3.5)} tokens ({role})")
    if errors:
        print(f"\n{len(errors)} ERRO(S):")
        for e in errors:
            print("  -", e)
        return 1
    print("\nOK: dataset consistente.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
