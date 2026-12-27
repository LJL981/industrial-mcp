"""Guarded native object property access. Only invoked on a disposable private copy."""

import re
import struct
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from gt_checks import rect, require
from gt_identity import index
from native_gt import digest

MARKER = bytes.fromhex("fffeff00fffeff03320034003100")


def u32(b, i):
    return struct.unpack_from("<I", b, i)[0]


def col(tone):
    return bytes.fromhex(tone) + bytes(1)


def parse(page, b, count, *, image_only=False):
    require(
        0 < count < 256
        and len(b) > 115
        and b[23:25] == struct.pack("<H", count)
        and b[13:23] == "1.410".encode("utf-16le"),
        "原厂组版本或数量不符 " + page,
    )
    offset = 51 + struct.unpack_from("<H", b, 29)[0]
    require(
        b[offset : offset + 3] == bytes.fromhex("fffeff") and u32(b, offset - 4) == int(page[2:]),
        page + " 画面头不匹配",
    )
    title = b[offset : offset + 4 + 2 * b[offset + 3]]
    require(4 <= len(title) <= 136, "画面名称格式异常")
    starts = []
    ids = set()
    for found in re.finditer(re.escape(title), b):
        j = found.end()
        if b[j + 8 : j + 22] == MARKER:
            ident = u32(b,j+22)
            if image_only:
                require(10000 <= ident < 65536 and ident not in ids, f"{page} 对象组编号异常")
                ids.add(ident)
            else:
                require(ident == 10000 + len(starts), f"{page} 内部编号不连续，未写入")
            starts.append(j)
            if len(starts) == count:
                break
    require(len(starts) == count and starts[0] == offset + len(title), page + " 对象记录数量不匹配")
    return title, starts


def jpeg_proof(group, js, rows):
    proofs = []
    photos = [rect(i["fields"]) for i in rows if i["kind"] == "JPEG"]
    for j in js:
        if u32(group, j + 86) != 15:
            continue
        x, y, r, t = struct.unpack_from("<4i", group, j + 54)
        box = (x, y, r - x, t - y)
        if box not in photos:
            continue
        pos = j + 90 + ((r - x + 1) // 2) * 4 * (t - y)
        require(group[pos : pos + 16] == bytes(8) + struct.pack("<ii", 15, 15), "JPEG 长度头不匹配")
        length = u32(group, pos + 16)
        jpg = group[pos + 20 : pos + 20 + length]
        require(
            len(jpg) == length and jpg.startswith(b"\xff\xd8") and jpg.endswith(b"\xff\xd9"),
            "原始 JPEG 不完整",
        )
        proofs.append(
            dict(box=list(box), bytes=length, jpeg=digest(jpg), pixels=digest(group[j + 90 : pos]))
        )
    require(len(proofs) == len(photos), "无法确认所有原图")
    return proofs


SHAPE = "Square_3D_Fixed Width_Push : Rect_12"


class PropertyChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    screen: str = Field(pattern=r"^[BW]-[1-9][0-9]{0,4}$")
    id: int = Field(ge=10000, le=10254, strict=True)
    field: Literal["文本颜色", "图形颜色"]
    before: str = Field(min_length=1, max_length=32)
    after: str = Field(pattern=r"^[0-9A-Fa-f]{6}$")


def rgb(value):
    names = {
        "黑": "000000",
        "白": "ffffff",
        "红": "ff0000",
        "绿": "00ff00",
        "蓝": "0000ff",
        "黄": "ffff00",
        "青绿": "00ffff",
        "紫红": "ff00ff",
    }
    if value in names:
        return names[value]
    require(
        isinstance(value, str) and re.fullmatch(r"[0-9]{1,3}(?:, *[0-9]{1,3}){2}", value),
        f"无法解析原厂颜色 {value!r}",
    )
    return bytes(map(int, value.split(","))).hex()


def rgb565(value):
    r, g, b = bytes.fromhex(value)
    return r >> 3, g >> 2, b >> 3


def prepare(items, changes):
    require(1 <= len(changes) <= 160, "每批需要 1 至 160 项")
    catalog = index(items)
    targets = {}
    for c in changes:
        key = c.screen, str(c.id)
        prefix = f"{c.screen} {c.id} "
        require(
            key not in targets and key in catalog and int(c.screen[2:]) <= 32767,
            prefix + "编号不存在或重复",
        )
        obj = catalog[key]
        f = obj["fields"]
        if c.field == "文本颜色":
            require(obj["kind"] == "注释显示(简单)", prefix + "仅支持简单注释文字色")
        else:
            sub = f.get("子记录", [])
            require(
                obj["kind"] in ("开关", "画面切换开关")
                and f["种类"].endswith("[条件 OFF]")
                and f.get("图形") == SHAPE
                and len(sub) == 1
                and sub[0].get("种类") == "条件 ON"
                and sub[0].get("图形") == SHAPE,
                prefix + "仅支持双状态 Rect_12 开关 OFF 填充色",
            )
        require(f.get(c.field) == c.before, prefix + "原值不匹配")
        rgb(c.before)
        targets[key] = c
    return targets


def changed(c):
    return rgb565(rgb(c.before)) != rgb565(c.after)


def slots(group, starts, c, tone, *, saved=False):
    k = c.id - 10000
    prefix = f"{c.screen} {c.id} "
    require(0 <= k < len(starts), prefix + "组内找不到目标编号")
    j = starts[k]
    end = starts[k + 1] if k + 1 < len(starts) else len(group)
    obj = group[j:end]

    def matches(pos):
        data = obj[pos : pos + 4]
        if saved:
            return len(data) == 4 and data[-1] == 0 and rgb565(data[:3].hex()) == rgb565(tone)
        return data == col(tone)

    if c.field == "文本颜色":
        require(len(obj) > 225 and obj[222:225] == bytes.fromhex("fffeff"), prefix + "注释记录不匹配")
        pos = 238 + obj[225] * 2
        require(matches(pos), prefix + "文字颜色回读不符")
        return [j + pos]
    require(obj.count(SHAPE.encode("utf-16le")) == 2, prefix + "开关图形记录不匹配")
    candidates = [[at, at + 3297, at + 3305] for at in (5008, 5024, 5232, 5248)]
    found = [entry for entry in candidates if all(matches(p) for p in entry)]
    require(len(found) == 1, prefix + "填充色记录不唯一或不匹配")
    return [j + p for p in found[0]]


def apply_group(page, group, count, changes):
    _, starts = parse(page, group, count)
    result = bytearray(group)
    for c in changes:
        require(c.screen == page, "目标画面错误")
        for at in slots(group, starts, c, rgb(c.before)):
            if changed(c):
                result[at : at + 4] = col(c.after)
    return bytes(result)


def check_group(page, group, count, changes):
    _, starts = parse(page, group, count)
    for c in changes:
        require(c.screen == page, "回读画面错误")
        slots(group, starts, c, c.after, saved=True)
