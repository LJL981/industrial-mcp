"""V0.9.50 synthetic and offline contracts. No customer engineering data."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from PIL import Image
from native_gt import digest
from gt_layers import windows, ordered, locate, Layer, preview_sizes
from gt_visual import Drawing, pixels, verify, plan
from gt_patch_native import PropertyChange
from gt_batch import Placement
from gt_project_data import verify_plan
from test_v0945 import row


class StageOne(unittest.TestCase):
    def test_order(self):
        for d,idx in [('front',3),('back',0),('forward',2),('backward',0)]:
            ids=[17,8,29,1]
            actual=ordered(ids,8,d)
            self.assertEqual(actual.index(8),idx)
            self.assertEqual([x for x in actual if x!=8],[17,29,1])
        for ids,d in [([1,2],'backward'),([1,1],'front'),([7],'back')]:
            with self.assertRaises(ValueError):ordered(ids,1,d)

    def test_bound_layer(self):
        a=row("矩形",[3,4,5,6])
        c=Layer(op="layer.order",screen="B-1",rect=(3,4,5,6),direction="front")
        self.assertEqual(locate([a],c),a)
        for bad in [[a,a],[dict(a,id="10001")],[dict(a,devices=["D1"])]]:
            with self.assertRaises(ValueError):locate(bad,c)

    def test_images(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"a.png"
            def image(alpha=255):
                Image.new("RGBA",(4,5),(255,0,0,alpha)).save(path)
                return Drawing(op="asset.replace",screen="B-1",rect=(7,4,3,2),kind="bitmap",
                        image=str(path),image_sha256=digest(path.read_bytes()),scale="nearest",
                        seed=dict(screen="B-1",rect=[3,4,5,6]))
            c=image()
            self.assertEqual(pixels(c),(b"\x00\xf8"*3+b"\0\0")*2)
            with self.assertRaises(ValueError):pixels(c.model_copy(update=dict(scale=None)))
            with self.assertRaises(ValueError):pixels(image(127))
            with self.assertRaises(ValueError):pixels(c)
            with self.assertRaises(ValueError):Drawing(**{**c.model_dump(),"screen":"B-2"})

    def test_window_graph(self):
        def ref(p,n):
            return dict(row("画面调用",[0,0,1,1],画面种类="窗口画面",画面编号=n),screen=p)
        rows=[ref("B-1","1"),ref("B-1","1"),ref("W-1","2"),ref("W-2","1")]
        d=windows(rows,limit=1)
        self.assertEqual((d["total"],d["next_offset"]),(4,1))
        self.assertTrue(d["items"][0]["placeholder"])
        self.assertEqual(windows(rows,"W-2")["definitions"][0]["affected"],["B-1"])
        self.assertEqual(d["definitions"][0]["observed_sizes"],[])

    def test_scaled_preview(self):
        with TemporaryDirectory() as tmp:
            b,w=Path(tmp)/"B-1.png",Path(tmp)/"W-1.png"
            Image.new("RGB",(960,576)).save(b)
            Image.new("RGB",(960,62)).save(w)
            self.assertIsNone(preview_sizes([w],[800,480])[0]["estimated_logical"])
            self.assertEqual(preview_sizes([b,w],[800,480])[0]["estimated_logical"],[800,52])

    def test_mixed(self):
        a=row("注释显示(简单)",[10,10,50,20],"10001",组号="1",注释号="1",文本颜色="白")
        b=row("注释显示(简单)",[12,10,50,20],"10001",组号="1",注释号="1",文本颜色="0, 0, 0")
        c=PropertyChange(screen="B-1",id=10001,field="文本颜色",before="白",after="#000000")
        m=Placement(screen="B-1",id=10001,before=[10,10,50,20],after=[12,10,50,20])
        plan([a],[m,c],800,480)
        self.assertTrue(verify_plan([a],[b],[m,c],series=2000)["plan_matched"])
        b["fields"]["注释号"]="2"
        with self.assertRaises(ValueError):verify_plan([a],[b],[m,c],series=2000)
        with self.assertRaises(ValueError):plan([b],[m,c],800,480)
