# TencentDB Agent Memory na VPS: instalação da configuração 2a

Quem roda os comandos é você. Os blocos marcados **(VPS)** rodam no servidor `chatbot`, os marcados
**(Windows)** rodam no PowerShell, na pasta do LAB02. Mande a saída de cada passo antes de seguir para o próximo.

O que vai subir, no projeto Compose próprio `lab02-tencentdb` (pasta `/opt/lab02-tencentdb`):

| contêiner | imagem | porta | limite | papel |
|---|---|---|---|---|
| `lab02-tencentdb` | `agentmemory/memory-core:1.0.4` (~250 MB) | `127.0.0.1:8420` | 1 CPU / 1 GB | MemoryCore: guarda as conversas e extrai memória com LLM |
| `lab02-tencentdb-meter` | `python:3.12-slim` (~45 MB) | `127.0.0.1:8429` | 0,25 CPU / 64 MB | proxy de medição: conta tokens, corta no teto, guarda a chave da OpenAI |

Nada encosta nos outros stacks da máquina nem no `lab02-aimemory` (que segue rodando). Volumes próprios
(`lab02-tencentdb_data`, `lab02-tencentdb_meter-state`). Nada de prune.

Por que o proxy: o MemoryCore chama o LLM sozinho, em segundo plano, e não tem teto de gasto nem conta tokens.
O proxy fica no meio e recusa chamadas (HTTP 429) quando o gasto passa do teto. Detalhes em `meter/meter.py`.

## 0. Conferir folga na VPS (VPS)

```bash
free -h
docker stats --no-stream --format 'table {{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}'
df -h /var/lib/docker
ss -ltnp | grep -E ':8420|:8429' || echo "portas 8420 e 8429 livres"
```

Preciso de ~1,3 GB de RAM livre e ~400 MB de disco. Por quê: um sistema de produção divide a máquina; se faltar
memória, o kernel mata processos, e pode ser um dele.

## 1. Criar as pastas (VPS)

```bash
sudo mkdir -p /opt/lab02-tencentdb/meter && sudo chown -R deploy:deploy /opt/lab02-tencentdb
```

## 2. Enviar os arquivos (Windows)

```powershell
scp infra\tencentdb\compose.yml infra\tencentdb\tdai-gateway.yaml chatbot:/opt/lab02-tencentdb/
```

```powershell
scp infra\tencentdb\meter\meter.py chatbot:/opt/lab02-tencentdb/meter/meter.py
```

## 3. Criar o .env (VPS)

Gera duas chaves novas e **reaproveita** a chave da OpenAI que já está no `.env` do ai-memory (sem mostrar na tela):

```bash
cd /opt/lab02-tencentdb
umask 077
printf 'TDAI_GATEWAY_API_KEY=%s\nMETER_CLIENT_KEY=%s\n' "$(openssl rand -hex 32)" "$(openssl rand -hex 32)" > .env
grep '^OPENAI_API_KEY=' /opt/lab02-aimemory/.env >> .env
chmod 600 .env && cut -d= -f1 .env
```

Deve listar as três variáveis (sem valores). Agora mostre só as duas que o harness precisa:

```bash
grep -v '^OPENAI_API_KEY=' .env
```

Copie as duas linhas para o `.env` **local** do LAB02. Elas não vão para as notas nem para o git.

## 4. Subir (VPS)

```bash
cd /opt/lab02-tencentdb
docker compose pull
docker compose up -d
docker compose ps
docker compose logs --tail=80
```

Esperar `healthy` no `lab02-tencentdb` (a imagem compila TypeScript na partida; pode levar ~1 min). Depois:

```bash
curl -s http://127.0.0.1:8420/health; echo
curl -s http://127.0.0.1:8429/usage; echo
docker exec lab02-tencentdb grep -c "TEMPLATE_PROMPT_MAX_CHARS" /app/src/core/memory-prompt/template.ts
docker stats --no-stream lab02-tencentdb lab02-tencentdb-meter
```

O que conferir: `/health` com `status` `ok`; `/usage` com `cost_usd` 0 e `budget_usd` 0.05; o `grep` devolvendo 1 ou
mais (prova que a imagem 1.0.4 tem o modo template da v2.0.4, que a 2b vai usar); memória dentro do limite.

## 5. Abrir o túnel e rodar o teste de fumaça (Windows)

Deixe esta janela aberta enquanto o harness roda:

```powershell
ssh -N -L 8420:127.0.0.1:8420 -L 8429:127.0.0.1:8429 chatbot
```

Em outro terminal, na pasta do LAB02:

```powershell
$env:PYTHONIOENCODING="utf-8"; .venv\Scripts\python scripts\tencentdb_smoke.py
```

O teste grava 2 conversas do mesmo cliente (S01 e S06 da padaria), espera o pipeline L1 → L2 → L3 terminar, mostra
o que foi extraído em cada camada e o custo real. Teto: US$ 0,05 (o proxy corta). Leva alguns minutos, porque o L2 tem
atraso de fábrica de 90 s.

## Parar sem apagar nada (VPS)

```bash
cd /opt/lab02-tencentdb && docker compose stop
```

`docker compose down` também mantém os volumes. Apagar dados só com `docker volume rm` por nome, e só no fim do LAB.
