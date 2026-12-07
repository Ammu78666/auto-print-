// AMANATH admin console — static page driven by the backend JSON API.
const app = document.getElementById('app');
let csrf = '', data = null, tab = 'all', q = '', lastPending = null, timer = null;
const store = { get: (k, d) => { try { return localStorage.getItem(k) ?? d; } catch { return d; } }, set: (k, v) => { try { localStorage.setItem(k, v); } catch {} } };
let sound = store.get('sound', '1') === '1';
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const inr = n => '₹' + Number(n).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const ago = s => s < 60 ? s + 's ago' : s < 3600 ? Math.floor(s / 60) + 'm ago' : Math.floor(s / 3600) + 'h ago';
const clock = t => new Date(t * 1000).toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' });
const STATUS = {
  PAYMENT_PENDING: ['Awaiting payment', 'warn'], QUEUED: ['In print queue', 'info'], PRINTING: ['Printing…', 'info'],
  PRINT_ERROR: ['Print failed', 'bad'], APPROVED: ['Approved', 'ok'], PRINTED: ['Printed', 'ok'], REJECTED: ['Rejected', 'mute']
};

async function api(path, opts = {}) {
  const o = { method: opts.method || 'GET', headers: { 'X-CSRF-Token': csrf } };
  if (opts.body) { o.headers['Content-Type'] = 'application/json'; o.body = JSON.stringify(opts.body); }
  const r = await fetch(path, o);
  const j = await r.json().catch(() => ({}));
  if (!r.ok) { const e = Error(j.error || 'Request failed'); e.status = r.status; throw e; }
  return j;
}

/* ---------- toasts, confirm dialog, beep ---------- */
function toast(msg, kind = 'ok') {
  let box = document.getElementById('toasts');
  if (!box) { box = document.createElement('div'); box.id = 'toasts'; document.body.append(box); }
  const t = document.createElement('div'); t.className = 'toast ' + kind; t.textContent = msg; box.append(t);
  setTimeout(() => t.remove(), 4200);
}
function confirmBox(title, text, okLabel, danger) {
  return new Promise(res => {
    const m = document.createElement('div'); m.className = 'overlay';
    m.innerHTML = `<div class="dialog" role="dialog" aria-modal="true"><h3>${esc(title)}</h3><p class="muted">${esc(text)}</p>
      <div class="dlg-actions"><button class="ghost" data-r="0">Cancel</button><button class="${danger ? 'dangerfill' : ''}" data-r="1">${esc(okLabel)}</button></div></div>`;
    m.onclick = e => { const r = e.target.dataset?.r; if (r !== undefined) { m.remove(); res(r === '1'); } else if (e.target === m) { m.remove(); res(false); } };
    document.body.append(m); m.querySelector('[data-r="1"]').focus();
  });
}
function beep() {
  if (!sound) return;
  try { const c = new (window.AudioContext || window.webkitAudioContext)(), o = c.createOscillator(), g = c.createGain();
    o.connect(g); g.connect(c.destination); o.frequency.value = 880; g.gain.setValueAtTime(.15, c.currentTime); g.gain.exponentialRampToValueAtTime(.001, c.currentTime + .5);
    o.start(); o.stop(c.currentTime + .5); } catch {}
}

/* ---------- views ---------- */
function loginView(msg) {
  document.title = 'Sign in · AMANATH Admin';
  app.innerHTML = `<div class="box login"><div class="brand">AMANATH<b>.ai</b></div><h2>Admin sign in</h2>
  <p class="muted">Shop owner access only.</p><p class="err" id="msg">${esc(msg || '')}</p>
  <form id="lf"><input type="password" id="pin" placeholder="Admin PIN" autocomplete="current-password" required autofocus><button>Sign in</button></form></div>`;
  document.getElementById('lf').onsubmit = async e => {
    e.preventDefault();
    try { await api('/api/admin/login', { method: 'POST', body: { pin: document.getElementById('pin').value } }); await load(true); }
    catch (err) { loginView(err.message); }
  };
}

