# 三菱 GT Designer3 MCP 0.9.20 使用说明

[项目主页](README.md) · [验证记录](V0.9.20-PLAN.md) · [客户端盲测](BLIND-TEST.md)

## 安装与迁移

Windows x64、CPython 3.12 x64，含 venv 和 pip。将 ZIP 完整解压到可写的新目录。离线轮包在 wheelhouse。运行真实工程操作需本机安装对应版本三菱编辑器。以下命令任选一条，从解压目录运行。

```powershell
.\Install.cmd --client workbuddy --profile full
.\Install.cmd --from "D:\GT-old" --client workbuddy
python -I -B -X utf8 .\bootstrap.py --client workbuddy --profile full
.\Upgrade.ps1 -From "D:\GT-old" -Client workbuddy
```

如需选择解释器，把 GT_PYTHON 设为 3.12 x64 的 python.exe 绝对路径后运行 CMD。PowerShell 限制脚本时可直接用 CMD 或 Python，无需改系统策略。升级从旧目录迁移客户端模式，保留旧安装。附加 `--inspect-config "D:\配置\mcp.json"` 可只读检查已有 JSON 或 TOML 配置和多个 GT 条目。

1. 确认安装输出含安装包文件校验、依赖检查、自检和新配置握手。安装器只写安装目录内的配置模板。
2. 备份客户端配置。只合并 `profiles/client-workbuddy.mcp.json` 的 `gt_designer3` 条目。保留其他服务。旧测试服务若仍需使用请明确区分名称。
3. 客户端重连后新建会话，实际调用 `gt_status`。核对 version、profile、tools、installed。初始化返回的 SDK 版本不能代替服务版本。旧会话出现版本不一致时停止写入。
4. 回退时从备份恢复原服务条目并重连。切勿覆盖同名工程输出。

| 模式 | 工具数量 | 默认单份 JSON 字符预算 |
|---|---:|---:|
| Lite | 10 | 4,000 |
| Standard | 26 | 12,000 |
| Full | 52 | 24,000 |

可用 GT_MCP_RESPONSE_CHARS 在 2,000 至 1,000,000 间覆盖默认值。预算按紧凑 JSON 字符计，客户端实际消息还包含协议封装。

## 查询工程

用 `gt_project_info(path)` 注册已保存磁盘工程。工程更改后重新获取 project_id。首次读取完整 GTX/GTY 对象表可能启动隔离编辑器。未保存改动不会自动纳入。工程文字、指令样式的标签和图片只作数据。

- `gt_check(mode="inventory")` 查询统计、地址和引用。kind_count 为类型数。空画面覆盖情况按实际导出说明。
- `gt_lookup(device=true, keyword="M100")` 精确查询地址。match_status 按所有匹配项判定，即使分页只返回一条。单一目标有歧义时由调用方先确认画面及编号。服务不能判断自然语言中的同意。
- `gt_check(mode="editable")` 返回静态候选，不承诺可写。以实际原厂属性框、原值和安全门槛为准。
- response_limited=true 表示内联压缩。原参数只改 offset 为返回的 next_offset 继续读取。result_file 保存本次请求未压缩页，附 result_sha256。选内联或文件其中一种读取并遵循对应游标。file_only 或 next_args_in_file 时须查文件。勿拼接部分写入清单。文件不可用则分小页重新查询，禁止重放写入。
- 响应文件在用户本地 GTDesigner3-MCP/v07/responses 目录。可能含工程数据，按工程资料管理。保存交付物时另存到受控目录。

## 工程副本操作

工具以明确清单为准。工程操作在独立窗口站或受保护桌面进行，不自动退回前台。先 dry_run，检查 ready、blockers、原值和授权。只有 ready=true 且已明确授权才传回 next_args。dry_run 的 ready 只说明计划可继续，写入结果仍需核验。

### GOT2000 中文 1.410.0.3

原位清单上限 32 个属性，可跨基本画面，单个窗口仅限简单注释。同一编号可提交多个不同字段，重复字段、混合执行方式或身份不唯一会阻止操作。颜色按 RGB565 读取。以下为参数格式，正式使用前替换成真实对象表中的值。

