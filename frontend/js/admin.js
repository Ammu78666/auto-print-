// Admin panel (static page). Talks to the backend JSON API; no server-side templating.
const app = document.getElementById('app');
let csrf = '';
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));

async function api(path, opts = {}) {
  const o = { method: opts.method || 'GET', headers: { 'X-CSRF-Token': csrf } };
  if (opts.body) { o.headers['Content-Type'] = 'application/json'; o.body = JSON.stringify(opts.body); }
  const r = await fetch(path, o);
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw Error(j.error || 'Request failed');
  return j;
}

function loginView(msg) {
  app.innerHTML = `<div class="box login"><div class="brand">AMANATH<b>.ai</b></div><h2>Admin sign in</h2>
  <p class="muted">Shop owner access only.</p><p class="muted" id="msg">${esc(msg || '')}</p>
  <form id="lf"><input type="password" id="pin" placeholder="Admin PIN" required autofocus> <button>Sign in</button></form></div>`;
  document.getElementById('lf').onsubmit = async e => {
    e.preventDefault();
    try { await api('/api/admin/login', { method: 'POST', body: { pin: document.getElementById('pin').value } }); await load(); }
    catch (err) { loginView(err.message); }
  };
}

function dashView(d) {
  const rows = d.jobs.map(j => `<tr><td><b>${esc(j.id)}</b><br><span class="muted">${esc(j.file_type)}</span></td>
    <td>${j.pages}</td><td>${j.copies}</td><td>₹${j.amount.toFixed(2)}</td>
    <td><span class="pill">${esc(j.payment)}</span><br><br><span class="pill">${esc(j.status)}</span>${j.last_error ? `<p class="muted">Error: ${esc(j.last_error)}</p>` : ''}</td>
    <td>${esc(j.settings)}<br><span class="muted">${j.age} sec old</span></td>
    <td><div class="actions">
      ${j.status === 'PAYMENT_PENDING' ? `<button data-a="approve" data-id="${esc(j.id)}">Approve payment</button>` : ''}
      ${['APPROVED', 'PRINT_ERROR'].includes(j.status) ? `<button data-a="print" data-id="${esc(j.id)}">${j.status === 'PRINT_ERROR' ? 'Retry print' : 'Send to printer'}</button>` : ''}
      <button class="danger" data-a="reject" data-id="${esc(j.id)}">Reject / delete</button></div></td></tr>`).join('')
    || '<tr><td colspan="7" class="muted">No active orders. Jobs expire automatically after the configured timeout.</td></tr>';
  app.innerHTML = `<div class="top"><div><div class="brand">AMANATH<b>.ai</b> · CONTROL CENTER</div>
    <p class="muted">Verify every UPI credit in your payment app before approving a print job.</p></div><button class="danger" id="lo">Log out</button></div>
  <div class="cards"><div class="card"><div class="muted">Active orders</div><div class="num">${d.total}</div></div>
  <div class="card"><div class="muted">Awaiting payment check</div><div class="num">${d.pending}</div></div>
  <div class="card"><div class="muted">Active order value</div><div class="num green">₹${d.revenue.toFixed(2)}</div></div></div>
  <div class="box"><h2>Order management</h2><p class="muted">Payment status is never inferred from a customer action or screenshot. Use Approve payment only after confirming the credit in the UPI app. Approved orders are printed automatically by the shop PC print agent.</p>
  <div class="tablewrap"><table><thead><tr><th>Order ID / type</th><th>Pages</th><th>Copies</th><th>Amount</th><th>Payment / print</th><th>Settings / age</th><th>Actions</th></tr></thead><tbody>${rows}</tbody></table></div></div>
  <div class="box"><h3>Printing & privacy</h3><p class="muted">Print agent: <b>${d.agent_online ? 'online' : 'OFFLINE — start agent on the shop PC'}</b>. Order data and document bytes live in server memory only; restart clears all jobs. Successful print and rejection delete job data.</p></div>`;
  document.getElementById('lo').onclick = async () => { await api('/api/admin/logout', { method: 'POST' }); loginView(); };
  app.querySelectorAll('button[data-a]').forEach(b => b.onclick = async () => {
    const a = b.dataset.a;
    const q = { approve: 'Have you personally confirmed the UPI credit in your bank/payment app?', reject: 'Reject and immediately delete this order?', print: 'Send this order to the printer now?' }[a];
    if (!confirm(q)) return;
    try { await api(`/api/admin/orders/${b.dataset.id}/${a}`, { method: 'POST' }); await load(); } catch (e) { alert(e.message); }
  });
}

async function load() {
  csrf = (await (await fetch('/api/csrf')).json()).csrf;
  const r = await fetch('/api/admin/orders');
  if (r.status === 401) return loginView();
  dashView(await r.json());
}
load();
setInterval(() => { if (document.getElementById('lo')) load(); }, 5000);
