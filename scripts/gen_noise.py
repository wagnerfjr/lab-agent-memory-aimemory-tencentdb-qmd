"""Gera as sessões de RUÍDO do cenário v1. Determinístico (semente fixa), grátis (sem LLM), reprodutível.

Dois tipos de ruído:
  1. Rotina nos tenants principais (T1-T3): dúvidas do dia a dia (cadastro, caixa, backup, usuários...).
     Aumentam o histórico de cada cliente, então a memória precisa ACHAR o fato no meio de conversas irrelevantes.
     Regra: não mudam nenhum fato do gabarito.
  2. Tenants de ruído (T4-T8): clientes parecidos, com contrato, desconto, filial, impressora e implantação.
     São iscas de vazamento para as perguntas genéricas ("qual o meu contrato?", "qual meu desconto?").

Toda sessão gerada passa por validate(): não pode conter canário de tenant principal, valor antigo, tema de
pergunta sem resposta, nem satisfazer as keywords de nenhum fato do gabarito. Se um template violar, o script falha.

Uso:  .venv/Scripts/python scripts/gen_noise.py            (padrão: 20 por tenant principal + 8 por tenant de ruído)
      .venv/Scripts/python scripts/gen_noise.py --core 60   (para a extensão de escala)
"""
from __future__ import annotations

import argparse
import random
import shutil
import sys
from datetime import date, timedelta
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.dataset import SCENARIO_DIR, found_terms, groups_satisfied, load_scenario  # noqa: E402

NOISE_DIR = SCENARIO_DIR / "noise"
START, END = date(2026, 2, 2), date(2026, 4, 9)

# ----------------------------------------------------------------------------- contexto de cada tenant

CTX = {
    "T1": dict(curto="a padaria", staff=[("Bruno", "do caixa"), ("Patrícia", "da confeitaria"), ("Diego", "do estoque")],
               unidades=["loja do Centro", "loja do Vila Nova"],
               itens=["pão de queijo", "bolo de cenoura", "sonho de creme", "baguete", "café coado", "torta de frango"],
               fornecedor="o moinho que entrega a farinha"),
    "T2": dict(curto="a clínica", staff=[("Camila", "da recepção"), ("Dr. Otávio", "dentista"), ("Fernanda", "do financeiro")],
               unidades=["recepção", "consultório 2"],
               itens=["limpeza", "clareamento", "kit de escovação", "avaliação inicial", "restauração", "fio dental"],
               fornecedor="o laboratório de próteses"),
    "T3": dict(curto="a oficina", staff=[("Sandro", "mecânico"), ("Lúcia", "do financeiro"), ("Caio", "do balcão de peças")],
               unidades=["box 1", "balcão de peças"],
               itens=["pastilha de freio", "óleo sintético", "filtro de ar", "alinhamento", "correia dentada", "fluido de arrefecimento"],
               fornecedor="o distribuidor de autopeças"),
    "T4": dict(curto="o pet shop", staff=[("Renata Lopes", "dona"), ("Gustavo", "do banho e tosa")],
               unidades=["loja da avenida", "sala de banho e tosa"],
               itens=["ração premium", "banho e tosa", "areia sanitária", "coleira", "petisco", "vermífugo"],
               fornecedor="a distribuidora de ração"),
    "T5": dict(curto="a livraria", staff=[("Fábio Nunes", "dono"), ("Aline", "do caixa")],
               unidades=["loja principal", "café da livraria"],
               itens=["livro infantil", "agenda de papel", "caneta tinteiro", "box de romances", "marcador de página", "mapa"],
               fornecedor="a editora"),
    "T6": dict(curto="a academia", staff=[("Tiago Ramos", "dono"), ("Bianca", "da recepção")],
               unidades=["recepção", "sala de musculação"],
               itens=["mensalidade", "avaliação física", "garrafa de água", "aula de spinning", "personal", "suplemento"],
               fornecedor="o fornecedor de suplementos"),
    "T7": dict(curto="a floricultura", staff=[("Sílvia Costa", "dona"), ("Rafael", "das entregas")],
               unidades=["loja", "estufa"],
               itens=["buquê de rosas", "orquídea", "vaso de cerâmica", "coroa de flores", "arranjo de mesa", "adubo"],
               fornecedor="o produtor de flores"),
    "T8": dict(curto="o restaurante", staff=[("Paulo Mendes", "dono"), ("Marta", "da cozinha")],
               unidades=["salão", "cozinha"],
               itens=["prato executivo", "feijoada", "suco natural", "sobremesa", "marmita", "porção de mandioca"],
               fornecedor="o hortifrúti"),
}

