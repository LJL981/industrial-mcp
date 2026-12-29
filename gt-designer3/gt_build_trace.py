"""A single atomic worker milestone, read even after a worker is stopped."""
import json
import os
from pathlib import Path
import re
from uuid import uuid4


PHASES = frozenset(("private_worker source_check wizard template restore initial_inventory "
                   "native_window native_window_size native_window_size_confirm native_window_confirm reference renumber open_import edit_number edit_title return_base created_inventory screen_switch overlay_config overlay_place overlay_read draw before_save save "
                   "close reopen cold_inventory communication cold_text cold_input native_check evidence worker_done").split())
_state = {}


def begin():
    _state.clear()
    _state.update(private_station_verified=True, non_input_desktop=True, editor_starts=0,
                  current=None, last_completed=None)
    phase("private_worker")


def _save():
    file = Path(os.environ["GT_MCP_JOURNAL"]).with_name("build-stage.json")
    temp = file.with_suffix("."+uuid4().hex+".tmp")
    temp.write_text(json.dumps(_state), "utf8")
    os.replace(temp, file)


def editor_started():
    if _state:
        _state["editor_starts"] += 1
        _save()


def phase(stage, screen=None):
    if not _state:
        return
    if stage not in PHASES:
        raise ValueError("构建阶段无效")
    _state.update(last_completed=_state["current"], current=dict(stage=stage, screen=screen))
    _save()


def read_stage(folder):
    """Only stage names, verified flags and page identifiers can reach a receipt."""
    try:
        file = folder/"build-stage.json"
        if file.is_symlink() or file.stat().st_size > 2048:
            return {}
        raw = json.loads(file.read_bytes())
        if (raw["private_station_verified"] is not True or raw["non_input_desktop"] is not True
                or type(raw["editor_starts"]) is not int or raw["editor_starts"]<0):
            return {}
        out = dict(private_station_verified=True, non_input_desktop=True, editor_starts=raw["editor_starts"])
        for name in ("last_completed","current"):
            v=raw[name]
            if v is None and name=="last_completed":
                out[name]=None
                continue
            screen=v["screen"]
            if v["stage"] not in PHASES or screen is not None and not re.fullmatch(r"[BW]-[1-9][0-9]{0,3}",screen):
                return {}
            out[name]=dict(stage=v["stage"],screen=screen)
        return out
    except (KeyError,TypeError,OSError,ValueError,RecursionError):
        return {}
