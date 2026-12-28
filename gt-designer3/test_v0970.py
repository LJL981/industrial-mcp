import unittest
from copy import deepcopy
from gt_maintenance import Maintenance,inventory,plan,verify,verify_images,key,members,rect,plain


class MaintenanceTests(unittest.TestCase):
    def setUp(self):
        def row(kind,x,i=""):
            f={"种类":kind,"画面":"B-1","X坐标":str(x),"Y坐标":"20","宽度":"20","高度":"18"}
            if i:f["对象ID"]=i
            return dict(id=i,screen="B-1",kind=kind,fields=f,devices=[],refs=[],row=x)
        self.rows=[row("矩形",0),row("开关",30,"10001"),row("文本",60)]
        self.rows[-1]["fields"].update(字体="16点阵标准",显示方向="横",**{"文本/数值尺寸(高)":"1","文本/数值尺寸(宽)":"1"})

    def make(self,op="object.delete",n=0,**kw):
        return Maintenance(op=op,screen="B-1",key=key(self.rows[n]),**kw)

    def work(self,*changes):
        return plan(self.rows,changes,800,480)

    def test_inventory(self):
        a=inventory(self.rows,"",0,2)
        self.assertEqual(a["next_offset"],2)
        self.assertEqual(a["page_keys"]["B-1"],members(self.rows))
        self.assertFalse(a["items"][1]["plain"])
        self.assertEqual(inventory(self.rows,"",0,2,True)["total"],0)

    def test_delete(self):
        w=self.work(self.make())
        self.assertEqual(verify(self.rows,self.rows[1:],w,800,480)["removed"],1)
        for rows in (self.rows,self.rows[2:]):
            with self.assertRaises(ValueError):verify(self.rows,rows,w,800,480)

    def test_reject_unsafe(self):
        with self.assertRaises(ValueError):self.work(self.make(n=1))
        with self.assertRaises(ValueError):self.work(self.make(),self.make())
        with self.assertRaises(ValueError):self.work(self.make("asset.remove"))
        old=self.make()
        self.rows[0]["fields"]["背景色"]="白"
        with self.assertRaises(ValueError):self.work(old)
        for tag in ["devices","refs"]:
            self.rows[0][tag]=["M0"]
            self.assertFalse(plain(self.rows[0]))
            self.rows[0][tag]=[]
        self.rows[0]["fields"]["显示/隐藏"]="有"
        with self.assertRaises(ValueError):self.work(self.make())

    def test_move_guard(self):
        for box in [[30,20,20,18],[799,20,20,18],[0,20,20,18]]:
            with self.assertRaises(ValueError):self.work(self.make("object.transform",after=box))
        c=self.make("object.transform",after=[1,20,20,18])
        b=deepcopy(self.rows)
        b[0]["fields"]["X坐标"]="1"
        self.assertEqual(verify(self.rows,b,self.work(c),800,480)["moved"],1)
        b[1]["fields"]["动作设置"]="new"
        with self.assertRaises(ValueError):verify(self.rows,b,self.work(c),800,480)

    def test_group_translation(self):
        c=Maintenance(op="group.move",screen="B-1",key=members(self.rows),after=[20,20,80,18])
        b=deepcopy(self.rows)
        for r in b:r["fields"]["X坐标"]=str(rect(r["fields"])[0]+20)
        self.assertEqual(verify(self.rows,b,self.work(c),800,480)["unexpected_fields"],0)
        b[-1]=self.rows[-1]
        with self.assertRaises(ValueError):verify(self.rows,b,self.work(c),800,480)
        self.rows[0]["kind"]="JPEG"
        with self.assertRaises(ValueError):self.work(c)

    def test_outline(self):
        c=self.make("font.set",2,font="轮廓",size=18)
        a=deepcopy(self.rows)
        f=a[-1]["fields"]
        f["字体"]="轮廓"
        f.pop("显示方向")
        f.pop("文本/数值尺寸(宽)")
        f["文本/数值尺寸(高)"]="18"
        f["宽度"]="24"
        self.assertEqual(len(verify(self.rows,a,self.work(c),800,480)["auto_size"]),1)
        f["宽度"]="812"
        with self.assertRaises(ValueError):verify(self.rows,a,self.work(c),800,480)

    def test_pixels(self):
        r=self.rows[0]
        r["kind"]="位图"
        w=self.work(self.make("asset.remove"))
        a=dict(kind="位图",screen="B-1",key=key(r),rect=rect(r["fields"]),sha256="a")
        b=dict(a,key="other",kind="JPEG",sha256="b")
        verify_images([a,b],[b],w)
        with self.assertRaises(ValueError):verify_images([a,b],[dict(b,sha256="c")],w)
        with self.assertRaises(ValueError):verify_images([a,b],[a,b],w)

    def test_duplicate_and_copy(self):
        c=self.make("object.copy",destination="B-1",after=[1,25,20,18])
        b=deepcopy(self.rows[0])
        b["fields"].update(X坐标="1",Y坐标="25")
        self.assertEqual(verify(self.rows,self.rows+[b],self.work(c),800,480)["copied"],1)
        self.rows.append(self.rows[0])
        with self.assertRaises(ValueError):self.work(c)


    def test_partial_group(self):
        first,second=map(key,self.rows[:2])
        op=Maintenance(op="object.group",screen="B-1",key=first,include=[second])
        w=self.work(op)
        self.assertEqual(w[0][2],(0,20,50,18))
        self.assertEqual(verify(self.rows,list(reversed(self.rows)),w,800,480)["unexpected_fields"],0)
        with self.assertRaises(ValueError):self.work(op,op)
        with self.assertRaises(ValueError):self.work(op.model_copy(update={"include":[first]}))
        with self.assertRaises(ValueError):self.work(op.model_copy(update={"op":"object.delete"}))

    def test_group_reader(self):
        from gt_groups import inspect
        from gt_patch_native import MARKER
        from struct import pack
        b=bytearray(260)
        b[13:23]="1.410".encode("utf-16le")
        b[23:25]=pack("<H",2)
        b[31:40]=b"CGTDGroup"
        b[68:70]=pack("<H",8)
        b[82:86]=pack("<I",1)
        b[94:98]=pack("<I",1)
        b[98:102]=bytes.fromhex("fffeff00")
        b[110:124]=MARKER
        b[124:128]=pack("<I",10000)
        self.assertEqual(inspect(bytes(b),"B-1",1)[1],{frozenset([10000])})
        with self.assertRaises(ValueError):inspect(bytes(b),"B-2",1)
        b[82]=0
        with self.assertRaises(ValueError):inspect(bytes(b),"B-1",1)
