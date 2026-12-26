"""VT5 8.56 bounded structural operations. Intermediate streams never leave the temporary workspace."""

import struct
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

import offline
import vt_images
from batch_service import conflicts
from edit_guard import (
    explicit_schema,
    image_hashes,
    independent,
    packed_at,
    record_end,
    require,
)

FIELDS = {
    "page_add": "new_page comment",
    "page_copy": "new_page comment",
    "page_delete": "",
    "text_add": "x y text",
    "text_copy": "offset x y",
    "text_delete": "offset",
    "group": "offsets",
    "ungroup": "offsets",
    "layer": "offset direction",
    "move": "offsets dx dy",
    "align": "offsets edge coordinate",
    "jump": "offset destination",
    "image_add": "x y image_path image_sha256",
    "image_replace": "offset image_path image_sha256",
}


class Operation(BaseModel):
    """一项操作，严格匹配所选 action 的参数。page 为基本画面页号。"""

    model_config = ConfigDict(
        extra="forbid", strict=True, json_schema_extra=explicit_schema
    )
    action: Literal[
        "page_add",
        "page_copy",
        "page_delete",
        "text_add",
        "text_copy",
        "text_delete",
        "group",
        "ungroup",
        "layer",
        "move",
        "align",
        "jump",
        "image_add",
        "image_replace",
    ]
    page: str = Field(pattern=r"^(0|[1-9][0-9]{0,4})$")
    new_page: str | None = Field(None, pattern=r"^(0|[1-9][0-9]{0,3})$")
    comment: str | None = Field(None, max_length=32)
    offset: int | None = Field(None, ge=0)
    offsets: list[int] | None = Field(None, min_length=1, max_length=20)
    direction: Literal["front", "back"] | None = None
    x: int | None = Field(None, ge=0, le=32765)
    y: int | None = Field(None, ge=0, le=32765)
    text: str | None = Field(None, min_length=1, max_length=128)
    dx: int | None = Field(None, ge=-32765, le=32765)
    dy: int | None = Field(None, ge=-32765, le=32765)
    edge: Literal["left", "right", "top", "bottom"] | None = None
    coordinate: int | None = Field(None, ge=0, le=32765)
    destination: str | None = Field(None, pattern=r"^(0|[1-9][0-9]{0,4})$")
    image_path: str | None = Field(None, min_length=1, max_length=1024)
    image_sha256: str | None = Field(None, pattern="^[a-f0-9]{64}$")

    @model_validator(mode="after")
    def exact(self):
        fields = {"action", "page", *FIELDS[self.action].split()}
        require(
            self.model_fields_set == fields
            and all(getattr(self, k) is not None for k in fields),
            f"{self.action} 仅接受必填字段 {sorted(fields)}",
        )
        if self.offsets:
            require(
                len(set(self.offsets)) == len(self.offsets) and min(self.offsets) >= 0,
                "偏移重复或无效",
            )
            require(
                self.action == "move" or len(self.offsets) >= 2,
                "该操作至少需要两个对象",
            )
        for v in (self.text, self.comment):
            if v is not None:
                require(
                    (v == "" or v.strip())
                    and v.isprintable()
                    and all(ord(c) < 65536 for c in v),
                    "仅接受单行 BMP 可打印文字",
                )
        return self


def crc(data):
    table = []
    for x in range(256):
        for _ in range(8):
            x = (x >> 1) ^ (0xA001 if x & 1 else 0)
        table.append(x)
    c = 0
    for x in data:
        c = (c >> 8) ^ table[(c ^ x) & 255]
    return c


def envelope(path, buf):
    raw = path.read_bytes()
    size = packed_at(raw, 0, "H")[0]
    head = bytearray(raw[:size])
    require(
        32 <= size <= 4096
        and head[2:7] == b"-lh5-"
        and head[20] == 2
        and head[-8:-5] == b"\x06\0\0"
        and head[-2:] == bytes(2)
        and len(raw) == size + offline.u32(raw, 7) + 1
        and raw[-1] == 0,
        "未验证的 LHA 头或尾部",
    )
    head[2:7] = b"-lh0-"
    struct.pack_into("<II", head, 7, len(buf), len(buf))
    struct.pack_into("<H", head, 21, crc(buf))
    struct.pack_into("<H", head, size - 5, 0)
    struct.pack_into("<H", head, size - 5, crc(head))
    return bytes(head) + buf + b"\0"


