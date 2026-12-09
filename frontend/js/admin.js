// Admin console — static page driven by the backend JSON API.
const root = document.getElementById('app');
const CFG0 = window.__CFG || {};
let csrf = '', orders = null, view = '', stats = null, conf = null, lastPending = null, lastClaims = null, oq = '', tabF = 'all';
const hs = { q: '', result: '', printer: '', color: '', from: '', to: '', page: 1 };
let metricD = 'printed', metricM = 'revenue';
const ls = { get: (k, d) => { try { return localStorage.getItem(k) ?? d; } catch { return d; } }, set: (k, v) => { try { localStorage.setItem(k, v); } catch {} } };
let sound = ls.get('sound', '1') === '1';
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const inr = n => '₹' + Number(n || 0).toLocaleString('en-IN', { minimumFractionDigits: 0, maximumFractionDigits: 2 });
const num = n => Number(n || 0).toLocaleString('en-IN');
const ago = s => s < 60 ? s + 's ago' : s < 3600 ? Math.floor(s / 60) + 'm ago' : Math.floor(s / 3600) + 'h ago';
const stamp = t => new Date(t * 1000).toLocaleString('en-IN', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' });
const $ = id => document.getElementById(id);
const STATUS = { PAYMENT_PENDING: ['Awaiting payment', 'warn'], QUEUED: ['In print queue', 'info'], PRINTING: ['Printing…', 'info'], PRINT_ERROR: ['Print failed', 'bad'], APPROVED: ['Approved', 'ok'], PRINTED: ['Printed', 'ok'], REJECTED: ['Rejected', 'mute'] };
const badge = s => { const [t, k] = STATUS[s] || [s, 'mute']; return `<span class="badge ${k}">${esc(t)}</span>`; };
const ICON = {
  home: '<path d="M3 11l9-8 9 8M5 10v10h14V10"/>', list: '<path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/>',
  chart: '<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>', printer: '<path d="M6 9V3h12v6M6 18H4v-7h16v7h-2M7 14h10v7H7z"/>',
  gear: '<circle cx="12" cy="12" r="3"/><path d="M19 12a7 7 0 0 0-.1-1.2l2-1.5-2-3.4-2.3 1a7 7 0 0 0-2-1.2L14.2 3h-4l-.4 2.7a7 7 0 0 0-2 1.2l-2.3-1-2 3.4 2 1.5a7 7 0 0 0 0 2.4l-2 1.5 2 3.4 2.3-1a7 7 0 0 0 2 1.2l.4 2.7h4l.4-2.7a7 7 0 0 0 2-1.2l2.3 1 2-3.4-2-1.5c.1-.4.1-.8.1-1.2z"/>'
};
const ico = n => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${ICON[n]}</svg>`;

async function api(path, o = {}) {
  const init = { method: o.method || 'GET', headers: { 'X-CSRF-Token': csrf } };
  if (o.body) { init.headers['Content-Type'] = 'application/json'; init.body = JSON.stringify(o.body); }
  const r = await fetch(path, init);
  const j = await r.json().catch(() => ({}));
  if (r.status === 401 && path !== '/api/admin/login') { loggedOut(); throw Error('Please sign in again.'); }
  if (!r.ok) throw Error(j.error || 'Request failed');
  return j;
}
function toast(msg, kind = 'ok') {
  let box = $('toasts'); if (!box) { box = document.createElement('div'); box.id = 'toasts'; document.body.append(box); }
  const t = document.createElement('div'); t.className = 'toast ' + kind; t.textContent = msg; box.append(t); setTimeout(() => t.remove(), 4200);
}
function dialog(html, onMount) {
  const m = document.createElement('div'); m.className = 'overlay'; m.innerHTML = `<div class="dialog" role="dialog" aria-modal="true">${html}</div>`;
  m.addEventListener('mousedown', e => { if (e.target === m) m.remove(); });
  document.body.append(m); onMount && onMount(m); return m;
}
function confirmBox(title, text, okLabel, danger) {
  return new Promise(res => {
    const m = dialog(`<h3>${esc(title)}</h3><p class="muted">${esc(text)}</p><div class="dlg-actions"><button class="ghost" data-r="0">Cancel</button><button class="${danger ? 'dangerfill' : ''}" data-r="1">${esc(okLabel)}</button></div>`);
    m.onclick = e => { const r = e.target.dataset?.r; if (r !== undefined) { m.remove(); res(r === '1'); } else if (e.target === m) res(false); };
    m.querySelector('[data-r="1"]').focus();
  });
}
function beep() {
  if (!sound) return;
  try { const c = new (window.AudioContext || window.webkitAudioContext)(), o = c.createOscillator(), g = c.createGain(); o.connect(g); g.connect(c.destination); o.frequency.value = 880;
    g.gain.setValueAtTime(.15, c.currentTime); g.gain.exponentialRampToValueAtTime(.001, c.currentTime + .5); o.start(); o.stop(c.currentTime + .5); } catch {}
}

/* ---------- charts (plain SVG, no library) ---------- */
const METRICS = { printed: ['Prints', n => num(n)], pages: ['Pages', n => num(n)], revenue: ['Revenue', n => inr(n)] };
function niceMax(v) { if (v <= 0) return 4; const p = Math.pow(10, Math.floor(Math.log10(v))), f = v / p; return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 4 ? 4 : f <= 5 ? 5 : 10) * p; }
function barChart(items, metric, every) {
  const W = 720, H = 220, L = 46, B = 28, T = 10, R = 8, fmt = METRICS[metric][1];
  const max = niceMax(Math.max(0, ...items.map(i => i[metric]))), bw = (W - L - R) / items.length, ph = H - B - T;
  let g = '';
  for (let k = 0; k <= 4; k++) { const y = T + ph - ph * k / 4; g += `<line class="grid" x1="${L}" x2="${W - R}" y1="${y}" y2="${y}"/><text x="${L - 6}" y="${y + 4}" text-anchor="end">${esc(metric === 'revenue' ? '₹' + num(max * k / 4) : num(max * k / 4))}</text>`; }
  items.forEach((it, i) => {
    const h = max ? ph * it[metric] / max : 0, x = L + i * bw + bw * .15, w = bw * .7;
    g += `<rect class="bar${it.today ? ' today' : ''}" x="${x}" y="${T + ph - h}" width="${w}" height="${Math.max(h, it[metric] > 0 ? 2 : 0)}" rx="3"><title>${esc(it.tip)}: ${esc(fmt(it[metric]))}</title></rect>`;
    if (i % every === 0 || i === items.length - 1) g += `<text x="${x + w / 2}" y="${H - 8}" text-anchor="middle">${esc(it.label)}</text>`;
  });
  return `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(METRICS[metric][0])} chart">${g}</svg>`;
}
const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const dailyItems = s => s.daily.map((d, i) => { const [y, m, dd] = d.d.split('-'); return { ...d, label: dd + ' ' + MON[+m - 1], tip: dd + ' ' + MON[+m - 1] + ' ' + y, today: i === s.daily.length - 1 }; });
const monthlyItems = s => s.monthly.map((d, i) => { const [y, m] = d.m.split('-'); return { ...d, label: MON[+m - 1], tip: MON[+m - 1] + ' ' + y, today: i === s.monthly.length - 1 }; });
const chips = (name, cur) => `<div class="chips">${Object.entries(METRICS).map(([k, v]) => `<button class="chip ${cur === k ? 'on' : ''}" data-metric="${name}:${k}">${v[0]}</button>`).join('')}</div>`;
function hbars(rows, key) {
  const max = Math.max(1, ...rows.map(r => r[key]));
  return rows.length ? rows.map(r => `<div class="hbar"><span>${esc(r.printer)}</span><div class="track"><div class="fill" style="width:${100 * r[key] / max}%"></div></div><b>${key === 'revenue' ? inr(r[key]) : num(r[key])}</b></div>`).join('') : '<div class="empty">No prints yet.</div>';
}
function splitBar(a, b, la, lb) {
  const t = a + b, pa = t ? Math.round(100 * a / t) : 0;
  return `<div class="split"><i style="width:${pa}%;background:var(--wine)"></i><i style="width:${t ? 100 - pa : 0}%;background:var(--lilac)"></i></div><div class="legend"><span><i style="background:var(--wine)"></i>${la} ${num(a)}</span><span><i style="background:var(--lilac)"></i>${lb} ${num(b)}</span></div>`;
}

