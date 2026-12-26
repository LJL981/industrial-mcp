"""VT STUDIO 8G simplified-Chinese native isolated worker."""

import ctypes as C
import json
import re
import sys
from contextlib import nullcontext
from pathlib import Path

from hiddenwin import HiddenApp, U, W, children, cls, rect, screenshot, send, text
from timeouts import time_limit

U.GetDlgCtrlID.argtypes = [W.HWND]
U.GetParent.argtypes = [W.HWND]
U.GetParent.restype = W.HWND


def rows(box):
    n = send(box, 0x146)
    if not n or n > 65536:
        raise RuntimeError("页号下拉框不可读或为空")
    result = []
    for i in range(n):
        length = send(box, 0x149, i)
        if length is None or length > 32767:
            raise RuntimeError("页名长度异常")
        buf = C.create_unicode_buffer(32768)
        if send(box, 0x148, i, C.cast(buf, C.c_void_p)) != length:
            raise RuntimeError("页名读取失败")
        key, _, name = buf.value.partition(":")
        result.append(dict(id=key.strip(), name=name.strip(), raw=buf.value))
    return result


def active(title, key):
    if key.isdecimal():
        return bool(re.search(r"页号\s*" + re.escape(key) + r"(?!\d)", title))
    return bool(re.search(r"No\.\s*" + re.escape(key) + r"(?!\d)", title))


def address_candidates(fields):
    return [
        v
        for v in fields
        if v["enabled"]
        and v["class"] in ("Edit", "ComboBox")
        and re.match(r"^\[[0-9A-Fa-f]{2}\]\s*\S+", v["value"])
    ]


def properties(app, canvas, point):
    x, y, label = point
    left, top, _, _ = rect(canvas)
    pt = W.POINT(left + x, top + y)
    area = W.RECT()
    U.GetClientRect.argtypes = [W.HWND, C.POINTER(W.RECT)]
    if (
        not U.ScreenToClient(canvas, C.byref(pt))
        or not U.GetClientRect(canvas, C.byref(area))
        or not (0 <= pt.x < area.right and 0 <= pt.y < area.bottom)
    ):
        raise ValueError("指定点超出可见画布")
    for msg, w in [(512, 0), (513, 1), (514, 0), (515, 1), (514, 0)]:
        U.PostMessageW(canvas, msg, w, pt.x | (pt.y << 16))
        app.wait(0.05)
    dlg = app.wait(
        4,
        lambda: next(
            (z for z in app.windows() if cls(z) == "#32770" and text(z, 100)), None
        ),
    )
    if not dlg:
        raise RuntimeError("未打开控件属性")
    app.wait(0.25)
    controls = children(dlg)
    if not any(
        cls(c) == "Edit"
        and U.GetDlgCtrlID(c) in (13007, 10021)
        and text(c, 256) == label
        for c in controls
    ):
        raise RuntimeError("未核对到指定标号，检查控件类型、缩放和截图坐标")
    U.IsWindowEnabled.argtypes = [W.HWND]
    fields = []
    for c in controls:
        kind = cls(c)
        if kind not in ("Static", "Edit", "Button", "ComboBox") or not text(c, 100):
            continue
        enabled = True
        owner = c
        while owner and owner != dlg:
            enabled = enabled and bool(U.IsWindowEnabled(owner))
            owner = U.GetParent(owner)
        fields.append(
            {
                "class": kind,
                "id": U.GetDlgCtrlID(c),
                "value": text(c, 4096),
                "enabled": enabled,
            }
        )
    return dict(
        label=label,
        kind=text(dlg, 128),
        point=[x, y],
        fields=fields,
        address_candidates=address_candidates(fields),
        scope="原厂属性默认页可见字段，仅列启用地址候选",
    )


