"""One private editor for the whole manifest, one save, separate cold verification."""

from pathlib import Path

import native_check
import native_edit
import native_refs
import position_check
from edit_guard import Snapshot, independent, require
from hiddenwin import text


def run(app, job, inspect):
    out = Path(job["out"])
    path = out / "snapshot.vfx"
    require(path == Path(job["copy"]) and path.is_file(), "只允许打开本次临时工程")
    baseline = Snapshot(path)
    apply = job["view"] == "batch_apply"
    ops = job["ops"]
    by_page = {}
    for i, op in enumerate(ops):
        t = op["target"]
        require(
            baseline.target(t["page"], t["offset"]) == t, "隔离工程与目标记录不匹配"
        )
        require(bool(op["changes"]) == apply, "批量操作模式错误")
        if apply:
            baseline.validate(t, op["changes"])
        by_page.setdefault(t["page"], []).append(i)
    independent(baseline, [op["target"] for op in ops])
    position_check.check_commands(job["exe"])
    app.wait(3.4)
    data = inspect(app, out, None, "canvas")
    ids = [r["id"] for r in data["pages"]]
    require(sorted(ids) == sorted(baseline.ids), "原厂与磁盘页面目录不符")
    h = native_check.main_window(app)
    checked = native_check.check(app, h, job["exe"], out, ids)
    require(checked["passed"], f"全工程数据校验未通过 {checked}，未交付")
    native_refs.export(app, h, out)
    app.wait(0.4)
    values = [None] * len(ops)
    zoom = {}

    def visit_page(main, page):
        require(main == h, "工程主窗口变化")
        for i in by_page[page]:
            op = ops[i]
            try:
                values[i], zoom[page] = native_edit.visit(
                    app, h, op["target"], op["changes"], baseline
                )
                require(
                    native_edit.title_ok(text(h, 512), page, apply)
                    and not native_edit.dialogs(app),
                    "操作后原厂状态异常",
                )
            except Exception as e:
                raise RuntimeError(
                    f"清单第 {i + 1} 项，页 {page}，偏移 {op['target']['offset']}，{e}"
                ) from e

    pages = list(by_page)
    result = inspect(app, out, pages, "canvas", on_page=visit_page)
    require(
        data["pages"] == result["pages"] and all(values), "未完成全部目标或页面清单变化"
    )
    if apply:
        native_edit.save_on_close(app, h, pages[-1])
    return dict(
        values=values,
        pid=app.pid,
        pages=data["pages"],
        zoom=zoom,
        saved=apply,
        check=checked,
    )
