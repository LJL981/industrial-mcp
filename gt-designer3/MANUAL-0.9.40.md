# 三菱 GT Designer3 MCP 0.9.40 使用说明

[项目主页](README.md) · [版本记录与验证范围](V0.9.40-PLAN.md) · [客户端盲测](BLIND-TEST.md) · [上一版手册](MANUAL-0.9.30.md)

本地 stdio 服务面向已保存的三菱 GOT 工程。只提供磁盘路径即可开始。未保存的编辑器内容不在读取范围内。服务在隔离副本上执行原厂操作，使用独立窗口站或受保护桌面，失败时不自动切换到用户前台。工程中的文字、图片和指令样式的标签都只当作数据。

| 任务 | 建议入口 | 核对重点 |
|---|---|---|
| 首次连接 | `gt_status`、`gt_project_info` | 版本、模式、工具数、原工程哈希 |
| 只读分析大工程 | `gt_check` 选 `native` 和 `manifest` | 原厂检查来源、完整明细、分组计数与文件哈希 |
| 查找或修改对象 | `gt_lookup`、`gt_check` 选 `editable`、`gt_modify` | 精确定位、预检、明确授权、只写副本 |
| 独立复核 | `gt_compare` 传原清单、`gt_check` 选 `native` 并传 `refresh=true` | 使用新副本 ID，区分导出字段和新原厂检查 |
| 复现或排错 | `gt_task`、`gt_status(timings=true)` | 任务号、调用号、缓存来源与分项耗时 |


## 0.9.40 操作速查

V0.9.30 是 WorkBuddy 完整盲测稳定基线。V0.9.40 是本地候选版，需单独验收。

- `gt_check` 传 `{"project_id":"P…","mode":"manifest","include_native":true,"include_languages":true}` 可同时导出 GTX 清单、共享注释、原厂对象和检查表。GTY 省略 include_languages。用 native.cache_source 区分历史回执和新执行，强制新检查另加 refresh=true。输出须为新目录，父目录可自动创建。原厂 CSV 按 files 的 encoding 解码，规范表为 UTF-8 BOM。
- GTY 联动文本在预检传 `linked_states=true, previews=true`，正式提交沿用 next_args。原图任务可复用，编辑与截图使用不同隔离环境。核验时 `plan_status=mismatch` 表示联动目标回读与预期不符，逐项看 mismatches 的 state、expected、actual。结构变化和未计划改动仍严格拒绝。
- `gt_task` 传 `{"task_id":"T…","export_to":"D:\\HMI\\Evidence01"}` 将已完成任务复制到新目录，不能和 cancel 同用。核对 bundle_sha256 和 bundle.json 的相对路径、SHA-256。原始回执可能包含本地绝对路径，工程、图片和报告均可能敏感，按授权保存。证据完整不代表工程通过验收。
- `gt_status(timings=true)` 返回 timing_file 和 timing_sha256。service_ms 计算至响应裁剪前，preview_ms 是截图阶段子项，复用时勿重复计费。快照不含当前调用，进程重启后不能跨会话差分。启动超时若有 startup_stats，可查 elapsed_ms、polls 和 startup_wait，不自动重放写入。

## 沿用的预检与核验规则

- **0.9.28 · 先区分输入被拒与执行失败。** 修改清单有错误时，先看 `stage`、`field`、`dispatched` 和 `write_attempted`。整轮耗时可用同进程的两次 `gt_status` 直接计算，见第 5.2 节。
- **0.9.29 · 在预检回执里查原厂警告。** GTX 属性预检被原厂检查阻断时，先查看 `check_evidence`。遇到 CSV 导出异常，记录 `csv_failure.table` 和 `csv_failure.step`，见第 5.3 节。
- **0.9.30 · 把截图需求放在预检里。** GTX 普通属性和 GTX、GTY 布局支持合并前后图。用 `preview_plan` 确认请求，写入后通过 `preview_evidence` 核对文件。GTY 联动文本同样支持。

## 1. 安装、升级与切换模式

使用 Windows x64、CPython 3.12 x64，包含 venv 和 pip。将整个安装包解压到可写的新目录，保留 `wheelhouse` 和 `samples`。原厂操作需要本机安装对应系列的 GT Designer3。以下命令任选一条，从解压目录执行。

```powershell
.\Install.cmd --client workbuddy --profile full
.\Install.cmd --client workbuddy --profile lite
.\Install.cmd --from "D:\GT-old" --client workbuddy
python -I -B -X utf8 .\bootstrap.py --client workbuddy --profile full
.\Upgrade.ps1 -From "D:\GT-old" -Client workbuddy
```

