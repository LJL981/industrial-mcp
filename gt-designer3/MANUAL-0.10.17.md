# GT Designer3 MCP 0.10.17 Unicode 直接映射

沿用[叠加窗口说明](MANUAL-0.10.16.md)。新建 GT37**-WX 工程的字符串显示可以同时声明 `character_code`、`display_digits` 与明确的数据区。下例中 D200 到 D211 为监视范围，D200 到 D263 为调用方预留区。按声明的结尾规则，最多容纳 11 个 UTF-16 代码单元和 1 个结束符。

```json
{
  "kind":"字符串显示", "font":"UD明朝", "x":80, "y":90,
  "width":180, "height":30, "device":"D200", "character_code":"Unicode", "display_digits":12,
  "string_spec":{"words":12,"reserved_words":64,"encoding":"utf-16-le","mapping":"direct","termination":"nul"}
}
```

仅支持零偏移的直接映射，`words` 等于显示位数。原厂属性表复核字符代码、UD明朝、低字节优先、中文简体和无偏置。PLC 提供的字序、`nul` 或 `fixed` 终止约定及预留区属于调用方声明。未确认编码、偏移或映射时，保持预检状态。不要据原厂属性推断实际 PLC 字符串结构。通过 `samples` 另验长短替换、结束符和残留字符。