def inspect(app, out, requested, view, point=None, exe=None, on_page=None):
    def opened():
        main = None
        for h in app.windows():
            title = text(h, 512)
            if cls(h) == "#32770" and rect(h)[2] > rect(h)[0] and title:
                message = " ".join(
                    text(c, 300) for c in children(h) if cls(c) == "Static"
                )
                raise RuntimeError(f"原厂弹窗 {title} {message[:500]}")
            if title.startswith("VT STUDIO - snapshot.vfx") and (
                "页号" in title or "No." in title
            ):
                main = h
        return main

    h = app.wait(60, opened)
    if not h:
        raise TimeoutError("未识别简体中文 VT STUDIO 工程窗口")
    app.wait(1)
    app.idle(timeout=15)
    if opened() != h:
        raise RuntimeError("工程窗口发生变化")
    controls = {U.GetDlgCtrlID(c): c for c in children(h) if cls(c) == "ComboBox"}
    box = controls.get(1300)
    if not box:
        raise RuntimeError("缺少页号工具栏")
    pages = rows(box)
    ids = [r["id"] for r in pages]
    title = text(h, 512)
    result = dict(
        title=title,
        zoom=text(controls[1314], 64) if 1314 in controls else None,
        pages=pages,
        count=len(pages),
        captures=[],
    )
    if view in ("refs", "refs_only"):
        import native_refs

        native_refs.export(app, h, out)
        if view == "refs_only":
            return result
        # Keep the completed native exports if an optional verification dialog fails.
        (out / "catalog.json").write_text(json.dumps(result), "utf8")
        from position_check import check_commands

        check_commands(exe)
        view = "review"
    if view == "review":
        import position_check

        jobs = position_check.targets(out, ids)
        result["checks"] = []
        result["planned"] = sum(map(len, jobs.values()))
        (out / "catalog.json").write_text(json.dumps(result), "utf8")
        requested = [
            k for k in ids if k in jobs and (requested is None or k in requested)
        ]
        if not requested:
            return result
    if requested is None:
        return result
    wanted = ids if not requested else requested
    for key in wanted:
        if ids.count(key) != 1 or not re.fullmatch(r"[A-Z]?\d{1,8}", key):
            raise ValueError(f"页号不存在、重复或不支持 {key!r}")
    with time_limit(900) if view == "review" else nullcontext() as deadline:
        for key in wanted:
            index = ids.index(key)
            if not active(text(h, 512), key):
                if send(box, 0x14E, index) != index:
                    raise RuntimeError("无法选中页号 " + key)
                for owner in dict.fromkeys([U.GetParent(box), h]):
                    if (
                        not owner
                        or send(owner, 0x111, 1300 | (1 << 16), box, timeout=8000)
                        is None
                    ):
                        raise RuntimeError("换页消息超时 " + key)

            def verified(key=key, index=index):
                return (
                    opened() == h
                    and active(text(h, 512), key)
                    and send(box, 0x147) == index
                )

            if not app.wait(5, verified):
                raise RuntimeError(f"换页未确认 {key}，当前 {text(h, 512)}")
            app.wait(0.25)
            app.idle(timeout=8)
            target = h
            if view in ("canvas", "review"):
                targets = [
                    c
                    for c in children(h)
                    if cls(c).startswith("AfxFrameOrView")
                    and U.GetDlgCtrlID(c) == 59648
                ]
                if len(targets) != 1:
                    raise RuntimeError("无法唯一定位编辑画布")
                target = targets[0]
            if view == "review":
                if deadline.is_set():
                    break
                try:
                    checks = position_check.verify_page(
                        app,
                        h,
                        target,
                        controls[1314],
                        jobs[key],
                        verified,
                        deadline,
                    )
                except position_check.PageChanged as exc:
                    checks = [
                        dict(
                            {
                                k: row[k]
                                for k in (
                                    "page",
                                    "window",
                                    "label",
                                    "offset",
                                    "anchor_x",
                                    "anchor_y",
                                )
                            },
                            reason="page_changed",
                            detail=str(exc),
                        )
                        for row in jobs[key]
                    ]
                result["checks"].extend(checks)
                with (out / "progress.jsonl").open("a", encoding="utf8") as progress:
                    print(json.dumps({"page": key, "checks": checks}), file=progress)
                continue
            if point:
                if not verified():
                    raise RuntimeError("当前页发生变化")
                result["properties"] = properties(app, target, point)
                result["page"] = key
                del result["pages"]
                return result
            path = out / (key + ".png")
            if not screenshot(target, path) or not verified():
                raise RuntimeError("截图未通过核对 " + key)
            l, t, r, b = rect(target)
            result["captures"].append(
                dict(
                    id=key,
                    path=str(path),
                    width=r - l,
                    height=b - t,
                    title=text(h, 512),
                )
            )
            if on_page is not None:
                on_page(h, key)
                if not verified():
                    raise RuntimeError("清单执行期间画面变化 " + key)
    return result


if __name__ == "__main__":
    import uuid

    import win32api
    import win32job

    # Close the private VTS process even when the parent times out.
    group = win32job.CreateJobObject(None, uuid.uuid4().hex)
    kind = win32job.JobObjectExtendedLimitInformation
    limits = win32job.QueryInformationJobObject(group, kind)
    limits["BasicLimitInformation"]["LimitFlags"] |= (
        win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    )
    win32job.SetInformationJobObject(group, kind, limits)
    win32job.AssignProcessToJobObject(group, win32api.GetCurrentProcess())
    job = json.load(sys.stdin)
    try:
        with HiddenApp(job["exe"], job["copy"]) as app:
            if job["view"] in ("edit_target", "edit_apply", "edit_verify"):
                import native_edit

                data = native_edit.run(app, job, inspect)
            elif job["view"] in ("batch_apply", "batch_verify"):
                import native_batch

                data = native_batch.run(app, job, inspect)
            elif job["view"] in ("structure_apply", "structure_inspect"):
                import native_structure

                data = native_structure.run(app, job, inspect)
            elif job["view"] == "project_check":
                import native_check

                data = native_check.run(app, job, inspect)
            else:
                data = inspect(
                    app,
                    Path(job["out"]),
                    job["pages"],
                    job["view"],
                    job.get("point"),
                    job["exe"],
                )
        print(json.dumps(data))
    except Exception as exc:
        out = Path(job["out"])
        catalog = out / "catalog.json"
        if job["view"] == "refs" and catalog.exists():
            data = json.loads(catalog.read_text("utf8"))
            data["checks"] = []
            progress = out / "progress.jsonl"
            if progress.exists():
                for line in progress.read_text("utf8").splitlines():
                    data["checks"].extend(json.loads(line)["checks"])
            data["review_warning"] = "位置复核提前停止，仅保留已完成页面。" + str(exc)
            print(json.dumps(data))
        else:
            print(json.dumps(dict(error=str(exc) or type(exc).__name__)))
