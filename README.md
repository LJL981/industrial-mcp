# 工业自动化 MCP 备份

2026-12-24 · Windows · Codex 与 WorkBuddy

收录 12 项工业 MCP。两端共用的 iFA 和 EPLAN 各保存一份。表中状态取自备份时的客户端配置，未测试设备连接。Codex 内置的 node_repl 由客户端管理。

| 服务 | 原配置 | 备份与恢复 |
|---|---|---|
| GX Works Agent | Codex 开 | [增强脚本](gxworks/enhance.py) 配合下方 0.6.1 发行包 |
| 三菱 GT Designer3 | Codex 开 | [0.6.5-rc1 冻结快照](https://github.com/LJL981/industrial-mcp/tree/gt-designer3-v0.6.5-rc1/gt-designer3) · [源码、依赖和离线样例](gt-designer3/)，[中文说明书 PDF](gt-designer3/docs/GT-Designer3-MCP_0.6.5-rc1_Manual_zh-CN.pdf) 和 [Word 版](gt-designer3/docs/GT-Designer3-MCP_0.6.5-rc1_Manual_zh-CN.docx)。支持 GOT1000、GOT2000、GOT3000。新增属性写入仅适配 GOT2000。按目录说明创建 Python 3.12 虚拟环境 |
| iFA Evolution | Codex 开，WorkBuddy 关 | [PowerShell 脚本](ifa/) |
| InoTouchPad V18 | Codex 开 | [Python 服务及 itpeasy](inotouchpad/) |
| EPLAN | 两端开 | [Python 和 .NET 源文件](eplan/)，按上游说明重建虚拟环境和插件 |
| InoProShop LIMIT | Codex 开 | [1.1.2 源码](inoproshop/)，进入目录运行 npm ci 和 npm run build |
| TIA Portal 本地 | Codex 关 | [Python 服务和桥接源码](tia/)，按原说明编译桥接器 |
| TIA V20 虚拟机 | Codex 开 | 仅 SSH 模板，另行配置虚拟机、主机指纹和密钥，远端服务未复制 |
| Pro-face GP-Pro EX | Codex 开 | [本机源码副本](proface/)，参考[上游](https://github.com/jkdodin2003/proface-gpproex-mcp)构建，未验证与安装版逐字节一致 |
| GX Works3 Bridge | WorkBuddy 关 | [.NET 桥接源码](gxworks3-bridge/) |
| InoProShop 旧版 | WorkBuddy 关 | [Python 服务](inoproshop-legacy/) |
| SeedAgent TIA | WorkBuddy 关 | 仅启动模板，需另装 SeedAgent TiaProgrammingAgent 1.0.0 |

## 恢复

1. 克隆到 C:/MCP/industrial-mcp 或调整两个模板中的根目录。根据需要安装对应工程软件、运行时及依赖。保留各目录原许可和署名，部分上游说明引用的图片、测试和文档未收录。
2. 从 [GX Works Agent 发布页](https://github.com/Arienax/gxworks-agent/releases) 获取 0.6.1 的 GXWorks-Agent-MCP-windows-x64.zip，完整解压到 C:/MCP。备份时原包 SHA-256 为 `D56D8AA13AC5D9E392ADBB8E1ABE566E3B3AC4659AD47B6B82FCBB00914A6023`。原包主程序与本机安装文件一致。
3. 参考 [Codex](codex.example.toml) 或 [WorkBuddy](workbuddy.example.json) 模板，逐项核对路径、工作区和环境变量，替换占位符后合并所需条目。模板默认全部关闭。先在离线副本验证，再按需启用。
4. 如需校验源码，在仓库根目录使用 Git Bash 执行 `sha256sum -c SHA256SUMS`。文件按原始换行保存。

本仓库只保存选取的源文件、依赖清单、许可、配置示例和两份新建的三菱离线测试模板。没有备份客户工程、SSH 私钥、登录凭据、第三方安装包、编译产物或完整运行环境。原目录说明中的本机注册状态不适用于新电脑。
