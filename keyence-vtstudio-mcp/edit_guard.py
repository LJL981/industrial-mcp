"""Record-level offline preconditions and independent saved-copy validation."""

import hashlib
import re
import struct
from collections import Counter
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

import bindings
import offline
import record_evidence

GEOMETRY = ("x", "y", "width", "height")
STYLE = ("font_size", "text_color", "bold")
SUPPORTED = {
    "文本部件": ("text", "x", "y", *STYLE),
    "开关": ("text", *GEOMETRY, *STYLE),
    "数值显示": (
        "address",
        "x",
        "y",
        *STYLE,
        "background_color",
        "background_transparent",
    ),
    "指示灯": ("address", "x", "y"),
    "字符显示": ("x", "y"),
    "消息显示": ("x", "y"),
    "N状态指示灯": ("x", "y"),
    "指示灯开关": ("x", "y"),
    "N状态部件": ("x", "y"),
}


def explicit_schema(schema):
    """None is an internal omission marker, never an accepted client value."""
    schema["minProperties"] = 1
    for item in schema["properties"].values():
        item.pop("default", None)
        if "anyOf" in item:
            item["anyOf"] = [v for v in item["anyOf"] if v.get("type") != "null"]


class EditChanges(BaseModel):
    """仅提供要改变的字段。允许的字段取自 vt_edit_target 返回的 target.supported。"""

    model_config = ConfigDict(
        extra="forbid", strict=True, json_schema_extra=explicit_schema
    )
    text: str | None = Field(default=None, min_length=1, max_length=128)
    x: int | None = Field(default=None, ge=0, le=32765)
    y: int | None = Field(default=None, ge=0, le=32765)
    width: int | None = Field(default=None, ge=16, le=32767)
    height: int | None = Field(default=None, ge=12, le=32767)
    font_size: int | None = Field(default=None, ge=6, le=96)
    bold: bool | None = None
    text_color: str | None = Field(default=None, pattern=r"^#[a-fA-F0-9]{6}$")
    background_color: str | None = Field(default=None, pattern=r"^#[a-fA-F0-9]{6}$")
    background_transparent: bool | None = None
    address: str | None = Field(default=None, min_length=5, max_length=128)

    @field_validator("text", "address")
    @classmethod
    def printable(cls, v):
        if v is not None and (
            not v.strip() or not v.isprintable() or any(ord(c) > 65535 for c in v)
        ):
            raise ValueError("限非空单行 BMP 可打印文本")
        return v

    @field_validator("text_color", "background_color")
    @classmethod
    def rgb(cls, v):
        return v.upper() if v else v

    @model_validator(mode="after")
    def present(self):
        if not self.model_fields_set or any(
            getattr(self, k) is None for k in self.model_fields_set
        ):
            raise ValueError("必须明确提供至少一个非空修改字段，请省略没有变化的字段")
        return self


def require(test, reason):
    if not test:
        raise ValueError(reason)


def identity(item):
    return item["page"], item["window"], item["screen"]


def packed_at(buf, pos, fmt):
    return struct.unpack_from("<" + fmt, buf, pos)


POSITION_TAGS = {
    0x5A: "数值显示",
    0x5B: "字符显示",
    0x52: "消息显示",
    0xB1: "指示灯",
    0xB4: "开关",
    0xB6: "开关",
    0xB7: "开关",
    0xBF: "开关",
    0xC7: "N状态指示灯",
    0xC8: "N状态部件",
}


def geometry_record(b, previous, offset, x, y):
    pos = max(previous + 2, offset - 4094)
    coords = struct.pack("<hh", x, y)
    hits = []
    while (pos := b.find(coords, pos, offset - 10)) >= 0:
        tag = packed_at(b, pos - 2, "H")[0]
        if (
            tag in POSITION_TAGS
            and offset - pos >= 32
            and all(packed_at(b, pos + 4, "HH"))
        ):
            hits.append((pos - 2, tag))
        pos += 1
    if len(hits) > 1 and hits[0][1] == 0xBF and hits[1][0] == hits[0][0] + 14:
        return hits[0]
    require(len(hits) == 1, "控件记录起点未知或不唯一")
    return hits[0]


