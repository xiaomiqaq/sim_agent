# R22  本地 AFSIM 学习资料

## 直接查阅

在仓库根目录运行。查询过程只读取本机资料，不使用模型，也不需要启动后端。

```powershell
.\deep_agent\.venv\Scripts\python.exe -m deep_agent.references WSF_SCRIPT_PROCESSOR
.\deep_agent\.venv\Scripts\python.exe -m deep_agent.references "end_time" --source demos --context
```

默认显示最多 5 个文件的路径与首个匹配行，`--context` 追加少量原文。查询为大小写不敏感的字面匹配。使用文档中的英文关键字可以更快定位对应页面。

## 在工作台提问

可以在对话中输入“请让 afsim-reference 查阅本地文档，说明仿真时间单位，给出原文路径和行号，不保存或运行工程”。

主 Agent 通过 Deep Agents 的 `task` 工具委派问题。子 Agent 只有 `searchReference` 工具，使用单独的临时检查点，每个任务最多调用模型 5 次。检索结果含短摘录，交给配置的模型生成摘要。模型返回的引用仍需核对。主 Agent 保留原有工程工具，仿真审批机制不变。

**资料范围与隐私**  子 Agent 默认开启，模型服务能够看到被检索到的片段。若只允许本机处理资料，可将 `AFSIM_REFERENCE_SEARCH=0` 写入 `deep_agent/.env` 并重启后端，使用上面的离线命令，或将服务配置为本地模型。

文档优先使用 `deep_agent/afsim_doc/html/_sources`，没有该目录时查找 `afsim_doc` 内的文本。示例支持 `deep_agent/afsim_demos` 与 `deep_agent/afsim_demo`。仅检索 1 MiB 以内的 UTF-8 文本（.txt、.rst、.md）。跳过隐藏项、链接、日志文件和常见输出目录。进程只缓存文件名清单，新增文件后重启后端刷新清单。

## 核对

`python -m unittest deep_agent.test_references` 覆盖匹配顺序、行号、目录范围、文件限制和硬链接。禁止创建硬链接的环境会跳过相应用例。`node --test deep_agent/gateway.test.mjs` 在临时目录使用合成资料和模拟模型，验证子 Agent 的工具权限与上下文边界。
