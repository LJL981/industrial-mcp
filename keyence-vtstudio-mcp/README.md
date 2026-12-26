# keyence-vtstudio-mcp 1.5.0

Windows 本地 stdio 服务，针对 VT STUDIO Ver.8G 简体中文版 VT5 编辑器，共 15 个工具。源工程只读，只处理已保存的磁盘内容。编辑和原厂数据校验限定 VT5 8.56 简体中文界面。仅打开可信文件，隐藏桌面不能隔离恶意文件或用户级软件设置。服务不切换语言、不接管现有编辑器，不使用用户剪贴板。

## 使用

使用 Python 3.12 x64，在本目录运行 PowerShell。升级时可复用 .venv 并重新安装 requirements.txt。1.5 新增 Pillow，用于核对 PNG 原始像素。

~~~powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -X utf8 -m unittest -v
.\.venv\Scripts\python.exe -X utf8 smoke.py
~~~

客户端启动命令为本目录 .venv\Scripts\python.exe，参数依次为 -X、utf8、server.py 绝对路径。可选的 Codex 用户级注册命令如下。

~~~powershell
codex mcp add keyence-vtstudio-mcp -- (Resolve-Path .\.venv\Scripts\python.exe).Path -X utf8 (Resolve-Path .\server.py).Path
~~~

## 工具

|名称|输入|结果|
|---|---|---|
|vt_structure_list|path、page|简单基本画面的对象、组、层序和图片偏移|
|vt_structure_copy|path、expected_sha256、operation、可选 validate_only|单项结构操作，原厂重新保存并核验后另交付|
|vt_image_export|path、可选 ids|导出 UG 内可识别的原始 PNG、尺寸和校验清单|
|vt_edit_capabilities|path、可选 pages|按页和窗口导出各记录的编辑候选字段及阻止原因|
|vt_project_check|path|原厂本地全数据校验结果、画面及容量统计、校验框截图与 JSON|
|vt_edit_batch|path、expected_sha256、items、可选 validate_only|同一磁盘版本上的 1 至 20 个目标。可离线预检，正式执行整批交付一个副本|
|vt_edit_target|path、page、offset|只读返回定位记录、可改字段、原厂当前值及源哈希|
|vt_edit_copy|path、page、offset、expected_sha256、changes、可选 allow_reflow|原厂保存单个控件的修改，重开核验后返回副本和差异|
|vt_bindings|path、可选 verify_positions|全工程控件与软元件自动关联、复核清单和两份原厂交叉参考|
|vt_audit|path、可选 pages|离线导出控件标号、文本、消息和报警文本|
|vt_properties|path、page、x、y、label|原厂属性默认页及地址候选|
|vt_status|无|默认安装路径、程序文件版本，不检查授权和实际 UI 语言|
|vt_project|path|磁盘字节数、修改时间、SHA-256、LHA 头初筛|
|vt_pages|path|原厂页号下拉框的 id、name、raw、条目数及窗口标题|
|vt_capture|path、pages、view|1 至 20 个不同页号的 PNG、实际尺寸、标题、哈希及 manifest.json|

path 为绝对路径。pages 示例为 ["0","10","G0000"]，保留前导零。view 默认 canvas，截取画布可见区域，editor 截取整窗。可能显示滚动条、变量标注或局部页面。页名取自下拉框，可能为空。输出保留在用户目录 Documents\keyence-vtstudio-mcp\captures 下，每批独立目录。请按工程保密要求管理输出。

vt_pages 和 vt_capture 每次重新创建隐藏桌面和独立 TEMP，打开磁盘副本 snapshot.vfx，不读取未保存修改及外部关联文件副本。主窗口、页号或工具栏无法确认时停止，不切前台。建议串行调用，客户端超时建议 360 秒。无保存、下载或在线操作。反馈错误时请提供软件版本、语言和错误信息，避免上传客户工程。

## 1.5.0 基本画面结构操作

