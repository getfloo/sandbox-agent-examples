import { execFileSync } from "node:child_process";
import assert from "node:assert/strict";
import { Sandbox as Before } from "before-open";
import { Sandbox } from "floo-sandbox";

// Local stand-in for the pinned clients' remote file transport.
function local(Client) {
  const files = new Map();
  return new Client({
    write: async (_, path, data) => files.set(path, Buffer.from(data)),
    read: async (_, path) => files.get(path),
    readText: async (_, path) => files.get(path).toString("utf8"),
  }, "local");
}

const path = "/work/answer.js";
const source = "console.log(6 * 7)\n";
for (const Client of [Before, Sandbox]) {
  const sb = local(Client);
  await sb.filesystem.writeText(source, path);
  assert.equal(await sb.filesystem.readText(path), source);
  if (Client === Before) {
    assert.throws(() => sb.open(path, "a+"), /sb.open is not a function/);
    console.log("Node 0.7.10: sb.open is not a function");
  } else {
    const file = await sb.open(path, "a+");
    await file.write("// done\n");
    await file.close();
    const readBack = await sb.filesystem.readText(path);
    assert.equal(readBack, source + "// done\n");
    const result = execFileSync(process.execPath, ["-"], {
      input: readBack, timeout: 5000, encoding: "utf8",
    });
    assert.equal(result.trim(), "42");
    console.log("Node 0.7.15 append verified, local result 42");
  }
}
console.log("Node filesystem round trip verified on both versions");
