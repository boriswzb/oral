// Verify the reference reading modal: opens full width, word lookup works, A+ resizes, Esc closes.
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
  await send('Page.navigate', { url: BASE + '/#pitch' });
  await sleep(2200);

  console.log('modal before:', await js(`document.querySelectorAll('.rmodal').length`));
  await js(`document.querySelector('[data-sample="pp_city"]').click()`);
  await sleep(1200);
  console.log('modal open:', await js(`JSON.stringify({
    cards: document.querySelectorAll('.rmodal').length,
    width: Math.round((document.querySelector('.rmodal-card')||{getBoundingClientRect:()=>({width:0})}).getBoundingClientRect().width),
    words: document.querySelectorAll('#rmodalBody .w').length,
    sections: [...document.querySelectorAll('.rmodal-sect')].map(s=>s.textContent),
    exportButtons: [...document.querySelectorAll('[data-exp2]')].map(b=>b.dataset.exp2+'?fmt='+b.dataset.fmt),
    fontSize: getComputedStyle(document.querySelector('.rmodal-body')).fontSize,
    title: (document.querySelector('.rmodal-head h3')||{}).textContent,
    meta: (document.querySelector('.rmodal-head .meta')||{}).textContent
  })`));

  await js(`document.querySelector('[data-fs="1"]').click()`);
  await sleep(300);
  console.log('after A+:', await js(`getComputedStyle(document.querySelector('.rmodal-body')).fontSize`));

  await js(`(() => { const w=[...document.querySelectorAll('#rmodalBody .w')][70]; w.click(); return w.dataset.word; })()`);
  await sleep(2500);
  console.log('popover:', await js(`(() => { const p=document.querySelector('.wordpop'); return p ? p.innerText.replace(/\\n+/g,' | ').slice(0,120) : 'none'; })()`));

  const shot = await send('Page.captureScreenshot', { format: 'png' });
  writeFileSync('data/ui_reader_modal.png', Buffer.from(shot.result.data, 'base64'));

  await send('Input.dispatchKeyEvent', { type: 'keyDown', key: 'Escape', code: 'Escape', windowsVirtualKeyCode: 27 });
  await send('Input.dispatchKeyEvent', { type: 'keyUp', key: 'Escape', code: 'Escape', windowsVirtualKeyCode: 27 });
  await sleep(600);
  console.log('modal after Esc:', await js(`document.querySelectorAll('.rmodal').length`));
  console.log('exceptions:', errs.length ? errs.slice(0, 3) : 'none');
  ws.close();
}
main().catch((e) => { console.error('probe failed:', e.message); process.exit(1); });