class Snapshot:
    def __init__(self, path):
        self.buf = offline.read_stream(Path(path))
        self.ids, self.tables = offline.parse(self.buf)
        pg = self.buf.index(b"PG\0\4" + struct.pack("<I", 475708))
        self.pages = list(offline.directory(self.buf, pg))
        self.directory_bytes = self.buf[pg : pg + 475720]
        self.screens = {}
        end = pg + 475728
        for idx, pos, data in offline.block(self.buf, pg + 475720, b"SC"):
            require(idx not in self.screens, "屏幕索引不唯一")
            self.screens[idx] = (pos, data)
            end = pos + len(data)
        # Keep the complete message and alarm area, including fields the text reader skips.
        ug = self.buf.index(b"UG\0\4", self.buf.index(b"AM\0\4", end) + 8)
        self.message_alarm = self.buf[end:ug]
        self.ug_offset = ug
        self.variables = b""
        va = b"VA\0\4"
        if va in self.buf:
            require(self.buf.count(va) == 1, "变量区不唯一")
            at = self.buf.index(va)
            stop = at + 12 + offline.u32(self.buf, at + 4)
            require(stop <= len(self.buf), "变量区越界")
            self.variables = self.buf[at:stop]

    def target(self, page, offset):
        require(
            re.fullmatch(r"(?:[0-9]{1,8}|G[0-9]{4})", page)
            and self.ids.count(page) == 1,
            "需要唯一页号",
        )
        matches = [
            (key, i, row)
            for key in ("controls", "texts")
            for i, row in enumerate(self.tables[key])
            if row["page"] == page
            and row["window"] in ("B", "1", "2", "3", "G")
            and row["offset"] == offset
        ]
        require(len(matches) == 1, "目标偏移与页面不一致，请用 vt_audit 重新定位")
        table, index, row = matches[0]
        screen = row["screen"]
        pos, data = self.screens[screen]
        require(
            sum(v == screen for _, windows in self.pages for v in windows.values())
            == 1,
            "不支持共享画面",
        )
        b = self.buf
        result = dict(
            page=page,
            window=row["window"],
            offset=offset,
            screen=screen,
            table=table,
            index=index,
            base_size=list(packed_at(data, 6, "HH")),
            label=row.get("label", ""),
        )
        if row["window"] != "B":
            sizes = {
                packed_at(self.screens[w["B"]][1], 6, "HH")
                for pg, w in self.pages
                if "B" in w and (pg == page or row["window"] == "G")
            }
            require(len(sizes) == 1, "缺少唯一的基本画布尺寸")
            result.update(
                screen_size=result["base_size"],
                screen_origin=list(packed_at(data, 2, "hh")),
                base_size=list(sizes.pop()),
            )
        if table == "texts":
            start = offset - 36
            require(
                row["kind"] == "text"
                and start >= pos
                and packed_at(b, start, "H") == (0x86,),
                "仅支持独立文本。按钮铭牌请指定 controls 表的控件偏移",
            )
            x, y, w, h = packed_at(b, start + 2, "hhHH")
            raw = (row["text"] + "\0").encode("utf-16le")
            require(
                len(raw) == packed_at(b, offset + 2, "H")[0]
                and b[offset + 8 : offset + 8 + len(raw)] == raw,
                "独立文本编码或边界不符",
            )
            require(
                sum(
                    1
                    for r in self.tables["texts"]
                    if identity(r) == identity(row)
                    and r["kind"] == "text"
                    and r["offset"] >= pos + 36
                    and packed_at(b, r["offset"] - 36, "Hhh") == (0x86, x, y)
                )
                == 1,
                "同位置独立文本不唯一",
            )
            result.update(
                kind="文本部件",
                text=row["text"],
                anchor_x=x + 2,
                anchor_y=y + 2,
                extent=[w, h],
            )
        else:
            x, y = row["anchor_x"], row["anchor_y"]
            siblings = [
                c
                for c in self.tables[table]
                if identity(c) == identity(row) and c["label"] == row["label"]
            ]
            if len(siblings) > 1:
                require(
                    sum((c["anchor_x"], c["anchor_y"]) == (x, y) for c in siblings)
                    == 1,
                    "同窗重名且同位置不可唯一定位",
                )
                result["duplicate"] = True
            require(
                row["label"].split() == [row["label"]]
                and "?" not in row["label"]
                and row["label"].encode("gbk", "replace").decode("gbk") == row["label"],
                "标号无法无损核对",
            )
            result.update(anchor_x=x, anchor_y=y)
            previous = max(
                (
                    v["offset"] + 8 + packed_at(b, v["offset"] + 2, "H")[0]
                    for v in self.tables[table]
                    if identity(v) == identity(row) and v["offset"] < offset
                ),
                default=pos,
            )
            try:
                action = record_evidence.identify(b, row, previous)
            except ValueError:
                action = None
            if action and action["kind"] == "page_switch":
                start = action["start"]
                captions = [
                    (i, t)
                    for i, t in enumerate(self.tables["texts"])
                    if identity(t) == identity(row)
                    and t["kind"] == "caption_candidate"
                    and t["offset"] == start + 142
                    and t["offset"] + len(t["text"].encode("utf-16le")) + 2
                    == offset - 10
                ]
                require(len(captions) <= 1, "铭牌归属不唯一")
                w, h = packed_at(b, start + 6, "HH")
                result["extent"] = [w - 1, h - 1]
                result.update(kind="开关", destination=action["target"])
                if captions:
                    result.update(
                        caption_index=captions[0][0], text=captions[0][1]["text"]
                    )
                else:
                    result["position_only"] = True
            elif (
                action
                and action["kind"] == "numeric"
                and offset - action["start"] == 218
            ):
                start = action["start"]
                result.update(
                    kind="数值显示",
                    device=action["fields"][0],
                    layout=218,
                    extent=list(packed_at(b, start + 6, "HH")),
                )
            elif (
                offset - 192 >= previous
                and packed_at(b, offset - 192, "Hhh") == (0x5A, x - 2, y - 2)
                and packed_at(b, offset - 110, "4H") == (48, 42, 1, 10)
            ):
                start = offset - 192
                field = record_evidence.device(b, offset - 36)
                require(
                    field["mode"] == 0x7101 and field["count"] == 1,
                    "不支持的数值显示设备布局",
                )
                result.update(
                    kind="数值显示",
                    device=field,
                    extent=list(packed_at(b, start + 6, "HH")),
                )
            else:
                start, tag = geometry_record(b, previous, offset, x - 2, y - 2)
                kind = POSITION_TAGS[tag]
                extra = int(tag in (0xB1, 0xB4, 0xB6, 0xB7, 0xBF, 0xC7, 0xC8))
                w, h = packed_at(b, start + 6, "HH")
                result.update(
                    kind=kind,
                    extent=[w - extra, h - extra],
                    position_only=True,
                    layout=offset - start,
                )
                if tag == 0xB1:
                    try:
                        field = record_evidence.device(b, offset - 36)
                    except ValueError:
                        field = None
                    if field and (field["mode"], field["dtype"], field["count"]) == (
                        257,
                        0,
                        1,
                    ):
                        result.update(device=field, position_only=False)
        require(result["anchor_x"] >= 2 and result["anchor_y"] >= 2, "目标位于屏幕外")
        result["start"] = start
        result["supported"] = (
            ["x", "y"]
            if result.get("position_only")
            else list(SUPPORTED[result["kind"]])
        )
        if result.get("duplicate") and "address" in result["supported"]:
            result["supported"].remove("address")
            result["read_only_address"] = True
        if result["window"] != "B":
            require(
                result["anchor_x"] < result["screen_size"][0] - 40
                or result["anchor_y"] >= 40,
                "不编辑窗口关闭区",
            )

        return result

    def verify_values(self, t, values):
        """Cross-check native readings against the selected record in the disk snapshot."""
        b = self.buf
        start = t["start"]
        kind = t["kind"]
        require(
            set(values)
            == set(GEOMETRY)
            | set(t["supported"])
            | ({"address"} if t.get("read_only_address") else set()),
            "属性回读字段不完整",
        )
        require(
            (values["x"] + 2, values["y"] + 2) == (t["anchor_x"], t["anchor_y"]),
            "磁盘位置不符",
        )
        if "extent" in t:
            require(t["extent"] == [values["width"], values["height"]], "磁盘尺寸不符")
        if t.get("position_only"):
            return
        if "text" in t:
            require(values["text"] == t["text"], "磁盘文字不符")
        if "font_size" in values:
            fs, weight, color = {
                "开关": (start + 116, start + 121, start + 126),
                "文本部件": (start + 14, start + 19, start + 24),
                "数值显示": (start + 48, start + 117, start + 122),
            }[kind]
            require(
                packed_at(b, fs, "H")[0] == values["font_size"] * 4,
                "字号与磁盘记录不符",
            )
            require(bool(b[weight] & 64) == values["bold"], "粗体与磁盘记录不符")
            require(
                "#" + b[color : color + 3].hex().upper() == values["text_color"],
                "文字色与磁盘记录不符",
            )
        if kind == "数值显示":
            require(
                bool(b[start + 21] & 4) == values["background_transparent"],
                "背景透明与磁盘记录不符",
            )
            require(
                "#" + b[start + 106 : start + 109].hex().upper()
                == values["background_color"],
                "背景色与磁盘记录不符",
            )
            d = t["device"]
            code = record_evidence.Variables.from_stream(b).lookup(
                values["address"], "W"
            )
            require(
                code == (d["dtype"], d["index"], d["count"]),
                "原厂地址与变量表及磁盘设备字段不符",
            )
        elif kind == "指示灯":
            addr = values["address"]
            require(
                re.fullmatch(r"\[00\]CB[0-9]{4}", addr)
                and int(addr[-4:], 16) == t["device"]["index"],
                "仅支持已确认的 00 站 CB 四位地址指示灯",
            )

    def validate(self, target, changes):
        require(
            set(changes) <= set(target["supported"]),
            f"该布局仅允许 {target['supported']}",
        )
        if "text" in changes:
            require(changes["text"] != target["text"], "文本没有变化")
        if "address" in changes:
            addr = changes["address"]
            require(
                not any(
                    identity(row) == identity(target)
                    and len(row["label"].split()) > 1
                    and target["label"] in row["label"].split()
                    for row in self.tables["controls"]
                ),
                "交叉参考标号分隔存在歧义",
            )
            if target["kind"] == "指示灯":
                require(
                    re.fullmatch(r"\[00\]CB[0-9]{4}", addr),
                    "指示灯仅支持 00 站 CB 四位地址",
                )
            else:
                db = record_evidence.Variables.from_stream(self.buf)
                code = db.lookup(addr, "W")
                require(
                    code and (code[0], code[2]) == (target["device"]["dtype"], 1),
                    "必须提供 VA 表中已声明的同类型、同站标量变量",
                )
        if changes.get("background_transparent") and "background_color" in changes:
            raise ValueError("不能同时开启透明和设置背景色")


