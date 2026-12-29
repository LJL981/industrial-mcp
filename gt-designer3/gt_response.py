"""Limit JSON shown to clients without losing original data or splitting records."""
import hashlib
import json
import os
from uuid import uuid4

from mcp.types import TextContent

from gt_context import Store, digest
from gt_profiles import response_chars


def _json(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _persist(text):
    """Content-addressed local copy of this request, not a claim to include later pages."""
    folder = Store().root / "responses"
    for path in (folder.parent.parent, folder.parent, folder):
        if path.is_symlink() or path.is_junction():
            raise OSError("响应缓存目录不能为链接")
    folder.mkdir(parents=True, exist_ok=True)
    raw = text.encode("utf8")
    sha = hashlib.sha256(raw).hexdigest()
    dest = folder / (sha + ".json")
    if dest.is_symlink():
        raise OSError("响应文件不能为链接")
    if not dest.exists() or digest(dest) != sha:
        tmp = folder / (uuid4().hex + ".tmp")
        try:
            tmp.write_bytes(raw)
            os.replace(tmp, dest)
        finally:
            tmp.unlink(missing_ok=True)
    return dict(result_file=str(dest), result_sha256=sha)


def _summary(data):
    """Keep verdicts and counts. Large collections, especially next_args, stay atomic."""
    out = {}
    for key, value in data.items():
        if key == "timing_delta" and isinstance(value, dict):
            # Keep the interval summary even when many check modes exceed Lite's budget.
            out[key] = {k: v for k, v in value.items() if k not in ("tools", "checks")}
            for name in ("tools", "checks"):
                if name in value:
                    out[key][name + "_count"] = len(value[name])
        elif key in ("summary", "verified", "checks", "before", "after", "addresses",
                   "navigation", "verification", "counts", "address_check", "timing_summary",
                   "check_evidence", "authorization_required") and isinstance(value, dict):
            out[key] = _summary(value)
        elif isinstance(value, (dict, list)) and (len(value)>140 or
                (key=="engineering" and isinstance(value,dict) and "geometry" in value and
                 isinstance(value["geometry"],dict) and len(value["geometry"].get("boxes",()))>10)
                or len(_json(value)) > 280):
            out[key + "_count"] = len(value)
            if key == "next_args":
                out["next_args_in_file"] = True
        elif isinstance(value, str) and len(value) > 400:
            if key in ("message", "hint", "error"):
                out[key] = value[:300] + "…"
            out[key + "_chars"] = len(value)
        else:
            out[key] = value
    return out


def _limited(data, args, text, budget):
    info = dict(response_limited=True, response_chars=budget, original_chars=len(text))
    try:
        info.update(_persist(text))
    except OSError:
        # A cache write must not turn a completed engineering operation into a retry.
        info.update(result_file=None, response_error="RESULT_FILE_UNAVAILABLE",
                    hint_response="原始响应无法保存，分小页查询。操作结果见任务回执，勿重复写入。")
    base = dict(data, **info)
    # Inventory uses a shared offset for addresses and page references. Trimming
    # separately would skip rows in the longer stream on the next request.
    pages = {}
    for key in (None, "addresses", "navigation"):
        group = data if key is None else data.get(key)
        if isinstance(group, dict) and "next_offset" in group and isinstance(group.get("items"), list):
            pages[key] = group
            if key:
                base[key] = dict(group)
            (base[key] if key else base)["items"] = []
    length = max((len(group["items"]) for group in pages.values()), default=0)
    reserve = min(budget // 2, 1200) if length else 0
    if (not pages and len(text)>budget) or len(_json(base)) > budget - reserve:
        base = _summary(base)
        # A larger capability catalogue should not evict a small timing interval.
        if "timing_delta" in data and not pages:
            interval=dict(base,timing_delta=data["timing_delta"])
            if len(_json(interval))<=budget-100:
                base=interval
        if "timing_summary" in data and not pages:
            for key in ("timings", "check_timings"):
                if key in data and key not in base:
                    detail=dict(base, **{key:data[key]})
                    detail.pop(key+"_count",None)
                    if len(_json(detail))<=budget-100:
                        base=detail
        if "build_capabilities" in data and "build_capabilities" not in base:
            compact={s:{k:v for k,v in caps.items() if k!="engineering"}
                     for s,caps in data["build_capabilities"].items()}
            detail=dict(base,build_capabilities=compact,engineering_in_file=True)
            if len(_json(detail))<=budget-100:
                detail.pop("build_capabilities_count",None)
                base=detail
    if len(_json(base)) > budget - 100:
        # Unusually large metadata. Never pass a partial write plan as next_args.
        keys = ("ok state error_code retryable ready dry_run delivery_ready verification "
                "executable stage_exports_consistent isolation_suspension native_limit_counts geometry_summary comparison_summary execution_conditions native_limits_count offline_only native_build native_session_ready blocker_counts "
                "build_origin created_pages external_window_source template_checked source_unchanged consistent checks_clean receipt_sha256 "
                "service_ms timing_file timing_sha256 mismatch_count stage dispatched write_attempted field csv_failure startup_phase startup_wait startup_stats preview_ms timing_summary timing_delta "
                "call_id incident_id cache_source build_trace checks authorization_required check_evidence "
                "review_required review_count unexpected_fields actual_changes planned_changes "
                "native_passed plan_matched evidence_complete outline_unconfirmed cold_reopen errors warnings blockers_count verification_scope "
                "next_args_in_file total match_status next_offset task_id "
                "version profile tools message hint output project_id output_project_id project_file sha256 source_sha256 "
                "plan_status plan_matched replayed cache_source cache_age_seconds manifest manifest_sha256 "
                "complete address_check counts current_call_ms task_elapsed_seconds "
                "preview_plan preview_evidence").split()
        trimmed = dict(info)
        for key in keys:
            if key in base and len(_json({**trimmed, key: base[key]})) < budget - 200:
                trimmed[key] = base[key]
        if not pages:
            return dict(trimmed, file_only=True)
        base = trimmed
        for key, group in pages.items():
            if key:
                base[key] = dict(total=group["total"])
    if not length:
        if base.get("next_args_in_file") and "next_args" in data:
            # Keep a preflight or recovery plan inline whenever it fits on its own.
            inline = dict(base, next_args=data["next_args"])
            inline.pop("next_args_in_file")
            inline.pop("next_args_count", None)
            if len(_json(inline)) <= budget:
                return inline
        return base

    # Use the validated page boundaries. FastMCP can coerce an input such as
    # "2.0" to an integer, while the original argument object remains a string.
    first = next(group for group in pages.values() if group["items"])
    end = first["next_offset"] if first["next_offset"] is not None else first.get("total")
    offset = end - len(first["items"]) if end is not None else int(args.get("offset", 0))

    def take(count):
        result = base.copy()
        continuation = None
        for key, group in pages.items():
            target = result
            if key:
                target = result[key] = base[key].copy()
            target["items"] = group["items"][:count]
            more = offset + count if count < len(group["items"]) else group["next_offset"]
            target["next_offset"] = more
            continuation = continuation or more
        result["next_offset"] = continuation
        return result

    # A single object may exceed the budget. Do not emit a partial object or
    # return the same offset in an endless loop. The saved file has the page.
    if len(_json(take(1))) > budget:
        base.update(file_only=True, next_offset=data.get("next_offset"))
        return base
    lo, hi = 1, length
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if len(_json(take(mid))) <= budget:
            lo = mid
        else:
            hi = mid - 1
    return take(lo)


def bounded_result(result, profile, arguments):
    """Keep MCP text and structuredContent identical after FastMCP validation."""
    if not isinstance(result, tuple) or len(result) != 2 or not isinstance(result[1], dict):
        return result
    data = result[1]
    budget = response_chars(profile)
    text = _json(data)
    if len(text) > budget:
        data = _limited(data, arguments, text, budget)
        if data.get("response_error") and not data.get("result_file"):
            data.pop("file_only", None)
            if data.pop("next_args_in_file", False):
                data["next_args_missing"] = True
        text = _json(data)
    return [TextContent(type="text", text=text)], data
