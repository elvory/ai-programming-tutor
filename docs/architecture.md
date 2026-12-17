# 系统架构与接口

适用版本为本地 React 工作台和 FastAPI 4.0。启动、演示、测试命令见 [README](../README.md)。部署形态为一个可信本机用户、一个 API 进程和同源浏览器。运行容器只在可选的 Python 执行路径上使用。

## 1. 工作流与模块

```text
浏览器    React + Monaco ── 题号 / 语言 ── 本机站点草稿
                 │ 同源 /api
FastAPI   来源、大小与类型检查 → 工作区版本和请求控制
                 ├─ 题库、路线与语言模板 → 静态 JSON
                 ├─ 运行 → Docker 临时容器 → 宿主比较器 → 限时运行摘要
                 ├─ 辅导 ← 当前草稿和可选运行摘要
                 │      ├─ Python 本地规则
                 │      └─ 可选模型 → 结构和内容检查
                 ├─ 候选确认 → 分级展示 → 诊断记录
                 └─ 主动提交 / 自报通过 / 复盘 → 学习活动
                                    │
                                   只读统计 → 复习计划与迁移题
```

| 位置 | 职责与约束 |
| --- | --- |
| [App.tsx](../frontend/src/App.tsx)、[storage.ts](../frontend/src/storage.ts) | 编排题目、语言、代码版本和页面。逐次本地保存编辑，合并连续网络同步。已在途的结果随编辑失效。 |
| [api.ts](../frontend/src/api.ts)、[executionApi.ts](../frontend/src/executionApi.ts) | 同源请求、错误状态与响应验证。按题号恢复精简路线中的题目引用，校验执行范围、请求身份与用例计数。 |
| [http_boundary.py](../backend/http_boundary.py)、[contracts.py](../backend/contracts.py) | 解析前核验本机来源和请求体，解析后校验快照与字段，控制诊断并发及频率。 |
| [app.py](../backend/app.py)、[practice_service.py](../services/practice_service.py) | 管理临时工作区，复核版本，确认候选，控制提示进度，协调写入。 |
| [coaching.py](../backend/coaching.py)、[llm_service.py](../services/llm_service.py)、[local_coach.py](../services/local_coach.py) | 组合追问上下文，选择明确的模型或本地模式。规则仅读取 Python 语法结构和可选观察，远程失败不会切换为伪成功。 |
| [execution/](../backend/execution/) | 服务器选择用例，调度隔离运行并回收，解析候选返回值并比较。此路径不调用模型，也不自动写入提交。 |
| [json_store.py](../services/json_store.py)、[history_service.py](../services/history_service.py) | 协调 JSON 读改写，展示新旧记录、来源、异常状态与原始索引。 |
| [learning_service.py](../services/learning_service.py)、[capability_service.py](../services/capability_service.py) | 从复盘、诊断、提交证据中生成学习建议。六维雷达只使用按题号去重的自报完成记录。 |
| [evaluation/](../evaluation/) | 只读固定合成输入、参考分类与评分标准。各评估模式与产品学习记录分离。 |

## 2. API 使用契约

浏览器在同源站点调用下列路径。写入时使用未压缩的 JSON 请求体。普通请求遇到失败时读取 `detail`，执行接口还提供 `error_code`。处理故障可记录响应的 `X-Request-ID` 和 HTTP 状态，避免输出草稿、追问、密钥或执行令牌。

