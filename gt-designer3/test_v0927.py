"""Release checks and one-use native preflight evidence. No editor is launched."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import build_kit
import gt_background
import gt_prepared as prepared
from gt_patch import report_key
from native_gt import digest
from test_patch import change


class Handoff(TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(prepared, "_entry", None))
        self.folder=self.root/"source"
        self.folder.mkdir()
        self.out=self.root/"evidence"
        self.params=dict(path="x.GTX",expected_sha256="a"*64,in_place=True,
                         changes=[change(before="白",after="#00CCFF")],allow_existing=True)
        data=b"sample"
        (self.folder/"station_source.csv").write_bytes(data)
        baseline=dict(source_sha256="a"*64,editor=report_key(data,b"")["editor"],
                      original_records={"B-7":{}},files={"station_source.csv":digest(data)})
        (self.folder/"baseline.json").write_text(json.dumps(baseline),encoding="utf8")

    def test_handoff_only_once_and_independent_of_published_path(self):
        self.assertTrue(prepared.remember(self.folder,dict(self.params,dry_run=True)))
        source=self.folder/"station_source.csv"
        source.write_bytes(b"later changes")
        self.assertTrue(prepared.consume(self.out,dict(self.params,output="new",dry_run=False)))
        self.assertEqual((self.out/source.name).read_bytes(),b"sample")
        self.assertFalse(prepared.consume(self.out,self.params))

    def test_expiry_source_scope_and_every_permission(self):
        for k,v in dict(expected_sha256="b"*64,path="y.GTX",changes=[],in_place=False,
                        allow_existing=False,allow_unrelated=True,previews=True).items():
            with self.subTest(field=k):
                self.assertTrue(prepared.remember(self.folder,self.params))
                self.assertFalse(prepared.consume(self.out,{**self.params,k:v}))
                self.assertFalse(prepared.consume(self.out,self.params))
        with patch("gt_prepared.time.monotonic",side_effect=[1,prepared.TTL+2]):
            self.assertTrue(prepared.remember(self.folder,self.params))
            self.assertFalse(prepared.consume(self.out,self.params))
        self.assertFalse(self.out.exists())

    def test_invalid_or_incomplete_evidence(self):
        with patch.object(prepared,"MAX_BYTES",1):
            self.assertFalse(prepared.remember(self.folder,self.params))
        (self.folder/"bad.exe").write_bytes(b"")
        with self.assertRaises(ValueError):
            prepared.remember(self.folder,self.params)
        (self.folder/"baseline.json").unlink()
        self.assertFalse(prepared.remember(self.folder,self.params))
        self.assertFalse(prepared.consume(self.out,self.params))

    def test_restore_fails_on_manifest_or_file_mismatch_before_parsing(self):
        for sha,pages in [("b"*64,["B-7"]),("a"*64,["B-1"])]:
            with self.assertRaisesRegex(ValueError,"版本或目标"):
                prepared.restore(self.folder,sha,[],pages,False,self.out)
        (self.folder/"station_source.csv").write_bytes(b"invalid")
        with self.assertRaisesRegex(ValueError,"证据变化"):
            prepared.restore(self.folder,"a"*64,[],["B-7"],False,self.out)
        self.assertFalse(self.out.exists())


class Release(TestCase):
    def test_release_inventory(self):
        self.assertEqual(gt_background.VERSION,build_kit.VERSION)
        self.assertEqual(build_kit.VERSION,"0.10.28")
        names=set(build_kit.modules(build_kit.ROOT))
        self.assertEqual(names,build_kit.MODULES)
        self.assertTrue({"gt_manifest.py","gt_prepared.py","test_v0927.py"} <= names)
        self.assertIn("samples/Sample3000Visible.GTY",build_kit.EXTRA)

    def test_visible_sample_registered_without_overwrite(self):
        import server
        from gt_context import Store
        root=Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.dict(os.environ,LOCALAPPDATA=str(root)))
        target=root/"sample.GTY"
        result=server.gt_project_sample(str(target),visible_label=True)
        self.assertEqual(Store().get(result["output_project_id"])["sha256"],result["sha256"])
        with self.assertRaises(FileExistsError):
            server.gt_project_sample(str(target))
        with self.assertRaises(ValueError):
            server.gt_project_sample(str(root/"demo.GTW"),visible_label=True)
        self.assertFalse((root/"demo.GTW").exists())
