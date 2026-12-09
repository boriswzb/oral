// Verify: clicking a word already in the word bank shows "已在生词表" and does not add twice.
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
  let id = 0; const pending = new Map(); const errs = [];
  await new Promise((r) => (ws.onopen = r));
  ws.onmessage = (ev) => {
    const m = JSON.parse(ev.data);
    if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); }
    if (m.method === 'Runtime.exceptionThrown') errs.push(m.params.exceptionDetails.text);
  };
  const send = (method, params = {}) => new Promise((r) => {
    const i = ++id; pending.set(i, r); ws.send(JSON.stringify({ id: i, method, params }));
  });
  const js = async (x) => (await send('Runtime.evaluate', { expression: x, returnByValue: true, awaitPromise: true })).result?.result?.value;

  await send('Page.enable'); await send('Runtime.enable');
  await send('Page.navigate', { url: BASE });
  await sleep(2500);
  if (await js(`!!document.querySelector('.ucard')`)) {
    await js(`document.querySelector('.ucard').click()`); await sleep(300);
    await js(`(() => { document.querySelector('#liPin').value='oral2026'; document.querySelector('#liGo').click(); })()`);
    await sleep(3500);
  }
  const countBefore = await js(`fetch('/api/vocab').then(r=>r.json()).then(d=>d.count)`);
  console.log('vocab count before:', countBefore);

  await js(`(() => {
    const d = document.createElement('div'); d.className='reader'; d.id='probeReader';
    document.body.appendChild(d);
    paintWordSpans(d, 'The relevance of these circumstances is clear.');
  })()`);
  await js(`document.querySelector('#probeReader .w').click()`);   // "The"
  await sleep(200);
  await js(`document.querySelectorAll('#probeReader .w')[1].click()`); // "relevance"
  await sleep(2500);
  console.log('popover:', await js(`(() => { const p=document.querySelector('.wordpop'); return p ? p.innerText.replace(/\\n+/g,' | ').slice(0,160) : 'none'; })()`));
  console.log('button:', await js(`(() => { const b=document.querySelector('.wordpop .popfoot button'); return b ? JSON.stringify({text:b.textContent, disabled:b.disabled}) : 'none'; })()`));
  const countAfter = await js(`fetch('/api/vocab').then(r=>r.json()).then(d=>d.count)`);
  console.log('vocab count after:', countAfter);
  const shot = await send('Page.captureScreenshot', { format: 'png' });
  writeFileSync('data/ui_dupword.png', Buffer.from(shot.result.data, 'base64'));
  console.log('exceptions:', errs.length ? errs.slice(0, 3) : 'none');
  ws.close();
}
main().catch((e) => { console.error('probe failed:', e.message); process.exit(1); });
