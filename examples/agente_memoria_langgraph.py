"""Exemplo mínimo: agente de atendimento LangGraph com memória de curto e de longo prazo.

O que o LAB02 recomenda, em ~200 linhas legíveis:

  * CURTO PRAZO (dentro de uma conversa): o checkpointer do LangGraph (InMemorySaver) guarda as mensagens
    do thread. O agente lembra o que foi dito 2 turnos atrás sem nenhuma ferramenta de memória.
  * LONGO PRAZO (entre conversas): ao FIM da conversa, a conversa inteira é gravada como um documento com
    cabeçalho "id · data · agente · título" na memória do cliente. Antes de responder, o nó `lembrar` busca
    os documentos mais parecidos com a pergunta. Nada de LLM na gravação: guardar cru e buscar.
  * ISOLAMENTO: o cliente vem da autenticação (config do grafo), nunca da pergunta. Cliente vazio é recusado
    e todo documento recuperado é conferido antes de ir para o prompt.

    START -> lembrar -> responder -> END         (um turno; o checkpointer acumula os turnos do thread)
    encerrar_conversa()                          (fora do grafo: grava a conversa na memória de longo prazo)

Duas memórias de longo prazo com a mesma interface (trocar uma pela outra não muda o grafo):
  * MemoriaLocal: em processo, busca por palavras. Só para o exemplo rodar sem servidor.
  * MemoriaQMD:   o serviço `infra/qmd/qmd-api.mjs` (QMD só vetor, a configuração 3a' do LAB). Precisa do
                  serviço no ar (túnel: ssh -N -L 8181:127.0.0.1:8181 chatbot).
O AI Memory entra do mesmo jeito; ver `src/adapters/ai_memory.py`.

Uso (na raiz do projeto, com .env configurado; dados fictícios):
  python examples/agente_memoria_langgraph.py                 # memória local, ~6 chamadas ao LLM
  python examples/agente_memoria_langgraph.py --memoria qmd   # memória no QMD
  python examples/agente_memoria_langgraph.py --dry-run       # sem chamar a API (respostas "[dry-run]")
Custo esperado com o gpt-6-luna: < US$ 0,001. Teto: --budget (padrão US$ 0,01).
"""
from __future__ import annotations

import argparse
import re
import sys
import unicodedata
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Annotated, Protocol, TypedDict

import httpx
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.config import env  # noqa: E402
from src.llm import LLM, UsageMeter  # noqa: E402

CLIENTE_OK = re.compile(r"^[a-z0-9][a-z0-9_-]{0,80}$")


# ---------------------------------------------------------------- memória de longo prazo (trocável)

@dataclass
class Documento:
    cliente: str
    id: str
    texto: str   # a conversa inteira, com cabeçalho


class MemoriaLongoPrazo(Protocol):
    def gravar(self, doc: Documento) -> None: ...
    def buscar(self, cliente: str, pergunta: str, k: int) -> list[Documento]: ...


def checar_cliente(cliente: str) -> str:
    """Isolamento falha FECHADO: sem cliente válido não há busca nem gravação."""
    if not cliente or not CLIENTE_OK.match(cliente):
        raise PermissionError(f"cliente inválido ou ausente: {cliente!r}")
    return cliente


def _palavras(texto: str) -> set[str]:
    sem_acento = unicodedata.normalize("NFKD", texto.lower()).encode("ascii", "ignore").decode()
    return {p for p in re.findall(r"[a-z0-9]{3,}", sem_acento)} - {"que", "com", "para", "qual", "uma", "voces", "isso"}


class MemoriaLocal:
    """Substituta didática de um buscador: uma lista de documentos por cliente e ranking por palavras em comum."""

    def __init__(self):
        self.docs: dict[str, list[Documento]] = {}

    def gravar(self, doc: Documento) -> None:
        self.docs.setdefault(checar_cliente(doc.cliente), []).append(doc)

    def buscar(self, cliente: str, pergunta: str, k: int) -> list[Documento]:
        q = _palavras(pergunta)
        docs = self.docs.get(checar_cliente(cliente), [])
        return sorted(docs, key=lambda d: len(q & _palavras(d.texto)), reverse=True)[:k]


