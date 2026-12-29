# GT Designer3 MCP 0.10.23 对象表定位

沿用 [0.10.22 使用说明](MANUAL-0.10.22.md)。GOT3000 建页作业由同一套 `gt_build` 接口返回对象定位检查，不新增工具。

## 如何核对

| 预检输入 | 输出位置 |
|---|---|
| `object_export` | `engineering.export_comparison.row_identity` |
| 两阶段 CSV | `engineering.stage_comparison.before_save.row_identity` 和 `after_reopen.row_identity` |
| `evidence_receipt` | `evidence_review.row_identity` |

对象 ID 与页号一起使用。文本没有 ID 时，仍按页号、种类和坐标核对。状态子行计入 `child_records`，不当作另一只控件。新建对象在同页 ID 重复、控件缺 ID、起点重复或子记录带独立位置时，`unique` 为假。查看 `issues` 和 `details` 中的原因及原表行号。即使两份 CSV 内容相同，两阶段核验也不会通过有定位冲突的对象表。

单表的 `checks` 差异、多个副本的 `sequence_comparison` 和对象识别分别核对。完整回执还检查工程摘要、保存、冷开、字体状态和原厂检查范围。只读结果不能用于判定当前编辑器仍选中同一对象。

## 原厂数据浏览器

SH-082600CHN-B 第 5.5 节说明数据浏览器可排序、筛选和编辑。控件地址可重复，选中行会联动画布。当前 1.411 样例的表头顺序与辅助功能读到的行字段顺序不同。已离线复核可比的前 22 列。剩余列及编辑状态未据此推断。请勿将行号直接换算成点击位置。
