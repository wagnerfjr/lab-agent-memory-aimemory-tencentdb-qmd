# LAB02 · QMD 2.9.0 + serviço fino (qmd-api.mjs). Não há imagem oficial do QMD.
# Ferramentas de compilação ficam na imagem caso better-sqlite3 / node-llama-cpp não achem binário pronto.
FROM node:22-bookworm-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends python3 make g++ ca-certificates \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
RUN npm init -y >/dev/null \
 && npm install --omit=dev --no-audit --no-fund @tobilu/qmd@2.9.0 \
 && npm cache clean --force
COPY qmd-api.mjs /app/qmd-api.mjs

# Modelos GGUF vão para /cache/qmd/models (volume); dados e índices para /data (volume).
ENV XDG_CACHE_HOME=/cache QMD_DATA_DIR=/data QMD_FORCE_CPU=1 NODE_ENV=production
EXPOSE 8181
CMD ["node", "/app/qmd-api.mjs"]
