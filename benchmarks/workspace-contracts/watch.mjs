// Two real directory events and an explicit rescan across a watcher restart.
import { createInterface } from 'node:readline';
import { once } from 'node:events';
import { readFileSync, watch } from 'node:fs';
import { mkdtemp, readFile, rename, rm, writeFile } from 'node:fs/promises';
import { createServer } from 'node:http';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const dir = await mkdtemp(join(tmpdir(), 'watch-'));
const active = join(dir, 'message.txt');
const pending = join(dir, 'next.tmp');
await writeFile(active, 'before');
const page = `<output>before</output><script>
window.updates = [];
const feed = new EventSource('/events');
feed.onopen = () => { window.subscribed = true; };
feed.onmessage = e => {
  document.querySelector('output').textContent = e.data;
  window.updates.push(e.data);
};
</script>`;
let stream;
const server = createServer((req, res) => {
  if (req.url === '/') {
    res.writeHead(200, {'Content-Type': 'text/html; charset=utf-8'});
    return res.end(page);
  }
  if (req.url !== '/events' || stream) {
    res.writeHead(404);
    return res.end();
  }
  stream = res;
  res.writeHead(200, {'Content-Type': 'text/event-stream'});
  res.write(': ready\n\n');
  console.log('subscribed');
});
let published = 'before';
let writes = 0;
let updates = 0;
const edits = new Map();

function publish(cause) {
  // Read the tiny fixture before processing a second callback or stopping.
  const value = readFileSync(active, 'utf8');
  if (published === value) return;
  published = value;
  stream.write('data: ' + value + '\n\n');
  updates++;
  console.log(cause, value);
}
function subscribe() {
  return watch(dir, (type, name) => {
    if (name === 'message.txt') publish(type);
  });
}
let watcher = subscribe();

async function edit(id, name, value) {
  // Untrusted names never become paths. The controller owns this directory.
  if (name !== 'message.txt') return console.log('denied');
  if (edits.has(id)) {
    return console.log(edits.get(id) === value ? 'duplicate' : 'conflict');
  }
  await writeFile(pending, value);
  await rename(pending, active);
  edits.set(id, value);
  writes++;
  if (!watcher) console.log('saved while stopped');
}

try {
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  console.log('http://127.0.0.1:' + server.address().port);
  for await (const line of createInterface({input: process.stdin})) {
    if (!stream) throw Error('missing browser');
    if (line === 'stop') {
      watcher.close();
      watcher = null;
      console.log('stopped');
    } else if (line === 'restart') {
      watcher = subscribe();
      publish('rescan');
    } else if (line === 'check') {
      console.log(writes, updates, await readFile(active, 'utf8'));
    } else {
      await edit(...line.split(' '));
    }
  }
} finally {
  watcher?.close();
  server.close();
  server.closeAllConnections();
  await rm(dir, { recursive: true, force: true });
}
