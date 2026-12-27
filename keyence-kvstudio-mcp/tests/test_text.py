import hashlib,json,os,shutil,unittest
from pathlib import Path
import test_stdio as base

TOOL="kv_build_diagnostics"

class TextTests(unittest.TestCase):
    close,call,rpc,make=base.Tests.close,base.Tests.call,base.Tests.rpc,base.Tests.make

    def setUp(self):
        base.Tests.setUp(self)
        self.file=self.root/"output.txt"
        self.path=self.root/"tree.json"
        self.data=dict(origin="ProjectTreeView",closed=True,isolation="private_station",uiRestrictions=70,
            artifacts="build",nativeBuild="failed",dialogText=["转换失败。"])
        self.raw="转换结果 NG (错误数量:1  警告数量:0)\r\n  Demo(行:00001)(ST行: 0004)[错误214]：缺少变量\r\n"
        self.save(self.raw)
    def save(self,text):
        self.file.write_bytes(text.encode("utf-16"))
        self.data["diagnostics"]=dict(origin="private_native_text",file="output.txt",
            sha256=hashlib.sha256(self.file.read_bytes()).hexdigest().upper(),
            parsed=dict(success=True,passed=False,errorCount=1,warningCount=0),
            statistics=[],preview=[dict(module="Demo",rungLine=1,stLine=4,severity="error",code="214",message="缺少变量")],total=1)
        self.path.write_text(json.dumps(self.data),encoding="utf8")

    def test_position(self):
        r=self.call(TOOL,self.path)
        self.assertEqual(r["items"][0]["stLine"],4)
        self.assertEqual(r["nativeBuild"],"failed")
        self.assertIsNone(r["nextOffset"])
        self.call(TOOL,self.path,fingerprint="bad",fail=True)
    def test_invalid(self):
        self.call(TOOL,fail=True)
        self.call(TOOL,self.file,fail=True)
        for args in (dict(offset=-1),dict(limit=201),dict(inputPath="x")):
            self.call(TOOL,self.path,fail=True,**args)
    def test_malformed(self):
        for altered in (self.raw.replace("数量:1","数量:2"),self.raw+"unknown",self.raw*2,
                        self.raw.replace("NG","OK"),self.raw.replace("错误214","警告214"),self.raw.replace("缺少变量","其他")):
            self.save(altered)
            self.call(TOOL,self.path,fail=True)
    def test_raw(self):
        self.file.write_bytes(self.raw.encode("utf8"))
        self.call(TOOL,self.path,fail=True)
        self.file.unlink()
        self.call(TOOL,self.path,fail=True)
    def test_dialog(self):
        self.data["dialogText"]=["转换成功。"]
        self.save(self.raw)
        self.call(TOOL,self.path,fail=True)
    @unittest.skipUnless(os.getenv("KV_TEXT"),"requires 27-error native validate archive")
    def test_native(self):
        src=Path(os.environ["KV_TEXT"])
        shutil.copy(src,self.path)
        shutil.copytree(src.parent/"conversion",self.root/"conversion")
        shutil.copytree(src.parent/"mnemonic",self.root/"mnemonic")
        a=self.call(TOOL,self.path,limit=10)
        self.assertEqual((a["total"],a["errorCount"],a["nextOffset"]),(27,27,10))
        b=self.call(TOOL,self.path,offset=10,limit=20,fingerprint=a["fingerprint"])
        self.assertEqual(len(b["items"]),17)
        self.assertIsNone(b["nextOffset"])
        compare=lambda fail:self.call("kv_archive_compare",self.path,inputPath=str(self.path),fail=fail)
        self.assertEqual(compare(False)["oldEvidence"],"consistent_private_text")
        raw=self.root/"conversion/output.txt"
        raw.write_bytes(raw.read_bytes()+b"\x20\x00")
        compare(True)
        self.call(TOOL,self.path,fail=True)
        raw.unlink()
        self.call(TOOL,self.path,fail=True)
        data=json.loads(self.path.read_bytes())
        del data["conversionSha256"]
        self.path.write_text(json.dumps(data),encoding="utf8")
        compare(True)