function matches(j) {
  if (q && !j.id.toLowerCase().includes(q.toLowerCase())) return false;
  return tab === 'all' || (tab === 'pending' && j.status === 'PAYMENT_PENDING') || (tab === 'queue' && ['QUEUED', 'PRINTING'].includes(j.status)) || (tab === 'errors' && j.status === 'PRINT_ERROR');
}
const badge = s => { const [t, k] = STATUS[s] || [s, 'mute']; return `<span class="badge ${k}">${esc(t)}</span>`; };

function orderRow(j) {
  const acts = [];
  if (j.status === 'PAYMENT_PENDING') acts.push(`<button data-a="approve" data-id="${esc(j.id)}">Approve &amp; print</button>`);
  if (['APPROVED', 'PRINT_ERROR'].includes(j.status)) acts.push(`<button data-a="print" data-id="${esc(j.id)}">${j.status === 'PRINT_ERROR' ? 'Retry print' : 'Send to printer'}</button>`);
  acts.push(`<button class="ghost" data-a="reject" data-id="${esc(j.id)}">${j.status === 'PAYMENT_PENDING' ? 'Reject' : 'Delete'}</button>`);
  return `<tr class="${j.status === 'PAYMENT_PENDING' ? 'hot' : ''}"><td data-l="Order"><b class="mono">#${esc(j.id)}</b><br><span class="muted">${esc(j.file_type)} · ${ago(j.age)}</span></td>
   <td data-l="Pages">${j.pages} × ${j.copies}</td><td data-l="Amount"><b>${inr(j.amount)}</b></td>
   <td data-l="Status">${badge(j.status)}${j.last_error ? `<div class="errtxt">${esc(j.last_error)}</div>` : ''}</td>
   <td data-l="Settings" class="muted">${esc(j.settings)}</td><td data-l=""><div class="actions">${acts.join('')}</div></td></tr>`;
}

function dashView() {
  const d = data, t = d.today;
  const rows = d.jobs.filter(matches).map(orderRow).join('') || `<tr><td colspan="6" class="empty">${d.jobs.length ? 'No orders match this filter.' : 'No active orders right now. New orders appear here automatically.'}</td></tr>`;
  const tabs = [['all', 'All', d.total], ['pending', 'Awaiting payment', d.pending], ['queue', 'Print queue', d.queued + d.printing], ['errors', 'Failed', d.errors], ['history', 'History', d.history.length]];
  const hist = d.history.map(h => `<tr><td data-l="Order"><b class="mono">#${esc(h.id)}</b></td><td data-l="Pages">${h.pages} × ${h.copies}</td><td data-l="Amount">${inr(h.amount)}</td><td data-l="Result">${badge(h.result)}</td><td data-l="Time" class="muted">${clock(h.at)}</td></tr>`).join('')
    || '<tr><td colspan="5" class="empty">Finished orders will be listed here.</td></tr>';
  const agent = d.agent_online
    ? '<span class="dot on"></span>Print agent online'
    : '<span class="dot off"></span>Print agent offline';
  const warn = !d.agent_online && (d.queued + d.printing) > 0 ? `<div class="alert">⚠ ${d.queued + d.printing} order(s) are waiting but the print agent is offline. Start <b>agent.py</b> on the shop PC.</div>` : '';
  document.title = (d.pending ? `(${d.pending}) ` : '') + 'AMANATH Admin';
  app.innerHTML = `
  <div class="topbar"><div><div class="brand">Control Center</div><div class="muted">Verify every UPI credit before approving. Approved orders print automatically.</div></div>
    <div class="top-right"><span class="agent">${agent}</span>
      <button class="ghost" id="snd" title="Sound alert for new orders">${sound ? '🔔 Alerts on' : '🔕 Alerts off'}</button><button class="ghost" id="lo">Log out</button></div></div>
  ${warn}
  <div class="kpis">
    <div class="kpi ${d.pending ? 'accent' : ''}"><div class="kl">Awaiting payment</div><div class="kn">${d.pending}</div><div class="ks">verify in UPI app</div></div>
    <div class="kpi"><div class="kl">In print queue</div><div class="kn">${d.queued + d.printing}</div><div class="ks">${d.printing ? d.printing + ' printing now' : 'waiting for agent'}</div></div>
    <div class="kpi ${d.errors ? 'warnk' : ''}"><div class="kl">Failed prints</div><div class="kn">${d.errors}</div><div class="ks">${d.errors ? 'needs retry' : 'all clear'}</div></div>
    <div class="kpi"><div class="kl">Printed today</div><div class="kn">${t.printed}</div><div class="ks">${t.pages} pages</div></div>
    <div class="kpi"><div class="kl">Earned today</div><div class="kn">${inr(t.revenue)}</div><div class="ks">${t.rejected} rejected</div></div>
  </div>
  <div class="box">
    <div class="toolbar"><div class="tabs" role="tablist">${tabs.map(([k, n, c]) => `<button role="tab" class="tab ${tab === k ? 'on' : ''}" data-t="${k}">${n}${c ? `<span class="cnt">${c}</span>` : ''}</button>`).join('')}</div>
      <input id="search" type="search" placeholder="Search order ID" value="${esc(q)}"></div>
    <div class="tablewrap"><table class="${tab === 'history' ? 'hist' : ''}"><thead>${tab === 'history'
      ? '<tr><th>Order</th><th>Pages × copies</th><th>Amount</th><th>Result</th><th>Time</th></tr>'
      : '<tr><th>Order</th><th>Pages × copies</th><th>Amount</th><th>Status</th><th>Settings</th><th></th></tr>'}</thead>
      <tbody>${tab === 'history' ? hist : rows}</tbody></table></div>
  </div>
  <p class="foot">Live — refreshes every 5 seconds · last update ${clock(d.server_time)} · documents are kept in server memory only and removed after printing.</p>`;
  bind();
}