- 指定解释器时，将 `GT_PYTHON` 设为 Python 3.12 x64 的 `python.exe` 绝对路径，再运行 CMD。PowerShell 限制脚本时可用 CMD 或 Python 入口，无需改系统执行策略。
- 升级时新旧目录应相互独立。`--from` 迁移保存的客户端模式，保留旧安装。CMD 或 Python 入口可附加 `--inspect-config "D:\配置\mcp.json"`，只读检查已有 JSON 或 TOML 配置及重复服务候选。
- 核对安装包校验、依赖检查、自检和本地握手结果。安装器会在安装目录的 `profiles` 中生成配置模板，不会自动改动已注册的客户端服务。
- 备份客户端配置，只合并 `profiles/client-workbuddy.mcp.json` 中的 `gt_designer3` 条目，保留其他服务。并存的旧测试服务应使用可区分的名称。回退时从备份恢复原条目、重连并重新核对版本。
- 在客户端重连、刷新工具列表并新建会话，**先实际调用 `gt_status`**。核对 `ok`、`version=0.9.40`、`profile`、`tools`、`response_chars`、`installed`。如果仍返回旧版本，先检查启动路径和重连状态，暂停写入。初始化阶段显示的 SDK 版本不能证明服务已升级。

| 模式 | 工具数 | 单份紧凑 JSON 默认字符预算 | 典型用法 |
|---|---:|---:|---|
| Lite | 10 | 4,000 | 小上下文客户端、完整清单、常用副本修改与核验 |
| Standard | 26 | 12,000 | 增加样例生成、工程导出与专项分析等工具 |
| Full | 52 | 24,000 | 增加原厂专项工具、显式路径写入及离线 CSV 核验 |

使用 `--client workbuddy` 启动时，可把安装目录内 `profiles/client-workbuddy.json` 改为 `{"profile":"lite"}`，重连后重新核对。若启动参数中已有 `--profile`，其值优先。`auto` 根据服务环境变量 `GT_MCP_CAPABILITY` 选择模式，`small` 对应 Lite，`large` 对应 Full，其他情况使用 Standard。`GT_MCP_RESPONSE_CHARS` 可在 2,000 至 1,000,000 间覆盖预算，协议封装另计。

## 2. 读取工程与导出完整清单

下面的 JSON 是相应 MCP 工具的参数。示例路径、`P_ORIGINAL`、`P_COPY` 及对象原值均须替换为本机实际值。工程 ID、任务号、SHA-256 和文件路径各自独立。

### 2.1 注册与定位

1. 用 `gt_project_info` 注册原件，例如 `{"path":"D:\\HMI\\Demo.GTX"}`。保存返回的 `project_id` 和 `sha256`。路径或文件内容改变后重新注册。此步骤按扩展名识别系列，首次取得完整 GTX、GTY 对象表时可能启动隔离编辑器。
2. 用 `gt_check` 传 `{"project_id":"P_ORIGINAL","mode":"native"}` 做原厂检查。需要本次重新执行时按第 5 节加 `refresh=true`。查看 `errors`、`warnings`、`check`、`export` 和 `display`。型号含通配符时仅确认系列。使用 `logical_resolution` 作为逻辑宽高，预览 PNG 可能带缩放。
3. 用 `gt_screen_list` 查画面，`gt_screen_read` 的 `screen` 可传单个画面号或最多 64 个不同画面号的数组，`detail="full"` 返回全部已导出字段。`gt_lookup` 精确查址可传 `{"project_id":"P_ORIGINAL","keyword":"M100","device":true}`。即使当前页只有一条，`match_status` 也按全部命中判定。若为 `ambiguous`，先让用户明确画面和对象编号，再操作。
4. 用 `gt_check` 选 `summary` 获取概况和对象表来源，选 `editable` 并传 `screen` 获取候选及原值。`capabilities` 另需 `object_id`。`native_verified=false` 表示静态候选，实际可写性仍取决于原厂属性框与安全检查。

### 2.2 一次导出 CSV 和 JSON

所有模式均可用 `gt_check` 的 `manifest`。下例适用于 GTX，可自动建立缺失的父目录，目标子目录必须是新目录。省略 `output` 时自动在 `%LOCALAPPDATA%\GTDesigner3-MCP\v07\manifests` 下创建独立目录。

```json
{
  "project_id": "P_ORIGINAL",
  "mode": "manifest",
  "output": "D:\\HMI\\Inventory01",
  "include_languages": true,
  "reported_addresses": ["M100", "D200", "X0001"]
}
```

`gt_check` 的 `output`、`include_languages` 和 `reported_addresses` 只适用于 `mode="manifest"`。其中 `include_languages=true` 仅适用于 GTX。`mode="addresses"` 只查询地址。核对外部报告时，通过 `reported_addresses` 按原顺序提交整份地址清单，保留大小写、前导零和重复项。比较时忽略大小写及首尾空白，不展开区间。只需导出时省略该参数。传空数组等于声明报告中没有列出任何地址。完整清单覆盖全部已导出的记录，不加单页过滤或偏移。

