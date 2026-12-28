"""Explicit GTX object maintenance. Never infer deletion or grouping from appearance."""
from __future__ import annotations
import json
import time
from collections import Counter
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field
from gt_checks import require, rect, RECT
from gt_identity import fields, verify_layout
from native_gt import digest

Coord = Annotated[int, Field(strict=True, ge=0, le=4096)]
Box = tuple[Coord, Coord, Coord, Coord]
Page = Annotated[str, Field(pattern=r"^[BW]-[1-9][0-9]{0,4}$")]
Hash = Annotated[str, Field(pattern="^[a-f0-9]{64}$")]


class Maintenance(BaseModel):
    model_config = ConfigDict(extra="forbid")
    op: Literal["object.delete","asset.remove","object.copy","object.transform",
                "object.group","object.ungroup","group.move","font.set","appearance.set"]
    screen: Page
    key: Hash
    include: list[Hash] | None = Field(None,min_length=1,max_length=63)
    destination: Page | None = None
    after: Box | None = None
    font: Literal["轮廓","轮廓黑体"] | None = None
    size: int | None = Field(None,ge=8,le=128,strict=True)
    field: Literal["OFF图形颜色","ON图形颜色","OFF边框色","ON边框色","文本颜色","线条颜色","图形颜色","背景色"] | None = None
    color: str | None = Field(None,pattern="^#[0-9a-fA-F]{6}$")


def sha(value):
    return digest(json.dumps(value,ensure_ascii=False,separators=(",",":"),sort_keys=True).encode())


def key(r):
    return sha([r["screen"],r["kind"],r["id"],fields(r)])


def plain(r):
    return (not r["id"] and r["kind"] in ("直线","矩形","文本","位图")
            and not r.get("devices") and not r.get("refs")
            and r["fields"].get("显示/隐藏","无")=="无" and not r.get("action"))


def members(rows):
    return sha([key(r) for r in rows])


def inventory(rows,screen,offset,limit,assets=False):
    require(offset>=0 and 1<=limit<=1000,"分页超限")
    from gt_project_data import grouped
    groups=grouped(rows)
    require(not screen or screen in groups,"画面不存在")
    items=[]
    for p,group in groups.items():
        if screen and screen!=p:continue
        boxes=Counter(rect(r["fields"]) for r in group)
        for i,r in enumerate(group):
            f=r["fields"]
            if assets and r["kind"] not in ("位图","JPEG"):continue
            appearance=[{k:v for k,v in state.items() if k in
                         ("种类","图形","图形颜色","边框色","背景色","文本颜色","数值色","字体","文本/数值尺寸(高)")}
                         for state in [f,*f.get("子记录",[])] if state is f or any(k in state for k in ("图形","字体","文本颜色"))]
            items.append(dict(appearance=appearance,screen=p,kind=r["kind"],id=r["id"],key=key(r),rect=rect(f),
                              export_index=i,unique_rect=boxes[rect(f)]==1,
                              plain=plain(r),devices=r.get("devices",[]),
                              font=f.get("字体"),states=[x.get("字体") for x in f.get("子记录",[]) if x.get("字体")],
                              window=f.get("画面编号") if r["kind"]=="画面调用" else None))
    return dict(items=items[offset:offset+limit],offset=offset,total=len(items),
                next_offset=offset+limit if offset+limit<len(items) else None,
                page_keys={p:members(rs) for p,rs in groups.items() if not screen or screen==p},
                counts=dict(Counter(i["kind"] for i in items)),native_verified=False,
                scope="导出对象及静态引用。export_index 不是原生层序。图片实例不代表全局资源库，不能据此判定无引用。")


GROUP_OPS={"object.group","object.ungroup","group.move"}


def bounds(rs):
    boxes=[rect(r["fields"]) for r in rs]
    x=min(b[0] for b in boxes)
    y=min(b[1] for b in boxes)
    return x,y,max(b[0]+b[2] for b in boxes)-x,max(b[1]+b[3] for b in boxes)-y


