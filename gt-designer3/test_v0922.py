"""Offline full-table exports. No editor, user project, or client config."""
import csv
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import patch

import gt_analysis
import gt_manifest
from gt_context import Problem, Store, digest
from gtd_export import records


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def read_json(path):
    return json.loads(path.read_text("utf8"))


class ManifestFixtures:
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, LOCALAPPDATA=str(self.root)))
        self.source = self.root / "shared.GTX"
        self.source.write_bytes(b"original")
        self.info = Store().info(self.source)
        self.dest = self.root / "新目录"
        self.table = self.root / "objects.csv"
        columns = ("画面", "种类", "对象ID", "动作设置", "监视软元件", "偏置软元件", "X坐标", "Y坐标",
                   "宽度", "高度", "画面种类", "画面编号", "文本(中)")
        with self.table.open("w", encoding="utf8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=columns)
            w.writeheader()
            w.writerows([
                {"画面":"B-1", "种类":"位开关 [条件 OFF]", "对象ID":"10000",
                 "监视软元件":"M1", "动作设置":"点动 M1", "文本(中)":"=1+1"},
                {"种类":"条件 ON", "监视软元件":"X0001", "文本(中)":" \t@A1"},
                {"画面":"B-2", "种类":"画面调用", "画面种类":"窗口画面", "画面编号":"1"},
                {"画面":"B-2", "种类":"画面调用", "画面种类":"窗口画面", "画面编号":"3"},
                {"画面":"B-2", "种类":"画面调用", "画面种类":"窗口画面", "画面编号":"3"},
                {"画面":"B-2", "种类":"画面切换开关", "对象ID":"10001", "监视软元件":"M1"},
                {"画面":"W-1", "种类":"文本", "文本(中)":"hello, \nworld"},
            ])
        self.rows = records(self.table)
        self.comments = dict(sha256=self.info["sha256"], offset=0, next_offset=None, total=2,
                             counts={"1":2}, items=[dict(group=1, number=3, T1="＝1+1", T2="中文"),
                                                    dict(group=1, number=4, T1="\n-1", Color="#FFC000")])

    def export(self, **kw):
        return gt_manifest.export_manifest(self.rows, self.info, self.dest, **kw)


class Manifest(ManifestFixtures, TestCase):
    def test_complete_counts_checksums_and_escaped_csv(self):
        result = self.export(languages=self.comments, reported_addresses=[" x0001 ", "M1"])
        self.assertTrue(result["source_unchanged"] and result["complete"] and result["address_check"]["match"])
        manifest = Path(result["manifest"])
        self.assertEqual(digest(manifest), result["manifest_sha256"])
        data = read_json(manifest)
        self.assertEqual(data["source_sha256"], digest(self.source))
        self.assertEqual(data["language_groups"], {"1":2})
        self.assertEqual(data["families"], {"M":1, "X":1})
        self.assertEqual(data["counts"], result["counts"])
        self.assertEqual(data["counts"], dict(screens=3, basic=2, windows=1, objects=6, subrecords=1, controls=2,
                         unnumbered=4, kind_count=4, addresses=2, navigation=4, calls=3, switches=1,
                         matched_count=1, unmatched_count=2, unmatched_targets=1, unresolved=1, languages=2))
        for name, item in data["files"].items():
            p = self.dest / name
            self.assertEqual(digest(p), item["sha256"])
            if p.suffix == ".csv":
                self.assertEqual(len(read_csv(p)), item["rows"])
        details = read_json(self.dest/"details.json")
        self.assertEqual(details["objects"], self.rows)
        self.assertEqual(details["languages"], self.comments["items"])
        self.assertEqual(details["addresses"][0]["screens"], ["B-1","B-2"])
        self.assertEqual(details["addresses"][0]["fields"], 3)
        self.assertEqual(read_csv(self.dest/"objects.csv")[0]["文本(中)"], "'=1+1")
        self.assertEqual(read_csv(self.dest/"objects.csv")[-1]["文本(中)"], "hello, \nworld")
        child, = read_csv(self.dest/"subrecords.csv")
        self.assertEqual((child["主记录行号"],child["导出行号"],child["文本(中)"]),("2","3","' \t@A1"))
        self.assertEqual([r["T1"] for r in read_csv(self.dest/"languages.csv")], ["'＝1+1", "'\n-1"])

    def test_duplicate_extra_missing_and_leading_zeros(self):
        result = self.export(reported_addresses=["M1","m1","X1","x1"])
        check = result["address_check"]
        self.assertFalse(check["match"])
        self.assertEqual((check["missing"], check["extra"], check["duplicates"]),
                         (["X0001"], ["X1"], {"M1":2,"X1":2}))
        self.assertEqual(check["duplicate_count"], 2)
        self.assertEqual(len(read_csv(self.dest/"address_check.csv")),4)
        self.assertIsNone(result["counts"]["languages"])
        self.assertFalse((self.dest/"languages.csv").exists())

    def test_no_partial_emission_or_inferred_ranges(self):
        for bad in (["M1-M3"], ["D0,D1"], ["@SUM(2)"], [1], "M1", ["  "]):
            with self.assertRaises(ValueError):
                self.export(reported_addresses=bad)
            self.assertFalse(self.dest.exists())
        for bad in (dict(next_offset=2),dict(offset=1),dict(total=4),dict(counts={"3":2}),
                    dict(sha256="b"*64),dict(items=self.comments["items"][:1]*2)):
            with self.assertRaises(ValueError):
                self.export(languages={**self.comments, **bad})
            self.assertFalse(self.dest.exists())

    def test_paged_navigation_has_global_counts(self):
        first = gt_analysis.navigation(self.rows,offset=1,limit=1)
        self.assertEqual(len(first["items"]),1)
        self.assertEqual((first["matched_count"],first["unmatched_count"],first["unmatched_targets"],
                          first["unresolved"]),(1,2,1,1))
        with self.assertRaises(ValueError):
            gt_analysis.addresses(self.rows,limit=1001)
        with self.assertRaises(ValueError):
            gt_analysis.navigation(self.rows,offset=1,limit=None)

    def test_lite_receipt_and_more_than_one_thousand_rows(self):
        rows = [dict(screen="B-1", id="", row=n+1, devices=[f"M{n}"], refs=[dict(device=f"M{n}")],
                     fields={"画面种类":"窗口画面", "画面编号":"1"}, kind="画面调用") for n in range(1201)]
        result = gt_manifest.export_manifest(rows, self.info, reported_addresses=[])
        self.assertLess(len(json.dumps(result, ensure_ascii=False)),4000)
        self.assertFalse(result["address_check"]["match"])
        self.assertEqual(result["address_check"]["missing_count"],1201)
        dest = Path(result["output"])
        self.assertEqual(dest.parent,Store().root/"manifests")
        for name in ("addresses", "navigation", "address_check"):
            self.assertEqual(len(read_csv(dest/(name+".csv"))),1201)
        self.assertEqual(len(read_json(dest/"manifest.json")["address_check"]["missing"]),1201)

    def test_no_overwrite_and_no_staging_left(self):
        nested=self.dest.parent/"missing"/"nested"
        gt_manifest.export_manifest(self.rows,self.info,nested)
        self.assertTrue((nested/"manifest.json").is_file())
        self.dest.mkdir()
        with self.assertRaises(Problem) as err:
            self.export()
        self.assertEqual(err.exception.data["error_code"],"OUTPUT_EXISTS")
        self.assertEqual(list(self.dest.iterdir()),[])
        with patch("gt_manifest._json", side_effect=OSError("disk full")), self.assertRaises(OSError):
            gt_manifest.export_manifest(self.rows, self.info, self.dest/"new")
        self.assertEqual(list(self.dest.iterdir()),[])

    def test_source_changed_during_export(self):
        write = gt_manifest._json
        def change(path, data):
            sha = write(path,data)
            if path.name=="manifest.json":
                self.source.write_bytes(b"updated by test")
            return sha
        with patch("gt_manifest._json",side_effect=change), self.assertRaises(Problem) as err:
            self.export()
        self.assertEqual(err.exception.data["error_code"],"STALE_PROJECT")
        self.assertFalse(self.dest.exists())
        self.assertFalse(list(self.root.glob(".GTmanifest-*")))


class ManifestTool(ManifestFixtures, IsolatedAsyncioTestCase):
    async def test_lite_full_language_pages_then_reuse(self):
        from gt_compact import register
        from server import EngineeringMCP

        app = EngineeringMCP("manifest-test")
        app.profile = "lite"
        register(app, "lite")
        pid = self.info["project_id"]
        Store().seed_cache(pid, self.table, {"logical_resolution":[800,480]})
        args = dict(project_id=pid, mode="manifest", output=str(self.dest), include_languages=True,
                    reported_addresses=["M1"])
        comments = [dict(group=1, number=i+1, T1="标签") for i in range(1003)]

        async def query(tool, params):
            self.assertEqual(tool, "gt_gtx_comments")
            pos = params["offset"]
            return dict(sha256=self.info["sha256"], items=comments[pos:pos+1000], offset=pos,
                        total=1003, next_offset=1000 if not pos else None, counts={"1":1003})

        with patch("gt_background.execute", side_effect=query) as reader:
            for bad in (dict(offset=1), dict(screen="B-1"), dict(mode="inventory")):
                _, blocked = await app.call_tool("gt_check", {**args, **bad})
                self.assertFalse(blocked["ok"])
            self.assertFalse(self.dest.exists())
            reader.assert_not_called()
            blocks, receipt = await app.call_tool("gt_check",args)
            self.assertTrue(receipt["ok"],receipt)
            self.assertLessEqual(len(blocks[0].text),4000)
            self.assertEqual(receipt["counts"]["languages"],1003)
            self.assertEqual(receipt["address_check"]["missing"],["X0001"])
            self.assertFalse(receipt["language_cache_hit"])
            self.assertEqual(receipt["object_table_sha256"],digest(self.table))
            self.assertEqual(read_json(self.dest/"details.json")["languages"],comments)
            _, cached = await app.call_tool("gt_check",{**args,"output":""})
            self.assertTrue(cached["ok"] and cached["language_cache_hit"],cached)
            self.assertEqual(reader.await_count,2)
