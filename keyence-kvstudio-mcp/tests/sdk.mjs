import {Client} from "@modelcontextprotocol/sdk/client/index.js";
import {StdioClientTransport} from "@modelcontextprotocol/sdk/client/stdio.js";
import assert from "node:assert/strict";
import path from "node:path";
const client=new Client({name:"private-offline-smoke",version:"1.0.0"});
const sample=path.resolve("tests/demo_cylinder.st");
try {
  await client.connect(new StdioClientTransport({command:process.env.KV_EXE,env:{...process.env,KV_REQUIRE_PRIVATE_STATION:"1"}}));
  const list=await client.listTools();
  assert.equal(list.tools.length,24);
  async function run(name,args={}) {
    const r=await client.callTool({name,arguments:args});
    assert.ok(!r.isError,JSON.stringify(r.content).slice(0,250));
    return r.structuredContent;
  }
  assert.equal((await run("kv_status")).privateStationOnly,true);
  assert.equal((await run("kv_program_analyze",{path:sample})).modules,2);
  assert.equal((await run("kv_program_analyze",{path:sample,view:"signatures",module:"FB_CylDemo"})).total,9);
  if(process.env.KV_GOOD) {
    const plan=await run("kv_project_preview",{path:process.env.KV_GOOD,inputPath:path.resolve("tests/batch_demo.st")});
    assert.equal(plan.programs,1);
    assert.equal(plan.functionBlocks,1);
  }
  if(process.env.KV_PRE && process.env.KV_POST) {
    const t=await run("kv_variable_table",{path:process.env.KV_POST,baselinePath:process.env.KV_PRE,limit:1});
    assert.deepEqual(t.items[0].changedFields,["type"]);
  }
  if(process.env.KV_TEXT) {
    const d=await run("kv_build_diagnostics",{path:process.env.KV_TEXT,limit:2});
    assert.equal(d.errorCount,27);
    assert.equal(d.nextOffset,2);
    assert.equal(d.items[0].code,"214");
  }
  console.log(client.getServerVersion(),list.tools.length,"tools OK");
} finally {await client.close();}
