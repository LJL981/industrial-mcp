"""Opt-in local telemetry. Only fixed codes and registered names may leave dispatch."""
import json
import os
import time
from pathlib import Path
from uuid import uuid4

CODES = frozenset("""BUSY TIMEOUT EDITOR_START_TIMEOUT ISOLATION_CLEANUP_FAILED INVALID_INPUT OPERATION_FAILED UNKNOWN_PROJECT STALE_PROJECT
UNKNOWN_TASK OUTPUT_CHANGED OUTPUT_EXISTS INTERRUPTED CANCELLED NO_OBJECTS UNSUPPORTED
UNSUPPORTED_SHAPE UNKNOWN_TOOL INVALID_ARGUMENTS TOOL_ERROR OK REPLAY CACHED_FAILURE RUNNING""".split())
PATCH_STAGES = frozenset("""preflight worker open baseline edit save cold_reopen display_check
after_reports field_check state_check visual_check write_copy receipt publish""".split())
STATS = {}
CHECK_STATS = {}
CHECK_MODES = frozenset("native summary navigation addresses input outside capabilities editable text_metrics languages inventory manifest clearance coverage".split())
SESSION = uuid4().hex[:12]


def enabled():
    return os.getenv("GT_MCP_DIAGNOSTICS") == "1"


def outcome(response):
    data = response[1] if isinstance(response, tuple) and len(response) == 2 else response
    if isinstance(data, dict):
        if data.get("replayed"):
            return "CACHED_FAILURE" if data.get("ok") is False else "REPLAY"
        if data.get("ok") is False:
            return data.get("error_code", "OPERATION_FAILED")
        if data.get("state") == "running":
            return "RUNNING"
    return "OK"


def snapshot():
    """Statistics only include calls that finished before this status request."""
    return dict(timings={k:v.copy() for k,v in STATS.items()},
                check_timings={k:v.copy() for k,v in CHECK_STATS.items()},
                timing_summary=dict(session=SESSION, excludes_current_call=True,
                    **{k:sum(r[k] for r in STATS.values()) for k in
                       ("calls","total_ms","failures","cached_failures","replays","limited")}))


def _count(table, name, ms, code, data):
    stat = table.setdefault(name, dict(calls=0,total_ms=0,max_ms=0,failures=0,cached_failures=0,
                                        replays=0,limited=0))
    stat["replays"] += int(code=="REPLAY")
    stat["limited"] += int(isinstance(data,dict) and data.get("response_limited") is True)
    stat["calls"] += 1
    stat["total_ms"] += ms
    stat["max_ms"] = max(stat["max_ms"],ms)
    stat["cached_failures"] += int(code == "CACHED_FAILURE")
    stat["failures"] += int(code not in ("OK","RUNNING","REPLAY","CACHED_FAILURE"))


def record(profile, registered, code, start, response=None, arguments=None):
    ms = round((time.perf_counter()-start)*1000)
    name = registered or "unknown"
    data = response[1] if isinstance(response, tuple) and len(response)==2 else response
    _count(STATS,name,ms,code,data)
    mode = None
    if name == "gt_check":
        supplied=(arguments or {}).get("mode", "native")
        mode=supplied if isinstance(supplied, str) and supplied in CHECK_MODES else "invalid"
        _count(CHECK_STATS,mode,ms,code,data)
    if not enabled():
        return
    try:
        folder = Path(os.environ["LOCALAPPDATA"]) / "GTDesigner3-MCP" / "diagnostics"
        folder.mkdir(parents=True, exist_ok=True)
        file = folder / (SESSION + ".jsonl")
        if file.exists() and file.stat().st_size >= 1024*1024:
            return
        event = dict(time=int(time.time()), profile=profile, tool=registered or "unknown",
                     code=code if code in CODES else "TOOL_ERROR",
                     ms=ms)
        if mode:
            event["mode"]=mode
        if isinstance(data, dict) and registered in ("gt_modify","gt_gtx_patch"):
            import re
            if re.fullmatch("[0-9a-f]{32}", str(data.get("call_id"))):
                event["call_id"] = data["call_id"]
            if data.get("stage") in PATCH_STAGES:
                event["stage"] = data["stage"]
        with file.open("a", encoding="utf8") as f:
            f.write(json.dumps(event)+"\n")
    except (OSError, KeyError, TypeError):
        pass
