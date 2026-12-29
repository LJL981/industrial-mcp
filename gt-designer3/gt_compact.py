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
from gt_visual import Drawing, Maintenance
from gt_maintenance import ProtectedImage
from gt_layers import Layer
from gt_builder import Plan
from gt_plan_review import BuildReview
from gt_contracts import Frame, ObjectExport, compare_export, engineering_preflight, native_constraints
from gt_migration import Conversion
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
    from gt_validation import patch_rejection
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
    async def gt_build(plan: Plan | Conversion, dry_run: bool=True, output: str="", task_id: str="", resume: bool=False,
                       comparison: Annotated[BuildReview | None, Field(description="仅离线预检。baseline 原清单、before_save_windows 与 cold_windows 调用方提供的按页配置。")] = None,
                       samples: Annotated[list[Frame] | None, Field(max_length=32, description="仅限新建预检。按顺序传原始16位字 words 和可选 bits，无设备连接。")] = None,
                       object_export: Annotated[ObjectExport | None, Field(description="仅预检，可对照已导出的原厂对象 CSV，传本地绝对路径与 SHA-256。")] = None,
                       before_save_export: Annotated[ObjectExport | None, Field(description="仅建页预检。保存前对象 CSV 的 path 和 sha256，与 object_export 的冷开表成对核对，不接受同一文件。")] = None,
                       evidence_receipt: Annotated[ObjectExport | None, Field(description="仅离线复核空页模板、引用建页或独立建窗构建。传原清单及本地 receipt.json 的 path 和 sha256，校验同目录工程和 4 或 5 份 CSV。")] = None,
                       screen_export: Annotated[ObjectExport | None, Field(description="仅预检。原厂全部画面 CSV 的 path 与 sha256，核对画面号、类型、标题。")] = None) -> dict[str, object]:
        """engineering.page_creation_plan 列出每页来源、尺寸及 fixed_switches 的目标、动作和两状态。engineering.cold_readback 按页列出另需冷开读取的属性目标。grouped 表示可合并遍历，不能据此宣称原厂通过。position_object 标识另验的叠加位置，遇到时另记 position_step。预检 engineering.repeated_layouts 按第 22.7 节对照同页等距对象与各地址差值，dispatch=false，不执行复制。groups 的 members 逐项列出地址，count_including_source 含源项。comparison.input_confirmation 用 samples 的系统信号 2-1、1-1 各自 b4 和数值输入编号核对用户 ID 与复位，不证明 PLC 保存。comparison.screen_scripts 核对独立目录的 TXT、画面绑定和最新八字脚本历史，不能证明实际反馈。comparison.copy_trial 传 source_export 和 batches 中的 screen、source_items，另传 object_export 检查复制后新增项和未动项。传对象表后看 export_comparison.sequence_comparison 或 stage_comparison 各阶段的 sequence_comparison。unknown 未证实。建页对象表和回执复核的 row_identity 统计主记录、子记录、无 ID 文本及同页 ID、坐标冲突，unique 不表示允许编辑。dynamic.items 的 unicode_capacity 按样本分别核对 UTF-16 字数和半角显示位数，字体和运行效果另验。建页时 gt_task.message 显示页内序号，冷开属性故障看 cold_text、cold_input 和画面号。按机型看 page_creation.reference_switch.verified_targets 和 pending_targets 逐项判定 B/W、native.verified_sizes 与 reference_controls.verified_kinds。未验证的目标、尺寸或控件单独列入 native_limits。writer_available 只说明适配范围，执行仍需 executable=true。comparison 只用于 dry_run。baseline 按页号、序号对照原清单和绑定角色。before_save_windows 与 cold_windows 对照两阶段按页叠加配置。captures 为各页 PNG 的 screen/path/sha256，reedit_export 是另一次对象 CSV，均不证明来源。measures 按 screen/item 指定全角像素宽度、行高和容量。samples 可传 time_ms、base、words 和 bits，按原始值解码，区分完成、取消、应答、超时。字符串的 words 含终止符，offset_words 和 reserved_words 单项计，stride_words 为索引步长。结果见 engineering.comparison、dynamic 和 samples。comparison.sample_orders 对仅显示格式的 REAL 逐项指定 screen、item、device 和 word_order，仅供 samples 读数。window_layout 的 cross_page_touches 核对窗口内对象与基本页控件之间的相交。page_creation.method=native 用于无外部来源的独立建窗，native_window_pending 时禁止执行。预检看 geometry_summary 和 engineering.geometry。width_risk_count 统计 GTY 数据控件字宽取整风险，boxes 的 width_hint 仅供核对，含逐项边界与相交，MCP 不调整排版。execution_conditions 区分清单、路径及执行环境。字开关除核对控件类型外还须检查 reference_controls.word.verified_values，word_constant_pending_native 表示该常数未通过实测。引用建页的字开关、点动位开关和位指示灯需显式尺寸，支持 UD明朝、UDP明朝离线对照。reference_switch_pending_native 和 reference_control_pending_native 表示尚未通过隔离实写，禁止执行。before_save_export 与 object_export 可传两份不同的保存前、冷开对象 CSV 及各自摘要，结果见 engineering.stage_comparison，不证明原厂运行。plan.page_creation 可显式传 method=reference，在 GT37**-WX、iQ-F 新工程中从空白 B-1 增加基本页。reference 的 W 页须同时传 page_creation.window_source={path,sha256}，可信同机型空白 GTY 仅含无标题 B-1 和全屏 W-1。只支持 1280×800 窗口。禁止混用 empty_template、复制、恢复或编辑。evidence_receipt 传原建页或模板清单、receipt.json 的 path 及 sha256，在 dry_run 时离线核对同目录工程与全部 CSV，不重开工程，结果见 evidence_review。plan.screen_switch 仅设置全局重叠窗口1控制字，按 before=GD101 原值校验。不得代替 PLC 反馈或叠加窗口。ready 仅代表静态清单有效。executable=false 时不写。GTY 新对象路径支持 GT37**-WX、iQ-F、空标题 B-1 的默认 D 地址数值和字符串（UD明朝）及固定返回 B-1 的切换开关（UDP明朝）。超出范围看 native_limits。overlays 可用 configuration_only=true 明确只配置叠加窗口1，限 GT37**-WX 建页、一个基本页、原点、关闭值 0、D 控制字和全部窗口目标。原厂配置证据见 overlay_configuration，反馈字仍仅供预检。item.string_spec 和 number_spec 声明字符串和数值属性，samples 可离线核对原始字。GTY 数值显示 number_spec 可传 format=int16，或 format=REAL、display_only=true、decimals=0 或 2。字符串 item.character_code=Unicode 仅设置字符代码。建页的 Unicode 字符串显示可同时声明 string_spec，限 utf-16-le、direct、零偏移、words=display_digits，reserved_words 包括保留空间。PLC 终止规则另验。建页的 Unicode 字符串显示可另传 display_digits=1 至 64，须指定宽高，宽度为显示位数的整数倍，每位监视一个 D 字。建页的数值输入可显式声明 number_spec.input_configuration=permit_and_notify，REAL、decimals=2，M 许可位 enabled_bit、写入结束 ON 位 complete_bit，completion_source=got_event。核对 input_settings，PLC 应答和量程另验。其余高级声明看 engineering 和 blockers。offline_only=true、native_session_ready=false 或 native_build=wizard_blocked 时停止原厂操作。mode=convert 使用原厂向导从 GTX 另存 GTY。指定 project_id、model、width、height、scaling=fit/keep 和 scale_windows。未传 mode、empty_template 和 page_creation 时使用普通新建。可用 plan.empty_template={path,sha256} 在 GT37**-X/WX、iQ-F 空页 GTY 的副本上写入文本、固定 B/W 切页和默认 D 数据控件。须声明所有页号、标题、窗口尺寸。预检可传 screen_export 和 object_export 对照原厂全部画面及对象 CSV，使用 path 和 sha256。仅查看 engineering.screen_comparison 和 export_comparison，无执行参数。先核实模板可信，正式执行才检查现有页面与零对象，不建页、不清空、不支持恢复。GT25**-W 800×480 轮廓黑体或 GT37**-WX 1280×800、GT37**-X 1024×768、GT37**-FH 1920×1080 支持 UD明朝、UDP明朝、微软雅黑或 UD黑体。可按 item.font 覆盖 plan.font，GTY 原厂数值和字符串下拉框可见 UD明朝和 UD黑体，受检空页适配仅支持 UD明朝。两种明朝默认逐状态核对字名，不要求轮廓。首屏 B-1。先预检，正式调用指定新目录。离线 GB/GD/M/D/X/Y，禁止写入 X。位开关的 lamp_device、visible_when_on、enabled_when_on 分别指定反馈、显示和操作允许位。开关 action 指定单一动作。visible_when_off、enabled_when_off 与同类 ON 条件互斥。groups 定义多列共享注释，注释显示传 group/comment。画面调用 target 指向 W 页，可指定 W 页尺寸。位图传 image/image_sha256 和尺寸。单页最多128项，整单最多1200项。edits 的 copy 可通过 bindings 按 x、y、field、before、after 显式重绑，差异页重新绘制。native_copy=true 对完全相同的基本页启用原生复制，checkpoint_pages 指定保存间隔。用预检 task_id 查询 gt_task。仅原清单和原输出可显式 resume=true 恢复。看 unresolved 和 delivery_ready。"""
        import gt_background
        from gt_builder import copy_map,native_build_status,requires_fresh_build
        from uuid import uuid4
        if comparison is not None and (not dry_run or isinstance(plan,Conversion) or evidence_receipt):
            raise ValueError("清单和按页读数仅用于新建预检，不接受转换、执行或回执")
        if before_save_export and (not dry_run or not object_export or isinstance(plan,Conversion)
                                   or not plan.page_creation or evidence_receipt):
            raise ValueError("保存前对象表仅支持引用建页预检，须同时传 object_export 且不混用完整回执")
        if evidence_receipt and (not dry_run or isinstance(plan,Conversion) or not plan.checked_pages
                                 or samples is not None or object_export or screen_export or task_id or output or resume):
            raise ValueError("完整证据只接受单独的建页或空页模板预检，不能混合其他参数")
        if samples is not None and (not dry_run or isinstance(plan,Conversion) or not samples):
            raise ValueError("原始字采样仅允许非空的新建预检")
        if (object_export or screen_export) and (not dry_run or isinstance(plan,Conversion)):
            raise ValueError("对象表与画面表对照只允许新建预检")
        if isinstance(plan,Conversion):
            if task_id or resume:raise ValueError("跨系列转换不支持构建恢复")
            from gt_migration import validate
            source=store.get(plan.project_id)
            validate(plan,source)
            if dry_run:
                if output:raise ValueError("预检不接受输出目录")
                return dict(state="validated",mode="convert",delivery_ready=False,verification="preflight",source_sha256=source["sha256"],native_check=False,
                            risks=["分辨率、窗口位置、字体和驱动需单独复核"],next_tool="gt_build",
                            next_args=dict(plan=plan.model_dump(),dry_run=False))
            if not output.strip():raise ValueError("指定新输出目录")
            return await gt_background.execute("gt_convert",dict(plan=plan,path=source["path"],
                expected_sha256=source["sha256"],output=output),progress=app.get_context().report_progress,timeout=300)
        if dry_run and (output or task_id or resume):
            raise ValueError("预检不接受输出路径、任务号或恢复")
        if resume and requires_fresh_build(plan):
            reason="引用建页" if plan.page_creation else "空白模板" if plan.empty_template else "控制字任务" if plan.screen_switch else "原厂格式任务"
            raise ValueError(reason+"不支持恢复，请用新目录重新预检")
        plan,counts,review,blockers=engineering_preflight(plan,samples,measures=comparison.measures if comparison else (),
                                            sample_orders=comparison.sample_orders if comparison else ())
        native=native_build_status(plan.series)
        limits=native_constraints(plan)
        if before_save_export:
            from gt_recheck import compare_stages
            review["stage_comparison"]=compare_stages(plan,before_save_export,object_export,layouts=review.get("repeated_layouts"))
        elif object_export:
            review["export_comparison"]=compare_export(plan,object_export,layouts=review.get("repeated_layouts"))
        if screen_export:
            review["screen_comparison"]=compare_export(plan,screen_export,screens=True)
        if comparison is not None:
            from gt_plan_review import compare
            review["comparison"]=compare(plan,comparison,review,(before_save_export,object_export),frames=samples)
        geometry=review["geometry"]
        env=dict(native_build=native,native_limits=limits,offline_only=gt_background.offline_only(),
                 isolation_suspension=gt_background.isolation_suspension(),
                 geometry_summary={k:geometry[k] for k in ("invalid_count","unknown_count","overlap_count","overlaps_truncated","width_risk_count")},
                 native_limit_counts=dict(Counter(i["reason"] for i in limits)),
                 native_session_ready=gt_background.session_readiness())
        env["execution_conditions"]=dict(plan_valid=not blockers,path_available=not limits,
                                         session_ready=env["native_session_ready"],offline_only=env["offline_only"],
                                         review_only=bool(evidence_receipt or object_export or screen_export or comparison or samples))
        if comparison is not None:
            comp=review["comparison"]
            delta=comp.get("baseline",{})
            roles=delta.get("binding_roles",{})
            env["comparison_summary"]=dict(incomplete=comp["incomplete_comparisons"],
                          changed_fields=delta.get("changed_fields"),only_overlays_changed=delta.get("only_overlays_changed"),
                          missing_bindings=sum(v["count"] for v in roles["missing"]) if roles else None,
                          extra_bindings=sum(v["count"] for v in roles["extra"]) if roles else None)
            if "input_confirmation" in comp:
                env["comparison_summary"]["input_confirmation"]={k:comp["input_confirmation"][k] for k in
                        ("status","confirmed_cycles","unobserved_user_ids","plc_ack_verified")}
            if "screen_scripts" in comp:
                env["comparison_summary"]["screen_scripts"]={k:comp["screen_scripts"][k] for k in
                        ("bindings_matched","history_counts","feedback_verified")}
            if "copy_trial" in comp:
                env["comparison_summary"]["copy_trial"]=comp["copy_trial"]["status"]
        if plan.empty_template:
            env.update(build_origin="empty_template", created_pages=False,
                       template_sha256=plan.empty_template.sha256, template_checked=False,
                       pending_checks=["display","pages_and_titles","window_sizes","zero_objects","communication"])
        elif plan.page_creation:
            window=plan.page_creation.window_source
            from gt_page_creation import origin
            env.update(build_origin=origin(plan),external_window_source=bool(window),
                       window_source_sha256=window.sha256 if window else None,
                       planned_additions=[p.screen for p in plan.pages[1:]],created_pages=False,
                       pending_checks=["wizard_blank","screen_delta","zero_objects","cold_inventory"]+
                                      (["window_source"] if window else []))
        if plan.screen_switch:
            env["screen_switch"]=dict(scope="project",configuration_verified=False,
                                      runtime_feedback_verified=False,**plan.screen_switch.model_dump())
        if before_save_export:
            env["stage_exports_consistent"]=review["stage_comparison"]["consistent"]
        if blockers:
            return dict(ok=False,ready=False,delivery_ready=False,state="blocked",native_check=False,
                        series=plan.series,operation="build",verification="blocked",error_code="INVALID_PLAN",
                        blockers=blockers,blocker_counts=review["blocker_counts"],engineering=review,
                        executable=False,dispatched=False,**env,**counts,
                        message="工程预检阻断，核对 blockers 中的属性及支持依据",retryable=False)
        if evidence_receipt:
            from gt_recheck import review as recheck
            proof=recheck(plan,evidence_receipt)
            if plan.page_creation:
                env.update(created_pages=proof["created_pages"],pending_checks=[])
            return dict(state="reviewed",verification="offline_evidence",native_check=False,ready=False,
                        delivery_ready=False,executable=False,dispatched=False,evidence_review=proof,
                        consistent=proof["consistent"],checks_clean=proof["checks_clean"],**counts,**env)
        executable=not env["offline_only"] and env["native_session_ready"] and not limits and not env["execution_conditions"]["review_only"]
        if dry_run:
            task_id="B"+uuid4().hex[:24]
            from gt_acceptance import preflight
            result=dict(state="validated",native_check=False,task_id=task_id,copy_sources=copy_map(plan),
                        executable=executable,engineering=review,**env,**preflight(plan),**counts)
            if executable:
                result.update(next_tool="gt_build",next_args=dict(plan=dict(plan.model_dump(exclude_defaults=True),
                    requirements=plan.requirements.model_dump(exclude_none=True)),task_id=task_id,dry_run=False))
            return result
        if limits:
            return dict(ok=False,ready=False,executable=False,dispatched=False,delivery_ready=False,
                        verification="blocked",native_check=False,state="blocked",**env,
                        error_code="UNSUPPORTED",message="隔离路径存在已知限制，请核对 native_limits",retryable=False)
        if not executable:
            raise gt_background.IsolationError("当前为离线评审、输入会话不可用或向导受阻，未启动构建")
        if not output.strip():
            raise ValueError("指定新输出目录")
        from gt_build_jobs import run,build_deadline
        if resume and not task_id:raise ValueError("恢复需要原 task_id")
        return await run(plan,output,task_id or "B"+uuid4().hex[:24],resume,
                         app.get_context().report_progress,build_deadline(plan,counts))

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
                         auto_page: bool=False, changes: list[PropertyChange | Placement | Drawing | Maintenance] | None=None,
                         linked_states: Annotated[bool, Field(description="仅 GTY 联动文字核验传 true。GTX 的 OFF 和 ON 图形颜色按原清单分别核验，省略此参数。")]=False) -> dict[str, object]:
        """原工程与 output_project_id 对比。传原 changes 严格核验所有导出字段，层序、位图像素与置底只能查写入回执，GTY 文本需 linked_states=true，GTX 禁用此参数。检查 plan_matched/review_required。GTY 预期不符见 mismatches。languages=true 单独比较 GTX 共享注释。"""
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
                       mode: Literal["native","summary","navigation","addresses","input","outside","capabilities","editable","text_metrics","languages","inventory","manifest","clearance","coverage","visual_inventory","object_inventory","asset_inventory","state_inventory","communication","screen_switch","window_instances"]="native",
                       width: int=0, height: int=0, screen: str="", object_id: int=0,
                       offset: int=0, limit: int=20, font: str="", pixel_size: int=0, auto_page: bool=False,
                       min_gap: int | None=None, baseline: str="", changes_only: bool=False,
                       language: str="all", issues_only: bool=False,
                       refresh: Annotated[bool, Field(description="native 或 manifest+include_native 新检查。不得和 resume 同传，失败回执不能靠刷新绕过。")]=False,
                       output: Annotated[str, Field(description="仅 manifest。自动建父目录，目标须不存在。")]="",
                       include_native: Annotated[bool, Field(description="仅 manifest。复用同版本原厂检查与对象表，refresh=true 强制新检查。")]=False,
                       include_languages: Annotated[bool, Field(description="仅 GTX 的 manifest 清单可附共享注释。")]=False,
                       reported_addresses: Annotated[list[str] | None, Field(description="仅 mode=manifest。按原顺序逐项提供待核对的地址，勿预先去重。")]=None) -> dict[str, object]:
        """screen_switch 读取 GTY 副本中基本画面、重叠窗口和叠加窗口的原厂软元件设置，不含运行状态。communication 从磁盘副本读取原厂连接和端口设置。未知字段为 null，禁用地址并非已启用。state_inventory 查各状态字体及注释引用，无法据字族确认轮廓时标为 null。object_inventory 查对象摘要 key 和整页 page_keys，asset_inventory 查图片实例。window_instances 查窗口引用、影响页及占位尺寸，可传 baseline 对照全工程。visual_inventory 查询原生图元候选及外观能力。默认原厂检查。manifest 可传 include_native=true 合并原厂检查。refresh 强制新检查，receipt 为历史回执。manifest 导出完整 CSV、JSON、哈希与统计，output 可传新本地目录，GTX 可 include_languages=true，reported_addresses 传逐个地址的完整清单核对遗漏、多余和重复。EDITOR_START_TIMEOUT 仅在可重试时等待 retry_after_ms 毫秒后按 next_args 显式 resume 一次。clearance 查输入控件，coverage 查所有矩形，须传 min_gap（0 仅相交），baseline 可传旧工程标识，changes_only 过滤未变化项。inventory 汇总地址与跳转，按顶层 next_offset 同步续读。auto_page=true 每类最多1000项。languages 读 GTX 共享注释。text_metrics 自动测直接文本和 GTX 共享注释，language 可选 all/direct/T1/T2，issues_only 只列负余量，baseline 传旧 project_id 对比。font、pixel_size 可省略。summary 概况，navigation 跳转，addresses 地址，input 和 outside 须给宽高，capabilities 单项能力须给画面和编号。editable 批量列 GTX/GTY 原位属性与原值，可用 screen 过滤。"""
        if auto_page:
            limit = 1000
        if refresh and (mode!="native" and not (mode=="manifest" and include_native) or resume):
            raise ValueError("refresh 仅适用于 native 或 manifest+include_native 新检查，不能与 resume 合用")
        if mode!="manifest" and (output or include_native or include_languages or reported_addresses is not None):
            raise ValueError("output、include_languages 和 reported_addresses 仅用于 manifest。核对地址清单请用 mode=manifest，mode=addresses 仅查询地址。")
        if mode in ("communication","screen_switch"):
            import gt_background
            if resume or screen or offset or baseline or object_id or min_gap is not None or language!="all" or issues_only or changes_only:
                raise ValueError(f"{mode} 只接受完整工程")
            info=store.get(project_id)
            if info["series"] not in (2000,3000):raise Problem("UNSUPPORTED","仅 GTX/GTY")
            params=dict(path=info["path"],expected_sha256=info["sha256"])
            if mode=="screen_switch":
                if info["series"]!=3000:raise Problem("UNSUPPORTED","画面切换设置仅读 GTY")
                params.update(screen_switch=True)
            return await gt_background.execute("gt_network_read",params)
        if mode=="manifest":
            if resume or screen or offset or baseline or object_id or min_gap is not None or language!="all" or issues_only or changes_only:
                raise ValueError("manifest 为完整工程清单，不可限定画面、偏移或混用其他模式参数")
            from gt_manifest import export_manifest, _destination
            info=store.get(project_id)
            if include_languages and info["series"]!=2000:
                raise Problem("UNSUPPORTED","共享注释仅支持 GTX")
            from gt_context import digest
            if output:
                _destination(output)
            native=None
            if include_native:
                if info["series"] not in (2000,3000):
                    raise Problem("UNSUPPORTED","合并原厂检查仅适用于 GTX 和 GTY")
                task=await run(project_id,"gt_project_audit",{},False,refresh=refresh)
                if task.get("state")!="done" or not task.get("ok"):
                    return task
                from pathlib import Path
                table=Path(task["export"])
                if task["source_sha256"]!=info["sha256"]:
                    raise Problem("STALE_PROJECT","原厂检查版本不符")
                meta=dict(object_table_sha256=task["artifacts"][str(table)],object_table_origin="gt_project_audit",
                          object_table_age_seconds=task.get("cache_age_seconds"),display=task.get("display",{}))
                native={k:task[k] for k in ("task_id","cache_source","errors","warnings","check","export")}
                native["check_sha256"]=task["artifacts"][task["check"]]
            else:
                table=await store.table(project_id)
                meta=store.cache_info(project_id)
            rows=records(table)
            if digest(table)!=meta["object_table_sha256"]:
                raise Problem("OUTPUT_CHANGED","读取时对象缓存变化")
            comments=await all_languages(info) if include_languages else None
            result=export_manifest(rows,dict(info,**meta),output,languages=comments,reported_addresses=reported_addresses,native=native)
            if native:
                result.update(native=native,cache_source=native["cache_source"])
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
        if mode=="window_instances":
            from gt_layers import windows
            from gt_verification import window_changes
            rows,info=await source_rows(project_id)
            result=windows(rows,screen,offset,limit)
            if baseline:
                old,other=await source_rows(baseline)
                if not info or not other or other["series"]!=info["series"]:
                    raise ValueError("窗口对照需要同系列工程")
                result["project_delta"]=window_changes(old,rows)
            return result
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
        if mode=="state_inventory":
            from gt_migration import evidence
            ev=evidence([x for x in rows if not screen or x["screen"]==screen.upper()])
            items=[dict(v,kind=k) for k in ("fonts","comments") for v in ev.pop(k)]
            return dict(**page(items,offset,limit),**ev,scope="导出的各状态和注释引用。未核对完整语言库。")
        if mode in ("object_inventory","asset_inventory"):
            from gt_maintenance import inventory
            return inventory(rows,screen,offset,limit,mode=="asset_inventory")
        if mode=="visual_inventory":
            from gt_visual import inventory
            if not info:
                raise ValueError("视觉探测请传 project_id")
            return inventory(rows,info["series"],screen,offset,limit,width,height)
        if mode=="editable":
            if not info or info["series"] not in (2000,3000):
                raise Problem("UNSUPPORTED","原位属性候选只支持 GTX、GTY")
            result=analysis.editable(rows,info["series"],screen,offset,limit)
            result["objects_in_scope"]=sum(not screen or r["screen"]==screen.upper() for r in rows)
            if result["objects_in_scope"] and not result.get("total"):
                result["hint"]="有对象，但本版本没有适配的可编辑属性"
            return result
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
    async def gt_preview(project_id: str, screen: str | list[str], resume: bool=False, asset_hashes: bool=False, native_groups: bool=False) -> dict[str, object]:
        """native_groups=true 查询适配 GTX/GTY 页局部组合成员和 key。asset_hashes=true 核对位图原生像素与 JPEG 摘要。window_render 列出同批调用窗口区域核对结果。同传 B 与 W 页可返回 window_sizes 截图像素及逻辑尺寸估计。已有修改前后截图请先查写入回执。GTX、GTY。单次隔离生成一个或最多64个 B/W 画面号数组的原厂 PNG，返回目录。EDITOR_START_TIMEOUT 仅在可重试时等待 retry_after_ms 毫秒后按 next_args 显式 resume 一次。"""
        if store.get(project_id)["series"] not in (2000,3000):
            raise Problem("UNSUPPORTED", "原厂截图仅支持 GTX、GTY")
        result=await run(project_id, "gt_design_preview", {"screens":screens(screen),**({"asset_hashes":True} if asset_hashes else {}),**({"native_groups":True} if native_groups else {})}, resume)
        if result.get("ok") and any(p.startswith("W-") for p in result.get("screens",[])):
            from gt_layers import preview_sizes
            result["window_sizes"]=preview_sizes(result["images"],result.get("display",{}).get("logical_resolution"))
        return result

    @expose
    async def gt_modify(project_id: str, changes: list[Placement | PropertyChange | PaletteChange | SharedEdit | Drawing | Layer | Maintenance]=Field(min_length=1,max_length=160),
                        width: int=0, height: int=0, resume: bool=False,
                        protected_images: list[ProtectedImage] | None=Field(None,min_length=1,max_length=128),
                        allow_existing: Annotated[bool, Field(description="仅明确授权后，允许非目标画面完全不变的既有越界与触控重叠。")]=False,
                        shared: bool=False, dry_run: bool=False, in_place: bool=False, allow_unrelated: bool=False, auto_route: bool=False,
                        previews: Annotated[bool, Field(description="要前后截图时在预检即传 true，正式提交沿用 next_args。适用 GTX 普通属性、GTY 联动文字及 GTX/GTY 布局，返回 before_preview 和 preview。")]=False,
                        linked_states: Annotated[bool, Field(description="仅 GTY 指定位开关的联动文本属性。GTX 请省略。")]=False) -> dict[str, object]:
        """protected_images 传 gt_preview(asset_hashes=true) 的 screen、rect、kind、sha256，保护图元批次的指定实例。already_satisfied 无需写入。GTX 1.410 独立维护批次用 object_inventory 的 key，可 object.delete、asset.remove、object.copy、object.transform、font.set、appearance.set。整页组合 object.group、object.ungroup、group.move 使用 page_keys，局部组传首成员 key 和其余成员摘要 include。指定 width,height，先 dry_run。GTX 1.410 可用 changes 传 op=screen.background、shape.create、shape.update、asset.import、asset.replace（图元需 seed={screen,rect}，新增可用 stack=back，位图缩放 scale=nearest 或 lanczos），layer.order 需 rect 和 direction=front/back/forward/backward，可混合布局及原位颜色。传实际 width,height。先 dry_run=true，核对 ready、items、blockers 和 check_evidence。获授权后用完整 next_args。截图预检即传 previews=true。矩形用 screen、id、before/after=[x,y,宽,高]，传 width、height。属性另传 field，before 保留原值，颜色 after 支持 #RRGGBB、RGB(r,g,b) 或三整数数组。GTY SW_03 点动位开关联动字号和文本颜色须 linked_states=true。GTX 属性可用 auto_route=true 或 in_place=true，二选一。非连续编号禁止粘贴。单个 W 窗口单独提交。共享注释 shared=true 影响全部引用。禁止自动放行警告。写后看 verification、delivery_ready 和 output_project_id。写入中断不重放。"""
        series=store.get(project_id)["series"]
        if any(isinstance(c,(Maintenance,Drawing,Layer)) for c in changes) or (any(isinstance(c,Placement) for c in changes) and any(isinstance(c,PropertyChange) for c in changes)):
            from gt_visual import plan
            from gt_maintenance import GROUP_OPS
            gty_groups=series==3000 and changes and all(isinstance(c,Maintenance) and c.op in GROUP_OPS and
                c.include and c.screen.startswith("B-") for c in changes)
            if (series!=2000 and not gty_groups) or any((shared,in_place,auto_route,linked_states,allow_unrelated,resume and dry_run)) or not all(isinstance(c,(Maintenance,Drawing,Layer,Placement,PropertyChange)) for c in changes):
                raise ValueError("GTY 只支持显式基本画面局部组合，GTX 1.410 支持基本画面图元、布局、层序与限定原位属性。")
            args=dict(changes=[c.model_dump(mode="json",exclude_none=True) for c in changes],
                      width=width,height=height,previews=previews,allow_existing=allow_existing)
            if protected_images:
                args["protected_images"]=[x.model_dump(mode="json") for x in protected_images]
            if dry_run:
                rows,info=await source_rows(project_id)
                imports=[c for c in changes if isinstance(c,Drawing) and c.kind=="bitmap"]
                if protected_images or imports:
                    from gt_maintenance import protected_images as verify_assets
                    from gt_visual import same_bitmap
                    pages=list(dict.fromkeys([x.screen for x in protected_images or []]+[c.screen for c in imports]))
                    proof=await run(project_id,"gt_design_preview",dict(screens=screens(pages),asset_hashes=True),False)
                    if proof.get("state")!="done" or not proof.get("ok"):
                        return dict(proof,dry_run=True,ready=False)
                    assets=proof["asset_hashes"]
                    verify_assets(assets,protected_images or [])
                    from gt_checks import rect
                    if any(isinstance(c,Maintenance) and c.op=="asset.remove" and
                           any(a["key"]==c.key and any(p.screen==a["screen"] and p.rect==tuple(a["rect"]) for p in protected_images or []) for a in assets)
                           for c in changes):
                        raise ValueError("保护实例禁止移除")
                    if imports and len(imports)==len(changes) and width>0 and height>0 and not any(c.stack for c in imports) and len({(c.screen,c.rect) for c in imports})==len(imports) and all(
                        (c.op=="asset.import" or c.rect==c.seed.rect) and
                        sum(1 for r in rows if r["screen"]==c.screen and rect(r["fields"])==c.rect)==1 and
                        any(a["kind"]=="位图" and a["screen"]==c.screen and tuple(a["rect"])==c.rect and
                            same_bitmap(c,a["sha256"]) for a in assets) for c in imports):
                        return dict(ok=True,dry_run=True,state="already_satisfied",ready=False,actual_changes=0,
                                    added_instances=0,source_sha256=info["sha256"],native_verified=True)
                    for c in imports:
                        if c.op=="asset.replace" and any(p.screen==c.screen and p.rect==c.seed.rect for p in protected_images or []):
                            raise ValueError("保护实例禁止替换")
                shapes,todo,targets=plan(rows,changes,width,height)
                return dict(ok=True,dry_run=True,ready=True,native_verified=False,
                            source_sha256=info["sha256"],drawings=len(shapes),moves=len(targets),maintenance=sum(isinstance(c,Maintenance) for c in changes),
                            layers=sum(isinstance(c,Layer) for c in changes),properties=sum(isinstance(c,PropertyChange) for c in changes),
                            scope="静态候选。正式执行核对图元来源、原厂画布、检查、冷重开与全部业务字段。",
                            next_tool="gt_modify",next_args=dict(project_id=project_id,**args))
            return await run(project_id,"gt_visual_edit",args,resume)
        if protected_images:raise ValueError("保护摘要仅适用于图元、维护、局部组或混合外观清单")
        if series==3000 and all(isinstance(c,PropertyChange) for c in changes):
            from gt_gty import plan
            if not linked_states or any((allow_existing,allow_unrelated,shared,width,height,in_place,resume and dry_run)):
                raise ValueError("GTY 文本属性同时改变 OFF 和 ON，须明确 linked_states=true。可选 previews=true，不允许放行警告或传 in_place")
            if not 1<=len(changes)<=32 or len({(c.screen,c.id,c.field) for c in changes})!=len(changes):
                raise ValueError("GTY 联动文字需要 1 至 32 项不重复属性")
            if previews and dry_run:
                pages=list(dict.fromkeys(c.screen for c in changes))
                original=await run(project_id,"gt_design_preview",dict(screens=pages),False)
                if original.get("state")!="done" or not original.get("ok"):
                    return dict(original,dry_run=True,ready=False)
            rows,_=await source_rows(project_id)
            targets=plan(rows,changes)
            args=dict(changes=[c.model_dump(mode="json") for c in changes])
            if previews:
                args["previews"]=True
            if dry_run:
                return dict(ok=True,ready=True,dry_run=True,requested=len(changes),objects=len(targets),
                            **(dict(before_preview_task=original["task_id"],preview_ms={"before":original.get("preview_ms",{}).get("after")}) if previews else {}),
                            states=["OFF","ON"],native_verified=False,preview_plan=preview_plan(changes,previews),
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
    async def gt_task(task_id: str, cancel: bool=False, export_to: str="") -> dict[str, object]:
        """凭 task_id 查询进度或结果。export_to 指向新目录，导出已完成任务全部证据，不与取消同用。cancel=true 请求取消正在执行的任务，随后复查最终状态。"""
        started=time.perf_counter()
        if export_to and cancel:
            raise ValueError("导出与取消不能同时使用")
        if task_id.startswith("B"):
            from gt_build_jobs import status
            if export_to:raise ValueError("构建证据在指定输出目录，禁止重复导出")
            result=status(task_id,cancel)
            if not result.get("ok",True) and not result.get("replayed"):
                result["cache_source"]="task_lookup"
            return result
        task=store.task(task_id,cancel)
        if export_to:
            from gt_bundle import export_task
            task.update(export_task(store,task_id,task,export_to))
        return provenance(task,started,lookup=True)
