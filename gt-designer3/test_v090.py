"""Offline regression tests for 0.9.0."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch
from gt_analysis import collect, text_metrics
from gt_checks import warning_gate
from gt_batch import prepare
from gt_context import Store
from test_batch import obj, move
import server


class Revision(IsolatedAsyncioTestCase):
    def test_window_bounds(self):
        rows = [obj(page="W-2")]
        todo, targets = prepare(rows,[move(screen="W-2")],90,30)
        self.assertIn("W-2",todo)
        self.assertEqual(targets["W-2","10001"],(60,10,30,20))
        with self.assertRaises(ValueError):
            prepare(rows,[move(screen="W-2")],89,30)

    def test_window_mixed(self):
        with self.assertRaisesRegex(ValueError,"一个窗口"):
            prepare([obj(),obj(page="W-1")],[move(),move(screen="W-1")],100,60)

    def test_auto_page(self):
        rows=list(range(1200))
        for n in (1,7,200,400,1000):
            data=collect(rows,10,n,True)
            self.assertEqual(data["items"],rows[10:1010])
            self.assertEqual(data["next_offset"],1010)
        self.assertEqual(collect(rows,1199,100,True)["items"],[1199])
        self.assertEqual(len(collect(rows,1,50,False)["items"]),50)
        with self.assertRaises(ValueError):
            collect(rows,0,0,True)

    def test_warning_policy(self):
        warning=["GT_W00002","警告","W-1","区域重叠","10001"]
        table=[[],["对象画面:全部画面"],[],[],warning,["数据检查结束"]]
        counts=dict(errors=0,warnings=1)
        with patch("gt_checks.load_export",return_value=table):
            warning_gate(None,counts,{"B-1"},True)
            for pages,opt in [({"W-1"},True),({"B-1"},False)]:
                with self.assertRaises(ValueError):
                    warning_gate(None,counts,pages,opt)
            with self.assertRaises(ValueError):
                warning_gate(None,dict(errors=1,warnings=1),{"B-1"},True)
            warning[0]="unknown"
            with self.assertRaises(ValueError):
                warning_gate(None,counts,{"B-1"},True)

    def test_text_reference(self):
        r=dict(obj(),row=7)
        r["fields"]["文本(中)"]="测量\nABC"
        with patch.dict(os.environ,clear=True):
            data=text_metrics([r],"","msyh.ttc",16,0,10)
        self.assertGreater(data["items"][0]["reference_width"],0)
        with self.assertRaises(ValueError):
            text_metrics([r],"","../x",16,0,10)

    async def test_first_table(self):
        with TemporaryDirectory() as tmp:
            store=Store(Path(tmp))
            i=store.info(Path(__file__).parent/"samples/Sample1000.GTW")
            async def export(tool,args):
                Path(args["output"]).write_bytes(b"table")
                return dict(source_sha256=i["sha256"],elapsed_seconds=1)
            with patch("gt_background.execute",side_effect=export) as bg:
                for _ in range(2):
                    self.assertEqual((await store.table(i["project_id"])).read_bytes(),b"table")
                bg.assert_awaited_once()

    def test_geometry_window_scope(self):
        from gt_analysis import geometry
        rows=[dict(obj(page=p),row=i) for i,p in enumerate(("W-1","B-1"))]
        data=geometry(rows,25,20,"outside",screen="w-1")
        self.assertEqual(data["total"],1)
        self.assertEqual(data["items"][0]["screen"],"W-1")
        with self.assertRaises(ValueError):
            geometry(rows,25,20,screen="W-3")

    def test_image_parse_not_writable(self):
        from test_patch import group
        from gt_patch_native import parse
        data=group()
        data[90:94]=(10008).to_bytes(4,"little")
        self.assertEqual(parse("B-7",data,1,image_only=True)[1],[68])
        with self.assertRaises(ValueError):
            parse("B-7",data,1)

    def test_schema(self):
        tools=server.app._tool_manager
        for name in ("gt_screen_read","gt_preview"):
            schema=tools.get_tool(name).parameters["properties"]["screen"]
            self.assertIn("array",str(schema))
        self.assertIn("shared",tools.get_tool("gt_modify").parameters["properties"])
