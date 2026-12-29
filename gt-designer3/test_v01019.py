from unittest import TestCase
from unittest.mock import Mock,patch

from gt_builder import Item
from gt_contracts import native_constraints
import gt_reference_controls as rc
from test_v0100 import basic


class Constant(TestCase):
    def setUp(self):
        self.i=Item(kind="字开关",device="D3",value=1,x=20,y=20,width=100,height=60)

    def test_value_not_just_kind(self):
        p=basic()
        p.pages[1].items=[self.i]
        with patch.object(rc,"VERIFIED_KINDS",rc.KINDS),patch.object(rc,"WORD_VALUES",(1,)):
            self.assertFalse(native_constraints(p))
            self.assertTrue(rc.declaration(p)[0]["writer_available"])
            self.i.value=2
            issue,=native_constraints(p)
            self.assertEqual((issue["reason"],issue["value"]),(rc.WORD_PENDING,2))
            self.assertFalse(rc.declaration(p)[0]["writer_available"])

    def test_partial_constants(self):
        info=rc.capability()
        self.assertEqual(info["status"],"partial")
        self.assertFalse(info["native_verified"])
        self.assertIn(1,info["word"]["verified_values"])
        self.assertTrue(rc.allows(self.i))
        self.i.value=32767
        self.assertFalse(rc.allows(self.i))

    def test_preset_never_increment(self):
        for retained in (False,True):
            cells={2:("软元件...",""),3:("数据格式","有符号BIN16"),4:("模式","用户指定"),5:("变化量","1"),
                   6:("设置值: 常数","有"),7:("常数","0"),8:("设置值: 间接软元件","无")}
            grid=Mock()
            grid.value.side_effect=cells.__getitem__
            def update(j,label,initial,desired):
                self.assertEqual(cells[j],(label,initial))
                if j!=8 or not retained:
                    cells[j]=(label,desired)
                if desired=="数据加法":
                    cells.update({7:("常数","1"),8:("设置值: 间接软元件","有"),9:("间接软元件...","D3")})
            grid.choose.side_effect=grid.edit.side_effect=update
            if retained:
                with self.assertRaises(ValueError):
                    rc.write_fields(grid,self.i)
            else:
                self.assertEqual(rc.write_fields(grid,self.i),18)
                self.assertEqual(cells[8][1],"无")
                self.assertEqual(rc.expected(self.i)["动作设置"],"字设置 D3 + 1")
