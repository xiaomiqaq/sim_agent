# 运行时与代码入口

[文档索引](README.md) · [功能文档](features.md) · [架构说明](architecture.md)

`web` 使用 Next.js 和 CopilotKit 渲染工作台。浏览器向同源 API 发请求，Next 在服务端转发到独立 Python 服务。FastAPI 提供 AG-UI 流与线程接口，Deep Agents 编排工具，LangGraph 管理审批和恢复。

| 入口 | 职责 |
| --- | --- |
| [CopilotKit 路由](<../web/app/api/copilotkit/[...path]/route.ts>) | 转发 Agent 请求，集中处理上游配置 |
| [工程 API](<../web/app/api/projects/[threadId]/route.ts>) | 从检查点读取摘要，处理本机工程清理请求 |
| [工作台](../web/app/components/AfsimWorkbench.tsx) | 对话、工程切换与地图设置 |
| [阶段视图](../web/app/components/WorkflowStageViews.tsx) | 展示各阶段的结构化状态 |
| [接口与身份](../deep_agent/api.py) | 校验内部令牌、visitor 和工程 ID，提供能力查询、会话、取消、删除与流式请求 |
| [Agent 定义](../deep_agent/agent.py) | 模型、规划与工具注册 |
| [对话](../deep_agent/conversation.py) 与 [AG-UI 协议](../deep_agent/protocol.py) | 模型流、活动卡、审批暂停与恢复 |
| [工程存储](../deep_agent/storage.py) 与 [会话历史](../deep_agent/history.py) | 路径隔离、版本导出、旧库读取和历史重放 |
| [领域工具](../deep_agent/tools.py) | 规划、分析、知识库、场景和运行工具，按固定名称读取 [afsim-skill](../skills/afsim-generate/SKILL.md) |

配置 `B4_INTERNAL_TOKEN` 时，上游验证内部令牌和 visitor。当前 Web 代理仅注入内部令牌，未完整传递 visitor，暂不支持多人部署。未配置令牌时使用本地身份，仅适用于本机开发。工程身份来自服务端上下文。客户端转发属性只读取 `responseSchema`。

启动流程见 [根 README](../README.md) 和 [Python 服务说明](../deep_agent/README.md)。

## 工作台主题

根布局的 `dark` class 启用 CopilotKit v2 的深色样式，`data-b4-theme` 为 B4 活动组件指定深色主题。工作台与对话共享背景、表面、文字和强调色。主题变量及字体回退定义在 [workbench.css](../web/app/styles/workbench.css)。升级 CopilotKit 时检查聊天背景、输入框、消息和活动卡片。

## 后端配置

本仓库依次加载 `server/.env`、`deep_agent/.env` 和进程环境变量，后者优先。后端可读取模型 ID、兼容接口地址、API Key、AFSIM Windows 可执行文件路径与规划、场景导出目录。导出保留 owner、thread 和版本层级，工程工作区继续作为恢复来源。具体配置项与启动命令见 [根 README](../README.md#后端配置)。

## 工程列表与地图

工作台经同源 `/api/projects/<threadId>` 读取 Python 服务的 `/threads/<threadId>/state`。新建工程时由用户输入名称，侧栏名称随工程索引保存在浏览器。旧工程按会话恢复后端标题，缺省时使用该会话的首条用户消息生成简短标题。当前工程阶段跟随检查点，挂起的仿真审批显示为运行阶段。点击阶段标签可查看其他页面。

自动模式先检查同源 `/world-z6.pmtiles` 是否支持范围请求，再尝试可选的本机地图服务 `127.0.0.1:8091`。底图不可用时可使用离线示意图。设置页支持离线示意图与自定义 PMTiles、Style JSON、XYZ 地址。

## 旧版 B4 审批检查点兼容

以下两节只记录保留的旧服务实现。Python 服务独立解析旧版 JSON 检查点，支持恢复可核对的单一类型仿真审批。

B4.run 0.15.8 可能将单条审批记录包装成数组，恢复接口则期望对象。启动时的 `b4-checkpoint-compat.mjs` 在原解析器校验前解包单条记录，审批 ID、决策值及权限校验仍由 B4 执行。升级 B4 时核对上游是否已修复，并移除兼容层。

## 旧版 B4 模型中间件依赖兼容

`B4ModelAndTools` 的 `wrapModelCall` 必须返回 LangChain 的 `AIMessage` 或 `Command`。B4.run `0.15.8` 的兼容依赖线为 `langchain 1.5.12`、`@langchain/core 1.2.18`、`@langchain/langgraph 1.4.17`、`@langchain/openai 1.5.13` 和 `@langchain/langgraph-checkpoint 1.1.5`。如果 npm workspace 把这些包提升到更新的 1.6/1.7 版本，模型普通回复可能仍正常，但流式工具调用会报 `Invalid response from "wrapModelCall" ... expected AIMessage or Command, got object`。根目录 `package.json` 和 `package-lock.json` 已锁定上述版本；离线构建使用 `npm ci --install-strategy=nested`，避免 Web 端 CopilotKit 的新版本依赖污染 B4 后端运行时。

## AFSIM 运行工程

`测试223` 用于生成任务规划场景，产物包括 XML 和地图所用的结构化数据。运行器读取已保存的结构化场景数据，再生成供 AFSIM 校验和运行的 WSF 工程。

每轮审批通过后，后端在 `scenarios/<版本>/runs/<本轮>/` 生成多文件 WSF 工程。入口 `scenario.txt` 按顺序引用 `platforms/types.txt`、`scenario/deployment.txt` 和 `config/run.txt`。同一目录保留 `manifest.json` 和该轮日志。清单中的输入 SHA-256 覆盖四个文件的路径与内容。

设置 `AFSIM_SCENARIO_OUTPUT_DIR` 后，本轮工程也会随运行记录导出，校验失败时仍可查看工程和校验日志。用 AFSIM 打开导出文件时保留其子目录结构。

明确原地待命的平台保存为固定位置，运行工程使用单个位置声明。移动路线在运行审批后的 WSF 生成阶段，按脚本实际写出的坐标精度检查相邻航点。发现重合时返回平台和航点序号，便于修订规划场景。