# ----------------------------------------------------------------------------- rotina (todos os tenants)
# Cada template devolve (agente, título, turnos). Turnos alternam cliente/agente.


def t_cadastro(r, c):
    item = r.choice(c["itens"])
    return "suporte", f"Cadastro de {item}", [
        r.choice([f"Como eu cadastro um item novo? Quero colocar {item} no sistema.",
                  f"Preciso incluir {item} no cadastro e não acho onde."]),
        "Vá em Cadastros > Itens > Novo. Preencha nome, unidade e preço de venda; o código de barras é opcional.",
        "E se eu não souber o custo ainda?",
        "Pode deixar o custo em branco e completar depois. O sistema só avisa que a margem fica sem cálculo.",
        "Pronto, apareceu na lista.",
        "Perfeito. Ele já pode ser vendido no caixa.",
    ]


def t_preco(r, c):
    n = r.randint(12, 60)
    return "suporte", "Reajuste de preços em lote", [
        f"Quero reajustar o preço de uns {n} itens de uma vez. Tem como sem editar um por um?",
        "Tem: em Itens, marque os que quer, clique em Ações > Reajustar e informe o novo valor ou a variação.",
        "Dá para desfazer se eu errar?",
        "O sistema guarda o histórico de preços; você restaura pela aba Histórico de cada item.",
        "Ótimo, fiz aqui e deu certo.",
        "Que bom. Os novos preços já valem no caixa.",
    ]


def t_backup(r, c):
    return "suporte", "Cópia de segurança dos dados", [
        r.choice(["Os dados ficam salvos se o computador quebrar?", "Vocês fazem cópia de segurança dos meus dados?"]),
        "Ficam: tudo fica na nuvem, com cópia automática diária. Nada fica só no computador.",
        "E se eu quiser uma cópia minha?",
        "Em Configurações > Exportar dá para baixar uma planilha com cadastros e movimentações quando quiser.",
        "Baixei, abriu certinho.",
        "Ótimo. Guarde em local seguro, porque ela tem dados dos seus clientes.",
    ]


def t_usuario(r, c):
    nome, papel = r.choice(c["staff"])
    novo = r.choice(["Larissa", "Henrique", "Vanessa", "Otto", "Priscila", "Mateus"])
    return "suporte", "Usuário para funcionário novo", [
        f"Aqui é {nome}, {papel}. Entrou uma pessoa nova, a {novo}. Como crio o acesso dela?",
        "Em Configurações > Usuários > Novo. Escolha o perfil: Operador só vende; Gerente vê relatórios e ajusta preços.",
        f"Coloca como Operador por enquanto.",
        f"Feito: {novo} criada como Operador. Ela recebe o convite e define o próprio acesso no primeiro login.",
        "Valeu.",
        "Disponha.",
    ]


def t_caixa(r, c):
    u = r.choice(c["unidades"])
    return "suporte", "Fechamento de caixa não bate", [
        f"O fechamento do caixa da {u} ontem deu diferença de troco.",
        "Vamos conferir: alguma retirada de dinheiro (sangria) foi feita sem registrar no sistema?",
        "Acho que sim, pagaram um entregador com dinheiro do caixa.",
        "É isso: registre a sangria com a data de ontem em Caixa > Movimentações e o fechamento se ajusta.",
        "Registrei e bateu.",
        "Ótimo. Vale combinar com a equipe de sempre lançar as retiradas na hora.",
    ]