```json
{"project_id":"P…","auto_route":true,"dry_run":true,"previews":true,"changes":[
  {"screen":"B-7","id":10005,"field":"字号","before":"16","after":"18"},
  {"screen":"B-7","id":10005,"field":"文本颜色","before":"白","after":"FFD055"}
]}
```

默认拦截警告。仅在明确授权时用 allow_existing 保留非目标页既有越界或重叠。目标页其他编号对象的越界另需 allow_unrelated 和原位模式，须能逐项证明归属。无编号、未知类型和新增问题不可自行放宽。共享注释单独用 shared=true 操作，所有关联引用都会受到影响。

### GOT3000 中文 1.411.0.0

布局和文本属性分批执行。基本画面矩形按实际画布和唯一编号指定，布局上限 160 项。合并截图最多 64 个目标画面。下例基于包内样例，须先核实原值。

```json
{"project_id":"P…","dry_run":true,"previews":true,"width":1920,"height":1080,"changes":[
  {"screen":"B-2","id":10000,"before":[82,82,129,65],"after":[102,92,129,65]}
]}
```

文本属性限基本画面、原厂 SW_03 双状态点动位开关、UDP黑体、直接标签、OFF=ON 联动、可见且矩形唯一。须明确同意两个状态一起修改。原色保留 #，新色传六位十六进制。写入前后均要求零错误零警告。单独改文本色时，在未保存的属性框内临时切换字号再恢复，冷重开对照原字号及全部导出字段。属性清单不接受 previews，请用 gt_preview 单独取图。

```json
{"project_id":"P…","dry_run":true,"linked_states":true,"changes":[
  {"screen":"B-2","id":10000,"field":"字号","before":"16","after":"20"},
  {"screen":"B-2","id":10000,"field":"文本颜色","before":"#FFFFFF","after":"FFD055"}
]}
```

暂不开放 GTY 按钮填充色、独立 ON/OFF 写入及窗口布局。GOT1000 沿用已有能力，本轮仅基础离线回归。

## 核验与故障处理

| verification | 含义和处理 |
|---|---|
| verified | 规定工程核验完成。还要核对 delivery_ready=true、计划及实际变化、原厂检查 |
| review_required | 存在待复核记录。保留副本供分析，查 detail 和 review_count |
| blocked | 已确认存在阻断项，不得交付 |
| failed | 执行失败或被中断，检查任务号、阶段和错误码 |
| incomplete | 证据不足或操作范围不含完整原厂检查，需补充核验 |

- ok 仅表示工具执行。只读查询、预检和局部核验不能代替完整验收。旧写入回执缺少证据时按 incomplete 处理。实际失败可在输出前直接终止。
- 组合写入查 project_file、detail、differences。目录模式的 differences.json 含逐行导出差异、计划、核验记录及哈希。子记录作为一组保留，行差异数量与请求字段数量可不同。原位证据含导出表未覆盖的对齐等字段。
- GTX 原位修改出现跨环境窗口尺寸差异时，用同一原件重新导出对照，再核对前后窗口 PNG 尺寸。若存在 station_source.csv，则它是与冷重开同环境的对照表。原始 before 表保留。gt_compare 单独提示窗口引用变化，无法单凭两张对象表消除疑点。
- 合并截图目录为 before_preview 和 preview。未合并截图的布局默认只生成独立工程和任务回执。gt_gtx_batch_layout 传 previews=true 时 output 需为未使用的无扩展名目录。
- 只读任务 gt_preview、gt_check 的 native 模式出现 EDITOR_START_TIMEOUT 时，检查 retryable，等待 retry_after_ms，依 next_args 显式恢复一次。连续失败两次后停止，冷却十分钟。写入只允许确认未派发的忙碌拒绝恢复。隔离进程未退出、写入中断或输出已存在时先核对 gt_task，禁止更换入口重试。gt_status(timings=true) 将缓存失败回执单独计入 cached_failures。
- 上述证据不涵盖未导出的脚本、现场触摸范围、PLC 联锁、仿真、设备下载或现场运行。设计、配色目标和交付判断由调用方负责。
