"""Evidence for GT window references and engineering-level write verdicts."""
import re
import json
from collections import Counter

from gt_checks import require, rect
from gt_identity import verify_layout

WRITES = frozenset(("gt_visual_edit","gt_gtx_patch","gt_gtx_batch_layout","gt_gtx_edit","gt_gty_patch",
                    "gt_modify", "gt_gtx_layout", "gt_gtx_duplicate", "gt_gtx_new_screen",
                    "gt_gtx_momentary", "gt_project_layout","gt_project_new_screen",
                    "gt_project_momentary","gt_project_duplicate"))


def window_changes(before,after):
    """Compare unnumbered window references as multisets. Keep duplicates."""
    def refs(rows):
        return Counter((r["screen"],r["fields"].get("画面编号"),*rect(r["fields"]))
                       for r in rows if r["kind"]=="画面调用" and r["fields"].get("画面种类")=="窗口画面")
    first,last=refs(before),refs(after)
    missing,added=first-last,last-first
    return dict(review_required=bool(missing or added),review_count=max(missing.total(),added.total()),
                window_references=dict(before_only=list(missing.elements()),after_only=list(added.elements())))


def status(data):
    """A successful command alone never constitutes a verified output."""
    proof = data.get("verified")
    proof = proof if isinstance(proof,dict) else {}
    reviews = proof.get("review_sizes")
    count = len(reviews) if isinstance(reviews,list) else 0
    diff = proof.get("checks",data.get("checks",{}))
    unexpected = proof.get("unexpected_fields")
    after = data.get("after",{})
    verified = (data.get("cold_reopen") is True and data.get("state","done")=="done"
                and isinstance(reviews,list) and data.get("source_unchanged") is not False
                and all(re.fullmatch("[a-fA-F0-9]{64}",str(data.get(k,""))) for k in ("source_sha256","sha256"))
                and unexpected == 0 and isinstance(after,dict) and after.get("errors")==0
                and isinstance(diff,dict) and diff.get("added")==[])
    if data.get("ok") is False or data.get("state") in ("failed","cancelled","interrupted"):
        state = "failed"
    elif unexpected or (isinstance(diff,dict) and diff.get("added")) or (isinstance(after,dict) and after.get("errors")):
        state = "blocked"
    elif count:
        state = "review_required"
    elif verified:
        state = "verified"
    else:
        state = "incomplete"
    return dict(verification=state,delivery_ready=state=="verified",review_count=count,
                review_required=bool(count),unexpected_fields=unexpected,
                actual_changes=proof.get("changed_fields",data.get("edited")),
                verification_scope="仅覆盖已核验的工程字段和原厂检查，不含仿真、联锁或现场运行。")


def control_export(w, rows, folder):
    """Disambiguate cross-desktop export differences *on the unchanged input*."""
    import layout_gt as gt
    if not any(r["kind"]=="画面调用" and r["fields"].get("画面种类")=="窗口画面"
               and rect(r["fields"])[2:]!=(1,1) for r in rows):
        return rows, []
    _,control = gt._export_open(w,folder/"station_source.csv","objects",w.series,batch=True)
    delta = verify_layout(rows,control,{})["review_sizes"]
    return control,delta


def capture_windows(w, delta, home, folder):
    from PIL import Image
    from gt_patch import capture
    from gt_page_editor import open_page
    if not delta or not home.startswith("B-"):
        return {}
    pages = sorted({item["window"] for item in delta})
    if len(pages)>63:
        return {}
    current = w.screen
    capture(w,[home,*pages],folder)
    open_page(w,current,interval=.04)
    sizes = {}
    for page in [home,*pages]:
        with Image.open(folder/(page+".png")) as img:
            sizes[page] = list(img.size)
    return sizes


def reconcile(proof, delta, original, final, home, display):
    """Resolve only exact, row-specific reproductions with matching native window geometry."""
    if not delta:
        return
    require(original==final,"原厂窗口或基准画面预览尺寸发生变化")
    panel = display.get("logical_resolution")
    ref = original.get(home)
    if not (ref and panel and ref[0]*panel[1]==ref[1]*panel[0]):
        proof["review_sizes"].extend(delta)
        return
    observed = []
    for item in delta:
        require((tuple(item["before"])==(1,1)) != (tuple(item["after"])==(1,1)), "窗口尺寸非占位变化")
        size = item["before"] if tuple(item["after"])==(1,1) else item["after"]
        image = original.get(item["window"])
        if image and all(abs(px*panel[0]-logical*ref[0])<panel[0]
                         for px,logical in zip(image,size,strict=True)):
            observed.append(item)
        else:
            proof["review_sizes"].append(item)
    proof["window_evidence"] = dict(reproduced_on_source=observed, before_px=original, after_px=final,
                                    method="同源跨环境导出对照、同环境冷重开及原厂窗口 PNG 尺寸")


def preview_pairs(folder, requested):
    """Bind each requested page to two validated PNGs without claiming visual correctness."""
    from io import BytesIO
    from PIL import Image
    from native_gt import digest

    pages = list(dict.fromkeys(c["screen"] for c in requested))
    require(pages and all(re.fullmatch(r"[BW]-[1-9][0-9]{0,4}", p) for p in pages),
            "合并截图画面清单无效")
    pairs = []
    for page in pages:
        entry = {"screen": page}
        for key, part in (("before", "before_preview"), ("after", "preview")):
            path = folder / part / (page + ".png")
            require(path.is_file() and not path.is_symlink() and not path.parent.is_junction()
                    and not path.parent.is_symlink(), f"{page} 缺少有效的原厂前后截图")
            raw = path.read_bytes()
            with Image.open(BytesIO(raw)) as image:
                require(image.format == "PNG" and entry.setdefault("size", image.size) == image.size,
                        f"{page} 原厂截图格式或前后尺寸不一致")
                image.verify()
            entry[key] = dict(file=path.relative_to(folder).as_posix(), sha256=digest(raw))
        pairs.append(entry)
    return pairs


def evidence(folder,result,requested, *, previews=False):
    """Audit the exact two exported tables, retaining unnumbered and nested fields."""
    from gtd_export import records
    from gt_identity import fields
    from native_gt import digest
    from pydantic_core import to_jsonable_python
    left=folder/"station_source.csv"
    if not left.exists():
        left=folder/"before"/"objects.csv"
    right=folder/"after"/"objects.csv"
    require(digest((folder/result["project"]).read_bytes())==result["sha256"],"输出摘要不符")
    rows=[]
    for i,(a,b) in enumerate(zip(records(left),records(right),strict=True),1):
        src,dst=fields(a),fields(b)
        for key in sorted(src.keys() | dst.keys()):
            if src.get(key)!=dst.get(key):
                rows.append(dict(ordinal=i,screen=a["screen"],id=a["id"],kind=a["kind"],
                                 field=key,before=src.get(key),after=dst.get(key)))
    plan = to_jsonable_python(requested)
    extra = {}
    if previews:
        extra["preview_pairs"] = preview_pairs(folder, plan)
        result["preview_count"] = len(extra["preview_pairs"])
    result.update(planned_changes=len(requested),export_differences=len(rows))
    with (folder/"differences.json").open("x",encoding="utf8") as file:
        json.dump(dict(**status(result),requested=plan,**extra,
                       source_sha256=result["source_sha256"],sha256=result["sha256"],
                       baseline=left.relative_to(folder).as_posix(),changes=rows,verified=result["verified"]),
                  file,ensure_ascii=False,indent=2)
