"""GOT3000 22.7. Compile explicit copy batches and check caller exports offline."""
from collections import Counter
from pathlib import Path
from typing import Annotated

from pydantic import Field

from gt_checks import require
from gt_contracts import ObjectExport, Spec


class Selection(Spec):
    screen: str = Field(pattern=r"^[BW]-[1-9][0-9]{0,3}$")
    source_items: list[Annotated[int,Field(ge=1,le=128)]] = Field(min_length=1,max_length=128)


class CopyTrial(Spec):
    source_export: ObjectExport
    batches: list[Selection] = Field(min_length=1,max_length=400,
        description="逐批传 repeated_layouts.batches 中的画面和全部源项。仅核对，不触发原厂操作。")


ADDRESSES=("device","lamp_device","visible_when_on","visible_when_off","enabled_when_on","enabled_when_off")


def project_batch(page,batch):
    """Recompute every target from the dialog parameters. Never assume row or ID order."""
    sources=batch["source_items"]
    nx,ny=batch["count_x"],batch["count_y"]
    dx,dy=batch["dx"],batch["dy"]
    x,y,w,h=batch["source_box_xywh"]
    gap=batch["gap"]
    increments=batch["address_increments"]
    require(page.screen==batch["screen"] and 0<=gap<=300 and
            ((1<nx<=100 and ny==1 and dx==w+gap and not dy) or
             (1<ny<=100 and nx==1 and dy==h+gap and not dx)) and
            len(batch["placements"])==nx*ny and batch["placements"][0]==sources,
            "连续复制方向、净间距或数量不符")
    items={n:i for n,i in enumerate(page.items,1)}
    rows=[items[n] for n in sources]
    require(min(i.x for i in rows)==x and min(i.y for i in rows)==y and
            max(i.x+i.width for i in rows)==x+w and max(i.y+i.height for i in rows)==y+h,
            "连续复制源矩形不符")
    bound={getattr(i,k) for i in rows for k in ADDRESSES if getattr(i,k)}
    require(bound==set(increments) and all(type(n) is int and abs(n)<=10000 for n in increments.values()),
            "连续复制的软元件或增量不符")
    by_position={(i.x,i.y):n for n,i in items.items()}
    projected=[]
    for step,placement in enumerate(batch["placements"][1:],1):
        actual=[]
        for n in sources:
            i=items[n]
            fields=dict(x=i.x+step*dx,y=i.y+step*dy)
            for k in ADDRESSES:
                address=getattr(i,k)
                if address:
                    fields[k]=address[0]+str(int(address[1:])+step*increments[address])
            target=by_position.get((fields["x"],fields["y"]))
            require(target in placement and i.model_copy(update=fields)==items[target],
                    "连续复制结果与目标对象的地址、条件或其他属性不一致")
            actual.append(target)
            projected.append(dict(source=n,item=target,step=step))
        require(sorted(actual)==sorted(placement),"连续复制目标集合不符")
    return dict(direction="right" if dx else "down",spacing_mode="gap",device_mode="individual",
                gap_x=gap if dx else 0,gap_y=gap if dy else 0,other_increments=False,
                derived_items=projected,plan_matched=True,dispatch=False)


def _read(spec,plan):
    from gt_recheck import _file,_objects,load_export
    from gt_browser_rows import identity
    p=Path(spec.path)
    require(p.suffix.lower()==".csv" and _file(p)==spec.sha256,"连续复制对象表路径或摘要不符")
    table=load_export(p)
    require(5<len(table)<=2405 and not {"row","子记录"}.intersection(table[4]),"对象表行数或列名异常")
    rows=_objects(p,plan)
    require(_file(p)==spec.sha256,"复制核对期间对象表已变化")
    require(identity(rows)["unique"],"连续复制对象表存在主记录或状态定位冲突")
    return table[:5],rows


def _cells(row):
    fields=row["fields"]
    return {(n,k):v for n,state in enumerate([fields,*fields.get("子记录",[])])
            for k,v in state.items() if k not in ("row","子记录")}


def _copy_cells(source,item):
    """Allow only placement and explicitly declared address fields to vary."""
    cells=_cells(source)
    cells.pop((0,"对象ID"),None)
    values={"X坐标":str(item.x),"Y坐标":str(item.y),"监视软元件":item.device}
    if item.kind=="位开关":
        from gt_reference_controls import expected
        props=expected(item)
        for k in ("动作设置","指示灯功能软元件","显示/隐藏软元件","显示/动作触发软元件"):
            if props[k]:
                values[k]=props[k]
    cells.update({(0,k):v for k,v in values.items()})
    return cells


