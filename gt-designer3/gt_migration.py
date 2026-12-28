"""Explicit cross-series conversions, staged behind the same isolated output publisher."""
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal
from uuid import uuid4
import json
import subprocess
import time

from pydantic import Field
from gt_builder import Strict, RESOLUTIONS
from gt_checks import require


class Conversion(Strict):
    mode: Literal["convert"]
    project_id: str = Field(pattern="^P[a-f0-9]{24}$")
    model: Literal["GT37**-WX","GT37**-X","GT37**-FH"]
    width: int
    height: int
    scaling: Literal["fit","keep"]
    scale_windows: bool
    jpeg_policy: Literal["exact","review_scaled"]="exact"
    initial: str = Field("",pattern=r"^(?:B-[1-9][0-9]{0,3})?$")


def validate(plan, source):
    require(source["series"]==2000,"仅支持 GTX 转 GTY")
    require(RESOLUTIONS[3000][plan.model]==(plan.width,plan.height),"目标机型与分辨率不一致")
    require(plan.scaling=="fit" or not plan.scale_windows,"保留位置时不可缩放窗口")


def evidence(rows):
    """Return all state fonts and references, never infer outline from a family name."""
    fonts=[]
    comments=[]
    for r in rows:
        f=r["fields"]
        for n,state in enumerate([f,*f.get("子记录",[]) ]):
            ref=dict(screen=r["screen"],id=r["id"],row=r["row"],state=n,
                     condition=state.get("种类"),source_row=state.get("row",r["row"]))
            if state.get("字体"):
                font=state["字体"]
                fonts.append(dict(**ref,font=font,size=state.get("字体大小",state.get("文本/数值尺寸(高)")),
                                  outline=True if font.startswith("轮廓") else False if "点阵" in font else None))
            if state.get("注释号"):
                comments.append(dict(**ref,group=state.get("组号"),number=state["注释号"],text=state.get("注释")))
    return dict(fonts=fonts,comments=comments,library_verified=False,
                fonts_by_family=dict(Counter(x["font"] for x in fonts)),
                outline_unconfirmed=sum(x["outline"] is None for x in fonts))


def compare(before, after):
    """Compare exported semantics including anonymous and duplicate records."""
    def signature(r):
        f=r["fields"]
        keys=("种类","监视软元件","动作设置","数据格式","安全(显示)","安全(动作)","组号","注释号","注释",
              "画面编号","画面种类","切换画面种类","显示/隐藏","显示/隐藏控制触发","显示/隐藏软元件","显示/动作触发软元件","用户ID","文本(中)","指示灯功能","指示灯功能软元件","偏置功能","显示/动作触发类型")
        states=[tuple(s.get(k) for k in keys)+(s.get("显示/打印格式",s.get("显示格式")),
                s.get("显示/打印位数",s.get("显示位数"))) for s in [f,*f.get("子记录",[])]]
        refs=sorted((v.get("field"),v.get("device"),v.get("raw")) for v in r.get("refs",[]))
        return (r["screen"],r["kind"],r["id"],r.get("label"),r.get("action"),
                tuple(sorted(r.get("devices",[]))),tuple(refs),tuple(states))
    old,new=(Counter(map(signature,rs)) for rs in (before,after))
    require(bool(old) and old==new,f"导出业务字段变化，缺少 {(old-new).total()} 条，新增 {(new-old).total()} 条")
    return dict(objects=len(after),screens=len({r["screen"] for r in after}),
                controls=sum(bool(r["id"]) for r in after),subrecords=sum(len(r["fields"].get("子记录",[])) for r in after),
                addresses=len({v for r in after for v in r.get("devices",[])}),business_diff=0)