def image_hashes(snapshot):
    """UG record IDs and payloads, excluding the native record envelope."""
    digests = {}
    for key, _, data in offline.block(snapshot.buf, snapshot.ug_offset, b"UG"):
        require(key not in digests, "工程图像编号不唯一")
        digests[key] = hashlib.sha256(data).hexdigest()
    return digests


def image_check(old, new, ops, updated):
    original, current = image_hashes(old), image_hashes(new)
    require(
        all(current.get(k) == v for k, v in original.items()),
        "原有 UG 图像内容变化或丢失",
    )
    links = []
    for i, (op, u) in enumerate(zip(ops, updated, strict=True), 1):
        t = op["target"]
        if t["kind"] != "开关" or t.get("position_only"):
            continue
        a = packed_at(old.buf, t["start"] + 78, "H")[0]
        b = packed_at(new.buf, u["start"] + 78, "H")[0]
        if a != b:
            require(
                set(op["changes"]).intersection(STYLE)
                and a in original
                and b in current,
                "开关图像引用变化无法核对",
            )
            links.append(dict(item=i, before=a, after=b))
    added = current.keys() - original.keys()
    require(
        added <= {link["after"] for link in links}, "出现未关联到清单开关的新增图像"
    )
    return dict(
        original=len(original),
        verified_unchanged=len(original),
        total=len(current),
        added=[dict(id=k, sha256=current[k]) for k in sorted(added)],
        switch_references=links,
    )


