import os, unittest
import test_stdio as base

T="kv_variable_table"
H=["模块名","变量名","数据类型","分配目标","值","保持","常数","OPC UA"]+["注释 "+str(i) for i in range(1,9)]
G=["全局","Pump","INT","DM10","1","FALSE","","非公开"]+["注"+str(i) for i in range(1,9)]
L=["Main","Pump","INT","","","TRUE","FALSE",""]+[""]*8

class Table(unittest.TestCase):
    setUp,close,call,rpc,make=base.Tests.setUp,base.Tests.close,base.Tests.call,base.Tests.rpc,base.Tests.make

    def table(self,*rows,name="new.txt",enc="utf16"):
        return self.make("\n".join("\t".join(row) for row in (H,*rows)),name,enc)

    def test_schema(self):
        status=self.call("kv_status")
        self.assertEqual(status["offlineVariableColumns"],16)
        if status["privateStationOnly"]:self.assertFalse(status["nativeVariableExport"])
        schema=next(t for t in self.rpc("tools/list")["result"]["tools"] if t["name"]==T)
        self.assertEqual(schema["inputSchema"]["required"],["path"])
        self.assertTrue(schema["annotations"]["readOnlyHint"])

    def test_all_fields(self):
        p=self.table(G,L)
        result=self.call(T,p,limit=1)
        self.assertEqual((result["rows"],result["globals"],result["locals"],result["nextOffset"]),(2,1,1,1))
        a=result["items"][0]
        self.assertEqual([a[k] for k in result["columns"][:8]]+a["comments"],G)
        b=self.call(T,p,offset=1,fingerprint=result["fingerprint"])
        self.assertEqual(b["items"][0]["scope"],"Main")
        self.assertIsNone(b["nextOffset"])
        self.assertEqual(self.call(T,p,module="main",query="uMp")["total"],1)
        self.assertEqual(self.call(T,p,module="全局",query="Other")["total"],0)
        self.call(T,p,module="Main",fingerprint=result["fingerprint"],fail=True)

    def test_delta(self):
        p=self.table(G,L,name="old.tsv",enc="utf-8-sig")
        new=["全局","Pump","DINT","DM12","7","TRUE","FALSE","公开"]+["new"]*8
        d=self.call(T,self.table(L,new),baselinePath=str(p))
        self.assertEqual(d["total"],1)
        self.assertEqual(d["items"][0]["changedFields"],d["columns"][2:])
        self.assertEqual(self.call(T,self.table(L,G),baselinePath=str(p))["total"],0)
        self.table(L,name="old.tsv")
        self.call(T,self.root/"new.txt",baselinePath=str(p),fingerprint=d["fingerprint"],fail=True)

    def test_comment8(self):
        old=self.table(G,name="old.tsv")
        d=self.call(T,self.table(G[:-1]+[" changed "]),baselinePath=str(old))
        self.assertEqual(d["items"][0]["changedFields"],["comment8"])
        self.assertEqual(d["items"][0]["after"]["comments"][7]," changed ")

    def test_scope_change(self):
        d=self.call(T,self.table(L),baselinePath=str(self.table(G,name="old.tsv")))
        self.assertEqual({x["change"] for x in d["items"]},{"removed","added"})

    def test_guards(self):
        for rows in ([],[G,G],[G,G[:-1]],[G,["",*L[1:]]],[G,[*L[:5],"No",*L[6:]]]):
            self.call(T,self.table(*rows),fail=True)
        self.call(T,self.table(G),projectPath=str(base.DEMO),fail=True)
        self.call(T,self.table(G),limit=201,fail=True)
        self.call(T,self.make("\t".join(G[:9]),"bad.txt"),fail=True)
        self.call(T,base.DEMO,fail=True)
        self.call(T,fail=True)

    def test_encoding(self):
        p=self.table(G)
        p.write_bytes(p.read_bytes()+b"\xff")
        self.call(T,p,fail=True)

    @unittest.skipUnless(os.getenv("KV_SAMPLE") and os.getenv("KV_ARCHIVE"),"audit fixture")
    def test_audit(self):
        p=os.environ["KV_ARCHIVE"]
        r=self.call(T,p,projectPath=os.environ["KV_SAMPLE"],limit=1)
        self.assertEqual(r["projectCheck"],"tracked_files_match")
        self.assertEqual(r["globals"]+r["locals"],r["rows"])
        self.call(T,p,projectPath=str(self.make("not project","bad.kpr")),fail=True)
        self.call(T,p,projectPath=os.environ["KV_SAMPLE"],baselinePath=p,fail=True)

    @unittest.skipUnless(os.getenv("KV_PRE") and os.getenv("KV_POST"),"verified copies")
    def test_copy(self):
        a,b=os.environ["KV_PRE"],os.environ["KV_POST"]
        r=self.call(T,b,baselinePath=a)
        self.assertEqual(r["source"],"verify")
        self.assertEqual(r["items"][0]["changedFields"],["type"])
        self.call(T,a,projectPath=str(self.root/"missing.kpr"),fail=True)
        self.assertEqual(self.call(T,a,module="KvAuditLocal",query="Flag")["total"],1)
