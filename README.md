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

## Notes
- Orders live in server memory only; a restart/sleep clears them. Single worker is required.
- Not hardened for heavy public use; review before taking real customers.
