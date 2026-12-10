# AI Memory na VPS: instalação da configuração 1a

Quem roda os comandos é você. Os blocos marcados **(VPS)** rodam no servidor `chatbot`, os marcados
**(Windows)** rodam no PowerShell, na pasta do LAB02. Mande a saída de cada passo antes de seguir para o próximo.

O que vai subir: um contêiner `lab02-aimemory` (imagem oficial `akitaonrails/ai-memory:3.7.2`), em projeto Compose
próprio, com volume próprio, porta só em `127.0.0.1:49374` e limite de 1,5 CPU / 1,5 GB. Ele não usa LLM e não gasta API.

## 0. Conferir folga na VPS (VPS)

```bash
free -h
docker stats --no-stream --format 'table {{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}'
df -h /var/lib/docker
ss -ltnp | grep 49374 || echo "porta 49374 livre"
```

Preciso de ~2 GB de RAM livre (1,5 GB de limite + folga) e ~1,5 GB de disco (imagem + modelo de 470 MB).
Por quê: um sistema de produção divide a máquina; se faltar memória, o kernel mata processos, e pode ser um dele.

## 1. Criar a pasta (VPS)

```bash
sudo mkdir -p /opt/lab02-aimemory && sudo chown deploy:deploy /opt/lab02-aimemory
```

## 2. Enviar o compose (Windows)

```powershell
scp infra\ai-memory\compose.yml chatbot:/opt/lab02-aimemory/compose.yml
```

## 3. Criar o token (VPS)

```bash
cd /opt/lab02-aimemory
umask 077 && printf 'AI_MEMORY_AUTH_TOKEN=%s\n' "$(openssl rand -hex 32)" > .env && cat .env
```

Copie o valor e coloque no `.env` **local** do LAB02, numa linha `AI_MEMORY_AUTH_TOKEN=...`, junto com
`AI_MEMORY_URL=http://127.0.0.1:49374`. Por quê: o servidor recusa chamada sem esse token, e o harness precisa dele.
O token não vai para as notas nem para o git.

## 4. Subir (VPS)

```bash
cd /opt/lab02-aimemory
docker compose pull
docker compose up -d
docker compose ps
docker compose logs --tail=60
```

Na primeira subida o servidor baixa o modelo de embedding (~470 MB) **em segundo plano**, e a busca por vetor só liga
no **restart seguinte** (está em `docs/local-embeddings.md`). Acompanhe até o download terminar:

```bash
docker compose logs -f --tail=20      # Ctrl+C quando aparecer o modelo pronto/baixado
docker compose exec ai-memory ls -la /data/models/multilingual-e5-small/
```

Os três arquivos (`model.safetensors`, `tokenizer.json`, `config.json`) precisam estar lá. Aí:

```bash
docker compose restart
docker compose ps                      # esperar "healthy"
docker stats --no-stream lab02-aimemory
```

## 5. Abrir o túnel e testar do Windows (Windows)

Deixe esta janela aberta enquanto o harness roda:

```powershell
ssh -N -L 49374:127.0.0.1:49374 chatbot
```

Em outro terminal, na pasta do LAB02:

```powershell
.venv\Scripts\python scripts\ai_memory_smoke.py
```

O teste grava uma página numa área descartável, busca e lê de volta, e confere que outro `project` não vê nada.
Não chama a OpenAI.

## 6. Configuração 1b: ligar o LLM da consolidação

O `compose.1b.yml` é um complemento do `compose.yml`. Ele liga o provedor `openai` com o `gpt-6-luna` e a captura da
fala do agente, e desliga o que gastaria API em segundo plano (auto-improvement de hora em hora e perfil entre
projetos). A 1a continua reproduzível sem esse arquivo.

**Antes:** se possível, crie na OpenAI uma chave **dedicada**, num projeto com **limite de gasto** (ex.: US$ 1).
O servidor não tem teto próprio; o harness controla o gasto, e o limite do projeto é a rede de segurança.

Enviar (Windows):

```powershell
scp infra\ai-memory\compose.1b.yml chatbot:/opt/lab02-aimemory/compose.1b.yml
```

Pôr a chave no `.env` da VPS (o `read -s` não mostra nem grava a chave no histórico do shell):

```bash
cd /opt/lab02-aimemory
read -rs -p "OPENAI_API_KEY: " K && printf 'OPENAI_API_KEY=%s\n' "$K" >> .env && unset K && echo
chmod 600 .env && cut -d= -f1 .env      # deve listar AI_MEMORY_AUTH_TOKEN e OPENAI_API_KEY (sem valores)
```

Recriar só este contêiner com a 1b e testar o provedor (uma chamada curta, centavos):

```bash
docker compose -f compose.yml -f compose.1b.yml up -d
docker compose ps                                   # esperar "healthy"
docker compose logs --tail=40
docker compose exec ai-memory ai-memory llm-test --server
```

Teste de fumaça da 1b, do Windows, com o túnel aberto (gasta centavos):

```powershell
.venv\Scripts\python scripts\ai_memory_llm_smoke.py
```

Voltar para a 1a: `docker compose -f compose.yml up -d` (o `.env` pode ficar com a chave; sem provedor ela não é usada).

## Parar ou remover (VPS, só quando o LAB terminar)

```bash
cd /opt/lab02-aimemory
docker compose stop          # para, mantém os dados
docker compose down          # remove o contêiner, mantém o volume
# docker compose down -v     # SÓ aqui dentro, e só se quiser apagar a memória do LAB02
```

Nunca use `prune` nem reinicie o Docker inteiro: há produção na mesma máquina.