def plan(rows,changes,width,height):
    from gt_project_data import grouped
    from gt_patch_native import prepare,changed,rgb565,rgb
    groups=grouped(rows)
    require(0<width<=4096 and 0<height<=4096 and 1<=len(changes)<=128,"需要实际画布宽高与 1 至 128 项操作")
    pages={c.screen for c in changes}|{c.destination for c in changes if c.destination}
    require(len(pages)<=8 and pages<=groups.keys(),"画面不存在或超过八页")
    require(not any(p.startswith("W-") for p in pages) or len(pages)==1,"窗口单独维护")
    require(len({c.op in STYLE for c in changes})==1,"外观与结构操作分批")
    if any(c.include for c in changes):
        require(all(c.include and c.op in GROUP_OPS for c in changes),"局部组合单独提交")
    seen=set()
    occupied={(r["screen"],rect(r["fields"])) for r in rows}
    result=[]
    counts=Counter(r["screen"] for r in rows)
    for c in changes:
        op=c.op
        options=set(c.model_dump(exclude_none=True))-{"op","screen","key"}
        need={"object.copy":{"after","destination"},"object.transform":{"after"},
              "group.move":{"after"},"font.set":{"font","size"},"appearance.set":{"field","color"}}.get(op,set())
        if c.include:need.add("include")
        require(options==need,"操作参数不完整或无关 "+op)
        rs=groups[c.screen]
        if c.include:
            keys=[c.key,*c.include]
            require(len(keys)==len(set(keys)) and not seen.intersection(keys),"组合成员重复")
            seen.update(keys)
            r=[t for t in rs if key(t) in keys]
            require(Counter(key(t) for t in r)==Counter(keys) and all(t["id"] or (plain(t) and
                    t["kind"] in ("矩形","文本")) for t in r),"需明确的编号控件、矩形或文本")
            box=bounds(r)
            require(not c.after or c.after[2:]==box[2:],"组合仅可平移")
        elif op in GROUP_OPS:
            require(len(changes)==1 and 2<=len(rs)<=250 and members(rs)==c.key and
                    all(r["kind"] not in ("画面调用","JPEG","位图") for r in rs),
                    "整页分组需明确的 page_keys、2 至 250 个成员，不含调用及图片")
            box=bounds(rs)
            require(not c.after or c.after[2:]==box[2:],"组合仅可平移")
            r=None
        else:
            matches=[r for r in rs if key(r)==c.key]
            require(len(matches)==1 and c.key not in seen,"对象摘要已变化、重复或不唯一")
            seen.add(c.key)
            r=matches[0]
            box=rect(r["fields"])
            require(sum(rect(a["fields"])==box for a in rs)==1,"矩形不唯一")
            f=r["fields"]
            if op=="font.set":
                require(r["kind"] in ("文本","注释显示(简单)","数值输入","数值显示","画面切换开关") and f.get("字体")
                        and (f["字体"],f.get("文本/数值尺寸(高)"))!=(c.font,str(c.size)),"字体不适用或已一致")
                if r["kind"]=="画面切换开关":
                    sub=f.get("子记录",[])
                    require(f.get("OFF=ON")=="有" and len(sub)==1 and sub[0].get("字体")==f.get("字体") and
                            sub[0].get("种类")=="条件 ON" and f.get("切换目标指定")=="固定值","仅联动双状态固定导航")
            elif op=="appearance.set":
                if c.field in RECT_COLORS:
                    require(r["kind"]=="矩形" and plain(r) and c.field in f and
                            rgb565(rgb(f[c.field]))!=rgb565(c.color[1:]),"矩形颜色不适用或未变化")
                else:
                    value=prop(c,r)
                    prepare(rows,[value],multi=True)
                    require(changed(value),"颜色已一致")
            else:
                require(plain(r),"只允许无绑定的独立图元")
                if op in ("object.delete","asset.remove"):
                    require((op=="asset.remove")==(r["kind"]=="位图"),"普通位图专用 asset.remove")
                    counts[c.screen]-=1
                if op=="object.copy":
                    counts[c.destination]+=1
                    require(c.after[2:]==box[2:],"复制保持尺寸")
                if op=="object.transform" and c.after[2:]!=box[2:]:
                    require(r["kind"]=="矩形","非矩形图元仅平移")
        if c.after:
            x,y,w,h=c.after
            target=c.destination or c.screen
            require(w*h and x+w<=width and y+h<=height and (target,c.after) not in occupied
                    and (c.after!=box or target!=c.screen),"目标矩形越界、重复或未变化")
            occupied.add((target,c.after))
        result.append((c,r,box))
    require(all(0<counts[p]<256 for p in pages),"禁止清空或超过原生容量")
    return result


