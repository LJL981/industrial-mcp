"""V0.9.31–40 offline regression. No customer projects or editor."""
import json
from unittest import TestCase
from unittest.mock import patch
from pathlib import Path
from gt_context import Store,Problem,digest,save,error
from gt_background import EditorStartTimeout
from gt_bundle import export_task
from gt_manifest import csv_encoding,export_manifest
from gt_gty import verify,plan
from gt_project_data import verify_plan
from gt_diagnostics import export_snapshot
from test_v0922 import ManifestFixtures
from test_v0923 import gty


class Release(ManifestFixtures,TestCase):
    def test_mismatch_and_strict_gate(self):
        a,b,c=gty()
        c[0]=c[0].model_copy(update={"after":"24"})
        r=verify_plan(a,b,c,series=3000,linked_states=True)
        self.assertFalse(r["plan_matched"])
        self.assertEqual(r["mismatch_count"],2)
        self.assertEqual([(m["state"],m["expected"],m["actual"]) for m in r["mismatches"]],
                         [("OFF","24","20"),("ON","24","20")])
        with self.assertRaises(ValueError):
            verify(a,b,plan(a,c))

    def test_original_is_not_changed_by_wrong_expectation(self):
        a,_,c=gty()
        r=verify_plan(a,a,c,series=3000,linked_states=True)
        self.assertEqual((r["mismatch_count"],r["actual_changes"]),(4,0))

    def test_snapshot_integrity(self):
        s=export_snapshot()
        path=Path(s["timing_file"])
        self.assertEqual(digest(path),s["timing_sha256"])
        self.assertEqual(json.loads(path.read_bytes())["timing_summary"],s["timing_summary"])

    def test_snapshot_failure_is_local(self):
        with patch("gt_response._persist",side_effect=OSError):
            self.assertIn("timing_error",export_snapshot())

    def test_native_files(self):
        check=self.root/"check.csv"
        check.write_bytes("原厂".encode("gbk"))
        native=dict(check=str(check),export=str(self.table),check_sha256=digest(check))
        info=dict(self.info,object_table_sha256=digest(self.table))
        export_manifest(self.rows,info,self.dest,native=native)
        m=json.loads((self.dest/"manifest.json").read_bytes())
        self.assertEqual(m["files"]["native_check.csv"]["encoding"],"gb18030")
        self.assertEqual(m["files"]["objects.csv"]["encoding"],"utf-8-sig")
        check.write_bytes(b"tampered")
        with self.assertRaises(Problem):
            export_manifest(self.rows,info,self.root/"bad",native=native)
        self.assertFalse((self.root/"bad").exists())

    def fixture(self):
        tid="T"+"a"*24
        p=Store().root/tid
        file=p/"result"/"station_source.csv"
        file.parent.mkdir(parents=True)
        file.write_bytes(b"verified")
        save(p/"state.json",dict(state="done",task_id=tid,operation="gt_project_audit",
             output=str(file.parent),artifacts={str(file):digest(file)}))
        return tid,file

    def test_reconnect_export(self):
        tid,file=self.fixture()
        r=export_task(Store(),tid,Store().task(tid),str(self.dest))
        self.assertEqual(digest(Path(r["bundle"])),r["bundle_sha256"])
        self.assertEqual(digest(self.dest/"result"/file.name),digest(file))
        with self.assertRaises(Problem):
            export_task(Store(),tid,Store().task(tid),str(self.dest))

    def test_damaged_result(self):
        tid,file=self.fixture()
        file.write_bytes(b"changed")
        with self.assertRaises(Problem):
            Store().task(tid)

    def test_outside_artifact(self):
        tid,file=self.fixture()
        path=file.parents[1]/"state.json"
        data=json.loads(path.read_bytes())
        data["artifacts"]={str(self.source):digest(self.source)}
        save(path,data)
        with self.assertRaises(Problem):
            Store().task(tid)

    def test_reconnect_invalidates_cache(self):
        pid=self.info["project_id"]
        Store().seed_cache(pid,self.table)
        Store().cached(pid).write_bytes(b"changed")
        self.assertIsNone(Store().cached(pid))
        self.source.write_bytes(b"changed")
        with self.assertRaises(Problem):
            Store().get(pid)

    def test_startup_diagnostics(self):
        d=error(EditorStartTimeout("window","active_page",30001,100))
        self.assertEqual(d["startup_stats"],dict(elapsed_ms=30001,polls=100))
        self.assertFalse(d["retryable"])
        self.assertNotIn("startup_stats",error(EditorStartTimeout("window","private","private",-1)))
