# industrial-mcp

**Industrial Automation MCP Collection for Windows — PLC, HMI & Electrical Design**  
**工业自动化 MCP 合集 · PLC 编程、触摸屏工程与电气设计**

> **14 项服务 · Codex 与 WorkBuddy 配置模板 · 三菱离线测试样例 · SHA-256 文件校验**

![Platform](https://img.shields.io/badge/Platform-Windows-0078D6)
[![Codex](https://img.shields.io/badge/Codex-TOML-181717)](codex.example.toml)
[![WorkBuddy](https://img.shields.io/badge/WorkBuddy-JSON-2563EB)](workbuddy.example.json)
[![GT Designer3](https://img.shields.io/badge/GT%20Designer3-0.10.28_dev-16805D)](gt-designer3/)

[服务清单](#服务清单--services) · [快速上手](#快速上手--quick-start) · [文件校验](#文件校验--verification) · [GT Designer3 中文说明书](gt-designer3/MANUAL-0.10.28.md)

---

## 项目简介 / Overview

本仓库保存了 **2026-12-24** 备份的工业自动化 MCP 服务源码、脚本和客户端配置示例。你可以按工程软件选择服务，在 Windows 上恢复 Codex 或 WorkBuddy 的工具配置。两个客户端共用的 iFA 和 EPLAN 各保留一份。Codex 内置的 `node_repl` 由客户端管理。

> [!IMPORTANT]
> 两份模板中的服务默认全部关闭。下表的开关状态仅记录备份当天的配置。TIA V20 虚拟机和 SeedAgent TIA 只提供启动模板，需自行准备对应服务。

## 一句话让 AI 协助配置 / Setup Prompt

将下面的提示词发给能访问本地文件的 AI 助手，按需替换服务名和客户端名。

```text
请根据 https://github.com/LJL981/industrial-mcp 的 README 和 codex.example.toml，检查本机 GT Designer3 MCP 的依赖和路径，给出可合并到 Codex 的配置片段。保留已有配置，保持服务关闭，只用离线样例说明验证步骤。
```

---

## 服务清单 / Services

### PLC 编程与工程分析（9 项）

| 服务 | 备份时的客户端状态 | 文件与恢复说明 |
|---|---|---|
| 基恩士 KV STUDIO Ver.12G | 源码快照，未加入配置模板 | [V1.0.0 Preview 冻结基线](https://github.com/LJL981/industrial-mcp/tree/keyence-kvstudio-mcp-v1.0.0-preview/keyence-kvstudio-mcp) · [中文说明](keyence-kvstudio-mcp/使用说明.md) · [验收记录](keyence-kvstudio-mcp/VERIFICATION.md)。24 个工具，已验证 KV-X520 模板生成、批量重建和原厂转换。KV-X310 新增 ST 未通过。 |
| GX Works Agent | Codex 开 | [增强脚本](gxworks/enhance.py) 配合下方 0.6.1 发行包 |
| GX Works3 Bridge | WorkBuddy 关 | [.NET 桥接源码](gxworks3-bridge/) |
| iFA Evolution | Codex 开，WorkBuddy 关 | [PowerShell 脚本](ifa/) |
| InoProShop LIMIT | Codex 开 | [1.1.2 源码](inoproshop/)，进入目录运行 npm ci 和 npm run build |
| InoProShop 旧版 | WorkBuddy 关 | [Python 服务](inoproshop-legacy/) |
| TIA Portal 本地 | Codex 关 | [Python 服务和桥接源码](tia/)，按原说明编译桥接器 |
| TIA V20 虚拟机 | Codex 开 | 仅 SSH 模板，另行配置虚拟机、主机指纹和密钥，远端服务未复制 |
| SeedAgent TIA | WorkBuddy 关 | 仅启动模板，需另装 SeedAgent TiaProgrammingAgent 1.0.0 |

### HMI 触摸屏工程（4 项）

| 服务 | 备份时的客户端状态 | 文件与恢复说明 |
|---|---|---|
| 三菱 GT Designer3 | Codex 开 | [0.9.30 稳定冻结快照](https://github.com/LJL981/industrial-mcp/tree/gt-designer3-v0.9.30/gt-designer3) · [操作说明](gt-designer3/MANUAL-0.10.28.md) · [验证记录](gt-designer3/V0.10.28-PLAN.md) · [盲测指南](gt-designer3/BLIND-TEST.md) · [0.9.0 快照](https://github.com/LJL981/industrial-mcp/tree/gt-designer3-v0.9.0/gt-designer3) · [0.6.5-rc1 快照](https://github.com/LJL981/industrial-mcp/tree/gt-designer3-v0.6.5-rc1/gt-designer3)。[源码和通用样例](gt-designer3/) 支持 GOT2000、GOT3000 隔离副本编辑与核验，保留 GOT1000 查询。[0.10.28 开发候选](gt-designer3/README.md) 支持 GOT3000 按页核对冷开属性，单独核验叠加窗口位置。613 项离线回归通过，四页组合工程的原厂复测尚未完成。WorkBuddy 完整盲测对应 0.9.30 稳定版，未做现场验证。需 Python 3.12 x64，原厂操作需对应编辑器 |
| 基恩士 VT STUDIO Ver.8G | 源码快照，未加入配置模板 | [V1.5.0 冻结基线](https://github.com/LJL981/industrial-mcp/tree/keyence-vtstudio-mcp-v1.5.0/keyence-vtstudio-mcp) · [使用说明](keyence-vtstudio-mcp/README.md) · [验证记录及后续计划](keyence-vtstudio-mcp/PLAN.md)。15 个工具，编辑与原厂检查限简体中文 VT5 8.56，未做设备或现场验证。 |
| InoTouchPad V18 | Codex 开 | [Python 服务及 itpeasy](inotouchpad/) |
| Pro-face GP-Pro EX | Codex 开 | [本机源码副本](proface/)，参考[上游](https://github.com/jkdodin2003/proface-gpproex-mcp)构建，未验证与安装版逐字节一致 |

### 电气设计（1 项）

| 服务 | 备份时的客户端状态 | 文件与恢复说明 |
|---|---|---|
| EPLAN | 两端开 | [Python 和 .NET 源文件](eplan/)，按上游说明重建虚拟环境和插件 |

---

## 快速上手 / Quick Start

### 1. 获取仓库

在 Windows PowerShell 中执行以下命令。默认路径与两份配置模板一致。

```powershell
git clone https://github.com/LJL981/industrial-mcp.git C:/MCP/industrial-mcp
Set-Location C:/MCP/industrial-mcp
```

### 2. 准备工程软件与依赖

根据上表进入所需服务目录，按目录说明安装对应的工程软件、运行时和依赖。原说明中的本机注册状态不适用于新电脑。

**仅使用 GX Works Agent 时需要以下发行包。**

- 从 [GX Works Agent 发布页](https://github.com/Arienax/gxworks-agent/releases) 下载 `0.6.1` 版 `GXWorks-Agent-MCP-windows-x64.zip`，完整解压到 `C:/MCP`。
- 确认主程序位于 `C:/MCP/GXWorks-Agent-MCP/gxworks-agent-mcp.exe`。备份时，原包主程序与本机安装文件一致。
- 原始 ZIP 的 SHA-256 为 `D56D8AA13AC5D9E392ADBB8E1ABE566E3B3AC4659AD47B6B82FCBB00914A6023`。

### 3. 合并客户端配置

| 客户端 | 配置模板 | 启用所选服务 |
|---|---|---|
| Codex | [codex.example.toml](codex.example.toml) | 将对应条目的 `enabled` 改为 `true` |
| WorkBuddy | [workbuddy.example.json](workbuddy.example.json) | 将对应条目的 `disabled` 改为 `false` |

逐项核对安装路径、工作区和环境变量，替换占位符。若使用其他克隆位置，请同步修改模板中的仓库路径。只合并需要的条目，保留客户端原有配置。先在离线工程副本上验证，再按需启用。

## 文件校验 / Verification

在仓库根目录打开 **Git Bash**，执行以下命令核对清单中的文件。

```bash
sha256sum -c SHA256SUMS
```

文件保留原始换行。若校验失败，请检查文件内容及 Git 是否转换了换行符。

---

## 备份范围与安全说明 / Disclaimer

仓库收录选定的源文件、依赖清单、许可、配置示例和三份三菱通用离线测试样例。客户工程、SSH 私钥、登录凭据、第三方安装包、编译产物及完整运行环境均未收录。

**备份时未测试设备连接。** 文件校验只能确认内容与清单一致，无法确认工程软件兼容性或现场设备状态。

## 署名与许可 / Credits & Licenses

各组件的许可与署名见对应目录，使用和分发时请保留原始声明。部分上游说明引用的图片、测试和文档未随备份收录。
