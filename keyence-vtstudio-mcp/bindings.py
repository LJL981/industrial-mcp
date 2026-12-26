"""Join native VT cross-reference evidence with exact offline control identities."""

import csv
import io
import json
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

import record_evidence
from offline import FIELDS, parse, read_stream, safe_cell

CLOSE_ACTIONS = {(w, 5, f) for w in ("1", "2", "3") for f in (0x10, 0x2000)} | {
    ("G", 6, 0x1000),
    ("G", 6, 0x2800),
}

HEADER = ["软元件编号", "B/W", "页", "窗口", "标号"]
FILTERS = [
    ["页", "所有页"],
    ["窗口", "所有窗口"],
    ["PLC", "所有PLC"],
    ["站号", "所有站号"],
    ["软元件类型", "所有类型"],
]


def read_csv(raw, mode):
    if not raw.endswith(b"\n"):
        raise ValueError("交叉参考文件未完整结束")
    encoding = "utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "gbk"
    rows = csv.reader(io.StringIO(raw.decode(encoding), newline=""), strict=True)
    filters = FILTERS + [
        ["显示软元件", {"first": "仅首软元件", "all": "所有软元件"}[mode]]
    ]
    for expected in filters + [[], HEADER]:
        row = next(rows, None)
        if row is None or (row != expected and row != expected + [""]):
            raise ValueError(f"交叉参考格式或范围不符 {expected!r}")
    result = []
    for row in rows:
        if not row:
            continue
        if len(row) == 6 and not row[-1]:
            row.pop()
        if len(row) != 5 or not row[0]:
            raise ValueError(f"交叉参考行异常 {rows.line_num}")
        result.append(tuple(row))
    return result


def associate(controls, first, all_refs):
    keys = Counter((c["page"], c["window"], c["label"]) for c in controls)
    spaced = defaultdict(set)
    for page, window, label in keys:
        if len(label.split()) != 1 or label != label.strip():
            spaced[page, window].add(label)
    evidence = defaultdict(set)
    for mode, refs in [("first", first), ("all", all_refs)]:
        for address, bw, page, window, labels in refs:
            parts = labels.split()
            issue = ""
            if not parts:
                issue = "no_label"
            elif any(" " + v + " " in " " + labels + " " for v in spaced[page, window]):
                issue = "ambiguous_separator"
            for label in [labels] if issue else parts:
                key = page, window, label
                reason = issue
                if "?" in label or "?" in address or "\ufffd" in label + address:
                    reason = "encoding_loss"
                elif not reason and not keys[key]:
                    reason = "native_only"
                elif not reason and keys[key] != 1:
                    reason = "duplicate_label"
                evidence[key, address, bw, reason].add(mode)
    links = defaultdict(list)
    review = []
    for (key, address, bw, reason), modes in sorted(evidence.items()):
        if "all" not in modes:
            reason = reason or "not_in_full_export"
        ref = dict(
            address=address, bw=bw, scope="first" if "first" in modes else "expanded"
        )
        if reason:
            review.append(
                dict(zip(["page", "window", "label"], key), **ref, reason=reason)
            )
        else:
            links[key].append(ref)
    records = []
    for c in controls:
        key = c["page"], c["window"], c["label"]
        refs = links.get(key, [])
        state = (
            "matched"
            if refs
            else ("duplicate_label" if keys[key] != 1 else "no_unique_reference")
        )
        records.append(dict(**c, status=state, references=refs))
    return records, review


