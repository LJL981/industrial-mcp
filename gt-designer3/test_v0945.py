"""Native drawing regression with synthetic object rows, no customer records."""
import unittest
import struct
from gt_visual import Drawing, plan, verify, encode, inventory, header, MARKER
from gt_patch_native import prepare, PropertyChange, SHAPE
from gt_checks import RECT

def row(kind,box,ident="",**extra):
    return dict(row=1,kind=kind,screen='B-1',id=ident,fields=dict(zip(RECT,map(str,box)),种类=kind,**extra))

class Visual(unittest.TestCase):
    def setUp(self):
        self.source=row('矩形',[0,0,32,12])
        self.bound=row('开关',[60,60,40,30],'10001',动作设置='点动 M1')
        self.base=[self.source,self.bound]
        self.args=dict(op='shape.create',kind='rectangle',screen='B-1',rect=[1,2,30,20],
                       fill='#102231',stroke='#234567',seed=dict(screen='B-1',rect=[0,0,32,12]))
        self.shape=Drawing(**self.args)
        self.new=row('矩形',self.shape.rect,线条颜色='35, 69, 103',背景色='16, 34, 49')

    def test_reject(self):
        for override in [dict(op='delete'),dict(rect=[0,0,0,8]),dict(text='no'),dict(kind='line'),dict(screen='W-2')]:
            with self.assertRaises(ValueError):Drawing(**(self.args|override))
        for rows,cs in [(self.base,[self.shape]*2),([self.bound],[self.shape]),(self.base+[self.source],[self.shape])]:
            with self.assertRaises(ValueError):plan(rows,cs,800,480)
        with self.assertRaises(ValueError):plan(self.base,[self.shape],10,10)

    def test_identity(self):
        result=verify(self.base,[self.new,*self.base],[self.shape],{})
        self.assertEqual(result['objects'],3)
        for candidate in [self.base,[self.source,self.new],[*self.base,self.new,self.new],
                          [self.source,row('开关',[60,60,40,30],'10001',动作设置='点动 M2'),self.new]]:
            with self.assertRaises(ValueError):verify(self.base,candidate,[self.shape],{})

    def test_encoding(self):
        b=bytearray(512)
        b[13:23]='1.410'.encode('utf-16le')
        b[23]=1
        b[29]=13
        b[31:44]=b'CGTDRectangle'
        b[84:98]=MARKER
        struct.pack_into('<4i',b,126,0,0,31,11)
        struct.pack_into('<I',b,170,101)
        result=encode(self.shape,b)
        self.assertEqual(struct.unpack_from('<4i',result,126),(1,2,30,21))
        self.assertEqual(result[162:165],bytes.fromhex('234567'))
        b[23]=2
        with self.assertRaises(ValueError):header(b,'rectangle')

    def test_inventory(self):
        self.assertFalse(inventory([self.source],3000,'',0,5)['drawing_kinds'])
        self.assertIn('seed_candidate',inventory([self.source],2000,'',0,5)['items'][0])
        self.assertTrue(inventory([self.source],2000,'',0,5,20,20)['items'][0]['outside'])

    def test_compare_update(self):
        from gt_project_data import verify_plan
        edit=Drawing(**(self.args|dict(op="shape.update")))
        result=verify_plan(self.base,[self.bound,self.new],[edit],series=2000)
        self.assertTrue(result['plan_matched'])
        self.source['devices']=['M1']
        with self.assertRaises(ValueError):verify_plan(self.base,[self.bound,self.new],[edit],series=2000)

    def test_button(self):
        a=self.bound['fields']
        a.update(种类='开关 [条件 OFF] (动作1)',指示灯功能='按键触摸状态',按键输入对象用户ID='0',
                 图形=SHAPE,图形颜色='白',子记录=[dict(种类='条件 ON',图形=SHAPE,图形颜色='绿')])
        c=PropertyChange(screen='B-1',id=10001,field='OFF图形颜色',before='白',after='#345678')
        self.assertTrue(prepare(self.base,[c],multi=True))
        a['动作设置']='位反转 M1'
        with self.assertRaises(ValueError):prepare(self.base,[c],multi=True)
