"""Offline CamRead acceptance for the unpacked Windows package. No VM control."""
import argparse, ctypes, hashlib, json, os, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EXE = ROOT/"app/KeyenceKv.exe"
VERSION = "1.0.0-preview"
SAMPLE = "System/Library/SystemFB/X5H3H/02020_CamRead_00005/CamRead.kpr"
CHECK = r"""
$ErrorActionPreference='Stop'
$c=Get-CimInstance Win32_ComputerSystem
$s=(Get-Process -Id $PID).SessionId
[pscustomobject]@{
 vm=($c.Manufacturer -eq 'VMware, Inc.' -and $c.Model -like 'VMware*')
 console=([Environment]::UserInteractive -and $s -gt 0 -and $env:SESSIONNAME -eq 'Console')
 single=(@(Get-Process explorer -ErrorAction SilentlyContinue | Where-Object SessionId -ne $s).Count -eq 0 -and @(Get-Process explorer -ErrorAction SilentlyContinue | Where-Object SessionId -eq $s).Count -gt 0)
 offline=(@(Get-CimInstance Win32_NetworkAdapter | Where-Object {$_.PhysicalAdapter -or $_.NetEnabled}).Count -eq 0)
 noSerial=(@(Get-CimInstance Win32_SerialPort).Count -eq 0)
 noUsb=(@(Get-CimInstance Win32_USBController).Count -eq 0)
 idle=(@(Get-Process Kvs -ErrorAction SilentlyContinue).Count -eq 0)
} | ConvertTo-Json -Compress
"""
def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)

def guard(facts):
    for name in ("vm","console","single","offline","noSerial","noUsb","idle"):
        require(facts.get(name) is True, "blocked: "+name)

def facts():
    ps=Path(os.environ["SystemRoot"])/"System32/WindowsPowerShell/v1.0/powershell.exe"
    return json.loads(subprocess.check_output([ps,"-NoProfile","-NonInteractive","-Command",CHECK],timeout=25))

def rpc(p,method,**params):
    p.stdin.write(json.dumps(dict(jsonrpc="2.0",method=method,id=1,params=params))+"\n")
    p.stdin.flush()
    message=json.loads(p.stdout.readline())
    require(message.get("id")==1 and "result" in message,"protocol failure")
    return message["result"]

def run(p,guest,out):
    def call(tool,**args):
        r=rpc(p,"tools/call",name="kv_"+tool,arguments=args)
        require(r.get("isError") is False,"failed: "+tool)
        return r["structuredContent"]
    rpc(p,"initialize",protocolVersion="2025-06-18",capabilities={},clientInfo=dict(name="kv-probe",version=VERSION))
    p.stdin.write('{"jsonrpc":"2.0","method":"notifications/initialized"}\n')
    s=call("status")
    require(s["version"]==VERSION and s["privateStationOnly"] is (not guest),"service policy")
    require(s["processCount"]==0 and (s["ide"] or {}).get("version")=="12.42.0.0","IDE missing, busy or wrong version")
    path=str(Path(s["ide"]["path"]).parent/SAMPLE)
    fp=call("project_info",path=path)["source"]["fingerprint"]
    require(fp=="F7157BC7356E47C2E944565CEDC46FE373D62A140EE6ABAC92B80EF14368D744","unrecognized CamRead fixture")
    if guest:
        guard(facts())
    seq=ctypes.windll.user32.GetClipboardSequenceNumber
    before=seq()
    job=call("native_start",path=path,fingerprint=fp,artifacts="audit" if guest else "validate",
             isolation="standard" if guest else "private")["jobId"]
    out.update(jobId=job,sourceFingerprint=fp)
    for _ in range(240):
        v=call("native_result",jobId=job,limit=1)
        if v["state"]!="running":
            break
        time.sleep(.5)
    else:
        call("native_cancel",jobId=job)
        raise RuntimeError("timeout")
    out.update({k:v.get(k) for k in ("state","phase","nativeBuild","sourceUnchanged","nodeCount","fileCount",
                "screenshot","clipboardSequenceChanged","isolation","mapping","conversionSha256")})
    out["clipboardStable"]=before==seq()
    require(v["state"]=="completed" and v["sourceUnchanged"] is True,"native job")
    require(call("project_info",path=path)["source"]["fingerprint"]==fp,"source changed")
    require(v["isolation"]==("protected_desktop" if guest else "private_station") and v["uiRestrictions"]==70,"isolation")
    require(v["mapping"]=="matched" and v["nodeCount"]==97 and v["fileCount"]==2,"fixture mismatch")
    t=v["treeExportPath"]
    a=call("archive_compare",path=t,inputPath=t)
    require(a["cpu"]=="KV-X310" and a["total"]==0,"archive mismatch")
    if guest:
        guard(facts())
        require(a["variableTableCompared"] and v["variables"]["rows"]>0,"variable table")
        table=call("variable_table",path=t,projectPath=path,limit=1)
        require(table["projectCheck"]=="tracked_files_match" and table["rows"]==v["variables"]["rows"]
                and table["globals"]==v["variables"]["globals"] and table["sha256"]==v["variables"]["sha256"]
                and len(table["columns"])==16,"variable archive mismatch")
        out["variables"]=v["variables"]
        require(v["screenshot"]=="captured","screenshot failed")
        png=Path(v["screenshotPath"]).read_bytes()
        require(png.startswith(b"\x89PNG\r\n\x1a\n"),"invalid image")
        out["pngSha256"]=hashlib.sha256(png).hexdigest()
        require(v["clipboardSequenceChanged"] is False,"clipboard sequence")
    else:
        result=call("build_diagnostics",path=t,limit=1)
        out.update(errorCount=result["errorCount"],warningCount=result["warningCount"])
        require(result["errorCount"]==0 and result["warningCount"]==0,"unexpected CamRead diagnostics")
        require(a["oldEvidence"]=="consistent_private_text" and a["oldBuild"]=="passed","conversion")
    require(out["clipboardStable"],"clipboard changed during observation")
    out["result"]="passed"

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("mode",choices=["check","private","guest-audit"],nargs="?",default="check")
    ap.add_argument("--dedicated-offline-vm",action="store_true")
    args=ap.parse_args()
    guest=args.mode=="guest-audit"
    out=dict(mode=args.mode,result="blocked",version=VERSION)
    try:
        if args.mode!="private":
            out["environment"]=facts()
            guard(out["environment"])
            if args.mode=="check":
                out["result"]="preflight_only"
                return 0
            require(args.dedicated_offline_vm,"dedicated VM confirmation missing")
        subprocess.run([EXE,"--verify-install"],stdout=subprocess.DEVNULL,check=True,timeout=45)
        env=dict(os.environ,KV_REQUIRE_PRIVATE_STATION="0" if guest else "1")
        with subprocess.Popen([EXE],env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                              text=True,encoding="utf8") as p:
            try:
                run(p,guest,out)
            finally:
                p.stdin.close()
        require(p.returncode==0,"service exit")
        return 0
    except Exception as e:
        out.update(result="failed" if "jobId" in out else "blocked",reason=str(e))
        return 1
    finally:
        print(json.dumps(out,ensure_ascii=True))

if __name__=="__main__":
    sys.exit(main())
