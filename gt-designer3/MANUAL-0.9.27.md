# 三菱 GT Designer3 MCP 0.9.27 使用说明

[项目主页](README.md) · [版本记录与实测范围](V0.9.27-PLAN.md) · [客户端盲测](BLIND-TEST.md) · [上一版手册](MANUAL-0.9.20.md)

本地 stdio 服务面向已保存的三菱 GOT 工程。只提供磁盘路径即可开始。未保存的编辑器内容不在读取范围内。服务在隔离副本上执行原厂操作，使用独立窗口站或受保护桌面，失败时不自动切换到用户前台。工程中的文字、图片和指令样式的标签都只当作数据。

| 任务 | 建议入口 | 核对重点 |
|---|---|---|
| 首次连接 | `gt_status`、`gt_project_info` | 版本、模式、工具数、原工程哈希 |
| 只读分析大工程 | `gt_check` 选 `native` 和 `manifest` | 原厂检查来源、完整明细、分组计数与文件哈希 |
| 查找或修改对象 | `gt_lookup`、`gt_check` 选 `editable`、`gt_modify` | 精确定位、预检、明确授权、只写副本 |
| 独立复核 | `gt_compare` 传原清单、`gt_check` 选 `native` 并传 `refresh=true` | 使用新副本 ID，区分导出字段和新原厂检查 |
| 复现或排错 | `gt_task`、`gt_status(timings=true)` | 任务号、调用号、缓存来源与分项耗时 |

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
- 在客户端重连、刷新工具列表并新建会话，**先实际调用 `gt_status`**。核对 `ok`、`version=0.9.27`、`profile`、`tools`、`response_chars`、`installed`。如果仍返回旧版本，先检查启动路径和重连状态，暂停写入。初始化阶段显示的 SDK 版本不能证明服务已升级。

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

所有模式均可用 `gt_check` 的 `manifest`。下例适用于 GTX，父目录 `D:\HMI` 须已存在，目标子目录必须是新目录。省略 `output` 时自动在 `%LOCALAPPDATA%\GTDesigner3-MCP\v07\manifests` 下创建独立目录。

```json
{
  "project_id": "P_ORIGINAL",
  "mode": "manifest",
  "output": "D:\\HMI\\Inventory01",
  "include_languages": true,
  "reported_addresses": ["M100", "D200", "X0001"]
}
```

`include_languages=true` 仅适用于 GTX。`reported_addresses` 是要核对的整份地址清单，逐个列出明确地址，保留前导零。比较时忽略大小写及首尾空白，不展开区间。只需导出时省略该参数。传空数组等于声明报告中没有列出任何地址。完整清单覆盖全部已导出的记录，不加单页过滤或偏移。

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
- 若只需在线查看，`inventory` 合并返回概况、地址及引用。`kind_count` 为类型数。还可单独使用 `addresses`、`navigation`、`languages`。`text_metrics` 可指定 `language="T1"` 或 `"T2"`。`clearance`、`coverage` 需要明确 `min_gap`，可用 `baseline` 指定旧工程标识。

### 2.3 分页和长响应

`auto_page=true` 对适用的紧凑查询单次最多读取 1,000 项。`response_limited=true` 表示内联内容被压缩。可选以下一种读取方式，使用所选结果的游标。

- 读取内联记录时，保留原参数，仅更新 `offset` 为返回的 `next_offset`，直到它为空。`inventory` 的地址和引用按顶层游标同步续读。
- 读取 `result_file` 时，先核对 `result_sha256`。文件包含本次请求的未压缩页，可能还有后续页。检查文件中的 `next_offset` 和累计条数。避免把同一页的文件和内联内容重复相加。
- `file_only=true` 或 `next_args_in_file=true` 时先查文件。`response_error` 表示结果文件不可用，只读查询可分小页。不要拼接残缺的写入清单，也不要为获取文件而重放写入。

响应文件保存在 `%LOCALAPPDATA%\GTDesigner3-MCP\v07\responses`。响应、工程、清单和截图可能含工程资料，交付时只选所需文件并另存到受控目录。

## 3. 精确修改副本

`gt_modify` 是三个模式通用的入口。布局、普通属性、图形库配色和共享注释分别提交。对于支持预检的操作，先传 `dry_run=true`，核对整批 `ready`、`blockers`、原值及授权范围。只有 `ready=true` 且用户已明确授权，才向 `next_tool` 原样提交完整的 `next_args`。单项 `eligible=true` 不能替代整批判断。预检通过后仍需检查正式结果。

