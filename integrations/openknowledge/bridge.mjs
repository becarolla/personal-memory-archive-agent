import { spawn, spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import { existsSync, mkdirSync, readFileSync, realpathSync, renameSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { setTimeout as delay } from "node:timers/promises";
import { Client } from "@modelcontextprotocol/sdk/client/index.js";
import { StdioClientTransport } from "@modelcontextprotocol/sdk/client/stdio.js";
import { parse as parseYaml } from "yaml";

const req = JSON.parse(readFileSync(0, "utf8"));
const { vault, profile } = req;
const cli = fileURLToPath(new URL("./node_modules/@inkeep/open-knowledge/dist/cli.mjs", import.meta.url));
const env = { ...process.env, DO_NOT_TRACK: "1" };
if (process.platform === "win32") {
  Object.assign(env, { USERPROFILE: profile, APPDATA: path.join(profile, "Roaming"), LOCALAPPDATA: path.join(profile, "Local") });
}
const options = { cwd: vault, env, windowsHide: true };
const hash = (v) => createHash("sha256").update(v).digest("hex");
function run(args) {
  const proc = spawnSync(process.execPath, [cli, ...args], { ...options, encoding: "utf8", timeout: 30000 });
  if (proc.status !== 0) throw new Error((proc.stderr || proc.stdout || proc.error?.message || "OpenKnowledge 启动失败").slice(-900));
  return proc.stdout;
}
function activePort() {
  const { server } = JSON.parse(run(["status", "--json"]));
  return server?.alive ? server.port : null;
}
async function ensureServer() {
  let port = activePort();
  if (port) return port;
  const proc = spawn(process.execPath, [cli, "start", "--bind", "127.0.0.1", "--no-open-browser", "--mode", "browser"], {
    ...options, detached: true, stdio: "ignore"
  });
  proc.unref();
  for (let i = 0; i < 25; i++) {
    await delay(400);
    port = activePort();
    if (port) return port;
  }
  throw new Error("OpenKnowledge 本机服务启动超时");
}
function readPage(docPath) {
  const filename = path.join(vault, docPath + ".md");
  if (!existsSync(filename)) return null;
  const actual = realpathSync(filename);
  if (path.relative(realpathSync(vault), actual).startsWith("..")) throw new Error("页面路径越出知识库");
  const raw = readFileSync(actual, "utf8").replaceAll("\r\n", "\n");
  const match = /^---\n([\s\S]*?)\n---(?:\n|$)/.exec(raw);
  const meta = match ? parseYaml(match[1]) : {};
  return { bytes: hash(raw), marker: meta?.archive_projection, owner: meta?.archive_owner, raw };
}
async function main() {
  if (req.mode === "init") {
    if (!existsSync(cli)) throw new Error("请先在 integrations/openknowledge 安装已锁定的依赖");
    mkdirSync(profile, {recursive:true});
    if (!existsSync(path.join(vault, ".git"))) {
      const git = spawnSync("git", ["init", "--quiet", "."], options);
      if (git.status !== 0) throw new Error("无法初始化独立的本地 Wiki 仓库");
    }
    run(["init", "--no-mcp", "--no-skills", "--local-only", "--scope", "project", "--json"]);
    return { configured: true };
  }
  const port = await ensureServer();
  const url = "http://127.0.0.1:" + port;
  if (req.mode === "open") return { url, vault };
  const transport = new StdioClientTransport({command:process.execPath,args:[cli,"mcp","--port",String(port)],...options,stderr:"ignore"});
  const client = new Client({name:"personal-archive",version:"1"});
  try {
    await client.connect(transport);
    async function call(name, args) {
      const response = await client.callTool({name, arguments:{...args,cwd:vault}});
      if (response.isError) throw new Error((response.content?.[0]?.text || "MCP 操作失败").slice(0,600));
      return response.structuredContent ?? {text:response.content?.[0]?.text};
    }
    if (req.mode === "tool") return await call(req.tool,req.args);
    const receipt = req.receipt;
    const cache = existsSync(receipt) ? JSON.parse(readFileSync(receipt,"utf8")) : {pages:{}};
    function persist() {
      const tmp = receipt + ".tmp";
      writeFileSync(tmp, JSON.stringify(cache), {mode:0o600});
      renameSync(tmp, receipt);
    }
    let written = 0;
    const suggestions = [];
    for (const doc of req.documents) {
      const previous = cache.pages[doc.path];
      const existing = readPage(doc.path);
      if (existing && !previous && (existing.owner !== req.owner || existing.marker !== doc.signature))
        throw new Error("已有其他来源的同名页面：" + doc.path);
      const ownInterruptedWrite = existing?.marker === doc.signature && previous?.signature !== doc.signature;
      const edited = existing && previous && existing.bytes !== previous.bytes && !ownInterruptedWrite;
      if ((edited || existing?.marker !== doc.signature) && cache.snapshot) {
        delete cache.snapshot;
        persist();
      }
      if (edited) {
        const note = "notes/revisions/" + req.project + "/" + existing.bytes;
        if (!readPage(note)) {
          await call("write", {document:{path:note,content:"# 保留的手工编辑\n\n原页面 [[" + doc.path + "]]\n\n" + existing.raw,
            frontmatter:{doc_kind:"revision_suggestion",project_id:req.project,effective:false,invalid_reason:"pending_review"}},
            summary:"保留手工编辑，供复核后重新送审"});
        }
        suggestions.push(note);
      }
      if (edited || existing?.marker !== doc.signature) {
        await call("write",{document:{path:doc.path,content:doc.body,position:"replace",
          frontmatter:{...doc.meta,archive_owner:req.owner,archive_projection:doc.signature}},
          summary:"同步项目记录：" + req.project});
        written++;
      }
      let current = readPage(doc.path);
      const saved = () => current?.marker === doc.signature && (!edited || current?.bytes !== existing.bytes);
      for (let i=0; !saved() && i<30; i++) {
        await delay(100); current = readPage(doc.path);
      }
      if (!saved()) throw new Error("未取得文档落盘回执：" + doc.path);
      cache.pages[doc.path] = {signature:doc.signature,bytes:current.bytes};
      persist();
    }
    if (cache.snapshot !== req.snapshot || written) {
      const checked = await call("checkpoint", {summary:"项目文档同步 " + req.project});
      cache.checkpoint = checked.text;
    }
    cache.snapshot = req.snapshot;
    persist();
    return {status:"synced",written,pages:req.documents.length,vault,url,checkpoint:cache.checkpoint,suggestions};
  } finally {await client.close();}
}
try { console.log(JSON.stringify(await main())); }
catch (err) { console.error(err.message); process.exitCode=1; }
