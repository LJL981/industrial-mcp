# GT Designer3 MCP 0.9.60 从零构建

本地候选版。沿用 [0.9.50 的既有工程流程](MANUAL-0.9.50.md)。Lite、Standard、Full 均提供 gt_build。Lite 面向任意客户端。通过 Install.cmd 安装后重新连接，gt_status 核对版本。

## 新建

先发起 gt_build 预检。以下参数没有工程来源。服务只校验结构、机型、数量、范围与引用。

```json
{
  "plan": {
    "series": 2000, "model": "GT25**-W", "width": 800, "height": 480,
    "font": "轮廓黑体", "plc": "iQ-F",
    "pages": [
      {"screen":"B-1","items":[
        {"kind":"文本","x":40,"y":30,"text":"新建测试"},
        {"kind":"位开关","x":30,"y":120,"width":110,"height":56,"device":"GB200","text":"点动"},
        {"kind":"画面切换开关","x":240,"y":20,"width":110,"height":56,"target":"W-1","text":"导航"}
      ]},
      {"screen":"W-1","title":"公共导航","items":[
        {"kind":"画面切换开关","x":40,"y":20,"width":110,"height":56,"target":"B-1","text":"首页"}
      ]}
    ]
  }
}
```

正式调用采用完整 next_args 并增加 output，值为父目录已存在的新目录绝对路径。大清单请按 result_sha256 核验 result_file 后读取完整参数。正式调用会运行原厂软件，建议客户端超时覆盖每对象 6 秒及额外 3 分钟。禁止重复提交已发布的工程。若任务忙请等待前一任务结束。

- 不传 pages 创建空白工程。空白仅冷开验证机型，native_check=false，错误数和警告数为空。
- 非空工程首屏 B-1，画面号和同页对象起点唯一。最多 32 页，每页 64 项，合计 160 项。文本自动定宽，图元传 width、height，控件可采用原厂尺寸。预检无法保证所有自动尺寸和对象间距。原厂显示栏需 100% 缩放、96 DPI。
- 位开关使用点动，字开关传非负常数 value。地址仅限内部 GB、GD。画面切换使用 target，B 对应基本画面，W 对应重叠窗口 1。GTX 的 W 页可显式传字开关 GD101、value=0 用于关闭。窗口跳转、触摸区域和实际关闭行为仍须仿真。
- 可在 plan.edits 传有序操作，如 `[{"op":"copy","screen":"B-1","destination":"B-2"},{"op":"rename","screen":"B-2","title":"副页"},{"op":"delete","screen":"B-2"}]`。先生成最终页面清单，再校验引用。复制保留原地址和跳转目标。不会对磁盘已有工程删除或改名。
- GTX 使用中文编辑器 1.410.0.3。可指定 plc 为 iQ-F、iQ-R 或 MX，使用向导的三菱以太网驱动，got_ip 可显式指定。GTY 使用 1.411.0.0，传 series=3000、model=GT37**-FH、width=1920、height=1080、plc=MX、font=UD黑体。机型不符时阻断。仅离线配置，站号、系统语言及通信状态不在验收范围。
- 字体由调用方指定。校验导出的字体字段，含各状态。GTX 使用轮廓黑体。GTY 的 UD黑体为原厂字族名，不能由此推断已验证与 GTX 轮廓字体等效。数值控件不接受微软雅黑。无字体字段的纯图形不计入字体记录。
- 非空输出含 project.GTX 或 project.GTY、receipt.json、objects.csv、check.csv。回执保存展开后的清单、对象行号和坐标。原厂错误、字段不符、重开异常均停止发布。警告单列。使用 output_project_id 调 gt_preview，screen 传画面号数组，核对 source_sha256。原厂数据检查未验证仿真、逻辑、联机或现场运行。
