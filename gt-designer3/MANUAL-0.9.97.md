# GT Designer3 MCP V0.9.97 离线评审说明

**适用范围**　Windows x64，CPython 3.12 x64。评审包带有 `OFFLINE_ONLY` 标记，可离线编译清单和核对 CSV。原厂任务已禁用。开发环境的原厂自测结果见[版本记录](V0.9.97-PLAN.md)。旧服务和已连接的客户端保持原状。

## 安装与识别

解压到新目录，使用 PowerShell 执行下列命令。安装程序使用包内依赖，并在该目录生成独立配置。下面的名称只用于测试。

```powershell
.\Install.ps1 -Client validation -Mode Full
```

- 按安装结果使用对应的本地 stdio 启动配置。Lite、Standard、Full 均提供 `gt_status` 和 `gt_build`，工具数量分别为 11、27、53。
- 首先调用 `gt_status(timings=true)`。核对版本、模式、`offline_only=true`、`native_session_ready=false`、`foreground_allowed=false`。传 `isolation_probe=true` 仅做环境自检。计时结束时传起点的 `timing_summary.snapshot_id` 为 `timing_since`。响应缩略时按 `result_sha256` 校验 `result_file`。
- 调用方负责页面设计、地址语义、素材、字体选择、功能取舍和业务验收。MCP 只执行显式清单并返回工程证据。用户要求从零建页时应保留原清单，独立说明模板实验的范围。

## 两种构建来源

1. 默认走原厂新建向导。原有单页兼容范围详见[上版说明](MANUAL-0.9.96.md)。本轮没有打通从零新增第二张基本页。遇到 `blockers` 或 `native_limits` 时停止相应路径。
2. 明确允许复用空白结构时可传 `plan.empty_template`。需要可信本地普通 GTY 的绝对路径和 64 位小写十六进制 SHA-256。最大 64 MiB。拒绝 UNC、符号链接、联接点、相对路径及摘要不符。可用 `(Get-FileHash -LiteralPath 'D:\Lab\blank.GTY' -Algorithm SHA256).Hash.ToLowerInvariant()` 获取指纹。

模板模式限中文 1.411.0.0、iQ-F、以太网，机型为 `GT37**-X` 1024×768 或 `GT37**-WX` 1280×800。B-1 排第一。每页至少一个清单对象。页号、标题、种类与原厂表精确对应。已有窗口须显式给出宽高。禁止清空已有对象、合并、恢复、改写 IP、复制画面或注释库。**只使用可信测试模板。** 零对象指原厂数据浏览器统计，不能证明脚本、背景、共享资源及隐含配置为空。

下例为参数结构说明。将路径、摘要和页面信息换成自己可信空白模板的实际信息。包内没有测试用空白模板。保留示例摘要时应被拦截。

```json
{
  "dry_run": true,
  "plan": {
    "series": 3000, "model": "GT37**-X", "width": 1024, "height": 768,
    "plc": "iQ-F", "font": "UDP明朝",
    "empty_template": {
      "path": "D:\\Lab\\blank.GTY",
      "sha256": "0000000000000000000000000000000000000000000000000000000000000000"
    },
    "pages": [
      {"screen":"B-1","items":[
        {"kind":"文本","text":"首页","x":48,"y":48,"font":"UDP明朝"},
        {"kind":"画面切换开关","target":"W-1","text":"打开窗口","x":48,"y":142,
         "width":192,"height":80,"font":"UDP明朝"}
      ]},
      {"screen":"W-1","title":"公共窗口","width":1024,"height":768,"items":[
        {"kind":"文本","text":"窗口数据","x":48,"y":48,"font":"UDP明朝"},
        {"kind":"数值显示","device":"D100","x":48,"y":142,"font":"UD明朝"}
      ]}
    ]
  }
}
```

- 文字和切换开关使用 UDP明朝。数值、字符串的输入与显示仅在调用方明确允许兼容方案时选用 UD明朝。保留全 UDP明朝的原需求和不支持清单。GOT3000 按各状态的实际字名核对。GOT2000 仍要求轮廓黑体。
- 原生切换开关固定指向清单内的基本页或重叠窗口 1。窗口中切到基本页未证明会关闭窗口。两状态文字联动。原厂真实触控与 PLC 控窗须分别验收。
- 只填充新建的默认数据控件，D0 到 D7999 为可识别的起始地址。数值使用有符号 BIN16，默认 280×80。字符串使用无符号 BIN16，默认 240×80。未核实字符串容量、编码和连续占用区。切换开关默认 80×80。显式宽高须精确回读。没有证据时禁止推断 REAL、UStr 或写入事件已实现。
- 高级 `overlays`、`number_spec`、`string_spec` 继续用于预检及离线字快照。完整声明超出本次构建范围时保留阻断项。不得自动去掉声明。

## 离线复核

给 `gt_build` 的预检请求增加以下参数，可分别使用或同时使用。路径、摘要需对应原厂数据浏览器导出的本地 CSV。对照请求不提供 `next_args`。

| 参数 | 结果 | 可判断的内容 |
|---|---|---|
| `screen_export={path,sha256}` | `engineering.screen_comparison` | 全部画面编号、类型和标题，缺页、多页及改名。仅接受完整中文画面表。 |
| `object_export={path,sha256}` | `engineering.export_comparison` | 按页号、类型和起点核对字段，检查 `matched`、`mismatch`、`unknown`。模板模式还核对总数、默认尺寸和默认格式。 |

`ready` 仅表示静态清单有效。对照结果要独立读取。单个 CSV 无法确认所属工程、模板零对象、窗口尺寸、仿真或设备状态。对照保存前和冷开后两张表时分别传文件及摘要。可同时使用同一张冷开画面表。

## 开发环境的原厂证据

- 预检阶段核对本地文件与清单，返回 `build_origin="empty_template"`、`created_pages=false`、`template_checked=false` 及 `pending_checks`。评审包始终 `executable=false`。
- 正式操作仅在获准且可执行的开发环境中按预检完整参数加新输出目录调用。隔离、窗口归属或输入监测失败时中止。禁止改用用户前台、剪贴板或旧版服务重试。
- 检查 `template_check.initial_objects=0`、`template_checked=true`、`source_unchanged=true`、`cold_inventory`、`communication.wizard_verified=false`、`font_states` 及完整回执。证据包含 `screens.csv`、`before_save.csv`、`objects.csv` 和 `check.csv`。中断后不恢复模板任务。
- 交付判定仅适用于所提交的清单。检查 `native_passed`、`plan_matched`、`evidence_complete`、`delivery_ready`、`unresolved`。本轮未仿真、未连接设备、未做现场验证。

另见[生成 Skill 握手](HMI-SKILL-HANDSHAKE.md)与[后续排期](V0.9.81-0.9.99-ROADMAP.md#after97)。