/* ---------- login ---------- */
function loggedOut(msg) { orders = null; stats = null; clearInterval(poller); loginView(msg); }
function loginView(msg) {
  document.title = 'Sign in · ' + CFG0.shop;
  root.innerHTML = `<div class="login"><div class="card"><div class="brand">${esc(CFG0.shop)}</div><h3>Admin sign in</h3><p class="muted">Shop owner access only.</p><p class="err" id="msg">${esc(msg || '')}</p>
  <form id="lf"><label class="f">Admin PIN<input type="password" id="pin" autocomplete="current-password" required autofocus></label><button style="width:100%;min-height:46px">Sign in</button></form></div></div>`;
  $('lf').onsubmit = async e => { e.preventDefault(); try { await api('/api/admin/login', { method: 'POST', body: { pin: $('pin').value } }); start(); } catch (err) { loginView(err.message); } };
}

/* ---------- shell ---------- */
const NAV = [['overview', 'Overview', 'home'], ['orders', 'Orders', 'list'], ['history', 'History & reports', 'chart'], ['printers', 'Printers', 'printer'], ['settings', 'Settings', 'gear']];
function shell() {
  root.innerHTML = `<div class="shell"><nav class="side"><div class="brand" id="sbrand"></div><div class="sub">Control Center</div>
    ${NAV.map(([k, n, i]) => `<button class="nav" data-nav="${k}">${ico(i)}<span>${k === 'history' ? 'History' : n}</span><span class="n" id="nb-${k}" hidden></span></button>`).join('')}
    <div class="grow"></div><div class="agentbox" id="agentbox"></div><button class="ghost" id="lo">Log out</button></nav>
    <main class="main"><div class="mtop"><span id="mbrand"></span><button id="lo2">Log out</button></div><div id="alerts"></div><div id="view"></div></main></div>`;
  root.querySelectorAll('[data-nav]').forEach(b => b.onclick = () => { location.hash = '#/' + b.dataset.nav; });
  const out = async () => { try { await api('/api/admin/logout', { method: 'POST' }); } catch {} loggedOut(); };
  $('lo').onclick = out; $('lo2').onclick = out;
}
function chrome() {
  if (!orders || !$('sbrand')) return;
  $('sbrand').textContent = orders.shop; $('mbrand').textContent = orders.shop;
  $('agentbox').innerHTML = `<span class="dot ${orders.agent_online ? 'on' : 'off'}"></span>Print agent ${orders.agent_online ? 'online' : 'offline'}`;
  const set = (k, n) => { const e = $('nb-' + k); e.hidden = !n; e.textContent = n; };
  set('orders', orders.pending + orders.errors);
  root.querySelectorAll('[data-nav]').forEach(b => b.classList.toggle('on', b.dataset.nav === view));
  const w = [];
  if (!orders.agent_online && orders.queued + orders.printing > 0) w.push(`<div class="alert bad">⚠ ${orders.queued + orders.printing} paid order(s) are waiting but the print agent is offline. Start the agent on the shop PC.</div>`);
  if (conf?.storage && !conf.storage.durable) w.push('<div class="alert warn">⚠ History and settings are stored on a temporary disk and will be <b>erased when the server restarts</b>. Add a free <b>DATABASE_URL</b> (see Settings → Storage) to keep them forever.</div>');
  $('alerts').innerHTML = w.join('');
  document.title = (orders.pending ? `(${orders.pending}) ` : '') + orders.shop + ' · Admin';
}

