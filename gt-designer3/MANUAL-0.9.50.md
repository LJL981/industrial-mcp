# GT Designer3 MCP 0.9.50 第一阶段

本地开发候选，基于 0.9.45。支持范围以实际工具回执为准。继续使用 [0.9.45 基本绘图说明](MANUAL-0.9.45.md) 中的同工程图元来源、坐标和 RGB565 规则。新增操作适用于已适配的 GTX 1.410，未扩展 GTY 写入格式。所有客户端使用相同的工程执行器。

## 查询与预检

1. gt_status 确认版本，gt_project_info 登记磁盘版本。未保存的前台内容不在内。
2. gt_check(mode="visual_inventory",screen=...) 查询图元来源、矩形和属性候选。layer_order 表示系列具备该操作路径。单个图元仍须验证，object_lock 为 false。
3. gt_modify 的 changes 传实际清单，width、height 为逻辑分辨率，先 dry_run=true，可加 previews=true。混合清单最多 128 项、8 个基本画面，原位属性最多 32 项。预检 native_verified=false 仅表示静态检查。获授权后提交 next_args。保留现有警告只可明确指定 allow_existing，目标画面存在警告时阻断。
4. 写入后检查 ok、cold_reopen、source_unchanged、verification、delivery_ready，并查看 detail、differences 及前后原厂截图。不要自动重放失败写入。原厂核验不代替视觉、触控、联锁或实机验收。

## 0.9.46 图元层序

以下是单个 changes 项的示例，须替换为实际的唯一矩形。

```json
{"op":"layer.order","screen":"B-4","rect":[30,60,3,18],"direction":"forward"}
```

front、back、forward、backward 为原厂层内置顶、置底、前移和后移。仅对无编号、无绑定、无条件的适配矩形、文本、直线或位图开放。同页的已有图元调序与新增图形分批。原厂可能在冷开时把调用组置于末尾。现场回读原生编号顺序并核对冷开预期，无法核对时停止。新增图元可传 stack="back"，按创建次序依次置底，最后一个在最下方，核验见 verified.back_ids。禁止把截图当作交互对象。未支持对象锁定、解锁、跨图层和任意业务控件调序。

## 0.9.47 资源

asset.import 新增，asset.replace 仅替换同页无绑定普通位图，需 seed 原图定位和目标 rect。image 为本地绝对路径，image_sha256 绑定内容；可选 scale 为 nearest 或 lanczos，按目标宽高缩放。省略则须等尺寸。只接受不透明 PNG/BMP，源不超过 8 MB 和 400 万像素，目标不超过 512000 像素。可复用同一来源及文件，批内复用原生图元记录。无外部资源库 ID 管理。保存后按 RGB565 核对像素。原 JPEG 不可替换。

## 0.9.48 外观与 0.9.50 混合清单

同一次 gt_modify 可在基础绘图或调序清单中加入 Placement 和 PropertyChange，或直接混合布局与属性。混合路径不传 auto_route、in_place、shared、linked_states、allow_unrelated。单独修改属性继续使用 in_place 或 auto_route。支持简单注释颜色、适配轮廓字号、已适配的 Rect_12 开关状态填充和边框。不同型号与状态组合须实测。字体、对齐、调色板按原专项路径处理，不能混入。未开放任意图形库切换、数值和灯的任意换肤。

```json
[
  {"screen":"B-4","id":10001,"field":"文本颜色","before":"白","after":"#BCDDEE"},
  {"screen":"B-4","id":10001,"before":[30,70,100,28],"after":[32,70,100,28]},
  {"op":"screen.background","screen":"B-4","kind":"rectangle","seed":{"screen":"B-2","rect":[5,10,80,30]},"rect":[8,60,350,160],"fill":"#243849","stroke":"#41596D","stack":"back"}
]
```

按属性、布局、图元、层序执行。属性用独立桌面中间副本，原厂记录及基线校验在独立窗口站完成。单个请求只有最后一个副本可交付。gt_compare 支持导出字段级混合比较，不能从 CSV 证明层序或位图像素。层序操作查写入回执，勿将 layer.order 传给纯 CSV 对比。

## 0.9.49 公共窗口

gt_check(mode="window_instances") 列出静态调用、占位尺寸、定义页内容边界、全部影响基本页。支持 screen、offset、limit、auto_page。传 baseline 可获得 project_delta 全工程调用差异。定义尺寸未知返回 null，内容外框为左上及右下开区间。动态间接引用不在范围内。gt_preview 同时传 B 页和 W 页，window_sizes 返回实际图片尺寸和按 B 页比例估计的逻辑尺寸。单独传 W 页不推断比例。修改 W 页继续使用单窗口布局或简单注释原位编辑，逐一审查其影响页。不能自动消除 1×1 差异。
