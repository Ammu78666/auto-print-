# AMANATH Print Pro

```
auto-print-/
├── frontend/            Static website (what customers & owner see)
│   ├── index.html       Customer page (upload, crop, arrange, pay)
│   ├── admin.html       Owner control centre
│   ├── css/             customer.css, admin.css
│   └── js/              customer.js, admin.js
├── backend/             Flask JSON API (deployed on Render)
│   ├── app.py           Orders, UPI QR, admin API, print-agent API, serves ./frontend
│   ├── requirements.txt
│   ├── .env.example
│   └── tests/
├── agent/               Print agent — runs on the shop Windows PC (NOT on Render)
│   ├── agent.py         Polls server for paid jobs and prints them
│   ├── printer.py       Windows printing (pywin32)
│   ├── requirements.txt, .env.example, start_agent.bat
└── render.yaml          Render deployment blueprint
```

## Flow
Customer uploads -> pays UPI -> owner clicks **Approve payment** -> job is queued ->
`agent.py` on the shop PC downloads it and prints on the HP printer.

## Deploy backend + frontend (Render)
Render > New > Blueprint > select this repo. Set `ADMIN_PIN`. Copy the generated `AGENT_TOKEN`.

## Shop PC
1. Copy `agent/.env.example` to `agent/.env`, fill `SERVER_URL`, `AGENT_TOKEN`, `PRINTER_NAME`.
2. Double-click `agent/start_agent.bat` and keep it open.
3. Windows printer preferences: One-sided / Print on both sides = Off.

## Run everything locally
`pip install -r backend/requirements.txt && cd backend && python -m gunicorn app:app` (or `flask --app app run -p 8787`),
then `SERVER_URL=http://127.0.0.1:8787` for the agent.

## Customer features
Upload document (PDF / PNG / JPG / JPEG) or take a photo · crop tool (A4, A4 wide, square, 4:3, 3:4, rotate, zoom, reset) ·
one-side / both-sides · colour / black & white · live price estimate · live order status after paying.

## Payment
PhonePe/GPay **decline payments started from a website link** ("declined for security reasons") when the receiver is a shop/merchant
UPI ID, so app deep links are OFF by default (`ENABLE_UPI_LINKS=1` turns them on). On a phone the customer taps **Save QR**, scans it
from the gallery inside their UPI app (amount pre-filled) or uses **Copy UPI ID / Copy amount**. On desktop a QR code is shown. After paying, the customer taps **I've paid**, which highlights the order in the admin panel.
The owner still confirms the credit in the UPI app and approves — a personal UPI ID cannot be auto-verified
(that needs a payment-gateway account such as PhonePe PG / Razorpay / Cashfree with a webhook).

## Speed
Agent long-polls the server (prints start ~instantly after approval) · photos are shrunk to A4@300dpi before upload ·
gzip + ETag caching · pages rendered at 300 dpi once and reused for extra copies.

## Admin features
Live dashboard, print-agent status, filters + search, new-order alerts, one-click approve & print, failed-print retry,
print history with filters, totals and CSV export (`HISTORY_FILE` env keeps history across restarts when the disk persists).

## Notes
- Sides are forced per job (one-sided = simplex, both sides = long-edge duplex). If the driver refuses (some HP V4 drivers do),
  the queue's saved setting is used; one-sided on a two-sided queue is made by leaving each back page blank, and the history shows a note. Run `agent/tests` for the printing logic tests.
- Paid orders wait up to 24 h (`PAID_JOB_TTL_SECONDS`) for the agent; unpaid orders expire after 1 h.
- Orders live in server memory only; a restart/sleep clears them. Single worker is required.
- Not hardened for heavy public use; review before taking real customers.
