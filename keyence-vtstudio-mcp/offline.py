"""Read-only EditorC_ed4 subset. Offsets refer to the decompressed stream."""

import csv
import json
import re
import struct
import tempfile
from pathlib import Path

import lhafile

FIELDS = {
    "controls": ["page", "window", "screen", "offset", "label", "anchor_x", "anchor_y"],
    "texts": ["page", "window", "screen", "offset", "kind", "text"],
    "messages": ["group", "offset", "title", "strings"],
    "alarms": [
        "slot",
        "id_candidate",
        "group_name",
        "index",
        "offset",
        "text",
        "device_code_hex",
    ],
}
LIMIT = 128 * 1024**2


def u32(b, pos):
    return struct.unpack_from("<I", b, pos)[0]


def block(b, pos, tag):
    if b[pos : pos + 4] != tag + b"\0\4":
        raise ValueError(f"不支持的 {tag!r} 块布局")
    count = u32(b, pos + 4)
    if count > 65536:
        raise ValueError("记录数异常")
    pos += 8
    for _ in range(count):
        key, size = struct.unpack_from("<II", b, pos)
        pos += 12
        if pos + size > len(b):
            raise ValueError("记录越界")
        yield key, pos, b[pos : pos + size]
        pos += size


def directory(b, pg):
    if b[pg + 12 : pg + 24] != bytes.fromhex("006005000020000000100100"):
        raise ValueError("不支持的页面目录")
    pos = pg + 24
    for i in range(4096):
        start = pos + i * 82
        flag, idx, w1, w2, w3, num, aux, _ = struct.unpack_from("<8H", b, start + 66)
        if flag & 1 and idx != 65535:
            yield str(num), {"B": idx, "1": w1, "2": w2, "3": w3, "aux": aux}
    pos += 4096 * 82 + 12
    for i in range(2048):
        idx = struct.unpack_from("<H", b, pos + 68 * i + 66)[0]
        if idx != 65535:
            yield f"G{i:04}", {"G": idx}


def string(raw):
    return raw.decode("utf-16le", "replace").split("\0", 1)[0]


def screen(data, base, page, idx, out, window="B"):
    for m in re.finditer(rb"0\x00(..)\x01\x00([\x08\x09])\x00", data, re.DOTALL):
        n = int.from_bytes(m[1], "little")
        raw = data[m.end() : m.end() + n]
        if n < 4 or n % 2 or len(raw) != n or not raw.endswith(b"\0\0"):
            continue
        value = string(raw)
        if not value:
            continue
        meta = dict(page=page, window=window, screen=idx, offset=base + m.start())
        if m[2] == b"\x08":
            out["texts"].append(dict(**meta, kind="text", text=value))
        elif m.start() >= 10 and data[m.start() - 10 : m.start() - 8] == b"\x89\0":
            x, y = struct.unpack_from("<hh", data, m.start() - 8)
            out["controls"].append(dict(**meta, label=value, anchor_x=x, anchor_y=y))
    for m in re.finditer(
        rb"\x00X\0\0....\x03\0\0\0\x0c\0\0\0\x22\0\0\0\x50\0", data, re.DOTALL
    ):
        i = m.start()
        end = i + 22 + u32(data, i + 4)
        if end <= i + 92 or end > len(data) or data[end - 2 : end] != b"\0\0":
            continue
        value = string(data[i + 90 : end])
        if value and all(c.isprintable() or c in "\r\n\t" for c in value):
            out["texts"].append(
                dict(
                    page=page,
                    window=window,
                    screen=idx,
                    offset=base + i + 90,
                    kind="caption_candidate",
                    text=value,
                )
            )


def alarm_groups(b, pg):
    pos = b.index(b"AD\0\4") + 4
    groups = {}
    for i in range(16):
        size = u32(b, pos)
        d = b[pos + 8 : pos + 8 + size]
        pos += 8 + size
        start = d.find(b"\0\x20\0\0\x66\0")
        if start < 0:
            continue
        name = string(d[start + 34 : start + 100])
        devices = []
        for m in re.finditer(rb"\0\x60\0\0....(..)\x01\x02", d, re.DOTALL):
            n = int.from_bytes(m[1], "little")
            if not n or u32(d, m.start() + 4) != 16 * n or m.end() + 16 * n > len(d):
                continue
            devices = [
                f"{struct.unpack_from('<H', d, m.end() + 16 * j + 10)[0]:04X}"
                for j in range(n)
            ]
        groups[i] = (name, devices)
    return groups if pos == pg else {}


