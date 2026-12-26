"""Read-only VT5 layout checks. Never assign a device from label order or proximity."""

import re
import struct
import zlib
from collections import Counter, defaultdict
from dataclasses import dataclass

from offline import block, u32


@dataclass(frozen=True)
class Symbol:
    offset: int
    dtype: int
    child: int
    length: str
    lower: str


class Variables:
    """Small supported subset of the VA symbol and structure tables."""

    def __init__(self, data):
        self.pos = 0
        self.symbols = {}
        self.strides = {}

        def read(fmt="I"):
            values = struct.unpack_from("<" + fmt, data, self.pos)
            self.pos += struct.calcsize("<" + fmt)
            return values[0] if len(values) == 1 else values

        def string():
            size = read() * 2
            if not size:
                return ""
            if size > 131072 or self.pos + size > len(data):
                raise ValueError("VA 字符串越界")
            start = self.pos
            self.pos += size
            value = data[start : self.pos].decode("utf-16le")
            if not value.endswith("\0") or "\0" in value[:-1]:
                raise ValueError("VA 字符串无效")
            return value[:-1]

        def count():
            n = read()
            if n > 262144:
                raise ValueError("VA 表过大")
            return range(n)

        def symbol(member):
            name = string()
            offset, dtype, child = read("IHI")
            parent = read("H") if member else 0
            length = string()
            string()  # comment
            lower = string()
            if not member:
                read()  # group
            key = parent, name
            if (
                not name
                or key in self.symbols
                or (member and parent not in self.strides)
            ):
                raise ValueError("VA 符号不唯一或无父类型")
            self.symbols[key] = Symbol(offset, dtype, child, length, lower)

        for _ in count():
            symbol(False)
        for _ in count():
            string()
            type_id, stride, _flags = read("HIH")
            if not type_id or type_id in self.strides or not stride:
                raise ValueError("VA 类型定义不明确")
            self.strides[type_id] = stride
        for _ in count():
            symbol(True)
        for _ in count():
            read()
            string()
        if self.pos != len(data):
            raise ValueError("VA 尾部结构不支持")

    @classmethod
    def from_stream(cls, stream):
        tag = b"VA\0\4"
        if stream.count(tag) != 1:
            raise ValueError("VA 块缺失或不唯一")
        pos = stream.index(tag)
        size = u32(stream, pos + 4)
        n = u32(stream, pos + 12)
        if (
            not n
            or n > 16 * 1024**2
            or size != 4 + n + n % 2
            or pos + 12 + size > len(stream)
        ):
            raise ValueError("VA 块边界异常")
        decoder = zlib.decompressobj()
        data = decoder.decompress(stream[pos + 16 : pos + 16 + n], 16 * 1024**2 + 1)
        if not decoder.eof or decoder.unused_data or len(data) > 16 * 1024**2:
            raise ValueError("VA 压缩数据异常")
        return cls(data)

    def lookup(self, address, bw):
        if not address.startswith("[00]") or len(address) > 1024:
            return None
        path = address[4:].split(".")
        offset = parent = 0
        for idx, part in enumerate(path):
            m = re.fullmatch(r"([^\[\]\s?]+)(?:\[([0-9]{1,9})\])?", part)
            if not m or not (field := self.symbols.get((parent, m[1]))):
                return None
            scalar = idx == len(path) - 1
            if scalar:
                if field.child or field.dtype not in (300, 301, 302, 303, 306):
                    return None
                if bw != ("B" if field.dtype == 300 else "W"):
                    return None
                stride = 1
            else:
                if field.dtype != 350 or field.child not in self.strides:
                    return None
                stride = self.strides[field.child]
            relative = field.offset
            if field.length:
                if not m[2] or not all(
                    re.fullmatch("[0-9]{1,9}", v) for v in (field.length, field.lower)
                ):
                    return None
                sub = int(m[2]) - int(field.lower)
                if not 0 <= sub < int(field.length) or (scalar and sub):
                    return None
                relative += stride * sub
            elif field.lower or m[2]:
                return None
            if parent and relative + stride > self.strides[parent]:
                return None
            offset += relative
            parent = field.child
        return field.dtype, offset, int(field.length or "1")


