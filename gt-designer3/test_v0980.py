import unittest
import tempfile
from pathlib import Path
from PIL import Image
from gt_builder import Plan, compile_plan, device_number
from gt_migration import Conversion, compare, evidence, validate, window_proof, photo_comparison
from gt_analysis import geometry


class V0980(unittest.TestCase):
    def setUp(self):
        self.plan=dict(series=3000,model="GT37**-WX",width=1280,height=800,plc="iQ-F",font="UD黑体")
        self.conversion=dict(mode="convert",project_id="P"+"1"*24,model="GT37**-WX",
                             width=1280,height=800,scaling="fit",scale_windows=True)
        self.row=dict(screen="B-2",kind="位开关",id="1",row=1,
                      fields={"X坐标":"0","Y坐标":"0","宽度":"5","高度":"4","字体":"UD黑体",
                              "子记录":[{"字体":"轮廓","注释号":"23"}]})

    def test_families(self):
        for model,w,h in [("GT37**-WX",1280,800),("GT37**-X",1024,768),("GT37**-FH",1920,1080)]:
            compile_plan(Plan(**dict(self.plan,model=model,width=w,height=h)))
            with self.assertRaises(ValueError):
                compile_plan(Plan(**dict(self.plan,model=model,width=w,height=h+1)))

    def test_convert_gate(self):
        for changes,series in [({},3000),({"height":768},2000),({"scaling":"keep"},2000),({"extra":1},2000)]:
            with self.assertRaises(ValueError):validate(Conversion(**dict(self.conversion,**changes)),{"series":series})
        plan=Conversion(**self.conversion)
        self.assertEqual(plan.jpeg_policy,"exact")
        validate(plan,{"series":2000})

    def test_devices(self):
        self.assertEqual(device_number("X10","iQ-F",True),("X",8))
        self.assertEqual(device_number("X10","iQ-R",True),("X",16))
        for device in ("X8","D2","M8000"):
            with self.assertRaises(ValueError):device_number(device,"iQ-F",True)

    def test_write_guards(self):
        for kind,device in [("位开关","X1"),("数值输入","M1"),("位指示灯","M1")]:
            i=dict(kind=kind,x=1,y=1,device=device,action="置位")
            with self.assertRaises(ValueError):
                compile_plan(Plan(**self.plan,pages=[dict(screen="B-1",items=[i])]))

    def test_geometry_scope(self):
        rows=[self.row,dict(self.row,screen="B-3")]
        self.assertEqual(geometry(rows,100,100,mode="all")["screen"],"")
        self.assertEqual(geometry(rows,100,100,screen="B-2")["screen"],"B-2")

    def test_multiset(self):
        compare([self.row],[self.row])
        for after in ([],[self.row,self.row],[dict(self.row,action="other")],
                      [dict(self.row,fields=dict(self.row["fields"],子记录=[{"注释号":"1"}]))]):
            with self.assertRaises(ValueError):compare([self.row],after)

    def test_font_evidence(self):
        ev=evidence([self.row])
        self.assertEqual(ev["outline_unconfirmed"],1)
        self.assertEqual(ev["comments"][0]["number"],"23")
        self.assertFalse(ev["library_verified"])

    def test_asset_gate(self):
        item=dict(screen="B-1",kind="JPEG",sha256="a")
        for images in [[],[item,item],[dict(item,sha256="b")]]:
            with self.assertRaises(ValueError):photo_comparison([item],images,{},"exact")

    def test_render(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest=Path(tmp)
            panel=Image.new("RGB",(5,4))
            panel.save(dest/"B-2.png")
            panel.putpixel((1,2),(255,255,255))
            panel.save(dest/"W-2.png")
            row=dict(self.row,kind="画面调用",fields=dict(self.row["fields"],画面种类="窗口画面",画面编号="2"))
            def proof(pages):
                return window_proof([row],pages,dest,dict(logical_resolution=[5,4]))
            self.assertTrue(proof(["B-2"])["review_required"])
            self.assertTrue(proof(["B-2","W-2"])["review_required"])
            panel.save(dest/"B-2.png")
            self.assertFalse(proof(["B-2","W-2"])["review_required"])

    def test_create_limits(self):
        def page(n,count):
            return dict(screen=f"B-{n}",items=[dict(kind="文本",x=i,y=10,text="A") for i in range(count)])
        compile_plan(Plan(**self.plan,pages=[page(1,64),page(2,64),page(3,32)]))
        for count in (65,106,128):compile_plan(Plan(**self.plan,pages=[page(1,count)]))
        compile_plan(Plan(**self.plan,pages=[page(1,64),page(2,64),page(3,33)]))
        for pages in [[page(1,129)],[page(n,120) for n in range(1,11)]+[page(11,1)]]:
            with self.assertRaises(ValueError):compile_plan(Plan(**self.plan,pages=pages))


    def test_feedback_separate_from_action(self):
        from gt_builder import verify
        fields=dict(self.row["fields"],监视软元件="M100",指示灯功能="位的ON/OFF",指示灯功能软元件="X0011",
                    子记录=[{"字体":"UD黑体"}])
        row=dict(self.row,screen="B-1",devices=["M100","X0011"],fields=fields,action="置位 M100")
        item=dict(kind="位开关",x=0,y=0,device="M100",lamp_device="X11",action="置位")
        plan=compile_plan(Plan(**self.plan,pages=[dict(screen="B-1",items=[item])]))
        self.assertEqual(verify(plan,[row])["font_records"],2)
        for key,value in [("监视软元件","X11"),("指示灯功能软元件","M100"),("指示灯功能软元件","X12")]:
            with self.assertRaises(ValueError):verify(plan,[dict(row,fields=dict(fields,**{key:value}))])

    def test_title_scoped_to_wizard(self):
        from active_gt import title_matches
        p=Path("C:/Temp/G3sample.GTX")
        title=f"MELSOFT GT Designer3 (GOT3000) {p}"
        self.assertFalse(title_matches(title,p))
        self.assertTrue(title_matches(title,p,editor_series=3000))
        self.assertFalse(title_matches(title,p.with_name("other.GTX"),editor_series=3000))

    def test_version_map(self):
        from gt_builder import capabilities
        matrix=capabilities({"2000":"1.410.0.3","3000":"1.410.0.3"})
        self.assertTrue(matrix["2000"]["version_matches"])
        self.assertFalse(matrix["3000"]["version_matches"])
        self.assertEqual(len(matrix["3000"]["create"]),3)
        self.assertFalse(matrix["2000"]["convert_from_gtx"])

    def test_conditions_are_not_interchangeable(self):
        from gt_builder import verify
        f=dict(self.row["fields"],监视软元件="M100",子记录=[{"字体":"UD黑体"}])
        f.update({"显示/隐藏":"有","显示/隐藏控制触发":"ON中显示","显示/隐藏软元件":"M130",
                  "显示/动作触发类型":"ON中","显示/动作触发软元件":"M131"})
        r=dict(self.row,screen="B-1",devices=["M100","M130","M131"],fields=f,action="点动 M100")
        item=dict(kind="位开关",x=0,y=0,device="M100",visible_when_on="M130",enabled_when_on="M131")
        plan=compile_plan(Plan(**self.plan,pages=[dict(screen="B-1",items=[item])]))
        verify(plan,[r])
        compare([r],[dict(r,devices=r["devices"][::-1])])
        swapped=dict(r,fields={**f,"显示/隐藏软元件":"M131","显示/动作触发软元件":"M130"})
        with self.assertRaises(ValueError):verify(plan,[swapped])
        with self.assertRaises(ValueError):compare([r],[swapped])
        for field in ("enabled_when_on","visible_when_on"):
            with self.assertRaises(ValueError):
                compile_plan(Plan(**self.plan,pages=[dict(screen="B-1",items=[dict(item,**{field:"D20"})])]))
