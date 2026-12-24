// Keep the Node SDK's request construction, replace the HTTP exchange.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { FlooClient } from "floo-sandbox";

const close = FlooClient.prototype.close;
const log = console.log;
const reply = (fields, bytes = Buffer.alloc(0)) =>
  new Response(Buffer.concat([Buffer.from(JSON.stringify(fields) + "\n"), bytes]));
const fail = (op) => new Response(op + " failed", { status: 400 });

async function check(name, error) {
  process.env.FLOO_SANDBOX_APP = name === "missing" ? "" : "fixture-" + name;
  const calls = [];
  const printed = [];
  let source;
  FlooClient.prototype.close = function () {
    calls.push("close");
    return close.call(this);
  };
  globalThis.fetch = async (url, { headers, body }) => {
    assert.equal(headers["X-Floo-Org-Id"], "org-test");
    assert.equal(headers.Authorization, "Bearer local-test");
    const op = url.split("/").at(-1);
    if (op === "direct") return reply({});
    calls.push(op);
    const line = body.indexOf(10);
    const args = JSON.parse(body.subarray(0, line).toString());
    if (op === "create") {
      assert.equal(args.app_name, "fixture-" + name);
      assert.equal(args.timeout, 600);
      assert.match(args.dockerfile, /node:22/);
      if (name === "create") return fail(op);
      return reply({ sandbox_id: "local", app_id: "demo" });
    }
    assert.equal(args.sandbox_id, "local");
    if (op === "write") {
      assert.equal(args.path, "/work/answer.js");
      source = body.subarray(line + 1);
      assert.equal(source.toString(), "console.log(6 * 7)\n");
      return name === "write" ? fail(op) : reply({});
    }
    if (op === "run") {
      assert.equal(args.timeout, 30);
      assert.deepEqual(args.args, ["node", "/work/answer.js"]);
      const out = name === "wrong" ? Buffer.from("41\n") :
        execFileSync(process.execPath, ["-"], { input: source, timeout: 5000 });
      return reply({
        process_id: "one", chunks: [[1, out.length]], ended: true,
        returncode: name === "nonzero" ? 7 : 0, timed_out: name === "timeout",
      }, out);
    }
    assert.equal(op, "terminate");
    return name === "cleanup" ? fail(op) : reply({ exit_code: 0 });
  };
  console.log = value => printed.push(value);
  const run = () => import("./first.mjs?case=" + name);
  if (error) await assert.rejects(run, error);
  else await run();
  if (name === "missing") {
    assert.deepEqual(calls, []);
    assert.deepEqual(printed, []);
    log("Node missing OK");
    return;
  }
  const expected = ["create"];
  if (name !== "create") {
    expected.push("write");
    if (name !== "write") expected.push("run");
    expected.push("terminate");
  }
  expected.push("close");
  assert.deepEqual(calls, expected);
  assert.deepEqual(printed, name === "pass" ? ["42"] : []);
  log("Node", name, "OK");
}

for (const [name, error] of Object.entries({
  missing: /Set FLOO_SANDBOX_APP/, pass: null, create: /create failed/, write: /write failed/,
  wrong: /exit 0, got 41/, nonzero: /exit 7, got 42/,
  timeout: /exit -1/, cleanup: /terminate failed/,
})) await check(name, error);
