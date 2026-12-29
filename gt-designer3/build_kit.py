"""Build a Windows offline ZIP from the verified baseline wheel set and explicit source list."""
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
import sys

ROOT = Path(__file__).resolve().parent
BASE = "GT-Designer3-MCP_0.6.5-rc1_Windows-x64"
VERSION = "0.10.28"
TARGET = f"GT-Designer3-MCP_{VERSION}_Windows-x64"
BASE_SHA = "215c01a5156a3115315361f7e0f0c59b424185074e5d09e6a5f4044e7d4ac9a9"
EXTRA = """samples/Sample3000Visible.GTY configure_gt.py Configure.ps1 Install.cmd Upgrade.ps1 Uninstall.ps1 build_kit.py
test_profiles.py test_stability.py test_analysis.py test_v083.py test_v084.py
BLIND-TEST.md V0.9.81-0.9.99-ROADMAP.md V0.7-PLAN.md V0.8-PLAN.md V0.8.1-PLAN.md V0.8.3-PLAN.md V0.8.4-PLAN.md
V0.9.0-PLAN.md MANUAL-0.9.0.md HMI-SKILL-HANDSHAKE.md""".split()
for version in ("0.9.1", "0.9.2", "0.9.3", "0.9.4", "0.9.5", "0.9.12", "0.9.20", "0.9.27", "0.9.30", "0.9.40", "0.9.45", "0.9.50", "0.9.60", "0.9.70", "0.9.80", "0.9.87", "0.9.90", "0.9.95", "0.9.96", "0.9.97", "0.9.98", "0.9.99", "0.10.0", "0.10.3", "0.10.9", "0.10.12", "0.10.13", "0.10.14", "0.10.15", "0.10.16", "0.10.17", "0.10.18", "0.10.19", "0.10.20", "0.10.21", "0.10.22", "0.10.23", "0.10.24", "0.10.25", "0.10.26", "0.10.27", VERSION):
    EXTRA.extend([f"MANUAL-{version}.md", f"V{version}-PLAN.md"])

MODULES = {"gt_"+name+".py" for name in """analysis background batch checks clearance compact context
diagnostics display environment fast gty identity inplace manifest page_editor palette patch_native patch
preflight prepared profiles project_data recent response text_metrics validation verification""".split()}
MODULES.update(f"test_v09{i}.py" for i in (*range(6),*range(12,31)))
MODULES.update({"gt_plan_review.py","gt_dynamic.py","gt_property_pass.py",*(f"test_v010{i}.py" for i in range(4,29))})
MODULES.update({"gt_build_review.py","gt_browser_rows.py","gt_copy_review.py","gt_script_review.py","gt_input_review.py","gt_reference_controls.py","test_v0102.py","test_v0103.py"})
MODULES.update({"gt_recheck.py","test_v0999.py","gt_page_creation.py","test_v0100.py","gt_build_trace.py","test_v0101.py"})
MODULES.update({"gt_numeric_input.py","gt_overlay.py","gt_switching.py","gt_formats.py","test_v0998.py"})
MODULES.update({"gt_contracts.py","test_v0995.py","gt_fresh.py","test_v0996.py","gt_blank.py","test_v0997.py"})
MODULES.update({"test_v0929_csv.py","test_v0940.py","gt_bundle.py","gt_visual.py","test_v0945.py","gt_layers.py","test_v0950.py","gt_builder.py","test_v0960.py","gt_maintenance.py","gt_groups.py","test_v0970.py","gt_migration.py","test_v0980.py","gt_acceptance.py","gt_native87.py","test_v0987.py","gt_build_jobs.py","test_v0990.py"})


def modules(root):
    """Root-level GT modules and version tests only. Never recurse into user data."""
    for item in sorted(root.iterdir()):
        if item.name in MODULES:
            if item.is_symlink() or not item.is_file():
                raise ValueError(f"Unexpected package module: {item.name}")
            yield item.name


def build(base, out, *, offline_review=False):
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
    included = set(modules(ROOT))
    missing = MODULES - included
    if missing:
        raise ValueError(f"Missing package sources: {sorted(missing)}")
    for name in [*EXTRA, *sorted(included)]:
        files[name] = (ROOT/name).read_bytes()
    if offline_review:
        files["OFFLINE_ONLY"] = f"Review package: native editor execution disabled. See MANUAL-{VERSION}.md.\n".encode()
    files["SHA256SUMS"] = "".join(f"{sha256(data).hexdigest()}  {name}\n"
                                  for name,data in sorted(files.items())).encode()
    out.mkdir(parents=True,exist_ok=True)
    archive = out / (TARGET+("_offline-review" if offline_review else "")+".zip")
    with ZipFile(archive,"x",compression=ZIP_DEFLATED) as package:
        for name,data in sorted(files.items()):
            package.writestr(TARGET+"/"+name,data)
    with ZipFile(archive) as check:
        if check.testzip() is not None:
            raise ValueError("ZIP verification failed")
    print(archive, len(files), sha256(archive.read_bytes()).hexdigest())


if __name__=="__main__":
    import argparse
    args=argparse.ArgumentParser()
    args.add_argument("base",nargs="?",type=Path,default=ROOT/"outputs"/(BASE+".zip"))
    args.add_argument("output",nargs="?",type=Path,default=ROOT/"outputs")
    args.add_argument("--offline-review",action="store_true",help="Disable native editor tasks in the generated package")
    options=args.parse_args()
    build(options.base, options.output, offline_review=options.offline_review)

