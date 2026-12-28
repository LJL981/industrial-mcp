"""Deterministic analysis of Chinese GT object and check exports."""
from collections import Counter, defaultdict
import re

from gt_checks import rect, require
from gtd_export import load_export
from gt_patch_native import PropertyChange, prepare

INPUTS = {"开关", "扩展功能开关", "位开关", "字开关", "数值输入", "字符串输入", "画面切换开关"}


def text_metrics(rows, screen, font, size, offset, limit):
    """Compatibility entry point for direct text with a reference font."""
    from gt_text_metrics import measure, report
    data=measure(rows,screen,font,size,"direct",[])
    return dict(report(data,offset=offset,limit=limit),font=font,pixel_size=size)


def page(items, offset, limit):
    require(offset >= 0 and 1 <= limit <= 1000, "offset >= 0，limit 1 至 1000")
    return dict(total=len(items), items=items[offset:offset+limit],
                next_offset=offset+limit if offset+limit < len(items) else None)


def _inventory_page(items, offset, limit):
    # Only the file exporter requests an entire table. MCP pages stay bounded.
    if limit is None:
        require(offset == 0, "完整表须从首条开始")
        return dict(total=len(items), items=items, next_offset=None)
    return page(items, offset, limit)


def collect(rows,offset,limit,auto):
    result = page(rows,offset,limit)
    while auto and result["next_offset"] is not None and len(result["items"]) < 1000:
        batch = page(rows,result["next_offset"],min(limit,1000-len(result["items"])))
        result["items"].extend(batch["items"])
        result["next_offset"] = batch["next_offset"]
    return result


def identity(r):
    return dict(screen=r["screen"], id=r["id"] or None, row=r["row"], kind=r["kind"])


def summary(rows):
    groups = defaultdict(list)
    for r in rows:
        groups[r["screen"]].append(r)
    pages = [dict(screen=p, objects=len(rs), controls=sum(bool(r["id"]) for r in rs),
                  addresses=len({d for r in rs for d in r["devices"]})) for p,rs in groups.items()]
    kinds = Counter(r["kind"] for r in rows)
    return dict(objects=len(rows), subrecords=sum(len(r["fields"].get("子记录",[])) for r in rows),
                controls=sum(i["controls"] for i in pages), screens=len(groups),
                basic=sum(p.startswith("B-") for p in groups), windows=sum(p.startswith("W-") for p in groups),
                kinds=dict(kinds), kind_count=len(kinds), pages=pages,
                addresses=len({d for r in rows for d in r["devices"]}),
                model=None, resolution=None, scope="仅含导出有记录画面。对象数不含子记录，控件按非空编号统计。")


def addresses(rows, screen="", offset=0, limit=20):
    objects, fields, occupied = Counter(), Counter(), defaultdict(set)
    for r in rows:
        if screen and r["screen"] != screen.upper():
            continue
        objects.update(set(r["devices"]))
        fields.update(ref["device"] for ref in r["refs"])
        f = r["fields"]
        addr = f.get("监视软元件","").upper()
        if re.fullmatch(r"D\d+",addr) and f.get("数据格式") in (
                "无符号BIN16","有符号BIN16","无符号BIN32","有符号BIN32","实数(32位)"):
            occupied[addr].add(addr)
            if "32" in f["数据格式"]:
                occupied[addr].add("D"+str(int(addr[1:])+1))
    items = [dict(device=d, objects=n, fields=fields[d], monitor_words=sorted(occupied[d]))
             for d,n in sorted(objects.items(),key=lambda x:(-x[1],x[0]))]
    return dict(families=dict(Counter(re.match("[A-Z]+",d)[0] for d in objects)),
                scope="按对象去重及按原始字段计次。占用仅计算直接监视的 D 字 BIN16/32、实数32，不展开偏置与脚本。",
                **_inventory_page(items,offset,limit))


