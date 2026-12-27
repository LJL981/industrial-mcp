"""Offline v0.6 checks. No native actions are started by this suite."""
import unittest
import os
import time
import test_stdio as base

P, A, R = "kv_change_preview", "kv_program_analyze", "kv_cross_reference"

class ReleaseTests(unittest.TestCase):
    setUp, close = base.Tests.setUp, base.Tests.close
    call, rpc, make = base.Tests.call, base.Tests.rpc, base.Tests.make

    def variables(self, address="CM700"):
        header = "模块名\t变量名\t数据类型\t分配目标\t值\t保持\t常数\tOPC UA\t" + "\t".join("注释 "+str(i) for i in range(1,9))
        row = ["全局","Data[1].Ready","BOOL",address,"","FALSE","FALSE","非公开","开关"]+[""]*7
        local = ["A","Signal","BOOL","","","FALSE","FALSE",""]+[""]*8
        return self.make(header+"\n"+"\t".join(row)+"\n"+"\t".join(local)+"\n","vars.txt","utf-16")

    def test_native_table(self):
        p = self.make("DEVICE:60\n;MODULE:A\n;MODULE_TYPE:0\nLD Data[#1].Ready\nOUT Signal","A.mnm","utf-16")
        opts = dict(declarationPaths=[str(self.variables())])
        first = self.call(R,p,**opts)
        self.assertEqual(first["unresolvedSymbols"],0)
        self.assertEqual(first["items"][0]["address"],"CM700")
        self.assertEqual(first["items"][1]["scope"],"A")
        again = self.call(R,p,**opts)
        self.assertEqual(again["tableCacheHits"],1)
        self.assertEqual(first["items"],again["items"])
        self.variables("CM701")
        self.call(R,p,fingerprint=first["fingerprint"],fail=True,**opts)
        self.assertEqual(self.call(R,p,**opts)["items"][0]["address"],"CM701")

    def test_bad_table(self):
        p = self.variables()
        p.write_text(p.read_text(encoding="utf16").replace("注释 8","其他"),encoding="utf16")
        self.call(A,p,fail=True)

    def test_batch(self):
        batch = self.call("kv_batch_start",paths=[str(base.DEMO),str(self.root/"missing.st"),str(self.variables())])
        for _ in range(50):
            r = self.call("kv_batch_result",batchId=batch["batchId"])
            if r["state"]!="running":break
            time.sleep(.04)
        self.assertEqual((r["state"],r["completed"],r["failures"]),("completed_with_errors",3,1))
        self.assertEqual(r["items"][2]["variables"],2)
        self.call("kv_batch_cancel",batchId="invalid",fail=True)
        self.call("kv_batch_start",paths=[str(base.DEMO)]*2,fail=True)

    def test_private_policy(self):
        for mode in ("screenshot","audit"):
            error=self.call("kv_native_start",base.DEMO,artifacts=mode,isolation="private",fingerprint="invalid",fail=True)
            self.assertIn("严格隔离",error["error"])
        error=self.call("kv_change_start",base.DEMO,inputPath=str(base.DEMO),isolation="private",planFingerprint="bad",fail=True)
        self.assertIn("严格隔离",error["error"])
        self.call("kv_native_start",base.DEMO,isolation="fallback",fingerprint="bad",fail=True)

    def test_policy_cannot_be_relaxed(self):
        from unittest.mock import patch
        with patch.dict(os.environ,KV_REQUIRE_PRIVATE_STATION="1"):
            other=base.Tests()
            try:
                other.setUp()
                self.assertTrue(other.call("kv_status")["privateStationOnly"])
                err=other.call("kv_native_start",base.DEMO,artifacts="audit",isolation="standard",fingerprint="invalid",fail=True)
                self.assertIn("严格隔离",err["error"])
            finally:
                other.doCleanups()

    def test_shared_default_denied(self):
        for mode in ["audit","screenshot"]:
            r=self.call("kv_native_start",base.DEMO,artifacts=mode,fingerprint="bad",isolation="standard",fail=True)
            self.assertIn("严格隔离",r["error"])
    def test_no_import_bypass(self):
        for mode in ["import","verify","change"]:
            self.call("kv_native_start",base.DEMO,artifacts=mode,fingerprint="bad",fail=True)
        self.call(P,base.DEMO,inputPath=str(base.DEMO),fail=True)

    @unittest.skipUnless(base.SAMPLE,"sample KPR")
    def test_preview(self):
        f = self.make("VAR_GLOBAL\nTestFlag : BOOL;\nEND_VAR")
        a = self.call(P,base.SAMPLE,inputPath=str(f))
        self.assertEqual(a["additions"][0]["name"],"TestFlag")
        f.write_text("VAR_GLOBAL\nOtherFlag : BOOL;\nEND_VAR",encoding="utf8")
        self.call("kv_change_start",base.SAMPLE,inputPath=str(f),planFingerprint=a["planFingerprint"],fail=True)
        f.write_text("VAR_GLOBAL\nOtherFlag AT MR100 : BOOL;\nEND_VAR",encoding="utf8")
        self.call(P,base.SAMPLE,inputPath=str(f),fail=True)

if __name__=="__main__":unittest.main()
