# 持久化格式快照

2026-12-25 核对独立 Python 服务。下表使用本仓库的默认数据目录。见[历史读写](../deep_agent/history.py)与[工程存储](../deep_agent/storage.py)。

| 存储 | 格式或位置 |
| --- | --- |
| LangGraph 检查点 | `server/.deep-agent/graph.sqlite`，由 AsyncSqliteSaver 管理 |
| 界面历史 | `server/.deep-agent/events.sqlite`，threads 保存消息、审批和响应格式，turns 记录每轮事件 |
| 旧版会话与检查点 | `server/.b4/threads.sqlite`、`server/.b4/checkpoints.sqlite`，按归属读取最新 B4 0.15.8 JSON 检查点，仅永久清理时删除对应记录 |
| 工程删除标记 | `server/.b4/project-deletions/<threadId>.json`，用于拦截重建与中断重试 |
| 线程状态接口 | `project` 为可空对象，初始值为 `null` |
| 工程工作区 | `projects/<ownerKey>/<threadId>/project.json`，版本化产物也归属工程路径 |
| 展示元数据 | 工程目录的 `metadata/<版本>.json`，使用 `sceneRef` 和 `planSceneRef` 引用，见[数据说明](scene-views.md) |
| Owner 私有区 | `private/<ownerKey>/…` |
| 浏览器工程索引 | `afsim-planner-projects-v1` 保存列表和自定义名称，`afsim-planner-thread-v1` 保存当前会话 ID |
| 浏览器地图设置 | Local Storage 键 `afsim-planner-ui-settings-v1` |

`ownerKey` 为 principal ID 的 SHA-256 十六进制摘要前 16 个字符，缺省身份使用 `local`。工程 ID 来自当前 thread。快照包括 `projectId`、`title`、`stage`、`scene`、`plan`、`scenarioId`、`scenarioPath`、`planPath`、`runs`、`iterations` 和 `updatedAt`。写入时校验工程 ID 并刷新时间戳，线程状态接口读取工作区当前快照。旧轮次可以缺少规划快照。


工程列表保存在当前浏览器，工作台通过线程状态和历史事件恢复界面，工具从工作区读取工程快照和各版本文件。恢复演练应分别核对这三处数据。详见[功能文档](features.md#数据与部署)和[验证计划](validation.md)。
