"""Generate independent client snippets. Never modify live client settings."""
import argparse
import json
import os
from pathlib import Path
import re
import tomllib

from gt_profiles import ROOT, MODES, client_key, resolve


def detected_clients():
    # Only probe known directories. Never read tokens, settings or model credentials.
    roaming = Path(os.environ.get("APPDATA", Path.home() / "AppData/Roaming"))
    known = {"codex": Path.home()/".codex", "claude": Path.home()/".claude",
             "workbuddy": Path.home()/".workbuddy",
             "cherry": roaming/"CherryStudio", "trae": roaming/"Trae",
             "qoder": roaming/"Qoder", "openclaw": Path.home()/".openclaw"}
    return [name for name, path in known.items() if path.is_dir()]


def directory_version(path):
    """A hint only. Do not execute the inspected service or load its modules."""
    found = re.search(r"GT-Designer3-MCP_(\d+\.\d+\.\d+(?:-rc\d+)?)_Windows-x64", str(path), re.I)
    return found[1] if found else "unknown"


def inspect_config(file, root=ROOT):
    """Only inspect a user-selected file. Do not emit its contents or environment values."""
    if file.suffix.lower() not in {".toml", ".json"} or file.stat().st_size > 4 * 1024 * 1024:
        raise ValueError("请提供不超过 4 MiB 的客户端 JSON 或 TOML 配置文件")
    try:
        text = file.read_text("utf-8-sig")
        data = (tomllib.loads if file.suffix.lower()==".toml" else json.loads)(text)
    except (ValueError, RecursionError):
        raise ValueError("无法读取客户端配置，请检查 UTF-8 编码及 JSON/TOML 格式") from None
    servers = data.get("mcpServers", data.get("mcp_servers")) if isinstance(data, dict) else None
    if not isinstance(servers, dict):
        raise ValueError("配置中未找到 mcpServers 或 mcp_servers")
    found = []
    for name, service in servers.items():
        if not isinstance(service, dict):
            continue
        args = service.get("args")
        script = next((value for value in args if isinstance(value,str)
                       and Path(value).name.lower()=="server.py"), "") if isinstance(args,list) else ""
        hint = directory_version(script)
        named = re.fullmatch(r"gt[_-]?designer3([_-][a-z0-9_-]{1,48})?", name, re.I)
        current = Path(script) == root / "server.py"
        if named or current or hint != "unknown":
            found.append(dict(name=name if named else "other_gt_entry", folder_version_hint=hint,
                              script="current" if current else "different" if script else "unknown"))
    return dict(entries=found, duplicate_candidates=len(found)>1)


def upgrade_modes(previous, root=ROOT):
    """Copy only the selected modes. Never trust commands or arguments in old snippets."""
    old = previous.resolve(strict=True)
    if (old == root or old.is_relative_to(root) or root.is_relative_to(old)
            or (root / "profiles").exists()):
        raise ValueError("请将新版解压到与旧安装目录分开的全新目录")
    if not (old / "server.py").is_file():
        raise ValueError("旧安装目录中找不到 server.py")
    modes = {}
    for file in sorted((old / "profiles").glob("client-*.json")):
        match = re.fullmatch(r"client-([a-zA-Z0-9_-]{1,48})\.json", file.name)
        if not match:
            continue
        name = client_key(match[1])
        try:
            mode = json.loads(file.read_text("utf-8-sig"))["profile"]
        except (KeyError, TypeError, ValueError):
            raise ValueError(f"旧版模式配置无效 {name}") from None
        if not isinstance(mode, str) or mode.lower() not in MODES:
            raise ValueError(f"旧版模式配置无效 {name}")
        modes[name] = mode.lower()
    return modes or {"default":"full"}


