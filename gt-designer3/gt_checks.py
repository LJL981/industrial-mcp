"""Shared checks for native exports, layouts and controller operations."""

from collections import Counter
import re

from gtd_export import load_export

RECT = ("X坐标", "Y坐标", "宽度", "高度")


def require(ok, why):
    if not ok:
        raise ValueError(why)


def rect(f):
    return tuple(int(f[k]) for k in RECT)


def warning_gate(report, counts, pages, allow_existing=False):
    diff = check_diff(report, report)
    require(counts["errors"] == 0 and diff["before"] == counts["warnings"], "原厂错误或检查计数不一致")
    if diff["before"]:
        require(allow_existing, "原厂检查存在警告，默认阻止配色")
        for code, level, page, message, _ in load_export(report)[4:-1]:
            require(level=="警告" and code in ("GT_W00001","GT_W00002")
                    and re.fullmatch(r"[BW]-[1-9][0-9]*",page) and page not in pages
                    and message.strip(), "警告涉及目标画面或类别不支持，停止配色")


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