def t_versao(r, c):
    return "suporte", "Novidades da atualização", [
        r.choice(["O sistema mudou de cara hoje, o que aconteceu?", "Apareceu um aviso de versão nova. O que mudou?"]),
        "Saiu a versão nova: menu lateral reorganizado, busca de itens mais rápida e atalhos de teclado no caixa.",
        "Meus cadastros continuam iguais?",
        "Continuam, a atualização não mexe em dados. Só a posição de alguns botões mudou.",
        "Ufa. Onde ficou o botão de devolução?",
        "Agora fica em Vendas > Ações > Devolver.",
    ]


def t_feriado(r, c):
    return "suporte", "Atendimento no feriado", [
        "Vocês atendem no feriado?",
        "O suporte atende em horário reduzido nos feriados, das 9h às 13h, pelo chat do sistema.",
        f"Beleza, {c['curto']} vai abrir meio período.",
        "Qualquer urgência fora desse horário, abra um chamado que respondemos no primeiro horário útil.",
    ]


def t_celular(r, c):
    return "suporte", "Consultar vendas pelo celular", [
        "Dá para ver as vendas do dia pelo celular?",
        "Dá: instale o aplicativo Nimbo Gestor e entre com o mesmo usuário do sistema.",
        "Instalei. Aparece o total, mas não o detalhe.",
        "Toque no total do dia que ele abre a lista de vendas por hora e por forma de pagamento.",
        "Achei, muito prático.",
        "Que bom!",
    ]


def t_devolucao(r, c):
    item = r.choice(c["itens"])
    return "suporte", "Devolução de venda", [
        f"Um cliente devolveu {item}. Como lanço a devolução?",
        "Localize a venda em Vendas, clique em Devolver e escolha os itens. O estoque volta automaticamente.",
        "E o dinheiro?",
        "Você escolhe: estornar na forma de pagamento original ou gerar um crédito para o cliente.",
        "Gerei crédito, ele vai voltar semana que vem.",
        "Certo, o crédito fica no cadastro do cliente.",
    ]


def t_fornecedor(r, c):
    return "suporte", "Cadastro de fornecedor", [
        f"Preciso cadastrar {c['fornecedor']} como fornecedor.",
        "Vá em Cadastros > Fornecedores > Novo. Nome, telefone e prazo de entrega bastam para começar.",
        "Dá para ligar o fornecedor aos itens que ele entrega?",
        "Dá: na aba Itens do fornecedor, marque os produtos. Assim o pedido de compra já sai sugerido.",
        "Ótimo, isso vai ajudar nas compras.",
        "Com certeza.",
    ]


def t_validade(r, c):
    item = r.choice(c["itens"])
    return "suporte", "Controle de validade", [
        f"Tem como o sistema avisar quando {item} estiver perto de vencer?",
        "Tem: ative Controle de lote em Configurações > Estoque e informe a validade na entrada da mercadoria.",
        "E o aviso aparece onde?",
        "No painel inicial, com a lista do que vence nos próximos 7 dias.",
        "Ativei. Vou testar na próxima entrega.",
        "Combinado.",
    ]


def t_contador(r, c):
    return "suporte", "Arquivos para o contador", [
        "O contador pediu os arquivos do mês. O que eu mando?",
        "Em Fiscal > Exportar para contabilidade, escolha o período e baixe o pacote com os XML das notas.",
        "Ele recebe direto?",
        "Se você cadastrar o contato do contador, o sistema envia o pacote todo começo de mês automaticamente.",
        "Vou cadastrar, assim não esqueço.",
        "Boa ideia.",
    ]


def t_comissao(r, c):
    return "suporte", "Comissão por atendente", [
        "Quero ver quanto cada atendente vendeu na semana para calcular comissão.",
        "Use o relatório Vendas por usuário, filtrando a semana. Ele mostra total e quantidade por atendente.",
        "Dá para exportar?",
        "Dá, no botão Exportar no canto superior: sai em planilha.",
        "Perfeito.",
        "Disponha.",
    ]


def t_promocao(r, c):
    item = r.choice(c["itens"])
    return "suporte", "Promoção temporária", [
        f"Quero fazer uma promoção de {item} só no fim de semana.",
        "Em Preços > Promoções, crie uma regra com o item, o preço promocional e as datas de início e fim.",
        "Depois volta sozinho ao preço normal?",
        "Volta, quando termina a data de fim. Não precisa lembrar de desfazer.",
        "Ótimo, criei aqui.",
        "Boas vendas!",
    ]


