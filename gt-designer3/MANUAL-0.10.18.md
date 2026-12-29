# GT Designer3 MCP 0.10.18 REAL 数值输入

沿用[直接映射参数](MANUAL-0.10.17.md)。GT37**-WX 的新工程可以显式要求输入许可和写入结束位。下例监视 D200 和 D201，M10 为 ON 时允许输入，写入结束将 M11 置 ON。

```json
{
  "kind":"数值输入","device":"D200","x":40,"y":40,"width":200,"height":40,"font":"UD明朝",
  "number_spec":{
    "input_configuration":"permit_and_notify","format":"REAL","decimals":2,
    "enabled_bit":"M10","complete_bit":"M11","completion_source":"got_event"
  }
}
```

仅核对原厂配置。对象表中的许可位、触发方向、软元件和格式应与请求匹配。写入结束位和动作不在原厂对象表中，需检查 `input_settings` 和 `font_changes[].input_before_save`。原厂 SH082600CHN 数值输入的扩展功能说明要求避免在写入结束位仍为 ON 时再次输入。实际系统的请求复位、PLC 应答、输入范围、退出、联锁、字序和重复输入风险应独立验收。包含这些要求的完整协议保留全部字段，不能缩减为本示例。
