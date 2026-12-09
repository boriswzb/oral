// Log in through the real UI, then screenshot the pitch library.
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
    if (m.method === 'Runtime.exceptionThrown') {
      console.log('EXC:', m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text);
    }
  };
  const send = (method, params = {}) => new Promise((res) => {
    const i = ++id; pending.set(i, res); ws.send(JSON.stringify({ id: i, method, params }));
  });
  const js = async (expression) => (await send('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true })).result?.result?.value;

  await send('Page.enable');
  await send('Runtime.enable');
  await send('Page.navigate', { url: BASE });
  await sleep(2500);
  console.log('login page:', await js(`document.querySelector('.gate-wrap') ? 'shown' : 'missing'`));
  console.log('card:', await js(`(() => { const c=document.querySelector('.ucard'); if(!c) return 'none'; c.click(); return c.dataset.name; })()`));
  await sleep(400);
  console.log('type pin:', await js(`(() => { const p=document.querySelector('#liPin'); p.value='oral2026'; document.querySelector('#liGo').click(); return 'ok'; })()`));
  await sleep(3500);
  console.log('after login:', await js(`document.querySelector('#meName') ? document.querySelector('#meName').textContent : 'no bar'`));

  await send('Page.navigate', { url: BASE + '/#pitch' });
  await sleep(2500);
  console.log('pitch page:', await js(`JSON.stringify({ tabs: [...document.querySelectorAll('[data-tab]')].map(b=>b.textContent.trim()), promptCards: document.querySelectorAll('[data-prompt]').length, firstTitle: (document.querySelector('[data-prompt]')||{}).closest?.('div.card')?.querySelector('b')?.textContent || '' })`));
  console.log('main text:', await js(`(document.querySelector('#main')||{}).innerText?.slice(0,160) || 'empty'`));
  console.log('boot keys:', await js(`JSON.stringify({ prompts: (state.boot?.pitch_prompts||[]).length, view: state.view, step: state.pitch?.step })`));

  const shot = await send('Page.captureScreenshot', { format: 'png' });
  writeFileSync('data/ui_pitch.png', Buffer.from(shot.result.data, 'base64'));
  console.log('screenshot saved');
  ws.close();
}
main().catch((e) => { console.error('probe failed:', e.message); process.exit(1); });