def navigation(rows, offset=0, limit=20):
    known = {r["screen"] for r in rows}
    edges, missing = [], Counter()
    counts = Counter()
    for r in rows:
        f = r["fields"]
        if r["kind"] not in ("画面切换开关","画面调用"):
            continue
        call = r["kind"]=="画面调用"
        kind = f.get("画面种类" if call else "切换画面种类","")
        number = f.get("画面编号","")
        fixed = call or f.get("切换目标指定")=="固定值"
        prefix = ("B" if kind in ("基本","基本画面") else
                  "W" if kind.startswith(("窗口","重叠窗口")) else None)
        target = f"{prefix}-{int(number)}" if fixed and prefix and re.fullmatch(r"\d{1,5}",number) else None
        counts["calls" if call else "switches"] += 1
        if target and target not in known:
            missing[target] += 1
        edges.append(dict(**identity(r), target=target, target_type=kind,
                          matched=target in known if target else None))
    by_screen = defaultdict(lambda: {"switches":[], "calls":[]})
    for e in edges:
        by_screen[e["screen"]]["calls" if e["kind"]=="画面调用" else "switches"].append(e["target"])
    return dict(switches=counts["switches"],calls=counts["calls"],unmatched=dict(missing),
                matched_count=sum(e["matched"] is True for e in edges),
                unmatched_count=sum(missing.values()), unmatched_targets=len(missing),
                by_screen=dict(by_screen) if offset==0 else {},
                unresolved=sum(e["target"] is None for e in edges),
                scope="未匹配表示对象导出未覆盖目标，不能据此认定跳转失效。",**_inventory_page(edges,offset,limit))


def geometry(rows, width, height, mode="input", offset=0, limit=20, screen=""):
    if screen:
        rows = [r for r in rows if r["screen"]==screen.upper()]
        require(rows, "指定画面没有可用记录")
    require(1<=width<=8192 and 1<=height<=8192,"请明确提供实际宽高 1 至 8192")
    require(mode in ("input","all","area","outside"),"未知几何选项")
    groups, outside, skipped = defaultdict(list), [], 0
    for r in rows:
        try:
            x,y,w,h = rect(r["fields"])
        except (KeyError,ValueError,TypeError):
            skipped += 1
            continue
        if w<=0 or h<=0:
            skipped += 1
            continue
        item = dict(**identity(r),rect=[x,y,w,h])
        if min(x,y)<0 or x+w>width or y+h>height:
            outside.append(item)
        if mode=="outside" or (mode=="input" and r["kind"] not in INPUTS):
            continue
        if (w==h==1) or (mode=="area" and min(w,h)==1):
            continue
        groups[r["screen"]].append((x,y,x+w,y+h,item))
    total, pairs, per_screen = 0, [], Counter()
    require(offset>=0 and 1<=limit<=1000,"offset >= 0，limit 1 至 1000")
    for page_name,boxes in groups.items():
        boxes.sort(key=lambda box:box[0])
        for n,(x,y,right,bottom,item) in enumerate(boxes):
            for j in range(n+1,len(boxes)):
                a,b,c,d,other = boxes[j]
                if a>=right:
                    break
                dy = min(bottom,d)-max(y,b)
                if dy<=0:
                    continue
                if offset<=total<offset+limit:
                    pairs.append(dict(left=item,right=other,intersection=[a,max(y,b),min(right,c)-a,dy]))
                total += 1
                per_screen[page_name] += 1
    result = page(outside,offset,limit) if mode=="outside" else dict(
        total=total,items=pairs,next_offset=offset+limit if total>offset+limit else None)
    return dict(mode=mode, screen=screen.upper(), canvas=[width,height],outside=len(outside), skipped=skipped,
                per_screen=dict(Counter(i["screen"] for i in outside) if mode=="outside" else per_screen),
                scope="按调用方给定画布和同画面半开矩形计算，未展开窗口占位、隐藏条件或运行时触控。",
                **result)


