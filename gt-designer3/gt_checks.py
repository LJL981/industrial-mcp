"""Shared checks for native exports, layouts and controller operations."""

from collections import Counter

from gtd_export import load_export

RECT = ("X坐标", "Y坐标", "宽度", "高度")


def require(ok, why):
    if not ok:
        raise ValueError(why)


def rect(f):
    return tuple(int(f[k]) for k in RECT)


def check_diff(before, after):
    def complaints(path):
        table = load_export(path)
        require(
            len(table) >= 5 and table[1] == ["对象画面:全部画面"] and "数据检查结束" in str(table[-1]),
            "请提供完整的全部画面检查报告",
        )
        require(all(len(r) == 5 and r[1] in ("错误", "警告") for r in table[4:-1]), "检查报告列不匹配")
        return Counter(tuple(r) for r in table[4:-1])

    a, b = complaints(before), complaints(after)
    return dict(
        before=a.total(),
        after=b.total(),
        added=list((b - a).elements()),
        removed=list((a - b).elements()),
    )
