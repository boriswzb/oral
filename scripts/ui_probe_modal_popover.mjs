// Real mouse click inside the reading modal: does the definition card actually appear on top?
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
  let id = 0; const pending = new Map();
  await new Promise((r) => (ws.onopen = r));
  ws.onmessage = (ev) => {
    const m = JSON.parse(ev.data);
    if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); }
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
  await send('Page.navigate', { url: BASE + '/#pitch' });
  await sleep(2200);
  await js(`document.querySelector('[data-sample="pp_city"]').click()`);
  await sleep(1200);

  // locate a word and click it with a real mouse event at its centre
  const box = await js(`(() => {
    const el = [...document.querySelectorAll('#rmodalBody .w')][40];
    const r = el.getBoundingClientRect();
    return JSON.stringify({ word: el.dataset.word, x: Math.round(r.x + r.width/2), y: Math.round(r.y + r.height/2) });
  })()`);
  const { word, x, y } = JSON.parse(box);
  console.log('clicking word:', word, 'at', x, y);
  await send('Input.dispatchMouseEvent', { type: 'mouseMoved', x, y });
  await send('Input.dispatchMouseEvent', { type: 'mousePressed', x, y, button: 'left', clickCount: 1 });
  await send('Input.dispatchMouseEvent', { type: 'mouseReleased', x, y, button: 'left', clickCount: 1 });
  await sleep(2600);

  console.log('popover present:', await js(`document.querySelectorAll('.wordpop').length`));
  console.log('popover on top (elementFromPoint):', await js(`(() => {
    const p = document.querySelector('.wordpop');
    if (!p) return 'no popover';
    const r = p.getBoundingClientRect();
    const el = document.elementFromPoint(Math.round(r.x + r.width/2), Math.round(r.y + 20));
    return JSON.stringify({ insidePopover: p.contains(el), tag: el && el.tagName, cls: el && el.className, zPop: getComputedStyle(p).zIndex });
  })()`));
  const shot = await send('Page.captureScreenshot', { format: 'png' });
  writeFileSync('data/ui_modal_popover.png', Buffer.from(shot.result.data, 'base64'));
  ws.close();
}
main().catch((e) => { console.error('probe failed:', e.message); process.exit(1); });
