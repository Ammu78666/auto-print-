import io, os, json, secrets, threading, time, logging, hmac
from functools import wraps
from urllib.parse import urlencode, quote
from datetime import datetime
from flask import Flask, request, jsonify, session, send_file, abort, send_from_directory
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
UPI_ID=env("UPI_ID","9346808926-7@ybl")
SHOP_NAME=env("SHOP_NAME","My Print Shop")
ADMIN_PIN=env("ADMIN_PIN","")
PRICE_PER_PAGE=float(env("PRICE_PER_PAGE","2"))
AGENT_TOKEN=env("AGENT_TOKEN","")
MAX_PAGES=int(env("MAX_PAGES","100"))
JOB_TTL=int(env("JOB_TTL_SECONDS","3600"))              # unpaid orders
# UPI deep links (phonepe://, upi://) are declined by PhonePe/GPay for shop (merchant) UPI IDs unless they come from a
# payment gateway, so they are OFF by default. Set ENABLE_UPI_LINKS=1 only if your UPI ID accepts them.
ENABLE_UPI_LINKS=env("ENABLE_UPI_LINKS","0")=="1"
PAID_JOB_TTL=int(env("PAID_JOB_TTL_SECONDS","86400"))   # paid orders wait longer for the print agent
HISTORY_FILE=env("HISTORY_FILE",os.path.join(ROOT,"data","history.json"))
def expired(j,now): return now-j["created"]>(PAID_JOB_TTL if j["payment"]=="VERIFIED_BY_OWNER" else JOB_TTL)
jobs={}; lock=threading.RLock(); queue_cv=threading.Condition(lock); attempts={}; last_agent_poll=[0.0]
history=[]   # finished orders (metadata only, never document data)
TZ_MIN=int(env("TZ_OFFSET_MINUTES","330"))   # shop timezone (default IST)
def local_day(ts): return int((ts+TZ_MIN*60)//86400)
def _load_history():
    try:
        with open(HISTORY_FILE,encoding="utf-8") as f: history.extend(json.load(f)[:500])
    except Exception: pass
def _save_history():
    try:
        os.makedirs(os.path.dirname(HISTORY_FILE),exist_ok=True)
        tmp=HISTORY_FILE+".tmp"
        with open(tmp,"w",encoding="utf-8") as f: json.dump(history[:500],f)
        os.replace(tmp,HISTORY_FILE)
    except Exception: pass   # read-only disk: history stays in memory
_load_history()
def log_history(j,result,note=""):
    with lock:
        history.insert(0,{"id":j["id"],"pages":j["pages"],"copies":j["copies"],"amount":j["amount"],"file_type":j["file_type"],
            "sides":j.get("sides","one"),"color":j.get("color","color"),"result":result,"note":note,"at":time.time()})
        del history[500:]
        _save_history()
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
        r.headers["Cache-Control"]="no-cache"            # revalidate via ETag -> instant 304 when unchanged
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

@app.get("/")
def home(): return send_from_directory(FRONTEND,"index.html")
@app.get("/admin")
def admin_page(): return send_from_directory(FRONTEND,"admin.html")
@app.get("/css/<path:p>")
def css(p): return send_from_directory(os.path.join(FRONTEND,"css"),p)
@app.get("/js/<path:p>")
def js(p): return send_from_directory(os.path.join(FRONTEND,"js"),p)
def pay_links(j):
    """UPI deep links with the amount pre-filled: the customer only has to enter their UPI PIN."""
    q=urlencode({"pa":UPI_ID,"pn":SHOP_NAME,"am":f'{j["amount"]:.2f}',"cu":"INR","tn":f'PRINT_{j["id"]}'},quote_via=quote)
    return {"upi":"upi://pay?"+q,"phonepe":"phonepe://pay?"+q,"gpay":"tez://upi/pay?"+q,"paytm":"paytmmp://pay?"+q}
@app.get("/api/config")
def api_config(): return jsonify(price=PRICE_PER_PAGE,shop=SHOP_NAME,max_pages=MAX_PAGES)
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
    try: copies=int(request.form.get("copies","1"))
    except ValueError: copies=0
    if not 1<=copies<=10: return jsonify(error="Copies must be between 1 and 10."),400
    oid=secrets.token_hex(4).upper(); amount=round(pages*copies*PRICE_PER_PAGE,2)
    with lock: job=jobs[oid]={"id":oid,"data":raw,"pages":pages,"copies":copies,"amount":amount,"status":"PAYMENT_PENDING","payment":"UNVERIFIED","created":time.time(),"file_type":file_type,"sides":sides,"color":color,
      "settings":"A4 %s · %s · %s"%(request.form.get("orientation","auto") if request.form.get("orientation") in ("portrait","landscape") else "auto","two-sided" if sides=="two" else "one-sided","black & white" if color=="bw" else "colour")}
    return jsonify(order_id=oid,pages=pages,copies=copies,amount=amount,upi_id=UPI_ID,sides=sides,color=color,pay=pay_links(job),links=ENABLE_UPI_LINKS)
@app.post("/api/orders/<oid>/paid")
def order_paid(oid):
    """Customer taps 'I've paid'. This only alerts the owner; the owner still verifies the credit and approves."""
    if not rate_limit("paid:"+request.remote_addr,30): return jsonify(error="Slow down."),429
    with lock:
        j=jobs.get(oid)
        if not j: return jsonify(error="Order expired."),404
        if j["status"]=="PAYMENT_PENDING": j["paid_claim"]=True
    return jsonify(ok=True)
@app.get("/api/orders/<oid>/status")
def order_status(oid):
    """Public, minimal: lets the customer see progress. Reveals only a status word."""
    if not rate_limit("status:"+request.remote_addr,120): return jsonify(error="Slow down."),429
    with lock:
        j=jobs.get(oid)
        if j: return jsonify(status={"PAYMENT_PENDING":"WAITING_PAYMENT","QUEUED":"QUEUED","APPROVED":"QUEUED","PRINTING":"PRINTING","PRINT_ERROR":"QUEUED"}.get(j["status"],"QUEUED"))
        h=next((x for x in history if x["id"]==oid),None)
    if h: return jsonify(status="PRINTED" if h["result"]=="PRINTED" else "REJECTED")
    return jsonify(status="EXPIRED")
@app.get("/api/orders/<oid>/qr")
def qr(oid):
    with lock: j=jobs.get(oid)
    if not j:return "Order expired",404
    uri=pay_links(j)["upi"]
    im=qrcode.make(uri); b=io.BytesIO(); im.save(b,format="PNG"); b.seek(0)
    dl=request.args.get("download")=="1"
    return send_file(b,mimetype="image/png",max_age=0,as_attachment=dl,download_name=f"pay-{oid}.png")
def _today_stats():
    d=local_day(time.time())
    with lock: h=[x for x in history if local_day(x["at"])==d]
    pr=[x for x in h if x["result"]=="PRINTED"]
    return {"printed":len(pr),"pages":sum(x["pages"]*x["copies"] for x in pr),"revenue":round(sum(x["amount"] for x in pr),2),"rejected":sum(x["result"]=="REJECTED" for x in h)}
@app.get("/api/admin/orders")
def admin_orders():
    if not session.get("admin"): return jsonify(error="Not signed in"),401
    with lock: rows=[{k:v for k,v in j.items() if k not in ("data","created","claimed")}|{"age":int(time.time()-j["created"])} for j in jobs.values()]
    rows.sort(key=lambda x:x["id"],reverse=True)
    return jsonify(jobs=rows,total=len(rows),pending=sum(x["status"]=="PAYMENT_PENDING" for x in rows),
      revenue=sum(x["amount"] for x in rows),agent_online=time.time()-last_agent_poll[0]<20,
      claims=sum(bool(x.get("paid_claim")) and x["status"]=="PAYMENT_PENDING" for x in rows),queued=sum(x["status"]=="QUEUED" for x in rows),printing=sum(x["status"]=="PRINTING" for x in rows),errors=sum(x["status"]=="PRINT_ERROR" for x in rows),
      today=_today_stats(),history=history[:500],server_time=time.time())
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
                    return jsonify(id=j["id"],copies=j["copies"],pages=j["pages"],sides=j.get("sides","one"),color=j.get("color","color"))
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

threading.Thread(target=cleanup_worker,daemon=True,name="ram-job-expiry").start()
if __name__=="__main__":
    app.run(host="127.0.0.1",port=8787,debug=False,threaded=True)
