# KEYENCE KV STUDIO MCP · ST 工程生成、批量重建与转换验证
**ST project generation and validation for KV STUDIO Ver.12G**

> **V1.0.0 Preview 已冻结**　2026-12-27 起暂停开发。仅在用户明确要求后恢复。见[冻结记录](FREEZE.md)。

在已保存的 KV-X520 模板上创建新工程副本，批量导入 ST、FB、结构体与变量。新进程执行原厂转换和助记符回读。修改已生成工程时从原模板与完整新版 ST 重建，保留旧版。任意客户 KPR 的原位无损修改、梯形图回写和现场运行尚未验收。

[生成指南](使用说明.md) · [变更记录](CHANGELOG.md) · [验收与限制](ISSUES.md)

```powershell
# 在解压后的安装包目录中预览，再按明确清单创建新副本
python -X utf8 generate.py "D:/KV/Template.kpr" tests/batch_demo.st
python -X utf8 generate.py "D:/KV/Template.kpr" tests/batch_demo.st --apply
```

![Version](https://img.shields.io/badge/version-1.0.0_Preview-orange)
![Platform](https://img.shields.io/badge/platform-Windows_x64-blue)
![Runtime](https://img.shields.io/badge/.NET-10-512BD4)

[源码快速上手](#quick-start) · [中文使用说明](使用说明.md) · [支持矩阵](SUPPORT_MATRIX.md) · [验收记录](VERIFICATION.md) · [未解决项](ISSUES.md) · [上游许可](LICENSE.upstream)

| 范围 | 当前能力 | 限制 |
|---|---|---|
| 离线文件 | 分析 ST、IEC XML 和 MNM，预览并生成新文件 | 不回写 KPR |
| 原厂工程 | 在独立窗口站读取工程树、转换、导出助记符、交叉核对 | 转换核对原厂弹窗与文本，默认禁用截图、全变量导出和旧版覆盖式编辑 |
| 设备 | 不提供 PLC 通信工具 | 未做现场验证 |

<a id="quick-start"></a>
## 源码快速上手 / Quick Start

1. 安装 Windows x64 版 .NET 10 SDK 和 Python 3，在本目录打开 PowerShell。
2. 构建并运行离线测试。公开源码不含本地工程和验收归档。缺少本地样本的测试会跳过。完整验收记录见 VERIFICATION.md。

```powershell
$env:DOTNET_ROOT = Split-Path (Get-Command dotnet.exe).Source
dotnet build src -c Release
python -X utf8 -m unittest discover -s tests
# 可选，生成自包含安装包到上级目录的 outputs 文件夹
python scripts/package.py
```

3. 用下方配置接入客户端，或将这段提示交给有本地文件权限的 AI 助手。

> 请核对本机 KeyenceKv.exe 的路径，保留现有配置，生成启用独立窗口站的 stdio 配置片段。先检查工具列表是否有 24 项，只读取 tests/demo_cylinder.st 验证离线功能，不启动原厂软件。

通过 stdio 提供 24 个工具。已有导出文件时可直接离线分析，无需启动编辑器。指定已保存的工程入口后，服务核对指纹并在副本上启动原厂软件，读取工程树。无注释助记符导出需要显式选择。无 PLC 操作，不连接已有窗口，不自动切换到用户前台。

## V1.0.0 Preview 当前入口

生成工具使用 kv_project_preview 和 kv_project_generate。只读工具 kv_variable_table，支持原厂 16 列 TXT、TSV 和含变量表的 tree.json。可分页筛选全局与局部变量，逐列比较两份表。对 audit 归档可传 projectPath 核对磁盘工程受跟踪文件。独立站仍不能实时导出变量。详见[中文使用说明](使用说明.md)。

新 validate 归档要连同 conversion/report.json 和 conversion/output.txt 一起保留。kv_archive_compare 返回 oldEvidence 和 newEvidence。consistent_private_text 表示文本与记录一致，旧版 consistent_private_dialog 仅核对弹窗记录，转换是否成功另看 oldBuild 和 newBuild。安装包中的 guest_probe.py 默认只做环境检查。专用虚拟机交互功能尚未验收。

[中文安装和操作说明](使用说明.md) · [验收记录](VERIFICATION.md) · [支持矩阵](SUPPORT_MATRIX.md) · [未解决项](ISSUES.md) · [开发路线](ROADMAP.md)

本版默认独立窗口站。支持 tree、all、build、validate。validate 在两份隔离副本上分别转换、导出并核对树。独立站用 kv_build_diagnostics 分页读取原厂错误、警告及可用位置。audit、screenshot 和 kv_change_start 依赖共享站，在默认设置下禁止。历史示例与当前策略不同处以本节为准。

独立 ST、IEC XML 和 MNM 使用 kv_file_preview、kv_file_apply，修改输出到新目录。kv_program_analyze 增加 networks 和 schedule。两次完整导出用 kv_archive_compare。原厂指令手册加 funLayout=result_first 可按明确顺序分析 11 类函数。详见中文说明。

## V0.7.0 已有对象的历史验证与限制

本节为共享站历史功能，当前默认应用请求会被拒绝。只在独立测试环境使用共享站。

仅在 KV-X520、KV STUDIO Ver.12G 简体中文 12.42.0.0 和本机窗口布局验证。默认保持新增模式。提供 `baselinePath` 时才启用整对象替换。始终在新副本上操作，不能连接当前编辑器。运行前请先保存工程，保留原工程和原始 ST。

### 1. 准备两份完整 ST

`baselinePath` 是期望的旧版本，`inputPath` 是拟导入的新版本。示例见 [旧版](tests/update_before.st) 和 [新版](tests/update_after.st)。示例仅用于专门建立的测试副本。每次选择以下一种范围。

| 对象 | 可改内容 | 限制 |
|---|---|---|
| 1 至 8 个纯 ST PROGRAM 或 FUNCTION_BLOCK | 正文、已有普通局部变量的基本类型 | 提交完整模块和普通 VAR 声明。拒绝显式形参、临时变量、混合梯形图、模块标题注释与带注释变量。每个正文上限 32768 字符 |
| 1 至 8 个 VAR_GLOBAL | 已有基本全局变量的类型 | 每个全局变量都应有类型变化，要求无固定地址、无初值、非保持、非常量、非公开、无注释 |

前后清单必须同名、同作用域、同种类、同声明顺序。不混合新增、删除或重命名，不支持下划线开头的系统名。声明和正文只做受限解析。原厂无注释助记符及 16 列变量表不会完整呈现原对象的注释、接口、任务设置和隐藏属性。**整对象导入可能丢失未导出信息**。有此类内容或无法确认完整接口时，请保留原件并暂停替换。结果不代表原厂所有属性或运行效果等价。

### 2. 预览并确认

调用 `kv_change_preview`，路径替换为本机绝对路径。

```json
{
  "path": "C:/KV/Test/Test.kpr",
  "baselinePath": "C:/KV/tests/update_before.st",
  "inputPath": "C:/KV/tests/update_after.st"
}
```

预览的 mode 应为 compare_replace。检查 diff.modules 的完整前后正文和 diff.variables 的前后类型。此时 baselineVerified 为 false，表示还没有对照原厂导出。使用相同参数加上返回的 planFingerprint 调用 `kv_change_start`。任一 ST、工程指纹或服务构建变化均需重新预览。只接受严格隔离时不要执行编辑，服务在 private 模式下拒绝启动。

### 3. 核对结果

1. 用 kv_native_result 轮询 jobId。服务先在副本导出全量变量表和助记符，核对旧正文、变量条件和局部清单，旧值不符时在导入前停止。
2. 服务校验生成的 IEC XML、锁定内容并检查摘要。仅对任务进程内的同名确认表格发送定向按键消息，核对类别、行数、覆盖及排除勾选状态。窗口布局或提示不符即停止。不切换前台，不移动鼠标，不使用剪贴板传递代码。原厂程序仍有共享剪贴板风险。
3. 转换、保存、全新进程重开、再次转换和导出。逐项核对工程树、未修改模块哈希、目标正文和全表变量记录。检查 completed、sourceUnchanged、nativeBuild、change.baselineVerified、change.treeUnchanged、change.coldReopen、change.diff 以及两次原厂警告。只在成功后返回 projectCopy。
4. 在 tree.json 所在目录查看 edit/duplicates/editor.png 和 edit/selected/editor.png，分别记录选择前和确认前的对话框。失败时参考 failureEvidencePath。发布前请人工复查副本的隐含属性、程序顺序、警告和实际应用逻辑。

## V0.6.3 使用本机原厂指令手册

在 `kv_program_analyze`、`kv_call_graph` 或 `kv_cross_reference` 中传入 `manualCpu` 即可启用。省略时保持原分析方式。示例查询 KV-X520 导出归档中的 FB 调用位置，请将路径替换为实际的 tree.json，保留同目录的配套导出。

```json
{
  "path": "C:/KV/Export/tree.json",
  "manualCpu": "KV-X520",
  "view": "interfaces",
  "limit": 100
}
```

- 查看完整形参时使用 `view=signatures`，可加 `module=MC_Jog`。source 为 kv12_manual。file 和 manualAnchor 定位到原厂章节和锚点。orderBasis 为 manual_st，声明序号从 0 开始。visiblePosition 从 1 开始，两个梯形图隐式端口为空。
- 查询 SDO 读操作的目标变量时，调用 kv_cross_reference，保留 path、manualCpu，传入 `"fbType":"EC_CoE_SDORead","parameter":"Dst"`。助记符引用依据为 manual_ld。手册未指定具体类型时返回 null，IN-OUT 映射为 read_write。
- 支持 MC_Jog、MC_Power、MC_OperationEnable、EC_CoE_SDOWrite、EC_CoE_SDORead、StorageDeleteFile、StoragePrint、StorageReadLine 和 TON。仅这 9 类自动匹配。对应类型不能同时在 systemFbPaths、工程声明或 fbPins 中重复提供。上一版的 iec_timers.st 含 TON，请勿同时传入。
- 要求安装匹配的 KV STUDIO 12 简体中文手册，目录为 `%PUBLIC%/Documents/KEYENCE/KVS12/ManualHelp/2052/htmlhelp`。程序读取 4 个固定 HTML 章节，校验内容摘要和 ST 原型，按已核对的 LD 端口表映射。缺失或版本变化时拒绝自动映射。手册未随包分发。
- manualCpu 仅接受 KV-X520、KV-X310。归档、原厂任务和 KPR 有机型依据时检查一致性，机型缺失或冲突时拒绝。独立 ST、IEC XML 和助记符沿用调用方指定机型。observedCpu 表示读到的工程机型，单独文件通常为空。KPR 本身仍不提供程序正文。手册匹配无法证明固件、轴配置或运行行为相容。

## V0.6.2 核对 FB 接口

给 `kv_program_analyze` 传入以下参数，路径替换为解压后的实际位置。

```json
{
  "path": "C:/KV/tests/demo_cylinder.st",
  "view": "signatures",
  "module": "TON",
  "systemFbPaths": ["C:/KV/tests/iec_timers.st"]
}
```

- `signatures` 每个形参一行。module 精确筛选 FB 类型，query 匹配类型名或形参名。source 为 project、system_supplied 或 unresolved。无声明时 portCount 为空，已声明但无形参时为 0。calls 统计已识别的调用点。
- pin 包含名称、方向、访问方式、类型、来源和声明序号。ST 按解析到的形参声明顺序从 0 编号，XML 保留 orderWithinParamSet，包括显式 EN、ENO。复杂 XML 类型保留类型片段。未启用 manualCpu 时，visiblePosition 只来自显式 fbPins，从 1 开始。助记符接口汇总中的 boundCalls 表示按所给顺序匹配成功的调用数。
- 三个静态分析工具均接受 systemFbPaths，最多 64 个 ST 或 IEC XML 文件，合计 32 MiB。仅读取 FB 形参，忽略正文、局部和全局变量。重复来源、冲突序号会拒绝分析。补充文件和映射参与指纹计算。示例 iec_timers.st 提供 TON、TOF、TP 的 IEC 参考声明，仅供静态测试，使用前需按目标 CPU、库和版本核实。
- 对同一组 path 和 systemFbPaths，调用 `kv_cross_reference` 时去掉 view、module，传 `"fbType":"TON","parameter":"PT"`，可查到两处 PT 直接引用。formal 提供对应形参，dataType 描述实参。kv_call_graph 的 signatureSource 和 signatureFile 单独说明接口来源，resolution 仍表示是否提供模块。
- ST 命名实参重复、方向冲突、已声明 FB 的未知形参，以及未核实的单变量位置实参保留 unknown。按名称直接对应的类型文本差异列入 diagnostics，类型兼容性由原厂转换确认。常量、复合表达式和嵌套调用可能没有直接形参引用。系统接口不会从变量名或参数数量自动推断。

## V0.6.1 诊断与隔离

- 当前默认独立窗口站。kv_status.privateStationOnly 表示服务端是否锁定此策略。tree、all、build、validate 已在独立窗口站验证，validate 始终在独立站运行。
- 仅服务端环境 KV_REQUIRE_PRIVATE_STATION=0 且请求显式 isolation=standard 时允许使用历史共享窗口站功能。共享站有剪贴板清空风险，不能用于要求不干扰用户的场景。
- 先查 state 和 sourceUnchanged，再核对 nativeBuild、dialogText 及 diagnostics。单独转换任务 completed 时仍可能有 nativeBuild=failed。若原生文本解析与弹窗冲突，按 conflict 处理。成功、失败、导入后及冷重开的转换均尝试采集输出。没有输出不能推断为零警告。
- 自绘输出树使用本机 OCR。summaryCandidate、candidates 为候选，不能作为自动放行依据。候选提供 page 和 pageRow，以截图自上向下从 1 数。仅在可见的模块名前缀与本次工程树的候选字形唯一匹配时给出 module，否则留空。字形校验仅对已测的 20 像素行高布局启用。原始识别文本保留在 raw。可能有错字、空行或截断。
- 对 build 或变更任务，已创建任务目录后若 state=failed，查看 failureEvidencePath 指向的 failure.json。目录为 %LOCALAPPDATA%/KeyenceKvMcp/Failures/任务号。若有已完成的转换采集，另保留最近一次 build.json、可用截图及 SHA-256。lastBuildStage 表示证据所在阶段。失败发生在下一阶段时，上一次转换成功不代表任务成功。未到达转换阶段可能只有失败清单。取消与超时清理临时工程，不保留这类清单。证据可能含工程数据，需按项目保密要求保管。
- 变更成功时 tree.json 的 importBuild 保存导入阶段的状态和诊断，图片在 edit 子目录。顶层 diagnostics 对应冷重开阶段。

## V0.6 快速使用

工程原件只读。所有原厂操作使用本地副本，禁止连接 PLC。仅验证简体中文 12.42.0.0 的部分 KV-X 工程，不能据此推断其他版本和机型。

### 工程核对与转换

先用 kv_project_info 获取 source.fingerprint。调用 kv_native_start 并传入 path、fingerprint、artifacts。建议 audit 和 build 设置 timeoutSeconds 为 90。使用 kv_native_result 查询 jobId，直至 state 结束。任务结束与转换通过分别判断。

- audit 将工程树、助记符和原厂“全部变量”16 列 TXT 放在同一任务目录。分析时传 jobId 或该目录的 tree.json，服务会复核摘要并加载变量。单独的全局和局部记录包含展开的数组元素、结构成员和系统变量。通用程序分析只提取第一列注释，kv_variable_table 返回全部八列注释，不推算运行时下标。原厂 TXT 不保证列出 FB 形参方向。
- build 在全新副本执行原厂转换。仅在 state=completed、sourceUnchanged=true 且 nativeBuild=passed 时认定通过。failed 表示未通过。未识别对话框、失去副本身份或超时一律不能视为成功。默认使用原厂文本。仅以下历史共享站模式检查 diagnostics 及截图，输出树为自绘控件时尝试用本地 Windows 中文 OCR 读取最多 12 张分页截图。ocr_unverified 可能缺行、重行或错字。警告数量、模块、行号和消息以原厂界面为准。Windows OCR 失败不改变原厂弹窗的结论。
- 所有结果仅覆盖列出的工程文件，不包含未保存编辑、用户文档及存储卡内容。任务资料留在本机，可能包含敏感工程信息。

### 新增对象到副本

1. 调用 kv_change_preview，path 为 KPR，inputPath 为独立 ST 文件。核对 additions 和 planFingerprint。预览尚未启动 IDE，目标不存在的条件在执行阶段检查。
2. 使用相同 path、inputPath 和 planFingerprint 调用 kv_change_start。源文件或服务版本变化时重新预览。仅支持新增 PROGRAM、FUNCTION_BLOCK 及无初值、非保持、未分配设备的基本变量。一次最多 256 个对象。此新增模式不覆盖同名对象，不删除、编辑现有梯形图或写入指定地址。
3. 用 kv_native_result 跟踪 jobId。240 秒总时限内先导出基准，再生成 IEC XML、校验 XSD、原厂导入、转换和保存，结束进程后重新启动副本，再次转换和导出。可用 kv_native_cancel 取消。任务异常后用原始文件重新预览，不能直接复用残留的中间工程。
4. 仅使用 completed 且 sourceUnchanged 为真、nativeBuild 为 passed、change.coldReopen 为真时返回的 projectCopy。保留工程同目录文件。服务核对旧模块助记符哈希、原厂变量表、目标 ST 正文及基本变量，列出新增的系统记录。不能核实的 FB 形参、意外变化及未知弹窗会阻止发布。该差异不覆盖原厂所有二进制状态、图形布局和运行语义。

示例 ST 仅使用内部布尔变量。先确认目标名称尚未占用。

```iecst
PROGRAM ExampleCheck
VAR
    ExampleFlag : BOOL;
END_VAR
ExampleFlag := TRUE;
END_PROGRAM
```

### 批量离线分析

kv_batch_start 接受 paths 数组，最多 64 份不同输入，逐项独立处理。kv_batch_result 返回 batchId 对应的进度、耗时、错误和摘要。completed_with_errors 表示有失败项。kv_batch_cancel 在当前文件结束后停止。每个服务进程最多一个活动批次，保留 8 个批次。KPR 仅做磁盘核对，完整程序分析传 audit 的 tree.json。仅缓存最近一份通过校验的 TXT 或 TSV 解析结果，逐次重新哈希，版本或路径变化时重建。tableCacheHits 表示实际复用次数。原厂转换结果不缓存。

## 运行

源码构建后，将以下示例路径换成实际的 Release 输出路径。自包含包用户请参考[安装说明](使用说明.md)。

```toml
[mcp_servers.keyence_kvstudio]
command = 'D:\Tools\keyence-kvstudio-mcp\src\bin\Release\net10.0-windows\KeyenceKv.exe'
args = []
env = { KV_REQUIRE_PRIVATE_STATION = "1" }
```

源码目录内构建与测试可用以下 PowerShell 命令。Python 用例默认读取 Release 输出，KV_SAMPLE 可指定本地测试工程。设置该变量后 client_smoke.py 会实际启动原厂副本。缺少外部样例时对应测试会跳过。客户端测试需另有 Python mcp 包，解析器测试使用能加载 .NET 10 的 PowerShell。

```powershell
$env:DOTNET_ROOT = "$HOME/Tools/dotnet10"
$env:KV_DOTNET = "$env:DOTNET_ROOT/dotnet.exe"
& $env:KV_DOTNET build src -c Release
python -X utf8 -m unittest discover -s tests -p "test_*.py"
./tests/test_parser.ps1
./tests/test_diagnostics.ps1
python -X utf8 tests/client_smoke.py
```

## 离线程序分析

三个分析工具共用一种输入方式，每次只选一项。

- path 指定一个本地绝对路径。支持带 BOM 的 UTF-16LE .mnm、ST、IEC XML、九列变量表、KPR 或 all 导出的 tree.json。KPR 只提供候选标签，不能直接提取程序正文。
- paths 显式列出 1 至 64 个源文件，例如 .mnm 配合 TSV。清单仅支持单独使用 path。模块或同一作用域声明重名时停止。调用方负责核对文件版本及相互关系。
- jobId 指向本会话已完成的 all 导出。跨会话可直接提供 tree.json，保留同级 mnemonic 文件夹。服务复核树层级、名称、模块类型、节点、文件摘要及缺项，仅分析唯一对应的文件。该检查无法认证清单来源，也不自动核对当前工程。

调用 kv_program_analyze 时可先用默认 summary 查看模块，再按 module 选择目标。以下示例分别用于 kv_program_analyze、kv_cross_reference、kv_call_graph。

```json
{"path":"D:/Export/tree.json","view":"logic","module":"Main","limit":20}
{"paths":["D:/Export/Main.mnm","D:/Export/vars.tsv"],"symbol":"MR100","access":"write"}
{"path":"D:/Export/tree.json","query":"Motor"}
```

### 补充声明与 FB 参数

三个分析工具都允许额外传入 declarationPaths（1 至 64 个本地 ST、IEC XML、TSV 或 TXT，合计最多 64 MiB）。仅合并声明，不重复分析其中的程序正文。适用于 tree.json、jobId 或独立源文件。补充文件和参数顺序参与分析指纹。调用方应核对导出批次、CPU 及库版本。

1. 用 view=variables 查看变量及其 scope 和 origin。IEC XML 的 GlobalVars 可用 globalScope 指定完整配置或资源作用域，例如 Plant/CPU1。未选择时不把带配置的变量自动提升为全局。局部声明优先。
2. 用 view=devices 查看地址、声明列表、歧义及各类引用数。支持按名或地址反查。直接地址只在声明唯一且作用域适用时关联名称。助记符内常见字母前缀加数字的设备形式和 ST 中的 % 地址可直接列出。未检查设备号范围、存储重叠或 CPU 支持情况。
3. 用 view=interfaces 按助记符 FB 类型、可见参数总数及位置汇总示例和占位次数。核对原厂接口后，用 fbPins 指定每种 FB 按实际助记符顺序可见的形参名，顺序不含隐式端口。服务检查声明、方向和数量，不能检测同数量的错序。未取得顺序或数量不符时保留 unknown。
4. kv_call_graph 的 pins 与 arguments 按位置对应。kv_cross_reference 返回声明名、数据类型、来源文件、形参名及 evidence。ST 命名实参与声明方向冲突时标为 unknown。ADD、SUB、GetAryCount、LEN、CONCAT 部分格式给出 suggestedAccess，inferredAccess 是 unknownAccess 的子集，不计为已确认方向。

以下示例假设导出的 FB_CylDemo 只有两个可见实参，接口声明取自随包示例。实际使用前需核对可见端口。

```json
{
  "path": "D:/Export/tree.json",
  "declarationPaths": ["D:/Tools/tests/demo_cylinder.xml", "D:/Export/vars.tsv"],
  "fbPins": {"FB_CylDemo": ["i_bHomeSensor", "o_bAtHome"]},
  "view": "interfaces"
}
```

三个工具均支持 module 精确过滤、query 子串、offset 和 limit。后续页用同一输入顺序及返回的 fingerprint 和 nextOffset。单次分析的独立源文件合计最多 32 MiB，最多 4096 个模块、25 万处引用。模块及变量统计覆盖全部输入，total 对应过滤后的记录。助记符与内嵌 ST 使用原文件行号，独立 ST 和 XML 按模块正文从 1 开始。

logic 组合常用触点、ANL/ORL、MPS/MRD/MPP、输出及调用条件。BOX_ST 和 AREA_ST 读取连续分号行。未知指令中断条件推导。调用条件保留符号表达式。请结合 diagnostics 和原文核对，不能据此推断完整梯形图、扫描时序或实际设备动作。

引用方向依据指令、赋值、命名参数及可用声明判定。无法核实的助记符参数标为 unknown。unresolvedSymbols 另计没有对应声明的引用。变量地址仅按显式声明匹配，不计算结构成员及数组元素偏移。调用点的 provided 表示输入中有同名模块。external_or_unresolved 包括系统函数和缺失定义。静态识别可能遗漏复杂表达式、隐式读写及厂商扩展。

测试可设置 KV_ARCHIVE 指向本机 all 导出的 tree.json。仅做离线测试时请让 client_smoke.py 的 KV_SAMPLE 保持为空。

## 隔离读取

本机验证范围为默认路径下的简体中文 KV STUDIO Ver.12G 12.42.0.0 、KV-X520 样本和 KV-X310 CamRead。原厂任务在同一会话内串行执行，最多保留 16 条查询记录。

| artifacts | 运行环境 | 请求产物 |
|---|---|---|
| tree，默认 | 独立窗口站、独立剪贴板 | tree.json |
| screenshot | 仅共享站，默认禁止 | 工程树和编辑器截图 |
| audit | 仅共享站，默认禁止 | all 及 16 列变量表 |
| build | 默认独立窗口站 | 原厂弹窗与 output.txt，默认无截图 |
| validate | 两个独立窗口站 | 比对树、助记符、转换结果与 conversion/output.txt |
| all | 默认独立窗口站 | 工程树和原厂无注释 .mnm 文件 |

**剪贴板边界**　新版本默认独立窗口站，不自动退回共享站。独立站只向已核验的任务进程文件菜单定向发送子菜单助记字符，不模拟全局键盘。共享模式同名替换使用定向表格消息。独立站不支持原厂截图和全部变量弹窗。

1. 调用 kv_project_info 获取 source.fingerprint，检查 CPU、missing 和 files。
2. 调用 kv_native_start，提供相同 path、fingerprint 和所需 artifacts。timeoutSeconds 默认 45，audit 和 build 默认 90，可选 1 至 90，清理及源文件复核另计。
3. 用返回的 jobId 调用 kv_native_result，每秒查询一次。查看 phase 和 state。可通过 kv_native_cancel 请求停止并查询终态。
4. 只有 completed 且 sourceUnchanged 为真时使用产物。取消、超时、失败分别返回 cancelled、timed_out、failed。树可按 query 和 offset、limit 分页。截图必须另查 screenshot 是否为 captured。未通过像素检查的空图不会发布。
5. all 模式检查 mnemonicExport、mapping、mnemonicFiles 和 unmatchedTreeNodes。confirmed 说明原厂报告导出完成，matched 说明已识别的候选节点和导出文件均建立唯一对应。partial 表示存在缺项或歧义。返回最多 200 个文件摘要，完整清单在 tree.json 的 inventory 中。单文件最大 16 MiB，最多 4096 份。
6. 对 match 为 matched 的条目，使用 kv_mnemonic_read 传入 jobId 和整数 nodeId。按行返回原始文本，包含文件头。offset 从 0 起，limit 默认 50、最大 200。文件哈希变化会拒绝读取。bodyLines 为前三行之后去除空行和分号开头行的行数，不是网络数。只有文件头的模块不会被补写正文。

成功任务的 treeExportPath、screenshotPath 和 mnemonicDirectory 指向本机 %LOCALAPPDATA%\KeyenceKvMcp\Runs\任务号 下的产物。副本关闭后清理，导出结果保留在本地，含工程资料，请按项目保密要求管理。未确认输出目录、完成提示、文件头或源指纹时任务停止，不发布助记符。

**数据边界**　仅复制 files 中的配套文件，合计不超过 256 MiB。不复制用户文档、存储卡数据、IDE 偏好配置和备份。原厂身份按进程启动参数中的副本路径、任务 PID、标题工程名、CPU 和树控件核对。工程内名与入口文件名不一致时停止。原厂树节点包含分组、书签等，节点个数不能视为程序数量。未读取用户编辑器未保存内容，不还原图形网络，不连接现场设备。窗口站隔离不隔离同一 Windows 用户的注册表及原厂软件偏好。

## 工具

| 工具 | 参数 | 结果 |
|---|---|---|
| kv_file_preview | path、edits、可选 fingerprint | 独立 ST、XML、MNM 变更预览 |
| kv_file_apply | path、edits、planFingerprint | 生成副本并回读 |
| kv_archive_compare | path、inputPath、可选 offset、limit、fingerprint | 完整导出归档差异 |
| kv_change_preview | path、inputPath、可选 baselinePath | 新增或修改差异及预览指纹 |
| kv_change_start | path、inputPath、planFingerprint、可选 baselinePath 和 isolation | 返回 jobId，成功后提供已核对副本 |
| kv_batch_start | paths | 批量离线分析 |
| kv_batch_result | batchId | 批次进度与结果 |
| kv_batch_cancel | batchId | 请求停止批次 |
| kv_native_start | path、fingerprint、可选 artifacts、timeoutSeconds、isolation | 创建隔离读取任务 |
| kv_program_analyze | 分析输入、可选 view | summary、networks、schedule、instructions、logic、variables、devices、interfaces、signatures 或 diagnostics |
| kv_cross_reference | 分析输入、可选 symbol、access | 精确符号或地址，read、write、read_write、unknown |
| kv_call_graph | 分析输入 | 调用模块、行号、目标、实例及解析状态 |
| kv_project_preview | path、inputPath、可选 previousPath | 模板及 ST 预检、变更摘要、指纹 |
| kv_project_generate | 同预览、planFingerprint | 异步生成新工程，以 kv_native_result 查询 |
| kv_variable_table | path、可选 baselinePath 或 projectPath、module、query、offset、limit、fingerprint | 全部 16 列变量、归档与工程核对、字段差异 |
| kv_build_diagnostics | path、可选 offset、limit、fingerprint | 从独立站转换归档分页读取原厂错误和警告 |
| kv_native_result | jobId、可选 query、offset、limit | 进度、状态、原厂树、输出诊断、失败清单及导出路径 |
| kv_mnemonic_read | jobId、nodeId、可选 offset、limit | 按行读取已唯一匹配的原厂助记符 |
| kv_native_cancel | jobId | 请求停止本会话的任务 |
| kv_status | 无 | 版本、只读能力、12G 默认安装位置、Kvs 进程数量。自定义安装路径可能不显示 |
| kv_project_info | path | source、已检查文件清单及哈希、对象数、错误和警告 |
| kv_list_objects | path，可选 kind、query、offset、limit、fingerprint | 名称子串过滤，第一页从 0 开始，默认 50，每页最多 200。nextOffset 为空即结束 |
| kv_read_object | path 加 id 和 fingerprint，或 path 加 name，可用 scope、kind 限定 | 唯一对象及 detail。缓存记录没有正文。重名时用列表中的 id |
| kv_check_inputs | path | 单个 MNM、ST、IEC XML 或九列变量表的预检。检查 errors、warnings、checksPassed、xsd、nativeBuild |

推荐先调用 kv_project_info，再用同一份 source.fingerprint 翻页并读取对象。指纹绑定绝对路径和列出的文件内容，跨请求变化时重新列举。isError 说明调用是否失败，检查结论看 checksPassed。出现地址重复或未覆盖声明时需复核。离线预检的原厂转换状态始终为 not_run。

## 支持范围

- KPR 核对 PROJECT 文件头及已测布局，按固定文件名检查同目录的 All.prgx、All.kstx、UnitSet.ue2、同名标签和注释文件等。仅 files 列表内的文件参与指纹。缺少配套文件会提示。未递归检查存储卡或外部依赖。
- CPU 来自单元配置的型号文本，若工作区出现冲突或证据不足则留空。tree_hint 与 window_hint 分别来自 WsTreeEnv.xml 和 DocumentWindowInfo.xml，可能过期。从已识别的 .lbl 布局提取 label_hint 名称，仅供核对，未确认类型及地址。未直接解析原生梯形图和程序体。editorState 为 unknown。
- 单独 ST 支持 STRUCT、FUNCTION_BLOCK、FUNCTION、PROGRAM 和常见变量声明，返回正文、变量、类型及解析出的注释。局部与临时区合并显示。仅做有限语法检查。IEC XML 限随包 Ed.1 XSD，提取类型、程序、函数、FB、变量及 ST，不还原图形网络。
- TSV/TXT 接受上游默认九列布局，依次为变量名、数据类型、分配目标、值、保持、常数、OPC UA、文件导出、注释。返回变量基本字段，不转换 OPC UA 和文件导出标志。文本使用 UTF-8 或带 BOM 的 UTF-16。
- 仅接受本地绝对路径，不跟随文件或目录链接。TXT 上限 64 MiB，助记符上限 16 MiB，其他独立文件上限 8 MiB，工程配套文件单个上限 128 MiB，原厂变量表最多 250000 项，其他输入最多 50000 个索引项。读取期间使用共享只读方式，有写入冲突时结束调用。
- 工程内容只作数据。业务判断、变更目标和报告由调用方负责。不要将缓存名称、XSD 合格或离线预检通过解读为原厂编译或现场验证通过。

## 来源

ST 解析、IEC XML 生成、模型和诊断解析基于 [hanlele888/kvstudio-mcp 固定提交](https://github.com/hanlele888/kvstudio-mcp/tree/149b86d0e04b653c4fa99d650d00975e7d93265a) 修改，沿用仓库的 XSD 和示例，许可见 LICENSE.upstream。未包含原项目的界面驱动或写入路由。