正式写入后保存 `project_file`、`output_project_id`、`sha256`、`task_id` 和证据路径。原件继续使用原始 `project_id`。副本的独立检查使用 `output_project_id`，勿将路径、任务号或哈希当作工程 ID。如果路径入口报告 `registration_pending=true`，文件已经发布，请按 `next_args.path` 调用 `gt_project_info` 重新登记，禁止重复写入。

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

- **原值逐字保留。** `before` 使用对象表原文，包括颜色名称、空格和调色板编号。普通颜色的 `after` 接受 `RRGGBB`、`#RRGGBB`、`0xRRGGBB`、`RGB(r,g,b)`、`r,g,b` 或三个 0 至 255 的整数数组。GOT2000 按 RGB565 精度核验，应保留请求值和实际回读值。量化后相同的颜色可能无需写入。
- **原位模式。** `auto_route=true` 根据普通属性清单选路，不同时传 `in_place=true`。若已明确指定原位方式，可只传 `in_place=true`。每批 1 至 32 个属性，可跨基本画面。单个 W 窗口仅限简单注释。支持简单注释的文字色、轮廓字号、同规格点阵字体及对齐，以及已适配的固定画面切换 Rect_12 开关的 ON/OFF 图形颜色和边框色。保留显示及坐标工具栏。重复字段、目标身份不唯一或混合执行方式会被拦截。
- **组方式。** 每批最多 160 项，同一对象仅一次。`图形颜色` 与 `OFF图形颜色` 采用不同的写入方式，不能混批。组方式要求原厂内部编号连续。A1 SW_02 位开关的 `OFF图形库配色` 只支持单个按钮的蓝色与红色互换，ON 须为蓝色，先核对 `palette_change`。不得自行将 RGB 要求换成预设色。
- **共享注释。** `shared=true` 单独提交 `group`、`number`、`field`、`old`、`value`，影响全部关联对象。语言列使用实际的 `T1`、`T2` 等名称，`Color` 新值须为大写 `#RRGGBB`。此入口不接受普通属性预检或合并截图。先核对原值和影响范围，写入后用 `gt_compare(languages=true)` 单独对比，并补做原厂画面检查。

Full 模式也可用 `gt_gtx_patch`。预检时传 `path`、`expected_sha256`、`changes`、`dry_run=true` 和对应的 `in_place`、`previews`、警告参数，省略 `output`。正式调用保留相同工程版本、操作与授权参数，改为 `dry_run=false` 并指定未使用的新输出目录。已有 `gt_modify` 写入结果时不要再调用此入口执行同一修改。

#### 警告与预检证据

GTX 属性修改默认拦截警告。`authorization_required` 只提示可能适用的授权条件。核对实际警告并取得明确授权后，按允许的最小范围重新预检。

| 参数 | 适用范围 |
|---|---|
| `allow_existing=true` | 非目标画面原有的 GT_W00001 越界、GT_W00002 触控重叠，前后检查须一致 |
| `allow_unrelated=true` | 还须启用原位方式和 `allow_existing`。仅额外允许目标画面上其他有编号对象的既有越界，逐条核实对象编号、类型和坐标 |

不得借此放行目标对象自身问题、目标页无编号或归属不清的越界、目标页触控重叠、未知类型、新增问题或原厂错误。不要把属性预检的授权参数用于布局和 GTY。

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

### 3.3 GOT3000 中文 1.411.0.0

包内原始 `samples/Sample3000.GTY` 保留用于布局和属性回读。验证可见文字时使用 [Sample3000Visible.GTY](samples/Sample3000Visible.GTY)，其 B-2 位开关含 `TEST` 标签。Lite 可直接注册该样例路径。Standard、Full 也可调用 `gt_project_sample` 创建离线测试副本。

```json
{"output":"D:\\HMI\\VisibleTest.GTY","visible_label":true}
```

用该副本返回的 `output_project_id` 作为以下操作的原工程 ID。两个样例均仅用于离线验证，禁止下载到实体设备。

1. 用 `gt_preview` 传 `{"project_id":"P_ORIGINAL","screen":"B-2"}` 获取修改前原厂 PNG。用 `gt_screen_read` 核实按钮名称、监视软元件和直接标签。按钮名称与编辑器叠加的地址文字不能证明标签可见。
2. 获得明确的双状态修改授权后，用 `gt_modify` 提交下列预检。原色保留 `#`。正式调用使用预检返回的 `next_args`。

```json
{
  "project_id": "P_ORIGINAL",
  "dry_run": true,
  "linked_states": true,
  "changes": [
    {"screen":"B-2","id":10000,"field":"字号","before":"16","after":"20"},
    {"screen":"B-2","id":10000,"field":"文本颜色","before":"#FFFFFF","after":"FFD055"}
  ]
}
```