/* ---------- views ---------- */
function routeTo() {
  const v = (location.hash.replace('#/', '') || 'overview'); view = NAV.some(n => n[0] === v) ? v : 'overview';
  chrome(); ({ overview: vOverview, orders: vOrders, history: vHistory, printers: vPrinters, settings: vSettings })[view]();
}
const kpiRow = () => { const d = orders, t = d.today; return `<div class="grid g5" style="margin-bottom:18px">
  <div class="kpi ${d.pending ? 'accent' : ''}"><div class="kl">Awaiting payment</div><div class="kn">${d.pending}</div><div class="ks">${d.claims ? d.claims + ' say they have paid' : 'verify in your UPI app'}</div></div>
  <div class="kpi"><div class="kl">In print queue</div><div class="kn">${d.queued + d.printing}</div><div class="ks">${d.printing ? d.printing + ' printing now' : 'waiting for agent'}</div></div>
  <div class="kpi ${d.errors ? 'warnk' : ''}"><div class="kl">Failed prints</div><div class="kn">${d.errors}</div><div class="ks">${d.errors ? 'needs a retry' : 'all clear'}</div></div>
  <div class="kpi"><div class="kl">Printed today</div><div class="kn">${t.printed}</div><div class="ks">${num(t.pages)} pages</div></div>
  <div class="kpi dark"><div class="kl">Earned today</div><div class="kn">${inr(t.revenue)}</div><div class="ks">${t.rejected} rejected</div></div></div>`; };

