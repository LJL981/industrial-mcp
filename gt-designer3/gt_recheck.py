"""Offline evidence for GTY empty-template, reference and source-free builds."""
from collections import Counter
from pathlib import Path
import hashlib
import json
from gt_checks import require
from gt_context import digest
from gtd_export import load_export, records

FILES=("project.GTY","screens.csv","before_save.csv","objects.csv","check.csv")


def _file(file):
    require(file.is_absolute() and not file.drive.startswith("\\\\") and ".." not in file.parts
            and ":" not in str(file)[2:] and not any(p.is_symlink() or p.is_junction() for p in (file,*file.parents))
            and file.is_file(),"仅接受普通本地绝对路径，证据必须齐全")
    limit=64 if file.name=="project.GTY" else 48
    require(0<file.stat().st_size<=limit*1024**2,"证据文件为空或超出大小限制")
    return digest(file)


def manifest(root,*,creation=False):
    names=FILES+("created_screens.csv",) if creation else FILES
    return {name:_file(root/name) for name in names}


def _unique(items):
    result=dict(items)
    require(len(result)==len(items),"回执 JSON 字段重复")
    return result


def _same(a,b):
    def canonical(d):
        return json.dumps(d,ensure_ascii=False,sort_keys=True,allow_nan=False,separators=(",",":"))
    return canonical(a)==canonical(b)


def _check(path):
    lines=load_export(path)
    require(len(lines)>=5 and lines[:4]==[["数据检查一览表"],["对象画面:全部画面"],[],
                ["信息号","种类","画面","内容","对象ID"]] and lines[-1]==["","","","数据检查结束。",""],
            "检查表未覆盖全部画面、表头或末行不符")
    issues=lines[4:-1]
    require(all(len(r)==5 and r[1] in ("错误","警告") and r[0] and r[3] for r in issues),
            "原厂检查行无法识别")
    counts=Counter(r[1] for r in issues)
    return dict(errors=counts["错误"],warnings=counts["警告"])


def _objects(path,plan=None):
    table=load_export(path)
    require(len(table)>5 and table[0]==["搜索一览表"] and table[2]==["搜索范围:全部画面"]
            and len(table[1])==1 and table[1][0].startswith("搜索对象:") and not table[3]
            and {"种类","画面","字体","文本(中)","数据格式","显示格式","小数位数","OFF=ON"}.issubset(table[4]),
            "对象表范围或属性列缺失")
    from gt_reference_controls import KINDS,check_columns
    if plan is not None:
        check_columns(plan,table)
    rows=records(path)
    for row in rows:
        expected=int(row["kind"]=="画面切换开关" or bool(plan and plan.page_creation and row["kind"] in KINDS))
        require(len(row["fields"].get("子记录",[]))==expected,"控件状态数量不符")
    return rows


def compare_stages(plan,before,after,*,layouts=None):
    """Verify two distinct exports without claiming their provenance or starting GT."""
    from gt_contracts import compare_rows
    from gt_builder import verify
    sources=[before,after]
    paths=[Path(source.path) for source in sources]
    require(plan.page_creation and all(p.suffix.lower()==".csv" for p in paths)
            and all(_file(p)==s.sha256 for p,s in zip(paths,sources)),
            "需提供引用建页的两份对象 CSV 和准确摘要")
    require(not paths[0].samefile(paths[1]),"两阶段不能使用同一文件")
    rows=[_objects(p,plan) for p in paths]
    require(all(_file(p)==s.sha256 for p,s in zip(paths,sources)),"阶段复核期间对象表发生变化")
    result=dict(scope="caller_exports_only",rows_identical=rows[0]==rows[1],
                native_check=False,cold_reopen_verified=False,delivery_ready=False)
    for key,items,spec in zip(("before_save","after_reopen"),rows,sources):
        check=compare_rows(plan,items)
        diffs=[c for c in check["checks"] if c["status"]!="matched"]
        from gt_browser_rows import identity
        phase=dict(sha256=spec.sha256,objects=len(items),counts=check["counts"],differences=diffs,
                   row_identity=identity(items))
        try:
            proof=verify(plan,items)
            phase.update(font_records=proof["font_records"],fields_match=not diffs)
        except (ValueError,KeyError,TypeError) as exc:
            phase.update(fields_match=False,reason=str(exc)[:360])
        if layouts and layouts["groups"]:
            from gt_build_review import compare_sequences
            phase["sequence_comparison"]=compare_sequences(layouts,check["checks"],items)
        result[key]=phase
    result["consistent"]=result["rows_identical"] and all(result[k]["fields_match"] and result[k]["row_identity"]["unique"]
                                                    for k in ("before_save","after_reopen"))
    return result


