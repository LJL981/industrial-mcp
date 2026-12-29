# GT Designer3 MCP 0.10.28　叠加窗口位置和按页回读

沿用[按页回读](MANUAL-0.10.27.md)的调用方式。仅针对 GOT3000 的新建工程和已有的叠加窗口 1 配置。

用 `gt_build(plan=..., dry_run=true)` 查看 `engineering.cold_readback.pages`。需要补读多个属性时，如果清单使用了已适配的叠加位置，对应基本页会列出 `position_object`。它描述原厂的 `CGTDWindowPosition`，不增加 `objects` 或 `targets`。预检不启动 GT，声明本身不能作为位置验证结果。

实际构建在保存前、冷开后分别核对叠加环境和位置。原厂对象表不含该位置，画布按 Tab 却可能选中它。按页遍历前须先核对位置所属画面与标题、原厂对象类型、通道码、机型和坐标。经过该位置时在 `property_pass` 记录从 1 开始的 `position_step`。它计入 `tabs`，不计入业务对象序号 `items`。如全部目标都在位置之前，无须再次选中位置，不出现这个字段。

以下记录表示三次推进中，第一次是已核验的位置对象，余下两次是清单第 2 和第 4 项。

```json
{"screen":"B-2","items":[2,4],"tabs":3,"position_step":1}
```

同框冲突、未知位置、重复选择、步骤越界或属性不符都将阻断核验。调用方仍应检查 `overlay_configuration` 完整证据、字段差异和原厂检查结果。位置和控制字通过不证明运行时窗口已显示，实际反馈与 PLC 应答仍须独立核验。
