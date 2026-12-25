// Only the mock exchange below supplies replies. Never execute downloaded code.
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { FlooClient, NotFoundError, ResourceExhaustedError } from "floo-sandbox";

const digest = bytes => createHash("sha256").update(bytes).digest("hex");
const path = "/work/result.json";
const original = Buffer.from('{"revision":"rev-7","passed":3}\n');
// A trusted build record stored by the controller, separately from the workspace.
const job = Object.freeze({
  sourceId: "sb-build", imageId: "im-" + "7".repeat(22), revision: "rev-7", sha256: digest(original),
});

// Explicit operator action, never called by the missing-image handler.
async function replaceImage(client, record, save) {
  const source = await client.sandboxes.fromId(record.sourceId);
  const bytes = await source.filesystem.readBytes(path);
  if (digest(bytes) !== record.sha256) throw new Error("source changed");
  const image = await source.snapshotFilesystem({ ttlMs: 3_600_000 });
  if (!image.imageId || image.imageId === record.imageId) throw new Error("no new image");
  const next = Object.freeze({ ...record, previous: record.imageId, imageId: image.imageId });
  await save(next);
  return next;
}

async function verifyCopy(client, app, record, requestedId) {
  if (!requestedId || requestedId !== record.imageId) throw new Error("wrong image");
  const image = await client.images.fromId(requestedId);
  const copy = await client.sandboxes.create(app, image, {
    cpu: 1, memoryMiB: 512, timeoutMs: 300_000,
  });
  try {
    const bytes = await copy.filesystem.readBytes(path);
    if (digest(bytes) !== record.sha256) throw new Error("wrong bytes");
    const result = JSON.parse(Buffer.from(bytes).toString("utf8"));
    if (result.revision !== record.revision || result.passed !== 3) {
      throw new Error("wrong result");
    }
    return result.passed;
  } finally {
    await copy.terminate();
  }
}

// The released SDK recognizes specific capacity replies. These are test inputs,
// never strings the application needs to parse.
const busy = "The sandbox host is running as many sandboxes as it has room for, and each is busy. "
  + "Try again in a minute, or terminate a sandbox you no longer need.";
const full = "The sandbox host is running as many sandboxes as it has room for. "
  + "Try again in a minute, or terminate a sandbox you no longer need.";
const reply = (fields, bytes = Buffer.alloc(0)) =>
  new Response(Buffer.concat([Buffer.from(JSON.stringify(fields) + "\n"), bytes]));
const fail = (raised, message) => reply({ error: { raised, message } });

async function check(name, expected, error, replace = false) {
  const calls = [];
  const ledger = [job];
  const newId = "im-" + "8".repeat(22);
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async (url, { body }) => {
    const op = url.split("/").at(-1);
    if (op === "direct") return reply({});
    calls.push(op);
    const args = JSON.parse(body.subarray(0, body.indexOf(10)).toString());
    if (op === "session") {
      assert.equal(args.sandbox_id, job.sourceId);
      return name === "source gone" ? fail("NotFoundError", "Source unavailable") : reply({});
    }
    if (op === "read" && args.sandbox_id === job.sourceId) {
      assert.equal(args.path, path);
      const data = name === "source changed" ? Buffer.from("v8") : original;
      return reply({ whole: data.length }, data);
    }
    if (op === "snapshot") {
      assert.deepEqual(args, { sandbox_id: job.sourceId, ttl: 3600 });
      return reply({ image_id: newId });
    }
    if (op === "create") {
      assert.equal(args.image_id, ledger.at(-1).imageId);
      assert.ok(!("dockerfile" in args));
      if (name === "gone" || (name === "expired during wait" && calls.length === 2)) {
        return fail("NotFoundError", "Image '" + job.imageId + "' not found");
      }
      if (name === "file capacity") return fail("ResourceExhaustedError", "There is no room on the sandbox host for this sandbox's files now. Try again in a minute, or terminate a sandbox you no longer need.");
      if (calls.length === 1 && ["busy", "full", "expired during wait"].includes(name)) {
        return fail("ResourceExhaustedError", name === "full" ? full : busy);
      }
      return reply({ sandbox_id: "copy", app_id: "demo" });
    }
    assert.equal(args.sandbox_id, "copy");
    if (op === "read") {
      assert.equal(args.path, path);
      if (name === "workspace gone") return fail("NotFoundError", "Workspace unavailable");
      const data = ["changed", "raced"].includes(name) ? Buffer.from('{"revision":"rev-7","passed":2}\n') : original;
      return reply({ whole: data.length }, data);
    }
    assert.equal(op, "terminate");
    if (name === "cleanup failed") return fail("NotFoundError", "Cleanup unconfirmed");
    return reply({ exit_code: 0 });
  };
  const client = new FlooClient();
  try {
    const app = await client.apps.fromName("fixture", { createIfMissing: true });
    const result = (async () => {
      if (replace) {
        const next = await replaceImage(client, job, async entry => {
          if (name === "save failed") throw new Error("ledger unavailable");
          assert.equal(entry.previous, job.imageId);
          assert.equal(entry.imageId, newId);
          ledger.push(entry);
        });
        return verifyCopy(client, app, next, next.imageId);
      }
      const record = name === "wrong revision" ? { ...job, revision: "rev-8" } : job;
      return verifyCopy(client, app, record, name === "substitution" ? "im-other" : job.imageId);
    })();
    if (error) await assert.rejects(result, error);
    else assert.equal(await result, 3);
    assert.deepEqual(calls, expected);
    assert.equal(ledger.length, ["replaced", "raced"].includes(name) ? 2 : 1);
    console.log(name, calls.join(" -> ") || "no request", error ? "STOP" : "ACCEPT");
  } finally {
    client.close();
    globalThis.fetch = originalFetch;
  }
}

const once = ["create", "read", "terminate"];
await check("verified", once);
await check("substitution", [], /wrong image/);
await check("gone", ["create"], NotFoundError);
await check("busy", ["create", ...once]);
await check("full", ["create", ...once]);
await check("expired during wait", ["create", "create"], NotFoundError);
await check("file capacity", ["create"], ResourceExhaustedError);
await check("workspace gone", once, /Workspace unavailable/);
await check("changed", once, /wrong bytes/);
await check("wrong revision", once, /wrong result/);
await check("cleanup failed", once, /Cleanup unconfirmed/);

const prepare = ["session", "read", "snapshot"];
await check("source gone", ["session"], /Source unavailable/, true);
await check("source changed", ["session", "read"], /source changed/, true);
await check("save failed", prepare, /ledger unavailable/, true);
await check("raced", [...prepare, ...once], /wrong bytes/, true);
await check("replaced", [...prepare, ...once], null, true);

// Separate illustration at published rates, using assumed billed intervals.
// Reusing an image avoids repeating this build only when the saved files suffice.
const credits = (seconds, cpu, gib) => seconds * (cpu * 0.045 + gib * 0.015) / 3600;
const test = credits(6, 1, 0.5) + credits(12, 0.25, 0.5);
const rebuild = credits(60, 2, 2);
assert.equal(test.toFixed(5), "0.00015");
assert.equal((test + rebuild).toFixed(5), "0.00215");
console.log("Modeled compute credits: reuse", test.toFixed(5), "rebuild", (test + rebuild).toFixed(5));