function orderRow(j) {
  const acts = [];
  if (j.status === 'PAYMENT_PENDING') acts.push(`<button class="sm" data-a="approve" data-id="${esc(j.id)}">Approve &amp; print</button>`);
  if (['APPROVED', 'PRINT_ERROR'].includes(j.status)) acts.push(`<button class="sm" data-a="print" data-id="${esc(j.id)}">${j.status === 'PRINT_ERROR' ? 'Retry print' : 'Send to printer'}</button>`);
  acts.push(`<button class="sm ghost" data-a="reject" data-id="${esc(j.id)}">${j.status === 'PAYMENT_PENDING' ? 'Reject' : 'Delete'}</button>`);
  const claim = j.paid_claim && j.status === 'PAYMENT_PENDING', cashy = j.cash && j.status === 'PAYMENT_PENDING';
  return `<tr class="${j.status === 'PAYMENT_PENDING' ? 'hot' : ''}${claim || cashy ? ' claimed' : ''}"><td><b class="mono">#${esc(j.id)}</b><br><span class="muted">${esc(j.file_type)} · ${ago(j.age)}</span></td>
   <td>${j.pages} × ${j.copies}</td><td><b>${inr(j.amount)}</b></td><td>${badge(j.status)}${claim ? '<br><span class="badge ok" style="margin-top:6px">Customer says paid — verify</span>' : ''}${j.cash && j.status === 'PAYMENT_PENDING' ? `<br><span class="badge warn" style="margin-top:6px">💵 Paying cash — collect ${inr(j.amount)}</span>` : ''}${j.last_error ? `<div class="errtxt">${esc(j.last_error)}</div>` : ''}</td>
   <td class="muted">${esc(j.settings)}</td><td><div class="actions">${acts.join('')}</div></td></tr>`;
}
const ordersTable = rows => `<div class="tablewrap"><table><thead><tr><th>Order</th><th>Pages × copies</th><th>Amount</th><th>Status</th><th>Settings</th><th></th></tr></thead><tbody>${rows || '<tr><td colspan="6" class="empty">Nothing here right now. New orders appear automatically.</td></tr>'}</tbody></table></div>`;
const byClaim = (a, b) => (!!b.paid_claim - !!a.paid_claim) || (b.id < a.id ? -1 : 1);