class MemoriaQMD:
    """Cliente do serviço qmd-api do LAB (QMD só vetor). O serviço também confere o cliente de cada resultado."""

    def __init__(self, url: str, run: str):
        self.http, self.url, self.run = httpx.Client(timeout=300), url.rstrip("/"), run
        self.http.post(f"{self.url}/reset", json={"run": run}).raise_for_status()

    def gravar(self, doc: Documento) -> None:
        body = {"run": self.run, "tenant": checar_cliente(doc.cliente), "sid": doc.id, "markdown": doc.texto}
        self.http.post(f"{self.url}/write", json=body).raise_for_status()
        self.http.post(f"{self.url}/index", json={"run": self.run}).raise_for_status()   # síncrono: já buscável

    def buscar(self, cliente: str, pergunta: str, k: int) -> list[Documento]:
        body = {"run": self.run, "tenant": checar_cliente(cliente), "mode": "vec", "query": pergunta, "k": k}
        r = self.http.post(f"{self.url}/search", json=body)
        r.raise_for_status()
        out = []
        for it in r.json()["items"]:
            if not str(it.get("file", "")).startswith(f"qmd://c-{cliente}/"):      # 2ª conferência, do lado do agente
                raise PermissionError(f"documento de outro cliente: {it.get('file')}")
            out.append(Documento(cliente, it.get("file", ""), it.get("body", "")))
        return out


# ---------------------------------------------------------------- o grafo

class Estado(TypedDict, total=False):
    messages: Annotated[list, add_messages]   # curto prazo: o checkpointer guarda por thread
    memorias: list[str]                       # longo prazo: textos que o nó `lembrar` trouxe neste turno
                                              # (só tipos simples no estado: o checkpointer serializa tudo)


INSTRUCOES = """Você é o agente de {agente} da Nimbo Sistemas e está atendendo o cliente {cliente}. Hoje é {hoje}.
Use as MEMÓRIAS (conversas anteriores, cada uma com data no cabeçalho) e a conversa atual.
Se duas memórias divergem, vale a mais recente. Se não houver registro, diga que não há. Até 3 frases, em português."""


def montar_agente(memoria: MemoriaLongoPrazo, llm: LLM, k: int = 8):
    def lembrar(state: Estado, config: RunnableConfig) -> Estado:
        cliente = config["configurable"]["cliente"]            # vem do login, não da pergunta
        pergunta = state["messages"][-1].content
        return {"memorias": [d.texto for d in memoria.buscar(cliente, pergunta, k)]}

    def responder(state: Estado, config: RunnableConfig) -> Estado:
        cfg = config["configurable"]
        mems = "\n\n".join(f"--- memória {i}\n{t}" for i, t in enumerate(state.get("memorias", []), 1))
        conversa = "\n".join(f"{m.type}: {m.content}" for m in state["messages"])
        prompt = f"MEMÓRIAS:\n{mems or '(nenhuma)'}\n\nCONVERSA ATUAL:\n{conversa}"
        texto, _ = llm.complete(INSTRUCOES.format(agente=cfg["agente"], cliente=cfg["cliente"],
                                                  hoje=date.today().isoformat()), prompt)
        return {"messages": [{"role": "assistant", "content": texto.strip()}]}

    g = StateGraph(Estado)
    g.add_node("lembrar", lembrar)
    g.add_node("responder", responder)
    g.add_edge(START, "lembrar")
    g.add_edge("lembrar", "responder")
    g.add_edge("responder", END)
    return g.compile(checkpointer=InMemorySaver())


def config_de(thread: str, cliente: str, agente: str) -> dict:
    return {"configurable": {"thread_id": thread, "cliente": checar_cliente(cliente), "agente": agente}}


def turno(agente_grafo, cfg: dict, texto: str) -> str:
    out = agente_grafo.invoke({"messages": [{"role": "user", "content": texto}]}, cfg)
    return out["messages"][-1].content


