# GT Designer3 MCP V0.10.12 使用说明

本版面向离线评审。调用方显式指定清单、尺寸、字体和信号含义。MCP 返回逐项诊断和差异，不猜测 PLC 协议、补齐缺失业务或移动对象。适用于 Lite、Standard、Full。Lite 可供任意兼容的智能体使用。

## 1　启动和判定

解压后按 [README](README.md) 安装。先用 `gt_status(timings=true)` 核对版本、模式和 `build_capabilities`，记录 `timing_summary.snapshot_id`。本评审包应返回 `offline_only=true` 及 `native_session_ready=false`。结束时同一进程传 `timings=true` 和 `timing_since`。服务用时、进程启动及智能体阅读报告的用时分开统计。

`gt_build` 预检保留原始清单。首先看 `blocker_counts` 和 `native_limit_counts`。两组可能指向同一对象，不要相加。`ready` 只说明当前静态清单通过，`executable` 才表示当前进程可下发。预检不会证明工程已生成。比较、采样、CSV 或完整回执复核不会返回执行参数。`response_limited=true` 时读取 `result_file` 并核对 `result_sha256`，路径不可用时不重复执行写入。

## 2　按基本页叠加窗口

以下为传给 `gt_build` 的通用演练参数。地址仅用于本例。预期静态阻断、两帧请求和反馈相符、原厂验证为假。

```json
{
  "dry_run": true,
  "plan": {
    "series": 3000, "model": "GT37**-WX", "width": 1280, "height": 800,
    "font": "UDP明朝", "plc": "iQ-F",
    "page_creation": {"method": "native"},
    "pages": [
      {"screen":"B-1","items":[{"kind":"文本","text":"测试","x":16,"y":12}]},
      {"screen":"W-2","title":"窗口","width":480,"height":240,
       "items":[{"kind":"文本","text":"确认","x":24,"y":40}]}
    ],
    "overlays": [{"base":"B-1","control_word":"D30","feedback_word":"D31",
                  "close_value":0,"targets":["W-2"],"x":80,"y":64,
                  "content_zone":[10,10,470,230]}]
  },
  "comparison": {
    "before_save_windows":[{"base":"B-1","control_word":"D30","feedback_word":"D31",
                            "close_value":0,"targets":["W-2"],"x":80,"y":64}]
  },
  "samples":[{"base":"B-1","words":{"D30":2,"D31":2}},
             {"base":"B-1","words":{"D30":0,"D31":0}}]
}
```

- `control_word` 为请求，`feedback_word` 为实际窗口号。按 W 页号直接映射。关闭值不能占用已声明的目标。缺反馈字、未映射的值和非活动页分别报告。多页样本应提供当前 `base`，未提供时不会确认活动页。
- `content_zone` 是相对于窗口左上角的绘图区，采用左、上、右、下四个整数，右下边界不含。它不改变窗口宽高。看 `engineering.window_layout.layouts` 中的 `outside_content` 和 `base_touches`，矩形相交只供排版核对。
- `comparison.before_save_windows` 和 `comparison.cold_windows` 逐项对照两次调用方记录。没收到的记录为 absent。不能将在线反馈、固定切页、静态调用或全局重叠窗口 1 控制字视为按页配置的原厂证据。

## 3　动态数据

在对应对象上声明 `string_spec` 或 `number_spec`。GOT3000 文字逐项或通过计划指定 UDP明朝或 UD明朝，数值与字符串在当前适配器上明确写 UD明朝。GOT2000 仍使用轮廓黑体。缺少某个状态的精确字体回读时单列，不自动替换。

```json
{"kind":"字符串显示","device":"D100","x":48,"y":96,"font":"UD明朝",
 "string_spec":{"encoding":"utf-16-le","termination":"nul","mapping":"indexed",
                "index_word":"D90","index_base":1,"count":2,"offset_words":1,
                "words":4,"reserved_words":6,"stride_words":8}}
```

本例索引 1 从 D101 读取，索引 2 从 D109 读取，整个预留区 D100 至 D113 都参加冲突检查。每项 4 个数据字含终止符，可用 6 字节，即 3 个 UTF-16 单元。代理对占两个单元。GBK、ASCII 的 NUL 按单字节对齐。固定长度用 `fixed`。不推断结构头与索引协议。识别越界、缺字、终止符后残留及相邻采样中有效字节减少。

`comparison.measures` 每项填写 `screen`、页内从 1 开始的 `item`、`full_cell_px`、`line_height_px`，可补 `padding_x`、`padding_y` 和最大半角单元数 `max_half_cells`。看 `engineering.dynamic.items` 的样本尺寸估算和触控范围。字体渲染与真实触控仍需原厂检查。

`number_spec.format` 可声明 int16、uint16 或 REAL。REAL 运行样本需显式 `word_order` 为 low_first 或 high_first，并提供 `decimals`。仅设置显示格式可用 `display_only=true` 及 0 或 2 位小数，不能用它确认字序或输入。

## 4　REAL 输入事件

```json
{"kind":"数值输入","device":"D200","x":64,"y":200,"font":"UD明朝",
 "number_spec":{"format":"REAL","word_order":"low_first","decimals":2,
    "minimum":-10,"maximum":10,"enabled_bit":"M1","complete_bit":"M2",
    "ack_bit":"M3","cancel_bit":"M4","completion_source":"got_event","timeout_ms":200}}
```

