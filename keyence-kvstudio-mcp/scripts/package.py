"""Build a fresh self-contained Windows package. DOTNET_ROOT must point to .NET 10."""
import hashlib, os, subprocess, sys, tempfile, shutil, json, zipfile
from pathlib import Path
root=Path(__file__).resolve().parents[1]
out=root.parent/"outputs"
out.mkdir(exist_ok=True)
name="Keyence-KVStudio-MCP_1.0.0-preview_win-x64"
target=out/(name+".zip")
base=Path(tempfile.mkdtemp(prefix="kv-publish-"))
app=base/"app"
dotnet=Path(os.environ["DOTNET_ROOT"])/"dotnet.exe"
subprocess.run([dotnet,"publish",root/"src","-c","Release","-r","win-x64","--self-contained","true","-p:DebugType=None","-p:NuGetAudit=false","-o",app],check=True)
for item in ["README.md","VERIFICATION.md","ISSUES.md","PROGRESS.md","SUPPORT_MATRIX.md","PLAN.md","ROADMAP.md","CHANGELOG.md","使用说明.md"]:
    shutil.copy2(root/item,base)
shutil.copy2(root/"scripts/Install.cmd",base)
shutil.copy2(root/"scripts/guest_probe.py",base)
shutil.copy2(root/"scripts/generate.py",base)
(base/"tests").mkdir()
for item in ["batch_demo.st","demo_cylinder.st","demo_cylinder.xml","iec_timers.st","update_before.st","update_after.st"]:
    shutil.copy2(root/"tests"/item,base/"tests")
for item in ["LICENSE.txt","ThirdPartyNotices.txt"]:
    shutil.copy2(dotnet.parent/item,app/("dotnet-"+item))
manifest={f.relative_to(app).as_posix():hashlib.sha256(f.read_bytes()).hexdigest().upper() for f in sorted(app.rglob("*")) if f.is_file()}
(app/"files.json").write_text(json.dumps(manifest,indent=2))
subprocess.run([app/"KeyenceKv.exe","--verify-install"],check=True)
with zipfile.ZipFile(target.with_suffix(".partial"),"w",zipfile.ZIP_DEFLATED,compresslevel=4) as z:
    for f in base.rglob("*"):
        if f.is_file():z.write(f,f.relative_to(base))
target.with_suffix(".partial").replace(target)
print(target,hashlib.sha256(target.read_bytes()).hexdigest())
