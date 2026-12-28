# 三菱 GT Designer3 MCP 0.9.87 操作说明

此包供 Windows x64、Python 3.12 x64、中文版 GT Designer3 离线使用。GOT2000 1.410.0.3 和 GOT3000 1.411.0.0 是主要测试版本。GOT1000 保留原读取范围。安装、现有工程操作和转换继承 [0.9.80 手册](MANUAL-0.9.80.md)，本页描述新增参数及覆盖旧结论的限制。

## 安装与确认

在新的可写目录解压 ZIP。运行 Install.cmd 或执行以下 PowerShell 命令。客户端名可自定。使用生成的 profiles 配置接入 stdio，重连后调用 gt_status。确认版本为 0.9.87，并核对工具数量。Lite、Standard、Full 分别为 11、27、53。三种配置均有 gt_build，不自动切换。

```powershell
.\Install.ps1 -Client validation -Mode Full
```

默认读取磁盘快照，未保存的编辑器内容不在里面。不要指定原工程作为输出。遇到会话变化、超时、未知弹窗或原厂检查失败，应查看失败阶段。禁止重放写入或自动回退前台。桌面协议监测无法覆盖所有远控软件。

## 从空白构建

将以下 JSON 作为 gt_build 参数。预检不打开编辑器。核对 capabilities、unresolved、工具返回的 next_args，在获准写入后给 next_args 加一个不存在的 output 绝对目录，父目录须存在。保留完整 plan。大回执可能写到 result_file，验证 result_sha256 后读取。

```json
{
  "dry_run": true,
  "plan": {
    "series": 2000, "model": "GT25**-W", "width": 800, "height": 480,
    "font": "轮廓黑体", "plc": "iQ-F",
    "requirements": {"outline": true},
    "groups": [{"number": 1, "title": "共享", "records": [
      {"number": 1, "texts": ["运行", "Run"]},
      {"number": 2, "texts": ["停止", ""]}
    ]}],
    "pages": [
      {"screen": "B-1", "items": [
        {"kind": "开关", "action": "点动", "device": "M10", "lamp_device": "M120",
         "visible_when_off": "M121", "enabled_when_off": "M122", "text": "点动",
         "x": 20, "y": 58, "width": 108, "height": 48},
        {"kind": "注释显示", "group": 1, "comment": 1, "x": 18, "y": 120},
        {"kind": "画面调用", "target": "W-1", "x": 530, "y": 114}
      ]},
      {"screen": "W-1", "width": 224, "height": 96, "items": [
        {"kind": "文本", "text": "状态", "x": 20, "y": 22}
      ]}
    ]
  }
}
```

* 基本页和窗口页合计最多 32 页，单页最多 128 项，整单最多 160 项。每页起点唯一。窗口宽高成对指定，默认沿用画布尺寸。静态调用只接受 B 页指向已声明的 W 页，x、y 为调用点。预检按完整窗口拒绝越界。原厂对象表可能只给内容范围或 1×1 占位。核对 window_sizes，另用 gt_preview 同传 B/W 页查看 window_render。
* 开关必须指定一个动作。点动、置位、位复位、位反转对应位开关。字写入要求字地址和 value。切页要求 target。可继续使用已有原生类型。既有位开关省略动作时仍按点动。位开关的显示和操作条件各自只能选 when_on 或 when_off，同一对象可以使用独立反馈。display_level 和 action_level 取 0 至 15，仅设置控件等级。expected_figures 是按导出状态顺序核对的原生图形名，不负责创作或选择图形。
* groups 最多 8 组，每组最多 512 条，记录号升序且唯一。texts 逐列列出全文，同组列数一致，最多 8 列。缺译必须显式给空字符串。单条最多 120 字符，暂不接收双引号或控制字符。GTX 用 GBK CSV，GTY 用 Unicode 文本。只对所建分组核验全文和编号，引用对象另按画面和位置校验。已有 GTX 的共享修改沿用 shared=true。GTY 既有库通用修改尚未开放。
* 位图传 image 本地绝对路径、image_sha256 原件摘要及原始宽高，仅接受不透明 BMP/PNG。可另给 expected_native_sha256，比对冷开原生位图数据。源文件字节和原生位图数据是两种证据。没有预期原生摘要则列为待复核。重编码及调色板的视觉一致性需另验。

## 如何判断交付

ready 只表示可以执行预检后的清单。ok 只表示调用完成。新建检查 native_passed、plan_matched、evidence_complete、verification、delivery_ready。只在 verification 为 verified 且 delivery_ready 为 true 时接受所列离线核验范围。原厂错误会阻止发布，警告、缺证或不满足要求会阻断自动交付。待复核副本请看 receipt.json 的 unresolved、bindings、switch_states 和 evidence。转换始终需要复核。

轮廓要求默认开启。GOT2000 用轮廓黑体。GOT3000 用 UD黑体时只能确认字族，逐状态标记未知。请勿通过关闭要求掩盖缺证。gt_check 的 communication 模式传 project_id，核对厂商、机种、接口、驱动、端口更新状态和 IP。requirements 可要求 driver、station、plc_ip、subnet。GOT2000 可另传 got_ip 设置地址。禁用的字段不代表设备生效值，站号、PLC IP 及部分驱动可能不可读。仅对已明确要求的字段判定，不代表实际通信成功。

## 图片和原生组合

用 gt_preview(project_id,screen,asset_hashes=true) 读取实例。给 gt_modify 图元或维护批次传 protected_images，数组项仅含 screen、rect、kind、sha256。先 dry_run=true。正式执行前后均核对保护实例。GTX 既有图元的 asset.import 和 asset.replace 仍需适配的 1.410 原生种子。等位置且像素相同的纯位图导入或同位置替换预检可返回 already_satisfied，此时停止。原生位图格式不同的重复位置请求会被拒绝。asset.remove 仅按明确 key 移除普通位图。verified.asset_diff 记录实例、大小和增减，resource_released 为空表示无法确认回收。

局部组合沿用 object.group、group.move、object.ungroup。逐次取新副本的对象 key，平移后核对成员和绑定。GTY 的图元修改仍限定为已适配的局部组。界面设计、控件选型、业务和报告由调用方负责。未执行仿真、设备通信或现场验证。