def device(buf, pos):
    """Station-zero, non-indexed 26-byte device operand."""
    mode, fmt, a, b, words, c, d, dtype, hi, lo, e, f, count = struct.unpack_from(
        "<13H", buf, pos
    )
    if (
        mode not in (0x0101, 0x7101)
        or any((a, b, c, d, e, f))
        or not count
        or (fmt, words) not in {(0, 0), (1, 1), (0x101, 1), (0x501, 3), (0x503, 3)}
    ):
        raise ValueError("不支持的设备字段")
    return dict(offset=pos, dtype=dtype, index=hi * 65536 + lo, count=count, mode=mode)


def identify(buf, row, start):
    """Only accept a known record ending exactly at this label in this screen."""
    end = row["offset"]
    x, y = row["anchor_x"] - 2, row["anchor_y"] - 2
    if not (-32768 <= x <= 32767 and -32768 <= y <= 32767):
        return None

    def header(size, tag):
        if end - size < start or struct.unpack_from("<Hhh", buf, end - size) != (
            tag,
            x,
            y,
        ):
            return False
        w, h = struct.unpack_from("<HH", buf, end - size + 6)
        return bool(w and h)

    def devices(size, kind, offsets):
        fields = [device(buf, end - distance) for distance in offsets]
        return dict(kind=kind, start=end - size, fields=fields)

    # Numeric display: bounds or constants, duplicated value, optional bit inputs.
    for size, slots, value in (
        (218, (62, 36), 0),
        (244, (88, 62, 36), 0),
        (246, (114, 88, 62, 36), 2),
        (284, (140, 114, 88, 62, 36), 1),
    ):
        if not header(size, 0x5A) or struct.unpack_from(
            "<4H", buf, end - size + 82
        ) != (48, 42, 1, 10):
            continue
        proof = devices(size, "numeric", slots)
        fields = proof["fields"]
        if any(
            v["count"] != 1
            or v["mode"] != (0x7101 if k in (value, value + 1) else 0x101)
            for k, v in enumerate(fields)
        ):
            return None
        if (
            buf[end - slots[value] : end - slots[value] + 26]
            != buf[end - slots[value + 1] : end - slots[value + 1] + 26]
        ):
            return None
        return proof
    # Message calculation with one device operand and a constant. Do not
    # infer the expression text or a device from the constant's value.
    if (
        header(218, 0x52)
        and u32(buf, end - 200) == 0x8460
        and struct.unpack_from("<HH", buf, end - 116) == (0x140, 1)
        and u32(buf, end - 98) == 0x141
        and struct.unpack_from("<HHI", buf, end - 22) == (0x120, 1, 0)
    ):
        proof = devices(218, "message_operand", (48,))
        field = proof["fields"][0]
        if (field["mode"], field["dtype"], field["count"]) == (0x101, 303, 1):
            return proof
    # One trend series with lower/upper limits, array and trigger, optional axis.
    for size, tail in ((984, 114), (1178, 308)):
        if not header(size, 0x70):
            continue
        proof = devices(size, "trend", tuple(tail - 26 * n for n in range(4)))
        fields = proof["fields"]
        if (
            any(v["mode"] != 0x101 for v in fields)
            or [v["count"] for v in fields]
            != [1, 1, struct.unpack_from("<H", buf, end - size + 34)[0], 1]
            or fields[2]["count"] < 2
            or (tail == 308 and buf[end - 308 : end - 256] != buf[end - 62 : end - 10])
        ):
            return None
        return proof
    # Compound switch: two actions, write operand followed by a window operation.
    if (
        header(366, 0xBF)
        and struct.unpack_from("<3Hhh", buf, end - 356) == (0, 2, 0xB4, x, y)
        and struct.unpack_from("<4H", buf, end - 310) == (49, 0, 106, 1)
        and struct.unpack_from("<Hhh", buf, end - 158) == (0xB7, x, y)
        and struct.unpack_from("<4H", buf, end - 124) == (49, 0, 106, 1)
    ):
        proof = devices(366, "multi_switch", (196,))
        if proof["fields"][0]["mode"] == 0x101 and proof["fields"][0]["count"] == 1:
            return proof
    # A single switch has a length-prefixed appearance immediately before 0x89.
    for pos in range(end - 18, max(start, end - 4096) - 1, -2):
        if buf[pos : pos + 4] != b"1\0\0\0":
            continue
        length, count = struct.unpack_from("<HH", buf, pos + 4)
        if (
            count != 1
            or pos + 8 + length != end - 10
            or buf[pos + 8 : pos + 12] != b"\0X\0\0"
        ):
            continue
        if (
            header(end - pos + 30, 0xB6)
            and struct.unpack_from("<H", buf, pos - 12)[0] == 0x8000
            and buf[pos - 8 : pos] == b"\xff\xff" + bytes(6)
        ):
            return dict(
                kind="page_switch",
                start=pos - 30,
                target=struct.unpack_from("<H", buf, pos - 10)[0],
            )
        if header(end - pos + 34, 0xB7) and buf[pos - 12 : pos] == bytes(12):
            family, flags = struct.unpack_from("<HH", buf, pos - 16)
            return dict(
                kind="window_switch", start=pos - 34, family=family, flags=flags
            )
    return None


