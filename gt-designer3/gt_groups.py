"""Explicit, non-nested GTX 1.410 and GTY 1.411 group selection with native member readback."""
import re
import struct
import time
from collections import defaultdict

from gt_checks import rect,require
from gt_patch_native import MARKER,u32


def inspect(blob,page,count):
    version=blob[13:23]
    marker=bytes.fromhex("fffeff00fffeff03320037003300") if version=="1.411".encode("utf-16le") else MARKER
    require(version in ("1.410".encode("utf-16le"),"1.411".encode("utf-16le")) and 0<count<=255,"组合版本或成员数不符")
    groups=int.from_bytes(blob[23:25],"little")-count
    require(0<=groups<=100 and (groups==0 or blob[31:40]==b"CGTDGroup"),"无法识别组合头")
    start=25+(39+(groups-1)*26 if groups else 0)
    at=start+26+int.from_bytes(blob[start+4:start+6],"little")
    if blob[start+6:start+18]==b"CGTDWordLamp":
        at+=4
    require(blob[at:at+3]==b"\xff\xfe\xff" and u32(blob,at-4)==int(page[2:]),"组合所属页不符")
    title=blob[at:at+4+blob[at+3]*2]
    from gt_patch_native import BUILD_MARKER
    if version=="1.410".encode("utf-16le") and blob[at+len(title)+8:at+len(title)+22]==BUILD_MARKER:
        marker=BUILD_MARKER
    prefix=struct.pack("<I",int(page[2:]))+title
    records={}
    partition=defaultdict(set)
    for m in re.finditer(re.escape(prefix),blob):
        j=m.end()
        if blob[j+8:j+22]!=marker:continue
        ident=u32(blob,j+22)
        group=u32(blob,m.start()-12)
        require(10000<=ident<65536 and ident not in records and group<65536,"组合成员记录冲突")
        records[ident]=j
        if group:partition[group].add(ident)
        if len(records)==count:break
    require(len(records)==count and len(partition)==groups,"不支持嵌套组合或非适配对象格式")
    return records,{frozenset(ids) for ids in partition.values()}


def resolve(raw,records,rs):
    ids=set()
    for r in rs:
        if r["id"]:
            ident=int(r["id"])
            require(ident in records,"原生编号不存在")
        else:
            x,y,a,b=rect(r["fields"])
            box=struct.pack("<4i",x,y,x+a-1,y+b-1)
            candidates=[]
            for ident,j in records.items():
                if r["kind"]=="矩形":
                    ok=raw[j+50:j+66]==box
                elif r["kind"]=="文本":
                    value=r["fields"]["文本(中)"].encode("utf-16le")
                    pos=j+147+len(value)
                    ok=(raw[j+54:j+54+len(value)]==value and raw[pos:pos+16]==box)
                else:
                    ok=False
                if ok:candidates.append(ident)
            require(len(candidates)==1,"矩形或文字的原生编号不唯一")
            ident=candidates[0]
        ids.add(ident)
    require(len(ids)==len(rs),"成员重复")
    return frozenset(ids)


def marquee(w,page,box,zoom):
    import gt_patch as g
    from gt_builder import anchor
    from gt_page_editor import open_page
    from layout_gt import gui
    v=open_page(w,page)
    if w.series==3000:g.maximize_view(w)
    g.esc(w)
    left,top,width,height=box
    x,y,u,t=[round(a*zoom/100) for a in (left-5,top-6,left+width+3,top+height+2)]
    if w.series==3000:x,y,u,t=(n+16 for n in (x,y,u,t))
    require(min(x,y)>=0 and all(a<b for a,b in zip((u,t),gui.GetClientRect(v)[2:])),"框选超出视口")
    for msg,n,xx,yy in [(512,0,x,y),(513,1,x,y),(512,1,x+1,y+1),(512,1,x+3,y+2),(512,1,u,t),(514,0,u,t)]:
        pos=anchor(w,v,xx-16,yy-16)
        require(gui.ScreenToClient(v,(0,0))==(xx,yy),"隔离画布定位失败")
        w.post(v,msg,n,pos)
        time.sleep(.10)
    time.sleep(.15)
    return g.grab(w,page,select=False)


