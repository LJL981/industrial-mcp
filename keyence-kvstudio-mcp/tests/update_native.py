"""Opt-in KV-X520 integration check. Run only against the prepared non-production fixture."""
import json, os, sys, time
from pathlib import Path
from tempfile import TemporaryDirectory
from native import session, call

def run():
    if os.environ.get("KV_UPDATE_FIXTURE") != "1":
        raise SystemExit("Set KV_UPDATE_FIXTURE=1 and KV_SAMPLE to the prepared KV-X520 fixture.")
    source = Path(os.environ["KV_SAMPLE"]).resolve(strict=True)
    p=session()
    try:
        with TemporaryDirectory(prefix="kv-update-") as directory:
            case=sys.argv[1]
            old=(Path(__file__).parent/"update_before.st").read_text(encoding="utf8")
            new=(Path(__file__).parent/"update_after.st").read_text(encoding="utf8")
            if case=="globals":
                old="VAR_GLOBAL\nJerk : LREAL;\nEND_VAR"
                new=old.replace("LREAL","UINT")
            elif case=="wrong":
                old=old.replace("Ready := TRUE;","Ready := FALSE;")
            elif case!="modules":
                raise SystemExit("modules, globals or wrong")
            before,after=[Path(directory)/x for x in ("before.st","after.st")]
            before.write_text(old,encoding="utf8")
            after.write_text(new,encoding="utf8")
            args=dict(path=str(source),baselinePath=str(before),inputPath=str(after))
            preview=call(p,"change_preview",**args)
            assert preview["mode"]=="compare_replace" and not preview["baselineVerified"]
            job=call(p,"change_start",isolation="standard",**args,planFingerprint=preview["planFingerprint"])["jobId"]
            print(job,flush=True)
            phase=None
            for _ in range(540):
                v=call(p,"native_result",jobId=job,limit=1)
                if phase!=v["phase"]:
                    phase=v["phase"]
                    print(v["elapsedMs"],phase,flush=True)
                if v["state"]!="running": break
                time.sleep(.5)
            assert v["sourceUnchanged"],v.get("error")
            if case=="wrong":
                assert v["state"]=="failed" and "正文不匹配" in v["error"],v["error"]
                assert not v["projectCopy"] and v["nativeBuild"]=="not_run"
                print(v["failureEvidencePath"])
            else:
                assert v["state"]=="completed" and v["nativeBuild"]=="passed",v["error"]
                assert Path(v["projectCopy"]).is_file()
                doc=json.loads(Path(v["treeExportPath"]).read_text(encoding="utf8"))
                assert doc["importBuild"]["nativeBuild"]=="passed"
                c=v["change"]
                assert c["baselineVerified"] and c["treeUnchanged"] and c["coldReopen"]
                assert c["diff"]==preview["diff"]
                print(c)
    finally:
        p.stdin.close()
        p.wait()
if __name__=="__main__":run()
