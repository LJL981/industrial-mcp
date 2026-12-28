"""Small, explicit tools over the existing isolated editor operations."""
from collections import Counter
import gt_analysis as analysis
from functools import wraps
import time
from datetime import datetime, timezone
from typing import Annotated, Literal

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


def preview_plan(changes, requested):
    """Explain an explicit option without silently enabling extra work."""
    paired = not any(isinstance(c, (SharedEdit, PaletteChange)) for c in changes)
    summary = dict(supported=paired, requested=requested,
                   screens=len({c.screen for c in changes if hasattr(c, "screen")}))
    if paired:
        summary["hint"] = ("新写入的逐页哈希见 differences.json 的 preview_pairs。旧回执查 before_preview 和 preview，勿重放写入。"
                           if requested else "若需要前后原厂截图，预检时传 previews=true 并沿用获授权的 next_args。")
    return summary


def choose_route(changes):
    kinds={c.field=="图形颜色" for c in changes}
    if len(kinds)!=1:
        raise ValueError("组粘贴图形颜色与原位属性须拆批")
    return kinds=={False}


def register(app, profile):
    store = Store()
    default = "summary" if profile == "lite" else "normal"
    size = 5 if profile == "lite" else 15

    # Keep up to two verified snapshots for paging and baseline comparisons.
    language_cache = {}

    async def all_languages(info):
        import gt_background
        if info["series"] != 2000:
            raise Problem("UNSUPPORTED","共享注释仅支持 GTX")
        sha = info["sha256"]
        if sha in language_cache:
            return dict(language_cache[sha], path=info['path'], language_cache_hit=True)
        items, first = [], None
        while True:
            result = await gt_background.execute("gt_gtx_comments",dict(
                path=info["path"],offset=len(items),limit=1000))
            if result["sha256"] != sha:
                raise Problem("STALE_PROJECT","共享注释读取期间工程变化")
            if first is None:
                first = result
            if (result["offset"] != len(items) or result["total"]!=first["total"]
                    or result["counts"]!=first["counts"]):
                raise ValueError("共享注释分页不一致")
            items.extend(result["items"])
            if result["next_offset"] is None:
                break
            if not result["items"] or result["next_offset"]!=len(items) or len(items)>=first["total"]:
                raise ValueError("共享注释分页异常")
        if len(items)!=first["total"] or len({(r["group"],r["number"]) for r in items})!=len(items):
            raise ValueError("共享注释总数或唯一性异常")
        if len(language_cache)>=2:
            language_cache.pop(next(iter(language_cache)))
        value = dict(first,items=items,next_offset=None)
        language_cache[sha]=value
        return dict(value,language_cache_hit=False)

    async def metric_rows(pid,screen,font,size,language):
        import gt_text_metrics as tm
        info = store.get(pid)
        rows = records(await store.table(pid))
        comments = []
        if language!="direct" and info["series"]==2000 and any(
                ref for _,_,_,ref in tm.references(rows,screen)):
            comments=(await all_languages(info))["items"]
        elif language not in ("all","direct") and info["series"]!=2000:
            raise Problem("UNSUPPORTED","共享注释语言仅支持 GTX")
        store.get(pid)
        return tm.measure(rows,screen,font,size,language,comments)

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
    async def gt_screen_list(project_id: str, offset: int=0, limit: int=20, auto_page: bool=False) -> dict[str, object]:
        """列出有对象记录的画面及数量。GTW 另含可识别的空画面。首次查询 GTX、GTY 需隔离导出。"""
        if auto_page:
            limit = 1000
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
                        offset: int=0, limit: int=size, auto_page: bool=False) -> dict[str, object]:
        """按关键词搜索导出字段。精确查地址如 M100 时传 device=true。match_status 按全部结果判定，ambiguous 时按画面和编号明确目标。GTW 仅部分 GS 属性。"""
        if auto_page:
            limit = 1000
        word = keyword.strip()
        if not word:
            raise ValueError("请输入关键词或地址")
        rows = records(await store.table(project_id))
        hits = [r for r in rows if
                (word.upper() in r["devices"] if device else word.casefold() in str(r["fields"]).casefold())]
        result = page(hits, offset, limit)
        result["match_status"] = "none" if not hits else "unique" if len(hits)==1 else "ambiguous"
        if len(hits)>1:
            result["selection_hint"] = "有多个候选。单一目标未明确时先确认画面和编号。"
            if detail == "summary":
                detail = "normal"
        result["items"] = [compact(r, detail) for r in result["items"]]
        return result

    @expose
    async def gt_compare(original_id: str, modified_id: str, offset: int=0, limit: int=size, languages: bool=False,
                         auto_page: bool=False, changes: list[PropertyChange | Placement] | None=None,
                         linked_states: Annotated[bool, Field(description="仅 GTY 联动文字核验传 true。GTX 的 OFF 和 ON 图形颜色按原清单分别核验，省略此参数。")]=False) -> dict[str, object]:
        """原工程与 output_project_id 对比。传原 changes 严格核验所有导出字段，GTY 文本需 linked_states=true，GTX 禁用此参数。检查 plan_matched/review_required。languages=true 单独比较 GTX 共享注释。"""
        if (languages and changes is not None) or (linked_states and changes is None):
            raise ValueError("清单不得混用共享注释比较，linked_states 须提供清单")
        if auto_page:
            limit = 1000
        series = store.get(original_id)["series"]
        if series != store.get(modified_id)["series"]:
            raise ValueError("不能跨系列对比")
        if linked_states and series != 3000:
            raise Problem("INVALID_INPUT", "linked_states 仅适用于 GTY 联动文字。GTX 按原清单核验，请省略该参数。")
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
        from gt_verification import window_changes
        left=records(await store.table(original_id))
        right=records(await store.table(modified_id))
        original = store.get(original_id)
        store.get(modified_id)
        if changes is not None:
            from gt_project_data import verify_plan
            proof = verify_plan(left,right,changes,series=original["series"],linked_states=linked_states)
            details = proof.pop("changes")
            return dict(proof, **page(details,offset,limit))
        a,b=group(left),group(right)
        diff = [dict(screen=k[0],id=k[1],before=a.get(k,[]),after=b.get(k,[]))
                for k in sorted(a.keys() | b.keys()) if a.get(k) != b.get(k)]
        return dict(**page(diff,offset,limit),**window_changes(left,right))

    def provenance(data, started, *, lookup=False):
        data = dict(data)
        replay = bool(data.get("replayed"))
        data["cache_source"] = "task_lookup" if lookup else "receipt" if replay else "execution"
        if data.get("state")=="running":
            data["cache_source"]="running"
        if data.get("finished_unix_ms"):
            finished = data["finished_unix_ms"]
            data["completed_utc"] = datetime.fromtimestamp(finished/1000,timezone.utc).isoformat()
            data["cache_age_seconds"] = max(0,time.time_ns()//1000000-finished)/1000
        data["current_call_ms"]=round((time.perf_counter()-started)*1000)
        if "elapsed_seconds" in data:
            data["task_elapsed_seconds"]=data["elapsed_seconds"]
        return data

    async def run(pid, tool, args, resume, *, refresh=False):
        started=time.perf_counter()
        result=await store.run(pid, tool, args, resume, app.get_context().report_progress, refresh=refresh)
        return provenance(result,started)

    async def source_rows(source):
        if source.lower().endswith(".csv"):
            return records(source), None
        info = store.get(source)
        return records(await store.table(source)), info

    async def clearance(source,mode,min_gap,screen,baseline,changes_only,offset,limit):
        from gt_clearance import check
        if min_gap is None:
            raise ValueError("请明确传 min_gap，0 只查相交")
        rows,info = await source_rows(source)
        before = None
        if baseline:
            before, prior = await source_rows(baseline)
            if info and prior and info["series"] != prior["series"]:
                raise ValueError("不能跨系列比较")
        return check(rows, analysis.INPUTS if mode=="clearance" else None,
                     min_gap,screen,before,offset,limit,changes_only)

    async def overview(source, preview_task=""):
        rows, info = await source_rows(source)
        from gt_display import dimensions
        result = analysis.summary(rows)
        display, preview = {}, None
        if info:
            result.update(info)
            result.update(store.cache_info(source))
            display = result["display"] or {}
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
    async def gt_address_summary(source: str, screen: str="", offset: int=0, limit: int=20, auto_page: bool=False) -> dict[str, object]:
        """传 project_id 或对象 CSV，统计唯一地址、对象引用数、字段引用数和可识别的 D 字占用。"""
        if auto_page:
            limit = 1000
        return analysis.addresses((await source_rows(source))[0],screen,offset,limit)

    @expose
    async def gt_navigation_check(source: str, offset: int=0, limit: int=20, auto_page: bool=False) -> dict[str, object]:
        """传 project_id 或对象 CSV。区分基本画面、重叠窗口、画面调用。未匹配不等于无效。"""
        if auto_page:
            limit = 1000
        return analysis.navigation((await source_rows(source))[0],offset,limit)

    @expose
    async def gt_geometry_check(source: str, width: int=0, height: int=0,
                                mode: Literal["input","outside","area","all","clearance","coverage"]="input",
                                offset: int=0, limit: int=20, screen: str="", auto_page: bool=False,
                                min_gap: int | None=None, baseline: str="", changes_only: bool=False) -> dict[str, object]:
        """传 project_id 或对象 CSV。clearance 查输入控件，coverage 查全部矩形的疑似遮挡，均须传 min_gap（0 仅相交），可传 baseline 旧标识或 CSV、changes_only。其他模式须传画布宽高。可用 screen 限定单一窗口或基本画面。input 输入交叠，outside 越界，area 排除单像素线，all 只排除 1×1。"""
        if auto_page:
            limit = 1000
        if mode in ("clearance","coverage"):
            return await clearance(source,mode,min_gap,screen,baseline,changes_only,offset,limit)
        if baseline or changes_only or min_gap is not None:
            raise ValueError("间距与对比参数仅用于 clearance 或 coverage")
        return analysis.geometry((await source_rows(source))[0],width,height,mode,offset,limit,screen)

    @expose
    async def gt_audit_compare(export: str, check: str, width: int, height: int,
                               offset: int=0, limit: int=20, auto_page: bool=False) -> dict[str, object]:
        """传同次原厂导出的对象 CSV 和检查 CSV、画布宽高，核对越界及触控重叠。文件同源性由调用方确认。"""
        if auto_page:
            limit = 1000
        return analysis.compare(records(export),check,width,height,offset,limit)

    @expose
    async def gt_check(project_id: str, resume: bool=False,
                       mode: Literal["native","summary","navigation","addresses","input","outside","capabilities","editable","text_metrics","languages","inventory","manifest","clearance","coverage"]="native",
                       width: int=0, height: int=0, screen: str="", object_id: int=0,
                       offset: int=0, limit: int=20, font: str="", pixel_size: int=0, auto_page: bool=False,
                       min_gap: int | None=None, baseline: str="", changes_only: bool=False,
                       language: str="all", issues_only: bool=False,
                       refresh: Annotated[bool, Field(description="仅 native 新检查。不得和 resume 同传，失败回执不能靠刷新绕过。")]=False,
                       output: Annotated[str, Field(description="仅 manifest。省略则自动创建目录，指定时须是尚不存在的新目录。")]="",
                       include_languages: Annotated[bool, Field(description="仅 GTX 的 manifest 清单可附共享注释。")]=False,
                       reported_addresses: Annotated[list[str] | None, Field(description="仅 mode=manifest。按原顺序逐项提供待核对的地址，勿预先去重。")]=None) -> dict[str, object]:
        """默认原厂检查，refresh=true 仅 native 强制新检查，receipt 为旧回执。manifest 导出完整 CSV、JSON、哈希与统计，output 可传新本地目录，GTX 可 include_languages=true，reported_addresses 传逐个地址的完整清单核对遗漏、多余和重复。EDITOR_START_TIMEOUT 仅在可重试时等待 retry_after_ms 毫秒后按 next_args 显式 resume 一次。clearance 查输入控件，coverage 查所有矩形，须传 min_gap（0 仅相交），baseline 可传旧工程标识，changes_only 过滤未变化项。inventory 汇总地址与跳转，按顶层 next_offset 同步续读。auto_page=true 每类最多1000项。languages 读 GTX 共享注释。text_metrics 自动测直接文本和 GTX 共享注释，language 可选 all/direct/T1/T2，issues_only 只列负余量，baseline 传旧 project_id 对比。font、pixel_size 可省略。summary 概况，navigation 跳转，addresses 地址，input 和 outside 须给宽高，capabilities 单项能力须给画面和编号。editable 批量列 GTX/GTY 原位属性与原值，可用 screen 过滤。"""
        if auto_page:
            limit = 1000
        if refresh and (mode!="native" or resume):
            raise ValueError("refresh 仅适用于 native 新检查，不能与 resume 合用")
        if mode!="manifest" and (output or include_languages or reported_addresses is not None):
            raise ValueError("output、include_languages 和 reported_addresses 仅用于 manifest。核对地址清单请用 mode=manifest，mode=addresses 仅查询地址。")
        if mode=="manifest":
            if resume or screen or offset or baseline or object_id or min_gap is not None or language!="all" or issues_only or changes_only:
                raise ValueError("manifest 为完整工程清单，不可限定画面、偏移或混用其他模式参数")
            from gt_manifest import export_manifest
            info=store.get(project_id)
            if include_languages and info["series"]!=2000:
                raise Problem("UNSUPPORTED","共享注释仅支持 GTX")
            table=await store.table(project_id)
            meta=store.cache_info(project_id)
            from gt_context import digest
            rows=records(table)
            if digest(table)!=meta["object_table_sha256"]:
                raise Problem("OUTPUT_CHANGED","读取时对象缓存变化")
            comments=await all_languages(info) if include_languages else None
            result=export_manifest(rows,dict(info,**meta),output,languages=comments,reported_addresses=reported_addresses)
            result.update(meta)
            if comments is not None:
                result["language_cache_hit"]=comments["language_cache_hit"]
            return result
        if mode=="text_metrics":
            import gt_text_metrics as tm
            if min_gap is not None or (changes_only and not baseline):
                raise ValueError("文字测量不接受 min_gap，changes_only 需要 baseline")
            if offset<0 or not 1<=limit<=1000:
                raise ValueError("offset >= 0，limit 1 至 1000")
            tm.validate(font,pixel_size,language)
            if baseline and store.get(baseline)["series"]!=store.get(project_id)["series"]:
                raise ValueError("无法跨系列比较")
            current = await metric_rows(project_id,screen,font,pixel_size,language)
            previous = await metric_rows(baseline,screen,font,pixel_size,language) if baseline else None
            store.get(project_id)
            report=tm.report(current,previous,offset,limit,changes_only,issues_only)
            return dict(report,font=font or "msyh.ttc",pixel_size=pixel_size or None,
                        language=language,reference_only=True)
        if language!="all" or issues_only:
            raise ValueError("language 和 issues_only 仅适用于 text_metrics")
        if mode in ("clearance","coverage"):
            store.get(project_id)
            return await clearance(project_id,mode,min_gap,screen,baseline,changes_only,offset,limit)
        if baseline or changes_only or min_gap is not None:
            raise ValueError("间距与对比参数仅用于 clearance 或 coverage")
        if mode=="native":
            return await run(project_id, "gt_project_audit", {}, resume, refresh=refresh)
        if mode=="summary":
            return await overview(project_id)
        if mode=="languages":
            import gt_background
            info = store.get(project_id)
            if info["series"] != 2000:
                raise Problem("UNSUPPORTED","共享注释仅支持 GTX")
            if info["sha256"] in language_cache:
                result=language_cache[info["sha256"]]
                return dict(result, **page(result["items"],offset,limit),offset=offset,path=info["path"],language_cache_hit=True)
            result = await gt_background.execute("gt_gtx_comments",
                dict(path=info["path"],offset=offset,limit=limit))
            if result["sha256"] != info["sha256"]:
                raise Problem("STALE_PROJECT","读取期间工程版本变化")
            if offset==0 and result.get("next_offset") is None and len(result["items"])==result["total"]:
                if len(language_cache)>=2:
                    language_cache.pop(next(iter(language_cache)))
                language_cache[info["sha256"]]=result
            return dict(result,language_cache_hit=False)
        rows, info = await source_rows(project_id)
        if mode=="editable":
            if not info or info["series"] not in (2000,3000):
                raise Problem("UNSUPPORTED","原位属性候选只支持 GTX、GTY")
            return analysis.editable(rows,info["series"],screen,offset,limit)
        if mode=="inventory":
            addresses = analysis.addresses(rows,screen,offset,limit)
            navigation = analysis.navigation(rows,offset,limit)
            return dict(summary=analysis.summary(rows),addresses=addresses,navigation=navigation,
                        next_offset=addresses["next_offset"] or navigation["next_offset"])
        if mode=="navigation":
            return analysis.navigation(rows,offset,limit)
        if mode=="addresses":
            return analysis.addresses(rows,screen,offset,limit)
        if mode=="capabilities":
            return analysis.capabilities(rows,screen,object_id,info["series"] if info else None)
        return analysis.geometry(rows,width,height,mode,offset,limit,screen)

    @expose
    async def gt_preview(project_id: str, screen: str | list[str], resume: bool=False) -> dict[str, object]:
        """已有修改前后截图请先查写入回执。GTX、GTY。单次隔离生成一个或最多64个 B/W 画面号数组的原厂 PNG，返回目录。EDITOR_START_TIMEOUT 仅在可重试时等待 retry_after_ms 毫秒后按 next_args 显式 resume 一次。"""
        if store.get(project_id)["series"] not in (2000,3000):
            raise Problem("UNSUPPORTED", "原厂截图仅支持 GTX、GTY")
        return await run(project_id, "gt_design_preview", {"screens":screens(screen)}, resume)

    @expose
    async def gt_modify(project_id: str, changes: list[Placement | PropertyChange | PaletteChange | SharedEdit]=Field(min_length=1,max_length=160),
                        width: int=0, height: int=0, resume: bool=False,
                        allow_existing: Annotated[bool, Field(description="仅明确授权后，允许非目标画面完全不变的既有越界与触控重叠。")]=False,
                        shared: bool=False, dry_run: bool=False, in_place: bool=False, allow_unrelated: bool=False, auto_route: bool=False,
                        previews: Annotated[bool, Field(description="要前后截图时在预检即传 true，正式提交沿用 next_args。适用 GTX 普通属性及 GTX/GTY 布局，返回 before_preview 和 preview。")]=False,
                        linked_states: Annotated[bool, Field(description="仅 GTY 指定位开关的联动文本属性。GTX 请省略。")]=False) -> dict[str, object]:
        """GTY 支持基本画面矩形；SW_03 点动位开关须显式 linked_states=true 才能同时修改 ON 与 OFF 字号或文本颜色。GTX 支持布局和属性。需要截图时，矩形及 GTX 普通属性在预检和正式提交均传 previews=true，勿重复请求 gt_preview。阻断可查 check_evidence，禁止自动放行。写后检查 verification 和 delivery_ready，review_required=true 时不可判为通过。属性预检可传 auto_route=true 自动选择执行方式，仅 ready=true 时使用 next_args。配色先传 dry_run=true 批量核验原厂编号及属性，检查 ready、items、blockers。非连续编号禁止粘贴。简单注释文字色、字号、同规格点阵字体、水平对齐、垂直对齐和固定画面切换 Rect_12 的 ON/OFF 图形颜色、边框色可传 in_place=true 原位修改 1 至 32 项，预检也须同参数。allow_unrelated 与 allow_existing 同时为 true 时原位模式还允许目标页其他可核实编号的越界警告。共享注释需 shared=true，单独提交 group、number、field(T1/T2/Color)、old、value，影响全部引用。其他每项传 screen、id、before、after。矩形用 [x,y,宽,高] 并传实际 width、height。颜色另传 field，after 可传六位 RGB、#RRGGBB、RGB(r,g,b) 或三整数数组，before 必须保留对象表原值。用 output_project_id 核验副本。A1 SW_02 位开关支持单项 OFF图形库配色，蓝色和红色互换，ON 须为蓝色。单个 W 窗口按自身尺寸单独提交。单独传 allow_existing=true 仅容许其他画面不变的越界和重叠警告。不可混批。自动建立副本、检查和冷重开。配色失败保留 call_id、stage 和 error_code。写入中断不重放。"""
        series=store.get(project_id)["series"]
        if series==3000 and all(isinstance(c,PropertyChange) for c in changes):
            from gt_gty import plan
            if not linked_states or any((allow_existing,allow_unrelated,shared,width,height,previews)):
                raise ValueError("GTY 文本属性同时改变 OFF 和 ON，须明确 linked_states=true。单独预览，不允许放行警告")
            rows,_=await source_rows(project_id)
            targets=plan(rows,changes)
            args=dict(changes=[c.model_dump(mode="json") for c in changes])
            if dry_run:
                return dict(ok=True,ready=True,dry_run=True,requested=len(changes),objects=len(targets),
                            states=["OFF","ON"],native_verified=False,
                            scope="静态候选。正式写入仍须验证原厂属性框、零警告及冷重开。",
                            next_tool="gt_modify",next_args=dict(project_id=project_id,linked_states=True,**args))
            return await run(project_id,"gt_gty_patch",args,resume)
        if linked_states:
            raise ValueError("linked_states 仅用于 GTY 联动文本属性")
        if series==3000:
            if not all(isinstance(c,Placement) and c.screen.startswith("B-") for c in changes):
                raise Problem("UNSUPPORTED","GTY 仅支持基本画面编号矩形或已适配位开关的联动属性，须分批")
        elif series!=2000:
            raise Problem("UNSUPPORTED","GTW 请使用 Standard 的 gt_project 系列工具")
        args = dict(changes=[c.model_dump(mode="json") for c in changes])
        if previews:
            if len({c.screen for c in changes if isinstance(c, Placement)}) > 64:
                raise ValueError("布局合并截图每批最多 64 个画面")
            if shared or any(isinstance(c,(SharedEdit,PaletteChange)) for c in changes):
                raise ValueError("合并截图仅适用于矩形和普通属性")
            args["previews"]=True
        if auto_route:
            if in_place or not all(isinstance(c,PropertyChange) for c in changes):
                raise ValueError("auto_route 仅用于属性清单，勿同时传 in_place")
            in_place=choose_route(changes)
        if all(isinstance(c, (PropertyChange, PaletteChange)) for c in changes):
            from gt_validation import patch_rejection
            rejected = patch_rejection(changes, in_place=in_place, dry_run=dry_run,
                                       allow_existing=allow_existing, allow_unrelated=allow_unrelated,
                                       previews=previews, managed_output=True)
            if rejected:
                return rejected
        elif in_place:
            raise ValueError("in_place 仅适用于 GTX 普通属性清单")
        if allow_unrelated:
            if not (allow_existing and in_place):
                raise ValueError("allow_unrelated 需 in_place 和 allow_existing")
            args["allow_unrelated"] = True
        if in_place:
            args["in_place"] = True
        if dry_run and all(isinstance(c,Placement) for c in changes):
            from gt_batch import prepare
            if shared or allow_existing or resume or not (1<=width<=8192 and 1<=height<=8192):
                raise ValueError("布局预检须传实际画布尺寸，不可混入其他操作")
            rows,_=await source_rows(project_id)
            if series==3000:
                from gt_context import read
                display=read(store.root/(project_id+".cache")).get("display") or {}
                if display.get("logical_resolution") and display["logical_resolution"]!=[width,height]:
                    raise ValueError("GTY 画布尺寸与工程不符")
            todo,targets=prepare(rows,changes,width,height)
            return dict(ok=True,ready=True,dry_run=True,requested=len(targets),
                        pending=sum(map(len,todo.values())),native_verified=False,
                        preview_plan=preview_plan(changes,previews),
                        scope="静态矩形核对。写入仍须原厂检查和冷重开。",
                        next_tool="gt_modify",next_args=dict(project_id=project_id,**args,width=width,height=height))
        if dry_run:
            import gt_background
            if shared or width or height or resume or not all(isinstance(c,(PropertyChange,PaletteChange)) for c in changes):
                raise ValueError("属性预检不接受尺寸、共享修改或恢复")
            info=store.get(project_id)
            result=await gt_background.execute("gt_gtx_patch",dict(**args,path=info["path"],
                expected_sha256=info["sha256"],dry_run=True,allow_existing=allow_existing))
            result["preview_plan"] = preview_plan(changes,previews)
            if result["ready"]:
                result.update(next_tool="gt_modify",next_args=dict(project_id=project_id,**args,
                              allow_existing=allow_existing,dry_run=False))
            else:
                result.update(retryable=False,hint="查看 authorization_required、blockers 和不合格项，未经授权不得放行。不要重试相同清单。")
            return result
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
        started=time.perf_counter()
        return provenance(store.task(task_id, cancel),started,lookup=True)
