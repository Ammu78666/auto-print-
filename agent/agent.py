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
# ---- startup self-check: shows exactly what is wrong ----
try:
    import win32print
    names = []
    names = [p[2] for p in win32print.EnumPrinters(2 | 4)]
    want = os.environ.get("PRINTER_NAME", "")
    print("Printers on this PC:"); [print("   -", n) for n in names]
    if want and want not in names:
        print("\n!!! PRINTER_NAME in .env does not match any printer above. Copy the exact name.\n")
    elif not want:
        print("PRINTER_NAME empty -> using Windows default printer:", win32print.GetDefaultPrinter())
except ImportError as e:
    # Stop here: otherwise the agent would take paid orders and fail every one of them.
    sys.exit("\n!!! The printing module is missing (%s).\n    Run this once in this folder, then start the agent again:\n\n        python -m pip install -r requirements.txt\n" % e)
except Exception as e:
    print("!!! Windows printing not available (run this on the Windows PC with pywin32):", e)
try:
    call("/agent/ping"); print("Server connection + AGENT_TOKEN: OK")
except urllib.error.HTTPError as e:
    print("!!! Server says HTTP %s. %s" % (e.code, "AGENT_TOKEN does not match Render's AGENT_TOKEN." if e.code == 401 else ""))
except Exception as e:
    print("!!! Cannot reach SERVER_URL:", e)
try:   # tell the admin panel which printers this PC has, so they can be picked from a list
    call("/agent/printers", {"printers": names})
except Exception:
    pass
print("Waiting for paid orders (approve payment in /admin)...")
waking = False
while True:
    t0 = time.time()
    try:
        # long-poll: the server holds this request open until a paid job is queued -> prints start instantly
        job = json.loads(call("/agent/next?wait=25"))
        if waking:
            print("Server is back. Waiting for paid orders...")
            waking = False
        if job.get("id"):
            oid = job["id"]
            print("Printing order", oid, "copies", job["copies"], job.get("sides", "one") + "-sided", job.get("color", "color"), "->", job.get("printer") or "default printer")
            try:
                pdf = call("/agent/job/%s/pdf" % oid)
                note = print_pdf_from_memory(pdf, job["copies"], job.get("sides", "one"), job.get("color", "color"), job.get("printer", ""))
                call("/agent/job/%s/done" % oid, {"ok": True, "note": note})
                if note: print("NOTE:", note)
                print("Done", oid)
            except Exception as e:
                print("FAILED", oid, e)
                call("/agent/job/%s/done" % oid, {"ok": False, "error": str(e)})
            continue
    except urllib.error.HTTPError as e:
        if e.code in (502, 503, 504):      # Render is waking up / restarting: normal, just retry quietly
            if not waking:
                print("Server is waking up… reconnecting automatically.")
            waking = True
        else:
            print("agent error:", e)
        time.sleep(4)
        continue
    except Exception as e:
        print("agent error:", e)
        time.sleep(3)
        continue
    waking = False
    if time.time() - t0 < 1:   # server answered immediately with no job (older server?): don't spin
        time.sleep(2)
