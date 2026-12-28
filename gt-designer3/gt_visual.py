"""Explicit, copy-only GTX drawing operations. No customer templates or control creation."""
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from typing import Annotated, Literal
import struct
from pydantic import BaseModel, ConfigDict, Field, model_validator

from gt_maintenance import Maintenance, ProtectedImage
from gt_layers import Layer, reorder, native_ids, locate
from gt_patch_native import PropertyChange
from gt_batch import Placement, prepare, _edit_page, _progress
from gt_checks import rect, require, check_diff, warning_gate
from gt_identity import verify_layout
from gt_patch_native import MARKER, rgb, rgb565
from gt_project_data import grouped
from native_gt import digest

Num = Annotated[int, Field(strict=True, ge=0, le=4096)]
Box = tuple[Num, Num, Num, Num]
Color = Annotated[str, Field(pattern="^#[0-9A-Fa-f]{6}$")]
KINDS = {"rectangle":"矩形", "line":"直线", "text":"文本", "bitmap":"位图"}
CLASSES = {"rectangle":b"CGTDRectangle","line":b"CGTDPolyLine","text":b"CGTDText","bitmap":b"CGTDBitmap"}


class Seed(BaseModel):
    model_config = ConfigDict(extra="forbid")
    screen: str = Field(pattern=r"^[BW]-[1-9][0-9]{0,4}$")
    rect: Box


class Drawing(BaseModel):
    model_config = ConfigDict(extra="forbid")
    op: Literal["screen.background","shape.create","asset.import","asset.replace","shape.update"]
    screen: str = Field(pattern=r"^B-[1-9][0-9]{0,4}$")
    kind: Literal["rectangle","line","text","bitmap"]
    rect: Box
    seed: Seed
    stack: Literal["back"] | None = None
    fill: Color | None = None
    stroke: Color | None = None
    text: str | None = Field(None,max_length=64)
    scale: Literal["nearest","lanczos"] | None = None
    image: str | None = None
    image_sha256: str | None = Field(None,pattern="^[a-f0-9]{64}$")
    @model_validator(mode="after")
    def validate_op(self):
        x,y,w,h=self.rect
        require(w and h,"空图元")
        require(not self.stack or self.op in ("screen.background","shape.create","asset.import"),"置底仅适用于新增图元")
        require(not self.scale or self.kind=="bitmap","仅位图可缩放")
        require((self.op in ("asset.import","asset.replace"))== (self.kind=="bitmap"),"位图使用 asset.import")
        if self.op in ("screen.background","shape.update"):
            require(self.kind=="rectangle","底板和更新仅支持矩形")
        if self.op in ("shape.update","asset.replace"):
            require(self.screen==self.seed.screen,"更新不得跨页")
        opts={k for k in ("fill","stroke","text","image","image_sha256") if getattr(self,k) is not None}
        require(opts=={"rectangle":{"fill","stroke"},"line":{"stroke"},"text":{"fill","text"},
                       "bitmap":{"image","image_sha256"}}[self.kind],"图元参数不完整或不适用")
        if self.kind=="line":
            require(min(w,h)==1 and max(w,h)>1,"仅横线或竖线")
        if self.kind=="text":
            require(self.text.strip() and self.text.isprintable() and h in (16,32)
                    and len(self.text.encode("gbk"))*8==w,"16 点阵文本宽度需等于 GBK 字节数 × 8，高 16 或 32")
        return self


def inventory(rows,series,screen,offset,limit,width=0,height=0):
    import gt_analysis
    require(offset>=0 and 1<=limit<=1000,"分页参数不符")
    require((width==height==0) or (width>0 and height>0),"须同时提供画布宽高")
    groups=grouped(rows)
    require(not screen or screen in groups,"未知画面")
    items=[]
    for a in rows:
        p=a["screen"]
        if screen and p!=screen:continue
        f=a["fields"]
        item=dict(screen=p,id=a["id"],kind=a["kind"],rect=rect(f),row=a["row"],
                  reference=f.get("画面编号"),shape=f.get("图形"),layer="unknown",
                  candidates=gt_analysis.in_place_fields(groups[p],a,series) if a["id"] else {})
        x,y,w,h=item["rect"]
        item.update(outside=(x<0 or y<0 or x+w>width or y+h>height) if width and p.startswith("B-") else None,
                    text=f.get("文本(中)"),lock="unknown",native_verified=False)
        if (not a["id"] and a["kind"] in KINDS.values() and series==2000
                and not a.get("devices") and f.get("显示/隐藏","无")=="无"):
            item["seed_candidate"]=dict(screen=p,rect=item["rect"])
        if not item["candidates"] and "seed_candidate" not in item:
            item["reason"]="未适配原位属性或无绑定图元来源"
        items.append(item)
    return dict(items=items[offset:offset+limit],total=len(items),offset=offset,next_offset=offset+limit if offset+limit<len(items) else None,
                native_verified=False,series=series,required_group_version={2000:"1.410",3000:"1.411"}.get(series),
                supplied_canvas=[width,height] if width else None,layer_order=series==2000,object_lock=False,
                drawing_kinds=list(KINDS) if series==2000 else [],
                scope="静态候选，原厂单图元、格式与冷重开回读须另验。底板为独立矩形，不改画面系统属性。")


