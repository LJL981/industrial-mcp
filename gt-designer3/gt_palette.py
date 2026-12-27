"""Restricted native A1 SW_02 palette transitions, one control per isolated copy."""
import struct
import json
import os
import time
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from gt_checks import check_diff, rect, require
from gt_identity import index, verify_layout
from gt_patch_native import parse
from native_gt import digest

BASE = "FA Control Switch Figure A1 : SW_02_"
PALETTE = {"蓝色": ("B",33), "红色": ("R",35)}


class PaletteChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    screen: str = Field(pattern=r"^B-[1-9][0-9]{0,4}$")
    id: int = Field(ge=10000,le=10254,strict=True)
    field: Literal["OFF图形库配色"]
    before: Literal["蓝色","红色"]
    after: Literal["蓝色","红色"]


def shape(color):
    return BASE + "0_" + PALETTE[color][0]


def preflight(rows, change):
    r = index(rows).get((change.screen,str(change.id)))
    require(int(change.screen[2:])<=32767 and r and change.before!=change.after, "对象不存在或图形库颜色未变化")
    f = r["fields"]
    sub = f.get("子记录",[])
    require(r["kind"]=="位开关" and f.get("种类")=="位开关 [条件 OFF]"
            and f.get("图形")==shape(change.before) and f.get("图形颜色")==change.before
            and len(sub)==1 and sub[0].get("种类")=="条件 ON"
            and sub[0].get("图形")==BASE+"1_B" and sub[0].get("图形颜色")=="蓝色",
            "仅适配 FA Control Switch Figure A1 SW_02 位开关，ON 须为蓝色，OFF 原值须匹配")
    box = rect(f)
    x,y,w,h = box
    require(min(x,y)>=0 and min(w,h)>=16,"控件尺寸或位置不支持")
    small = (x,y,w-2,h)
    boxes = [rect(i["fields"]) for i in rows if i["screen"]==change.screen]
    require(boxes.count(box)==1 and small not in boxes, "坐标不唯一，无法安全刷新图形")
    return box,small


def scan(group,count,change,color,box):
    _, starts = parse(change.screen,group,count)
    k = change.id-10000
    require(k<len(starts),"图形对象编号超出范围")
    start = starts[k]
    obj = group[start:starts[k+1] if k+1<len(starts) else len(group)]
    x,y,w,h = box
    hashes = {}
    for role,name,code in [("on",BASE+"1_B",34),("off",shape(color),PALETTE[color][1])]:
        text = b"\xff\xfe\xff" + bytes([len(name)]) + name.encode("utf-16le")
        require(obj.count(text)==1, "图形库记录缺失或不唯一")
        pos = obj.index(text)
        require(pos>=28 and obj[pos-12:pos]==struct.pack("<III",0x020003dd,code,3)
                and struct.unpack_from("<4i",obj,pos-28)==(x,y,x+w-1,y+h-1), "图形库编号或几何不符")
        png = obj.find(b"\x89PNG\r\n\x1a\n",pos+len(text),pos+260)
        require(png-pos in (220,231,238,249),"原厂预览记录不匹配")
        length = struct.unpack_from("<I",obj,png-4)[0]
        data = obj[png:png+length]
        require(len(data)==length and data.endswith(b"IEND\xaeB\x60\x82")
                and struct.unpack_from(">II",data,16)==(w,h),"图形尺寸或格式不符")
        hashes[role] = digest(data)
    return start+pos,hashes


def replace(group,count,c,box):
    pos,proof = scan(group,count,c,c.before,box)
    buf = bytearray(group)
    letter,code = PALETTE[c.after]
    buf[pos-8] = code
    buf[pos+4+2*(len(shape(c.before))-1)] = ord(letter)
    return bytes(buf),proof


def verify_fields(rows,after,c):
    normalized = []
    for r in after:
        if (r["screen"],r["id"])==(c.screen,str(c.id)):
            f = r["fields"].copy()
            require(f.get("图形")==shape(c.after) and f.get("图形颜色")==c.after,"原厂 OFF 配色回读不符")
            f.update(图形=shape(c.before),图形颜色=c.before)
            r = dict(r,fields=f)
        normalized.append(r)
    proof = verify_layout(rows,normalized,{})
    require(not proof["review_sizes"],"非目标窗口尺寸有变化")
    return dict(**proof,changed_fields=2,fields=["图形","图形颜色"])


