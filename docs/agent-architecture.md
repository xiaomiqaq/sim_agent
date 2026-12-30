# Agent 架构

本项目围绕**“态势 Meta-data → 外部 MCP 策略规划 → AFSIM 仿真工程编写与自动运行 → 独立结果分析 → 多轮策略迭代”**构建多 Agent 协同闭环。

## 执行顺序

```text
主 Agent（管理者：维护目标、阶段、轮次、当前策略）
  └─ createMetadata / updateMetadata 保存权威场景 Meta-data（sceneRef）
      └─ MapLibre 工作台读取权威 Meta-data 显示平台、航线、区域与交战方案
          └─ planner-agent 读取 Meta-data 与历史分析，通过通用 MCP 规划系统生成策略并同步更新 Meta-data
              └─ afsim-agent（内部可委派 afsim-reference 查 docs / demos / modules）
                  └─ 编写模块化多文件 WSF（优先 WSF_SCRIPT_PROCESSOR）→ 静态与模块要求校验 → 直接运行 mission.exe（含语法检查）
                      └─ analysis-agent 读取事件与日志，判定策略是否达成目标，输出根因与建议
                          └─ 若未达成目标且未达自动轮次上限，主 Agent 携带建议驱动下一轮 planner-agent 重规划
```

## 职责边界

- **主 Agent**：管理者角色，通过 `getProjectState` / `createMetadata` / `updateMetadata` 维护任务目标、阶段、迭代轮次和当前策略；调度四大子 Agent 并归纳结果。单次用户请求默认最多连续自动迭代 `AFSIM_MAX_AUTO_ROUNDS`（默认 3）轮。
- **planner-agent**：策略规划专家，结合态势与历史轮次失败原因，发现并调用配置的外部 MCP 规划工具（支持单工具指定或自动发现全部只读工具），保存版本化策略并同步派生新版 Meta-data，使 MapLibre 立即展示规划后态势。
- **afsim-agent**：AFSIM 工程师，按主 Agent 指令编写模块化多文件 WSF 工程，动态逻辑优先使用 `WSF_SCRIPT_PROCESSOR`。不熟悉官方语法时调用隔离上下文的 `afsim-reference`（支持 `docs`、`demos`、`modules`）；使用自研插件能力时通过 `read_module` 按需读取参数 Schema 与配置说明。写完后经静态/对齐/模块要求校验并直接调用 `mission.exe`（由 `mission.exe` 统一完成语法检查与仿真执行；单次委派最多 3 次运行尝试）。安全边界禁止 `file_path`、`FileIO`、`System` 及工程外路径逃逸。
- **模块注册中心（Module Registry）**：[module_registry.py](../deep_agent/module_registry.py) 管理 `deep_agent/afsim_modules/`（及 `AFSIM_MODULES_DIRS`）下的模块知识包（`manifest.json` + `guide.md` + `examples/*.txt`），按 `mtime` 免重启刷新，向不同 Agent 按角色投影最小目录，提供官方重名冲突预警、报错自动附排错提示及 Level 3 适配器分发（当前内置 `c100217.sensor_coverage` 插件模块）。
- **analysis-agent**：独立仿真分析专家，只读读取当轮策略、目标、事件统计以及 `events.evt` / `stdout.log` / `stderr.log`，给出结构化判定（`met` / `partial` / `not_met` / `failed`）、失败根因、逐项目标证据与下轮优化建议，持久化到对应轮次卡片并通知主 Agent 是否开启下一轮迭代。

## 数据权威关系

`createMetadata` 与增量更新工具 `updateMetadata` 维护不可变的权威 Meta-data 版本（`sceneRef` 及 `parentSceneRef` 派生链）。MapLibre、外部规划 MCP 与 `afsim-agent` 均以最新权威 Meta-data 为真源派生各自视图；AFSIM 无法完整表达的元数据字段不强行写入 WSF，原始版本保持完整。

运行默认自动执行 `mission.exe`（保留取消与超时机制）；如需切回人工审批模式，可配置 `AFSIM_REQUIRE_RUN_APPROVAL=1`。有关需求状态与验证证据见[功能文档](features.md)。
