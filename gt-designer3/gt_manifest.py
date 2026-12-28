"""Complete, version-bound exports over the same rows used by gt_check."""
from collections import Counter, defaultdict
import csv
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from uuid import uuid4

import gt_analysis as analysis
from gt_checks import require
from gt_context import Problem, Store, digest
from gtd_export import token

_FORMULA = re.compile(r"[\s\x00-\x1f\ufeff]*[=+@＝＋－＠-]")


def _destination(output):
    if output:
        path = Path(output)
        require(path.name and path.name != ".." and not path.is_reserved()
                and not path.name.endswith((".", " ")) and ":" not in path.name, "请指定新的本地目录名")
        require(".." not in path.parts,"输出路径不能包含上级跳转")
        dest = path.absolute()
    else:
        dest = Store().root / "manifests" / uuid4().hex
    require(not dest.drive.startswith("\\\\") and ".." not in dest.parts, "请提供本地目录，不能包含上级跳转")
    for part in reversed(dest.parents):
        require(not part.is_symlink() and not part.is_junction(), "输出路径不能包含链接")
        if part.name:
            require(not part.is_reserved() and not part.name.endswith((".", " ")) and ":" not in part.name,
                    "父目录名称无效")
            require(not part.exists() or part.is_dir(),"父路径不是目录")
    dest.parent.mkdir(parents=True, exist_ok=True)
    if os.path.lexists(dest):
        raise Problem("OUTPUT_EXISTS", "输出已存在，请指定新的目录名")
    return dest


def csv_encoding(path):
    raw=Path(path).read_bytes()
    if raw.startswith((b"\xff\xfe",b"\xfe\xff")):
        return "utf-16"
    try:
        raw.decode("utf-8-sig")
        return "utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf-8"
    except UnicodeDecodeError:
        raw.decode("gb18030")
        return "gb18030"


def _cell(value):
    """Prevent project or comment contents becoming spreadsheet formulas."""
    if not isinstance(value, str):
        return value
    if value.startswith(("\t", "\r", "\n")) or _FORMULA.match(value):
        return "'" + value
    return value


def _csv(path, header, rows, expected):
    count = 0
    with path.open("x", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f, quoting=csv.QUOTE_ALL)
        writer.writerow(map(_cell, header))
        for line in rows:
            require(len(line) == len(header), f"{path.name} 导出列不完整")
            writer.writerow(map(_cell, line))
            count += 1
    require(count == expected, f"{path.name} 导出行数不符")
    return dict(rows=count, sha256=digest(path), encoding="utf-8-sig")


