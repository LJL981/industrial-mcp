"""Short, non-echoing diagnostics for rejected change lists before dispatch."""
import re

from pydantic import TypeAdapter, ValidationError

from gt_patch_native import SWITCH_FIELDS, TEXT_OPTIONS

_BOOL = TypeAdapter(bool)
_MEMBERS = frozenset(("id", "screen", "before", "after", "field", "group", "number", "old", "value"))
_TOOLS = frozenset(("gt_modify", "gt_gtx_patch", "gt_compare", "gt_design_verify"))


def _rejection(field, message, dry_run=None, *, code="INVALID_INPUT", **details):
    data = dict(ok=False, error_code=code, stage="input_validation", field=field,
                message=message, retryable=False, dispatched=False, write_attempted=False,
                hint="核对并修正输入后再预检，勿自动修改参数或重放相同请求。", **details)
    if dry_run is not None:
        data.update(dry_run=dry_run, ready=False, delivery_ready=False)
    return data


def inplace_rejection(changes, dry_run):
    """Keep the controller's existing validation authoritative for in-place operations."""
    from gt_inplace import validate
    try:
        validate(changes)
    except ValueError as exc:
        if str(exc) == "同一对象字段重复":
            seen = {}
            for i, change in enumerate(changes):
                key = (change.screen, change.id, change.field)
                if key in seen:
                    return _rejection(f"changes[{i}].field", str(exc), dry_run,
                                      conflicts_with=f"changes[{seen[key]}].field")
                seen[key] = i
        return _rejection("changes", str(exc), dry_run)
    return None


def patch_rejection(changes, *, in_place=False, allow_existing=False, allow_unrelated=False,
                    output="", dry_run=False, previews=False, managed_output=False, **_):
    """Apply the same Full patch guards at MCP entry and at the isolated worker."""
    from gt_palette import PaletteChange
    if not in_place and any(c.field in SWITCH_FIELDS or c.field in TEXT_OPTIONS for c in changes):
        return _rejection("in_place", "文字或开关状态属性需 in_place=true", dry_run)
    if allow_unrelated and not (in_place and allow_existing):
        return _rejection("allow_unrelated", "allow_unrelated 需 in_place 和 allow_existing", dry_run)
    if in_place and (rejected := inplace_rejection(changes, dry_run)):
        return rejected
    if any(isinstance(c, PaletteChange) for c in changes):
        if len(changes) != 1:
            return _rejection("changes", "图形库配色每次限一个对象，不可混批", dry_run)
        if previews:
            return _rejection("previews", "图形库配色自带专用核验，不接受合并截图参数", dry_run)
    if dry_run and output:
        return _rejection("output", "预检时须省略输出路径", dry_run)
    if not managed_output and not dry_run and not output:
        return _rejection("output", "正式修改须指定新输出目录", dry_run)
    return None


def _color_error(field, value, dry_run):
    # Diagnostic parsing only. Never clamp, rewrite, or resubmit a channel.
    if isinstance(value, str) and len(value) <= 64:
        triple = value.strip()
        match = re.fullmatch(r"RGB\s*\((.*)\)", triple, re.IGNORECASE)
        parts = (match[1] if match else triple).split(",")
        if len(parts) == 3 and all(re.fullmatch(r"-?[0-9]{1,6}", x.strip()) for x in parts):
            value = [int(x) for x in parts]
    if isinstance(value, list) and len(value) == 3:
        for i, channel in enumerate(value):
            if type(channel) is int and not 0 <= channel <= 255 and abs(channel) <= 999999:
                return _rejection(field, f"{'红绿蓝'[i]}色通道数值 {channel} 超出 0 至 255 范围",
                                  dry_run, code="INVALID_COLOR", channel="RGB"[i],
                                  actual=channel, minimum=0, maximum=255)
    return _rejection(field, "颜色须为六位 RGB、#RRGGBB、0xRRGGBB、RGB(r,g,b) 或三个 0 至 255 的整数",
                      dry_run, code="INVALID_COLOR")


def _change_error(index, item, errors, dry_run):
    prefix = f"changes[{index}]"
    if not isinstance(item, dict):
        return _rejection(prefix, "每项修改须为对象", dry_run)
    field = item.get("field")
    if "group" in item or "number" in item:
        branch = "SharedEdit"
    elif field == "OFF图形库配色":
        branch = "PaletteChange"
    elif "field" in item:
        branch = "PropertyChange"
    else:
        branch = "Placement"
    # Pydantic includes union branch names and sometimes wraps them in function-after[].
    # Never return raw error text, unknown key names, or the user-supplied input object.
    issue = next((e for e in errors if e["loc"][:2] == ("changes", index)
                  and len(e["loc"]) >= 3 and branch in str(e["loc"][2])), None)
    if not issue:
        return _rejection(prefix, "请核对修改类型及该类型要求的字段", dry_run)
    loc = issue["loc"]
    member = loc[3] if len(loc) > 3 and loc[3] in _MEMBERS else ""
    if issue["type"] == "extra_forbidden":
        return _rejection(prefix, "该修改类型包含未声明的参数", dry_run)
    path = f"{prefix}.{member}" if member else prefix
    if issue["type"] == "missing":
        return _rejection(path, "缺少必填字段", dry_run)
    if member == "after" and field in ("文本颜色", "图形颜色", *SWITCH_FIELDS):
        return _color_error(path, item.get("after"), dry_run)
    if branch == "PropertyChange" and isinstance(field, str) and field in TEXT_OPTIONS and not member:
        for name in ("before", "after"):
            if item.get(name) not in TEXT_OPTIONS[field]:
                return _rejection(f"{prefix}.{name}", f"不支持的{field}，请使用工具支持的选项", dry_run)
    message = {"screen": "画面编号应为受支持的 B 或 W 画面", "id": "对象 ID 须为合法整数",
               "field": "该修改类型不支持此字段"}.get(member, "请核对该项的值、类型及范围")
    return _rejection(path, message, dry_run)


def argument_rejection(tool, arguments, cause):
    """Only shorten known SDK input errors. Never re-run a tool or validate success twice."""
    if tool.name not in _TOOLS or not isinstance(cause, ValidationError):
        return None
    meta = tool.fn_metadata
    if cause.title != meta.arg_model.__name__:
        return None
    parsed = meta.pre_parse_json(arguments)
    # A ValidationError may originate from the function or its output. Confirm the
    # original request itself fails the very same FastMCP schema before claiming no dispatch.
    try:
        meta.arg_model.model_validate(parsed)
    except ValidationError as invalid:
        errors = invalid.errors(include_url=False, include_context=False, include_input=False)
    else:
        return None
    dry_run = None
    if "dry_run" in meta.arg_model.model_fields:
        try:
            dry_run = _BOOL.validate_python(parsed.get("dry_run", False))
        except ValidationError:
            return _rejection("dry_run", "dry_run 须为布尔值")
    loc = errors[0]["loc"]
    changes = parsed.get("changes")
    if (len(loc) >= 2 and loc[0] == "changes" and isinstance(loc[1], int)
            and isinstance(changes, list) and 0 <= loc[1] < len(changes)):
        return _change_error(loc[1], changes[loc[1]], errors, dry_run)
    field = loc[0] if loc and loc[0] in meta.arg_model.model_fields else "arguments"
    return _rejection(field, "请核对此参数的格式、数量及允许范围", dry_run)
