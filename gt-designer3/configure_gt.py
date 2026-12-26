"""Generate independent client snippets. Never modify live client settings."""
import argparse
import json
import os
from pathlib import Path

from gt_profiles import ROOT, MODES, client_key, resolve


def detected_clients():
    # Only probe known directories. Never read tokens, settings or model credentials.
    roaming = Path(os.environ.get("APPDATA", Path.home() / "AppData/Roaming"))
    known = {"codex": Path.home()/".codex", "claude": Path.home()/".claude",
             "cherry": roaming/"CherryStudio", "trae": roaming/"Trae",
             "qoder": roaming/"Qoder", "openclaw": Path.home()/".openclaw"}
    return [name for name, path in known.items() if path.is_dir()]


def configure(client, mode, root=ROOT):
    name = client_key(client)
    folder = root / "profiles"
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
        pending.write_text(json.dumps({"profile":mode or "auto"}), "utf8")
        pending.replace(path)
    print(f"{name} -> {resolve(None,name,root)}   {folder / base}.mcp.json / .toml")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--client", default="default", type=client_key)
    parser.add_argument("--profile", type=str.lower, choices=MODES)
    options = parser.parse_args()
    configure(options.client, options.profile)
    if options.client == "default":
        found = detected_clients()
        print("Detected client directories:", ", ".join(found) or "none")
        for name in found:
            if not (ROOT / "profiles" / ("client-" + name + ".json")).exists():
                configure(name, options.profile)

