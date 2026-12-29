from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import random
from gt_builder import Plan,compile_plan
from gt_contracts import engineering_preflight
from gt_build_review import geometry,PAIR_LIMIT
from gt_build_jobs import snapshot,restore
from test_v0995 import plan


def workload(count,series=3000):
    w,h=(1280,800) if series==3000 else (800,480)
    return Plan(series=series,model="GT37**-WX" if series==3000 else "GT25**-W",width=w,height=h,
                plc="iQ-F",font="UDP明朝" if series==3000 else "轮廓黑体",
                pages=[dict(screen=f"B-{start//100+1}",items=[
                    dict(kind="矩形",x=(j%10)*70,y=(j//10)*40,width=68,height=38)
                    for j in range(min(100,count-start))]) for start in range(0,count,100)])


class Load(TestCase):
    def test_boundaries_both_series(self):
        for s in (2000,3000):
            for n in (160,161,500,1000,1200):
                _,c,r,e=engineering_preflight(workload(n,s))
                self.assertFalse(e)
                self.assertEqual(c["objects"],n)
                self.assertEqual(len(r["geometry"]["boxes"]),n)
                self.assertEqual(r["geometry"]["overlap_count"],0)
            self.assertTrue(engineering_preflight(workload(1201,s))[-1])

    def test_intersections_match_reference_and_order(self):
        p=workload(100)
        rand=random.Random(23)
        for i in p.pages[0].items:
            i.x=rand.randrange(640)
            i.y=rand.randrange(420)
            i.height=rand.randrange(10,110)
        boxes=geometry(p)[0]
        expected=[]
        for n,b in enumerate(boxes["boxes"]):
            for a in boxes["boxes"][:n]:
                x,y=max(a["x"],b["x"]),max(a["y"],b["y"])
                right=min(o["x"]+o["width"] for o in (a,b))
                bottom=min(o["y"]+o["height"] for o in (a,b))
                if right>x and bottom>y:
                    expected.append(dict(screen="B-1",items=[a["item"],b["item"]],intersection=[x,y,right-x,bottom-y]))
        self.assertEqual(len(expected),boxes["overlap_count"])
        self.assertEqual(expected[:PAIR_LIMIT],boxes["overlaps"])

    def test_compile_does_not_mutate_generic_switch(self):
        p=plan(dict(kind="开关",action="点动",device="M3",x=1,y=2))
        self.assertEqual(compile_plan(p).pages[0].items[0].kind,"位开关")
        self.assertEqual(p.pages[0].items[0].kind,"开关")

    def test_cleared_selection_needs_unique_export(self):
        from gt_builder import _confirm_unselected_text
        from unittest.mock import Mock
        from test_v0995 import txt
        p=plan(txt())
        w=Mock(screen="B-1",series=3000,path=Path("work.GTY"))
        fields={"X坐标":"10","Y坐标":"12","宽度":"60","高度":"30","字体":"UDP明朝","文本(中)":"文字"}
        row=dict(screen="B-1",kind="文本",fields=fields)
        with patch("layout_gt.require_private"),patch("gt_patch.esc"),patch("gt_blank.object_count") as count, \
                patch("layout_gt._export_open",return_value=([],[row])) as export,patch("gt_patch.paste") as paste:
            def check():
                _confirm_unselected_text(w,p.pages[0].items[0],p,(10,12,60,30))
            count.return_value=0
            with self.assertRaises(ValueError):
                check()
            export.assert_not_called()
            count.return_value=1
            check()
            fields["字体"]="UD明朝"
            with self.assertRaises(ValueError):
                check()
            count.return_value=2
            export.return_value=([],[row,row])
            with self.assertRaises(ValueError):
                check()
            paste.assert_not_called()

    def test_grid_checks_font_and_initial_value_without_clipboard(self):
        import gt_formats as fmt
        from test_v0995 import txt
        from unittest.mock import Mock
        p=plan(txt())
        w=Mock(screen="B-1",series=3000,h=456)
        data={2:("文本","EnterText"),5:("字体","UDP黑体"),6:("字体大小","30"),7:("字体宽度(%)","100")}
        def change(index,key,old,new):
            self.assertEqual(data[index],(key,old))
            data[index]=key,new
        grid=Mock()
        grid.value.side_effect=data.get
        grid.edit.side_effect=grid.choose.side_effect=change
        with patch("layout_gt.require_private"),patch("active_gt.current_page",return_value="B-1:"), \
                patch("gt_batch._wait_rect"),patch("layout_gt.geometry",return_value=["10","12","124","30"]), \
                patch("gt_batch._submit") as resize,patch("layout_gt.fields"),patch("gt_patch.grab") as grab,patch.object(fmt,"Grid",return_value=grid), \
                patch.object(fmt.time,"sleep"):
            fmt.write_text_grid(w,p.pages[0].items[0],p)
            self.assertEqual(data[5],("字体","UDP明朝"))
            self.assertEqual(data[2],("文本","文字"))
            with self.assertRaises(ValueError):
                fmt.write_text_grid(w,p.pages[0].items[0],p)
            resize.assert_called_once()
            grab.assert_not_called()

    def test_stale_cut_does_not_paste(self):
        from unittest.mock import MagicMock
        import gt_patch
        w=MagicMock()
        with patch.object(gt_patch,"require_private"),patch.object(gt_patch,"_clipboard"), \
                patch.object(gt_patch,"_write"),patch.object(gt_patch,"gui") as ui, \
                patch.object(gt_patch,"cb") as cb,patch("layout_gt.pause_until",side_effect=RuntimeError):
            ui.CreateWindow.return_value=cb.GetClipboardOwner.return_value=77
            cb.GetClipboardData.return_value=b"expected"
            with self.assertRaises(RuntimeError):
                gt_patch.paste(w,b"expected",fresh=True)
            w.post.assert_not_called()
            w.send_command.assert_not_called()
            ui.DestroyWindow.assert_called_once_with(77)

    def test_interrupted_checkpoint_and_tamper(self):
        p=workload(161)
        with TemporaryDirectory() as folder:
            root=Path(folder)
            source=root/"sample.bin"
            source.write_bytes(b"first fixture")
            snapshot(root,p,source,1,"pages")
            source.write_bytes(b"second fixture")
            with patch("gt_build_jobs.save",side_effect=OSError),self.assertRaises(OSError):
                snapshot(root,p,source,2,"pages")
            out=root/"restored"
            meta=restore(root,p,out)
            self.assertEqual(out.read_bytes(),b"first fixture")
            with self.assertRaises(ValueError):
                restore(root,workload(160),root/"other")
            (root/(meta["token"]+".part")).write_bytes(b"modified")
            with self.assertRaises(ValueError):
                restore(root,p,root/"tampered")
            self.assertFalse((root/"tampered").exists())