def differences(before, after, changes, allow_reflow):
    require(before.keys() == after.keys(), "重开后可读属性集合变化")
    changed = {
        k: {"before": v, "after": after[k]} for k, v in before.items() if v != after[k]
    }
    for k, wanted in changes.items():
        require(k in changed and after.get(k) == wanted, f"未读取到指定变化 {k}")
    extra = set(changed) - set(changes)
    if extra:
        require(
            allow_reflow
            and extra <= set(GEOMETRY)
            and bool({"text", "font_size", "bold"} & changes.keys()),
            f"原厂自动变更未授权字段 {sorted(extra)}，副本已拒绝",
        )
    return changed


def aligned_rect(data, raw, start, t):
    values = packed_at(raw, start + 10, "hhHH")
    x, y = t["anchor_x"] - 2, t["anchor_y"] - 2
    w, h = t["extent"]
    expected = (x & ~1, y & ~1, (w + 1) & ~1, (h + 1) & ~1)
    if values == expected:
        data[start + 10 : start + 18] = bytes(8)


def mask_record(s, t, changes, data):
    """Normalize only the selected object's known fields for comparison, never for writing."""
    base, raw = s.screens[t["screen"]]
    p = t["offset"] - base
    start = t["start"] - base

    def omit(a, n):
        require(0 <= a < a + n <= len(data), "比对字段越界")
        data[a : a + n] = bytes(n)

    kind = t["kind"]
    end = p + 8 + packed_at(raw, p + 2, "H")[0]

    def relative(at):
        require(at >= 0 and at + 4 <= len(raw), "附属坐标越界")
        x, y = packed_at(raw, at, "hh")
        struct.pack_into("<hh", data, at, x - t["anchor_x"], y - t["anchor_y"])

    def tail():
        at = end
        if raw[at : at + 2] == bytes((7, 0)) and at + 6 <= len(raw):
            size = offline.u32(raw, at + 2)
            if 4 <= size <= 4096 and at + size + 8 <= len(raw):
                at += 4 + size
        if at + 4 <= len(raw) and packed_at(raw, at, "hh") == (
            t["anchor_x"] + 23,
            t["anchor_y"] + 23,
        ):
            relative(at)

    if t.get("position_only") or kind == "指示灯":
        if "address" in changes:
            omit(p - 18, 2)
        if set(changes) & {"x", "y"}:
            relative(start + 2)
            relative(p - 8)
            tail()
            tag = packed_at(raw, start, "H")[0]
            if (
                tag in (0xB4, 0xB6, 0xB7, 0x5A)
                and packed_at(raw, start + 14, "H")[0] != 65535
            ):
                aligned_rect(data, raw, start, t)
            if tag == 0xB6 and p - start >= 146:
                relative(start + 96)
            if tag == 0xBF:
                for at in (start + 14, start + 22, start + 30, start + 38):
                    if packed_at(raw, at, "H")[0] in (0xB4, 0xB6, 0xB7):
                        relative(at + 2)
        return
    if kind == "数值显示":
        if set(changes) & {"x", "y"}:
            tail()
        if t.get("layout") == 218:
            if "address" in changes:
                omit(start + 172, 4)
            aligned_rect(data, raw, start, t)
        if "address" in changes:
            omit(p - 20, 4)
        if "background_transparent" in changes:
            data[start + 21] &= ~4
        if "background_color" in changes:
            omit(start + 106, 3)
        if "text_color" in changes:
            omit(start + 122, 3)
        if "font_size" in changes:
            omit(start + 48, 2)
        if "bold" in changes:
            data[start + 117] &= ~64
        omit(start + 2, 8)
        omit(p - 8, 4)
    elif kind == "文本部件":
        omit(start + 2, 8)
        if "font_size" in changes:
            omit(start + 14, 2)
        if "bold" in changes:
            data[start + 19] &= ~64
        if "text_color" in changes:
            omit(start + 24, 3)
        if "text" in changes:
            n = packed_at(raw, p + 2, "H")[0]
            omit(p + 2, 2)
            del data[p + 8 : p + 8 + n]
    elif kind == "开关":
        # Cover rectangles, text metrics and the native trailing style extension.
        omit(start + 2, 16)
        omit(p - 8, 4)
        omit(start + 96, 8)
        end = p + 8 + packed_at(raw, p + 2, "H")[0]
        if raw[end : end + 2] == b"\x07\0" and end + 6 <= len(raw):
            n = offline.u32(raw, end + 2)
            if n >= 36 and end + 8 + n <= len(raw):
                omit(end + 6, 4)
                # These two stored positions must move by exactly the object's delta.
                coords = end + 4 + n
                dx, dy = packed_at(raw, coords, "hh")
                struct.pack_into(
                    "<hh", data, coords, dx - t["anchor_x"], dy - t["anchor_y"]
                )
                if "font_size" in changes:
                    omit(end + 32, 2)
                if "bold" in changes:
                    omit(end + 34, 2)
        if "font_size" in changes:
            omit(start + 116, 2)
            omit(start + 138, 1)
        if "text_color" in changes:
            omit(start + 126, 3)
        if "bold" in changes:
            data[start + 121] &= ~64
        if set(changes) & {"font_size", "bold", "text_color"}:
            omit(start + 78, 2)
        if "text" in changes:
            for d in (34, 42, 56):
                omit(start + d, 2)
            del data[start + 142 : p - 10]


