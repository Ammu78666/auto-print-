import io, os, secrets, threading, time, logging, hmac
from functools import wraps
from urllib.parse import urlencode
from datetime import datetime
from flask import Flask, request, jsonify, render_template, session, redirect, send_file, abort
import fitz
from printer import print_pdf_from_memory
import qrcode
from PIL import Image

ROOT = os.path.dirname(os.path.abspath(__file__))
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(ROOT, ".env"))
except Exception:
    pass
def env(name, default): return os.environ.get(name, default)
app = Flask(__name__)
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
PRINTER_NAME=env("PRINTER_NAME","HP LaserJet Pro MFP 4101 4102 4103 4104 PCL-6 (V4) (Network)")
PRINTER_IP=env("PRINTER_IP","192.168.29.19")
# PRINT_MODE=local : print directly through Windows on this machine
# PRINT_MODE=agent : (Render) queue jobs; the shop PC's agent.py fetches and prints them
PRINT_MODE=env("PRINT_MODE","local")
AGENT_TOKEN=env("AGENT_TOKEN","")
MAX_PAGES=int(env("MAX_PAGES","100"))
JOB_TTL=int(env("JOB_TTL_SECONDS","3600"))
jobs={}; lock=threading.RLock(); attempts={}
logging.getLogger("werkzeug").setLevel(logging.ERROR)

def csrf_token():
    if "_csrf" not in session: session["_csrf"]=secrets.token_urlsafe(32)
    return session["_csrf"]
@app.context_processor
def inject_csrf(): return {"csrf":csrf_token}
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
            if now-j["created"] > JOB_TTL: jobs.pop(oid,None)
@app.after_request
def headers(r):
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
        if not session.get("admin"): return redirect("/admin")
        return fn(*a,**kw)
    return wrapped

@app.get("/")
def home(): return render_template("customer.html", shop=SHOP_NAME, upi=UPI_ID)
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
                np.show_pdf_page(dest,doc,page.number,keep_proportion=True)
            doc.close(); raw=out.tobytes(garbage=4,deflate=True); out.close()
            check=fitz.open(stream=raw,filetype="pdf"); pages=len(check); check.close(); file_type="PDF"
        else:
            if len(uploads)>MAX_PAGES: raise ValueError("Too many photos. The page limit is %d."%MAX_PAGES)
            out=fitz.open()
            for f in uploads:
                name=(f.filename or "").lower()
                if not name.endswith((".png",".jpg",".jpeg")): raise ValueError("Supported photo formats: PNG, JPG and JPEG.")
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
            raw=out.tobytes(garbage=4,deflate=True); pages=len(out); out.close(); file_type="IMAGE"
        if len(raw)>60*1024*1024: raise ValueError("Processed document is too large.")
    except Exception as e:
        return jsonify(error=str(e) if isinstance(e,ValueError) else "Invalid, damaged, encrypted or unsupported document."),400
    try: copies=int(request.form.get("copies","1"))
    except ValueError: copies=0
    if not 1<=copies<=10: return jsonify(error="Copies must be between 1 and 10."),400
    oid=secrets.token_hex(4).upper(); amount=round(pages*copies*PRICE_PER_PAGE,2)
    with lock: jobs[oid]={"id":oid,"data":raw,"pages":pages,"copies":copies,"amount":amount,"status":"PAYMENT_PENDING","payment":"UNVERIFIED","created":time.time(),"file_type":file_type,"settings":request.form.get("settings","A4, fit")}
    return jsonify(order_id=oid,pages=pages,copies=copies,amount=amount,upi_id=UPI_ID)
@app.get("/api/orders/<oid>/qr")
def qr(oid):
    with lock: j=jobs.get(oid)
    if not j:return "Order expired",404
    uri="upi://pay?"+urlencode({"pa":UPI_ID,"pn":SHOP_NAME,"am":f'{j["amount"]:.2f}',"cu":"INR","tn":f"PRINT_{oid}"})
    im=qrcode.make(uri); b=io.BytesIO(); im.save(b,format="PNG"); b.seek(0)
    return send_file(b,mimetype="image/png",max_age=0)
