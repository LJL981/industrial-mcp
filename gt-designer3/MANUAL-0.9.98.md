# GT Designer3 MCP 0.9.98 开发候选

沿用[空白模板约定](MANUAL-0.9.97.md)。先读 `gt_status`，再用 `gt_build(plan=..., dry_run=true)`。只有执行环境隔离就绪且返回 `executable=true` 时才可提交完整 `next_args` 和新输出目录。离线评审包禁用原厂。

## 重叠窗口控制字

调用方明确选择 GT37**-X/WX、iQ-F 和全工程的重叠窗口 1 时，可以增加以下清单片段。

```json
{"screen_switch":{"channel":"overlap_1","before":"GD101","control_word":"D500","hidden_number":0}}
```

要求基本画面 GD100、BIN、隐藏值 0、其余窗口通道未启用，关闭显式位置。控制字限 D0 到 D7999，预检核对字区间。拒绝与按页 overlays、断点、原生复制混用。冷开对照 `before`、`selected` 和 `cold`。注册工程后用 `gt_check(project_id=..., mode="screen_switch")` 从另一副本复读。该设置不能证明按页叠加窗口、实际反馈或 PLC 运行。

## 数据控件

以下对象片段仅限 GTY 1.411 原生新控件路径，需显式使用 UD明朝，其他含字控件按清单指定 UDP明朝。编排和内容由 Skill 决定。

```json
[
  {"kind":"数值显示","x":40,"y":50,"font":"UD明朝","device":"D100","number_spec":{"format":"int16"}},
  {"kind":"数值显示","x":40,"y":160,"font":"UD明朝","device":"D110","number_spec":{"format":"REAL","display_only":true,"decimals":2}},
  {"kind":"字符串显示","x":40,"y":270,"font":"UD明朝","device":"D120","character_code":"Unicode"}
]
```

- int16 确认默认有符号 BIN16 与有符号十进制。REAL 只设置 32 位数据格式、实数显示及 0 或 2 位小数，按两个字查冲突。2 位小数默认 400×80。原厂会重建属性表，提交后以保存前和冷开导出为准。未验证字序、量程或写入事件。
- 字符串输入、显示可单设字符代码 Unicode，默认无符号 BIN16、显示 6 位。输入终端为空格。按 6 字预留冲突区。字符代码需读取原厂属性表，CSV 不能确认。禁止与 string_spec 混用。UStr 容量、数组索引、终止和 PLC 协议仍须单独确认。
- 这两类显式设置不做断点恢复或原生复制。超出条件的参数留在预检。未验证的新增 W 页与新增 B 页都会报告 native_limits。

## 顺序采样

`samples` 是调用方给出的顺序快照。保留 `engineering.samples.rows` 和 `counts`，新增 `transitions`。有反馈字时记录窗口请求等待、同帧一致、后续一致、覆盖和反馈偏离。输入位按完成和应答上升沿观察，缺帧切断配对，同帧出现只标记时序不明。帧间距没有时间单位。没有 PLC 访问或联锁判定。