先调用 vt_status、vt_project。vt_structure_copy 要求 path、expected_sha256 和 operation。先传 validate_only=true 做离线预检，省略该参数或传 false 才会启动原厂。每次一项操作，使用本次磁盘文件的哈希与偏移。下一次在返回的 copy 上继续，需要重新定位。页号是十进制字符串，坐标以工程像素计。所有操作都要求 action 和 page，只传表中对应的附加字段。

|action|附加字段|作用与范围|
|---|---|---|
|page_add / page_copy|new_page、comment|从明确指定的 page 继承画面头及背景。新增为空内容页，复制保留源画面的原有对象、地址和跳转。新页号 0 至 9999 且未占用，注释最多 32 个单行 BMP 字符，可传空字符串。仅支持目录连续且不带局部及辅助窗口的源页。|
|page_delete|无|删除目录末尾的非零基本页，须另有基本页，禁止共享、带窗口及疑似被其他画面直接引用的页。请事先检查初始页、PLC 切页逻辑、间接跳转和脚本。|
|text_add|x、y、text|原厂新增一条独立文本，单行 1 至 128 个可打印 BMP 字符，采用原厂新增对象默认样式。|
|text_copy|offset、x、y|用同页已识别的独立文字记录在指定位置追加一份，保留格式。|
|text_delete|offset|删除简单画面中未分组的独立文本。|
|group / ungroup|offsets|组合 2 至 20 个层序连续的独立文本。解组时需指定同一组全部成员。仅限一级文本组。|
|layer|offset、direction|简单画面的独立文本置顶 front 或置底 back。|
|move|offsets、dx、dy|按给定的两个整数增量平移 1 至 20 项。|
|align|offsets、edge、coordinate|将 2 至 20 项的 left、right、top 或 bottom 边对齐到指定工程坐标，右边和下边计入末像素。|
|jump|offset、destination|只改已识别的直接翻页开关的目的基本页，必须是工程已有页，不更改变量或推断逻辑。|
|image_add|x、y、image_path、image_sha256|原厂导入调用方指定的可信本地静态 PNG。|
|image_replace|offset、image_path、image_sha256|仅替换简单画面最上层的单张独立图片，尺寸和坐标不变。原有图像资源必须保留。|

vt_structure_list 仅接受可以完整解析为独立文字、一级文本组和独立图片的简单基本画面。objects 按底层到顶层排列。文字偏移同 vt_audit 的 texts，图片用此处的 offset，不能用 UG 编号代替。复杂画面的文字和开关用 vt_audit 的 texts 和 controls 定位。move、align 在简单画面处理未分组文字，在复杂画面用原厂批量编辑核对已知尺寸的基本画面目标。复杂画面只检查清单内对象间新增的重叠。新增或复制对象后需按截图复核遮挡及排版。

以下只示意 operation 结构，页号和坐标必须来自调用方。

~~~json
{"action":"page_copy","page":"10","new_page":"120","comment":"工位副本"}
~~~

~~~json
{"action":"align","page":"120","offsets":[512600,512770],"edge":"top","coordinate":80}
~~~

vt_image_export 默认逐个提取可识别的 UG 内嵌 PNG，也可传 ids 限定 1 至 256 个 UG 编号。结果位于 Documents/keyence-vtstudio-mcp/images，manifest.json 按图像编号、从零开始的序号记录文件名、尺寸、原始 SHA-256 和 RGBA 像素哈希。一个 UG 可能含多个 PNG。导入时 image_path 是文件绝对路径，image_sha256 为文件 SHA-256 小写十六进制值。只接收 16 MiB 以内、宽高各不超过 4096 且能放进画面的静态 PNG。原厂可能复用已有资源或重编码。工具要求保存的 UG 能唯一关联图片且解码像素完全相同。

### 交付和检查