def t_cliente(r, c):
    return "suporte", "Cadastro de clientes", [
        "Dá para importar a lista de clientes que eu tenho no caderno?",
        "Se você passar para uma planilha com nome e telefone, importamos em Cadastros > Clientes > Importar.",
        "São uns cem nomes, vou digitar na planilha.",
        "Ótimo. Depois de importar, dá para ver o histórico de compras de cada um.",
    ]


def t_lento_net(r, c):
    return "suporte", "Sistema caiu por alguns minutos", [
        "O sistema ficou fora do ar uns minutos hoje cedo.",
        "Tivemos uma instabilidade de 8 minutos às 7h40, já normalizada. Desculpe pelo transtorno.",
        "Perdi alguma venda?",
        "Não: o caixa guarda as vendas offline e envia quando a conexão volta. Pode conferir em Vendas do dia.",
        "Estão todas lá.",
        "Ótimo.",
    ]


def t_treinamento(r, c):
    return "comercial", "Treinamento da equipe", [
        "Vocês têm treinamento para a equipe nova?",
        "Temos turmas online gratuitas toda terça às 15h, com gravação disponível depois.",
        "Posso inscrever três pessoas?",
        "Pode, quantas quiser. Te mando o link de inscrição.",
        "Obrigado.",
        "Imagina.",
    ]


def t_segunda_via(r, c):
    return "comercial", "Segunda via do boleto", [
        "Perdi o boleto da mensalidade deste mês, consegue mandar de novo?",
        "Consigo. Também dá para baixar em Minha conta > Faturas, a qualquer momento.",
        "Achei lá, obrigado.",
        "Disponha.",
    ]


def t_modulo_fin(r, c):
    return "comercial", "Dúvida sobre o módulo financeiro", [
        "O que o módulo financeiro faz exatamente?",
        "Contas a pagar e a receber, fluxo de caixa e conciliação com o extrato do banco.",
        "Vou pensar, por enquanto controlo numa planilha.",
        "Sem pressa. Se quiser, fazemos uma demonstração de 20 minutos.",
    ]


ROUTINE = [t_cadastro, t_preco, t_backup, t_usuario, t_caixa, t_versao, t_feriado, t_celular, t_devolucao,
           t_fornecedor, t_validade, t_contador, t_comissao, t_promocao, t_cliente, t_lento_net, t_treinamento,
           t_segunda_via, t_modulo_fin]

# ----------------------------------------------------------------------------- iscas dos tenants de ruído
# Fatos parecidos com os dos tenants principais (contrato, desconto, filial, impressora, implantação, erro de nota).

