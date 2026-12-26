"""Explicit, single-target MCP integration check on a trusted local project."""

import argparse
import asyncio
import json
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from server import sha


async def main(path, page, offset, changes, allow_reflow=False):
    params = StdioServerParameters(
        command=sys.executable,
        args=["-X", "utf8", str(Path(__file__).with_name("server.py").resolve())],
    )
    async with stdio_client(params) as (r, w), ClientSession(r, w) as client:
        await client.initialize()

        async def call(name, **args):
            reply = await client.call_tool(name, args)
            if reply.isError:
                raise RuntimeError(reply.content[0].text)
            return reply.structuredContent

        print(await call("vt_status"), flush=True)
        args = dict(path=str(path), page=page, offset=offset)
        before = sha(path)
        t = await call("vt_edit_target", **args)
        assert t["project"]["sha256"] == before
        print(t["target"]["kind"], t["values"], flush=True)
        data = await call(
            "vt_edit_copy",
            **args,
            expected_sha256=before,
            changes=changes,
            allow_reflow=allow_reflow,
        )
        print(data["diff"], data["differences"], data["references"], flush=True)
        assert (
            data["native_saved"] and data["reopened"] and data["before"] == t["values"]
        )
        assert data["copy_sha256"] == sha(Path(data["copy"])) != before == sha(path)
        assert json.loads(Path(data["diff"]).read_text("utf8")) == data
        for k, v in data["requested"].items():
            assert data["after"][k] == v
        assert set(data["references"]) == {"first", "all"}
        return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("page")
    parser.add_argument("offset", type=int)
    parser.add_argument("changes_file", type=Path)
    parser.add_argument("--allow-reflow", action="store_true")
    opts = parser.parse_args()
    asyncio.run(
        main(
            opts.project.resolve(strict=True),
            opts.page,
            opts.offset,
            json.loads(opts.changes_file.read_text("utf-8-sig")),
            opts.allow_reflow,
        )
    )
