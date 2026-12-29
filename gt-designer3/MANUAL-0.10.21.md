# GT Designer3 MCP 0.10.21 批量预检

沿用 [0.10.20 使用说明](MANUAL-0.10.20.md) 和现有 `gt_build` 参数。新增输出适用于 GOT3000 GT37**-WX、iQ-F 建页计划。Lite、Standard 和 Full 共用同一校验。较大的 JSON 按 `result_file` 与 `result_sha256` 读取。

## 同页连续复制

1. 传入完整的 `plan` 和 `dry_run=true`。查看 `engineering.repeated_layouts`。原始清单中每个对象都要写明，源对象也计入总数。
2. `groups` 逐组给出源项、页内编号、坐标、角色和地址增量。要求同页同型、同向等距、至少三项，排除输入控件和常数操作。仅考察向右或向下的行列，负地址差允许。地址与属性校验失败时不推导缺失值。
3. `batches` 按相同步距、方向和数量尝试合并源项。框选矩形使用 `[x,y,width,height]`，按半开边界逐位置检查每一组成员。若矩形会带入其他对象，或同一源软元件的增量有冲突，拆开复核。`gap` 是组合外框之间的空隙，`dx` 和 `dy` 是相邻起点差。`count_x` 和 `count_y` 含源位置。
4. `has_blockers` 针对整单。局部能力受限时可查看其他对象的候选。各批次 `dispatch=false`，不执行连续复制，不据此减少预检、保存或回读步骤。
5. 传 `object_export` 对照已有对象 CSV。加上独立的 `before_save_export` 后，分别查看 `engineering.stage_comparison.before_save` 和 `after_reopen`。单表则查看 `engineering.export_comparison`。其中 `sequence_comparison` 逐成员核对画面、坐标、种类、尺寸、可导出属性和状态。成员顺序与原厂行号无关。地址集合相同但角色互换仍报差异。字符代码等未导出字段标为 `unknown`，另查原厂回执。候选成员对照不代表整页通过。

## Unicode 字符容量

按 30.3 和 30.5 节，在新建的 Unicode 字符串显示指定 `display_digits` 及匹配的 `string_spec`。传入各帧原始字 `samples`，查看 `engineering.dynamic.items[].unicode_capacity`。

- `monitored_words` 是显示位数对应的 16 位监视字数。`usable_units` 在声明 NUL 时扣一个字。预留区不扩大监视区。
- `word_margin` 按 UTF-16 单元核算，`display_margin` 按半角占 1 位、全角占 2 位估算。字区足够仍可能显示超限。
- 组合字符、宽度不确定的符号、非基本平面字符、控制字符以及缺失或非法样本均保留为 `unknown`。字形、换行、实际像素边界和 PLC 实际数据仍需分别确认。估算不改变原始参数或执行状态。
