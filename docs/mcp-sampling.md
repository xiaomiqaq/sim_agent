# R23  MCP 接入与 AFSIM 定时采样实验

这个示例用一个固定观测站学习仿真时钟、更新间隔和多文件工程。默认向本地 MCP 子进程提交 61 秒、6 次采样，得到 10 秒间隔。预期时刻为 10、20、30、40、50、60 秒，首尾时刻不计入。真实采样结果需要另行批准运行才能得到。

## 在工作台配置 MCP（R18）

在左侧栏点击「配置」，选择「MCP」。当前版本只管理一个供定时采样实验使用的规划服务，设置对同一数据目录内的所有工程生效。仅支持本机单用户工作台，使用内部鉴权或远程后端时不开放管理接口。

1. 选择「本地示例」使用随包的 stdio 规划器，或选择「外部服务」填写 Streamable HTTP 地址、工具名与可选 Bearer 令牌。选择「停用」可暂停调用并保留已保存的连接信息。
2. 点击「测试连接」使用当前表单执行 MCP 初始化和工具声明检查。测试不会调用规划工具或保存配置。网络连通仍需满足下文中的工具契约。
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

在工作台中可以输入“请用 createSamplingLesson 生成并保存 61 秒采样 6 次的学习工程，只做语法校验”。此时使用当前工作台工程。采样场景和计划会成为新版本。运行审批与语法校验相互独立。

## 外部规划服务

除工作台外，也可以在 `deep_agent/.env` 配置并重启服务。示例地址需要替换，密钥只存服务端。远端使用 HTTPS，明文 HTTP 仅允许回环地址。采用 Streamable HTTP，服务端需实现下面的只读工具契约。

```dotenv
AFSIM_MCP_MODE=http
AFSIM_MCP_URL=https://planner.example.com/mcp
AFSIM_MCP_TOOL=plan_sampling
AFSIM_MCP_TOKEN=
```

| 字段 | 约束 |
| --- | --- |
| 输入 `durationSeconds` | 整数，2 至 3600 |
| 输入 `sampleCount` | 整数，1 至 60，且小于时长 |
| 结果 `structuredContent` | 仅包含正整数 `intervalSeconds`，按整秒间隔计算的采样次数必须与请求一致 |

`python -m deep_agent.planner_mcp` 只初始化并检查工具声明。加 `--sample` 才会调用指定工具。示例请求是 `{"durationSeconds":61,"sampleCount":6}`，示例结果是 `{"intervalSeconds":10}`。不发送项目内容、坐标、用户会话或模型凭据。没有匹配工具、超时或返回格式不合规时会停止，不自动切换到本地示例。配置 `off` 停用。

## 文件与边界

- `scenario.txt` 为入口，按顺序加载 `platforms/station.txt`、`scenario/site.txt` 和 `config/time.txt`。定时更新由 `WSF_SCRIPT_PROCESSOR` 负责。
- `sampling.json` 记录采样计划、输入 SHA-256 和校验结果。地图读取与计划绑定的场景版本。
- 当前契约只适用于定时采样。其他外部服务的字段和身份验证方式需要按实际接口核对。
- 本地验证覆盖独立 stdio 进程、回环 HTTP、输入检查、保存与预览、模拟模型及 AFSIM 2.9 校验器。没有实际执行仿真，也没有访问生产 MCP 服务。

```powershell
.\deep_agent\.venv\Scripts\python.exe -m unittest deep_agent.test_planner_mcp deep_agent.test_sampling
node --test deep_agent/gateway.test.mjs
.\deep_agent\.venv\Scripts\python.exe -m unittest deep_agent.test_mcp_config
node --import tsx --test test/mcp-settings.test.mjs
```
