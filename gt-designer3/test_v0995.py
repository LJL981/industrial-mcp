"""No editor access. Exercise the same contracts consumed by the MCP server."""
from unittest import TestCase, IsolatedAsyncioTestCase
from unittest.mock import patch
import struct
import gt_builder as b
from gt_contracts import engineering_preflight, Frame, inspect_frames
import gt_diagnostics
import server


def plan(*items, overlays=None, pages=None):
    return b.Plan(series=3000,model="GT37**-WX",width=1280,height=800,plc="iQ-F",
                  font="UDP明朝",pages=[dict(screen="B-1",items=list(items)),*(pages or [])],
                  overlays=overlays or [])


def value(kind="数值显示",device="D20",**more):
    return dict(kind=kind,device=device,x=30,y=50,**more)


def txt():
    return dict(kind="文本",text="文字",x=10,y=12)


def window(**overrides):
    o=dict(base="B-1",control_word="D7",feedback_word="D8",close_value=0,targets=["W-1","W-3"])
    return plan(txt(), overlays=[{**o,**overrides}],
                pages=[dict(screen="W-"+s,items=[txt()]) for s in ("1","3")])


def words(data):
    return {"D"+str(20+j):w[0] for j,w in enumerate(struct.iter_unpack("<H",data))}


class ContractTests(TestCase):
    def test_font_matrix(self):
        self.assertFalse(engineering_preflight(plan(txt()))[-1])
        for kind in ("数值输入","数值显示","字符串显示","字符串输入"):
            blocked=engineering_preflight(plan(value(kind)))[-1]
            self.assertEqual((blocked[0]["source"],blocked[0]["basis"]),("plan","observed_default_combo"))
            self.assertNotIn("UDP明朝",blocked[0]["observed_options"])
            self.assertFalse(engineering_preflight(plan(value(kind,font="UD明朝")))[-1])
            self.assertEqual(blocked[0]["editor"],"1.411.0.0")

    def test_multiple_failures_preserved(self):
        p=plan(value(number_spec=dict(format="REAL")),
               {**value("字符串显示","D21",string_spec=dict(words=6)),"x":70})
        _,_,review,errors=engineering_preflight(p)
        self.assertEqual(review["blocker_counts"]["font"],2)
        self.assertTrue(any(e.get("address")=="D21" for e in errors))
        self.assertEqual(review["attribute_counts"]["native_unavailable"],2)
        self.assertFalse(review["contract_valid"])

    def test_window_trace(self):
        p=window()
        r=inspect_frames(p,[Frame(words={"D7":a,"D8":b}) for a,b in ((0,0),(1,1),(3,1),(8,0))])
        self.assertEqual([i["status"] for i in r["rows"]],["matched","matched","mismatch","unmapped"])
        self.assertIsNone(r["rows"][0]["target"])
        self.assertEqual(r["rows"][2]["target"],"W-3")
        self.assertFalse(r["online"])

    def test_bad_reference_and_limits(self):
        for kw in (dict(control_word="M1"),dict(feedback_word="D7"),dict(close_value=1),
                   dict(targets=["W-7"]),dict(targets=["W-1","W-1"]),dict(x=10)):
            self.assertFalse(engineering_preflight(window(**kw))[2]["contract_valid"])
        self.assertTrue(engineering_preflight(window())[2]["contract_valid"])
        with self.assertRaisesRegex(ValueError,"native_unavailable"):
            b.compile_plan(window())

    def test_index_and_unicode(self):
        spec=dict(words=4,encoding="utf-16-le",termination="nul",mapping="indexed",count=2,index_word="D10")
        p=plan(value("字符串显示",string_spec=spec))
        data=words(bytes(8)+"中A".encode("utf-16-le")+bytes(4))
        samples=[Frame(words={**data,"D10":1}),Frame(words={**data,"D10":2}),
                 Frame(words={**data,"D10":1,"D27":2}),Frame(words={**data,"D10":0})]
        r=inspect_frames(p,samples)["rows"]
        self.assertEqual((r[0]["text"],r[3]["text"]),("中A",""))
        self.assertIn("索引",r[1]["reason"])
        self.assertIn("残留",r[2]["reason"])

    def test_address_range(self):
        s=dict(words=4,mapping="direct",encoding="ascii",termination="nul")
        p=plan(value("字符串显示","D7997",string_spec=s))
        self.assertFalse(engineering_preflight(p)[2]["contract_valid"])
        p=plan(value("字符串显示","D7996",string_spec=s))
        self.assertTrue(engineering_preflight(p)[2]["contract_valid"])
        with self.assertRaises(ValueError):
            inspect_frames(p,[Frame(words={"D10":-1})])

    def test_gbk_nul(self):
        p=plan(value("字符串输入",string_spec=dict(words=2,mapping="direct",encoding="gbk",termination="nul")))
        reply=inspect_frames(p,[Frame(words=words(data)) for data in
                             ("中A".encode("gbk")+b"\0",b"FULL",b"X\0Y\0")])
        self.assertEqual(reply["rows"][0]["text"],"中A")
        self.assertEqual(reply["counts"]["invalid"],2)

    def test_real_and_inputs(self):
        for order,fmt in (("low_first","<f"),("high_first",">f")):
            p=plan(value("数值输入",number_spec=dict(format="REAL",word_order=order,decimals=2,
              enabled_bit="M1",complete_bit="M2",ack_bit="M3",minimum=-15,maximum=20)))
            def sample(num):
                a,bv=struct.unpack(fmt[0]+"HH",struct.pack(fmt,num))
                return Frame(words={"D20":a,"D21":bv},bits={"M1":True,"M2":False,"M3":False})
            r=inspect_frames(p,[sample(-3.25),sample(21),sample(float("inf")),Frame(words={"D20":0})])
            self.assertEqual(r["rows"][0]["display"],"-3.25")
            self.assertFalse(r["rows"][0]["complete_bit"])
            self.assertEqual(r["counts"],dict(decoded=1,invalid=2,missing=1))
            self.assertEqual(engineering_preflight(p)[2]["address_spans"][0]["end"],"D21")

    def test_bad_event_fields(self):
        for spec in (dict(format="int16",minimum=8,maximum=1),dict(format="int16",enabled_bit="X0"),
                     dict(format="uint16",minimum=-1,maximum=5),dict(format="REAL",ack_bit="M3",complete_bit="M3")):
            p=plan(value("数值输入",number_spec=spec))
            self.assertFalse(engineering_preflight(p)[2]["contract_valid"])

    def test_diagnostic_classes(self):
        table={}
        for code in ("INVALID_PLAN","ISOLATION_BLOCKED","OPERATION_FAILED"):
            gt_diagnostics._count(table,"gt_build",1,code,{})
        self.assertEqual([table["gt_build"][k] for k in
                          ("input_rejections","isolation_stops","execution_failures")],[1,1,1])


