async (page, artifacts) => {
  const base = "http://127.0.0.1:8001";
  const check = await page.request.get(base + "/api/health");
  if (check.headers()["x-ai-tutor-test-fixture"] !== "temporary-data;mock-deepseek")
    throw new Error("Run UI verification only against a temporary local fixture.");
  const checks = [], viewports = {}, contrast = {};
  const ensure = (ok, title) => { if (!ok) throw new Error(title); checks.push(title); };
  const button = name => page.getByRole("button", { name, exact: true });
  const settle = async () => {
    await page.evaluate(async () => {
      await document.fonts.ready;
      await new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)));
    });
  };
  const viewport = async (width, height) => {
    await page.setViewportSize({ width, height });
    await settle();
  };
  const screenshot = async (name) => {
    await settle();
    viewports[name] = await page.evaluate(() => {
      const metrics = {};
      for (const cls of ["app-header","workspace-toolbar","problem-panel","code-panel",
        "monaco-container","editor-toolbar","test-panel","assistant-panel","assistant-content",
        "coach-actions","next-hint-button","mobile-panel-nav"]) {
        const el = document.querySelector("." + cls);
        if (!el) continue;
        const rect = el.getBoundingClientRect();
        metrics[cls] = [rect.x,rect.y,rect.width,rect.height,el.scrollWidth-el.clientWidth].map(Math.round);
      }
      return metrics;
    });
    await page.screenshot({ path: artifacts + "/" + name + ".png", animations: "disabled" });
  };
  await viewport(1920,1080);
  await page.goto(base);
  await page.locator(".monaco-editor .view-lines").first().waitFor();
  ensure(await page.locator(".problem-panel").isVisible() && await page.locator(".assistant-panel").isVisible(),
    "desktop opens all three workspaces");
  await screenshot("desktop-dark");
  await viewport(1366,768);
  await screenshot("laptop-dark");
  await button("切换浅色主题").click();
  await page.locator(".monaco-editor.vs").waitFor();
  await screenshot("laptop-light");

  const focused = async (control) => control.evaluate(el =>
    document.activeElement === el && el.matches(":focus-visible") && getComputedStyle(el).outlineStyle !== "none");
  const checkContrast = async theme => {
    await settle();
    await page.evaluate(() => Promise.allSettled(document.getAnimations()
      .filter(animation => animation instanceof CSSTransition).map(animation => animation.finished)));
    const ratios = await page.evaluate(() => {
      const rgb = value => (value.match(/\d+(\.\d+)?/g) || []).map(Number);
      const luminance = color => {
        const [r,g,b] = color.slice(0,3).map(v => v / 255)
          .map(v => v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
        return r * 0.2126 + g * 0.7152 + b * 0.0722;
      };
      const result = {};
      for (const rule of [".main-nav .active", ".toolbar-problem-title", ".diagnose-button", ".start-guidance",
        ".check-local", ".coach-fine", ".start-rewrite", ".editor-status > span", ".local-run", ".ai-tabs .active"]) {
        const node = document.querySelector(rule);
        const color = rgb(getComputedStyle(node).color);
        let background = [], target = node;
        while (target) {
          background = rgb(getComputedStyle(target).backgroundColor);
          if (background.length === 3 || background[3] === 1) break;
          target = target.parentElement;
        }
        const [a,b] = [luminance(color), luminance(background)].sort((x,y) => x-y);
        result[rule] = Number(((b + .05)/(a + .05)).toFixed(2));
      }
      return result;
    });
    contrast[theme] = ratios;
    ensure(Object.values(ratios).every(value => value >= 4.5),
      theme + " measured text controls reach 4.5:1: " + JSON.stringify(ratios));
  };
  await checkContrast("light");
  const before = viewports["laptop-light"];
  const editor = () => page.locator(".monaco-container").boundingBox();
  const tutorActions = before["coach-actions"], coachV = before["assistant-content"];
  ensure(tutorActions[1] + tutorActions[3] <= coachV[1] + coachV[3],
    "both offline and remote help actions fit the first laptop viewport");
  await button("收起测试面板").focus();
  await page.keyboard.press("Enter");
  await button("展开测试面板").waitFor();
  ensure((await editor()).height > before["monaco-container"][3] + 80 &&
    await page.locator("#test-details").isHidden() && await focused(button("展开测试面板")),
    "keyboard collapsing tests frees >80px and keeps its focus ring");
  await screenshot("focused-editor");
  await button("测试用例").click();
  ensure(await page.locator("#test-details").isVisible() &&
    Math.abs((await editor()).height - before["monaco-container"][3]) < 2,
    "a test tab restores the exact editing height");
  await button("收起测试面板").click();
  await button("恢复默认布局").click();
  await button("收起测试面板").waitFor();
  ensure(await page.locator("#test-details").isVisible(), "default layout restores the case panel");
  await button("关闭通知").click();


  for (const side of ["题目", " AI "]) {
    const collapse = "折叠" + side + "面板", expand = "展开" + side + "面板";
    await button(collapse).focus();
    await page.keyboard.press("Enter");
    await settle();
    ensure(await focused(button(expand)), side + " collapse transfers keyboard focus");
    await page.keyboard.press("Enter");
    await settle();
    ensure(await focused(button(collapse)), side + " restore keeps keyboard focus");
  }

  await button("题库").focus();
  await page.keyboard.press("Enter");
  await page.getByLabel("搜索题目").waitFor();
  ensure(await page.getByLabel("搜索题目").evaluate(el => el === document.activeElement),
    "keyboard opens the library at its search field");
  await screenshot("library");
  await page.keyboard.press("Escape");
  await page.locator('[aria-label="题库选择"]').waitFor({state:"hidden"});
  ensure(await button("题库").evaluate(el => el === document.activeElement), "closing the drawer restores keyboard focus");
  await button("切换深色主题").click();
  await checkContrast("dark");
  await button("AI 诊断").click();
  await page.locator(".hint-card").first().waitFor();
  await screenshot("hint-one");
  for (const level of [2, 3]) {
    await page.getByRole("button", { name: /查看下一条提示/ }).click();
    await page.waitForFunction(n => document.querySelectorAll(".hint-card").length === n,level);
    ensure(await page.locator(".hint-card").count() === level, "only " + level + " hints have been shown");
  }
  ensure(await page.locator('.hint-card[aria-current="step"]').evaluate(el => {
    const area = el.closest(".assistant-content").getBoundingClientRect(), card = el.getBoundingClientRect();
    return card.top >= area.top - 1 && card.bottom <= area.bottom + 1;
  }), "newly revealed hint stays visible without manual scrolling");
  ensure(await page.locator(".hint-progress .reached").count() === 3, "all three existing clues are represented");
  await screenshot("hint-three");
  await viewport(1920,1080);
  await screenshot("desktop-hints");
  await button("复盘").click();
  await page.getByLabel("借助提示完成").check();
  await screenshot("review");
  await button("AI 提示").click();
  for (const [width,height] of [[1024,768],[768,900],[390,844],[320,800]]) {
    await viewport(width,height);
    if (width < 768) await button("代码").click();
    await screenshot("code-" + width);
    ensure(await page.locator(".code-panel").isVisible(), "code accessible at " + width);

    const metrics = viewports["code-" + width];
    ensure(Object.values(metrics).every(coords => coords[4] <= 1)
      && await page.evaluate(() => [document.documentElement, document.querySelector(".app-shell"),
        document.querySelector(".code-heading"), document.querySelector(".test-panel .panel-tabs")]
        .every(el => el.scrollWidth <= el.clientWidth + 1)), "no page or toolbar overflow at " + width);
    if (width === 768) {
      await button("展开 AI 面板").focus();
      await page.keyboard.press("Enter");
      await page.locator(".assistant-panel").waitFor();
      await screenshot("tablet-coach");
      const visible = viewports["tablet-coach"];
      const code = visible["code-panel"], side = visible["assistant-panel"];
      ensure(code[0] + code[2] <= side[0] && code[2] >= 375, "tablet swaps sides without covering the code");
      await page.keyboard.press("Escape");
      await page.locator(".problem-panel").waitFor();
      ensure(await page.locator(".assistant-panel").isHidden(), "Escape restores the reading side on tablet");
    }
    if (width < 768) {
      await button("切为只读").click();
      ensure(await button("整理缩进").isDisabled() && await button("重置代码").isDisabled(),
        "read-only can be controlled even at " + width);
      await button("恢复编辑").click();
      ensure(await button("重置代码").isEnabled(), "editing can be restored at " + width);
      await button("编辑器全屏").click();
      await button("退出编辑器全屏").waitFor();
      ensure(await page.locator(".app-header").isHidden() && await page.locator(".mobile-panel-nav").isHidden()
        && (await editor()).width >= width - 3, "mobile focus mode clears navigation at " + width);
      await button("退出编辑器全屏").click();
      await button("题目").waitFor();

      await button("题目").click();
      await screenshot("problem-" + width);
      await button("AI 辅导").click();
      await screenshot("coach-" + width);
    }
  }
  await viewport(1440,900);
  await button("编辑器全屏").click();
  await screenshot("fullscreen");
  await page.keyboard.press("Escape");
  await button("编辑器全屏").waitFor();
  ensure(await page.locator(".problem-panel").isVisible(), "Escape restores the workspace after fullscreen");

  // Verify the capabilities in the real editor, not the React adapter mock.
  const replaceCode = async text => {
    await page.locator(".monaco-editor").click({position:{x:100,y:40}});
    await page.keyboard.press("Control+A");
    await page.evaluate(value => {
      const data = new DataTransfer();
      data.setData("text/plain", value);
      document.activeElement.dispatchEvent(new ClipboardEvent("paste", { clipboardData: data, bubbles: true, cancelable: true }));
    }, text);
    await settle();
  };
  const readPython = () => page.evaluate(() => localStorage.getItem("ai-tutor:draft:v1:1")?.replace(/\r\n/g,"\n"));
  const supports = async (selector) => {
    try { await page.locator(selector).first().waitFor({timeout:1800}); return true; } catch { return false; }
  };
  await page.locator(".monaco-editor").click({position:{x:120,y:24}});
  await page.keyboard.press("Control+m");
  await settle();
  await page.keyboard.press("Tab");
  await settle();
  const leftEditor = await page.locator(".tab-behavior").evaluate(el => el === document.activeElement && el.getAttribute("aria-pressed") === "true");
  await page.locator(".monaco-editor").click({position:{x:120,y:24}});
  await page.keyboard.press("Control+m");


  await replaceCode("# QA_TIMEOUT\npass\n");
  await button("AI 诊断").click();
  await page.getByRole("alert").filter({hasText:"超时"}).waitFor();
  await screenshot("timeout");
  ensure(!await page.locator(".hint-card").count() && await readPython() === "# QA_TIMEOUT\npass\n",
    "timeout is explicit and leaves a usable draft without stale clues");
  await replaceCode("# QA_SLOW\npass\n");
  await button("AI 诊断").click();
  await page.locator(".analysis-loading").waitFor();
  await screenshot("busy");
  ensure(await button("分析中…").isDisabled(), "loading prevents another diagnosis");
  await replaceCode("pass");
  await button("本地检查").click();
  await page.locator(".hint-card").first().waitFor();
  ensure((await page.locator(".diagnosis-status").innerText()).includes("本地规则"), "offline help recovers after a slow remote call");

  await replaceCode("enumer");
  await page.keyboard.press("Control+Space");
  const suggestions = await supports(".suggest-widget.visible .monaco-list-row");
  if (suggestions) await page.keyboard.press("Enter");
  await settle();
  const inserted = (await readPython()) === "enumerate(items)";
  await page.keyboard.press("Escape");
  await replaceCode("pass");
  await page.keyboard.press("Control+/");
  await settle();
  const commented = (await readPython())?.startsWith("#");
  await page.keyboard.press("Control+f");
  const find = await supports(".find-widget.visible");
  await page.keyboard.press("Escape");
  await page.getByLabel("编程语言", {exact:true}).selectOption("java");
  await page.locator('.monaco-editor[data-uri*="-java."] .view-lines').waitFor();
  await replaceCode("class Solution {\nvoid run() {\nreturn;\n}\n}");
  await button("整理缩进").click();
  await settle();
  const indent = await page.evaluate(() => Object.entries(localStorage)
    .some(([key,value]) => key.includes("draft") && value.replace(/\r\n/g,"\n").includes("\n    void run() {\n        return;")));
  const tools = {suggestions, inserted, commented, find, leftEditor, indent};
  ensure(Object.values(tools).every(Boolean), "real Monaco features: " + JSON.stringify(tools));

  // A missing local editor chunk must not take the entire exercise down.
  const fallback = await page.context().newPage();
  const pageErrors = [];
  fallback.on("pageerror", error => pageErrors.push(error.name));
  let missing = false;
  try {
    await fallback.route(base + "/assets/editor-*.js", route => {
      missing = true;
      return route.abort("failed");
    });
    await fallback.goto(base, { waitUntil: "domcontentloaded" });
    const editor = fallback.getByLabel("Java 纯文本编辑器", {exact:true});
    await editor.waitFor({timeout:6000});
    ensure(missing && !pageErrors.length && (await editor.inputValue()).includes("void run()"),
      "missing editor asset leaves the browser draft readable and UI responsive");
    await editor.fill("class MyOwnDraft {}");
    await fallback.getByLabel("编程语言", {exact:true}).selectOption("python");
    await fallback.getByLabel("Python 3 纯文本编辑器", {exact:true}).waitFor();
    await fallback.getByLabel("编程语言", {exact:true}).selectOption("java");
    ensure(await editor.inputValue() === "class MyOwnDraft {}" &&
      await fallback.getByRole("button", {name:"整理缩进",exact:true}).isDisabled(),
      "plain editor supports language changes without losing the new draft");
  } finally {
    await fallback.close();
  }

  return { checks, viewports, contrast };
}
