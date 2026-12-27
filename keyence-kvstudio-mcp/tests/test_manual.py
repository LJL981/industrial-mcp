"""Local reference matching, offline only. Opt in on a KV STUDIO 12 CN installation."""
import os, unittest
import test_stdio as base

A, R, C = "kv_program_analyze", "kv_cross_reference", "kv_call_graph"
CPU = "KV-X520"

@unittest.skipUnless(os.getenv("KV_MANUAL_TEST"), "requires installed Simplified Chinese KV12 reference")
class ManualTests(unittest.TestCase):
    setUp, close = base.Tests.setUp, base.Tests.close
    call, rpc, make = base.Tests.call, base.Tests.rpc, base.Tests.make

    def mnm(self, body):
        return self.make("DEVICE:60\n;MODULE:A\n;MODULE_TYPE:0\nLD X\n"+body, "A.mnm", "utf-16")

    def test_catalog(self):
        r=self.call(A,base.DEMO,manualCpu=CPU,view="signatures",limit=120)
        rows=[x for x in r["items"] if x["source"]=="kv12_manual"]
        self.assertEqual(len(rows),81)
        self.assertEqual(sum(i["visiblePosition"]!=None for i in rows),63)
        self.assertEqual(len(set(i["target"] for i in rows)),9)
        self.assertTrue(all(i["manualAnchor"]=="TOC_"+i["target"] for i in rows))
        jog={i["pin"]["name"]:i for i in rows if i["target"]=="MC_Jog"}
        self.assertIsNone(jog["JogForward"]["visiblePosition"])
        self.assertIsNone(jog["Done"]["visiblePosition"])
        self.assertEqual(jog["Axis"]["visiblePosition"],1)
        self.assertEqual(jog["Fast"]["visiblePosition"],3)
        self.assertEqual(jog["Jerk"]["pin"]["type"],"UINT")
        self.call(A,base.DEMO,manualCpu="KV-X310",fingerprint=r["fingerprint"],fail=True)
        self.call(A,base.DEMO,fingerprint=r["fingerprint"],fail=True)

    def test_conflict(self):
        for extra in [dict(fbPins={"TON":["PT","ET"]}),dict(systemFbPaths=[str(base.HERE/"iec_timers.st")]),
                      dict(declarationPaths=[str(base.HERE/"iec_timers.st")])]:
            self.call(A,base.DEMO,manualCpu=CPU,fail=True,**extra)
        self.call(A,base.DEMO,manualCpu="KV-8000",fail=True)
        self.call(A,base.DEMO,manualCpu="KV-X520 ",fail=True)

    def test_ethercat(self):
        p=self.mnm("FBEAND EC_CoE_SDORead Inst Node Idx Sub Flag Timeout Buffer Size Busy Fault Code")
        rows=self.call(R,p,manualCpu=CPU,fbType="EC_CoE_SDORead")["items"]
        self.assertEqual([x["access"] for x in rows],["read"]*5+["read_write"]+["write"]*4)
        self.assertEqual(rows[5]["parameter"],"Dst")
        self.assertIsNone(rows[5]["formal"]["type"])
        self.assertEqual(rows[6]["parameter"],"ByteSize")
        self.assertTrue(all(x["evidence"]=="manual_ld" for x in rows))

    def test_literals_and_arity(self):
        p=self.mnm("FBEXEC MC_Power Power Axis Busy Err Code\nFBEXEC TON Inst TimeVar ???")
        self.assertEqual(self.call(R,p)["unknownAccess"],5)
        self.assertEqual(self.call(R,p,manualCpu=CPU)["unknownAccess"],0)
        p=self.mnm("FBEXEC MC_Power Power Axis Busy Err")
        self.assertEqual(self.call(R,p,manualCpu=CPU)["unknownAccess"],3)
        self.assertIsNone(self.call(C,p,manualCpu=CPU)["items"][0]["pins"])

    def test_function_mapping(self):
        p=self.mnm("FUN SplitN Count Source Delimiter Data")
        self.call(R,p,funLayout="result_first",fail=True)
        r=self.call(R,p,funLayout="result_first",manualCpu=CPU)
        self.assertEqual([i["access"] for i in r["items"][1:]],["write","read","read","read_write"])
        self.assertEqual(r["items"][-1]["formal"]["name"],"StrAry")
        self.call(R,p,manualCpu=CPU,fingerprint=r["fingerprint"],fail=True)
    def test_named(self):
        p=self.make("PROGRAM P\nVAR\nInst : MC_Power;\nEND_VAR\nInst(Enable := Ready, Status => Active);\nEND_PROGRAM")
        rows=self.call(R,p,manualCpu=CPU,fbType="MC_Power")["items"]
        self.assertEqual([x["access"] for x in rows],["read","write"])

    @unittest.skipUnless(os.getenv("KV_CAM"),"requires KV-X310 sample")
    def test_cam_cpu(self):
        path=os.environ["KV_CAM"]
        self.call(A,path,manualCpu=CPU,fail=True)
        r=self.call(A,path,manualCpu="KV-X310",view="signatures",module="MC_Power")
        self.assertEqual((r["observedCpu"],r["total"]),("KV-X310",6))

    @unittest.skipUnless(os.getenv("KV_ARCHIVE"),"requires KV-X520 archive")
    def test_archive(self):
        path=os.environ["KV_ARCHIVE"]
        self.call(A,path,manualCpu="KV-X310",fail=True)
        r=self.call(A,path,manualCpu=CPU,view="interfaces",limit=120)
        self.assertEqual(r["observedCpu"],CPU)
        explicit=self.call(R,path,manualCpu=CPU,funLayout="result_first",access="unknown")
        self.assertEqual(explicit["unknownAccess"],32)
        self.assertEqual(self.call(A,path)["unknownAccess"]-r["unknownAccess"],141)
        self.assertTrue(all(x["pin"] and x["calls"]==x["boundCalls"] for x in r["items"]))
        d=self.call(A,path,manualCpu=CPU,view="diagnostics",query="STRING[*]")
        self.assertEqual(d["total"],0)
