# GT Designer3 MCP V0.9.80 使用说明

这是本地离线候选版，面向任意支持 stdio 的智能体。解压到新目录，用 Windows PowerShell 执行 `.\Install.ps1 -Client validation -Mode Full`。需要已安装的 CPython 3.12 x64、相应中文 GT Designer3。使用生成的 profiles 配置新建连接。原客户端不会自动切换。先查 `gt_status` 的 version、profile、tools、installed 和 build_capabilities。Lite、Standard、Full 各 11、27、53 项工具，以下入口在三种模式均可用。

## 从空白创建

gt_build 默认只做预检。以下为一次预检的完整参数。地址和用途由调用方明确提供。所有操作只改离线副本。

```json
{
  "dry_run": true,
  "plan": {
    "series": 3000, "model": "GT37**-WX", "width": 1280, "height": 800,
    "font": "UD黑体", "plc": "iQ-F",
    "pages": [{"screen": "B-1", "items": [
      {"kind": "位开关", "x": 60, "y": 100, "width": 108, "height": 52,
       "text": "请求", "device": "M100", "action": "置位", "lamp_device": "X11",
       "visible_when_on": "M130", "enabled_when_on": "M131"}
    ]}]
  }
}
```

核对预检返回的计划和对象数，正式调用用完整 next_args 加上 output，填入父目录存在且目标尚不存在的绝对目录。只接受已授权的计划。先看 ok，再检查 project_file、sha256、cold_reopen、native_check、errors、warnings、verification、delivery_ready 和 receipt.json。回执中 verified 限于列明的导出字段，不涵盖通信网络、运行联锁或设备安全。对要求全轮廓的任务必须另查 outline_unconfirmed 和每一项字体。

| 原厂版本 | 新建机型族与分辨率 | 说明 |
|---|---|---|
| GOT2000 1.410.0.3 | GT25**-W 800×480 | 使用轮廓黑体。got_ip 限适配的内网地址 |
| GOT3000 1.411.0.0 | GT37**-WX 1280×800、GT37**-X 1024×768、GT37**-FH 1920×1080 | 数值用 UD黑体。仅有字族证据时轮廓为未知。不能指定 got_ip |

- pages 为空时只核对机型。含对象时从 B-1 开始，最多 32 页、每页 64 项、合计 160 项。原厂自动尺寸、对象交叠和可达性仍需复核。其他字段沿用[构建手册](MANUAL-0.9.60.md)。
- PLC 类型按新建向导的以太网选项指定。内部 GB、GD 与外部位 M/X/Y、字 D 按控件种类检查。iQ-F 的 X/Y 用八进制 0 至 377，M/D 支持 0 至 7999。iQ-R 与 MX 的 X/Y 按十六进制解析。具体 PLC 资源范围及驱动站号仍须复核。禁止用 X 作为开关写入目标。
- 位开关 action 支持点动、置位、位复位、位反转。未指定时按点动核对。可独立指定 lamp_device 反馈位、visible_when_on 显示位和 enabled_when_on 操作允许位，后两者仅支持 ON 有效。字开关用 value 指定非负常数。不得以画面条件替代 PLC 安全逻辑。

## 从 GTX 转换到 GTY

先调用 gt_project_info(path) 核对磁盘版本，替换下例的 project_id。按同样的预检、正式调用流程执行。

```json
{"plan":{"mode":"convert","project_id":"P000000000000000000000000",
"model":"GT37**-WX","width":1280,"height":800,"scaling":"fit",
"scale_windows":true,"initial":"B-1","jpeg_policy":"exact"}}
```

fit 使用原厂缩放，keep 保留位置且 scale_windows 必须为 false。initial 是转换时打开的基本画面，须在导出对象表中存在。仅在向导出现尺寸变更页时应用缩放。新建分辨率清单与原厂向导实际可选项分别核对。默认 exact 要求 JPEG 内容摘要相同。明确允许原厂重编码供评审时才用 review_scaled，需同页唯一匹配和归一化图像比较。普通位图记录前后摘要和数量。跨系列转换始终返回 review_required，不自动放行。检查 before 和 after、导出业务字段、图片、分辨率、窗口及通信参数。空白页、共享库全文和原厂未导出字段不在对象比对范围内。

## 回读和维护

- gt_preview 用 screen 数组同传基本页和被调用的窗口页。window_render 只检查静态调用区域。缺图、遮挡、裁切、空白及动态状态需要单独复核，不能根据图片长宽确认完整性。
- 传 asset_hashes=true 获取原生图片摘要。传 native_groups=true 读取适配页面的成员及 key。GTY 仅开放基本画面局部组，按[维护手册](MANUAL-0.9.70.md)指定 key、include 和操作 object.group、group.move 或 object.ungroup。移动后重新取 key。禁止嵌套、模糊框选或自动修改原工程。
- gt_check(mode=state_inventory) 分页读取字体与注释引用。outline 为 null 表示无法确认，library_verified=false 表示未核对语言库全文。GTX 全语言另查 languages。editable 返回 objects_in_scope，候选为零时检查 hint。
- 失败先看错误及 task_id。只按明确的恢复回执重试，写入结果未知时不得重放。不允许切换前台。GTW 维持原查询范围。
