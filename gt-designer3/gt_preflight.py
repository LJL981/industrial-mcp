"""Native, copy-only inspection of a GT Designer3 patch plan."""
from collections import Counter, defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

from gt_checks import warning_gate, require
from gt_patch_native import prepare, parse, slots, rgb, u32, record_slots
from gt_palette import PaletteChange, preflight, scan
from gt_project_data import grouped


def diagnose(page, data, count, candidates):
    """Map native record order for inspection only. Never supply it to paste."""
    try:
        _, starts = parse(page,data,count,image_only=True)
    except ValueError as exc:
        for _,entry,_ in candidates:
            entry["diagnostic"] = dict(status="INVALID_GROUP", reason=str(exc))
        return
    positions = {u32(data,j+22):i for i,j in enumerate(starts)}
    mismatch = next(i for ident,i in positions.items() if ident != 10000+i)
    summary = dict(records=count, first_expected=10000+mismatch,
                   first_actual=u32(data,starts[mismatch]+22),
                   missing_count=max(positions)-9999-count,
                   reordered=list(positions)!=sorted(positions))
    for c,entry,box in candidates:
        info = entry["diagnostic"] = dict(summary)
        i = positions.get(c.id)
        if i is None:
            info.update(status="ID_ABSENT")
            continue
        info.update(record_number=i+1)
        if box:
            info.update(status="ID_ONLY")
            continue
        try:
            end = starts[i+1] if i+1<count else len(data)
            record_slots(data,starts[i],end,c,rgb(c.before))
            info.update(status="PROPERTY_MATCH")
        except ValueError as exc:
            info.update(status="PROPERTY_MISMATCH",reason=str(exc))


def inspect_plan(rows, changes, grab_page, resolution, *, in_place=False):
    if in_place:
        from gt_inplace import validate, proof
        validate(changes)
    groups = grouped(rows)
    keys = Counter((c.screen,c.id,c.field if in_place else None) for c in changes)
    pages = defaultdict(list)
    for c in changes:
        pages[c.screen].append(c)
    require(1 <= len(changes) <= 160 and len(pages)<=64, "最多160项、64个画面")
    require(len(changes)==1 or not any(isinstance(c,PaletteChange) for c in changes),
            "图形库配色不可混批")
    results = []
    for page, edits in pages.items():
        candidates = []
        for c in edits:
            entry = dict(screen=page,id=c.id,field=c.field,eligible=False)
            results.append(entry)
            try:
                require(keys[page,c.id,c.field if in_place else None]==1,"对象字段重复")
                box = None
                if isinstance(c,PaletteChange):
                    box,_ = preflight(rows,c)
                    require(resolution and box[0]+box[2]<=resolution[0] and box[1]+box[3]<=resolution[1],
                            "无法确认画布或按钮超界")
                else:
                    prepare(rows,[c])
                candidates.append((c,entry,box))
            except ValueError as exc:
                entry.update(code="INVALID_TARGET",reason=str(exc))
        if not candidates:
            continue
        data = grab_page(page)
        count = len(groups[page])
        if in_place:
            for c,entry,_ in candidates:
                try:
                    proof(page,data,groups[page],[c])
                    entry.update(eligible=True,code="OK",method="in_place")
                except ValueError as exc:
                    entry.update(code="IN_PLACE_BLOCKED",reason=str(exc))
            continue
        try:
            _,starts = parse(page,data,count)
        except ValueError as exc:
            for _,entry,_ in candidates:
                entry.update(code="NONCONTIGUOUS_IDS" if "编号不连续" in str(exc) else "GROUP_FORMAT",
                             reason=str(exc))
            if "编号不连续" in str(exc):
                diagnose(page,data,count,candidates)
            continue
        for c,entry,box in candidates:
            try:
                if box:
                    scan(data,count,c,c.before,box)
                else:
                    slots(data,starts,c,rgb(c.before))
                entry.update(eligible=True,code="OK")
            except ValueError as exc:
                entry.update(code="PROPERTY_FORMAT",reason=str(exc))
    return results


def run(source,expected,changes,allow_existing,*,in_place=False,allow_unrelated=False,previews=False):
    from gt_patch import private_project,session,reports,grab,esc,protected
    from gt_display import read_display
    with TemporaryDirectory() as work:
        with private_project(source,Path(work)/"inspection",expected) as (_,tmp,dest,sha,timer):
            with session(tmp,"") as w:
                display = read_display(w)
                home = w.screen
                rows,counts,table,report = reports(w,dest/"audit",timer,"before")
                raw_groups = {}
                retained = 0
                blockers = []
                authorization = None
                try:
                    warning_gate(report,counts,{c.screen for c in changes},allow_existing,rows=rows,changes=changes if allow_unrelated else ())
                except ValueError as exc:
                    blockers.append(dict(code="CHECK_BLOCKED",reason=str(exc)))
                    # Inform the caller only after applying the exact existing-warning rule.
                    # Do not convert a refusal to a ready plan or issue authorization.
                    if not allow_existing and not counts["errors"] and counts["warnings"]:
                        try:
                            warning_gate(report,counts,{c.screen for c in changes},True)
                        except ValueError:
                            pass
                        else:
                            authorization=dict(parameter="allow_existing", warnings=counts["warnings"],
                                               scope="仅非目标画面的既有越界和触控重叠；需明确授权后重新预检")
                def copy_page(page):
                    nonlocal retained
                    data=grab(w,page,cut=False)
                    if in_place:
                        from gt_prepared import MAX_BYTES
                        retained += len(data)
                        if retained <= MAX_BYTES:
                            raw_groups[page]=data
                    esc(w)
                    return data
                results=inspect_plan(rows,changes,copy_page,display.get("logical_resolution"),in_place=in_place)
                if not blockers and all(x["eligible"] for x in results):
                    try:
                        groups=grouped(rows)
                        pictures=protected(w,groups)
                    except ValueError as exc:
                        blockers.append(dict(code="IMAGE_CHECK",reason=str(exc)))
                    if in_place and not blockers and {c.screen for c in changes}==raw_groups.keys():
                        from gt_prepared import capture_source
                        # Extra screenshots are optional only for the dry-run handoff.
                        # The ordinary write path performs all checks on a cache miss.
                        try:
                            capture_source(w,home,sha,display,table,rows,changes,groups,pictures,raw_groups,previews)
                        except (OSError,ValueError):
                            w.guard()
    ready=not blockers and all(x["eligible"] for x in results)
    return dict(ok=True,dry_run=True,source_sha256=sha,ready=ready,items=results,
                blockers=blockers,authorization_required=authorization,checks=counts,requested=len(results),eligible_count=sum(x["eligible"] for x in results),
                methods=dict(Counter(x.get("method","group") for x in results if x["eligible"])),
                scope="eligible 仅指单项记录，未测试属性窗口。整批须检查 ready，正式写入仍须冷重开。未剪切、保存或发布工程。")