def compose(s, pg, sc):
    start = s.buf.index(s.directory_bytes)
    end = max(pos + len(raw) for pos, raw in s.screens.values())
    data = bytearray(s.buf[:start]) + pg + b"SC\0\4" + struct.pack("<I", len(sc))
    for i, raw in sorted(sc.items()):
        stamp = bytes(4)
        if i in s.screens:
            pos = s.screens[i][0]
            stamp = s.buf[pos - 4 : pos]
        data.extend(struct.pack("<II", i, len(raw)) + stamp + raw)
    data.extend(s.buf[end:])
    return bytes(data)


def header(raw):
    require(
        len(raw) >= 116
        and raw[:2] == b"\1\0"
        and raw[-2:] == b"\2\0"
        and raw[90:94] == b"1\0\0\0"
        and offline.u32(raw, 98) == 0x5800,
        "基本画面边界或名称布局未确认",
    )
    end = 98 + offline.u32(raw, 94)
    require(
        114 <= end <= len(raw) - 2
        and end == 112 + offline.u32(raw, 102)
        and raw[end - 2 : end] == bytes(2)
        and raw[106:112] == b"\1\0\0\0\4\0",
        "画面名称不符合已知布局",
    )
    return end


def basic(s, page):
    require(s.ids.count(page) == 1 and page.isdecimal(), "需要唯一基本画面")
    idx = dict(s.pages)[page]["B"]
    require(sum(v == idx for _, w in s.pages for v in w.values()) == 1, "拒绝共享画面")
    pos, raw = s.screens[idx]
    return idx, pos, raw, header(raw)


def page_change(s, op, pg, sc, idx, raw, start):
    windows = dict(s.pages)[op.page]
    require(
        all(v == 65535 for k, v in windows.items() if k != "B"),
        "页面操作仅支持不含附属窗口的基本页",
    )
    empty = struct.pack("<66s8H", b"", 0, *([65535] * 6), 0)
    n = sum(p.isdecimal() for p in s.ids)
    slots = [pg[j : j + 82] for j in range(24, 24 + 4096 * 82, 82)]
    require(
        all(packed_at(r, 66, "H") == (1,) for r in slots[:n])
        and all(r == empty for r in slots[n:]),
        "页面目录有空洞或未知标记",
    )
    if op.action == "page_delete":
        require(
            n > 1 and packed_at(slots[n - 1], 68, "H") == (idx,) and int(op.page) != 0,
            "只能删除末尾非零基本页，必须保留其他页",
        )
        needle = struct.pack("<HHH", 0x8000, int(op.page), 65535)
        require(
            not any(needle in x for k, x in sc.items() if k != idx),
            "其他画面存在指向此页的直接跳转或疑似引用",
        )
        pos = 24 + (n - 1) * 82
        pg[pos : pos + 82] = empty
        del sc[idx]
        return
    require(n < 4096 and op.new_page not in s.ids, "页号已存在或页面目录已满")
    key = next((k for k in range(65535) if k not in sc), None)
    require(key is not None, "无空闲屏幕编号")
    name = (f"@{int(op.new_page):04d}_B\0").encode("utf-16le")
    require(all(name not in x for x in sc.values()), "新画面标识已存在")
    pos = 24 + 82 * n
    pg[pos : pos + 82] = struct.pack(
        "<66s8H",
        op.comment.encode("utf-16le"),
        1,
        key,
        65535,
        65535,
        65535,
        int(op.new_page),
        65535,
        0,
    )
    content = raw[start:] if op.action == "page_copy" else b"\2\0"
    sc[key] = (
        raw[:94]
        + struct.pack("<III", len(name) + 14, 0x5800, len(name))
        + raw[106:112]
        + name
        + content
    )