def record_end(s, t):
    b = s.buf
    p = t["offset"]
    end = p + 8 + packed_at(b, p + 2, "H")[0]
    if t["kind"] == "开关" and b[end : end + 2] == bytes((7, 0)):
        n = offline.u32(b, end + 2)
        if n >= 36:
            end += 8 + n
    return end


def independent(s, targets):
    seen = {}
    for i, t in enumerate(targets, 1):
        start = t["start"]
        end = record_end(s, t)
        base, raw = s.screens[t["screen"]]
        require(base <= start < end <= base + len(raw), f"清单第 {i} 项超出记录范围")
        for j, (a, b) in seen.items():
            require(start >= b or end <= a, f"清单第 {j} 和第 {i} 项指向重复或交叠记录")
        seen[i] = (start, end)


def normalized(s, screen, edits):
    # A variable-length string shifts later offsets. Work from the end of the untouched stream.
    data = bytearray(s.screens[screen][1])
    for t, changes in sorted(edits, key=lambda e: e[0]["start"], reverse=True):
        if t["screen"] == screen:
            mask_record(s, t, changes, data)
    return bytes(data)


def disk_check(old, new, target, changes):
    return disk_check_many(old, new, [(target, changes)])[0]


def disk_check_many(old, new, edits):
    require(edits, "缺少修改记录")
    independent(old, [t for t, _ in edits])
    require(
        old.pages == new.pages and old.screens.keys() == new.screens.keys(),
        "保存后目录或屏幕集合变化",
    )
    require(old.directory_bytes == new.directory_bytes, "原始页面目录变化")
    require(old.message_alarm == new.message_alarm, "原始消息或报警区变化")
    require(old.variables == new.variables, "原始变量区变化")
    edited = {t["screen"] for t, _ in edits}
    require(
        all(
            old.screens[k][1] == new.screens[k][1]
            for k in old.screens
            if k not in edited
        ),
        "其他屏幕二进制内容变化，拒绝交付",
    )
    text_changes = {}
    control_changes = {}
    for target, changes in edits:
        if "text" in changes:
            i = target.get("caption_index", target["index"])
            require(i not in text_changes, "多个修改指向同一文字")
            text_changes[i] = changes["text"]
        if target["table"] == "controls":
            control_changes[target["index"]] = changes
    for table, rows in old.tables.items():
        after = new.tables[table]
        require(len(rows) == len(after), f"保存后 {table} 条数变化")
        for i, (a, b) in enumerate(zip(rows, after, strict=True)):
            left = {k: v for k, v in a.items() if k != "offset"}
            right = {k: v for k, v in b.items() if k != "offset"}
            if table == "texts" and i in text_changes:
                left["text"] = text_changes[i]
            if table == "controls" and i in control_changes:
                changes = control_changes[i]
                for axis in ("x", "y"):
                    if axis in changes:
                        left["anchor_" + axis] = changes[axis] + 2
            require(left == right, f"发现非预期变化 {table} 记录 {i}")
    new_edits = [(relocate(new, t, changes), changes) for t, changes in edits]
    updated = [t for t, _ in new_edits]
    independent(new, updated)
    for screen in edited:
        require(
            normalized(old, screen, edits) == normalized(new, screen, new_edits),
            f"目标屏幕 {screen} 含未核准的字段变化，拒绝交付",
        )
    return updated


