"""Generated fixtures only. Exercise the public review route without dispatch."""
import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, IsolatedAsyncioTestCase
from unittest.mock import patch
from gt_acceptance import evaluate
from gt_builder import Plan, PLC, verify
from gt_context import digest
from gt_contracts import ObjectExport
from gt_migration import evidence
import gt_recheck as recheck
import server
from test_v0995 import plan, txt


def write_table(path,rows):
    with path.open("w",encoding="utf-8-sig",newline="") as f:
        csv.writer(f).writerows(rows)


def seal(file,r):
    file.write_text(json.dumps(r,ensure_ascii=False),"utf8")
    return ObjectExport(path=str(file),sha256=digest(file))


def make(test):
    d=TemporaryDirectory()
    test.addCleanup(d.cleanup)
    root=Path(d.name).resolve()
    template=root/"in.GTY"
    template.write_bytes(b"unparsed fixture")
    project=root/"project.GTY"
    project.write_bytes(b"test output")
    p=Plan(**dict(plan(txt()).model_dump(),empty_template=dict(path=str(template),sha256=digest(template))))
    items=[["搜索一览表"],["搜索对象:文本"],["搜索范围:全部画面"],[],
           "种类 画面 字体 文本(中) 数据格式 显示格式 小数位数 OFF=ON 动作设置 对象ID 监视软元件 偏置软元件 X坐标 Y坐标 宽度 高度".split(),
           ["文本","B-1","UDP明朝","文字"]+[""]*8+["10","12","60","30"]]
    for dest in ("objects.csv","before_save.csv"):
        write_table(root/dest,items)
    write_table(root/"screens.csv",items[:4]+[["种类","画面","标题"],["基本画面","B-1",""]])
    write_table(root/"check.csv",[["数据检查一览表"],["对象画面:全部画面"],[],
                ["信息号","种类","画面","内容","对象ID"],["","","","数据检查结束。",""]])
    rows=recheck._objects(root/"objects.csv")
    proof=verify(p,rows)
    proof.pop("number_formats")
    net=dict(plc=PLC[p.plc],interface="以太网")
    summary=dict(errors=0,warnings=0)
    states=evidence(rows)
    states.update(groups=[])
    display=dict(model=p.model,logical_resolution=[p.width,p.height])
    cold=dict(display=display,pages={"B-1":""},window_sizes={},tree_verified=True,active_pages_verified=True)
    iso=dict(policy="private_station_only",station="GTMCP_"+"a"*32,desktop="Work",
             input_desktop=False,station_visible=False,job_verified=True,private_clipboard=True,
             foreground_fallback=False,job_drained=True,input_samples=7)
    r=dict(plan=p.model_dump(),evidence_sha256=recheck.manifest(root),project=project.name,sha256=digest(project),
           size_bytes=project.stat().st_size,screen_count=1,cold_inventory=cold,display=display,window_sizes={},
           template_check=dict(**cold,source_sha256=digest(template),initial_objects=0,created_pages=False),
           isolation=iso,created_pages=False,build_origin="empty_template",template_checked=True,
           cold_reopen=True,source_unchanged=True,native_check=True,communication=net,font_changes=[],
           screens=1,objects=1,fonts_by_family=states["fonts_by_family"],evidence=states,
           **proof,**summary,**evaluate(p,rows,summary,net,states))
    return p,root/"receipt.json",r