| 方法和相对路径 | 约定 |
| --- | --- |
| GET `/api/bootstrap?compact=true` | 返回题库、按题号引用的路线、提交摘要、热图、分类完成度及执行配置。省略 compact 沿用带完整题目的旧结构。 |
| GET `/api/problems`、`/api/problems/{id}` | 支持 query、difficulty 和重复的 tags。优先校验题号和 slug，再叠加语言模板。 |
| GET `/api/health` | `ok` 表示 API 存活，`execution_available` 和 `execution.reason` 单独反映当前探测。探测短暂缓存，执行前重新预检。 |
| POST `/api/workspace/sync` | 接收 workspace_id、problem_id、language、code、revision。版本倒退或同版内容不一致返回冲突。 |
| POST `/api/diagnoses` | 快照可带 execution_id、mode、question。rules 仅支持 Python 且不处理自然语言追问。默认 deepseek 可能产生费用。成功只返回 request_id 和 revision。 |
| POST `/api/diagnoses/accept` | 再次核对 workspace_id、request_id、revision。确认后才尝试写入诊断，并只返回第一级提示。保存不成功时保留 warning。 |
| POST `/api/hints` | 传 workspace_id、diagnosis_id、revision、expected_hint_level。已完成的转换重试返回现有等级，避免意外跳级。 |
| GET `/api/execution/session` | 获取当前服务进程的执行令牌和可选能力。令牌只放在页面运行内存，不写入草稿或请求 URL。 |
| POST `/api/execution/run` | 请求头 `X-Execution-Token`。请求包含题号、python、代码、request_id，可附 workspace_id 和 scope。默认 public_examples，可选 local_tests。 |
| POST `/api/submissions` | 当前快照、submission_id 和可选 execution_id。保存本地练习活动，不进行官方提交。 |
| POST `/api/reviews` | 当前快照、event_id、可选 execution_id 和 assessment，取值 again、guided 或 independent。 |
| POST `/api/accepted` | 题号、语言、event_id 和明确的 confirmed。记录学习者自报，未连接官方账户。 |
| GET `/api/learning`、`/api/capabilities` | 分别读取学习行为投影、六个方向的题库覆盖率。学习投影独立加载，诊断文件损坏时题库可继续使用。 |
| GET `/api/history?problem_id=1` | 返回诊断与活动两个独立列表，保留原始索引。省略题号时查询全部。 |

**诊断与执行分别控制过期。** 标签页以单调递增的 revision 标记草稿版本。服务端按工作区锁定短事务，等待模型时释放工作区锁以接收编辑。候选确认前，浏览器和服务端都检查版本。仅刷回相同文本不会复活过时响应。执行采用另一套请求世代检查，旧容器仍须完成清理，期间不重复发起执行。

应用默认最多保留 128 个工作区。下次申请时回收闲置 30 分钟的条目，容量紧张可先淘汰空闲工作区。在进程重启、会话被淘汰或旧凭据失效后，需要重新诊断或运行。即使持久化层支持多进程协调，多个 API worker 也不共享令牌、工作区和短时凭据。

## 3. 运行与辅导如何衔接

1. [测试清单](../backend/execution/suites.py) 以题号和 slug 匹配题目，声明入口名、参数顺序、比较方式和固定输入输出。32 题各 5 行，首行公开，后 4 行单独成组。用例代码与预期值在项目内可见。
2. [运行器](../backend/execution/docker_runner.py) 依据 [服务端配置](../backend/execution/config.py) 创建一次性容器。先核实本地 Linux Engine、内置 seccomp 与镜像 ID，仅使用已有镜像。固定命令、非 root、无网络、只读根目录，无项目挂载。默认给整次运行 128 MiB、0.5 CPU、64 个进程、3 秒执行预算和各 64 KiB 的输出上限。准备和清理另计时。
3. [容器驱动](../backend/execution/adapters/python_driver.txt) 在容器内部编译源码，为各用例准备输入和新的命名空间，适配普通序列、链表、环和二叉树。整组共享一个容器和解释器，无法隔离同批内部的所有副作用。编译、异常或资源限制导致未得到完整结果时，整批不比较。
4. [传输适配器](../backend/execution/adapters/python_adapter.py) 对容器输出按不可信文本处理。[独立比较器](../backend/execution/comparison.py) 只比较有界 JSON 值。两数之和校验下标范围、互异和目标和。异位词分组和子集允许无关顺序变化，同时保留重复次数。全排列保持每个排列内部顺序。布尔值和整数严格区分。
5. [执行凭据](../backend/execution/evidence.py) 在内存最多保留 256 条，有效期 30 分钟。工作区、题号、语言和代码摘要必须匹配。系统故障或清理未确认时不签发。该凭据把运行摘要关联到同一份草稿，不能用作身份凭证或学术诚信证明。
6. 在主动关联时，后端将范围、通过数、首个异常或差异等有限字段用于诊断或记录。模型意见与运行矛盾时，保留观察并标注需复核的情形。即使 4 例都通过，线性查找仍可能未达到对数时间目标。

