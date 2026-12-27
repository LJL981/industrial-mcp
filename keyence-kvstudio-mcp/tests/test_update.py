"""MCP compare/replace preflight. None of these tests opens KV STUDIO."""
import unittest
import test_stdio as base

P, S = "kv_change_preview", "kv_change_start"
old = "PROGRAM Example\nVAR\nReady : BOOL;\nEND_VAR\nReady := TRUE;\nEND_PROGRAM"
new = old.replace("BOOL","INT").replace("TRUE","1")
fb = "FUNCTION_BLOCK DemoBlock\nVAR\nFlag : BOOL;\nEND_VAR\nFlag := NOT Flag;\nEND_FUNCTION_BLOCK"
glob = "VAR_GLOBAL\nRate : INT;\nEND_VAR"

@unittest.skipUnless(base.SAMPLE,"requires KV-X520 sample")
class Updates(unittest.TestCase):
    setUp, close = base.Tests.setUp, base.Tests.close
    call, rpc, make = base.Tests.call, base.Tests.rpc, base.Tests.make

    def args(self,a,b):
        return dict(baselinePath=str(self.make(a,"old.st")),inputPath=str(self.make(b,"new.st")))

    def test_program_diff(self):
        r=self.call(P,base.SAMPLE,**self.args(old,new))
        self.assertFalse(r["baselineVerified"])
        self.assertEqual(r["mode"],"compare_replace")
        self.assertEqual(r["diff"]["modules"][0]["before"],"Ready := TRUE;")
        self.assertEqual(r["diff"]["variables"],[dict(name="Ready",scope="Example",before="BOOL",after="INT")])

    def test_fb_diff(self):
        r=self.call(P,base.SAMPLE,**self.args(fb,fb.replace("NOT Flag","FALSE")))
        self.assertEqual(r["diff"]["modules"][0]["kind"],"function_block")
        self.assertFalse(r["diff"]["variables"])

    def test_global_diff(self):
        r=self.call(P,base.SAMPLE,**self.args(glob,glob.replace("INT","DINT")))
        self.assertEqual(r["diff"]["variables"][0]["scope"],"")
        self.assertFalse(r["diff"]["modules"])

    def test_old_fingerprint(self):
        args=self.args(old,new)
        r=self.call(P,base.SAMPLE,**args)
        self.make(old.replace("TRUE","FALSE"),"old.st")
        self.call(S,base.SAMPLE,**args,planFingerprint=r["planFingerprint"],fail=True)
        self.call(S,base.SAMPLE,inputPath=args["inputPath"],planFingerprint=r["planFingerprint"],fail=True)

    def test_boundaries(self):
        for a,b in [(old,old),(old.replace("VAR\n","VAR_TEMP\n"),new.replace("VAR\n","VAR_TEMP\n")),(old,new.replace("Example","Other")),(old,new.replace("Ready","Test")),
                    (old,new.replace("END_VAR","Other : BOOL;\nEND_VAR")),(old,fb),
                    (glob+"\n"+old,glob.replace("INT","DINT")+"\n"+new),
                    (fb.replace("VAR\n","VAR_INPUT\n"),fb.replace("VAR\n","VAR_INPUT\n").replace("NOT Flag","TRUE")),
                    (glob.replace("Rate","_Reserved"),glob.replace("Rate","_Reserved").replace("INT","UINT"))]:
            with self.subTest(a=a,b=b): self.call(P,base.SAMPLE,**self.args(a,b),fail=True)

    def test_limit(self):
        a="VAR_GLOBAL\n"+"".join(f"Flag{i} : BOOL;\n" for i in range(9))+"END_VAR"
        self.call(P,base.SAMPLE,**self.args(a,a.replace("BOOL","INT")),fail=True)

    def test_private(self):
        args=self.args(old,new)
        r=self.call(P,base.SAMPLE,**args)
        self.call(S,base.SAMPLE,**args,planFingerprint=r["planFingerprint"],isolation="private",fail=True)
