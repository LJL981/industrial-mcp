"""Protocol regression on a trusted project and an explicit, hash-bound manifest."""

import argparse
import asyncio
import json
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from server import sha


async def run(project, manifest=None, validate_only=False):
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
        if manifest is None:
            result = await call("vt_project_check", path=path)
            assert Path(result["screenshot"]).is_file() and sha(project) == digest
            assert json.loads(Path(result["report"]).read_text("utf8")) == result
            print(result["report"], result["check"], flush=True)
            return result
        data = json.loads(manifest.read_text("utf-8-sig"))
        if (
            set(data) != {"expected_sha256", "items"}
            or data["expected_sha256"] != digest
        ):
            raise ValueError("清单必须只含与源文件匹配的 expected_sha256 和 items")
        preview = await call("vt_edit_batch", path=path, **data, validate_only=True)
        assert (
            preview["validate_only"]
            and "copy" not in preview
            and sha(project) == digest
        )
        print("preflight", preview["count"], preview["edited_pages"], flush=True)
        if validate_only:
            return preview
        result = await call("vt_edit_batch", path=path, **data)
        assert (
            sha(project) == digest
            and sha(Path(result["copy"])) == result["copy_sha256"] != digest
        )
        assert result["reopened"] and result["native_saved"]
        assert (
            result["checks"]["before"]["passed"] and result["checks"]["after"]["passed"]
        )
        assert len(result["items"]) == len(data["items"])
        for item, planned in zip(result["items"], preview["items"], strict=True):
            assert item["target"] == planned["target"]
            assert all(item["after"][k] == v for k, v in planned["changes"].items())
        assert set(result["references"]) == {"first", "all"}
        assert json.loads(Path(result["diff"]).read_text("utf8")) == result
        for name in result["artifacts"]:
            assert (Path(result["directory"]) / name).stat().st_size
        print(result["diff"], result["checks"], flush=True)
        return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("manifest", nargs="?", type=Path)
    parser.add_argument("--validate-only", action="store_true")
    opts = parser.parse_args()
    if opts.validate_only and not opts.manifest:
        parser.error("--validate-only requires a manifest")
    asyncio.run(run(opts.project, opts.manifest, opts.validate_only))
