// onso-hub-mcp: a thin MCP server that lets Muse start hub-impl runs
// on this PC without the polling watcher.
//
// Tools (deliberately minimal, no generic shell or file access):
//   ping           - liveness check
//   run_hub_task   - git pull, then start `opencode run --agent hub-impl`
//                    for one file under tasks/ and return a run_id
//   get_run_status - status, exit code, HEAD movement and log tail of a run
//   get_worktree_status - read-only view of the working tree: clean flag,
//                    changed-file entries, branch, HEAD and ahead/behind
//
// Success mirrors the watcher's rule: the child must exit 0, leave the
// working tree clean, and show a result (HEAD moved, or the task file
// marked DONE at HEAD). Exit 0 alone is reported as failed_no_result.
//
// Access control: bind to the machine's Tailscale address only, and set
// HUB_MCP_ALLOWED_IPS to the caller's tailnet address. Tailnet addresses
// are assigned by Tailscale per approved device and cannot be spoofed by
// another device, so the allowlist ties access to that one device.
//
// Configuration is through environment variables only:
//   HUB_MCP_ALLOWED_IPS comma-separated caller tailnet IPs (unset = no check)
//   HUB_MCP_HOST        default 127.0.0.1 (set the Tailscale IP to serve the tailnet)
//   HUB_MCP_PORT        default 8769
//   HUB_MCP_REPO_DIR    default: D:\nama-jinriki-prep
//   HUB_MCP_OPENCODE    default "opencode" (path to the opencode executable)
//   HUB_MCP_MODEL       default commandcode/deepseek/deepseek-v4.1-flash
//   HUB_MCP_LOG_DIR     default ~/.onso-hub-mcp/logs
//   HUB_MCP_RUN_TIMEOUT_MIN  default 60 (a run is killed past this)

