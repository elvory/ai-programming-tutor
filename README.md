# AI Programming Tutor

面向算法入门者和课程练习的本地编程工作台。学习者从题库选题，在 Monaco Editor 中编写代码，遇到卡点时结合当前题目和代码请求 AI 诊断，从检查方向、边界样例到局部修改思路逐级查看 Hint。练习结束后，可以记录提交并复盘学习进度。

技术栈为 **React · TypeScript · Vite · Monaco Editor** 和 **Python · FastAPI · DeepSeek Responses API**。题库包含 **32 道算法题、8 个学习阶段**，提供 Python 3、Java、C、C++ 的模板与编辑。Docker 执行目前覆盖 **Python 3「两数之和」的一个公开示例**。

[快速开始](#快速开始) · [系统架构](#系统架构) · [测试与验收](#测试与验收)

## 演示与截图

![AI Programming Tutor 三栏工作台，左侧为题目，中间是 Monaco Java 编辑器，右侧为 AI 辅导面板](outputs/day2-java-workbench.png)

三栏工作台使用 Java 编辑模式，展示临时验收草稿和自报通过状态。

![两数之和的诊断结果，右侧展示已展开的三级 Hint](outputs/day2-live-ai.png)

一次历史实网验收中的 Python 诊断，截图显示展开后的三个 Hint。复现方式和诊断来源见 [Day 2 验收记录](outputs/day2-final-acceptance-report.md#3-真实-api-验收情况)。

![学习仪表盘，包括六维题库完成度雷达、365 天提交绿墙和阶段推荐](outputs/day2-capability-desktop.png)

仪表盘截图使用临时验收数据。[题库](docs/images/problem-library.png) · [八阶段学习路线](docs/images/learning-route.png) · [学习记录（合成练习）](docs/images/learning-history.png)

## 核心功能

| 能力 | 当前范围 |
| --- | --- |
| 选题与编辑 | 32 道本地题目，8 个阶段，支持题号或题名搜索、难度和标签筛选。每题提供 Python 3、Java、C、C++ 模板。 |
| AI 静态诊断 | DeepSeek 根据题目、语言和当前代码给出错误类型、知识点、分析和 3 级 Hint。 |
| 代码运行 | 通过可选 Docker 模块在临时容器中运行 Python 3「两数之和」的一个公开示例，显示输出、错误和耗时。 |
| 结果比较 | 后端比较该公开示例的返回值和题目要求。正式题库判题、隐藏测试集和 LeetCode 判题同步尚未接入。 |
| 学习记录 | 分别记录诊断、主动提交和用户自报通过。用 365 天绿墙回看练习频率，用六维雷达图浏览题库完成度。 |

题库使用本地 JSON。题号、题名与链接来自公开元数据，练习摘要随仓库提供，完整题面及官方判题可从每题的 LeetCode 链接查看。

## 系统架构

```mermaid
flowchart TD
    Web["React 工作台"] --- Editor["Monaco Editor"]
    Web --> Drafts["浏览器 localStorage 草稿"]
    Web -->|"/api"| API["FastAPI"]
    API --> Catalog["题库与模板服务"]
    Catalog --> CatalogData["本地题库与模板 JSON"]
    API --> Workflow["练习状态机与 Hint 进度"]
    Workflow --> AI["AI 诊断服务"]
    AI --> Prompt["诊断 Prompt 与 JSON Schema"]
    AI <-->|"Responses 请求与结构化结果"| DeepSeek["DeepSeek Responses API"]
    Workflow --> Records["诊断记录服务"]
    API --> Activity["学习活动与统计服务"]
    Records --> RecordsFile["records.json"]
    Activity --> ActivityFile["activities.json"]
    API -->|"可选运行接口"| Runner["执行服务与 Docker Runner"]
    Runner <-->|"容器运行与结果采集"| Container["临时 Python 容器"]
    Runner --> Compare["容器外公开示例比较"]
    Compare --> API
```

开发模式通过 Vite 代理 `/api` 给 FastAPI。构建后，FastAPI 从 `frontend/dist/` 提供页面与同源 API。诊断工作台状态驻留在后端进程，草稿留在当前浏览器，历史和学习活动分别写入本地 JSON。

## 工程实现

- **结构化诊断。** [`llm_service.py`](services/llm_service.py) 将题目摘要、示例、约束、语言和当前代码提交给 DeepSeek Responses API，在 `text.format` 声明包含 `error_type`、`knowledge`、`analysis`、`hints` 的 JSON Schema。服务端确认响应完整并检查内容字段及恰好 3 条非空 Hint。无效输出、超时和上游错误会返回提示，草稿仍可编辑。模型质量仍需通过具体样例评估。
- **三级 Hint 与过期结果保护。** 模型一次生成三条提示，[Prompt](prompts/diagnose_prompt.txt) 依次要求检查方向、反例或边界推演、局部修改思路。前端使用工作区版本跟踪题目、语言和代码，后端在生成候选和接收确认时复核版本，避免旧响应写入历史。初次只返回第一级，后续通过 `/api/hints` 逐级解锁，无需再次调用模型。重试同一次展开会返回当前级别，避免跳级。
- **按题目和语言隔离草稿。** 编辑器按「题号 × 语言」读写 `localStorage`，切换语言可以保留已有代码。支持导出 JSON 与恢复，导入时保留已存在的草稿。清除浏览器站点数据前可先导出备份。
- **学习统计有明确口径。** 绿墙按北京时间统计主动记录的本地提交。执行示例和 AI 诊断各自独立，均不计入提交。六维雷达按阶段归类，以不同题号的自报通过数除以该维度题库题数，同一道题跨语言只计一次，低样本量时显示提示。诊断和活动使用进程内锁与原子文件替换，损坏数据会报错。
- **本机执行与资源限制。** 运行模块使用非 root、禁用网络、只读根文件系统的临时容器，默认限制为 128 MiB 内存、0.5 核 CPU、64 个进程、3 秒执行时限、stdout/stderr 各 64 KiB。独立 watchdog 协助回收容器，运行结果由宿主进程比较。Docker 控制权限仍位于本机 API 进程。细节见 [执行模块说明](docs/execution-m1.md)。

## 快速开始

建议使用 Python 3.10、Node.js 24 及 npm，前端按 `package-lock.json` 安装。题库、编辑器和学习记录无需配置 DeepSeek 或 Docker。

### 安装依赖和构建

以下命令使用 Windows PowerShell，从你选择的项目父目录运行。

```powershell
git clone https://github.com/elvory/ai-programming-tutor.git
Set-Location ai-programming-tutor
python -m venv work/.venv
& .\work\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run build
```

### 配置 AI 并打开工作台

需要实网诊断时，在仓库根目录用 `Copy-Item .env.example .env` 初始化尚不存在的 `.env`，填入 `DEEPSEEK_API_KEY`。当前代码默认模型为 `deepseek-flash`，也允许 `deepseek-v4-pro`。密钥由服务端读取，`.env` 已被 Git 忽略。实际诊断会将练习代码与题目上下文发送给 DeepSeek，可能产生费用。

```powershell
& .\work\.venv\Scripts\python.exe -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
```

在浏览器打开 `http://127.0.0.1:8000`。开发前端时，保留后端在 8000 端口运行，再开一个终端执行 `npm.cmd --prefix frontend run dev`，打开 `http://127.0.0.1:5173`。如需离线演示 Hint，构建后可用 `& .\work\.venv\Scripts\python.exe tests/browser_server.py --port 8001` 启动隔离版，访问 `http://127.0.0.1:8001`。该夹具使用临时学习数据与 Mock DeepSeek HTTP 响应。

### 可选启用 Docker 执行

启动 Docker Desktop 的 WSL2 Linux 引擎。Runner 使用 `desktop-linux` 上下文，要求启用默认 seccomp，且本地有 `python:3.12-slim` 镜像。服务端不会自动拉取镜像。

```powershell
docker --context desktop-linux info
docker --context desktop-linux image inspect python:3.12-slim
# 本地缺少镜像时，手动执行 docker --context desktop-linux pull python:3.12-slim
$env:AI_TUTOR_EXECUTION_ENABLED = '1'
& .\work\.venv\Scripts\python.exe -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
```

关闭原后端后再用这组命令启动，进入 **#1 两数之和 → Python 3 → 运行公开示例**。执行接口校验本机来源及 Host，浏览器页面请使用上文的 `http://127.0.0.1:8000` 或 `http://127.0.0.1:5173`。结束后可用 `Remove-Item Env:AI_TUTOR_EXECUTION_ENABLED` 恢复当前终端的默认配置。

| 常见问题 | 检查方式 |
| --- | --- |
| 8000 端口打开后没有工作台 | 从仓库根目录运行 `npm.cmd --prefix frontend run build`，确认 `frontend/dist/index.html` 存在，再重启后端。 |
| 5173 页面提示 API 不可用 | 检查后端是否监听 `127.0.0.1:8000`。Vite 配置中的 API 代理固定指向该端口。 |
| AI 诊断失败 | 检查服务端 `.env`、`DEEPSEEK_MODEL` 和网络。上游 401、402、429 分别对应认证失败、余额不足和请求过频。失败后由用户手动重试。 |
| 公开示例无法运行 | 确认题目与语言受支持，检查后端启动前的开关、Linux Engine、seccomp 和本地镜像。 |

历史 Streamlit + Ace 界面仍可通过 `& .\work\.venv\Scripts\python.exe -m streamlit run app.py` 启动。要体验 React 工作台、四语言编辑与 Docker 网页运行，请使用上文的 FastAPI 入口。

## 项目结构

```text
ai-programming-tutor/
├── frontend/          React 工作台、Monaco、组件和前端测试
├── backend/           FastAPI 入口与 execution/ 执行模块
├── services/          题库、AI 诊断、练习状态、历史与学习统计
├── prompts/           诊断 Prompt
├── data/              本地题库和语言模板
├── app.py             历史 Streamlit 启动入口
├── pages/             历史 Streamlit 页面
├── utils/             历史界面、编辑器和草稿迁移辅助工具
├── tests/             Python、浏览器夹具和 Docker 集成测试
├── docs/              设计、接口与阶段说明
└── outputs/           已入库的验收报告和运行截图
```

## 测试与验收

从仓库根目录运行以下离线检查。Python 测试使用临时数据和 Mock HTTP，真实 Docker 集成测试默认跳过。

```powershell
& .\work\.venv\Scripts\python.exe -B -m unittest discover -s tests -v
npm.cmd --prefix frontend test
npm.cmd --prefix frontend run typecheck
npm.cmd --prefix frontend run build
```

本地离线复核以 `2985e69` 为基线，使用 Python 3.10.20、Node.js 24.14.1 和 npm 11.11.0。Python 测试发现 197 项，182 项通过，15 项 Docker 集成跳过。前端 11 个测试文件、71 项通过，类型检查和 Vite 构建通过。Vite 报告 Monaco 分包大小提示。

[Day 2 验收记录](outputs/day2-final-acceptance-report.md) 基于当时的 `9911e05` 与工作区内的执行模块等改动，记录了 Mock 回归、一次 Python 样例的真实 DeepSeek 诊断，以及 Python「两数之和」的真实 Docker 网页运行与集成测试。自动化结果衡量应用逻辑与交互，模型诊断质量需评审真实样例。

## 我的贡献

我担任项目主导开发者，负责需求与功能设计、DeepSeek 接入与结构化诊断、核心应用逻辑，以及功能验证和迭代。开发中使用 AI 编程工具辅助实现，并审查代码、核对行为和验证交付范围。

## 局限与后续方向

- **练习与执行。** 计划逐步添加经审查的测试用例和语言适配器，并为每个新增组合单独验收运行与结果比较。
- **教学效果。** 计划补充跨题目、跨语言的诊断评审样例，评估 Hint 的具体程度、帮助性和完整答案泄露情况。
- **数据与部署。** 当前面向本机单进程教学，浏览器草稿不跨设备，JSON 记录无账户及云同步。公网执行需要单独设计权限隔离、身份与配额、持久化及安全评审。

更多实现细节见 [工作台说明](docs/workbench.md)、[四语言与学习画像](docs/phase3.md) 和 [模板接口](docs/template-interfaces.md)。
