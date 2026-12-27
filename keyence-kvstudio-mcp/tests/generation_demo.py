from native import *
p=session()
try:
 path=os.environ[sys.argv[1]]
 inp=str(Path("tests/batch_demo.st").resolve())
 if "bad" in sys.argv:
  f=Path(os.environ["KV_NONPROD_WORK"])/"negative.st"
  f.write_text(Path(inp).read_text().replace("TotalCount := 4","TotalCount := KvUndefinedBatch"),encoding="utf8")
  inp=str(f)
 a=call(p,"project_preview",path=path,inputPath=inp)
 j=call(p,"project_generate",path=path,inputPath=inp,planFingerprint=a["planFingerprint"])["jobId"]
 last=""
 while True:
  v=call(p,"native_result",jobId=j,limit=1)
  if last!=v["phase"]:
   last=v["phase"]
   print(last[:30],flush=True)
  if v["state"]!="running":break
  time.sleep(.5)
 print(j,{k:v.get(k) for k in ("state","error","nativeBuild","sourceUnchanged","fileCount","failureEvidencePath")},str((v.get("diagnostics") or {}).get("preview"))[:490],flush=True)
 assert v["sourceUnchanged"]
 if "bad" in sys.argv:
  assert v["state"]=="failed" and v["nativeBuild"]=="failed" and not v["projectCopy"] and v["failureEvidencePath"]
  error=v["diagnostics"]["preview"][0]
  assert (error["module"],error["stLine"],error["column"],error["code"])==("KvBatchMain",8,1,"1232")
 else:
  assert v["state"]=="completed" and v["nativeBuild"]=="passed" and v["change"]["verifiedBodies"]==2
finally:
 p.stdin.close()
 p.wait()
