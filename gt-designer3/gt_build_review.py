"""Read-only geometry and adapter diagnostics for declarative builds."""
from collections import Counter,defaultdict
import re

# Keep complete counts on dense pages. A bounded list makes large replies usable.
PAIR_LIMIT = 128
DEFAULT_DATA = ("数值输入","数值显示","字符串输入","字符串显示")


def repeated_layouts(plan,geometry,blockers=()):
    """Manual 22.7. Find only exact same-page series. Never infer omitted devices or dispatch a copy."""
    result=dict(scope="declared_geometry",dispatch=False,groups=[],batches=[],items=0,additional_items=0,
                has_blockers=bool(blockers),native_verified=False)
    if (any(b["status"]=="invalid" and b.get("code")!="unsupported_empty_page_control" for b in blockers)
            or len({p.screen for p in plan.pages})!=len(plan.pages)):
        result["excluded"]="invalid_plan"
        return result
    excluded={(b.get("screen"),b.get("item")) for b in blockers}
    if (not plan.page_creation or plan.series!=3000 or plan.model!="GT37**-WX" or plan.plc!="iQ-F"
            or any(geometry[k] for k in ("invalid_count","overlap_count","unknown_count"))):
        return result
    from gt_reference_controls import gaps,allows
    from gt_fresh import supports
    fields=("device","lamp_device","visible_when_on","visible_when_off","enabled_when_on","enabled_when_off")
    for page in plan.pages:
        streams=defaultdict(list)
        for n,item in enumerate(page.items,1):
            if not item.width or not item.height or (page.screen,n) in excluded or item.expected_figures:continue
            if item.kind in ("位开关","位指示灯"):
                if gaps(plan,item) or not allows(item):continue
            elif item.kind in ("字符串显示","数值显示"):
                if not supports(plan,page,item):continue
            else:continue
            values={k:getattr(item,k) for k in fields if getattr(item,k)}
            if not values or not all(re.fullmatch("[DM][0-9]{1,4}",v) for v in values.values()):continue
            # All non-address properties must match, including text, fonts, state, layout and precision.
            key=(item.model_dump_json(exclude={"x","y",*fields}),tuple((k,v[0]) for k,v in values.items()))
            streams[key].append((n,item,{k:int(v[1:]) for k,v in values.items()}))
        for seq in streams.values():
            def delta(left,right):
                _,a,old=left
                _,b,new=right
                dx,dy=b.x-a.x,b.y-a.y
                if not (dx==0 and a.height<=dy<=a.height+300 or dy==0 and a.width<=dx<=a.width+300):
                    return None
                diff={k:new[k]-v for k,v in old.items()}
                if any(abs(v)>10000 for v in diff.values()) or not any(diff.values()):return None
                return dx,dy,diff
            start=0
            while start+2<len(seq):
                step=delta(seq[start],seq[start+1])
                if not step or step!=delta(seq[start+1],seq[start+2]):
                    start+=1
                    continue
                end=start+3
                while end<len(seq) and end-start<100 and delta(seq[end-1],seq[end])==step:
                    end+=1
                ids=[r[0] for r in seq[start:end]]
                source=seq[start][1]
                dx,dy,diff=step
                members=[dict(item=n,x=i.x,y=i.y,bindings={k:getattr(i,k) for k in diff})
                         for n,i,_ in seq[start:end]]
                result["groups"].append(dict(screen=page.screen,kind=source.kind,source_item=ids[0],
                    items=ids,dx=dx,dy=dy,increments=diff,members=members,
                    axis="x" if dx else "y",count_including_source=len(ids),
                    gap=dx-source.width if dx else dy-source.height))
                result["items"]+=len(ids)
                result["additional_items"]+=len(ids)-1
                start=end
    from gt_copy_review import project_batch
    result["batches"]=_selection_batches(result["groups"],geometry["boxes"])
    pages={p.screen:p for p in plan.pages}
    for batch in result["batches"]:
        batch["projection"]=project_batch(pages[batch["screen"]],batch)
    return result