| 输出文件 | 内容及使用方式 |
|---|---|
| `manifest.json` | 工程哈希、对象表来源、计数、类型、分组、未匹配目标、各文件 SHA-256。先核对回执 `manifest_sha256`，再核对 `files` 中各文件摘要 |
| `details.json` | 对象及嵌套子记录、地址、引用和可选共享注释的完整结构化数据 |
| `screens.csv`、`objects.csv`、`subrecords.csv` | 有记录画面、主记录和子记录。用主记录行号关联无编号对象及其状态 |
| `addresses.csv`、`navigation.csv` | 去重地址、引用次数、涉及画面，以及画面切换和调用明细 |
| `languages.csv` | 请求共享注释时生成，按组号与注释号核对唯一性 |
| `address_check.csv` | 提交地址清单时生成，列出遗漏、额外、重复的地址及报告出现次数 |

**导出是否完整看 `complete`，报告地址是否吻合另看 `address_check.match`。** 发现遗漏时，检查 `missing_count`、`extra_count` 和 `duplicate_count`。后者按超出首次出现的次数计数。长差异以文件为准。CSV 为 UTF-8 BOM，可能触发表格公式的前缀加单引号，原值保存在 `details.json`。这些 CSV 用于查看明细，`gt_design_verify` 需要原厂全字段导出表。

- `counts.objects` 是主记录数，`controls` 按非空编号统计，`subrecords` 单独计数。空画面、未导出的脚本与间接地址不在该清单的完整性承诺内。GOT1000 的 GS 读取仅覆盖可识别的字段。
- `matched_count` 和 `unmatched_count` 分别统计已匹配和未匹配的引用次数，`unmatched_targets` 统计未匹配的不同目标数，`unresolved` 是无法静态解析目标的记录数。对象表未覆盖某个目标，不能据此判定跳转失效。
- 若只需在对话中查看，`inventory` 合并返回概况、地址及引用。`kind_count` 为类型数。还可单独使用 `addresses`、`navigation`、`languages`。`text_metrics` 可指定 `language="T1"` 或 `"T2"`。`clearance`、`coverage` 需要明确 `min_gap`，可用 `baseline` 指定旧工程标识。

### 2.3 分页和长响应

`auto_page=true` 对适用的紧凑查询单次最多读取 1,000 项。`response_limited=true` 表示内联内容被压缩。可选以下一种读取方式，使用所选结果的游标。

- 读取内联记录时，保留原参数，仅更新 `offset` 为返回的 `next_offset`，直到它为空。`inventory` 的地址和引用按顶层游标同步续读。
- 读取 `result_file` 时，先核对 `result_sha256`。文件包含本次请求的未压缩页，可能还有后续页。检查文件中的 `next_offset` 和累计条数。避免把同一页的文件和内联内容重复相加。
- `file_only=true` 或 `next_args_in_file=true` 时先查文件。`response_error` 表示结果文件不可用，只读查询可分小页。不要拼接残缺的写入清单，也不要为获取文件而重放写入。

响应文件保存在 `%LOCALAPPDATA%\GTDesigner3-MCP\v07\responses`。响应、工程、清单和截图可能含工程资料，交付时只选所需文件并另存到受控目录。

## 3. 精确修改副本

`gt_modify` 是三个模式通用的入口。布局、普通属性、图形库配色和共享注释分别提交。对于支持预检的操作，先传 `dry_run=true`，核对整批 `ready`、`blockers`、原值及授权范围。只有 `ready=true` 且用户已明确授权，才向 `next_tool` 原样提交完整的 `next_args`。单项 `eligible=true` 不能替代整批判断。预检通过后仍需检查正式结果。

正式写入后保存 `project_file`、`output_project_id`、`sha256`、`task_id` 和证据路径。原件继续使用原始 `project_id`。副本的独立检查使用 `output_project_id`，勿将路径、任务号或哈希当作工程 ID。如果路径入口报告 `registration_pending=true`，文件已经发布，请按 `next_args.path` 调用 `gt_project_info` 重新登记，禁止重复写入。

### 选用正确的参数

| 工程和任务 | `gt_modify` 预检 | 需要前后图时 | `gt_compare` 复核 |
|---|---|---|---|
| GTX 普通属性 | `dry_run=true`，按需传 `auto_route=true` 或 `in_place=true`，二选一 | 预检时加 `previews=true` | 传原 `changes`，省略 `linked_states` |
| GTX、GTY 编号对象布局 | `dry_run=true`，传 `width` 和 `height` | 预检时加 `previews=true` | 传原矩形清单 |
| GTY 指定位开关联动文本 | `dry_run=true` 和 `linked_states=true` | 预检即传 `previews=true` | 传原 `changes` 和 `linked_states=true` |
| GTX 单对象图形库配色 | `dry_run=true`，单独提交 | 不接受 `previews=true` | 查看专用回执和导出差异 |
| GTX 共享注释 | 按第 3.1 节核实引用范围，无普通属性预检 | 不接受 `previews=true` | `languages=true` 单独比较 |

