"""GTX shared-window references and isolated editor ordering operations."""
from collections import Counter
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field
from gt_checks import rect, require
from gt_patch_native import parse, u32


Coord = Annotated[int,Field(strict=True,ge=0,le=4096)]


class Layer(BaseModel):
    model_config=ConfigDict(extra="forbid")
    op: Literal["layer.order"]
    screen: str = Field(pattern=r"^B-[1-9][0-9]{0,4}$")
    rect: tuple[Coord,Coord,Coord,Coord]
    direction: Literal["front","back","forward","backward"]


COMMANDS={"front":8243,"back":8245,"forward":38000,"backward":38001}


def ordered(ids,ident,direction):
    result=list(ids)
    require(result.count(ident)==1,"原生图元编号不唯一")
    i=result.index(ident)
    j={"front":len(ids)-1,"back":0,"forward":i+1,"backward":i-1}[direction]
    require(0<=j<len(ids) and i!=j,"已在层序边界")
    result.insert(j,result.pop(i))
    return result


def locate(rows,c):
    matches=[r for r in rows if r["screen"]==c.screen and rect(r["fields"])==c.rect]
    require(len(matches)==1,"层序目标不存在或不唯一")
    r=matches[0]
    require(not r["id"] and r["kind"] in ("矩形","直线","文本","位图") and not r.get("devices")
            and r["fields"].get("显示/隐藏","无")=="无","仅允许无绑定装饰图元调整层序")
    return r


def native_ids(w,page,count,calls=0):
    import gt_patch as g
    g.esc(w)
    b=g.grab(w,page)
    g.esc(w)
    _,starts=parse(page,b,count,image_only=True)
    ids=[u32(b,j+22) for j in starts]
    if calls:
        require(0<calls<count and b"CGTDCallAnotherScreen" in b[starts[-calls]-110:starts[-calls]],
                "页面末尾未识别到原厂画面调用组")
    return ids


def reorder(w,rows,layers,shapes):
    import gt_patch as g
    from gt_visual import KINDS,header
    from gt_page_editor import open_page
    result={}
    counts=Counter(r["screen"] for r in rows)
    counts.update(c.screen for c in shapes if c.op not in ("shape.update","asset.replace"))
    for c in layers:
        r=locate(rows,c)
        page=c.screen
        open_page(w,page)
        calls=sum(r["screen"]==page and r["kind"]=="画面调用" for r in rows)
        ids=native_ids(w,page,counts[page],calls if page not in result else 0)
        if page in result:
            require(ids==result[page]["after"],"前序操作未生效")
        w.pick(c.rect,100)
        data=g.grab(w,page,select=False)
        kind=next(k for k,v in KINDS.items() if v==r["kind"])
        ident=u32(data,header(data,kind)+22)
        require(tuple(g.gt.geometry(w.h))==tuple(map(str,c.rect)),"层序选择变化")
        expected=ordered(ids,ident,c.direction)
        w.send_command(w.h,COMMANDS[c.direction])
        require(native_ids(w,page,counts[page])==expected,"原厂层序不符")
        entry=result.setdefault(page,dict(before=ids,operations=[],calls=calls))
        entry["operations"].append(dict(id=ident,direction=c.direction,rect=c.rect))
        entry["after"]=expected
        suffix=entry["before"][-calls:] if calls else []
        require(ident not in suffix,"不能改变调用层序")
        entry["cold_expected"]=[i for i in expected if i not in suffix]+suffix
        require(entry["cold_expected"]!=entry["before"],"层序未变或仅跨窗口调用")
    return result


def windows(rows,screen="",offset=0,limit=1000):
    require(offset>=0 and 1<=limit<=1000,"窗口分页参数错误")
    defs={r["screen"] for r in rows if r["screen"].startswith("W-")}
    require(not screen or screen in defs or any(r["screen"]==screen for r in rows),"未知画面")
    calls=[]
    for r in rows:
        f=r["fields"]
        if r["kind"]!="画面调用" or f.get("画面种类")!="窗口画面":continue
        num=f.get("画面编号","")
        window="W-"+str(int(num)) if num.isdecimal() else None
        x,y,w,h=rect(f)
        calls.append(dict(screen=r["screen"],window=window,row=r["row"],xy=[x,y],
                          exported_size=[w,h],placeholder=(w,h)==(1,1),definition_present=window in defs))
    parents={}
    for c in calls:
        parents.setdefault(c["window"],set()).add(c["screen"])
    def impact(page):
        seen=set()
        pending=[page]
        while pending:
            for p in parents.get(pending.pop(),()):
                if p not in seen:
                    seen.add(p)
                    pending.append(p)
        return sorted(p for p in seen if p.startswith("B-"))
    def bounds(page):
        boxes=[rect(r["fields"]) for r in rows if r["screen"]==page]
        return [min(x for x,y,w,h in boxes),min(y for x,y,w,h in boxes),
                max(x+w for x,y,w,h in boxes),max(y+h for x,y,w,h in boxes)]
    items=[c for c in calls if not screen or screen in (c["screen"],c["window"])]
    return dict(items=items[offset:offset+limit],total=len(items),offset=offset,
                next_offset=offset+limit if offset+limit<len(items) else None,
                definitions=[dict(window=p,affected=impact(p),definition_size=None,content_ltrb=bounds(p),
                                  observed_sizes=sorted({tuple(c["exported_size"]) for c in calls
                                                         if c["window"]==p and not c["placeholder"]}))
                             for p in sorted(defs) if not screen or screen==p or screen in impact(p)],
                scope="全部导出记录的静态窗口调用，1×1 单独标记，不推断定义尺寸、脚本或间接调用。")


def preview_sizes(paths,resolution):
    from pathlib import Path
    from PIL import Image
    sizes={}
    for p in paths:
        with Image.open(p) as im:
            require(im.format=="PNG","非原厂 PNG")
            sizes[Path(p).stem]=im.size
    refs={v for k,v in sizes.items() if k.startswith("B-")}
    scale=None
    if len(refs)==1 and resolution:
        w,h=refs.pop()
        if w*resolution[1]==h*resolution[0] and resolution[0]>0:
            scale=w/resolution[0]
    return [dict(window=k,pixels=v,scale=scale,
                 estimated_logical=[round(i/scale) for i in v] if scale else None)
            for k,v in sizes.items() if k.startswith("W-")]
