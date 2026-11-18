# b4run 工程文档

源码核对日期为 2026-11-18。仓库入口见 [README](../README.md)，维护约束见 [AGENTS.md](../AGENTS.md)。

| 文档 | 内容 |
| --- | --- |
| [运行时与代码入口](design-docs/runtime.md) | Web、B4 服务和工程状态的职责 |
| [五步工作流](product-specs/workflow.md) | 界面、状态恢复和验收边界 |
| [数据格式快照](generated/db-schema.md) | Checkpoint、工程快照和浏览器设置 |
| [当前验证计划](exec-plans/active/current.md) | 本地检查、人工验证和待补证据 |

现有 [架构说明](../docs/architecture.md)、[功能对照表](../docs/feature-parity.md) 和 [迁移计划](../docs/migration-plan.md) 分别维护设计、迁移差距和阶段目标。修改接口或持久化时同步更新对应文档。验收记录应注明日期、环境、执行命令和观察结果。使用合成数据，避免记录凭据或用户数据。

