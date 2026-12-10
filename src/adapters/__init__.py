from src.adapters.baselines import FullHistory, NoMemory
from src.dataset import Scenario

SYSTEMS = ["none", "full_history", "ai_memory", "ai_memory_llm", "tencentdb", "qmd"]  # as ferramentas entram aqui nas fases 1-3


def make_adapter(name: str, scenario: Scenario):
    tenant_names = {t: v["name"] for t, v in scenario.tenants.items()}
    if name == "none":
        return NoMemory()
    if name == "full_history":
        return FullHistory(tenant_names)
    if name == "ai_memory":
        from src.adapters.ai_memory import AiMemory  # import tardio: só exige o servidor quando é usado
        return AiMemory(tenant_names)
    if name == "ai_memory_llm":
        from src.adapters.ai_memory_llm import AiMemoryLLM  # configuração 1b: consolidação por LLM no servidor
        return AiMemoryLLM(tenant_names)
    if name == "tencentdb":
        from src.adapters.tencentdb import TencentDB  # Fase 2: MemoryCore na VPS + proxy de medição
        return TencentDB(tenant_names)
    if name == "qmd":
        from src.adapters.qmd import Qmd  # Fase 3: QMD na VPS atrás do qmd-api.mjs
        return Qmd(tenant_names)
    raise ValueError(f"sistema desconhecido: {name} (opções: {SYSTEMS})")