def configure(client, mode, root=ROOT):
    name = client_key(client)
    folder = root / "profiles"
    if folder.is_symlink() or folder.is_junction():
        raise ValueError("profiles 不可指向其他目录")
    folder.mkdir(exist_ok=True)
    base = "client-" + name
    args = ["-B", "-X", "utf8", str(root/"server.py"), "--client", name]
    command = str(root/".venv"/"Scripts"/"python.exe")
    server = {"command":command, "args":args}
    body = json.dumps({"mcpServers":{"gt_designer3":server}}, ensure_ascii=False, indent=2)
    toml = ("[mcp_servers.gt_designer3]\ncommand = " + json.dumps(command, ensure_ascii=False)
            + "\nargs = " + json.dumps(args, ensure_ascii=False) + "\n")
    for ext, content in [(".mcp.json", body), (".toml", toml)]:
        target = folder / (base+ext)
        if target.exists() and target.read_text("utf8") != content:
            raise ValueError(f"保留已编辑的文件，请另选 Client 标识 {target}")
        if not target.exists():
            target.write_text(content, "utf8")
    path = folder / (base+".json")
    if mode is not None or not path.exists():
        if (mode or "auto") not in MODES:
            raise ValueError("未知模式")
        pending = path.with_suffix(".tmp")
        with pending.open("x", encoding="utf8") as f:
            json.dump({"profile":mode or "auto"}, f)
        pending.replace(path)
    print(f"{name} -> {resolve(None,name,root)}   {folder / base}.mcp.json / .toml")
    return server


async def verify_entry(entry, name):
    """Probe this package's generated command only, never a previous client command."""
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from gt_background import VERSION
    cfg = StdioServerParameters(**entry, env={"GT_MCP_CAPABILITY":os.getenv("GT_MCP_CAPABILITY", "")})
    async with stdio_client(cfg) as (r, w), ClientSession(r,w) as session:
        await session.initialize()
        tools = await session.list_tools()
        result = await session.call_tool("gt_status", {})
        if result.isError:
            raise RuntimeError("gt_status 调用失败")
        status = result.structuredContent or json.loads(result.content[0].text)
        if (status.get("version") != VERSION or status.get("profile") != resolve(None, name)
                or status.get("tools") != len(tools.tools)):
            raise RuntimeError("本地配置握手未通过，请检查版本、模式与工具数量")
        print(f"Local stdio [{name}] gt_status.version={VERSION} profile={status['profile']} tools={status['tools']}")
        if not status.get("ok"):
            print("Warning: local handshake passed, but native editor status is unavailable.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--client", default="default", type=client_key)
    parser.add_argument("--profile", type=str.lower, choices=MODES)
    parser.add_argument("--from", dest="previous", type=Path, help="旧安装目录，仅迁移模式")
    parser.add_argument("--inspect-config", type=Path, help="可选，只读检查指定的客户端 JSON/TOML")
    parser.add_argument("--verify", action="store_true", help="使用生成的配置进行本地 stdio 握手")
    options = parser.parse_args()
    if options.inspect_config:
        report = inspect_config(options.inspect_config)
        print("GT config review:", json.dumps(report))
        if report["duplicate_candidates"]:
            print("检测到多个 GT 服务，请人工核对是否仍需旧条目。未停用任何服务。")
    modes = {}
    if options.previous:
        modes = upgrade_modes(options.previous)
        print("Previous folder version hint:", directory_version(options.previous.resolve()))
    if options.profile or options.client not in modes:
        modes[options.client] = options.profile
    if options.client == "default":
        found = detected_clients()
        print("Detected client directories:", ", ".join(found) or "none")
        for name in found:
            if not (ROOT / "profiles" / ("client-" + name + ".json")).exists():
                modes.setdefault(name, options.profile)
    entries = {name:configure(name, mode) for name,mode in modes.items()}
    if options.verify:
        import asyncio
        asyncio.run(asyncio.wait_for(verify_entry(entries[options.client], options.client), timeout=45))
    print("切换前请在本机备份客户端配置，仅替换 gt_designer3 条目，保留其他服务和旧安装。")
    print("请重连服务、刷新工具清单并新建对话，在客户端调用 gt_status 核对 version、profile、tools。")
    print("本地握手无法确认客户端缓存已刷新。回退时仅从备份恢复原条目并重连。")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as exc:
        raise SystemExit(str(exc)) from None