def picture(raw):
    require(
        len(raw) == 42
        and raw[:2] == b"\xbe\0"
        and raw[10:12] == bytes(2)
        and raw[14:26] == bytes.fromhex("0000000000ff000007001000")
        and raw[36:] == b"\xff" * 6,
        "不是已验证的独立图像记录",
    )
    x, y, w, h, _, key = packed_at(raw, 2, "hhHHHH")
    return {"x": x, "y": y, "width": w - 1, "height": h - 1, "ug_id": key}


class ComplexScreen(ValueError):
    """Unrecognized object stream. Only native property operations are eligible."""


def simple(s, page):
    """Account for every object, including group boundaries, before destructive operations."""
    _, base, raw, pos = basic(s, page)
    records = []
    group = None
    while pos < len(raw) - 2:
        tag = packed_at(raw, pos, "H")[0]
        if tag == 5 and group is None:
            group = pos
            pos += 2
            continue
        if tag == 6 and group is not None:
            group = None
            pos += 2
            continue
        if tag == 0x86:
            t = s.target(page, base + pos + 36)
            require(
                t["kind"] == "文本部件" and t["start"] == base + pos, "文本位置不符"
            )
            end = record_end(s, t) - base
            item = {
                "kind": "text",
                "offset": t["offset"],
                "text": t["text"],
                "x": t["anchor_x"] - 2,
                "y": t["anchor_y"] - 2,
                "width": t["extent"][0],
                "height": t["extent"][1],
            }
        elif tag == 0xBE and group is None:
            end = pos + 42
            item = dict(kind="image", offset=base + pos, **picture(raw[pos:end]))
        else:
            raise ComplexScreen(
                "本操作需要仅含独立文本、一级文本组及独立图片的基本画面"
            )
        records.append(dict(**item, start=pos, end=end, group=group))
        pos = end
    require(group is None and pos == len(raw) - 2, "组或画面未正确结束")
    return records


def rect(x, y, w, h, size):
    require(0 <= x < x + w <= size[0] and 0 <= y < y + h <= size[1], "目标超出基本画面")
    return (x, y, x + w, y + h)


def transform(op, x, y, w, h):
    if op.action == "move":
        return x + op.dx, y + op.dy
    if op.edge in ("left", "right"):
        return op.coordinate - (w - 1 if op.edge == "right" else 0), y
    return x, op.coordinate - (h - 1 if op.edge == "bottom" else 0)


def native_motion(s, op):
    """Compile complex-screen geometry into the ordinary guarded native manifest."""
    targets = [s.target(op.page, offset) for offset in op.offsets]
    independent(s, targets)
    initial, final, items = [], [], []
    for t in targets:
        require(
            t["window"] == "B" and "extent" in t, "复杂页位移需要已知尺寸的基本画面对象"
        )
        x, y = t["anchor_x"] - 2, t["anchor_y"] - 2
        w, h = t["extent"]
        a, b = transform(op, x, y, w, h)
        initial.append(rect(x, y, w, h, t["base_size"]))
        final.append(rect(a, b, w, h, t["base_size"]))
        delta = {k: v for k, v, prior in (("x", a, x), ("y", b, y)) if v != prior}
        if delta:
            items.append({"page": op.page, "offset": t["offset"], "changes": delta})
    require(items, "没有有效变化")
    conflicts(targets, initial, final)
    return items


