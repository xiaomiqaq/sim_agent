# 测试223 模板 XML 映射

## models.xml

```xml
<Overlay>
  <场景信息>
    <动目标 注释="记录场景中可运动目标">
      <名称>...</名称>
      <ID>...</ID>
      <经度>...</经度> <纬度>...</纬度> <高度>...</高度>
      <速度>...</速度>
      <武器类型>...</武器类型> <武器数量>...</武器数量>
      <光电载荷>...</光电载荷>
      <有人无人>...</有人无人>
      <模型地址>...</模型地址> <图片地址>...</图片地址>
      <轨迹文件地址>TrackLines/航线_xxx.xml</轨迹文件地址>
      <实体类型>4</实体类型>
      <偏航角>0</偏航角> <俯仰角>0</俯仰角> <滚转角>0</滚转角>
      ...
    </动目标>
  </场景信息>
</Overlay>
```

`动目标` 由模板中的 F-18 / E-2C 条目深拷贝得到，因此所有未显式覆盖的字段（缩放、图片尺寸、
透明度等）保持模板值。

## TrackLines/*.xml

```xml
<TrackLine>
  <Info id="route_{uuid}">
    <name>航线_平台名</name>
    <type>0</type>
    <groupName></groupName>
    <line .../>
    <heightLine .../>
    <featureLine .../>
    <keyPoints>
      <keyPoint latitude="..." longitude="..." height="0" altitude="..." yaw="..."
                pitch="0" roll="0" type="IP|TurnPoint|TARGET" time="0"
                index="0" text="..."/>
    </keyPoints>
  </Info>
</TrackLine>
```

- 平台航线：IP（平台初始位置）→ TurnPoint（中点）→ TARGET（区域中心）。
- 区域轨迹：闭合折线，所有点为 TurnPoint；`name` 以“区域_”开头。
- `height` 固定 0，`altitude` 为输入高度；海上场景可直接使用。
- 线路颜色由阵营决定；模板的 `line/heightLine/featureLine` 样式被继承。

## 保持不动的文件

`aiohttpClient.py`、`aiopara.json`、`Areas/`、`BattleList/`、`Images/`、`PlotMarks/`、
`Plots/`、`Targets/` 及其空目录均原样复制。脚本只删除/写入 `TrackLines/*.xml`，并在
`--keep-existing-tracks` 下保留模板旧航线。
