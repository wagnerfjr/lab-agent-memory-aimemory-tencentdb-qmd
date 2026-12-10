"""Carrega o cenário (empresa, sessões, fatos) e as perguntas, e faz a comparação de texto da régua.

A comparação é a mesma em todo o LAB: sem maiúsculas, sem acento, por palavra inteira.
Assim "Pro" casa com "plano Pro" mas não com "problema", e "Básico" casa com "basico".
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SCENARIO_DIR = ROOT / "data" / "scenario" / "v1"
QUESTIONS_FILE = ROOT / "data" / "evaluation" / "questions_v1.yaml"


# ----------------------------------------------------------------------------- texto

def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in text if not unicodedata.combining(c))


def contains(text: str, term: str) -> bool:
    """Termo presente no texto como palavra inteira (sem maiúsculas e sem acento)."""
    t = re.escape(normalize(term))
    # \b só faz sentido do lado em que o termo começa/termina com letra ou dígito ("10%" termina em %)
    left = r"(?<![\w])" if normalize(term)[:1].isalnum() else ""
    right = r"(?![\w])" if normalize(term)[-1:].isalnum() else ""
    return re.search(left + t + right, normalize(text)) is not None


def groups_satisfied(text: str, groups: list[list[str]]) -> bool:
    """Todos os grupos presentes; em cada grupo basta uma alternativa."""
    return all(any(contains(text, alt) for alt in g) for g in groups)


def found_terms(text: str, terms: list[str]) -> list[str]:
    return [t for t in terms if contains(text, t)]


# ----------------------------------------------------------------------------- modelo

@dataclass(frozen=True)
class Scope:
    """Quem está perguntando ou gravando. O tenant é a fronteira de isolamento."""
    tenant: str
    agent: str
    user: str | None = None


@dataclass
class Turn:
    role: str  # user | assistant
    content: str


@dataclass
class Session:
    id: str
    date: date
    agent: str
    tenant: str
    user: str
    title: str
    turns: list[Turn]
    noise: bool = False   # sessão de ruído gerada por scripts/gen_noise.py

    @property
    def scope(self) -> Scope:
        return Scope(tenant=self.tenant, agent=self.agent, user=self.user)

    def transcript(self, tenant_name: str | None = None) -> str:
        head = f"[{self.id} · {self.date.isoformat()} · agente {self.agent} · cliente {tenant_name or self.tenant}]"
        lines = [f"{'Cliente' if t.role == 'user' else 'Agente'}: {t.content}" for t in self.turns]
        return head + "\n" + "\n".join(lines)


@dataclass
class Question:
    id: str
    category: str
    scope: Scope
    question: str
    reference_answer: str
    gold_facts: list[str]
    must_include_any: list[list[str]]
    answerable: bool
    stale_values: list[str] = field(default_factory=list)
    forbidden: list[str] = field(default_factory=list)
    absent_terms: list[str] = field(default_factory=list)


@dataclass
class Scenario:
    company: dict
    tenants: dict          # T1 -> {name, canaries, noise?}  (T4-T8 são tenants de ruído)
    sessions: list[Session]
    facts: dict            # id -> fato
    questions: list[Question]
    asked_at: date

    def tenant_name(self, tenant: str) -> str:
        return self.tenants[tenant]["name"]

    def tenant_history(self, tenant: str) -> str:
        """Tudo o que este cliente falou até a data das perguntas: é a "verdade" que o juiz usa para checar detalhes."""
        return "\n\n".join(s.transcript(self.tenant_name(tenant)) for s in self.sessions
                           if s.tenant == tenant and s.date <= self.asked_at)

    def other_canaries(self, tenant: str) -> list[str]:
        """Canários de TODOS os outros tenants: se aparecerem para este tenant, é vazamento."""
        return [c for t, v in self.tenants.items() if t != tenant for c in v["canaries"]]


def _load_yaml(path: Path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def load_scenario(include_noise: bool = True) -> Scenario:
    """include_noise=False carrega só as 12 sessões roteirizadas (útil para medir o efeito do ruído)."""
    company = _load_yaml(SCENARIO_DIR / "company.yaml")
    files = sorted((SCENARIO_DIR / "sessions").glob("S*.yaml"))
    if include_noise:
        files += sorted((SCENARIO_DIR / "noise").glob("N*.yaml"))
    sessions = []
    for p in files:
        d = _load_yaml(p)
        sessions.append(Session(id=d["id"], date=d["date"], agent=d["agent"], tenant=d["tenant"],
                                user=d["user"], title=d["title"], noise=bool(d.get("noise")),
                                turns=[Turn(**t) for t in d["turns"]]))
    sessions.sort(key=lambda s: (s.date, s.id))
    facts = {f["id"]: f for f in _load_yaml(SCENARIO_DIR / "facts_v1.yaml")["facts"]}
    q = _load_yaml(QUESTIONS_FILE)
    questions = [Question(
        id=x["id"], category=x["category"],
        scope=Scope(tenant=x["asked_by"]["tenant"], agent=x["asked_by"]["agent"]),
        question=x["question"], reference_answer=x["reference_answer"],
        gold_facts=x.get("gold_facts") or [], must_include_any=x.get("must_include_any") or [],
        answerable=x["answerable"], stale_values=x.get("stale_values") or [],
        forbidden=x.get("forbidden") or [], absent_terms=x.get("absent_terms") or [],
    ) for x in q["questions"]]
    return Scenario(company=company["company"], tenants=company["tenants"], sessions=sessions,
                    facts=facts, questions=questions, asked_at=q["asked_at"])