def _json(path, data):
    with path.open("x", encoding="utf8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return digest(path)


def _check_addresses(addresses, reported):
    if reported is None:
        return None
    require(isinstance(reported, list), "reported_addresses 必须是地址字符串数组")
    seen = Counter()
    for item in reported:
        require(isinstance(item, str) and item.isascii() and token.fullmatch(item.strip()),
                "reported_addresses 每项须为单一地址，区分前导零，不接受区间或组合表达式")
        seen[item.strip().upper()] += 1
    expected = {a["device"] for a in addresses}
    missing = sorted(expected - seen.keys())
    extra = sorted(seen.keys() - expected)
    duplicates = {key: num for key, num in seen.items() if num > 1}
    return dict(match=not (missing or extra or duplicates), reported=len(reported), unique=len(seen),
                missing_count=len(missing), extra_count=len(extra), duplicate_count=len(reported)-len(seen),
                missing=missing, extra=extra, duplicates=duplicates)


def _languages(source_sha, languages):
    if languages is None:
        return None, None
    require(languages.get("sha256") == source_sha, "共享注释工程版本不一致")
    items = languages["items"]
    groups = dict(Counter(str(i["group"]) for i in items))
    require(languages.get("offset", 0) == 0 and languages["next_offset"] is None
            and len(items) == languages["total"] and groups == languages["counts"]
            and len({(i["group"], i["number"]) for i in items}) == len(items),
            "共享注释不完整、重号或组计数不匹配")
    return items, groups


def _tables(rows, info, languages, reported):
    summary = analysis.summary(rows)
    addresses = analysis.addresses(rows, limit=None)
    nav = analysis.navigation(rows, limit=None)
    comments, groups = _languages(info["sha256"], languages)
    pages = summary["pages"]
    by_device = defaultdict(list)
    for obj in rows:
        for device in set(obj["devices"]):
            by_device[device].append(obj["screen"])
    for entry in addresses["items"]:
        uses = by_device[entry["device"]]
        require(len(uses) == entry["objects"], "地址引用计数不一致")
        entry["screens"] = list(dict.fromkeys(uses))
    require(len(pages) == summary["screens"] and sum(p["objects"] for p in pages) == len(rows)
            and sum(summary["kinds"].values()) == len(rows), "画面或对象计数不一致")
    require(addresses["next_offset"] is None and
            len({i["device"] for i in addresses["items"]}) == len(addresses["items"]) == addresses["total"]
            == summary["addresses"] == sum(addresses["families"].values()), "地址明细缺失、重复或计数不一致")
    require(nav["next_offset"] is None and len(nav["items"]) == nav["total"] == nav["calls"] + nav["switches"]
            == nav["matched_count"] + nav["unmatched_count"] + nav["unresolved"], "画面引用计数不一致")
    counts = {k: summary[k] for k in ("screens", "basic", "windows", "objects", "subrecords",
                                      "controls", "kind_count", "addresses")}
    counts.update(unnumbered=len(rows)-summary["controls"], navigation=nav["total"],
                  languages=None if comments is None else len(comments))
    counts.update({k: nav[k] for k in ("switches", "calls", "matched_count", "unmatched_count",
                                      "unmatched_targets", "unresolved")})
    check = _check_addresses(addresses["items"], reported)
    details = dict(screens=pages, objects=rows, addresses=addresses["items"], navigation=nav["items"],
                   languages=comments, address_check=check)
    manifest = dict(schema="gt-manifest-v1", project_id=info["project_id"], source_sha256=info["sha256"],
                    series=info.get("series"), counts=counts, kinds=summary["kinds"],
                    families=addresses["families"], language_groups=groups, unmatched=nav["unmatched"],
                    address_check=check, scope=[summary["scope"], addresses["scope"], nav["scope"],
                    "按磁盘工程导出，未执行仿真或原厂检查。CSV 为 UTF-8 BOM，公式前缀加单引号，原值见 details.json。"])
    for key in ("object_table_sha256", "object_table_age_seconds", "object_table_origin", "display"):
        if key in info:
            manifest[key] = info[key]
    return manifest, details


def _write_tables(folder, data, counts):
    files = {}

    def table(name, header, lines, expected=None):
        path = folder / (name + ".csv")
        files[path.name] = _csv(path, header, lines, counts[name] if expected is None else expected)

    table("screens", ["画面", "对象数", "有编号对象数", "不同软元件数"],
          ([p["screen"], p["objects"], p["controls"], p["addresses"]] for p in data["screens"]))

    def entries(child):
        for r in data["objects"]:
            main = r["fields"]
            for fields in main.get("子记录", []) if child else [main]:
                yield r, fields

    for table_name, child in (("objects", False), ("subrecords", True)):
        # Keep the original main row as the join key even for unnumbered or identical objects.
        keys = list(dict.fromkeys(k for _, fields in entries(child) for k in fields if k not in ("row", "子记录")))
        table(table_name, ["主记录行号", "导出行号", "所属画面", "所属对象ID", *keys],
              ([r["row"], fields["row"] if child else r["row"], r["screen"], r["id"],
                *(fields.get(k, "") for k in keys)] for r, fields in entries(child)))

    table("addresses", ["软元件", "对象数", "字段引用次数", "涉及画面", "直接监视字"],
          ([a["device"], a["objects"], a["fields"], ",".join(a["screens"]), ",".join(a["monitor_words"])]
           for a in data["addresses"]))
    table("navigation", ["源画面", "对象ID", "主记录行号", "种类", "目标类型", "目标画面", "目标匹配"],
          ([n["screen"], n["id"], n["row"], n["kind"], n["target_type"], n["target"],
            {True:"已匹配", False:"导出未覆盖", None:"未解析"}[n["matched"]]] for n in data["navigation"]))
    if data["languages"] is not None:
        keys = list(dict.fromkeys(["group", "number", *(k for i in data["languages"] for k in i)]))
        table("languages", keys, ([i.get(k, "") for k in keys] for i in data["languages"]))
    check = data["address_check"]
    if check is not None:
        rows = [["遗漏", k, 0] for k in check["missing"]]
        rows += [["额外", k, check["duplicates"].get(k, 1)] for k in check["extra"]]
        rows += [["重复", k, n] for k, n in check["duplicates"].items()]
        table("address_check", ["差异类型", "软元件", "报告出现次数"], rows, len(rows))
    files["details.json"] = dict(sha256=_json(folder / "details.json", data))
    return files


def export_manifest(rows, info, output="", *, languages=None, reported_addresses=None, native=None):
    """Publish a new local directory only after validating counts, file hashes and source version."""
    def check_source():
        path = Path(info["path"])
        if not path.is_file() or digest(path) != info["sha256"]:
            raise Problem("STALE_PROJECT", "工程版本变化，请重新读取", "gt_project_info", path=str(path))

    check_source()
    dest = _destination(output)
    manifest, data = _tables(rows, info, languages, reported_addresses)
    with TemporaryDirectory(dir=dest.parent, prefix=".GTmanifest-") as temp:
        stage = Path(temp) / "data"
        stage.mkdir()
        files = _write_tables(stage, data, manifest["counts"])
        if native:
            from shutil import copyfile
            for key,name,expected in (("check","native_check.csv",native["check_sha256"]),
                                      ("export","native_objects.csv",info["object_table_sha256"])):
                copyfile(native[key],stage/name)
                if digest(stage/name)!=expected:
                    raise Problem("OUTPUT_CHANGED","原厂证据发生变化")
                files[name]=dict(sha256=expected,encoding=csv_encoding(stage/name))
            manifest["native"]=dict(native,check="native_check.csv",export="native_objects.csv")
            manifest["scope"][-1]="含原厂检查，未仿真。规范化 CSV 为 UTF-8 BOM，原值见 details.json。"
        sha = _json(stage / "manifest.json", dict(manifest, files=files))
        require(all(digest(stage / k) == v["sha256"] for k, v in files.items()), "导出文件校验失败")
        check_source()
        # The staging area is on the same volume. Windows rename never replaces an existing path.
        stage.rename(dest)
    check = manifest["address_check"]
    if check and len(json.dumps(check, ensure_ascii=False)) > 700:
        check = {k: v for k, v in check.items() if k not in ("missing", "extra", "duplicates")}
        check["detail"] = "address_check.csv"
    return dict(output=str(dest), manifest=str(dest/"manifest.json"), manifest_sha256=sha,
                counts=manifest["counts"], families=manifest["families"], language_groups=manifest["language_groups"],
                address_check=check, source_sha256=info["sha256"], source_unchanged=True, complete=True)
