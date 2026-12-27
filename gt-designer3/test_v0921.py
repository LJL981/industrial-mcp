"""Full and compact client contract, without an editor or an installed profile."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from gt_background import register_output
from gt_context import Store, digest, Problem
from gt_patch_native import PropertyChange
from gt_response import bounded_result
from test_patch import change
import server


class Compatibility(TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.dict(os.environ, LOCALAPPDATA=str(self.root),GT_MCP_RESPONSE_CHARS=""))

    def test_explicit_rgb(self):
        for value in ("#0099FF","0x0099ff","0099ff","RGB(0, 153, 255)","0,153,255",[0,153,255]):
            item=change(before="#FFFFFF",after=value)
            self.assertEqual(item.after.upper(),"0099FF")
            self.assertEqual(item.before,"#FFFFFF")
            self.assertEqual(PropertyChange.model_validate(item.model_dump()),item)

    def test_ambiguous_or_out_of_range_rejected(self):
        for value in ("FFF","rgba(0,1,2,0)","00112233", "0,1,256", [1,2,3,4], [True,2,3],
                      [1.1,2,3], ["1",2,3], 0xff00ff, "-1,0,0","0,95,191(10)"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                change(after=value)
        with self.assertRaises(ValueError):
            change(field="字号",before="16",after=[1,2,3])

    def test_standalone_and_bundle(self):
        folder=self.root/"result"
        folder.mkdir()
        for path,final in [(self.root/"copy.GTY",self.root/"copy.GTY"),(folder/"project.GTX",folder)]:
            path.write_bytes(b"copy")
            data=dict(sha256=digest(path),proof=["x"]*8000)
            if final==folder:
                data["project"]=path.name
            register_output(data,final)
            self.assertEqual(Store().get(data["output_project_id"])["path"],str(path))
            _,limited=bounded_result(([],data),"lite",{})
            self.assertEqual(limited["output_project_id"],data["output_project_id"])
            self.assertEqual(limited["project_file"],str(path))
            with self.assertRaises(ValueError):
                register_output(dict(data,sha256="0"*64),final)

    def test_registration_failure_never_suggests_rewriting(self):
        dest=self.root/"copy.GTX"
        dest.write_bytes(b"x")
        data={"sha256":digest(dest)}
        with patch.object(Store,"info",side_effect=OSError):
            register_output(data,dest)
        self.assertEqual(data["next_tool"],"gt_project_info")
        self.assertEqual(data["next_args"],{"path":str(dest)})
        self.assertNotIn("output_project_id",data)

    def test_invalid_id_path_hint(self):
        path=str(self.root/"a.GTX")
        with self.assertRaises(Problem) as failure:
            Store().get(path)
        self.assertEqual(failure.exception.data["next_args"],{"path":path})

    def test_full_compare_accepts_auto_page(self):
        with patch("active_gt.resolve",side_effect=lambda p,*args:p), patch("native_gt.snapshot",return_value=("abc",{})), \
                patch("native_gt.comment_rows",return_value=[]):
            self.assertEqual(server.gt_gtx_compare("A","B",auto_page=True)["next_offset"],None)
