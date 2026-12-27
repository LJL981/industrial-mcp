"""Build a Windows offline ZIP from the verified baseline wheel set and explicit source list."""
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
import sys

ROOT = Path(__file__).resolve().parent
BASE = "GT-Designer3-MCP_0.6.5-rc1_Windows-x64"
VERSION = "0.9.0"
TARGET = f"GT-Designer3-MCP_{VERSION}_Windows-x64"
BASE_SHA = "215c01a5156a3115315361f7e0f0c59b424185074e5d09e6a5f4044e7d4ac9a9"
EXTRA = """gt_compact.py gt_context.py gt_profiles.py configure_gt.py Configure.ps1
test_profiles.py build_kit.py V0.7-PLAN.md V0.8-PLAN.md gt_diagnostics.py
test_stability.py Upgrade.ps1 Uninstall.ps1 BLIND-TEST.md gt_analysis.py test_analysis.py V0.8.1-PLAN.md gt_display.py gt_palette.py test_v083.py V0.8.3-PLAN.md test_v084.py V0.8.4-PLAN.md test_v090.py V0.9.0-PLAN.md MANUAL-0.9.0.md""".split()


def build(base, out):
    if sha256(base.read_bytes()).hexdigest() != BASE_SHA:
        raise ValueError("Wrong baseline ZIP")
    files = {}
    with ZipFile(base) as z:
        for entry in z.namelist():
            name = entry.removeprefix(BASE + "/")
            if name in ("SHA256SUMS","START_HERE.md"):
                continue
            if name.startswith("wheelhouse/") or name == "offline-requirements.txt":
                files[name] = z.read(entry)
            else:
                files[name] = (ROOT/name).read_bytes()
        if files["requirements.txt"] != z.read(BASE+"/requirements.txt"):
            raise ValueError("Dependency list changed. Rebuild the offline wheel set.")
    for name in EXTRA:
        files[name] = (ROOT/name).read_bytes()
    files["SHA256SUMS"] = "".join(f"{sha256(data).hexdigest()}  {name}\n"
                                  for name,data in sorted(files.items())).encode()
    out.mkdir(parents=True,exist_ok=True)
    archive = out / (TARGET+".zip")
    with ZipFile(archive,"x",compression=ZIP_DEFLATED) as package:
        for name,data in sorted(files.items()):
            package.writestr(TARGET+"/"+name,data)
    with ZipFile(archive) as check:
        if check.testzip() is not None:
            raise ValueError("ZIP verification failed")
    print(archive, len(files), sha256(archive.read_bytes()).hexdigest())


if __name__=="__main__":
    build(Path(sys.argv[1]) if len(sys.argv)>1 else ROOT/"outputs"/(BASE+".zip"),
          Path(sys.argv[2]) if len(sys.argv)>2 else ROOT/"outputs")

