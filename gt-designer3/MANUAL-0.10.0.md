# GT Designer3 MCP 0.10.0 · 指定页号与离线复核

[安装和切换](README.md#安装和切换) · [版本验收](V0.10.0-PLAN.md) · [生成 Skill 握手](HMI-SKILL-HANDSHAKE.md) · [上一版复核](MANUAL-0.9.99.md)

本地评审包包含 `OFFLINE_ONLY`。可做预检和证据复核，不能启动 GT。下述原厂执行流程适用于具备隔离能力的开发服务。既有客户端不会自动更新。

## 选择建页方式

| 使用条件 | gt_build 的 plan 参数 | 预期回执 |
|---|---|---|
| 填充已有的全部空白页 | `empty_template={path,sha256}`，保持模板页号、标题与尺寸 | `build_origin=empty_template`、`created_pages=false` |
| 新向导工程增加基本页 | `page_creation={"method":"reference"}` | `build_origin=wizard_reference`、`external_window_source=false` |
| 新向导工程有窗口页 | 在上项的 `page_creation` 内增加 `window_source={path,sha256}` | `build_origin=wizard_reference`、`external_window_source=true` |
| 普通单页或未验证的其他组合 | 两个参数都省略，按返回的 `native_limits` 判定 | 无法确认的组合停止 |

先调 `gt_status`。核对版本、系列、编辑器版本及 `build_capabilities["3000"].engineering.page_creation`。若 `response_limited=true`，先核对 `result_file` 的 SHA-256 再读完整内容。Lite、Standard 和 Full 共用相同参数。缺少能力信息时禁止从其他上下文猜测本机支持。

### 双基本页预检示例

以下为 `gt_build` 参数。此例不需要外部 GTY。

```json
{
  "dry_run": true,
  "plan": {
    "series": 3000, "model": "GT37**-WX", "width": 1280, "height": 800,
    "font": "UDP明朝", "plc": "iQ-F",
    "page_creation": {"method": "reference"},
    "pages": [
      {"screen": "B-1", "title": "首页", "items": [
        {"kind": "文本", "text": "离线测试", "x": 64, "y": 56},
        {"kind": "画面切换开关", "text": "手动操作", "target": "B-10", "x": 64, "y": 352, "width": 240, "height": 80}
      ]},
      {"screen": "B-10", "title": "手动操作", "items": [
        {"kind": "文本", "text": "手动操作", "x": 64, "y": 56},
        {"kind": "画面切换开关", "text": "返回首页", "target": "B-1", "x": 64, "y": 352, "width": 240, "height": 80}
      ]}
    ]
  }
}
```

### 有窗口页时

在 `page_creation` 内传可信同型号的本地普通空白 GTY，绝对路径、文件不超过 64 MiB，小写 SHA-256。该文件只允许无标题的 B-1、W-1，窗口为 1280×800。来源与目标都经原厂确认空白，导入时只选 W-1，取消关联数据。工程级脚本或隐藏数据未得到全文件审计，因此仍需可信来源。不得选择客户工程代替。可用 PowerShell 的 `Get-FileHash -Algorithm SHA256 -LiteralPath <文件>` 核对摘要。

```json
{
  "method": "reference",
  "window_source": {
    "path": "D:\\review\\WindowSource.GTY",
    "sha256": "0000000000000000000000000000000000000000000000000000000000000000"
  }
}
```

替换示例路径和占位摘要。再把相应目标加入 `plan.pages`，例如 `{"screen":"W-101","title":"状态窗口","width":1280,"height":800,"items":[{"kind":"文本","x":64,"y":56,"text":"状态窗口"}]}`。需要跳转时显式指定开关的 `target`。W 目标表示固定编号的重叠窗口 1。若要 PLC 控制、按基本页叠加、反馈或关窗，逐项单独声明和验证。新工程不会自动生成这些动作。

## 预检、构建和回读

1. 引用建页限 GOT3000 中文 1.411.0.0、GT37**-WX、iQ-F。至少两页，从 B-1 开始。页号限 1–9999，按类别唯一。标题最多 24 个 UTF-16 单元，不允许冒号、控制字符、首尾空白及补充平面字符。窗口显式指定全屏尺寸。每页须有对象。禁止与模板、edits、原生复制、断点、注释组及按页叠加混用。
2. 使用原生文本和固定切页开关，显式指定 UDP明朝并回读两状态。数值及字符串只支持[已适配子集](MANUAL-0.9.98.md)，须由调用方明确允许并单独指定 UD明朝。禁止静默替换字体。位开关、字开关、位指示灯等未在引用建页路径开放。预检查 `blockers`、`native_limits` 各项的画面、类型、位置。遇到 `unsupported_empty_page_control` 检查该控件的组合及字体。
3. `ready=true` 仅确认静态清单。预检 `planned_additions` 列出新增页，尚无已创建页。只有获授权、隔离探针通过、`offline_only=false`、`native_session_ready=true`、`executable=true` 且无阻断时，才可用完整 `next_args` 加新的绝对 `output` 目录执行。已有输出不覆盖。用 `gt_task` 查询原任务或取消。中断不接受 `resume`。出现干扰即停，不改用前台。
4. 原厂先用空号引用，逐次核对仅新增一张空页，再按清单提交编号和标题。全部画面树、活动页、尺寸、零对象核对完才绘图。回执的 `creation_check.added` 分别记录源页、原厂分配号、目标号和标题。最终 `cold_inventory` 与清单逐页核对。检查 `created_pages`、`native_passed`、`plan_matched`、`evidence_complete`、`delivery_ready` 与 `unresolved`。即便全部通过，范围也仅是所提交的清单。
5. 保留原始清单、成功响应的 `receipt_sha256`、有 W 页时的原空白来源，以及下面 7 份输出。单独保存可信摘要。模板旧回执继续使用 [V0.9.99 复核方法](MANUAL-0.9.99.md)。

| 文件 | 可核对内容 |
|---|---|
| project.GTY、receipt.json | 工程字节、清单、来源、隔离、窗口尺寸与检查结论。临时编号、初始零对象、画面树及控件写入操作仅有原回执记录 |
| created_screens.csv、screens.csv | 绘制前与冷开后的完整页号、类别、标题及默认画面属性 |
| before_save.csv、objects.csv | 保存前和冷开后的对象、动作、切页、文字与状态 |
| check.csv | 全画面原厂数据检查明细和结束行 |

离线复核只传 `plan`、`dry_run=true`、`evidence_receipt={path,sha256}`。指定同一目录下的 receipt.json，摘要来自原始响应。移动了来源文件时只可更新 `plan.page_creation.window_source.path`。输出 `state=reviewed`，检查 `evidence_review.consistent`、`checks_clean`、`plan_matched` 和 `object_checks`。其中 `created_pages` 反映原始任务。复核本身未打开工程、未执行新的原厂检查，`delivery_ready=false`。文件一致性和回执中的屏幕操作记录不能证明来源可信、仿真或现场行为。
