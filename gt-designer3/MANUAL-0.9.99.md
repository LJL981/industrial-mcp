# GT Designer3 MCP 0.9.99 · 离线复核指南

[安装与回退](README.md#安装和切换) · [生成 Skill 握手](HMI-SKILL-HANDSHAKE.md) · [控制字、实数与 Unicode](MANUAL-0.9.98.md) · [空白模板](MANUAL-0.9.97.md) · [版本验收](V0.9.99-PLAN.md)

当前离线评审包内含 `OFFLINE_ONLY`，原厂任务已禁用。安装到独立目录后调用 `gt_status`，核对版本、模式和 `offline_only=true`。Lite、Standard 和 Full 共用下述参数。若客户端只显示摘要，用响应中的 `result_file` 和 `result_sha256` 验证完整 JSON。

## 生成方保留什么

独立开发服务执行 GTY 空页模板构建时，会将 5 份文件的 SHA-256 值写入 `receipt.json` 的 `evidence_sha256`。务必从原始成功响应单独留存 `receipt_sha256` 和清单。复核方需要可信摘要来源。文件一致性不能证明文件来源可信。

| 同目录固定文件名 | 可核对内容 |
|---|---|
| project.GTY | 文件大小和版本摘要 |
| screens.csv | 全部画面的编号、类型和标题 |
| before_save.csv、objects.csv | 保存前与冷开逐行对照，位置、尺寸、文字、各状态字族、地址、切页和可导出格式 |
| check.csv | 全部画面检查表头、结束行、错误和警告数量 |
| receipt.json | 清单、模板来源、窗口尺寸、设置、隔离、通信和汇总 |

## 接收方怎么调用

先核对 `gt_status.build_capabilities["3000"].engineering.evidence_receipt`。在原 `gt_build` 参数中保留原清单，设置 `dry_run=true` 并增加以下参数。将示例路径和摘要替换为实际值。

```json
{
  "dry_run": true,
  "evidence_receipt": {
    "path": "D:\\review\\receipt.json",
    "sha256": "0000000000000000000000000000000000000000000000000000000000000000"
  }
}
```

- `plan` 必填。可把 `plan.empty_template.path` 改成同一空白模板在当前电脑的绝对路径，原 SHA-256 和其他清单参数保持一致。程序不打开回执中的外部路径。
- 禁止与 output、task_id、resume、samples、object_export、screen_export 或转换模式混用。仅复核本版空页模板构建。旧回执可单独用 screen_export 与 object_export 对照，不补造历史摘要。
- 请求成功时返回 `state=reviewed`、`verification=offline_evidence`。不创建任务，不提供 next_args。错误、文件变化、清单或回执不匹配时停止。不得重试写入。
- `consistent` 表示本次重算和回执一致。看 `checks_clean` 判断原厂错误、警告是否均为零，并核对 `evidence_review.plan_matched`、`review_count` 和 `object_checks`。三个 Unicode 控件可能出现三个 unknown，因为对象 CSV 不含字符代码。分别核对 `receipt_only` 下的属性表记录。缺失证据不能按通过计。
- `native_check=false`、`project_reparsed=false` 和 `delivery_ready=false` 描述本次离线复核。它未重新打开工程，不能证明现场联锁、图像质量、PLC 字序、UStr 协议或输入应答。

## 生成方注意事项

本版保留 GTY 1.411 的重叠窗口 1、数值显示和 Unicode 子集。监视模式与 PLC 运行协议分开。若原需求明确要求全 UDP明朝、指定 W 页、实际反馈和业务协议，单独的兼容实验不得降低原清单要求。新增 B/W 页在隔离窗口站未确认时以 `native_limits` 为准。禁止回退前台。
