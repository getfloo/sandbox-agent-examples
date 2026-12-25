// One real directory event drives one browser update. No polling fallback.
import { once } from 'node:events';
import { watch } from 'node:fs';
import { mkdtemp, readFile, rename, rm, writeFile } from 'node:fs/promises';
import { createServer } from 'node:http';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const dir = await mkdtemp(join(tmpdir(), 'watch-'));
const active = join(dir, 'message.txt');
const pending = join(dir, 'next.tmp');
await writeFile(active, 'before');
const page = `<output>before</output><script>
const feed = new EventSource('/events');
feed.onopen = () => { window.subscribed = true; };
feed.onmessage = e => {
  document.querySelector('output').textContent = e.data;
  feed.close();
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
const watcher = watch(dir, async (type, name) => {
  if (!stream || name !== 'message.txt' || stream.writableEnded) return;
  const value = await readFile(active, 'utf8');
  if (value !== 'after' || stream.writableEnded) return;
  console.log('observed', type, name);
  stream.end('data: ' + value + '\n\n');
});
try {
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  console.log('http://127.0.0.1:' + server.address().port);
  process.stdin.setEncoding('utf8');
  for await (const request of process.stdin) {
    if (request.trim() !== 'edit' || !stream) throw Error('unexpected input');
    await writeFile(pending, 'after');
    await rename(pending, active);
  }
} finally {
  watcher.close();
  server.close();
  server.closeAllConnections();
  await rm(dir, { recursive: true, force: true });
}
