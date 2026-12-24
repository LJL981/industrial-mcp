# InoTouchPad V1R8C01SPC0Beta 本地 MCP 1.0

本机已经注册 inotouchpad-v18。在 Codex 新会话中输入「调用 itp18_doctor 检查汇川编辑器」，确认 ok 为 true。注册路径指向本目录，请保留整个目录。移动后在新目录用 PowerShell 重新注册。

    codex mcp add inotouchpad-v18 -- (Get-Command python.exe).Source -B -X utf8 (Resolve-Path .\server.py).Path

Windows、Python 3.11+，本机用 3.15.2 验证。无需 pip。使用本机安装的汇川组件，默认目录为 C:\Program Files (x86)\Inovance Control\InoTouchPad，可在 MCP 环境变量 ITP18_HOME 指定其他安装目录。主程序 1.8.1.0-5 和 sqlite3.dll 均须与实测 SHA-256 相符。工程读写使用本地进程，无需网络服务。

## 工作流程

1. 保存并关闭待处理工程。使用可信的本地工程目录，先保留完整备份。未保存的编辑器改动不会写入副本。
2. 提供 .hmiproj 的绝对路径。itp18_inspect 查看设备、画面和变量，可传 query、offset、limit。itp18_screen 按 screen_id 导出普通画面，检查 report 中跳过的内容。
3. itp18_add_screen 新建普通画面，itp18_add_widgets 按画面名追加控件。像素坐标从可见画面左上角开始。text 为文本，button 为无动作按钮，card 为矩形背景。itp18_edit 按名称移动控件、修改单语言文字或单独重命名画面。默认文字与翻译不一致时拒绝修改。
4. 每次写入都在同级 ITP18-Projects 下创建独立目录，可通过 ITP18_OUTPUT 改输出根目录。下一步请传上一步返回的 project。原文件不覆盖。出现报错请勿使用失败结果。输出副本需在编辑器重新编译，勿直接使用随原工程复制的运行文件。
5. 示例指令「对我提供的工程先列出普通画面。在副本新增名为设备概览的画面，左上角放置中文标题和一个无动作的详情按钮。回读新画面，报告位置和副本路径。」

### itp18_add_screen 参数示例

~~~json
{
  "project": "D:\\HMI\\Demo\\Demo.hmiproj",
  "name": "设备概览",
  "widgets": [
    {"type":"text","name":"Headline","text":"设备概览","x":24,"y":16,"width":320,"height":40},
    {"type":"button","name":"Details","text":"详情","x":24,"y":80,"width":160,"height":48}
  ]
}
~~~

## 验证及边界

运行 python -X utf8 check.py 会在临时目录复制安装自带的 button 示例，验证 stdio 握手、六项工具、越界拒绝、回读和源文件哈希。也可附加独立的测试工程路径，测试脚本会复制所在目录，需留出空间，使用无重名且至少 372×220 的工程。

本机另用 V1R8 编辑器升级并保存的 IT7070E 800×480 示例完成同一测试。重新打开生成的第 5 画面，确认标题、按钮和背景可见，保存后回读坐标分别为 (32,24)、(20,90)、(20,180)。见 verified.jpg。

依据示例工程表结构区分新版与旧示例。新版普通画面按一个屏宽和屏高换算场景原点。其他分辨率、旋转屏、分组、多语言、特殊画面及不同工程结构未经实机确认。没有提供在线粘贴、PLC 绑定写入、编译或下载功能。未进行触摸屏硬件测试。

基于 https://github.com/zhiliaooo/itpeasy 0.7.9 的离线后端，保留 MIT 许可。新增 server.py、check.py，并针对坐标和单语言文字同步修改 backend/file/append.py 与 patch.py。第三方互操作工具，非汇川官方接口。仅处理有权使用的工程并核对厂商许可。
