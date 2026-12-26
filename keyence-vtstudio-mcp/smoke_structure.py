"""Protocol regression on a trusted project and an explicit, hash-bound manifest."""

import argparse
import asyncio
import json
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from server import sha


async def run(project, manifest, validate_only=False):
    path = str(project.resolve(strict=True))
    digest = sha(project)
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

        print((await call("vt_status"))["version"], flush=True)
        data = json.loads(manifest.read_text("utf-8-sig"))
        if (
            set(data) != {"expected_sha256", "operation"}
            or data["expected_sha256"] != digest
        ):
            raise ValueError("必须明确提供源 SHA-256 和单项 operation")
        preview = await call("vt_structure_copy", path=path, **data, validate_only=True)
        assert (
            preview["validate_only"]
            and "copy" not in preview
            and sha(project) == digest
        )
        assert preview["operation"] == data["operation"]
        print("preflight", preview["operation"]["action"], flush=True)
        if validate_only:
            return preview
        result = await call("vt_structure_copy", path=path, **data)
        assert (
            result["native_saved"] and result["reopened"] and result["native_checked"]
        )
        assert all(result["checks"][stage]["passed"] for stage in ("before", "after"))
        assert set(result["references"]) == {"first", "all"}
        assert (
            sha(project) == digest
            and sha(Path(result["copy"])) == result["copy_sha256"] != digest
        )
        assert json.loads(Path(result["diff"]).read_text("utf8")) == result
        for name in result["artifacts"]:
            assert (Path(result["directory"]) / name).stat().st_size
        print(result["diff"], result["references"], flush=True)
        return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--validate-only", action="store_true")
    args = parser.parse_args()
    asyncio.run(run(args.project, args.manifest, args.validate_only))
