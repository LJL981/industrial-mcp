"""Portable evidence copies from verified, completed task receipts."""
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
from gt_context import Problem, digest
from gt_manifest import _destination, _json, csv_encoding


def artifact(folder, name):
    path=Path(name)
    if (not path.is_relative_to(folder) or ".." in path.parts or
            any(":" in p for p in path.relative_to(folder).parts) or
            path.is_symlink() or not path.is_file() or
            any(p.is_junction() or p.is_symlink() for p in path.parents if p.is_relative_to(folder))):
        raise Problem("OUTPUT_CHANGED","任务证据路径不可信或文件缺失")
    return path


def export_task(store,tid,task,output):
    if task.get("state")!="done" or task.get("task_id")!=tid or not task.get("artifacts"):
        raise Problem("TASK_NOT_READY","仅能导出已完成且有证据的任务")
    folder=store.root/tid
    dest=_destination(output)
    files={}
    with TemporaryDirectory(dir=dest.parent,prefix=".GTevidence-") as temp:
        stage=Path(temp)/"data"
        stage.mkdir()
        for name,sha in task["artifacts"].items():
            source=artifact(folder,name)
            relative=source.relative_to(folder)
            if relative.parts[0] not in ("result","detail.json","copy.GTX","copy.GTY"):
                raise Problem("OUTPUT_CHANGED","非发布证据")
            target=stage/relative
            target.parent.mkdir(parents=True,exist_ok=True)
            copyfile(source,target)
            if digest(target)!=sha:
                raise Problem("OUTPUT_CHANGED","导出期间证据变化")
            entry=dict(sha256=sha,bytes=target.stat().st_size)
            if target.suffix.lower()==".csv":
                entry["encoding"]=csv_encoding(target)
            files[relative.as_posix()]=entry
        receipt={k:v for k,v in task.items() if k not in ("artifacts","attempt")}
        files["receipt.json"]=dict(sha256=_json(stage/"receipt.json",receipt))
        sha=_json(stage/"bundle.json",dict(schema="gt-evidence-v1",task_id=tid,
                  source_sha256=task.get("source_sha256"),files=files))
        if dest.exists() or any(digest(stage/k)!=v["sha256"] for k,v in files.items()):
            raise Problem("OUTPUT_CHANGED","导出目标或证据已变化")
        stage.rename(dest)
    return dict(bundle=str(dest/"bundle.json"),bundle_sha256=sha,bundle_files=len(files))
