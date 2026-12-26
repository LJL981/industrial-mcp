"""Per-record, read-only preflight based on the same guards as editing."""

import copy
import csv
import json
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

from batch_service import box
from edit_guard import Snapshot, independent, require
from offline import safe_cell


def scan(snapshot, pages=None):
    require(
        pages is None
        or (
            pages and len(pages) == len(set(pages)) and set(pages) <= set(snapshot.ids)
        ),
        "页号不存在、为空或重复",
    )
    sections = defaultdict(lambda: {"controls": [], "texts": []})
    for name in ("controls", "texts"):
        for row in snapshot.tables[name]:
            if pages is None or row["page"] in pages:
                sections[row["page"], row["window"]][name].append(row)
    for (pg, window), tables in sections.items():
        local = copy.copy(snapshot)
        # Snapshot.target uses only same-window peers. Keep the complete directory for alias checks.
        local.tables = tables
        for name, rows in tables.items():
            for row in rows:
                if name == "texts" and row["kind"] != "text":
                    continue
                result = dict(
                    page=pg,
                    window=window,
                    table=name,
                    offset=row["offset"],
                    label=row.get("label", ""),
                    text=row.get("text", ""),
                    kind="",
                    supported=[],
                    status="blocked",
                    reason="",
                )
                try:
                    t = local.target(pg, row["offset"])
                    independent(local, [t])
                    box(t, {})
                    result.update(
                        kind=t["kind"],
                        supported=t["supported"],
                        text=t.get("text", ""),
                        status="position_only"
                        if t.get("position_only")
                        else "candidate",
                        reason="同窗重名，地址锁定"
                        if t.get("read_only_address")
                        else "",
                    )
                except ValueError as exc:
                    result["reason"] = str(exc)
                yield result


def export(source, sha, version, pages):
    path = Path(source["path"])
    data = list(scan(Snapshot(path), pages))
    require(sha(path) == source["sha256"], "分析期间源文件变化")
    root = Path.home() / "Documents" / "keyence-vtstudio-mcp" / "audits"
    root.mkdir(parents=True, exist_ok=True)
    dest = Path(tempfile.mkdtemp(prefix="cap_", dir=root))
    summary = dict(
        project=source,
        version=version,
        directory=str(dest),
        count=len(data),
        pages=pages,
        status_counts=dict(Counter(r["status"] for r in data)),
        fields=dict(Counter(k for r in data for k in r["supported"])),
        reasons=dict(Counter(r["reason"] for r in data if r["status"] == "blocked")),
        coverage="仅离线布局初筛，不含铭牌候选行。需由 vt_edit_target 核对实际选中状态、读数和可修改字段。",
    )
    (dest / "capabilities.json").write_text(
        json.dumps(dict(summary=summary, records=data), ensure_ascii=False, indent=2),
        "utf8",
    )
    with (dest / "capabilities.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        keys = [
            "page",
            "window",
            "table",
            "offset",
            "label",
            "text",
            "kind",
            "supported",
            "status",
            "reason",
        ]
        writer.writerow(keys)
        for row in data:
            writer.writerow([safe_cell(row[k]) for k in keys])
    return summary
