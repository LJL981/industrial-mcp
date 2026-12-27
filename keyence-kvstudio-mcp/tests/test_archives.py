import os, unittest
import test_stdio as base
C="kv_archive_compare"
@unittest.skipUnless(os.getenv("KV_PRE") and os.getenv("KV_POST"),"archived update sample")
class Archives(unittest.TestCase):
    setUp, close = base.Tests.setUp, base.Tests.close
    call, rpc, make = base.Tests.call, base.Tests.rpc, base.Tests.make
    def test_identical(self):
        p=os.environ["KV_PRE"]
        row=self.call(C,p,inputPath=p)
        self.assertTrue(row["treeUnchanged"] and row["variableTableHashEqual"])
        self.assertEqual(row["total"],0)
    def test_changed(self):
        a,b=os.environ["KV_PRE"],os.environ["KV_POST"]
        row=self.call(C,a,inputPath=b,limit=1)
        self.assertEqual(row["changedModules"],2)
        self.assertEqual(row["nextOffset"],1)
        self.assertFalse(row["variableTableHashEqual"])
        r=self.call(C,a,inputPath=b,offset=2,fingerprint=row["fingerprint"])
        self.assertEqual(r["items"][0]["after"]["type"],"INT")
        self.call(C,b,inputPath=a,fingerprint=row["fingerprint"],fail=True)
    def test_missing(self):
        self.call(C,base.DEMO,inputPath=os.environ["KV_POST"],fail=True)