def _inventory(plan,r,root):
    from gt_blank import check_screens
    if plan.page_creation:
        from gt_page_creation import verify_creation
        return verify_creation(plan,r,load_export(root/"created_screens.csv"),load_export(root/"screens.csv"))
    pages=check_screens(plan,load_export(root/"screens.csv"))
    windows={p.screen:[p.width,p.height] for p in plan.pages if p.screen.startswith("W-")}
    before,cold=r["template_check"],r["cold_inventory"]
    require(before["source_sha256"]==plan.empty_template.sha256 and before["initial_objects"]==0 and
            before["created_pages"] is False and r["created_pages"] is False and
            r["build_origin"]=="empty_template" and r["template_checked"] is True and r["source_unchanged"] is True,
            "空页模板来源或空白证据不符")
    require(cold["pages"]==pages and cold["tree_verified"] is True and cold["active_pages_verified"] is True
            and cold["window_sizes"]==windows==r["window_sizes"] and cold["display"]==r["display"]
            and cold["display"]["model"]==plan.model and cold["display"]["logical_resolution"]==[plan.width,plan.height]
            and all(before.get(k)==v for k,v in cold.items()),"尺寸、标题、机型或画面清单不符")
    return pages


def _settings(plan,r):
    from gt_switching import verify
    from gt_overlay import verify_receipt
    verify_receipt(plan,r)
    from gt_numeric_input import verify_receipt as check_inputs
    check_inputs(plan,r)
    if plan.screen_switch:
        sw=r["screen_switch"]
        require(_same(sw,verify(plan.screen_switch,sw,sw["cold"])),"控制字证据不符")
    else:
        require("screen_switch" not in r,"回执包含额外控制字")
    from gt_dynamic import string_evidence
    codes=[dict(screen=p.screen,x=i.x,y=i.y,kind=i.kind,device=i.device,code=i.character_code,
                display_digits=i.display_digits or 6,protocol_verified=False,input_terminator="空格" if i.kind=="字符串输入" else None,
                **string_evidence(i))
           for p in plan.pages for i in p.items if i.character_code]
    earlier=[c["character_before_save"] for c in r["font_changes"] if "character_before_save" in c]
    require(_same(r.get("character_codes",[]),codes) and _same(earlier,codes),"字符代码与保存前、冷开证据不符")
    return codes