- route 为 staged_structure 时，在独立临时目录对已确认的 EditorC_ed4 页面目录、画面记录和 LHA 容器暂存白名单变化。原厂在私有桌面导入图片或创建文本。删页时先由原厂在单独临时副本保存仍存在的编辑视图，再检查画面内容、目录、消息、变量和既有图像资源。仅需要重新序列化时，新建并删除已确认选中的临时文字，再由 VT STUDIO 关闭保存。中间未压缩工程不会发布。原生编辑失败不会切换前台。
- route 为 native_batch 时，预检已将复杂画面平移或对齐转换为原厂属性批次。已经到位的目标不重复写入。此路径复用 vt_edit_batch 的目标和属性核对，预检与正式结果含 items。两种路径都不会自行选择素材、风格、业务地址或页面用途。
- 正式执行要求前后原厂全数据校验通过、另一进程重开、重新读取目录和画面记录、两种原厂引用及图像等校验通过。复制页按源页逐项增加引用，删除页只减去被删页引用，其他操作保持引用不变。原厂会更新部分元数据和未解析区段，无法证明所有区段等价。未做仿真或现场校验。
- 仅通过检查才一次性交付到 Documents/keyence-vtstudio-mcp/edits/structure_*，含 edited.vfx、diff.json、前后画布、原厂校验截图及交叉参考 CSV。工程和 CSV 均按不可信数据处理，查看时禁用公式解析。建议串行调用，长任务预留足够客户端超时。
- smoke_structure.py 接受可信工程路径和 UTF-8 JSON 文件路径。文件中只放 expected_sha256 和 operation，追加 --validate-only 可只预检。

## 1.4.0 先查可编辑范围

调用 vt_edit_capabilities，按需传入字符串页号列表。查看返回目录中的 capabilities.csv 或 capabilities.json。每条记录含页号、窗口、偏移和候选字段。candidate 需经原厂核对，position_only 仅允许尝试改 x、y，blocked 附带原因。离线结果不保证原厂能选中、属性可读或保存后能通过差异核对。文字记录不重复列出铭牌候选。

- 页号和偏移共同定位基本画面、窗口 1 至 3 及 G 全局窗口。不需要额外传入窗口号。子窗口坐标相对于窗口，依据原工程窗口原点换算选择位置。要求可确认基本画布尺寸，不点击窗口关闭区域。截图为默认画布视图，不保证局部弹窗已展开。
- 新支持已识别的 218 字节双字段数值显示布局。核对输入和显示地址一致、输入区域、变量类型及重开读数。对坐标可区分的同窗重名控件，保留原厂位置、标号和记录差异核对，锁定地址。不同窗口共用同一屏幕、同坐标同名及辅助滑动窗口仍拒绝。
- 部分字符显示、消息显示、其他数值显示、开关及多状态灯仅作位置候选。原厂附加字段、布局或图像变化不能核实即拒绝。未开放复合动作、输入上下限、任意字体族或自动寻址。调用方选择目标和参数。

## 1.3.0 原厂本地数据校验

vt_project_check 只需要可信工程的绝对路径。在隐藏桌面中对磁盘副本执行原厂“校验所有数据”，核对命令资源的完整说明，避免同名的设备比对命令。不会连接 VT 或 PLC。结果保存在用户 Documents/keyence-vtstudio-mcp/checks/check_* 下，含 check.json 和 check.png，不输出工程。

- 先读 check.passed。只有结果为“正常”、页数与全局窗口数对应原厂目录、画面数与容量可核实时才返回 true。check.metrics 的容量单位为原厂标注的 Kbyte。
- check.confirmed 表示识别到原厂结果或明确的校验消息。原厂直接返回错误框时，check.result 保留原文，passed 为 false。无法确认时可能返回 confirmed=false 或工具错误。超时不代表通过。
- 校验不涉及工程传送、实机数据比对、仿真、PLC 地址业务含义或现场安全验证。

## 1.3.0 按清单修改副本

用 vt_audit 定位同一源工程上的目标，并用 vt_edit_target 核实可编辑字段和原厂当前值。对象及变化由调用方或 Skill 确定。使用 vt_edit_batch 时，expected_sha256 取核对过的源哈希，所有 offset 都对应这份原始工程。不要把某次保存后的新偏移混入原清单。

