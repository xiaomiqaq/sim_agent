# 持久化格式快照

2026-11-18 按源码人工核对。B4 SQLite checkpoint 由框架管理，应用层状态 schema 在 [state.ts](../../server/src/app/afsim/state.ts)，工程快照定义在 [project-store.ts](../../server/src/lib/project-store.ts)。

| 存储 | 格式或位置 |
| --- | --- |
| B4 checkpoint | `project` 为可空对象，初始值为 `null` |
| B4 工作区 | `projects/<ownerKey>/<threadId>/project.json`，版本化产物也归属工程路径 |
| Owner 私有区 | `private/<ownerKey>/…` |
| 浏览器地图设置 | Local Storage 键 `afsim-planner-ui-settings-v1` |

`ownerKey` 为 principal ID 的 SHA-256 十六进制摘要前 16 个字符，缺省身份使用 `local`。工程 ID 来自当前 thread。快照包括 `projectId`、`title`、`stage`、`scene`、`plan`、`scenarioPath`、`planPath`、`runs`、`iterations` 和 `updatedAt`。写入时校验工程 ID 并刷新时间戳，同时返回用于更新 checkpoint 的状态补丁。旧轮次可以缺少规划快照。

