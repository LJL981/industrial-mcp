"""Synthetic regressions for export semantics. No customer data."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, IsolatedAsyncioTestCase
from unittest.mock import patch

import gt_analysis as a
import gt_background as bg
from gt_fast import session
from gt_patch_native import SHAPE


def obj(i,x=0,w=10,kind="开关",**extra):
    f = {"X坐标":str(x),"Y坐标":"0","宽度":str(w),"高度":"10",**extra}
    return dict(screen="B-1",id=str(i),row=i,kind=kind,fields=f,devices=[],refs=[])


class Audit(TestCase):
    def test_window_not_basic(self):
        rows=[obj(1,kind="画面切换开关",切换画面种类="重叠窗口1",切换目标指定="固定值",画面编号="4"),
              obj(2,kind="画面切换开关",切换画面种类="基本",切换目标指定="固定值",画面编号="4"),
              dict(obj(3),screen="W-4")]
        result=a.navigation(rows)
        self.assertEqual(result["unmatched"],{"B-4":1})
        self.assertEqual(result["items"][0]["target"],"W-4")
        self.assertEqual(a.summary(rows)["screens"],2)

    def test_intersection(self):
        rows=[obj(1),obj(2,8),obj(3,18),obj(4,1,1,"直线")]
        overlap=a.geometry(rows,28,10)
        self.assertEqual(overlap["total"],1)
        self.assertEqual(overlap["items"][0]["intersection"],[8,0,2,10])
        self.assertEqual(a.geometry(rows,28,10,"all")["total"],2)
        self.assertEqual(a.geometry(rows,28,10,"area")["total"],1)
        self.assertEqual(a.geometry(rows,27,10,"outside")["total"],1)
        self.assertEqual(a.geometry(rows,28,10,"all",1,1)["next_offset"],None)

    def test_address_fields(self):
        r=obj(1,监视软元件="D9",数据格式="有符号BIN32")
        r.update(devices=["D9"],refs=[{"device":"D9"}]*2)
        result=a.addresses([r])["items"][0]
        self.assertEqual((result["objects"],result["fields"]),(1,2))
        self.assertEqual(set(result["monitor_words"]),{"D9","D10"})

    def test_capability(self):
        for shape,on,ok in [(SHAPE,SHAPE,True),("FA Control Switch Figure A1 : SW_02_0_B",
                                              "FA Control Switch Figure A1 : SW_02_1_B",False)]:
            r=obj(10001,种类="开关 [条件 OFF]",图形=shape,图形颜色="黑",
                  子记录=[{"种类":"条件 ON","图形":on}])
            result=a.capabilities([r],"B-1",10001,2000)
            self.assertEqual(result["color_edit_supported"],ok)
            if not ok:
                self.assertTrue(result["variant"]["paired"])
                self.assertEqual(result["error_code"],"UNSUPPORTED_SHAPE")

    def test_compare(self):
        rows=[obj(1),obj(2,8),obj(3,20)]
        native=[["检查"],["对象画面:全部画面"],[],["表头"],
                ["GT_W00001","警告","B-1","坐标:(20,0),(29,9)","3"],
                ["GT_W00002","警告","B-1","坐标:(8,0),(0,0)","2"],
                ["数据检查结束"]]
        with patch.object(a,"load_export",return_value=native):
            result=a.compare(rows,"test.csv",25,10)
            self.assertEqual(result["warnings"],2)
            self.assertTrue(all(i["status"]=="both" for i in result["items"]))

    def test_preserve_primary_error(self):
        with patch("layout_gt.open_private"),patch("layout_gt.close_after_check",side_effect=RuntimeError("close")):
            with self.assertRaisesRegex(ValueError,"original"):
                with session("demo.GTX",""):
                    raise ValueError("original")


class Guard(IsolatedAsyncioTestCase):
    async def test_reject_before_launch(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"demo.GTX"
            p.write_bytes(b"fixture")
            from uuid import uuid4
            self.enterContext(patch.object(bg,"JOB_LOCK","Local\\GTAnalysis_"+uuid4().hex))
            with patch("active_gt.resolve",return_value=str(p)), patch("gt_context.Store.cached",return_value=p), \
                 patch("gtd_export.records",return_value=[obj(10001,kind="位开关")]),patch("gt_background._job") as launch:
                with self.assertRaisesRegex(ValueError,"Rect_12"):
                    await bg.execute("gt_gtx_patch",dict(path=str(p),expected_sha256="a"*64,
                        changes=[dict(screen="B-1",id=10001,field="图形颜色",before="蓝色",after="001122")]))
                launch.assert_not_called()