def pixels(c):
    from PIL import Image
    p=Path(c.image)
    require(p.is_absolute() and not str(p).startswith(chr(92)*2) and p.suffix.lower() in {".png",".bmp"}
            and p.is_file() and p.stat().st_size<=8_000_000,"只接受本地 PNG/BMP")
    raw=p.read_bytes()
    require(digest(raw)==c.image_sha256,"图片摘要变化")
    w,h=c.rect[2:]
    with Image.open(BytesIO(raw),formats=["PNG","BMP"]) as im:
        require((im.size==(w,h) or c.scale) and im.width*im.height<=4000000 and w*h<=512000 and im.convert("RGBA").getextrema()[3]==(255,255),"需等尺寸不透明图")
        buf=bytearray()
        im=im.convert("RGB")
        if im.size!=(w,h):
            im=im.resize((w,h),Image.Resampling.NEAREST if c.scale=="nearest" else Image.Resampling.LANCZOS)
        for y in reversed(range(h)):
            for x in range(w):
                r,g,b=im.getpixel((x,y))
                buf.extend(struct.pack("<H",((r>>3)<<11)|((g>>2)<<5)|(b>>3)))
            if w%2:buf.extend(bytes(2))
        return bytes(buf)


def indexed_pixels(c):
    """Only original, uncompressed bottom-up four-bit BMP scanlines."""
    if c.scale or Path(c.image).suffix.lower()!=".bmp":return None
    pixels(c)
    raw=Path(c.image).read_bytes()
    require(digest(raw)==c.image_sha256,"源图摘要变化")
    if len(raw)<118 or raw[:2]!=b"BM" or struct.unpack_from("<I",raw,14)[0]!=40:return None
    w,h=c.rect[2:]
    if struct.unpack_from("<iiHHI",raw,18)!=(w,h,1,4,0):return None
    pos=struct.unpack_from("<I",raw,10)[0]
    n=((w+7)//8)*4*h
    require(pos>=118 and pos+n<=len(raw),"BMP 颜色表或像素长度不符")
    return raw[pos:pos+n]


def same_bitmap(c,sha):
    if digest(pixels(c))==sha:return True
    indexed=indexed_pixels(c)
    return indexed is not None and digest(indexed)==sha


def plan(rows,changes,width,height):
    require(1<=len(changes)<=128 and width>0 and height>0,"每批 1 至 128 项，须给画布宽高")
    if any(isinstance(c,Maintenance) for c in changes):
        import gt_maintenance as maint
        require(all(isinstance(c,Maintenance) for c in changes),"维护操作请独立成批")
        maint.plan(rows,changes,width,height)
        return [],{},{}
    groups=grouped(rows)
    moves=[c for c in changes if isinstance(c,Placement)]
    todo,targets=prepare(rows,moves,width,height) if moves else ({},{})
    shapes=[c for c in changes if isinstance(c,Drawing)]
    from collections import Counter
    growth=Counter(c.screen for c in shapes if c.op not in ("shape.update","asset.replace"))
    require(all(len(groups.get(p,[]))+n<=255 for p,n in growth.items()),"画面对象数量超出当前原生回读范围")
    props=[c for c in changes if isinstance(c,PropertyChange)]
    layers=[c for c in changes if isinstance(c,Layer)]
    require(len(moves)+len(shapes)+len(props)+len(layers)==len(changes),"未知操作")
    require(sum(map(len,todo.values()))==len(moves),"混合清单布局原值已变化")
    if props:
        import gt_inplace as ip
        ip.validate(props)
        ip.prepare(rows,props,multi=True)
        for c in props:
            require(not c.field.endswith("对齐") and c.field!="字体" and ip.changed(c),"字体、对齐须走原位专项，或属性未变化")
            ip.target(groups[c.screen],c)
    require(len({(c.screen,c.rect) for c in layers})==len(layers),"同一图元仅可调序一次")
    for c in layers:
        locate(rows,c)
        require(not any(s.screen==c.screen for s in shapes),"已有对象调序与新增绘图请分页面提交")
    require((shapes or layers or (props and moves)) and len({c.screen for c in changes})<=8 and all(c.screen.startswith("B-") for c in changes),"只接受最多八个基本画面")
    used={(r["screen"],rect(r["fields"])) for r in rows}|{(c.screen,c.after) for c in moves}
    updates=set()
    for c in shapes:
        x,y,w,h=c.rect
        require(c.screen in groups and x+w<=width and y+h<=height,"目标画面不存在或图元越界")
        matches=[a for a in groups.get(c.seed.screen,[]) if rect(a["fields"])==c.seed.rect]
        require(len(matches)==1 and matches[0]["kind"]==KINDS[c.kind] and not matches[0]["id"]
                and not matches[0].get("devices") and matches[0]["fields"].get("显示/隐藏","无")=="无","须提供唯一、无绑定的同类原生图元")
        if c.kind=="bitmap":pixels(c)
        if c.kind=="text":
            require(matches[0]["fields"].get("字体")=="16点阵标准" and
                    matches[0]["fields"].get("显示方向")=="横","需要横向 16 点阵标准文字模板")
        if c.op in ("shape.update","asset.replace"):
            require((c.screen,c.seed.rect) not in updates,"重复更新")
            updates.add((c.screen,c.seed.rect))
        require((c.screen,c.rect) not in used or c.op in ("shape.update","asset.replace") and c.rect==c.seed.rect,"图元矩形重复")
        used.add((c.screen,c.rect))
    return shapes,todo,targets


def header(b,kind):
    name=CLASSES[kind]
    require(b[13:23]=="1.410".encode("utf-16le") and b[23:25]==bytes([1,0]) and
            b[31:31+len(name)]==name and b[29:31]==struct.pack("<H",len(name)),"需要 1.410 原生单图元")
    j=b.find(MARKER,50,260)-8
    if kind=="bitmap" and j<0:
        from gt_patch_native import BUILD_MARKER
        j=b.find(BUILD_MARKER,50,260)-8
    require(50<j<250 and len(b)>j+200,"图元记录异常")
    return j


def encode(c,raw):
    b=bytearray(raw)
    j=header(b,c.kind)
    x,y,w,h=c.rect
    old=c.seed.rect
    def ends(box):
        a,d,e,f=box
        return a,d,a+e-1,d+f-1
    def replace(at):
        require(struct.unpack_from("<4i",b,j+at)==ends(old),"源矩形与原生记录不符")
        struct.pack_into("<4i",b,j+at,*ends(c.rect))
    def color(at,value):
        b[j+at:j+at+4]=bytes.fromhex(value[1:])+bytes(1)
    if c.kind=="rectangle":
        replace(50)
        require(struct.unpack_from("<I",b,j+94)[0]==101,"底板须使用实心矩形")
        color(86,c.stroke);color(78,c.fill);color(82,c.fill)
    elif c.kind=="line":
        require(b[j+166:j+168]==bytes([2,0]),"仅支持两点线")
        replace(168);color(74,c.stroke)
    elif c.kind=="text":
        require(b[j+50:j+53]==bytes.fromhex("fffeff"),"非固定点阵文本")
        n=b[j+53]
        delta=2*(n-2)
        require(n>0 and b[j+119+delta:j+123+delta]==struct.pack("<I",1),"仅支持横向一倍点阵")
        replace(151+delta)
        color(111+delta,c.fill)
        struct.pack_into("<I",b,j+123+delta,h//16)
        b[j+53:j+54+2*n]=bytes([len(c.text)])+c.text.encode("utf-16le")
    else:
        replace(70)
        require(struct.unpack_from("<I",b,j+86)[0]==14,"未知位图编码")
        struct.pack_into("<4i",b,j+54,x,y,x+w,y+h)
        from gt_maintenance import bitmap_bytes
        payload=bitmap_bytes(b,j,*old[2:])
        replacement=pixels(c)
        if len(payload)!=((old[2]+1)//2*4)*old[3]:
            replacement=indexed_pixels(c)
            require(replacement and len(payload)==((old[2]+7)//8*4)*old[3] and old[2]>=3 and w>=3,
                    "位图原生种子只接受匹配的 4 位 BMP 或 RGB565")
        b[j+90:j+90+len(payload)]=replacement
    return bytes(b)


def verify(before,after,shapes,targets,props=(),layers=()):
    """Strip only unique, explicitly requested anonymous drawings, then verify every original field."""
    left=list(before)
    right=list(after)
    added=[]
    for c in shapes:
        if c.op in ("shape.update","asset.replace"):
            a,=[r for r in left if r["screen"]==c.screen and not r["id"] and
                r["kind"]==KINDS[c.kind] and rect(r["fields"])==c.seed.rect]
            require(not a.get("devices") and a["fields"].get("显示/隐藏","无")=="无","更新来源含条件或绑定")
            left.remove(a)
        found=[r for r in right if r["screen"]==c.screen and not r["id"] and
               r["kind"]==KINDS[c.kind] and rect(r["fields"])==c.rect]
        require(len(found)==1,f"{c.screen} {c.kind} {c.rect} 未唯一回读")
        item=found[0]
        fields=item["fields"]
        require(not item.get("devices") and fields.get("显示/隐藏","无")=="无","新增图元含条件或绑定")
        if c.kind=="text":
            require(fields.get("文本(中)")==c.text,"文本回读不符")
        for field,value in [("线条颜色",c.stroke),("文本颜色" if c.kind=="text" else "背景色",c.fill)]:
            if value:
                require(rgb565(rgb(fields[field]))==rgb565(value[1:]),f"{c.screen} {field} 回读不符 {fields[field]} / {value}")
        right.remove(item)
        added.append(fields)
    from gt_identity import fields,index
    from gt_checks import RECT
    for c in layers:
        a,b=locate(left,c),locate(right,c)
        require(fields(a)==fields(b),"层序目标字段变化")
        left.remove(a)
        right.remove(b)
    if props:
        from gt_project_data import verify as check_props
        from gt_patch_native import prepare as prep
        old=index(left)
        positions=set()
        normalized=[]
        for r in right:
            key=r["screen"],r["id"]
            if key in targets:
                require(rect(r["fields"])==targets[key],"混合布局回读不符")
                positions.add(key)
                r=dict(r,fields={**r["fields"],**{f:old[key]["fields"][f] for f in RECT}})
            normalized.append(r)
        require(positions==set(targets),"布局回读缺失")
        result=check_props(left,normalized,{c.screen for c in props},prep(left,props,multi=True))
        require(result["changed_fields"]==len(props),"属性未生效")
        result["moved"]=len(targets)
        result["properties"]=result.pop("changes")
    else:
        result=verify_layout(left,right,targets,drawings_only=True)
    result.update(objects=len(after),drawings=added,changed_fields=len(shapes)+len(targets)+len(props)+len(layers))
    return result


def apply(path:str,output:str,expected_sha256:str,changes:list[Maintenance|Drawing|Placement|PropertyChange|Layer],
          width:int,height:int,pid:Literal[0]=0,allow_existing:bool=False,previews:bool=True,
          protected_images:list[ProtectedImage] | None=None):
    import gt_patch as g
    import native_gt
    from gt_display import read_display
    from gt_fast import session, reports, write
    from gt_page_editor import open_page
    from gt_verification import status,preview_pairs
    props=[c for c in changes if isinstance(c,PropertyChange)]
    layers=[c for c in changes if isinstance(c,Layer)]
    import gt_maintenance as maint
    maintenance=any(isinstance(c,Maintenance) for c in changes)
    pages=list(dict.fromkeys([c.screen for c in changes]+[c.destination for c in changes if isinstance(c,Maintenance) and c.destination]))
    is_gty=Path(path).suffix.lower()==".gty"
    if is_gty:
        require(changes and all(isinstance(c,Maintenance) and c.op in maint.GROUP_OPS and c.include
                               and c.screen.startswith("B-") for c in changes),"GTY 仅限显式基本画面局部组合")
    with g.private_project(path,output,expected_sha256,preview_only=is_gty) as (source,tmp,dest,sha,timer):
        original=tmp.read_bytes()
        def read_object(w,page,box,cut=False):
            open_page(w,page)
            g.esc(w)
            w.pick(box,100,slow=True)
            b=g.grab(w,page,cut=cut,select=False)
            g.esc(w)
            return b
        from contextlib import ExitStack
        with ExitStack() as stack:
            w=stack.enter_context(session(tmp,""))
            startup=w.screen
            display=read_display(w)
            require(display["logical_resolution"]==[width,height],"画布与原厂分辨率不匹配")
            before,summary,_,first=reports(w,dest/"before",timer,"before")
            warning_gate(first,summary,pages,allow_existing)
            write(dest/"before/check.csv",first.read_bytes())
            shapes,todo,targets=plan(before,changes,width,height)
            work=maint.plan(before,changes,width,height) if maintenance else []
            groups=grouped(before)
            photos=[] if is_gty else g.protected(w,groups)
            audit_images=bool(work or protected_images or any(c.kind=="bitmap" for c in shapes))
            if audit_images:
                original_images=maint.image_evidence(w,before)
                maint.protected_images(original_images,protected_images or [])
            if previews:g.capture(w,pages,dest/"before_preview")
            timer.mark("before_preview")
            seeds={}
            encoded=[]
            for c in shapes:
                key=c.seed.screen,c.seed.rect
                if key not in seeds:
                    seeds[key]=read_object(w,*key)
                encoded.append(encode(c,seeds[key]))
            timer.mark("sources")
            if props:
                import tempfile,json
                from gt_inplace import proof as native_proof
                root=Path(tempfile.gettempdir())
                candidate=(root/"edit"/"candidate.GTX").read_bytes()
                edited=json.loads((root/"candidate.json").read_bytes())
                require(digest(candidate)==edited["sha256"] and sha==edited["source_sha256"],"属性中间件已变化")
                by_page={p:[c for c in props if c.screen==p] for p in {c.screen for c in props}}
                previous={p:native_proof(p,g.grab(w,p),groups[p],cs) for p,cs in by_page.items()}
                stack.close()
                require(tmp.read_bytes()==original,"基线已变化")
                tmp.write_bytes(candidate)
                w=stack.enter_context(session(tmp,startup))
                for p,cs in by_page.items():
                    now=native_proof(p,g.grab(w,p),groups[p],cs,saved=True)
                    require(previous[p]==now,"原位属性改变了其他原生字段或编号")
                    g.esc(w)
                timer.mark("appearance")
            with ThreadPoolExecutor(max_workers=4,initializer=g.require_private) as readers:
                for page,pending in todo.items():
                    _edit_page(w,page,pending,groups[page],readers)
            timer.mark("layout")
            back={}
            for i,(c,b) in enumerate(zip(shapes,encoded,strict=True)):
                _progress(i,len(shapes),f"{c.screen} {c.op} {i+1}/{len(shapes)}")
                open_page(w,c.screen)
                g.esc(w)
                if c.op in ("shape.update","asset.replace"):
                    header(read_object(w,c.screen,c.seed.rect,True),c.kind)
                g.paste(w,b)
                require(tuple(g.gt.geometry(w.h))==tuple(map(str,c.rect)),f"{c.screen} {c.kind} 定位不符 {g.gt.geometry(w.h)} / {c.rect}")
                if c.stack:
                    from gt_patch_native import u32
                    item=g.grab(w,c.screen,select=False)
                    back.setdefault(c.screen,[]).insert(0,u32(item,header(item,c.kind)+22))
                    w.send_command(w.h,8245)
                g.esc(w)
            if work and work[0][0].op in maint.STYLE:
                import tempfile,json
                root=Path(tempfile.gettempdir())
                candidate=(root/"edit"/"candidate.GTX").read_bytes()
                edited=json.loads((root/"candidate.json").read_bytes())
                require(digest(candidate)==edited["sha256"] and sha==edited["source_sha256"],"外观候选变化")
                stack.close()
                require(tmp.read_bytes()==original,"基线已变化")
                tmp.write_bytes(candidate)
                timer.mark("appearance")
            elif work and work[0][0].include:
                import gt_groups
                # Preview and CSV panes can shift the canvas origin. Restore a fresh
                # 1.410 viewport without saving or touching the user's editor.
                from gt_environment import editor_zoom
                zooms={}
                for page in pages:
                    open_page(w,page)
                    zooms[page]=editor_zoom(w)["zoom"]
                stack.close()
                require(tmp.read_bytes()==original,"导出后原始副本变化")
                w=stack.enter_context(session(tmp,startup))
                with g.expanded_view(w):
                    partitions=gt_groups.groups(w,work,before,zooms)
            elif work:
                maint.execute(w,work,before)
            order=reorder(w,before,layers,shapes)
            if not (work and work[0][0].op in maint.STYLE):
                open_page(w,startup)
                w.save()
            timer.mark("draw_save")
        saved=tmp.read_bytes()
        require(digest(saved)!=sha,"无保存变化")
        with session(tmp,startup) as w:
            timer.mark("cold_reopen")
            require(read_display(w)==display,"画布变化")
            after,counts,_,last=reports(w,dest/"after",timer,"after")
            write(dest/"after/check.csv",last.read_bytes())
            warning_gate(last,counts,pages,allow_existing)
            checks=check_diff(first,last)
            require(not checks["added"] and not checks["removed"],"原厂检查项变化")
            if audit_images:
                final_images=maint.image_evidence(w,after)
                maint.protected_images(final_images,protected_images or [])
            if work:
                proof=maint.verify(before,after,work,width,height)
                proof["groups"]=gt_groups.cold(w,partitions,after) if work[0][0].include else maint.cold(w,work,after)
                proof["images"]=maint.verify_images(original_images,final_images,work)
                proof["size_bytes"]={"before":len(original),"after":len(saved)}
            else:
                proof=verify(before,after,shapes,targets,props,layers)
            for page,ids in back.items():
                require(native_ids(w,page,len(grouped(after)[page]))[:len(ids)]==ids,"置底图元冷开顺序错误")
            if audit_images:
                proof["asset_diff"]=maint.asset_report(original_images,final_images,len(original),len(saved))
                proof["protected_images"]=maint.protected_images(final_images,protected_images or [])
            proof["back_ids"]=back
            proof["bitmap_pixels"]=[]
            for page,e in order.items():
                require(native_ids(w,page,len(grouped(after)[page]),e["calls"])==e["cold_expected"],"冷开层序不符")
            proof["layer_order"]=order
            proof["checks"]=checks
            if not is_gty:require(g.protected(w,grouped(after))==photos,"JPEG 校验失败")
            for c in shapes:
                if c.kind=="bitmap":
                    from gt_patch_native import parse
                    g.esc(w)
                    b=g.grab(w,c.screen)
                    g.esc(w)
                    _,offsets=parse(c.screen,b,len(grouped(after)[c.screen]),image_only=True)
                    x,y,wide,high=c.rect
                    found=[j for j in offsets if struct.unpack_from("<5i",b,j+70)==(x,y,x+wide-1,y+high-1,14)]
                    require(len(found)==1,f"位图矩形未唯一匹配 {c.screen} {found}")
                    data=maint.bitmap_bytes(b,found[0],wide,high)
                    require(same_bitmap(c,digest(data)),"位图像素回读不符")
                    proof["bitmap_pixels"].append(dict(screen=c.screen,rect=c.rect,source=c.image_sha256,
                                                       native_sha256=digest(data),scale=c.scale,
                                                       rgb565_sha256=digest(data) if data==pixels(c) else None))
            if previews:g.capture(w,pages,dest/"preview")
            timer.mark("preview")
        require(tmp.read_bytes()==saved,"冷重开后工程变化")
        tables=None
        if not is_gty:
            a,b,_=g._read_shared_pair(original,saved)
            native_gt.verify(a,{},b)
            tables=len(a["tables"])
            timer.mark("shared")
        project="project.GTY" if is_gty else "project.GTX"
        write(dest/project,saved)
        result=dict(output=str(dest),project=project,source_sha256=sha,sha256=digest(saved),
                    display=display,startup_screen=startup,before=summary,after=counts,verified=proof,
                    shared_tables_verified=tables,jpeg=photos,cold_reopen=True,edited=len(changes),
                    errors=counts["errors"],warnings=counts["warnings"],**timer.report())
        requested=[c.model_dump(mode="json",exclude_none=True) for c in changes]
        pairs=preview_pairs(dest,[{"screen":p} for p in pages]) if previews else []
        result.update(status(result),preview_count=len(pairs),export_differences=len(work)+len(shapes)+len(targets)+len(props))
        g.save_json(dest/"differences.json",dict(requested=requested,verified=proof,preview_pairs=pairs,
                    baseline="before/objects.csv",**status(result)))
        g.save_json(dest/"receipt.json",dict(result,output=".",requested=requested))
    return result
