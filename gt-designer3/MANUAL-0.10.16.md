# GT Designer3 MCP 0.10.16 叠加窗口

沿用[上一版建页参数](MANUAL-0.10.15.md)。调用方只要求设置通道和位置时，可向 `gt_build` 的建页清单添加以下字段。对应的基本页及窗口必须全部在清单内。

```json
{
  "overlays": [{
    "base":"B-2", "control_word":"D300", "targets":["W-1","W-2"],
    "configuration_only":true, "close_value":0, "x":0, "y":0
  }]
}
```

仅用于 GT37**-WX、iQ-F、一个基本页上的叠加窗口 1。只接受原点和隐藏编号 0。控制字取 D0 至 D7999，不能与其他声明的地址区间重叠。窗口目标列出全部 W 页，用于核对页号。不能混用全局重叠通道 `screen_switch`。先查预检的 `executable` 及 `native_limits`。

原厂对象表不列窗口位置。另查 `overlay_configuration` 的原值、设置和两阶段的 `environment`、`marker`。离线回执复核会检查通道、页号、位置和未修改通道的一致性。只给对象 CSV 时 `window_config` 为未知。实际反馈字和 PLC 运行另验，有反馈要求时不能删去反馈字段或改为仅配置。
