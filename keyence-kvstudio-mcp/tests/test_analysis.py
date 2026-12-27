"""Offline analysis regression tests. KV_ARCHIVE optionally points to a local all export."""
import json
import os
import shutil
import unittest
from pathlib import Path
import test_stdio as base

A, R, C = "kv_program_analyze", "kv_cross_reference", "kv_call_graph"

class AnalysisTests(unittest.TestCase):
    setUp, close = base.Tests.setUp, base.Tests.close
    call, rpc, make = base.Tests.call, base.Tests.rpc, base.Tests.make

    def mnm(self, body, enc="utf-16"):
        return self.make("DEVICE:60\n;MODULE:A\n;MODULE_TYPE:0\n"+body, "A.mnm", enc)

    def test_blocks(self):
        p = self.mnm("LD X\nANB Y\nLD Z\nORL\nLD S\nOR T\nANL\nOUT Q")
        row = self.call(A,p,view="logic")["items"][0]
        self.assertEqual(row["condition"], "(((X AND NOT Y) OR Z) AND (S OR T))")
        self.assertEqual(row["line"], 11)

    def test_branches(self):
        p = self.mnm("LD X\nMPS\nAND Y\nOUT A\nMRD\nAND Z\nOUT B\nMPP\nOUT C")
        self.assertEqual([x["condition"] for x in self.call(A,p,view="logic")["items"]],
                         ["(X AND Y)", "(X AND Z)", "X"])

    def test_invalid(self):
        p = self.mnm("LD X\nBAD D\nOUT Y\nMPP\nLD X\nLD Y\nOUT Q")
        r = self.call(A,p,view="logic")
        self.assertTrue(all(x.get("condition") is None for x in r["items"]))
        self.assertGreaterEqual(r["issueCount"], 4)
        self.assertEqual(self.call(R,p,access="unknown")["items"][0]["symbol"],"D")

    def test_move(self):
        p = self.mnm("LD X\nFUN MOVE D Arr[Idx]\nFBEXEC Motor M Signal ???")
        self.assertEqual(self.call(R,p,access="write")["items"][0]["symbol"], "Arr[Idx]")
        self.assertEqual(self.call(R,p,symbol="idx",access="read")["total"],1)
        r = self.call(C,p,query="motor")
        self.assertEqual((r["items"][0]["instance"],r["unknownAccess"],r["issueCount"]),("M",1,1))

    def test_mixed(self):
        p = self.mnm("LD X\nBOX_ST\n;/* Bad := X; */\n;Data[I] := F(G(Y)); // Bad\n;Msg := 'Bad';")
        self.assertEqual(self.call(R,p,query="Bad")["total"],0)
        self.assertEqual(self.call(R,p,symbol="Data[I]")["items"][0]["line"],7)
        self.assertEqual([r["target"] for r in self.call(C,p)["items"]],["F","G"])

    def test_declarations(self):
        for p in [base.XML, base.DEMO]:
            r = self.call(C,p)
            self.assertEqual((r["modules"],r["total"]), (2,3))
            self.assertEqual(sum(i["resolution"]=="provided" for i in r["items"]),1)
            self.assertEqual(self.call(R,p,access="write",symbol="bAlarm1")["total"],1)

    def test_inout(self):
        p = self.make("FUNCTION_BLOCK F\nVAR_IN_OUT\nX : BOOL;\nEND_VAR\nX := NOT X;\nEND_FUNCTION_BLOCK\nPROGRAM P\nVAR\nInst : F;\nY : BOOL;\nEND_VAR\nInst(X := Y);\nEND_PROGRAM")
        self.assertEqual(self.call(R,p,access="read_write",symbol="Y")["total"],1)

    def test_shadow(self):
        p = self.make("VAR_GLOBAL\nG AT MR100 : BOOL;\nEND_VAR\nPROGRAM P\nVAR\nG : BOOL;\nEND_VAR\nG := TRUE;\nEND_PROGRAM\nPROGRAM Q\nG := FALSE;\nEND_PROGRAM")
        self.assertEqual(self.call(R,p,symbol="G",module="P")["items"][0]["scope"],"P")
        self.assertEqual([x["module"] for x in self.call(R,p,symbol="MR100")["items"]],["Q"])

    def test_multifile(self):
        p = self.mnm("LD bTest\nOUT X")
        v = self.make("bTest\tBOOL\tMR100\t\tFALSE\tFALSE\t非公开\tFALSE\t注释","vars.tsv")
        paths = [str(p),str(v)]
        r = self.call(R,paths=paths,symbol="MR100")
        self.assertEqual(r["items"][0]["symbol"],"bTest")
        self.mnm("LD X\nOUT bTest")
        self.call(A,paths=paths,fingerprint=r["fingerprint"],fail=True)

    def test_pins(self):
        p = self.mnm("LD S\nFBEXEC F Inst X Y Z")
        f = self.make("FUNCTION_BLOCK F\nVAR_INPUT\nA : BOOL;\nEND_VAR\nVAR_OUTPUT\nB : BOOL;\nEND_VAR\nVAR_IN_OUT\nC : BOOL;\nEND_VAR\nB := A;\nEND_FUNCTION_BLOCK")
        opts = dict(declarationPaths=[str(f)],fbPins={"F":["A","B","C"]})
        r = self.call(R,p,**opts)
        self.assertEqual(r["modules"],1)
        self.assertEqual([(i["parameter"],i["access"]) for i in r["items"][1:]],
                         [("A","read"),("B","write"),("C","read_write")])
        self.assertEqual(self.call(C,p,**opts)["items"][0]["pins"][1]["file"],str(f))
        opts["fbPins"]["F"].reverse()
        self.call(R,p,fingerprint=r["fingerprint"],fail=True,**opts)
        opts["fbPins"]["F"] = ["A","B"]
        r = self.call(R,p,**opts)
        self.assertEqual((r["unknownAccess"],r["issueCount"]),(3,1))
        for pins in [["A","A"],["Bad"],[]]:
            opts["fbPins"]["F"] = pins
            self.call(A,p,fail=True,**opts)

    def test_interfaces(self):
        p = self.mnm("LD S\nFBEXEC F Inst X Y\nLD T\nFBEXEC F Inst A ???\nLD U\nFBEXEC F Other B")
        rows=self.call(A,p,view="interfaces",query="F")["items"]
        self.assertEqual([(r["arity"],r["position"],r["calls"],r["placeholders"]) for r in rows],
                         [(2,1,2,0),(2,2,2,1),(1,1,1,0)])

    def test_direct_iec(self):
        p = self.make("VAR_GLOBAL\nReady AT %MX10.1 : BOOL;\nEND_VAR\nPROGRAM P\n%MX10.1 := TRUE;\nEND_PROGRAM")
        r = self.call(R,p,symbol="Ready",access="write")
        self.assertEqual(r["items"][0]["address"],"%MX10.1")

    def test_direct_named_output(self):
        p = self.make("PROGRAM P\nVAR\nInst : FB_CylDemo;\nEND_VAR\nInst(o_bAtHome => %MX10.1);\nEND_PROGRAM")
        r = self.call(R,p,declarationPaths=[str(base.XML)],symbol="%MX10.1",access="write")
        self.assertEqual(r["items"][0]["parameter"],"o_bAtHome")

    def test_xml_pins(self):
        p = self.mnm("LD S\nFBEAND FB_CylDemo Inst X Y")
        opts = dict(declarationPaths=[str(base.XML)],fbPins={"FB_CylDemo":["i_bHomeSensor","o_bAtHome"]})
        self.assertEqual(self.call(R,p,**opts,access="write")["items"][0]["symbol"],"Y")

    def test_global_config(self):
        xml = base.XML.read_text(encoding="utf-8-sig").replace("<Instances />",
            '<Instances><Configuration name="Plant"><GlobalVars><Variable name="Ready">'
            '<Type><TypeName>BOOL</TypeName></Type><Address location="M" size="X" address="10.1"/>'
            '</Variable></GlobalVars></Configuration></Instances>')
        file = self.make(xml,"vars.xml")
        p = self.mnm("LD Ready\nOUT X")
        opts = dict(declarationPaths=[str(file)])
        self.assertEqual(self.call(R,p,symbol="%MX10.1",**opts)["total"],0)
        r = self.call(R,p,symbol="%MX10.1",globalScope="Plant",**opts)
        self.assertEqual(r["items"][0]["scope"],"Plant")
        self.call(R,p,globalScope="Missing",fail=True,**opts)

    def test_devices(self):
        p = self.mnm("LD Ready\nOUT MR100\nLD DM10\nOUT DM20")
        row = "Ready\tBOOL\tMR100\t\tFALSE\tFALSE\t\tFALSE\t\n"
        f = self.make(row,"global.tsv")
        opts = dict(declarationPaths=[str(f)])
        r = self.call(A,p,view="devices",**opts)
        self.assertEqual(r["total"],3)
        self.assertEqual(self.call(R,p,symbol="Ready",**opts)["total"],2)
        f.write_text(row+row.replace("Ready","Other"),encoding="utf-8")
        self.call(A,p,fingerprint=r["fingerprint"],fail=True,**opts)
        self.assertEqual(self.call(R,p,symbol="Ready",**opts)["total"],1)
        self.assertTrue(self.call(A,p,view="devices",query="MR100",**opts)["items"][0]["ambiguous"])

    def test_evidence(self):
        p = self.mnm("LD X\nFUN SUB OutValue A #1\nCALL MOVE A B")
        r = self.call(R,p,access="unknown")
        self.assertEqual((r["total"],r["inferredAccess"]),(4,2))
        self.assertEqual([i["suggestedAccess"] for i in r["items"]],["write","read",None,None])

    def test_named_conflict(self):
        p = self.make("PROGRAM P\nVAR\nInst : FB_CylDemo;\nEND_VAR\nInst(o_bAtHome := Y);\nEND_PROGRAM")
        r = self.call(R,p,declarationPaths=[str(base.DEMO)],symbol="Y")
        self.assertEqual((r["issueCount"],r["items"][0]["access"]),(1,"unknown"))

    def test_reject(self):
        p = self.mnm("LD A", "utf-8")
        self.call(A,p,fail=True)
        p = self.mnm("LD A")
        self.call(A,p,paths=[str(p)],fail=True)
        self.call(A,paths=[str(p)]*2,fail=True)
        self.call(A,paths=[str(p),str(shutil.copy(p,self.root/"B.mnm"))],fail=True)
        self.call(R,p,access="bad",fail=True)
        self.call(C,jobId="missing",fail=True)

    @unittest.skipUnless(os.getenv("KV_ARCHIVE"), "optional archive")
    def test_archive(self):
        tree = Path(os.environ["KV_ARCHIVE"])
        f = self.root/"tree.json"
        shutil.copy(tree,f)
        data = json.loads(f.read_text(encoding="utf-8-sig"))
        self.call(A,f,fail=True)
        folder = self.root/"mnemonic"
        shutil.copytree(tree.parent/"mnemonic",folder)
        if data.get("variables"):
            self.call(A,f,fail=True)
            shutil.copy(tree.parent/"variables.txt",self.root/"variables.txt")
        r = self.call(A,f)
        self.assertEqual(r["modules"],sum(x["match"]=="matched" for x in data["inventory"]["files"]))
        data["nodes"][0]["parent"] = 1
        f.write_text(json.dumps(data),encoding="utf-8")
        self.call(A,f,fail=True)
        shutil.copy(tree,f)
        with next(folder.glob("*.mnm")).open("ab") as fp:
            fp.write(b" \0")
        self.call(A,f,fail=True)

if __name__ == "__main__":
    unittest.main()
