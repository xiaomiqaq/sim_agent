# AFSIM Planner 功能文档

[文档索引](README.md) · [需求文档](requirements.md) · [验证计划](validation.md) · [启动与配置](../README.md)

2026-12-29 按当前工作区源码核对。**已实现**表示已有对应代码路径，**部分实现**表示仍缺少需求中的一部分行为，**待实现**表示尚无完整入口。只有带日期、环境和可复核结果的记录才算验收证据。真实模型驱动的多轮端到端浏览器验收仍待联调。

## 工程与对话

对应[需求 R01–R03](requirements.md#工程与对话)。

| 编号 | 功能与状态 | 入口和当前行为 | 限制与核对依据 |
| --- | --- | --- | --- |
| R01 | 工程管理 · 已实现 | 从侧栏新建、命名、切换工程。浏览器保存列表及自定义名称，服务端检查点恢复当前会话内容。 | 自定义名称只在当前浏览器保存。旧工程标题可从检查点或首条用户消息提取。见[工程列表](../web/app/page.tsx)与[检查点摘要](../web/lib/project-view.ts)。 |
| R02 | 工程删除 · 部分实现 | 在侧栏菜单选择删除，默认只移出列表。勾选清理后，服务端删除会话并清理工作区、导出和中转目录下的对应工程。 | 永久清理限本机单用户且前后端须识别同一个 Windows 服务目录。见[删除逻辑](../web/lib/project-deletion.ts)与[回归用例](../test/project-deletion.test.mjs)。 |
| R03 | 对话与活动 · 已实现 | 对话栏展示流式消息、工具卡片和审批。历史错误保留在记录中，新错误触发当前提示。 | 已有[历史重放](../test/replay-errors.test.mjs)与[消息兼容](../test/b4-provider-message-compat.test.mjs)测试。真实模型的完整交互仍待联调。 |

## 五步工作流

对应[需求 R04–R09](requirements.md#五步工作流)。点击阶段标签只切换视图。刷新后工作台读取检查点，遇到挂起的运行审批时显示运行阶段。页面导航本身不会保存新版本或触发运行。

| 编号 | 阶段与状态值 | 现在可以做什么 | 实现范围与证据 |
| --- | --- | --- | --- |
| R04 | 初始态势 `generate` · 已实现 | 主 Agent 通过 `createMetadata` / `updateMetadata` 维护权威 Meta-data（含任务目标、平台路线、交战方案及 `analysisRequirements`），MapLibre 实时渲染；`planner-agent` 读取 Meta-data 与历史分析、经通用 MCP 规划并同步派生新版 Meta-data；`afsim-agent` 编写模块化 WSF（放开合法红蓝/武器/传感器/`WSF_SCRIPT_PROCESSOR` 语法，保留路径与宿主机 IO 安全边界），经静态/对齐/模块要求校验后直接由 `mission.exe` 校验并运行（已移除独立的 `scenario_check.exe` 步骤）。 | [流程测试](../deep_agent/gateway.test.mjs)、[草稿测试](../deep_agent/test_authoring.py)、[模块注册中心测试](../deep_agent/test_module_registry.py)与[元数据测试](../deep_agent/test_scene_metadata.py)通过；已用本机真实 AFSIM 2.9.0 验证 `mission.exe` 直接运行与插件发现。 |
| R05 | 初始态势 · 地图 · 已实现 | 支持自动、离线示意图或自定义底图，展示平台、航线、航点标记、交战连线和区域；点击平台弹出 Meta-data 详情卡片；规划页支持切换对比初始态势与规划后态势。 | 见[地图组件](../web/app/components/ScenarioMap.tsx)与[阶段视图](../web/app/components/WorkflowStageViews.tsx)。离线回退和浏览器实机交互待人工点检。 |
| R06 | 任务规划 `plan` · 已实现 | `planner-agent` 读取当前 Meta-data 与历史轮次分析，经配置的通用 MCP 工具（支持自动发现全部只读工具或指定单工具）得到策略方案，保存 `plan.json`、`plan.md`、`meta.json` 并按需派生新版 Meta-data。 | 见[planner-agent](../deep_agent/planner_agent.py)、[MCP adapter](../deep_agent/planner_mcp.py)与[设置组件](../web/app/components/McpSettings.tsx)。真实外部规划 MCP 待接入方联调。 |
| R07 | 运行想定 `run` · 已实现 | `afsim-agent` 校验通过后默认自动运行 `mission.exe`（支持 `AFSIM_REQUIRE_RUN_APPROVAL=1` 切回人工审批）；运行页新增 WSF 多文件目录树源码预览与 `stdout`/`stderr`/`events` 在线日志查看。 | [运行器](../deep_agent/simulation.py)、[只读工程接口](../deep_agent/api.py)与本机 AFSIM 2.9.0 实测通过；运行中取消已在[网关测试](../deep_agent/gateway.test.mjs)验证。 |
| R08 | 结果分析 `analyze` · 已实现 | 独立 [analysis-agent](../deep_agent/analysis_agent.py) 读取当轮策略、目标、增强事件解析（命中/脱靶/探测/损毁，过滤 `SIMULATION_COMPLETE` 后清理事件）和运行日志，持久化每轮判定、失败根因、目标证据与下轮建议，并在前端每轮卡片展示。 | [分析测试](../deep_agent/test_analysis_agent.py)、[复核逻辑测试](../test/round-review.test.mjs)及[网关测试](../deep_agent/gateway.test.mjs)通过。真实大模型多轮分析准确性待实测。 |
| R09 | 策略修改 `revise` · 已实现 | 时间线展示历次轮次、策略与分析建议，新增“最新两轮对比”面板，并支持主 Agent 按 `AFSIM_MAX_AUTO_ROUNDS`（默认 3 轮）自动驱动下一轮重规划与仿真。 | 见[阶段视图](../web/app/components/WorkflowStageViews.tsx)与[视图测试](../test/workflow-views.test.mjs)。 |

### R07、R08 C100217 区域覆盖率

已恢复使用 `C100217.dll` 插件并通过模块注册中心管理（`deep_agent/afsim_modules/sensor_coverage/`，`id: c100217.sensor_coverage`）。

- `CoverageAdapter`（[coverage.py](../deep_agent/coverage.py)）支持 `zone` 引用固定全局 WSF 区域或矩形参数（二选一互斥），通过 `configure_sensor_coverage` 工具写入 `scenario.txt`。
- 仿真完成后强校验 `coverage.json` 与 `coverage.csv` 一致性并写入 `summary.coverage`（`instantaneous_coverage`、`cumulative_coverage`、`time_average_coverage`、`first_coverage_time_sec`、`sample_count`、`grid_points` 及可选 `zone`），相对路径 `coveragePath` 与 `coverageCsvPath` 指向本轮报告。缺失或无效报告即使 `mission.exe` 返回 0 也会判定失败。
- `mission.exe` 非 0 退出时自动提取 `FATAL:`/`ERROR:` 诊断行到 `record.errorDetail` 并附带 `moduleHints`；`afsim-agent` 子图 `recursion_limit=160` 并在达最大尝试次数或步数上限时优雅返回结构化回执。

## 数据与部署

对应[需求 R10–R14、R19–R23](requirements.md#数据与部署)。

| 编号 | 功能与状态 | 当前行为和限制 |
| --- | --- | --- |
| R10 | 隔离与导出 · 已实现 | [工程存储](../deep_agent/storage.py)依据身份摘要和会话组织版本。[导出模块](../deep_agent/storage.py)向配置目录复制副本，失败返回警告。见[导出回归](../deep_agent/test_backend.py)。多人模式尚未打通身份透传。 |
| R11 | 运行记录 · 部分实现 | [运行器](../deep_agent/simulation.py)写入 `manifest.json`、输入摘要和日志。清单记录 `planPath`，没有规划时为空。程序版本可能为空。[Windows 互操作测试](../test/afsim-runner-windows.test.mjs)可能因环境跳过。 |
| R12 | 异常恢复 · 部分实现 | [工程读取](../deep_agent/storage.py)只在快照不存在时返回空，解析或读取错误会中止操作。[工作台](../web/app/components/AfsimWorkbench.tsx)对部分同步失败不提示。仍需核对界面提示。 |
| R13 | Windows 部署 · 部分实现 | 提供 Windows PowerShell 构建、启动、停止和健康检查脚本。升级时需保留 `server/.deep-agent/`、`server/.b4/` 和 `server/workspace/` 下的会话库、检查点和删除标记，避免历史记录丢失。 |
| R14 | 服务端配置 · 已实现 | 在 Windows 项目目录的 `server/.env` 中配置模型与 AFSIM 参数，`deep_agent/.env` 可覆盖，参数见[后端配置](../README.md#后端配置)。 |
| R19 | 独立 Python Deep Agents · 已实现，待实机验收 | [FastAPI](../deep_agent/api.py) 提供原 AG-UI 路由和线程接口，[Agent](../deep_agent/agent.py) 编排模型与工具，LangGraph 保存检查点并处理审批。[历史模块](../deep_agent/history.py) 按需读取旧库。见[启动与迁移](../deep_agent/README.md)。 |
| R20 | 场景元数据 · 部分实现 | 初始态势由 `createMetadata` 生成独立 `sceneRef`，MapLibre 读取该权威版本。计划和 WSF 保存对该版本的引用。 | 见[元数据模块](../deep_agent/scene_metadata.py)和[工程状态](../deep_agent/storage.py)。所有外部格式尚未纳入统一模型，Meta-data 与任意 WSF 语义之间仍无完整双向一致性检查。 |
| R21 | 逐轮复核 · 已实现，待浏览器验收 | [卡片](../web/app/components/WorkflowStageViews.tsx)分开展示运行结果与已有评估。建议只涉及记录复核。详情按运行编号关联，可展开日志路径。 |
| R22 | 本地学习资料 · 已实现 | [只读检索与离线命令](afsim-study.md)支持 Sphinx 源文本和本地示例。3 项检索测试及模拟模型联调通过，未验证真实模型引用的准确性。 |
| R23 | MCP 与学习规划 · 已实现，外部服务待联调 | planner-agent 按配置发现 MCP 规划工具 schema，校验 JSON 参数后调用。`plan_sampling` 保留为独立采样练习工具。 | [接入和验证](mcp-sampling.md)覆盖本地 `plan_project`、HTTP 通用 schema 与采样契约。实际外部规划服务尚未联调。 |

## 扩展功能

对应[需求 R15–R18](requirements.md#待确认的扩展)。以下状态用于记录已有基础，交付范围尚待确认。

| 编号 | 功能与状态 | 当前边界 |
| --- | --- | --- |
| R15 | 工程找回与模板 · 待实现 | 目前仅从本浏览器索引列出工程，尚无服务端全量导入或模板选择器。 |
| R16 | 从规划建立场景版本 · 待实现 | 规划和场景可独立保存，缺少从特定规划生成场景并记录来源的完整流程。 |
| R17 | 私有知识库 · 部分实现 | 有[新增和检索工具](../deep_agent/tools.py)，缺少删除与独立管理界面。 |
| R18 | 模型设置与 MCP · 部分实现 | 当前[设置窗口](../web/app/components/SettingsDialog.tsx)提供地图和 MCP 设置。[MCP 页签](mcp-sampling.md)可配置一个采样规划服务、测试连接、保存、停用和恢复环境设置。仅限本机单用户。模型连接检查尚未提供。 |

## 验证记录

| 日期与环境 | 需求 | 结果与边界 |
| --- | --- | --- |
| 2026-12-30，Windows，Python 3.13.12，Node 24 | R08、R09 | 区分策略轮次与 `afsim-agent` 内部自修重试（`simulation.py` 拆出 `commit_iteration`，`afsim-agent` 内部重试保留全部 `runs` 审计记录但仅在结束时写入 1 条 `iteration`；前端 `visibleStrategyRounds` 自动折叠历史同 `planPath` 未分析失败重试并重编号）。结果分析页改为顶部直接展示当前任务目标（`missionGoal`），卡片围绕「当前方案 / 目标是否达成 / 核心结论 / 下轮建议」精炼呈现，完整结论、规划与运行日志收归折叠详情，底部默认折叠底层仿真事件明细，并在 `analysis-agent` 中要求精炼输出、禁止生成「无语法错误」等套话目标。验证：Python 62 项全部通过；`test/*.test.mjs` 35 项通过（跳过 1 项 WSL）；Web `typecheck` 通过；已重启后端并确认 `3003/healthz` 与 `3011` 均为 HTTP 200。 |
| 2026-12-30，Windows，Python 3.13.12，Node 24，AFSIM 2.9.0，`qwen4-35b-a3b` | R04、R07、R08 | 最终合入：AFSIM 模块注册中心（`deep_agent/module_registry.py` + `deep_agent/afsim_modules/sensor_coverage/`，`c100217.sensor_coverage` 插件模式，支持 `zone` 与矩形互斥参数及 `WSF_RADAR_SENSOR` 限制说明）、移除独立 `scenario_check.exe` 步骤（由 `mission.exe` 直接校验并执行）、Meta-data `analysisRequirements` 强门禁，以及 4 项稳定性修复（`afsim-agent` `recursion_limit=160`、主图 `120`、达最大运行次数自动收尾、`GraphRecursionError` 结构化兜底、`mission.exe` 失败自动提取 `errorDetail` 与 `moduleHints`）。验证：`module_registry --verify` 返回 `ok: true`；Python 单元测试 61 项全部通过（0 failed, 0 skipped，含真机 `mission.exe` + `C100217.dll`）；`deep_agent/gateway.test.mjs` 1/1 通过；`test/*.test.mjs` 31 项通过（跳过 1 项 WSL）；Web `typecheck` 通过；并经本机 Web 工作台人工测试通过。 |
| 2026-12-30，Windows，Python 3.13.12，Node 24 | R04、R07、R08 | 落地精简版 AFSIM 模块注册中心（`deep_agent/module_registry.py` + `deep_agent/afsim_modules/sensor_coverage/`），将 `coverage.py` 适配为首个 Level 3 `CoverageAdapter`，Meta-data 支持 `analysisRequirements` 强门禁，`references.py` 支持 `source="modules"`、mtime 缓存热刷新及重名冲突告警，并移除独立的 `scenario_check.exe` 步骤（由 `mission.exe` 直接校验并执行）。验证：`python -m deep_agent.module_registry --verify` 返回 `ok: true`（并检测到本机 `C100217.dll`）；Python 单元测试 62 项通过（跳过 2 项需 `C100217_TEST_ROOT` 的实机用例）；`deep_agent/gateway.test.mjs` 1 项通过；`test/*.test.mjs` 31 项通过（跳过 1 项 WSL）；Web `typecheck` 通过。 |
| 2026-12-30，Windows，Python 3.13.12，Node 24 | R04、R19 | Skill 去重并迁出为独立 Git submodule（`skills/afsim-generate`，初始提交 `14a19a8`，移除 `deep_agent/resources/SKILL.md`、`server/src/app/afsim/skills/`、`vendor/afsim-scenario-skill/`）。全仓仅存唯一 `SKILL.md`；Python 单元测试 49 项全部通过；`deep_agent/gateway.test.mjs` 通过；`test/*.test.mjs` 31 项通过（跳过 1 项 WSL，含 `B4 discovers and loads the canonical AFSIM skill from skills/`）；`git submodule status` 与子模块 `main...origin/main` 均干净。 |
| 2026-12-29，Windows，Python 3.13.12，Node 24，Next.js 16.4.1，AFSIM 2.9.0 | R04–R09、R18–R23 | Python 全部单元测试 38 项通过（跳过 1 项硬链接）；`deep_agent/gateway.test.mjs` 通过（覆盖 Meta-data 增量、多工具 MCP、`afsim-agent` 编写与自动运行、`analysis-agent` 闭环、WSF 文件与日志只读接口及运行中取消）；`test/*.test.mjs` 31 项通过（跳过 1 项 WSL）；Web `typecheck` 与 `next build --webpack` 通过；本机真实 AFSIM 2.9.0 `scenario_check.exe` 与 `mission.exe` 实测通过（多文件 `WSF_SCRIPT_PROCESSOR` 工程退出码 0，探测事件 1 次，捕获 6 条脚本日志，过滤结束清理 `PLATFORM_DELETED` 后损毁数 0）。未接入真实外部规划 MCP 服务，未做真实云端大模型端到端浏览器点击验收。 |
| 2026-12-25，Windows，Next.js 16.4.1 | R18、R23 | 设置接口及 MCP 测试通过 8 项，同源代理联调通过 2 项。独立数据目录下启动 Next.js 和 Python 服务，工作台及读取、测试、保存、再次读取、恢复请求均返回 200。未连接真实外部规划服务，未做浏览器点击验收。 |
| 2026-12-25，Windows，AFSIM 2.9.0 | R23 | 61 秒、6 次采样，MCP 返回间隔 10 秒。真实 scenario_check.exe 返回 0，四个输入文件校验通过，ZIP 内容摘要匹配。17 项 Python 测试与对话联调通过。未运行 mission.exe。 |
| 2026-12-25，Windows | R20、R21 | 新增 3 项 Python 元数据、4 项视图逻辑及 3 项页面渲染测试全部通过。Web 类型检查和接口联调通过。Node 全套回归通过 27 项，跳过 1 项 WSL 互操作。未进行浏览器 WebGL 验收。见[复查命令](scene-views.md#复查)。 |
| 2026-12-25，Windows，Python 3.13.12 | R19 | 在临时目录仅复制 Python 源码和 resources，PATH 仅含 System32，确认找不到 Node，且无 server 目录。用虚拟环境的 Python 启动模块，健康检查、AG-UI 能力查询和 SQLite 初始化通过。 |
| 2026-12-25，Windows，Node 24.14.0，Python 3.13.12 | R19、R01–R04、R06–R12、R14、R17 | `npm run test:deep-agent` 通过 8 项 Python 测试和[前端客户端联调](../deep_agent/gateway.test.mjs)。覆盖规划、技能、预览、保存、审批重启恢复、拒绝和单次批准、分析与另存计划、隔离、知识库、流式断开、运行中取消、子进程退出、继续对话、结构化回答、错误及清理。另用 B4 0.15.8 生成的合成库读出 6 条消息与 1 项待审批操作。使用模拟模型流和替代进程，未访问真实模型、AFSIM 或用户数据库。 |
| 2026-12-25，同上 | R19 | `npm run check` 通过。原回归 `node --import tsx --test test/*.test.mjs` 通过 20 项，因缺少 WSL 互操作目录跳过 1 项。未做浏览器全流程或离线包验收。 |
| 2026-12-14，Windows，Node.js 24.14.0 | R03 | `node --permission --allow-fs-read=* test/replay-errors.test.mjs` 通过 4 项，`node --permission --allow-fs-read=* test/b4-provider-message-compat.test.mjs` 通过 3 项。覆盖消息和历史重放逻辑，未连接真实模型。 |
| 2026-12-14，Windows，Node.js 24.14.0 | R08、R12 | 内存模拟复现两项问题。历史轮次规划为 `null` 时读取了新计划，工程读取返回 `EIO` 时得到空快照。尚无修复验收记录。 |

后续按[验证计划](validation.md)更新相应条目。涉及旧版行为时同步核对[迁移来源](feature-parity.md)。

## Agent Skill

`readSkill` 按固定名称 `afsim-skill` 读取[唯一 Skill 入口](../skills/afsim-generate/SKILL.md)，为模型提供语法、模板与排错指导。正文以外的模板、速查和教训由 `afsim-agent` 按需通过 `list_skill_files` / `read_skill` 渐进加载。该 Skill 位于独立 Git submodule `skills/afsim-generate/`，原 `deep_agent/resources/SKILL.md`、`server/src/app/afsim/skills/` 和 `vendor/afsim-scenario-skill/` 重复副本已移除。场景、规划和运行操作由[类型化工具](../deep_agent/tools.py)执行。