def visual(first,last,box,size,color):
    from PIL import Image,ImageChops
    with Image.open(first) as a, Image.open(last) as b:
        require(a.size==b.size and a.width*size[1]==a.height*size[0],"前后预览比例不符")
        a,b = a.convert("RGB"),b.convert("RGB")
        region = ImageChops.difference(a,b).getbbox()
        x,y,w,h = box
        scale = a.width/size[0]
        require(region and region[0]>=int(x*scale) and region[1]>=int(y*scale)
                and region[2]<=(x+w)*scale+1 and region[3]<=(y+h)*scale+1,
                "未发现可见变化或变化超出目标控件")
        def pixels(image):
            colors = image.crop(region).getcolors(65536)
            require(colors is not None,"颜色数超出当前验证范围")
            return sum(n for n,(red,green,blue) in colors
                       if (red-blue if color=="红色" else blue-red)>30)
        require(pixels(b)>pixels(a),"预览未呈现目标配色")
        return list(region)


class Phases:
    def __init__(self):
        self.ms = {}
        self.current = None

    def mark(self, stage):
        now = time.monotonic()
        if self.current:
            self.ms[self.current] = round((now-self.start)*1000)
        self.current, self.start = stage, now
        journal = os.environ.get("GT_MCP_JOURNAL")
        if journal:
            path = Path(journal).with_name("phase.json")
            temp = path.with_suffix(".tmp")
            try:
                temp.write_text(json.dumps(dict(stage=stage, phase_ms=self.ms)), encoding="utf8")
                temp.replace(path)
            except OSError:
                pass


def ready_display(w):
    from gt_display import read_display
    for delay in (0, .08, .16, .32, .48):
        if delay:
            time.sleep(delay)
        display = read_display(w)
        if display:
            return display
    raise TimeoutError("原厂状态栏未就绪，停止配色修改")


def apply(source,output,expected,c,allow_existing=False):
    from gt_patch import private_project,session,reports,grouped,capture,grab,paste,esc,protected,open_page,write,save_json
    phases = Phases()
    phases.mark("open")
    with private_project(source,output,expected) as (p,tmp,dest,sha,timer):
        with session(tmp,"") as w:
            display = ready_display(w)
            size = display.get("logical_resolution")
            require(size,"无原厂逻辑分辨率，停止配色修改")
            home = w.screen
            phases.mark("baseline")
            rows,initial,_,check = reports(w,dest/"before",timer,"before")
            from gt_checks import warning_gate
            warning_gate(check,initial,{c.screen},allow_existing)
            box,small = preflight(rows,c)
            require(box[0]+box[2]<=size[0] and box[1]+box[3]<=size[1],"按钮超出画布")
            groups = grouped(rows)
            images = protected(w,groups)
            count = len(groups[c.screen])
            capture(w,[c.screen],dest/"original")
            phases.mark("edit")
            buf,old = replace(grab(w,c.screen,True),count,c,box)
            paste(w,buf)
            esc(w)
            # Force Designer to regenerate its own embedded artwork at the exact original size.
            w.resize(box,small,100)
            w.resize(small,box,100)
            esc(w)
            open_page(w,home)
            phases.mark("save")
            w.save()
        saved = tmp.read_bytes()
        require(digest(saved)!=sha,"副本未保存")
        phases.mark("cold_reopen")
        with session(tmp,home) as w:
            phases.mark("display_check")
            require(ready_display(w)==display and protected(w,groups)==images,"显示参数或 JPEG 发生变化")
            phases.mark("after_reports")
            after,result,_,last = reports(w,dest/"after",timer,"after")
            phases.mark("field_check")
            verified = verify_fields(rows,after,c)
            diff = check_diff(check,last)
            warning_gate(last,result,{c.screen},allow_existing)
            require(not diff["added"] and not diff["removed"],"配色前后检查项变化")
            verified["checks"] = diff
            phases.mark("state_check")
            _,new = scan(grab(w,c.screen),count,c,c.after,box)
            esc(w)
            require(old["on"]==new["on"] and old["off"]!=new["off"],"状态图形校验失败")
            phases.mark("visual_check")
            capture(w,[c.screen],dest/"preview")
            name = c.screen+".png"
            verified["changed_pixels_bbox"] = visual(dest/"original"/name,dest/"preview"/name,box,size,c.after)
        phases.mark("write_copy")
        require(tmp.read_bytes()==saved,"核验期间副本变化")
        write(dest/"project.GTX",saved)
        phases.mark("receipt")
        data = dict(project="project.GTX",source_sha256=sha,sha256=digest(saved),cold_reopen=True,
                    before=initial,after=result,display=display,verified=verified,modified=[c.screen],
                    phase_ms=phases.ms,on_unchanged=True,requested=c.model_dump(),**timer.report())
        from gt_verification import status
        data.update(status(data),planned_changes=1)
        save_json(dest/"receipt.json",data)
    return dict(output=str(dest),**data)
