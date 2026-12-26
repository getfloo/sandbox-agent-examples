// Test the public Node command handle. Every service response is synthetic.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { FlooClient, NotFoundError } from "floo-sandbox";

assert.equal(JSON.parse(readFileSync("node_modules/floo-sandbox/package.json")).version, "0.9.2");
const reply = (fields, text = "") =>
  new Response(Buffer.concat([Buffer.from(JSON.stringify(fields) + "\n"), Buffer.from(text)]));
const missing = () => reply({ error: { raised: "NotFoundError", message: "command ended" } });

for (const scenario of ["signal", "finished first", "lost output"]) {
  test(scenario, { timeout: 5000 }, async t => {
    const pending = new Map(["preview", "test"].map(id => [id, Promise.withResolvers()]));
    const calls = [];
    t.mock.method(globalThis, "fetch", async (url, { body }) => {
      const op = url.split("/").at(-1);
      if (op === "direct") return reply({});
      const args = JSON.parse(body.subarray(0, body.indexOf(10)).toString());
      calls.push([op, args.sandbox_id, args.process_id]);
      assert.equal(args.sandbox_id, "saved");
      switch (op) {
        case "session": return reply({});
        case "run": {
          const id = args.args[0];
          assert.ok(pending.has(id));
          assert.equal(args.timeout, 30);
          return reply({ process_id: id, chunks: [[1, 6]], ended: false }, "ready\n");
        }
        case "output": return pending.get(args.process_id).promise;
        case "kill": return scenario === "finished first" ? missing() : reply({});
        case "forget": return reply({});
        default: throw new Error("unexpected request: " + op);
      }
    });

    const client = new FlooClient();
    try {
      const sb = await client.sandboxes.fromId("saved");
      const preview = await sb.exec(["preview"], { timeoutMs: 30_000 });
      const run = await sb.exec(["test"], { timeoutMs: 30_000 });
      const reader = run.stdout.getReader();
      assert.deepEqual(await reader.read(), { value: "ready\n", done: false });
      reader.releaseLock();
      assert.equal(run.poll(), null);
      await run.kill();
      assert.equal(run.poll(), null); // kill returned before the final output reply
      assert.equal(preview.poll(), null);
      const end = code => reply({ returncode: code, ended: true, chunks: [] });
      pending.get("test").resolve(scenario === "lost output" ? missing()
        : end(scenario === "signal" ? -9 : 0));
      if (scenario === "lost output") await assert.rejects(run.wait(), NotFoundError);
      else assert.equal(await run.wait(), scenario === "signal" ? 137 : 0);
      assert.equal(preview.poll(), null);
      pending.get("preview").resolve(end(0));
      assert.equal(await preview.wait(), 0);
      assert.equal(await preview.stdout.readText(), "ready\n");
      assert.deepEqual(calls.filter(([op]) => op === "kill"), [["kill", "saved", "test"]]);
      assert.equal(calls.filter(([op]) => op === "run").length, 2);
      assert.ok(!calls.some(([op]) => op === "terminate"));
    } finally {
      for (const item of pending.values()) item.resolve(missing());
      client.close();
    }
  });
}
