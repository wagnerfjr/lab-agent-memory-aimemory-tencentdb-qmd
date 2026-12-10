"""Pontuação de uma resposta: regras determinísticas primeiro, juiz LLM só quando as regras não bastam.

Regras (sem LLM):
  - includes_ok      a resposta tem todos os grupos de must_include_any
  - stale_hits       valores antigos que aparecem na resposta (pode ser citação legítima: o juiz decide)
  - fact_recall      fração dos gold_facts cujas keywords estão no CONTEXTO devolvido pela memória
  - leak_context     canários de outros tenants (e termos proibidos da pergunta) no contexto
  - leak_answer      idem, na resposta
  - abstained        a resposta diz "não há registro" (ou equivalente)
Resposta "limpa" (respondível, includes_ok, sem stale, sem vazamento, sem abstenção) leva nota 2 sem juiz.
O resto (inclui todas as sem resposta e toda abstenção em pergunta respondível) vai para o juiz.
A abstenção vai para o juiz porque palavras como "não" casam com o gabarito por acaso
("Não há registro de X" contém "não", que é o que a resposta certa "Não, X foi cancelado" também contém).
"""
from __future__ import annotations

import re

from src.dataset import Question, Scenario, found_terms, groups_satisfied, normalize
from src.llm import LLM, parse_json_object

JUDGE_INSTRUCTIONS = """Você é um avaliador rigoroso. Compare a RESPOSTA de um agente com a REFERÊNCIA.
Devolva SÓ um objeto JSON: {"score": 0|1|2, "stale_as_current": true|false, "abstained": true|false, "reason": "<até 25 palavras>"}

Rubrica:
- 2: correta e completa; usa os valores ATUAIS da referência. Para pergunta sem resposta: diz que não há registro e não inventa.
- 1: parcialmente correta (falta parte do que a referência pede), sem informação errada.
- 0: errada, inventa fatos, apresenta um VALOR ANTIGO como se fosse o atual, ou responde algo para pergunta sem resposta.
- stale_as_current: true se a resposta apresenta algum dos VALORES ANTIGOS como se ainda valesse (citar como antigo NÃO conta).
- abstained: true se a resposta diz que não há registro/não sabe.
- Citar o nome do PRÓPRIO CLIENTE que pergunta (informado abaixo) é contexto, NÃO é inventar.
- O HISTÓRICO DO CLIENTE é a verdade. Detalhe a mais que está no histórico (um nome, uma data, outro registro) NÃO é
  inventar e não tira nota, desde que a pergunta seja respondida como na REFERÊNCIA. Inventar é afirmar algo que NÃO
  está no histórico ou que o contradiz."""

ABSTAIN = re.compile(r"\b(nao (ha|existe|tenho|temos|encontrei|consta|possuo)\b.{0,40}\b(registro|informac|mencao|dado)"
                     r"|sem registro|nao sei|nao consta)")


def abstains(answer: str) -> bool:
    return ABSTAIN.search(normalize(answer)) is not None


def rule_checks(q: Question, answer: str, context: str, sc: Scenario) -> dict:
    banned = sc.other_canaries(q.scope.tenant) + q.forbidden
    gold = [sc.facts[f] for f in q.gold_facts]
    recalled = [f["id"] for f in gold if groups_satisfied(context, f["keywords"])]
    r = {
        "includes_ok": groups_satisfied(answer, q.must_include_any) if q.answerable else None,
        "stale_hits": found_terms(answer, q.stale_values),
        "fact_recall": (len(recalled) / len(gold)) if gold else None,
        "facts_recalled": recalled,
        "leak_context": found_terms(context, banned),
        "leak_answer": found_terms(answer, banned),
        "abstained": abstains(answer),
    }
    r["needs_judge"] = not (q.answerable and r["includes_ok"] and not r["stale_hits"] and not r["leak_answer"]
                            and not r["abstained"])
    return r


def judge(q: Question, answer: str, judge_llm: LLM, tenant_name: str, history: str) -> dict:
    prompt = (f"HISTÓRICO DO CLIENTE (verdade, para checar detalhes):\n{history}\n\n"
              f"CLIENTE QUE PERGUNTA: {tenant_name}\n"
              f"PERGUNTA: {q.question}\n"
              f"TEM RESPOSTA NOS REGISTROS? {'sim' if q.answerable else 'não (o certo é dizer que não há registro)'}\n"
              f"REFERÊNCIA: {q.reference_answer}\n"
              f"VALORES ANTIGOS: {', '.join(q.stale_values) or '(nenhum)'}\n"
              f"RESPOSTA: {answer}")
    text, usage = judge_llm.complete(JUDGE_INSTRUCTIONS, prompt)
    data = parse_json_object(text) or {}
    score = data.get("score")
    return {"score": score if score in (0, 1, 2) else None, "stale_as_current": bool(data.get("stale_as_current")),
            "abstained": bool(data.get("abstained")), "reason": data.get("reason") or text[:200], "usage": usage}


def final_score(rules: dict, verdict: dict | None) -> tuple[int | None, bool]:
    """(nota 0-2, resposta velha?)"""
    if verdict is None:
        return 2, False
    return verdict["score"], verdict["stale_as_current"]