def alarms(b, am, groups):
    pos = am + 4
    for key in range(512):
        size = u32(b, pos)
        pos += 8
        if not size:
            continue
        stop = pos + size
        if stop > len(b):
            raise ValueError("AM 数据越界")
        group = key // 4 if key // 4 in groups else None
        name, devices = groups.get(group, ("", []))
        found = False
        for m in re.finditer(rb"\x00x\0\0......\x04\0", b[pos:stop], re.DOTALL):
            t = pos + m.start()
            count = struct.unpack_from("<H", b, t + 8)[0]
            base = t + 12
            end = base + count * 4 + u32(b, t + 4)
            if (
                not count
                or end > stop
                or struct.unpack_from("<H", b, base + 2)[0] != count * 4
            ):
                raise ValueError("AM 文本表结构不支持")
            offsets = [
                base + struct.unpack_from("<H", b, base + 4 * i + 2)[0]
                for i in range(count)
            ] + [end]
            for index, (a, z) in enumerate(zip(offsets, offsets[1:])):
                if not base + count * 4 <= a <= z <= end or (z - a) % 2:
                    raise ValueError("AM 文本偏移异常")
                found = True
                yield dict(
                    slot=key,
                    id_candidate=group,
                    group_name=name,
                    index=index,
                    offset=a,
                    text=string(b[a:z]),
                    device_code_hex=devices[index] if index < len(devices) else "",
                )
        if not found:
            raise ValueError(f"未识别 AM 槽位 {key} 的文本表")
        pos = stop
    if b[pos : pos + 4] != b"UG\0\4":
        raise ValueError("AM 结束边界不匹配")


def messages(d, base, group):
    for m in re.finditer(rb"\x00\x78\0\0....\x03\0\x02\0", d, re.DOTALL):
        i = m.start()
        end = i + 12 + u32(d, i + 4)
        if end > len(d) or i + 32 > end:
            continue
        sub = i + 12 + u32(d, i + 18)
        if d[sub : sub + 4] != b"\0x\0\0" or sub + 26 > end:
            continue
        stop = sub + 24 + u32(d, sub + 4)
        if stop > end:
            continue
        values = [
            s for s in d[sub + 24 : stop].decode("utf-16le", "replace").split("\0") if s
        ]
        yield dict(
            group=group, offset=base + i, title=string(d[i + 32 : sub]), strings=values
        )


def parse(b, pages=None):
    if not b.startswith(b"EditorC_ed4"):
        raise ValueError("仅支持 EditorC_ed4")
    pg = b.index(b"PG\0\4" + struct.pack("<I", 475708))
    sc = pg + 475720
    entries = list(directory(b, pg))
    ids = [v[0] for v in entries]
    if pages is not None and (not pages or set(pages) - set(ids)):
        raise ValueError("请使用工程实际页号，保留 G 窗口前导零")
    result = {key: [] for key in FIELDS}
    screens = {}
    mg = sc + 8
    for idx, pos, d in block(b, sc, b"SC"):
        screens[idx] = (pos, d)
        mg = pos + len(d)
    for page, windows in entries:
        if pages is not None and page not in pages:
            continue
        for window, key in windows.items():
            if key == 65535:
                continue
            if key not in screens:
                raise ValueError(f"页 {page} 关联记录 {key} 缺失")
            pos, d = screens[key]
            before = len(result["controls"])
            screen(d, pos, page, key, result, window)
            for record in result["controls"][before:]:
                record["screen_origin"] = struct.unpack_from("<hh", d, 2)
                record["screen_size"] = struct.unpack_from("<HH", d, 6)
    after = mg + 8
    for group, pos, d in block(b, mg, b"MG"):
        result["messages"].extend(messages(d, pos, group))
        after = pos + len(d)
    am = b.index(b"AM\0\4", b.index(b"SM\0\4", after) + 8)
    result["alarms"] = list(alarms(b, am, alarm_groups(b, pg)))
    return ids, result


def read_stream(path):
    if path.stat().st_size > LIMIT:
        raise ValueError("工程超过 128 MiB")
    with path.open("rb") as fp:
        archive = lhafile.LhaFile(fp)
        items = archive.infolist()
        if len(items) != 1 or not 0 < items[0].file_size <= LIMIT:
            raise ValueError("仅支持解压后 128 MiB 内的单成员工程")
        return archive.read(items[0].filename)


def load(path, pages=None):
    return parse(read_stream(path), pages)


def safe_cell(value):
    if isinstance(value, list):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def export(source, ids, rows, pages, base):
    base.mkdir(parents=True, exist_ok=True)
    dest = Path(tempfile.mkdtemp(prefix="audit_", dir=base))
    summary = dict(
        project=source,
        directory=str(dest),
        page_count=len(ids),
        pages=pages,
        counts={k: len(v) for k, v in rows.items()},
        coverage="控件仅含标号记录，坐标为记录锚点。文本含候选。MG 消息与 AM 报警文本为工程级，报警 ID 和设备编码为候选，未解码触发条件。",
    )
    for k, fields in FIELDS.items():
        with (dest / (k + ".csv")).open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(fields)
            for row in rows[k]:
                writer.writerow([safe_cell(row[field]) for field in fields])
    (dest / "audit.json").write_text(
        json.dumps(dict(summary=summary, page_ids=ids, **rows), ensure_ascii=False),
        "utf8",
    )
    return summary


def export_properties(data, base):
    base.mkdir(parents=True, exist_ok=True)
    dest = Path(tempfile.mkdtemp(prefix="point_", dir=base))
    props = data["properties"]
    with (dest / "addresses.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["page", "label", "kind", "field_id", "address_candidate"])
        for item in props["address_candidates"]:
            w.writerow(
                [
                    safe_cell(v)
                    for v in (
                        data["page"],
                        props["label"],
                        props["kind"],
                        item["id"],
                        item["value"],
                    )
                ]
            )
    data["directory"] = str(dest)
    (dest / "properties.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2), "utf8"
    )
    return data
