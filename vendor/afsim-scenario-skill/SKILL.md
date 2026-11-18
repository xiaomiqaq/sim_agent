---
name: afsim-scenario-project
description: 根据结构化的想定输入（部署、区域、任务描述），复制“测试223”场景工程模板，只重写 models.xml 和 TrackLines/*.xml，其余文件和目录保持原样。用于 AFSIM 智能规划流程的第一步“想定生成”。触发词：生成场景工程、models.xml、TrackLines、测试223。
version: v0.1.0
version_date: 2026-10-26
---

# AFSIM 场景工程生成 Skill

把一个已经存在、可运行的场景工程当作模板，将用户在“想定生成”界面填写的内容写入：

- `models.xml`：动目标清单（平台、初始位置、速度、武器、载荷、模型、轨迹文件引用）。
- `TrackLines/*.xml`：平台航线；每个任务区域另外生成一条闭合的区域轨迹。

**其余文件和文件夹保持不变**（`aiohttpClient.py`、`aiopara.json`、`Areas/`、`Images/`、`Plots/` 等原样复制）。

## 快速开始

```powershell
python scripts/generate_scenario_project.py `
  --input examples/demo-input.json `
  --output C:\path\to\scenario_project `
  --force
```

只依赖 Python 3.9+ 标准库，不需要 lxml / pandas。Windows 控制台建议设置
`$env:PYTHONIOENCODING="utf-8"`，否则中文 JSON 输出可能在控制台显示为乱码（文件内容不受影响）。

输出：

```json
{
  "ok": true,
  "output": "C:\\path\\to\\scenario_project",
  "models": 3,
  "tracks": 5,
  "platformTracks": 3,
  "areaTracks": 2,
  "preservedFiles": 2,
  "checks": {
    "xmlParsed": true,
    "referencesValid": true,
    "templateFilesPreserved": true
  },
  "warnings": ["ship 平台暂无专用模型模板，暂用 F-18 模型，请按需替换"],
  "files": ["models.xml", "TrackLines/航线_歼-20 长机.xml", "..."]
}
```

失败时同样输出 JSON：`{"ok": false, "error": "...", "detail": "..."}`，进程退出码为 1。

## 输入

```json
{
  "sessionId": "s1",
  "title": "东海联合防空想定",
  "deployment": [
    {
      "side": "红方",
      "name": "歼-20 长机",
      "type": "J20_LEAD",
      "sensors": "有源相控阵雷达 / ESM",
      "weapons": "PL-15 ×4 / PL-10 ×2",
      "position": "31.20°N, 122.40°E / 8000 m"
    }
  ],
  "areas": [
    {
      "kind": "巡逻区",
      "name": "东海巡逻区 A",
      "position": "31.00°N, 122.50°E",
      "shape": "圆形",
      "size": "半径 60 km"
    }
  ],
  "task": "……"
}
```

- `position` 支持十进制 `31.20°N, 122.40°E / 8000 m`、`31.20n 122.40e` 和
  `31:12:00N 122:24:00E` 三种写法；`/ 海面` 表示高度 0。
- `areas[].shape` 支持圆形、矩形、多边形；多边形当前按外接矩形近似，并在 `warnings` 中提示。
- `task` 目前只作为外部记录保存在应用侧，不写入 XML（模板没有对应字段）。
- 缺少可解析位置时使用默认坐标（31.2N, 122.4E）并给出 warning。

## 输出工程规则

```text
<output>/
├─ models.xml                 # 重写：每个平台一个 <动目标>
├─ TrackLines/
│  ├─ 航线_<平台名>.xml        # 重写：每个平台一条 IP → TurnPoint → TARGET
│  └─ 区域_<区域名>.xml        # 重写：每个区域一条闭合区域轨迹
├─ aiohttpClient.py           # 原样复制
├─ aiopara.json               # 原样复制
├─ Areas/ BattleList/ ...     # 原样复制（包括空目录）
└─ ...
```

默认会删除模板 `TrackLines/` 下旧的 `.xml` 再写入新轨迹；如果希望保留模板旧航线，加
`--keep-existing-tracks`。

## 字段映射

| 输入 | XML 目标 | 规则 |
| --- | --- | --- |
| 平台名称 | `models.xml/场景信息/动目标/名称` | 空则用平台型号 |
| 阵营 | `TrackLines` 线路颜色 | 红 `(255,0,0)`，蓝 `(0,0,255)`，中立绿 |
| 平台位置 | `动目标/经度`、`纬度`、`高度` | 解析失败用默认坐标并 warning |
| 平台类型 | 模型选择 | 预警/运输用 E-2C 模板，其余用 F-18 模板；舰船/地面暂无专用模板，warning |
| 武器资源 | `武器类型`、`武器数量` | 取第一项名称；`×N` 求和 |
| 传感器资源 | `光电载荷` | 含 光电/EO/IR/红外/SAR 时为 1 |
| 平台名称/类型 | `有人无人` | 含 无人/UAV/drone 时为“无人”，否则“有人” |
| 平台位置 | `TrackLines/.../keyPoint` | IP 起点 |
| 区域中心 | 平台航线最后一点 | TARGET，`text` 为区域名 |
| 区域几何 | `TrackLines/区域_*.xml` | 圆形 16 点、矩形 4 点、闭合 |
| 平台名称 | `轨迹文件地址` | `TrackLines/航线_<平台名>.xml` |
| 会话 ID + 序号 | `ID` / `route_{uuid}` | UUID5，重复生成保持稳定 |

## 模板

- 默认模板：`templates/测试223`
- 可用 `--template <dir>` 指向其他同构工程；至少需要 `models.xml` 和
  `TrackLines/绥中测试.xml`（用于继承线路样式与 keyPoint 属性顺序）。
- 工程复制完成后只写 `models.xml` 与 `TrackLines/*.xml`，不会修改其他文件。
- 生成后会重新解析所有写出的 XML、检查每个动目标的轨迹引用、比对非目标文件与模板的
  SHA256；任一项不通过即报错。

## 与应用集成

DSH Host 工具调用本脚本生成场景。

## 已知限制

- 舰船/地面平台没有专用模型模板，当前克隆 F-18 的 `模型地址/图片地址`，需要按现场模型库替换。
- `绑定区域ID`、`光电载荷` 等字段的含义来自模板观察，未做业务校验。
- 区域轨迹是用于画线的闭合折线，不等同于仿真中的“区域”对象；如果现场格式有专门的区域文件，需要扩展脚本。
- 任务规划（阶段、任务、时间窗）暂未写入 XML；等模板出现对应字段后再扩展。
- 模板中的 `模型地址/图片地址` 是现场绝对路径，脚本不会验证这些资源是否存在。