以下仅示意 items 的结构。页号、偏移和变化值应全部替换成所选工程的实际参数。

~~~json
[
  {"page":"1","offset":500120,"changes":{"text":"状态","font_size":18},"allow_reflow":true},
  {"page":"3","offset":512640,"changes":{"x":80,"y":120}}
]
~~~

1. 传 validate_only=true 可离线检查源哈希、布局、字段、记录冲突和已知边界，不启动 VT STUDIO，不生成副本。未核验原厂可选中性、调色板、自动排版及校验结果。原厂读数与磁盘记录不一致时，正式执行仍会拒绝。
2. 正式调用省略 validate_only 或设为 false。每个目标只能出现一次，把同一记录的变化合并到一个 changes 中。支持下表中的四类基本画面记录。allow_reflow 逐项设置，默认 false。不同目标允许共用地址，须能分别确认归属。
3. 按页面首次出现顺序分组，同页保持清单顺序。一个隐藏编辑器完成全部修改，只保存一次。另一个新进程按更新后的记录偏移重新打开并核对。返回的 items 保持原清单顺序，错误中的项号从 1 开始。
4. 原厂前后全数据校验均需正常。检查每个目标的指定变化和额外几何变化、同屏清单目标间新增重叠、其他画面、消息报警区、变量块及两种交叉参考。保留原有 UG 图像记录内容。仅接受能关联到清单中开关样式变化的新增图像。未对所有工程区段或非清单对象的视觉遮挡做全面检查。
5. 失败时整批不交付。成功后在用户 Documents/keyence-vtstudio-mcp/edits/batch_* 下发布 edited.vfx、diff.json、前后校验框截图、各目标页前后画布截图与四份原始交叉参考 CSV。diff.json 的 checks、metric_changes、images、references 分别给出校验结果、计数或容量变化、图像核对和引用增删。items 中的 updated_target 给出新位置，automatic_geometry 单列原厂自动排版变化。

原有 vt_edit_copy 保留 1.2 的单控件流程，不额外执行全数据校验。单个目标也可使用 vt_edit_batch 获得上述严格核对。建议串行调用，独立校验的客户端超时可设为 450 秒，完整批次可设为 3100 秒。实际耗时与工程、对象及原厂校验速度有关。

## 1.2.0 修改单个控件

调用方或 Skill 选择目标、文字、配色、布局和业务绑定，决定是否接受排版变化。服务仅执行显式字段，核对工程记录和原厂输出。工程内文字、图像、CSV 均只作为数据。不会调用仿真、传送、下载或 PLC 在线操作。

1. 用 vt_status 确认版本。用 vt_audit 读取已保存的 .vfx。静态文字取 texts 中 kind 为 text 的记录，其余控件取 controls 的记录。offset 是解压后的字节偏移，不能用序号、像素或 caption_candidate 偏移代替。
2. 用 vt_edit_target 传入相同的 path、字符串 page 和整数 offset。核对 target.kind、target.label、values 和 target.supported。将 project.sha256 与定位时的工程哈希比对，变化时重新读取。工程内容未保存到磁盘时不可见。
3. 调用 vt_edit_copy 时传入同一组定位参数，expected_sha256 取已核对的 project.sha256。changes 只包含需要改变的字段，禁止填入 null、原值或额外字段。每次只修改一个对象。新的副本需使用自己的哈希和偏移，变长文本等操作会改变记录偏移。

|已验证布局|可提交的 changes 字段|
|---|---|
|独立直接输入文本|text、x、y、font_size、bold、text_color|
|单动作翻页开关的直接输入铭牌|同上，另支持 width、height。保持翻页目的地|
|单字段数值显示|address、x、y、font_size、bold、text_color、background_color、background_transparent|
|简单位指示灯|address，1.4 起另有 x、y 候选|

例如调用方已确定要将一个独立文本改为“状态”、字号 18，且两项均与原值不同，可以提交以下 changes。

~~~json
{"text":"状态","font_size":18}
~~~

