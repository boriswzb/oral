// Verify that reference-answer words are clickable and open the dictionary popover.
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
  await send('Page.navigate', { url: BASE });
  await sleep(2500);
  if (await js(`!!document.querySelector('.ucard')`)) {
    await js(`document.querySelector('.ucard').click()`);
    await sleep(300);
    await js(`(() => { document.querySelector('#liPin').value='oral2026'; document.querySelector('#liGo').click(); })()`);
    await sleep(3500);
  }
  console.log('logged in as:', await js(`(document.querySelector('#meName')||{}).textContent || 'none'`));

  console.log('build reader:', await js(`(() => {
    const d = document.createElement('div'); d.className='reader'; d.id='probeReader';
    document.body.appendChild(d);
    paintWordSpans(d, 'Tariff policy is complicated, but the subsidy is simple.');
    return JSON.stringify({ spans: d.querySelectorAll('.w').length, first: d.querySelector('.w').textContent.trim() });
  })()`));

  console.log('click word:', await js(`(() => { const w=document.querySelector('#probeReader .w'); w.click(); return w.dataset.word; })()`));
  await sleep(2500);
  console.log('popover:', await js(`(() => { const p=document.querySelector('.wordpop'); return p ? p.innerText.replace(/\\n+/g,' | ').slice(0,120) : 'none'; })()`));
  console.log('add button:', await js(`(() => { const b=document.querySelector('[data-add]'); if(!b) return 'missing'; b.click(); return 'clicked'; })()`));
  await sleep(1500);
  console.log('vocab spans after add:', await js(`document.querySelectorAll('#probeReader .w.vocab').length`));
  console.log('exceptions:', errs.length ? errs.slice(0, 3) : 'none');
  ws.close();
}
main().catch((e) => { console.error('probe failed:', e.message); process.exit(1); });
