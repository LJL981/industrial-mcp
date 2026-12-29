"""Opt-in local telemetry. Only fixed codes and registered names may leave dispatch."""
import json
import os
from threading import Lock
import time
from pathlib import Path
from uuid import uuid4

CODES = frozenset("""BUSY TIMEOUT EDITOR_START_TIMEOUT ISOLATION_CLEANUP_FAILED ISOLATION_BLOCKED INVALID_PLAN INVALID_INPUT OPERATION_FAILED UNKNOWN_PROJECT STALE_PROJECT
UNKNOWN_TASK OUTPUT_CHANGED OUTPUT_EXISTS INTERRUPTED CANCELLED NO_OBJECTS UNSUPPORTED
UNSUPPORTED_SHAPE UNKNOWN_TOOL INVALID_ARGUMENTS INVALID_COLOR TOOL_ERROR OK REPLAY CACHED_FAILURE
FAILED_TASK_LOOKUP RUNNING""".split())
PATCH_STAGES = frozenset("""preflight worker open baseline edit save cold_reopen display_check
after_reports field_check state_check visual_check write_copy receipt publish""".split())
STATS = {}
CHECK_STATS = {}
CHECK_MODES = frozenset("native summary navigation addresses input outside capabilities editable text_metrics languages inventory manifest clearance coverage".split())
SESSION = uuid4().hex[:12]
SNAPSHOTS = {}
SNAPSHOT_LIMIT = 32
_LOCK = Lock()
_ADDITIVE = ("calls", "total_ms", "failures", "input_rejections", "execution_failures",
             "cached_failures", "failed_task_lookups", "replays", "limited", "isolation_stops", "build_isolation_events")
_SEEN_INCIDENTS = {}


def enabled():
    return os.getenv("GT_MCP_DIAGNOSTICS") == "1"


def outcome(response):
    data = response[1] if isinstance(response, tuple) and len(response) == 2 else response
    if isinstance(data, dict):
        if data.get("cache_source") == "task_lookup" and data.get("ok") is False:
            return "FAILED_TASK_LOOKUP"
        if data.get("replayed"):
            return "CACHED_FAILURE" if data.get("ok") is False else "REPLAY"
        if data.get("ok") is False:
            return data.get("error_code", "OPERATION_FAILED")
        if data.get("state") == "running":
            return "RUNNING"
    return "OK"


def _totals(rows):
    return {k: sum(row[k] for row in rows.values()) for k in _ADDITIVE}


def _delta(current, previous):
    # Peaks are not additive. Check modes are subdivisions of gt_check.
    return {name: {k: row[k] - previous.get(name, {}).get(k, 0) for k in _ADDITIVE}
            for name, row in current.items()
            if row["calls"] > previous.get(name, {}).get("calls", 0)}


def snapshot(since=""):
    """Return cumulative counters and optionally the interval between two status calls."""
    with _LOCK:
        tools = {k:v.copy() for k,v in STATS.items()}
        checks = {k:v.copy() for k,v in CHECK_STATS.items()}
        previous = SNAPSHOTS.get(since)
        marker = SESSION + "-" + uuid4().hex[:12]
        # A caller can mutate the response. Keep a separate bounded copy of counters only.
        SNAPSHOTS[marker] = ({k:v.copy() for k,v in tools.items()}, {k:v.copy() for k,v in checks.items()})
        if len(SNAPSHOTS) > SNAPSHOT_LIMIT:
            del SNAPSHOTS[next(iter(SNAPSHOTS))]
    result = dict(timings=tools, check_timings=checks,
                  timing_summary=dict(session=SESSION, snapshot_id=marker, excludes_current_call=True,
                                      **_totals(tools)))
    if since:
        if previous is None or not since.startswith(SESSION + "-"):
            result["timing_delta"] = dict(ok=False, error_code="TIMING_SNAPSHOT_UNAVAILABLE",
                reason="expired_or_unknown" if since.startswith(SESSION + "-") else "different_session",
                message="找不到同一进程的起始快照，未计算差值。请记录本次 snapshot_id 作为新起点。")
        else:
            rows = _delta(tools, previous[0])
            result["timing_delta"] = dict(ok=True, from_snapshot_id=since, to_snapshot_id=marker,
                includes_start_call=True, excludes_current_call=True,
                summary=_totals(rows), tools=rows, checks=_delta(checks, previous[1]))
    return result


def _count(table, name, ms, code, data):
    stat = table.setdefault(name, dict.fromkeys((*_ADDITIVE,"max_ms"), 0))
    stat["replays"] += int(code=="REPLAY")
    stat["limited"] += int(isinstance(data,dict) and data.get("response_limited") is True)
    stat["calls"] += 1
    stat["total_ms"] += ms
    stat["max_ms"] = max(stat["max_ms"],ms)
    stat["cached_failures"] += int(code == "CACHED_FAILURE")
    stat["failed_task_lookups"] += int(code == "FAILED_TASK_LOOKUP")
    if code not in ("OK","RUNNING","REPLAY","CACHED_FAILURE","FAILED_TASK_LOOKUP"):
        stat["failures"] += 1
        # A worker can also raise ValueError after dispatch, e.g. during readback.
        dispatched = isinstance(data, dict) and (data.get("task_id") or data.get("call_id")
                                                or data.get("dispatched") is True)
        rejected = (code in ("INVALID_ARGUMENTS","INVALID_INPUT","INVALID_COLOR","INVALID_PLAN") or
                    (code=="UNSUPPORTED" and isinstance(data,dict) and data.get("dispatched") is False)) and not dispatched
        if code in ("ISOLATION_BLOCKED","ISOLATION_CLEANUP_FAILED"):
            stat["isolation_stops"] += 1
            # This path only counts a dispatched build. gt_task uses FAILED_TASK_LOOKUP.
            if name=="gt_build" and isinstance(data,dict):
                import re
                key=data.get("incident_id")
                if (isinstance(key,str) and re.fullmatch(r"B[0-9a-f]{24}-[0-9a-f]{32}",key)
                        and key not in _SEEN_INCIDENTS):
                    _SEEN_INCIDENTS[key]=True
                    stat["build_isolation_events"]+=1
                    if len(_SEEN_INCIDENTS)>2048:
                        del _SEEN_INCIDENTS[next(iter(_SEEN_INCIDENTS))]
        else:
            stat["input_rejections" if rejected else "execution_failures"] += 1


def record(profile, registered, code, start, response=None, arguments=None):
    ms = round((time.perf_counter()-start)*1000)
    name = registered or "unknown"
    data = response[1] if isinstance(response, tuple) and len(response)==2 else response
    mode = None
    if name == "gt_check":
        supplied=(arguments or {}).get("mode", "native")
        mode=supplied if isinstance(supplied, str) and supplied in CHECK_MODES else "invalid"
    with _LOCK:
        _count(STATS,name,ms,code,data)
        if mode:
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
            if data.get("stage") in PATCH_STAGES or data.get("stage") == "input_validation":
                event["stage"] = data["stage"]
        with file.open("a", encoding="utf8") as f:
            f.write(json.dumps(event)+"\n")
    except (OSError, KeyError, TypeError):
        pass


def export_snapshot(since=""):
    from gt_response import _json, _persist
    result=snapshot(since)
    try:
        saved=_persist(_json(result))
        result.update(timing_file=saved["result_file"],timing_sha256=saved["result_sha256"])
    except OSError:
        result["timing_error"]="TIMING_FILE_UNAVAILABLE"
    return result