`device` 为暂存首字，REAL 占两个字。`completion_source` 由调用方指明 got_event、plc_signal 或 external。声明不会证明 GOT 事件存在。输入许可、完成、应答、取消分别声明。缺失参数见 `blockers[].attribute`。若 PLC 协议没有对应位，应保留缺口，不得编造。

`samples` 最多 32 帧，每帧包含 `words` 的 0 至 65535 原始字和可选的 `bits` 布尔值。需要计时时每帧提供严格递增的 `time_ms`。首次高电平、同时完成与应答、缺失采样、越界数值、改变暂存值、取消或超过时限时，不把它们计为已确认的事务。结果见 `engineering.samples.transitions`。此功能只读调用方数据，PLC 负责联锁、写入和事务逻辑。

## 5　清单与证据

- 把完整原清单放在 `comparison.baseline`，当前清单仍放在 `plan`。展开显式编辑后按画面和页内顺序比较对象。插入或重新排序会改变后续序号。绑定另外按页、类型、角色和地址统计出现次数。页面目标也计入角色。资源增减仅统计声明的位图摘要。
- `comparison_summary` 汇总缺失角色、额外角色和未完成对照。`engineering.comparison.baseline` 给出具体字段差异。`only_overlays_changed` 需要两份清单只有 overlays 不同。
- `comparison.captures` 传各页单帧 PNG 的 screen、path 和 sha256。核对尺寸与重复内容，无法证明截图来源和视觉质量。`comparison.reedit_export` 传另一份对象表的 path 和 sha256。不能复用原表，不证明编辑器已重开。
- 引用路径 `page_creation.method=reference` 在含 W 页时需提供可信的全屏空白 `window_source`。独立建窗预检用 `method=native`，禁止传入外部来源，必须有 W 页且明确尺寸。出现 `native_window_pending`、`reference_switch_pending_native` 或 `reference_control_pending_native` 时停止。两种来源分别核验，不自动切换。
- 原厂画面表、保存前对象表、冷开对象表和独立回执分别使用 `screen_export`、`before_save_export`、`object_export` 及 `evidence_receipt`。回执复核单独传原清单及回执文件，不混合其他证据。详见[上版说明](MANUAL-0.10.3.md)和[本次范围](V0.10.12-PLAN.md)。

## 6　建页、导航和控件的独立预检

GOT3000 GT37**-WX、iQ-F、中文 1.411.0.0。按以下参数调用 `gt_build`。本例仅核对接口，地址为通用测试数据。

```json
{
  "dry_run": true,
  "plan": {
    "series": 3000, "model": "GT37**-WX", "plc": "iQ-F",
    "width": 1280, "height": 800, "font": "UDP明朝",
    "page_creation": {"method": "reference"},
    "pages": [
      {"screen":"B-1","title":"总览","items":[
        {"kind":"画面切换开关","x":64,"y":96,"width":160,"height":72,"target":"B-2","text":"操作"}
      ]},
      {"screen":"B-2","title":"操作","items":[
        {"kind":"字开关","x":64,"y":96,"width":160,"height":72,"device":"D30","value":3,"text":"选择"},
        {"kind":"位开关","x":256,"y":96,"width":160,"height":72,"action":"点动","device":"M30","lamp_device":"M31","enabled_when_on":"M32","visible_when_off":"M33","text":"点动"},
        {"kind":"位指示灯","x":448,"y":96,"width":48,"height":48,"device":"M31"},
        {"kind":"画面切换开关","x":64,"y":256,"width":160,"height":72,"target":"B-1","text":"返回"}
      ]}
    ]
  }
}
```

预期静态有效，规划 2 页、5 项，`reference_switch_pending_native` 两项、`reference_control_pending_native` 三项。没有 `next_args`。读取 `engineering.page_creation_plan` 与 `engineering.reference_controls`，检查每页来源、目标编号、OFF/ON 标签、控件坐标、条件及绑定角色。计划值和 `writer_available` 不能证明实际回读。

- `gt_status` 中的 `build_capabilities["3000"].engineering.page_creation` 记录已验收范围。开关类型 `reference_switch.verified_targets` 使用 B 或 W。独立窗口 `native.verified_sizes` 以宽高对列出。控件 `reference_controls.verified_kinds` 按类型列出。当前三项均为空。
- `page_creation.method=native` 只能使用新向导工程并要求显式窗口尺寸。每张未通过的窗口各有一项 `native_window_pending`，包含 `screen` 和 `requested_size`。不要用引用路径代替独立建窗结果。
- `evidence_receipt` 支持 `wizard_native`、`wizard_reference` 和 `empty_template`。建页回执需要工程、两份画面表、两份对象表和检查 CSV。回读包括来源、初始零对象、冷开、状态数、字体和绑定。新属性表写入记录包含原始选择框，切换开关另有明确目标。仅有归档文件不能证明当下的编辑器兼容性。
- 显式 `object_export` 对照时，合法 X/Y 四位补零地址如 X10 与 X0010 显示 `basis=zero_padded_io`，同时保留 `expected`、`actual` 和 `radix`。iQ-F 使用八进制，iQ-R 和 MX 使用十六进制。该比较不放宽写入地址限制。