async function vOverview() {
  const need = orders.jobs.filter(j => ['PAYMENT_PENDING', 'PRINT_ERROR'].includes(j.status)).sort(byClaim);
  $('view').innerHTML = `<div class="page-h"><div><h1>Overview</h1><div class="muted">Verify every UPI credit before approving. Approved orders print automatically.</div></div>
    <button class="ghost" id="snd">${sound ? '🔔 Alerts on' : '🔕 Alerts off'}</button></div>${kpiRow()}
    <div class="card"><div class="hd"><div><h3>Needs your attention</h3><div class="muted">${need.length ? need.length + ' order(s)' : 'Everything is handled'}</div></div></div>${ordersTable(need.map(orderRow).join(''))}</div>
    <div class="card"><div class="hd"><div><h3>Last 30 days</h3><div class="muted">${stats ? 'Today is highlighted' : 'Loading…'}</div></div>${chips('d', metricD)}</div><div id="ov-chart">${stats ? barChart(dailyItems(stats), metricD, 5) : '<div class="empty">Loading…</div>'}</div></div>`;
  $('snd').onclick = () => { sound = !sound; ls.set('sound', sound ? '1' : '0'); if (sound) beep(); routeTo(); };
  bindActions(); bindMetric(() => { $('ov-chart').innerHTML = barChart(dailyItems(stats), metricD, 5); });
  if (!stats) { try { stats = await api('/api/admin/stats'); if (view === 'overview') routeTo(); } catch {} }
}
function vOrders() {
  const d = orders, tabs = [['all', 'All', d.total], ['pending', 'Awaiting payment', d.pending], ['queue', 'Print queue', d.queued + d.printing], ['errors', 'Failed', d.errors]];
  const ok = j => (!oq || j.id.toLowerCase().includes(oq.toLowerCase())) && (tabF === 'all' || (tabF === 'pending' && j.status === 'PAYMENT_PENDING') || (tabF === 'queue' && ['QUEUED', 'PRINTING'].includes(j.status)) || (tabF === 'errors' && j.status === 'PRINT_ERROR'));
  $('view').innerHTML = `<div class="page-h"><div><h1>Orders</h1><div class="muted">Live — refreshes every 5 seconds · documents are kept in memory only and removed after printing.</div></div></div>${kpiRow()}
    <div class="card"><div class="hd"><div class="chips">${tabs.map(([k, n, c]) => `<button class="chip ${tabF === k ? 'on' : ''}" data-tab="${k}">${n}${c ? ' · ' + c : ''}</button>`).join('')}</div>
    <input id="osearch" type="search" placeholder="Search order ID" value="${esc(oq)}" style="max-width:240px;min-height:38px;padding:7px 12px"></div>${ordersTable(d.jobs.filter(ok).sort(byClaim).map(orderRow).join(''))}</div>`;
  root.querySelectorAll('[data-tab]').forEach(b => b.onclick = () => { tabF = b.dataset.tab; vOrders(); });
  const s = $('osearch'); s.oninput = () => { oq = s.value; const p = s.selectionStart; vOrders(); const n = $('osearch'); n.focus(); n.setSelectionRange(p, p); };
  bindActions();
}
function bindActions() { root.querySelectorAll('button[data-a]').forEach(b => b.onclick = () => act(b.dataset.a, b.dataset.id)); }
function bindMetric(redraw) {
  root.querySelectorAll('[data-metric]').forEach(b => b.onclick = () => {
    const [w, m] = b.dataset.metric.split(':'); if (w === 'd') metricD = m; else metricM = m;
    b.parentElement.querySelectorAll('.chip').forEach(c => c.classList.toggle('on', c === b)); redraw();
  });
}
const periodCard = (label, p, dark) => `<div class="kpi ${dark ? 'dark' : ''}"><div class="kl">${label}</div><div class="kn">${inr(p.revenue)}</div><div class="ks">${num(p.printed)} prints · ${num(p.pages)} pages</div></div>`;
async function vHistory() {
  $('view').innerHTML = `<div class="page-h"><div><h1>History &amp; reports</h1><div class="muted">Daily and monthly prints, pages and earnings.</div></div></div><div id="hstats"><div class="empty">Loading reports…</div></div>
  <div class="card"><div class="hd"><div><h3>Print log</h3><div class="muted">Every finished order. Filter, then export what you see.</div></div><a id="csvlink" href="#"><button class="ghost">⬇ Export CSV</button></a></div>
    <div class="filters"><input id="hq" type="search" placeholder="Order ID" value="${esc(hs.q)}">
    <select id="hr"><option value="">All results</option><option value="PRINTED">Printed</option><option value="REJECTED">Rejected</option></select>
    <select id="hp"><option value="">All printers</option></select><select id="hc"><option value="">Colour & B&W</option><option value="color">Colour</option><option value="bw">Black & white</option></select>
    <div class="two" style="gap:6px"><input id="hf" type="date" title="From" value="${esc(hs.from)}"><input id="ht" type="date" title="To" value="${esc(hs.to)}"></div></div>
    <div id="hsum" class="sumbar"></div><div id="hbody"></div></div>`;
  $('hr').value = hs.result; $('hc').value = hs.color;
  const bindF = (id, k, ev = 'change') => { $(id).addEventListener(ev, () => { hs[k] = $(id).value; hs.page = 1; loadHist(); }); };
  bindF('hr', 'result'); bindF('hp', 'printer'); bindF('hc', 'color'); bindF('hf', 'from'); bindF('ht', 'to');
  let t; $('hq').oninput = () => { clearTimeout(t); t = setTimeout(() => { hs.q = $('hq').value.trim(); hs.page = 1; loadHist(); }, 250); };
  try { stats = await api('/api/admin/stats'); } catch (e) { return toast(e.message, 'bad'); }
  if (view !== 'history') return;
  const s = stats, pr = [...new Set(s.by_printer.map(p => p.printer).concat((conf?.printers || []).map(p => p.label)))];
  $('hp').innerHTML = '<option value="">All printers</option>' + pr.map(p => `<option>${esc(p)}</option>`).join(''); $('hp').value = hs.printer;
  const draw = () => {
    $('hstats').innerHTML = `<div class="grid g4" style="margin-bottom:18px">${periodCard('Today', s.today, true)}${periodCard('This week', s.week)}${periodCard('This month', s.month)}${periodCard('All time', s.all)}</div>
    <div class="card"><div class="hd"><div><h3>Daily — last 30 days</h3><div class="muted">Hover a bar for the exact value</div></div>${chips('d', metricD)}</div><div id="cd">${barChart(dailyItems(s), metricD, 5)}</div></div>
    <div class="card"><div class="hd"><div><h3>Monthly — last 12 months</h3><div class="muted">Compare month to month</div></div>${chips('m', metricM)}</div><div id="cm">${barChart(monthlyItems(s), metricM, 1)}</div></div>
    <div class="grid g4"><div class="card"><h3>By printer</h3><div class="muted" style="margin-bottom:6px">Pages printed</div>${hbars(s.by_printer, 'pages')}</div>
      <div class="card"><h3>Colour vs black &amp; white</h3><div class="muted">Pages printed</div>${splitBar(s.by_color.color, s.by_color.bw, 'Colour', 'B&W')}</div>
      <div class="card"><h3>One-sided vs two-sided</h3><div class="muted">Pages printed</div>${splitBar(s.by_sides.one, s.by_sides.two, 'One side', 'Both sides')}</div>
      <div class="card"><h3>UPI vs cash</h3><div class="muted">Money received</div>${splitBar(s.by_method.upi, s.by_method.cash, 'UPI ₹', 'Cash ₹')}</div></div>`;
    bindMetric(() => { $('cd').innerHTML = barChart(dailyItems(s), metricD, 5); $('cm').innerHTML = barChart(monthlyItems(s), metricM, 1); });
  };
  draw(); loadHist();
}
const hq = () => new URLSearchParams(Object.entries(hs).filter(([k, v]) => v && k !== 'page')).toString();
async function loadHist() {
  try {
    const r = await api(`/api/admin/history?${hq()}&page=${hs.page}&per=20`); if (view !== 'history') return;
    const pages = Math.max(1, Math.ceil(r.total / r.per));
    $('csvlink').href = '/api/admin/history.csv?' + hq();
    $('hsum').innerHTML = `<span><b>${num(r.summary.printed)}</b> printed</span><span><b>${num(r.summary.pages)}</b> pages</span><span><b>${inr(r.summary.revenue)}</b> earned</span><span><b>${num(r.summary.rejected)}</b> rejected</span>`;
    $('hbody').innerHTML = `<div class="tablewrap"><table><thead><tr><th>Time</th><th>Order</th><th>Printer</th><th>Pages × copies</th><th>Amount</th><th>Paid by</th><th>Options</th><th>Result</th></tr></thead><tbody>${r.rows.map(h => `<tr>
      <td class="muted">${stamp(h.at)}</td><td><b class="mono">#${esc(h.id)}</b><br><span class="muted">${esc(h.file_type)}</span></td><td>${esc(h.printer || '—')}</td><td>${h.pages} × ${h.copies}</td><td>${inr(h.amount)}</td><td>${h.method === 'cash' ? '💵 Cash' : 'UPI'}</td>
      <td class="muted">${h.sides === 'two' ? 'Both sides' : 'One side'} · ${h.color === 'bw' ? 'B&W' : 'Colour'}</td><td>${badge(h.result)}${h.note ? `<div class="errtxt" style="color:var(--stone)">${esc(h.note)}</div>` : ''}</td></tr>`).join('')
      || '<tr><td colspan="8" class="empty">No finished orders match these filters.</td></tr>'}</tbody></table></div>
      <div class="pager"><span>${num(r.total)} result${r.total === 1 ? '' : 's'} · page ${r.page} of ${pages}</span><span class="actions"><button class="ghost sm" id="pp" ${r.page <= 1 ? 'disabled' : ''}>← Previous</button><button class="ghost sm" id="pn" ${r.page >= pages ? 'disabled' : ''}>Next →</button></span></div>`;
    $('pp').onclick = () => { hs.page--; loadHist(); }; $('pn').onclick = () => { hs.page++; loadHist(); };
  } catch (e) { toast(e.message, 'bad'); }
}

