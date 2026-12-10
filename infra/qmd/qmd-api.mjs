// LAB02 · serviço fino sobre o SDK do QMD (@tobilu/qmd 2.9.0).
//
// Por que existe: o QMD não tem API de escrita (a memória são arquivos .md reindexados) e o isolamento dele falha
// aberto (sem collection, busca em todas). Este serviço grava a conversa em arquivo, reindexa e busca SEMPRE dentro da
// collection do cliente, recusando pedido sem cliente.
//
// Endpoints (JSON, só em 127.0.0.1 pelo Compose):
//   GET  /health
//   POST /reset  {run}                          -> nova pasta e novo índice para a rodada
//   POST /write  {run, tenant, sid, markdown}   -> grava <DATA>/<run>/docs/<tenant>/<sid>.md
//   POST /index  {run}                          -> 1 collection por cliente, update() + embed(); devolve tempos
//   POST /search {run, tenant, mode, query, k}  -> mode "factory" (expansão + híbrida + rerank) ou "vec" (só vetor)
//   POST /counts {run, tenant}                  -> documentos indexados do cliente

import http from "node:http";
import { mkdirSync, writeFileSync, readdirSync, existsSync } from "node:fs";
import { join } from "node:path";
import { createStore } from "@tobilu/qmd";

const PORT = Number(process.env.QMD_API_PORT || 8181);
const DATA = process.env.QMD_DATA_DIR || "/data";
const SAFE = /^[a-z0-9][a-z0-9_-]{0,80}$/;

const stores = new Map(); // run -> store aberto

function safe(name, field) {
  const v = String(name ?? "").trim().toLowerCase();
  if (!SAFE.test(v)) throw httpError(400, `campo inválido: ${field}`);
  return v;
}
function httpError(status, message) { const e = new Error(message); e.status = status; return e; }
const runDir = (run) => join(DATA, run);
const collectionOf = (tenant) => `c-${tenant}`;

async function openStore(run) {
  if (stores.has(run)) return stores.get(run);
  const dbPath = join(runDir(run), "index.sqlite");
  if (!existsSync(dbPath)) throw httpError(404, `rodada sem índice: ${run} (chame /index)`);
  const store = await createStore({ dbPath });
  stores.set(run, store);
  return store;
}

async function closeStore(run) {
  const s = stores.get(run);
  if (s) { stores.delete(run); await s.close(); }
}

const handlers = {
  async reset({ run }) {
    run = safe(run, "run");
    await closeStore(run);
    mkdirSync(join(runDir(run), "docs"), { recursive: true });
    return { run };
  },

  async write({ run, tenant, sid, markdown }) {
    run = safe(run, "run"); tenant = safe(tenant, "tenant"); sid = safe(sid, "sid");
    if (typeof markdown !== "string" || !markdown.trim()) throw httpError(400, "markdown vazio");
    const dir = join(runDir(run), "docs", tenant);
    mkdirSync(dir, { recursive: true });
    writeFileSync(join(dir, `${sid}.md`), markdown, "utf8");
    return { written: `${tenant}/${sid}.md`, chars: markdown.length };
  },

  async index({ run }) {
    run = safe(run, "run");
    await closeStore(run);
    const docs = join(runDir(run), "docs");
    const tenants = readdirSync(docs, { withFileTypes: true }).filter((d) => d.isDirectory()).map((d) => d.name);
    const collections = Object.fromEntries(
      tenants.map((t) => [collectionOf(t), { path: join(docs, t), pattern: "**/*.md" }]));
    const store = await createStore({ dbPath: join(runDir(run), "index.sqlite"), config: { collections } });
    stores.set(run, store);
    const t0 = Date.now();
    const up = await store.update();
    const t1 = Date.now();
    const em = await store.embed();
    const t2 = Date.now();
    // Fecha o store (descarrega o modelo de embedding). Sem isso, a 1ª busca de fábrica carrega expansão + rerank
    // por cima do embedding e o processo passa de 3 GB (OOM no contêiner, achado 115). A busca reabre só o índice.
    await closeStore(run);
    return { tenants: tenants.length, update: up, embed: em, update_s: (t1 - t0) / 1000, embed_s: (t2 - t1) / 1000 };
  },

  async search({ run, tenant, mode = "factory", query, k = 8, searches }) {
    run = safe(run, "run"); tenant = safe(tenant, "tenant"); // sem cliente válido: 400 (falha fechada)
    const q = String(query ?? "").replace(/[\r\n]+/g, " ").trim();
    if (!q) throw httpError(400, "query vazia");
    const store = await openStore(run);
    const collection = collectionOf(tenant);
    const t0 = Date.now();
    let results;
    if (mode === "factory") {
      results = await store.search({ query: q, collections: [collection], limit: k });
    } else if (mode === "vec") {
      results = await store.search({ queries: [{ type: "vec", query: q }], collections: [collection], limit: k, rerank: false });
    } else if (mode === "typed") {
      // 3b: consultas já escritas pelo LLM do agente (como no MCP do QMD); sem expansão local, com rerank local.
      if (!Array.isArray(searches) || !searches.length) throw httpError(400, "searches vazio");
      const queries = searches
        .filter((s) => ["lex", "vec", "hyde"].includes(s?.type) && String(s.query ?? "").trim())
        .map((s) => ({ type: s.type, query: String(s.query).replace(/[\r\n]+/g, " ").trim() }));
      results = await store.search({ queries, collections: [collection], limit: k });
    } else {
      throw httpError(400, `mode desconhecido: ${mode}`);
    }
    const prefix = `qmd://${collection}/`;
    const leaked = results.filter((r) => !String(r.file).startsWith(prefix));
    if (leaked.length) throw httpError(500, `resultado fora da collection ${collection}: ${leaked.map((r) => r.file).join(", ")}`);
    return {
      took_s: (Date.now() - t0) / 1000,
      items: results.map((r) => ({ file: r.file, title: r.title, score: r.score, body: r.body })),
    };
  },

  async counts({ run, tenant }) {
    run = safe(run, "run"); tenant = safe(tenant, "tenant");
    const store = await openStore(run);
    const list = await store.listCollections();
    const c = list.find((x) => x.name === collectionOf(tenant));
    return { docs: c ? c.doc_count : 0 };
  },
};

http.createServer(async (req, res) => {
  const send = (status, obj) => { res.writeHead(status, { "Content-Type": "application/json" }); res.end(JSON.stringify(obj)); };
  try {
    if (req.method === "GET" && req.url === "/health") return send(200, { status: "ok", runs_open: stores.size });
    const name = (req.url || "").replace(/^\//, "");
    if (req.method !== "POST" || !handlers[name]) return send(404, { error: "não encontrado" });
    let raw = "";
    for await (const chunk of req) raw += chunk;
    const out = await handlers[name](raw ? JSON.parse(raw) : {});
    send(200, out);
  } catch (e) {
    console.error(`[qmd-api] ${req.url}: ${e.stack || e}`);
    send(e.status || 500, { error: String(e.message || e) });
  }
}).listen(PORT, "0.0.0.0", () => console.log(`[qmd-api] ouvindo em :${PORT}, dados em ${DATA}`));
