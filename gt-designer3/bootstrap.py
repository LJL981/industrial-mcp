"""Isolated offline installer for the Windows x64 test package. No client edits."""
import argparse
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import sysconfig

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"
PYTHON = VENV / "Scripts/python.exe"
MARKER = VENV / "gt-kit-owner.txt"


def execution_policy():
    """Advisory, using the inbox shell only. Never modify the user's policy."""
    shell = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    try:
        # A PowerShell 7 parent can inject incompatible Security modules into
        # Windows PowerShell 5.1. Let the child resolve its own built-in modules.
        env={k:v for k,v in os.environ.items() if k.casefold()!="psmodulepath"}
        result = subprocess.run([str(shell), "-NoLogo", "-NonInteractive", "-NoProfile",
                                 "-Command", "Get-ExecutionPolicy"], capture_output=True,
                                timeout=5, creationflags=subprocess.CREATE_NO_WINDOW,env=env)
    except (OSError, subprocess.TimeoutExpired):
        return "Unknown"
    value = result.stdout.decode("ascii", "ignore").strip()
    if result.returncode or value not in {"Restricted", "AllSigned", "RemoteSigned", "Unrestricted",
                                         "Bypass", "Undefined", "Default"}:
        return "Unknown"
    return value


def run(python, *args):
    env = os.environ.copy()
    for key in list(env):
        if key.upper().startswith(("PYTHON", "PIP_")):
            del env[key]
    env["PIP_CONFIG_FILE"] = os.devnull
    subprocess.run([str(python), "-B", "-X", "utf8", *args],
                   check=True, cwd=ROOT, env=env)


def install_args():
    parser = argparse.ArgumentParser(description="Offline setup. Existing MCP clients are never modified.")
    parser.add_argument("--client", default="default", help="client key, e.g. workbuddy")
    parser.add_argument("--profile", type=str.lower, choices=("auto", "lite", "standard", "full"))
    parser.add_argument("--from", dest="previous", type=Path, help="previous installation directory")
    parser.add_argument("--inspect-config", type=Path, help="optional read-only JSON or TOML client check")
    options = parser.parse_args()
    args = ["--verify", "--client="+options.client]
    if options.profile:
        args.append("--profile="+options.profile)
    if options.previous:
        old = options.previous.resolve()
        if not (old / "server.py").is_file():
            parser.error("Missing previous GT installation.")
        if old.is_relative_to(ROOT) or ROOT.is_relative_to(old) or (ROOT/"profiles").exists():
            parser.error("Extract the ZIP into a fresh folder separate from the previous installation.")
        args.append("--from="+str(old))
    if options.inspect_config:
        args.append("--inspect-config="+str(options.inspect_config.resolve()))
    return args


def main():
    args = install_args()
    if sys.implementation.name != "cpython" or sys.version_info[:2] != (3, 12) or sysconfig.get_platform() != "win-amd64":
        raise SystemExit("CPython 3.12 x64 on Windows is required.")
    if not (ROOT / "SHA256SUMS").is_file():
        raise SystemExit("Missing SHA256SUMS. Extract the full offline ZIP before running the installer.")
    checks = (ROOT / "SHA256SUMS").read_text("utf-8").splitlines()
    for line in checks:
        sha, path = line.split("  ", 1)
        item = (ROOT / path).resolve()
        if not item.is_relative_to(ROOT) or not item.is_file() or hashlib.sha256(item.read_bytes()).hexdigest() != sha:
            raise SystemExit("Invalid or missing package file: " + path)
    print("Package files verified:", len(checks), flush=True)
    print(f"Windows PowerShell policy: {execution_policy()}. Install.cmd and bootstrap.py work without .ps1 scripts.",
          flush=True)
    if VENV.exists():
        if (not MARKER.is_file() or MARKER.read_text("utf-8") != str(ROOT)
                or VENV.is_symlink() or VENV.is_junction()):
            raise SystemExit("Unmanaged or relocated .venv. Extract the original ZIP into a new folder.")
    else:
        VENV.mkdir()
        MARKER.write_text(str(ROOT), encoding="utf-8")
    if not PYTHON.is_file():
        run(sys.executable, "-I", "-m", "venv", str(VENV))
    run(PYTHON, "-I", "-m", "pip", "--isolated", "--disable-pip-version-check", "--no-input",
        "install", "--quiet", "--no-cache-dir", "--no-index", "--only-binary=:all:",
        "--require-hashes", "--find-links", str(ROOT / "wheelhouse"),
        "-r", str(ROOT / "offline-requirements.txt"))
    run(PYTHON, "-I", "-m", "pip", "--isolated", "--disable-pip-version-check", "check")
    run(PYTHON, str(ROOT / "selftest.py"))
    run(PYTHON, str(ROOT / "configure_gt.py"), *args)
    print("PASS. Local checks completed. Existing client settings were not changed.")


if __name__ == "__main__":
    main()