import express from "express";
import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { StreamableHTTPServerTransport } from "@modelcontextprotocol/sdk/server/streamableHttp.js";
import { z } from "zod";
import { spawn } from "node:child_process";
import { createWriteStream, existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { homedir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { randomUUID } from "node:crypto";

const SERVER_NAME = "onso-hub-mcp";
const SERVER_VERSION = "0.2.0";

const ALLOWED_IPS = (process.env.HUB_MCP_ALLOWED_IPS ?? "")
  .split(",")
  .map((s) => s.trim())
  .filter((s) => s.length > 0);
const HOST = process.env.HUB_MCP_HOST ?? "127.0.0.1";
const PORT = Number(process.env.HUB_MCP_PORT ?? "8769");
const REPO_DIR = resolve(process.env.HUB_MCP_REPO_DIR ?? "D:\\nama-jinriki-prep");
const OPENCODE_BIN = process.env.HUB_MCP_OPENCODE ?? "opencode";
const MODEL = process.env.HUB_MCP_MODEL ?? "commandcode/deepseek/deepseek-v4.1-flash";
const LOG_DIR = resolve(process.env.HUB_MCP_LOG_DIR ?? join(homedir(), ".onso-hub-mcp", "logs"));
const RUN_TIMEOUT_MIN = Number(process.env.HUB_MCP_RUN_TIMEOUT_MIN ?? "60");
mkdirSync(LOG_DIR, { recursive: true });

const TASK_PATH_RE = /^tasks\/[A-Za-z0-9][A-Za-z0-9._-]*\.md$/;

// ---------------------------------------------------------------- runs ----

const runs = new Map();
let activeRunId = null;

function statusFile(runId) {
  return join(LOG_DIR, `${runId}.json`);
}

function saveRun(run) {
  writeFileSync(statusFile(run.runId), JSON.stringify(run, null, 2), "utf8");
}

function loadRun(runId) {
  if (runs.has(runId)) return runs.get(runId);
  const file = statusFile(runId);
  if (!existsSync(file)) return null;
  try {
    const run = JSON.parse(readFileSync(file, "utf8"));
    runs.set(runId, run);
    return run;
  } catch {
    return null;
  }
}

function logTail(run, lines = 40) {
  const file = join(LOG_DIR, `${run.runId}.log`);
  if (!existsSync(file)) return "";
  const text = readFileSync(file, "utf8");
  return text.split(/\r?\n/).slice(-lines).join("\n");
}

function runCapture(cmd, args, cwd) {
  return new Promise((resolvePromise) => {
    const child = spawn(cmd, args, { cwd, shell: false });
    let out = "";
    let err = "";
    child.stdout.on("data", (d) => { out += d; });
    child.stderr.on("data", (d) => { err += d; });
    child.on("error", (e) => resolvePromise({ code: -1, out, err: `${err}${e.message}` }));
    child.on("close", (code) => resolvePromise({ code: code ?? -1, out, err }));
  });
}

async function gitHead() {
  const r = await runCapture("git", ["rev-parse", "HEAD"], REPO_DIR);
  return r.code === 0 ? r.out.trim() : null;
}

async function gitTreeDirty() {
  const r = await runCapture("git", ["status", "--porcelain"], REPO_DIR);
  return r.code !== 0 || r.out.trim().length > 0;
}

const WORKTREE_ENTRY_LIMIT = 200;
const WORKTREE_NOTE = "ahead/behind reflect the last fetch; this tool never fetches or pulls";

// Read-only status of the repository this server runs against. It only runs
// fixed git reads inside REPO_DIR; callers cannot pass a command, argument or
// path. Never returns file contents (porcelain lines are status codes plus
// paths).
async function getWorktreeStatus() {
  const status = await runCapture("git", ["status", "--porcelain=v1"], REPO_DIR);
  if (status.code !== 0) {
    return { error: `git status failed: ${(status.err || status.out).trim().split(/\r?\n/).slice(-3).join(" ")}` };
  }
  const lines = status.out.split(/\r?\n/).filter((line) => line.length > 0);
  const entriesTotal = lines.length;
  const entriesTruncated = entriesTotal > WORKTREE_ENTRY_LIMIT;
  const entries = entriesTruncated ? lines.slice(0, WORKTREE_ENTRY_LIMIT) : lines;

  const branchResult = await runCapture("git", ["branch", "--show-current"], REPO_DIR);
  const branchText = branchResult.code === 0 ? branchResult.out.trim() : "";
  const head = await gitHead();

  let ahead = null;
  let behind = null;
  const revList = await runCapture("git", ["rev-list", "--left-right", "--count", "HEAD...@{upstream}"], REPO_DIR);
  if (revList.code === 0) {
    const parts = revList.out.trim().split(/\s+/);
    if (parts.length >= 2) {
      const aheadValue = Number(parts[0]);
      const behindValue = Number(parts[1]);
      if (Number.isFinite(aheadValue) && Number.isFinite(behindValue)) {
        ahead = aheadValue;
        behind = behindValue;
      }
    }
  }

  return {
    ok: true,
    server: SERVER_NAME,
    version: SERVER_VERSION,
    clean: entriesTotal === 0,
    entries,
    entries_total: entriesTotal,
    entries_truncated: entriesTruncated,
    branch: branchText.length > 0 ? branchText : null,
    head,
    ahead,
    behind,
    note: WORKTREE_NOTE,
  };
}

async function taskMarkedDoneAtHead(task) {
  const r = await runCapture("git", ["show", `HEAD:${task}`], REPO_DIR);
  return r.code === 0 && /\bDONE\b/.test(r.out);
}

async function startRun(task) {
  if (activeRunId) {
    const active = loadRun(activeRunId);
    if (active && active.status === "running") {
      return { error: `busy: run ${activeRunId} is still running (${active.task})` };
    }
    activeRunId = null;
  }
  if (await gitTreeDirty()) {
    return { error: "working tree is not clean; refusing to run" };
  }
  const pull = await runCapture("git", ["pull", "--ff-only"], REPO_DIR);
  if (pull.code !== 0) {
    return { error: `git pull --ff-only failed: ${(pull.err || pull.out).trim().split(/\r?\n/).slice(-3).join(" ")}` };
  }
  if (!existsSync(join(REPO_DIR, task))) {
    return { error: `task file not found after pull: ${task}` };
  }
  const headBefore = await gitHead();
  const runId = randomUUID();
  const run = {
    runId,
    task,
    status: "running",
    startedAt: new Date().toISOString(),
    finishedAt: null,
    exitCode: null,
    headBefore,
    headAfter: null,
  };
  runs.set(runId, run);
  saveRun(run);
  activeRunId = runId;

  const logStream = createWriteStream(join(LOG_DIR, `${runId}.log`), { flags: "a" });
  logStream.write(`# run ${runId} task ${task} model ${MODEL}\n`);
  // stdin must be "ignore": with a piped stdin, `opencode run` waits for
  // EOF on stdin before doing anything, and the run would hang forever.
  // --standalone --auto are load-bearing: they are what the watcher passed.
  // Without them the CLI attaches to the desktop app's context, where the
  // hub-impl permission list (git add/commit/push allowlist) is not applied
  // and every shell command comes back denied.
  const child = spawn(
    OPENCODE_BIN,
    ["run", "--agent", "hub-impl", "--standalone", "--auto", "--model", MODEL, `@hub-impl ${task} をやって`],
    { cwd: REPO_DIR, shell: false, stdio: ["ignore", "pipe", "pipe"] },
  );
  child.stdout.pipe(logStream, { end: false });
  child.stderr.pipe(logStream, { end: false });
  const timer = setTimeout(() => {
    logStream.write(`\n# timeout after ${RUN_TIMEOUT_MIN} min; killing the run\n`);
    run.note = `timeout after ${RUN_TIMEOUT_MIN} min`;
    child.kill();
  }, RUN_TIMEOUT_MIN * 60 * 1000);
  timer.unref();
  child.on("close", () => clearTimeout(timer));
  child.on("error", (e) => {
    logStream.write(`\n# spawn error: ${e.message}\n`);
    void finishRun(run, -1);
  });
  child.on("close", (code) => {
    void finishRun(run, code ?? -1);
  });
  return { run };
}

async function finishRun(run, exitCode) {
  if (run.status !== "running") return;
  run.exitCode = exitCode;
  run.finishedAt = new Date().toISOString();
  run.headAfter = await gitHead();
  const dirty = await gitTreeDirty();
  const headMoved = run.headBefore !== null && run.headAfter !== null && run.headAfter !== run.headBefore;
  const taskDone = !headMoved && exitCode === 0 ? await taskMarkedDoneAtHead(run.task) : false;
  if (exitCode !== 0) {
    run.status = "failed";
  } else if (dirty) {
    run.status = "failed";
    run.note = "working tree left dirty";
  } else if (headMoved || taskDone) {
    run.status = "succeeded";
  } else {
    run.status = "failed_no_result";
  }
  saveRun(run);
  if (activeRunId === run.runId) activeRunId = null;
}

// -------------------------------------------------------------- server ----

function textResult(obj, isError = false) {
  return { content: [{ type: "text", text: JSON.stringify(obj, null, 2) }], isError };
}

function createServer() {
  const server = new McpServer({ name: SERVER_NAME, version: SERVER_VERSION });

  server.registerTool(
    "ping",
    { description: "Liveness check. Returns server name, version, current time and repo dir.", inputSchema: {} },
    async () => textResult({ ok: true, server: SERVER_NAME, version: SERVER_VERSION, time: new Date().toISOString(), repoDir: REPO_DIR }),
  );

  server.registerTool(
    "run_hub_task",
    {
      description: "Start one hub-impl run for a task file under tasks/ (for example tasks/20261113-example.md). Runs git pull --ff-only first, refuses when the working tree is dirty or another run is active, and returns a run_id immediately.",
      inputSchema: { task: z.string().describe("Repository-relative task path, e.g. tasks/20261113-example.md") },
    },
    async ({ task }) => {
      if (!TASK_PATH_RE.test(task)) {
        return textResult({ error: `invalid task path: ${task}` }, true);
      }
      const { run, error } = await startRun(task);
      if (error) return textResult({ error }, true);
      return textResult({ run_id: run.runId, task: run.task, status: run.status, started_at: run.startedAt });
    },
  );

  server.registerTool(
    "get_run_status",
    {
      description: "Get the status of a run started by run_hub_task: status (running/succeeded/failed/failed_no_result), exit code, HEAD before/after and the tail of its log.",
      inputSchema: { run_id: z.string().describe("The run_id returned by run_hub_task") },
    },
    async ({ run_id }) => {
      const run = loadRun(run_id);
      if (!run) return textResult({ error: `unknown run_id: ${run_id}` }, true);
      return textResult({
        run_id: run.runId,
        task: run.task,
        status: run.status,
        started_at: run.startedAt,
        finished_at: run.finishedAt,
        exit_code: run.exitCode,
        head_before: run.headBefore,
        head_after: run.headAfter,
        note: run.note ?? null,
        log_tail: run.status === "running" ? logTail(run, 10) : logTail(run, 40),
      });
    },
  );

  server.registerTool(
    "get_worktree_status",
    {
      description: "Read-only status of this server's own repository working tree: whether it is clean, the changed-file entries (porcelain status codes and paths), the current branch, HEAD and ahead/behind versus the upstream as of the last fetch. Takes no arguments and never fetches or pulls.",
      inputSchema: {},
    },
    async () => {
      const status = await getWorktreeStatus();
      if (status.error) return textResult({ error: status.error }, true);
      return textResult(status);
    },
  );

  return server;
}

const app = express();
app.use(express.json());

function callerAllowed(req) {
  if (ALLOWED_IPS.length === 0) return true;
  const remote = (req.socket.remoteAddress ?? "").replace(/^::ffff:/, "");
  return ALLOWED_IPS.includes(remote);
}

app.all("/mcp", async (req, res) => {
  if (!callerAllowed(req)) {
    res.status(403).json({ error: "caller not in HUB_MCP_ALLOWED_IPS" });
    return;
  }
  if (req.method !== "POST") {
    res.status(405).json({ error: "method not allowed in stateless mode" });
    return;
  }
  const server = createServer();
  const transport = new StreamableHTTPServerTransport({ sessionIdGenerator: undefined });
  res.on("close", () => {
    void transport.close();
    void server.close();
  });
  await server.connect(transport);
  await transport.handleRequest(req, res, req.body);
});

app.listen(PORT, HOST, () => {
  console.log(`${SERVER_NAME} ${SERVER_VERSION} listening on http://${HOST}:${PORT}/mcp`);
  console.log(`repo: ${REPO_DIR}`);
  console.log(`logs: ${LOG_DIR}`);
  console.log(ALLOWED_IPS.length > 0 ? `allowed callers: ${ALLOWED_IPS.join(", ")}` : "WARNING: HUB_MCP_ALLOWED_IPS is not set; any caller on the bound interface is accepted");
});