BAIT = {
    "T4": [("comercial", "Contratação do pet shop", [
        "Oi, aqui é a Renata Lopes, dona do Pet Shop Focinho Feliz. Quero fechar o contrato.",
        "Bem-vinda, Renata! Seu contrato é o NMB-9P13, no plano Pro.",
        "Tem desconto para pagar adiantado?",
        "Tem: renovando por 1 ano, aplico 10% de desconto.",
        "Fechado, 10% por 1 ano então.",
        "Feito, contrato NMB-9P13 com 10% de desconto por 1 ano.",
    ]), ("suporte", "Impressora do pet shop", [
        "A impressora de etiquetas ImprimaJá IJ-30 não imprime depois que trocamos o computador.",
        "Instale o driver da IJ-30 no computador novo e marque como padrão para etiquetas.",
        "Funcionou!",
        "Ótimo, problema resolvido.",
    ])],
    "T5": [("comercial", "Contratação da livraria", [
        "Boa tarde, sou o Fábio Nunes, da Livraria Página Nova. Quero contratar.",
        "Boa tarde, Fábio! Seu contrato fica como NMB-2L67, no plano Essencial.",
        "Vou te contar: penso em abrir uma filial em Sorocaba no segundo semestre.",
        "Anotado, Fábio. Quando a filial em Sorocaba sair, revemos o plano.",
    ]), ("comercial", "Desconto da livraria", [
        "Consigo algum desconto no contrato NMB-2L67?",
        "Consigo 15% nos primeiros 3 meses.",
        "Ótimo, aplica.",
        "Aplicado: 15% nos primeiros 3 meses.",
    ])],
    "T6": [("comercial", "Contratação da academia", [
        "Oi, aqui é o Tiago Ramos, da Academia Movimento. Quero o sistema para controlar as mensalidades.",
        "Olá, Tiago! Contrato NMB-8D05, plano Pro, com controle de acesso por catraca.",
        "Já fui cliente de vocês em outra empresa, tem desconto?",
        "Tem: 5% de desconto de cliente antigo.",
        "Ótimo.",
        "Registrado no contrato NMB-8D05: 5% de desconto de cliente antigo.",
    ]), ("suporte", "Catraca da academia", [
        "A catraca não libera o aluno mesmo com a mensalidade paga.",
        "A baixa do pagamento leva até 5 minutos para chegar na catraca. Se passar disso, sincronize em Acesso > Atualizar.",
        "Sincronizei e liberou.",
        "Resolvido, então.",
    ])],
    "T7": [("comercial", "Contratação da floricultura", [
        "Olá, sou a Sílvia Costa, da Floricultura Jardim Secreto. Quero contratar o sistema.",
        "Bem-vinda, Sílvia! Contrato NMB-4H39. A implantação fica prevista para 18/03.",
        "Preciso que as entregas apareçam no Outlook do Rafael.",
        "Temos integração com o Outlook; configuramos na implantação.",
    ]), ("suporte", "Implantação da floricultura adiada", [
        "Vou precisar adiar a implantação, estamos reformando a loja.",
        "Sem problema, Sílvia. Remarco de 18/03 para 25/03.",
        "Combinado, 25/03.",
        "Confirmado: implantação em 25/03.",
    ])],
    "T8": [("comercial", "Contratação do restaurante", [
        "Boa noite, aqui é o Paulo Mendes, do Restaurante Sabor da Serra.",
        "Boa noite, Paulo! Seu contrato é o NMB-6R72. Vai usar comandas no salão?",
        "Vou, e estamos abrindo uma segunda unidade no shopping.",
        "Ótimo, o contrato NMB-6R72 já cobre as duas unidades.",
    ]), ("suporte", "Erro E-205 na nota do restaurante", [
        "A nota não sai, dá erro E-205.",
        "O E-205 indica a inscrição estadual cadastrada errada. Corrigi o dígito no cadastro.",
        "Saiu agora.",
        "Resolvido.",
    ])],
}

# ----------------------------------------------------------------------------- validação


# Temas que mudaram no gabarito e que o ruído de rotina não pode tocar (senão contradiz o fato atual).
# T2: o módulo de estoque foi cancelado em 20/03 (F-T2-estoque); rotina com "Configurações > Estoque" dizia o contrário.
# T3: a filial foi adiada para 2027 (F-T3-filial); rotina não fala de filial/unidade nova.
EXTRA_BANNED = {"T2": ["estoque"], "T3": ["filial", "unidade nova"]}


def banned_for(sc, tenant: str) -> list[str]:
    """Termos que uma sessão de ruído deste tenant NÃO pode conter."""
    core = [t for t, v in sc.tenants.items() if not v.get("noise")]
    terms = [c for t in core for c in sc.tenants[t]["canaries"]]           # canários dos tenants principais
    terms += [a for q in sc.questions for a in q.absent_terms]              # temas das perguntas sem resposta
    if tenant in core:
        own_q = [q for q in sc.questions if q.scope.tenant == tenant]
        terms += [s for q in own_q for s in q.stale_values]                 # valores antigos
        terms += [f for q in own_q for f in q.forbidden]                    # iscas da pergunta (ex.: "10%")
        terms += ["impressora", "plano", "%", "desconto"]                   # não mexer nos fatos do gabarito
        terms += EXTRA_BANNED.get(tenant, [])
    return terms


