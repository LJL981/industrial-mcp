"""GOT2000 / GOT3000 build contract, checkpoints and publication."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import patch
import json
import os
import struct

import gt_builder as b
import gt_build_jobs as jobs
from gt_context import digest, save


def sample(**options):
    page = dict(screen="B-1", items=[dict(kind="位开关", x=10, y=20, device="M1", lamp_device="M2")])
    model = dict(series=3000, model="GT37**-WX", width=1280, height=800, font="UDP明朝",
                 pages=[page], plc="iQ-F", native_copy=True)
    return b.compile_plan(b.Plan(**dict(model, **options)))


class PlanTests(TestCase):
    def test_text_clipboard_scope_and_format(self):
        base=sample()
        self.assertFalse(b.needs_private_clipboard(base))
        plan=sample(pages=[dict(screen="B-1",items=[dict(kind="文本",text="测试",x=40,y=60)])])
        self.assertTrue(b.needs_private_clipboard(plan))
        raw=bytearray(500)
        raw[9:39]=bytes.fromhex("fffeff05")+"1.411".encode("utf-16le")+bytes.fromhex("0100ffffe9030800")+b"CGTDText"
        struct.pack_into("<I",raw,55,1)
        raw[59:63]=bytes.fromhex("fffeff00")
        raw[71:85]=bytes.fromhex("fffeff00fffeff03320037003300")
        struct.pack_into("<I",raw,85,10000)
        raw[113:135]=bytes.fromhex("fffeff09")+"EnterText".encode("utf-16le")
        struct.pack_into("<3I",raw,139,261,30,100)
        struct.pack_into("<4i",raw,228,40,60,163,89)
        box=(40,60,124,30)
        for family,ident in (("UD明朝",252),("UDP明朝",262)):
            for text in ("测试","设备监控功能测试程序"):
                data,after=b.gty_text_payload(bytes(raw),"B-1",box,text,family)
                end=117+len(text)*2
                self.assertEqual(after,(40,60,30*len(text),30))
                self.assertEqual(data[117:end].decode("utf-16le"),text)
                self.assertEqual(struct.unpack_from("<I",data,end+4)[0],ident)
                self.assertEqual(data[end+109:],raw[244:])
        for offset in (13,23,31,55,71,85,117,139,143,228):
            damaged=raw.copy()
            damaged[offset]=0
            if offset==85:damaged[86]=0
            with self.subTest(offset=offset), self.assertRaises(ValueError):
                b.gty_text_payload(bytes(damaged),"B-1",box,"标题","UD明朝")
    def test_family_and_explicit_requirements(self):
        for family in ("UD明朝", "UDP明朝"):
            self.assertFalse(sample(font=family).requirements.outline)
            self.assertTrue(sample(font=family, requirements={"outline":True}).requirements.outline)
        self.assertTrue(sample(font="UD黑体").requirements.outline)
        with self.assertRaises(ValueError):
            sample(font="轮廓黑体")

    def test_input_font_capabilities(self):
        for kind in ("数值显示", "字符串显示", "数值输入", "字符串输入"):
            page = dict(screen="B-1",items=[dict(kind=kind, device="D100", x=10, y=40)])
            with self.assertRaisesRegex(ValueError, "unsupported"):
                sample(pages=[page])
            page["items"][0]["font"] = "UD明朝"
            self.assertFalse(sample(pages=[page]).requirements.outline)

    def test_child_font_checked(self):
        item = dict(kind="文本", text="运行", x=1, y=2, font="UD明朝")
        plan = sample(pages=[dict(screen="B-1", items=[item])])
        state = {"文本(中)":"运行", "字体":"UD明朝"}
        fields = dict(state, X坐标=1,Y坐标=2,宽度=12,高度=14,子记录=[state.copy()])
        row = dict(screen="B-1",id="",kind="文本",fields=fields,row=6)
        self.assertEqual(b.verify(plan,[row])["font_records"],2)
        fields["子记录"][0]["字体"] = "UDP明朝"
        with self.assertRaisesRegex(ValueError, "状态 1"):
            b.verify(plan,[row])

    def test_text_extent_and_native_qualification(self):
        with self.assertRaisesRegex(ValueError,"文本框越界"):
            sample(pages=[dict(screen="B-1",items=[dict(kind="文本",text="状态",x=1250,y=0)])])
        caps=b.capabilities({"2000":"1.410.0.3","3000":"1.411.0.0"})
        self.assertEqual(caps["2000"]["native_build"],"wizard_blocked")
        self.assertEqual(caps["3000"]["native_build"],"partial")

    def test_copy_and_explicit_rebinding(self):
        edit = dict(op="copy",screen="B-1",destination="B-2")
        self.assertEqual(b.copy_map(sample(edits=[edit])),{"B-2":"B-1"})
        self.assertFalse(b.copy_map(sample(native_copy=False,edits=[edit])))
        change = dict(x=10,y=20,field="device",before="M1",after="M3")
        altered = sample(edits=[dict(edit,bindings=[change])])
        self.assertFalse(b.copy_map(altered))
        self.assertEqual([q.items[0].device for q in altered.pages],["M1","M3"])
        self.assertEqual([q.items[0].lamp_device for q in altered.pages],["M2","M2"])
        for invalid in ([change,change],[dict(change,after="X0")],[dict(change,before="M2")],
                        [dict(change,x=0)],[dict(change,field="text")]):
            with self.assertRaises(ValueError):
                sample(edits=[dict(edit,bindings=invalid)])

    def test_1200_limit(self):
        pages=[dict(screen=f"B-{i}",items=[dict(kind="文本",text="T",x=j,y=5) for j in range(120)])
               for i in range(1,11)]
        self.assertEqual(b.validate(sample(pages=pages))["objects"],1200)
        pages[0]["items"].append(dict(kind="文本",text="T",x=200,y=5))
        with self.assertRaisesRegex(ValueError,"1200"):
            sample(pages=pages)

    def test_snapshot_epoch_and_digest(self):
        with TemporaryDirectory() as temp:
            root=Path(temp)
            source=root/"a.GTY"
            source.write_bytes(b"checkpoint")
            for n in (1,2):
                jobs.snapshot(root,sample(),source,n,"pages")
            self.assertEqual(len(list(root.glob("*.part"))),1)
            with self.assertRaises(ValueError):
                jobs.restore(root,sample(font="UD明朝"),root/"stale")
            with patch.object(jobs.bg,"POLICY","changed"):
                with self.assertRaises(ValueError):
                    jobs.restore(root,sample(),root/"obsolete")
            self.assertEqual(jobs.restore(root,sample(),root/"ok")["completed"],2)
            next(root.glob("*.part")).write_bytes(b"bad")
            with self.assertRaises(ValueError):
                jobs.restore(root,sample(),root/"corrupt")

    def test_window_pass_precedes_copy_progress(self):
        pages=[dict(screen="B-1",items=[dict(kind="画面调用",target="W-1",x=0,y=0)]),
               dict(screen="W-1",width=240,height=100,items=[dict(kind="文本",text="状态",x=4,y=4)]),
               dict(screen="B-2",items=[dict(kind="文本",text="读数",x=100,y=60)])]
        plan=sample(pages=pages,edits=[dict(op="copy",screen="B-2",destination="B-3")])
        self.assertEqual(b.page_passes(plan),5)
        self.assertEqual(b.copy_map(plan),{"B-3":"B-2"})


class JobTests(IsolatedAsyncioTestCase):
    def setUp(self):
        temp=self.enterContext(TemporaryDirectory())
        self.enterContext(patch.dict(os.environ,LOCALAPPDATA=temp))
        self.enterContext(patch("layout_gt.editor"))
        self.plan=sample()
        self.out=Path(temp)/"out"
        self.tid="B"+"c"*24

    async def launch(self,resume=False):
        return await jobs.run(self.plan,str(self.out),self.tid,resume,None,60)

    async def test_cancel_before_any_worker(self):
        async def cancel(*args):
            self.assertTrue(jobs.status(self.tid,True)["cancel_requested"])
        with patch.object(jobs.bg,"execute",side_effect=AssertionError) as worker:
            result=await jobs.run(self.plan,str(self.out),self.tid,False,cancel,60)
        self.assertEqual(result["state"],"cancelled")
        self.assertFalse(result["checkpoint_available"])
        self.assertFalse(self.out.exists())
        worker.assert_not_called()

    async def test_cancel_and_resume(self):
        async def stop(tool,params,**options):
            await options["progress"](1,2,"一页")
            self.assertTrue(jobs.status(self.tid,True)["cancel_requested"])
            self.assertTrue(options["cancelled"]())
            self.assertEqual((await self.launch())["state"],"running")
            raise InterruptedError("取消")
        with patch.object(jobs.bg,"execute",stop):
            self.assertEqual((await self.launch())["state"],"cancelled")
        self.assertFalse(self.out.exists())
        with self.assertRaises(ValueError):
            await self.launch()
        self.plan=sample(font="UD明朝")
        with self.assertRaises(ValueError):
            await self.launch(True)

    async def test_published_without_ack(self):
        async def publish(tool,params,**options):
            self.out.mkdir()
            file=self.out/"project.GTY"
            file.write_bytes(b"sample")
            save(self.out/"receipt.json",dict(project=file.name,sha256=digest(file),cold_reopen=True,
                                           delivery_ready=False,verification="review_required"))
            save(Path(params["job_dir"])/"publish.json",dict(task_id=self.tid,
                 plan_sha256=jobs.identity(self.plan),files=jobs.artifacts(self.out)))
            raise TimeoutError("lost response")
        with patch.object(jobs.bg,"execute",publish):
            self.assertFalse((await self.launch())["ok"])
        with patch.object(jobs.bg,"execute",side_effect=AssertionError),patch.object(jobs.bg,"register_output"):
            self.assertTrue((await self.launch())["replayed"])
            self.assertFalse(jobs.status(self.tid)["delivery_ready"])
            with patch.object(jobs.bg,"POLICY","changed"):
                with self.assertRaises(ValueError):
                    jobs.status(self.tid)
            (self.out/"project.GTY").write_bytes(b"modified")
            with self.assertRaises(ValueError):
                await self.launch(True)

    async def test_invalid_token_and_unknown_resume(self):
        with self.assertRaises(ValueError):
            jobs.directory("../B")
        with self.assertRaises(ValueError):
            await self.launch(True)
