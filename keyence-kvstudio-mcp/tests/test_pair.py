"""Replay a local private validate archive in a disposable folder."""
import hashlib, json, os, shutil, unittest
from pathlib import Path
import test_stdio as base

@unittest.skipUnless(os.getenv("KV_PAIR"),"requires a 0.9.4 validate archive")
class Evidence(unittest.TestCase):
    close, call, rpc, make = base.Tests.close, base.Tests.call, base.Tests.rpc, base.Tests.make
    def setUp(self):
        base.Tests.setUp(self)
        src=Path(os.environ["KV_PAIR"])
        self.path=self.root/"tree.json"
        self.report=self.root/"conversion/report.json"
        self.report.parent.mkdir()
        shutil.copytree(src.parent/"mnemonic", self.root/"mnemonic")
        shutil.copy(src.parent/"conversion/report.json",self.report)
        self.t=json.loads(src.read_bytes())
        self.r=json.loads(self.report.read_bytes())

    def check(self,fail=True,rehash=False):
        if rehash:
            self.report.write_text(json.dumps(self.r),encoding="utf8")
            self.t["conversionSha256"]=hashlib.sha256(self.report.read_bytes()).hexdigest().upper()
        self.path.write_text(json.dumps(self.t),encoding="utf8")
        return self.call("kv_archive_compare",self.path,inputPath=str(self.path),fail=fail)

    def test_ok(self):
        a=self.check(False)
        self.assertEqual((a["oldEvidence"],a["newEvidence"]),("consistent_private_dialog",)*2)
        self.assertEqual(a["oldBuild"],self.t["nativeBuild"])
    def test_missing(self):
        self.report.unlink()
        self.check()
    def test_bytes(self):
        self.report.write_bytes(self.report.read_bytes()+b" ")
        self.check()
    def test_status(self):
        self.t["nativeBuild"]="failed" if self.t["nativeBuild"]=="passed" else "passed"
        self.check()
    def test_dialog(self):
        self.t["dialogText"]=self.r["dialogText"]=["转换成功。","转换失败。"]
        self.check(rehash=True)
    def test_station(self):
        self.t["conversionDesktop"]=self.r["desktop"]=self.t["desktop"]
        self.check(rehash=True)
    def test_version(self):
        self.r["version"]="other"
        self.check(rehash=True)
    def test_tree(self):
        self.r["nodes"][0]["name"]+="x"
        self.check(rehash=True)
    def test_legacy(self):
        del self.t["conversionSha256"]
        self.report.unlink()
        self.assertEqual(self.check(False)["oldEvidence"],"unverified")
