"""V0.9.87 offline engineering and isolation controls."""
import unittest
from unittest.mock import patch
import struct
import gt_builder as b
import gt_background as bg
from gt_acceptance import evaluate,preflight,confirm_assets
from gt_native87 import library_bytes,parse_library
from gt_maintenance import ProtectedImage,protected_images,asset_report,bitmap_bytes
from gt_migration import evidence


def plan(items,series=2000,**kwargs):
    model,width,height,font=("GT25**-W",800,480,"轮廓黑体") if series==2000 else ("GT37**-WX",1280,800,"UD黑体")
    return b.compile_plan(b.Plan(series=series,model=model,width=width,height=height,font=font,plc="iQ-F",
                 pages=[dict(screen="B-1",items=items),*kwargs.pop("more",[])],**kwargs))


def switch(**overrides):
    return dict(dict(kind="开关",action="置位",device="M12",x=20,y=40),**overrides)


class V0987(unittest.TestCase):
    def test_action_matrix(self):
        for n in b.ACTIONS:
            self.assertEqual(plan([switch(action=n)]).pages[0].items[0].kind,"位开关")
        self.assertEqual(plan([switch(action="字写入",device="D2",value=22)]).pages[0].items[0].kind,"字开关")
        self.assertEqual(plan([switch(action="切页",device="",target="B-1")]).pages[0].items[0].kind,"画面切换开关")
        for change in [dict(action=None),dict(action="复合"),dict(action="字写入"),dict(device="X10"),
                       dict(visible_when_on="M1",visible_when_off="M2"),dict(unhandled=True),
                       dict(enabled_when_off="X8"),dict(display_level=16),dict(device="D1")]:
            with self.assertRaises(ValueError):plan([switch(**change)])

    def test_window_bounds(self):
        win=dict(screen="W-1",width=128,height=80,items=[switch()])
        call=dict(kind="画面调用",x=672,y=400,target="W-1")
        for items in ([call,call],[dict(call,x=673)],[dict(call,target="B-1")],[dict(call,width=24,height=24)]):
            with self.assertRaises(ValueError):plan(items,more=[win])
        p=plan([call],more=[win])
        self.assertEqual(preflight(p)["capabilities"][0]["native_command"],870)
        row=dict(screen="B-1",row=1,id="",kind="画面调用",fields=dict(X坐标=672,Y坐标=400,宽度=1,高度=1,画面种类="窗口画面",画面编号="1"))
        p.pages[1].items=[b.Item(kind="矩形",x=0,y=0,width=10,height=10)]
        member=dict(screen="W-1",row=2,id="",kind="矩形",fields=dict(X坐标=0,Y坐标=0,宽度=10,高度=10))
        self.assertEqual(b.verify(p,[row,member])["matches"][0]["box"][-2:],[1,1])

    def test_library_roundtrip(self):
        g=b.Group(number=1,title="共享",records=[dict(number=1,texts=["运行","Run"]),dict(number=2,texts=["停止",""])])
        for s in (2000,3000):
            a=library_bytes(s,g)
            self.assertEqual(parse_library(a,s,g)[1]["texts"][1],"")
            other=g.model_copy(deep=True)
            other.records[1].texts[1]="Stop"
            with self.assertRaises(ValueError):parse_library(a,s,other)
        ref=dict(kind="注释显示",group=1,comment=2,x=20,y=20)
        plan([ref,dict(ref,x=180)],groups=[g])
        for gs in [[g,g],[]]:
            with self.assertRaises(ValueError):plan([ref],groups=gs)
        for rows in [[(2,["一"]),(2,["二"])],[(1,["一","A"]),(2,["二"])],[(2,['"'])]]:
            with self.assertRaises(ValueError):
                plan([ref],groups=[dict(number=1,title="组",records=[dict(number=n,texts=t) for n,t in rows])])

    def test_binding_and_acceptance(self):
        p=plan([switch(lamp_device="M13",visible_when_off="M14",enabled_when_off="M15",display_level=1)],3000)
        f={"监视软元件":"M12","指示灯功能":"位的ON/OFF","指示灯功能软元件":"M13","显示/隐藏":"有",
           "显示/隐藏控制触发":"OFF中显示","显示/隐藏软元件":"M14","显示/动作触发类型":"OFF中","显示/动作触发软元件":"M15",
           "安全(显示)":"1","字体":"UD黑体","子记录":[{"字体":"UD黑体"}],"X坐标":20,"Y坐标":40,"宽度":80,"高度":40}
        r=dict(screen="B-1",row=2,kind="位开关",id="10001",action="置位 M12",devices=["M12","M13","M14","M15"],fields=f)
        b.verify(p,[r])
        for k,h in [("显示/隐藏软元件","显示/动作触发软元件"),("指示灯功能软元件","监视软元件")]:
            with self.assertRaises(ValueError):b.verify(p,[dict(r,fields={**f,k:f[h],h:f[k]})])
        def verdict():
            return evaluate(p,[r],dict(errors=0,warnings=0),dict(plc="MELSEC iQ-F",interface="以太网"),evidence([r]))
        self.assertFalse(verdict()["delivery_ready"])
        self.assertEqual([i["state"] for i in verdict()["unresolved"]],[0,1])
        p.requirements.outline=False
        self.assertTrue(verdict()["delivery_ready"])
        p.requirements.station=1
        self.assertFalse(verdict()["evidence_complete"])
        f["安全(显示)"]="2"
        self.assertEqual(verdict()["verification"],"blocked")

    def test_image_identity(self):
        a=dict(screen="B-1",kind="位图",rect=[10,10,16,16],sha256="a"*64)
        expected=ProtectedImage(**a)
        protected_images([a],[expected])
        for assets in [[],[a,a],[dict(a,sha256="b"*64)]]:
            with self.assertRaises(ValueError):protected_images(assets,[expected])
        diff=asset_report([a],[],4000,3900)
        self.assertIsNone(diff["resource_released"])
        self.assertEqual(len(diff["removed_instances"]),1)
        pending=dict(screen="B-1",box=a["rect"],field="native_bitmap_digest",source="f"*64,expected=a["sha256"])
        result=dict(unresolved=[pending],native_passed=True)
        confirm_assets(result,[a])
        self.assertTrue(result["delivery_ready"])

    def test_bitmap_record_boundary(self):
        raw=bytes(90)+b"Z"*128+bytes(8)+struct.pack("<I",14)+bytes(1024)
        self.assertEqual(bitmap_bytes(raw,0,16,16),b"Z"*128)
        with self.assertRaises(ValueError):bitmap_bytes(bytes(900),0,16,16)

    def test_never_use_input_desktop(self):
        with patch.dict(bg.os.environ,GT_MCP_STATION="GTMCP_test"),patch.object(bg,"location",return_value=("WinSta0","GTMCP_test")),patch.object(bg,"_protected_desktop",return_value=True),patch.object(bg,"non_input_desktop",return_value=False):
            for arg in (False,True):
                with self.assertRaises(RuntimeError):bg.require_private(arg)

    def test_anonymous_drawings_keep_order(self):
        from gt_identity import verify_layout
        a=dict(id="",kind="文本",screen="B-1",fields={"文本(中)":"原文"})
        b=dict(a,fields={"文本(中)":"其他"})
        self.assertEqual(verify_layout([a,b],[a,b],{},drawings_only=True)["controls"],0)
        for left,right in (([a,b],[b,a]),([a],[b]),([a],[])):
            with self.assertRaises(ValueError):verify_layout(left,right,{},drawings_only=True)
        with self.assertRaises(ValueError):verify_layout([a],[a],{})

    def test_unpack_only_confirmed_bitmaps(self):
        for depth in (4,16,32):
            n=16*16*depth//8
            raw=bytes(90)+b"A"*n+bytes(8)+struct.pack("<I",14)+b"B"*2048
            self.assertEqual(bitmap_bytes(raw,0,16,16),b"A"*n)
        double=bytes(90+128+8)+struct.pack("<I",14)+bytes(512-128-12+8)+struct.pack("<I",14)
        with self.assertRaises(ValueError):bitmap_bytes(double,0,16,16)
