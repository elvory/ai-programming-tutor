async (page, artifacts) => {
  const base = "http://127.0.0.1:8001";
  const headers = (await page.request.get(base + "/api/health")).headers();
  if (headers["x-ai-tutor-test-fixture"] !== "temporary-data;mock-deepseek")
    throw new Error("Only run recovery against the managed disposable fixture.");
  const checks = [];
  const ensure = (ok, message) => { if (!ok) throw new Error(message); checks.push(message); };
  const btn = (target, name) => target.getByRole("button", { name, exact: true });
  const edit = async (target, text) => {
    await target.locator(".monaco-editor").click({ position: { x: 95, y: 46 } });
    await target.keyboard.press("Control+A");
    await target.keyboard.insertText(text);
  };
  const start = async (target) => {
    const sync = target.waitForRequest((req) => req.url().endsWith("/api/workspace/sync"));
    await target.goto(base);
    await target.locator(".monaco-editor").waitFor();
    return (await sync).postDataJSON();
  };
  const read = () => page.evaluate(() => localStorage.getItem("ai-tutor:draft:v1:1"));
  const first = await start(page);
  ensure(first.problem_id === 1 && first.language === "python", "starts a clean exercise on Python");
  await page.evaluate(() => document.fonts.ready);
  await page.screenshot({ path: artifacts + "/workbench.png" });
  await edit(page, "# initial");
  await page.waitForFunction(() => localStorage.getItem("ai-tutor:draft:v1:1") === "# initial");
  const other = await page.context().newPage();
  other.setDefaultTimeout(12000);
  try {
    const second = await start(other);
    ensure(second.code === "# initial" && second.workspace_id !== first.workspace_id, "tabs share only saved drafts");
    await edit(page, "# newer main draft");
    await btn(other, "载入浏览器版本").waitFor();
    await edit(other, "# my other draft");
    ensure(await read() === "# newer main draft", "second tab cannot overwrite newer data");
    await other.getByLabel("编程语言", { exact: true }).selectOption("cpp");
    await other.locator('.monaco-editor[data-uri*="-cpp."]').waitFor();
    await edit(other, "// separate cpp");
    await other.getByLabel("编程语言", { exact: true }).selectOption("python");
    await btn(other, "载入浏览器版本").waitFor();
    const backup = other.waitForEvent("download");
    await btn(other, "备份草稿").click();
    await btn(other, "导出全部草稿").click();
    const downloaded = await backup;
    const stream = await downloaded.createReadStream();
    let text = "";
    stream.setEncoding("utf8");
    for await (const chunk of stream) text += chunk;
    const copy = JSON.parse(text);
    ensure(copy.drafts[1].python === "# my other draft" && copy.drafts[1].cpp === "// separate cpp",
      "export protects both unsaved Python and independently saved C++");
    await btn(other, "关闭设置").click();
    other.once("dialog", (dialog) => dialog.accept());
    await btn(other, "载入浏览器版本").click();
    await btn(other, "载入浏览器版本").waitFor({ state: "hidden" });
    ensure(await read() === "# newer main draft", "confirming load preserves the first tab");
    await edit(page, "# last main");
    await btn(other, "保留本页版本").waitFor();
    await edit(other, "# resolved");
    other.once("dialog", (dialog) => dialog.accept());
    await btn(other, "保留本页版本").click();
    await page.waitForFunction(() => localStorage.getItem("ai-tutor:draft:v1:1") === "# resolved");
    ensure(await read() === "# resolved", "explicit overwrite is reflected in the other tab");
    page.once("dialog", (dialog) => dialog.accept());
    await btn(page, "载入浏览器版本").click();
    await btn(page, "载入浏览器版本").waitFor({ state: "hidden" });
  } finally {
    await other.close();
  }
  await page.getByLabel("编辑模式", { exact: true }).selectOption("readonly");
  ensure(await btn(page, "重置代码").isDisabled() && await btn(page, "整理缩进").isDisabled(),
    "read-only mode blocks destructive controls");
  await page.getByLabel("编辑模式", { exact: true }).selectOption("edit");
  const history = await (await page.request.get(base + "/api/history")).json();
  ensure(!history.records.length && !history.activities.length, "editing does not fabricate a learning record");
  await page.getByLabel("本题思路草稿").fill("Private reminder, not a diagnosis input.");
  await btn(page, "折叠 AI 面板").click();
  await btn(page, "展开 AI 面板").click();
  ensure((await page.getByLabel("本题思路草稿").inputValue()).startsWith("Private reminder"),
    "a collapsed coach preserves the current private thought");
  await btn(page, "从模板单独复写").click();
  await page.locator('.monaco-editor[data-uri*="rewrite-"]').waitFor();
  ensure(await page.getByLabel("本题思路草稿").inputValue() === "", "practice cannot leak earlier solution notes");
  await edit(page, "# independent rehearsal");
  ensure(await read() === "# resolved", "rehearsal code cannot overwrite the saved answer");
  const exportCode = page.waitForEvent("download");
  await btn(page, "下载复写稿").click();
  const saved = await exportCode;
  ensure(saved.suggestedFilename() === "practice-1.py", "rehearsal export includes original language and ID");
  const body = await saved.createReadStream();
  let source = "";
  body.setEncoding("utf8");
  for await (const piece of body) source += piece;
  ensure(source === "# independent rehearsal", "downloaded data is only the new code");
  page.once("dialog", (dialog) => dialog.dismiss());
  await btn(page, "下一题").click();
  ensure(await btn(page, "返回原稿").isVisible(), "canceling a question change protects unsaved rehearsal");
  const startDiagnosis = page.waitForRequest((req) => req.url().endsWith("/api/diagnoses"));
  await page.locator(".check-local").first().click();
  const sent = (await startDiagnosis).postDataJSON();
  ensure(sent.mode === "rules" && sent.code === source && !JSON.stringify(sent).includes("Private reminder"),
    "local check receives only the rehearsal, not the original or private notes");
  await page.locator(".hint-card").first().waitFor();
  await btn(page, "复盘").click();
  await page.getByLabel("自评独立完成").check();
  await page.getByText(/这份草稿看过提示/).waitFor();
  await btn(page, "保存复盘").click();
  await page.getByText("复盘已保存", { exact: true }).waitFor();
  const profile = await (await page.request.get(base + "/api/learning")).json();
  ensure(profile.review_plan.length === 1 && profile.review_plan[0].interval === 1 &&
    profile.review_plan[0].conflict, "self-report with visible hints triggers a next-day review");
  page.once("dialog", (dialog) => dialog.accept());
  await btn(page, "返回原稿").click();
  await page.locator('.monaco-editor:not([data-uri*="rewrite-"])').waitFor();
  ensure(await read() === "# resolved" && !await page.locator(".hint-card").count(), "original returns with no stale hints");
  if (await btn(page, "关闭通知").isVisible()) await btn(page, "关闭通知").click();
  await btn(page, "学习路线").click();
  await btn(page, "复写第 1 题 · Python 3").waitFor();
  await page.locator(".recharts-polar-grid").first().waitFor();
  await page.screenshot({ path: artifacts + "/learning.png" });
  await btn(page, "复写第 1 题 · Python 3").click();
  await page.locator('.monaco-editor[data-uri*="rewrite-"]').waitFor();
  ensure(await read() === "# resolved", "the review plan offers a separate rehearsal");
  for (const width of [1024, 768, 390, 320]) {
    await page.setViewportSize({ width, height: 850 });
    await page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))));
    const fits = await page.evaluate(() => [document.documentElement, document.querySelector(".app-shell"),
      document.querySelector(".rewrite-banner")].every((el) => el.scrollWidth <= el.clientWidth + 1));
    ensure(fits, "page and rehearsal controls fit a " + width + "px viewport");
  }
  await page.screenshot({ path: artifacts + "/mobile-rewrite.png" });
  await page.setViewportSize({ width: 1440, height: 900 });
  await btn(page, "返回原稿").click();
  await btn(page, "学习记录").click();
  await btn(page, "打开第 1 题 · Python 3").first().click();
  await page.locator('.monaco-editor:not([data-uri*="rewrite-"])').waitFor();
  ensure(await read() === "# resolved", "history links back to the stored language draft");
  const summary = (await (await page.request.get(base + "/api/bootstrap")).json()).summary;
  ensure(summary.total_submissions === 0 && summary.completed_ids.length === 0,
    "a review and two rehearsals are neither submissions nor accepted solutions");
  await page.screenshot({ path: artifacts + "/recovered.png" });
  return { checks };
}