[提示词](../prompts/diagnose_prompt.txt) 和 [内容检查](../services/teaching_policy.py) 共同约束上游响应。第 1 级引导回忆，第 2 级建议输入或手算，第 3 级才给出局部方向及分析。结构、字数、重复、明显泄露和虚假承诺有程序检查，语言层面的错判仍需校验。规则和模拟测试无法证明真实模型的准确率。

## 4. 记录、复习与兼容

| 数据 | 保存范围 |
| --- | --- |
| 题库和模板 | `data/problem_catalog.json`、`data/problem_templates.json` 为只读输入。题库与模板按文件版本缓存。 |
| 浏览器状态 | 草稿按题目和语言保存在当前站点。布局、语言、主题作为偏好保留。独立思路输入仅在面板内短暂保留。 |
| 诊断 | `data/records.json` 保存已确认诊断的来源、问题与知识点标签、最高提示等级及可选运行摘要。没有保存整个学生源码或未解锁提示。 |
| 学习活动 | `data/activities.json` 追加主动提交、自报通过和复盘事件。按活动类别和请求身份去重，保持旧条目原样。 |
| 短期状态 | 活跃草稿、候选响应、工作区标识及执行凭据驻留在服务进程，关闭进程即失效。 |

文件写入同时使用线程锁和同路径的侧边锁。读取、修改、写入临时文件、刷盘、替换都在单文件事务保护内。无效 JSON、重复键、不可表示的数值或根节点类型异常时拒绝覆盖。此协调依赖写入方遵循同一协议，不能提供两个文件间的原子事务。普通使用不需要迁移数据库。

- 提交日和复习日按北京时间计算。诊断统计使用最高已展开等级，未知来源和无法追溯日期的旧记录不用于推断能力。
- 复习按题号和语言分别计算，同日以最后一次自评为准。借助帮助、尚需练习或独立自评与当前提示或失败结果冲突时，安排在次日。独立自评在到期练习后按 3、7、14、30 天递进，提前重复不加速。间隔是透明的产品规则，未评估记忆保持率。
- 仅关联本地测试的主动提交计入本地用例表现。不同题目少于 3 道时提示样本有限。迁移建议优先寻找与近期练习共享标签或同阶段的其他题目，排除已自报完成项。诊断标签供复核，不转化为能力分数。
- 旧版 `app.py`、`pages/` 和 `utils/` 保留会话草稿导出与基础练习流程。新执行、复盘和可视化入口集中在 React，历史阶段文档仅解释当时的实现。

## 5. 扩展前的验证

增加题目时，先验证题号、slug、模板签名和每个显示示例，再为执行清单补充独立负例、边界输入和比较语义。运行 [测试清单契约](../tests/test_judging.py) 与 [真实 Docker 逐题检查](../tests/test_docker_catalog.py)，确认异常、资源限制和容器回收。缺少适配器的组合保持关闭。新增编译语言需要单独评审镜像、构建产物、运行预算和回收策略。

[离线评估与复测边界](workbench-upgrade.md) 区分静态类别、运行阶段、模拟响应和真人评审。先看逐例结果，再比较指标。安全边界和未验证项见该说明，启动方式见 [README](../README.md)。
