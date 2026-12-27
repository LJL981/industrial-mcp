"""Opt-in local telemetry. Only fixed codes and registered names may leave dispatch."""
import json
import os
import time
from pathlib import Path
from uuid import uuid4

CODES = frozenset("""BUSY TIMEOUT INVALID_INPUT OPERATION_FAILED UNKNOWN_PROJECT STALE_PROJECT
UNKNOWN_TASK OUTPUT_CHANGED OUTPUT_EXISTS INTERRUPTED CANCELLED NO_OBJECTS UNSUPPORTED
UNSUPPORTED_SHAPE UNKNOWN_TOOL INVALID_ARGUMENTS TOOL_ERROR OK REPLAY RUNNING""".split())
PATCH_STAGES = frozenset("""preflight worker open baseline edit save cold_reopen display_check
after_reports field_check state_check visual_check write_copy receipt publish""".split())
STATS = {}
SESSION = uuid4().hex[:12]


def enabled():
    return os.getenv("GT_MCP_DIAGNOSTICS") == "1"


def outcome(response):
    data = response[1] if isinstance(response, tuple) and len(response) == 2 else response
    if isinstance(data, dict):
        if data.get("ok") is False:
            return data.get("error_code", "OPERATION_FAILED")
        if data.get("replayed"):
            return "REPLAY"
        if data.get("state") == "running":
            return "RUNNING"
    return "OK"


def record(profile, registered, code, start, response=None):
    ms = round((time.perf_counter()-start)*1000)
    name = registered or "unknown"
    stat = STATS.setdefault(name, dict(calls=0,total_ms=0,max_ms=0,failures=0))
    stat["calls"] += 1
    stat["total_ms"] += ms
    stat["max_ms"] = max(stat["max_ms"],ms)
    stat["failures"] += int(code not in ("OK","RUNNING","REPLAY"))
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
        data = response[1] if isinstance(response, tuple) and len(response)==2 else response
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
