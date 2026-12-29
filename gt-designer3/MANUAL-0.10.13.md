# GT Designer3 MCP 0.10.13 操作补充

沿用[上一版参数及复核说明](MANUAL-0.10.12.md)。先调用 `gt_status(timings=true)`。在 `build_capabilities["3000"].engineering.page_creation.reference_switch` 查看 `verified_targets` 及 `pending_targets`。B 表示固定目标为基本页，W 表示固定目标为重叠窗口 1。PLC 控制的叠加窗口须另外指定。

以下是双基本页新建预检参数。使用同次向导的空白页创建另一张基本页，未传入外部模板。

```json
{
  "dry_run": true,
  "plan": {
    "series": 3000, "model": "GT37**-WX", "width": 1280, "height": 800,
    "plc": "iQ-F", "font": "UDP明朝", "page_creation": {"method":"reference"},
    "pages": [
      {"screen":"B-1","title":"首页","items":[
        {"kind":"文本","x":64,"y":56,"text":"离线测试","font":"UDP明朝"},
        {"kind":"画面切换开关","x":64,"y":352,"width":240,"height":80,"target":"B-10","text":"手动操作","font":"UDP明朝"}
      ]},
      {"screen":"B-10","title":"手动操作","items":[
        {"kind":"文本","x":64,"y":56,"text":"手动操作","font":"UDP明朝"},
        {"kind":"画面切换开关","x":64,"y":352,"width":240,"height":80,"target":"B-1","text":"返回首页","font":"UDP明朝"}
      ]}
    ]
  }
}
```

核对预检的 `engineering.page_creation_plan.fixed_switches` 及 `native_limits`。可执行环境须满足 `offline_only=false`、`native_session_ready=true` 和 `isolation_suspension=null`，先进行不打开编辑器的隔离探针检查。实际提交需预检 `executable=true` 且返回 `next_args`，再使用本次参数与全新的本地输出目录。仅做复核时传入 `evidence_receipt`，核对清单、工程文件、保存前与冷开对象表及原厂检查表。各模式使用相同的能力限制。