/* ----- printers ----- */
async function vPrinters() {
  try { conf = await api('/api/admin/settings'); } catch (e) { return toast(e.message, 'bad'); }
  if (view !== 'printers') return;
  const S = conf.settings, price = (p, k) => p[k] != null ? inr(p[k]) : inr(S[k]) + ' (default)';
  $('view').innerHTML = `<div class="page-h"><div><h1>Printers</h1><div class="muted">Add every printer in your shop. Customers choose one when they order; each print goes to the right machine.</div></div><button id="addp">+ Add printer</button></div>
   <div class="grid g3">${conf.printers.map(p => `<div class="pcard ${p.enabled ? '' : 'off'}"><div style="display:flex;justify-content:space-between;gap:8px"><h4>${esc(p.label)}</h4><span class="badge ${p.enabled ? 'ok' : 'mute'}">${p.enabled ? 'Active' : 'Hidden'}</span></div>
     <div class="muted" style="word-break:break-word">${p.windows_name ? esc(p.windows_name) : 'Uses the agent’s default printer'}</div>
     <div class="tags"><span class="tag">${p.color ? 'Colour + B&W' : 'B&W only'}</span><span class="tag">${p.duplex ? 'Both sides' : 'One side only'}</span></div>
     <div class="row"><span>B&amp;W / page</span><b>${price(p, 'price_bw')}</b></div><div class="row"><span>Colour / page</span><b>${p.color ? price(p, 'price_color') : '—'}</b></div>
     <div class="actions"><button class="sm" data-edit="${esc(p.id)}">Edit</button>${conf.printers.length > 1 ? `<button class="sm ghost" data-del="${esc(p.id)}">Remove</button>` : ''}</div></div>`).join('')}</div>
   <div class="card" style="margin-top:18px"><h3>How to connect another printer</h3><ol class="muted" style="padding-left:18px;margin:8px 0 0"><li>Install the printer on the shop PC that runs the print agent (it must appear in Windows “Printers &amp; scanners”).</li>
   <li>Click <b>Add printer</b> and pick it from the list of detected printers${conf.detected.length ? '' : ' (restart the agent once to update this list)'}.</li><li>Choose what it can do (colour, both sides) and set its prices.</li></ol></div>`;
  $('addp').onclick = () => printerForm(null);
  root.querySelectorAll('[data-edit]').forEach(b => b.onclick = () => printerForm(conf.printers.find(p => p.id === b.dataset.edit)));
  root.querySelectorAll('[data-del]').forEach(b => b.onclick = async () => {
    const p = conf.printers.find(x => x.id === b.dataset.del);
    if (!await confirmBox('Remove printer?', `“${p.label}” will no longer be offered to customers. Past history is kept.`, 'Remove', true)) return;
    try { await api(`/api/admin/printers/${p.id}/delete`, { method: 'POST', body: {} }); toast('Printer removed'); vPrinters(); } catch (e) { toast(e.message, 'bad'); }
  });
}
function printerForm(p) {
  const S = conf.settings, v = p || { label: '', windows_name: '', color: true, duplex: true, price_bw: null, price_color: null, enabled: true };
  const m = dialog(`<h3>${p ? 'Edit printer' : 'Add printer'}</h3><p class="err" id="pe"></p>
   <label class="f">Name customers see<input id="pl" maxlength="30" value="${esc(v.label)}" placeholder="e.g. Colour laser" required></label>
   <label class="f">Windows printer name<input id="pw" list="dl" value="${esc(v.windows_name)}" placeholder="Leave empty to use the agent’s default"><datalist id="dl">${conf.detected.map(n => `<option value="${esc(n)}">`).join('')}</datalist><small>Exactly as shown in Windows. ${conf.detected.length ? conf.detected.length + ' detected on the shop PC.' : 'Start the agent to see detected printers here.'}</small></label>
   <label class="ck"><input type="checkbox" id="pc" ${v.color ? 'checked' : ''}> Can print in colour</label><label class="ck"><input type="checkbox" id="pd" ${v.duplex ? 'checked' : ''}> Can print on both sides</label><label class="ck"><input type="checkbox" id="pen" ${v.enabled ? 'checked' : ''}> Show to customers</label>
   <div class="two" style="margin-top:10px"><label class="f">B&amp;W price / page<input id="pb" type="number" step="0.5" min="0.5" value="${v.price_bw ?? ''}" placeholder="${S.price_bw}"></label><label class="f">Colour price / page<input id="pcol" type="number" step="0.5" min="0.5" value="${v.price_color ?? ''}" placeholder="${S.price_color}"></label></div>
   <small class="muted">Leave prices empty to use the shop’s default prices.</small>
   <div class="dlg-actions"><button class="ghost" id="px">Cancel</button><button id="ps">Save printer</button></div>`);
  m.querySelector('#px').onclick = () => m.remove();
  m.querySelector('#ps').onclick = async () => {
    const body = { id: p?.id, label: $('pl').value, windows_name: $('pw').value, color: $('pc').checked, duplex: $('pd').checked, enabled: $('pen').checked, price_bw: $('pb').value, price_color: $('pcol').value };
    try { await api('/api/admin/printers', { method: 'POST', body }); m.remove(); toast('Printer saved'); vPrinters(); } catch (e) { $('pe').textContent = e.message; }
  };
}

