"""Local stdio client. Default action is preview. Never edits the supplied files."""
import argparse,json,subprocess,sys,time
from pathlib import Path

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("template",type=Path)
    ap.add_argument("source",type=Path)
    ap.add_argument("--previous",type=Path)
    ap.add_argument("--apply",action="store_true",help="create and validate a new project copy")
    args=ap.parse_args()
    exe=Path(__file__).resolve().parent/"app/KeyenceKv.exe"
    subprocess.run([exe,"--verify-install"],check=True,stdout=sys.stderr)
    proc=subprocess.Popen([exe],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,encoding="utf8")
    def rpc(method,**params):
        proc.stdin.write(json.dumps(dict(jsonrpc="2.0",method=method,id=1,params=params))+"\n")
        proc.stdin.flush()
        answer=json.loads(proc.stdout.readline())
        if "result" not in answer:raise RuntimeError(answer.get("error"))
        return answer["result"]
    def call(name,**kwargs):
        r=rpc("tools/call",name="kv_"+name,arguments=kwargs)
        if r.get("isError"):raise RuntimeError(r["structuredContent"]["error"])
        return r["structuredContent"]
    job=None
    try:
        rpc("initialize",protocolVersion="2025-06-18",capabilities={},clientInfo=dict(name="kv-st",version="1"))
        proc.stdin.write('{"jsonrpc":"2.0","method":"notifications/initialized"}\n')
        data=dict(path=str(args.template.absolute()),inputPath=str(args.source.absolute()))
        if args.previous:data["previousPath"]=str(args.previous.absolute())
        plan=call("project_preview",**data)
        if not args.apply:
            print(json.dumps(plan,ensure_ascii=False,indent=2))
            return 0
        job=call("project_generate",**data,planFingerprint=plan["planFingerprint"])["jobId"]
        print(job,file=sys.stderr,flush=True)
        last=None
        while True:
            v=call("native_result",jobId=job,limit=1)
            if v["phase"]!=last:
                last=v["phase"]
                print(last,file=sys.stderr,flush=True)
            if v["state"]!="running":break
            time.sleep(.65)
        result={k:v.get(k) for k in ["jobId","state","error","nativeBuild","sourceUnchanged","projectCopy","treeExportPath","failureEvidencePath","diagnostics","change"]}
        print(json.dumps(result,ensure_ascii=False,indent=2))
        return 0 if v["state"]=="completed" and v["sourceUnchanged"] and v["nativeBuild"]=="passed" and v["projectCopy"] else 1
    except KeyboardInterrupt:
        if job:call("native_cancel",jobId=job)
        return 130
    finally:
        proc.stdin.close()
        proc.wait(timeout=45)

if __name__=="__main__":
    try: sys.exit(main())
    except Exception as exc:
        print(str(exc),file=sys.stderr)
        sys.exit(1)
