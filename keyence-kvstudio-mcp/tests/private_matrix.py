"""Private window-station regression. Explicit paths only, no connection to existing sessions."""
import sys, os, time, json
from native import call,session
from pathlib import Path
p=session()
try:
    cases=[("KV_SAMPLE","build","failed"),("KV_GOOD","build","passed"),("KV_GOOD","all","not_run"),("KV_CAM","build","passed"),("KV_CAM","all","not_run")]
    if "validate" in sys.argv:cases=[(s,"validate",e) for s,m,e in cases if m=="build"]
    for sample,mode,expected in cases:
        path=os.environ[sample]
        fp=call(p,"project_info",path=path)["source"]["fingerprint"]
        job=call(p,"native_start",path=path,artifacts=mode,isolation="private",fingerprint=fp)["jobId"]
        while True:
            v=call(p,"native_result",jobId=job,limit=1)
            if v["state"]!="running":break
            time.sleep(.4)
        print(sample,mode,job,{k:v.get(k) for k in ("state","error","sourceUnchanged","nativeBuild","desktop","mapping","fileCount","nodeCount")},flush=True)
        assert v["state"]=="completed",v["error"]
        if v["state"]=="completed":
            assert v["sourceUnchanged"] and v["isolation"]=="private_station" and v["desktop"].startswith("KVA_")
            assert v["nativeBuild"]==expected
            if mode in ("build","validate"):
                d=call(p,"build_diagnostics",path=v["treeExportPath"],limit=5)
                assert d["nativeBuild"]==expected
                assert (d["errorCount"],d["warningCount"])=={"KV_SAMPLE":(27,0),"KV_GOOD":(0,3),"KV_CAM":(0,0)}[sample]
                print("diagnostics",d["errorCount"],d["warningCount"],flush=True)
            if mode in ("validate","all"):
                assert v["mapping"]=="matched"
                print(call(p,"program_analyze",jobId=job)["modules"],flush=True)
finally:
    p.stdin.close()
    p.wait()
