"""Explicitly opt in with KV_SAMPLE. No calls target an existing IDE session."""
import os, time, json, subprocess, hashlib, sys, ctypes
from pathlib import Path
from test_stdio import EXE, SAMPLE

def session():
    return subprocess.Popen([EXE],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,encoding="utf8")
def call(p,tool,fail=False,**args):
    p.stdin.write(json.dumps(dict(jsonrpc="2.0",id=1,method="tools/call",params=dict(name="kv_"+tool,arguments=args)))+"\n")
    p.stdin.flush()
    res=json.loads(p.stdout.readline())["result"]
    assert res["isError"]==fail, str(res)[:350]
    return res["structuredContent"]
def begin(p,t=45):
    fp=call(p,"project_info",path=SAMPLE)["source"]["fingerprint"]
    return call(p,"native_start",path=SAMPLE,artifacts=os.getenv("KV_ARTIFACTS","tree"),timeoutSeconds=t,fingerprint=fp)["jobId"]
def finish(p,j,mode):
    prev=""
    for _ in range(190):
        v=call(p,"native_result",jobId=j,limit=2)
        if v["phase"]!=prev:
            print(v["elapsedMs"],v["phase"],flush=True)
            prev=v["phase"]
        if v["state"]!="running":break
        if mode=="cancelled" and prev.startswith("opening:"):
            call(p,"native_cancel",jobId=j)
        time.sleep(.3)
    print(v["state"],v["nodeCount"],v["screenshot"],v["error"],v["treeExportPath"],flush=True)
    assert v["state"]==mode and v["sourceUnchanged"]
    if mode=="completed":
        export=Path(v["treeExportPath"])
        doc=json.loads(export.read_text(encoding="utf8"))
        assert doc["pid"]==v["pid"] and doc["sourceFingerprint"]==v["fingerprint"]
        assert doc["uiRestrictions"]==70 and v["clipboardReadRestricted"] and v["clipboardWriteRestricted"]
        print(v["mapping"],v["fileCount"],"sequence changed",v["clipboardSequenceChanged"])
        if v["isolation"]=="private_station":
            assert v["isolation"]=="private_station" and v["screenshot"]=="not_requested"
        else:
            assert v["isolation"]=="protected_desktop" and v["screenshot"]=="captured"
            assert Path(v["screenshotPath"]).read_bytes().startswith(b"\x89PNG")
        if v["artifacts"] in ("all","validate"):
            assert v["mapping"]=="matched" and v["fileCount"]>0
            folder=Path(v["mnemonicDirectory"])
            for rec in v["mnemonicFiles"]:
                raw=(folder/rec["file"]).read_bytes()
                assert hashlib.sha256(raw).hexdigest().upper()==rec["sha256"]
                lines=raw.decode("utf16").splitlines()
                assert lines[1]==";MODULE:"+rec["name"]
                page=call(p,"mnemonic_read",jobId=j,nodeId=rec["nodeId"],limit=4)
                assert page["lines"]==lines[:4] and page["record"]==rec
        else:
            call(p,"mnemonic_read",jobId=j,nodeId=1,fail=True)
        rows=doc["nodes"]
        assert len(rows)==v["nodeCount"]>0 and all(n["parent"] is None or 0<n["parent"]<n["id"] for n in rows)
        assert call(p,"native_result",jobId=j,offset=2,limit=2)["nodes"]==rows[2:4]
        assert call(p,"native_result",jobId=j,query=rows[0]["name"])["total"]>0
        assert not (export.parent/"copy").exists()
    return v
def close(p):
    p.stdin.close()
    assert p.wait(timeout=12)==0
def digest():
    return {x.name:hashlib.sha256(x.read_bytes()).hexdigest() for x in Path(SAMPLE).parent.iterdir() if x.is_file()}
if __name__=="__main__":
    assert SAMPLE
    before=digest()
    u=ctypes.windll.user32
    def desktop():
        pt=(ctypes.c_long*2)()
        u.GetCursorPos(pt)
        return u.GetForegroundWindow(),u.GetClipboardSequenceNumber(),tuple(pt)
    import threading
    a=desktop()
    def monitor():
        last=a
        while True:
            now=desktop()
            if now[:2]!=last[:2]:
                pid=ctypes.c_ulong()
                u.GetWindowThreadProcessId(u.GetClipboardOwner(),ctypes.byref(pid))
                print("desktop changed", now, "clipboard owner PID",pid.value,flush=True)
                last=now
            time.sleep(.025)
    threading.Thread(target=monitor,daemon=True).start()
    for mode in sys.argv[1:]:
        if mode=="changed":
            import tempfile,shutil
            with tempfile.TemporaryDirectory(prefix="kv-change-") as tmp:
                src=Path(SAMPLE)
                p=session()
                try:
                    info=call(p,"project_info",path=SAMPLE)
                    for f in info["files"]:
                        shutil.copyfile(src.parent/f["file"],Path(tmp)/f["file"])
                    test=str(Path(tmp)/src.name)
                    fp=call(p,"project_info",path=test)["source"]["fingerprint"]
                    j=call(p,"native_start",path=test,fingerprint=fp)["jobId"]
                    for _ in range(80):
                        v=call(p,"native_result",jobId=j)
                        if v["phase"].startswith("opening:"):break
                        time.sleep(.1)
                    assert v["phase"].startswith("opening:")
                    with (Path(tmp)/"All.prgx").open("ab") as fh:fh.write(b"test")
                    for _ in range(180):
                        v=call(p,"native_result",jobId=j)
                        if v["state"]!="running":break
                        time.sleep(.25)
                    assert v["state"]=="failed" and v["sourceUnchanged"] is False and not v["treeExportPath"],v
                    assert not (Path(os.environ["LOCALAPPDATA"])/"KeyenceKvMcp/Runs"/j).exists()
                    print("changed fixture rejected",v["error"])
                finally:close(p)
            continue
        p=session()
        try:
            j=begin(p,1 if mode=="timed_out" else 45)
            if mode=="parallel":
                for _ in range(25):
                    if call(p,"native_result",jobId=j)["phase"].startswith("opening:"):break
                    time.sleep(.1)
                q=session()
                try:
                    k=begin(q)
                    one=finish(p,j,"completed")
                    two=finish(q,k,"completed")
                    assert one["pid"]!=two["pid"] and one["desktop"]!=two["desktop"]
                finally:close(q)
            else:finish(p,j,mode)
        finally:close(p)
    assert before==digest()
    print("original unchanged; foreground, clipboard and pointer before/after",a,desktop())