def _selection(plan,layouts,selections):
    available={(batch["screen"],tuple(batch["source_items"])):batch
               for batch in (layouts or {}).get("batches",[])}
    pages={page.screen:page for page in plan.pages}
    copies={}
    for request in selections:
        screen=request.screen
        batch=available.pop((screen,tuple(sorted(request.source_items))),None)
        require(batch is not None,"须显式指定同一批次的所有源项，不能重复或跨页")
        for d in project_batch(pages[screen],batch)["derived_items"]:
            k=screen,d["item"]
            require(k not in copies,"连续复制的目标重复")
            copies[k]=(screen,d["source"])
    return copies


def compare_copy(plan,layouts,trial,exports,reedit=None):
    """The pre-copy table must contain the entire plan minus the selected new members."""
    from gt_contracts import compare_rows
    from gt_build_review import compare_sequences
    from gt_recheck import _file
    require(plan.series==3000 and plan.page_creation and len(exports)==2 and exports[1],
            "连续复制对照需要 GOT3000 建页清单和复制后 object_export")
    copies=_selection(plan,layouts,trial.batches)
    old,new=trial.source_export,exports[1]
    header,before=_read(old,plan)
    second,after=_read(new,plan)
    require(all(not Path(old.path).samefile(other.path) for other in (*exports,reedit) if other),
            "复制前对象表必须独立于其他对象表")
    require(header==second,"连续复制前后导出列或搜索范围变化")
    require(all(_file(Path(s.path))==s.sha256 for s in (old,new)),"复制核对期间文件变化")
    items={(p.screen,n):i for p in plan.pages for n,i in enumerate(p.items,1)}
    def index(rows):
        return {(r["screen"],r["fields"]["X坐标"],r["fields"]["Y坐标"]):r for r in rows}
    prior,final=index(before),index(after)
    def location(key):
        i=items[key]
        return key[0],str(i.x),str(i.y)
    def find(rows,key):
        r=rows.get(location(key))
        return r if r and r["kind"]==items[key].kind else None
    counts=Counter()
    details=[]
    def issue(reason,key=None,diff=()):
        counts[reason]+=1
        if len(details)<64:
            details.append(dict(reason=reason,screen=key[0] if key else None,item=key[1] if key else None,
                                fields=[dict(state=n,field=k) for n,k in sorted(diff)[:24]],
                                field_count=len(diff)))
    projected={location(k) for k in items}
    for rows,allowed,label in ((prior,projected-{location(k) for k in copies},"unexpected_before"),
                               (final,projected,"unexpected_after")):
        for _ in rows.keys()-allowed:
            issue(label)
    preserved=created=0
    for key,item in items.items():
        src=copies.get(key,key)
        a,b=find(prior,src),find(final,key)
        if not a:
            issue("missing_source" if key in copies else "missing_before",key)
        if not b:
            issue("missing_after",key)
        if not (a and b):
            continue
        actual=_cells(b)
        if key in copies:
            wanted=_copy_cells(a,item)
            actual.pop((0,"对象ID"),None)
            if (0,"动作设置") in actual:
                actual[0,"动作设置"]=" ".join(actual[0,"动作设置"].split())
        else:
            wanted=_cells(a)
        diff={k for k in wanted.keys()|actual.keys() if wanted.get(k)!=actual.get(k)}
        if diff:
            issue("changed_copy" if key in copies else "changed_existing",key,diff)
        elif key in copies:
            created+=1
        else:
            preserved+=1
    # A matching delta cannot by itself certify the original source or unexported settings.
    checked=compare_rows(plan,after)
    members=compare_sequences(layouts,checked["checks"],after)
    unresolved=[m for m in members["members"] if m["status"]!="matched"]
    conflict=any(m["status"]=="mismatch" for m in unresolved) or checked["counts"].get("mismatch",0)
    status="mismatch" if counts or conflict else "unknown" if unresolved or checked["counts"].get("unknown") else "matched"
    return dict(scope="supplied_csv_columns",status=status,delta_matched=not counts,
                source_sha256=old.sha256,after_sha256=new.sha256,batches=len(trial.batches),
                expected_existing=len(items)-len(copies),expected_copies=len(copies),
                preserved=preserved,matching_copies=created,columns=len(header[4]),
                issues=dict(counts),details=details,truncated=counts.total()>len(details),
                plan_checks=checked["counts"],sequence_counts=members["counts"],
                dispatch=False,native_verified=False,delivery_ready=False)
