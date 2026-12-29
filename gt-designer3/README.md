# 三菱 GT Designer3 MCP 0.10.28 开发候选 | Mitsubishi GOT Engineering Tools

[操作说明](MANUAL-0.10.28.md) · [版本记录](V0.10.28-PLAN.md) · [下一阶段计划](V0.9.81-0.9.99-ROADMAP.md#after100) · [盲测指南](BLIND-TEST.md)

[![版本](https://img.shields.io/badge/version-0.10.28_dev-176B87)](V0.10.28-PLAN.md) ![Windows](https://img.shields.io/badge/Windows-x64-0078D4) ![Python](https://img.shields.io/badge/Python-3.12-3776AB)

本地 stdio 服务通过磁盘工程和隔离副本读取、修改并核验三菱 GOT 工程。以 GOT2000 和 GOT3000 为主，保留 GOT1000 查询。未保存的前台内容不在磁盘快照中。

The local stdio server inspects saved GOT projects and applies explicit changes to isolated copies. It returns native checks, screenshots and verifiable differences. The caller chooses the design and authorizes each change.

[快速开始](#快速开始) · [完整清单与独立复核](#完整清单与独立复核) · [安装和切换](#安装和切换) · [原位属性和布局](#v0940-原位属性和布局) · [职责范围](#本版职责和迁移)

[V0.9.30 稳定基线](https://github.com/LJL981/industrial-mcp/tree/gt-designer3-v0.9.30/gt-designer3) · [V0.10.28 使用说明](MANUAL-0.10.28.md) · [本机测试范围](V0.10.28-PLAN.md)


## 0.10.28 叠加窗口位置与对象表

**开发候选，稳定版仍为 V0.9.30。** 613 项离线回归通过。四页组合工程的原厂复测在绘制阶段取消，未完成冷开验收。独立新建窗口、任意字开关常数及完整输入事务仍有限制。请按 `gt_status` 和 `gt_build` 预检的实际返回值判断可执行范围。

原厂对象表不列出叠加位置，按页遍历却能选中它。构建先验证位置的画面、类型、通道和坐标，经过时在 `property_pass` 单列 `position_step`。未知或重复选择仍会停止。窗口位置不能证明运行反馈。

Version 0.10.28 checks the superimpose position separately before the grouped property walk. All 613 offline tests passed. The four-screen native retest was cancelled before cold verification. Version 0.9.30 remains the stable baseline.

## 0.10.27 按页核对字符和输入属性

GOT3000 建页预检返回 `engineering.cold_readback`。同一页有多个额外属性目标时，候选实现合并冷开遍历。每个对象的地址、字族、字符代码或写入结束设置仍独立核对。保存前与冷开全表检查保留。双页双字符串和字符串混排 REAL 输入已在 1.411 上完成冷开与原厂检查。带叠加位置的组合在 0.10.27 受阻。

Version 0.10.27 groups supplemental property checks by page and keeps individual comparisons. Two basic-screen samples passed native checks. The initial build with a superimpose position stopped during cold verification.

## 0.10.26 数值输入确认

依据 GOT3000 手册 10.5，`gt_build` 预检用 `comparison.input_confirmation` 和 `samples` 核对多控件的用户 ID、两路系统信号与复位次序。切窗期间无法关联的应答单列。工程配置、GOT 输入确认、PLC 应答和现场动作分别核实。

Version 0.10.26 checks numeric input IDs and reset sequences in caller-supplied samples. It cannot certify PLC acceptance or storage.

## 0.10.25 画面脚本批量核对

按手册 68.6、68.8、68.13，`gt_build` 预检可对照脚本目录、保存前和冷开的画面绑定，以及调用方提供的最新八字执行历史。原厂语法、实际显示和通信需独立验证。

Version 0.10.25 compares screen script files, page bindings and supplied history snapshots offline. It never executes script text.

## 0.10.24 连续复制前后整表核对

按手册 22.7 逐项推算多选复制目标，支持按源对象清单、复制前对象表和复制后对象表核对地址增量、状态、其他列及既有对象。`comparison.copy_trial` 限预检，无法从 CSV 读取的字段保留 `unknown`。没有新增原厂写入入口。

Version 0.10.24 checks multi-object copy projections and compares the two supplied CSV exports offline.

## 0.10.23 数据浏览器行定位

`gt_build` 对新建对象表按页核对控件 ID 和坐标。分别统计主记录、状态子记录、无 ID 的文本及定位冲突。原厂表头和辅助功能行的字段顺序须单独验证。

Version 0.10.23 identifies page-local rows and flags ambiguous control IDs before a batch operation.

## 0.10.22 叠加触控相交与样本字序

新增跨页控件交叠对照，区分窗口外框、显示对象和触控区域。`comparison.sample_orders` 可为仅显示格式的 REAL 控件逐项指定离线采样字序，保留工程声明。

Version 0.10.22 checks cross-page touch intersections and supports explicit sample-only word order for REAL displays.

## 0.10.21 连续复制核验与 Unicode 容量

`gt_build` 对同页重复项给出源对象、数量、间距和每个地址角色。传入对象表即可按页、坐标和类型核对每个成员。Unicode 显示将监视字数、终止符、半角位数和像素估算分别列出。仅供离线复核。

Version 0.10.21 checks declared sequences against object exports and distinguishes Unicode word storage from display capacity.

## 0.10.20 按页批量核对属性

新建 GTY 按页显示对象进度，字符和数值冷开回读单列阶段。改用原厂属性表的列名、原值和选择框共同识别新对象。原厂目录、可编辑字段与实测写入范围分别记录。`engineering.repeated_layouts` 按同页、同型、等距和各软元件角色的固定差值列出连续复制候选，仅供预检。

Version 0.10.20 tracks progress within a page and identifies which native field failed on reopen.

## 0.10.19 字开关固定常数

分别公布原厂已验常数和清单可声明的范围。校验完整动作文本、间接操作、地址、状态和常数。组合样例通过后才开放对应值。

Version 0.10.19 distinguishes supported constants from the declared numeric range and rejects residual indirect operations.

## 0.10.18 REAL 输入与结束通知

原厂对象表核对输入软元件和操作许可。针对对象表未列出的写入结束位和动作，逐个从属性表复读。输入使用的 PLC 应答、量程与联锁须另验。

Version 0.10.18 adds explicit write-complete notification and operation permission checks for REAL input.

## 0.10.17 Unicode 直接映射

给定明确的直接映射，核对低字节在前、关闭偏置、中文简体字形、显示位数、PLC 字区与保留空间。PLC 终止条件使用调用方样本单独检查。

Version 0.10.17 verifies native ordering and separates the displayed Unicode words from reserved storage.

## 0.10.16 叠加窗口配置核验

在 GT37**-WX 新工程中显式配置叠加窗口 1 和基本页位置。控制字、隐藏编号和位置在保存前及冷开后分别核对。实际窗口反馈、运行和 PLC 联锁需另验。

Version 0.10.16 checks the superimpose channel and the base-screen position before saving and after reopening.

## 0.10.15 数据容量与构建时间

新增 GTY 建页时的 Unicode 显示位数和地址范围核对。查看 `engineering.address_spans` 和 `engineering.dynamic`，分开核对显示容量与 PLC 预留区。单次构建的超时上限按页面和控件属性计算，保留用户取消与隔离保护。已在引用空白窗口的四页对照工程中核对两种固定切换目标，独立建窗和 PLC 叠加仍需分别验收。

Version 0.10.15 adds explicit Unicode display lengths and address spans. Fixed navigation to an imported blank window and PLC-controlled superimposition are verified separately.

## 0.10.14 直接编辑与复核

已在新建 GT37**-WX 工程核对点动开关、位指示灯、整数显示、整数输入和 Unicode 字符串显示。用 `engineering.page_creation.reference_controls.verified_kinds` 判断操作控件的可用类型。字开关的非零常数、独立建窗和完整业务联动仍在验证。数据框可能按字符单元取整，预检的 `width_hint` 只提供估算，保存前与冷开都按原始尺寸核对。

Version 0.10.14 verifies separate request, feedback, visibility and enable bits in new GTY projects. The data control tests cover address, font, geometry and the selected native properties. Controller behavior requires separate validation.

## 0.10.13 基本画面往返

**双页实建已通过，四页完整业务工程仍在开发中。** 在 GT Designer3 1.411.0.0 的 GT37**-WX、iQ-F 新建工程上，已核对两张基本画面的标题、双向切换、UDP明朝、保存前导出、关闭重开和原厂检查。使用 `page_creation.method=reference`，仅含基本页时由新向导创建空白页，无需提供模板。按目标类型检查 `reference_switch.verified_targets`，并核对每个目标的 `writer_available` 和整份清单的 `executable`。历史评审包不自动更新。

Version 0.10.13 verifies two-way navigation in a new two-screen GOT3000 project. Review the target type, page origin and per-item restrictions before dispatch.

## 0.10.12 历史范围

**V0.10.12 为离线评审候选，V0.9.30 仍为稳定基线。** 两次双页构建均在保存前中止，本轮没有通过原厂冷开的新 GTY。三个新写入分支保留执行限制。已有工程和客户端不会自动切换版本。

- `gt_build` 预检的 `engineering.page_creation_plan` 按画面列出拟用来源、尺寸和空页要求，按开关列出目标、固定动作与状态。首屏、从向导复制的基本页、显式引用窗口、独立新建窗口分别标识。
- `gt_status` 的 `build_capabilities["3000"].engineering.page_creation` 分列 `reference_switch.verified_targets`、`native.verified_sizes`、`reference_controls.verified_kinds`。空列表表示该分支还没有实测通过项。查看 `native_limits` 与 `executable` 后再判断。
- 对照原厂对象表时保留 X/Y 地址原文，依据 PLC 的进制识别合法的四位补零格式。该规则只用于比对，写入范围没有扩大。
- 详见[接口和预检样例](MANUAL-0.10.12.md)与[本轮实测范围](V0.10.12-PLAN.md)。

Version 0.10.12 adds per-page provenance, fixed switch targets and control diagnostics. Two native builds stopped before save. The review kit keeps the new writers disabled and supports offline comparison against existing exports and receipts.

## 0.10.9 历史范围

**V0.10.9 为离线评审候选。** GOT3000 GT37**-WX 的单页文本已用新建工程验证原厂属性表写入、UDP明朝精确回读、保存与冷开，数据检查 0 错误、0 警告。双页切换开关回填和独立建窗尺寸提交未通过，当前禁止下发对应写入。V0.9.30 仍为稳定基线。

- `gt_build(dry_run=true)` 的 `comparison.baseline` 接收完整原清单，按画面和对象序号对照字段，按地址用途和次数核对绑定。查看 `comparison_summary` 及 `engineering.comparison`。
- `overlays` 区分基本页上的控制、反馈、关闭与窗口映射，`comparison` 可提供保存前和冷开记录。与静态调用、全局重叠窗口控制字分别检查。
- `string_spec` 支持偏移、单项预留、索引基数和步长。`number_spec` 和 `samples` 支持分辨 REAL 的字序、量程、完成来源、取消和应答超时。只分析调用方提供的采样。
- 看 `blocker_counts`、`native_limit_counts`、`execution_conditions` 和 `executable`。出现 `reference_switch_pending_native`、`reference_control_pending_native` 或 `native_window_pending` 时保留原需求，禁止实写、重试或以别的控件替代。
- [前版预检与证据手册](MANUAL-0.10.3.md)仍适用于两阶段对象表与引用来源复核。

Version 0.10.9 provides offline plan comparison, window and data diagnostics, and event trace analysis. One new GTY text object passed the native save and reopen checks. Reference navigation and source-free window creation remain blocked.

本轮仅提供离线评审包。包内 `OFFLINE_ONLY` 标记禁止启动原厂任务。安装后先检查 `gt_status` 中的 `offline_only=true` 和 `native_session_ready=false`。纯离线可运行查询、样例解析、构建清单预检和隔离环境探针。首次读取 GTX/GTY 画面、写入、截图及原厂检查可能需要编辑器，在本包中受限。下文旧版本示例请按当前能力识别结果使用。

The offline review kit disables native Designer operations. It supports schema validation and offline tests. The build limits are not performance guarantees.

## V0.10.0 及更早版本的验证范围

在 `GT37**-WX`、iQ-F 上，`gt_build` 可显式传 `plan.page_creation={"method":"reference"}`。新向导工程使用自己的空白首页新增基本页。含窗口页时还要在 `page_creation.window_source` 提供可信的同型号空白 GTY 路径和 SHA-256。源文件须仅含无标题 B-1 和全屏 W-1。目标页号、标题、控件和切换目标均由调用方提供。禁止隐式使用其他工程。详见[建页与复核](MANUAL-0.10.0.md)。

开发服务已验证 B-1、B-10、W-101、W-102 的四页导航样例，核对了全部 8 个固定切换、20 条 UDP明朝字体状态和两个 1280×800 窗口。建页后和冷开后分别读取画面表。原厂检查为零错误、零警告。无外部来源直接新建 W 页、窗口运行时反馈及完整业务流程仍待验证。

`gt_build` 支持可选的 `plan.empty_template`。调用方显式提供可信空白 GTY 的绝对路径、SHA-256、完整页表和控件清单。正式执行在临时副本上核对机型、画面树、活动页、窗口尺寸、PLC 类型及原厂对象数。已存在控件时停止，不清空源工程。普通新建流程仍独立保留。

原厂中文 1.411 在 `GT37**-X` 的 B-1 / W-1 双页和 `GT37**-WX` 的 B-1 至 B-4 四基本页通过了兼容样例。逐项核对切换目标、OFF / ON 文字及字体、D 地址和尺寸。普通文字和开关使用 UDP明朝，数值及字符串控件在单独的兼容清单上指定 UD明朝。另已验证全局重叠窗口 1 控制字、32 位实数显示（0 或 2 位小数）、int16 与 Unicode 字符代码。完整两基本页加两窗口页的从零构建、按页 PLC 叠加窗口及反馈、REAL 字序、UStr 及输入事务仍待验证。

[显式属性](MANUAL-0.9.98.md)与[离线复核](MANUAL-0.10.0.md)在 Lite、Standard 和 Full 中共用。`gt_build` 预检传原清单与 `evidence_receipt={path,sha256}` 可重算引用建页或空页模板构建的原厂导出、检查及回执。仅核对证据一致性，不启动原厂。

`gt_build` 预检可传 `screen_export` 和 `object_export` 在本地对照原厂 CSV，返回画面差异与对象字段差异。核对证据不需要启动编辑器。详见[接口说明](MANUAL-0.9.99.md)及[生成 Skill 握手文档](HMI-SKILL-HANDSHAKE.md)。

The development service created two numbered basic screens in a new GT37**-WX project. A separate four-screen test used one explicitly supplied empty window from a matching GTY file. All eight switch targets were checked after reopening. The review ZIP checks the plan, project digest, screen and object exports, and native report without launching Designer. Runtime behavior and the full machine application remain unverified.

离线工程操作不连接 PLC 或触摸屏。读取部分文件和解析 CSV 无需编辑器。绘图、检查及部分导出仍会启动原厂图形程序。工作区修复只允许在独立的非交互窗口站执行，禁止使用 WinSta0 下的隐藏桌面。旧版安装和已启动的客户端不会自动获得这项修复。

调用 `gt_status(isolation_probe=true)` 可单独检查后台环境。探针不启动 GT，不操作鼠标、键盘或剪贴板。普通任务与专用剪贴板任务均须返回 `station_visible=false`、`input_desktop=false`、`child_verified=true` 和 `window_enumeration=true`。探针不验证原厂编辑器功能及远控行为。遇到 `ISOLATION_BLOCKED` 时停止，禁止切换前台或改用旧程序重试。

## 0.9.87 工程构建与复核历史记录

新增多列共享注释、简单注释显示、六种动作、OFF 条件、安全等级、静态画面调用、窗口尺寸和原生位图导入。新建每页最多 128 项，合计最多 160 项。用 `gt_check(mode="communication")` 读取保存的通信配置。图元维护可传 `protected_images`。详见[操作说明](MANUAL-0.9.87.md)。

新建先看预检，再看 `native_passed`、`plan_matched`、`evidence_complete` 和 `delivery_ready`。GTY 当前只能证明字族，要求轮廓时列为待复核。完整通信、仿真、联网和现场运行须独立验证。

## 0.9.80 第四阶段历史记录

`gt_build` 支持 GTX W 和 GTY WX、X、FH 从空白新建。明确指定 `plan.mode="convert"` 可用原厂向导从 GTX 生成 GTY 评审副本。位开关可分别指定动作地址、灯反馈、显示位和操作允许位。先核对 `gt_status.build_capabilities`、预检结果和源摘要。

GTY 可核对调用窗口截图、图片摘要和局部原生组合。用 `gt_check(mode="state_inventory")` 核对各状态字体及注释引用。GTY 仅有字族时无法确认轮廓。跨系列转换、完整语言库与通信参数的边界见[新手册](MANUAL-0.9.87.md)。

## 0.9.70 第三阶段历史记录

GTX 1.410 通过 `gt_check` 查询 object_inventory 和 asset_inventory，通过 `gt_modify` 在独立副本中按对象摘要维护图元、原生组合、轮廓字体和外观。可用 `gt_preview(asset_hashes=true)` 核对原生图片摘要。各模式沿用原有工具数量。详见 [维护手册](MANUAL-0.9.70.md) 与 [验收范围](V0.9.70-PLAN.md)。

GOT3000 1.411 在 WX 工程实测中发现无活动画面时冷开超时、缩略图提示阻断保存、截图漏绘调用窗口。当时 `gt_build` 的 GOT3000 新建范围仅为 FH 1920×1080。跨系列转换仍需原厂向导，参见[压力测试复盘及后续计划](V0.9.70-PLAN.md#roadmap)。

## 0.9.60 第二阶段本地候选

所有模式新增 `gt_build`。调用方指定系列、机型、尺寸、字体、PLC 类型与页面清单。服务在隔离桌面启动原厂新建流程，保存后重新打开并核对对象和状态。无需源文件，不能覆盖现有目录。见 [构建参数和限制](MANUAL-0.9.60.md) 及 [分系列验证范围](V0.9.60-PLAN.md)。

## 0.9.50 第一阶段候选

GTX 1.410 支持同工程原生装饰图元调序、位图替换与缩放、显式置底、多画面图元与布局、有限原位属性合并。先用 gt_check(mode="visual_inventory") 核对来源，gt_modify(dry_run=true) 预检。共享窗口使用 gt_check(mode="window_instances")，gt_preview 同传 B 页和 W 页测量显示尺寸。未支持原厂对象锁定、任意图形库切换及 GTY 新增绘图。详见 [操作说明](MANUAL-0.9.50.md) 与 [第二阶段计划](V0.9.60-PLAN.md)。

V0.9.30 是 WorkBuddy 完整盲测稳定基线。V0.9.50 是本地候选版，需单独验收。

- `gt_check` 传 `{"project_id":"P…","mode":"manifest","include_native":true,"include_languages":true}` 可同时导出 GTX 清单、共享注释、原厂对象和检查表。GTY 省略 include_languages。用 native.cache_source 区分历史回执和新执行，强制新检查另加 refresh=true。输出须为新目录，父目录可自动创建。原厂 CSV 按 files 的 encoding 解码，规范表为 UTF-8 BOM。
- GTY 联动文本在预检传 `linked_states=true, previews=true`，正式提交沿用 next_args。原图任务可复用，编辑与截图使用不同隔离环境。核验时 `plan_status=mismatch` 表示联动目标回读与预期不符，逐项看 mismatches 的 state、expected、actual。结构变化和未计划改动仍严格拒绝。
- `gt_task` 传 `{"task_id":"T…","export_to":"D:\\HMI\\Evidence01"}` 将已完成任务复制到新目录，不能和 cancel 同用。核对 bundle_sha256 和 bundle.json 的相对路径、SHA-256。原始回执可能包含本地绝对路径，工程、图片和报告均可能敏感，按授权保存。证据完整不代表工程通过验收。
- `gt_status(timings=true)` 返回 timing_file 和 timing_sha256。service_ms 计算至响应裁剪前，preview_ms 是截图阶段子项，复用时勿重复计费。快照不含当前调用，进程重启后不能跨会话差分。启动超时若有 startup_stats，可查 elapsed_ms、polls 和 startup_wait，不自动重放写入。

## 快速开始

把完整 Windows 离线包解压到新目录。安装 WorkBuddy 配置时执行 `Install.cmd --client workbuddy --profile full`。升级可用 `Install.cmd --from "D:\旧安装目录" --client workbuddy`。安装器只生成配置，保留现有客户端条目。备份后合并 `profiles/client-workbuddy.mcp.json` 的 gt_designer3 节点，重连后由客户端直接调用 gt_status 核对版本。

- 写入后检查 `verification`、`review_count` 和 `delivery_ready`。旧任务如有未决窗口尺寸亦需复核。只有 verified 且 delivery_ready=true 才完成对应范围的工程核验。仿真、联锁及现场安全另行确认。
- GTY/GTX 布局、GTY 联动文字和 GTX 普通属性传 `previews=true` 可合并原厂前后 PNG、对象表、检查和 differences.json。GTY SW_03 点动位开关的字号、文本颜色需明确同意 ON/OFF 联动并传 `linked_states=true`。
- `match_status=ambiguous` 时明确目标。长响应按 next_offset 续读或从 result_file 获取本次请求明细。启动超时仅在 retryable=true 时按提示恢复，禁止重放结果未知的写入。

配色前先向 gt_modify 或 gt_gtx_patch 传 dry_run=true 和显式配色清单，不传输出路径。只有 ready=true 才考虑正式提交。详见 [操作说明](MANUAL-0.9.40.md) 和 [原预检规则](V0.9.1-PLAN.md)。

| 新版任务 | 推荐入口 |
|---|---|
| 交付可复查的整套明细 | gt_check 选 manifest，可传 reported_addresses 核对漏项、额外地址和重复次数 |
| 副本逐项核验 | gt_compare 的 modified_id 传 output_project_id，另传 original_id 和原 changes。Full 也可用 gt_design_verify 核对全字段对象 CSV |
| 独立原厂复查 | gt_check 选 native，要求全新检查时传 refresh=true，核对 cache_source 和任务号 |
| GTY 可见标签 | 使用 samples/Sample3000Visible.GTY，或在 Standard、Full 下调用 gt_project_sample 并传 visible_label=true |
| GTX 原位清单 | gt_check 选 editable 获取原值，gt_modify 传 auto_route=true、dry_run=true |
| GTY 基本画面布局 | gt_modify 使用原厂画布尺寸和编号，需前后图时预检即传 previews=true |
| 自动字号和文字余量对比 | gt_check 选 text_metrics，language 默认 all，传旧工程 baseline 对比余量，issues_only 只列负余量 |
| 最小间距、疑似遮挡和版本对比 | gt_check 或 gt_geometry_check 选 clearance / coverage，显式传 min_gap，旧版传 baseline |
| 多画面定位、读取与截图 | gt_screen_read 和 gt_preview 的 screen 支持数组 |
| 汇总、多语言文字余量、共享注释 | gt_check 的 inventory、text_metrics 和 languages |
| 单窗口几何与布局 | gt_geometry_check 传 screen，gt_modify 单独传一个 W 窗口的清单 |
| 共享注释批量修改与比较 | gt_modify 显式 shared=true，gt_compare 显式 languages=true |
| 带历史警告的配色 | 默认拒绝，allow_existing 的适用条件见操作说明 |

Windows x64，CPython 3.12 x64，MCP stdio。使用原厂功能需有匹配的 GT Designer3 安装。工程只读查询与副本编辑共用同一套后台执行核心。参见 [版本计划与验证范围](V0.9.40-PLAN.md)。

## V0.9.40 调用要点

| 要核对的内容 | 操作与判定 |
|---|---|
| 本轮耗时 | 开始调用 `gt_status(timings=true)`，保存 `timing_summary.snapshot_id`。结束调用同一进程的 `gt_status(timings=true,timing_since="起点标识")`，先查 `timing_delta.ok`。差值含起始调用、不含末次查询，客户端等待另记 |
| 参数冲突 | 重复字号和越界 RGB 等返回 `stage=input_validation`、字段位置及未派发标志。检查 `input_rejections` 与 `execution_failures`，勿自动修正参数或重复提交 |
| 预检被原厂检查阻断 | 查看 `ready`、`blockers` 和 `check_evidence`，按哈希核对原厂 CSV 及警告归属。可申请授权的提示不构成授权 |
| 合并截图 | GTX 普通属性或 GTX、GTY 布局预检传 `previews=true`。获授权且就绪后沿用 `next_args`，从 `differences.json` 的 `preview_pairs` 核对每页两张图的路径、尺寸和哈希。旧回执可查原路径，勿为补证重放写入 |
| 系列和模式 | `reported_addresses` 仅用于 `gt_check(mode="manifest")`。GTY 支持的联动文字用 `linked_states=true` 且截图另取。GTX 开关 ON、OFF 分别列出，不传联动参数 |

长响应从 `result_file` 还原本次数据，先校验 `result_sha256`。原厂导出失败时记录 `csv_failure.table` 和 `csv_failure.step`。启动超时记录 `startup_phase` 和可用的 `startup_wait`。写入中断后保留首次回执，核对输出，不切换至前台。

## 完整清单与独立复核

所有档位均支持用下列参数调用 `gt_check`。示例用于已登记的 GTX。省略输出目录时由服务创建新目录。只需导出时省略 `reported_addresses`。

```json
{"project_id":"<project_id>","mode":"manifest","include_languages":true,"reported_addresses":["M100","D200"]}
```

- 先检查 `complete`、文件哈希及计数，地址核对另看 `address_check.match`。CSV 和 JSON 覆盖所有已导出的记录。未匹配的引用次数和涉及的目标数分别统计，不能由此判定跳转失效。
- 修改后使用 `output_project_id`，按原清单逐项核对 `plan_matched`、`actual_changes`、`review_required`。导出字段无法确认的项目另查原厂证据。原厂检查命中 `cache_source=receipt` 表示已保存的任务结果。需要新检查时传 `refresh=true`，旧回执仍可查询。
- 同一服务进程可将最近一次 GTX 原位预检的原件证据用于相同参数的下一次写入，最多 120 秒、24 MiB、一次。始终复查源文件、冷重开和原厂结果。用 `gt_status(timings=true)` 分开查看工具、检查模式和汇总耗时，统计不包含本次查询。

**只读测试提示词**

> 请仅用 GT Designer3 MCP 读取指定的磁盘工程。先报告版本、模式和工程指纹。导出完整清单并核对各表计数与哈希，单列未匹配的画面引用和无法解析的记录。执行一次原厂数据检查，说明来源和结果路径。不要修改工程、操作用户窗口或连接实体设备。

## 升级与故障排查

修复 CSV 长路径回读截断。gt_gtx_patch 与 gt_modify 的配色后台任务提供调用编号和阶段计时。即使 MCP 请求正常返回也要检查 ok。失败时保留 call_id、stage 和 error_code，按 hint 处理，避免更换入口重复写入。[历史适配范围](V0.8.3-PLAN.md)。

评审包单独安装到新目录，重连后用 gt_status 验证 0.9.96 及 offline_only。保留旧客户端配置，不覆盖正在使用的服务。无需给其他智能体提供客户工程或测试脚本。

### 型号与分辨率

gt_check 原厂检查和 gt_project_audit 的 display 返回可读取的原厂显示信息。gt_project_summary 用工程标识读取时返回以下字段，Lite 使用 gt_check 的 summary 模式。仅传 CSV 无法确认工程设置。GTW 需要执行原厂检查才能从状态栏读取型号族。

| 字段 | 解释 |
|---|---|
| model、model_is_family | 原厂可见的型号标签及是否带通配符，完整型号未知时不推断 |
| logical_resolution、resolution | 原厂逻辑宽高，作为几何检查依据，未知为 null |
| resolution_source、resolution_verified | 尺寸来源及是否有逻辑尺寸证据 |
| preview_resolution、preview_scale | 同版基本画面截图尺寸及与逻辑画布的比例，须传 preview_task，不能作为逻辑宽高 |

需要截图时先调用 gt_preview，再把 task_id 传给 gt_project_summary 的 preview_task。检查、截图及改色副本可自动复用已核验对象表，返回 object_cache_seeded 时表示已生成缓存。gt_navigation_check 第一页的 by_screen 列出各页实际调用和跳转，避免凭印象补写导航按钮。

### A1 图形库位开关

先调用 gt_capabilities 或 Lite 的 gt_check capabilities。color_edit_supported 仅代表原有 RGB 路径。用户明确要求切换原厂蓝色和红色时，核对 palette_change 返回值，再将其作为 gt_modify 的 changes 唯一一项。Full 也支持 gt_gtx_patch 的相同变化项。请勿将任意 RGB 请求近似成预设色。以下为参数示例，画面、编号与原值必须通过预检确认。

```json
{"project_id":"P…","changes":[{"screen":"B-1","id":10001,"field":"OFF图形库配色","before":"蓝色","after":"红色"}]}
```

仅支持 GOT2000 1.410.0.3 的 GTX、A1 SW_02 位开关、ON 蓝色，单个 OFF 蓝红互换。必须通过原厂冷重开、状态图像、预览范围和全字段检查。输出为新目录，含 project.GTX、receipt.json 和原厂前后截图。限制及失败条件见版本记录。

## 0.8.1 快速核查

先调用 gt_status。已取得 gt_project_audit 的 export 和 check 两个文件时可以直接复算。除 gt_audit_compare 外，以下 source 均传对象 CSV 路径或 gt_project_info 返回的 project_id。首次用标识读取 GTX、GTY 需要隔离导出。以下参数名与 MCP 工具一致。

| 工具 | 参数与结果 |
|---|---|
| gt_project_summary | source，统计画面、控件、地址。传工程标识时可用 preview_task 指定同版 gt_preview 任务，返回基本画面像素及来源 |
| gt_capabilities | source、screen、object_id。RGB 改色前检查 color_edit_supported，预设色另查 palette_change。对应操作不支持时停止，不要自行绕过或修改服务内部程序 |
| gt_geometry_check | source、width、height。mode 可选 input、outside、area、all，intersection 为 [x,y,宽,高] |
| gt_address_summary | source，可选 screen。objects 为引用对象数，fields 为来源字段数，monitor_words 是已识别的直接监视字占用 |
| gt_navigation_check | source。unmatched 为对象表未覆盖的目标及引用数，unresolved 为无法静态判断目标的记录数 |
| gt_audit_compare | export、check、width、height。必须来自同次原厂导出，返回 both、native_only、geometry_only。另需确认分辨率 |

明细使用 offset、limit 分页。Lite 的 gt_check 可按 mode 选择 summary、navigation、addresses、input、outside、capabilities，仍需 project_id。默认 native 执行原厂检查。gt_status 传 timings=true 返回当前服务进程各工具调用次数、总耗时、峰值毫秒及失败次数，不含模型推理。升级时按下文使用新目录，原版本不自动覆盖。

## 0.8.0 稳定性更新

- 原厂组合检查完成后将对象表写入缓存。服务启动时只清理超过 7 天、索引和内容校验匹配且没有被占用的缓存对。保留所有回执、图片和修改后的工程。项目标识仍使用 v07 存储路径，旧版 GTX 写入回执可复用。
- 可选诊断默认关闭。在客户端为服务进程设置环境变量 GT_MCP_DIAGNOSTICS=1 并重连。gt_status 中 diagnostics 为 true 表示已启用。日志在 %LOCALAPPDATA%\GTDesigner3-MCP\diagnostics，每个进程独立 JSONL，约 1 MiB 停写。仅记录时间、模式、已注册工具名、固定结果码、耗时以及修改调用的编号和失败阶段，不写参数、路径、原始异常或工程内容。关闭后重连生效。分享前仅选本次 JSONL，切勿发送整个数据目录。
- 一键自检可用安装目录的 .\.venv\Scripts\python.exe -B -X utf8 selftest.py。检查 stdio、注册、错误处理、脱敏和离线查址。原厂编辑器版本见 installed；没有原厂编辑器时离线自检仍可能通过。
- 并行升级时将新版解压到新的可写目录，执行 .\Upgrade.ps1 -From 'D:\GT旧版'。仅迁移已保存的模式并生成新示例，不覆盖旧安装或脚本。此前无模式配置时默认生成 Full。客户端切换到新示例后重连并核对版本。回退时切回旧条目。
- 卸载前断开该安装的所有客户端，移除对应服务条目，执行 .\Uninstall.ps1 -WhatIf 预览，执行 .\Uninstall.ps1 回收由安装器创建的独立 .venv。保留配置、源码、缓存、诊断与工程成果。不要把个人资料或工程放入 .venv。
- [跨智能体盲测清单](BLIND-TEST.md) 包含 V0.9.40 的 WorkBuddy 增量题与评分表。上一轮 V0.9.30 的盲测结果不计入本版。新版实测与待测范围见 [版本记录](V0.9.40-PLAN.md)。

## 安装和切换

将完整离线 ZIP 解压到新的可写目录，在该目录使用 PowerShell。不要覆盖旧版虚拟环境。安装脚本会核验文件、从内置 wheel 安装依赖、运行本地 stdio 自检并生成配置示例。源码检出不带 wheel，可在单独的虚拟环境按 requirements.txt 安装，再运行 Configure.ps1。

```powershell
.\Install.ps1
.\Configure.ps1 -Client Cherry -Mode Lite
.\Configure.ps1 -Client Codex -Mode Full
```

首次安装也可用 `.\Install.ps1 -Client Cherry -Mode Lite`。如找不到解释器，增加 `-PythonExe C:\Python312\python.exe`。已有安装切换时仅运行 Configure.ps1。将 profiles 中对应的 client-cherry.mcp.json 或 client-codex.toml 条目合并到客户端，保留原有其他服务。切换模式后重连，调用 gt_status 核对 version、profile、tools。服务不直接改写客户端设置。使用同一份配置示例的客户端会共用模式，要独立切换请分别指定不同 Client 名称。

| 模式 | 工具数 | 使用范围 |
|---|---:|---|
| Lite | 11 | 最小查询和受限的组合操作 |
| Standard | 27 | 新增下列六个分析入口。 增加工程查找、连接、样例、原厂检查导出、系列编辑和编号核对 |
| Full | 53 | 包含从零构建等 47 个工具，并提供六个分析入口 |

直接运行 `python server.py` 默认 Full，兼容旧启动命令。优先级为显式 `--profile lite` 等参数、`--client cherry` 对应的本地模式文件、Auto。首次安装默认生成 Auto 配置。Auto 读取客户端传入的 GT_MCP_CAPABILITY，small 选 Lite，large 选 Full，未提供或未知选 Standard。默认安装会探测常见客户端目录并为找到的客户端生成示例，不凭客户端名猜测模型，不读取密钥，不访问模型 API。客户端标识限英文字母、数字、下划线及连字符。精简模式只缩小工具清单，不能作为权限隔离。

## Lite 快速验证

先调用 gt_status。以下为依次调用的工具和参数，路径按实际解压位置替换，P… 和 T… 用返回值替换。

```text
gt_project_info  {"path":"D:\\GT\\samples\\Sample1000.GTW"}
gt_screen_list   {"project_id":"P…"}
gt_screen_read   {"project_id":"P…","screen":"B-2","detail":"normal"}
gt_lookup        {"project_id":"P…","keyword":"M100","device":true}
gt_check         {"project_id":"P…"}
gt_task          {"task_id":"T…"}
```

- gt_project_info 为磁盘文件生成标识，按扩展名提示系列。它不验证文件格式，未保存的编辑器内容不在其中。文件变化后须重新获取标识。
- gt_screen_list 列出有对象记录的画面，GTW 额外包含识别到的空画面。gt_screen_read 和 gt_lookup 支持 summary、normal、full 及 offset、limit 分页，limit 为 1 至 1000。GTW 仅识别部分 GS 属性，GTX 与 GTY 首次读取可能启动隔离导出。精确查地址需 device=true。gt_compare 传 original_id、modified_id，按画面和编号比较导出记录，不代表完整工程等价。
- gt_check 生成原厂检查和对象表。gt_preview 传 project_id、screen，支持 GTX 和 GTY 原厂截图。gt_modify 支持 GTX 的明确清单和 GTY 基本画面矩形及限定的位开关联动属性。下例只说明格式，先用 full 核对对象与原值，宽高必须是实际分辨率。颜色批次每项使用 screen、id、field、before、after，规则同 gt_gtx_patch。两种操作不混批。GTW 编辑及 GTY 其他操作请用 Standard 或 Full 中对应的 gt_project 系列原有接口。

```json
{"project_id":"P…","width":800,"height":480,"changes":[{"screen":"B-2","id":10001,"before":[20,30,80,40],"after":[24,30,80,40]}]}
```

- gt_check、gt_preview 和 gt_modify 默认等待结束，支持 MCP 进度通知。相同版本和输入重复提交时返回进度或已存结果。gt_task 跨连接查询，cancel=true 请求取消正在执行的隔离任务，需再查最终状态。连接中断时优先用任务号查询。只读检查或预览须在 retryable=true 时按提示等待并显式恢复。写入仅在明确未下发且允许恢复的 BUSY 情况下可恢复，结果未知时禁止重放。已有输出禁止覆盖。校验失败不能自动重试。原有 Full 工具保留原错误和输出约定。
- 查看 ok、state、error_code 与 next_tool。done 表示操作完成，仍需查看 errors、warnings、detail。GTW 原厂检查项计数与错误数不同。无论哪种模式均不推断现场安全性。
- 本机当前用户的 %LOCALAPPDATA%\GTDesigner3-MCP\v07 保存路径、指纹、对象表、回执与输出副本，同一 Windows 用户的客户端共享。对象导出缓存复用一小时，回执和副本持久保留。涉及客户数据，勿随安装包分发。归档输出后再清理，清理后原标识或回执可能失效。

## 旧版完整接口参考

下列说明书对应 0.6.5-rc1 的 37 个原有工具，新版入口和配置以上文为准。

**中文使用说明书**　[阅读 PDF](docs/GT-Designer3-MCP_0.6.5-rc1_Manual_zh-CN.pdf)　[下载可编辑的 Word 版](docs/GT-Designer3-MCP_0.6.5-rc1_Manual_zh-CN.docx)

首次使用可从第 3 页的 GOT1000 离线查址练习开始。第 5 页用 GOT3000 样例演示复制、移动和修改点动位，第 10 至 11 页提供全部工具速查表。本次 GOT1000 样例复制控件后，原厂编辑器未正常关闭临时副本，服务未发布修改件，详见第 9 页。

编辑器版本列在 gt_status 返回的 installed 中。

## 本版职责和迁移

MCP 负责读取工程、执行明确的编辑指令、隔离原厂软件、检查、缓存、截图和返回结构化结果。遇到配色选择、界面设计、项目业务判断、绘图、素材制作或展示报告需求，先提醒用户这部分归 Skill 或 AI 处理。由调用方提供具体操作清单，MCP 不从工程名、控件文字或按钮数量推断设计方案。

调用已移除的入口，或给工具传入未声明的顶层参数（例如主题名），会在执行前返回职责说明。旧客户端应刷新工具清单，按当前参数表发送请求。

| 0.6.4 的入口 | 0.6.5 的处理 |
|---|---|
| `gt_design_theme`、`gt_design_render` | 已移除。主题和素材由调用方管理 |
| `gt_design_apply`、`gt_design_update` | 已移除。明确的属性变更使用 `gt_gtx_patch`，位置或尺寸使用 `gt_gtx_batch_layout`。没有自动整机换肤或底图替换接口 |
| `gt_footer_review`、`gt_gtx_footer` | 已移除。用对象统计查看调用关系，用 `gt_id_review` 核对编号。八键页脚模板及其特殊编号处理不再提供 |
| `gt_design_analyze` | 保留旧名。传入 `export` 统计对象、图片矩形和调用目标。可同时传入 `width` 和 `height` 判断是否存在全屏矩形或图像，省略时 `full_background` 为 null |
| `gt_design_verify` | 保留旧名。比较 `original` 和 `modified` 两份原厂全字段、全部画面对象表。省略 changes 时沿用简单注释文字色和开关主记录图形颜色规则。传 changes 时按显式属性或矩形清单核验，GTY 文本需 linked_states=true。对齐另查原生记录 |
| `gt_design_preview` | 保留旧名。按 `path`、`expected_sha256`、新目录 `output` 和可选 `screens` 从原厂编辑器导出 PNG。Pillow 仅将原厂截图转换成 PNG。预览可能包含编辑器示例值 |

## 按明确属性写入 GTX 副本

简单注释可参见 [V0.9.40 原位属性和布局](#v0940-原位属性和布局)，适合内部编号不连续的画面。以下示例采用默认组粘贴模式。

先用 `gt_project_audit` 获取保存版工程的 `source_sha256` 及原厂对象表。以下为 `gt_gtx_patch` 的参数示例，编号、原值和源文件摘要须与实际工程一致。输出使用一个不存在的无扩展名目录。

```json
{
  "path": "D:/Lab/Input.GTX",
  "expected_sha256": "<source_sha256>",
  "output": "D:/Lab/Result",
  "changes": [
    {"screen":"B-7","id":10009,"field":"文本颜色","before":"黑","after":"173B57"}
  ],
  "previews": false
}
```

- 默认组粘贴模式适配中文 GOT2000 1.410.0.3，每批 1 至 160 项，最多 64 个目标画面，每个画面内同一对象只能出现一次。涉及原生组读写的画面需符合已验证的记录结构，内部编号从 10000 连续递增，最多 255 个对象。编号有缺口、原值不符、记录不匹配时停止。
- `文本颜色` 仅支持简单注释。`图形颜色` 仅支持已适配的双状态 Rect_12 开关和画面切换开关的 OFF 填充。原值按对象表原文传入，目标可用六位 RGB、#RRGGBB、0xRRGGBB、RGB(r,g,b)、逗号分隔三整数或三整数数组。按原厂 RGB565 精度比较，等效值跳过写入。实际保存颜色见 `verified.changes`。
- 默认组粘贴模式在独立窗口站处理临时副本。默认前后原厂检查均须零错误、零警告。显式 allow_existing=true 仅放行非目标画面完全一致的 GT_W00001、GT_W00002。保存后关闭并重开，回读目标属性，核对已导出对象、编号、坐标、动作、权限、状态子记录及 JPEG 原始字节、像素和位置。原厂窗口调用尺寸暂时导出为 1×1 的差异单列在 `verified.review_sizes` 中。核验失败不发布。CSV 比较本身无法验证图片字节、外部脚本或现场行为。
- 输出含 `project.GTX`、`receipt.json`、`before` 和 `after` 下的原厂对象表及检查记录。`previews=true` 另导出所选页面的原厂截图。将本次输出用作下次输入时，校验工程摘要、回执版本、编辑器版本和报告摘要后复用基线，缺失或摘要不一致时重新导出。旧版 `design.json` 不参与复用。
- 本机隔离测试使用 29 画面、1,334 对象的 GTX 副本。修改一处简单注释和一处开关填充，含冷重开、原厂检查与单页截图，单次调用 28.55 秒。另一次按当前原值传入相同目标值，复用基线且不截图，用时 19.77 秒，输出与输入的工程摘要一致。两个场景的操作不同。

## 0.6.3 的耗时优化

GOT2000 的 `gt_gtx_batch_layout` 按控件连续提交需要修改的字段，先缩小尺寸再平移。四个只读请求并发获取 X、Y、宽、高，编辑指令仍在同一画布线程上按顺序执行。写入前核对文件锁、窗口和原矩形，提交后需连续两次读到目标矩形。部分生效或回读超时会停止任务。返回的 `page_stats` 记录每页的 Tab 次数和坐标栏读取次数，`page_seconds` 记录每页耗时。

GOT2000 的合并检查及跨页布局在原厂检查面板就绪后继续，等待对象数和检查计数稳定、导出文件写入结束，并验证导出列数、对象数和检查结束标记。保留修改前后检查、冷重开、编号和完整导出字段核对。GOT1000、GOT3000 的等待方式沿用旧版。

本机 29 画面、917 对象的 GOT2000 样例中，跨 16 张基本画面调整 103 个控件的完整调用从 217.05 秒降至 51.09 秒。两版均为单次记录。计时包含独立环境开销。

## 跨画面编号核对与批量布局

1. `gt_id_review` 离线比较同一工程的两份原厂全字段、全部画面对象表。传 `export` 和 `after` 两个 CSV 路径。按画面、非外观字段和子记录匹配。若同页有多个控件的功能字段相同，只接受两侧都唯一且完全一致的矩形集合。结果同时列出编号变化 `renumbered`、同号功能变化 `reused`、待核对分组 `conflicts` 和矩形变化 `moved`，这些数字可能重叠。三个明细列表均按 `offset`、`limit` 分页。请先确认对象类别、导出上限和工程版本，CSV 本身无法证明工程完整性。
2. `gt_gtx_batch_layout` 为中文 GOT2000 1.410 的基本画面或单窗口批量定位工具。窗口须单独传窗口宽高。传入 `gt_project_audit` 返回的 `source_sha256` 作为 `expected_sha256`，并提供实际分辨率。每条计划填写 `screen`、数字 `id`、原矩形 `before` 和目标矩形 `after`。示例中的哈希为占位符。

```json
{
  "path": "D:/Lab/Input.GTX",
  "output": "D:/Lab/Layout.GTX",
  "expected_sha256": "<source_sha256>",
  "width": 800,
  "height": 480,
  "changes": [
    {"screen":"B-2","id":10003,"before":[576,369,100,48],"after":[517,244,231,59]},
    {"screen":"B-6","id":10059,"before":[699,270,100,38],"after":[582,90,182,51]}
  ]
}
```

一次接受 1 至 160 项。仅调整控件位置和尺寸，保留当前样式。工具检查源文件、编号和原矩形，跳过已经到位的对象。原矩形重复、计划矩形冲突或坐标栏回读不符就终止。目标矩形必须在屏内。原有画面切换开关允许右边缘越界 1 像素，便于修正。仍需人工核对触摸范围及遮挡。

同批共用一次编辑和一次冷重开，保存至多一次。按顺序核对全部导出对象、编号、子记录、属性及原厂检查，遇到计划外变化或新增检查项就停止发布。窗口画面调用在原厂导出时可能显示为 1×1，此类尺寸差异单列在 `verified.review_sizes` 中。只在独立窗口站操作临时副本，支持 MCP 进度通知和取消。中断不会生成部分工程，未实现中断检查点续做。未覆盖整机配色、装饰图形迁移、脚本语义与设备行为。

## 直接指定路径

先调用 `gt_status`。已知文件路径时可直接执行 `gt_project_audit`，不用提前启动编辑器或选中项目。示例参数如下。

```json
{"path":"D:/Lab/Input.GTX"}
```

- 支持 GTW、GTX、GTY。未传 `output` 时，合并检查在服务目录的 `outputs` 下新建报告目录。单独的 `gt_project_export` 也能自动生成 CSV 路径。以工具返回的路径为准。
- 原厂检查、导出、新增画面工具允许省略 `screen`，从临时副本的实际窗口读取启动画面。传入后严格比对，画面不一致就终止。移动、复制、修改点动地址仍须明确指定目标画面和坐标。使用磁盘保存版，编辑器内未保存的修改不参与。
- GTW 的 GS 画面及对象导出直接解析文件，仅覆盖部分属性。GTW 合并检查会额外启动编辑器。GTX/GTY 原厂导出依赖对应版本和数据浏览器设置。GTX 共享注释 COM 接口也会启动编辑器进程。
- 不指定路径时，可先用 `gt_connect_current` 查询已打开工程，多个实例可传唯一 PID。后台处理始终操作单独副本。

## 后台执行和失败处理

| 返回的 execution | 适用任务 | 桌面及剪贴板 |
|---|---|---|
| offline | GTW 的 gt_project_export | 不启动编辑器 |
| private_window_station | 新建、检查、对象导出、修改、迁移、截图等编辑器任务 | 每阶段单独建立不可见窗口站、非输入桌面及受控作业。需要剪贴板的阶段仅能使用站内剪贴板，其他阶段禁止读写 |

编辑器任务在本 Windows 会话内串行运行。并发请求收到忙碌提示。独立环境无法初始化、原厂对话框未识别、任务取消或超时会停止本次工作进程，禁止自动退回前台。默认超时为 180 秒，跨页批量布局每项另加 2 秒，属性写入每项或预览每页另加 6 秒（最多另加 384 秒），客户端超时也会影响调用。原厂任务在输出文件所在卷暂存结果，通过核验后才改名，不覆盖已有文件。返回的 `elapsed_seconds` 包含创建后台环境的时间。不允许回退到用户窗口站。

后台选中控件使用定向发送给副本画布的 Tab 消息和坐标栏回读。每次定位最多查找 512 次或 18 秒，遇到重复序列会提前停止。复杂画面可能耗时较长。GOT1000 短距离平移采用方向键逐步移动，合计上限 128 像素，其他调整使用坐标栏。矩形重复、画布缩放不符、隐藏对象、组合对象、长距离或尺寸修改等情形需要另行验证。操作结束后仍需检查对象编号、脚本和安全相关绑定。

详见 [V0.6 规划](V0.6-PLAN.md)。部分改进仍在计划中。

## 批量修改与核对

| 需求 | 推荐调用 | 编辑器启动次数 |
|---|---|---|
| 同时需要全工程对象表和数据检查 | `gt_project_audit` 传入 GTW、GTX 或 GTY 路径，生成 objects.csv 和 check.csv | 1 |
| 查看调用关系、核对导出内容 | `gt_design_analyze`、`gt_design_verify`、`gt_id_review` | 0 |
| 在副本修改明确属性或位置并冷重开核对 | 每批调用一次 `gt_gtx_patch` 或 `gt_gtx_batch_layout` | 2 |

运行 `.\.venv\Scripts\python.exe -B -X utf8 -m unittest discover -p "test_*.py"` 执行离线回归。原厂编辑器测试另行使用本地样例，失败时先排查原因，避免循环重试。

| 系列 | 文件及版本 | 读取途径 | 原厂全部画面检查 |
|---|---|---|---|
| GOT1000 | GTW，1.410.0.1 | 从内层 _hdb 获取 GS 画面、顶层对象、原始属性 | 检查范围、勾选项数、结束消息，错误及警告数未知 |
| GOT2000 | GTX，1.410.0.3 | 数据浏览器 106 列，原厂 COM 共享注释 | 错误和警告计数、明细 CSV |
| GOT3000 | GTY，1.411.0.0（关于窗口 1.411D） | 原厂数据浏览器的画面表、109 列对象表 | 错误和警告计数、明细 CSV |

## 没有项目时的测试流程

1. 调用 gt_status。gt_project_sample 只需提供未使用的 output 文件名，例如 `D:\Lab\demo.GTW` 或 `D:\Lab\demo.GTY`。会复制 samples 下用原厂向导新建并校验过的固定样例。两份都包含空白 B-1 和 B-2「MCP离线测试」。GTW 使用 GT12**-V，640×480。GTY 使用 GT3715-FHCBD，1920×1080。两者的点动开关均为 M100，矩形为 [82,82,129,65]，缩放 100%。GTY 另有测试文本。该工具不提供任意机型向导或 PLC 分配。
2. 调用 gt_project_export，传 path、未使用的 CSV 文件名 output、screen 可省略。mode 选 screens 获取画面表，选 objects 获取对象表。gt_table 可预览两类表。gt_inventory、gt_inspect 和 gt_xref 使用对象表。GTW 的 gt_screens、gt_objects 和 gt_search 还支持直接读取源码。GTY 通过原厂编辑器导出，不直接解析二进制。
3. gt_project_duplicate、gt_project_layout、gt_project_momentary、gt_project_new_screen 分别用于复制、调整矩形、修改点动 M 地址、新增基本画面。三个系列共用接口，具体操作需按编辑器版本验证。每步都须提供与源文件同扩展名的新 output。先核对启动画面和实际缩放，缩放为 100% 时显式传 zoom=100，涉及位置时也传实际 width、height。新增画面会改变下一次打开的启动画面。每一次成功保存都关闭独立副本、重新打开并回读指定属性。
4. gt_project_check 在临时副本中执行原厂检查。可传新 CSV 文件名 output。GTW 的 CSV 是 MCP 汇总，计数为未知。GTX 和 GTY 是原厂清单。检查通过仍需核对真实 PLC 映射、互锁及现场行为。

以下为 gt_project_momentary 的样例参数，仅用于新建的离线测试工程。

```json
{"path":"D:\\Lab\\demo.GTY","output":"D:\\Lab\\changed.GTY","screen":"B-2","zoom":100,"changes":[{"rect":[82,82,129,65],"old":"M100","new":"M101"}]}
```

## 使用范围与复测

- gt_connect_current 可返回三个系列的窗口与活动画面。GTW 打开后可能释放文件锁。标题被截断时，title_match 只是候选，请传入完整 path。副本编辑只针对本次启动的独立测试工程。GTW 用新进程、启动参数和随机临时文件名核对，GTX 与 GTY 要求文件锁匹配。
- GOT1000 的 Project.gt3 工作区仅支持离线源码读取。GTW 对象表按 GS 顶层类提取，坐标按含端点矩形换算。仅将样例验证过的 BITS_MOMENTARY 和 90.xx/b 组合解释为点动 M 地址，原始属性保留。空白字段可能尚未解析。对象名称、ID、偏置和地址须另核对，解析表仅用于审阅。
- GOT3000 数据浏览器需有 Screen 和 MCP_All 两个显示设置。本机已添加 MCP_All，设为全部画面、图形/对象/公共设置、全选 109 列、上限 10000、无筛选。切换后会尝试恢复原选择。迁移机器时须建立同名配置。Screen 采用本机默认 9 列，结果达到 1000 条即停止。类别、过滤和显示上限会影响实际覆盖范围。
- 新增画面、检查、移动、复制及点动修改继续提供 gt_project_* 与 gt_gtx_* 两套入口。gt_gtx_comments、gt_gtx_edit、gt_gtx_compare 的共享注释功能只对 GOT2000 GTX 开放。
- 在本目录执行 `.\.venv\Scripts\python.exe -X utf8 test_series.py`，可追加 1000 或 3000 单测一个系列。在 outputs/series 下新建独立目录。使用独立副本，结果记录在 result.json。样例仅用于离线验证，请勿下载到设备。

## 从已打开的 GTX 开始

先调用 gt_connect_current。返回 file_lock 时，Windows 已确认该文件由目标 GT Designer3 进程使用。指定 PID 可区分多个实例，若路径因标题截断而无法确认，请传入保存的文件路径。所有编辑均在离线磁盘副本完成，不读取未保存改动。

| 新工具 | 使用方式 |
|---|---|
| gt_connect_current | 读取窗口、PID、活动画面和磁盘文件 |
| gt_gtx_comments | 读取全部注释组、文字列和注释色，可按组号或关键词筛选 |
| gt_gtx_edit | 预览或修改共享注释 T1、T2 或 Color，指定新 output 才写入新 GTX |
| gt_gtx_compare | 比较两份 GTX 的注释文本和颜色 |
| gt_gtx_export | 在临时副本中刷新数据浏览器，导出新 CSV |
| gt_gtx_layout | 按原矩形调整一个或多个对象的位置和大小 |
| gt_gtx_duplicate | 复制一个对象到指定空白矩形，继承原绑定 |
| gt_gtx_new_screen | 新增空白基本画面，提供未使用的编号和标题 |
| gt_gtx_momentary | 修改指定矩形开关的当前选中点动动作，仅接受十进制 M 地址 |
| gt_gtx_check | 临时副本上执行全部画面数据检查，核对结束行和计数，可输出 CSV |

示例为只预览注释改动。组 400 第 1 条会影响全部引用，业务上应先核对使用范围。

```json
{"changes":[{"group":400,"number":1,"field":"T1","old":"XXX1轴","value":"测试1轴"}]}
```

可传 export 参数指定数据浏览器 CSV，返回静态引用线索。输出时可传 expected_sha256 锁定源文件版本。服务从 Bridge.cs 临时编译 32 位助手，调用本机 GOT2000 原厂 COM 接口导出、导入和保存。无须注册组件。仅支持能正常打开的未加密工程，未实现口令交互。

### 后台编辑与检查

- 输入 screen 为磁盘工程打开后默认显示的画面，例如 B-1000。只向后台副本定向发送消息。动作较多时可能超过客户端默认超时。
- 坐标按 [X,Y,宽,高]，示例 moves 为 `[{"before":[18,323,105,45],"after":[22,323,101,45]}]`。使用画面像素，默认画面 800×480、缩放 120%，本机验证为最大化、左上原点、无滚动、坐标工具栏可见。目标应在可见范围内。重叠对象、组合对象、多动作开关应另行核对。
- 工具核验坐标栏和属性框。矩形不能唯一代表 ID，尤其要留意同位置同尺寸对象。复制后需核对继承的动作、权限、偏置和注释。点动地址为基础地址，不会自动更新偏置。有偏置时先确认 PLC 映射。只对副本使用用户给定的映射。
- 数据浏览器需预先设为全部画面、无筛选、全部类别及 106 个显示字段，显示上限 10000。结果取决于本机编辑器设置。原厂数据检查导出行数若被截断则不报成功。检查无错误仍需离线仿真和现场验证。
- 编辑成功后会重开并验证，再改名为用户指定的新文件。任务失败时先检查错误原因，勿下载未复核工程。
- 原厂编辑器有更新最近工程的行为。适配器对自己加入的临时条目做恢复，若检测到并发变化则跳过。

旧版验证报告保存在本机 outputs 目录。仓库只附带三份通用离线样例，GOT2000 的 MXF 原工程和导出数据不随仓库分发。

### 开发者复测

test_native.py 使用本机 MXF 测试数据验证直接读取、预览、冲突、保存及比较，带 --editor 会通过后台接口另测重排，测试目标文件需不存在。test_editor.py 在独立工作区验证新建、复制与点动位批改。test_reports.py 复测对象和检查清单，已有文件会复用。用户数据位于 outputs，不纳入 Git。

## 0.2 导出表工具

## GOT2000 数据浏览器

本机已注册 gt_designer3，启动路径不变。已运行的客户端需重新连接服务才能刷新工具列表。

本次以 MXF 的磁盘 GTX 副本为源，在原厂 GOT2000 编辑器中另存工作区，再用「搜索/替换 → 数据浏览器 → 选项」选择全部画面、全选对象、最大显示 10000、显示项目全选，更新后导出 CSV。独立打开的测试副本已关闭。以后工程变动要重新导出，注意设置上限高于结果数。全选字段会使编辑器响应变慢，选项可能被软件记住。

四个新工具的 path 均为原厂中文 CSV 的绝对路径。本次文件位于 outputs/MXF-data.csv。它使用 GBK 兼容编码，前四行为说明，表头在第 5 条。工具自动识别编码。

- gt_inventory 按画面与类型汇总。仅返回有记录的画面。
- gt_inspect 可用 screen、kind、keyword 筛选。fields 包含原始非空字段和子记录，row 为从 1 开始的 CSV 逻辑记录号。
- gt_xref 使用 device 精确匹配导出地址，screen 可选。结果按对象计数，refs 区分字段。位地址保留后缀，十六进制地址保留前导零。只统计识别到的标记，未展开脚本、偏置、站号和 PLC 逻辑。
- gt_batch_draft 按画面与对象 ID 校验原值。省略 output 只预览，指定未占用的 .csv 路径生成 UTF-8 审阅副本。仅处理主行，修改偏置地址字段需要 confirm_offset=true。并未回写工程，不可把草稿当作原厂可导入文件。

示例预览参数为 `changes=[{"screen":"B-1000","object_id":"10033","field":"注释","old":"正转","new":"正向点动"}]`。

本机运行 `.\.venv\Scripts\python.exe -X utf8 test_mxf.py` 复测此特定样例的对象查询、地址反查及草稿校验。测试固定预期为 1553 条主记录、37 个有记录的画面。原厂文件及派生数据保留在本地 outputs 中，不纳入 Git。

## 0.1 基础功能


面向 Windows 中文版 GT Designer3 1.411D 的本地 stdio 服务。已在本机注册为 gt_designer3。新会话可先说「调用 gt_status，检查三菱触摸屏编辑器和当前工程」。若工具列表未更新，完全退出后重新启动 Codex。

## 工具和使用顺序

1. gt_status 读取三个系列的可执行文件版本、窗口标题与可见面板。完整版本尾字母来自打开的版本信息框。界面读取依赖当前桌面会话，不能代替读取保存的工程。
2. gt_find_projects 传入 directory 查找入口。优先指定具体工程目录。
3. gt_screens 传入 path，分页读取基本画面 B 和窗口 W。gt_objects 传入同一 path 和列表里的 entry，例如 SRC-B-1.GS1。解析依据为 GS 文本的缩进和属性名，仅列顶层候选对象。内部设备编码按原文返回。
4. gt_search 在可识别的 GS 文件中按 keyword 检索，返回文件名、行号和文本。命中次数不等于独立设备数。
5. gt_window_resources 核对 WIN*.A30 文件头和编号。示例目录为 C:\Program Files (x86)\MELSOFT\GTD3_3000\App\Gmdp3000\GT37FHD。
6. gt_table 预览 CSV、TSV 或 TXT。gt_edit_table 按原值修改副本。行列从 1 开始，含表头。示例参数如下。

```json
{"path":"D:\\HMI\\注释.csv","output":"D:\\HMI\\注释_修订.csv","changes":[{"row":2,"column":3,"old":"复位","new":"故障复位"}]}
```

无 BOM 的非 UTF-8 文件请按来源指定 gb18030 或 cp932 等编码。分隔符可手动指定。CSV 重写可能改变引号格式，导入前应在测试副本上检查列、编码与换行。
7. 工作区保留 gt_open_copy 兼容入口，前台打开已禁用。传 allow_foreground=true 也不会复制或启动工程。

## 验证范围

- GOT3000 1.411D 在运行的无标题工程上验证状态读取，安装目录内 92 个 A30 窗口编号匹配。已保存 GTY 的支持范围见上方版本表。
- GOT1000 的 Project.gt3 与同目录 _hdb 样例读出 311 个画面源码，基本画面 1 识别出 54 个顶层对象。GOT2000 见 0.3 验证报告。扩展名识别不保证支持内部格式。
- 表格用临时 UTF-16 CSV 测试了修改、回读、禁止覆盖和原值冲突。未进行在线传输或设备操作。

## 复测与迁移

在 Windows 上进入本目录，使用 Python 3.12 创建虚拟环境。已安装时可以单独执行 test_compat.py 做离线检查，无需打开编辑器。若已使用仓库根目录的 Codex 模板配置本服务，可跳过最后一行。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -X utf8 test_compat.py
.\.venv\Scripts\python.exe -X utf8 smoke.py
codex mcp add gt_designer3 -- "$PWD\.venv\Scripts\python.exe" -X utf8 "$PWD\server.py"
```

注册路径为绝对路径。移动目录或更换 Python 后需重建环境并更新注册。移除注册使用 codex mcp remove gt_designer3。

### V0.9.40 原位属性和布局

先调用 `gt_status` 核对版本，使用 `gt_project_info(path)` 获取已保存工程的 `project_id`。写入只针对隔离副本，交付前须核实验证状态。操作参数由调用方提供，不推断风格和业务意图。

| 系列 | 建议入口 | 核验范围 |
|---|---|---|
| GOT2000 1.410.0.3 中文 GTX | `gt_check(mode="editable")` 列出原位候选及对象表原值，`gt_modify` 按清单预检和写入 | 原位属性核对对象表、原厂组、检查记录、共享表和 JPEG，支持基本画面或单个窗口 |
| GOT3000 1.411.0.0 GTY | `gt_preview` 获取原厂 PNG，`gt_modify` 对带编号的基本画面控件执行矩形清单 | 画布尺寸、对象编号、计划矩形、全部导出字段及原厂检查，保存后冷重开。SW_03 点动位开关支持联动字号和文本色，GTY 窗口布局未开放 |
| GOT1000 GTW | 沿用现有离线查询及原有工程接口 | 本次仅基础回归 |

#### GTX 原位修改

每批 1 至 32 项。原位模式可指定同一对象的多个不同属性，每个字段只提交一次。ID 10000 至 10254，原厂组最多 255 条记录。基本画面可跨页，窗口只允许单窗口内的简单注释。默认组粘贴模式仍拒绝非连续编号。原位模式按记录实际 ID 核验。显示工具栏和坐标工具栏须可用，目标应在视口内且矩形唯一。按页读取原厂缩放和窗口 DPI，未识别的属性结构或视口将停止写入。

| 对象 | field | before 和 after |
|---|---|---|
| 简单注释 | 文本颜色 | 原值按对象表原文，目标为六位 RGB，按 RGB565 核验 |
| 轮廓简单注释 | 字号 | 字符串，须为原厂可选字号，如 "16" 到 "18" |
| 点阵简单注释 | 字体 | 同一规格的 12 或 16 点阵标准、高质量明朝、高质量黑体 |
| 简单注释 | 水平对齐、垂直对齐 | 分别取左、中、右或上、中、下。对象表不含对齐字段，预检核对原厂记录 |
| 固定目标的双状态 Rect_12 画面切换开关 | OFF图形颜色、ON图形颜色、OFF边框色、ON边框色 | 原值保留原厂括号内索引，目标为六位 RGB。各状态独立核对 |

简单注释要求固定引用和独立属性。点阵字体编辑若引起同一注释的字形标志连带变化，仅对核实的标志恢复原共享表，再验证全部共享表以及修改后局部字体。任何计划外差异均阻止发布。图形库配色及共享注释另行提交。

先用 `gt_check` 传 `mode="editable"` 和可选 `screen`，按 `next_offset` 翻页。统计仅含对象表有原值的候选，未检查属性框、警告或原厂组。以下为 `gt_modify` 预检示例，须替换实际编号和原值。

```json
{"project_id":"<project_id>","auto_route":true,"dry_run":true,"changes":[{"screen":"B-7","id":10009,"field":"字号","before":"16","after":"18"}]}
```

- `auto_route=true` 根据显式字段选择路径。普通「图形颜色」沿用组粘贴，其他支持的属性走原位路径。不可与 `in_place` 同传。Full 的 `gt_gtx_patch` 直接使用 `in_place=true`，正式提交须指定新目录。
- 先看 `ready`。为 false 时查看 `items`、`blockers`，不得重复或自动放宽警告。为 true 且已获授权时，按 `next_tool` 和 `next_args` 发送正式请求。只读预检不会验证每个编辑窗口。
- 默认要求零错误和零警告。`allow_existing=true` 仅允许非目标画面既有 GT_W00001 和 GT_W00002。仅限原位操作，另显式启用 `allow_unrelated=true` 可允许同页其他对象的 GT_W00001，需唯一编号、类型、矩形及报告内容吻合。目标自身、无法归属或同页重叠均拦截。写入前后全部检查项含重复次数必须一致。
- 核对 `receipt.json` 中的 `verified.changes`、`native_records`、`calibration`、`shared_tables_verified`、`restored_font_groups`、`jpeg`、`cold_reopen`。用工具返回的 `elapsed_seconds` 看单次执行耗时，`edit_steps` 和 `steps` 分别记录独立窗口站中的编辑与复核。

#### GTY 布局

以下适用于安装包内原始 `samples/Sample3000.GTY`。先预检，再按授权使用 `next_args`。输出为新的 `copy.GTY`。Full 入口沿用 `gt_gtx_batch_layout`，GTY 输出必须与输入同扩展名。

```json
{"project_id":"<project_id>","width":1920,"height":1080,"dry_run":true,"changes":[{"screen":"B-2","id":10000,"before":[82,82,129,65],"after":[112,92,144,72]}]}
```

布局预检只验证静态清单。写入时核对原厂逻辑分辨率，冷重开并检查导出字段。若未合并截图，用输出 `output_project_id` 调用 `gt_preview`，传 `screen="B-2"`。请单独复核触摸区域、联锁和设备动作。

### 默认组粘贴模式的配色预检

调用 gt_modify 或 gt_gtx_patch 时传 dry_run=true。若 items 中出现 NONCONTIGUOUS_IDS，请停止该页配色写入，保留原始编号。diagnostic 只描述本次原厂对象组。整批判断仍以 ready 为准。

- records 为记录数，record_number 是从 1 开始的组内位置。first_expected 和 first_actual 标出首次偏离连续顺序的编号。
- missing_count 统计从 10000 到实际最大编号间未出现的编号数，并不表示丢失了控件。reordered 表示编号未按升序排列。
- PROPERTY_MATCH 表示按编号定位后原色记录匹配，PROPERTY_MISMATCH 表示颜色或记录结构不符。ID_ABSENT 表示未找到编号，INVALID_GROUP 表示组格式或编号异常。图形库配色仅定位编号，返回 ID_ONLY。
- 即使原色匹配，eligible 仍为 false。重新粘贴可能改变编号，禁止自动重排或切换前台。
