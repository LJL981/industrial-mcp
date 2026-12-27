"""Save source checkpoints or extract a verified checkpoint to a NEW sibling directory."""
from pathlib import Path
import sys, hashlib, zipfile, re
root=Path(__file__).resolve().parent
def digest(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def checkpoint(version,restore=False):
    if not re.fullmatch(r"[0-9]+(?:[.][0-9]+){2}(?:-[a-z]+(?:[.][0-9]+)?)?",version): raise ValueError("invalid version")
    dest=root/"releases"
    dest.mkdir(exist_ok=True)
    z=dest/f"kv-{version}-source.zip"
    checksum=z.with_suffix(".sha256")
    if restore:
        if digest(z)!=checksum.read_text().strip():raise ValueError("checksum mismatch")
        out=root.parent/("kv-restored-"+version)
        out.mkdir(exist_ok=False)
        with zipfile.ZipFile(z) as a:
            for member in a.namelist():
                if not (out/member).resolve().is_relative_to(out): raise ValueError("invalid archive")
            a.extractall(out)
        print(out)
        return
    with zipfile.ZipFile(z,"x",compression=zipfile.ZIP_DEFLATED) as a:
        for folder in [root,root/"src",root/"tests",root/"scripts"]:
            for p in sorted(folder.glob("*")):
                if p.is_file() and (p.suffix in {".md",".mjs",".cs",".ps1",".csproj",".xsd",".py",".st",".xml",".cmd"} or p.name in {"LICENSE.upstream",".gitignore"}):
                    a.write(p,p.relative_to(root))
    with zipfile.ZipFile(z) as a:
        if a.testzip():raise IOError("CRC failed")
    checksum.write_text(digest(z))
    print(z,digest(z))
if __name__=="__main__":checkpoint(sys.argv[1],sys.argv[2:]==["restore"])
