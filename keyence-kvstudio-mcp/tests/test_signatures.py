"""Signature provenance, conflicts and cross-reference checks against MCP stdio."""
import unittest, os
import test_stdio as base

A, R = "kv_program_analyze", "kv_cross_reference"
SYSTEM = dict(systemFbPaths=[str(base.HERE/"iec_timers.st")])

class Signatures(unittest.TestCase):
    setUp, close = base.Tests.setUp, base.Tests.close
    call, rpc, make = base.Tests.call, base.Tests.rpc, base.Tests.make

    def sig(self, path, **opts):
        return self.call(A,path,view="signatures",**opts)

    def test_orders(self):
        p=self.make("FUNCTION_BLOCK F\nVAR_OUTPUT\nY : INT;\nEND_VAR\nVAR_IN_OUT\nX : BOOL;\nEND_VAR\nVAR_INPUT\nA : TIME;\nEND_VAR\nVAR\nTmp : BOOL;\nEND_VAR\nY := 1;\nEND_FUNCTION_BLOCK")
        pins=[r["pin"] for r in self.sig(p)["items"]]
        self.assertEqual([(i["order"],i["direction"],i["name"]) for i in pins],[(0,"output","Y"),(1,"in_out","X"),(2,"input","A")])
        self.assertEqual(self.sig(p,query="X")["total"],1)

    def test_xml(self):
        rows=self.sig(base.XML,module="FB_CylDemo",fbPins={"FB_CylDemo":["o_bAtHome"]})["items"]
        self.assertEqual([r["pin"]["order"] for r in rows],list(range(11)))
        self.assertEqual([r["pin"]["name"] for r in rows[:2]],["EN","ENO"])
        self.assertEqual(rows[8]["visiblePosition"],1)
        self.assertIsNone(rows[0]["visiblePosition"])
        self.sig(self.make(base.XML.read_text(encoding="utf-8-sig").replace('orderWithinParamSet="1"','orderWithinParamSet="0"'),"dup.xml"),fail=True)

    def test_source(self):
        r=self.sig(base.DEMO,module="TON")
        self.assertEqual(r["items"][0]["source"],"unresolved")
        self.sig(base.DEMO,**SYSTEM,fingerprint=r["fingerprint"],fail=True)
        r=self.sig(base.DEMO,**SYSTEM,module="ton")
        self.assertEqual((r["modules"],r["total"],r["items"][0]["calls"]),(2,4,2))
        self.assertEqual(r["items"][0]["source"],"system_supplied")
        self.assertEqual(r["variables"],self.sig(base.DEMO)["variables"])
        calls=self.call("kv_call_graph",base.DEMO,query="TON",**SYSTEM)["items"]
        self.assertEqual([x["signatureSource"] for x in calls],["system_supplied"]*2)

    def test_ambiguity(self):
        self.sig(base.DEMO,systemFbPaths=[str(base.XML)],fail=True)
        self.sig(base.DEMO,systemFbPaths=[],fail=True)
        self.sig(base.DEMO,systemFbPaths=[str(self.make("PROGRAM P\nX := TRUE;\nEND_PROGRAM"))],fail=True)
        self.sig(base.DEMO,systemFbPaths=[str(self.make("x","invalid.txt"))],fail=True)

    def test_system_crossref(self):
        rows=self.call(R,base.DEMO,fbType="ton",parameter="pt",**SYSTEM)["items"]
        self.assertEqual(len(rows),2)
        for row in rows:
            self.assertEqual((row["formal"]["type"],row["access"]),("TIME","read"))
        self.assertEqual(self.call(R,base.DEMO,fbType="TON")["total"],0)

    def test_conflict(self):
        p=self.make("PROGRAM P\nVAR\nInst : TON;\nEND_VAR\nInst(IN := A, in := B, mystery := C, Q := TRUE);\nEND_PROGRAM")
        r=self.call(R,p,**SYSTEM)
        self.assertEqual((r["unknownAccess"],r["issueCount"]),(3,4))

    def test_positional(self):
        p=self.make("PROGRAM P\nVAR\nInst : TON;\nEND_VAR\nInst(A, B);\nEND_PROGRAM")
        self.assertEqual(self.call(R,p,**SYSTEM)["unknownAccess"],2)

    def test_type_review(self):
        p=self.make("PROGRAM P\nVAR\nInst : TON;\nDuration : BOOL;\nEND_VAR\nInst(PT := Duration);\nEND_PROGRAM")
        self.assertEqual(self.call(A,p,view="diagnostics",**SYSTEM)["total"],1)

    def test_mnm(self):
        p=self.make("DEVICE:60\n;MODULE:A\n;MODULE_TYPE:0\nLD S\nFBEXEC TON Tm Delay Elapsed","A.mnm","utf-16")
        self.assertEqual(self.call(R,p,**SYSTEM)["unknownAccess"],2)
        opts=dict(**SYSTEM,fbPins={"TON":["PT","ET"]})
        self.assertEqual(self.call(R,p,**opts,access="write")["items"][0]["formal"]["name"],"ET")
        f=self.make("VAR_GLOBAL\nTm : TOF;\nEND_VAR")
        self.assertEqual(self.call(R,p,**opts,declarationPaths=[str(f)])["unknownAccess"],2)

    @unittest.skipUnless(os.getenv("KV_ARCHIVE"),"optional native archive")
    def test_archive_timer(self):
        r=self.call(A,os.environ["KV_ARCHIVE"],view="interfaces",**SYSTEM,query="TON",fbPins={"TON":["PT","ET"]})
        self.assertTrue(r["items"])
        self.assertTrue(all(x["boundCalls"]==x["calls"] for x in r["items"] if x["target"]=="TON" and x["arity"]==2))
