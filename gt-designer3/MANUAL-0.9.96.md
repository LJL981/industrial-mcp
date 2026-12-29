# GT Designer3 MCP V0.9.96 离线评审说明

**本包用于查能力、编译清单和分析证据。** 原厂编辑器已禁用。旧服务的行为不随解压改变。独立开发环境完成两个 GOT3000 单页兼容样例。四页交互工程未通过。GOT2000 新建向导仍受阻。当前结果见[版本记录](V0.9.96-PLAN.md)。

## 安装与确认

Windows x64、CPython 3.12 x64，在新的可写目录解压。使用 Install.cmd，或在解压目录运行以下命令生成独立验证配置。安装无需连接 PLC 或触摸屏。

```powershell
.\Install.ps1 -Client validation -Mode Full
```

1. 先看工具清单并调用 `gt_status(timings=true)`，记录版本、模式、响应预算、`timing_summary.snapshot_id` 和 `build_capabilities`。Lite、Standard、Full 分别提供 11、27、53 个工具。
2. 评审包须返回 `offline_only=true`、`foreground_allowed=false`、`native_session_ready=false`。可单独请求 `gt_status(isolation_probe=true)` 验证两条 Python 子进程路径。检查 `editor_started=false`、`job_drained=true`、`input_samples>0` 和子进程归属。探针不代表 GT 可用。
3. 末次状态查询传 `timings=true` 和起始快照的 `timing_since`。关注 `input_rejections`、`isolation_stops` 和 `execution_failures`。响应压缩后按 `result_sha256` 核对原始 `result_file`。用原文件或内联数据之一，避免重复计数。

## 静态预检

以下示例用于 `gt_build`。地址仅用于通用离线试验。

```json
{
  "dry_run": true,
  "plan": {
    "series": 3000, "model": "GT37**-WX", "width": 1280, "height": 800,
    "plc": "iQ-F", "font": "UDP明朝",
    "pages": [
      {"screen":"B-1","items":[{"kind":"文本","text":"状态","font":"UDP明朝","x":20,"y":20}]}
    ]
  }
}
```

预期为 `ready=true`、`executable=false`、`delivery_ready=false`。离线包不返回新建执行参数。老版文档中从预检直接转写入的步骤在此不适用。默认上限 32 页，每页 128 项，总计 1,200 项。这些上限没有对应的吞吐保证。

## 单页原生控件

在 `gt_status.build_capabilities["3000"].engineering.new_native_objects` 读取适用范围。实际原厂验证使用中文 GT Designer3 1.411.0.0、GT37**-WX、1280×800、iQ-F、空标题 B-1。新建时由调用方逐项给出参数。可把下列对象放入前面示例的 `items` 数组。

```json
[
  {"kind":"数值输入","font":"UD明朝","device":"D100","x":40,"y":115},
  {"kind":"数值显示","font":"UD明朝","device":"D110","x":580,"y":115},
  {"kind":"字符串输入","font":"UD明朝","device":"D150","x":40,"y":305},
  {"kind":"字符串显示","font":"UD明朝","device":"D260","x":580,"y":305},
  {"kind":"画面切换开关","font":"UDP明朝","target":"B-1","text":"返回主页","x":480,"y":508,"width":320,"height":96}
]
```

- 默认数值和字符串对象使用 D 地址。仅显式选择 UD明朝的兼容方案通过。开关文字及双状态使用 UDP明朝。开关固定目标 B-1，只验证回读。未验证实际触控或跨页。
- `new_native_object` 表示在本次隔离副本中处理新建原生对象。检查 `font_changes[].before_save_states` 与 `font_states`，分别核对保存前和冷开后。完整核验还需 `native_passed`、`plan_matched`、`evidence_complete`、`delivery_ready` 以及原厂检查文件。
- 显式宽高必须准确回读。无法满足时停止。调用方决定是否调整尺寸，服务不替用户改清单。使用 `object_export` 可独立比对指定尺寸、切换画面类型、固定目标号及双状态。
- 本轮数值为原厂默认有符号 BIN16，字符串默认无符号 BIN16。实际字符编码、长度、REAL、窗口控制及输入事务没有经过验证。

