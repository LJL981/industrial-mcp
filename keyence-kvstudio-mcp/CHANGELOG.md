# V1.0.0 Preview · ST 工程交付

新增 kv_project_preview 和 kv_project_generate。新建与重建均使用隔离模板副本。新增 generate.py、batch_demo.st 和批量回归脚本。诊断增加原厂列号，保存未解析输出，补充保存菜单重新定位保护。旧版 kv_change_start 仍默认禁用。

# 0.9.5 Preview.3

加强转换输出菜单稳定性核对，菜单消失时至多重新定位一次。新增 kv_variable_table。kv_archive_compare 比较全部 16 列，补充 change、changedFields 和八列注释。默认严格模式下 kv_status.nativeVariableExport 正确返回 false。新增 offlineVariableColumns。专用测试机脚本增加 audit 表与源文件校验。

# 0.9.5 Preview

新增只读 kv_build_diagnostics，现有 21 项工具。build、validate 在独立窗口站导出原厂转换文本并核对弹窗及明细数量。新归档需要保留 output.txt。

# 0.9.4 Preview

增加双副本转换证据摘要、归档重检、专用虚拟机预检与 CamRead 验收脚本。20 个工具，原调用参数不变。转换证据新增字段及旧版兼容性见使用说明。

# 版本演进

本轮合并交付 0.9.3 Preview。下列阶段编号用于里程碑跟踪，不表示每一项都独立发版。

- 0.7.0 基线已封存，测试恢复到独立目录。
- 0.7.1–0.7.3 文件层显式变更、接口差异、保留非目标文本、数组及声明、IEC 实例调度核对。未开放原厂接口修改。
- 0.8.0–0.8.2 助记符网络、分支、混合 ST 和 LD、受限编辑及重读。实际 KPR 的助记符覆盖未通过。
- 0.9.0 双副本转换及完整导出校验，归档差异和失败证据。
- 0.9.1 默认独立窗口站，现支持 tree、build、all、validate。历史共享功能改为双重显式启用。
- 0.9.2 KV-X520、KV-X310 回归和系统函数手册参数扩展。
- 0.9.3 自包含包、安装校验、客户端配置样例、源码快照与恢复工具。

正式版条件见 ROADMAP.md 和 ISSUES.md。未发布到外部仓库。
