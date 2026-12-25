// Use a snapshot image for the check. The original build belongs to the caller.
import assert from "node:assert/strict";
import { FlooClient } from "floo-sandbox";

async function checkCopy(client, app, build) {
  const image = await build.snapshotFilesystem({ ttlMs: 3_600_000 });
  const test = await client.sandboxes.create(app, image, {
    cpu: 1, memoryMiB: 512, timeoutMs: 300_000,
  });
  try {
    const revision = await test.filesystem.readText("/work/build.txt");
    if (revision !== "revision-7") throw new Error("wrong revision");
  } finally {
    await test.terminate();
  }
}

const reply = (fields, data = "") => new Response(JSON.stringify(fields) + "\n" + data);
async function check(name, error) {
  const calls = [];
  const fetch = globalThis.fetch;
  globalThis.fetch = async (url, { body }) => {
    const op = url.split("/").at(-1);
    if (op === "direct") return reply({});
    calls.push(op);
    const args = JSON.parse(body.subarray(0, body.indexOf(10)).toString());
    if (op === "session") {
      assert.equal(args.sandbox_id, "source");
      return reply({});
    }
    if (op === "snapshot") {
      assert.deepEqual(args, { sandbox_id: "source", ttl: 3600 });
      if (name === "busy") return new Response("still running", { status: 400 });
      return reply({ image_id: "im-build" });
    }
    if (op === "create") {
      assert.equal(args.image_id, "im-build");
      assert.equal(args.dockerfile, undefined);
      assert.equal(args.timeout, 300);
      assert.deepEqual(args.cpu, [1, 1]);
      assert.deepEqual(args.memory, [512, 512]);
      if (name === "full") return new Response("capacity", { status: 400 });
      return reply({ sandbox_id: "copy", app_id: "demo" });
    }
    assert.equal(args.sandbox_id, "copy");
    if (op === "read") {
      assert.equal(args.path, "/work/build.txt");
      const data = name === "stale" ? "revision-6" : "revision-7";
      return reply({ whole: Buffer.byteLength(data) }, data);
    }
    assert.equal(op, "terminate");
    return reply({ exit_code: 0 });
  };
  const client = new FlooClient();
  try {
    const app = await client.apps.fromName("fixture", { createIfMissing: true });
    const build = await client.sandboxes.fromId("source");
    const copied = checkCopy(client, app, build);
    if (error) await assert.rejects(copied, error);
    else await copied;
  } finally {
    client.close();
    globalThis.fetch = fetch;
  }
  const expected = ["session", "snapshot"];
  if (name !== "busy") expected.push("create");
  if (name === "pass" || name === "stale") expected.push("read", "terminate");
  assert.deepEqual(calls, expected);
  console.log("Node image", name, "OK");
}

for (const [name, error] of Object.entries({
  pass: null, busy: /still running/, full: /capacity/, stale: /wrong revision/,
})) await check(name, error);
