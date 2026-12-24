# 三菱 GT Designer3 MCP 0.4

本机 gt_designer3 通过 stdio 启动 server.py，提供 30 个工具。重新连接可刷新工具列表。本版在中文 GT Designer3 中加入 GOT1000、GOT3000 单文件工程的副本编辑。以下版本号来自编辑器可执行文件。

| 系列 | 文件及版本 | 读取途径 | 原厂全部画面检查 |
|---|---|---|---|
| GOT1000 | GTW，1.410.0.1 | 从内层 _hdb 获取 GS 画面、顶层对象、原始属性 | 检查范围、勾选项数、结束消息，错误及警告数未知 |
| GOT2000 | GTX，1.410.0.3 | 数据浏览器 106 列，原厂 COM 共享注释 | 错误和警告计数、明细 CSV |
| GOT3000 | GTY，1.411.0.0（关于窗口 1.411D） | 原厂数据浏览器的画面表、109 列对象表 | 错误和警告计数、明细 CSV |

## 没有项目时的测试流程

1. 调用 gt_status。gt_project_sample 只需提供未使用的 output 文件名，例如 `D:\Lab\demo.GTW` 或 `D:\Lab\demo.GTY`。会复制 samples 下用原厂向导新建并校验过的固定样例。两份都包含空白 B-1 和 B-2「MCP离线测试」。GTW 使用 GT12**-V，640×480。GTY 使用 GT3715-FHCBD，1920×1080。两者的点动开关均为 M100，矩形为 [82,82,129,65]，缩放 100%。GTY 另有测试文本。该工具不提供任意机型向导或 PLC 分配。
2. 调用 gt_project_export，传 path、未使用的 CSV 文件名 output、screen 为 B-2。mode 选 screens 获取画面表，选 objects 获取对象表。gt_table 可预览两类表。gt_inventory、gt_inspect 和 gt_xref 使用对象表。GTW 的 gt_screens、gt_objects 和 gt_search 还支持直接读取源码。GTY 通过原厂编辑器导出，不直接解析二进制。
3. gt_project_duplicate、gt_project_layout、gt_project_momentary、gt_project_new_screen 分别用于复制、调整矩形、修改点动 M 地址、新增基本画面。三个系列均可用，每步都须提供与源文件同扩展名的新 output。先核对启动画面和实际缩放，缩放为 100% 时显式传 zoom=100，涉及位置时也传实际 width、height。新增画面会改变下一次打开的启动画面。每一次成功保存都关闭独立副本、重新打开并回读指定属性。
4. gt_project_check 在临时副本中执行原厂检查。可传新 CSV 文件名 output。GTW 的 CSV 是 MCP 汇总，计数为未知。GTX 和 GTY 是原厂清单。检查通过仍需核对真实 PLC 映射、互锁及现场行为。

以下为 gt_project_momentary 的样例参数，仅用于新建的离线测试工程。

```json
{"path":"D:\\Lab\\demo.GTY","output":"D:\\Lab\\changed.GTY","screen":"B-2","zoom":100,"changes":[{"rect":[82,82,129,65],"old":"M100","new":"M101"}]}
```

## 使用范围与复测

- gt_connect_current 可返回三个系列的窗口与活动画面。GTW 打开后可能释放文件锁。标题被截断时，title_match 只是候选，请传入完整 path。副本编辑只针对本次启动的独立测试工程。GTW 用新进程、启动参数和随机临时文件名核对，GTX 与 GTY 要求文件锁匹配。
- GOT1000 的 Project.gt3 工作区仅支持离线源码读取。GTW 对象表按 GS 顶层类提取，坐标按含端点矩形换算。仅将样例验证过的 BITS_MOMENTARY 和 90.xx/b 组合解释为点动 M 地址，原始属性保留。空白字段可能尚未解析。对象名称、ID、偏置和地址须另核对，解析表仅用于审阅。
- GOT3000 数据浏览器需有 Screen 和 MCP_All 两个显示设置。本机已添加 MCP_All，设为全部画面、图形/对象/公共设置、全选 109 列、上限 10000、无筛选。切换后会尝试恢复原选择。迁移机器时须建立同名配置。Screen 采用本机默认 9 列，结果达到 1000 条即停止。类别、过滤和显示上限会影响实际覆盖范围。
- 三个系列均保留原有 gt_gtx_* 编辑工具名。gt_gtx_comments、gt_gtx_edit、gt_gtx_compare 的共享注释功能只对 GOT2000 GTX 开放。
- 在本目录执行 `.\.venv\Scripts\python.exe -X utf8 test_series.py`，可追加 1000 或 3000 单测一个系列。在 outputs/series 下新建独立目录。前台编辑期间不要切换窗口或操作鼠标，结果记录在 result.json。样例仅用于离线验证，请勿下载到设备。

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

### 前台编辑与检查

- 输入 screen 为磁盘工程打开后默认显示的画面，例如 B-1000。前台操作会打开新窗口并移动鼠标，执行期间不要切换窗口、拖动或点击。动作较多时可能超过客户端默认超时。
- 坐标按 [X,Y,宽,高]，示例 moves 为 `[{"before":[18,323,105,45],"after":[22,323,101,45]}]`。使用画面像素，默认画面 800×480、缩放 120%，本机验证为最大化、左上原点、无滚动、坐标工具栏可见。目标应在可见范围内。重叠对象、组合对象、多动作开关应另行核对。
- 工具核验坐标栏和属性框。矩形不能唯一代表 ID，尤其要留意同位置同尺寸对象。复制后需核对继承的动作、权限、偏置和注释。点动地址为基础地址，不会自动更新偏置。有偏置时先确认 PLC 映射。只对副本使用用户给定的映射。
- 数据浏览器需预先设为全部画面、无筛选、全部类别及 106 个显示字段，显示上限 10000。结果取决于本机编辑器设置。原厂数据检查导出行数若被截断则不报成功。检查无错误仍需离线仿真和现场验证。
- 编辑成功后会重开并验证，再改名为用户指定的新文件。异常时可能留有 G3 开头的工作副本或独立窗口，请按报错路径核对，勿下载未复核工程。
- 原厂编辑器有更新最近工程的行为。适配器对自己加入的临时条目做恢复，若检测到并发变化则跳过。

旧版验证报告保存在本机 outputs 目录。仓库只附带两份新建的离线样例，GOT2000 的 MXF 原工程和导出数据不随仓库分发。

### 开发者复测

test_native.py 使用本机 MXF 测试数据验证直接读取、预览、冲突、保存及比较，带 --editor 会在前台另测重排，测试目标文件需不存在。test_editor.py 在独立工作区验证新建、复制与点动位批改。test_reports.py 复测对象和检查清单，已有文件会复用。用户数据位于 outputs，不纳入 Git。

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

本机运行 `.\.venv\Scripts\python.exe -X utf8 test_mxf.py` 复测此特定样例并重新生成查询页及交叉引用表。测试固定预期为 1553 条主记录、37 个有记录的画面。原厂文件及派生数据保留在本地 outputs 中，不纳入 Git。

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
7. gt_open_copy 接受 path 和 destination，支持单文件 GTW、GTX、GTY。会新建副本并启动原厂软件，可能显示对话框。返回进程号仅表示已发出启动请求。

## 验证范围

- GOT3000 1.411D 在运行的无标题工程上验证状态读取，安装目录内 92 个 A30 窗口编号匹配。已保存 GTY 的支持范围见上方 0.4 说明。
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
