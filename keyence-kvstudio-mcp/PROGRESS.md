# 0.9.3 Preview 进度和恢复入口

已完成文件层变更、静态网络、双副本验证、独立窗口站扩展、CPU 回归与 Windows x64 打包。未进入 RC。恢复时先读 ISSUES.md 和 VERIFICATION.md，优先验证具备独立交互会话的测试环境能否保留原厂接口与注释，禁止自动退回用户桌面。

## 复现

- 在项目目录使用 .NET 10 SDK 执行 dotnet build src -c Release。Windows 上使用 Python 运行 python -X utf8 -m unittest discover -s tests，专用样本缺失时有条件跳过。MCP 客户端测试另需官方 Python mcp 和 Node @modelcontextprotocol/sdk。原厂脚本需本机匹配安装，严格模式设置 KV_REQUIRE_PRIVATE_STATION=1。共享窗口站的历史测试脚本不属于默认套件。
- 打包时设置 DOTNET_ROOT 指向 .NET 10 SDK 所在目录，执行 python scripts/package.py。生成自包含预览包到上一级 outputs。安装验证和客户端样例见使用说明。
- 执行 python checkpoint.py 版本号 创建版本源码 ZIP 和 SHA-256。执行 python checkpoint.py 版本号 restore 解压至新同级目录，不覆盖现有文件。已生成的同名快照不可覆盖。运行时回退保留两套目录，客户端命令改回旧路径。快照含源码、文档和通用测试，不含专用样本或缓存。
- 0.7.0 基线已恢复校验。0.7.3-preview、0.8.2-preview 是开发中间快照，使用其当时实际程序集版本，不是独立发行包。最终版本以 0.9.3-preview 快照为准。交付前检查所有源码和安装包的校验摘要。

验收已结束。Windows 自包含包安装成功，复验 91 项测试和 3 组独立站任务。当前状态为 0.9.3 Preview，正式版阻塞项见 ISSUES.md。
