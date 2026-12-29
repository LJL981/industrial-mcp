# GT Designer3 MCP 0.10.22 叠加触控与采样

沿用 [0.10.21 批量核验](MANUAL-0.10.21.md)。`gt_build` 支持在同一次预检中保留工程原参数，单独解析调用方提供的 REAL 显示样本。

## 基本页与窗口页

查看 `engineering.window_layout.layouts` 下每个叠加目标。`base_touches` 只表示基本页可操作对象与窗口外框相交。新的 `cross_page_touches` 将窗口位置偏移加到窗口对象坐标后，逐一比较两页的对象矩形。

| 字段 | 含义 |
|---|---|
| `counts.both_touch` | 双方都是输入或开关，触控区域有交叠风险 |
| `counts.base_touch` | 基本页的可操作对象与窗口显示对象相交 |
| `counts.window_touch` | 窗口的可操作对象与基本页显示对象相交 |
| `unknown_pairs` | 有对象边界未知，不能按零风险处理 |
| `pairs` | 基本页和窗口页内的对象序号、相交矩形。每个目标返回最多 128 对，总数看 `pair_count` |

矩形采用半开边界。仅边缘相接不计入相交。按 GOT3000 画面设计手册 22.11，叠加时底层触摸开关仍可能动作。此处没有推断实际触摸范围、可见性、动作顺序、条件是否成立或 PLC 联锁。

## 为样本指定字序

示例中已有 `B-1` 第 2 项为 `D20` 的 REAL 数值显示，只声明 `display_only=true` 和小数位。给 `gt_build` 的完整清单另加下列预检参数。

```json
{
  "dry_run": true,
  "samples": [{"words": {"D20": 0, "D21": 16256}}],
  "comparison": {
    "sample_orders": [
      {"screen": "B-1", "item": 2, "device": "D20", "word_order": "low_first"}
    ]
  }
}
```

结果中该项的 `value` 为 1，`sample_word_order` 为 `low_first`。高字在前请显式传 `high_first`。每项独立指定，未列出的对象不会继承字序。无采样、目标不符或重复的声明会被拒绝。仅用于样本解码，不能修改输入对象或原清单字序，不生成执行请求。原厂数据格式、字序验证、PLC 实际值以及显示舍入须另验。
