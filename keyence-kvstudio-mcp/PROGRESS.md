> **V1.0.0 Preview 已冻结**　2026-12-27 起暂停开发。仅在用户明确要求后恢复。见[冻结记录](FREEZE.md)。

# 1.0.0 Preview · 本地恢复

当前主线为 ProjectPlan.cs、NativeJobs.cs、NativeOps.cs 和 EditorProbe.cs。新工程工具使用独立站四进程流程。原 0.9.5-preview.3 可回退。使用 python checkpoint.py 1.0.0-preview restore 验证摘要并恢复到尚不存在的同级目录。安装版本保留多目录，切换客户端命令即可回退。生成记录永久文件在用户目录 KeyenceKvMcp/Runs 的对应任务下。重建使用上次 tree.json，勿删除原模板及其受跟踪文件。历史 KPR 不含生成契约时不得套用同名重建。测试夹具 KV_CREATED 为第一轮生成归档，KV_GOOD 为原 KV-X520 测试模板。见 tests/generation.py、tests/generation_demo.py。跨机器、完整变量、原生 LD 等阻塞项保留，不上传外部仓库。

# 0.9.5 Preview.3 本地进度

本地初测目录 0.9.5-preview-C5F520A45477 为修正前构建，不用于交付。已完成原厂 16 列变量读取、全列差异与 audit 归档磁盘基线检查，尚未突破独立站的实时导出与截图。可用 python checkpoint.py 0.9.5-preview.3 restore 恢复到新目录。保留 Preview.2 的源码及安装版本。复验还需 KV_ARCHIVE 对应 KV_SAMPLE 的 audit 归档、KV_PRE 与 KV_POST 两份带表的 verify 归档。下一步优先准备专用离线交互环境或使用经验证的原厂接口。不要在宿主共享站重试。

# 0.9.5 Preview 本地进度

0.9.5-preview 初始构建曾出现菜单展开失败，保留原始快照作为排障证据。使用 0.9.5-preview.2 修订版。独立站原厂诊断已验证。可通过 checkpoint.py 0.9.5-preview.2 restore 恢复到新目录。0.9.4-preview 快照和安装目录保留。测试 KV_TEXT 指向含 27 条错误的新 validate 归档，KV_PAIR 仍指向旧 0.9.4 的 validate 归档。未同步 Git。

下一阶段先处理专用交互环境和变量回读，避免重复尝试共享宿主窗口站。截图、全变量表和写入仍未满足阶段要求，不能据此开启默认编辑。

# 0.9.4 Preview · 本地阶段

独立站双副本、转换证据复查、环境拒绝测试及专用测试机探针已实现。当前仍为预览。0.9.3-preview 本地源码与 Git 标签 keyence-kvstudio-mcp-v0.9.3-preview 可回退。新版本未同步 Git。使用 python checkpoint.py 0.9.4-preview restore 恢复到新的同级目录。

恢复工作时先读使用说明中的环境约束。VMware 运行列表为空，已登记环境为 TIA 或 WinCC，未启动或修改。下一步在专用离线虚拟机验证 CamRead 的 audit，保留 JSON 与完整任务目录。待变量表和截图分别核实后才评估写入，不得自动切换到宿主共享窗口站。KV_PAIR 环境变量指向本版本 validate 生成的 tree.json，供 test_pair.py 复制后做破坏性负例测试。

# 0.9.3 Preview 进度和恢复入口

已完成文件层变更、静态网络、双副本验证、独立窗口站扩展、CPU 回归与 Windows x64 打包。未进入 RC。恢复时先读 ISSUES.md 和 VERIFICATION.md，优先验证具备独立交互会话的测试环境能否保留原厂接口与注释，禁止自动退回用户桌面。

## 复现

- 在项目目录使用 .NET 10 SDK 执行 dotnet build src -c Release。Windows 上使用 Python 运行 python -X utf8 -m unittest discover -s tests，专用样本缺失时有条件跳过。MCP 客户端测试另需官方 Python mcp 和 Node @modelcontextprotocol/sdk。原厂脚本需本机匹配安装，严格模式设置 KV_REQUIRE_PRIVATE_STATION=1。共享窗口站的历史测试脚本不属于默认套件。
- 打包时设置 DOTNET_ROOT 指向 .NET 10 SDK 所在目录，执行 python scripts/package.py。生成自包含预览包到上一级 outputs。安装验证和客户端样例见使用说明。
- 执行 python checkpoint.py 版本号 创建版本源码 ZIP 和 SHA-256。执行 python checkpoint.py 版本号 restore 解压至新同级目录，不覆盖现有文件。已生成的同名快照不可覆盖。运行时回退保留两套目录，客户端命令改回旧路径。快照含源码、文档和通用测试，不含专用样本或缓存。
- 0.7.0 基线已恢复校验。0.7.3-preview、0.8.2-preview 是开发中间快照，使用其当时实际程序集版本，不是独立发行包。最终版本以 0.9.3-preview 快照为准。交付前检查所有源码和安装包的校验摘要。

验收已结束。Windows 自包含包安装成功，复验 91 项测试和 3 组独立站任务。当前状态为 0.9.3 Preview，正式版阻塞项见 ISSUES.md。
