#!/usr/bin/env node
// Run after building frontend/dist. Only the explicit Docker suites execute code.
"use strict";

const fs = require("node:fs");
const path = require("node:path");
const { spawn } = require("node:child_process");
const { createInterface } = require("node:readline");
const { Script } = require("node:vm");
const root = path.resolve(__dirname, "../..");
process.chdir(root);

const mode = process.argv[2] || "--smoke";
if (process.argv.length > 3 || !["--smoke", "--docker", "--docker-only", "--learning", "--launcher", "--design"].includes(mode)) {
  console.error("Usage: node tests/browser/run.cjs [--smoke|--docker|--docker-only|--learning|--launcher|--design]");
  process.exit(2);
}
if (!fs.existsSync("frontend/dist/index.html")) {
  console.error("Build the workbench first: npm --prefix frontend run build");
  process.exit(2);
}

// The browser and the fixture get no application credentials or inherited model settings.
const env = {};
for (const name of ["PATH", "HOME", "USERPROFILE", "TMP", "TEMP", "TMPDIR", "SYSTEMROOT",
  "WINDIR", "SYSTEMDRIVE", "LOCALAPPDATA", "APPDATA", "PATHEXT", "COMSPEC", "PROGRAMFILES",
  "PROGRAMDATA", "CONDA_PREFIX", "XDG_RUNTIME_DIR", "LANG", "LC_ALL"]) {
  if (process.env[name] !== undefined) env[name] = process.env[name];
}
const { chromium } = require(require.resolve("playwright", { paths: [path.join(root, "frontend")] }));
const channel = process.env.PLAYWRIGHT_CHANNEL || (process.platform === "win32" ? "msedge" : "chromium");
const launch = { headless: true, env, ...(channel === "chromium" ? {} : { channel }) };
fs.mkdirSync("work/playwright", { recursive: true });
const artifacts = fs.mkdtempSync("work/playwright/run-");
const report = { mode, channel, status: "running", checks: 0, scenarios: {} };
const save = () => fs.writeFileSync(path.join(artifacts, "report.json"), JSON.stringify(report, null, 2) + "\n");

async function withFixture(port, docker, run) {
  const origin = "http://127.0.0.1:" + port;
  // The optional launcher suite goes through the real PowerShell entry point,
  // with exactly the same disposable profile and fake transport as the CI path.
  const launcher = mode === "--launcher";
  const command = launcher ? "powershell.exe" : (process.env.PYTHON || "python");
  const args = launcher
    ? ["-NoLogo", "-NonInteractive", "-NoProfile", "-File", "scripts/start_workbench.ps1",
        "-Demo", "-ManagedDemo", "-Port", String(port)]
    : ["-B", "-u", "tests/browser_server.py", "--managed", "--port", String(port)];
  const child = spawn(command, args, {
      cwd: root, windowsHide: true, stdio: ["pipe", "pipe", "inherit"],
      env: { ...env, PYTHONUTF8: "1", PYTHON_DOTENV_DISABLED: "1", AI_TUTOR_EXECUTION_ENABLED: docker ? "1" : "0" },
    });
  const closed = new Promise(resolve => child.once("close", resolve));
  const lines = createInterface({ input: child.stdout });
  let timeout;
  try {
    const profile = await new Promise((resolve, reject) => {
      child.once("error", reject);
      closed.then(() => reject(new Error("No fixture ready. Check Python, dependencies and port " + port)));
      timeout = setTimeout(() => reject(new Error("Fixture startup timed out on " + port)), 30000);
      lines.on("line", line => {
        if (line.startsWith("READY ")) {
          try { resolve(JSON.parse(line.slice(6))); } catch (error) { reject(error); }
        }
      });
    });
    clearTimeout(timeout);
    const health = await fetch(origin + "/api/health", { redirect: "error", signal: AbortSignal.timeout(15000) });
    if (!health.ok || health.headers.get("x-ai-tutor-test-fixture") !== "temporary-data;mock-deepseek") {
      throw new Error("Refusing to use an unverified fixture");
    }
    if ((await health.json()).execution_available !== docker) {
      throw new Error("Unexpected execution readiness. Docker mode needs a ready local engine and existing Python image.");
    }
    await run(origin, profile);
  } finally {
    clearTimeout(timeout);
    // EOF gracefully stops only the server created here, even if the parent was interrupted.
    child.stdin.end();
    const code = await closed;
    lines.close();
    if (code !== 0) throw new Error("Fixture failed. Check PYTHON, local dependencies and free port " + port);
  }
}

async function scenarios(origin, profile, names) {
  // Reopen the same disposable profile in a completely new browser process.
  const context = await chromium.launchPersistentContext(profile, { ...launch,
    viewport: { width: 1440, height: 900 }, serviceWorkers: "block" });
  try {
    const page = context.pages()[0] || await context.newPage();
    page.setDefaultTimeout(25000);
    const errors = [];
    page.on("pageerror", error => errors.push(error.name));
    await context.route("**/*", route => {
      if (new URL(route.request().url()).origin === origin) return route.continue();
      errors.push("unexpected external request");
      return route.abort();
    });
    for (const name of names) {
      console.log("Running " + name);
      // Only these fixed, trusted test files use the Playwright CLI function format.
      // Never evaluate code obtained from an editor, fixture response or command line.
      const filename = path.join(__dirname, name + ".js");
      const source = fs.readFileSync(filename, "utf8");
      const test = new Script("(" + source + ")", { filename }).runInThisContext();
      const result = await test(page, artifacts).catch(async error => {
        await page.screenshot({ path: path.join(artifacts, name + "-failed.png") }).catch(() => {});
        throw error;
      });
      if (!Array.isArray(result?.checks) || !result.checks.length) throw new Error(name + " returned no checks");
      if (errors.length) throw new Error(name + " browser errors: " + errors.join(", "));
      report.scenarios[name] = result;
      report.checks += result.checks.length;
      save();
      console.log(name + ": " + result.checks.length + " checks passed");
    }
  } finally {
    await context.close();
  }
}

async function main() {
  console.log("Temporary data and simulated DeepSeek. Results: " + artifacts);
  if (mode === "--smoke" || mode === "--docker") {
    await withFixture(8000, false, (origin, profile) =>
      scenarios(origin, profile, ["core", "boundaries", "migration"]));
    await withFixture(8011, false, async (origin, profile) => {
      await scenarios(origin, profile, ["multilingual"]);
      await scenarios(origin, profile, ["reopen_multilingual"]);
    });
  }
  if (mode === "--docker" || mode === "--docker-only") {
    await withFixture(8000, true, (origin, profile) => scenarios(origin, profile, ["execution"]));
  }
  if (mode === "--smoke" || mode === "--launcher") {
    await withFixture(8001, false, (origin, profile) => scenarios(origin, profile, ["recovery"]));
  }
  if (mode === "--design") {
    await withFixture(8001, false, (origin, profile) => scenarios(origin, profile, ["design"]));
  }
  if (mode !== "--smoke" && mode !== "--launcher" && mode !== "--design") {
    await withFixture(8000, true, (origin, profile) => scenarios(origin, profile, ["learning"]));
  }
  report.status = "passed";
  console.log("Total: " + report.checks + " checks passed");
}

main().catch(error => {
  report.status = "failed";
  console.error(error);
  process.exitCode = 1;
}).finally(save);
