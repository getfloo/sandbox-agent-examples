// Test the public Node command handle. Every service response is synthetic.
import test from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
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

// A replacement app process holds a trusted job record, never the old run handle.
// Only a trusted grader can write the receipt. The workspace is untrusted.
const record = Object.freeze({
  owner: "alice", machine: "saved", attempt: "trial-7", revision: "rev-4",
});
const result = Buffer.from("42\n");
const sha = bytes => createHash("sha256").update(bytes).digest("hex");
const receipt = Object.freeze({ ...record, digest: sha(result), exit: 0 });

async function recover(client, principal, job, accepted, archived) {
  if (job.owner !== principal) throw new Error("wrong owner");
  if (!accepted) return "pending";
  if (Object.keys(job).some(k => job[k] !== accepted[k]) || accepted.exit !== 0)
    throw new Error("wrong receipt");
  let bytes = archived;
  if (!bytes) {
    const sb = await client.sandboxes.fromId(job.machine);
    if (await sb.poll() !== null) return "need archive";
    bytes = await sb.filesystem.readBytes("/work/" + job.attempt + ".txt");
  }
  if (sha(bytes) !== accepted.digest) throw new Error("bytes changed");
  return Buffer.from(bytes).toString("utf8");
}

const cases = [
  ["original bytes", {}, "42\n", ["session", "wait", "read"]],
  ["no grade yet", { accepted: null }, "pending", []],
  ["other user", { user: "bob" }, /wrong owner/, []],
  ["old test", { accepted: { ...receipt, attempt: "trial-6" } }, /wrong receipt/, []],
  ["wrong revision", { accepted: { ...receipt, revision: "rev-3" } }, /wrong receipt/, []],
  ["failed command", { accepted: { ...receipt, exit: 1 } }, /wrong receipt/, []],
  ["same length overwrite", { file: Buffer.from("43\n") }, /bytes changed/, ["session", "wait", "read"]],
  ["machine ended", { exit: 0 }, "need archive", ["session", "wait"]],
  ["saved outside", { archived: result }, "42\n", []],
  ["bad archive", { archived: Buffer.from("43\n") }, /bytes changed/, []],
];

for (const [label, options, outcome, expected] of cases) {
  test("restart: " + label, { timeout: 5000 }, async t => {
    const { user = "alice", accepted = receipt, file = result, exit = null, archived } = options;
    const calls = [];
    t.mock.method(globalThis, "fetch", async (url, { body }) => {
      const op = url.split("/").at(-1);
      if (op === "direct") return reply({});
      calls.push(op);
      const args = JSON.parse(body.subarray(0, body.indexOf(10)).toString());
      assert.equal(args.sandbox_id, record.machine);
      if (op === "session") return reply({});
      if (op === "wait") return reply({ exit_code: exit });
      if (op === "read") {
        assert.equal(args.path, "/work/trial-7.txt");
        return reply({ whole: file.length }, file);
      }
      throw new Error("unexpected request: " + op);
    });
    const client = new FlooClient();
    try {
      const answer = recover(client, user, record, accepted, archived);
      if (outcome instanceof RegExp) await assert.rejects(answer, outcome);
      else assert.equal(await answer, outcome);
      assert.deepEqual(calls, expected); // no exec, kill, or terminate
    } finally {
      client.close();
    }
  });
}
