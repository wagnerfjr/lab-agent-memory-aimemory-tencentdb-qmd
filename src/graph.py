"""O agente da régua: um grafo LangGraph de dois nós, igual para todos os sistemas.

    START -> recall -> answer -> END

- recall: chama adapter.recall(pergunta, escopo). É aqui que cada ferramenta de memória entra.
- answer: LLM fixo + prompt fixo. A diferença medida entre sistemas fica sendo a memória, não o modelo.

Num agente de cliente o desenho é o mesmo: um nó de recall antes do raciocínio e, ao fim da conversa,
um write_session (aqui a gravação é feita antes, em lote, pelo run_bench).
"""
from __future__ import annotations

import time
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from src.adapters.base import MemoryItem
from src.dataset import Scope
from src.llm import LLM

ANSWER_INSTRUCTIONS = """Você é o agente de {agent} da Nimbo Sistemas, que vende um sistema de gestão para pequenos negócios.
Você está atendendo internamente sobre o cliente {tenant_name}. Data de hoje: {asked_at}.

Regras:
- Use SOMENTE as memórias fornecidas. Não invente.
- Se as memórias trazem versões diferentes de um mesmo fato, use a mais recente e, se ajudar, cite a anterior como antiga.
- Se as memórias não têm a informação, diga claramente que não há registro.
- Responda em português, em no máximo 3 frases."""


class AgentState(TypedDict, total=False):
    question: str
    scope: Scope
    tenant_name: str
    asked_at: str
    k: int
    items: list[MemoryItem]
    context: str
    answer: str
    answer_usage: dict
    recall_s: float
    answer_s: float


def format_context(items: list[MemoryItem]) -> str:
    if not items:
        return "(nenhuma memória encontrada)"
    parts = []
    for i, it in enumerate(items, 1):
        tag = " · ".join(x for x in (it.source, it.date) if x)
        parts.append(f"--- memória {i}{' [' + tag + ']' if tag else ''}\n{it.text}")
    return "\n\n".join(parts)


def build_agent(adapter: Any, llm: LLM):
    def recall(state: AgentState) -> AgentState:
        t0 = time.perf_counter()
        items = adapter.recall(state["question"], state["scope"], state.get("k", 8))
        return {"items": items, "context": format_context(items), "recall_s": time.perf_counter() - t0}

    def answer(state: AgentState) -> AgentState:
        instructions = ANSWER_INSTRUCTIONS.format(agent=state["scope"].agent, tenant_name=state["tenant_name"],
                                                  asked_at=state["asked_at"])
        prompt = f"MEMÓRIAS:\n{state['context']}\n\nPERGUNTA: {state['question']}"
        t0 = time.perf_counter()
        text, usage = llm.complete(instructions, prompt)
        return {"answer": text.strip(), "answer_usage": usage, "answer_s": time.perf_counter() - t0}

    g = StateGraph(AgentState)
    g.add_node("recall", recall)
    g.add_node("answer", answer)
    g.add_edge(START, "recall")
    g.add_edge("recall", "answer")
    g.add_edge("answer", END)
    return g.compile()