def _wizard(src, dst, plan):
    import layout_gt as gt
    from gt_builder import dialog, click, choose
    from gt_page_editor import open_initial
    gui,wc=gt.gui,gt.wc
    _,exe=gt.editor(dst)
    proc=subprocess.Popen([exe,src],cwd=exe.parent)
    pid=proc.pid
    z=dialog(pid,"机种设置",25)
    time.sleep(.45)
    require("转换为GOT3000数据" in gt.readtext(gt.child(z,"Static",44429)),"未确认转换向导")
    choose(z,4139,f"{plan.model} ({plan.width}x{plan.height})")
    original=gt.readtext(gt.child(z,"Edit",9047))
    click(z,1)
    if f"({plan.width}x{plan.height})" not in original:
        panel=dialog(pid,"MELSOFT GT Designer3 (GOT3000)")
        require("转换方法" in gt.readtext(gt.child(panel,"Static",24389)),"未确认缩放提示")
        def check(i, desired):
            button=gt.child(panel,"Button",i)
            def value():return gui.SendMessage(button,wc.BM_GETCHECK,0,0)
            if value()!=int(desired):click(panel,i)
            require(value()==int(desired),"缩放选项未确认")
        check(24391 if plan.scaling=="fit" else 24390,True)
        if plan.scaling=="fit":check(24392,plan.scale_windows)
        click(panel,1)
    def converted():
        if proc.poll() is not None:raise RuntimeError("转换进程退出")
        try:h=gt.main_window(pid)
        except RuntimeError:return None
        title=gui.GetWindowText(h)
        if gui.IsWindowEnabled(h) and title.startswith("MELSOFT GT Designer3 (GOT3000) ") and gt.active_gt.title_matches(title,src,editor_series=3000):
            return h
    h=gt.pause_until(converted,45)
    time.sleep(.65)
    if not gt.active_gt.current_page(h).startswith((plan.initial or "B-")+(":" if plan.initial else "")):
        open_initial(pid,h,plan.initial)
    gui.PostMessage(h,wc.WM_COMMAND,727,0)
    save=dialog(pid,"工程另存为")
    time.sleep(.55)
    require(".GTY" in gt.readtext(gt.child(save,"ComboBox",1136)).upper() and not dst.exists(),"目标工程格式或路径不符")
    gt.set_edit(gt.child(save,"Edit",1148),str(dst))
    click(save,1,.6)
    def ready():
        if not gui.IsWindowEnabled(h):
            gt.thumbnail_prompt(pid,h)
            return False
        return dst.exists() and pid in gt.active_gt.owners(dst)
    gt.pause_until(ready,25)
    page=gt.active_gt.current_page(h).split(":")[0]
    w=gt.EditWindow(dst,pid,page,proc)
    gt.close_after_check(w)
    return page


def photo_comparison(a,b,payloads,policy):
    from PIL import Image, ImageChops, ImageStat
    from io import BytesIO
    def by_page(images):
        return Counter((x["screen"],x["kind"]) for x in images)
    require(by_page(a)==by_page(b),"图片实例变化")
    remaining=[x for x in b if x["kind"]=="JPEG"]
    proof=[]
    for old in (x for x in a if x["kind"]=="JPEG"):
        options=[x for x in remaining if x["screen"]==old["screen"]]
        target=next((x for x in options if x["sha256"]==old["sha256"]),None)
        if target:
            proof.append(dict(screen=target["screen"],exact=True))
        else:
            require(policy=="review_scaled" and len(options)==1,"JPEG 摘要变化或无法唯一对应")
            target=options[0]
            with Image.open(BytesIO(payloads[old["sha256"]])) as src, Image.open(BytesIO(payloads[target["sha256"]])) as dst:
                require(max(src.width*src.height,dst.width*dst.height)<=16000000,"JPEG 超出核验尺寸")
                diff=ImageChops.difference(src.convert("RGB").resize((160,96)),dst.convert("RGB").resize((160,96)))
                mean=max(ImageStat.Stat(diff).mean)
                require(mean<8,"JPEG 归一化色差超出核验范围")
                proof.append(dict(screen=target["screen"],exact=False,mean_channel_error=round(mean,4),
                                  before=src.size,after=dst.size,review_required=True))
        remaining.remove(target)
    return proof


