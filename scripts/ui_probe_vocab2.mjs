// Log in, open the word bank, screenshot it.
import { writeFileSync } from 'node:fs';
const PORT = 9333;
const BASE = 'http://127.0.0.1:8770';
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function target() {
  for (let i = 0; i < 40; i++) {
    try {
      const list = await (await fetch(`http://127.0.0.1:${PORT}/json/list`)).json();
      const page = list.find((t) => t.type === 'page');
      if (page) return page;
    } catch (e) { /* ignore */ }
    await sleep(250);
  }
  throw new Error('devtools not reachable');
}

async function main() {
  const page = await target();
  const ws = new WebSocket(page.webSocketDebuggerUrl);
  let id = 0;
  const pending = new Map();
  await new Promise((res) => (ws.onopen = res));
  ws.onmessage = (ev) => {
    const m = JSON.parse(ev.data);
    if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); }
  };
  const send = (method, params = {}) => new Promise((res) => {
    const i = ++id; pending.set(i, res); ws.send(JSON.stringify({ id: i, method, params }));
  });
  const js = async (expression) => (await send('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true })).result?.result?.value;

  await send('Page.enable');
  await send('Runtime.enable');
  await send('Page.navigate', { url: BASE + '/#vocab' });
  await sleep(2500);
  if (await js(`!!document.querySelector('.ucard')`)) {
    await js(`document.querySelector('.ucard').click()`);
    await sleep(300);
    await js(`(() => { document.querySelector('#liPin').value='oral2026'; document.querySelector('#liGo').click(); })()`);
    await sleep(3500);
    await send('Page.navigate', { url: BASE + '/#vocab' });
    await sleep(2200);
  }
  console.log('vocab page:', await js(`JSON.stringify({ rows: document.querySelectorAll('.vrow').length, cols: getComputedStyle(document.querySelector('#vlist')).gridTemplateColumns, count: document.querySelector('#vocabCount').textContent })`));
  const shot = await send('Page.captureScreenshot', { format: 'png' });
  writeFileSync('data/ui_vocab2.png', Buffer.from(shot.result.data, 'base64'));
  console.log('screenshot saved');
  ws.close();
}
main().catch((e) => { console.error('probe failed:', e.message); process.exit(1); });
