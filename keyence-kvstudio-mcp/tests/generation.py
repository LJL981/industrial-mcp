def package(size=20,delta=0):
    sections=[]
    for i in range(3):
        sections.append(f"TYPE KvPackData{i} : STRUCT\nValueA : INT;\nValueB : DINT;\nEND_STRUCT\nEND_TYPE")
    sections.append("VAR_GLOBAL\n"+"".join(f"KvpG{i:03} : {'INT' if delta and i<100 else 'DINT'};\n" for i in range(200))+"KvpArray : ARRAY[0..4] OF INT;\nKvpRecord : KvPackData0;\nEND_VAR")
    for i in range(5):
        sections.append(f"FUNCTION_BLOCK KvPackFb{i}\nVAR_INPUT\nArgA : DINT;\nEND_VAR\nVAR_OUTPUT\nResultA : DINT;\nEND_VAR\nResultA := ArgA + {i+delta};\nEND_FUNCTION_BLOCK")
    for i in range(size):
        body="".join(f"KvpG{(i*10+j%10):03} := KvpG{(i*10+j%10):03} + {j+1+delta};\n" for j in range(100))
        sections.append(f"PROGRAM KvPackP{i:02}\nVAR\n"+"".join(f"KvpL{j} : DINT;\n" for j in range(5))+"END_VAR\n"+body+"END_PROGRAM")
    sections.append("PROGRAM KvPackMain\nVAR\nLocalStep : DINT;\nEND_VAR\nLocalStep := KvpG000;\nEND_PROGRAM")
    return "\n".join(sections)+"\n"

if __name__=="__main__":
    from native import *
    root=Path(os.environ["KV_NONPROD_WORK"])
    path=os.environ["KV_GOOD"]
    p=session()
    try:
        for n in sys.argv[1:]:
            inp=root/("batch"+n+".st")
            inp.write_text(package(delta=int(n)),encoding="utf8")
            args=dict(path=path,inputPath=str(inp))
            if n!="0":args["previousPath"]=(root/"generation0.txt").read_text()
            a=call(p,"project_preview",**args)
            print(n,a["changes"],a["programs"],a["variables"],flush=True)
            j=call(p,"project_generate",**args,planFingerprint=a["planFingerprint"])["jobId"]
            last=None
            while True:
                v=call(p,"native_result",jobId=j,limit=1)
                if v["phase"]!=last:
                    last=v["phase"]
                    print(last[:35],flush=True)
                if v["state"]!="running":break
                time.sleep(.6)
            print(j,{k:v.get(k) for k in ("state","error","nativeBuild","failureEvidencePath","sourceUnchanged","fileCount")},flush=True)
            assert v["state"]=="completed" and v["sourceUnchanged"] and v["nativeBuild"]=="passed"
            assert v["change"]["verifiedBodies"]==26 and v["change"]["coldReopen"]
            assert v["change"]["globalNamesInLabel"]==202
            assert Path(v["projectCopy"]).exists()
            (root/("generation"+n+".txt")).write_text(v["treeExportPath"])
            d=call(p,"build_diagnostics",path=v["treeExportPath"])
            print(d["errorCount"],d["warningCount"],flush=True)
            if n!="0":
                diff=call(p,"archive_compare",path=args["previousPath"],inputPath=v["treeExportPath"],limit=1)
                assert diff["changedModules"]==25
                print("changed",diff["changedModules"])
    finally:
        p.stdin.close();p.wait()