def _selection_batches(groups,boxes):
    """22.7 also accepts multiple sources. Require one clean selection at every placement."""
    by_page=defaultdict(dict)
    for b in boxes:
        x,y=b["x"],b["y"]
        by_page[b["screen"]][b["item"]]=(x,y,x+b["width"],y+b["height"])
    same=defaultdict(list)
    for g in groups:
        same[g["screen"],g["dx"],g["dy"],len(g["items"])].append(g)

    def candidate(key,seq):
        screen,dx,dy,count=key
        bounds=by_page[screen]
        placements=[sorted(g["items"][n] for g in seq) for n in range(count)]
        sources=placements[0]
        x,y,right,bottom=zip(*(bounds[i] for i in sources))
        left,top=min(x),min(y)
        w,h=max(right)-left,max(bottom)-top
        gap=dx-w if dx else dy-h
        if not 0<=gap<=300:
            return
        for n,expected in enumerate(placements):
            a,b=left+n*dx,top+n*dy
            selected=sorted(i for i,(x1,y1,x2,y2) in bounds.items()
                            if x1<a+w and x2>a and y1<b+h and y2>b)
            if selected!=expected:
                return
        inc={}
        for g in seq:
            for role,step in g["increments"].items():
                address=g["members"][0]["bindings"][role]
                if inc.setdefault(address,step)!=step:
                    return
        return dict(screen=screen,source_items=sources,source_box_xywh=[left,top,w,h],
                    placements=placements,dx=dx,dy=dy,gap=gap,
                    count_x=count if dx else 1,count_y=count if dy else 1,
                    address_increments=inc,dispatch=False)

    batches=[]
    for key,seq in same.items():
        batch=candidate(key,seq)
        if batch:
            batches.append(batch)
        elif len(seq)>1:
            for g in seq:
                single=candidate(key,[g])
                if single:
                    batches.append(single)
    return batches


def compare_sequences(layouts,checks,rows):
    """Use the same object checks as the full export, including each state and trigger polarity."""
    indexed=defaultdict(list)
    for row in rows:
        f=row["fields"]
        indexed[(row["screen"],row["kind"],f.get("X坐标"),f.get("Y坐标"))].append(row)
    fields=defaultdict(list)
    for check in checks:
        if "x" in check:
            fields[(check["screen"],check["kind"],str(check["x"]),str(check["y"]))].append(check)
    members=[]
    for g in layouts["groups"]:
        for m in g["members"]:
            key=g["screen"],g["kind"],str(m["x"]),str(m["y"])
            found=indexed[key]
            inspected=fields[key]
            issues=[c["field"] for c in inspected if c["status"]=="mismatch"]
            missing=[c["field"] for c in inspected if c["status"]=="unknown"]
            if len(found)!=1:
                issues.append("matching_objects")
            elif not inspected:
                missing.append("no_checks")
            else:
                row=found[0]
                if g["kind"] in DEFAULT_DATA:
                    if sorted(row.get("devices",[]))!=sorted(set(m["bindings"].values())):
                        issues.append("devices")
                    if row["fields"].get("子记录"):
                        issues.append("state_count")
                    if any(r["field"]!="监视软元件" for r in row.get("refs",[])):
                        issues.append("unexpected_bindings")
            status="mismatch" if issues else "unknown" if missing else "matched"
            members.append(dict(screen=g["screen"],source_item=g["source_item"],item=m["item"],
                status=status,differences=sorted(set(issues)),unconfirmed=sorted(set(missing))))
    return dict(scope="sequence_members_only",dispatch=False,native_verified=False,
                counts=dict(Counter(m["status"] for m in members)),members=members)


def route(plan):
    if plan.page_creation:
        from gt_page_creation import origin
        return origin(plan)
    return "empty_template" if plan.empty_template else "wizard"


def matrix(series):
    if series==2000:
        return dict(editor="1.410.0.3",wizard="blocked",fonts=["轮廓黑体"])
    from gt_page_creation import capability
    from gt_fresh import capability as fresh
    blank=fresh()["empty_template"]
    ref=capability()
    return dict(editor="1.411.0.0",plc="iQ-F",scope="new_objects_only",
                font_verification="each_state_exact_name",automatic_substitution=False,
                wizard=dict(model="GT37**-WX",scope="see_new_native_objects"),
                empty_template=dict(models=blank["models"],controls=blank["controls"]),
                wizard_native=ref["native"],
                wizard_reference=dict(models=[ref["model"]],controls=ref["controls"],
                                      switch=ref["reference_switch"],
                                      pending_controls=ref["reference_controls"]["pending_kinds"],
                                      verified_controls=ref["reference_controls"]["verified_kinds"]),
                checked_page_fonts={k:"UD明朝" if k in DEFAULT_DATA else "UDP明朝"
                                    for k in ref["controls"]},
                basis="adapter_scope",runtime_verified=False)


