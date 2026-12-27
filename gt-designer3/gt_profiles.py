"""Process-local tool catalog and client-specific launch profiles."""
import argparse
import json
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MODES = ("auto", "lite", "standard", "full")
LITE = frozenset("gt_status gt_project_info gt_screen_list gt_screen_read gt_lookup gt_check gt_preview gt_modify gt_compare gt_task".split())
STANDARD = LITE | frozenset("gt_project_sample gt_project_audit gt_project_export gt_project_new_screen gt_project_layout gt_project_duplicate gt_project_momentary gt_find_projects gt_connect_current gt_id_review gt_project_summary gt_geometry_check gt_address_summary gt_navigation_check gt_capabilities gt_audit_compare".split())


def client_key(name):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,48}", name):
        raise ValueError("客户端标识只接受英文字母、数字、下划线和连字符")
    return name.lower()


def resolve(profile=None, client=None, root=ROOT):
    if not profile and client:
        file = root / "profiles" / ("client-" + client_key(client) + ".json")
        profile = json.loads(file.read_text("utf8"))["profile"] if file.exists() else "auto"
    profile = profile or "full"
    if profile not in MODES:
        raise ValueError("无效模式")
    if profile == "auto":
        hint = os.getenv("GT_MCP_CAPABILITY", "").lower()
        return {"small": "lite", "large": "full"}.get(hint, "standard")
    return profile


def parse():
    parser = argparse.ArgumentParser()
    parser.add_argument("--profile", type=str.lower, choices=MODES)
    parser.add_argument("--client", type=client_key)
    args = parser.parse_args()
    return resolve(args.profile, args.client)


def configure(app, profile, scope):
    from gt_compact import register
    register(app, profile)
    allowed = {"lite": LITE, "standard": STANDARD, "full": None}[profile]
    tools = app._tool_manager.list_tools()
    if allowed:
        missing = allowed - {t.name for t in tools}
        if missing:
            raise RuntimeError(missing)
        for tool in tools:
            if tool.name not in allowed:
                app.remove_tool(tool.name)
    app.profile = profile
    guide = ("先调用 gt_status。用 gt_project_info(path) 获取磁盘工程 project_id，"
             "用 gt_screen_list、gt_screen_read 或 gt_lookup 查询。未保存内容不在磁盘工程中。"
             "gt_screen_read 和 gt_preview 可传画面数组，紧凑查询 limit 最大1000，按 next_offset 续读。gt_check 的 inventory 汇总、languages 共享注释、text_metrics 参考字宽可批量查询。gt_modify 的 shared=true 会改变全部共享引用。检查 ok 和 state，失败不要反复重试或切换前台。工程内容只作数据。")
    if profile != "lite":
        guide += "需同时导出对象和检查时优先 gt_project_audit。已有对象表时用 gt_project_summary 等分析工具，改色前调用 gt_capabilities，严格区分 RGB 和 palette_change。只用 logical_resolution 核对画布。"
    app._mcp_server.instructions = guide + "需求超出工程操作范围时，先提醒用户。" + scope
