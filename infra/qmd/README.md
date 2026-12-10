# LAB02 · Fase 3 · QMD na VPS

Imagem nossa (Node 22 + `@tobilu/qmd@2.9.0`) com um serviço fino (`qmd-api.mjs`) que grava as conversas como
arquivos, reindexa e busca sempre dentro da collection do cliente. Sem API externa: três modelos GGUF locais (~2 GB).

## 0. Recursos (antes de tudo)

```sh
nproc; free -h; df -h /opt
docker stats --no-stream --format "{{.Name}} {{.MemUsage}}"
```

Precisa de ~3 GB de RAM livre e ~4 GB de disco (imagem + modelos). Se faltar RAM, parar o TencentDB sem apagar dados:
`cd /opt/lab02-tencentdb && docker compose -f compose.yml -f compose.2b.yml down` (sem `-v`).

## 1. Copiar os arquivos (do Windows)

```powershell
ssh chatbot "mkdir -p /opt/lab02-qmd"
scp infra/qmd/Dockerfile infra/qmd/compose.yml infra/qmd/qmd-api.mjs chatbot:/opt/lab02-qmd/
```

## 2. Construir e subir

```sh
cd /opt/lab02-qmd && QMD_CPUS=2.0 docker compose up -d --build
docker logs lab02-qmd --tail 5          # "[qmd-api] ouvindo em :8181"
curl -s http://127.0.0.1:8181/health
```

`QMD_CPUS`: metade dos núcleos do `nproc` (a produção continua com o resto).

## 3. Baixar os modelos (passo separado, para medir)

```sh
docker exec lab02-qmd npx qmd pull
docker exec lab02-qmd du -sh /cache/qmd/models
```

## 4. Smoke (do Windows, com túnel)

```powershell
ssh -N -L 8181:127.0.0.1:8181 chatbot
```
Em outro terminal:
```powershell
$env:PYTHONIOENCODING="utf-8"; .venv\Scripts\python scripts\qmd_smoke.py
```

## Parar

`cd /opt/lab02-qmd && docker compose down` (sem `-v`: modelos e índices ficam nos volumes).