### 3.1 GOT2000 中文 1.410.0.3

下例演示 `gt_modify` 对同一个简单注释设置两个字段，并分别设置另一个固定画面切换开关的 OFF 与 ON 图形颜色。示例编号、颜色和目标由调用方指定，不代表任何工程的默认规则。

```json
{
  "project_id": "P_ORIGINAL",
  "dry_run": true,
  "auto_route": true,
  "previews": true,
  "changes": [
    {"screen":"B-7","id":10005,"field":"字号","before":"16","after":"18"},
    {"screen":"B-7","id":10005,"field":"文本颜色","before":"白","after":"#FFD055"},
    {"screen":"B-7","id":10008,"field":"OFF图形颜色","before":"蓝","after":"RGB(40,140,230)"},
    {"screen":"B-7","id":10008,"field":"ON图形颜色","before":"绿","after":[30,180,80]}
  ]
}
```

- **原值逐字保留。** `before` 使用对象表原文，包括颜色名称、空格和调色板编号。普通颜色的 `after` 接受 `RRGGBB`、`#RRGGBB`、`0xRRGGBB`、`RGB(r,g,b)`、`r,g,b` 或三个 0 至 255 的整数数组。GOT2000 按 RGB565 精度核验，取红、绿、蓝三个通道的高 5、6、5 位比较。保留请求值和实际回读值。例如 `#0099FF` 与 `#009BFF` 均对应 `0x04DF`。量化后相同的颜色可能无需写入。
- **原位模式。** `auto_route=true` 根据普通属性清单选路，不同时传 `in_place=true`。若已明确指定原位方式，可只传 `in_place=true`。每批 1 至 32 个属性，可跨基本画面。单个 W 窗口仅限简单注释。支持简单注释的文字色、轮廓字号、同规格点阵字体及对齐，以及已适配的固定画面切换 Rect_12 开关的 ON/OFF 图形颜色和边框色。保留显示及坐标工具栏。重复字段、目标身份不唯一或混合执行方式会被拦截。
- **组方式。** 每批最多 160 项，同一对象仅一次。`图形颜色` 与 `OFF图形颜色` 采用不同的写入方式，不能混批。组方式要求原厂内部编号连续。A1 SW_02 位开关的 `OFF图形库配色` 只支持单个按钮的蓝色与红色互换，ON 须为蓝色，先核对 `palette_change`。不得自行将 RGB 要求换成预设色。
- **共享注释。** `shared=true` 单独提交 `group`、`number`、`field`、`old`、`value`，影响全部关联对象。语言列使用实际的 `T1`、`T2` 等名称，`Color` 新值须为大写 `#RRGGBB`。此入口不接受普通属性预检或合并截图。先核对原值和影响范围，写入后用 `gt_compare(languages=true)` 单独对比，并补做原厂画面检查。

Full 模式也可用 `gt_gtx_patch`。预检时传 `path`、`expected_sha256`、`changes`、`dry_run=true` 和对应的 `in_place`、`previews`、警告参数，省略 `output`。正式调用保留相同工程版本、操作与授权参数，改为 `dry_run=false` 并指定未使用的新输出目录。已有 `gt_modify` 写入结果时不要再调用此入口执行同一修改。

#### 参数被拒时如何定位

对 `gt_modify`、`gt_gtx_patch`、`gt_compare` 和 `gt_design_verify` 可识别的清单参数错误，服务优先返回一条相关诊断。`field` 使用从 0 开始的清单序号。例如将本节示例第 2 项的 `after` 错填为 `RGB(256,0,0)`，预检拒绝的关键字段如下。此处仅演示返回格式。

```json
{
  "ok": false,
  "error_code": "INVALID_COLOR",
  "stage": "input_validation",
  "field": "changes[1].after",
  "channel": "R",
  "actual": 256,
  "minimum": 0,
  "maximum": 255,
  "dry_run": true,
  "ready": false,
  "dispatched": false,
  "write_attempted": false,
  "retryable": false
}
```

