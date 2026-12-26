import asyncio
import json
import os
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

import bindings


async def main():
    params = StdioServerParameters(
        command=sys.executable,
        args=["-X", "utf8", str(Path(__file__).with_name("server.py").resolve())],
    )
    async with stdio_client(params) as (r, w), ClientSession(r, w) as client:
        await client.initialize()
        registered = {t.name: t for t in (await client.list_tools()).tools}
        names = set(registered)
        assert names == {
            "vt_status",
            "vt_project",
            "vt_pages",
            "vt_capture",
            "vt_audit",
            "vt_bindings",
            "vt_properties",
            "vt_edit_target",
            "vt_edit_copy",
            "vt_project_check",
            "vt_edit_batch",
            "vt_edit_capabilities",
            "vt_structure_list",
            "vt_structure_copy",
            "vt_image_export",
        }

        structure = registered["vt_structure_copy"].inputSchema
        assert set(structure["required"]) == {"path", "operation", "expected_sha256"}
        assert structure["properties"]["validate_only"]["default"] is False
        assert structure["$defs"]["Operation"]["additionalProperties"] is False
        assert (
            len(structure["$defs"]["Operation"]["properties"]["action"]["enum"]) == 14
        )
        edit_schema = registered["vt_edit_copy"].inputSchema
        assert set(edit_schema["required"]) == {
            "path",
            "page",
            "offset",
            "expected_sha256",
            "changes",
        }
        assert edit_schema["properties"]["allow_reflow"]["default"] is False
        assert edit_schema["$defs"]["EditChanges"]["additionalProperties"] is False
        assert edit_schema["$defs"]["EditChanges"]["minProperties"] == 1
        batch = registered["vt_edit_batch"].inputSchema
        assert set(batch["required"]) == {"path", "expected_sha256", "items"}
        assert batch["properties"]["items"]["minItems"] == 1
        assert batch["properties"]["items"]["maxItems"] == 20
        assert batch["properties"]["validate_only"]["default"] is False
        assert batch["$defs"]["BatchItem"]["additionalProperties"] is False
        assert (
            batch["$defs"]["BatchItem"]["properties"]["allow_reflow"]["default"]
            is False
        )
        assert registered["vt_project_check"].inputSchema["required"] == ["path"]

        async def call(name, **args):
            reply = await client.call_tool(name, args)
            if reply.isError:
                raise RuntimeError(reply.content[0].text)
            return reply.structuredContent

        print(await call("vt_status"))
        if len(sys.argv) > 1:
            path = sys.argv[1]
            before = await call("vt_project", path=path)
            data = await call("vt_pages", path=path)
            print(data["count"], data["pages"][0], data["pages"][-1])
            audit = await call("vt_audit", path=path)

            rows = json.loads(
                (Path(audit["directory"]) / "audit.json").read_text("utf8")
            )
            assert sorted(rows["page_ids"]) == sorted(p["id"] for p in data["pages"])
            print(audit)
            summary = await call("vt_bindings", path=path)
            print(summary)
            assert summary["controls"] == audit["counts"]["controls"]
            assert summary["matched"] + summary["unresolved"] == summary["controls"]
            proof = json.loads(
                (Path(summary["directory"]) / "bindings.json").read_text("utf8")
            )
            assert (
                sum(len(v["references"]) for v in proof["controls"]) == summary["links"]
            )
            assert not summary["review_warning"], summary["review_warning"]
            assert summary["source_hash_verified"] and summary["project"] == before
            assert summary["planned"] == summary["attempted"]
            assert (
                summary["matched"] + summary["navigation_observed"] + summary["pending"]
                == summary["controls"]
            )
            assert sorted(summary["page_ids"]) == sorted(rows["page_ids"])
            assert len({bindings.location(c) for c in proof["controls"]}) == len(
                proof["controls"]
            )
            native = {}
            for mode in ("first", "all"):
                native[mode] = set()
                for addr, bw, page, window, labels in bindings.read_csv(
                    (Path(summary["directory"]) / f"native_{mode}.csv").read_bytes(),
                    mode,
                ):
                    for label in labels.split():
                        native[mode].add((page, window, label, addr, bw))
            for record in proof["controls"]:
                label = record["label"].encode("gbk", "replace").decode("gbk")
                for ref in record["references"]:
                    key = (
                        record["page"],
                        record["window"],
                        label,
                        ref["address"],
                        ref["bw"],
                    )
                    assert key in native["all"], key
                    if ref["scope"] == "first":
                        assert key in native["first"], key
                if record["status"] == "record_verified":
                    evidence = record["record"]
                    assert {(v["address"], v["bw"]) for v in evidence["fields"]} == {
                        (r["address"], r["bw"]) for r in record["references"]
                    }
                    assert all(
                        evidence["start"] < v["offset"] <= record["offset"] - 36
                        for v in evidence["fields"]
                    )
                if record["status"].endswith("_observed"):
                    assert not record["references"]
                    check = record["check"]
                    assert check["view_verified"]
                    if check["reason"] == "native_close_prompt":
                        assert record["record"]["kind"] == "window_switch"
                    else:
                        assert check["actions"] and not any(
                            a["addresses"] for a in check["actions"]
                        )
                if record["status"] == "position_verified":
                    check = record["check"]
                    assert check["box"][:2] == [
                        record["anchor_x"] - 2,
                        record["anchor_y"] - 2,
                    ]
                    observed = {
                        v for action in check["actions"] for v in action["addresses"]
                    }
                    assert all(r["address"] in observed for r in record["references"])
            if os.environ.get("VT_EXPECT_PENDING"):
                assert summary["pending"] == int(os.environ["VT_EXPECT_PENDING"]), (
                    summary
                )
            pages = sys.argv[2:] or [data["pages"][0]["id"]]
            out = await call(
                "vt_capture",
                path=path,
                pages=pages,
                view="editor" if len(pages) == 1 else "canvas",
            )
            assert [i["id"] for i in out["captures"]] == pages

            for point in json.loads(os.environ.get("VT_TEST_POINTS", "[]")):
                page, x, y, label = point
                props = await call(
                    "vt_properties", path=path, page=page, x=x, y=y, label=label
                )
                assert props["properties"]["label"] == label
                print(
                    label,
                    props["properties"]["kind"],
                    props["properties"]["address_candidates"],
                )
            assert before == await call("vt_project", path=path)
            print(out["directory"], [i["title"] for i in out["captures"]])


if __name__ == "__main__":
    asyncio.run(main())