def change_text(s, op, raw, size):
    rows = simple(s, op.page)
    offsets = op.offsets or [op.offset]
    selected = [r for r in rows if r["offset"] in offsets]
    require(
        len(selected) == len(offsets) and all(r["kind"] == "text" for r in selected),
        "需要同页独立文本偏移",
    )
    first, last = selected[0]["start"], selected[-1]["end"]
    if op.action == "ungroup":
        group = selected[0]["group"]
        require(
            group is not None
            and selected == [r for r in rows if r["group"] == group]
            and first == group + 2
            and raw[last : last + 2] == b"\6\0",
            "请指定同组所有文本",
        )
        return raw[: first - 2] + raw[first:last] + raw[last + 2 :]
    require(all(r["group"] is None for r in selected), "请先显式解组")
    if op.action == "group":
        require(
            sum(r["end"] - r["start"] for r in selected) == last - first,
            "只允许相邻文本组合",
        )
        return raw[:first] + b"\5\0" + raw[first:last] + b"\6\0" + raw[last:]
    if op.action == "text_delete":
        return raw[:first] + raw[last:]
    if op.action == "layer":
        part = raw[first:last]
        rest = raw[:first] + raw[last:]
        at = len(rest) - 2 if op.direction == "front" else header(rest)
        return rest[:at] + part + rest[at:]
    updated = bytearray(raw)
    initial, final = [], []
    for r in rows:
        x, y, w, h = (r[k] for k in ("x", "y", "width", "height"))
        initial.append(rect(x, y, w, h, size))
        if r in selected:
            x, y = transform(op, x, y, w, h)
            require(0 <= x <= 32767 and 0 <= y <= 32767, "移动后坐标越界")
            struct.pack_into("<hh", updated, r["start"] + 2, x, y)
        final.append(rect(x, y, w, h, size))
    require(len(rows) <= 500, "简单画面对象过多")
    conflicts([{"screen": 0}] * len(rows), initial, final)
    return bytes(updated)


def plan(s, op):
    idx, base, raw, start = basic(s, op.page)
    pg = bytearray(s.directory_bytes)
    sc = {k: b for k, (_, b) in s.screens.items()}
    size = packed_at(raw, 6, "HH")
    insert = None
    png = None
    if op.action.startswith("page_"):
        page_change(s, op, pg, sc, idx, raw, start)
    elif op.action == "jump":
        t = s.target(op.page, op.offset)
        require(
            t["screen"] == idx
            and t.get("destination") is not None
            and s.ids.count(op.destination) == 1
            and int(op.destination) <= 65534,
            "需要已验证的直接翻页开关和存在的基本页",
        )
        at = t["start"] - base
        require(
            at >= start
            and raw[at : at + 2] == b"\xb6\0"
            and packed_at(raw, at + 18, "HHH") == (32768, t["destination"], 65535),
            "直接翻页记录不符",
        )
        sc[idx] = (
            raw[: at + 20] + struct.pack("<H", int(op.destination)) + raw[at + 22 :]
        )
    elif op.action == "text_copy":
        t = s.target(op.page, op.offset)
        require(
            t["screen"] == idx
            and t["kind"] == "文本部件"
            and t["start"] >= base + start,
            "需要基本页独立文本",
        )
        independent(s, [t])
        rect(op.x, op.y, *t["extent"], size)
        require(
            (op.x, op.y) != (t["anchor_x"] - 2, t["anchor_y"] - 2), "不能复制到原位置"
        )
        part = bytearray(s.buf[t["start"] : record_end(s, t)])
        struct.pack_into("<hh", part, 2, op.x, op.y)
        sc[idx] = raw[:-2] + part + raw[-2:]
    elif op.action == "text_add":
        rect(op.x, op.y, 1, 1, size)
        insert = {"kind": "文本部件", "x": op.x, "y": op.y, "text": op.text}
    elif op.action in ("image_add", "image_replace"):
        png, desc = vt_images.input_png(op.image_path, op.image_sha256)
        x, y = op.x, op.y
        if op.action == "image_replace":
            rows = simple(s, op.page)
            require(
                rows
                and rows[-1]["kind"] == "image"
                and rows[-1]["offset"] == op.offset,
                "仅支持简单画面最上层独立图片",
            )
            pic = rows[-1]
            x, y = pic["x"], pic["y"]
            require(
                (pic["width"], pic["height"]) == (desc["width"], desc["height"]),
                "替换图尺寸不一致",
            )
            require(
                verify_picture(s, pic, None)["rgba_sha256"] != desc["rgba_sha256"],
                "替换图片像素完全相同",
            )
            sc[idx] = raw[:-44] + raw[-2:]
        rect(x, y, desc["width"], desc["height"], size)
        insert = dict(kind="图像", x=x, y=y, **desc)
    else:
        sc[idx] = change_text(s, op, raw, size)
    if not insert:
        require(sc.get(idx) != raw or op.new_page is not None, "没有有效变化")
    return bytes(pg), sc, insert, png


