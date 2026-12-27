import importlib.util, unittest, sys
from pathlib import Path
from unittest.mock import patch
spec=importlib.util.spec_from_file_location("guest_probe",Path(__file__).resolve().parents[1]/"scripts/guest_probe.py")
g=importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)

class GuestTests(unittest.TestCase):
    healthy=dict(vm=True,console=True,single=True,offline=True,noSerial=True,noUsb=True,idle=True)
    def test_required(self):
        g.guard(self.healthy)
        for key in self.healthy:
            for value in (False,1,None,"true"):
                with self.subTest(key=key,value=value),self.assertRaises(RuntimeError):
                    g.guard({**self.healthy,key:value})
            with self.assertRaises(RuntimeError):
                g.guard({k:v for k,v in self.healthy.items() if k!=key})

    def check(self,flags,facts,code):
        with patch.object(g,"facts",return_value=facts),patch.object(sys,"argv",["guest_probe"]+flags),patch("builtins.print"),patch.object(g.subprocess,"Popen") as start:
            self.assertEqual(g.main(),code)
            start.assert_not_called()

    def test_check_only(self):
        self.check([],self.healthy,0)
    def test_no_opt_in(self):
        self.check(["guest-audit"],self.healthy,1)
    def test_host_block(self):
        self.check(["guest-audit","--dedicated-offline-vm"],dict(self.healthy,vm=False),1)
