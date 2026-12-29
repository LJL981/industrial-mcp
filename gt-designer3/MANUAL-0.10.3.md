# GT Designer3 MCP V0.10.3 ｜ 离线评审使用说明

[版本记录](V0.10.3-PLAN.md) · [接口握手](HMI-SKILL-HANDSHAKE.md) · [引用建页参数](MANUAL-0.10.0.md) · [安装和切换](README.md#安装和切换)

## 使用前

本包只用于本地离线评审。解压到单独目录，在该目录运行 `Install.ps1 -Client validation -Mode Full`。安装器使用 64 位 CPython 3.12、本地依赖和独立环境。核对压缩包 SHA-256 与包内 SHA256SUMS。安装不会把服务写进现有智能体配置。Lite、Standard、Full 分别有 11、27、53 个工具，下面的功能共用相同接口。

首次调用 `gt_status(timings=true)`，确认 `version=0.10.3`、`offline_only=true`、`foreground_allowed=false`、`native_session_ready=false`。保留 `timing_summary.snapshot_id`，末次查询可传 `timings=true` 和 `timing_since`。如响应有 `result_file`，按 `result_sha256` 核对后读取完整本地 JSON。文件包含工程参数，勿随通用安装包分发。

## 用一份清单验证三类控件

以下内容作为 `gt_build` 参数。地址为通用示例，位开关声明点动和三个独立条件。两页均为基本页，不需要其他 GTY。此调用不创建文件工程或写入 PLC。

```json
{
  "dry_run": true,
  "plan": {
    "series": 3000, "model": "GT37**-WX", "plc": "iQ-F",
    "width": 1280, "height": 800, "font": "UDP明朝",
    "page_creation": {"method": "reference"},
    "pages": [
      {"screen": "B-1", "items": [
        {"kind": "字开关", "device": "D20", "value": 3, "text": "设置",
         "x": 40, "y": 48, "width": 148, "height": 64, "font": "UDP明朝"}
      ]},
      {"screen": "B-2", "items": [
        {"kind": "位开关", "device": "M20", "action": "点动", "text": "请求",
         "lamp_device": "M21", "enabled_when_on": "M22", "visible_when_off": "M23",
         "x": 40, "y": 48, "width": 180, "height": 64, "font": "UDP明朝"},
        {"kind": "位指示灯", "device": "M24", "x": 264, "y": 48,
         "width": 40, "height": 40, "font": "UD明朝"}
      ]}
    ]
  }
}
```

预期 `ready=true`、`executable=false`，`native_limit_counts.reference_control_pending_native=3`，无 `next_args`。逐项看 `engineering.reference_controls` 中的期望字段和状态数。原厂写入仍待隔离验收。位开关中的反馈显示、操作许可和可见性各自核对。操作允许位不能证明 PLC 已实现安全联锁。

## 如何判断结果

| 返回项 | 解释 |
|---|---|
| `build_capabilities[系列].engineering.build_paths` | 原厂版本、机型、路径、字族及验证边界。另查 `version_matches`。不能用机型列表推断属性组合可写。 |
| `blockers` 和 `blocker_counts` | 显式清单、属性协议与越界阻断。先满足工具输入类型和取值范围，之后才进入逐项预检。 |
| `native_limits` 和 `native_limit_counts` | 原厂路径限制。和阻断项可能重叠，不得相加。已声明但尚未实测的组合与不支持的参数分别标明。 |
| `execution_conditions` | 清单是否有效、路径有无限制、会话是否就绪、是否强制离线或只核对外部证据。检查 `executable` 和 `next_args`，本包不允许原厂执行。 |
| `geometry_summary`、`engineering.geometry` | 画面内从 1 开始的对象序号、位置、宽高、画布和向右、向下超出的像素数。只在同页计算矩形相交，边缘接触不计。统计保留全部，明细最多 128 对，超过时 `overlaps_truncated=true`。 |

矩形依据分为显式宽高、UTF-16 单元估算、适配器默认值和调用窗口尺寸。缺失单边尺寸会阻断。未知宽高以空值返回，不参与相交计数。相交仅提示排版复核，未推断可触控性、层序或有意叠放，也不会自动移动。

GOT2000 使用轮廓黑体。GOT3000 由调用方显式选择 UD明朝或 UDP明朝，核对各状态实际字名，无需轮廓证据。受检空页的文本与切页开关使用 UDP明朝，数值及字符串使用 UD明朝。三类操作控件允许两种明朝字族做离线声明，实写尚未确认。开关和灯各有 OFF、ON 两条状态，空标签也检查字体。服务不替换指定字体。

## 两阶段证据

在同一份引用建页预检清单上同时提供 `before_save_export` 和 `object_export`。两项分别为保存前及冷开后的独立原厂全部画面对象 CSV，各自传 `{"path":"本地绝对路径","sha256":"64 位小写十六进制"}`。拒绝同一文件、摘要不符、范围或必要列不完整。未提供保存前表时保留单表对照。查 `engineering.stage_comparison`。

- `before_save` 和 `after_reopen` 分列字段计数、差异、状态字族与未能确认的原因。两阶段都检查写入目标、常数、动作、触发方向、显示和许可、反馈及控件尺寸。
- `rows_identical` 核对解析后的完整对象和子记录，`consistent` 还要求两份表都匹配声明。无法由对象 CSV 确认的属性不能据此判定已验证。来源、真实冷开和运行表现均无法仅由两份表证明。
- 有完整回执时单独使用 `evidence_receipt`，不混用外部表。重算工程及相关文件摘要、标题、页表、对象、字体、检查和回执结论。旧回执保留其原有证据范围。离线结果始终不授予新工程交付资格。

## 隔离中止

原厂任务若遇 `ISOLATION_BLOCKED` 或回收失败，立即停止。只用相同 `task_id` 查询 `gt_task`。查看 `incident_id`、`build_trace.workers`、`last_completed`、`current`、`monitor.first_anomaly`、`job_drained`、`temporary_cleanup` 和 `published`。无输入记录不能证明移动来源。无采样、仅基线、未观察输入、有输入分别记录，不采集键值或剪贴板内容。

`build_isolation_events` 按服务进程最近 2048 个构建事件去重。终态查询在 `failed_task_lookups` 单列。监测异常或作业未回收时，`isolation_suspension` 记录本服务进程的暂停原因。严禁自动重试、切换前台或通过重启绕过暂停。服务进程之间不共享暂停状态。本评审包另有 `OFFLINE_ONLY` 标记，重启仍禁用原厂任务。