/* ----- settings ----- */
async function vSettings() {
  try { conf = await api('/api/admin/settings'); } catch (e) { return toast(e.message, 'bad'); }
  if (view !== 'settings') return;
  const S = conf.settings, st = conf.storage;
  $('view').innerHTML = `<div class="page-h"><div><h1>Settings</h1><div class="muted">Changes go live for customers immediately.</div></div></div>
  <form id="sf"><div class="grid g2"><div class="card"><h3>Website</h3><div class="muted" style="margin-bottom:14px">What customers see at the top of your site.</div>
    <label class="f">Website name<input id="s-shop" maxlength="40" value="${esc(S.shop)}" required></label>
    <label class="f">Tagline<input id="s-tag" maxlength="80" value="${esc(S.tagline)}"></label>
    <label class="f">Announcement banner<input id="s-notice" maxlength="200" value="${esc(S.notice)}" placeholder="e.g. Open 9 AM – 9 PM · Closed on Sundays"><small>Shown in the maroon strip above the header. Leave empty to show the tagline.</small></label></div>
  <div class="card"><h3>Payment (UPI)</h3><div class="muted" style="margin-bottom:14px">Customers pay this UPI ID. Double-check it — money goes here.</div>
    <label class="f">UPI ID<input id="s-upi" value="${esc(S.upi_id)}" autocapitalize="off" spellcheck="false" placeholder="name@bank" required></label>
    <label class="f">Payee name <small>Shown in the customer’s UPI app. Leave empty to use the website name.</small><input id="s-payee" maxlength="40" value="${esc(S.payee)}"></label>
    <label class="f" id="pinrow" hidden>Admin PIN <small>Required to change the UPI ID</small><input id="s-pin" type="password" autocomplete="current-password"></label></div></div>
  <div class="card"><h3>Default prices</h3><div class="muted" style="margin-bottom:14px">Per printed page. Individual printers can override these.</div>
    <div class="two" style="max-width:520px"><label class="f">Black &amp; white (₹)<input id="s-bw" type="number" step="0.5" min="0.5" value="${S.price_bw}"></label><label class="f">Colour (₹)<input id="s-col" type="number" step="0.5" min="0.5" value="${S.price_color}"></label></div></div>
  <p class="err" id="se"></p><button id="ssave" style="min-height:46px;padding:0 28px">Save changes</button></form>
  <div class="card" style="margin-top:22px"><h3>Storage</h3><p class="muted"><span class="badge ${st.durable ? 'ok' : 'warn'}">${st.durable ? 'Permanent' : 'Temporary'}</span> &nbsp;${st.kind === 'postgres' ? 'Connected to your PostgreSQL database. History, printers and settings are kept forever.' : st.durable ? 'Saved in a database file on this server.' : 'Saved in a file that this host erases on every restart.'}</p>
    ${st.error ? `<p class="err">${esc(st.error)}</p>` : ''}
    ${st.durable ? '' : '<p class="muted"><b>Fix (free, 3 minutes):</b> create a free database at <b>neon.tech</b>, copy its connection string, and add it in Render → Environment as <b>DATABASE_URL</b>. Then redeploy. Everything you save here is kept after that.</p>'}</div>`;
  $('s-upi').oninput = () => { $('pinrow').hidden = $('s-upi').value.trim() === S.upi_id; };
  $('sf').onsubmit = async e => {
    e.preventDefault(); $('se').textContent = ''; $('ssave').disabled = true;
    try {
      const j = await api('/api/admin/settings', { method: 'POST', body: { shop: $('s-shop').value, tagline: $('s-tag').value, notice: $('s-notice').value, upi_id: $('s-upi').value.trim(), payee: $('s-payee').value, pin: $('s-pin').value, price_bw: $('s-bw').value, price_color: $('s-col').value } });
      orders.shop = j.settings.shop; CFG0.shop = j.settings.shop; toast('Settings saved — live now'); vSettings(); chrome();
    } catch (err) { $('se').textContent = err.message; } finally { if ($('ssave')) $('ssave').disabled = false; }
  };
}

