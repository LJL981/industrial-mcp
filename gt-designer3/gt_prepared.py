"""Single-use, in-process handoff from a native dry run to the identical GTX patch.

Only files from an isolated worker are retained. No path, token or evidence supplied
by a client selects a cache entry. The normal source checks run again before saving.
"""
import json
from pathlib import Path
import re
import time

from gt_checks import require
from native_gt import digest

TTL = 120
MAX_BYTES = 24 * 1024**2
_entry = None
_VALID = re.compile(r"(?:station_source[.]csv|baseline[.]json|(?:windows_before|before_preview)/[BW]-[1-9][0-9]{0,4}[.]png)")


def identity(params):
    from pydantic_core import to_jsonable_python
    relevant = {k:params.get(k,False) for k in (
        "path","expected_sha256","changes","in_place","previews","allow_existing","allow_unrelated")}
    return digest(json.dumps(to_jsonable_python(relevant),sort_keys=True).encode())


def remember(folder, params):
    global _entry
    _entry = None
    files = {}
    length = 0
    if not (folder/"baseline.json").is_file():
        return False
    if not (folder/"station_source.csv").is_file():
        return False
    for p in folder.rglob("*"):
        if p.is_dir():
            continue
        name = p.relative_to(folder).as_posix()
        require(_VALID.fullmatch(name) and not p.is_symlink(), "预检证据目录不完整")
        length += p.stat().st_size
        if length > MAX_BYTES:
            return False
        files[name] = p.read_bytes()
    _entry = (identity(params),time.monotonic(),files)
    return True


def consume(folder, params):
    global _entry
    if _entry is None:
        return False
    key,when,files = _entry
    _entry = None
    if identity(params)!=key or not 0 <= time.monotonic()-when <= TTL:
        return False
    folder.mkdir()
    for name,raw in files.items():
        p = folder/name
        p.parent.mkdir(exist_ok=True)
        with p.open("xb") as stream:
            stream.write(raw)
    return True


def capture_source(w, home, source_sha, display, table, rows, changes, groups, pictures, raw_groups, previews):
    """Get pre-edit evidence on the already-open, unchanged station copy."""
    import tempfile
    from gt_patch import _preview_pages, report_key, write
    from gt_verification import capture_windows
    from gt_inplace import proof
    from gt_project_data import pick
    pages = pick(groups,list(dict.fromkeys(c.screen for c in changes)))
    refs = {"W-"+r["fields"].get("画面编号","") for r in rows
            if r["kind"]=="画面调用" and r["fields"].get("画面种类")=="窗口画面"}
    if len(refs)>63 or not refs.issubset(groups) or not home.startswith("B-"):
        return
    folder = Path(tempfile.gettempdir())/"prepared"
    folder.mkdir()
    before = {p:proof(p,raw_groups[p],groups[p],[c for c in changes if c.screen==p]) for p in pages}
    sizes = capture_windows(w,[{"window":v} for v in refs],home,folder/"windows_before")
    started=time.perf_counter()
    if previews:
        _preview_pages(w,pages,folder/"before_preview",folder/"windows_before",sizes)
    elapsed=round((time.perf_counter()-started)*1000,3)
    raw = table.read_bytes()
    write(folder/"station_source.csv",raw)
    bundle = dict(source_sha256=source_sha,display=display,startup=home,pictures=pictures,
                  original_records=before,sizes=sizes,editor=report_key(raw,b"")["editor"],
                  files={p.relative_to(folder).as_posix():digest(p.read_bytes())
                         for p in folder.rglob("*") if p.is_file()})
    marker=folder/"baseline.tmp"
    write(marker,json.dumps(bundle,ensure_ascii=False).encode("utf8"))
    marker.rename(folder/"baseline.json")
    return elapsed if previews else None


def restore(folder, source_sha, source_rows, pages, previews, dest):
    from gt_identity import verify_layout
    from gt_patch import write, report_key
    from gtd_export import records
    baseline=json.loads((folder/"baseline.json").read_text("utf8"))
    require(baseline["source_sha256"]==source_sha and baseline["editor"]==report_key(b"",b"")["editor"]
            and set(baseline["original_records"])==set(pages), "预检证据版本或目标不匹配")
    def copy(name):
        require(_VALID.fullmatch(name), "预检证据名称异常")
        data=(folder/name).read_bytes()
        require(digest(data)==baseline["files"][name], "预检证据变化")
        path=dest/name
        path.parent.mkdir(exist_ok=True)
        write(path,data)
        return path
    control=records(copy("station_source.csv"))
    delta=verify_layout(source_rows,control,{})["review_sizes"]
    sizes={}
    if delta:
        for page in {baseline["startup"],*(item["window"] for item in delta)}:
            copy("windows_before/"+page+".png")
            sizes[page]=baseline["sizes"][page]
    if previews:
        for page in pages:
            copy("before_preview/"+page+".png")
    return control,delta,sizes,baseline["original_records"],baseline["pictures"]
