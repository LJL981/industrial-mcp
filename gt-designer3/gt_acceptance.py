"""Separate execution, native check and engineering acceptance for declarative builds."""
from pydantic import BaseModel, ConfigDict, Field


class Requirements(BaseModel):
    model_config=ConfigDict(extra="forbid", strict=True)
    outline: bool = True
    driver: str | None = Field(None,min_length=1,max_length=128)
    station: int | None = Field(None,ge=0,le=255)
    subnet: str | None = Field(None,min_length=7,max_length=15)
    plc_ip: str | None = Field(None,min_length=7,max_length=15)


def preflight(plan):
    from gt_builder import COMMAND
    issues=[]
    def review(field):
        issues.append(dict(field=field,status="review_required"))
    if plan.series==3000 and plan.requirements.outline:
        review("outline")
    for field in ("station","plc_ip"):
        if getattr(plan.requirements,field) is not None:review(field)
    if plan.series==2000 and plan.requirements.driver:review("driver")
    if plan.series==3000 and plan.requirements.subnet:review("subnet.enabled")
    if not plan.pages:review("native_check")
    capabilities=[]
    for page in plan.pages:
        for i in page.items:
            inputs=i.model_dump(exclude_defaults=True)
            if i.image and not i.expected_native_sha256:
                issues.append(dict(field="native_bitmap_digest",screen=page.screen,x=i.x,y=i.y,status="review_required"))
            capabilities.append(dict(screen=page.screen,x=i.x,y=i.y,kind=i.kind,
                native_command=COMMAND[i.kind],fields=list(inputs),status="schema_accepted",
                verify_after_save=["security","figures"] if i.kind.endswith("开关") else []))
    return dict(operation="build",series=plan.series,capabilities=capabilities,
                unresolved=issues,delivery_ready=False,verification="preflight",ready=True)


def evaluate(plan,rows,summary,network,states,extra=()):
    from gt_builder import PLC
    issues=list(extra)
    def match(name,expected,got,**where):
        if got!=expected:
            issues.append(dict(field=name,expected=expected,actual=got,
                               status="unknown" if got is None else "mismatch",**where))
    required={"plc":PLC[plan.plc],"interface":"以太网" if plan.series==3000 else "以太网:多CPU连接对应"}
    required.update(plan.requirements.model_dump(exclude_none=True,exclude={"outline"}))
    if plan.got_ip:required["got_ip"]=plan.got_ip
    for field,value in required.items():
        match(field,value,network.get(field))
        if field in ("got_ip","subnet"):
            match(field+".enabled",True,network.get("port_update"))
    if plan.requirements.outline:
        for f in states["fonts"]:
            match("outline",True,f["outline"],**{k:f[k] for k in ("screen","id","row","state","font")})
    requested={(p.screen,i.x,i.y):i for p in plan.pages for i in p.items}
    from gt_checks import rect
    switches=[]
    roles=[]
    for row in rows:
        fields=row["fields"]
        item=requested[(row["screen"],*rect(fields)[:2])]
        if item.device:
            roles.append(dict(screen=row["screen"],id=row["id"],kind=item.kind,monitor=fields.get("监视软元件"),
                action=row.get("action"),feedback=fields.get("指示灯功能软元件"),visible=fields.get("显示/隐藏软元件"),
                enabled=fields.get("显示/动作触发软元件"),device_type="bit" if item.kind.startswith("位") else "word",
                radix=(8 if plan.plc=="iQ-F" else 16) if item.device.startswith(("X","Y")) else 10))
        if not item.kind.endswith("开关"):continue
        ref=dict(screen=row["screen"],id=row["id"],row=row["row"])
        for attr,key in (("display_level","安全(显示)"),("action_level","安全(动作)")):
            expected=getattr(item,attr)
            if expected is not None:match(attr,str(expected),fields.get(key),**ref)
        pictures={}
        for n,f in enumerate([fields,*fields.get("子记录",[])]):
            switches.append(dict(**ref,state=n,condition=f.get("种类"),figure=f.get("图形"),color=f.get("图形颜色"),
                                 font=f.get("字体"),display_level=fields.get("安全(显示)"),action_level=fields.get("安全(动作)")))
            if f.get("图形"):pictures[n]=f["图形"]
        for n,pic in enumerate(item.expected_figures):match("图形",pic,pictures.get(n),state=n,**ref)
    passed=bool(rows) and summary.get("errors")==0 and summary.get("warnings")==0
    mismatch=any(x["status"]=="mismatch" for x in issues)
    complete=bool(rows) and not any(x["status"]=="unknown" for x in issues)
    ready=passed and complete and not issues
    return dict(native_passed=passed,plan_matched=False if mismatch else True if complete else None,
                evidence_complete=complete,verification="verified" if ready else "blocked" if mismatch else "review_required",
                delivery_ready=ready,review_required=not ready,review_count=len(issues),
                unresolved=issues,switch_states=switches,bindings=roles,
                simulation="not_run",online="not_run",field_test="not_run")



def bitmap(item):
    from pathlib import Path
    from io import BytesIO
    from PIL import Image
    from gt_checks import require
    from native_gt import digest
    p=Path(item.image)
    require(p.is_absolute() and not str(p).startswith("\\\\") and p.suffix.lower() in (".bmp",".png")
            and p.is_file() and p.stat().st_size<=8000000,"仅限本机 BMP/PNG")
    raw=p.read_bytes()
    require(digest(raw)==item.image_sha256,"源图摘要已变化")
    with Image.open(BytesIO(raw),formats=["PNG","BMP"]) as im:
        require(im.size==(item.width,item.height) and im.width*im.height<=512000 and
                im.convert("RGBA").getextrema()[3]==(255,255),"需要不透明等尺寸图片")
    return raw


def confirm_assets(result,assets):
    from gt_checks import require
    pending=[i for i in result["unresolved"] if i["field"]=="native_bitmap_digest"]
    require(len(pending)==len(assets),"图片实例数量不符")
    for issue in pending:
        found=[a for a in assets if a["screen"]==issue["screen"] and a["rect"]==issue["box"] and a["kind"]=="位图"]
        require(len(found)==1,"图片未唯一对应")
        asset=found[0]
        asset.update(source_sha256=issue["source"],encoding="native_bitmap",original_file_preserved=None)
        issue.update(actual=asset["sha256"])
        if issue["expected"]:
            require(issue["expected"]==asset["sha256"],f'{issue["screen"]} {issue["box"]} 保护图片原生摘要不符')
            result["unresolved"].remove(issue)
    result["asset_hashes"]=assets
    result["review_count"]=len(result["unresolved"])
    if not result["unresolved"]:
        result.update(evidence_complete=True,plan_matched=True)
        if result["native_passed"]:
            result.update(verification="verified",delivery_ready=True,review_required=False)