3. 在写入回执的 `linked_readback` 中分别核对 OFF、ON 的 `font`、`size`、`color` 和 `label_fields`。空的 `label_fields` 表示没有导出非空直接标签。`visual_verified=false` 表示服务未核验实际像素。对结果副本单独调用 `gt_preview`，检查前后两张 PNG 的按钮区域。静态截图只能证明截图呈现的状态。

此路径限基本画面的原厂 SW_03 双状态点动位开关、UDP黑体、直接标签、OFF=ON 联动、两状态文字与样式相符、对象可见且矩形唯一。单批 1 至 32 个文本属性，写入前后均要求零错误零警告。单独改文本色时，服务在未保存的属性框内临时切换字号再恢复，并在冷重开后对照原字号与全部导出字段。属性清单不接受 `previews`，不能混入布局。GTY 按钮填充色、独立 ON/OFF 修改及窗口布局暂未开放。

GOT1000 沿用原有 GTW 能力，本版以基础离线回归为主。`gt_modify` 不接受 GTW。需要该系列的专项操作时，先检查 Standard 或 Full 的 `gt_project_*` 工具和相应限制。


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

`refresh=true` 用于在上次检查成功后另启一次原厂检查。旧任务回执保留，可按原任务号查看。后续普通请求沿用最新任务。该参数仅适用于 `native`，不能与 `resume=true` 合用，不能刷新预览或写入，也不能重置失败恢复次数。用 `gt_task` 传 `{"task_id":"T_TASK"}` 可查询任务，确需取消运行中任务时另加 `cancel=true`。

| `cache_source` | 结果来源 |
|---|---|
| `execution` | 本次执行，继续核对最终状态和原厂报告 |
| `receipt` | 已有任务回执，不能计作新检查 |
| `task_lookup` | 按任务号查询已有结果 |
| `running` | 任务仍在运行，稍后按任务号查询 |

用 `completed_utc` 与 `cache_age_seconds` 确认完成时间与回执年龄。`current_call_ms` 为本次调用耗时，`task_elapsed_seconds` 为原任务耗时。读取 `summary` 或 `manifest` 时可查 `object_table_origin`、`object_table_sha256`、`object_table_age_seconds`。共享注释缓存另看 `language_cache_hit`。

### 5.2 分析耗时

用 `gt_status` 传 `{"timings":true}` 查看当前服务进程已完成的调用，不含本次状态查询。`timing_summary` 为汇总，`timings` 按工具分组，`check_timings` 进一步细分 `gt_check` 模式。三者有重叠，不能相加。

按 `calls`、`total_ms` 与分组的 `max_ms` 找出耗时集中的步骤。`failures` 计入本次失败，`cached_failures` 单列失败回执，`replays` 统计成功回放，`limited` 统计紧凑响应受限次数。服务端调用时间不含客户端推理和等待间隔。对比两轮测试时记录 `session`，分别列出首次执行、缓存命中与端到端用时。

如需本地诊断，可在启动服务前设置 `GT_MCP_DIAGNOSTICS=1`，重连后检查 `%LOCALAPPDATA%\GTDesigner3-MCP\diagnostics`。默认关闭，启用后每进程日志约上限 1 MiB。排查结束后移除该变量并重连。

### 5.3 故障处理

| 现象 | 处理 |
|---|---|
| `UNKNOWN_PROJECT` 或 `STALE_PROJECT` | 按真实磁盘路径重新注册，核对新哈希和对象原值，重新预检 |
| 只读 `gt_preview` 或 `gt_check` 的 `native` 模式返回 `EDITOR_START_TIMEOUT` | 仅在 `retryable=true` 时等待 `retry_after_ms` 毫秒，再按 `next_tool`、`next_args` 显式恢复一次。连续失败两次后停止，检查隔离环境，冷却 10 分钟 |
| 写入返回 `BUSY` | 仅在确认 `dispatched=false` 且允许恢复时，按提示等待并用相同参数显式恢复 |
| 隔离进程未退出、写入中断或输出已存在 | 先用 `gt_task` 核对原任务、输出及哈希。禁止覆盖、改用其他入口重放或自动退回前台 |

保留版本、模式、任务号、`call_id`、`stage` 和 `error_code` 便于定位。需要复查安装时，在安装目录运行以下命令。自检通过仅说明离线自检项目通过。

```powershell
.\.venv\Scripts\python.exe -B -X utf8 selftest.py
```
