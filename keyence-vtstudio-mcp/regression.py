"""Offline regression over a trusted directory of VT5 samples, without the editor."""

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

import bindings
import offline
import record_evidence


def run(root, expected=None):
    files = sorted(root.rglob("*.vfx"))
    if not files or (expected is not None and len(files) != expected):
        raise ValueError(f"样本数 {len(files)}，预期 {expected or '至少 1'}")
    summary = Counter()
    for path in files:
        before = hashlib.sha256(path.read_bytes()).digest()
        stream = offline.read_stream(path)
        ids, tables = offline.parse(stream)
        rows, _ = bindings.associate(tables["controls"], [], [])
        va = record_evidence.annotate(stream, rows, [], [])
        if any(row["references"] for row in rows):
            raise AssertionError(f"缺少原厂交叉参考时不应分配地址 {path}")
        if before != hashlib.sha256(path.read_bytes()).digest():
            raise RuntimeError(f"源文件发生变化 {path}")
        summary["files"] += 1
        summary["hash_verified"] += 1
        summary["pages"] += len(ids)
        summary["va_parsed"] += int(va)
        summary["nonempty_alarms"] += bool(tables["alarms"])
        for name, items in tables.items():
            summary[name] += len(items)
        for row in rows:
            if "record" in row:
                summary["layout_" + row["record"]["kind"]] += 1
    return dict(summary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--expected", type=int)
    args = parser.parse_args()
    print(json.dumps(run(args.directory, args.expected), indent=2))