def verify_picture(s, pic, insert):
    items = [
        vt_images.info(data) for _, _, data in vt_images.embedded(s, [pic["ug_id"]])
    ]
    require(len(items) == 1, "图片编号未唯一关联到 PNG")
    desc = items[0]
    require(all(pic[k] == desc[k] for k in ("width", "height")), "图片尺寸与记录不符")
    if insert:
        require(
            desc["rgba_sha256"] == insert["rgba_sha256"],
            "原厂保存后的图片像素与输入不一致",
        )
    return desc


def verify(s, new, op, pg, sc, insert):
    require(
        pg == new.directory_bytes and sc.keys() == new.screens.keys(),
        "保存后的目录或画面编号不符",
    )
    require(
        s.message_alarm == new.message_alarm and s.variables == new.variables,
        "消息、报警或变量区发生变化",
    )
    extra = {}
    expected = dict(sc)
    if insert:
        idx, base, raw, _ = basic(new, op.page)
        at = len(sc[idx]) - 2
        require(raw[:at] == sc[idx][:-2], "插入对象之前的记录发生变化")
        if insert["kind"] == "文本部件":
            t = new.target(op.page, base + at + 36)
            require(
                t["kind"] == "文本部件"
                and t["start"] == base + at
                and record_end(new, t) == base + len(raw) - 2
                and t["text"] == insert["text"],
                "新增文本未唯一匹配",
            )
            extra = {
                "offset": t["offset"],
                "text": t["text"],
                "x": t["anchor_x"] - 2,
                "y": t["anchor_y"] - 2,
                "width": t["extent"][0],
                "height": t["extent"][1],
            }
        else:
            extra = dict(offset=base + at, **picture(raw[at:-2]))
            extra["saved_png"] = verify_picture(new, extra, insert)
        require(all(extra[k] == insert[k] for k in ("x", "y")), "原厂保存的坐标不符")
        rect(
            extra["x"],
            extra["y"],
            extra["width"],
            extra["height"],
            packed_at(raw, 6, "HH"),
        )
        expected[idx] = raw
    for key, raw in expected.items():
        require(new.screens[key][1] == raw, f"画面 {key} 与指定结构变化不一致")
    if op.action == "text_copy":
        idx, base, raw, _ = basic(new, op.page)
        t = new.target(op.page, base + len(s.screens[idx][1]) - 2 + 36)
        require(record_end(new, t) == base + len(raw) - 2, "复制文本未匹配")
        extra = {"offset": t["offset"], "text": t["text"], "x": op.x, "y": op.y}
    if op.action == "jump":
        old = s.target(op.page, op.offset)
        t = new.target(op.page, op.offset)
        require(
            t["destination"] == int(op.destination) and t["label"] == old["label"],
            "保存后跳转不符",
        )
        extra = {
            "label": t["label"],
            "before": old["destination"],
            "after": t["destination"],
        }
    if op.action in (
        "layer",
        "group",
        "ungroup",
        "move",
        "align",
        "text_delete",
        "image_replace",
    ):
        extra.update(
            before_objects=simple(s, op.page), after_objects=simple(new, op.page)
        )
    a, b = image_hashes(s), image_hashes(new)
    require(all(b.get(k) == v for k, v in a.items()), "原有 UG 资源变化或丢失")
    added = b.keys() - a.keys()
    require(added <= {extra.get("ug_id")}, "出现未指定的图像资源")
    return {
        "object": extra,
        "images": {
            "original": len(a),
            "total": len(b),
            "added": [{"id": k, "sha256": b[k]} for k in added],
        },
        "screens_checked": len(expected),
    }
