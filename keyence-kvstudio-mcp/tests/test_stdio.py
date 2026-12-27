"""Run against the built service, never launching the IDE."""
import json, os, subprocess, tempfile, unittest, hashlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXE = Path(os.environ.get("KV_EXE", HERE.parent / "src/bin/Release/net10.0-windows/KeyenceKv.exe"))
DEMO = HERE / "demo_cylinder.st"
XML = DEMO.with_suffix(".xml")
INFO, LIST, READ, CHECK = "kv_project_info", "kv_list_objects", "kv_read_object", "kv_check_inputs"
SAMPLE = os.environ.get("KV_SAMPLE")

class Tests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory(prefix="工程 核对 ")
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.p = subprocess.Popen([EXE], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8")
        self.addCleanup(self.close)
        self.i = 0
        resp = self.rpc("initialize",protocolVersion="2025-06-18",capabilities={},clientInfo=dict(name="test",version="1"))
        self.assertEqual(resp["result"]["serverInfo"]["version"], "1.0.0-preview")
        self.p.stdin.write('{"jsonrpc":"2.0","method":"notifications/initialized"}\n')
    def close(self):
        self.p.stdin.close()
        try:
            self.assertEqual(self.p.wait(timeout=4),0)
        finally:
            if self.p.poll() is None: self.p.kill()
            self.p.stdout.close()
    def rpc(self,method,**params):
        self.i += 1
        self.p.stdin.write(json.dumps(dict(jsonrpc="2.0",method=method,id=self.i,params=params))+"\n")
        self.p.stdin.flush()
        resp=json.loads(self.p.stdout.readline())
        self.assertEqual(resp["id"],self.i)
        return resp
    def call(self,tool,path=None,fail=False,**args):
        if path is not None: args["path"]=str(path)
        res=self.rpc("tools/call",name=tool,arguments=args)["result"]
        self.assertEqual(res["isError"],fail,str(res)[:350])
        self.assertEqual(json.loads(res["content"][0]["text"]),res["structuredContent"])
        return res["structuredContent"]
    def make(self,text,name="输入.st",enc="utf-8"):
        p=self.root/name
        p.write_text(text,encoding=enc)
        return p
    def test_protocol(self):
        tools=self.rpc("tools/list")["result"]["tools"]
        self.assertEqual({t["name"] for t in tools},{"kv_project_preview","kv_project_generate","kv_variable_table","kv_build_diagnostics","kv_archive_compare","kv_file_preview","kv_file_apply","kv_status",INFO,LIST,READ,CHECK,"kv_native_start","kv_native_result","kv_native_cancel","kv_mnemonic_read","kv_program_analyze","kv_cross_reference","kv_call_graph","kv_batch_start","kv_batch_result","kv_batch_cancel","kv_change_preview","kv_change_start"})
        self.assertTrue(sum(t["annotations"]["readOnlyHint"] for t in tools)==17)
        self.assertFalse(self.call("kv_status")["editorConnected"])
        self.assertEqual(self.rpc("ping")["result"],{})
        self.assertEqual(self.rpc("unknown")["error"]["code"],-32601)
    def test_no_writes(self):
        f=self.make("original","sentinel.txt")
        for n in ["kvs_ui_action","kvs_delete_items","kvs_toggle_simulator","kvs_save_project","kvs_generate_iec_xml"]:
            self.call(n,DEMO,fail=True,outputPath=str(f))
        self.call(CHECK,DEMO,fail=True,copyToClipboard=True)
        self.call(CHECK,DEMO,fail=True,outputPath=str(f))
        self.assertEqual(f.read_bytes(),b"original")
    def test_mnemonic_guards(self):
        for args in (dict(),dict(jobId="x",nodeId=0),dict(jobId="x",nodeId=1),dict(jobId="x",nodeId=1,path="a.mnm")):
            self.call("kv_mnemonic_read",fail=True,**args)
        self.call("kv_native_start",DEMO,fail=True,artifacts="foreground",fingerprint="x")
    def test_native_guards(self):
        self.call("kv_native_start",DEMO,fail=True)
        self.call("kv_native_start",DEMO,fail=True,fingerprint="stale")
        for timeout in (0,91):
            self.call("kv_native_start",DEMO,fail=True,timeoutSeconds=timeout,fingerprint="x")
        fp=self.call(INFO,DEMO)["source"]["fingerprint"]
        self.call("kv_native_start",DEMO,fail=True,fingerprint=fp)
        for tool in ("kv_native_result","kv_native_cancel"):
            self.call(tool,fail=True,jobId="unknown")
    def test_bad_args(self):
        for p in [None,"relative.st",self.root/"missing.st",self.make("a","a.bin")]:
            self.call(INFO,p,fail=True)
        for args in [dict(limit=0),dict(limit=201),dict(offset=-1),dict(limit=True),dict(query="")]:
            self.call(LIST,DEMO,fail=True,**args)
    def test_recovery(self):
        self.p.stdin.write('bad\n')
        self.p.stdin.flush()
        self.assertEqual(json.loads(self.p.stdout.readline())["error"]["code"],-32700)
        self.assertEqual(self.rpc("ping")["result"],{})
    def test_st(self):
        self.assertEqual(self.call(INFO,DEMO)["counts"],dict(struct=1,variable=19,function_block=1,program=1))
        self.assertIn("报警复位",self.call(READ,DEMO,name="fb_cyldemo")["item"]["detail"]["stCode"])
        self.assertEqual(self.call(READ,DEMO,name="bWorkCmd")["item"]["detail"]["comment"],"伸出/工作位指令")
    def test_xml(self):
        r=self.call(CHECK,XML)
        self.assertEqual((r["xsd"],r["checksPassed"],r["objectCount"],r["nativeBuild"]),("valid",True,24,"not_run"))
        self.assertIn("fbCyl1(",self.call(READ,XML,name="PRG_CylDemo")["item"]["detail"]["stCode"])
    def test_bad_xml(self):
        for text in ["<bad>",'<!DOCTYPE a [<!ENTITY b "test">]><a>&b;</a>',"<Project/>",
                     '<Project xmlns="www.iec.ch/public/TC65SC65BWG7TF10"/>']:
            self.assertFalse(self.call(CHECK,self.make(text,"a.xml"))["checksPassed"])
    def test_paging(self):
        r=self.call(LIST,XML,limit=1,kind="variable")
        self.assertEqual((r["total"],r["nextOffset"]),(21,1))
        row=r["items"][0]
        result=self.call(READ,XML,id=row["id"],fingerprint=r["source"]["fingerprint"])
        self.assertEqual(result["item"]["name"],row["name"])
        self.call(READ,XML,id=row["id"],fail=True)
        self.assertIsNone(self.call(LIST,XML,offset=24)["nextOffset"])
    def test_stale(self):
        p=self.make("PROGRAM P END_PROGRAM")
        fp=self.call(INFO,p)["source"]["fingerprint"]
        self.make("PROGRAM Q END_PROGRAM")
        self.call(READ,p,id="1",fingerprint=fp,fail=True)
        self.call(LIST,p,fingerprint=fp,fail=True)
    def test_scopes(self):
        p=self.make("PROGRAM P VAR a : BOOL; END_VAR END_PROGRAM\nPROGRAM Q VAR a : INT; END_VAR END_PROGRAM")
        self.call(READ,p,name="a",fail=True)
        self.assertEqual(self.call(READ,p,name="a",scope="Q")["item"]["dataType"],"INT")
    def test_st_bad(self):
        for text in ["","(*abc*)","PROGRAM P", "PROGRAM P a := ; END_PROGRAM",
                     "PROGRAM P END_PROGRAM PROGRAM p END_PROGRAM","PROGRAM P END_PROGRAM (*",
                     "PROGRAM P VAR : BOOL; END_VAR END_PROGRAM","VAR_GLOBAL a:; END_VAR",
                     "VAR_GLOBAL a:BOOL END_VAR","PROGRAM P END_PROGRAM junk"]:
            with self.subTest(text=text):
                self.assertFalse(self.call(CHECK,self.make(text))["checksPassed"])
    def test_literals(self):
        p=self.make("PROGRAM P\n(* END_PROGRAM *)\na := 'END_PROGRAM := ;';\nEND_PROGRAM")
        self.assertTrue(self.call(CHECK,p)["checksPassed"])
    def test_function(self):
        p=self.make("FUNCTION Calc : INT\nVAR_INPUT x:INT; END_VAR\nCalc := x; END_FUNCTION")
        self.assertEqual(self.call(READ,p,name="Calc")["item"]["dataType"],"INT")
    def test_tsv(self):
        row="bTest\tBOOL\tMR100\t\tFALSE\tFALSE\t非公开\tFALSE\t中文测试"
        p=self.make(row+"\n"+row.replace("bTest","bNext"),"总表.tsv","utf-16")
        r=self.call(CHECK,p)
        self.assertTrue(not r["checksPassed"] and r["warnings"])
        self.assertEqual(self.call(READ,p,name="bNext")["item"]["detail"]["comment"],"中文测试")
        for text in [row+"\n"+row,"abc",row.replace("bTest",""),row.replace("BOOL",""),row.replace("TRUE","值").replace("FALSE","值")]:
            self.assertFalse(self.call(CHECK,self.make(text,"a.tsv"))["checksPassed"])
    def test_native_partial(self):
        k=self.root/"测试.kpr"
        k.write_bytes(b"invalid")
        self.call(INFO,k,fail=True)
        k.write_bytes(b"PROJECT\0"+bytes(48))
        self.make("PROGRAM P END_PROGRAM","测试.st")
        r=self.call(INFO,k)
        self.assertTrue(r["source"]["missing"])
        self.assertEqual(r["counts"],{})
        self.assertIsNone(r["source"]["cpu"])
        self.call(CHECK,k,fail=True)
        self.make("<Root><Child><value.first>A</value.first></Child></Root>","WsTreeEnv.xml")
        self.assertEqual(self.call(LIST,k)["total"],1)
        self.call(LIST,k,fingerprint=r["source"]["fingerprint"],fail=True)
    def test_same_name(self):
        a=self.make("PROGRAM P END_PROGRAM")
        (self.root/"other").mkdir()
        b=self.make("PROGRAM P END_PROGRAM","other/输入.st")
        self.assertNotEqual(self.call(INFO,a)["source"]["fingerprint"],self.call(INFO,b)["source"]["fingerprint"])
    def test_unsupported_type(self):
        p=self.make("TYPE State : INT; END_TYPE PROGRAM Main END_PROGRAM")
        self.assertFalse(self.call(CHECK,p)["checksPassed"])
        self.assertTrue(self.call(LIST,p)["warnings"])
    def test_conflict(self):
        p=self.root/"a.kpr"
        p.write_bytes(b"PROJECT\0"+bytes(32))
        (self.root/"UnitSet.ue2").write_bytes(b"UNITEDT\0KV-X310\0")
        self.make("<Root><Child><value.first>[0] KV-X520</value.first></Child></Root>","WsTreeEnv.xml")
        self.assertIsNone(self.call(INFO,p)["source"]["cpu"])
        (self.root/"b.kpr").write_bytes(p.read_bytes())
        self.assertEqual(self.call(LIST,p)["total"],0)
    @unittest.skipUnless(os.name=="nt","Windows sharing mode")
    def test_active_writer(self):
        p=self.make("PROGRAM P END_PROGRAM")
        with p.open("r+b"):
            self.call(INFO,p,fail=True)
        self.assertFalse(self.call(INFO,p)["errors"])
    def test_reference_pair(self):
        def variables(p):
            return {(x["scope"],x["name"],x["dataType"]) for x in self.call(LIST,p,kind="variable")["items"]}
        a,b=variables(DEMO),variables(XML)
        self.assertFalse(a-b)
        self.assertEqual({x[1] for x in b-a},{"EN","ENO"})
    def test_audit(self):
        audit=HERE.parents[1]/"outputs/KV12G-audit-20261226"
        if not audit.is_dir():self.skipTest("audit samples unavailable")
        for n in ["bad.xml","duplicate.xml","empty.xml","invalid.tsv","dup.tsv","good.tsv"]:
            with self.subTest(file=n):
                r=self.call(CHECK,audit/n)
                self.assertEqual(r["checksPassed"],n=="good.tsv")
    @unittest.skipUnless(SAMPLE,"Set KV_SAMPLE for native cross-check")
    def test_native(self):
        p=Path(SAMPLE)
        def hashes():
            return {x.name:hashlib.sha256(x.read_bytes()).hexdigest() for x in p.parent.iterdir() if x.is_file()}
        before=hashes()
        r=self.call(INFO,p)
        self.assertFalse(r["errors"])
        self.assertEqual(r["source"]["kind"],"disk_project")
        for e in r["files"]: self.assertEqual(e["sha256"].lower(),before[e["file"]])
        print("native",len(r["files"]),r["counts"],r["source"]["cpu"],flush=True)
        for kind in r["counts"]:
            page=self.call(LIST,p,kind=kind,limit=1)
            item=self.call(READ,p,id=page["items"][0]["id"],fingerprint=r["source"]["fingerprint"])["item"]
            if kind=="label_hint":
                self.assertFalse(item["detail"]["verified"])
            else:self.assertIsNone(item["detail"])
        self.assertEqual(before,hashes())

if __name__=="__main__": unittest.main(verbosity=2)
