"""Quantitative inventory and cross-export checks. No design defaults."""

import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from gt_checks import check_diff, rect, require
from gt_identity import index, verify_layout
from gt_patch_native import rgb, rgb565, SWITCH_FIELDS, TEXT_OPTIONS, state_field
from gtd_export import load_export, records


def grouped(items):
    result = defaultdict(list)
    for i in items:
        result[i["screen"]].append(i)
    return dict(result)


def pick(groups, screens):
    pages = list(groups) if screens is None else screens
    require(0 < len(pages) <= 64 and len(pages) == len(set(pages)), "请选择 1 至 64 个不重复的画面")
    for p in pages:
        require(re.fullmatch(r"[BW]-[1-9]\d{0,4}", p) and p in groups, "未找到画面 " + p)
    return pages


def analyze(items, width=None, height=None):
    require((width is None) == (height is None), "宽高必须成对提供")
    pages = []
    for p, rows in grouped(items).items():
        kinds = Counter(i["kind"] for i in rows)
        photos = [rect(i["fields"]) for i in rows if i["kind"] in ("JPEG", "位图")]
        pages.append(
            dict(
                screen=p,
                objects=len(rows),
                controls=sum(bool(i["id"]) for i in rows),
                images=photos,
                full_background=None
                if width is None
                else any(
                    i["kind"] in ("矩形", "位图", "JPEG") and rect(i["fields"]) == (0, 0, width, height)
                    for i in rows
                ),
                calls=[
                    dict(
                        target=i["fields"].get("画面编号"),
                        type=i["fields"].get("画面种类"),
                        rect=rect(i["fields"]),
                    )
                    for i in rows
                    if i["kind"] == "画面调用"
                ],
                inputs=kinds["数值输入"] + kinds["字符串输入"],
                lights=kinds["位指示灯"],
            )
        )
    return dict(
        objects=len(items),
        controls=sum(bool(i["id"]) for i in items),
        screens=pages,
        windows=sum(i["kind"] == "画面调用" for i in items),
    )


def save_json(path, data):
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8")


def verify(before, after, screens, targets=None, checks=None):
    """Authorize main-row fields only. Never filter fields from state subrecords."""
    selected = set(screens)
    require(selected <= grouped(before).keys(), "存在未知画面")
    old = index(before)
    new = index(after)
    require(old.keys() == new.keys(), "对象编号集合变化")
    if targets is not None:
        require(targets.keys() <= old.keys() and all(p in selected for p, _ in targets), "计划含未知对象")
    actual = []
    normalized = []
    for item in after:
        page, ident = item["screen"], item["id"]
        key = page, ident
        if not ident or page not in selected:
            normalized.append(item)
            continue
        src = old[key]["fields"]
        f = item["fields"].copy()
        if targets is None:
            allowed = {
                "注释显示(简单)": ("文本颜色",),
                "开关": ("图形颜色",),
                "画面切换开关": ("图形颜色",),
            }.get(item["kind"], ())
        elif key in targets:
            from copy import deepcopy
            f=deepcopy(f)
            edits=targets[key] if isinstance(targets[key],list) else [targets[key]]
            for c in edits:
                if c.field.endswith("对齐"):
                    # Alignment is verified against the native group in apply.
                    observed=c.after
                else:
                    old_state,k=state_field(src,c.field)
                    new_state,_=state_field(f,c.field)
                    observed=new_state.get(k)
                    require(observed is not None, f"{page} {ident} 缺少回读字段 {k}")
                    matched=(observed==c.after if c.field in TEXT_OPTIONS else
                             rgb565(rgb(observed))==rgb565(c.after))
                    require(old_state.get(k)==c.before and matched,
                            f"{page} {ident} {c.field} 原值或原厂回读不符")
                    new_state[k]=c.before
                if c.before!=observed:
                    actual.append(dict(screen=page,id=ident,field=c.field,before=c.before,after=observed,
                                       evidence="native" if c.field.endswith("对齐") else "objects"))
            normalized.append(dict(item,fields=f))
            continue
        else:
            allowed = ()
        for field in allowed:
            if f.get(field) != src.get(field):
                require(field in f and field in src, "属性字段缺失")
                actual.append(dict(screen=page, id=ident, field=field, before=src[field], after=f[field]))
                f[field] = src[field]
        normalized.append(dict(item, fields=f))
    result = verify_layout(before, normalized, {})
    if checks:
        diff = check_diff(*checks)
        require(not diff["before"] and not diff["after"], "原厂检查存在错误或警告")
    return dict(
        **result,
        screens=len(grouped(before)),
        calls=sum(i["kind"] == "画面调用" for i in before),
        changed_fields=len(actual),
        changes=actual,
    )