function bind() {
  document.getElementById('lo').onclick = async () => { await api('/api/admin/logout', { method: 'POST' }); data = null; lastPending = null; loginView(); };
  document.getElementById('snd').onclick = () => { sound = !sound; store.set('sound', sound ? '1' : '0'); if (sound) beep(); dashView(); };
  app.querySelectorAll('.tab').forEach(b => b.onclick = () => { tab = b.dataset.t; dashView(); });
  const s = document.getElementById('search');
  s.oninput = () => { q = s.value; const pos = s.selectionStart; dashView(); const n = document.getElementById('search'); n.focus(); n.setSelectionRange(pos, pos); };
  app.querySelectorAll('button[data-a]').forEach(b => b.onclick = () => act(b.dataset.a, b.dataset.id));
}

async function act(a, id) {
  const cfg = {
    approve: ['Approve payment?', `Confirm you personally received the UPI credit for order #${id}. It will be sent to the printer straight away.`, 'Approve & print', false, 'Payment approved — sent to printer'],
    print: ['Send to printer?', `Order #${id} will be queued for printing again.`, 'Send to printer', false, 'Queued for printing'],
    reject: ['Remove this order?', `Order #${id} and its document will be deleted immediately. This cannot be undone.`, 'Delete order', true, 'Order removed']
  }[a];
  if (!await confirmBox(cfg[0], cfg[1], cfg[2], cfg[3])) return;
  try { await api(`/api/admin/orders/${id}/${a}`, { method: 'POST' }); toast(cfg[4]); await load(); }
  catch (e) { toast(e.message, 'bad'); }
}

async function load(fresh) {
  try {
    if (!csrf || fresh) csrf = (await (await fetch('/api/csrf')).json()).csrf;
    const r = await fetch('/api/admin/orders');
    if (r.status === 401) { data = null; return loginView(); }
    data = await r.json();
    if (lastPending !== null && data.pending > lastPending) { beep(); toast(`New order awaiting payment (${data.pending})`, 'warn'); }
    lastPending = data.pending;
    if (!document.querySelector('.overlay') && document.activeElement?.id !== 'search') dashView();
  } catch { /* network hiccup: keep last view */ }
}
load(true);
setInterval(() => { if (data) load(); }, 5000);
