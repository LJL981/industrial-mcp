"""One read-only walk per page for cold GTY property checks. No cross-edit caches."""
from collections import defaultdict
import time

from gt_checks import require,rect


def _fields(item):
    from gt_numeric_input import supported
    if item.character_code:
        return "cold_text"
    if supported(item):
        return "cold_input"
    return None


def _position(plan):
    """The native position handle participates in Tab, but never appears in objects.csv."""
    from gt_overlay import _point,supported
    if plan.overlays and supported(plan,plan.overlays[0]):
        return _point(plan.overlays[0])
    return None


def describe(plan):
    """The list covers supplemental property reads, not the mandatory all-object export."""
    pages=[]
    if plan.series==3000 and plan.page_creation:
        point=_position(plan)
        for page in plan.pages:
            targets=[dict(item=n,stage=stage) for n,i in enumerate(page.items,1) if (stage:=_fields(i))]
            if targets:
                entry=dict(screen=page.screen,targets=targets,objects=len(page.items))
                if point and point["screen"]==page.screen:
                    entry["position_object"]=point
                pages.append(entry)
    return dict(scope="cold_property_reads",pages=pages,targets=sum(len(p["targets"]) for p in pages),
                grouped=any(len(p["targets"])>1 for p in pages),native_verified=False,dispatch=False)


def _rect(values):
    require(len(values)==4 and all(isinstance(v,str) and v.isascii() and v.isdecimal() for v in values),
            "冷开坐标栏未返回完整矩形")
    box=tuple(map(int,values))
    require(min(box[2:])>0,"冷开选择尺寸无效")
    return box


def _walk(w,page,known,targets,*,position=None):
    """One private Tab per observed selection. Never issue edits or replay keys on timeout."""
    import layout_gt as gt
    from gt_batch import _key,_wait_rect
    gt.require_private(clipboard=True)
    view=w.guard()
    require(w.series==3000 and w.screen==page.screen and targets and set(targets)<=known and
            len(known)==len(page.items)<=128,"冷开页或对象集合不符")
    selectable=set(known)
    if position is not None:
        require(position not in known and position==(0,0,1,1),"叠加位置与普通对象冲突或尺寸不符")
        selectable.add(position)
    def check():
        require(w.guard()==view and w.screen==page.screen and
                gt.active_gt.current_page(w.h)==page.screen+":"+page.title,"冷开核对期间画布或标题变化")
    def read():
        return tuple(gt.geometry(w.h))
    check()
    empty=("","","","")
    _key(w,view,gt.wc.VK_ESCAPE,0x10001)
    _wait_rect(read,empty,page.screen+" 清空原选择")
    seen=set()
    remaining=set(targets)
    previous=empty
    for step in range(1,len(selectable)+1):
        check()
        require(read()==previous,"冷开核对期间选择发生变化")
        _key(w,view,gt.wc.VK_TAB,0xf0001)
        deadline=time.monotonic()+1.6
        while True:
            time.sleep(.025)
            now=read()
            if now!=previous and all(now):
                break
            require(time.monotonic()<deadline,"冷开遍历未推进，未补发按键")
        _wait_rect(read,now,page.screen+" 确认选择")
        box=_rect(now)
        require(box in selectable,f"{page.screen} 冷开第 {step} 步选择未登记 {box}")
        require(box not in seen,f"{page.screen} 冷开第 {step} 步遍历重复 {box}")
        seen.add(box)
        previous=now
        if box not in remaining and box!=position:
            continue
        check()
        yield step,box
        check()
        require(read()==previous,"冷开读取属性后选择发生变化")
        if box==position:
            continue
        remaining.remove(box)
        if not remaining:
            _key(w,view,gt.wc.VK_ESCAPE,0x10001)
            _wait_rect(read,empty,page.screen+" 结束选择")
            check()
            return
    raise ValueError("冷开遍历结束仍有未核对对象")


def _index(plan,rows):
    from gt_builder import verify
    from gt_browser_rows import identity
    require(identity(rows)["unique"],"冷开前缺少唯一的对象 ID、位置或状态")
    verify(plan,rows)
    by_page=defaultdict(set)
    for r in rows:
        by_page[r["screen"]].add(tuple(rect(r["fields"])))
    return by_page


