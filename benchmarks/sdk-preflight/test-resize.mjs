import assert from "node:assert/strict";
import { Sandbox } from "floo-sandbox";

// The pinned SDK supplies the method. This transport records requests only.
const calls = [];
const sb = new Sandbox({
  async call(op, args) {
    calls.push([op, args]);
    return [{}, Buffer.alloc(0)];
  },
}, "local");
await sb.experimentalResize({ memoryMiB: 2048 });
await sb.experimentalResize({ memoryMiB: 512 });
await sb.experimentalResize({ keepWarm: 0 });
assert.deepEqual(calls, [
  ["resize", { sandbox_id: "local", memory: [2048, 2048] }],
  ["resize", { sandbox_id: "local", memory: [512, 512] }],
  ["resize", { sandbox_id: "local", keep_warm: 0 }],
]);
console.log("Node resize requests OK");