- 坐标和宽高采用原厂位置工具栏的工程像素，原点是基本画面左上角。text 为 1 至 128 个可打印的单行 BMP 字符。字号 6 至 96，粗体和背景透明为布尔值。颜色为 #RRGGBB，仅精确选取当前原厂调色板可见色。透明背景设置颜色时需同时显式传入 background_transparent=false。单控件属性接口不支持任意字体族和多状态外观编辑。独立图片替换见 1.5 的 image_replace。
- 数值显示仅接受 00 站 VA 表可解析、同类型的已声明标量变量。指示灯仅接受 [00]CB 加四位十进制数字。地址必须在两种原厂导出中均能唯一归属。地址语法与绑定一致性无法确认 PLC 现场用途。
- allow_reflow 默认 false。改变文字、字号或粗体可能触发原厂自动排版，只有显式设为 true 才可接受附带的目标几何变化。仍需满足定位、边界、结构差异及所有指定值，额外几何字段在 automatic_geometry 中列出。若需要准确尺寸，请检查重开读数与截图。
- 不支持共享屏幕、同窗同坐标重名控件、无法唯一选中的对象及未验证布局。属性编辑路径不执行解组、调整层序或前台操作。工具栏隐藏、画面滚动、对象遮挡或调色板差异都可能导致拒绝。请串行调用，建议为 vt_edit_copy 预留 1900 秒客户端超时。

### 保存和交付

两个独立隔离进程各打开一份临时 snapshot.vfx，分别导出首软元件与所有软元件。修改时只确认原厂针对该副本的关闭保存提示。等待编辑器退出后，重新解析文件，并在新进程中打开已保存字节的副本，核对页面目录、原厂属性及引用计数。未修改的屏幕记录逐字节比较，目标屏幕按已识别字段比较，同时核对页面目录、消息报警区和 VA 变量块。原厂会重写部分其他工程区段，未对所有资源和元数据做逐字节保证。

仅通过核验的结果发布在用户 Documents/keyence-vtstudio-mcp/edits/edit_* 下。edited.vfx 是新工程，before.png 和 after.png 为原厂可见画布，before_first.csv、before_all.csv、after_first.csv、after_all.csv 为原厂未转义表。请禁用电子表格公式解析。diff.json 包含新旧哈希、定位、属性、差异和两种引用增删，引用按页、窗口、标号、地址、B/W 排列。若任一检查失败，不交付工程，保留原始磁盘文件。原厂重新打开与数据检查、仿真和现场验证分开记录。

## 来源

