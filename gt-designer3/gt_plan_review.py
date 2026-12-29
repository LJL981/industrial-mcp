"""Offline, explicit comparisons. Caller observations are never vendor certification."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from typing import Literal

from pydantic import Field

from gt_builder import Plan
from gt_contracts import Spec, ObjectExport
from gt_dynamic import DisplayMeasure
from gt_copy_review import CopyTrial
from gt_script_review import ScriptReview
from gt_input_review import InputConfirmation


class WindowReading(Spec):
    configuration_only: bool = False
    base: str = Field(pattern=r"^B-[1-9][0-9]{0,3}$")
    control_word: str | None = None
    feedback_word: str | None = None
    close_value: int | None = Field(None,ge=0,le=65535)
    targets: list[str] | None = Field(None,max_length=31)
    x: int | None = Field(None,ge=0)
    y: int | None = Field(None,ge=0)


class Capture(ObjectExport):
    screen: str = Field(pattern=r"^[BW]-[1-9][0-9]{0,3}$")


class SampleOrder(Spec):
    screen: str = Field(pattern=r"^[BW]-[1-9][0-9]{0,3}$")
    item: int = Field(ge=1,le=128)
    device: str = Field(pattern=r"^(?:GD|D)(?:0|[1-9][0-9]{0,3})$")
    word_order: Literal["low_first","high_first"]


class BuildReview(Spec):
    input_confirmation: InputConfirmation | None = Field(None,description="按 GOT3000 10.5 核对 samples 中的用户 ID 和两路 b4。不能证明 PLC 保存。")
    screen_scripts: ScriptReview | None = Field(None,description="GOT3000 画面脚本 TXT、绑定及八字历史。只做离线对照，不执行代码。")
    copy_trial: CopyTrial | None = Field(None,description="连续复制前的完整对象表和批次。须同时传复制后 object_export，仅读取 CSV。")
    sample_orders: list[SampleOrder] = Field(default_factory=list,max_length=1200,
        description="仅用于所给样本的 REAL 数值显示，须按画面、页内序号和设备地址逐一指定，仅限 display_only。")
    captures: list[Capture] = Field(default_factory=list,max_length=32)
    reedit_export: ObjectExport | None = None
    baseline: Plan | None = None
    measures: list[DisplayMeasure] = Field(default_factory=list,max_length=1200)
    before_save_windows: list[WindowReading] | None = Field(None,max_length=32)
    cold_windows: list[WindowReading] | None = Field(None,max_length=32)


def _digest(obj):
    return sha256(json.dumps(obj,sort_keys=True,ensure_ascii=False,separators=(",",":")).encode()).hexdigest()


def _compare_windows(plan, readings):
    if readings is None:
        return dict(status="absent",checks=[])
    checks=[]
    for base in sorted({x.base for x in [*plan.overlays,*readings]}):
        expected=[o for o in plan.overlays if o.base==base]
        actual=[o for o in readings if o.base==base]
        if len(expected)!=1 or len(actual)!=1:
            checks.append(dict(base=base,field="instances",expected=len(expected),actual=len(actual),
                               status="mismatch" if len(expected)<=1 else "ambiguous"))
            continue
        for k in ("control_word","feedback_word","close_value","targets","x","y"):
            a,b=getattr(expected[0],k),getattr(actual[0],k)
            if k=="feedback_word" and expected[0].configuration_only and a is None and b is None:
                continue
            if k=="targets":
                a=sorted(a)
                if b is not None:
                    b=sorted(b)
            status="unknown" if a is None or b is None else "matched" if a==b else "mismatch"
            checks.append(dict(base=base,field=k,expected=a,actual=b,status=status))
    counts=dict(Counter(c["status"] for c in checks))
    return dict(status="matched" if counts=={"matched":len(checks)} else "incomplete" if not checks or
                set(counts)<={"matched","unknown"} else "mismatch",checks=checks,counts=counts)


def _cross_page_touches(under,over,ox,oy):
    """22.11. An empty part of a superimpose window is not an input object."""
    from gt_build_review import PAIR_LIMIT
    counts=Counter()
    pairs=[]
    unknown=0
    for a in under:
        for b in over:
            t1,t2=(v["kind"].endswith(("开关","输入")) for v in (a,b))
            if not (t1 or t2):
                continue
            if not all(v["width"] and v["height"] for v in (a,b)):
                unknown+=1
                continue
            left,top=max(a["x"],b["x"]+ox),max(a["y"],b["y"]+oy)
            right=min(a["x"]+a["width"],b["x"]+ox+b["width"])
            bottom=min(a["y"]+a["height"],b["y"]+oy+b["height"])
            if left>=right or top>=bottom:
                continue
            relation="both_touch" if t1 and t2 else "base_touch" if t1 else "window_touch"
            counts[relation]+=1
            if len(pairs)<PAIR_LIMIT:
                pairs.append(dict(base_item=a["item"],window_item=b["item"],relation=relation,
                                  intersection_xywh=[left,top,right-left,bottom-top]))
    return dict(counts=dict(counts),unknown_pairs=unknown,pairs=pairs,truncated=counts.total()>len(pairs),
                pair_count=counts.total(),basis="declared_bounds",runtime_verified=False)


def window_layout(plan, geometry):
    """Measure content in window-local coordinates and touches in base coordinates."""
    pages={p.screen:p for p in plan.pages}
    boxes=defaultdict(list)
    for b in geometry["boxes"]:
        boxes[b["screen"]].append(b)
    layouts=[]
    for o in plan.overlays:
        for key in dict.fromkeys(o.targets):
            if key not in pages or not key.startswith("W-"):
                continue
            page=pages[key]
            w,h=page.width or plan.width,page.height or plan.height
            left,top,right,bottom=o.content_zone or [0,0,w,h]
            unknown=[]
            outside=[]
            for b in boxes[key]:
                if not b["width"] or not b["height"]:
                    unknown.append(b["item"])
                elif (b["x"]<left or b["y"]<top or b["x"]+b["width"]>right or b["y"]+b["height"]>bottom):
                    outside.append(b["item"])
            touches=[]
            uncertain=[]
            for b in boxes[o.base]:
                if not b["kind"].endswith(("开关","输入")):
                    continue
                if not b["width"] or not b["height"]:
                    uncertain.append(b["item"])
                elif (b["x"]<o.x+w and o.x<b["x"]+b["width"] and b["y"]<o.y+h and o.y<b["y"]+b["height"]):
                    touches.append(b["item"])
            layouts.append(dict(base=o.base,window=key,window_xywh=[o.x,o.y,w,h],
                    local_content_ltrb=[left,top,right,bottom],outside_content=outside,
                    cross_page_touches=_cross_page_touches(boxes[o.base],boxes[key],o.x,o.y),
                    unknown_bounds=unknown,base_touches=touches,unknown_touches=uncertain))
    return dict(scope="geometry_only",touch_behavior_verified=False,layouts=layouts)


def _bindings(plan):
    """Use counts by screen, kind, role and address; duplicate roles are meaningful."""
    result=Counter()
    def emit(parent,scope,keys):
        for key in keys:
            addr=getattr(parent,key)
            if addr:
                result[(page,kind,scope+key,addr)]+=1
    for p in plan.pages:
        page=p.screen
        for i in p.items:
            kind=i.kind
            emit(i,"",("device","lamp_device","visible_when_on","visible_when_off","enabled_when_on","enabled_when_off","target"))
            if i.number_spec:
                emit(i.number_spec,"number_spec.",("enabled_bit","complete_bit","ack_bit","cancel_bit"))
            if i.string_spec:
                emit(i.string_spec,"string_spec.",("index_word",))
    for o in plan.overlays:
        page,kind=o.base,"overlay"
        emit(o,"",("control_word","feedback_word"))
        for target in o.targets:
            result[(page,kind,"target",target)]+=1
    if plan.screen_switch:
        page,kind="project",plan.screen_switch.channel
        emit(plan.screen_switch,"",("control_word",))
    return result


def _diff_roles(expected,actual):
    def difference(a,b):
        return [dict(screen=k[0],kind=k[1],role=k[2],address=k[3],count=n)
                for k,n in sorted((a-b).items())]
    return dict(missing=difference(expected,actual),extra=difference(actual,expected),
                expected=expected.total(),actual=actual.total(),matched=(expected&actual).total())


def _inventory(plan):
    data={p.screen:p for p in plan.pages}
    rows={}
    for p in plan.pages:
        for n,i in enumerate(p.items,1):
            rows[(p.screen,n)]=dict(i.model_dump(exclude_defaults=True),font=i.font or plan.font)
    resources=Counter(i.image_sha256 for p in plan.pages for i in p.items if i.image_sha256)
    pages={k:dict(title=p.title,width=p.width,height=p.height,objects=len(p.items)) for k,p in data.items()}
    return pages,rows,resources


def _changes(before,after,items=False):
    for k in sorted(before.keys()|after.keys()):
        if before.get(k)==after.get(k):
            continue
        loc=dict(screen=k[0],item=k[1]) if items else dict(screen=k)
        a,b=before.get(k,{}),after.get(k,{})
        yield dict(**loc,change="added" if k not in before else "removed" if k not in after else "changed",
                   fields=[dict(field=f,before=a.get(f),after=b.get(f)) for f in sorted(a.keys()|b.keys())
                           if a.get(f)!=b.get(f)])


def compare_plans(plan, source):
    from gt_builder import compile_plan
    base=compile_plan(source,expand_only=True)
    before,after=base.model_dump(),plan.model_dump()
    changed=sorted(k for k in before if before[k]!=after[k])
    pa,ia,ra=_inventory(base)
    pb,ib,rb=_inventory(plan)
    return dict(before_sha256=_digest(before),after_sha256=_digest(after),
                matching="screen_and_ordinal",page_changes=list(_changes(pa,pb)),
                item_changes=list(_changes(ia,ib,True)),
                binding_roles=_diff_roles(_bindings(base),_bindings(plan)),
                bitmap_refs=dict(added=dict(rb-ra),removed=dict(ra-rb),unique_before=len(ra),
                                 unique_after=len(rb),embedded_bytes_verified=False),
                settings_changes=[dict(field=k,before=before[k],after=after[k]) for k in changed if k!="pages"],
                changed_fields=changed,only_overlays_changed=changed==["overlays"],
                overlay_added_only=changed==["overlays"] and not base.overlays and bool(plan.overlays),
                same_page_source=base.page_creation==plan.page_creation and base.empty_template==plan.empty_template)


def _captures(plan, files):
    from pathlib import Path
    from io import BytesIO
    from PIL import Image
    from gt_recheck import _file
    from gt_checks import require
    expected={p.screen:(p.width or plan.width,p.height or plan.height) for p in plan.pages}
    results={}
    seen=set()
    for spec in files:
        key=spec.screen
        path=Path(spec.path)
        require(key in expected and key not in results and path.suffix.lower()==".png" and
                _file(path)==spec.sha256,"截图页号、文件或摘要无效")
        with path.open("rb") as f:
            data=f.read(48*1024*1024+1)
        require(len(data)<=48*1024*1024 and sha256(data).hexdigest()==spec.sha256,"读取截图时内容已变化")
        with Image.open(BytesIO(data),formats=["PNG"]) as img:
            size=img.size
            require(img.width*img.height<=16000000 and getattr(img,"n_frames",1)==1,"截图超限或包含多帧")
            img.verify()
        with Image.open(BytesIO(data),formats=["PNG"]) as img:
            img.load()
        results[key]=dict(sha256=spec.sha256,size=list(size),expected=list(expected[key]),
                          dimensions_match=size==expected[key],duplicate_content=spec.sha256 in seen)
        seen.add(spec.sha256)
    return dict(files=results,missing=sorted(expected.keys()-results.keys()),content_verified=False)


def compare(plan, spec, engineering, original_exports=(), *, frames=None):
    results=dict(scope="caller_data_only",native_verified=False,runtime_verified=False,
                 before_save=_compare_windows(plan,spec.before_save_windows),
                 cold_reopen=_compare_windows(plan,spec.cold_windows))
    if spec.baseline is not None:
        results["baseline"]=compare_plans(plan,spec.baseline)
    results["captures"]=_captures(plan,spec.captures)
    if spec.reedit_export:
        from pathlib import Path
        from gt_contracts import compare_export
        from gt_checks import require
        path=Path(spec.reedit_export.path)
        results["reedit"]=compare_export(plan,spec.reedit_export,layouts=engineering.get("repeated_layouts"))
        require(not any(ref and path.samefile(ref.path) for ref in original_exports),"再编辑对照不得复用原对象表")
    gaps=[]
    if spec.input_confirmation:
        from gt_input_review import review as input_review
        confirmation=input_review(plan,spec.input_confirmation,frames,engineering)
        results["input_confirmation"]=confirmation
        if confirmation["status"]!="matched":
            gaps.append("input_confirmation")
    if spec.screen_scripts:
        from gt_script_review import review
        log=results["screen_scripts"]=review(plan,spec.screen_scripts)
        if not log["bindings_matched"]:
            gaps.append("screen_script_bindings")
        if set(log["history_counts"])-{"matched"}:
            gaps.append("screen_script_samples")
    if spec.copy_trial:
        from gt_copy_review import compare_copy
        results["copy_trial"]=compare_copy(plan,engineering.get("repeated_layouts"),spec.copy_trial,
                                           original_exports,spec.reedit_export)
        if results["copy_trial"]["status"]!="matched":
            gaps.append("copy_trial")
    if not engineering.get("screen_comparison",{}).get("matched"):
        gaps.append("screen_table")
    if not engineering.get("stage_comparison",{}).get("consistent"):
        gaps.append("before_save_and_cold_objects")
    if plan.overlays and any(results[k]["status"]!="matched" for k in ("before_save","cold_reopen")):
        gaps.append("window_configuration")
    if results["captures"]["missing"] or any(not i["dimensions_match"] or i["duplicate_content"]
                                             for i in results["captures"]["files"].values()):
        gaps.append("captures")
    if set(results.get("reedit",{}).get("counts",{}))!={"matched"}:
        gaps.append("reedit_fields")
    results.update(incomplete_comparisons=gaps,delivery_ready=False,
                   not_verified=["capture_origin_and_content","editor_reedit","embedded_resources",
                                 "native_check","runtime"])
    return results
