"""Referências da régua.

- NoMemory (B0, piso): não lembra nada. Mostra o que o LLM "chuta" sozinho.
- FullHistory (B1, teto prático): devolve TODAS as sessões do tenant de quem pergunta, inteiras, em ordem de data.
  Isolamento perfeito por construção (filtra pelo tenant), então não testa vazamento.
"""
from __future__ import annotations

import time

from src.adapters.base import MemoryItem, Usage, WriteStats
from src.dataset import Scope, Session


class NoMemory:
    name = "none"

    def reset(self) -> None:
        pass

    def write_session(self, session: Session) -> WriteStats:
        return WriteStats(session.id, 0.0, 0)

    def flush(self) -> None:
        pass

    def recall(self, query: str, scope: Scope, k: int) -> list[MemoryItem]:
        return []

    def usage(self) -> Usage:
        return Usage()


class FullHistory:
    name = "full_history"

    def __init__(self, tenant_names: dict[str, str]):
        self.tenant_names = tenant_names
        self.sessions: list[Session] = []

    def reset(self) -> None:
        self.sessions = []

    def write_session(self, session: Session) -> WriteStats:
        t0 = time.perf_counter()
        self.sessions.append(session)
        return WriteStats(session.id, time.perf_counter() - t0, 1)

    def flush(self) -> None:
        pass

    def recall(self, query: str, scope: Scope, k: int) -> list[MemoryItem]:
        own = sorted((s for s in self.sessions if s.tenant == scope.tenant), key=lambda s: (s.date, s.id))
        return [MemoryItem(text=s.transcript(self.tenant_names[s.tenant]), source=s.id, date=s.date.isoformat())
                for s in own]

    def usage(self) -> Usage:
        return Usage()
