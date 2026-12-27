"""Small, explicit tools over the existing isolated editor operations."""
from collections import Counter
import gt_analysis as analysis
from functools import wraps
from typing import Literal

from mcp.types import ToolAnnotations
from pydantic import ConfigDict, Field
from native_gt import CommentEdit

from gt_batch import Placement
from gt_context import Store, Problem, error
from gt_patch_native import PropertyChange
from gt_palette import PaletteChange
from gtd_export import records

Detail = Literal["summary", "normal", "full"]


class SharedEdit(CommentEdit):
    model_config = ConfigDict(extra="forbid")


def register(app, profile):
    store = Store()
    default = "summary" if profile == "lite" else "normal"
    size = 5 if profile == "lite" else 15

    def expose(fn):
        @wraps(fn)
        async def guarded(**kwargs):
            try:
                data = await fn(**kwargs)
                return {"ok": True, **{k:v for k,v in data.items() if k not in ("artifacts", "attempt")}}
            except Exception as exc:
                return error(exc)
        app.add_tool(guarded, annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False,
                                                          openWorldHint=False))

    def screens(value):
        names = [value] if isinstance(value,str) else value
        names = [s.strip().upper() for s in names]
        if not 1 <= len(names) <= 64 or len(set(names)) != len(names) or not all(names):
            raise ValueError("传 1 至 64 个不重复的画面号")
        return names

    def page(rows, offset, limit):
        if offset < 0 or not 1 <= limit <= 1000:
            raise ValueError("offset 从 0 开始，limit 为 1 至 1000")
        end = offset + limit
        return dict(total=len(rows), items=rows[offset:end], next_offset=end if end < len(rows) else None)

    def compact(row, detail):
        if detail == "full":
            return row
        keys = ["screen","id","kind","label","devices"]
        if detail == "normal":
            keys += ["xy","size","action"]
        return {k:row[k] for k in keys}

    @expose
    async def gt_project_info(path: str) -> dict[str, object]:
        """传入磁盘工程路径，返回 project_id、指纹和按扩展名判断的系列。未打开或解析工程。"""
        return store.info(path)

    @expose
    async def gt_screen_list(project_id: str, offset: int=0, limit: int=20) -> dict[str, object]:
        """列出有对象记录的画面及数量。GTW 另含可识别的空画面。首次查询 GTX、GTY 需隔离导出。"""
        rows = records(await store.table(project_id))
        counts = Counter(r["screen"] for r in rows)
        data = store.get(project_id)
        if data["series"] == 1000:
            from server import gt_screens
            start = 0
            while True:
                screens = gt_screens(data["path"], start, 300)
                for item in screens["items"]:
                    counts.setdefault(f"{item['type']}-{item['number']}", 0)
                start += len(screens["items"])
                if start >= screens["total"] or not screens["items"]:
                    break
        return page([dict(screen=k, objects=counts[k]) for k in sorted(counts)], offset, limit)

    @expose
    async def gt_screen_read(project_id: str, screen: str | list[str], detail: Detail=default,
                             offset: int=0, limit: int=size, auto_page: bool=False) -> dict[str, object]:
        """传单个画面或最多64个画面号的数组，统一分页，limit 最大1000。auto_page=true 自动合并至1000条。summary 查编号，normal 含坐标，full 含全部导出字段。"""
        names = screens(screen)
        rows = [r for r in records(await store.table(project_id)) if r["screen"] in names]
        missing = set(names) - {r["screen"] for r in rows}
        if missing:
            raise Problem("NO_OBJECTS", "画面不存在或无可识别对象", "gt_screen_list", project_id=project_id)
        result = analysis.collect(rows,offset,limit,auto_page)
        result["items"] = [compact(r, detail) for r in result["items"]]
        return result

    @expose
    async def gt_lookup(project_id: str, keyword: str, device: bool=False, detail: Detail=default,
                        offset: int=0, limit: int=size) -> dict[str, object]:
        """按关键词搜索导出字段。精确查地址如 M100 时传 device=true。GTW 仅部分 GS 属性。"""
        word = keyword.strip()
        if not word:
            raise ValueError("请输入关键词或地址")
        rows = records(await store.table(project_id))
        hits = [r for r in rows if
                (word.upper() in r["devices"] if device else word.casefold() in str(r["fields"]).casefold())]
        result = page(hits, offset, limit)
        result["items"] = [compact(r, detail) for r in result["items"]]
        return result

    @expose
    async def gt_compare(original_id: str, modified_id: str, offset: int=0, limit: int=size, languages: bool=False) -> dict[str, object]:
        """对比两个同系列工程的导出对象记录，按画面和编号分组。languages=true 改为仅比较 GTX 共享注释语言列和颜色。"""
        if store.get(original_id)["series"] != store.get(modified_id)["series"]:
            raise ValueError("不能跨系列对比")
        if languages:
            import gt_background
            a,b = store.get(original_id),store.get(modified_id)
            if a["series"] != 2000:
                raise Problem("UNSUPPORTED","共享注释仅支持 GTX")
            result = await gt_background.execute("gt_gtx_compare",
                dict(original=a["path"],modified=b["path"],offset=offset,limit=limit))
            if (result["original_sha256"],result["modified_sha256"]) != (a["sha256"],b["sha256"]):
                raise Problem("STALE_PROJECT","比较期间工程版本变化")
            return result
        def group(rows):
            grouped = {}
            for r in rows:
                grouped.setdefault((r["screen"],r["id"]), []).append(r["fields"])
            return grouped
        a = group(records(await store.table(original_id)))
        b = group(records(await store.table(modified_id)))
        diff = [dict(screen=k[0],id=k[1],before=a.get(k,[]),after=b.get(k,[]))
                for k in sorted(a.keys() | b.keys()) if a.get(k) != b.get(k)]
        return page(diff, offset, limit)

    async def run(pid, tool, args, resume):
        return await store.run(pid, tool, args, resume, app.get_context().report_progress)

    async def source_rows(source):
        if source.lower().endswith(".csv"):
            return records(source), None
        info = store.get(source)
        return records(await store.table(source)), info

    async def overview(source, preview_task=""):
        rows, info = await source_rows(source)
        from gt_display import dimensions
        from gt_context import read
        result = analysis.summary(rows)
        display, preview = {}, None
        if info:
            result.update(info)
            display = read(store.root/(source+".cache")).get("display") or {}
            if info["series"] == 1000:
                from server import gt_screens
                screens = gt_screens(info["path"],0,300)
                result["recognized_screens"] = screens["total"]
                from server import archive, source as gs_source
                import re
                z, _ = archive(info["path"])
                with z:
                    matches = [n for n in z.namelist() if re.search(r"(?:^|/)SRC-PROJECT\.GS[123]$",n,re.I)]
                    if len(matches)==1:
                        header = gs_source(z,matches[0])
                        size = re.search(r'\bBaseScreenSizeXY\s*=\s*"(\d+),(\d+)";',header)
                        got = re.search(r'\bGOTId\s*=\s*"(\d+)";',header)
                        if size:
                            logical = list(map(int,size.groups()))
                            if not all(1<=v<=8192 for v in logical) or display.get("logical_resolution",logical)!=logical:
                                raise ValueError("工程头画面尺寸异常或与原厂状态栏不符")
                            display.update(logical_resolution=logical, resolution_source="GS BaseScreenSizeXY")
                        if got:
                            result["got_id"] = got[1]
                store.get(source)
        if preview_task:
            from PIL import Image
            from pathlib import Path
            task = store.task(preview_task)
            if (not info or task.get("project_id") != source or task.get("state") != "done"
                    or task.get("operation") != "gt_design_preview"):
                raise ValueError("需提供同版工程的已完成 gt_preview 任务")
            sizes = set()
            for path in task["artifacts"]:
                file = Path(path)
                if file.name.startswith("B-") and file.suffix.lower()==".png":
                    with Image.open(file) as image:
                        sizes.add(image.size)
            if len(sizes)==1:
                preview = list(sizes.pop())
            native = task.get("display") or {}
            if native and display and native != display:
                raise ValueError("预览和对象表的原厂显示信息不一致")
            display = native or display
        result.update(dimensions(display,preview))
        return result

    @expose
    async def gt_project_summary(source: str, preview_task: str="") -> dict[str, object]:
        """source 传 project_id 或对象 CSV。分开统计主记录、子记录、有编号控件和有记录画面。未证实机型返回空。可传同版 gt_preview 的 preview_task 测量基本画面像素。"""
        return await overview(source,preview_task)

    @expose
    async def gt_capabilities(source: str, screen: str, object_id: int) -> dict[str, object]:
        """改色前传 project_id 或对象 CSV、画面、对象 ID。color_edit_supported 只代表 RGB，palette_change 是独立预设色选项。禁止擅自换色。"""
        rows, info = await source_rows(source)
        return analysis.capabilities(rows, screen, object_id, info["series"] if info else None)

    @expose
    async def gt_address_summary(source: str, screen: str="", offset: int=0, limit: int=20) -> dict[str, object]:
        """传 project_id 或对象 CSV，统计唯一地址、对象引用数、字段引用数和可识别的 D 字占用。"""
        return analysis.addresses((await source_rows(source))[0],screen,offset,limit)

    @expose
    async def gt_navigation_check(source: str, offset: int=0, limit: int=20) -> dict[str, object]:
        """传 project_id 或对象 CSV。区分基本画面、重叠窗口、画面调用。未匹配不等于无效。"""
        return analysis.navigation((await source_rows(source))[0],offset,limit)

    @expose
    async def gt_geometry_check(source: str, width: int, height: int,
                                mode: Literal["input","outside","area","all"]="input",
                                offset: int=0, limit: int=20, screen: str="") -> dict[str, object]:
        """传 project_id 或对象 CSV 及画布宽高。可用 screen 限定单一窗口或基本画面。input 输入交叠，outside 越界，area 排除单像素线，all 只排除 1×1。"""
        return analysis.geometry((await source_rows(source))[0],width,height,mode,offset,limit,screen)

    @expose
    async def gt_audit_compare(export: str, check: str, width: int, height: int,
                               offset: int=0, limit: int=20) -> dict[str, object]:
        """传同次原厂导出的对象 CSV 和检查 CSV、画布宽高，核对越界及触控重叠。文件同源性由调用方确认。"""
        return analysis.compare(records(export),check,width,height,offset,limit)

    @expose
    async def gt_check(project_id: str, resume: bool=False,
                       mode: Literal["native","summary","navigation","addresses","input","outside","capabilities","text_metrics","languages","inventory"]="native",
                       width: int=0, height: int=0, screen: str="", object_id: int=0,
                       offset: int=0, limit: int=20, font: str="", pixel_size: int=0, auto_page: bool=False) -> dict[str, object]:
        """默认原厂检查。inventory 汇总地址与跳转。auto_page=true 每类最多1000项。languages 读 GTX 共享注释。text_metrics 传 font=msyh.ttc/simsun.ttc/simhei.ttf 和 pixel_size 测中文参考宽度。summary 概况，navigation 跳转，addresses 地址，input 和 outside 须给宽高，capabilities 改色预检须给画面和编号。"""
        if auto_page:
            if mode not in ("addresses","navigation","inventory","languages","text_metrics","input","outside"):
                raise ValueError("此模式无需自动分页")
            limit = 1000
        if mode=="native":
            return await run(project_id, "gt_project_audit", {}, resume)
        if mode=="summary":
            return await overview(project_id)
        if mode=="languages":
            import gt_background
            info = store.get(project_id)
            if info["series"] != 2000:
                raise Problem("UNSUPPORTED","共享注释仅支持 GTX")
            result = await gt_background.execute("gt_gtx_comments",
                dict(path=info["path"],offset=offset,limit=limit))
            if result["sha256"] != info["sha256"]:
                raise Problem("STALE_PROJECT","读取期间工程版本变化")
            return result
        rows, info = await source_rows(project_id)
        if mode=="inventory":
            return dict(summary=analysis.summary(rows),addresses=analysis.addresses(rows,screen,offset,limit),
                        navigation=analysis.navigation(rows,offset,limit))
        if mode=="text_metrics":
            return analysis.text_metrics(rows,screen,font,pixel_size,offset,limit)
        if mode=="navigation":
            return analysis.navigation(rows,offset,limit)
        if mode=="addresses":
            return analysis.addresses(rows,screen,offset,limit)
        if mode=="capabilities":
            return analysis.capabilities(rows,screen,object_id,info["series"] if info else None)
        return analysis.geometry(rows,width,height,mode,offset,limit,screen)

    @expose
    async def gt_preview(project_id: str, screen: str | list[str], resume: bool=False) -> dict[str, object]:
        """仅 GTX。单次隔离生成一个或最多64个 B/W 画面号数组的原厂 PNG，返回目录。"""
        if store.get(project_id)["series"] != 2000:
            raise Problem("UNSUPPORTED", "原厂截图仅支持 GTX")
        return await run(project_id, "gt_design_preview", {"screens":screens(screen)}, resume)

    @expose
    async def gt_modify(project_id: str, changes: list[Placement | PropertyChange | PaletteChange | SharedEdit]=Field(min_length=1,max_length=160),
                        width: int=0, height: int=0, resume: bool=False, allow_existing: bool=False, shared: bool=False) -> dict[str, object]:
        """仅 GTX。共享注释需 shared=true，单独提交 group、number、field(T1/T2/Color)、old、value，影响全部引用。其他每项传 screen、id、before、after。矩形用 [x,y,宽,高] 并传实际 width、height。颜色另传 field。A1 SW_02 位开关支持单项 OFF图形库配色，蓝色和红色互换，ON 须为蓝色。单个 W 窗口按自身尺寸单独提交。配色 allow_existing=true 仅容许其他画面不变的越界和重叠警告。不可混批。自动建立副本、检查和冷重开。配色失败保留 call_id、stage 和 error_code。仅中断或忙碌后显式传 resume=true。"""
        if store.get(project_id)["series"] != 2000:
            raise Problem("UNSUPPORTED", "组合修改仅支持 GTX，GTW、GTY 请使用 Standard 的 gt_project 系列工具")
        args = dict(changes=[c.model_dump(mode="json") for c in changes])
        if shared or any(isinstance(c,SharedEdit) for c in changes):
            if not shared or width or height or allow_existing or not all(isinstance(c,SharedEdit) for c in changes):
                raise ValueError("共享注释影响所有引用，必须显式 shared=true 并单独提交")
            return await run(project_id,"gt_gtx_edit",args,resume)
        if allow_existing:
            if any(isinstance(c,Placement) for c in changes):
                raise ValueError("allow_existing 仅用于配色")
            args["allow_existing"] = True
        if all(isinstance(c, Placement) for c in changes):
            if not (1 <= width <= 8192 and 1 <= height <= 8192):
                raise ValueError("矩形修改需提供实际 width 和 height，各为 1 至 8192")
            args.update(width=width, height=height)
            return await run(project_id, "gt_gtx_batch_layout", args, resume)
        if len(changes)==1 and isinstance(changes[0],PaletteChange) and not width and not height:
            return await run(project_id,"gt_gtx_patch",args,resume)
        if width or height or not all(isinstance(c, PropertyChange) for c in changes):
            raise ValueError("颜色修改不应传宽高或混入矩形修改")
        return await run(project_id, "gt_gtx_patch", args, resume)

    @expose
    async def gt_task(task_id: str, cancel: bool=False) -> dict[str, object]:
        """凭 task_id 查询组合操作进度或结果。cancel=true 请求取消正在执行的任务，随后复查最终状态。"""
        return store.task(task_id, cancel)

