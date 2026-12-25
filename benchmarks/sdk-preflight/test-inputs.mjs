// Capture the published SDK's create request. No image pull or VM.
import assert from "node:assert/strict";
import { FlooClient } from "floo-sandbox";

const ref = process.argv[2];
const calls = [];
let recipe;
globalThis.fetch = async (url, { body }) => {
  const op = url.split("/").at(-1);
  if (op === "direct") return new Response("{}\n");
  const args = JSON.parse(body.subarray(0, body.indexOf(10)).toString());
  calls.push(op);
  if (op === "create") {
    recipe = args.dockerfile;
    assert.equal(recipe, "FROM " + ref + "\n");
    assert.ok(!("image_id" in args));
    assert.ok(!JSON.stringify(args).includes("fixture_rule"));
    assert.equal(body.indexOf(10), body.length - 1);
    return new Response('{"app_id":"app","sandbox_id":"node-copy"}\n');
  }
  assert.equal(op, "terminate");
  assert.equal(args.sandbox_id, "node-copy");
  return new Response('{"exit_code":0}\n');
};
const client = new FlooClient();
try {
  const app = await client.apps.fromName("fixture", { createIfMissing: true });
  const image = client.images.fromRegistry(ref);
  const copy = await client.sandboxes.create(app, image, { timeoutMs: 300_000 });
  await copy.terminate();
} finally {
  client.close();
}
assert.deepEqual(calls, ["create", "terminate"]);
process.stdout.write(recipe);