def prop(c,r):
    from gt_patch_native import PropertyChange,state_field
    state,field=state_field(r["fields"],c.field)
    return PropertyChange(screen=c.screen,id=int(r["id"]),field=c.field,before=state[field],after=c.color)


def select(w,page,box):
    import gt_patch as g
    import layout_gt as gt
    from gt_page_editor import open_page
    from gt_builder import anchor
    v=open_page(w,page)
    g.esc(w)
    x,y,a,b=box
    pos=anchor(w,v,x+a//2,y+b//2)
    for m,n in ((512,0),(513,1),(514,0)):
        w.post(v,m,n,pos)
        time.sleep(.065)
    if gt.geometry(w.h)!=list(map(str,box)):
        g.esc(w)
        w.pick(box,100,slow=True)
    require(w.guard()==v and gt.geometry(w.h)==list(map(str,box)),"原厂选择与目标不一致")
    return v,pos


def group_check(w,c,count,grouped):
    import gt_patch as g
    from struct import unpack_from
    g.esc(w)
    raw=g.grab(w,c.screen)
    require(raw[13:23]=="1.410".encode("utf-16le") and unpack_from("<H",raw,23)[0]==count+int(grouped)
            and (raw[31:40]==b"CGTDGroup" if grouped else b"CGTDGroup" not in raw),"分组记录不符或包含嵌套组")
    return raw


def execute(w,work,rows):
    import gt_patch as g
    import layout_gt as gt
    from gt_page_editor import open_page
    from gt_batch import _progress
    from gt_visual import KINDS,header
    kinds={v:k for k,v in KINDS.items()}
    for i,(c,r,box) in enumerate(work):
        _progress(i,len(work),f"{c.screen} {c.op} {i+1}/{len(work)}")
        try:
            if c.op in GROUP_OPS:
                n=sum(a["screen"]==c.screen for a in rows)
                group_check(w,c,n,c.op!="object.group")
                if c.op=="group.move":
                    w.resize(box,c.after,100)
                else:
                    w.send_command(w.h,502 if c.op=="object.group" else 523)
                    time.sleep(.24)
                group_check(w,c,n,c.op!="object.ungroup")
            else:
                v,pos=select(w,c.screen,box)
                if c.op in ("appearance.set","font.set"):
                    appearance(w,c,r,v,pos)
                elif c.op=="object.transform":
                    w.resize(box,c.after,100)
                else:
                    raw=g.grab(w,c.screen,select=False,cut=c.op!="object.copy")
                    header(raw,kinds[r["kind"]])
                    if c.op=="object.copy":
                        g.esc(w)
                        open_page(w,c.destination)
                        g.esc(w)
                        g.paste(w,raw)
                        now=tuple(map(int,gt.geometry(w.h)))
                        require(now[2:]==box[2:],"复制尺寸变化")
                        if now!=c.after:w.resize(now,c.after,100)
            g.esc(w)
        except (ValueError,RuntimeError) as exc:
            raise ValueError(f"{i+1} {c.screen} {c.op} {box} {exc}") from exc


def cold(w,work,rows):
    import gt_patch as g
    proof=[]
    for c,r,box in work:
        if c.op in GROUP_OPS:
            count=sum(a["screen"]==c.screen for a in rows)
            raw=group_check(w,c,count,c.op!="object.ungroup")
            proof.append(dict(screen=c.screen,native_records=int.from_bytes(raw[23:25],"little"),
                              members=count,grouped=c.op!="object.ungroup"))
            g.esc(w)
    return proof


def verify(before,after,work,width,height):
    from copy import deepcopy
    from gt_patch_native import state_field,rgb,rgb565
    expected=list(before)
    remaining=list(after)
    processed=[]
    resized=[]
    def pos(row,box):
        row["fields"].update(zip(RECT,map(str,box)))
    for c,r,box in work:
        if c.op in GROUP_OPS:
            if c.op=="group.move":
                for i,t in enumerate(expected):
                    if t["screen"]!=c.screen or (c.include and t not in r):continue
                    x,y,a,b=rect(t["fields"])
                    expected[i]=deepcopy(t)
                    pos(expected[i],(x+c.after[0]-box[0],y+c.after[1]-box[1],a,b))
            continue
        if c.op!="object.copy":expected.remove(r)
        if c.op in ("object.delete","asset.remove"):continue
        target=deepcopy(r)
        f=target["fields"]
        page=c.destination or c.screen
        target["screen"]=f["画面"]=page
        if c.after:pos(target,c.after)
        found=[a for a in remaining if a["screen"]==page and a["kind"]==r["kind"] and a["id"]==r["id"]
               and (a["id"] or rect(a["fields"])==rect(f)
                    or (c.op=="font.set" and rect(a["fields"])[:2]==rect(f)[:2]))]
        require(len(found)==1,f"{page} {box} 原厂回读不唯一")
        actual=found[0]
        if c.op=="font.set":
            f["字体"]=c.font
            f["文本/数值尺寸(高)"]=str(c.size)
            f.pop("文本/数值尺寸(宽)",None)
            if r["kind"]=="画面切换开关":
                sub=f["子记录"][0]
                sub["字体"]=c.font
                sub["文本/数值尺寸(高)"]=str(c.size)
                sub.pop("文本/数值尺寸(宽)",None)
            if r["kind"] in ("文本","数值输入","数值显示"):
                if r["kind"]=="文本" and f.get("显示方向")=="横":f.pop("显示方向")
                x,y,a,b=rect(actual["fields"])
                require((x,y)==box[:2] and a*b>0 and x+a<=width and y+b<=height,"文字自动尺寸越界或移位")
                if r["kind"]!="文本":
                    require(a<=box[2] and b<=box[3],"数值自动尺寸超出原控件")
                pos(target,(x,y,a,b))
                if (a,b)!=box[2:]:
                    resized.append(dict(screen=c.screen,before=box,after=(x,y,a,b)))
        if c.op=="appearance.set":
            state,k=state_field(f,c.field)
            val=state_field(actual["fields"],c.field)[0][k]
            require(rgb565(rgb(val))==rgb565(c.color[1:]),"颜色回读不符")
            state[k]=val
        a,b=fields(target),fields(actual)
        require(a==b,f"{page} {box} 属性不符 {[k for k in a.keys()|b.keys() if a.get(k)!=b.get(k)]}")
        processed.append((target,actual))
        remaining.remove(actual)
    # Retain edited controls in the identity audit even if all objects were edited.
    expected.extend(t for t,a in processed)
    remaining.extend(a for t,a in processed)
    if work[0][0].include:
        def sortkey(r):
            return r["screen"],r["kind"],r["id"],rect(r["fields"])[:2],r["fields"].get("画面编号",""),rect(r["fields"])[2:]
        expected.sort(key=sortkey)
        remaining.sort(key=sortkey)
    result=verify_layout(expected,remaining,{},drawings_only=True)
    result.update(changed_fields=len(work),auto_size=resized,moved=sum(c.op in ("group.move","object.transform") for c,_,_ in work),
                  removed=len(before)-len(after)+sum(c.op=="object.copy" for c,_,_ in work),
                  copied=sum(c.op=="object.copy" for c,_,_ in work))
    return result


RECT_COLORS={"线条颜色":2391,"图形颜色":2397,"背景色":2387}
STYLE={"font.set","appearance.set"}


def appearance(w,c,r,v,pos):
    import layout_gt as gt
    import gt_inplace as ip
    from gt_builder import choose,dialog
    from contextlib import suppress
    from types import SimpleNamespace
    w.post(v,515,1,pos)
    w.post(v,514,0,pos)
    k=r["kind"]
    if c.op=="appearance.set" and c.field.startswith(("ON","OFF")):
        e=prop(c,r)
        ip.switch(w,[e],ip.target([r],e)[2])
        return
    z=dialog(w.pid,k)
    try:
        time.sleep(.25)
        if k=="注释显示(简单)":
            require([gt.readtext(gt.child(z,"Edit",i)) for i in (9053,9117)]==
                    [r["fields"][i] for i in ("组号","注释号")],"注释引用不符")
            require(gt.gui.SendMessage(gt.child(z,"Button",8954),gt.wc.BM_GETCHECK,0,0)==1,"禁止修改共享属性")
        if k=="文本":
            require(gt.readtext(gt.child(z,"Edit",3678))==r["fields"]["文本(中)"],"文本不符")
        if c.op=="font.set":
            if k=="画面切换开关":
                tabs=[]
                def tab(h,_):
                    if gt.shown(h) and gt.gui.GetClassName(h).startswith("Afx:") and gt.gui.GetDlgCtrlID(h)==1000:
                        tabs.append(h)
                gt.gui.EnumChildWindows(z,tab,None)
                ip.click_relative(w,gt.only(tabs),z,170,68)
                gt.pause_until(lambda:any(gt.gui.GetDlgCtrlID(h)==8571 for h in gt.children(z,"ComboBox")),3)
            font,size={"画面切换开关":(8571,8570),"文本":(8606,8877),"注释显示(简单)":(8558,24376),
                       "数值输入":(8664,8663),"数值显示":(8664,8663)}[k]
            require(gt.readtext(gt.child(z,"ComboBox",font))==r["fields"]["字体"],"原字体不符")
            choose(z,font,c.font)
            choose(z,size,str(c.size))
            if k=="注释显示(简单)":ip.notify_text(w,z)
        elif c.field in RECT_COLORS:
            ip.choose(w,gt.child(z,"Button",RECT_COLORS[c.field]),SimpleNamespace(before=r["fields"][c.field],after=c.color[1:]))
        else:
            ip.set_color(w,z,prop(c,r))
        ip.confirm(w,z)
    finally:
        if gt.gui.IsWindow(z):
            with suppress(Exception):gt.confirm_dialog(z,False)


def edit(path:str,expected_sha256:str,changes:list[Maintenance],width:int,height:int,allow_existing:bool=False):
    import gt_inplace as ip
    import gt_background as bg
    import layout_gt as gt
    from gt_batch import _progress
    from gt_checks import warning_gate
    from gt_fast import session,reports,Timing,preserve,write
    from gt_environment import editor_zoom
    from gt_page_editor import open_page
    from gt_project_data import grouped
    from concurrent.futures import ThreadPoolExecutor
    import os,tempfile
    from pathlib import Path
    from uuid import uuid4
    gt.require_private()
    require(bg.location()[1]==os.environ["GT_MCP_STATION"] and all(c.op in STYLE for c in changes),"外观需受保护桌面")
    root=Path(tempfile.gettempdir())
    tmp=root/("G3"+uuid4().hex[:8]+".GTX")
    src,data,_=gt._ready(path,tmp,"")
    require(digest(data)==expected_sha256,"源工程变化")
    write(tmp,data)
    with preserve(tmp),session(tmp,"") as w,ThreadPoolExecutor(max_workers=4,initializer=gt.require_private) as readers:
        startup=w.screen
        rows,counts,_,check=reports(w,root/"audit",Timing(),"before")
        warning_gate(check,counts,{c.screen for c in changes},allow_existing)
        groups=grouped(rows)
        work=plan(rows,changes,width,height)
        metrics=Counter()
        previous=page=None
        for i,(c,r,box) in enumerate(work):
            _progress(i,len(work),f"{c.screen} {c.op} {i+1}/{len(work)}")
            try:
                v=open_page(w,c.screen)
                if page!=c.screen:
                    previous=None
                    page=c.screen
                    zoom=editor_zoom(w)["zoom"]
                index=groups[page].index(r)+1
                expected=ip._select_object(w,v,index,box,zoom,previous,readers,metrics,slow=True)
                x,y,a,b=box
                point=tuple(round(t*zoom/100) for t in (x+a/2+18,y+b/2+18))
                require(all(0<t<m for t,m in zip(point,gt.gui.GetClientRect(v)[2:])),"控件不在视口内")
                appearance(w,c,r,v,gt.win32api.MAKELONG(*point))
                w.guard()
                time.sleep(.08)
                observed=tuple(gt.geometry(w.h))
                previous=(index,observed) if observed[:2]==expected[:2] else None
            except Exception as exc:
                raise ValueError(f"{i+1} {page} {box} {exc}") from exc
        open_page(w,startup)
        w.save()
    saved=tmp.read_bytes()
    require(src.read_bytes()==data and saved!=data,"源变化或未保存")
    write(root/"candidate.GTX",saved)
    return dict(sha256=digest(saved),source_sha256=expected_sha256,metrics=metrics)


def image_evidence(w,rows,pages=None,*,payloads=None):
    """Pixel-level instance hashes. Do not infer library ownership from matching bytes."""
    import struct
    import gt_patch as g
    from gt_patch_native import parse,jpeg_proof
    from gt_project_data import grouped
    instances=[]
    for p,rs in grouped(rows).items():
        if pages is not None and p not in pages:continue
        images=[r for r in rs if r["kind"] in ("位图","JPEG")]
        if not images:continue
        raw=g.grab(w,p)
        g.esc(w)
        if w.series==3000:
            from gt_groups import inspect
            records,_=inspect(raw,p,len(rs))
            starts=list(records.values())
            photos=jpeg_proof(raw,starts,rs,depth=32,payloads=payloads)
        else:
            _,starts=parse(p,raw,len(rs),image_only=True)
            photos=jpeg_proof(raw,starts,rs,payloads=payloads)
        for r in images:
            box=rect(r["fields"])
            x,y,a,b=box
            if r["kind"]=="JPEG":
                found=[e["jpeg"] for e in photos if tuple(e["box"])==box]
            else:
                found=[digest(bitmap_bytes(raw,j,a,b)) for j in starts
                       if j+90<=len(raw) and struct.unpack_from("<5i",raw,j+70)==(x,y,x+a-1,y+b-1,14)]
            require(len(found)==1,f"{p} 图片原生记录不唯一")
            instances.append(dict(screen=p,rect=list(box),key=key(r),kind=r["kind"],sha256=found[0]))
    counts=Counter((i["kind"],*i["rect"][2:],i["sha256"]) for i in instances)
    for i in instances:
        i["same_content"]=counts[(i["kind"],*i["rect"][2:],i["sha256"])]
    return instances


def verify_images(old,new,work):
    def identity(t):
        return t["screen"],tuple(t["rect"]),t["kind"],t["sha256"]
    expected=Counter(identity(t) for t in old)
    for c,r,box in work:
        if not r or c.include or r["kind"]!="位图":continue
        item,=[i for i in old if i["key"]==c.key]
        if c.op!="object.copy":expected[identity(item)]-=1
        if c.after:expected[c.destination or c.screen,c.after,r["kind"],item["sha256"]]+=1
    require(+expected==Counter(identity(t) for t in new),"非计划图片增删、移动或像素变化")
    return dict(before=old,after=new)



class ProtectedImage(BaseModel):
    model_config=ConfigDict(extra="forbid")
    screen: Page
    rect: Box
    kind: Literal["JPEG","位图"]
    sha256: Hash


def protected_images(assets,required):
    used=set()
    for item in required:
        ref=(item.screen,item.rect)
        require(ref not in used,"保护图片重复")
        used.add(ref)
        rows=[x for x in assets if x["screen"]==item.screen and tuple(x["rect"])==item.rect]
        require(len(rows)==1 and rows[0]["kind"]==item.kind and rows[0]["sha256"]==item.sha256,
                f"{item.screen} {item.rect} 保护图片缺失、重叠或摘要不符")
    return [x.model_dump(mode="json") for x in required]


def asset_report(before,after,old_bytes,new_bytes):
    def signature(r):return (r["screen"],tuple(r["rect"]),r["kind"],r["sha256"])
    old,new=Counter(map(signature,before)),Counter(map(signature,after))
    return dict(before=before,after=after,removed_instances=list((old-new).elements()),
                added_instances=list((new-old).elements()),size_bytes_before=old_bytes,
                size_bytes_after=new_bytes,delta_bytes=new_bytes-old_bytes,
                resource_released=None,scope="按位置、类型和原生摘要核对实例，未验证库资源释放")


def bitmap_bytes(raw,j,w,h):
    """Require a unique row stride ending at the native bitmap trailer."""
    import struct
    start=j+90
    lengths={((w*bits+31)//32)*4*h for bits in (1,4,8,16,24,32)}
    matches=[n for n in lengths if n and raw[start+n:start+n+12]==bytes(8)+struct.pack("<I",14)]
    require(len(matches)==1,"原生位图长度不唯一或尾部记录不匹配")
    return raw[start:start+matches[0]]
