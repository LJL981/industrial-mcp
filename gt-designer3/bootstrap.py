"""Isolated offline installer for the Windows x64 test package. No client edits."""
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


def run(python, *args):
    env = os.environ.copy()
    for key in list(env):
        if key.upper().startswith(("PYTHON", "PIP_")):
            del env[key]
    env["PIP_CONFIG_FILE"] = os.devnull
    subprocess.run([str(python), "-B", "-X", "utf8", *args],
                   check=True, cwd=ROOT, env=env)


def main():
    if sys.implementation.name != "cpython" or sys.version_info[:2] != (3, 12) or sysconfig.get_platform() != "win-amd64":
        raise SystemExit("CPython 3.12 x64 on Windows is required.")
    checks = (ROOT / "SHA256SUMS").read_text("utf-8").splitlines()
    for line in checks:
        sha, path = line.split("  ", 1)
        item = (ROOT / path).resolve()
        if not item.is_relative_to(ROOT) or not item.is_file() or hashlib.sha256(item.read_bytes()).hexdigest() != sha:
            raise SystemExit("Invalid or missing package file: " + path)
    print("Package files verified:", len(checks), flush=True)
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
    run(PYTHON, str(ROOT / "configure_gt.py"), *sys.argv[1:])
    print("PASS. Register one generated entry in the target client. No existing client configuration changed.")


if __name__ == "__main__":
    main()
