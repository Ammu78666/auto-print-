import io, os, json, re, csv, secrets, threading, time, logging, hmac, hashlib, urllib.request
from functools import wraps
from urllib.parse import urlencode, quote
from datetime import datetime
from flask import Flask, request, jsonify, session, send_file, abort, send_from_directory, Response
from store import Store
import fitz
import qrcode
from PIL import Image

ROOT = os.path.dirname(os.path.abspath(__file__))
FRONTEND = os.path.join(os.path.dirname(ROOT), "frontend")
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(ROOT, ".env"))
except Exception:
    pass
def env(name, default): return os.environ.get(name, default)
app = Flask(__name__, static_folder=None)
try:   # gzip HTML/CSS/JS/JSON: much smaller downloads on mobile data
    from flask_compress import Compress
    app.config["COMPRESS_MIMETYPES"]=["text/html","text/css","application/javascript","text/javascript","application/json","image/svg+xml"]
    Compress(app)
except ImportError: pass
from werkzeug.middleware.proxy_fix import ProxyFix
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)   # real client IP behind Render's proxy (rate limits)
app.secret_key = env("APP_SECRET", "")
if len(app.secret_key) < 32:
    app.secret_key = secrets.token_hex(32)
app.config.update(
    MAX_CONTENT_LENGTH=int(env("MAX_UPLOAD_MB", "25"))*1024*1024,
    SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Strict",
    SESSION_COOKIE_SECURE=env("COOKIE_SECURE","0") == "1",
    PERMANENT_SESSION_LIFETIME=3600,
)
ENV_UPI=env("UPI_ID","9346808926-7@ybl")
ADMIN_PIN=env("ADMIN_PIN","")
ENV_PRICE=float(env("PRICE_PER_PAGE","2"))
AGENT_TOKEN=env("AGENT_TOKEN","")
MAX_PAGES=int(env("MAX_PAGES","100"))
JOB_TTL=int(env("JOB_TTL_SECONDS","3600"))              # unpaid orders
PAID_JOB_TTL=int(env("PAID_JOB_TTL_SECONDS","86400"))   # paid orders wait longer for the print agent
def expired(j,now): return now-j["created"]>(PAID_JOB_TTL if j["payment"]=="VERIFIED_BY_OWNER" else JOB_TTL)
jobs={}; lock=threading.RLock(); queue_cv=threading.Condition(lock); attempts={}; last_agent_poll=[0.0]
TZ_MIN=int(env("TZ_OFFSET_MINUTES","330"))   # shop timezone (default IST)
def local_day(ts): return int((ts+TZ_MIN*60)//86400)

# ---- durable storage: settings, printers, history (SQLite file, or PostgreSQL via DATABASE_URL) ----
store=Store(env("DB_FILE",os.path.join(ROOT,"data","app.db")),env("DATABASE_URL",""))
DEFAULT_SETTINGS={"shop":env("SHOP_NAME","My Print Shop"),"tagline":"Upload · Pay · Print","notice":"","upi_id":ENV_UPI,"payee":"",
                  "price_bw":ENV_PRICE,"price_color":ENV_PRICE}
settings=dict(DEFAULT_SETTINGS); settings.update(store.kv_get("settings",{}) or {})
DEFAULT_PRINTER={"id":"p1","label":"Main printer","windows_name":"","color":True,"duplex":True,"price_bw":None,"price_color":None,"enabled":True}
printers=store.kv_get("printers") or [dict(DEFAULT_PRINTER)]
detected_printers=[]          # names reported by the print agent, shown as suggestions in the admin panel
history=store.history_load()  # newest first; finished orders (metadata only, never document data)
hist_ids={x["id"] for x in history}
def _import_old_history():
    """One-time import of the old history.json (v1 stored only the latest 500)."""
    old=env("HISTORY_FILE",os.path.join(ROOT,"data","history.json"))
    if history or not os.path.exists(old): return
    try:
        with open(old,encoding="utf-8") as f: rows=json.load(f)
        for x in reversed(rows): store.history_add(x)
        store.flush(); history.extend(rows); hist_ids.update(x["id"] for x in rows)
    except Exception: pass
_import_old_history()
def shop(): return settings["shop"]
def price_for(pr,color):
    k="price_color" if color=="color" else "price_bw"
    v=pr.get(k)
    return float(v if v is not None else settings[k])
def get_printer(pid=None, enabled_only=True):
    for p in printers:
        if (pid is None or p["id"]==pid) and (p["enabled"] or not enabled_only): return p
    return None
def log_history(j,result,note=""):
    row={"id":j["id"],"pages":j["pages"],"copies":j["copies"],"amount":j["amount"],"file_type":j["file_type"],
         "sides":j.get("sides","one"),"color":j.get("color","color"),"printer":j.get("printer_label",""),"method":"cash" if j.get("cash") else "upi","result":result,"note":note,"at":time.time()}
    with lock:
        history.insert(0,row); hist_ids.add(row["id"])
    store.history_add(row)
logging.getLogger("werkzeug").setLevel(logging.ERROR)

def csrf_token():
    if "_csrf" not in session: session["_csrf"]=secrets.token_urlsafe(32)
    return session["_csrf"]
@app.get("/api/csrf")
def api_csrf(): return jsonify(csrf=csrf_token())
@app.before_request
def protect():
    if request.method=="POST" and not request.path.startswith("/agent/"):
        token=request.form.get("_csrf") or request.headers.get("X-CSRF-Token")
        if not token or not hmac.compare_digest(token, session.get("_csrf","")):
            return jsonify(error="Security token expired. Refresh the page and try again."), 400
    # opportunistic RAM expiry
    now=time.time()
    with lock:
        for oid,j in list(jobs.items()):
            if expired(j,now): jobs.pop(oid,None)
@app.after_request
def headers(r):
    if request.path.startswith(("/css/","/js/")) and r.status_code in (200,304):
        if request.args.get("v")!=ASSET_V: r.headers["Cache-Control"]="no-cache"   # unversioned: revalidate via ETag
    else:
        r.headers["Cache-Control"]="no-store, no-cache, must-revalidate, max-age=0"
        r.headers["Pragma"]="no-cache"
    r.headers["X-Content-Type-Options"]="nosniff"
    r.headers["Referrer-Policy"]="no-referrer"
    r.headers["X-Frame-Options"]="DENY"
    r.headers["Content-Security-Policy"]="default-src 'self' 'unsafe-inline' data: blob:; img-src 'self' data: blob:; object-src 'none'; base-uri 'self'; frame-ancestors 'none'"
    return r

def rate_limit(key, limit=8, window=60):
    now=time.time(); arr=[t for t in attempts.get(key,[]) if now-t<window]
    if len(arr)>=limit: return False
    arr.append(now); attempts[key]=arr; return True

def admin_required(fn):
    @wraps(fn)
    def wrapped(*a,**kw):
        if not session.get("admin"): return jsonify(error="Not signed in"),401
        return fn(*a,**kw)
    return wrapped

def _asset_version():
    h=hashlib.md5()
    for sub in ("css","js"):
        d=os.path.join(FRONTEND,sub)
        for n in sorted(os.listdir(d)):
            with open(os.path.join(d,n),"rb") as f: h.update(f.read())
    return h.hexdigest()[:10]
ASSET_V=_asset_version()
def public_config():
    return {"shop":settings["shop"],"tagline":settings["tagline"],"notice":settings["notice"],"max_pages":MAX_PAGES,
            "price":settings["price_bw"],"price_bw":settings["price_bw"],"price_color":settings["price_color"],
            "printers":[{"id":p["id"],"label":p["label"],"color":p["color"],"duplex":p["duplex"],
                         "price_bw":price_for(p,"bw"),"price_color":price_for(p,"color")} for p in printers if p["enabled"]]}
def _esc(t): return str(t).replace("&","&amp;").replace("<","&lt;").replace(">","&gt;").replace('"',"&quot;")
def render_page(name):
    with open(os.path.join(FRONTEND,name),encoding="utf-8") as f: html=f.read()
    cfg=public_config()
    name_html=_esc(settings["shop"])
    html=(html.replace("{{V}}",ASSET_V).replace("{{SHOP}}",name_html).replace("{{TAGLINE}}",_esc(settings["tagline"]))
              .replace("{{BANNER}}",('<div class="banner">%s</div>'%_esc(settings["notice"])) if settings["notice"] else "")
              .replace("{{CONFIG}}",json.dumps(cfg).replace("<","\\u003c").replace(">","\\u003e").replace("&","\\u0026")))
    r=Response(html,mimetype="text/html"); return r
@app.get("/")
def home(): return render_page("index.html")
@app.get("/admin")
def admin_page(): return render_page("admin.html")
def _static(sub,p):
    r=send_from_directory(os.path.join(FRONTEND,sub),p)
    if request.args.get("v")==ASSET_V:   # versioned URL: the file can never change under this name
        r.headers["Cache-Control"]="public, max-age=31536000, immutable"
    return r
@app.get("/css/<path:p>")
def css(p): return _static("css",p)
@app.get("/js/<path:p>")
def js(p): return _static("js",p)
def pay_links(j):
    """UPI deep links with the amount pre-filled: the customer only has to enter their UPI PIN."""
    q=urlencode({"pa":settings["upi_id"],"pn":settings["payee"] or settings["shop"],"am":f'{j["amount"]:.2f}',"cu":"INR","tn":f'PRINT_{j["id"]}'},quote_via=quote)
    return {"upi":"upi://pay?"+q,"phonepe":"phonepe://pay?"+q,"gpay":"tez://upi/pay?"+q,"paytm":"paytmmp://pay?"+q,
            # Google Pay: Android intent opens the app directly; iOS uses the gpay:// scheme
            "gpay_android":"intent://pay?"+q+"#Intent;scheme=upi;package=com.google.android.apps.nbu.paisa.user;end",
            "gpay_ios":"gpay://upi/pay?"+q}
@app.get("/api/config")
def api_config(): return jsonify(public_config())
@app.post("/api/orders")
def create_order():
    if not rate_limit("upload:"+request.remote_addr,5): return jsonify(error="Too many uploads. Please wait a minute."),429
    uploads=request.files.getlist("files")
    single=request.files.get("file")
    if single and single.filename: uploads=[single]
    if not uploads: return jsonify(error="Choose a PDF, PNG, JPG or JPEG file."),400
    try:
        # PDFs are accepted as a single source; photo uploads become one A4 page each.
        if len(uploads)==1 and (uploads[0].filename or "").lower().endswith(".pdf"):
            f=uploads[0]; raw=f.read()
            if not raw: raise ValueError("The selected PDF is empty.")
            doc=fitz.open(stream=raw,filetype="pdf")
            if doc.is_encrypted: raise ValueError("Encrypted PDFs are not supported.")
            if not 1<=len(doc)<=MAX_PAGES: raise ValueError("PDF page count exceeds the configured limit.")
            out=fitz.open()
            for page in doc:
                rect=page.rect
                if rect.width<=0 or rect.height<=0: raise ValueError("Invalid PDF page dimensions.")
                landscape=rect.width>rect.height
                np=out.new_page(width=841.8898 if landscape else 595.2756,height=595.2756 if landscape else 841.8898)
                target=np.rect; scale=min(target.width/rect.width,target.height/rect.height)
                w,h=rect.width*scale,rect.height*scale
                dest=fitz.Rect((target.width-w)/2,(target.height-h)/2,(target.width+w)/2,(target.height+h)/2)
                try: np.show_pdf_page(dest,doc,page.number,keep_proportion=True)
                except ValueError: pass   # blank source page: keep it as a blank A4 sheet instead of rejecting the file
            doc.close(); raw=out.tobytes(garbage=1,deflate=True); out.close()
            check=fitz.open(stream=raw,filetype="pdf"); pages=len(check); check.close(); file_type="PDF"
        else:
            if len(uploads)>MAX_PAGES: raise ValueError("Too many photos. The page limit is %d."%MAX_PAGES)
            out=fitz.open()
            for f in uploads:
                name=(f.filename or "").lower()
                if not name.endswith((".png",".jpg",".jpeg",".jpe")): raise ValueError("Supported photo formats: PNG, JPG and JPEG.")
                data=f.read()
                if not data: raise ValueError("One of the selected photos is empty.")
                im=Image.open(io.BytesIO(data))
                if im.format not in ("PNG","JPEG") or im.width>10000 or im.height>10000: raise ValueError("Unsupported or oversized photo.")
                im.load()
                # Apply EXIF orientation so phone-camera photos print upright.
                from PIL import ImageOps
                im=ImageOps.exif_transpose(im).convert("RGB")
                buf=io.BytesIO(); im.save(buf,format="JPEG",quality=95); data=buf.getvalue()
                requested_orientation=request.form.get("orientation","auto")
                landscape=(requested_orientation=="landscape") if requested_orientation in ("portrait","landscape") else im.width>im.height
                page=out.new_page(width=841.8898 if landscape else 595.2756,height=595.2756 if landscape else 841.8898)
                page.insert_image(page.rect,stream=data,keep_proportion=True)
            raw=out.tobytes(garbage=1,deflate=True); pages=len(out); out.close(); file_type="IMAGE"
        if len(raw)>60*1024*1024: raise ValueError("Processed document is too large.")
    except Exception as e:
        return jsonify(error=str(e) if isinstance(e,ValueError) else "Invalid, damaged, encrypted or unsupported document."),400
    sides=request.form.get("sides","one"); color=request.form.get("color","color")
    if sides not in ("one","two") or color not in ("color","bw"): return jsonify(error="Invalid print options."),400
    with lock: pr=dict(get_printer(request.form.get("printer") or None) or get_printer() or {})
    if not pr: return jsonify(error="No printer is available right now. Please ask the shop."),503
    if color=="color" and not pr["color"]: return jsonify(error="%s prints black & white only."%pr["label"]),400
    if sides=="two" and not pr["duplex"]: return jsonify(error="%s cannot print on both sides."%pr["label"]),400
    try: copies=int(request.form.get("copies","1"))
    except ValueError: copies=0
    if not 1<=copies<=10: return jsonify(error="Copies must be between 1 and 10."),400
    oid=secrets.token_hex(4).upper(); amount=round(pages*copies*price_for(pr,color),2)
    with lock: job=jobs[oid]={"id":oid,"data":raw,"pages":pages,"copies":copies,"amount":amount,"status":"PAYMENT_PENDING","payment":"UNVERIFIED","created":time.time(),"file_type":file_type,"sides":sides,"color":color,"printer":pr["id"],"printer_label":pr["label"],"printer_name":pr["windows_name"],
      "settings":"A4 %s · %s · %s · %s"%(request.form.get("orientation","auto") if request.form.get("orientation") in ("portrait","landscape") else "auto","two-sided" if sides=="two" else "one-sided","black & white" if color=="bw" else "colour",pr["label"])}
    return jsonify(order_id=oid,pages=pages,copies=copies,amount=amount,upi_id=settings["upi_id"],printer=pr["label"],sides=sides,color=color,pay=pay_links(job))
@app.post("/api/orders/<oid>/paid")
def order_paid(oid):
    """Customer taps 'I've paid'. This only alerts the owner; the owner still verifies the credit and approves."""
    if not rate_limit("paid:"+request.remote_addr,30): return jsonify(error="Slow down."),429
    with lock:
        j=jobs.get(oid)
        if not j: return jsonify(error="Order expired."),404
        if j["status"]=="PAYMENT_PENDING": j["paid_claim"]=True; j["cash"]=False
    return jsonify(ok=True)
@app.post("/api/orders/<oid>/cash")
def order_cash(oid):
    """Customer chooses to pay cash at the counter. The owner collects the cash, then approves as usual."""
    if not rate_limit("cash:"+request.remote_addr,30): return jsonify(error="Slow down."),429
    with lock:
        j=jobs.get(oid)
        if not j: return jsonify(error="Order expired."),404
        if j["status"]=="PAYMENT_PENDING": j["cash"]=True; j["paid_claim"]=False
    return jsonify(ok=True)
@app.get("/api/orders/<oid>/status")
def order_status(oid):
    """Public, minimal: lets the customer see progress. Reveals only a status word."""
    if not rate_limit("status:"+request.remote_addr,120): return jsonify(error="Slow down."),429
    with lock:
        j=jobs.get(oid)
        if j: return jsonify(status={"PAYMENT_PENDING":"WAITING_PAYMENT","QUEUED":"QUEUED","APPROVED":"QUEUED","PRINTING":"PRINTING","PRINT_ERROR":"QUEUED"}.get(j["status"],"QUEUED"))
        h=next((x for x in history[:200] if x["id"]==oid),None) if oid in hist_ids else None
    if h: return jsonify(status="PRINTED" if h["result"]=="PRINTED" else "REJECTED")
    return jsonify(status="EXPIRED")
@app.get("/api/orders/<oid>/qr")
def qr(oid):
    with lock: j=jobs.get(oid)
    if not j:return "Order expired",404
    uri=pay_links(j)["upi"]
    im=qrcode.make(uri); b=io.BytesIO(); im.save(b,format="PNG"); b.seek(0)
    return send_file(b,mimetype="image/png",max_age=0)
def _sum(rows):
    pr=[x for x in rows if x["result"]=="PRINTED"]
    return {"printed":len(pr),"pages":sum(x["pages"]*x["copies"] for x in pr),"revenue":round(sum(x["amount"] for x in pr),2),
            "rejected":sum(x["result"]=="REJECTED" for x in rows)}
def _today_stats():
    d=local_day(time.time())
    with lock: return _sum([x for x in history if local_day(x["at"])==d])
def _day_str(day): return time.strftime("%Y-%m-%d",time.gmtime(day*86400))
def _month_str(ts): return time.strftime("%Y-%m",time.gmtime(ts+TZ_MIN*60))
@app.get("/api/admin/stats")
@admin_required
def admin_stats():
    """Daily / monthly print analytics for the History dashboard."""
    now=time.time(); today=local_day(now); this_month=_month_str(now)
    with lock: rows=list(history)
    by_day={}; by_month={}; by_printer={}
    for x in rows:
        by_day.setdefault(local_day(x["at"]),[]).append(x); by_month.setdefault(_month_str(x["at"]),[]).append(x)
        by_printer.setdefault(x.get("printer") or "Main printer",[]).append(x)
    daily=[dict(d=_day_str(d),**_sum(by_day.get(d,[]))) for d in range(today-29,today+1)]
    months=[]; y,m=map(int,this_month.split("-"))
    for _ in range(12):
        k="%04d-%02d"%(y,m); months.append(dict(m=k,**_sum(by_month.get(k,[])))); m-=1
        if m==0: y,m=y-1,12
    months.reverse()
    printed=[x for x in rows if x["result"]=="PRINTED"]
    pg=lambda l:sum(x["pages"]*x["copies"] for x in l)
    return jsonify(today=_sum(by_day.get(today,[])),yesterday=_sum(by_day.get(today-1,[])),
        week=_sum([x for d in range(today-6,today+1) for x in by_day.get(d,[])]),
        month=_sum(by_month.get(this_month,[])),all=_sum(rows),daily=daily,monthly=months,
        by_printer=[dict(printer=k,**_sum(v)) for k,v in sorted(by_printer.items())],
        by_color={"color":pg([x for x in printed if x.get("color")=="color"]),"bw":pg([x for x in printed if x.get("color")=="bw"])},
        by_method={"upi":round(sum(x["amount"] for x in printed if x.get("method")!="cash"),2),"cash":round(sum(x["amount"] for x in printed if x.get("method")=="cash"),2)},
        by_sides={"one":pg([x for x in printed if x.get("sides")=="one"]),"two":pg([x for x in printed if x.get("sides")=="two"])},
        storage={"kind":store.kind,"durable":store.durable,"error":store.error})
def _filter_history():
    q=(request.args.get("q") or "").strip().upper(); res=request.args.get("result") or ""; pr=request.args.get("printer") or ""
    col=request.args.get("color") or ""; frm=request.args.get("from") or ""; to=request.args.get("to") or ""
    def day_of(x): return time.strftime("%Y-%m-%d",time.gmtime(x["at"]+TZ_MIN*60))
    with lock: rows=list(history)
    out=[]
    for x in rows:
        if q and q not in x["id"]: continue
        if res and x["result"]!=res: continue
        if pr and x.get("printer","")!=pr: continue
        if col and x.get("color")!=col: continue
        d=day_of(x)
        if frm and d<frm: continue
        if to and d>to: continue
        out.append(x)
    return out
@app.get("/api/admin/history")
@admin_required
def admin_history():
    rows=_filter_history()
    try: page=max(1,int(request.args.get("page","1"))); per=min(100,max(5,int(request.args.get("per","25"))))
    except ValueError: page,per=1,25
    return jsonify(rows=rows[(page-1)*per:page*per],total=len(rows),page=page,per=per,summary=_sum(rows))
@app.get("/api/admin/history.csv")
@admin_required
def admin_history_csv():
    buf=io.StringIO(); w=csv.writer(buf)
    w.writerow(["Order","Date","Time","Printer","Pages","Copies","Sheets printed","Colour","Sides","Amount (INR)","Paid by","Result","Note"])
    for x in _filter_history():
        t=time.gmtime(x["at"]+TZ_MIN*60)
        w.writerow([x["id"],time.strftime("%Y-%m-%d",t),time.strftime("%H:%M",t),x.get("printer",""),x["pages"],x["copies"],x["pages"]*x["copies"],
                    "B&W" if x.get("color")=="bw" else "Colour","Two-sided" if x.get("sides")=="two" else "One-sided",x["amount"],"Cash" if x.get("method")=="cash" else "UPI",x["result"],x.get("note","")])
    return Response("\ufeff"+buf.getvalue(),mimetype="text/csv",headers={"Content-Disposition":"attachment; filename=print-history.csv"})

UPI_RE=re.compile(r"^[A-Za-z0-9._\-]{2,64}@[A-Za-z][A-Za-z0-9]{1,30}$")
def _num(v,lo,hi,what):
    try: n=round(float(v),2)
    except (TypeError,ValueError): raise ValueError("%s must be a number."%what)
    if not lo<=n<=hi: raise ValueError("%s must be between %g and %g."%(what,lo,hi))
    return n
@app.get("/api/admin/settings")
@admin_required
def get_settings():
    return jsonify(settings=settings,printers=printers,detected=detected_printers,
                   storage={"kind":store.kind,"durable":store.durable,"error":store.error},agent_online=time.time()-last_agent_poll[0]<20)
@app.post("/api/admin/settings")
@admin_required
def save_settings():
    if not rate_limit("settings:"+request.remote_addr,20): return jsonify(error="Slow down."),429
    b=request.get_json(silent=True) or {}
    try:
        new=dict(settings)
        shop_name=str(b.get("shop",settings["shop"])).strip()
        if not 1<=len(shop_name)<=40: raise ValueError("Website name must be 1–40 characters.")
        new["shop"]=shop_name
        new["tagline"]=str(b.get("tagline",settings["tagline"])).strip()[:80]
        new["notice"]=str(b.get("notice",settings["notice"])).strip()[:200]
        new["payee"]=str(b.get("payee",settings["payee"])).strip()[:40]
        new["price_bw"]=_num(b.get("price_bw",settings["price_bw"]),0.5,1000,"Black & white price")
        new["price_color"]=_num(b.get("price_color",settings["price_color"]),0.5,1000,"Colour price")
        upi=str(b.get("upi_id",settings["upi_id"])).strip()
        if upi!=settings["upi_id"]:
            if not UPI_RE.match(upi): raise ValueError("That UPI ID looks wrong. It should look like name@bank (for example 9876543210@ybl).")
            pin=str(b.get("pin",""))
            if not ADMIN_PIN or not hmac.compare_digest(pin.encode(),ADMIN_PIN.encode()):
                return jsonify(error="Enter your admin PIN to change the UPI ID."),403
            new["upi_id"]=upi
        store.kv_set("settings",new)
    except ValueError as e: return jsonify(error=str(e)),400
    except Exception as e:
        logging.getLogger("app").exception("save failed"); return jsonify(error="Could not save: %s"%str(e)[:120]),500
    with lock: settings.clear(); settings.update(new)
    return jsonify(ok=True,settings=settings)
def _printer_from(b,old=None):
    label=str(b.get("label","")).strip()
    if not 1<=len(label)<=30: raise ValueError("Printer name must be 1–30 characters.")
    def opt(k):
        v=b.get(k)
        return None if v in (None,"") else _num(v,0.5,1000,"Price")
    return {"id":old["id"] if old else "p"+secrets.token_hex(3),"label":label,"windows_name":str(b.get("windows_name","")).strip()[:120],
            "color":bool(b.get("color",True)),"duplex":bool(b.get("duplex",True)),"price_bw":opt("price_bw"),"price_color":opt("price_color"),
            "enabled":bool(b.get("enabled",True))}
def _save_printers(new):
    if not any(p["enabled"] for p in new): raise ValueError("Keep at least one printer switched on.")
    store.kv_set("printers",new)
    with lock: printers[:]=new
@app.post("/api/admin/printers")
@admin_required
def save_printer():
    b=request.get_json(silent=True) or {}
    try:
        with lock: cur=[dict(p) for p in printers]
        old=next((p for p in cur if p["id"]==b.get("id")),None)
        if b.get("id") and not old: return jsonify(error="Printer not found."),404
        if not old and len(cur)>=10: raise ValueError("You can add up to 10 printers.")
        p=_printer_from(b,old)
        if any(x["label"].lower()==p["label"].lower() and x["id"]!=p["id"] for x in cur): raise ValueError("Another printer already uses that name.")
        new=[p if x["id"]==p["id"] else x for x in cur] if old else cur+[p]
        _save_printers(new)
    except ValueError as e: return jsonify(error=str(e)),400
    except Exception as e:
        logging.getLogger("app").exception("save failed"); return jsonify(error="Could not save: %s"%str(e)[:120]),500
    return jsonify(ok=True,printers=printers)
@app.post("/api/admin/printers/<pid>/delete")
@admin_required
def delete_printer(pid):
    try:
        with lock: new=[dict(p) for p in printers if p["id"]!=pid]
        if len(new)==len(printers): return jsonify(error="Printer not found."),404
        _save_printers(new)
    except ValueError as e: return jsonify(error=str(e)),400
    return jsonify(ok=True,printers=printers)
@app.post("/api/admin/login")
def login():
    if not rate_limit("login:"+request.remote_addr,8): return jsonify(error="Too many login attempts. Wait and retry."),429
    pin=(request.get_json(silent=True) or {}).get("pin","")
    if not ADMIN_PIN: return jsonify(error="Admin PIN is not configured on the server."),503
    if hmac.compare_digest(pin.encode(),ADMIN_PIN.encode()):
        csrf=session.get("_csrf"); session.clear(); session["_csrf"]=csrf or secrets.token_urlsafe(32); session["admin"]=True; session.permanent=True
        return jsonify(ok=True)
    time.sleep(.6); return jsonify(error="Wrong PIN."),401
@app.post("/api/admin/logout")
def logout(): session.pop("admin",None); return jsonify(ok=True)
@app.post("/api/admin/orders/<oid>/approve")
@admin_required
def approve(oid):
    with lock:
        j=jobs.get(oid)
        if not j or j["status"]!="PAYMENT_PENDING": return jsonify(error="Order not awaiting payment."),400
        j["payment"]="VERIFIED_BY_OWNER"; j["status"]="QUEUED"   # paid -> print agent picks it up
        queue_cv.notify_all()                                      # wake the waiting agent instantly
    return jsonify(ok=True)
@app.post("/api/admin/orders/<oid>/reject")
@admin_required
def reject(oid):
    with lock:
        j=jobs.pop(oid,None)
        if j: log_history(j,"REJECTED")
    return jsonify(ok=True)
@app.post("/api/admin/orders/<oid>/print")
@admin_required
def print_order(oid):
    """Re-queue after a failed print."""
    with lock:
        j=jobs.get(oid)
        if not j or j["status"] not in ("APPROVED","PRINT_ERROR"): return jsonify(error="Cannot print this order."),400
        if j["payment"]!="VERIFIED_BY_OWNER": return jsonify(error="Payment must be verified first."),403
        j["status"]="QUEUED"; j.pop("last_error",None); queue_cv.notify_all()
    return jsonify(ok=True)
def agent_required(fn):
    @wraps(fn)
    def wrapped(*a,**kw):
        auth=request.headers.get("Authorization","")
        if not AGENT_TOKEN or not hmac.compare_digest(auth.encode(),("Bearer "+AGENT_TOKEN).encode()): abort(401)
        return fn(*a,**kw)
    return wrapped
@app.get("/agent/ping")
@agent_required
def agent_ping():
    """Token / connectivity check (does not claim any job)."""
    last_agent_poll[0]=time.time(); return jsonify(ok=True)
@app.post("/agent/printers")
@agent_required
def agent_printers():
    """The print agent reports the printers installed on the shop PC (shown as suggestions in the admin panel)."""
    names=(request.get_json(silent=True) or {}).get("printers") or []
    detected_printers[:]=[str(n)[:120] for n in names[:50]]
    return jsonify(ok=True)
@app.get("/api/admin/orders")
def admin_orders():
    if not session.get("admin"): return jsonify(error="Not signed in"),401
    with lock: rows=[{k:v for k,v in j.items() if k not in ("data","created","claimed")}|{"age":int(time.time()-j["created"])} for j in jobs.values()]
    rows.sort(key=lambda x:x["id"],reverse=True)
    return jsonify(jobs=rows,total=len(rows),pending=sum(x["status"]=="PAYMENT_PENDING" for x in rows),
      revenue=sum(x["amount"] for x in rows),agent_online=time.time()-last_agent_poll[0]<20,
      claims=sum(bool(x.get("paid_claim") or x.get("cash")) and x["status"]=="PAYMENT_PENDING" for x in rows),cash=sum(bool(x.get("cash")) and x["status"]=="PAYMENT_PENDING" for x in rows),queued=sum(x["status"]=="QUEUED" for x in rows),printing=sum(x["status"]=="PRINTING" for x in rows),errors=sum(x["status"]=="PRINT_ERROR" for x in rows),
      today=_today_stats(),server_time=time.time(),shop=settings["shop"])
@app.get("/agent/next")
@agent_required
def agent_next():
    """Shop PC asks for work. With ?wait=N the request is held open (long-poll) until a paid job
    is queued, so printing starts the moment the owner approves instead of on the next poll."""
    try: wait=max(0.0,min(25.0,float(request.args.get("wait","0"))))
    except ValueError: wait=0.0
    end=time.time()+wait
    with lock:
        while True:
            now=time.time(); last_agent_poll[0]=now
            for j in sorted(jobs.values(),key=lambda x:x["created"]):
                stale=j["status"]=="PRINTING" and now-j.get("claimed",0)>180
                if (j["status"]=="QUEUED" or stale) and j["payment"]=="VERIFIED_BY_OWNER":
                    j["status"]="PRINTING"; j["claimed"]=now
                    return jsonify(id=j["id"],copies=j["copies"],pages=j["pages"],sides=j.get("sides","one"),color=j.get("color","color"),printer=j.get("printer_name",""))
            left=end-now
            if left<=0: return jsonify(id=None)
            queue_cv.wait(min(left,5))
@app.get("/agent/job/<oid>/pdf")
@agent_required
def agent_pdf(oid):
    with lock: j=jobs.get(oid)
    if not j or j["status"]!="PRINTING": abort(404)
    return send_file(io.BytesIO(j["data"]),mimetype="application/pdf",max_age=0)
@app.post("/agent/job/<oid>/done")
@agent_required
def agent_done(oid):
    body=request.get_json(silent=True) or {}
    with lock:
        j=jobs.get(oid)
        if not j: return jsonify(ok=True)
        if body.get("ok"): log_history(jobs.pop(oid),"PRINTED",str(body.get("note",""))[:200])
        else: j["status"]="PRINT_ERROR"; j["last_error"]=str(body.get("error",""))[:300]
    return jsonify(ok=True)
@app.get("/health")
def health(): return jsonify(status="ok")
@app.errorhandler(413)
def too_large(e): return jsonify(error=f"Upload exceeds {app.config['MAX_CONTENT_LENGTH']//(1024*1024)} MB."),413
def cleanup_worker():
    while True:
        time.sleep(30)
        now=time.time()
        with lock:
            for oid,j in list(jobs.items()):
                if expired(j,now):
                    jobs.pop(oid,None)

def keep_awake():
    """Render's free plan sleeps after ~15 min without visitors; the first visit then waits ~30 s.
    Pinging our own public URL every 10 minutes keeps the site (and the print queue) awake."""
    url=env("RENDER_EXTERNAL_URL","").rstrip("/")
    if not url or env("KEEP_AWAKE","1")!="1": return
    while True:
        time.sleep(600)
        try: urllib.request.urlopen(url+"/health",timeout=15).read()
        except Exception: pass
threading.Thread(target=cleanup_worker,daemon=True,name="ram-job-expiry").start()
threading.Thread(target=keep_awake,daemon=True,name="keep-awake").start()
if __name__=="__main__":
    app.run(host="127.0.0.1",port=8787,debug=False,threaded=True)