def groups(w,work,rows,zooms):
    import gt_patch as g
    from gt_page_editor import open_page
    from gt_batch import _progress
    from gt_project_data import grouped
    pages=grouped(rows)
    expected={}
    for i,(c,rs,box) in enumerate(work):
        p=c.screen
        _progress(i,len(work),f"{p} {c.op} {i+1}/{len(work)}")
        open_page(w,p)
        if p not in expected:
            zoom=zooms[p]
            raw=g.grab(w,p)
            g.esc(w)
            records,partition=inspect(raw,p,len(pages[p]))
            expected[p]=dict(raw=raw,records=records,partition=partition,zoom=zoom,operations=[])
        a=expected[p]
        ids=resolve(a["raw"],a["records"],rs)
        if c.op=="object.group":
            require(not any(ids&others for others in a["partition"]),"成员已属于原生组")
            b=marquee(w,p,box,a["zoom"])
            count=int.from_bytes(b[23:25],"little")
            require(count==len(ids),f"{p} 框选 {box} 缩放 {a['zoom']}% 预期 {len(ids)} 项，实际 {count} 项")
            selected,nested=inspect(b,p,len(ids))
            require(not nested and set(selected)==ids,f"{p} 框选成员与清单不一致 {sorted(selected)} / {sorted(ids)}")
            w.send_command(w.h,502)
            time.sleep(.35)
            a["partition"].add(ids)
        else:
            require(ids in a["partition"],"原生组成员与清单不符")
            g.esc(w)
            if w.series==3000:g.maximize_view(w)
            w.pick(box,a["zoom"],slow=True)
        require(g.gt.geometry(w.h)==list(map(str,box)),"组合外接矩形不符")
        b=g.grab(w,p,select=False)
        selected,partition=inspect(b,p,len(ids))
        require(partition=={ids} and set(selected)==ids,"选中组合记录与成员不一致")
        if c.op=="object.ungroup":
            w.send_command(w.h,523)
            time.sleep(.25)
            a["partition"].remove(ids)
        elif c.op=="group.move":
            w.resize(box,c.after,a["zoom"])
        a["operations"].append(dict(op=c.op,rect=box,ids=sorted(ids)))
        g.esc(w)
    return expected


def cold(w,expected,rows):
    import gt_patch as g
    from gt_project_data import grouped
    pages=grouped(rows)
    proof=[]
    for p,a in expected.items():
        b=g.grab(w,p)
        g.esc(w)
        records,partition=inspect(b,p,len(pages[p]))
        require(a["records"].keys()==records.keys() and partition==a["partition"],"冷开组合或编号变化")
        proof.append(dict(screen=p,groups=len(partition),members=sum(map(len,partition)),
                          zoom=a["zoom"],operations=a["operations"]))
    return proof


def inventory(w,rows,pages):
    """Resolve confirmed local members only. Refuse to guess from CSV ordering."""
    import gt_patch as g
    from gt_project_data import grouped
    from gt_maintenance import key,plain
    by_page=grouped(rows)
    result={}
    for p in pages:
        rs=by_page[p]
        raw=g.grab(w,p)
        g.esc(w)
        records,partition=inspect(raw,p,len(rs))
        lookup={}
        for r in rs:
            if r["id"] or (plain(r) and r["kind"] in ("矩形","文本")):
                try:
                    ident,=resolve(raw,records,[r])
                except ValueError:
                    continue
                require(ident not in lookup,"组合成员编号重复")
                lookup[ident]=key(r)
        result[p]=[dict(ids=sorted(ids),keys=[lookup.get(i) for i in sorted(ids)],
                        complete=ids<=lookup.keys()) for ids in sorted(partition,key=min)]
    return result
