# AFSIM Planner（Python Deep Agents）

[需求文档](docs/requirements.md) · [功能文档](docs/features.md) · [文档索引](docs/README.md)

AFSIM Planner 提供对话、地图和工程记录。独立后端使用 Python 3.13.12、FastAPI、Deep Agents 和 LangGraph SQLite。Web 工作台使用 Node.js 24、npm 11、Next.js、React 和 CopilotKit。后端可[单独安装和运行](deep_agent/README.md)。

## 根目录说明

| 文件夹 | 作用 |
| --- | --- |
| `web/` | Web 工作台。包含对话、地图、项目切换、各工作流页面，以及转发后端请求的 Next.js API。 |
| [deep_agent/](deep_agent/README.md) | Python 智能体、AG-UI 接口、领域工具、锁定的依赖和端到端接口测试。 |
| `server/` | 保留旧版源码与本机数据。Python 默认沿用此处配置、工作区和历史记录，无需启动 B4.run。 |
| `docs/` | 统一维护需求、功能、架构、持久化、测试和迁移资料。 |
| `test/` | 自动化回归测试，覆盖对话历史重放和规划、场景导出。 |
| `skills/afsim-generate/` | 唯一的 AFSIM WSF Skill（独立 Git submodule，与主仓库版本隔离）。 |
| `node_modules/` | npm 安装生成的本地依赖，由 `package.json` 和 `package-lock.json` 管理。 |
| `var/` | 本机运行期间使用的目录，例如 Windows 服务的启动日志。 |
| `.git/` | Git 生成的本地仓库元数据，保存提交、分支和索引。 |

根目录的 `package.json` 定义 npm 工作区和常用命令，`package-lock.json` 锁定依赖，`AGENTS.md` 记录仓库维护约定。`.gitignore` 排除本机凭据、运行日志、用户工程数据和构建缓存。

## 工作流与当前状态

工作台覆盖初始态势、任务规划、运行想定、结果分析和策略修改五个阶段。真实 AFSIM 运行、输出分析及完整流程仍待端到端验收。各阶段的[验收条件](docs/requirements.md#五步工作流)和[实际支持范围](docs/features.md#五步工作流)按需求编号对应。

## 开发者打包与部署

仓库位置为 `C:\Users\13766\projects\afsim_agent`。构建和部署脚本都放在 `deploy/`，目标环境是 Windows 11。

### 1. Windows 本机构建

在 PowerShell 中执行：

```powershell
cd C:\Users\13766\projects\afsim_agent
npm ci
uv sync --project deep_agent --locked
.\deploy\build-windows.ps1
```

也可以使用：

```powershell
npm run build:windows
```

脚本会同步 Python 依赖、执行检查并构建前端。

### 2. Windows 启动

在 PowerShell 中启动前后端：

```powershell
cd C:\Users\13766\projects\afsim_agent
.\deploy\start-windows.ps1
```

未找到新旧配置时，首次启动会创建 `deep_agent\.env`。日志和进程号保存在 `.run` 目录。

在 Windows 浏览器访问 <http://127.0.0.1:3011/>。健康检查：

```powershell
.\deploy\healthcheck-windows.ps1
```

停止服务：

```powershell
.\deploy\stop-windows.ps1
```

完整配置项和目标机操作说明见 [部署说明](deploy/部署说明.md)。

## 本机开发启动

首次安装先执行 `npm ci` 和 `uv sync --project deep_agent --locked`。在两个 PowerShell 窗口分别启动前后端。

```powershell
uv run --project deep_agent --locked python -m deep_agent
```

另一个窗口执行：

```powershell
npm run dev:web
```

打开 [AFSIM Planner 工作台](http://127.0.0.1:3011)。如需运行生产构建，可执行 `npm run build --workspace web -- --webpack`，随后执行 `npm run start --workspace web`。前端默认连接本机的 `3003` 端口。后端地址有变化时，可在 `web/.env.local` 中设置 `B4_SERVER_URL`，然后重启前端。

## 后端配置

新部署参考 [deep_agent/.env.example](deep_agent/.env.example)，在 `deep_agent/.env` 配置。已有 `server/.env` 可继续使用，配置优先级见[后端说明](deep_agent/README.md)。

| 配置项 | 填写方式 |
| --- | --- |
| `AFSIM_PLAN_OUTPUT_DIR` | Windows 规划导出目录，可以留空。 |
| `AFSIM_SCENARIO_OUTPUT_DIR` | Windows 场景导出目录，可以留空。 |
| `AFSIM_MISSION_EXE` | AFSIM Windows 主程序完整路径，例如 `C:\AFSIM\bin\mission.exe`。 |
| `AFSIM_SCENARIO_CHECK_EXE` | 可选的 Windows 场景检查程序完整路径。 |
| `AFSIM_MODEL` | 模型 ID，兼容 `B4_MODEL`，默认 `gpt-5-mini`。 |
| `AFSIM_DATA_DIR` | 可选数据根目录。现有前端的本机永久清理依赖默认 `server` 目录。 |
| `OPENAI_BASE_URL` | OpenAI 兼容接口的基础地址，留空时使用 SDK 默认地址。自定义服务需支持模型工具调用。 |
| `OPENAI_API_KEY` | 云端接口填写真实 API Key；本地且不鉴权的兼容接口可以留空。 |

两个导出目录需提前创建，填写 Windows 绝对路径，例如 `C:\Users\13766\Documents\PlannerExports`。设置仅对新保存的版本生效。规划和场景在数据目录的 `workspace` 下保存原件，并按 `projects/<owner>/<thread>/<类型>/<版本>/` 导出副本。活动卡片会显示导出位置或失败原因。

## Skill 子模块管理

项目唯一的 AFSIM Skill 位于 `skills/afsim-generate/`，以独立 Git submodule 维护（默认指向本机 bare 仓库 `C:/Users/13766/projects/afsim-generate-skill.git`，可通过 `AFSIM_SKILL_DIR` 环境变量覆盖）。

拉取或初始化子模块（使用本机 `file` 协议地址时需允许 file 协议）：

```powershell
git -c protocol.file.allow=always submodule update --init --recursive
```

后续迁移到 GitHub 远端仓库后：

```powershell
git -C skills/afsim-generate remote set-url origin https://github.com/<you>/<skill-repo>.git
git -C skills/afsim-generate push -u origin main
git submodule set-url skills/afsim-generate https://github.com/<you>/<skill-repo>.git
git submodule sync
```

## 延伸阅读

- [文档索引与维护方式](docs/README.md)
- [系统架构](docs/architecture.md)
- [旧版迁移对照表](docs/feature-parity.md)
- [迁移计划](docs/migration-plan.md)