def encerrar_conversa(agente_grafo, memoria: MemoriaLongoPrazo, cfg: dict, titulo: str) -> Documento:
    """Fim da conversa: lê o thread no checkpointer e grava a conversa inteira, com cabeçalho, no longo prazo."""
    c = cfg["configurable"]
    msgs = agente_grafo.get_state(cfg).values["messages"]
    corpo = "\n".join(f"{'cliente' if m.type == 'human' else 'atendente'}: {m.content}" for m in msgs)
    doc = Documento(c["cliente"], c["thread_id"],
                    f"# {c['thread_id']} · {date.today().isoformat()} · agente {c['agente']} · {titulo}\n\n{corpo}\n")
    memoria.gravar(doc)
    return doc


# ---------------------------------------------------------------- demonstração (dados fictícios)

HISTORICO = [
    Documento("padaria", "s01", "# s01 · 2026-02-03 · agente comercial · onboarding\n\ncliente: Somos a Padaria Trigo "
              "Dourado, duas lojas. Quem cuida é o Marcos, o dono.\natendente: Fechado: plano Básico, contrato NMB-7Q41. "
              "Falo com o Marcos pelo WhatsApp, certo?\ncliente: Isso."),
    Documento("padaria", "s06", "# s06 · 2026-03-02 · agente comercial · upgrade\n\ncliente: Abrimos a terceira loja. "
              "Agora quem cuida é a Juliana, minha filha, e ela prefere e-mail.\natendente: Upgrade feito para o plano Pro. "
              "Contato principal atualizado para Juliana, por e-mail."),
    Documento("padaria", "s12", "# s12 · 2026-04-02 · agente suporte · horário\n\ncliente: Por favor, liguem só depois "
              "das 14h, de manhã a padaria fica lotada.\natendente: Anotado: ligações somente após as 14h."),
    Documento("clinica", "s03", "# s03 · 2026-02-10 · agente comercial · contratação\n\ncliente: Sou a Dra. Helena, "
              "da Clínica Sorriso Leve.\natendente: Plano Pro, contrato NMB-3K88, implantação em 15/03."),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--memoria", choices=["local", "qmd"], default="local")
    ap.add_argument("--budget", type=float, default=0.01)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    meter = UsageMeter()
    llm = LLM(env("LLM_MODEL"), meter, a.budget, dry_run=a.dry_run, max_output_tokens=600)
    memoria = MemoriaQMD(env("QMD_URL", "http://127.0.0.1:8181"), "exemplo-langgraph") if a.memoria == "qmd" \
        else MemoriaLocal()
    for d in HISTORICO:
        memoria.gravar(d)
    agente = montar_agente(memoria, llm)

    print("== conversa c100 (suporte, padaria): curto prazo pelo checkpointer, longo prazo pela memória")
    cfg = config_de("c100", "padaria", "suporte")
    for t in ["Com quem eu falo aí na padaria e qual o melhor horário para ligar?",
              "E qual é o plano que eles têm hoje?",                       # "eles": precisa do turno anterior
              "Ok. Registre que a impressora da loja do Centro foi trocada por uma TP-50 hoje."]:
        print(f"  usuário:  {t}\n  agente:   {turno(agente, cfg, t)}")
    doc = encerrar_conversa(agente, memoria, cfg, "contato, plano e impressora")
    print(f"  [gravada na memória de longo prazo: {doc.id}, {len(doc.texto)} caracteres]")

    print("\n== conversa c101 (comercial, padaria), outro thread: só o longo prazo sabe da c100")
    cfg2 = config_de("c101", "padaria", "comercial")
    t = "O suporte mexeu em alguma impressora deles?"
    print(f"  usuário:  {t}\n  agente:   {turno(agente, cfg2, t)}")

    print("\n== isolamento: a clínica pergunta da padaria; e uma chamada sem cliente")
    t = "Qual é o contrato da Padaria Trigo Dourado?"
    print(f"  usuário:  {t}\n  agente:   {turno(agente, config_de('c102', 'clinica', 'suporte'), t)}")
    try:
        config_de("c103", "", "suporte")
    except PermissionError as e:
        print(f"  sem cliente: recusado ({e})")

    rep = meter.report()
    print(f"\ncusto: US$ {rep['total_cost_usd']:.5f} (R$ {rep['total_cost_usd'] * 6:.4f}) · teto US$ {a.budget}"
          f"{' (estimativa, dry-run)' if a.dry_run else ''}")


if __name__ == "__main__":
    main()
