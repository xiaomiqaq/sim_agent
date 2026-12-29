# afsim-agent 工程写入说明

工作流按阶段执行。主 Agent 先调用 `createMetadata` 保存版本化场景元数据，现有前端轮询工程状态并把元数据绘制到 MapLibre。然后主 Agent 委派 `planner-agent`。它读取当前 `sceneRef`，发现 MCP 规划工具的输入 JSON Schema，调用工具并保存结构化计划。只有规划版本关联当前 `sceneRef` 后，主 Agent 才能委派 `afsim-agent`。

`afsim-agent` 是 Python Deep Agents 后端中的专用 AFSIM 源码作者。它先用 `read_metadata` 读取权威场景和计划，再在当前 owner 和 thread 的临时草稿中操作文件，最后通过 `finish_project` 发布不可变版本。

## 可用操作

- `write_file` 创建或替换草稿中的 `.txt`、`.wsf`、`.inc` 或 `.md` 文件
- `read_file` 和 `edit_file` 检查或修改已经写入的内容
- `list_files` 列出当前草稿中的文件
- `remove_file` 删除尚未发布的草稿文件
- `load_version` 将同一工程的 `wsf-...` 版本复制到新草稿后进行修订
- `lookup_reference` 请求只读资料检索 Agent 查询 `afsim_doc` 或 `afsim_demo`
- `read_metadata` 读取主 Agent 保存的场景元数据和当前计划
- `finish_project` 检查静态 include 图并保存源码摘要和校验回执

文件路径只能是草稿根目录下的相对路径。作者不能访问宿主机路径、凭据或其他工程，也不能启动 `mission.exe`。每次保存都会创建新的版本，旧版本保持不变。

入口文件固定为 `scenario.txt`。每行使用一条 `include` 或 `include_once`，路径相对于工程根目录。入口应直接或间接引用所有源码文件，说明文档除外。工程最多 64 个文件，单个文件最多 128 KiB，总计最多 1 MiB。任务结束后清理临时草稿，未保存的修改不会带到下一轮。发布不会重写 Meta-data，场景版本记录其来源 `sceneRef` 和 `planPath`。

## 校验和运行

符合受控语法范围的白方固定站点和时钟工程会调用管理员配置的 `scenario_check.exe`。其他语法会返回 `source_only` 并保存源码，回执会说明跳过校验的原因。保存本身不代表 AFSIM 已经运行。

校验器由 `AFSIM_SCENARIO_CHECK_EXE` 指定，Windows 支持盘符绝对路径和已有的 `/mnt/c/...` 路径。未配置时，符合校验范围的工程标记为 `not_configured`。校验成功返回 `passed`。校验失败时，作者可在同一任务中修复草稿，当前工程版本保持不变。

运行仍由 `runScenario` 负责，必须使用保存回执中的 `scenarioId`，并经过现有人工审批。运行器会重新读取保存版本，检查源码摘要后再准备输入文件。

## 地图元数据

Meta-data 来自主 Agent 的 `createMetadata`，由 `sceneRef` 标识，元素记录在工程的 `metadata/` 目录中。地图读取该版本的数据。WSF 工程保存对元数据版本和规划文件的引用，源码工具不能传入另一份地图投影覆盖元数据。AFSIM 文件自身可表达的信息受其格式限制。

## R04 验证

[草稿测试](../deep_agent/test_authoring.py)覆盖工程隔离、静态引用、另存版本、摘要核验、并发保存与修改。使用模拟模型的 [AG-UI 测试](../deep_agent/gateway.test.mjs)覆盖主 Agent 委派、资料检索、文件写入、编辑、回执和审批恢复。运行阶段使用替代进程。
