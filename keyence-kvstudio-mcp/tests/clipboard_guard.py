"""pywin32 integration test. Only touches synthetic data in a fresh noninteractive station."""
from pathlib import Path
import uuid, sys, tempfile, subprocess, json
if len(sys.argv)>4:
    sys.path[:0]=json.loads(sys.argv.pop())
    import os
    dlls=[os.add_dll_directory(str(Path(x)/"pywin32_system32")) for x in sys.path if (Path(x)/"pywin32_system32").is_dir()]
if len(sys.argv)>1:
    sys.stderr=open(sys.argv[3]+".err"+sys.argv[1],"w",encoding="utf8")
import win32process as proc, win32service as ws, win32job as jobs
import win32api as api, win32con as c, win32event as ev

def start(mode,tag,out,restricted=False):
    si=proc.STARTUPINFO()
    si.lpDesktop=tag+"\\Work"
    host=sys._base_executable
    line=subprocess.list2cmdline([host,"-X","utf8",str(Path(__file__).resolve()),mode,tag,str(out),json.dumps(sys.path)])
    hp,ht,*_=proc.CreateProcess(host,line,None,None,False,c.CREATE_SUSPENDED|subprocess.CREATE_NO_WINDOW,None,None,si)
    try:
        if restricted:
            job=jobs.CreateJobObject(None,tag+"_limits")
            limits=jobs.JOB_OBJECT_UILIMIT_READCLIPBOARD|jobs.JOB_OBJECT_UILIMIT_WRITECLIPBOARD|jobs.JOB_OBJECT_UILIMIT_DESKTOP
            jobs.SetInformationJobObject(job,jobs.JobObjectBasicUIRestrictions,{"UIRestrictionsClass":limits})
            jobs.AssignProcessToJobObject(job,hp)
            if jobs.QueryInformationJobObject(job,jobs.JobObjectBasicUIRestrictions)["UIRestrictionsClass"]!=70:
                raise RuntimeError("unexpected restrictions")
        proc.ResumeThread(ht)
        if ev.WaitForSingleObject(hp,35000)!=0 or proc.GetExitCodeProcess(hp):
            raise RuntimeError(mode+" failed "+str(proc.GetExitCodeProcess(hp))+" "+(out.read_text(encoding="utf8") if Path(out).exists() and isinstance(out,Path) else ""))
    finally:
        if proc.GetExitCodeProcess(hp)==259:api.TerminateProcess(hp,1)
        ht.Close()
        hp.Close()

def worker(mode,tag,out):
    station=ws.GetUserObjectInformation(ws.GetProcessWindowStation(),2)
    desk=ws.GetUserObjectInformation(ws.GetThreadDesktop(api.GetCurrentThreadId()),2)
    if not tag.startswith("KV_CLIP_TEST_") or station!=tag or desk!="Work":
        raise RuntimeError("wrong station")
    import win32clipboard as cb,win32gui as gui
    hwnd=gui.CreateWindow("STATIC","Test",0,0,0,1,1,0,0,0,None)
    def read():
        cb.OpenClipboard(hwnd)
        try:return cb.GetClipboardData(c.CF_UNICODETEXT)
        finally:cb.CloseClipboard()
    def write(value):
        cb.OpenClipboard(hwnd)
        try:
            cb.EmptyClipboard()
            cb.SetClipboardText(value,c.CF_UNICODETEXT)
        finally:cb.CloseClipboard()
    if mode=="seed":
        write("fixture")
        start("baseline",tag,out)
        if read()!="baseline":raise RuntimeError("positive control failed")
        write("owned")
        start("guard",tag,out,True)
        try: same=read()=="owned"
        except TypeError: same=False
        with open(out,"a",encoding="utf8") as log:log.write("\n"+str(same))
    elif mode=="baseline":
        if read()!="fixture":raise RuntimeError("baseline read failed")
        write("baseline")
    else:
        job=jobs.OpenJobObject(jobs.JOB_OBJECT_QUERY,False,tag+"_limits")
        report={"member":jobs.IsProcessInJob(api.GetCurrentProcess(),job),"flags":jobs.QueryInformationJobObject(job,jobs.JobObjectBasicUIRestrictions),"pid":api.GetCurrentProcessId()}
        if not report["member"]:raise RuntimeError("child not in job")
        for label,action in [("read",read),("write",lambda:write("blocked"))]:
            try:report[label]=action()
            except Exception as ex:report[label]=getattr(ex,"winerror",ex.args[0])
        Path(out).write_text(json.dumps(report),encoding="utf8")
    gui.DestroyWindow(hwnd)

if len(sys.argv)==1:
    tag="KV_CLIP_TEST_"+uuid.uuid4().hex
    previous=ws.GetProcessWindowStation()
    station=ws.CreateWindowStation(tag,0,c.MAXIMUM_ALLOWED,None)
    station.SetProcessWindowStation()
    try:desktop=ws.CreateDesktop("Work",0,c.MAXIMUM_ALLOWED,None)
    finally:previous.SetProcessWindowStation()
    with tempfile.TemporaryDirectory() as tmp:
        out=Path(tmp)/"result.json"
        try:start("seed",tag,out)
        finally:
            for f in Path(tmp).glob("*.err*"):print(f.name,f.read_text(encoding="utf8"))
        report=json.loads(out.read_text(encoding="utf8").splitlines()[0])
        print("preserved",out.read_text(encoding="utf8").splitlines()[-1])
        print(report)
        assert report["read"]==5 and report["write"]==5
        print("unrestricted control OK. Direct process Get/Set denied. EmptyClipboard assessed separately.")
else:
    try:worker(*sys.argv[1:])
    except Exception:
        import traceback
        with open(sys.argv[3],"a",encoding="utf8") as log:traceback.print_exc(file=log)
        sys.exit(1)
