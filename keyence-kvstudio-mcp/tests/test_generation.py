"""Only preview and refusal tests here. No IDE startup."""
import os,unittest
from pathlib import Path
import test_stdio as base
from generation import package

P,G="kv_project_preview","kv_project_generate"

class Contract(unittest.TestCase):
    setUp,close,call,rpc,make=base.Tests.setUp,base.Tests.close,base.Tests.call,base.Tests.rpc,base.Tests.make
    def test_schema(self):
        tools={t["name"]:t for t in self.rpc("tools/list")["result"]["tools"]}
        self.assertEqual(set(tools[G]["inputSchema"]["required"]),{"path","inputPath","planFingerprint"})
        self.assertFalse(tools[G]["annotations"]["readOnlyHint"])
        self.assertTrue(tools[P]["annotations"]["readOnlyHint"])
        self.call(G,base.DEMO,inputPath=str(base.DEMO),planFingerprint="bad",fail=True)
        self.call(P,base.DEMO,inputPath=str(base.DEMO),isolation="standard",fail=True)

@unittest.skipUnless(os.getenv("KV_GOOD"),"requires X520 generation template")
class Preview(unittest.TestCase):
    setUp,close,call,rpc,make=base.Tests.setUp,base.Tests.close,base.Tests.call,base.Tests.rpc,base.Tests.make
    def setUp(self):
        base.Tests.setUp(self)
        self.template=os.environ["KV_GOOD"]
        self.src=self.make(package(),"batch.st")
    def test_large(self):
        a=self.call(P,self.template,inputPath=str(self.src))
        self.assertEqual((a["programs"],a["functionBlocks"],a["structures"],a["variables"]),(21,5,3,319))
        self.assertEqual(a["nativeBuild"],"not_run")
        self.assertEqual(a["xsd"],"valid")
        self.assertEqual(a["planFingerprint"],self.call(P,self.template,inputPath=str(self.src))["planFingerprint"])
    def test_binding(self):
        a=self.call(P,self.template,inputPath=str(self.src))
        self.src.write_text(package(delta=1),encoding="utf8")
        self.call(G,self.template,inputPath=str(self.src),planFingerprint=a["planFingerprint"],fail=True)
        self.call(G,self.template,inputPath=str(self.src),fail=True)
    def test_reject(self):
        for text in ("PROGRAM Bad\nVAR\nA : BOOL;\nEND_VAR","VAR_GLOBAL\nX : INT;\nEND_VAR",
                     "PROGRAM _Bad\nX := TRUE;\nEND_PROGRAM",package()+package()):
            self.src.write_text(text,encoding="utf8")
            self.call(P,self.template,inputPath=str(self.src),fail=True)
        self.call(P,self.template,inputPath=str(base.XML),fail=True)
    def test_decl_scope(self):
        f=self.make("PROGRAM P1\nVAR_TEMP\nReady : BOOL;\nEND_VAR\nReady := TRUE;\nEND_PROGRAM","temp.st")
        self.call(P,self.template,inputPath=str(f),fail=True)

    def test_old_archive(self):
        if not os.getenv("KV_PRE"):self.skipTest("no verify archive")
        self.call(P,self.template,inputPath=str(self.src),previousPath=os.environ["KV_PRE"],fail=True)
    @unittest.skipUnless(os.getenv("KV_CREATED"),"generated archive")
    def test_rebuild(self):
        previous=os.environ["KV_CREATED"]
        self.call(P,self.template,inputPath=str(self.src),previousPath=previous,fail=True)
        self.src.write_text(package(delta=1),encoding="utf8")
        a=self.call(P,self.template,inputPath=str(self.src),previousPath=previous)
        self.assertEqual(a["mode"],"regenerate")
        self.assertEqual(a["changes"],125)
        self.assertEqual(sum(d["target"].startswith("variable/") for d in a["diff"]),100)
        self.call(G,self.template,inputPath=str(self.src),planFingerprint=a["planFingerprint"],fail=True)
