"""Lossless extraction and verification of user-supplied PNGs. No image generation."""

import hashlib
import io
import json
import struct
import tempfile
import uuid
import zlib
from pathlib import Path

from PIL import Image

import offline
from edit_guard import Snapshot, require

SIGNATURE = b"\x89PNG\r\n\x1a\n"
LIMIT = 16 * 1024 * 1024


def png_end(data, start=0):
    require(data.startswith(SIGNATURE, start), "缺少 PNG 文件头")
    pos = start + 8
    while pos + 12 <= len(data):
        n, kind = struct.unpack_from(">I4s", data, pos)
        end = pos + 12 + n
        require(end <= len(data) and end - start <= LIMIT, "PNG 长度异常或超过 16 MiB")
        require(
            zlib.crc32(data[pos + 4 : end - 4])
            == struct.unpack_from(">I", data, end - 4)[0],
            "PNG 校验失败",
        )
        if kind == b"IEND":
            require(n == 0, "PNG 结束块无效")
            return end
        pos = end
    raise ValueError("PNG 数据不完整")


def info(data):
    require(png_end(data) == len(data), "PNG 含额外尾部数据")
    with Image.open(io.BytesIO(data), formats=["PNG"]) as im:
        require(
            0 < im.width <= 4096 and 0 < im.height <= 4096 and not im.is_animated,
            "仅允许 4096 × 4096 以内的静态 PNG",
        )
        pixels = im.convert("RGBA").tobytes()
        return {
            "width": im.width,
            "height": im.height,
            "sha256": hashlib.sha256(data).hexdigest(),
            "rgba_sha256": hashlib.sha256(pixels).hexdigest(),
        }


def input_png(path, expected):
    p = Path(path)
    require(
        p.is_absolute()
        and not str(p).startswith("\\\\")
        and p.suffix.lower() == ".png",
        "请用本地 PNG 绝对路径",
    )
    p = p.resolve(strict=True)
    require(
        p.is_file()
        and p.suffix.lower() == ".png"
        and not str(p).startswith("\\\\")
        and 0 < p.stat().st_size <= LIMIT,
        "源图片类型或大小不符",
    )
    data = p.read_bytes()
    require(hashlib.sha256(data).hexdigest() == expected, "输入图片 SHA-256 不符")
    return data, info(data)


def embedded(s, ids=None):
    for key, _, raw in offline.block(s.buf, s.ug_offset, b"UG"):
        if ids is not None and key not in ids:
            continue
        pos = 0
        index = 0
        while (pos := raw.find(SIGNATURE, pos)) >= 0:
            end = png_end(raw, pos)
            yield key, index, raw[pos:end]
            index += 1
            pos = end


def export(source, sha, version, ids):
    if ids is not None:
        require(
            0 < len(ids) <= 256
            and len(set(ids)) == len(ids)
            and all(type(i) is int and 0 <= i <= 65535 for i in ids),
            "需要 1 至 256 个不重复的 UG 编号",
        )
    path = Path(source["path"])
    s = Snapshot(path)
    root = Path.home() / "Documents" / "keyence-vtstudio-mcp" / "images"
    root.mkdir(parents=True, exist_ok=True)
    dest = root / ("images_" + uuid.uuid4().hex)
    items = []
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        pending = Path(tmp) / "files"
        pending.mkdir()
        for key, index, data in embedded(s, ids):
            name = f"ug_{key}_{index}.png"
            record = dict(id=key, index=index, file=name, **info(data))
            with (pending / name).open("xb") as f:
                f.write(data)
            require(sha(pending / name) == record["sha256"], "图像写出不一致")
            items.append(record)
        if ids:
            require(
                set(ids) == {item["id"] for item in items},
                "部分 UG 编号不存在或没有可提取 PNG",
            )
        result = {
            "version": version,
            "project": source,
            "count": len(items),
            "directory": str(dest),
            "manifest": str(dest / "manifest.json"),
            "source_hash_verified": True,
            "coverage": "UG 内可识别的原始 PNG。一个记录可能有多个图像，未渲染或推断用途。",
        }
        (pending / "manifest.json").write_text(
            json.dumps(dict(result, items=items), ensure_ascii=False, indent=2), "utf8"
        )
        require(sha(path) == source["sha256"], "导出期间工程已变化")
        pending.rename(dest)
    return result