def measure(plan, page, item):
    from gt_blank import object_box
    from gt_builder import native_text
    if (item.width is None)!=(item.height is None):
        return None,None,"incomplete"
    if item.width is not None:
        return item.width,item.height,"explicit"
    if native_text(plan,item):
        return (*object_box(item),"utf16_cell_estimate")
    if plan.series==3000 and (item.kind in DEFAULT_DATA or item.kind=="画面切换开关"):
        return (*object_box(item),"adapter_default")
    if item.kind=="画面调用":
        target=next((q for q in plan.pages if q.screen==item.target and q.screen.startswith("W-")),None)
        if target:
            return target.width or plan.width,target.height or plan.height,"target_window"
    return None,None,"unknown"


def geometry(plan):
    """Half-open rectangles. No automatic movement or inference of touch behavior."""
    boxes,issues,pairs=[],[],[]
    total=width_risks=0
    by_screen=Counter()
    for page in plan.pages:
        prev=[]
        width,height=page.width or plan.width,page.height or plan.height
        for index,item in enumerate(page.items,1):
            w,h,basis=measure(plan,page,item)
            x,y=item.x,item.y
            right=max(0,x+(w or 1)-width)
            bottom=max(0,y+(h or 1)-height)
            row=dict(screen=page.screen,item=index,kind=item.kind,x=x,y=y,width=w,height=h,
                     basis=basis,canvas=[width,height],over_right=right,over_bottom=bottom)
            if (plan.page_creation and plan.series==3000 and plan.model=="GT37**-WX" and
                    basis=="explicit" and item.kind in DEFAULT_DATA and
                    (item.font or plan.font)=="UD明朝" and (not item.string_spec or item.display_digits)):
                # 1.411 normalizes data-control widths to whole character cells.
                # Hints never change the input or relax the exact export check.
                n=item.number_spec
                cells=(item.display_digits or 6) if item.kind.startswith("字符串") else 7
                if n and n.format=="REAL" and n.decimals==2:
                    cells=10
                if w%cells:
                    width_risks+=1
                    row["width_hint"]=dict(basis="default_cell_estimate",cells=cells,
                        lower=(w//cells)*cells,upper=(w//cells+1)*cells,automatic_resize=False)
            boxes.append(row)
            if right or bottom or basis=="incomplete":
                issues.append(dict(**row,stage="preflight",field="geometry",status="invalid",
                                   reason="宽高须成对指定" if basis=="incomplete" else "预计矩形超出画面"))
            if not w or not h:
                continue
            x2,y2=x+w,y+h
            for n,a,b,c,d in prev:
                if c<=x or x2<=a or d<=y or y2<=b:
                    continue
                total+=1
                by_screen[page.screen]+=1
                if len(pairs)<PAIR_LIMIT:
                    left,top=max(a,x),max(b,y)
                    pairs.append(dict(screen=page.screen,items=[n,index],
                                       intersection=[left,top,min(c,x2)-left,min(d,y2)-top]))
            prev.append((index,x,y,x2,y2))
    return dict(basis="plan_only",native_verified=False,item_base=1,boxes=boxes,
                invalid_count=len(issues),unknown_count=sum(r["width"] is None for r in boxes),
                width_risk_count=width_risks,
                overlap_count=total,overlaps_by_screen=dict(by_screen),overlaps=pairs,
                overlaps_truncated=total>len(pairs),overlap_policy="report_only"),issues


def item_problems(plan, boxes, issues):
    from gt_builder import validate_item
    refs={(g.number,r.number) for g in plan.groups for r in g.records}
    ids={p.screen for p in plan.pages}
    rows=iter(boxes)
    reasons=set()
    for page in plan.pages:
        seen=set()
        for item in page.items:
            box=next(rows)
            problems=[]
            validate_item(plan,page,item,ids,refs,seen,problems=problems)
            for msg,attribute in problems:
                reasons.add(msg)
                if msg in ("尺寸缺失或越界","调用窗口越界","GTY 原生文本框越界","实数默认尺寸越界") and (
                        box["over_right"] or box["over_bottom"] or box["basis"]=="incomplete"):
                    continue
                issues.append(dict(**box,stage="preflight",field="item",attribute=attribute,status="invalid",reason=msg))
    return reasons
