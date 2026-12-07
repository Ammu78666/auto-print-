"""Shop PC print agent (Windows).
Polls the Render server for paid jobs and prints them on the local printer.
Config via .env: SERVER_URL, AGENT_TOKEN, PRINTER_NAME
Run:  python agent.py
"""
import os, sys, time, urllib.request, urllib.error, json
from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
from printer import print_pdf_from_memory

SERVER = os.environ.get("SERVER_URL", "").rstrip("/")
TOKEN = os.environ.get("AGENT_TOKEN", "")
if not SERVER or not TOKEN:
    sys.exit("Set SERVER_URL and AGENT_TOKEN in .env")
H = {"Authorization": "Bearer " + TOKEN}

def call(path, data=None):
    req = urllib.request.Request(SERVER + path, headers=dict(H, **({"Content-Type": "application/json"} if data is not None else {})),
                                 data=None if data is None else json.dumps(data).encode(), method="POST" if data is not None else "GET")
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()

print("AMANATH print agent running ->", SERVER)
while True:
    try:
        job = json.loads(call("/agent/next"))
        if job.get("id"):
            oid = job["id"]
            print("Printing order", oid, "copies", job["copies"])
            try:
                pdf = call("/agent/job/%s/pdf" % oid)
                print_pdf_from_memory(pdf, job["copies"])
                call("/agent/job/%s/done" % oid, {"ok": True})
                print("Done", oid)
            except Exception as e:
                print("FAILED", oid, e)
                call("/agent/job/%s/done" % oid, {"ok": False, "error": str(e)})
            continue
    except Exception as e:
        print("agent error:", e)
    time.sleep(3)