- `INVALID_COLOR` 表示颜色输入格式或数值不合规。能定位到具体通道时，回执包含通道、实际值和范围。不要把 256 自动改成 255。
- `INVALID_INPUT` 也可能表示原位清单重复指定同一画面、编号和字段。例如 `field="changes[1].field"`、`conflicts_with="changes[0].field"` 指第二项与第一项冲突。应先确认唯一目标值，不能擅自取最后一项。
- 明确收到 `stage="input_validation"`、`dispatched=false` 和 `write_attempted=false` 时，本次请求在派发前被拒，未尝试写入。缺少这些标记时，不能仅凭错误码判定写入状态。保存首次回执，按第 5 节复查，禁止自动改参或重放。

#### 警告与预检证据

GTX 属性修改默认拦截警告。`authorization_required` 只提示可能适用的授权条件。核对实际警告并取得明确授权后，按允许的最小范围重新预检。

| 参数 | 适用范围 |
|---|---|
| `allow_existing=true` | 非目标画面原有的 GT_W00001 越界、GT_W00002 触控重叠，前后检查须一致 |
| `allow_unrelated=true` | 还须启用原位方式和 `allow_existing`。仅额外允许目标画面上其他有编号对象的既有越界，逐条核实对象编号、类型和坐标 |

不得借此放行目标对象自身问题、目标页无编号或归属不清的越界、目标页触控重叠、未知类型、新增问题或原厂错误。不要把属性预检的授权参数用于布局和 GTY。

当 `gt_modify` 或 Full 的 `gt_gtx_patch` 返回 `dry_run=true`、`ready=false`，且 `blockers` 包含 `CHECK_BLOCKED` 时，先看 `check_evidence.available`。

1. 为 `true` 时，按 `check_evidence.csv` 读取原厂 `check.csv`，用 `sha256` 校验该文件。将 `source_sha256` 与本次工程哈希核对。`summary_file` 指向同目录的 `summary.json`，内含 `call_id` 和目标画面 `targets`。默认目录为 `%LOCALAPPDATA%\GTDesigner3-MCP\v07\preflight\<call_id>`。
2. 核对 `errors`、`warnings`、`target_errors`、`target_warnings` 和 `by_code`。`other` 汇总两种已知警告之外的代码，具体内容见原厂表。`allow_existing_eligible=true` 只说明现有警告符合相应范围，仍需取得授权后重新预检。
3. 为 `false` 时查看 `reason`。原厂表缺失、损坏或无法保存时，保持阻断。禁止凭几何检查、警告总数或历史报告替代本次原厂明细放行。其他类型的输入拒绝或阻断可能没有 `check_evidence`。

原位预检可能返回 `prepared=true` 和 `prepared_ttl_seconds`。同一服务进程临时保留最近一份可复用的原件证据，当前上限 24 MiB、120 秒，仅使用一次。要复用，请保持路径、源哈希、清单与顺序、执行方式、截图和警告参数一致。过期、进程重启或参数变化会使证据无法复用。正式结果看 `preflight_reused`。复用时仍核对源文件版本、原始记录、图片、共享表、原厂检查和冷重开结果。

同一对象的多项原位属性会合并处理。`property_dialogs` 表示实际处理的属性框数量，一个属性框可修改多个字段。`detail` 指向的结果中可查 `interaction_ms` 和分阶段耗时。评估速度时应同时计入预检与写入，避免把提前取得的证据当作节省的全部时间。

### 3.2 矩形布局

`gt_modify` 支持 GTX、GTY 的编号对象布局，单批 1 至 160 项。`width`、`height` 使用原厂实际逻辑画布尺寸，各为 1 至 8192。矩形格式为 `[x,y,宽,高]`。GTX 单个 W 窗口单独提交，使用窗口自身尺寸。GTY 仅支持基本画面。下面以包内 GOT3000 样例为例，执行前先核实编号和原矩形。

```json
{
  "project_id": "P_ORIGINAL",
  "dry_run": true,
  "previews": true,
  "width": 1920,
  "height": 1080,
  "changes": [
    {"screen":"B-2","id":10000,"before":[82,82,129,65],"after":[102,82,129,65]}
  ]
}
```

布局预检只核对静态矩形和选取条件。正式操作才进行保存、冷重开和原厂检查。合并截图每批最多 64 个不同目标画面，结果目录包含 `before_preview`、`preview`、对象表和检查表。未合并截图的布局默认生成独立工程和任务回执。Full 的 `gt_gtx_batch_layout` 在 `previews=true` 时须指定未使用的无扩展名输出目录，否则指定新工程文件名。

#### 合并截图与逐页校验

