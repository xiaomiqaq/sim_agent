# 验证计划

[文档索引](README.md) · [需求文档](requirements.md) · [功能与验证记录](features.md#验证记录) · [迁移计划](migration-plan.md)

## 自动化检查

环境与启动方法见[仓库说明](../README.md)。安装依赖后在 Windows PowerShell 中从仓库根目录执行。部分测试创建临时工程，AFSIM 真实运行测试需要本机安装可用的 Windows 版本和许可证。

```bash
npm run check
uv sync --project deep_agent --locked
npm run test:deep-agent
node --import tsx --test test/*.test.mjs
```

| 需求 | 可单独复查的测试文件 | 检查范围 |
| --- | --- | --- |
| R02 | [工程清理](../test/project-deletion.test.mjs) | 目标隔离、运行冲突、失败重试和服务目录校验，使用模拟后端 |
| R03 | [错误重放](../test/replay-errors.test.mjs) · [消息兼容](../test/b4-provider-message-compat.test.mjs) | 历史标记、实时错误、请求认证与取消、消息角色和工具调用 |
| R04、R10 | [场景生成](../test/scenario-generation.test.mjs) · [导出](../test/artifact-export.test.mjs) | 合成 XML、空场景、快照、预览无写入和导出副本隔离 |
| R07、R11 | [输入校验](../test/afsim-route-validation.test.mjs) · [Windows 互操作](../test/afsim-runner-windows.test.mjs) | 输入拒绝、路径转换、记录回写。互操作测试只验证进程与文件流转 |
| R19 | [独立启动与 Python 回归](../deep_agent/test_backend.py) · [Deep Agents 接口集成](../deep_agent/gateway.test.mjs) | 合成工程，真实 Python 图、FastAPI、SQLite 和 Web 的 AG-UI 客户端，模型和仿真程序使用测试替身。 |

## 人工核对

使用独立测试目录、合成数据和两个测试会话。在[功能文档](features.md)对应编号下记录结果，不能用检查脚本存在或构建成功代替实机验收。

| 需求 | 核对方法 |
| --- | --- |
| R01–R03 | 交替切换两个工程并刷新，核对标题、阶段和对话。保留历史失败记录并触发一次新错误，确认仅新错误出现当前提示。分别核对移出列表与清理数据。 |
| R04–R06 | 比较预览前后的版本目录和快照。保存两版合成数据，检查旧版未改变、最新摘要可恢复。断开地图服务并刷新，检查离线显示和设置。 |
| R07–R09、R11 | 用受控测试进程核对拒绝审批、超时、取消及失败记录。比较两轮快照，检查无历史计划时的展示，核对日志与清单。真实环境另行记录验收结果。 |
| R10、R12 | 在测试目录模拟导出不可写、工程读取异常和网络中断。核对原件、错误提示及恢复后的工程内容。 |
| R13、R14 | 记录 Windows-only 部署结果。在隔离副本中演练升级和回退，逐项对照[持久化数据](db-schema.md)，检查配置异常提示。 |

## 验收记录格式

记录需求编号、版本或提交、日期、运行环境、前置条件、命令或操作步骤、预期与实际结果、证据位置和未覆盖项。完整 Windows 端到端验收仍需补齐。