def _review(plan,source):
    from gt_builder import verify
    from gt_contracts import compare_rows
    from gt_acceptance import evaluate
    from gt_migration import evidence
    from gt_background import check_proof,IsolationError
    receipt=Path(source.path)
    require(plan.checked_pages and receipt.name=="receipt.json","须提供建页或空页模板清单及同目录 receipt.json")
    root=receipt.parent
    require(_file(receipt)==source.sha256,"回执 SHA256 不符")
    raw=receipt.read_bytes()
    require(hashlib.sha256(raw).hexdigest()==source.sha256,"读取回执期间文件变化")
    r=json.loads(raw,object_pairs_hook=_unique)
    require(isinstance(r,dict) and isinstance(r.get("plan"),dict),"回执缺少工程清单")
    # Never open a path obtained from the receipt. The caller can relocate
    # a byte-identical template. The two hashes must still match exactly.
    requested=plan.model_dump()
    creation=bool(plan.page_creation)
    # Old, previously supported numeric displays did not serialize the optional
    # input event fields. A missing field is equivalent only to absent input data.
    prior_pages=r["plan"].get("pages")
    if isinstance(prior_pages,list):
        for p,q in zip(requested["pages"],prior_pages):
            if not isinstance(q,dict) or not isinstance(q.get("items"),list):
                continue
            for item,prior in zip(p["items"],q["items"]):
                if isinstance(prior,dict) and "display_digits" not in prior and item["display_digits"] is None:
                    del item["display_digits"]
                n=item["number_spec"]
                if n and isinstance(prior,dict) and isinstance(prior.get("number_spec"),dict):
                    for k in ("completion_source","cancel_bit","timeout_ms","input_configuration"):
                        if n[k] is None and k not in prior["number_spec"]:
                            del n[k]
    if not creation and "page_creation" not in r["plan"]:
        requested.pop("page_creation")  # 0.9.99
    spec=plan.page_creation.window_source if creation else plan.empty_template
    if spec:
        def origin(p):
            return p["page_creation"]["window_source"] if creation else p["empty_template"]
        original=origin(r["plan"])["path"]
        require(isinstance(original,str) and original,"原始空页来源路径缺失")
        origin(requested)["path"]=original
    require(_same(r["plan"],requested),"回执与当前清单不符")
    hashes=manifest(root,creation=creation)
    require(hashes==r.get("evidence_sha256") and r["project"]=="project.GTY"
            and hashes["project.GTY"]==r["sha256"] and (root/"project.GTY").stat().st_size==r["size_bytes"],
            "工程或原厂证据摘要不符")
    try:
        check_proof(r["isolation"],True)
    except IsolationError as e:
        raise ValueError("回执隔离记录不符") from e
    require(r["isolation"]["job_drained"] is True and r["isolation"]["input_samples"]>0 and
            r["cold_reopen"] is True and r["native_check"] is True,"隔离回收或冷开核验记录缺失")
    from gt_reference_controls import KINDS
    if ("monitor" in r["isolation"] or (plan.page_creation and plan.page_creation.method=="native")
            or (plan.page_creation and any(
            i.kind in KINDS for p in plan.pages for i in p.items))):
        monitor=r["isolation"]["monitor"]
        require(monitor["window_guard_verified"] is True and monitor["job_drained"] is True and
                monitor["launcher_started"] is True and monitor["first_anomaly"] is None and
                monitor["input_samples"]==r["isolation"]["input_samples"]>1 and
                monitor["coverage"] in ("input_observed","no_input_observed"),"原厂作业监测异常或覆盖不足")
    pages=_inventory(plan,r,root)
    codes=_settings(plan,r)
    if "property_pass" in r or "properties_verified" in r.get("steps",{}):
        from gt_property_pass import verify_log
        verify_log(plan,r.get("property_pass"))
    summary=_check(root/"check.csv")
    rows=_objects(root/"objects.csv",plan)
    prior=_objects(root/"before_save.csv",plan)
    require(prior==rows,"保存前与冷开对象或状态发生变化")
    from gt_browser_rows import identity
    row_identity=identity(rows) if creation else None
    if creation:
        require(row_identity["unique"],"新建页原厂对象 ID、位置或子记录不唯一")
    proof=verify(plan,rows)
    checks=compare_rows(plan,rows)
    counts=checks["counts"]
    absent=Counter(c["field"] for c in checks["checks"] if c["status"]=="unknown")
    require(counts.get("mismatch",0)==0 and absent==Counter(character_code=len(codes),
            byte_order=sum("byte_order" in c for c in codes),window_config=len(plan.overlays),
            write_completion=len(r.get("input_settings",[]))),
            "对象表中存在清单外差异或未知字段")
    states=evidence(rows)
    states.update(library_verified=False,groups=[])
    graded=evaluate(plan,rows,summary,r["communication"],states)
    expected=dict(**summary,**graded,screens=len(pages),objects=len(rows),font_records=proof["font_records"],
                  font_states=proof["font_states"],matches=proof["matches"],fonts_by_family=states["fonts_by_family"],
                  evidence=states)
    require(all(k in r and _same(r[k],v) for k,v in expected.items()) and
            _same(r.get("number_formats",[]),proof["number_formats"]),"回执中的计数、状态、绑定或检查结论与重算不符")
    by_object={}
    targets={(p.screen,i.x,i.y,i.kind):i.target for p in plan.pages for i in p.items if i.target}
    for f in proof["font_states"]:
        by_object.setdefault((f["screen"],f["x"],f["y"],f["kind"]),[]).append(f)
    for c in r["font_changes"]:
        key=tuple(c[k] for k in ("screen","x","y","kind"))
        if key[-1] in ("字开关","位开关","位指示灯"):
            require(c.get("writer") in ("reference_properties","reference_grid"),"缺少操作控件写入路径")
        if c.get("writer")=="switch_grid" or "target" in c:
            require(creation and key[-1]=="画面切换开关" and c.get("writer")=="switch_grid" and
                    key in targets and c.get("target")==targets[key],"切换开关属性表的目标与清单不符")
        if c.get("writer")=="data_grid":
            from gt_formats import _DATA_PROPS
            box=c.get("initial_box")
            require(creation and key[-1] in _DATA_PROPS and c.get("before")=="UD黑体"
                    and c.get("requested")=="UD明朝" and isinstance(box,list)
                    and len(box)==4 and all(type(v) is int for v in box)
                    and box[2:]==[_DATA_PROPS[key[-1]][1],80]
                    and abs(box[0]-key[1])<=1 and abs(box[1]-key[2])<=1,"数据控件原始字族或选择框不符")
        if c.get("writer") in ("reference_grid","switch_grid"):
            box=c.get("initial_box")
            require(creation and (key[-1] in KINDS or key[-1]=="画面切换开关") and
                    isinstance(box,list) and len(box)==4 and all(type(v) is int for v in box)
                    and min(box[2:])>0 and abs(box[0]-key[1])<=1 and abs(box[1]-key[2])<=1,
                    "新控件的初始选择框证据不符")
        require(key in by_object and key[-1]!="文本" and c["method"]=="new_native_object" and
                c["requested"]==c["selected"]==by_object[key][0]["actual"] and
                _same(c["before_save_states"],by_object.pop(key)),"保存前字族证据不符")
    require(all(k[-1]=="文本" for k in by_object),"缺少保存前控件记录")
    from gt_blank import read
    origin_fields=(dict(window_source_sha256=spec.sha256 if spec else None,external_window_source=bool(spec),
                        added=r["creation_check"]["added"]) if creation else dict(template_sha256=spec.sha256))
    if spec:
        origin_fields["window_source_bytes" if creation else "template_bytes"]=len(read(spec))
    require(hashes==manifest(root,creation=creation) and _file(receipt)==source.sha256,"复核期间证据文件变化")
    return dict(build_origin=r["build_origin"],scope="offline_creation_evidence" if creation else "offline_template_evidence",
                consistent=True,checks_clean=graded["native_passed"],
                plan_matched=graded["plan_matched"],review_count=graded["review_count"],**summary,
                screens=len(pages),objects=len(rows),font_records=proof["font_records"],font_families=states["fonts_by_family"],
                object_checks=counts,row_identity=row_identity,navigation=[dict(source=row["screen"],target_type=row["fields"]["切换画面种类"],
                    target_number=row["fields"]["画面编号"]) for row in rows if row["kind"]=="画面切换开关"],
                writers=dict(Counter(c.get("writer","legacy") for c in r["font_changes"])),
                bindings=len(graded["bindings"]),number_formats=proof["number_formats"],
                project_sha256=hashes["project.GTY"],size_bytes=r["size_bytes"],receipt_sha256=source.sha256,
                **origin_fields,
                receipt_only=dict(character_codes=codes,screen_switch=r.get("screen_switch"),window_sizes=r["window_sizes"],
                                  overlay_configuration=r.get("overlay_configuration"),input_settings=r.get("input_settings",[]),
                                  communication=r["communication"],isolation=True,
                                  **(dict(creation_steps=True,zero_objects=True) if creation else {})),
                created_pages=creation,native_check=False,editor_started=False,simulation=False,online=False,
                project_reparsed=False,authenticity_verified=False,delivery_ready=False)


def review(plan,source):
    try:
        return _review(plan,source)
    except (OSError,KeyError,TypeError,IndexError,AttributeError,RecursionError) as exc:
        raise ValueError("证据缺失或回执结构无效") from exc
