"""No live engineering files or equipment needed."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from PIL import Image
from pydantic import ValidationError
from gt_display import dimensions, parse_status
from gt_analysis import navigation, capabilities
from gt_palette import PaletteChange, preflight, verify_fields, visual, shape, BASE


def sample():
    f = dict(种类="位开关 [条件 OFF]", 图形=shape("蓝色"), 图形颜色="蓝色",
             X坐标="0",Y坐标="0",宽度="24",高度="24",动作设置="置位 M2",
             子记录=[dict(种类="条件 ON",图形=BASE+"1_B",图形颜色="蓝色")])
    return dict(screen="B-1",id="10001",kind="位开关",row=6,fields=f)


class Display(TestCase):
    def test_families(self):
        for label in ("GS21**-W-N", "GT37**-FH", "GT12**-V"):
            info = parse_status(["",None,"65536颜色",label+" (800x480)"])
            self.assertEqual(info["model"],label)
            self.assertTrue(info["model_is_family"])
            result = dimensions(info,[960,576])
            self.assertEqual(result["resolution"],[800,480])
            self.assertEqual(result["preview_scale"],1.2)
            self.assertIsNone(dimensions(info,[640,480])["preview_scale"])

    def test_unknown(self):
        for parts in [["title 800x480"],["GT12**-V (640x480)","GS21**-W-N (800x480)"],["GT12**-V (000x480)"]]:
            result=dimensions(parse_status(parts),[960,576])
            self.assertFalse(result["resolution_verified"])
            self.assertIsNone(result["resolution"])
            self.assertIsNone(result["preview_scale"])

    def test_direct_navigation(self):
        r=sample()
        r.update(kind="画面调用", fields=dict(画面编号="2",画面种类="窗口画面"))
        self.assertEqual(navigation([r])["by_screen"]["B-1"],dict(calls=["W-2"],switches=[]))


class Palette(TestCase):
    def setUp(self):
        self.row=sample()
        self.c=PaletteChange(screen="B-1",id=10001,field="OFF图形库配色",before="蓝色",after="红色")

    def test_separate_palette_and_rgb(self):
        result=capabilities([self.row],"B-1",10001,2000)
        self.assertFalse(result["color_edit_supported"])
        self.assertEqual(result["palette_change"],self.c.model_dump())
        self.assertIsNone(capabilities([self.row],"B-1",10001,3000)["palette_change"])
        with self.assertRaises(ValidationError):
            PaletteChange.model_validate(dict(self.c.model_dump(),after="00508C"))

    def test_reject_wrong_variant(self):
        for field,value in (("图形",shape("红色")),("图形颜色","白"),("子记录",[]),("宽度","2")):
            row=deepcopy(self.row)
            row["fields"][field]=value
            with self.assertRaises(ValueError):
                preflight([row],self.c)

    def test_no_binding_change(self):
        after=deepcopy(self.row)
        after["fields"].update(图形=shape("红色"),图形颜色="红色")
        self.assertEqual(verify_fields([self.row],[after],self.c)["changed_fields"],2)
        after["fields"]["动作设置"]="置位 M3"
        with self.assertRaises(ValueError):
            verify_fields([self.row],[after],self.c)

    def test_visual_gate(self):
        with TemporaryDirectory() as folder:
            a,b=Path(folder)/"a.png",Path(folder)/"b.png"
            im=Image.new("RGB",(40,40),"blue")
            im.save(a)
            args=(a,b,(0,0,24,24),(40,40),"红色")
            im.save(b)
            with self.assertRaises(ValueError):
                visual(*args)
            im.paste((255,0,0),(1,1,20,20))
            im.save(b)
            self.assertEqual(visual(*args),[1,1,20,20])
            im.putpixel((36,36),(255,0,0))
            im.save(b)
            with self.assertRaises(ValueError):
                visual(*args)

