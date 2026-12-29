# R23  MCP 接入与 AFSIM 定时采样实验

这个示例用一个固定观测站学习仿真时钟、更新间隔和多文件工程。默认向本地 MCP 子进程提交 61 秒、6 次采样，得到 10 秒间隔。预期时刻为 10、20、30、40、50、60 秒，首尾时刻不计入。真实采样结果需要另行批准运行才能得到。

## 在工作台配置 MCP（R18）

在左侧栏点击「配置」，选择「MCP」。该连接用于规划 Agent，支持一个外部只读 MCP 规划工具。设置对同一数据目录内的所有工程生效。定时采样实验另用 `plan_sampling` 工具。仅支持本机单用户工作台，使用内部鉴权或远程后端时不开放管理接口。

1. 选择「本地示例」使用随包的 stdio 规划器，或选择「外部服务」填写 Streamable HTTP 地址、工具名与可选 Bearer 令牌。选择「停用」可暂停调用并保留已保存的连接信息。
2. 点击「测试连接」使用当前表单执行 MCP 初始化、按名称发现规划工具并读取其 JSON Schema。测试不会调用规划工具或保存配置。
3. 点击「保存配置」后从下一次 MCP 请求开始生效。关闭或切换页签会丢弃未保存的修改。外部服务地址变化时不沿用旧令牌。地址不变时令牌留空表示保留，可勾选清除后保存。
4. 点击「恢复环境配置」并确认，可移除工作台配置并重新采用后端启动时的环境配置。若手动更改了环境文件，需要重启后端。

工作台配置位于数据根目录的 `.deep-agent/mcp.json`，优先于环境变量，对使用同一目录的命令行也生效。Windows 用当前后端账户的 DPAPI 保护新输入的令牌，接口仅返回是否已配置。其他系统请通过环境变量提供令牌。切换运行账户后可能需要重新填写令牌。

## 不使用模型验证

在仓库根目录用 PowerShell 执行。下面的临时环境变量仅影响当前窗口。如果已有工作台配置，请先选择本地示例并保存，或使用独立的临时数据目录。先确认本机已安装 AFSIM，并能从 PATH 找到校验器。

```powershell
uv sync --project deep_agent --locked
$env:AFSIM_MCP_MODE = "demo"
$env:AFSIM_SCENARIO_CHECK_EXE = (Get-Command scenario_check.exe -ErrorAction Stop).Source
.\deep_agent\.venv\Scripts\python.exe -m deep_agent.planner_mcp --sample
.\deep_agent\.venv\Scripts\python.exe -m deep_agent.sampling --seconds 61 --count 6 --save
```

去掉 `--save` 只预览。生成命令不启动 mission.exe。只允许用完整路径指定 `scenario_check.exe`。没有配置时明确返回 `check.status=not_configured`，校验失败不保存新版本。CLI 使用独立的 `sampling-clock-study` 工程，输出的 `entry` 是入口文件路径，手动打开时保留子目录。

在工作台中先保存带有固定站点和采样目标的 Meta-data，再让 planner-agent 按 MCP 工具 schema 调用采样规划服务，最后让 afsim-agent 根据已保存 Meta-data 和计划写入 WSF。AFSIM 工程保存后单独做语法检查，运行审批与语法校验相互独立。采样 CLI 示例保留为独立工具。

## 外部规划服务

除工作台外，也可以在 `deep_agent/.env` 配置并重启服务。示例地址需要替换，密钥只存服务端。远端使用 HTTPS，明文 HTTP 仅允许回环地址。采用 Streamable HTTP，服务端需实现下面的只读工具契约。

```dotenv
AFSIM_MCP_MODE=http
AFSIM_MCP_URL=https://planner.example.com/mcp
AFSIM_MCP_TOOL=plan_project
AFSIM_MCP_SAMPLING_TOOL=plan_sampling
AFSIM_MCP_TOKEN=
```

规划 Agent 先用指定工具的输入 schema 发现调用参数，再把场景元数据和中性技术学习目标映射到 schema 允许的字段中。调用前会在本地再次校验 JSON Schema，输入限制为 64 KiB，返回限制为 256 KiB。工具不能声明为可写。错误会展示给 Agent，不能靠模型自行声称 MCP 已成功。

本地 `plan_project` 是中性学习规划示例。独立采样实验使用 `AFSIM_MCP_SAMPLING_TOOL` 指定 `plan_sampling`，其输入是 `durationSeconds` 和 `sampleCount`，输出是 `intervalSeconds`。项目场景不会发送给采样工具。远端规划工具会收到 Agent 按其 schema 选取的场景元数据。没有匹配工具、超时或 schema 不合规时会停止，不自动切换到本地示例。配置 `off` 停用。

## 文件与边界

- `scenario.txt` 为入口，按顺序加载 `platforms/station.txt`、`scenario/site.txt` 和 `config/time.txt`。定时更新由 `WSF_SCRIPT_PROCESSOR` 负责。
- `sampling.json` 记录采样计划、输入 SHA-256 和校验结果。地图读取与计划绑定的场景版本。
- 通用规划工具字段按运行时发现的 MCP JSON Schema 核对。采样实验继续使用独立的固定站点采样契约。
- 本地验证覆盖独立 stdio 进程、回环 HTTP、输入检查、保存与预览、模拟模型及 AFSIM 2.9 校验器。没有实际执行仿真，也没有访问生产 MCP 服务。

```powershell
.\deep_agent\.venv\Scripts\python.exe -m unittest deep_agent.test_planner_mcp deep_agent.test_sampling
node --test deep_agent/gateway.test.mjs
.\deep_agent\.venv\Scripts\python.exe -m unittest deep_agent.test_mcp_config
node --import tsx --test test/mcp-settings.test.mjs
```