async function act(a, id) {
  const cfg = {
    approve: ['Approve payment?', `Confirm you personally received the UPI credit for order #${id}. It will be sent to the printer straight away.`, 'Approve & print', false, 'Payment approved — sent to printer'],
    print: ['Send to printer?', `Order #${id} will be queued for printing again.`, 'Send to printer', false, 'Queued for printing'],
    reject: ['Remove this order?', `Order #${id} and its document will be deleted immediately. This cannot be undone.`, 'Delete order', true, 'Order removed']
  }[a];
  if (!await confirmBox(cfg[0], cfg[1], cfg[2], cfg[3])) return;
  try { await api(`/api/admin/orders/${id}/${a}`, { method: 'POST' }); toast(cfg[4]); stats = null; await poll(true); } catch (e) { toast(e.message, 'bad'); }
}

/* ---------- polling ---------- */
let poller = null;
async function poll(force) {
  try {
    const r = await fetch('/api/admin/orders'); if (r.status === 401) return loggedOut();
    orders = await r.json();
    if (lastPending !== null && orders.pending > lastPending) { beep(); toast(`New order awaiting payment (${orders.pending})`, 'warn'); }
    if (lastClaims !== null && orders.claims > lastClaims) { beep(); toast('A customer says they have paid or will pay cash — check', 'warn'); }
    lastClaims = orders.claims; lastPending = orders.pending; chrome();
    const busy = document.querySelector('.overlay') || /INPUT|SELECT|TEXTAREA/.test(document.activeElement?.tagName || '');
    if ((view === 'overview' || view === 'orders') && (force || !busy)) routeTo();
  } catch { /* network hiccup: keep last view */ }
}
async function start() {
  csrf = (await (await fetch('/api/csrf')).json()).csrf;
  const r = await fetch('/api/admin/orders'); if (r.status === 401) return loginView();
  shell(); await poll(true); api('/api/admin/settings').then(c => { conf = c; chrome(); }).catch(() => {});
  routeTo(); clearInterval(poller); poller = setInterval(poll, 5000);
}
window.addEventListener('hashchange', () => { if (orders) routeTo(); });
start().catch(() => loginView('Could not reach the server. Retrying…'));
