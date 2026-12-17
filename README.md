# AI Programming Tutor

一个面向算法入门者的本地三栏编程工作台。先预测代码会怎样运行，再对照实测结果排错。完成练习后，用自己的话解释思路，记录复盘并安排下一次练习。

**32 道题 · 8 个阶段 · 4 种编辑语言**。Python 每题有 1 个公开示例和 4 个独立本地测试。可以完全离线使用题库、编辑器、Python 本地检查、复盘和学习记录。执行代码需要本机 Docker，外部模型单独配置。

[快速开始](#快速开始) · [练习流程](#练习流程) · [系统架构](docs/architecture.md) · [本轮更新与验收](docs/workbench-upgrade.md)

**编辑时**：测试面板右侧箭头可收起用例区，运行会自动展开结果。全屏隐藏工作台导航，按 Esc 恢复。在编辑器内可用 Ctrl+空格调出本地补全、Ctrl+/ 切换注释、Ctrl+F 查找、Ctrl+M 切换 Tab 键的缩进与移焦行为。编辑器资源加载失败或 10 秒内没有载入时，页面允许继续用纯文本编辑、切语言与备份，当前页面不会突然切回 Monaco。

## 快速开始

推荐 Python 3.10、Node.js 24、npm 11。用 Windows PowerShell 进入**包含本版本的项目根目录**。以下安装步骤适用于新副本，已有可用环境时可直接指定解释器。运行 `npm ci` 会重建目标目录的 `node_modules`。

```powershell
python -m venv work/.venv
$python = (Resolve-Path .\work\.venv\Scripts\python.exe).Path
& $python -m pip install -r requirements-workbench.txt
npm.cmd --prefix frontend ci --ignore-scripts --no-audit --no-fund
npm.cmd --prefix frontend run build
.\scripts\start_workbench.ps1
```

在浏览器打开 [本地工作台](http://127.0.0.1:8000)，用 Ctrl+C 结束服务。启动脚本优先使用项目下的 `work/.venv`、`.venv`，也支持已激活的环境或 `-Python` 显式传入解释器路径。脚本不安装依赖，不更改系统执行策略。可以先运行 `.\scripts\start_workbench.ps1 -Check`，只检测 Python 和前端构建，不启动服务、不请求模型。若 PATH 上只有过旧的 Conda 基础环境，Windows 会尝试识别该 Conda 安装下唯一的工作台候选环境；存在多个候选时，请激活目标环境或明确传入 `-Python`。

| 使用情形 | 操作 |
| --- | --- |
| 无密钥练习 | 选择 Python，点击「本地检查」。规则只分析有限模式，未发现问题时仍需自行验证。 |
| 模拟 AI 课堂 | 从根目录运行 `.\scripts\start_workbench.ps1 -Demo -Port 8001`，打开 [临时演示](http://127.0.0.1:8001)。诊断请求走模拟响应，记录使用临时文件。建议使用新的浏览器配置文件，防止浏览器草稿跨次演示保留。 |
| 指定环境 | `.\scripts\start_workbench.ps1 -Python $python -Port 8000`。其他系统可在激活的环境中执行 `python -B -m uvicorn backend.app:app --host 127.0.0.1 --port 8000 --workers 1 --no-proxy-headers`。 |
| 前端开发 | 后端保留在 8000，另开终端执行 `npm.cmd --prefix frontend run dev`，打开 [Vite 页面](http://127.0.0.1:5173)。页面通过代理访问同源 API。 |
| 旧版 Streamlit | 在单独的环境中安装 `requirements.txt`，执行 `python -m streamlit run app.py --server.address 127.0.0.1`。旧页可导出会话草稿，新工作台设置可导入。 |

### 可选的 Python 运行

使用已有的 Docker Desktop、`desktop-linux` 上下文、Linux Engine 内置 seccomp 配置和本机可信 `python:3.12-slim` 镜像。先结束上一实例，在启动服务的终端检查并显式开启。

```powershell
docker --context desktop-linux info --format '{{.OSType}} {{json .SecurityOptions}}'
docker --context desktop-linux image inspect python:3.12-slim --format '{{.Id}}'
$env:AI_TUTOR_EXECUTION_ENABLED = '1'
.\scripts\start_workbench.ps1
```

镜像缺失时保持执行关闭。服务不自动拉镜像，不会在宿主机运行学生代码。停止服务后设置 `$env:AI_TUTOR_EXECUTION_ENABLED = '0'` 并重启即可关闭执行。运行页面使用上面的回环地址和 8000 或 5173 端口。**仅用于可信的个人本机环境，不开放公网。** [执行边界与剩余风险](docs/workbench-upgrade.md#运行边界)

### 可选的外部诊断

仅在准备好发送练习代码并承担可能产生的调用费用时启用。根目录没有 `.env` 时可从 [空白示例](.env.example) 创建，已有文件保留原样。

```powershell
if (-not (Test-Path -LiteralPath .env)) { Copy-Item -LiteralPath .env.example -Destination .env }
```

在本机私下填写 `DEEPSEEK_API_KEY` 后重启。服务端当前允许的 `DEEPSEEK_MODEL` 为默认的 `deepseek-flash` 和 `deepseek-v4-pro`。不要把密钥放进代码草稿、追问、前端变量、截图或提交。点击 AI 诊断会发送题目信息、语言和当前代码。若勾选关联运行，还会发送有限的运行摘要。主动追问会发送问题，并可带上同一份草稿上轮的分类、知识点与提示等级。原始控制台输出和思路暂存区不随请求发送。

## 练习流程

1. 从题库按题号、难度或标签选择题目。按题号和语言独立保存草稿，支持 Python 3、Java、C、C++。切换主题和调整三栏后，偏好保存在本浏览器。
2. 先写下预测。以 **#217 存在重复元素** 为例，试着解释只有一个元素和两个相同元素时，返回值应该怎样变化。
3. 启用 Docker 后，在编辑区按 Ctrl+Enter 运行示例，按 Ctrl+Shift+Enter 运行本地测试。先看失败输入、预期和实际结果，再回到代码排查。Java、C、C++ 目前支持编辑和外部静态诊断，未提供编译执行。
4. 按需选择「本地检查」或「获取 AI 提示」。一次诊断从第 1 级开始，后续提示逐级展开，第 3 级才显示详细分析。展开不重复调用模型。追问会开始新一轮。编辑、切换语言或换题会使旧结果失效。
5. 修正并重跑。需要保留证据时点击「记录提交」。在「复盘」中说明边界和复杂度后保存自评。打开「学习路线」查看复习日期、关联题目和学习证据。
6. **从头复写**：在题目面板选「从模板单独复写」，或在复习计划中选「单独复写」。新编辑器只展示该语言的模板，不会覆盖原稿。复写稿不参与自动保存和草稿 JSON 备份；离开前点「下载复写稿」保存源文件，再点「返回原稿」。记录复盘、提交或请求诊断仍需主动操作。
7. **回到练习**：在学习记录中点击题名，回到对应语言的当前草稿。不会还原历史代码，也不猜测旧记录缺失的语言。思路草稿按题号和语言暂存于本页，折叠面板不会丢失，刷新或关闭后清空，不提交到模型。

| 看到的结果 | 能说明什么 |
| --- | --- |
| 公开示例通过 | 返回值符合题库展示的 1 个示例。 |
| 本地测试通过 | 这组 4 个本地用例通过。本地用例可查阅，无法证明满足所有输入或复杂度要求。 |
| 本地提交 | 你主动记录了一次练习，可附当前运行摘要。仅这类记录点亮 365 天绿墙。 |
| 自评独立完成 | 复盘时的自我判断。看过当前提示或关联运行未通过时，次日再练。 |
| 用户自报通过 | 你自行确认在 LeetCode 上通过。六维雷达只展示题库完成度，跨语言按题号去重。 |
| 官方判定 | 必须以提交到 LeetCode 后的实际结果为准。工作台未与官方同步。 |

## 数据与备份

- 草稿和偏好位于当前浏览器的站点存储。端口、主机名和浏览器配置文件不同，草稿各自独立。清除站点数据前从「工作台设置」导出草稿，妥善保存其中的代码。导入不覆盖已有草稿。导入中断时会尝试撤回本次刚写入、内容未变的条目；不要在多个页面同时导入。
- 两个页面编辑同一题、同一语言时，检测到浏览器版本变化会暂停本页自动保存。用「备份草稿」先保存本页内容，再选择「载入浏览器版本」或「保留本页版本」。浏览器的读写不是跨标签原子事务，近乎同时提交时仍可能发生竞争；重要代码请另存。
- 浏览器对诊断、隔离执行、其他请求分别设置 45 / 120 / 15 秒等待上限。超时不代表后端没有处理；不会自动重发诊断。记录操作若未确认，请先查看学习记录再手动重试。
- 本地诊断和学习活动分别位于 `data/records.json` 和 `data/activities.json`。停止正在使用它们的进程后，备份两个文件及浏览器导出文件。启动时不会自动迁移原数据。相邻的 `.lock` 文件用于写入协调。
- 如果提示文件损坏，先保留原文件，检查路径、权限和 JSON 列表格式。可以使用进程环境变量 `AI_TUTOR_RECORDS_PATH` 和 `AI_TUTOR_ACTIVITIES_PATH` 分别指向**不同的**备份副本验证恢复。备份副本应位于受控目录，禁止提交到 Git。

## 测试与验收

在项目根目录使用完整依赖。默认测试逻辑使用临时数据、模拟上游和离线规则。需要网络的软件包安装是独立步骤。

```powershell
$python = (Resolve-Path .\work\.venv\Scripts\python.exe).Path
& $python -m pip install -r requirements.txt
& $python -m pip check
& $python -B -m unittest discover -s tests -v
& $python -B -m evaluation
& $python -B scripts/benchmark_local.py --compact
npm.cmd --prefix frontend run typecheck
npm.cmd --prefix frontend test
npm.cmd --prefix frontend run build
$env:PYTHON = $python
node tests/browser/run.cjs --smoke
# 桌面 / 平板 / 手机、主题对比度、键盘、真实编辑器命令、资源缺失降级
node tests/browser/run.cjs --design
# Windows 可选：用正式 PowerShell 入口启动一次全临时、无真实模型的演示验收
node tests/browser/run.cjs --launcher
```

浏览器回归要求 8000、8011 端口空闲。Windows 默认使用已安装的 Edge，其他系统使用 Playwright Chromium。测试包不包含浏览器二进制。每次生成独立的 `work/playwright/run-*/report.json` 和截图。需要真实 Docker 时，确认前述引擎和镜像就绪，再选择以下检查。

```powershell
$env:AI_TUTOR_DOCKER_INTEGRATION = '1'
& $python -B -m unittest discover -s tests -p 'test_docker*.py' -v
$env:AI_TUTOR_DOCKER_INTEGRATION = '0'
& $python -B -m evaluation --mode docker-rules
node tests/browser/run.cjs --docker
```

`--docker` 包含浏览器冒烟、执行和完整学习流程，`--docker-only` 仅运行后两项，`--learning` 单独运行学习流程。真实模型评估需要独立的费用授权，本轮未调用。[CI 配置](.github/workflows/ci.yml) 将常规测试与上述可选路径分开。

| 现象 | 先检查 |
| --- | --- |
| 首页未加载 | 先构建 `frontend/dist/index.html`，再从项目根目录启动。 |
| 运行按钮不可用 | 查看 [健康检查](http://127.0.0.1:8000/api/health) 中的 `execution_available` 和 `execution.reason`，核对 Python 语言、开关、回环端口、Docker 和镜像。 |
| 运行凭据过期 | 重新运行当前草稿，或取消勾选关联运行摘要。 |
| AI 报错 | 确认服务端配置和上游可用性。失败后手动重试，或切到 Python 本地检查。 |
| 提交无法保存 | 检查数据目录是否可写、数据文件是否有效以及是否有其他进程长时间占锁。 |

## 工程资料

[架构与接口](docs/architecture.md) · [本轮更新、评估与验收](docs/workbench-upgrade.md)

旧版 [工作台迁移](docs/workbench.md)、[四语言与画像](docs/phase3.md)、[模板接口](docs/template-interfaces.md)、[执行 M1](docs/execution-m1.md) 和 [Day 2 验收](outputs/day2-final-acceptance-report.md) 保留原始阶段背景。当前支持范围和复测结果以本版本文档为准。

## 我的贡献

我担任项目主导开发者，负责需求与功能设计、DeepSeek 接入与结构化诊断、核心应用逻辑，以及功能验证和迭代。开发中使用 AI 编程工具辅助实现，并审查代码、核对行为和验证交付范围。