def relocate(new, target, changes):
    row = new.tables[target["table"]][target["index"]]
    updated = new.target(target["page"], row["offset"])
    for k in (
        "kind",
        "label",
        "screen",
        "window",
        "layout",
        "supported",
        "destination",
        "base_size",
        "screen_origin",
        "screen_size",
    ):
        require(target.get(k) == updated.get(k), f"目标标识或动作变化 {k}")
    if "address" in changes:
        if target["kind"] == "数值显示":
            db = record_evidence.Variables.from_stream(new.buf)
            d = updated["device"]
            require(
                db.lookup(changes["address"], "W")
                == (d["dtype"], d["index"], d["count"]),
                "保存后变量索引不符",
            )
        else:
            require(
                int(changes["address"][-4:], 16) == updated["device"]["index"],
                "保存后 CB 索引不符",
            )
    return updated


def reference_check(before, after, target, old_values, changes):
    return reference_check_many(before, after, [(target, old_values, changes)])


def reference_check_many(before, after, edits):
    report = {}
    for mode in ("first", "all"):

        def refs(folder):
            rows = bindings.read_csv((folder / f"{mode}.csv").read_bytes(), mode)
            return Counter(
                (p, w, label, addr, bw)
                for addr, bw, p, w, labels in rows
                for label in (labels.split() or [""])
            )

        original, current = refs(before), refs(after)
        expected = original.copy()
        seen = set()
        for target, old_values, changes in edits:
            if "address" not in changes:
                continue
            key = target["page"], target["window"], target["label"]
            require(key not in seen, "同一标号存在多条改址指令")
            seen.add(key)
            bw = "B" if target["kind"] == "指示灯" else "W"
            prior = (*key, old_values["address"], bw)
            require(
                [k for k in original if k[:3] == key] == [prior]
                and original[prior] == 1,
                "旧地址或引用归属不唯一",
            )
            del expected[prior]
            expected[(*key, changes["address"], bw)] = 1
        require(expected == current, f"{mode} 原厂交叉参考存在未指定变化")
        report[mode] = {
            "total": original.total(),
            "removed": list((original - current).elements()),
            "added": list((current - original).elements()),
        }
    return report
