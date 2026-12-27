import unittest, hashlib, os, tempfile
from pathlib import Path
import test_stdio as base

P,S,A="kv_file_preview","kv_file_apply","kv_program_analyze"
def edit(line,old,new):return dict(line=line,before=old,after=new)

class Files(unittest.TestCase):
    setUp, close = base.Tests.setUp, base.Tests.close
    call, rpc, make = base.Tests.call, base.Tests.rpc, base.Tests.make
    def apply(self,p,edits):
        src=p.read_bytes()
        plan=self.call(P,p,edits=edits)
        self.assertIsNone(plan["outputPath"])
        r=self.call(S,p,edits=edits,planFingerprint=plan["planFingerprint"])
        out=Path(r["outputPath"])
        self.assertNotEqual(out,p)
        self.assertEqual(p.read_bytes(),src)
        self.assertEqual(r["sha256"],hashlib.sha256(out.read_bytes()).hexdigest().upper())
        self.assertEqual(r["review"],plan["review"])
        self.assertEqual(r["nativeBuild"],"not_run")
        return out,r
    def test_port(self):
        text="FUNCTION_BLOCK F\nVAR_INPUT\nX : BOOL; (*原始注释*)\nEND_VAR\nVAR_OUTPUT\nY : BOOL;\nEND_VAR\nY := X;\nEND_FUNCTION_BLOCK"
        p=self.make(text)
        q,r=self.apply(p,[edit(3,"X : BOOL;","X : INT;"),edit(8,"Y := X;","Y := X > 0;")])
        self.assertEqual(r["review"]["removedPorts"][0]["name"],"X")
        self.assertIn("(*原始注释*)",q.read_text(encoding="utf8"))
        self.assertEqual(self.call(A,q,view="signatures")["items"][0]["pin"]["type"],"INT")
        self.assertEqual(r["review"]["changedVariables"],1)
    def test_variables(self):
        p=self.make("VAR_GLOBAL RETAIN\nSpeed : INT := 2;\nBuf : ARRAY[0..2] OF WORD;\nEND_VAR")
        q,r=self.apply(p,[edit(2,"2;","3;"),edit(3,"0..2","0..5")])
        self.assertIn("RETAIN",q.read_text())
        self.assertIn("0..5",q.read_text())
    def test_xml(self):
        p=base.XML
        text=p.read_text(encoding="utf-8-sig")
        n=next(i for i,s in enumerate(text.splitlines(),1) if 'name="i_bWorkSensor"' in s)
        out,r=self.apply(p,[edit(n+2 if "<TypeName>" in text.splitlines()[n+1] else n+3,"BOOL","WORD")])
        self.assertEqual(r["xsd"],"valid")
        self.assertEqual(out.read_bytes().replace(b">WORD<",b">BOOL<"),p.read_bytes())
        self.call(P,p,edits=[edit(2,"Project","Invalid")],fail=True)
    def test_module(self):
        a="PROGRAM A\nX := TRUE;\nEND_PROGRAM"
        b="PROGRAM B\nX := FALSE;\nEND_PROGRAM"
        q,r=self.apply(self.make(a+"\n"+b),[edit(1,a,b),edit(4,b,a)])
        self.assertEqual(r["review"]["orderAfter"],["B","A"])
    def test_schedule(self):
        xml=base.XML.read_text(encoding="utf-8-sig").replace("<Instances />",
            '<Instances><Configuration name="Plant"><Resource name="R" resourceTypeName="Demo"><ProgramInstance name="I" typeName="PRG_CylDemo" evaluationOrder="1"/></Resource></Configuration></Instances>')
        p=self.make(xml,"schedule.xml")
        n=next(i for i,x in enumerate(xml.splitlines(),1) if "evaluationOrder" in x)
        q,r=self.apply(p,[edit(n,'evaluationOrder="1"','evaluationOrder="2"')])
        self.assertEqual(self.call(A,q,view="schedule")["items"][0]["evaluationOrder"],2)
    def test_drift(self):
        p=self.make("PROGRAM A\nX := FALSE;\nEND_PROGRAM")
        e=[edit(2,"FALSE","TRUE")]
        plan=self.call(P,p,edits=e)
        p.write_text("PROGRAM A\nY := FALSE;\nEND_PROGRAM")
        self.call(S,p,edits=e,planFingerprint=plan["planFingerprint"],fail=True)
    def test_branch_networks(self):
        p=self.make("DEVICE:60\n;MODULE:A\n;MODULE_TYPE:0\nLD X\nMPS\nAND Y\nOUT Z\nMPP\nANB S\nOUT T\nLD W\nSET R1\nEND", "A.mnm","utf-16")
        rows=self.call(A,p,view="networks")["items"]
        self.assertEqual([x["startLine"] for x in rows],[4,11])
        self.assertEqual([x["target"] for x in rows[0]["outputs"]],["Z","T"])
        q,r=self.apply(p,[edit(6,"AND Y","ANB Y"),edit(11,"LD W","LD R2\nOUT R4\nLD W")])
        self.assertEqual(r["review"]["after"]["networks"],3)
        self.assertEqual(self.call(A,q,view="logic")["items"][0]["condition"],"(X AND NOT Y)")
        for e in [edit(1,"60","61"),edit(13,"END",""),edit(6,"AND Y","BAD Y"),edit(8,"MPP","MPS")]:
            self.call(P,p,edits=[e],fail=True)

    def test_incomplete(self):
        p=self.make("DEVICE:60\n;MODULE:A\n;MODULE_TYPE:0\nLD X\nOUT Y\nEND","A.mnm","utf-16")
        self.call(P,p,edits=[edit(5,"OUT Y","")],fail=True)
    def test_mixed_st(self):
        p=self.make("DEVICE:60\n;MODULE:A\n;MODULE_TYPE:0\nLD X\nBOX_ST\n;Run := TRUE;\nLD Ready\nFBEXEC Motor Inst Speed Busy\nEND","A.mnm","utf-16")
        q,r=self.apply(p,[edit(6,"TRUE","FALSE"),edit(8,"Speed","Velocity")])
        self.assertEqual(self.call("kv_cross_reference",q,symbol="Velocity")["items"][0]["access"],"unknown")
        self.assertEqual(self.call("kv_cross_reference",q,symbol="Run")["items"][0]["access"],"write")

    @unittest.skipUnless(os.getenv("KV_ARCHIVE"),"requires native archive")
    def test_archive_networks(self):
        p=Path(os.environ["KV_ARCHIVE"])
        rows=self.call(A,p,view="networks",module="AXIS")["items"]
        self.assertEqual([n["startLine"] for n in rows],[4,9,14,16,18,20])
        self.assertEqual(rows[2]["calls"][0]["target"],"MC_Jog")
        q,r=self.apply(p.parent/"mnemonic"/"AXIS.mnm",[edit(4,"LD JogForwardRequest","LDB JogForwardRequest")])
        self.assertIn("NOT JogForwardRequest",self.call(A,q,view="logic")["items"][0]["condition"])

    def test_invalid(self):
        p=self.make("PROGRAM A\nX := X;\nEND_PROGRAM")
        for e in [[],[edit(1,"Y","Z")],[edit(2,"X","Y")],[edit(2,"X :=","A :="),edit(2,":=","=")],
                  [edit(2,"X := X;","X := ;")],[edit(3,"END_PROGRAM","")]]:
            self.call(P,p,edits=e,fail=True)