class Recheck(TestCase):
    def test_relocated_template_requires_matching_bytes(self):
        p,file,r=make(self)
        source=seal(file,r)
        new=file.parent/"copy.GTY"
        new.write_bytes(Path(p.empty_template.path).read_bytes())
        p.empty_template.path=str(new)
        self.assertTrue(recheck.review(p,source)["consistent"])
        new.write_bytes(b"different file")
        with self.assertRaises(ValueError):
            recheck.review(p,source)

    def test_incomplete_states_are_rejected(self):
        p,file,r=make(self)
        target=file.parent/"objects.csv"
        original=recheck.load_export(target)
        for change in (original[:2]+[["搜索范围:当前画面"]]+original[3:],
                       original+[["条件 ON"]+[""]*15]):
            write_table(target,change)
            r["evidence_sha256"]=recheck.manifest(file.parent)
            with self.assertRaises(ValueError):
                recheck.review(p,seal(file,r))

    def test_consistency_is_not_release(self):
        p,file,r=make(self)
        report=recheck.review(p,seal(file,r))
        self.assertTrue(report["consistent"] and report["checks_clean"])
        self.assertFalse(any(report[k] for k in ("created_pages","native_check","editor_started","project_reparsed",
                                                  "authenticity_verified","delivery_ready","online","simulation")))

    def test_changed_bytes_in_each_file(self):
        p,file,r=make(self)
        source=seal(file,r)
        for name in recheck.FILES+("receipt.json",):
            f=file.parent/name
            saved=f.read_bytes()
            f.write_bytes(saved+b" ")
            with self.subTest(name=name),self.assertRaises(ValueError):
                recheck.review(p,source)
            f.write_bytes(saved)

    def test_mismatched_claims_even_with_new_receipt_hash(self):
        p,file,r=make(self)
        for key,val in (("screens",3),("font_states",[]),("isolation",{}),("created_pages",True),
                        ("template_checked",False),("window_sizes",{"W-1":[800,480]}),("errors",2),
                        ("character_codes",[{}]),("switch_states",[{}]),("screen_switch",{}),
                        ("cold_reopen",False),("native_passed",False),("delivery_ready",False)):
            with self.subTest(key=key),self.assertRaises(ValueError):
                recheck.review(p,seal(file,{**r,key:val}))
        p.pages[0].items[0].text="改动"
        with self.assertRaisesRegex(ValueError,"当前清单"):
            recheck.review(p,seal(file,r))

    def test_non_native_or_partial_report(self):
        p,file,r=make(self)
        check=file.parent/"check.csv"
        original=recheck.load_export(check)
        warn=["W1","警告","B-1","示例",""]
        for modified in (original[:-1],original[:1]+[["对象画面:当前画面"]]+original[2:],
                         original[:-1]+[warn,original[-1]],original[:-1]+[["X"],original[-1]]):
            write_table(check,modified)
            r["evidence_sha256"]=recheck.manifest(file.parent)
            with self.assertRaises(ValueError):
                recheck.review(p,seal(file,r))
        write_table(check,original[:-1]+[warn,original[-1]])
        r.update(warnings=1,native_passed=False,delivery_ready=False,verification="review_required",
                 review_required=True,evidence_sha256=recheck.manifest(file.parent))
        result=recheck.review(p,seal(file,r))
        self.assertTrue(result["consistent"])
        self.assertFalse(result["checks_clean"])

    def test_rehashed_wrong_rows(self):
        for f in ("objects.csv","before_save.csv","screens.csv"):
            p,file,r=make(self)
            target=file.parent/f
            table=recheck.load_export(target)
            table[-1][1]="B-2"
            write_table(target,table)
            r["evidence_sha256"]=recheck.manifest(file.parent)
            with self.assertRaises(ValueError):
                recheck.review(p,seal(file,r))

    def test_path_and_duplicate_json(self):
        p,file,r=make(self)
        file.write_text('{"plan":{},"plan":{}}',"utf8")
        with self.assertRaisesRegex(ValueError,"重复"):
            recheck.review(p,ObjectExport(path=str(file),sha256=digest(file)))
        for path in ("receipt.json",r"\\remote\folder\receipt.json",str(file.parent/".."/"receipt.json")):
            with self.assertRaises(ValueError):
                recheck.review(p,ObjectExport(path=path,sha256=digest(file)))


class Route(IsolatedAsyncioTestCase):
    async def test_no_execution_path(self):
        build=server.app._tool_manager.get_tool("gt_build").fn
        p,file,r=make(self)
        ref=seal(file,r)
        with patch("gt_build_jobs.run") as dispatch,patch("gt_background.execute") as job:
            good=await build(plan=p,evidence_receipt=ref)
            self.assertEqual(good["state"],"reviewed")
            self.assertFalse(good["executable"] or good["native_check"] or good["delivery_ready"] or good["dispatched"])
            self.assertNotIn("next_args",good)
            for extra in (dict(dry_run=False),dict(output="blocked"),dict(task_id="B"),dict(screen_export=ref),
                          dict(resume=True),dict(object_export=ref),dict(samples=[])):
                self.assertFalse((await build(plan=p,evidence_receipt=ref,**extra))["ok"])
            dispatch.assert_not_called()
            job.assert_not_called()