def counts(refs):
    return Counter(
        (p, w, label, addr, bw)
        for addr, bw, p, w, labels in refs
        for label in labels.split()
    )


def annotate(stream, rows, first, full):
    """Only corroborate same-group first references present in both exports."""
    pg = stream.index(b"PG\0\4" + struct.pack("<I", 475708))
    starts = {idx: pos for idx, pos, _ in block(stream, pg + 475720, b"SC")}
    try:
        va = Variables.from_stream(stream)
    except (ValueError, struct.error, zlib.error):
        va = None
    primary, expanded = counts(first), counts(full)
    candidates = defaultdict(lambda: defaultdict(set))
    ambiguous = {
        (r["page"], r["window"]) for r in rows if r["label"].split() != [r["label"]]
    }
    for key in primary.keys() & expanded.keys():
        p, w, label, addr, bw = key
        if "?" in label + addr or (p, w) in ambiguous or primary[key] != expanded[key]:
            continue
        code = va.lookup(addr, bw) if va else None
        if bw == "B" and (m := re.fullmatch(r"\[00\]CR([0-9]{1,5})", addr)):
            code = (10, int(m[1]), 1)
        if code:
            candidates[p, w, label][code].add((addr, bw))
    proposals = []
    used = Counter()
    for row in rows:
        screen = row["screen"]
        start = starts[screen]
        pos = row["offset"]
        starts[screen] = pos + 8 + struct.unpack_from("<H", stream, pos + 2)[0]
        if row["references"]:
            continue
        try:
            proof = identify(stream, row, start)
        except (ValueError, struct.error):
            continue
        if not proof:
            continue
        row["record"] = proof
        if not proof.get("fields") or row["status"] != "duplicate_label":
            continue
        group = row["page"], row["window"], row["label"]
        options = candidates.get(group, {})
        refs = set()
        mapping = []
        for field in proof["fields"]:
            matches = options.get(
                (field["dtype"], field["index"], field["count"]), set()
            )
            if len(matches) != 1:
                break
            mapping.append(next(iter(matches)))
            refs.update(matches)
        else:
            keys = [(*group, addr, bw) for addr, bw in sorted(refs)]
            proposals.append((row, keys, mapping))
            used.update(keys)
    for row, keys, mapping in proposals:
        if all(used[key] <= primary[key] for key in keys):
            for field, (address, bw) in zip(
                row["record"]["fields"], mapping, strict=True
            ):
                field.update(address=address, bw=bw)
            row.update(
                status="record_verified",
                verification="record_confirmed",
                references=[dict(address=k[3], bw=k[4], scope="first") for k in keys],
            )
    return va is not None
