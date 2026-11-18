# 运行时与代码入口

`web` 使用 Next.js 和 CopilotKit 渲染工作台。浏览器向同源 API 发请求，Next 在服务端转发到 B4 的 AG-UI 路由。B4 执行 Agent 和注册的类型化工具，并通过流事件和 checkpoint 向界面提供状态。项目工具读写 B4 的 `ctx.fs`，返回结构化结果和工程状态补丁。

| 入口 | 职责 |
| --- | --- |
| [CopilotKit 路由](<../../web/app/api/copilotkit/[...path]/route.ts>) | 转发 Agent 请求，集中处理上游配置 |
| [工作台](../../web/app/components/AfsimWorkbench.tsx) | 对话、工程切换与地图设置 |
| [阶段视图](../../web/app/components/WorkflowStageViews.tsx) | 展示各阶段的结构化状态 |
| [Agent 定义](../../server/src/app/afsim/index.ts) | 模型和工具注册 |
| [工程存储](../../server/src/lib/project-store.ts) | Thread ID 校验、工程路径、快照读写 |
| [认证](../../server/src/auth.ts) 与 [Thread 访问](../../server/src/thread-access.ts) | Principal 解析与 owner 访问策略 |

配置 `B4_INTERNAL_TOKEN` 时，上游服务验证内部令牌和 visitor 标识，visitor 映射为非管理员 principal。未配置令牌时使用本地管理员 principal，这一模式适用于本机开发。B4 配置对 `/afsim` 客户端转发属性只开放 `responseSchema`，工程身份来自可信上下文。详见 [B4 配置](../../server/b4.config.ts)。

启动流程见 [根 README](../../README.md)。`python_service/` 和 vendored Python 脚本保留作迁移参考，应用运行使用 Node.js。


## 工作台主题

根布局的 `dark` class 启用 CopilotKit v2 的深色样式，`data-b4-theme` 为 B4 活动组件指定深色主题。工作台与对话共享背景、表面、文字和强调色。主题变量及字体回退定义在 [workbench.css](../../web/app/styles/workbench.css)。升级 CopilotKit 时检查聊天背景、输入框、消息和活动卡片。
