"""Quantitative inventory and cross-export checks. No design defaults."""

import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from gt_checks import check_diff, rect, require
from gt_identity import index, verify_layout
from gt_patch_native import rgb, rgb565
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
            c = targets[key]
            allowed = (c.field,)
            require(
                src.get(c.field) == c.before and rgb565(rgb(f.get(c.field))) == rgb565(c.after),
                f"{page} {ident} 目标颜色与原厂回读不符",
            )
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


def verify_export(original, modified, screens=None):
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
    return dict(**verify(a, b, pages), scope="仅核对导出字段，无法证明图片字节一致或现场动作正确")