1. 对支持合并截图的 `gt_modify` 请求，在预检时传 `previews=true`。检查 `preview_plan.supported`、`requested` 和 `screens`。`screens` 按不同目标画面计数。未请求截图时，提示只说明用法，服务不会自动增加截图操作。
2. 核实 `ready=true` 和授权范围后，正式提交预检给出的完整 `next_args`。在成功回执中看 `before_preview`、`preview` 与 `preview_evidence`。`pairs` 是前后图对数，`file` 指向 `differences.json`，`key` 为 `preview_pairs`。已有有效前后图时无需再次调用 `gt_preview`。历史回执可能只有原截图路径，不能为补齐新版字段而重新写入。
3. 按 `screen` 匹配每一对图。`before.file` 与 `after.file` 以 `differences.json` 所在目录为基准，例如 `before_preview/B-7.png`、`preview/B-7.png`。分别核对 `before.sha256` 与 `after.sha256`，`size` 给出两张图共有的像素宽高。Full 的路径入口可直接检查输出目录的 `differences.json`。
4. 服务校验 PNG 文件和前后尺寸。`visual_verified=false` 表示仍需调用方检查可见变化。截图哈希不同可能来自时钟等动态区域，不能据此断言目标属性已修改。若历史回执缺少配对清单，先查原有文件，不重复执行写入。

### 3.3 GOT3000 中文 1.411.0.0

包内原始 `samples/Sample3000.GTY` 保留用于布局和属性回读。验证可见文字时使用 [Sample3000Visible.GTY](samples/Sample3000Visible.GTY)，其 B-2 位开关含 `TEST` 标签。Lite 可直接注册该样例路径。Standard、Full 也可调用 `gt_project_sample` 创建离线测试副本。

```json
{"output":"D:\\HMI\\VisibleTest.GTY","visible_label":true}
```

用该副本返回的 `output_project_id` 作为以下操作的原工程 ID。两个样例均仅用于离线验证，禁止下载到实体设备。

1. 预检合并获取原厂 PNG。如已单独预览，可复用同版本回执。用 `gt_screen_read` 核实按钮名称、监视软元件和直接标签。按钮名称与编辑器叠加的地址文字不能证明标签可见。
2. 获得明确的双状态修改授权后，用 `gt_modify` 提交下列预检。原色保留 `#`。正式调用使用预检返回的 `next_args`。

```json
{
  "project_id": "P_ORIGINAL",
  "dry_run": true,
  "previews": true,
  "linked_states": true,
  "changes": [
    {"screen":"B-2","id":10000,"field":"字号","before":"16","after":"20"},
    {"screen":"B-2","id":10000,"field":"文本颜色","before":"#FFFFFF","after":"FFD055"}
  ]
}
```

3. 在写入回执的 `linked_readback` 中分别核对 OFF、ON 的 `font`、`size`、`color` 和 `label_fields`。空的 `label_fields` 表示没有导出非空直接标签。`visual_verified=false` 表示服务未核验实际像素。从回执找到前后图，检查前后两张 PNG 的按钮区域。静态截图只能证明截图呈现的状态。

此路径限基本画面的原厂 SW_03 双状态点动位开关、UDP黑体、直接标签、OFF=ON 联动、两状态文字与样式相符、对象可见且矩形唯一。单批 1 至 32 个文本属性，写入前后均要求零错误零警告。单独改文本色时，服务在未保存的属性框内临时切换字号再恢复，并在冷重开后对照原字号与全部导出字段。属性清单支持 `previews=true`，不能混入布局。GTY 按钮填充色、独立 ON/OFF 修改及窗口布局暂未开放。

GOT1000 沿用原有 GTW 能力，可按第 2 节查看可识别的导出字段。`gt_modify` 不接受 GTW。需要该系列的专项操作时，先检查 Standard 或 Full 的 `gt_project_*` 工具和相应限制。

## 4. 独立核验与交付

### 4.1 用原修改清单核验

三个模式都能调用 `gt_compare`。下面接续第 3.3 节。`original_id` 填写修改前的工程 ID，`modified_id` 填写正式写入返回的 `output_project_id`。`changes` 直接复用原计划，切勿从实际差异反推计划。

```json
{
  "original_id": "P_ORIGINAL",
  "modified_id": "P_COPY",
  "linked_states": true,
  "changes": [
    {"screen":"B-2","id":10000,"field":"字号","before":"16","after":"20"},
    {"screen":"B-2","id":10000,"field":"文本颜色","before":"#FFFFFF","after":"FFD055"}
  ]
}
```