def compare(rows, check, width, height, offset=0, limit=20):
    table = load_export(check)
    require(len(table)>=5 and table[1]==["对象画面:全部画面"] and "数据检查结束" in str(table[-1]),
            "需要完整的全画面检查表")
    warnings = table[4:-1]
    require(all(len(w)==5 and w[1] in ("错误","警告") for w in warnings),"检查表格式不匹配")
    def collect(mode):
        items = []
        while True:
            part = geometry(rows,width,height,mode,len(items),100)
            items.extend(part["items"])
            if part["next_offset"] is None:
                return items
            require(len(items)<10000,"相交数量过多，请分画面检查")
    outside = collect("outside")
    pairs = collect("input")
    differences = []
    for code,items in (("GT_W00001",outside),("GT_W00002",pairs)):
        pending = list(items)
        for w in warnings:
            if w[0]!=code:
                continue
            pts = [(int(x),int(y)) for x,y in re.findall(r"[(（]\s*(-?\d+)\s*[,，]\s*(-?\d+)\s*[)）]",w[3])]
            def matches(i):
                if code=="GT_W00002":
                    objects = [i["left"],i["right"]]
                    return (objects[0]["screen"]==w[2] and (not w[4] or w[4] in [o["id"] for o in objects])
                            and sorted(pts)==sorted(tuple(o["rect"][:2]) for o in objects))
                return (i["screen"]==w[2] and bool(pts) and tuple(i["rect"][:2])==pts[0]
                        and (i["id"]==w[4] if w[4] else "对象类型:"+i["kind"] in w[3]))
            candidates = [i for i in pending if matches(i)]
            match = candidates[0] if len(candidates)==1 else None
            if match:
                pending.remove(match)
            differences.append(dict(code=code,status="both" if match else "native_only",
                                    ambiguous=len(candidates)>1, native=w, geometry=match))
        differences.extend(dict(code=code,status="geometry_only",geometry=i) for i in pending)
    return dict(errors=sum(w[1]=="错误" for w in warnings),warnings=sum(w[1]=="警告" for w in warnings),
                counts={code:dict(Counter(i["status"] for i in differences if i["code"]==code))
                        for code in ("GT_W00001","GT_W00002")},**page(differences,offset,limit))


def capabilities(rows,screen,object_id,series=None):
    found = [r for r in rows if r["screen"]==screen.upper() and r["id"]==str(object_id)]
    require(len(found)==1,"未找到唯一对象，请核对画面和编号")
    r = found[0]
    f = r["fields"]
    if series==3000:
        from gt_gty import available
        candidates=available([i for i in rows if i["screen"]==r["screen"]],r)
        return dict(**identity(r),native_verified=False,in_place_fields=candidates,palette_change=None,
                    color_edit_supported="文本颜色" in candidates,
                    scope="GTY SW_03 直接标签位开关，字号和文本颜色同时修改 OFF 与 ON。未开放单独状态或填充色。",
                    in_place_preflight=dict(dry_run=True,linked_states=True) if candidates else None)
    shape = f.get("图形","")
    field = "文本颜色" if r["kind"]=="注释显示(简单)" else "图形颜色"
    reason = None
    try:
        require(series in (None,2000),"当前组合修改只适配 GTX")
        candidate = PropertyChange(screen=r["screen"],id=object_id,field=field,
                                   before=f.get(field,""),after="000000")
        prepare([r],[candidate])
    except ValueError as exc:
        reason = str(exc)[:180]
    library = shape.startswith("FA Control Switch Figure")
    variant = None
    if library:
        m = re.fullmatch(r"(FA Control Switch Figure [^:]+?) : (SW_\d+)_0_(\w+)",shape)
        if m:
            name, base, tone = m.groups()
            expected_on = f"{name} : {base}_1_{tone}"
            variant = dict(family=name,asset=base,palette=tone,
                           paired=any(i.get("图形")==expected_on for i in f.get("子记录",[])))
        reason = "图形库开关未验证独立 OFF RGB 写入。禁止用 Rect_12 适配器重试。"
    palette = None
    if library and series in (None,2000):
        from gt_palette import PaletteChange, preflight
        try:
            c = PaletteChange(screen=r["screen"],id=object_id,field="OFF图形库配色",
                              before=f.get(field),after="红色" if f.get(field)=="蓝色" else "蓝色")
            preflight(rows,c)
            palette = c.model_dump()
        except (ValueError,KeyError):
            pass
    in_place = None
    available=in_place_fields([item for item in rows if item["screen"]==r["screen"]],r,series)
    if available:
        in_place=dict(dry_run=True,in_place=True)
        if "OFF图形颜色" in available:
            field="OFF图形颜色"
            reason=None
    return dict(native_verified=False,in_place_fields=available,in_place_preflight=in_place,preflight_tool="gt_modify(dry_run=true)",palette_change=palette, **identity(r),shape=shape, variant=variant, on_shapes=[x.get("图形") for x in f.get("子记录",[]) if x.get("图形")],
                library=library,field=field,before=f.get(field),
                color_edit_supported=reason is None, reason=reason,retryable=False,
                error_code="UNSUPPORTED_SHAPE" if reason else None,scope="in_place_preflight 提供原位预检参数，仍需指定清单。通过后仍须验证 GTX 版本和原厂记录。color_edit_supported 只表示 RGB，palette_change 非空表示可用的独立配色操作，须用户明确指定。")