def verify_plan(before, after, changes, *, screens=None, linked_states=False, series=None):
    """Use the write path's field semantics without granting an offline delivery verdict."""
    from gt_batch import Placement
    from gt_patch_native import PropertyChange, prepare
    require(1 <= len(changes) <= 160, "请提供 1 至 160 条显式修改清单")
    pages = list(dict.fromkeys(c.screen for c in changes))
    if screens is not None:
        require(set(pages) <= set(pick(grouped(before), screens)), "清单超出指定画面")
    from gt_visual import Drawing
    import gt_maintenance as mt
    if any(isinstance(c,mt.Maintenance) for c in changes):
        require(series==2000 and not linked_states and all(isinstance(c,mt.Maintenance) for c in changes),
                "维护清单仅可独立比对 GTX")
        require(not any(c.op in mt.GROUP_OPS for c in changes),"原生组合必须检查原厂记录")
        require(screens is None or {c.destination for c in changes if c.destination}<=set(screens),
                "复制目标页缺失")
        proof=mt.verify(before,after,mt.plan(before,changes,4096,4096),4096,4096)
        proof["changes"]=[c.model_dump(mode="json",exclude_none=True) for c in changes]
        proof["native_only"]=["图片像素、组合、画布边界与层序须核对原厂回执"]
    elif any(isinstance(c,Drawing) for c in changes) or (any(isinstance(c,Placement) for c in changes) and any(isinstance(c,PropertyChange) for c in changes)):
        from gt_visual import verify as visual_verify
        require(series==2000 and not linked_states and all(isinstance(c,(Drawing,Placement,PropertyChange)) for c in changes),
                "绘图比较仅支持 GTX 原生图元与布局")
        shapes=[c for c in changes if isinstance(c,Drawing)]
        moves=[c for c in changes if isinstance(c,Placement)]
        catalog=index(before)
        targets={}
        for c in moves:
            key=c.screen,str(c.id)
            require(key in catalog and key not in targets and rect(catalog[key]["fields"])==c.before and c.before!=c.after,
                    "布局清单编号或原矩形不符")
            targets[key]=c.after
        props=[c for c in changes if isinstance(c,PropertyChange)]
        require(not any(c.field.endswith("对齐") for c in props),"对齐须原生核验")
        proof=visual_verify(before,after,shapes,targets,props)
        proof.pop("drawings")
        proof["native_only"]=[dict(screen=c.screen,rect=c.rect,pixels=c.kind=="bitmap",stack=c.stack)
                              for c in shapes if c.kind=="bitmap" or c.stack]
        proof["changes"]=[c.model_dump(mode="json",exclude_none=True) for c in changes]
    elif all(isinstance(c, Placement) for c in changes):
        require(not linked_states, "布局不接受联动属性参数")
        catalog = index(before)
        targets = {}
        for c in changes:
            key = (c.screen, str(c.id))
            require(key in catalog and key not in targets, "清单含重复或未知编号")
            require(rect(catalog[key]["fields"]) == c.before and c.before != c.after,
                    f"{c.screen} {c.id} 原矩形不符或未变化")
            require(min(c.after[:2]) >= 0 and min(c.after[2:]) >= 2, "目标矩形无效")
            targets[key] = c.after
        proof = verify_layout(before, after, targets)
        proof["changes"] = [c.model_dump(mode="json") for c in changes]
    else:
        require(all(isinstance(c, PropertyChange) for c in changes), "布局和属性须分开核验")
        if linked_states:
            from gt_gty import plan, verify as verify_linked
            require(series in (None, 3000), "联动文本仅适用于 GTY")
            proof = verify_linked(before, after, plan(before, changes),compare=True)
        else:
            require(series in (None, 2000), "GTY 文本属性核验须显式 linked_states=true")
            require(not any(c.field.endswith("对齐") for c in changes),
                    "对齐属性须依据原厂原生记录核验，导出表不足以证实")
            # OFF图形颜色 and 图形颜色 resolve to the same main-row field.
            keys = {(c.screen,c.id,c.field.removeprefix("OFF")) for c in changes}
            require(len(keys)==len(changes), "清单同一对象字段重复")
            targets = prepare(before, changes, multi=True)
            proof = verify(before, after, pages, targets)
    mismatch = bool(proof.get("mismatch_count"))
    reviews = len(proof["review_sizes"])
    return dict(**proof, planned_changes=len(changes), actual_changes=len(proof["changes"]),
                review_required=bool(reviews), review_count=reviews, plan_matched=not reviews and not mismatch,
                unchanged_count=len(changes)-len(proof["changes"]),
                plan_status="mismatch" if mismatch else "review_required" if reviews else "matched",
                scope="仅核对导出字段与清单。窗口尺寸待复核时不得判定通过。图片、共享表、联锁和现场行为另验。")


def verify_export(original, modified, screens=None, changes=None, linked_states=False):
    first, second = load_export(original), load_export(modified)
    require(
        all(
            len(t) > 5 and t[2] == ["搜索范围:全部画面"] and len(t[4]) in (106, 109) and "对象ID" in t[4]
            for t in (first, second)
        )
        and first[1:5] == second[1:5],
        "需要两份表头相同的原厂全部画面、全字段对象表",
    )
    a, b = records(original), records(modified)
    pages = pick(grouped(a), screens) if screens is not None else list(grouped(a))
    if changes is not None:
        return verify_plan(a, b, changes, screens=screens, linked_states=linked_states)
    require(not linked_states, "linked_states 须同时提供清单")
    return dict(**verify(a, b, pages), scope="仅核对导出字段，无法证明图片字节一致或现场动作正确")
