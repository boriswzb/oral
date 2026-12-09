// Minimal CDP probe: drive the real page in headless Edge and report UI state.
// Usage: node scripts/ui_probe.mjs
const PORT = 9333;
const URL_BASE = 'http://127.0.0.1:8770';
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function target() {
  for (let i = 0; i < 40; i++) {
    try {
      const r = await fetch(`http://127.0.0.1:${PORT}/json/list`);
      const list = await r.json();
      const page = list.find((t) => t.type === 'page');
      if (page) return page;
    } catch (e) { /* not up yet */ }
    await sleep(250);
  }
  throw new Error('devtools not reachable');
}

async function main() {
  const page = await target();
  const ws = new WebSocket(page.webSocketDebuggerUrl);
  let id = 0;
  const pending = new Map();
  const logs = [];
  await new Promise((res) => (ws.onopen = res));
  ws.onmessage = (ev) => {
    const m = JSON.parse(ev.data);
    if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); }
    if (m.method === 'Runtime.consoleAPICalled' && m.params.type === 'error') {
      logs.push(m.params.args.map((a) => a.value || a.description || '').join(' '));
    }
    if (m.method === 'Runtime.exceptionThrown') {
      logs.push('EXC: ' + (m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text));
    }
  };
  const send = (method, params = {}) => new Promise((res) => {
    const i = ++id;
    pending.set(i, res);
    ws.send(JSON.stringify({ id: i, method, params }));
  });
  const evalJs = async (expression) => {
    const r = await send('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true });
    return r.result?.result?.value;
  };

  await send('Page.enable');
  await send('Runtime.enable');
  await send('Page.navigate', { url: `${URL_BASE}/#retell` });
  await sleep(2500);
  console.log('nav:', await evalJs('document.title'));
  console.log('open clip:', await evalJs(`(() => { const n = document.querySelector('.news'); if (!n) return 'no news'; n.click(); return 'ok'; })()`));
  await sleep(1000);
  console.log('open cc:', await evalJs(`(() => { document.querySelector('#cc').click(); return 'ok'; })()`));
  await sleep(1500);
  console.log('reader:', await evalJs(`JSON.stringify({ words: document.querySelectorAll('#reader .w').length, hidden: document.querySelector('#ccbox').hidden, seek: !!document.querySelector('#seek') })`));

  await evalJs(`document.querySelector('#play').click()`);
  await sleep(4000);
  console.log('playing 4s:', await evalJs(`JSON.stringify({ t: +document.querySelector('#au').currentTime.toFixed(2), paused: document.querySelector('#au').paused, label: document.querySelector('#play').textContent.trim(), done: document.querySelectorAll('#reader .w.done').length, now: document.querySelectorAll('#reader .w.now').length, scroll: document.querySelector('#reader').scrollTop, seekVal: document.querySelector('#seek').value })`));

  await evalJs(`document.querySelector('#play').click()`);
  await sleep(600);
  const a = await evalJs(`document.querySelector('#au').currentTime`);
  await sleep(1200);
  const b = await evalJs(`document.querySelector('#au').currentTime`);
  console.log('paused:', await evalJs(`document.querySelector('#au').paused`), '| frozen:', a === b, '| label:', await evalJs(`document.querySelector('#play').textContent.trim()`));

  await evalJs(`(() => { const s = document.querySelector('#seek'); s.value = 50; s.dispatchEvent(new Event('input', { bubbles: true })); return 'seeked'; })()`);
  await sleep(800);
  console.log('seek to 50%:', await evalJs(`JSON.stringify({ t: +document.querySelector('#au').currentTime.toFixed(1), done: document.querySelectorAll('#reader .w.done').length, now: document.querySelectorAll('#reader .w.now').length })`));

  console.log('console errors:', logs.length ? logs.slice(0, 5) : 'none');
  ws.close();
}
main().catch((e) => { console.error('probe failed:', e.message); process.exit(1); });
