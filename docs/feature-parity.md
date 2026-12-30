# 旧版功能迁移对照表

本表保留旧版入口和迁移出处。按编号查看[需求与验收条件](requirements.md)及[当前功能状态](features.md)。旧版组件仅供比对，运行时无需加载 DSH。阶段安排见[迁移计划](migration-plan.md)。

| 旧版范围 | 参考入口 | 对应功能 |
| --- | --- | --- |
| 运行时与会话 | `dsh_plugin/afsim-planner-dsh`、`b4run-playground`、`project-api.js`、`project-store.js`、`project-session.js` | [R01–R03](features.md#工程与对话)、[R15](features.md#扩展功能) |
| 原 B4.run 后端 | `server/src` 和 B4 0.15.8 SQLite → [Python 独立服务](../deep_agent/README.md)，保留前端 AG-UI、活动卡和审批协议 | [R19](features.md#数据与部署) |
| 对话与活动 | DSH eventSource UI、B4 AG-UI activity | [R03](features.md#工程与对话) |
| 初始态势、模板与地图 | DSH Client、MapLibre、`generate_scenario_project.py`、`models.xml`、`TrackLines` | [R04–R05](features.md#五步工作流)、[R15](features.md#扩展功能) |
| 规划与版本转换 | `afsim_save_plan`、project API、IMPL2 K2 | [R06](features.md#五步工作流)、[R16](features.md#扩展功能) |
| 运行与审计 | IMPL2 K3、`generate_wsf_scenario.py` | [R07](features.md#五步工作流)、[R11](features.md#数据与部署) |
| 分析与迭代 | `parse_run_output.py`、`afsim_analyze_objectives`、SQLite `iterations` | [R08–R09](features.md#五步工作流) |
| 数据隔离、恢复与交付 | AGENTS.md、工作区与会话存储、离线部署脚本 | [R10–R13](features.md#数据与部署) |
| 私有知识库 | SQLite `kb_blue_force`、K5 | [R17](features.md#扩展功能) |
| 模型设置和 MCP | DSH 模型设置与原生 MCP 配置 | [R14](features.md#数据与部署)、[R18](features.md#扩展功能) |

## 历史变更与参考材料

R04 的新工程由 [afsim-agent](afsim-agent.md) 直接写入 WSF 文件并保存版本。原 XML 工具已从 B4 注册目录移除，仅保留回归测试夹具。结构化预览和历史版本读取仍可用。

2026-11-17: Added explicit historical-error marking on checkpoint replay and native v2 provider error handling. Refreshing a conversation retains past failed turns without re-reporting them as current failures; new run/connection failures remain visible. Regression checks: `node --experimental-strip-types --test test/replay-errors.test.mjs`.

2026-12-08: Added a pinned-runtime compatibility regression for GLM
reasoning-first OpenAI-compatible streams and made simulation selection
explicit through path-free `scenarioId` values. Regression checks:
`node --import tsx --test test/b4-provider-message-compat.test.mjs test/afsim-route-validation.test.mjs test/scenario-generation.test.mjs`.

2026-12-08: Added structured route waypoints, exact `targetArea` selection,
weapon-independent platform classification and a read-only `previewScenario`
tool. Scenario previews now exercise the same renderer without creating a
version, exporting files or replacing the current project scene. Regression
coverage is in `test/scenario-generation.test.mjs`.

Previously `vendor/afsim-scenario-skill/` held the original XML generators, run-output parser, reference docs, demo input and the `测试223` planning-scene XML template; that duplicate directory has been removed after migration. The active WSF authoring Skill now lives solely in `skills/afsim-generate/` as an independent Git submodule. Track source mappings here and implementation status in [the feature document](features.md).
