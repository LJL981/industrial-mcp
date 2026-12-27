"""Short-lived, copy-only Designer3 jobs. Never attach to an existing editing session."""
from contextlib import contextmanager
from pathlib import Path
import time
from tempfile import TemporaryDirectory
from uuid import uuid4

from gt_recent import preserve
from gt_checks import require
from native_gt import digest, _lock
import layout_gt as gt


class Timing:
    def __init__(self):
        self.start = self.last = time.perf_counter()
        self.steps = {}

    def mark(self, name):
        now = time.perf_counter()
        self.steps[name] = round(now-self.last,3)
        self.last = now

    def report(self):
        return dict(seconds=round(time.perf_counter()-self.start,3), steps=self.steps)


@contextmanager
def session(temp, screen):
    window = gt.open_private(temp,screen,report_ready=Path(temp).suffix.lower() in ('.gtx','.gty'))
    try:
        yield window
    except BaseException as original:
        try:
            gt.close_after_check(window)
        except Exception as cleanup:
            original.add_note(f"关闭隔离窗口时另有异常 {type(cleanup).__name__}")
        raise
    else:
        gt.close_after_check(window)


def reports(w, folder, timer, stage):
    folder.mkdir()
    csv = folder/'objects.csv'
    fast = w.series==2000 or (w.series==3000 and stage in ("before","after"))
    _, items = gt._export_open(w, csv, 'objects', w.series, batch=fast)
    timer.mark(stage+'_export')
    report,errors,warnings,_,_ = gt._check_open(w,folder,batch=fast)
    timer.mark(stage+'_check')
    return items, dict(objects=len(items),screens=len({i['screen'] for i in items}),
                       errors=errors,warnings=warnings), csv, report


def write(path, data):
    with path.open('xb') as stream:
        stream.write(data)


def audit(source, screen, output):
    """Run both reports in the same private GT Designer session."""
    timer = Timing()
    dest = Path(output).resolve()
    require(not dest.exists() and dest.parent.is_dir(), '请提供新的报告目录名')
    require(gt.editor(source)[0] in (2000,3000), '仅 GTX/GTY 支持合并报告')
    with _lock, TemporaryDirectory(ignore_cleanup_errors=True) as work:
        temp = Path(work)/('G3'+uuid4().hex[:8]+Path(source).suffix.upper())
        p,data,_ = gt._ready(source,temp,screen)
        write(temp,data)
        with preserve(temp), session(temp,screen) as w:
            timer.mark('open')
            from gt_display import read_display
            display = read_display(w)
            _,summary,csv,report = reports(w,Path(work)/'audit',timer,'audit')
        require(p.read_bytes()==data, '检查期间源文件已变化')
        dest.mkdir()
        write(dest/'objects.csv',csv.read_bytes())
        write(dest/'check.csv',report.read_bytes())
        timer.mark('close_output')
        return dict(**summary,display=display,startup_screen=w.screen,source_sha256=digest(data),export=str(dest/'objects.csv'),
                    check=str(dest/'check.csv'),opens=1,**timer.report())