class ToolTests(IsolatedAsyncioTestCase):
    async def test_no_side_effect_on_blocked(self):
        build=server.app._tool_manager.get_tool("gt_build").fn
        with patch("gt_build_jobs.run") as start,patch("gt_background.session_readiness",return_value=True):
            for dry in (True,False):
                result=await build(plan=window(),dry_run=dry)
                self.assertEqual(result["error_code"],"INVALID_PLAN")
                self.assertFalse(result["executable"])
                self.assertNotIn("next_args",result)
            start.assert_not_called()

    async def test_limits_before_dispatch(self):
        build=server.app._tool_manager.get_tool("gt_build").fn
        p=plan(value("数值输入",device="GD200",font="UD明朝"))
        with patch("gt_background.session_readiness",return_value=True),patch("gt_build_jobs.run") as run:
            res=await build(plan=p)
            self.assertTrue(res["ready"])
            self.assertFalse(res["executable"])
            self.assertEqual(res["native_limits"][0]["reason"],"number_input_confirmation")
            self.assertNotIn("next_args",res)
            actual=await build(plan=p,dry_run=False,output="ignored")
            self.assertEqual(actual["error_code"],"UNSUPPORTED")
            run.assert_not_called()

    async def test_direct_route_no_dispatch(self):
        import gt_background
        with patch("gt_background._job") as start:
            with self.assertRaisesRegex(ValueError,"native_unavailable"):
                await gt_background.execute("gt_build",dict(plan=window()))
            start.assert_not_called()

    def test_csv_fields_unknown(self):
        from gt_contracts import compare_rows
        p=plan(value(number_spec=dict(format="REAL",word_order="low_first",decimals=2)))
        row=dict(screen="B-1",kind="数值显示",id=101,row=7,
                 fields={"X坐标":"30","Y坐标":"50","监视软元件":"D20","字体":"UDP明朝",
                         "数据格式":"实数(32位)","小数位数":"2","子记录":[{"字体":"UD明朝"}]})
        res=compare_rows(p,[row])
        self.assertEqual(res["counts"],{"matched":4,"mismatch":1,"unknown":1})
        self.assertFalse(res["delivery_ready"])
        self.assertEqual(compare_rows(p,[row,row])["counts"],{"mismatch":1})
        self.assertEqual(compare_rows(p,[])["counts"],{"mismatch":1})

    async def test_offline_preflight_no_write_offer(self):
        build=server.app._tool_manager.get_tool("gt_build").fn
        with patch("gt_background.OFFLINE_REVIEW",True),patch("gt_build_jobs.run") as start:
            result=await build(plan=plan(txt()))
            self.assertTrue(result["ready"])
            self.assertNotIn("next_args",result)
            self.assertFalse(result["executable"])
            self.assertFalse((await build(plan=plan(txt()),dry_run=False,output="unused"))["ok"])
            start.assert_not_called()