@app.get("/admin")
def admin():
    with lock: rows=[{k:v for k,v in j.items() if k!="data" and k!="created"}|{"age":int(time.time()-j["created"])} for j in jobs.values()]
    rows.sort(key=lambda x:x["id"],reverse=True)
    return render_template("admin.html",logged=bool(session.get("admin")),jobs=rows,total=len(rows),
      pending=sum(x["status"]=="PAYMENT_PENDING" for x in rows),printed=0,
      revenue=sum(x["amount"] for x in rows),printer=PRINTER_NAME)
@app.post("/admin/login")
def login():
    if not rate_limit("login:"+request.remote_addr,8): return "Too many login attempts. Wait and retry.",429
    pin=request.form.get("pin","")
    if not ADMIN_PIN or ADMIN_PIN=="CHANGE-THIS-PIN-NOW": return "Admin PIN is not configured. Run setup.cmd and set a private PIN.",503
    if hmac.compare_digest(pin,ADMIN_PIN):
        session.clear(); session["admin"]=True; session.permanent=True
    else: time.sleep(.6)
    return redirect("/admin")
@app.post("/admin/logout")
@admin_required
def logout(): session.clear(); return redirect("/admin")
@app.post("/admin/approve/<oid>")
@admin_required
def approve(oid):
    with lock:
        j=jobs.get(oid)
        if not j or j["status"]!="PAYMENT_PENDING": return redirect("/admin")
        j["payment"]="VERIFIED_BY_OWNER"; j["status"]="QUEUED" if PRINT_MODE=="agent" else "APPROVED"
    return redirect("/admin")
@app.post("/admin/reject/<oid>")
@admin_required
def reject(oid):
    with lock: jobs.pop(oid,None)
    return redirect("/admin")
@app.post("/admin/print/<oid>")
@admin_required
def print_order(oid):
    with lock:
        j=jobs.get(oid)
        if not j or j["status"] not in ("APPROVED","PRINT_ERROR"): return redirect("/admin")
        if j["payment"]!="VERIFIED_BY_OWNER": return "Payment must be verified by the owner first.",403
        if PRINT_MODE=="agent":
            j["status"]="QUEUED"; j.pop("last_error",None); return redirect("/admin")
        j["status"]="PRINTING"; raw=j["data"]; copies=j["copies"]
    try: print_pdf_from_memory(raw,copies)
    except Exception as e:
        with lock:
            if oid in jobs: jobs[oid]["status"]="PRINT_ERROR"; jobs[oid]["last_error"]=str(e)[:300]
        return ("Printing failed. The job is retained temporarily for retry. Check Windows printer queue and connection.",500)
    with lock: jobs.pop(oid,None)
    return redirect("/admin")

def agent_required(fn):
    @wraps(fn)
    def wrapped(*a,**kw):
        auth=request.headers.get("Authorization","")
        if not AGENT_TOKEN or not hmac.compare_digest(auth,"Bearer "+AGENT_TOKEN): abort(401)
        return fn(*a,**kw)
    return wrapped
@app.get("/agent/next")
@agent_required
def agent_next():
    """Shop PC polls here. Returns one paid job and marks it PRINTING (claimed)."""
    now=time.time()
    with lock:
        for j in sorted(jobs.values(),key=lambda x:x["created"]):
            stale=j["status"]=="PRINTING" and now-j.get("claimed",0)>180
            if (j["status"]=="QUEUED" or stale) and j["payment"]=="VERIFIED_BY_OWNER":
                j["status"]="PRINTING"; j["claimed"]=now
                return jsonify(id=j["id"],copies=j["copies"],pages=j["pages"])
    return jsonify(id=None)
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
        if body.get("ok"): jobs.pop(oid,None)
        else: j["status"]="PRINT_ERROR"; j["last_error"]=str(body.get("error",""))[:300]
    return jsonify(ok=True)
@app.get("/health")
def health(): return jsonify(status="ok",mode=PRINT_MODE,windows=os.name=="nt")
@app.errorhandler(413)
def too_large(e): return jsonify(error=f"Upload exceeds {app.config['MAX_CONTENT_LENGTH']//(1024*1024)} MB."),413
def cleanup_worker():
    while True:
        time.sleep(30)
        now=time.time()
        with lock:
            for oid,j in list(jobs.items()):
                if now-j["created"] > JOB_TTL:
                    jobs.pop(oid,None)

threading.Thread(target=cleanup_worker,daemon=True,name="ram-job-expiry").start()
if __name__=="__main__":
    app.run(host="127.0.0.1",port=8787,debug=False,threaded=True)