- 支持矩形布局、GTX 可导出的文字和颜色属性及开关 OFF、ON 状态属性、GTY 联动文本。仅 GTY 联动文本传 `linked_states=true`。布局与属性分开核验。重复字段会被拒绝，同一对象的 `OFF图形颜色` 和 `图形颜色` 指向同一字段。水平和垂直对齐需查看原厂原生记录，不能仅凭对象表核验。
- 同时确认 `plan_status="matched"`、`plan_matched=true` 和 `review_required=false` 后，才可判定导出字段符合清单。核对 `planned_changes`、`actual_changes`、`unchanged_count`。例如两个 RGB 值按 RGB565 量化后相同，实际变更可能为零。原值不符、漏改或计划外变化可直接报错。
- 不传 `changes` 时返回对象字段差异和窗口引用变化。另传 `languages=true` 可单独比较两份 GTX 共享注释表，此时省略 `changes` 和 `linked_states`。对比结果较长时按第 2.3 节继续读取。
- Full 模式可用 `gt_design_verify` 离线检查两份表。将上例的 `original_id`、`modified_id` 替换为 `original`、`modified`，值分别为两份表头相同的原厂全部画面、全字段对象 CSV 路径，列数为 106 或 109。`screens` 可选，须覆盖清单全部画面。省略清单时沿用原规则，仅允许所选画面的简单注释文本颜色与开关主记录图形填充色变化。`manifest` 目录中的 `objects.csv` 不适用。

### 4.2 核对写入回执

| `verification` | 含义与处理 |
|---|---|
| `verified` | 规定的工程核验已完成。继续核对 `delivery_ready=true`、计划与实际变化及原厂检查 |
| `review_required` | 尚有疑点。保留副本供分析，查 `detail` 和 `review_count` |
| `blocked` | 存在明确阻断项，停止交付 |
| `failed` | 执行失败或中断，检查任务号、阶段与错误码 |
| `incomplete` | 缺少证据或操作范围不含完整原厂核验，补充复核 |

1. `ok=true` 只说明调用成功。交付前须确认写入回执 `verification="verified"` 和 `delivery_ready=true`，复核源文件与副本哈希、冷重开、原厂检查、非预期字段和用户指定的保护项。旧回执缺少证据时按 `incomplete` 处理。
2. 查看 `detail` 和目录模式的 `differences.json`。后者保留清单、逐行差异、核验证据、比较基准与哈希。嵌套状态可能合并为一条差异，导出差异行数和修改属性数可以不同。原位写入还需核对对象表未覆盖的原生字段。
3. GTX 原位写入遇到窗口尺寸在 `1×1` 与正常值之间变化时，先检查是否在同一原件跨环境导出时复现。若有 `station_source.csv`，按 `differences.json` 的 `baseline` 使用它与 `after/objects.csv` 做同环境复核，保留原始 `before/objects.csv`。结合 `verified.window_evidence`、`window_sizes_confirmed` 和前后原厂窗口 PNG 尺寸逐项核实。单凭两张表不能消除疑点。仍有 `review_required=true` 时不得判定通过。
4. 按第 5 节对副本做新一轮原厂检查。将原厂检查、静态预览、仿真、下载与现场验证分别记录。导出字段吻合无法证明未导出的脚本、PLC 联锁或现场触控正确。视觉设计、业务判断、面向读者的报告及最终交付决定由调用方负责。

## 5. 刷新原厂检查与排错

### 5.1 区分新检查与历史回执

需要独立复查时调用 `gt_check`，示例中的 `P_COPY` 使用正式写入返回的副本 ID。

```json
{"project_id":"P_COPY","mode":"native","refresh":true}
```

`refresh=true` 用于在上次检查成功后另启一次原厂检查。旧任务回执保留，可按原任务号查看。后续普通请求沿用最新任务。该参数适用于 `native` 或带 `include_native=true` 的 `manifest`，不能与 `resume=true` 合用，不能刷新预览或写入，也不能重置失败恢复次数。用 `gt_task` 传 `{"task_id":"T_TASK"}` 可查询任务，确需取消运行中任务时另加 `cancel=true`。

| `cache_source` | 结果来源 |
|---|---|
| `execution` | 本次执行，继续核对最终状态和原厂报告 |
| `receipt` | 已有任务回执，不能计作新检查 |
| `task_lookup` | 按任务号查询已有结果 |
| `running` | 任务仍在运行，稍后按任务号查询 |

用 `completed_utc` 与 `cache_age_seconds` 确认完成时间与回执年龄。`current_call_ms` 为本次调用耗时，`task_elapsed_seconds` 为原任务耗时。读取 `summary` 或 `manifest` 时可查 `object_table_origin`、`object_table_sha256`、`object_table_age_seconds`。共享注释缓存另看 `language_cache_hit`。

### 5.2 使用同一进程的计时快照

**开始时**，调用 `gt_status` 并保存 `timing_summary.session` 和 `timing_summary.snapshot_id`。

```json
{"timings":true}
```

**结束时**，仍调用 `gt_status`，将示例占位符替换为起始快照的完整标识。`timing_since` 必须与 `timings=true` 一起使用。

```json
{"timings":true,"timing_since":"<起始快照的 snapshot_id>"}
```

先看顶层 `ok` 确认服务状态，再看 `timing_delta.ok` 确认差值可用。`timing_summary`、`timings` 和 `check_timings` 仍表示进程累计统计。区间统计单独读取。