def in_place_fields(rows,r,series):
    """Export-level eligibility only. Do not infer safety from colour or ID alone."""
    from gt_inplace import target
    from gt_patch_native import SWITCH_FIELDS, TEXT_OPTIONS, state_field
    if series==3000:
        from gt_gty import available
        return available(rows,r)
    if series!=2000 or not r["id"] or len(rows)>255:
        return {}
    f=r["fields"]
    fields={}
    if r["kind"]=="注释显示(简单)":
        candidates=["文本颜色"]
        if f.get("字体")=="轮廓" and f.get("文本/数值尺寸(高)") in TEXT_OPTIONS["字号"]:
            candidates.append("字号")
        if f.get("字体") in TEXT_OPTIONS["字体"]:
            candidates.append("字体")
    elif r["kind"] in ("画面切换开关","开关") and r["screen"].startswith("B-"):
        candidates=SWITCH_FIELDS
    else:
        return {}
    for field in candidates:
        try:
            state,key=state_field(f,field)
            before=state[key]
            c=PropertyChange(screen=r["screen"],id=int(r["id"]),field=field,before=before,
                             after=before if field in TEXT_OPTIONS else "000000")
            prepare([r],[c],multi=True)
            target(rows,c)
            fields[field]=before
        except (KeyError,ValueError,TypeError):
            continue
    return fields


def editable(rows,series,screen,offset,limit):
    groups=defaultdict(list)
    for r in rows:
        if not screen or r["screen"]==screen.upper():
            groups[r["screen"]].append(r)
    items=[]
    counts=Counter()
    for group in groups.values():
        for row in group:
            fields=in_place_fields(group,row,series)
            if fields:
                items.append(dict(**identity(row),before=fields))
                counts.update(fields.keys())
    if series==3000:
        return dict(**page(items,offset,limit),fields=dict(counts),native_verified=False,
                    kinds=dict(Counter(i["kind"] for i in items)),max_batch=32,
                    preflight=dict(linked_states=True,dry_run=True),
                    scope="GTY 位开关字号和文本色同时改变 ON/OFF。须显式同意两状态联动，原厂直接标签须写入时核实。")
    return dict(**page(items,offset,limit),fields=dict(counts),native_verified=False,
                kinds=dict(Counter(i["kind"] for i in items)),
                max_batch=32,preflight=dict(in_place=True,dry_run=True),
                scope="仅列出能从 GTX 对象表取到原值的原位候选。对齐需另核对。警告和原厂组记录以清单预检为准。")
