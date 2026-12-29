# GT Designer3 MCP 0.9.90 离线评审手册

**此包用于不启动原厂编辑器的评审。** 仅在新的可写目录解压使用。安装需要 Windows x64 和 CPython 3.12 x64。依赖来自包内离线 wheel，无需配置客户工程。安装生成独立的客户端配置文件，不修改已运行客户端。

## 安装与核对

在已解压目录执行以下命令，或双击 Install.cmd 使用默认配置。

```powershell
.\Install.ps1 -Client validation -Mode Full
```

1. 调用 `gt_status`。确认 `version="0.9.90"`、`offline_only=true`、`native_session_ready=false`、`foreground_allowed=false` 和 `isolation_policy="private_station_only"`。如版本不同，当前客户端连接的是其他服务。
2. 可调 `gt_status(isolation_probe=true)`。它只启动短时 Python 探针，核对普通作业与专用剪贴板作业的窗口站、桌面及进程归属。检查 `editor_started=false`。不应据此判断原厂任务可用。
3. Lite、Standard、Full 预期各有 11、27、53 个工具。Lite 可供任意智能体使用。工具可见不代表实际执行路径可用。

## 可验证的功能

- `gt_project_info` 取得指定磁盘工程的哈希和项目编号。未保存的内容不参与识别。GTW 通用样例可做离线查询，已导出的对象表可独立分析。首次获取 GTX、GTY 对象表通常需要原厂导出。
- `gt_build` 支持清单静态预检。下列参数不会生成工程。评审期间不要执行返回的正式写入参数。

```json
{
  "dry_run": true,
  "plan": {
    "series": 3000, "model": "GT37**-WX", "width": 1280, "height": 800,
    "plc": "iQ-F", "font": "UDP明朝",
    "pages": [{"screen": "B-1", "items": [
      {"kind": "文本", "x": 50, "y": 60, "text": "状态"},
      {"kind": "文本", "x": 50, "y": 140, "font": "UD明朝", "text": "设备监控功能测试程序"}
    ]}]
  }
}
```

预期为 `state="validated"`、`ready=true`、`objects=2`、`native_check=false`、`delivery_ready=false`。静态校验和原厂执行资格分开。状态中的 `native_build` 对 GOT2000 返回 `wizard_blocked`，对 GOT3000 返回 `partial`。离线标记对两系列都生效。需要编辑器的操作会被拒绝，遇到 `ISOLATION_BLOCKED` 应停止操作。

## 接口变化

构建清单上限 32 页、每页 128 项、整单 1,200 项。首屏 B-1。GOT2000 指定轮廓黑体，GOT3000 的 UD明朝或 UDP明朝按实际字名核对。数值和字符串输入、显示使用 UD明朝。新建 GTY 基本文本按 30 像素高、每 UTF-16 单元 30 像素预留宽度，比例字可能留白。超出画布时阻断。未验收全部字体和状态。

`native_copy=true` 仅复用符合条件且内容完全相同的基本页。复制页可通过 `edits[].bindings` 明确指定 `x,y,field,before,after`，更改地址的页面重新绘制。不得将画面重复引用当成独立绘制。

预检给出 B 类任务编号。实际写入开始后才存在可查的 `gt_task` 记录。`checkpoint_pages` 指定页间保存间隔。`cancel=true` 请求取消，仍须检查终态。恢复限定原任务、原清单、原输出目录、同版编辑器与隔离策略，使用 `resume=true`。无快照时可能从头开始。已发布结果会核验清单与工程文件摘要，禁止重放变化的副本。转换和普通修改不适用这套恢复流程。

## 隔离和交付边界

评审包包含受清单校验的 `OFFLINE_ONLY` 标记。开发源码也可通过进程环境变量 `GT_MCP_OFFLINE_ONLY=1` 启用纯离线限制。保持客户端原配置。本包未获原厂生产验收。

原厂路径使用非交互窗口站。新版服务增加了前台及捕获进程归属检查，桌面状态异常或会话变化时停止。监测采用抽样，无法排除间隔内短暂变化，其他应用的自动切换也可能触发保护。仅记录计数及错误类型，不保存鼠标位置、窗口标题或剪贴板内容。

使用旧版说明前先核对[本次限制](V0.9.90-PLAN.md)。本轮没有仿真、PLC 连接、触摸屏传输或现场验证。