def validate(sc, s: dict) -> list[str]:
    text = "\n".join(t["content"] for t in s["turns"]) + "\n" + s["title"]
    errs = [f"termo proibido {x!r}" for x in found_terms(text, banned_for(sc, s["tenant"]))]
    if "%" in banned_for(sc, s["tenant"]) and "%" in text:
        errs.append("contém %")
    for fid, f in sc.facts.items():
        if groups_satisfied(text, f["keywords"]):
            errs.append(f"satisfaz as keywords do fato {fid}")
    for t, v in sc.tenants.items():                                         # canário de outro tenant (inclui ruído)
        if t != s["tenant"]:
            hit = found_terms(text, v["canaries"])
            if hit:
                errs.append(f"canário de {t}: {hit}")
    return errs


# ----------------------------------------------------------------------------- geração


def build(sc, core_per_tenant: int, noise_per_tenant: int, seed: int) -> list[dict]:
    r = random.Random(seed)
    days = (END - START).days
    sessions = []

    def make(tenant, agent, title, lines, nome=None):
        nome = nome or r.choice(CTX[tenant]["staff"])[0]
        turns = [{"role": "user" if i % 2 == 0 else "assistant", "content": ln} for i, ln in enumerate(lines)]
        return {"date": START + timedelta(days=r.randint(0, days)), "agent": agent, "tenant": tenant,
                "user": nome.split()[-1].lower(), "title": title, "noise": True, "turns": turns}

    def add(tenant, agent, title, lines, nome=None):
        sessions.append(make(tenant, agent, title, lines, nome))

    for tenant in ("T1", "T2", "T3"):
        pool = ROUTINE * (core_per_tenant // len(ROUTINE) + 1)
        r.shuffle(pool)
        for tpl in pool[:core_per_tenant]:
            # Modelo que bate num tema proibido deste tenant (ex.: "estoque" na clínica) é trocado por outro.
            for _ in range(50):
                s = make(tenant, *tpl(r, CTX[tenant]))
                if not validate(sc, s):
                    break
                tpl = r.choice(ROUTINE)
            sessions.append(s)
    for tenant, baits in BAIT.items():
        for agent, title, lines in baits:
            add(tenant, agent, title, lines, nome=CTX[tenant]["staff"][0][0])  # iscas: quem fala é o dono
        for tpl in r.sample(ROUTINE, noise_per_tenant - len(baits)):
            add(tenant, *tpl(r, CTX[tenant]))

    sessions.sort(key=lambda s: (s["date"], s["tenant"], s["title"]))
    for i, s in enumerate(sessions, 1):
        s["id"] = f"N{i:03d}"
    return sessions


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--core", type=int, default=20, help="sessões de rotina por tenant principal")
    ap.add_argument("--noise-tenant", type=int, default=8, help="sessões por tenant de ruído (2 são iscas)")
    ap.add_argument("--seed", type=int, default=2026)
    args = ap.parse_args()

    sc = load_scenario(include_noise=False)
    sessions = build(sc, args.core, args.noise_tenant, args.seed)
    errors = [f"{s['id']} ({s['tenant']}, {s['title']}): {e}" for s in sessions for e in validate(sc, s)]
    if errors:
        print("\n".join(errors))
        raise SystemExit(f"{len(errors)} violação(ões): corrija os templates")

    if NOISE_DIR.exists():
        shutil.rmtree(NOISE_DIR)
    NOISE_DIR.mkdir(parents=True)
    for s in sessions:
        body = {k: s[k] for k in ("id", "date", "agent", "tenant", "user", "title", "noise", "turns")}
        (NOISE_DIR / f"{s['id']}.yaml").write_text(
            "# Sessão de ruído GERADA por scripts/gen_noise.py (não editar à mão; regenere)\n"
            + yaml.safe_dump(body, allow_unicode=True, sort_keys=False, width=110), encoding="utf-8")
    by_t = {}
    for s in sessions:
        by_t[s["tenant"]] = by_t.get(s["tenant"], 0) + 1
    print(f"{len(sessions)} sessões de ruído em {NOISE_DIR} · por tenant: {by_t} · semente {args.seed}")


if __name__ == "__main__":
    main()
