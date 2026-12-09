/* Oral Exam Console — listening retell / pitch / client Q&A */
'use strict';

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const main = $('#main');
const state = {
  boot: null, view: 'home', vocab: new Set(), app: {},
  retell: { step: 'pick', news: null, timer: null, rec: null, result: null },
  pitch: { step: 'list', id: null, timer: null, rec: null, marks: [], sections: [], result: null },
  qa: { step: 'setup', sid: null, persona: null, deadline: 0, timer: null, rec: null, turns: 0, log: [] },
};

/* ---------------- utils ---------------- */
const fmt = (s) => {
  s = Math.max(0, Math.round(s));
  return String(Math.floor(s / 60)).padStart(2, '0') + ':' + String(s % 60).padStart(2, '0');
};
const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
let toastT = null;
function toast(msg, err) {
  const t = $('#toast');
  t.textContent = msg;
  t.className = 'toast on' + (err ? ' err' : '');
  clearTimeout(toastT);
  toastT = setTimeout(() => (t.className = 'toast'), 3200);
}
async function jget(p) {
  const r = await fetch(p);
  if (!r.ok) throw new Error((await r.text()).slice(0, 200));
  return r.json();
}
async function jpost(p, body) {
  const r = await fetch(p, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  if (!r.ok) throw new Error((await r.text()).slice(0, 300));
  return r.json();
}
async function fpost(p, fd) {
  const r = await fetch(p, { method: 'POST', body: fd });
  if (!r.ok) throw new Error((await r.text()).slice(0, 300));
  return r.json();
}
function beep(freq, ms, vol) {
  try {
    const ac = new (window.AudioContext || window.webkitAudioContext)();
    const o = ac.createOscillator(), g = ac.createGain();
    o.frequency.value = freq || 660; o.type = 'sine'; g.gain.value = vol || 0.12;
    o.connect(g); g.connect(ac.destination); o.start();
    setTimeout(() => { o.stop(); ac.close(); }, ms || 160);
  } catch (e) { /* ignore */ }
}

/* ---------------- recorder (16k mono WAV) ---------------- */
class Rec {
  constructor(canvas) { this.canvas = canvas; this.on = false; this.bufs = []; this.t0 = 0; this.raf = 0; }
  async start() {
    this.stream = await navigator.mediaDevices.getUserMedia({
      audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });
    this.ac = new (window.AudioContext || window.webkitAudioContext)();
    const src = this.ac.createMediaStreamSource(this.stream);
    this.analyser = this.ac.createAnalyser();
    this.analyser.fftSize = 1024;
    this.analyser.smoothingTimeConstant = 0.75;
    src.connect(this.analyser);
    const proc = this.ac.createScriptProcessor(4096, 1, 1);
    const mute = this.ac.createGain();
    mute.gain.value = 0;
    this.bufs = []; this.on = true; this.t0 = performance.now();
    proc.onaudioprocess = (e) => { if (this.on) this.bufs.push(new Float32Array(e.inputBuffer.getChannelData(0))); };
    src.connect(proc); proc.connect(mute); mute.connect(this.ac.destination);
    this.draw();
  }
  draw() {
    if (!this.canvas) return;
    const c = this.canvas, ctx = c.getContext('2d');
    const w = (c.width = c.clientWidth * devicePixelRatio), h = (c.height = c.clientHeight * devicePixelRatio);
    const data = new Uint8Array(this.analyser.frequencyBinCount);
    const loop = () => {
      if (!this.on) { ctx.clearRect(0, 0, w, h); return; }
      this.analyser.getByteTimeDomainData(data);
      ctx.clearRect(0, 0, w, h);
      const bars = 64, step = Math.floor(data.length / bars), bw = w / bars;
      for (let i = 0; i < bars; i++) {
        let peak = 0;
        for (let j = 0; j < step; j++) peak = Math.max(peak, Math.abs(data[i * step + j] - 128) / 128);
        const bh = Math.max(2, peak * h * 0.92);
        ctx.fillStyle = peak > 0.55 ? '#f5a524' : 'rgba(245,165,36,.55)';
        ctx.fillRect(i * bw + bw * 0.22, (h - bh) / 2, bw * 0.56, bh);
      }
      this.raf = requestAnimationFrame(loop);
    };
    loop();
  }
  stop() {
    this.on = false;
    cancelAnimationFrame(this.raf);
    const dur = (performance.now() - this.t0) / 1000;
    const rate = this.ac.sampleRate;
    const total = this.bufs.reduce((n, b) => n + b.length, 0);
    const flat = new Float32Array(total);
    let o = 0;
    for (const b of this.bufs) { flat.set(b, o); o += b.length; }
    try { this.stream.getTracks().forEach((t) => t.stop()); this.ac.close(); } catch (e) { /* ignore */ }
    return { blob: encodeWav(resample(flat, rate, 16000), 16000), seconds: dur };
  }
}
function resample(inp, from, to) {
  if (from === to) return inp;
  const ratio = from / to, n = Math.floor(inp.length / ratio), out = new Float32Array(n);
  for (let i = 0; i < n; i++) {
    const s = Math.floor(i * ratio);
    let sum = 0;
    for (let j = 0; j < ratio; j++) sum += inp[s + j] || 0;
    out[i] = sum / ratio;
  }
  return out;
}
function encodeWav(samples, sr) {
  const buf = new ArrayBuffer(44 + samples.length * 2), v = new DataView(buf);
  const str = (o, s) => { for (let i = 0; i < s.length; i++) v.setUint8(o + i, s.charCodeAt(i)); };
  str(0, 'RIFF'); v.setUint32(4, 36 + samples.length * 2, true); str(8, 'WAVE');
  str(12, 'fmt '); v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
  v.setUint32(24, sr, true); v.setUint32(28, sr * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true);
  str(36, 'data'); v.setUint32(40, samples.length * 2, true);
  let o = 44;
  for (let i = 0; i < samples.length; i++) { v.setInt16(o, Math.max(-1, Math.min(1, samples[i])) * 0x7fff, true); o += 2; }
  return new Blob([buf], { type: 'audio/wav' });
}

/* ---------------- word popover ---------------- */
let popEl = null;
function closePop() { if (popEl) { popEl.remove(); popEl = null; } }
const vocabHas = (w) => state.vocab.has(String(w || '').toLowerCase());
function paintVocabClasses() {
  $$('.reader .w').forEach((el) => {
    const w = (el.dataset.word || '').toLowerCase();
    if (w) el.classList.toggle('vocab', state.vocab.has(w));
  });
}

// The sentence that actually contains the word — dictionaries explain words in context.
function sentenceAround(text, word, limit = 240) {
  const src = String(text || '').replace(/\s+/g, ' ').trim();
  if (!src) return '';
  const low = String(word || '').toLowerCase();
  if (src.length <= limit) return src;
  const parts = src.split(/(?<=[.!?])\s+/);
  const hit = parts.find((p) => low && p.toLowerCase().includes(low));
  let out = hit || parts[0] || src;
  if (out.length > limit) {
    const cut = out.slice(0, limit);
    out = cut.slice(0, cut.lastIndexOf(' ') > 0 ? cut.lastIndexOf(' ') : cut.length) + '…';
  }
  return out;
}

// Turn plain text into clickable word spans (used by the CC reader and by reference answers).
function paintWordSpans(container, text) {
  container.innerHTML = '';
  const frag = document.createDocumentFragment();
  String(text || '').split(/\n+/).forEach((para) => {
    const tokens = para.split(/\s+/).filter(Boolean);
    if (!tokens.length) return;
    const block = document.createElement('span');
    tokens.forEach((tok) => {
      const span = document.createElement('span');
      span.className = 'w';
      span.textContent = tok + ' ';
      span.dataset.word = tok.replace(/[^A-Za-z'\-]/g, '');
      span.dataset.sent = para;
      if (span.dataset.word && vocabHas(span.dataset.word)) span.classList.add('vocab');
      block.appendChild(span);
    });
    frag.appendChild(block);
    frag.appendChild(document.createElement('br'));
  });
  container.appendChild(frag);
}
function refreshVocabCount() {
  const el = $('#vocabCount');
  if (el) el.textContent = state.vocab.size ? String(state.vocab.size) : '';
}

async function addToVocab(entry, word, sentence, btn) {
  try {
    const payload = {
      word: word, ipa: entry.ipa || '', pos: entry.pos || '', zh: entry.zh || '',
      en: entry.en || '', example: entry.example || '', context: sentence || '',
      source: entry.source || 'reader',
    };
    const r = await jpost('/api/vocab', payload);
    if (r.already) {
      const matched = String(r.word || word).toLowerCase();
      state.vocab.add(matched);
      refreshVocabCount();
      paintVocabClasses();
      if (btn) { btn.textContent = '✓ 已在生词表'; btn.disabled = true; btn.className = 'btn ghost sm'; }
      toast(matched !== String(word).toLowerCase()
        ? `「${word}」已在生词表（收录的是 ${matched}）`
        : `「${word}」已经在生词表里了`);
      return;
    }
    state.vocab.add(String(word).toLowerCase());
    refreshVocabCount();
    paintVocabClasses();
    if (btn) { btn.textContent = '✓ 已加入'; btn.disabled = true; btn.className = 'btn ghost sm'; }
    toast('已加入生词本');
  } catch (e) { toast('加入失败：' + e.message, true); }
}

async function openWordPop(anchor, word, sentence) {
  closePop();
  const rect = anchor.getBoundingClientRect();
  const pop = document.createElement('div');
  pop.className = 'wordpop';
  document.body.appendChild(pop);
  popEl = pop;
  const place = () => {
    const h = pop.offsetHeight || 220;
    const w = pop.offsetWidth || 340;
    let top = rect.bottom + 8;
    if (top + h > window.innerHeight - 12) top = Math.max(12, rect.top - h - 8);
    pop.style.top = top + 'px';
    pop.style.left = Math.max(12, Math.min(window.innerWidth - w - 12, rect.left - 30)) + 'px';
  };

  const render = (d) => {
    const inVocab = vocabHas(d.word || word);
    pop.innerHTML =
      '<span class="close">✕</span>' +
      '<h4>' + esc(d.word || word) + ' <span class="ipa">' + esc(d.ipa || '') + '</span>' +
      (d.pos ? ' <span class="pos">' + esc(d.pos) + '</span>' : '') + '</h4>' +
      '<div class="zh">' + esc(d.zh || '') + '</div>' +
      (d.en ? '<div class="en">' + esc(d.en) + '</div>' : '') +
      (d.in_context ? '<div class="ctx">在这句里：' + esc(d.in_context) + '</div>' : '') +
      (d.example ? '<div class="ex">· ' + esc(d.example) + '</div>' : '') +
      '<div class="popfoot">' +
        (inVocab ? '<button class="btn ghost sm" disabled>✓ 已在生词表</button>'
                 : '<button class="btn sm" data-add>＋ 加入生词表</button>') +
      '</div>' +
      (inVocab ? '<div class="ctx" style="color:#7fd6a4;margin-top:6px">这个词已经收藏过了，不用重复加。</div>' : '');
    place();
    pop.addEventListener('click', (ev) => {
      if (ev.target.classList.contains('close')) closePop();
      if (ev.target.matches('[data-add]')) addToVocab(d, d.word || word, sentence, ev.target);
    });
  };

  pop.innerHTML = '<span class="close">✕</span><h4>' + esc(word) + '</h4><div class="dim small">查询中…</div>';
  place();
  pop.addEventListener('click', (ev) => { if (ev.target.classList.contains('close')) closePop(); });
  try {
    const d = await jpost('/api/word', { word: word, sentence: sentence || '' });
    if (popEl === pop) render(d);
  } catch (e) {
    pop.innerHTML = '<span class="close">✕</span><h4>' + esc(word) + '</h4>' +
      '<div class="dim small">查词失败：' + esc(e.message) + '</div>' +
      '<div class="popfoot"><button class="btn sm" data-add>＋ 加入生词表</button></div>';
    place();
    pop.addEventListener('click', (ev) => {
      if (ev.target.classList.contains('close')) closePop();
      if (ev.target.matches('[data-add]')) addToVocab({}, word, sentence, ev.target);
    });
  }
}
document.addEventListener('click', (e) => {
  if (popEl && !popEl.contains(e.target) && !e.target.closest('.w')) closePop();
});
document.addEventListener('click', (e) => {
  const el = e.target.closest('.reader .w, .rmodal-body .w');
  if (!el || !el.dataset.word) return;
  openWordPop(el, el.dataset.word, sentenceAround(el.dataset.sent || '', el.dataset.word));
});

/* ---------------- vocabulary ---------------- */
async function renderVocab() {
  const d = await jget('/api/vocab');
  const words = d.words || [];
  let hideZh = localStorage.getItem('vocabHideZh') === '1';
  const incomplete = words.filter((w) => !(w.zh || '').trim()).length;
  main.innerHTML = `
  <div class="view">
    <div class="head"><div><p class="kicker">WORD BANK</p><h1>生词本</h1>
      <p class="sub">${words.length ? '共 ' + words.length + ' 个，存在本机这位学员的目录里，重启、退出登录都不会丢。' : '还空着——在原文里点一个词，选「加入生词表」。'}</p></div>
      <div class="row"><input type="text" id="vq" placeholder="搜索单词或中文…" style="width:170px">
        <button class="btn ghost sm" id="vzh">${hideZh ? '显示中文' : '隐藏中文'}</button>
        ${incomplete ? `<button class="btn sm" id="vfix">补全释义 ${incomplete}</button>` : ''}
        <button class="btn ghost sm" data-vexp="docx">导出 Word</button>
        <button class="btn ghost sm" data-vexp="pdf">导出 PDF</button>
        <button class="btn ghost sm" id="vexp">导出 CSV</button>
        <button class="btn ghost sm" data-view="retell">去读原文</button></div></div>
    <div class="card"><div id="vlist" class="vgrid"></div></div>
  </div>`;
  const draw = (q) => {
    const key = (q || '').toLowerCase();
    const rows = words.filter((w) => !key || (w.word || '').includes(key) || (!hideZh && (w.zh || '').includes(key)));
    $('#vlist').innerHTML = rows.map((w) => `
      <div class="vrow">
        <div>
          <div class="w">${esc(w.word)}<span>${esc(w.ipa || '')} ${esc(w.pos || '')}</span></div>
          ${w.zh ? (hideZh
            ? `<div class="zh masked" data-reveal data-zh="${esc(w.zh)}">点一下看中文</div>`
            : `<div class="zh">${esc(w.zh)}</div>`) : ''}
          ${w.en ? `<div class="ex">${esc(w.en)}</div>` : ''}
          ${w.context ? `<div class="ctx">原句：${esc(w.context)}</div>` : ''}
        </div>
        <div class="ops">
          <button class="btn ghost sm" data-say="${esc(w.word)}">发音</button>
          <button class="btn danger sm" data-del="${esc(w.word)}">删除</button>
        </div>
      </div>`).join('') || (words.length
        ? '<p class="dim small">没有匹配的词。</p>'
        : '<p class="dim small">还没有生词。在原文里点一个词，选「加入生词表」。</p>');
    $$('[data-reveal]').forEach((el) => el.addEventListener('click', () => {
      el.textContent = el.dataset.zh || '';
      el.classList.remove('masked');
      el.removeAttribute('data-reveal');
    }));
    $$('[data-del]').forEach((b) => b.addEventListener('click', async () => {
      await fetch('/api/vocab/' + encodeURIComponent(b.dataset.del), { method: 'DELETE' });
      state.vocab.delete(b.dataset.del);
      refreshVocabCount();
      renderVocab();
    }));
    $$('[data-say]').forEach((b) => b.addEventListener('click', () => speak(b.dataset.say, 'en-US-AndrewNeural')));
  };
  draw('');
  $('#vq').addEventListener('input', (e) => draw(e.target.value));
  $('#vzh').addEventListener('click', () => {
    hideZh = !hideZh;
    localStorage.setItem('vocabHideZh', hideZh ? '1' : '0');
    renderVocab();
  });
  const vfix = $('#vfix');
  if (vfix) vfix.addEventListener('click', async () => {
    vfix.disabled = true;
    vfix.innerHTML = '<span class="spin">补全中…</span>';
    try {
      const r = await jpost('/api/vocab/enrich', {});
      toast(r.fixed ? `补全了 ${r.fixed} 个词的释义` : '没有可以补全的词');
      renderVocab();
    } catch (e) { toast('补全失败：' + e.message, true); vfix.disabled = false; }
  });
  $$('[data-vexp]').forEach((b) => b.addEventListener('click', () => {
    if (!words.length) { toast('生词本是空的'); return; }
    const a = document.createElement('a');
    a.href = '/api/vocab/report?fmt=' + b.dataset.vexp;
    a.download = '';
    document.body.appendChild(a);
    a.click();
    a.remove();
    toast('正在生成' + (b.dataset.vexp === 'pdf' ? ' PDF' : ' Word') + '…');
  }));
  $('#vexp').addEventListener('click', () => {
    if (!words.length) { toast('生词本是空的'); return; }
    const head = ['word', 'ipa', 'pos', 'zh', 'en', 'example', 'context', 'added'];
    const lines = [head.join(',')].concat(words.map((w) => head.map((k) => {
      let v = k === 'added' ? new Date((w.added || 0) * 1000).toISOString().slice(0, 10) : (w[k] || '');
      return '"' + String(v).replace(/"/g, '""') + '"';
    }).join(',')));
    const blob = new Blob(['\ufeff' + lines.join('\r\n')], { type: 'text/csv;charset=utf-8' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = 'vocab-' + new Date().toISOString().slice(0, 10) + '.csv';
    a.click();
    toast('已导出 ' + words.length + ' 个词');
  });
}

/* ---------------- router ---------------- */
const VIEWS = { home: renderHome, retell: renderRetell, pitch: renderPitch, qa: renderQA, records: renderRecords, library: renderLibrary, vocab: renderVocab, settings: renderSettings };
function go(view) {
  stopAll();
  state.view = view;
  if (view.startsWith('attempt/')) {
    const id = view.split('/')[1];
    state.attemptId = id;
    if (location.hash !== '#attempt/' + id) history.replaceState(null, '', '#attempt/' + id);
    $$('#nav button').forEach((b) => b.classList.toggle('on', b.dataset.view === 'records'));
    main.innerHTML = '';
    renderAttempt(id);
    window.scrollTo({ top: 0 });
    return;
  }
  if (VIEWS[view] && location.hash !== '#' + view) history.replaceState(null, '', '#' + view);
  $$('#nav button').forEach((b) => b.classList.toggle('on', b.dataset.view === view));
  main.innerHTML = '';
  (VIEWS[view] || renderHome)();
  window.scrollTo({ top: 0 });
}
function stopAll() {
  clearInterval(state.retell.timer); clearInterval(state.pitch.timer); clearInterval(state.qa.timer);
  for (const k of ['retell', 'pitch', 'qa']) {
    const r = state[k].rec;
    if (r && r.on) { try { r.stop(); } catch (e) { /* ignore */ } }
    state[k].rec = null;
  }
}
$('#nav').addEventListener('click', (e) => { const b = e.target.closest('button[data-view]'); if (b) go(b.dataset.view); });
document.addEventListener('click', (e) => { const b = e.target.closest('[data-view]'); if (b && !b.closest('#nav')) go(b.dataset.view); });

/* ---------------- home ---------------- */
function renderHome() {
  const p = state.boot.progress || {};
  const byMode = p.by_mode || {};
  const last = (m) => (byMode[m] ? byMode[m].avg : null);
  const coachOK = state.boot.coach.configured;
  main.innerHTML = `
  <div class="view">
    <div class="head">
      <div>
        <p class="kicker">TODAY · 45 MINUTES</p>
        <h1>今天练三样，按考试的顺序来。</h1>
        <p class="sub">听新闻复述 → 10 分钟宣讲 → 客户问答。每段都有计时和录音，练完直接出诊断。</p>
      </div>
      <div class="row" style="gap:8px">
        <div class="stat"><span>连续天数</span><b>${p.streak || 0}</b></div>
        <div class="stat"><span>今日记录</span><b>${p.today_count || 0}</b></div>
        <div class="stat"><span>累计</span><b>${p.total || 0}</b></div>
      </div>
    </div>

    <div class="grid3" style="margin-bottom:14px">
      <button class="task" data-view="retell">
        <div class="n">PART 1 · 10′</div>
        <h3>听力复述</h3>
        <p>听 5 分钟新闻，然后复述内容并给出你的观点。系统对着"必须提到的事实"逐条检查。</p>
        <div class="meta"><span>${(state.boot.news || []).filter((n) => n.status === 'ready').length} 条素材</span>
          <span class="score">${last('retell') ? '平均 ' + last('retell') : '还没练'}</span></div>
      </button>
      <button class="task" data-view="pitch">
        <div class="n">PART 2 · 15′</div>
        <h3>10 分钟宣讲</h3>
        <p>按分段计时，到点中断。事后看每段用时、语速，以及客户最可能追问什么。</p>
        <div class="meta"><span>${(state.boot.pitches || []).length} 份材料</span>
          <span class="score">${last('pitch') ? '平均 ' + last('pitch') : '还没练'}</span></div>
      </button>
      <button class="task" data-view="qa">
        <div class="n">PART 3 · 15′</div>
        <h3>客户问答</h3>
        <p>四个评委人设，逼钱、逼风险、逼时间线。答完立刻转写并追问。</p>
        <div class="meta"><span>4 个人设</span>
          <span class="score">${last('qa') ? '平均 ' + last('qa') : '还没练'}</span></div>
      </button>
    </div>

    <div class="grid2">
      <div class="card">
        <h3>考试流程</h3>
        <div class="cov" style="gap:7px">
          ${[['听力复述', '听 5′ + 说 5′', 10], ['宣讲', '10′ 讲 + 5′ 缓冲', 15],
             ['客户问答', '评委按材料提问', 15], ['打分公示', '现场二维码匿名', 5]]
            .map(([a, b, c]) => `<div class="pt"><i style="color:var(--accent)">›</i>
              <div><b>${a}</b> <span class="dim small">${b}</span></div>
              <span style="margin-left:auto;font-family:var(--mono);font-size:12px" class="dim">${c}′</span></div>`).join('')}
        </div>
      </div>
      <div class="card">
        <h3>评分会看什么</h3>
        <div class="cov" style="gap:7px">
          <div class="pt"><i style="color:var(--accent)">1</i><div><b>内容</b> <span class="dim small">新闻要点覆盖、事实准确、观点有立场+理由+例子</span></div></div>
          <div class="pt"><i style="color:var(--accent)">2</i><div><b>结构</b> <span class="dim small">开场有钩子、分段清楚、结尾有下一步</span></div></div>
          <div class="pt"><i style="color:var(--accent)">3</i><div><b>语言</b> <span class="dim small">语法、时态、用词、句式变化</span></div></div>
          <div class="pt"><i style="color:var(--accent)">4</i><div><b>表达</b> <span class="dim small">语速、停顿、填充词、清晰度</span></div></div>
        </div>
        <p class="small dim" style="margin-top:10px">${coachOK
          ? 'DeepSeek 已连接：内容与语言由它判，语速/停顿/清晰度由本地测量。'
          : '未连接 DeepSeek：只有本地测量（语速/停顿/清晰度/要点命中），内容评语会缺。'}</p>
      </div>
    </div>
  </div>`;
}

/* ---------------- retell ---------------- */
function renderRetell() {
  const st = state.retell;
  const items = (state.boot.news || []).filter((n) => n.status === 'ready');
  if (st.step === 'pick' || !st.news) return retellPick(items);
  if (st.step === 'listen') return retellListen();
  if (st.step === 'prep') return retellPrep();
  if (st.step === 'speak') return retellSpeak();
  if (st.step === 'result') return retellResult();
}

function retellPick(items) {
  // identical "date · outlet" labels get a running number so two clips are distinguishable
  const seen = {};
  const label = {};
  items.forEach((n) => {
    const key = n.display || n.source || '';
    seen[key] = (seen[key] || 0) + 1;
    label[n.id] = key;
  });
  const total = { ...seen };
  const counter = {};
  items.forEach((n) => {
    const key = n.display || n.source || '';
    if (total[key] > 1) {
      counter[key] = (counter[key] || 0) + 1;
      label[n.id] = key + ' · ' + counter[key];
    }
  });
  main.innerHTML = `
  <div class="view">
    <div class="head"><div><p class="kicker">PART 1 · LISTENING & RETELL</p>
      <h1>听力复述</h1><p class="sub">选一条新闻，听完 5 分钟内说：先讲清发生了什么，再给你的观点。</p></div>
      <button class="btn ghost sm" data-view="library">管理素材</button></div>
    ${items.length ? `<div class="newslist">${items.map((n) => `
      <div class="news" data-id="${n.id}">
        <div class="t"><b>${esc(label[n.id] || n.display || n.source || '')}</b><span>时长 ${fmt(n.duration)}</span></div>
        <div class="d">开始 →</div><span class="badge ready">ready</span>
      </div>`).join('')}</div>`
      : `<div class="card center"><h3>还没有素材</h3>
         <p class="sub" style="margin:8px auto 14px">把一段 BBC/VOA 音频（mp3/m4a/mp4）放进素材库，系统会自动转写并生成"必须提到的事实"清单。</p>
         <button class="btn" data-view="library">去添加素材</button></div>`}
  </div>`;
  $$('.news').forEach((el) => el.addEventListener('click', () => {
    state.retell.news = items.find((n) => n.id === el.dataset.id);
    state.retell.step = 'listen';
    renderRetell();
  }));
}

function stepper(active) {
  const steps = [['1', '听原文', 'listen'], ['2', '准备', 'prep'], ['3', '复述+观点', 'speak'], ['4', '诊断', 'result']];
  const idx = steps.findIndex((s) => s[2] === active);
  return `<div class="stepper">${steps.map(([n, t, k], i) =>
    `<div class="step ${k === active ? 'on' : (i < idx ? 'done' : '')}"><b>${n}</b>${t}</div>`).join('')}</div>`;
}

function retellListen() {
  const st = state.retell, n = st.news;
  main.innerHTML = `
  <div class="view">
    <div class="head"><div><p class="kicker">STEP 1 · LISTEN</p><h1>${esc(n.display || n.source)}</h1>
      <p class="sub">时长 ${fmt(n.duration)} · 只听一遍，像考场一样。</p></div>
      <button class="btn ghost sm" id="back">换一条</button></div>
    ${stepper('listen')}
    <div class="card" style="padding:28px">
      <div class="center">
        <div class="timer" id="t">${fmt(n.duration || 300)}</div>
        <p class="dim small" style="margin:8px 0 18px">播放中不要看文字。听完点下面的按钮。</p>
        <div class="row" style="justify-content:center">
          <button class="btn xl" id="play">▶ 开始播放</button>
          <button class="btn ghost" id="finish">听完了 →</button>
        </div>
        <div class="player">
          <span class="t" id="curT">00:00</span>
          <input type="range" id="seek" min="0" max="100" step="0.1" value="0">
          <span class="t" id="durT">${fmt(n.duration || 300)}</span>
        </div>
      </div>
      <div class="row" style="justify-content:center;margin-top:20px;gap:10px">
        <button class="btn ghost sm" id="cc">CC 字幕</button>
        <button class="btn ghost sm" data-tts-exp="${n.id}" data-fmt="docx">导出原文 Word</button>
        <button class="btn ghost sm" data-tts-exp="${n.id}" data-fmt="pdf">导出原文 PDF</button>
        <span class="dim small">字幕默认隐藏；听完再看更接近考场</span>
      </div>
      <div id="ccbox" class="ccbox" hidden>
        <div class="reader" id="reader"></div>
        <p class="dim small" style="margin-top:8px">点任意单词看释义；跟着播放，读过的词会变亮。</p>
      </div>
      <audio id="au" src="/media/news/${esc(n.audio)}" preload="auto" hidden></audio>
    </div>
  </div>`;
  const au = $('#au'), t = $('#t');
  let timer = null, segs = null, words = [], widx = 0, cur = null;
  const reset = () => {
    widx = 0;
    if (cur) { cur.classList.remove('now'); cur = null; }
    $$('#reader .w.done').forEach((el) => el.classList.remove('done'));
  };
  const paint = () => {
    if (!words.length) return;
    const now = au.currentTime;
    while (widx < words.length && words[widx].t <= now) {
      words[widx].el.classList.add('done');
      widx += 1;
    }
    const next = words[widx];
    if (next && next.el !== cur) {
      if (cur) cur.classList.remove('now');
      next.el.classList.add('now');
      cur = next.el;
      const box = $('#reader');
      if (box) {
        const r = next.el.getBoundingClientRect();
        const b = box.getBoundingClientRect();
        if (r.bottom > b.bottom - 40 || r.top < b.top + 8) {
          box.scrollTop += (r.top - b.top) - box.clientHeight * 0.35;
        }
      }
    }
  };
  const rewindPaint = () => {
    if (!words.length) return;
    let i = 0;
    while (i < words.length && words[i].t <= au.currentTime) i += 1;
    widx = i;
    words.forEach((w, k) => w.el.classList.toggle('done', k < widx));
    if (cur) { cur.classList.remove('now'); cur = null; }
    if (words[widx]) { words[widx].el.classList.add('now'); cur = words[widx].el; }
  };
  const buildReader = (list) => {
    const box = $('#reader');
    words = []; widx = 0; cur = null;
    if (!list || !list.length) {
      box.textContent = '这条素材没有字幕。';
      return;
    }
    const frag = document.createDocumentFragment();
    list.forEach((s) => {
      const toks = String(s.text || '').split(/\s+/).filter(Boolean);
      if (!toks.length) return;
      const span = Math.max(0.15, (s.end - s.start) / toks.length);
      const para = document.createElement('span');
      toks.forEach((tok, i) => {
        const w = document.createElement('span');
        w.className = 'w';
        w.textContent = tok + ' ';
        w.dataset.word = tok.replace(/[^A-Za-z'\-]/g, '');
        w.dataset.sent = s.text || '';
        if (w.dataset.word && vocabHas(w.dataset.word)) w.classList.add('vocab');
        words.push({ el: w, t: s.start + i * span });
        para.appendChild(w);
      });
      frag.appendChild(para);
      frag.appendChild(document.createElement('br'));
    });
    box.innerHTML = '';
    box.appendChild(frag);
  };

  $('#cc').addEventListener('click', async (e) => {
    const box = $('#ccbox');
    if (!box.hidden) { box.hidden = true; e.target.textContent = 'CC 字幕'; return; }
    box.hidden = false;
    e.target.textContent = '隐藏字幕';
    if (segs) { paint(); return; }
    try {
      const d = await jget('/api/news/' + n.id + '/reveal');
      segs = d.segments || [];
      buildReader(segs);
      paint();
    } catch (err) { toast('字幕取不到：' + err.message, true); }
  });

  const playBtn = $('#play'), seek = $('#seek'), curT = $('#curT');
  const total = n.duration || au.duration || 300;
  const setLabel = () => {
    playBtn.textContent = au.paused ? (au.currentTime > 0.3 ? '▶ 继续' : '▶ 开始播放') : '⏸ 暂停';
  };
  const tick = () => {
    const left = Math.max(0, total - au.currentTime);
    t.textContent = fmt(left);
    t.className = 'timer' + (left < 30 ? ' danger' : left < 60 ? ' warn' : '');
    if (curT) curT.textContent = fmt(au.currentTime);
    if (seek && !seek.dataset.drag) seek.value = String(Math.min(100, (au.currentTime / total) * 100));
    paint();
  };
  const startTick = () => { clearInterval(timer); timer = setInterval(tick, 200); };
  const stopTick = () => { clearInterval(timer); timer = null; };

  playBtn.addEventListener('click', async () => {
    if (!au.paused) { au.pause(); return; }
    try {
      await au.play();
      if (au.currentTime < 0.2) { reset(); }
      startTick();
    } catch (err) {
      toast('播放失败：' + (err.message || err), true);
    }
    setLabel();
  });
  au.addEventListener('play', () => { setLabel(); startTick(); });
  au.addEventListener('pause', () => { setLabel(); stopTick(); tick(); });
  au.addEventListener('ended', () => { stopTick(); t.textContent = '00:00'; setLabel(); });

  if (seek) {
    seek.max = '100';
    seek.addEventListener('input', () => {
      seek.dataset.drag = '1';
      au.currentTime = (+seek.value / 100) * total;
      if (curT) curT.textContent = fmt(au.currentTime);
      rewindPaint();
    });
    seek.addEventListener('change', () => { delete seek.dataset.drag; });
  }
  setLabel();
  $('#finish').addEventListener('click', () => { au.pause(); clearInterval(timer); st.step = 'prep'; renderRetell(); });
  $('#back').addEventListener('click', () => { au.pause(); clearInterval(timer); st.news = null; st.step = 'pick'; renderRetell(); });
}

function retellPrep() {
  let left = 20;
  main.innerHTML = `
  <div class="view">
    <div class="head"><div><p class="kicker">STEP 2 · PREPARE</p><h1>20 秒，列结构。</h1>
      <p class="sub">在心里排好：发生了什么 → 三个要点 → 我的看法（立场+理由+例子）。</p></div></div>
    ${stepper('prep')}
    <div class="card center" style="padding:40px">
      <div class="timer" id="t">00:20</div>
      <p class="dim small" style="margin-top:12px">到点自动开始录音，也可以提前开始。</p>
      <button class="btn xl" id="go" style="margin-top:20px">开始说</button>
    </div>
  </div>`;
  const t = $('#t');
  clearInterval(state.retell.timer);
  state.retell.timer = setInterval(() => {
    left -= 1;
    t.textContent = '00:' + String(Math.max(0, left)).padStart(2, '0');
    if (left <= 0) { clearInterval(state.retell.timer); retellSpeak(); }
  }, 1000);
  $('#go').addEventListener('click', () => { clearInterval(state.retell.timer); retellSpeak(); });
}

function retellSpeak() {
  const st = state.retell;
  clearInterval(state.retell.timer);
  let left = 300;
  main.innerHTML = `
  <div class="view">
    <div class="head"><div><p class="kicker">STEP 3 · RETELL + OPINION</p><h1>说 5 分钟。</h1>
      <p class="sub">先复述事实（谁、做了什么、为什么），再切到观点：我同意/不同意，因为…，比如…</p></div></div>
    ${stepper('speak')}
    <div class="card">
      <div class="row" style="margin-bottom:12px"><div class="timer" id="t">05:00</div>
        <div class="spacer"></div><span class="dim small">按空格开始 / 停止</span></div>
      <canvas class="wave" id="cv"></canvas>
      <div class="row" style="margin-top:14px">
        <button class="recbtn" id="rec"><span class="dot"></span><span id="rl">开始录音</span></button>
        <button class="btn ghost" id="stop" disabled>说完，评分</button>
      </div>
      <p class="dim small" style="margin-top:10px" id="hint">录音开始后自动计时，到 5:00 自动停止并提交。</p>
    </div>
  </div>`;
  const t = $('#t'), rec = new Rec($('#cv'));
  st.rec = rec;
  const start = async () => {
    try { await rec.start(); } catch (e) { toast('麦克风打不开：' + e.message, true); return; }
    $('#rec').classList.add('live'); $('#rl').textContent = '录音中…';
    $('#stop').disabled = false;
    clearInterval(st.timer);
    st.timer = setInterval(() => {
      left -= 1; t.textContent = fmt(left);
      t.className = 'timer' + (left < 30 ? ' danger' : left < 60 ? ' warn' : '');
      if (left <= 0) { clearInterval(st.timer); submit(); }
    }, 1000);
  };
  const submit = async () => {
    if (!rec.on) return;
    clearInterval(st.timer);
    const out = rec.stop();
    st.rec = null;
    $('#rec').classList.remove('live'); $('#rl').textContent = '已停止';
    $('#stop').disabled = true;
    $('#hint').innerHTML = '<span class="spin">转写 + 诊断中，约 20-40 秒…</span>';
    try {
      const fd = new FormData();
      fd.append('file', out.blob, 'answer.wav');
      fd.append('news_id', st.news.id);
      const res = await fpost('/api/retell', fd);
      st.result = res; st.step = 'result'; renderRetell();
    } catch (e) { toast(e.message, true); $('#hint').textContent = '提交失败，可以重录。'; }
  };
  $('#rec').addEventListener('click', () => { if (!rec.on) start(); });
  $('#stop').addEventListener('click', submit);
  document.onkeydown = (e) => {
    if (e.code === 'Space' && state.view === 'retell' && state.retell.step === 'speak') {
      e.preventDefault();
      if (!rec.on) start(); else submit();
    }
  };
}

function retellResult() {
  const r = state.retell.result, fb = r.feedback || {}, m = r.metrics || {};
  const comps = fb.components || {};
  const score = Math.round(fb.score || r.local_score || 0);
  const cov = r.coverage || [];
  const hits = cov.filter((c) => c.hit).length;
  main.innerHTML = `
  <div class="view">
    <div class="head"><div><p class="kicker">RESULT</p><h1>诊断</h1>
      <p class="sub">${esc(r.news.display || r.news.source)}</p></div>
      <div class="row"><button class="btn ghost sm" data-exp="${r.attempt_id}" data-fmt="docx">导出 Word</button>
      <button class="btn ghost sm" data-exp="${r.attempt_id}" data-fmt="pdf">导出 PDF</button>
      <button class="btn ghost sm" id="again">再来一遍</button>
      <button class="btn ghost sm" id="other">换一条</button></div></div>
    <div class="card" style="margin-bottom:13px">
      <div class="row" style="gap:22px;align-items:flex-start">
        <div class="score-ring" style="--p:${score}"><b>${score}</b></div>
        <div style="flex:1">
          <div class="row" style="margin-bottom:6px">
            ${fb.band ? `<span class="band ${fb.band === 'B1' ? 'low' : ''}">${esc(fb.band)}</span>` : ''}
            <span class="dim small">${fb.source === 'local' ? '本地评分' : 'DeepSeek 评分'}</span>
          </div>
          <p style="font-size:14.5px">${esc(fb.verdict || '')}</p>
          <div class="row" style="margin-top:12px;gap:16px">
            <span class="dim small">要点覆盖 <b style="color:${hits / Math.max(1, cov.length) > 0.6 ? 'var(--green)' : 'var(--accent)'}">${hits}/${cov.length}</b></span>
            <span class="dim small">语速 <b>${m.wpm || 0}</b> wpm</span>
            <span class="dim small">填充词 <b>${m.fillers || 0}</b></span>
            <span class="dim small">最长停顿 <b>${m.longest_pause || 0}</b>s</span>
          </div>
        </div>
      </div>
      <div class="chips" style="margin-top:16px">
        ${[['内容覆盖', comps.coverage], ['流利度', comps.fluency], ['语言范围', comps.range],
           ['清晰度', comps.pronunciation], ['词数', m.words], ['时长', m.duration]]
          .filter((x) => x[1] != null).map(([k, v]) => `<div class="chipbox"><span>${k}</span><b>${v}</b></div>`).join('')}
      </div>
    </div>

    <div class="grid2">
      <div class="card">
        <h3>要点逐条核对</h3>
        <div class="cov">${cov.map((c) => `
          <div class="pt ${c.hit ? 'hit' : 'miss'}"><i>${c.hit ? '✓' : '✕'}</i>
          <div>${esc(c.point)}${c.evidence ? `<q>“${esc(c.evidence)}”</q>` : ''}</div></div>`).join('') || '<p class="dim small">没有要点数据</p>'}
        </div>
      </div>
      <div class="card">
        <h3>观点部分</h3>
        ${fb.opinion ? `
          <p class="small" style="margin-bottom:8px">立场：<b>${esc(fb.opinion.stance || '—')}</b></p>
          <p class="small" style="margin-bottom:8px">理由：${esc(fb.opinion.reason || '—')}</p>
          <p class="small" style="margin-bottom:8px">例子：${esc(fb.opinion.example || '—')}</p>
          <span class="band ${fb.opinion.strength === 'weak' ? 'low' : ''}">${esc(fb.opinion.strength || 'unknown')}</span>
          <p class="small dim" style="margin-top:8px">${esc(fb.opinion.note || '')}</p>` : '<p class="dim small">未评</p>'}
        ${fb.summary_quality ? `<hr><p class="small">复述完整性：<b>${fb.summary_quality.complete ? '完整' : '有缺口'}</b> — ${esc(fb.summary_quality.note || '')}</p>` : ''}
        ${(fb.factual_errors || []).length ? `<hr><h3 style="color:var(--red);font-size:14px">事实错误</h3>
          ${fb.factual_errors.map((f) => `<p class="small" style="margin-bottom:6px">你说“${esc(f.said)}” → 实际：${esc(f.actually)}</p>`).join('')}` : ''}
      </div>
    </div>

    ${(fb.language_fixes || []).length ? `<div class="card" style="margin-top:13px"><h3>语言修正</h3>
      ${fb.language_fixes.map((f) => `<div class="fix"><q>${esc(f.quote)}</q><div class="issue">${esc(f.issue)}</div>
        <div class="better">${esc(f.better)}</div></div>`).join('')}</div>` : ''}

    ${fb.upgrade && fb.upgrade.improved ? `<div class="card" style="margin-top:13px">
      <h3>升级一句</h3>
      <div style="background:var(--green-soft);border:1px solid rgba(74,222,128,.25);border-radius:11px;padding:12px 14px">
        <div style="color:var(--dim);text-decoration:line-through;font-size:13px">${esc(fb.upgrade.original)}</div>
        <div style="color:#bbf7d0;font-size:14.5px">${esc(fb.upgrade.improved)}</div></div></div>` : ''}

    <div style="display:flex;flex-direction:column;gap:13px;margin-top:13px">
      <div class="card">
        <h3>你的原话</h3>
        <div class="quote">${esc(r.transcript || '(空)')}</div>
        <audio controls src="${r.audio_url}" style="width:100%;margin-top:10px"></audio>
      </div>
      <div class="card">
        <h3>下一步</h3>
        <p style="font-size:14px;line-height:1.7">${esc(fb.next_drill || '把漏掉的要点各说一句，再整段来一遍。')}</p>
        <div class="row" style="margin-top:12px">
          <button class="btn" id="reveal">看原文与要点</button>
          <button class="btn ghost" id="model">参考复述</button>
          <button class="btn ghost sm" data-tts-exp="${state.retell.news.id}" data-fmt="docx">原文 Word</button>
          <button class="btn ghost sm" data-tts-exp="${state.retell.news.id}" data-fmt="pdf">原文 PDF</button>
        </div>
        <div id="rev" class="small dim" style="margin-top:10px"></div>
      </div>
    </div>
  </div>`;
  $('#again').addEventListener('click', () => { state.retell.step = 'listen'; state.retell.result = null; renderRetell(); });
  $('#other').addEventListener('click', () => { state.retell.step = 'pick'; state.retell.news = null; renderRetell(); });
  $('#reveal').addEventListener('click', async () => {
    const d = await jget('/api/news/' + state.retell.news.id + '/reveal');
    $('#rev').innerHTML = `<p style="margin-bottom:8px">${esc(d.summary || '')}</p>
      ${(d.key_facts || []).map((k) => `<div>· ${esc(k)}</div>`).join('')}
      <details style="margin-top:8px"><summary>完整转写</summary><div class="quote" style="margin-top:6px">${esc(d.transcript || '')}</div></details>`;
    $('#reveal').disabled = true;
  });
  $('#model').addEventListener('click', async (e) => {
    const btn = e.currentTarget;
    btn.disabled = true;
    btn.textContent = '生成中…';
    try {
      const d = await jget('/api/news/' + state.retell.news.id + '/model');
      const text = (d.text || '').trim();
      if (!text) throw new Error(d.error || '生成失败');
      const wc = text.split(/\s+/).filter(Boolean).length;
      openReaderModal({
        title: '参考复述',
        meta: `${wc} 词 · 按 120 wpm 约 ${(wc / 120).toFixed(1)} 分钟 · 不是标准答案，是对照用的`,
        text,
        footer: '点任意单词看释义，可加入生词表 · A− / A+ 调字号 · Esc 关闭',
      });
    } catch (err) {
      toast('生成失败：' + err.message, true);
    } finally {
      btn.disabled = false;
      btn.textContent = '参考复述';
    }
  });
}

/* ---------------- pitch ---------------- */
function renderPitch() {
  const st = state.pitch;
  if (st.step === 'list') return pitchList();
  if (st.step === 'run') return pitchRun();
  if (st.step === 'result') return pitchResult();
}
function pitchList() {
  const st = state.pitch;
  if (!st.tab) st.tab = 'bank';
  const prompts = state.boot.pitch_prompts || [];
  const pitches = state.boot.pitches || [];

  main.innerHTML = `
  <div class="view">
    <div class="head"><div><p class="kicker">PART 2 · 10-MINUTE PITCH</p><h1>宣讲</h1>
      <p class="sub">题目来自题库，或者你自己的材料。10:00 硬停，讲完按"必须讲到的要点"评分。</p></div>
      <div class="row">
        <button class="btn ${st.tab === 'bank' ? '' : 'ghost'} sm" data-tab="bank">题库 ${prompts.length}</button>
        <button class="btn ${st.tab === 'mine' ? '' : 'ghost'} sm" data-tab="mine">我的材料 ${pitches.length}</button>
      </div></div>
    <div id="pitBody"></div>
  </div>`;

  const drawBank = () => {
    $('#pitBody').innerHTML = `<div class="grid2">${prompts.map((p) => `
      <div class="card">
        <div class="row"><b>${esc(p.title)}</b><span class="spacer"></span><span class="dim small">10′</span></div>
        <p class="small dim" style="margin:8px 0 6px">${esc(p.brief_zh || '')}</p>
        <p class="small" style="color:var(--muted);line-height:1.55">${esc(p.brief || '')}</p>
        <div class="row" style="margin-top:12px"><button class="btn sm" data-prompt="${p.id}">开始宣讲</button>
          <span class="dim small">${(p.points || []).length} 个评分要点</span>
          ${(p.sample_en || []).length ? `<button class="btn ghost sm" data-sample="${p.id}">参考范文</button>` : ''}</div>
      </div>`).join('')}</div>`;
    $$('[data-prompt]').forEach((b) => b.addEventListener('click', async () => {
      try {
        const r = await jpost('/api/pitch/from_prompt', { prompt_id: b.dataset.prompt });
        state.boot.pitches = (await jget('/api/pitches')).pitches;
        state.pitch.id = r.pitch.id;
        state.pitch.step = 'run';
        renderPitch();
      } catch (e) { toast(e.message, true); }
    }));
    $$('[data-sample]').forEach((b) => b.addEventListener('click', () => {
      const p = prompts.find((x) => x.id === b.dataset.sample);
      if (!p) return;
      const text = (p.sample_en || []).join('\n\n');
      const wc = text.split(/\s+/).filter(Boolean).length;
      openReaderModal({
        title: p.sample_title || p.title,
        meta: `${p.title} · ${wc} 词 · 按 100 wpm 慢速约 ${(wc / 100).toFixed(1)} 分钟 · 五段对应 1′/2′/4′/2′/1′`,
        paragraphs: p.sample_en,
        sections: p.sample_sections,
        exportBase: '/api/pitch/sample/' + p.id,
        footer: '点任意单词看释义，可加入生词表 · A− / A+ 调字号 · Esc 关闭',
      });
    }));
  };

  const drawMine = () => {
    $('#pitBody').innerHTML = `
      <div class="grid2" style="margin-bottom:13px">
        <div class="card">
          <h3>上传材料</h3>
          <input type="file" id="pf" accept=".txt,.md,.docx,.pdf" hidden>
          <button class="btn xl" id="pfPick" style="width:100%">选择文件…</button>
          <p class="small dim" style="margin-top:8px">txt / md / docx / pdf。上传后自动提取「必须讲到的要点」，讲完按这些要点打分。</p>
          <div id="pfMsg" class="small" style="margin-top:6px"></div>
        </div>
        <div class="card">
          <h3>或者直接粘贴</h3>
          <textarea id="pText" rows="6" placeholder="把宣讲稿、提纲或要点贴进来…"></textarea>
          <div class="row" style="margin-top:8px">
            <input id="pTitle" type="text" placeholder="标题（可留空）" style="flex:1">
            <button class="btn" id="pGo">生成要点</button></div>
          <div id="pMsg2" class="small" style="margin-top:6px"></div>
        </div>
      </div>
      <div class="card">
        <div class="row" style="margin-bottom:8px"><h3 style="margin:0">已保存 ${pitches.length}</h3>
          <span class="spacer"></span><button class="btn ghost sm" id="newManual">手动新建</button></div>
        ${pitches.length ? `<div class="cov">${pitches.map((p) => `
          <div class="pt"><i style="color:var(--accent)">${p.source === 'builtin' ? '题' : '材'}</i>
            <div style="flex:1"><b>${esc(p.title)}</b>
              <span class="dim small">${esc(p.audience || '')} · ${fmt(p.target_total || 600)} · ${(p.key_points || []).length} 要点</span>
              <div class="row" style="margin-top:6px">
                <button class="btn sm" data-run="${p.id}">开始</button>
                <button class="btn ghost sm" data-edit="${p.id}">编辑</button>
                <button class="btn danger sm" data-del="${p.id}">删除</button></div></div></div>`).join('')}</div>`
          : '<p class="dim small">还没有材料。从题库选一个，或上传自己的稿子。</p>'}
      </div>`;

    const doUpload = async (file) => {
      const fd = new FormData();
      fd.append('file', file, file.name);
      $('#pfMsg').innerHTML = '<span class="spin">解析 + 提要点中…</span>';
      try {
        const r = await fpost('/api/pitch/upload', fd);
        state.boot.pitches = (await jget('/api/pitches')).pitches;
        toast('已提取 ' + (r.pitch.key_points || []).length + ' 个要点');
        state.pitch.id = r.pitch.id;
        state.pitch.step = 'run';
        renderPitch();
      } catch (e) { $('#pfMsg').textContent = '失败：' + e.message; }
    };
    $('#pfPick').addEventListener('click', () => $('#pf').click());
    $('#pf').addEventListener('change', (e) => { if (e.target.files[0]) doUpload(e.target.files[0]); });
    $('#pGo').addEventListener('click', async () => {
      const text = ($('#pText').value || '').trim();
      if (text.length < 80) { $('#pMsg2').textContent = '至少 80 个字符'; return; }
      $('#pMsg2').innerHTML = '<span class="spin">提要点中…</span>';
      try {
        const r = await jpost('/api/pitch/from_text', { text: text, title: ($('#pTitle').value || '').trim() });
        state.boot.pitches = (await jget('/api/pitches')).pitches;
        toast('已提取 ' + (r.pitch.key_points || []).length + ' 个要点');
        state.pitch.id = r.pitch.id;
        state.pitch.step = 'run';
        renderPitch();
      } catch (e) { $('#pMsg2').textContent = '失败：' + e.message; }
    });
    $('#newManual').addEventListener('click', () => pitchEdit(null));
    $$('[data-run]').forEach((b) => b.addEventListener('click', () => {
      state.pitch.id = b.dataset.run; state.pitch.step = 'run'; renderPitch();
    }));
    $$('[data-edit]').forEach((b) => b.addEventListener('click', () => pitchEdit(b.dataset.edit)));
    $$('[data-del]').forEach((b) => b.addEventListener('click', async () => {
      if (!confirm('删除这份材料？')) return;
      await fetch('/api/pitches/' + b.dataset.del, { method: 'DELETE' });
      state.boot.pitches = (await jget('/api/pitches')).pitches;
      renderPitch();
    }));
  };

  $$('[data-tab]').forEach((b) => b.addEventListener('click', () => {
    st.tab = b.dataset.tab;
    pitchList();
  }));
  if (st.tab === 'bank') drawBank(); else drawMine();
}

function secRow(s) {
  return `<div class="sec">
    <input data-l type="text" value="${esc(s.label || '')}" placeholder="段落名">
    <input data-t type="number" min="10" step="10" value="${s.target_sec || 60}">
    <button class="del" title="删除">✕</button></div>`;
}

function pitchEdit(id) {
  const p = (state.boot.pitches || []).find((x) => x.id === id) || {
    id: null, title: '', audience: 'client', outline: '',
    sections: [
      { label: 'Opening / hook', target_sec: 60 },
      { label: 'Why it matters', target_sec: 120 },
      { label: 'How it works', target_sec: 240 },
      { label: 'Proof', target_sec: 120 },
      { label: 'Close & next step', target_sec: 60 },
    ],
  };
  const box = $('#modalBox');
  box.innerHTML = `
    <h2 style="margin-bottom:14px">${id ? '编辑' : '新建'}宣讲材料</h2>
    <label class="f"><span>标题</span><input id="mT" type="text" value="${esc(p.title)}" placeholder="例如：Smart Grid for the New Capital"></label>
    <label class="f"><span>听众</span><input id="mA" type="text" value="${esc(p.audience)}" placeholder="例如：客户 CTO / 采购总监"></label>
    <label class="f"><span>要点（英文，一行一条；AI 据此评结构并模拟追问）</span><textarea id="mO" rows="5" placeholder="1. Customer pain: ...&#10;2. Our approach: ...">${esc(p.outline)}</textarea></label>
    <div class="row" style="margin-bottom:6px"><span class="small dim">分段与目标时长（秒）</span><span class="spacer"></span>
      <button class="btn ghost sm" id="mAdd">＋ 加一段</button></div>
    <div id="mSecs">${(p.sections || []).map((s) => secRow(s)).join('')}</div>
    <p class="small dim" id="mSum"></p>
    <div class="row" style="margin-top:16px;justify-content:flex-end">
      <button class="btn ghost" id="mC">取消</button><button class="btn" id="mSave">保存</button></div>`;
  $('#modal').hidden = false;
  const refresh = () => {
    const tot = $$('#mSecs input[data-t]').reduce((n, i) => n + (+i.value || 0), 0);
    const el = $('#mSum');
    el.textContent = '合计 ' + tot + 's ≈ ' + (tot / 60).toFixed(1) + ' 分钟（考试 10:00 硬停）';
    el.style.color = tot > 600 ? 'var(--red)' : 'var(--dim)';
  };
  const bindRow = (row) => {
    row.querySelector('.del').addEventListener('click', () => { row.remove(); refresh(); });
    row.querySelector('input[data-t]').addEventListener('input', refresh);
  };
  $$('#mSecs .sec').forEach(bindRow);
  refresh();
  $('#mAdd').addEventListener('click', () => {
    const wrap = document.createElement('div');
    wrap.innerHTML = secRow({ label: '', target_sec: 60 });
    const row = wrap.firstElementChild;
    $('#mSecs').appendChild(row);
    bindRow(row);
    refresh();
  });
  $('#mC').addEventListener('click', () => ($('#modal').hidden = true));
  $('#mSave').addEventListener('click', async () => {
    const sections = $$('#mSecs .sec').map((el) => ({
      label: el.querySelector('input[data-l]').value || 'section',
      target_sec: +el.querySelector('input[data-t]').value || 60,
    }));
    const body = { id: p.id, title: $('#mT').value || 'Untitled pitch', audience: $('#mA').value, outline: $('#mO').value, sections };
    await jpost('/api/pitches', body);
    state.boot.pitches = (await jget('/api/pitches')).pitches;
    $('#modal').hidden = true;
    toast('已保存');
    if (state.pitch.step === 'list') renderPitch();
  });
}

function pitchRun() {
  const p = (state.boot.pitches || []).find((x) => x.id === state.pitch.id);
  if (!p) { state.pitch.step = 'list'; return renderPitch(); }
  clearInterval(state.pitch.timer);
  const sections = p.sections || [];
  let idx = 0, left = sections[0] ? sections[0].target_sec : 600, elapsed = 0;
  const total = Math.min(600, p.target_total || 600);
  main.innerHTML = `
  <div class="view">
    <div class="head"><div><p class="kicker">RUNNING</p><h1>${esc(p.title)}</h1>
      <p class="sub">对 ${esc(p.audience || '客户')} 说 · 目标 ${fmt(total)} · 到点硬停</p></div>
      <button class="btn ghost sm" id="quit">退出</button></div>
    <div class="card">
      <div class="row" style="align-items:flex-end;margin-bottom:12px">
        <div><div class="dim small">当前段落</div><h2 id="lbl">${esc(sections[0] ? sections[0].label : '开始')}</h2></div>
        <div class="spacer"></div>
        <div style="text-align:right"><div class="dim small">本段剩余</div><div class="timer-sm" id="seg" style="font-size:26px;color:var(--text)">${fmt(left)}</div></div>
        <div style="text-align:right;margin-left:20px"><div class="dim small">总用时</div><div class="timer-sm" id="tot" style="font-size:26px;color:var(--accent)">00:00</div></div>
        <div style="text-align:right;margin-left:20px"><div class="dim small">总剩余 / ${fmt(total)}</div><div class="timer-sm" id="remain" style="font-size:26px;color:var(--muted)">${fmt(total)}</div></div>
      </div>
      <div class="row" id="strip" style="gap:6px;margin-bottom:12px;flex-wrap:wrap">
        ${sections.map((s, i) => `<span class="chip" data-chip="${i}" style="${i === 0 ? 'border-color:var(--accent);color:var(--accent)' : ''}">${esc(s.label)} ${Math.round(s.target_sec / 60)}′</span>`).join('')}
      </div>
      <div class="bar" id="bar"><i style="width:0%"></i></div>
      <canvas class="wave" id="cv" style="margin-top:14px"></canvas>
      <div class="row" style="margin-top:14px">
        <button class="recbtn" id="rec"><span class="dot"></span><span id="rl">开始宣讲</span></button>
        <button class="btn ghost" id="next" disabled>下一段 →</button>
        <button class="btn" id="stop" disabled>结束并评分</button>
      </div>
      <p class="dim small" style="margin-top:10px" id="hint">每讲完一段点"下一段"；本段超时会有提示音，但不会强行中断。</p>
    </div>
  </div>`;
  const rec = new Rec($('#cv'));
  state.pitch.rec = rec;
  state.pitch.marks = [];
  const start = async () => {
    try { await rec.start(); } catch (e) { toast('麦克风打不开：' + e.message, true); return; }
    $('#rec').classList.add('live'); $('#rl').textContent = '录音中…';
    $('#next').disabled = false; $('#stop').disabled = false;
    state.pitch.marks = [{ label: sections[0] ? sections[0].label : 'start', at: 0, target_sec: sections[0] ? sections[0].target_sec : 600 }];
    clearInterval(state.pitch.timer);
    state.pitch.timer = setInterval(() => {
      elapsed += 1; left -= 1;
      $('#tot').textContent = fmt(elapsed);
      $('#seg').textContent = fmt(Math.max(0, left));
      const remain = $('#remain');
      if (remain) remain.textContent = fmt(Math.max(0, total - elapsed));
      $('#bar > i').style.width = Math.min(100, (elapsed / total) * 100) + '%';
      if (left === 0) beep(720, 180);
      if (left === -1) beep(520, 240);
      if (elapsed >= total) { clearInterval(state.pitch.timer); beep(400, 500); submit(); }
    }, 1000);
  };
  const next = () => {
    idx += 1;
    if (idx >= sections.length) { toast('已经是最后一段'); return; }
    state.pitch.marks.push({ label: sections[idx].label, at: elapsed, target_sec: sections[idx].target_sec });
    $('#lbl').textContent = sections[idx].label;
    left = sections[idx].target_sec;
    $('#seg').textContent = fmt(left);
    $$('[data-chip]').forEach((chip, i) => {
      chip.style.borderColor = i === idx ? 'var(--accent)' : '';
      chip.style.color = i === idx ? 'var(--accent)' : '';
    });
  };
  const submit = async () => {
    if (!rec.on) return;
    clearInterval(state.pitch.timer);
    const out = rec.stop();
    state.pitch.rec = null;
    $('#rec').classList.remove('live'); $('#rl').textContent = '已停止';
    $('#hint').innerHTML = '<span class="spin">转写 + 评估中，约 30-60 秒…</span>';
    try {
      const fd = new FormData();
      fd.append('file', out.blob, 'pitch.wav');
      fd.append('pitch_id', p.id);
      fd.append('marks', JSON.stringify(state.pitch.marks));
      const res = await fpost('/api/pitch/run', fd);
      state.pitch.result = res; state.pitch.step = 'result'; renderPitch();
    } catch (e) { toast(e.message, true); $('#hint').textContent = '提交失败'; }
  };
  $('#rec').addEventListener('click', () => { if (!rec.on) start(); });
  $('#next').addEventListener('click', next);
  $('#stop').addEventListener('click', submit);
  $('#quit').addEventListener('click', () => {
    if (rec.on) rec.stop();
    clearInterval(state.pitch.timer); state.pitch.rec = null; state.pitch.step = 'list'; renderPitch();
  });
}

function pitchResult() {
  const r = state.pitch.result, fb = r.feedback || {}, m = r.metrics || {};
  const score = Math.round(fb.score || m.local_score || 0);
  main.innerHTML = `
  <div class="view">
    <div class="head"><div><p class="kicker">RESULT</p><h1>宣讲诊断</h1>
      <p class="sub">${esc(r.pitch.title)} · 计划 ${fmt(r.pitch.target_total || 600)} · 实际 ${fmt(m.duration || 0)}</p></div>
      <div class="row"><button class="btn ghost sm" data-exp="${r.attempt_id}" data-fmt="docx">导出 Word</button>
        <button class="btn ghost sm" data-exp="${r.attempt_id}" data-fmt="pdf">导出 PDF</button>
        <button class="btn ghost sm" id="again">再讲一遍</button><button class="btn ghost sm" id="back">返回</button></div></div>
    <div class="card" style="margin-bottom:13px">
      <div class="row" style="gap:22px">
        <div class="score-ring" style="--p:${score}"><b>${score}</b></div>
        <div style="flex:1">
          <div class="row" style="margin-bottom:6px">${fb.band ? `<span class="band ${fb.band === 'B1' ? 'low' : ''}">${esc(fb.band)}</span>` : ''}
            <span class="dim small">${fb.source === 'local' ? '本地评分' : 'DeepSeek 评分'}</span></div>
          <p style="font-size:14.5px">${esc(fb.verdict || '')}</p>
          <div class="row" style="margin-top:10px;gap:16px">
            <span class="dim small">语速 <b>${m.wpm || 0}</b> wpm</span>
            <span class="dim small">词数 <b>${m.words || 0}</b></span>
            <span class="dim small">填充词 <b>${m.fillers || 0}</b></span>
          </div>
        </div>
      </div>
    </div>
    <div class="card" style="margin-bottom:13px">
      <h3>要点覆盖 ${(fb.points || []).length ? `<span class="dim small">${(fb.points || []).filter((p) => p.hit).length}/${(fb.points || []).length}</span>` : ''}</h3>
      ${(fb.points || []).length ? `<div class="cov">${fb.points.map((p) => `
        <div class="pt ${p.hit ? 'hit' : 'miss'}"><i>${p.hit ? '✓' : '✕'}</i>
          <div>${esc(p.point)}${p.evidence ? `<q>“${esc(p.evidence)}”</q>` : ''}</div></div>`).join('')}</div>`
        : '<p class="dim small">这份材料没有要点清单（手动建的），只能看结构和表达。</p>'}
    </div>
    <div class="card" style="margin-bottom:13px">
      <h3>分段用时</h3>
      ${(r.timing || []).map((s) => {
        const tgt = s.target_sec || 1, ratio = Math.min(1.6, s.actual_sec / tgt);
        const cls = s.actual_sec > tgt * 1.15 ? 'over' : (s.actual_sec < tgt * 0.75 ? '' : 'ok');
        return `<div style="margin-bottom:11px"><div class="row small"><b>${esc(s.label)}</b><span class="spacer"></span>
          <span class="dim" style="font-family:var(--mono)">${s.actual_sec}s / ${tgt}s · ${s.wpm} wpm</span></div>
          <div class="bar ${cls}"><i style="width:${(ratio / 1.6) * 100}%"></i></div></div>`;
      }).join('')}
    </div>
    <div class="grid2">
      <div class="card"><h3>结构</h3>
        ${Object.entries(fb.structure || {}).map(([k, v]) => `<p class="small" style="margin-bottom:7px"><b>${k}</b>：${esc(v)}</p>`).join('') || '<p class="dim small">无</p>'}
        ${fb.audience_fit ? `<hr><p class="small"><b>客户视角</b>：${esc(fb.audience_fit)}</p>` : ''}
      </div>
      <div class="card"><h3>客户可能追问</h3>
        ${(fb.client_questions || []).map((q) => `<p class="small" style="margin-bottom:7px">· ${esc(q)}</p>`).join('') || '<p class="dim small">无</p>'}
        <div class="row" style="margin-top:12px"><button class="btn sm" id="toqa">去练问答</button></div>
      </div>
    </div>
    ${(fb.language_fixes || []).length ? `<div class="card" style="margin-top:13px"><h3>语言修正</h3>
      ${fb.language_fixes.map((f) => `<div class="fix"><q>${esc(f.quote)}</q><div class="issue">${esc(f.issue)}</div><div class="better">${esc(f.better)}</div></div>`).join('')}
    </div>` : ''}
    <div class="card" style="margin-top:13px"><h3>你的原话</h3>
      <div class="quote">${esc(r.transcript || '(空)')}</div>
      <audio controls src="${r.audio_url}" style="width:100%;margin-top:10px"></audio>
      <p class="small" style="margin-top:10px;color:var(--accent)">下一步：${esc(fb.next_drill || '')}</p>
    </div>
  </div>`;
  $('#again').addEventListener('click', () => { state.pitch.step = 'run'; renderPitch(); });
  $('#back').addEventListener('click', () => { state.pitch.step = 'list'; renderPitch(); });
  const q = $('#toqa');
  if (q) q.addEventListener('click', () => { state.qa.pitchId = r.pitch.id; go('qa'); });
}

/* ---------------- QA ---------------- */
function renderQA() {
  const st = state.qa;
  if (st.step === 'setup') return qaSetup();
  if (st.step === 'live') return qaLive();
  if (st.step === 'debrief') return qaDebrief();
}
function qaSetup() {
  const personas = state.boot.personas || [];
  const pitches = state.boot.pitches || [];
  main.innerHTML = `
  <div class="view">
    <div class="head"><div><p class="kicker">PART 3 · CLIENT Q&A</p><h1>客户问答</h1>
      <p class="sub">15 分钟。选一个评委人设，他会拿你的材料追问钱、风险、时间线。</p></div></div>
    <div class="grid2" style="margin-bottom:13px">
      <div class="card"><h3>评委人设</h3>
        <div class="cov">${personas.map((p, i) => `
          <div class="pt ${i === 0 ? 'hit' : ''}" data-p="${p.id}" style="cursor:pointer">
            <i style="color:var(--accent)">${i + 1}</i>
            <div><b>${esc(p.name)}</b> <span class="dim small">${esc(p.role)}</span><br><span class="dim small">${esc(p.style)}</span></div>
          </div>`).join('')}</div>
      </div>
      <div class="card"><h3>用哪份材料</h3>
        <label class="f"><span>宣讲材料（可以不选）</span>
          <select id="mat"><option value="">不指定</option>
            ${pitches.map((p) => `<option value="${p.id}">${esc(p.title)}</option>`).join('')}</select></label>
        <p class="small dim">选了材料后，评委会问"这个方案对我们意味着什么"这类落地问题。</p>
        <button class="btn xl" id="go" style="width:100%;margin-top:8px">开始 15 分钟问答</button>
      </div>
    </div>
  </div>`;
  let sel = personas[0] ? personas[0].id : null;
  $$('[data-p]').forEach((el) => el.addEventListener('click', () => {
    $$('[data-p]').forEach((x) => x.classList.remove('hit'));
    el.classList.add('hit'); sel = el.dataset.p;
  }));
  $('#go').addEventListener('click', async () => {
    const res = await jpost('/api/qa/start', { persona_id: sel, pitch_id: $('#mat').value || null });
    state.qa = { step: 'live', sid: res.session_id, persona: res.persona, deadline: Date.now() + 900000,
                 timer: null, rec: null, turns: 0, log: [{ role: 'judge', text: res.question }] };
    renderQA();
    speak(res.question, res.persona.voice);
  });
}
function speak(text, voice) {
  fetch('/api/tts', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text: text, voice: voice }) })
    .then((r) => { if (!r.ok) throw 0; return r.blob(); })
    .then((b) => { const au = $('#player'); au.src = URL.createObjectURL(b); au.play().catch(() => {}); })
    .catch(() => {});
}
function qaLive() {
  const st = state.qa;
  clearInterval(st.timer);
  const left = Math.max(0, (st.deadline - Date.now()) / 1000);
  main.innerHTML = `
  <div class="view">
    <div class="head"><div><p class="kicker">LIVE</p><h1>${esc(st.persona.name)}</h1>
      <p class="sub">${esc(st.persona.role)} · 已答 ${st.turns} 轮</p></div>
      <div class="row"><div class="timer-sm" id="t" style="font-size:22px">${fmt(left)}</div>
        <button class="btn ghost sm" id="fin">结束并复盘</button></div></div>
    <div class="card" style="margin-bottom:13px">
      <div class="chat" id="chat">${st.log.map((m) => `
        <div class="msg ${m.role === 'judge' ? 'judge' : 'me'}"><div class="who">${m.role === 'judge' ? 'Q' : 'A'}</div>
        <div class="bub">${esc(m.text)}${m.score ? `<span class="tag">${m.score}</span>` : ''}</div></div>`).join('')}
      </div>
    </div>
    <div class="card">
      <canvas class="wave" id="cv" style="height:72px"></canvas>
      <div class="row" style="margin-top:12px">
        <button class="recbtn" id="rec"><span class="dot"></span><span id="rl">点击开始说话</span></button>
        <button class="btn ghost" id="stop" disabled>提交这一答</button>
        <span class="dim small" id="hint">答 60-90 秒最合适</span>
      </div>
    </div>
  </div>`;
  const rec = new Rec($('#cv'));
  st.rec = rec;
  const chat = $('#chat'); chat.scrollTop = chat.scrollHeight;
  st.timer = setInterval(() => {
    const l = Math.max(0, (st.deadline - Date.now()) / 1000);
    const t = $('#t'); if (t) t.textContent = fmt(l);
    if (l <= 0) { clearInterval(st.timer); finish(); }
  }, 500);
  const start = async () => {
    try { await rec.start(); } catch (e) { toast('麦克风打不开：' + e.message, true); return; }
    $('#rec').classList.add('live'); $('#rl').textContent = '录音中…'; $('#stop').disabled = false;
  };
  const submit = async () => {
    if (!rec.on) return;
    const out = rec.stop();
    $('#rec').classList.remove('live'); $('#rl').textContent = '已提交';
    $('#stop').disabled = true;
    $('#hint').innerHTML = '<span class="spin">转写中…</span>';
    try {
      const fd = new FormData();
      fd.append('file', out.blob, 'a.wav'); fd.append('session_id', st.sid);
      const res = await fpost('/api/qa/turn', fd);
      st.turns = res.turn;
      st.log.push({ role: 'me', text: res.transcript || '(没听清)', score: Math.round(res.metrics.local_score) });
      st.log.push({ role: 'judge', text: res.reply.question });
      renderQA();
      speak(res.reply.question, st.persona.voice);
    } catch (e) { toast(e.message, true); $('#hint').textContent = '提交失败'; }
  };
  const finish = async () => {
    clearInterval(st.timer);
    if (rec.on) rec.stop();
    const hint = $('#hint');
    if (hint) hint.innerHTML = '<span class="spin">复盘生成中…</span>';
    try {
      const res = await jpost('/api/qa/finish', { session_id: st.sid });
      state.qa.result = res; state.qa.step = 'debrief'; renderQA();
    } catch (e) { toast(e.message, true); }
  };
  $('#rec').addEventListener('click', () => { if (!rec.on) start(); });
  $('#stop').addEventListener('click', submit);
  $('#fin').addEventListener('click', finish);
}
function qaDebrief() {
  const r = state.qa.result, fb = r.feedback || {};
  const score = fb.score ? Math.round(fb.score) : null;
  main.innerHTML = `
  <div class="view">
    <div class="head"><div><p class="kicker">DEBRIEF</p><h1>问答复盘</h1>
      <p class="sub">共 ${r.turns} 轮 · ${esc(state.qa.persona.name)}</p></div>
      <button class="btn ghost sm" id="back">返回</button></div>
    <div class="card" style="margin-bottom:13px">
      <div class="row" style="gap:20px">
        ${score != null ? `<div class="score-ring" style="--p:${score}"><b>${score}</b></div>` : ''}
        <div style="flex:1">
          ${fb.band ? `<span class="band">${esc(fb.band)}</span>` : ''}
          <p style="margin-top:8px;font-size:14.5px">${esc(fb.verdict || '')}</p>
          ${fb.client_confidence ? `<p class="small dim" style="margin-top:8px">客户信任感：${esc(fb.client_confidence)}</p>` : ''}
        </div>
      </div>
    </div>
    <div class="grid2" style="margin-bottom:13px">
      <div class="card"><h3>做得好的</h3>${(fb.strengths || []).map((s) => `<p class="small" style="margin-bottom:6px">· ${esc(s)}</p>`).join('') || '<p class="dim small">—</p>'}</div>
      <div class="card"><h3>丢分的</h3>${(fb.weaknesses || []).map((s) => `<p class="small" style="margin-bottom:6px;color:#fca5a5">· ${esc(s)}</p>`).join('') || '<p class="dim small">—</p>'}</div>
    </div>
    ${(fb.language_fixes || []).length ? `<div class="card" style="margin-bottom:13px"><h3>语言修正</h3>
      ${fb.language_fixes.map((f) => `<div class="fix"><q>${esc(f.quote)}</q><div class="issue">${esc(f.issue)}</div><div class="better">${esc(f.better)}</div></div>`).join('')}</div>` : ''}
    <div class="card"><h3>完整对话</h3>
      <div class="chat">${(r.history || []).map((m) => `
        <div class="msg ${m.role === 'judge' ? 'judge' : 'me'}"><div class="who">${m.role === 'judge' ? 'Q' : 'A'}</div>
        <div class="bub">${esc(m.text)}</div></div>`).join('')}</div>
      <p class="small" style="margin-top:12px;color:var(--accent)">明天：${esc(fb.next_drill || '')}</p>
    </div>
  </div>`;
  $('#back').addEventListener('click', () => { state.qa = { step: 'setup', log: [] }; renderQA(); });
}

/* ---------------- records ---------------- */
async function renderRecords() {
  const d = await jget('/api/progress');
  const s = d.summary, rec = d.recent || [];
  const modeName = { retell: '复述', pitch: '宣讲', qa: '问答', qa_debrief: '复盘' };
  main.innerHTML = `
  <div class="view">
    <div class="head"><div><p class="kicker">PROGRESS</p><h1>记录</h1>
      <p class="sub">只看同一项的变化，别拿复述分和宣讲分比。</p></div></div>
    <div class="row" style="gap:9px;margin-bottom:14px">
      <div class="stat"><span>连续</span><b>${s.streak}</b></div>
      <div class="stat"><span>今日</span><b>${s.today_count}</b></div>
      <div class="stat"><span>累计</span><b>${s.total}</b></div>
      ${Object.entries(s.by_mode || {}).map(([k, v]) => `<div class="stat"><span>${modeName[k] || k}</span><b>${v.avg || '—'}</b></div>`).join('')}
    </div>
    <div class="card">
      <div class="list">${rec.map((a) => `
        <div class="item" data-att="${a.id}" style="cursor:pointer" title="点开看这一次的完整诊断">
          <span class="m">${modeName[a.mode] || a.mode}</span>
          <span class="w">${new Date(a.ts * 1000).toLocaleString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })}</span>
          <span class="x">${esc(a.label || a.transcript || '')}</span>
          <span class="s">${a.score != null ? Math.round(a.score) : '—'}</span>
        </div>`).join('') || '<p class="dim small">还没有记录</p>'}
      </div>
      ${rec.length ? '<p class="small dim" style="margin-top:10px">点任意一行，可以回看那一次的完整诊断、原文和自己的录音。</p>' : ''}
    </div>
  </div>`;
  $$('[data-att]').forEach((el) => el.addEventListener('click', () => go('attempt/' + el.dataset.att)));
}

/* ---------------- one past attempt ---------------- */
async function renderAttempt(id) {
  let a;
  try {
    a = await jget('/api/attempts/' + id);
  } catch (e) {
    main.innerHTML = '<div class="view"><div class="card center"><h2>打不开这条记录</h2><p class="sub">' + esc(e.message) + '</p>' +
      '<button class="btn" data-view="records" style="margin-top:12px">回到记录</button></div></div>';
    return;
  }
  const fb = a.feedback || {}, m = a.metrics || {};
  const modeName = { retell: '听力复述', pitch: '宣讲', qa: '客户问答', qa_debrief: '问答复盘' };
  const score = a.score != null ? Math.round(a.score) : null;
  const cov = fb.coverage || [];
  const hits = cov.filter((c) => c.hit).length;
  const when = new Date(a.ts * 1000).toLocaleString('zh-CN', { year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' });
  main.innerHTML = `
  <div class="view">
    <div class="head"><div><p class="kicker">HISTORY · ${modeName[a.mode] || a.mode}</p>
      <h1>${esc(a.display || '这次练习')}</h1>
      <p class="sub">${esc(when)} · 时长 ${fmt(m.duration || a.duration || 0)}</p></div>
      <div class="row">
        <button class="btn ghost sm" data-exp="${a.id}" data-fmt="docx">导出 Word</button>
        <button class="btn ghost sm" data-exp="${a.id}" data-fmt="pdf">导出 PDF</button>
        <button class="btn ghost sm" data-view="records">← 记录</button>
      </div></div>

    <div class="card" style="margin-bottom:13px">
      <div class="row" style="gap:22px;align-items:flex-start">
        ${score != null ? `<div class="score-ring" style="--p:${score}"><b>${score}</b></div>` : ''}
        <div style="flex:1">
          <div class="row" style="margin-bottom:6px">
            ${a.band ? `<span class="band ${a.band === 'B1' ? 'low' : ''}">${esc(a.band)}</span>` : ''}
            <span class="dim small">${fb.source === 'local' ? '本地评分' : (fb.source === 'deepseek' ? 'DeepSeek 评分' : '')}</span>
          </div>
          <p style="font-size:14.5px">${esc(fb.verdict || fb.one_line || '')}</p>
          ${cov.length ? `<p class="small dim" style="margin-top:8px">要点覆盖 ${hits}/${cov.length} · 语速 ${m.wpm || 0} wpm · 填充词 ${m.fillers || 0}</p>` : ''}
        </div>
      </div>
      <div class="chips" style="margin-top:16px">
        ${[['流利度', (m.components || {}).fluency], ['语言范围', (m.components || {}).range],
           ['清晰度', (m.components || {}).pronunciation], ['词数', m.words],
           ['最长停顿', m.longest_pause]]
          .filter((x) => x[1] != null).map(([k, v]) => `<div class="chipbox"><span>${k}</span><b>${v}</b></div>`).join('')}
      </div>
    </div>

    ${cov.length ? `<div class="card" style="margin-bottom:13px"><h3>要点逐条核对</h3>
      <div class="cov">${cov.map((c) => `<div class="pt ${c.hit ? 'hit' : 'miss'}"><i>${c.hit ? '✓' : '✕'}</i>
        <div>${esc(c.point)}${c.evidence ? `<q>“${esc(c.evidence)}”</q>` : ''}</div></div>`).join('')}</div></div>` : ''}

    ${(a.mode === 'pitch' && (fb.sections || []).length) ? `<div class="card" style="margin-bottom:13px"><h3>分段用时</h3>
      ${fb.sections.map((s) => `<div style="margin-bottom:9px" class="small"><b>${esc(s.label)}</b>
        <span class="dim"> · ${s.actual_sec || 0}s / ${s.target_sec || 0}s</span></div>`).join('')}</div>` : ''}

    ${fb.opinion ? `<div class="card" style="margin-bottom:13px"><h3>观点</h3>
      <p class="small">立场：<b>${esc(fb.opinion.stance || '—')}</b></p>
      <p class="small" style="margin-top:4px">理由：${esc(fb.opinion.reason || '—')}</p>
      <p class="small" style="margin-top:4px">例子：${esc(fb.opinion.example || '—')}</p>
      <p class="small dim" style="margin-top:6px">${esc(fb.opinion.note || '')}</p></div>` : ''}

    ${(fb.language_fixes || []).length ? `<div class="card" style="margin-bottom:13px"><h3>语言修正</h3>
      ${fb.language_fixes.map((f) => `<div class="fix"><q>${esc(f.quote)}</q><div class="issue">${esc(f.issue)}</div>
        <div class="better">${esc(f.better)}</div></div>`).join('')}</div>` : ''}

    <div style="display:flex;flex-direction:column;gap:13px">
      <div class="card"><h3>你的原话</h3>
        <div class="quote">${esc(a.transcript || '(空)')}</div>
        ${a.audio_url ? `<audio controls src="${a.audio_url}" style="width:100%;margin-top:10px"></audio>` : ''}
      </div>
      <div class="card"><h3>下一步</h3>
        <p style="font-size:14px;line-height:1.7">${esc(fb.next_drill || fb.retry || '—')}</p>
        <div class="row" style="margin-top:12px">
          <button class="btn ghost" data-view="retell">去练听力复述</button>
        </div>
      </div>
    </div>
  </div>`;
}

/* ---------------- library ---------------- */
function renderLibrary() {
  const items = state.boot.news || [];
  main.innerHTML = `
  <div class="view">
    <div class="head"><div><p class="kicker">LIBRARY</p><h1>素材库</h1>
      <p class="sub">拖入一段 BBC/VOA 音频（mp3/m4a/mp4/wav）。系统会转写、切要点，生成"必须提到的事实"。</p></div></div>
    <div class="grid2" style="margin-bottom:14px">
      <div class="card">
        <h3>上传本地文件</h3>
        <input type="file" id="f" accept="audio/*,video/mp4" style="display:none">
        <button class="btn xl" id="pick" style="width:100%">选择文件…</button>
        <div class="row" style="margin-top:10px"><input type="text" id="t" placeholder="标题（可留空，用文件名）"></div>
        <div class="row" style="margin-top:8px;gap:10px">
          <label class="small dim" style="flex:1">只取其中一段（秒，0 表示整段）
            <input type="number" id="trimStart" value="0" min="0" style="margin-top:4px"></label>
          <label class="small dim" style="flex:1">时长（秒，0 表示到结尾）
            <input type="number" id="trimLen" value="0" min="0" style="margin-top:4px"></label>
        </div>
        <p class="small dim" style="margin-top:8px">长播客可以用截取，只练中间 5 分钟。首次转写 5 分钟音频约 40-60 秒。</p>
        <div id="up" class="small" style="margin-top:8px"></div>
      </div>
      <div class="card">
        <h3>从链接导入</h3>
        <div class="row"><input type="text" id="u" placeholder="直接音频地址（mp3）或 YouTube 链接"></div>
        <button class="btn ghost" id="dl" style="margin-top:10px">导入</button>
        <p class="small dim" style="margin-top:8px">直链 mp3 最稳（VOA/BBC/NPR 播客地址）。YouTube 在本机可能要求登录验证。</p>
      </div>
    </div>
    <div class="card">
      <h3>已有素材 <span class="dim small">(${items.length})</span></h3>
      <div class="newslist">${items.map((n) => `
        <div class="news">
          <div class="t"><b>${esc(n.display || n.source || '')}</b><span>时长 ${fmt(n.duration)}</span></div>
          <div class="d">${esc(n.source || '')}</div>
          <span class="badge ${n.status === 'ready' ? 'ready' : ''}">${esc(n.status || '')}</span>
          <button class="btn danger sm" data-d="${n.id}">删除</button>
        </div>`).join('') || '<p class="dim small">空</p>'}</div>
    </div>
  </div>`;
  $('#pick').addEventListener('click', () => $('#f').click());
  $('#f').addEventListener('change', async (e) => {
    const file = e.target.files[0]; if (!file) return;
    $('#up').innerHTML = '<span class="spin">上传 + 转写中，请等 40-90 秒…</span>';
    const fd = new FormData();
    fd.append('file', file, file.name);
    fd.append('title', $('#t').value);
    fd.append('start', $('#trimStart').value || '0');
    fd.append('length', $('#trimLen').value || '0');
    try {
      await fpost('/api/news', fd);
      state.boot = await jget('/api/bootstrap');
      toast('已加入素材库'); renderLibrary();
    } catch (err) { $('#up').textContent = '失败：' + err.message; }
  });
  $('#dl').addEventListener('click', async () => {
    const url = $('#u').value.trim(); if (!url) return;
    $('#up').innerHTML = '<span class="spin">下载 + 转写中…</span>';
    try {
      await jpost('/api/news/url', { url: url });
      state.boot = await jget('/api/bootstrap'); toast('已导入'); renderLibrary();
    } catch (e) { $('#up').textContent = '失败：' + e.message; }
  });
  $$('[data-d]').forEach((b) => b.addEventListener('click', async () => {
    if (!confirm('删除这条素材？')) return;
    await fetch('/api/news/' + b.dataset.d, { method: 'DELETE' });
    state.boot = await jget('/api/bootstrap'); renderLibrary();
  }));
}

/* ---------------- settings ---------------- */
async function renderSettings() {
  const s = await jget('/api/settings');
  const app = state.boot.app || {};
  main.innerHTML = `
  <div class="view">
    <div class="head"><div><p class="kicker">SETTINGS</p><h1>设置</h1>
      <p class="sub">模型配置跟着学员走，没设过的项用系统默认。任何 OpenAI 兼容接口都能接：DeepSeek / OpenAI / 通义 / 本地 Ollama / vLLM。</p></div></div>

    <div class="grid2">
      <div class="card">
        <h3>大模型 · 批改与追问</h3>
        <label class="f"><span>接口地址 Base URL</span>
          <input type="text" id="llmUrl" value="${esc(s.llm.base_url)}" placeholder="https://api.deepseek.com"></label>
        <label class="f"><span>API Key ${s.llm.has_key ? `<em class="dim" style="font-style:normal">（已配置 ${esc(s.llm.key_hint)}）</em>` : ''}</span>
          <input type="password" id="llmKey" placeholder="${s.llm.has_key ? '已配置，留空表示不修改' : 'sk-…'}"></label>
        <label class="f"><span>模型名</span>
          <input type="text" id="llmModel" value="${esc(s.llm.model)}" placeholder="deepseek-chat"></label>
        <div class="row"><button class="btn" id="llmSave">保存</button>
          <button class="btn ghost" id="llmTest">测试连接</button></div>
        <p class="small" id="llmMsg" style="margin-top:8px"></p>
        <p class="small dim" style="margin-top:6px">本学员独立保存；不填则用系统默认（${esc(s.defaults.base_url)} / ${esc(s.defaults.model)}）。</p>
      </div>

      <div class="card">
        <h3>语音识别 · Whisper</h3>
        <label class="f"><span>模型</span>
          <select id="asrModel">${s.asr_options.map((o) => `<option value="${o}" ${o === s.asr.model ? 'selected' : ''}>${o}</option>`).join('')}</select></label>
        <div class="row" style="gap:10px;align-items:flex-end">
          <label class="f" style="flex:1"><span>设备</span>
            <select id="asrDevice">
              <option value="cpu" ${s.asr.device === 'cpu' ? 'selected' : ''}>cpu</option>
              <option value="cuda" ${s.asr.device === 'cuda' ? 'selected' : ''}>cuda（需 CUDA/cuDNN）</option>
            </select></label>
          <label class="f" style="flex:1"><span>精度</span>
            <select id="asrCompute">
              ${['int8', 'float16', 'float32'].map((o) => `<option value="${o}" ${o === s.asr.compute ? 'selected' : ''}>${o}</option>`).join('')}
            </select></label>
          <label class="f" style="width:86px"><span>线程</span>
            <input type="number" id="asrThreads" value="${s.asr.threads}" min="1" max="16"></label>
        </div>
        <div class="row"><button class="btn" id="asrSave">保存</button>
          <button class="btn ghost" id="asrTest">加载测试</button></div>
        <p class="small" id="asrMsg" style="margin-top:8px"></p>
        <p class="small dim" style="margin-top:6px">换模型第一次会下载（small.en 约 480MB，large-v3 约 3GB）。每个学员的配置分别缓存。</p>
      </div>
    </div>

    <div class="grid2" style="margin-top:13px">
      <div class="card">
        <h3>学员账户</h3>
        <p class="small dim" style="margin-bottom:10px">当前：<b style="color:var(--text)">${esc((state.boot.me || {}).name || '—')}</b></p>
        <label class="f"><span>原密码（从没设过就留空）</span><input type="password" id="pwOld" placeholder="原密码"></label>
        <label class="f"><span>新密码（至少 4 位）</span><input type="password" id="pwNew" placeholder="新密码"></label>
        <div class="row"><button class="btn" id="pwGo">修改密码</button></div>
        <p class="small" id="pwMsg" style="margin-top:8px"></p>
      </div>
      <div class="card">
        <h3>本机</h3>
        <div class="cov" style="gap:6px">
          <div class="pt"><i>·</i><div class="small">语音识别：faster-whisper，本地跑</div></div>
          <div class="pt"><i>·</i><div class="small">录音：浏览器采集 → 16k 单声道 WAV</div></div>
          <div class="pt"><i>·</i><div class="small">数据：data/users/&lt;学员&gt;/ 独立存放</div></div>
          <div class="pt"><i>·</i><div class="small">端口：127.0.0.1:8770，仅本机</div></div>
        </div>
      </div>
    </div>

    <div class="card" style="margin-top:13px">
      <h3>关于本软件</h3>
      <p style="font-size:14px;line-height:1.95">
        <b>${esc(app.name || 'Oral Exam Console')}</b>
        <span class="dim" style="font-family:var(--mono);font-size:12px">v${esc(app.version || '—')}</span><br>
        由 <b>${esc(app.author || 'Boris Wang')}</b> 依据「${esc(app.basis || '英语大练兵')}」要求设计<br>
        <span class="dim small">听力复述 · 10 分钟宣讲 · 客户问答，三段对应 45 分钟考试流程。</span><br>
        <span class="dim small">语音识别与录音全部在本机处理；批改与追问调用你配置的大模型接口。</span>
      </p>
    </div>
  </div>`;

  const reload = async () => {
    state.boot = await jget('/api/bootstrap');
    const pill = $('#status');
    if (pill) {
      pill.textContent = state.boot.coach.configured ? 'ASR 本地 · DeepSeek 已连' : 'ASR 本地 · 未接 DeepSeek';
      pill.className = 'status ' + (state.boot.coach.configured ? 'ok' : 'warn');
    }
  };

  $('#llmSave').addEventListener('click', async () => {
    const msg = $('#llmMsg');
    const body = { llm: { base_url: $('#llmUrl').value.trim(), model: $('#llmModel').value.trim() } };
    const key = $('#llmKey').value.trim();
    if (key) body.llm.api_key = key;
    try {
      await jpost('/api/settings', body);
      await reload();
      msg.textContent = '已保存；点「测试连接」确认能用';
      msg.style.color = 'var(--green)';
      renderSettings();
    } catch (e) { msg.textContent = '保存失败：' + e.message; msg.style.color = 'var(--red)'; }
  });
  $('#llmTest').addEventListener('click', async () => {
    const msg = $('#llmMsg');
    msg.innerHTML = '<span class="spin">测试中…</span>';
    try {
      const r = await jpost('/api/settings/check', {});
      msg.textContent = r.ok ? '连接正常：' + (r.reply || 'ok') + '（model=' + r.model + '）' : '失败：' + r.reason;
      msg.style.color = r.ok ? 'var(--green)' : 'var(--red)';
    } catch (e) { msg.textContent = '失败：' + e.message; msg.style.color = 'var(--red)'; }
  });
  $('#asrSave').addEventListener('click', async () => {
    const msg = $('#asrMsg');
    try {
      await jpost('/api/settings', { asr: {
        model: $('#asrModel').value, device: $('#asrDevice').value,
        compute: $('#asrCompute').value, threads: parseInt($('#asrThreads').value, 10) || 6,
      } });
      msg.textContent = '已保存；下一次录音就用新配置';
      msg.style.color = 'var(--green)';
    } catch (e) { msg.textContent = '保存失败：' + e.message; msg.style.color = 'var(--red)'; }
  });
  $('#asrTest').addEventListener('click', async () => {
    const msg = $('#asrMsg');
    msg.innerHTML = '<span class="spin">加载模型中，可能要等一会儿…</span>';
    try {
      const r = await jpost('/api/settings/asr-check', {});
      msg.textContent = r.ok ? '加载成功：' + r.model.model + ' / ' + r.model.device + ' / ' + r.model.compute
        : '加载失败：' + r.error;
      msg.style.color = r.ok ? 'var(--green)' : 'var(--red)';
    } catch (e) { msg.textContent = '失败：' + e.message; msg.style.color = 'var(--red)'; }
  });
  const pwGo = $('#pwGo');
  if (pwGo) pwGo.addEventListener('click', async () => {
    const msg = $('#pwMsg');
    const nw = ($('#pwNew').value || '').trim();
    if (nw.length < 4) { msg.textContent = '新密码至少 4 位'; msg.style.color = 'var(--red)'; return; }
    try {
      await jpost('/api/password', { old: ($('#pwOld').value || '').trim(), new: nw });
      msg.textContent = '已修改，下次登录用新密码';
      msg.style.color = 'var(--green)';
      $('#pwOld').value = ''; $('#pwNew').value = '';
    } catch (e) {
      msg.textContent = e.message.replace(/^.*?detail":"?/, '').replace(/".*$/, '') || '修改失败';
      msg.style.color = 'var(--red)';
    }
  });
}

/* ---------------- boot & login ---------------- */
async function renderLogin() {
  document.querySelector('.app').classList.add('gate');
  const app = state.app || {};
  let list = [];
  try { list = (await jget('/api/users')).users || []; } catch (e) { /* ignore */ }
  main.innerHTML = `
  <div class="gate-wrap">
    <p class="kicker">SIGN IN</p>
    <h1>选择学员</h1>
    <p class="sub">每个学员的学习记录、生词本、宣讲材料和录音都是分开的。</p>
    <div class="usergrid">
      ${list.map((u) => `<button class="ucard" data-name="${esc(u.name)}" data-pin="${u.has_pin ? 1 : 0}">
        <b>${esc(u.name)}</b><span>${u.has_pin ? '需要密码' : '无密码'}</span></button>`).join('')
        || '<p class="dim small">还没有学员，先在下面建一个。</p>'}
    </div>
    <div class="gate-box" style="margin-bottom:14px">
      <h3>进入</h3>
      <div class="row" style="gap:8px">
        <input id="liName" type="text" placeholder="姓名" style="flex:1">
        <input id="liPin" type="password" placeholder="密码" style="flex:1">
        <button class="btn" id="liGo">进入</button>
      </div>
      <p class="small" id="liMsg" style="margin-top:8px;color:var(--red)"></p>
    </div>
    <div class="gate-box">
      <h3>新建学员</h3>
      <div class="row" style="gap:8px">
        <input id="nuName" type="text" placeholder="姓名" style="flex:1">
        <input id="nuPin" type="password" placeholder="密码（可留空）" style="flex:1">
        <button class="btn ghost" id="nuGo">创建</button>
      </div>
      <p class="small dim" id="nuMsg" style="margin-top:8px"></p>
    </div>
    <p class="small dim" style="margin-top:26px;text-align:center;line-height:1.9">
      ${esc(app.name || 'Oral Exam Console')} <span style="font-family:var(--mono)">v${esc(app.version || '')}</span><br>
      由 ${esc(app.author || 'Boris Wang')} 依据「${esc(app.basis || '英语大练兵')}」要求设计
    </p>
  </div>`;

  const doLogin = async (name, pin) => {
    $('#liName').value = name || $('#liName').value;
    const payload = { name: (name || $('#liName').value || '').trim(), pin: pin !== undefined ? pin : $('#liPin').value };
    if (!payload.name) { $('#liMsg').textContent = '先填姓名'; return; }
    try {
      await jpost('/api/login', payload);
      location.reload();
    } catch (e) {
      $('#liMsg').textContent = '进不去：名字或密码不对';
    }
  };
  $$('.ucard').forEach((card) => card.addEventListener('click', () => {
    $('#liName').value = card.dataset.name;
    if (card.dataset.pin === '1') { $('#liPin').focus(); }
    else { doLogin(card.dataset.name, ''); }
  }));
  $('#liGo').addEventListener('click', () => doLogin());
  $('#liPin').addEventListener('keydown', (e) => { if (e.key === 'Enter') doLogin(); });
  $('#nuGo').addEventListener('click', async () => {
    const name = ($('#nuName').value || '').trim();
    if (!name) { $('#nuMsg').textContent = '先填姓名'; return; }
    try {
      await jpost('/api/users', { name: name, pin: ($('#nuPin').value || '').trim() });
      $('#nuMsg').textContent = '已创建，正在进入…';
      await jpost('/api/login', { name: name, pin: ($('#nuPin').value || '').trim() });
      location.reload();
    } catch (e) { $('#nuMsg').textContent = '创建失败：' + e.message; }
  });
}

async function startApp() {
  state.boot = await jget('/api/bootstrap');
  state.app = state.boot.app || state.app;
  document.querySelector('.app').classList.remove('gate');
  const me = state.boot.me;
  if (me) {
    const bar = $('#meBar');
    if (bar) { bar.hidden = false; $('#meName').textContent = me.name; }
  }
  const st = $('#status');
  st.textContent = state.boot.coach.configured ? 'ASR 本地 · DeepSeek 已连' : 'ASR 本地 · 未接 DeepSeek';
  st.className = 'status ' + (state.boot.coach.configured ? 'ok' : 'warn');
  try {
    const v = await jget('/api/vocab');
    (v.words || []).forEach((w) => state.vocab.add(w.word));
    refreshVocabCount();
  } catch (e) { /* ignore */ }
  const wanted = (location.hash || '').slice(1);
  if (wanted.startsWith('attempt/')) go(wanted);
  else go(VIEWS[wanted] ? wanted : 'home');
}

(async function boot() {
  try {
    const me = await jget('/api/me');
    state.app = me.app || {};
    if (!me.user) { renderLogin(); return; }
    await startApp();
  } catch (e) {
    main.innerHTML = '<div class="card center"><h2>启动失败</h2><p class="sub">' + esc(e.message) + '</p></div>';
  }
})();

const logoutBtn = $('#logoutBtn');
if (logoutBtn) logoutBtn.addEventListener('click', async () => {
  try { await jpost('/api/logout', {}); } catch (e) { /* ignore */ }
  location.reload();
});

// Reading modal for long reference text: real width, adjustable size, word lookup inside.
let readerModalEl = null;
function closeReaderModal() {
  if (readerModalEl) {
    readerModalEl.remove();
    readerModalEl = null;
    closePop();
  }
}
function openReaderModal({ title, meta, text, paragraphs, sections, footer, exportBase }) {
  closeReaderModal();
  const wrap = document.createElement('div');
  wrap.className = 'rmodal';
  wrap.innerHTML = `<div class="rmodal-card">
    <div class="rmodal-head">
      <div class="t"><h3>${esc(title || '参考范文')}</h3><div class="meta">${esc(meta || '')}</div></div>
      <span style="flex:1"></span>
      ${exportBase ? `<button class="btn ghost sm" data-exp2="${exportBase}" data-fmt="docx">导出 Word</button>
      <button class="btn ghost sm" data-exp2="${exportBase}" data-fmt="pdf">PDF</button>` : ''}
      <button class="btn ghost sm" data-fs="-1">A−</button>
      <button class="btn ghost sm" data-fs="1">A+</button>
      <button class="btn ghost sm" data-close>✕</button>
    </div>
    <div class="rmodal-body" id="rmodalBody"></div>
    <div class="rmodal-foot">${esc(footer || '点任意单词看释义，可加入生词表 · Esc 关闭')}</div>
  </div>`;
  document.body.appendChild(wrap);
  readerModalEl = wrap;
  const body = wrap.querySelector('#rmodalBody');
  if (Array.isArray(paragraphs) && paragraphs.length) {
    paragraphs.forEach((para, i) => {
      if (sections && sections[i]) {
        const lab = document.createElement('div');
        lab.className = 'rmodal-sect';
        lab.textContent = sections[i];
        body.appendChild(lab);
      }
      const block = document.createElement('div');
      block.className = 'rmodal-para';
      paintWordSpans(block, para);
      body.appendChild(block);
    });
  } else {
    paintWordSpans(body, text);
  }
  let size = 18;
  wrap.addEventListener('click', (e) => {
    if (e.target === wrap || e.target.closest('[data-close]')) { closeReaderModal(); return; }
    const fsb = e.target.closest('[data-fs]');
    if (fsb) {
      size = Math.max(14, Math.min(26, size + (fsb.dataset.fs === '1' ? 2 : -2)));
      wrap.querySelector('.rmodal-body').style.fontSize = size + 'px';
    }
  });
  document.addEventListener('keydown', function esc(ev) {
    if (ev.key === 'Escape') { closeReaderModal(); document.removeEventListener('keydown', esc); }
  });
}

// Export a printable report (Word / PDF) from any view that carries an attempt id.
document.addEventListener('click', (e) => {
  const btn = e.target.closest('[data-exp]');
  if (!btn) return;
  const fmt = btn.dataset.fmt || 'docx';
  const url = '/api/attempts/' + btn.dataset.exp + '/report?fmt=' + fmt;
  const a = document.createElement('a');
  a.href = url;
  a.download = '';
  document.body.appendChild(a);
  a.click();
  a.remove();
  toast('正在生成 ' + (fmt === 'pdf' ? 'PDF' : 'Word') + '…');
});

// Export a reference script from the reading modal.
document.addEventListener('click', (e) => {
  const btn = e.target.closest('[data-exp2]');
  if (!btn) return;
  const fmt = btn.dataset.fmt || 'docx';
  const a = document.createElement('a');
  a.href = btn.dataset.exp2 + '?fmt=' + fmt;
  a.download = '';
  document.body.appendChild(a);
  a.click();
  a.remove();
  toast('正在生成范文 ' + (fmt === 'pdf' ? 'PDF' : 'Word') + '…');
});

// Export the subtitle script of a news clip.
document.addEventListener('click', (e) => {
  const btn = e.target.closest('[data-tts-exp]');
  if (!btn) return;
  const fmt = btn.dataset.fmt || 'docx';
  const a = document.createElement('a');
  a.href = '/api/news/' + btn.dataset.ttsExp + '/transcript?fmt=' + fmt;
  a.download = '';
  document.body.appendChild(a);
  a.click();
  a.remove();
  toast('正在生成原文 ' + (fmt === 'pdf' ? 'PDF' : 'Word') + '…');
});

// Back/forward and manual hash edits should re-route instead of doing nothing.
window.addEventListener('hashchange', () => {
  if (!state.boot) return;
  const view = (location.hash || '').slice(1);
  if (!view) { go('home'); return; }
  if (view === state.view) return;
  if (view.startsWith('attempt/') || VIEWS[view]) go(view);
});