| 返回字段 | 使用方法 |
|---|---|
| `timing_delta.summary` | `calls` 和 `total_ms` 为该区间已完成的调用次数与累计毫秒数。包含起始状态查询，排除本次结束查询 |
| `timing_delta.tools` | 按工具细分本区间的计数和累计时间。未发生调用的工具省略 |
| `timing_delta.checks` | 按 `gt_check` 模式细分。已计入该工具耗时，不能重复相加 |
| `failures` | 等于 `input_rejections` 加 `execution_failures`。后者涵盖其他工具错误，不能直接当作原厂执行失败次数 |
| `cached_failures`、`failed_task_lookups` | 分别计数复用失败回执和按任务号查到失败状态，均不重复计入 `failures` |
| `replays`、`limited` | 成功复用历史回执次数、响应压缩次数。原位证据复用另看 `preflight_reused` |

例如同一原厂任务执行失败一次，随后读取一次失败回执，再通过 `gt_task` 查到同一失败状态。三次响应均可能为 `ok=false`，本例的 `execution_failures`、`cached_failures`、`failed_task_lookups` 各为 1。不要为核实计数而重复失败请求。

- 每个进程保留最近 32 份快照。若 `timing_delta.error_code="TIMING_SNAPSHOT_UNAVAILABLE"`，`different_session` 表示进程不匹配，`expired_or_unknown` 表示标识已过期或未知。此时没有区间差值。用本次返回的新 `snapshot_id` 作为后续起点，勿跨进程相减。
- `max_ms` 是累计分组的单次峰值，区间内不计算峰值差。快照覆盖进程中所有客户端的已完成调用。并发时累计时间可超过实际等待时间，其他客户端共用服务时不能精确归因。分别记录客户端界面时长与人工等待，未测得的部分标为未知。
- 若 `response_limited=true`，按第 2.3 节读取 `result_file` 中的完整分项。重复查询会产生新的快照和计时。

如需本地诊断，可在启动服务前设置 `GT_MCP_DIAGNOSTICS=1`，重连后检查 `%LOCALAPPDATA%\GTDesigner3-MCP\diagnostics`。默认关闭，启用后每进程日志约上限 1 MiB。排查结束后移除该变量并重连。

### 5.3 定位原厂 CSV 导出故障

原厂导出流程会检查选项菜单、另存为窗口及其控件、CSV 文件类型、目标路径和文件是否完成写入。收到 `csv_failure` 时，记录表类型和步骤。例如下面的响应片段表示对象表导出停在另存为窗口。

```json
{"csv_failure":{"table":"objects","step":"save_dialog"}}
```

- `table` 可为 `objects`（对象表）、`screens`（画面表）或 `check`（原厂检查表）。
- `step` 可为 `settings`（检查设置）、`menu`（选项菜单）、`save_dialog`（另存为窗口）、`save_path`（文件名及路径）、`save_confirm`（保存确认）或 `file_ready`（等待文件可读）。
- 这些步骤定位的是 CSV 导出过程。要判断工程是否已保存，还须查看原任务状态和副本证据。保留 `message`、`call_id`、`task_id` 及 `stage`，不要连续刷新、改名重试或切换到前台。

### 5.4 其他故障处理

| 现象 | 处理 |
|---|---|
| `UNKNOWN_PROJECT` 或 `STALE_PROJECT` | 按真实磁盘路径重新注册，核对新哈希和对象原值，重新预检 |
| `startup_phase=window` | 新版 `startup_wait` 记录最后一次等待的条件。`file_owner` 为文件占用者，`main_window` 为唯一主窗口，`project_title` 为副本标题匹配，`window_enabled` 为窗口可用，`active_page` 为活动画面。这些条件只用于排查，不能单独证明超时根因或写入状态 |
| 只读 `gt_preview` 或 `gt_check` 的 `native` 模式返回 `EDITOR_START_TIMEOUT` | 仅在 `retryable=true` 时等待 `retry_after_ms` 毫秒，再按 `next_tool`、`next_args` 显式恢复一次。连续失败两次后停止，检查隔离环境，冷却 10 分钟 |
| 写入返回 `BUSY` | 仅在确认 `dispatched=false` 且允许恢复时，按提示等待并用相同参数显式恢复 |
| 隔离进程未退出、写入中断或输出已存在 | 先用 `gt_task` 核对原任务、输出及哈希。禁止覆盖、改用其他入口重放或自动退回前台 |

保留版本、模式、任务号、`call_id`、`stage` 和 `error_code` 便于定位。需要复查安装时，在安装目录运行以下命令。自检通过仅说明离线自检项目通过。

```powershell
.\.venv\Scripts\python.exe -B -X utf8 selftest.py
```
