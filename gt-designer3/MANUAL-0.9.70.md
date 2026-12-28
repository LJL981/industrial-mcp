# GT Designer3 MCP V0.9.70 原生对象维护

适用于磁盘工程的隔离副本。保留 [新建流程](MANUAL-0.9.60.md) 与 [既有绘图接口](MANUAL-0.9.50.md)。本轮新增写入限中文 GT Designer3 GOT2000 1.410。Lite、Standard、Full 均通过现有紧凑接口调用。GOT3000 保留既有读写范围。GOT1000 仅保留既有查询。

## 从查询到核验

1. 用 gt_status 确认版本，gt_project_info 取得 project_id 和源摘要。未保存编辑不在磁盘数据中。
2. 用 gt_check 的 object_inventory 或 asset_inventory 查询。传 screen 过滤，offset 和 limit 分页，单次最多 1000 条。key 由画面、类型、原厂编号、导出字段和子状态生成。它不含 CSV 行号，修改属性、位置后须重新查询。export_index 是导出顺序。图层以原厂调序证据为准。appearance 包含导出的开关、灯、数值及文字状态。
3. gt_modify 传 project_id、实际 width 和 height、changes、dry_run=true。需要截图时在预检时传 previews=true。正式调用前核对源摘要与计划，提交完整 next_args。每批最多 128 项、8 页，同一对象每批一次。W 窗口单页提交，尺寸边界另核对定义页。外观与结构、旧绘图分别提交，跨批使用上一次的 output_project_id。遇到 BUSY 只按回执恢复，禁止自动切前台。
4. 检查 ok、state、verification、delivery_ready、cold_reopen、source_unchanged 和 detail。核对 verified 中的 images、size_bytes、groups、auto_size 和 review_sizes。原厂对点阵转轮廓会自动重算宽高，必须复核文字遮挡并确认触摸区域。原厂错误、非计划导出字段差异、图片变化阻断发布。原有警告仅在明确接受且符合规则时传 allow_existing。窗口占位差异标为待复核。
5. gt_preview 选取 GTX 页面时可传 asset_hashes=true，返回所选画面的普通位图 RGB565 摘要、JPEG 文件摘要和同内容实例数。相同摘要不能证明共享同一资源 ID。对既有导出表可用 gt_compare 核对结构及外观维护清单，分组关系、图像像素和画布边界需原厂证据。

## changes 单项示例

下列 key 为占位符，须替换成当前查询返回的 64 位小写十六进制值。每次均使用实际画面号。

| 操作 | 参数示例及限制 |
|---|---|
| object.delete | `{"op":"object.delete","screen":"B-2","key":"<key>"}`。仅唯一、无编号、无绑定、无条件的矩形、直线或文本。禁止清空一页。 |
| asset.remove | `{"op":"asset.remove","screen":"B-2","key":"<key>"}`。只删除明确选择的普通位图实例。JPEG 保护。全局资源回收未开放。 |
| object.copy | `{"op":"object.copy","screen":"B-2","key":"<key>","destination":"B-3","after":[30,42,120,28]}`。同工程独立图元，保留尺寸，目标页须已有对象。 |
| object.transform | `{"op":"object.transform","screen":"B-2","key":"<key>","after":[40,60,100,24]}`。图元平移，矩形可调整尺寸。编号控件继续使用旧布局清单。 |
| object.group | `{"op":"object.group","screen":"B-2","key":"<page_keys.B-2>"}`。明确整页选择，单独提交。2 至 250 个对象，不含画面调用、图片或嵌套组。 |
| group.move | `{"op":"group.move","screen":"B-2","key":"<page_keys.B-2>","after":[30,40,220,120]}`。已组合页面的外接框，仅平移并逐一核对所有成员矩形。 |
| object.ungroup | `{"op":"object.ungroup","screen":"B-2","key":"<page_keys.B-2>"}`。仅适用整页单组。 |
| font.set | `{"op":"font.set","screen":"B-2","key":"<key>","font":"轮廓","size":18}`。普通横向文本、独立简单注释、数值输入或显示、联动双状态固定画面切换开关。可选字体和点数以原厂下拉列表为准。 |
| appearance.set | `{"op":"appearance.set","screen":"B-2","key":"<key>","field":"背景色","color":"#245C75"}`。矩形支持背景色、线条颜色和图形颜色。简单注释支持文本颜色。已适配 Rect_12 按钮支持 OFF图形颜色、ON图形颜色、OFF边框色和 ON边框色。 |

禁止根据工程名称、画面数量或相似颜色自动删除对象。重复执行前由调用方重新查询目标值，跳过已经一致的项。强制张贴旧摘要会被阻断。无自动瘦身、前台接管、联机写入或仿真结论。


## 局部原生组合

针对 1.410 已适配的非嵌套页面，可将同页 2 至 64 个明确成员作为一个局部组提交。全部成员均须提供当前 key。成员范围包括可定位的编号控件、无绑定矩形和普通文本。首成员放入 key，其余放入 include。多个互不重叠的组可按一批提交。只接受可由原厂矩形框选准确选中的集合。原生记录格式、字体文本编码、选取范围、当前缩放或视口不匹配时中止。

```json
{"op":"object.group","screen":"B-4","key":"<首成员摘要>","include":["<第二成员摘要>","<第三成员摘要>"]}
```

移动或解组时同样提供完整成员清单。group.move 的 after 使用新外接矩形，宽高不变。原厂组合可能改变对象的导出顺序。核验包括原厂成员编号集合、冷开组关系及全部导出字段，视觉层序须检查截图。对已分组页面的其它编辑，先按需解组，修改后用新 key 重组。


局部组回读可另用 gt_preview(project_id, screen, native_groups=true)。仅传需要查询的适配页面。返回 native_groups 按页列出成员编号 ids 与对应摘要 keys。complete=false 表示至少一个成员不能精确映射，禁止自动用该列表操作。整页组合能力由专用流程验证，不能从不支持该原生记录格式的清单推断。