def verify_log(plan,log):
    """A diagnostic summary must never substitute for field-by-field evidence."""
    schedule=describe(plan)
    require(schedule["grouped"] and isinstance(log,list) and len(log)==len(schedule["pages"]),
            "冷开属性批次缺失或多余")
    for a,b in zip(schedule["pages"],log):
        items=[x["item"] for x in a["targets"]]
        require(isinstance(b,dict),"冷开属性批次格式不符")
        extra="position_step" in b
        step=b.get("position_step",0)
        require(not extra or ("position_object" in a and type(step) is int and type(b.get("tabs")) is int
                and 1<=step<b["tabs"]),"叠加位置遍历记录不符")
        keys={"screen","items","tabs"} | ({"position_step"} if extra else set())
        require(set(b)==keys and b["screen"]==a["screen"]
                and isinstance(b["items"],list) and all(type(n) is int for n in b["items"])
                and sorted(b["items"])==items and type(b["tabs"]) is int
                and len(items)<=b["tabs"]-int(extra)<=a["objects"],"冷开属性批次的页号、成员或遍历次数不符")


def cold_pass(w,plan,changes,rows,*,overlay_proof=None):
    """Visit the current selection only. Reorder the evidence to plan order after verification."""
    from gt_blank import object_box
    from gt_build_trace import phase
    from gt_formats import character
    from gt_numeric_input import configure
    from gt_page_editor import open_page
    from gt_recheck import _same
    schedule=describe(plan)
    require(schedule["grouped"],"未声明可合并的冷开属性")
    from gt_overlay import verify_receipt
    verify_receipt(plan,{} if overlay_proof is None else {"overlay_configuration":overlay_proof})
    by_page=_index(plan,rows)
    fields={"cold_text":"character_before_save","cold_input":"input_before_save"}
    before={}
    for change in changes:
        for stage,key in fields.items():
            if key not in change:
                continue
            row=change[key]
            addr=(change["screen"],change["x"],change["y"],change["kind"])
            require(addr not in before and all(row[k]==change[k] for k in ("screen","x","y","kind")),
                    "保存前属性重复或归属不一致")
            before[addr]=(stage,row)
    require(len(before)==schedule["targets"],"保存前属性数量不符")
    found={}
    log=[]
    pages={p.screen:p for p in plan.pages}
    for task in schedule["pages"]:
        screen=task["screen"]
        page=pages[screen]
        targets={}
        for target in task["targets"]:
            n,stage=target["item"],target["stage"]
            i=page.items[n-1]
            addr=(screen,i.x,i.y,i.kind)
            require(addr in before and before[addr][0]==stage,"保存前属性对象或种类不符")
            targets[(i.x,i.y,*object_box(i))]=(n,stage,i,addr)
        require(len(targets)==len(task["targets"]) and set(targets)<=by_page[screen],
                "保存前导出与核对范围不符")
        current=task["targets"][0]["stage"]
        phase(current,screen)
        open_page(w,screen)
        entry=dict(screen=screen,items=[],tabs=0)
        visit={}
        if "position_object" in task:
            require(_same(overlay_proof["cold"]["marker"],task["position_object"]),"冷开位置对象未确认")
            visit["position"]=tuple(task["position_object"]["box"])
        for step,box in _walk(w,page,by_page[screen],targets,**visit):
            if box==visit.get("position"):
                entry["position_step"]=step
                continue
            n,stage,i,addr=targets[box]
            if current!=stage:
                phase(stage,screen)
                current=stage
            try:
                cold=(character(w,i,selected=True) if stage=="cold_text"
                      else configure(w,i,box,write=False,selected=True))
                require(_same(before.pop(addr)[1],cold),"保存前与冷开属性不一致")
            except ValueError as exc:
                raise ValueError(f"冷开 {screen} 第 {n} 项 {i.kind} ({i.x},{i.y}) {exc}") from exc
            found[screen,n]=cold
            entry["items"].append(n)
            entry["tabs"]=step
        log.append(entry)
    require(not before,"冷开属性证据未完整覆盖")
    verify_log(plan,log)
    open_page(w,"B-1")
    def ordered(stage):
        return [found[p["screen"],t["item"]] for p in schedule["pages"] for t in p["targets"] if t["stage"]==stage]
    return ordered("cold_text"),ordered("cold_input"),log