## 新增属性与原始字核对

```json
{
  "dry_run": true,
  "plan": {
    "series":3000,"model":"GT37**-WX","width":1280,"height":800,"plc":"iQ-F","font":"UDP明朝",
    "pages":[
      {"screen":"B-1","items":[{"kind":"文本","text":"测试","x":40,"y":40,"font":"UDP明朝"}]},
      {"screen":"W-1","items":[
        {"kind":"字符串显示","font":"UD明朝","device":"D20","x":10,"y":20,
         "string_spec":{"words":2,"encoding":"utf-16-le","termination":"nul","mapping":"direct"}},
        {"kind":"数值显示","font":"UD明朝","device":"D24","x":10,"y":180,
         "number_spec":{"format":"REAL","word_order":"low_first","decimals":2}}
      ]}
    ],
    "overlays":[{"base":"B-1","control_word":"D8","feedback_word":"D9","close_value":0,"targets":["W-1"]}]
  },
  "samples":[{"words":{"D8":1,"D9":1,"D20":65,"D21":0,"D24":0,"D25":16256}}]
}
```

预期会返回 `INVALID_PLAN` 和 3 条 `native_unavailable`。数据解码仍可从 `engineering.samples.rows` 读取。示例反馈对应 W-1，字符串为 A，REAL 为 1.00。采样由调用方提供，不能用来证明 GT 运行行为。不得将预检任务号作为工程回执。

| 字段 | 规则与边界 |
|---|---|
| `overlays` | 基本页、D/GD 控制字与可选反馈字、关闭值、原点及 W 页列表。按 W 页编号计算控制值。校验重号、越界和缺页。未写入原厂系统设置。 |
| `string_spec` | `words` 为每个元素预留的 16 位字数。当前核对 UTF-16LE、GBK 和 ASCII，`nul` 要求对齐终止且尾部为零，`fixed` 解码全长。索引映射用 `mapping=indexed`、`index_word` 和 `count`，按零基元素读取。未确认映射使用 `unconfirmed`。 |
| `number_spec` | `int16`、`uint16`、`REAL`。REAL 占两个字，声明 `low_first` 或 `high_first`。精度与范围独立核对。输入时声明 `enabled_bit`、`complete_bit`、`ack_bit`，只观测输入样本，不能认定事件来源或 PLC 已执行。 |
| `samples` | 仅新建预检，最多 32 帧。每帧 `words` 传无符号 16 位原始字，`bits` 传布尔值。使用 D/GD 和 M/GB。数值、窗口或文字缺证会分别记录。 |
| `object_export` | 仅新建预检，传本地原厂 CSV 的绝对 `path` 与小写 `sha256`。按页、种类和起点对照地址、文字、逐状态字名和部分数值字段，见 `engineering.export_comparison`。缺失字段为 unknown。不能推断 CSV 与当前工程的关联或现场状态。 |

## 判定和限制

- GOT2000 使用轮廓黑体。GOT3000 由调用方指定 UD明朝或 UDP明朝，按准确字名判断。中文 1.411.0.0 默认属性页上，数值及字符串的明朝选项仅观察到 UD明朝。返回的 `observed_options` 和适配器的 `supported` 分开记录，不自动替换。
- `blockers` 可以同时包含参数冲突、字段未确认及原厂写入缺口。`engineering.contract_valid` 仅针对结构和参数逻辑。重复的只读引用与显式类型区间需单独复核。跨度核对只覆盖清单内声明的字，不能推断客户 PLC 剩余空间。
- `native_limits` 是当前隔离适配路径的已知限制。新控件路径以外的数值输入确认、开关文字页、新增基本页及 W 页原生文本仍受阻。阻断时不发执行参数。无法核对时停止，禁止回退到前台或重复写入。
- [上一版说明](MANUAL-0.9.95.md)与[路线图](V0.9.81-0.9.99-ROADMAP.md)仅供对照。