def write_csv(path, fields, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(fields)
        for row in rows:
            writer.writerow([safe_cell(row.get(field, "")) for field in fields])


def location(record):
    return tuple(
        record[k] for k in ("page", "window", "offset", "label", "anchor_x", "anchor_y")
    )


def prepare(tmp, page_ids, verify):
    stream = read_stream(tmp / "snapshot.vfx")
    ids, offline = parse(stream)
    if sorted(ids) != sorted(page_ids):
        raise ValueError("磁盘页号与原厂目录不一致，停止关联")
    raw = {m: (tmp / (m + ".csv")).read_bytes() for m in ("first", "all")}
    refs = {m: read_csv(v, m) for m, v in raw.items()}
    records, review = associate(offline["controls"], refs["first"], refs["all"])
    va = None
    if verify:
        va = record_evidence.annotate(stream, records, refs["first"], refs["all"])
    return records, review, raw, refs, va


def accounted_groups(records, first, full):
    """Every native occurrence must have an independently verified owner."""
    actual = Counter(
        (r["page"], r["window"], r["label"], ref["address"], ref["bw"])
        for r in records
        if r["status"] == "record_verified"
        for ref in r["references"]
    )
    primary, expanded = record_evidence.counts(first), record_evidence.counts(full)
    bad = {
        k[:3]
        for k in primary.keys() | expanded.keys() | actual.keys()
        if not primary[k] == expanded[k] == actual[k]
    }
    return {k[:3] for k in actual} - bad


def reconcile(records, checks, first, full):
    """Resolve only device fields independently evidenced by both native exports."""

    def index(refs):
        return {
            (page, window, label, address, bw)
            for address, bw, page, window, labels in refs
            for label in labels.split()
        }

    primary, expanded = index(first), index(full)
    confirmed = primary & expanded
    accounted = accounted_groups(records, first, full)
    referenced = {entry[:3] for entry in primary | expanded}
    evidence = defaultdict(set)
    for page, window, label, address, bw in confirmed:
        evidence[page, window, label, address].add(bw)
    positions = Counter(
        (c["page"], c["window"], c["label"], c["anchor_x"], c["anchor_y"])
        for c in records
    )
    encodings = defaultdict(set)
    for c in records:
        encoded = c["label"].encode("gbk", "replace").decode("gbk")
        encodings[c["page"], c["window"], encoded].add(c["label"])
    by_key = {location(c): c for c in checks}
    if len(by_key) != len(checks):
        raise ValueError("存在重复的属性复核证据")
    for row in records:
        if row["references"]:
            continue
        check = by_key.get(location(row))
        if not check:
            row["verification"] = "not_inspected"
            continue
        row["check"] = check
        row["verification"] = check["reason"]
        page, window, _, label, x, y = location(row)
        group = page, window, label
        signature = row.get("record", {})
        if window not in ("B", "G") and not check.get("view_verified"):
            row["verification"] = "window_unverified"
            continue
        if check["reason"] == "native_close_prompt":
            if (
                signature.get("kind") == "window_switch"
                and (window, signature["family"], signature["flags"]) in CLOSE_ACTIONS
                and group not in referenced
                and positions[page, window, label, x, y] == 1
                and label.encode("gbk", "replace").decode("gbk") == label
                and check.get("view_verified")
                and check.get("prompt") == "无法关闭当前显示的窗口。"
            ):
                row["status"] = "window_action_observed"
            continue
        if check["reason"] != "inspected":
            continue
        box = check.get("box")
        if (
            positions[page, window, label, x, y] != 1
            or not box
            or box[:2] != [x - 2, y - 2]
            or box[0] > box[2]
            or box[1] > box[3]
        ):
            row["verification"] = "ambiguous_position"
            continue
        actions = check["actions"]
        addresses = {addr for a in actions for addr in a["addresses"]}
        if not addresses:
            row["verification"] = "no_enabled_device"
            functions = {a["function"] for a in actions if a["function"]}
            if (
                check["kind"] == "开关"
                and (
                    group not in referenced
                    or (
                        group in accounted
                        and signature.get("kind") == "page_switch"
                        and functions == {"页切换"}
                    )
                )
                and label.encode("gbk", "replace").decode("gbk") == label
            ):
                if functions == {"页切换"}:
                    row["status"] = "page_switch_observed"
                elif functions and functions <= {
                    "全局窗口显示",
                    "局部窗口显示",
                    "窗口关闭",
                    "全局窗口关闭",
                    "局部窗口关闭",
                }:
                    row["status"] = "window_action_observed"
            continue
        encoded = label.encode("gbk", "replace").decode("gbk")
        if len(encodings[page, window, encoded]) != 1 or len(encoded.split()) != 1:
            row["verification"] = "ambiguous_export_label"
            continue
        for address in sorted(addresses):
            widths = evidence.get((page, window, encoded, address), set())
            if len(widths) == 1 and "?" not in address:
                row["references"].append(
                    dict(address=address, bw=next(iter(widths)), scope="first")
                )
        if row["references"]:
            row["status"] = "position_verified"
        row["verification"] = (
            "confirmed"
            if len(row["references"]) == len(addresses)
            else "partly_confirmed"
            if row["references"]
            else "address_conflict"
        )


def build(tmp, data, base):
    ids = [p["id"] for p in data["pages"]]
    records, review, raw, refs, va = prepare(
        tmp, ids, data.get("verify_positions", False)
    )
    checks = data.get("checks", [])
    reconcile(records, checks, refs["first"], refs["all"])
    confirmed_offsets = defaultdict(list)
    for c in records:
        if c["status"] in ("position_verified", "record_verified"):
            label = c["label"].encode("gbk", "replace").decode("gbk")
            for ref in c["references"]:
                confirmed_offsets[
                    c["page"], c["window"], label, ref["address"], ref["bw"]
                ].append(c["offset"])
    for item in review:
        item["verified_offsets"] = confirmed_offsets[
            item["page"], item["window"], item["label"], item["address"], item["bw"]
        ]
    base.mkdir(parents=True, exist_ok=True)
    dest = Path(tempfile.mkdtemp(prefix="refs_", dir=base))
    summary = dict(
        directory=str(dest),
        project=data["project"],
        software=data["software"],
        source_hash_verified=data["source_hash_verified"],
        version=data.get("version"),
        verify_positions=data.get("verify_positions", False),
        inspected_pages=len({c["page"] for c in checks}),
        page_ids=ids,
        pages=len(ids),
        variable_table_parsed=va,
        record_counts=dict(
            Counter(
                c["record"]["kind"] for c in records if c["status"] == "record_verified"
            )
        ),
        planned=data.get("planned", 0),
        attempted=len(checks),
        verification_counts=dict(
            Counter(c["verification"] for c in records if "verification" in c)
        ),
        status_counts=dict(Counter(c["status"] for c in records)),
        review_warning=data.get("review_warning", ""),
        controls=len(records),
        matched=sum(bool(c["references"]) for c in records),
        links=sum(len(c["references"]) for c in records),
        review_counts=dict(Counter(v["reason"] for v in review)),
        native_rows={m: len(v) for m, v in refs.items()},
        scope="交叉参考包含内部软元件及变量，未区分读写。无唯一引用不代表没有绑定。",
    )
    summary["unresolved"] = summary["controls"] - summary["matched"]
    summary["navigation_observed"] = sum(
        summary["status_counts"].get(k, 0)
        for k in ("page_switch_observed", "window_action_observed")
    )
    summary["pending"] = summary["unresolved"] - summary["navigation_observed"]
    if summary["planned"] > len(checks) and not summary["review_warning"]:
        summary["review_warning"] = "位置复核时间上限，未检查项保留待复核状态"
    fields = ["address", "bw", "scope"]
    write_csv(
        dest / "bindings.csv",
        FIELDS["controls"] + ["status", "verification"] + fields,
        (dict(c, **item) for c in records for item in c["references"] or [{}]),
    )
    write_csv(
        dest / "review.csv",
        ["page", "window", "label"] + fields + ["reason", "verified_offsets"],
        review,
    )
    write_csv(
        dest / "verification.csv",
        FIELDS["controls"]
        + [
            "status",
            "verification",
            "kind",
            "box",
            "zoom",
            "actions",
            "record_evidence",
            "view_title",
        ],
        (
            dict(
                c,
                record_evidence=json.dumps(c["record"], ensure_ascii=False)
                if "record" in c
                else "",
                **{
                    k: c.get("check", {}).get(k, "")
                    for k in ("kind", "box", "zoom", "actions", "view_title")
                },
            )
            for c in records
            if "verification" in c
        ),
    )
    write_csv(
        dest / "pending.csv",
        FIELDS["controls"] + ["status", "verification"],
        (
            c
            for c in records
            if not c["references"]
            and c["status"] not in ("page_switch_observed", "window_action_observed")
        ),
    )
    for mode, content in raw.items():
        (dest / f"native_{mode}.csv").write_bytes(content)
    (dest / "bindings.json").write_text(
        json.dumps(
            dict(summary=summary, controls=records, review=review), ensure_ascii=False
        ),
        "utf8",
    )
    return summary
