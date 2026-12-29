# GT Designer3 MCP 0.10.14 操作补充

先按[基本页说明](MANUAL-0.10.13.md)核对环境和建页方式。检查 `engineering.reference_controls.verified_kinds` 的具体类型及每个对象的 `unsupported_fields`。只在正式预检返回 `executable=true` 且授权范围涵盖新副本时使用 `next_args`。类型未实测时只能预检和比对既有证据。

点动开关的四个地址应按功能分别传入。示例中的编号只供开发验证。

```json
{
  "kind":"位开关","action":"点动","x":64,"y":100,"width":160,"height":64,
  "text":"请求","font":"UDP明朝","device":"M32","lamp_device":"M33",
  "enabled_when_on":"M34","visible_when_on":"M35"
}
```

原厂表的监视与动作应指向 M32，指示灯功能指向 M33，显示/动作触发软元件指向 M34，显示/隐藏软元件指向 M35。还要核对 ON 或 OFF 方向。面对 PLC 的实际动作、联锁和响应时间需要另行验证。

在 1.411 的 GT37**-WX 建页路径上，数值输入、数值显示和字符串显示使用原厂属性表配置新对象。整数沿用有符号 BIN16。REAL 显示需传 `number_spec` 的 `format="REAL"`、`display_only=true` 和 `decimals=0` 或 `2`。这只证明显示格式。字符代码用 `character_code="Unicode"`，本版默认 6 位。对象 CSV 中该项为 unknown，核对回执中的 `character_codes` 及 `character_before_save`。

若 `geometry_summary.width_risk_count` 非零，查看 `engineering.geometry.boxes` 中的 `width_hint`。例如默认整数框 7 个字符单元，宽 300 像素附近的整数倍为 294、301。按内容、字号、画布和间距决定是否调整。系统保留调用方的原始尺寸，保存前、冷开后均按像素核对。
