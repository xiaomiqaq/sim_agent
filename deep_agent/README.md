# 独立 Python Agent 后端

从仓库根目录运行以下命令。后端由 FastAPI、Deep Agents 和 LangGraph 组成，运行时只需 Python 3.13.12 与锁定的依赖。

```powershell
uv sync --project deep_agent --locked
.\deep_agent\.venv\Scripts\python.exe -m deep_agent
```

如果已经安装 uv，也可以直接执行 `uv run --project deep_agent --locked python -m deep_agent`。默认监听 [127.0.0.1:3003](http://127.0.0.1:3003/healthz)。用 `--port 3004` 可更换端口。单机只启动一个进程，切换前先停止旧后端。

## 配置和数据

- 本仓库默认沿用 `server/.env` 和 `server/workspace`。Python 仅读取配置、模板、旧数据库和工程文件，不加载旧服务代码。`deep_agent/.env` 可覆盖原配置，进程环境变量优先级最高。模型可用 `AFSIM_MODEL` 或原 `B4_MODEL`，接口需支持 Chat Completions 流式输出和工具调用。见[配置示例](.env.example)。
- 单独复制 `deep_agent` 时，在其父目录执行上述命令。保留 Python 源码、`resources`、`pyproject.toml`、`uv.lock` 和 `.python-version`。无需复制虚拟环境、缓存、示例库或 Node 包。没有相邻的 `server` 时使用 `deep_agent/data`，可通过 `AFSIM_DATA_DIR` 指定数据目录。现有 Next 工程永久清理功能校验本机 `server` 目录指纹和包名。配套使用原前端时请保留默认目录和其中的 `package.json`。
- 升级前停服备份数据根目录中的 `workspace`、`.b4`、`.deep-agent` 和配置。Python 首次访问旧线程时验证归属并读取 B4 0.15.8 的最新 JSON 检查点，重建对话和工具记录。旧审批只恢复可核对的 `runScenario` 调用。包含其他并行工具的未决旧审批需在迁移前处理。旧库中已压缩的历史以及未进入消息的事件可能无法完整回放。
- 新检查点和界面历史保存在 `.deep-agent/graph.sqlite` 与 `.deep-agent/events.sqlite`。普通操作不回写旧会话库。用户明确选择永久清理时，同时清理对应的旧线程、检查点和写入记录，保留删除标记。旧后端看不到切换后的新消息，回退时应恢复同一时间点的备份。
- 仿真程序和校验程序路径仅来自管理员配置。仿真运行需 Windows 和已安装的 AFSIM。每次运行都需要用户批准，凭据、身份和输出目录不由模型提供。

## MCP 规划与场景生成

[工作流](../docs/afsim-agent.md)按“主 Agent 保存 Meta-data 并显示地图 → planner-agent 调用 MCP 保存规划 → afsim-agent 根据元数据和规划写入 WSF”执行。可在对话中说明场景和学习目标，再让 Agent 生成元数据、规划并编写工程。只有与当前 `sceneRef` 绑定的计划保存后，AFSIM Agent 才能发布工程。

[定时采样实验](../docs/mcp-sampling.md)提供本地 MCP、外部 Streamable HTTP、命令行生成和语法校验。新工程和采样实验都无需旧版模板。只读 XML 预览需要数据根目录的 `workspace/templates/测试223` 或本地已有的 `resources/测试223`。新提交不含该模板、用户资料和生成的想定。

## 本地学习资料

[资料检索说明](../docs/afsim-study.md)包含离线命令和示例。`afsim-reference` 子 Agent 默认将匹配片段交给配置的模型服务。设置 `AFSIM_REFERENCE_SEARCH=0` 后重启可关闭此功能。

## 接口与验证

| 路径 | 作用 |
| --- | --- |
| `GET /healthz`、`GET /readyz` | 服务可用性，返回 `runtime=python-deepagents` |
| `GET /agui/%2Fafsim%23agent` | 前端读取能力 |
| `POST /agui/%2Fafsim%23agent` | SSE 对话、工具、错误和审批恢复 |
| `GET /threads/{id}/state`、`GET /threads/{id}/events` | 工程快照、会话和历史事件 |
| `GET /threads/{id}/pending_interrupts`、`POST /threads/{id}/cancel` | 待审批信息与取消 |
| `GET /threads/{id}`、`DELETE /threads/{id}` | 会话状态和配合同源工程删除入口执行清理 |

纯 Python 回归可在仓库根目录执行 `uv run --project deep_agent --locked python -m unittest deep_agent.test_backend`。安装 Web 依赖后执行 `npm run test:deep-agent` 追加前端客户端兼容测试。它会启动隔离的 Python 进程和模拟模型服务，不访问实际工程或运行真实 AFSIM。见 [R19 测试记录](../docs/features.md#验证记录)。