def convert(plan:Conversion,path:str,expected_sha256:str,output:str,pid:Literal[0]=0):
    import layout_gt as gt
    from gt_fast import session, reports, write, Timing, digest, preserve
    from gt_display import read_display
    from gt_maintenance import image_evidence
    from gt_batch import _progress
    gt.require_private(clipboard=True)
    t=Timing()
    payloads={}
    dest=Path(output)
    raw=Path(path).read_bytes()
    validate(plan,dict(series=gt.editor(path)[0]))
    require(digest(raw)==expected_sha256,"源工程已变化")
    dest.mkdir()
    with TemporaryDirectory(ignore_cleanup_errors=True) as td:
        src=Path(td)/("G3"+uuid4().hex[:8]+".GTX")
        dst=src.with_suffix(".GTY")
        write(src,raw)
        with preserve(src),preserve(dst):
            _progress(0,3,"源工程基线")
            with session(src,"") as w:
                before,old,*_=reports(w,dest/"before",t,"before")
                require(old["errors"]==0,"源工程存在原厂错误")
                require(not plan.initial or any(r["screen"]==plan.initial for r in before),"指定启动画面不存在")
                a=image_evidence(w,before,payloads=payloads)
            require(src.read_bytes()==raw,"源副本发生变化")
            _progress(1,3,"原厂跨系列转换")
            page=_wizard(src,dst,plan)
            saved=dst.read_bytes()
            t.mark("convert")
            _progress(2,3,"重开与业务核验")
            with session(dst,page) as w:
                display=read_display(w)
                require(display.get("model")==plan.model and display.get("logical_resolution")==[plan.width,plan.height],"目标机型或尺寸不符")
                after,new,*_=reports(w,dest/"after",t,"after")
                require(new["errors"]==0,"转换后出现原厂错误")
                b=image_evidence(w,after,payloads=payloads)
            require(saved==dst.read_bytes() and raw==src.read_bytes()==Path(path).read_bytes(),"原件或副本版本变化")
    counts=compare(before,after)
    photos=photo_comparison(a,b,payloads,plan.jpeg_policy)
    review=["核对跨系列字族、位图缩放、布局及通信参数"]
    if new["warnings"]:review.append("原厂警告需对照前后检查表")
    proof=evidence(after)
    result=dict(project="project.GTY",mode="convert",source_sha256=expected_sha256,sha256=digest(saved),
                startup_screen=page,display=display,before=old,after=new,**counts,
                native_check=True,cold_reopen=True,errors=0,warnings=new["warnings"],source_unchanged=True,
                fonts_by_family=proof["fonts_by_family"],outline_unconfirmed=proof["outline_unconfirmed"],library_verified=False,images=len(b),jpeg=photos,verification="review_required",
                delivery_ready=False,review_required=True,review=review,native_passed=not new["warnings"],
                evidence_complete=False,plan_matched=None,unresolved=review,**t.report())
    write(dest/"project.GTY",saved)
    write(dest/"receipt.json",json.dumps(dict(result,plan=plan.model_dump(),evidence=proof,
          assets_before=a,assets_after=b),ensure_ascii=False,indent=1).encode())
    return result


def window_proof(rows,pages,dest,display):
    """Sample non-uniform native window contents at their declared location."""
    from PIL import Image,ImageChops
    from gt_checks import rect
    checks=[]
    logical=display.get("logical_resolution")
    for r in rows:
        f=r["fields"]
        p=r["screen"]
        if p not in pages or r["kind"]!="画面调用" or f.get("画面种类")!="窗口画面":continue
        window="W-"+f["画面编号"]
        item=dict(page=p,window=window,status="unconfirmed")
        checks.append(item)
        if not logical or window not in pages or not p.startswith("B-"):continue
        with Image.open(dest/(p+".png")) as page, Image.open(dest/(window+".png")) as call:
            x,y,*_=rect(f)
            x,y=round(x*page.width/logical[0]),round(y*page.height/logical[1])
            if not (0<=x<page.width and 0<=y<page.height):continue
            w,h=min(call.width,page.width-x),min(call.height,page.height-y)
            ref=call.convert("RGB").crop((0,0,w,h))
            actual=page.convert("RGB").crop((x,y,x+w,y+h))
            if max(v-u for u,v in ref.getextrema())<16:continue
            if max(v-u for u,v in actual.getextrema())<8:
                item.update(status="missing_or_hidden")
                continue
            hist=ImageChops.difference(ref,actual).convert("L").histogram()
            ratio=round(sum(hist[:10])/(w*h),4)
            clipped=(w,h)!=call.size
            item.update(similarity=ratio,clipped=clipped,status="matched_region" if ratio>=.85 and not clipped else "review")
    return dict(count=len(checks),review_required=any(i["status"]!="matched_region" for i in checks),
                checks=checks,scope="仅比较同批静态窗口区域，裁切、遮挡与时间等动态内容需复核")
