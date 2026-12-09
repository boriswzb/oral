// Probe: add a word from the reader popover and verify it turns dark everywhere.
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
  const errs = [];
  await new Promise((res) => (ws.onopen = res));
  ws.onmessage = (ev) => {
    const m = JSON.parse(ev.data);
    if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); }
    if (m.method === 'Runtime.exceptionThrown') errs.push(m.params.exceptionDetails.text);
  };
  const send = (method, params = {}) => new Promise((res) => {
    const i = ++id; pending.set(i, res); ws.send(JSON.stringify({ id: i, method, params }));
  });
  const js = async (expression) => (await send('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true })).result?.result?.value;

  await send('Page.enable');
  await send('Runtime.enable');
  await send('Page.navigate', { url: `${BASE}/#retell` });
  await sleep(2500);
  await js(`document.querySelector('.news').click()`);
  await sleep(900);
  await js(`document.querySelector('#cc').click()`);
  await sleep(1500);
  console.log('before:', await js(`JSON.stringify({ words: document.querySelectorAll('#reader .w').length, vocabSpans: document.querySelectorAll('#reader .w.vocab').length })`));

  // click a mid-sentence word, then add it
  console.log('click word:', await js(`(() => { const ws=[...document.querySelectorAll('#reader .w')]; const w=ws[40]; w.click(); return w.dataset.word; })()`));
  await sleep(2200);
  console.log('popover:', await js(`(() => { const p=document.querySelector('.wordpop'); return p ? p.innerText.replace(/\\n+/g,' | ').slice(0,80) : 'no popover'; })()`));
  console.log('add:', await js(`(() => { const b=document.querySelector('[data-add]'); if(!b) return 'no button'; b.click(); return 'clicked'; })()`));
  await sleep(1800);
  console.log('after:', await js(`JSON.stringify({ vocabSpans: document.querySelectorAll('#reader .w.vocab').length, navCount: document.querySelector('#vocabCount').textContent, color: getComputedStyle(document.querySelector('#reader .w.vocab')).color, border: getComputedStyle(document.querySelector('#reader .w.vocab')).borderBottomStyle })`));
  console.log('vocab page count:', await js(`fetch('/api/vocab').then(r=>r.json()).then(d=>d.count)`));
  console.log('exceptions:', errs.length ? errs : 'none');
  ws.close();
}
main().catch((e) => { console.error('probe failed:', e.message); process.exit(1); });
