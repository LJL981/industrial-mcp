# GT Designer3 MCP 0.9.45 原生绘图使用说明

本地候选版。安装与通用接口参见 [0.9.40 手册](MANUAL-0.9.40.md)。沿用 Lite、Standard、Full 三套目录，工具总数不变。所有示例均须先核对实际工程，禁止把样例坐标直接用于设备。

## 1. 探测

用 gt_status 核对版本，再用 gt_project_info 登记已保存副本。gt_check 的 mode=visual_inventory 支持 screen、offset、limit 或 auto_page，优先读取 items、next_offset。seed_candidate 仅表示导出表上可能可用的无编号图元。candidates 表示可以进一步原厂预检的属性。图层未知返回 unknown。可用 gt_check(mode=manifest, include_native=true) 取实际分辨率。GTY 沿用现有读取、布局与联动文字能力，未开放本版的绘图写入。

## 2. 显式绘图

gt_modify 的 changes 接受原生图元与已有编号对象的矩形布局混合清单。每批 1 至 128 项，不超过 8 个基本画面，width 与 height 必须等于原厂逻辑分辨率。目标及来源 rect 均为逻辑像素 [X,Y,宽度,高度]。先 dry_run，确认预检返回的 next_args。静态预检不保证原生记录可用。正式提交仍对版本、来源、绑定、原厂警告及冷开回读进行检查。无关既有越界或重叠警告须显式 allow_existing=true，目标页有警告则停止。

```json
{
  "project_id": "<实际登记编号>",
  "width": 800,
  "height": 480,
  "dry_run": true,
  "previews": true,
  "changes": [
    {
      "op": "shape.create", "kind": "rectangle", "screen": "B-12",
      "rect": [12, 64, 376, 180], "stroke": "#AAB4BF", "fill": "#F7F8FA",
      "seed": {"screen": "B-4", "rect": [10, 10, 80, 40]}
    }
  ]
}
```

| op | kind | 约束 |
|---|---|---|
| screen.background | rectangle | 新增指定区域的实心底板，保留画面系统属性。建议先创建底板，再创建上面的面板 |
| shape.create | rectangle | fill 和 stroke 使用 #RRGGBB，需同工程适配的实心矩形 |
| shape.create | line | stroke 指定横线或竖线颜色，宽或高为 1，需同工程两点线 |
| shape.create | text | text 为固定文字，fill 为字色。仅适配横向 16 点阵模板，宽为 GBK 字节数乘 8，高为 16 或 32。变量和多语言内容请继续使用原控件 |
| asset.import | bitmap | image 指定本地不透明等尺寸 PNG/BMP 绝对路径，image_sha256 绑定内容。转换 RGB565 并回读原生像素，需要原工程内可复制的普通位图 |
| shape.update | rectangle | 仅同页无绑定矩形。以 seed 定位并替换，该矩形内部顺序可能变化，需复核前后层次 |

原生图元从同一份工程的同类对象复制，来源页可为基本或窗口画面。仅适配 1.410 组格式。不能在没有模板的空工程凭空生成图元。实际层次受原厂对象类别和插入顺序影响，未提供任意图层排序或锁定。禁止在功能区域使用覆盖式截图模拟控件。

## 3. 原位属性

gt_modify 另批传 in_place=true、dry_run=true 与 1 至 32 项属性，避免剪切按钮改变编号。除原有固定画面切换开关外，扩展到已适配的 Rect_12 单动作点动开关，要求按键触摸状态及双状态图形结构。字段为 OFF图形颜色、ON图形颜色、OFF边框色、ON边框色。先取真实 before 值，按状态核对。部分组合仍需实测。原位属性与绘图可连续处理上一批的 output_project_id，不能放在同一次调用。普通数值框及指示灯没有新增任意换肤支持。

## 4. 证据与失败处理

通过 gt_task 查看对应回执，核对 source_sha256、sha256、cold_reopen、verification、delivery_ready。图元增加改变记录行数，本版使用负责该任务的独立比较逻辑。differences.json 保存请求、原生图元回读和截图摘要。仅将明确新增或被替换的图元移出逐行比较，核对其余所有字段和状态子记录。保留共享窗口 1×1 待复核项。不得以最后一批的结果覆盖前批未决项。gt_compare 可用同一份绘图与布局混合清单复核新增图元，位图像素仅在原生写入冷检时核对。

保护原件、共享注释和 JPEG。静态检查不保证无视觉遮挡、操作安全、动画正确或联锁有效。未做仿真或实机验收的副本不得直接作为现场验收件。失败时查阶段、目标及原值，禁止盲目重放和改用前台。
