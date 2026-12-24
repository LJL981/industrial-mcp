# iFA Evolution 本地 MCP 0.2.0

当前开发机已注册为 ifa-evolution-local。保持此目录位置不变，在 iFA 中打开工程后新建 Codex 会话。可直接说“用 ifa-evolution-local 读取当前工程，列出 PLC 和周期任务，再查找 FB_Axis”。

## 运行条件

本机 PowerShell 7.5 或更高版本和 iFA 安装目录 C:\Inovance\iFA Evolution\Bin\Api 下的协议 DLL。服务按需启动，通过标准输入输出通信，仅请求本机 127.0.0.1 的 9000 端口，不使用汇川云端 Token。请确认该端口由 iFA 占用。连接失败时检查 iFA 是否已启动和打开工程。升级软件可能改变协议。

MCP 在本机读取数据。调用时返回的源码等内容会进入所使用的 AI 客户端和模型上下文，请遵守工程保密要求。草稿以明文保存在 drafts 子目录，分享工具时请排除该目录。

## PLC 工具

| 名称 | 用法 |
|---|---|
| ifa_project | 读取当前工程和 devices，取 identity 作为 deviceId |
| ifa_nodes | deviceId 必填，query 模糊匹配路径或类型。返回 nodeId |
| ifa_hardware | 同上，列出硬件组态 |
| ifa_tasks | 按 deviceId 查看周期、优先级和绑定程序 |
| ifa_read | deviceId 和 nodeId 必填。section 可选 all、body 或 variables，长文本用 nextOffset 作为下次 offset，直至达到 total。先拼接 text 再解析 JSON |
| ifa_stage_st | 提交 deviceId、nodeId 和完整 body。仅生成 ST 正文草稿，不含变量声明，不修改工程 |

## 人工复核

对比修改稿目录中的 original.st 和 proposed.st。先备份整个工程。以下命令在当前目录的 PowerShell 7 中运行，替换 GUID 为草稿文件夹名。

~~~powershell
pwsh -NoProfile -File .\review.ps1 -DraftId <GUID>
~~~

默认只核对当前项目路径、节点指纹和请求格式，不检查 ST 语法。可选的 -Apply 参数需要交互输入节点名，会调用 iFA 的更新接口并回读正文。这个写入分支未在真实工程上执行验证，仅建议在独立测试副本中试用。切勿在中途切换工程。遇到超时先检查编辑器内实际结果。保存和编译由用户在 iFA 内完成。没有下载到 PLC、启停设备、仿真或在线写变量工具。

## 迁移或移除

~~~powershell
codex mcp remove ifa-evolution-local
codex mcp add ifa-evolution-local -- (Get-Command pwsh).Source -NoProfile -NonInteractive -File (Resolve-Path .\server.ps1).Path
~~~

本机验证覆盖 MCP 握手、工具发现、工程、程序和硬件树、任务、PRG、FB、FUN、动作、GVL、枚举、结构体、分页和草稿校验。测试使用已打开工程的只读接口，未保存工程或操作 PLC。


## HMI 扩展

共 28 个工具，含 6 个 PLC 工具和 22 个 HMI 工具。在其他电脑使用时先解压到固定目录，在该目录使用 PowerShell 7.5+ 执行下列命令。需要安装 Codex CLI 和具有相同协议 DLL 的 iFA Evolution。注册会指向此目录，同名服务会使用新路径。重新打开 Codex 会话。

~~~powershell
pwsh -NoProfile -File .\register.ps1
~~~

以下工具名统一加前缀 ifa_hmi_。读列表时支持 offset 和 limit，每页默认 50，最大 500。

| 工具后缀 | 用途 |
|---|---|
| devices、tree | 获取设备名 sName、设备 ID sDeviceId 和目录。画面父目录类型 304，变量父目录类型 313 |
| screens、screen、types | 画面列表、单页属性、可用控件类型 |
| elements、properties | 画面控件列表和详细属性，elementIds 使用 ElmId 的整数数组 |
| tables、variables、links | 变量表、表内变量和连接 |
| groups、discrete、analog | 报警组和两类报警查询 |
| create_screen、edit_screen | 新建画面、修改画面属性 |
| create_element、edit_elements | 添加控件、批量修改已有控件属性 |
| create_table、create_variable | 新建变量表、变量。变量名在设备内应唯一 |
| bind、add_discrete、add_analog | 实验性绑定和报警创建，尚未通过写入验证 |

### 操作示例

向 Codex 提出“列出当前工程的 HMI 和全部画面，找到主页上的按钮，读取文字、字号和尺寸，先给我修改预览”。先调用 ifa_hmi_devices，再按真实设备名和画面名传入参数。例如调用 ifa_hmi_edit_elements 时传入下面的 JSON，ID 需要替换为实际值。

~~~json
{"deviceName":"HMI_1","screenName":"005-主页","elementIds":[50],"patch":{"TextContent":"操作主页","Size":"160,64"}}
~~~

所有 HMI 写入工具均先预览。核对 project、request 和实际目标并备份工程，经用户确认后，在同一 MCP 进程内用相同参数附加 confirm 字段，将值设为预览返回的令牌。令牌单次有效，10 分钟过期。切换工程、属性变化或客户端重启后请重新预览。令牌仅用于防止误提交，不能替代人工审核。写入直接作用于 iFA 编辑器，无自动撤销。超时先核对实际结果，不要盲目重试。

属性修改返回 applied 表示接口接受，matches 表示修改值和回读一致。坐标可能按中心点返回，部分位置修改被忽略，请检查 readback。创建类操作用对应查询工具核对。新建变量的 varElement 可参考 {"name":"DemoFlag","dataType":"1","length":1,"initialValue":"false"}，类型编码请从工程同类型变量确认。报警数组元素按版本参考现有配置，常用字段包括 alarmId、variable、description、triggerMode、alarmGroup，离散报警另有 triggerBit，模拟报警另有 limitValue。

在本机隔离工程副本中验证了创建画面、背景色修改、创建按钮、按钮文字和尺寸回读、创建变量表和变量、篡改请求及令牌重放拦截。未验证保存重开后的持久性、实际设备运行、绑定及新增报警。此版无画面文件导入导出、脚本编辑、控件删除、编译或下载功能。压缩包不含汇川 DLL、工程、凭据和草稿。
