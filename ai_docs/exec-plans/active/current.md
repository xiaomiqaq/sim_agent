# 当前验证计划

从仓库根目录执行以下检查。启动和环境设置见 [根 README](../../../README.md)。

```powershell
npm run check
node --experimental-strip-types --test test/replay-errors.test.mjs
```

人工联调使用测试 thread。检查双 thread 切换、刷新后状态恢复、地图设置恢复，以及已有失败消息在重放时保留历史记录且不会触发当前错误提示。再检查新发生的请求错误能出现在当前提示中。

[功能对照表](../../../docs/feature-parity.md) 记录了重放错误回归用例，现有材料仍缺一份完整的 Windows 端到端验收记录。关闭迁移条目前，记录运行环境、步骤、结果与可复核证据。其余迁移阶段见 [迁移计划](../../../docs/migration-plan.md)。

