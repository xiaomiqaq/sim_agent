# 传感器区域覆盖率分析（c100217.sensor_coverage）

## Overview

`c100217.sensor_coverage` 是面向 AFSIM 2.9.0 的自研插件模块（`C100217.dll`），用于在无图形界面的 `mission.exe` 运行期间，统计某个平台上的某个雷达或光电/红外传感器在指定时段内对**固定全局 WSF `zone`** 或 **矩形区域** 的有效扫描覆盖情况。

- **适用场景**：区域搜索覆盖率评估、巡逻航线/高度/传感器视场参数对比、首次覆盖时间评估。
- **不适用场景**：不计算目标探测概率（Pd）、不替代武器杀伤链分析；不能用 `detections` 或航迹数量替代覆盖率。
- **消歧提醒**：与 AFSIM 官方文档中的 `WSF_SENSOR_COVERAGE` / `WSF_ZONE_BASED_GRID` 语法完全不同，请勿混用；也不需要定义或实例化 `TARGET_PT` 虚拟网格目标平台。

## Configuration

推荐先写好平台、传感器、区域（如 `zones/zones.txt`）和 `scenario.txt`，然后调用 `afsim-agent` 的专用工具 `configure_sensor_coverage` 把 `sensor_coverage ... end_sensor_coverage` 块追加到 `scenario.txt` 末尾（修订已有工程时可用 `edit_file` 原地修改，每个工程最多允许一个配置块）。

关键参数（由运行时 `CoverageRequest` 动态生成完整 JSON Schema）：

| 参数 | 类型 | 单位 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `platform` | string | — | 必填 | WSF 中已定义的平台实例名（精确匹配） |
| `sensor` | string | — | 必填 | 该平台上的传感器实例名（精确匹配） |
| `zone` | string | — | 与矩形互斥 | 已有全局固定 WSF `zone` 名称（多边形/圆形/椭圆；命名区域优先用此项并省略四个矩形参数） |
| `center_latitude` | float | deg | 矩形模式必填 | 矩形区域中心纬度（-90 ~ 90） |
| `center_longitude` | float | deg | 矩形模式必填 | 矩形区域中心经度（-180 ~ 180） |
| `length_km` | float | km | 矩形模式必填 | 东西方向跨度（> 0） |
| `width_km` | float | km | 矩形模式必填 | 南北方向跨度（> 0） |
| `sample_height_m` | float | m | 必填 | 采样点离地高度 AGL（>= 0） |
| `latitude_interval_deg` | float | deg | `0.005` | 纬度采样网格间隔 |
| `longitude_interval_deg` | float | deg | `0.005` | 经度采样网格间隔 |
| `start_sec` | float | sec | `0` | 采样开始时间 |
| `stop_sec` | float | sec | 可选 | 采样结束时间（不得早于 `start_sec`） |
| `update_interval_sec` | float | sec | `1` | 采样周期 |

重要约束与避坑：
- **WSF_RADAR_SENSOR 必需**：`C100217.dll` 仅支持**雷达（`WSF_RADAR_SENSOR`）或光电/红外（EO/IR）**传感器，**不支持** `WSF_GEOMETRIC_SENSOR`（否则运行时会报错 `sensor_coverage: unsupported sensor category`）。推荐最少包含 `on`、`maximum_range`、`azimuth_field_of_view`、`elevation_field_of_view`、`one_m2_detect_range`、`transmitter { frequency ... power ... }` 和 `frame_time`。
- `zone` 与矩形四参数（`center_latitude` / `center_longitude` / `length_km` / `width_km`）二选一、互斥。
- 仅支持一个 `sensor_coverage` 块；修订时请用 `edit_file` 原地修改。
- 不要在 `mover WSF_AIR_MOVER` 内写 `speed`（`speed` 只能写在 `route` 航点行下）；平台位置用 `position`（不要写 `lat_lon_position`）；`random_seed` 必须是纯整数。
- `WSF_SENSOR_COVERAGE` / `TARGET_PT` 是官方模块的概念，本插件**不需要**它们。

## Output

仿真成功结束后，后端适配器会强制校验并读取本轮运行目录下的 `coverage.json` 和 `coverage.csv`，结果保存在 `run.summary.coverage`（同时记录相对路径 `coveragePath` 与 `coverageCsvPath`）。

| 输出字段 | 取值范围 / 单位 | 含义 |
| --- | --- | --- |
| `instantaneous_coverage` | `0.0 ~ 1.0` | 末次采样瞬时有效覆盖比例 |
| `cumulative_coverage` | `0.0 ~ 1.0` | 整个采样时段累计覆盖比例（>= 瞬时覆盖率） |
| `time_average_coverage` | `0.0 ~ 1.0` | 采样时段内时间平均覆盖比例 |
| `first_coverage_time_sec` | `sec` 或 `-1` | 首次实现有效覆盖的时间；`-1` 表示全程未覆盖 |
| `sample_count` | 整数 | 实际采样次数 |
| `grid_points` | 整数 | 有效采样网格点总数 |
| `zone` | string（可选） | 当使用 `zone` 模式时记录对应的全局区域名 |

判读规则：
- 若某轮要求 `area_coverage` 但 `summary.coverage` 缺失或运行状态为 `failed`，必须判定为失败/未验证，禁止用探测次数代替。
- 比例字段为 `0 ~ 1` 小数（如 `0.5972` 表示 `59.72%`）。

## Troubleshooting

1. **`Unknown command: sensor_coverage` 或找不到插件**
   - 检查 `C100217.dll` 是否已放入 `mission.exe` 同级的 `wsf_plugins/` 目录，或确认环境变量 `WSF_PLUGIN_PATH` 包含 DLL 所在目录。
2. **`缺少有效的 coverage.json / coverage.csv`**
   - 确认 `platform` 与 `sensor` 与 WSF 源码中的实例名完全一致；检查 `stdout.log` 中 `Plugins Loaded` 是否包含 `C100217.dll`。
3. **`coverage.csv 采样行不完整` 或 `末次采样与汇总不一致`**
   - 检查 `stop_time` 是否不超过 `end_time`，以及采样时间窗口是否与仿真时长一致。
5. **`sensor_coverage: unsupported sensor category`**
   - 原因：使用了 `WSF_GEOMETRIC_SENSOR` 等插件不支持的传感器类别。
   - 修复：将传感器改为 `WSF_RADAR_SENSOR`（带 `transmitter`、`one_m2_detect_range`、`azimuth_field_of_view`、`elevation_field_of_view`）或光电/红外传感器（`WSF_EOIR_SENSOR`）。
