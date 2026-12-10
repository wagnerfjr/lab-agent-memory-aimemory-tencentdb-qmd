"""Contrato que toda ferramenta de memória implementa para entrar na régua.

É o pedaço reaproveitável nos agentes LangGraph de clientes: o grafo chama `recall()` antes de responder
e `write_session()` depois de cada conversa. Trocar de ferramenta = trocar o adaptador.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from src.dataset import Scope, Session


@dataclass
class MemoryItem:
    text: str
    source: str | None = None     # sessão/documento de origem, quando a ferramenta informa
    date: str | None = None
    score: float | None = None
    meta: dict = field(default_factory=dict)


@dataclass
class WriteStats:
    session_id: str
    seconds: float
    items_written: int | None = None


@dataclass
class Usage:
    """Gasto da PRÓPRIA ferramenta (extração, resumo, embeddings), separado do LLM que responde."""
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float | None = 0.0
    note: str = ""


class MemoryAdapter(Protocol):
    name: str

    def reset(self) -> None:
        """Deixa a memória vazia (base limpa antes de gravar)."""

    def write_session(self, session: Session) -> WriteStats:
        """Grava uma sessão inteira com o escopo dela (tenant, agente, usuário)."""

    def flush(self) -> None:
        """Espera pipelines assíncronos (extração, consolidação, indexação) terminarem."""

    def recall(self, query: str, scope: Scope, k: int) -> list[MemoryItem]:
        """Devolve o que a memória sabe para esta pergunta, respeitando o escopo."""

    def usage(self) -> Usage:
        """Tokens/US$ que a ferramenta gastou por conta própria."""
