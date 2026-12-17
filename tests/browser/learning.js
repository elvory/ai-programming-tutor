async (page, artifacts = "work/playwright") => {
  const base = "http://127.0.0.1:8000";
  const health = await page.request.get(base + "/api/health");
  if (health.headers()["x-ai-tutor-test-fixture"] !== "temporary-data;mock-deepseek"
      || !(await health.json()).execution_available) throw Error("Need a disposable Docker fixture");
  const checks = [], screenshots = [], posts = [];
  const ensure = (condition, title) => { if (!condition) throw Error(title); checks.push(title); };
  const button = (name) => page.getByRole("button", { name, exact: true });
  const get = async (name) => (await page.request.get(base + "/api/" + name)).json();
  const snap = async (name) => {
    await page.screenshot({ path: artifacts + "/" + name + ".png", animations: "disabled" });
    screenshots.push(name + ".png");
  };
  const focus = async (locator) => locator.evaluate(node => document.activeElement === node);
  const waitEditor = () => page.locator(".monaco-editor").waitFor();
  const viewport = async (width, height) => {
    await page.setViewportSize({width, height});
    await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
    const overflow = await page.evaluate(() => [...document.querySelectorAll(
      ".app-header,.workspace-toolbar,.editor-toolbar,.app-shell,.panel-tabs,.app-statusbar,.mobile-panel-nav"
    )].filter(n => n.clientWidth && n.scrollWidth > n.clientWidth + 2).map(n => n.className));
    ensure(!overflow.length, width + "px visible controls fit: " + overflow.join(","));
  };
  page.on("request", r => { if (r.method() === "POST") posts.push(new URL(r.url()).pathname); });
  await page.goto(base);
  await waitEditor();
  await page.waitForFunction(() => !document.querySelector('button[aria-label="运行本地测试"]')?.disabled);
  await viewport(1440, 900);
  await snap("workbench");
  ensure((await get("bootstrap?compact=true")).simulated_provider, "fixture discloses simulated provider");
  ensure(!posts.includes("/api/diagnoses"), "no automatic diagnosis");
  const sourceSize = await page.evaluate(() => performance.getEntriesByType("resource")
    .filter(r => r.name.includes("/assets/") && r.name.endsWith(".js"))
    .map(r => [r.name.split("/").pop(), r.decodedBodySize]));
  ensure(!sourceSize.some(([name]) => name.includes("ProgressPage")), "dashboard bundle lazy at startup");
  await button("打开工作台设置").click();
  ensure(await focus(button("关闭设置")), "settings takes focus");
  await page.keyboard.press("Shift+Tab");
  ensure(await page.evaluate(() => document.activeElement.closest('[role="dialog"]') !== null), "backwards tab stays in dialog");
  await page.keyboard.press("Tab");
  ensure(await focus(button("关闭设置")), "forward tab wraps");
  await page.keyboard.press("Escape");
  ensure(await focus(button("打开工作台设置")), "focus restored after closing settings");
  await button("题库").click();
  ensure(await focus(page.getByLabel("搜索题目")), "search takes focus");
  await page.keyboard.press("Escape");
  ensure(await focus(button("题库")), "drawer focus restored");
  await page.locator(".monaco-editor").click({position:{x:110,y:50}});
  await page.keyboard.press("Control+a");
  const start = posts.length;
  const synced = page.waitForResponse(r => r.url().endsWith("/api/workspace/sync")
    && r.request().postDataJSON().code.endsWith("123456"));
  await page.keyboard.type("# quick edits 123456", { delay: 20 });
  await page.waitForFunction(() => localStorage.getItem("ai-tutor:draft:v1:1")?.endsWith("123456"));
  ensure((await synced).ok(), "the final revision is acknowledged by the API");
  await page.waitForLoadState("networkidle");
  const syncs = posts.slice(start).filter(p => p.endsWith("/sync")).length;
  ensure(syncs === 1, "20 quick keystrokes yield a single network sync, observed " + syncs);
  await button("下一题").click();
  await page.getByRole("heading", {name:"217. 存在重复元素", exact:true}).waitFor();
  const write = async (source) => {
    await page.locator(".monaco-editor").click({position:{x:110,y:50}});
    await page.keyboard.press("Control+a");
    await page.evaluate(text => {
      const data = new DataTransfer();
      data.setData("text/plain", text);
      document.activeElement.dispatchEvent(new ClipboardEvent("paste", { clipboardData:data, bubbles:true, cancelable:true }));
    }, source);
    await page.waitForFunction(text => localStorage.getItem("ai-tutor:draft:v1:217")?.replace(/\r\n/g,"\n") === text, source);
  };
  const run = async () => {
    const response = page.waitForResponse(res => res.url().endsWith("/api/execution/run"));
    await page.keyboard.press("Control+Shift+Enter");
    const value = await (await response).json();
    await page.locator(".execution-result").waitFor();
    ensure(value.cleanup_confirmed && value.judge.scope === "local_tests" && value.judge.total === 4
      && value.execution_id, "real four-case local run returned an evidence handle");
    return value;
  };
  const divider = page.getByRole("separator", { name: "调整测试面板高度" });
  await divider.focus();
  for (let i = 0; i < 7; i++) await page.keyboard.press("ArrowUp");
  const incorrect = "class Solution:\n    def containsDuplicate(self, nums):\n        # 只比较相邻元素，够不够？\n        for i in range(1, len(nums)):\n            if nums[i] == nums[i - 1]:\n                return True\n        return False\n";
  await write(incorrect);
  const fail = await run();
  ensure(fail.judge.passed === 3 && !fail.judge.all_passed, "local suite distinguishes distant duplicates");
  ensure((await page.locator(".execution-case-heading").innerText()).includes("相距较远"), "first divergence selected");
  await page.locator(".case-picker button").first().click();
  ensure((await page.locator(".execution-case-heading").innerText()).includes("单元素"), "individual case inspection");
  await page.locator(".case-picker button").last().click();
  const privateNote = "只在这里暂存的预测";
  await page.getByLabel("本题思路草稿").fill(privateNote);
  const outbound = page.waitForRequest(req => req.url().endsWith("/api/diagnoses"));
  await button("本地检查").click();
  const diagnosis = (await outbound).postDataJSON();
  ensure(diagnosis.mode === "rules" && diagnosis.execution_id === fail.execution_id
    && !JSON.stringify(diagnosis).includes(privateNote), "local tutor gets only the selected run and source");
  await page.locator(".hint-card").first().waitFor();
  ensure((await page.locator(".diagnosis-summary").innerText()).includes("3/4"), "observed count displayed");
  ensure(await page.locator(".hint-card").count() === 1, "offline diagnosis starts at one hint");
  await page.getByRole("button", { name:/查看下一条/ }).click();
  await page.waitForFunction(() => document.querySelectorAll(".hint-card").length === 2);
  await viewport(1440, 980);
  await snap("judging");
  await button("记录提交").click();
  await page.getByText(/已记录一次本地提交/).waitFor();
  const follow = page.waitForRequest(req => req.url().endsWith("/api/diagnoses"));
  await page.getByLabel("继续追问").fill("哪一种输入可以验证我的猜测？");
  await button("发送追问").click();
  const asked = (await follow).postDataJSON();
  ensure(asked.question && asked.mode === "deepseek" && asked.execution_id === fail.execution_id, "explicit follow-up keeps evidence");
  await page.waitForFunction(() => document.querySelectorAll(".hint-card").length === 1);
  await write("class Solution:\n    def containsDuplicate(self, nums):\n        return len(set(nums)) != len(nums)\n");
  ensure(!await page.locator(".hint-card,.run-link,.execution-result").count(), "edit invalidates old guidance and receipt");
  const success = await run();
  ensure(success.judge.all_passed && !success.judge.official_accepted, "pass has local scope only");
  if (await button("关闭通知").isVisible()) await button("关闭通知").click();
  await button("记录提交").click();
  await page.getByText(/已记录一次本地提交/).waitFor();
  await button("复盘").click();
  await page.getByLabel("自评独立完成").check();
  await button("保存复盘").click();
  await page.getByText("复盘已保存", {exact:true}).waitFor();
  const profile = await get("learning");
  ensure(profile.sessions === 1 && profile.review_count === 1 && profile.independent_reports === 1, "review has distinct provenance");
  ensure(profile.hint_levels["2"] === 1 && profile.hint_levels["1"] === 1, "maximum hint per diagnosis");
  ensure(profile.review_plan[0].interval === 3 && profile.local_outcomes[0].recovered, "different days and outcomes remain distinguishable");
  const stats = (await get("bootstrap")).summary;
  ensure(stats.completed_ids.length === 0 && stats.total_submissions === 2, "reviews and tests never mark completion");
  const history = await get("history");
  ensure(history.activities.length === 3 && history.records.length === 2, "history has only intended events");
  ensure(!JSON.stringify(history).includes(fail.execution_id) && !JSON.stringify(history).includes(privateNote), "no receipt or private notes in history");
  await button("下一题").click();
  await button("切换浅色主题").click();
  await page.reload();
  await waitEditor();
  ensure(await page.evaluate(() => document.documentElement.dataset.theme === "light"
    && document.querySelector(".monaco-editor").classList.contains("vs")), "light theme persists in Monaco and app");
  await page.waitForFunction(() => !document.querySelector('button[aria-label="运行本地测试"]')?.disabled);
  await snap("light");
  await button("学习路线").click();
  await page.locator(".review-list button").first().waitFor();
  await page.locator(".recharts-polar-grid").first().waitFor();
  ensure(await page.locator(".transfer-card").isVisible(), "transfer recommendation visible");
  await viewport(1440, 1030);
  await snap("learning");
  await page.locator(".review-list button").first().click();
  await waitEditor();
  ensure(await page.getByRole("combobox",{name:"编程语言"}).inputValue() === "python", "review opens recorded language");
  await button("学习记录").click();
  await page.getByRole("button",{name:/本地学习活动/}).click();
  await page.getByLabel("筛选学习记录").fill("复盘");
  await page.locator(".history-table-wrap td").first().waitFor();
  ensure(await page.locator("tbody tr").count() === 1, "history search isolates review");
  await button("工作台").click();
  await waitEditor();
  await button("切换深色主题").click();
  for (const width of [1280, 1024, 768, 390, 320]) {
    await viewport(width, width === 390 ? 844 : 800);
    if (width === 390) {
      await snap("mobile-code");
      await button("AI 辅导").click();
      ensure(await button("本地检查").isVisible(), "mobile offline coaching accessible");
      await snap("mobile");
      await button("代码").click();
    }
  }
  return { checks, syncs, sourceSize, screenshots };
}
