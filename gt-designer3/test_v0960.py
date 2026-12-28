import unittest
from unittest.mock import patch
from gt_builder import compile_plan, Plan, verify
from gt_profiles import LITE


class NativeBuild(unittest.TestCase):
    def setUp(self):
        self.text=dict(kind="文本",x=10,y=15,text="计数")
        self.page=dict(screen="B-1",items=[self.text])
        self.plan=dict(series=2000,model="GT25**-W",width=800,height=480,
                       font="轮廓黑体",plc="iQ-F",pages=[self.page])
        self.row=dict(screen="B-1",kind="文本",row=6,id="",devices=[],
                      fields={"X坐标":"10","Y坐标":"15","宽度":"32","高度":"16",
                              "文本(中)":"计数","字体":"轮廓黑体"})

    def make(self,**kw):
        return compile_plan(Plan.model_validate(dict(self.plan,**kw)))

    def test_entry(self):
        self.assertIn("gt_build",LITE)
        self.assertEqual(self.make(pages=[]).pages,[])

    def test_strict(self):
        for args in [dict(path="x"),dict(height=481),dict(font="点阵"),dict(plc="FX"),dict(got_ip="127.0.0.1")]:
            with self.subTest(**args),self.assertRaises(ValueError):
                self.make(**args)

    def test_placement(self):
        for change in [dict(x=-1),dict(x=800),dict(y=True),dict(text=""),dict(target="W-1"),dict(device="GB23"),dict(width=4)]:
            with self.subTest(**change),self.assertRaises(ValueError):
                self.make(pages=[dict(self.page,items=[dict(self.text,**change)])])

    def test_edit(self):
        p=self.make(edits=[dict(op="copy",screen="B-1",destination="B-2"),
                           dict(op="rename",screen="B-2",title="参数"),
                           dict(op="copy",screen="B-2",destination="B-3"),
                           dict(op="delete",screen="B-3")])
        self.assertEqual([a.title for a in p.pages],["","参数"])
        self.assertIsNot(p.pages[0].items[0],p.pages[1].items[0])
        self.assertFalse(p.edits)

    def test_navigation(self):
        other=dict(screen="W-1",items=[self.text.copy()])
        self.text.update(kind="画面切换开关",target="W-1")
        self.make(pages=[self.page,other])
        with self.assertRaises(ValueError):
            self.make(pages=[self.page,other],edits=[dict(op="delete",screen="W-1")])
        with self.assertRaises(ValueError):
            self.make(edits=[dict(op="delete",screen="B-1")])

    def test_device(self):
        for dev in ("M100","GB4","GD100","GD101","GD001",""):
            with self.subTest(dev=dev),self.assertRaises(ValueError):
                self.make(pages=[dict(screen="B-1",items=[dict(kind="数值输入",x=4,y=5,device=dev)])])

    def test_proof(self):
        p=self.make()
        self.assertEqual(verify(p,[self.row])["font_records"],1)
        for rows in ([],[self.row,self.row],[dict(self.row,screen="B-2")]):
            with self.assertRaises(ValueError):
                verify(p,rows)
        self.row["fields"]["子记录"]=[{"字体":"点阵","文本(中)":"计数"}]
        with self.assertRaises(ValueError):
            verify(p,[self.row])

    def test_gt3000(self):
        self.text.update(kind="数值显示",text="",device="GD200")
        q=dict(series=3000,width=1920,height=1080,model="GT37**-FH",plc="MX")
        self.make(**q,font="UD黑体")
        with self.assertRaises(ValueError):
            self.make(**q,font="微软雅黑")

    def test_private_only(self):
        from gt_builder import build
        with patch("layout_gt.require_private",side_effect=RuntimeError("blocked")),self.assertRaises(RuntimeError):
            build(self.make(),"ignored")


    def test_close_scope(self):
        close=dict(kind="字开关",x=60,y=60,value=0,device="GD101")
        window=dict(screen="W-1",items=[close])
        self.make(pages=[self.page,window])
        with self.assertRaises(ValueError):
            self.make(pages=[dict(window,screen="B-1")])
        close["value"]=1
        with self.assertRaises(ValueError):
            self.make(pages=[self.page,window])

    def test_word_readback(self):
        self.text.update(kind="字开关",device="GD200",value=4)
        self.row.update(kind="字开关",devices=["GD200"],action="字设置 GD200  + 4")
        self.row["fields"]["监视软元件"]="GD200"
        verify(self.make(),[self.row])
        for invalid in ["字设置 GD200 + 14","字设置 GD201 + 4","字设置 GD200 - 4"]:
            with self.assertRaises(ValueError):
                verify(self.make(),[dict(self.row,action=invalid)])

    def test_fill(self):
        self.text.update(kind="填充矩形",text="",width=32,height=16)
        self.row["kind"]="矩形"
        with self.assertRaises(ValueError):
            verify(self.make(),[self.row])
        self.row["fields"]["图形颜色"]="白"
        verify(self.make(),[self.row])