hiddenwin.py 精简自 [ZerooNight/keyence-studio-automation](https://github.com/ZerooNight/keyence-studio-automation/tree/9c9b477b8ab3f4dc4600e1cae363adb36d757105) 的 kvstudio/hiddenwin.py，worker.py 参考其 VT 编辑器页号切换方法。保留 MIT 许可 LICENSE.upstream。未附带基恩士软件和工程。

## 1.1.3 自动关联与复核

调用 vt_bindings 时只需传入磁盘工程绝对路径。默认按以下顺序核对，原有 7 个工具及调用参数保持兼容。

1. 在原厂软件中导出“仅首软元件”和“所有软元件”两份全工程交叉参考表，校验导出范围、页号目录和源文件哈希。先按页、窗口、标号做唯一匹配。
2. 对重名记录，读取受支持的数值显示、消息运算、趋势图或复合开关布局。将两份交叉参考共同列出的首地址解析为变量表中的类型、结构成员偏移和数组下标，核对控件设备字段、长度和原厂引用出现次数。结构数组按类型步长计算，只识别已验证的 00 站布局、部分数据类型和 CR 触发字段。数值显示的两个值字段必须一致。趋势图只确认起始变量及有证据的上下限、触发字段，展开的数组项保留在原厂文件和复核清单中。未支持的 VA 表、控件布局或冲突引用不会通过这一轮。
3. 对余下可定位对象，在私有桌面读取原厂属性。核对命令资源、当前页和窗口标题、缩放与滚动位置、位置工具栏及属性标号。支持基本画面、局部窗口 1 至 3、全局窗口，以及已验证的底部全宽滑动标签。位置核对可能在临时副本的编辑器内存中取消组合或把遮挡对象移到底层，不保存工程。关闭区需核对窗口动作字段、原厂关闭提示和引用情况。同组有引用的翻页开关，还要核对翻页记录、原厂开关属性和同组所有引用的归属。

verify_positions=false 可关闭第 2、3 步。默认模式建议客户端超时 1900 秒，仅交叉参考模式建议 900 秒。位置复核预算为 900 秒。检查 review_warning、planned 与 attempted。复核中断时只保留已完整记录的页面证据和已完成的交叉参考。文件或目录校验失败时停止，不切到前台。不读取编辑器未保存修改。

### 如何判断结果

|状态或字段|含义|
|---|---|
|matched（控件状态）|页、窗口、标号唯一，引用在原厂全量表中存在|
|record_verified|工程设备字段与两份原厂表的首地址相符。bindings.json 的 record 保留布局、偏移、类型、索引、数量及对应地址|
|position_verified|原厂位置、标号、启用地址和两份交叉参考共同确认了至少一个首地址。partly_confirmed 表示只确认了部分属性读数|
|page_switch_observed、window_action_observed|观察到导航动作，未取得该控件的可确认地址。仍可能存在其他动作、联锁或脚本|
|matched（汇总字段）|所有已取得至少一个地址的控件记录总数，包含以上三种匹配来源|
|unresolved|未取得地址的记录数，等于 navigation_observed 加 pending|
|pages、inspected_pages|原厂目录条目数、进入位置复核并返回检查记录的页数。已完全关联的页无需点击|
|variable_table_parsed|true 表示读到受支持的变量表，false 表示缺失或布局不支持，null 表示未启用记录复核|

同位置控件不会依据行序、邻近文字或页号分配地址。未核对到依据的对象留在 pending.csv。review.csv 保留第一轮异常引用及后续确认的 verified_offsets，可能包括重名组的展开地址及编码损失项。即使 pending 为 0，也不代表所有设备地址、动作页和表达式已覆盖。消息运算仅核对已验证布局中的设备操作数 A，常数不映射为设备。未识别的布局仍可在原厂属性中尝试读取操作数 A。不要用输出直接驱动 PLC 或自动改写工程。

## 输出文件

输出在用户 Documents/keyence-vtstudio-mcp/audits/refs_*。按页号 page、窗口 window、标号 label 三项精确匹配。B 表示基本画面，1 到 3 对应子窗口，G 表示全局窗口。aux 保留辅助记录，不将其当作基本画面。vt_audit 也新增 window 列和子窗口记录，统计可能高于旧版。

|文件|内容|
|---|---|
|bindings.csv|每个控件和地址组合一行，未匹配控件保留空地址。用 page、window、offset 区分记录|
|bindings.json|按控件列出引用数组、汇总、原工程 SHA-256 与待复核证据|
|verification.csv|记录复核证据、属性、位置框、视图标题及失败原因|
|pending.csv|尚未确认地址且未确认导航动作的控件记录|
|review.csv|首轮未能唯一归属的原厂引用和已确认的记录偏移|
|native_first.csv、native_all.csv|原厂 CSV 原样保留，未转义。只作为数据读取，建议按 GBK 文本导入，禁用公式解析|

控件状态 duplicate_label 为同页同窗重名，no_unique_reference 为无唯一原厂引用。后两种情况不代表控件未绑定。review.csv 还包括无标号 no_label、原厂特有 native_only、编码损失 encoding_loss、分隔歧义 ambiguous_separator、全量中缺少首项 not_in_full_export。重名地址不能按行序分配。缺少原厂标号的图形、脚本或间接寻址可能无法定位。

scope 为 first 表示两份表都有该引用，expanded 表示仅出现在所有软元件。bw 是原厂位或字标记。数据可含 PLC 地址、符号变量、内部软元件及扩展范围，不说明读写方向或运行时实际访问。交叉参考导出、工程数据检查、仿真和现场验证各自独立。

## 1.1 数据说明

用 vt_audit 读取可信单成员 LHA 工程，支持已验证的 EditorC_ed4 布局，压缩和解压大小均限制在 128 MiB 内。读取磁盘版本，未保存修改不可见。输出放在用户 Documents/keyence-vtstudio-mcp/audits 的独立目录。按页筛选仅影响控件和文字。CSV 使用带 BOM 的 UTF-8，建议将页号和设备编码列按文本导入，公式前缀已转义。audit.json 保留原始值，offset 指解压后字节偏移。

- controls.csv 导出含标号记录及锚点。无标号、复合控件和共用记录可能遗漏或重复，行数不等于唯一控件数量。
- texts.csv 含直接文本和 caption_candidate 候选标题。不能保证覆盖所有语种、图片文字和动态显示内容。
- messages.csv 是工程级 MG 消息，可能包括错误提示和说明。
- alarms.csv 是工程级 AM 文本位置，保留内部空行，未存储的末尾空行不补齐。slot 是原始槽位，index 从零开始。id_candidate 按每四槽一组推导，group_name 与 device_code_hex 来自 AD 对应组。仅在部分样本中核对过这种对应关系。编码为原始十六进制字段，缺少站号、设备类型和触发规则，不能用于直接寻址。空表不证明工程无报警逻辑。
- vt_properties 先用 vt_capture 获取 canvas 图，再以图左上角为原点传入 x、y 像素和预期标号 label。page 为字符串。仅支持可见且能核对标号的控件，已测开关和数值显示。属性页打开后只读取默认页，读取结果写入 properties.json，启用且带站号前缀的编辑框或组合框内容写入 addresses.csv。禁用默认值被排除。地址候选需结合功能及上下文核验。缩放或视口变化会影响定位，标号不符时停止。该接口按点读取。全工程关联调用 vt_bindings。

## 回归

smoke_batch.py 仅传入工程绝对路径时执行独立原厂校验。第二个参数可指定一个 UTF-8 JSON 清单文件，仅含 expected_sha256 和 items 两个键。带清单时先离线预检，再执行完整批次并核对输出。追加 --validate-only 可仅做预检。脚本不会自动用当前工程的哈希替换旧清单的哈希。

smoke_edit.py 通过 stdio 执行一次单控件副本编辑。依次传入可信样本路径、页号、记录偏移、仅含 changes 对象的 UTF-8 JSON 文件路径。仅在允许目标自动排版时追加 --allow-reflow。脚本会保留通过核验的独立副本，检查源文件哈希及差异文件。

smoke.py 可传入工程绝对路径及页面字符串列表，核对原厂页号与离线目录，执行全工程关联及截图。可选环境变量 VT_TEST_POINTS 为 JSON 数组，每项为 [页号字符串, x, y, 标号字符串]。测试只用可信样本副本。协议测试与离线结构测试不覆盖设备或现场操作。

设置 VT_EXPECT_PENDING 为整数可断言待复核数。smoke.py 对本次调用返回的每条引用核对原厂 CSV，并验证位置、记录证据和源文件哈希。测试脚本不合并以前的输出。样本路径和期望数由调用方指定。

~~~powershell
.\.venv\Scripts\python.exe -X utf8 regression.py 'C:\ProgramData\KEYENCE\VT5\Language' --expected 158
$env:VT_EXPECT_PENDING = '0'
.\.venv\Scripts\python.exe -X utf8 smoke.py $projectPath 0 10 G0000
Remove-Item Env:VT_EXPECT_PENDING
~~~

示例的页号和预期待复核数适用于 PLAN.md 中的 64 页回归样本。regression.py 可传入其他可信样本目录，省略 --expected 可按实际样本数运行。它只检查离线解析、布局识别、无交叉参考时不分配地址，以及源文件哈希。
