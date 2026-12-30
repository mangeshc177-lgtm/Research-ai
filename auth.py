import os, json, hmac, hashlib, base64, urllib.parse, urllib.request, html
from fastapi import APIRouter, Request, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse

router = APIRouter()
CID = os.environ.get("GOOGLE_CLIENT_ID", "")
CSECRET = os.environ.get("GOOGLE_CLIENT_SECRET", "")
ADMIN = os.environ.get("ADMIN_EMAIL", "").strip().lower()
SECRET = os.environ.get("SESSION_SECRET", "change-me").encode()
SB = os.environ.get("SUPABASE_URL", "").rstrip("/")
SBKEY = os.environ.get("SUPABASE_SERVICE_KEY", "")
REDIRECT = "https://research-ai-vlk7.onrender.com/auth/google/callback"

def sb(method, path, body=None):
    req = urllib.request.Request(SB + "/rest/v1/" + path, method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"apikey": SBKEY, "Authorization": "Bearer " + SBKEY,
                 "Content-Type": "application/json", "Prefer": "return=representation"})
    with urllib.request.urlopen(req) as r:
        data = r.read()
        return json.loads(data) if data else []

def find(email):
    rows = sb("GET", "access_requests?email=eq." + urllib.parse.quote(email) + "&select=*")
    return rows[0] if rows else None

def make_cookie(email, name):
    raw = base64.urlsafe_b64encode(json.dumps({"email": email, "name": name}).encode()).decode()
    sig = hmac.new(SECRET, raw.encode(), hashlib.sha256).hexdigest()
    return raw + "." + sig

def current_user(request: Request):
    val = request.cookies.get("session", "")
    if "." not in val:
        return None
    raw, sig = val.rsplit(".", 1)
    if not hmac.compare_digest(sig, hmac.new(SECRET, raw.encode(), hashlib.sha256).hexdigest()):
        return None
    try:
        return json.loads(base64.urlsafe_b64decode(raw.encode()))
    except Exception:
        return None

def require_user(request: Request):
    user = current_user(request)
    if not user:
        raise HTTPException(status_code=401, detail="Login required")
    return user

PAGE = """<!doctype html><html><head><meta name=viewport content='width=device-width,initial-scale=1'>
<title>Diamond AI Agent</title><style>body{font-family:sans-serif;background:#0f172a;color:#fff;display:flex;justify-content:center;padding:40px 16px}
.box{background:#1e293b;padding:28px;border-radius:16px;max-width:380px;width:100%}input,button{width:100%;padding:12px;margin:8px 0;border-radius:10px;border:0;box-sizing:border-box}
button{background:#2563eb;color:#fff;font-weight:bold;cursor:pointer}a{color:#93c5fd}.msg{color:#fbbf24}</style></head>
<body><div class=box>{body}</div></body></html>"""

@router.get("/login", response_class=HTMLResponse)
async def login(msg: str = ""):
    body = f"""<h2>Diamond AI Agent</h2><p class=msg>{html.escape(msg)}</p>
    <a href='/auth/google'><button>Login with Google</button></a>
    <hr><h3>New Learner? Request Access</h3>
    <div style="text-align:left;background:#0f172a;color:#ffffff;padding:12px;border-radius:10px;margin:12px 0;line-height:1.5;">
    <b>New here? Follow these 3 steps:</b><br><br>
    1. Fill your name and Gmail and tap <b>Send Request</b><br>
    2. Wait for Sir's approval<br>
    3. After approval, tap <b>Login with Google</b> with the same Gmail
    </div>
    <form method=post action='/request-access'>
    <input name=name placeholder='Your Name' required>
    <input name=email type=email placeholder='Gmail' required>
    <button>Send Request</button></form>"""
    return PAGE.replace("{body}", body)

@router.post("/request-access")
async def request_access(name: str = Form(...), email: str = Form(...)):
    email = email.strip().lower()
    if not find(email):
        sb("POST", "access_requests", {"name": name.strip(), "email": email, "status": "Pending"})
    return RedirectResponse("/login?msg=Request+sent.+Please+log+in+after+approval.", status_code=303)

@router.get("/auth/google")
async def google_login():
    q = urllib.parse.urlencode({"client_id": CID, "redirect_uri": REDIRECT,
        "response_type": "code", "scope": "openid email profile", "prompt": "select_account"})
    return RedirectResponse("https://accounts.google.com/o/oauth2/v2/auth?" + q)

@router.get("/auth/google/callback")
async def google_callback(code: str = ""):
    data = urllib.parse.urlencode({"code": code, "client_id": CID, "client_secret": CSECRET,
        "redirect_uri": REDIRECT, "grant_type": "authorization_code"}).encode()
    with urllib.request.urlopen(urllib.request.Request("https://oauth2.googleapis.com/token", data=data)) as r:
        token = json.loads(r.read())["access_token"]
    req = urllib.request.Request("https://www.googleapis.com/oauth2/v3/userinfo",
        headers={"Authorization": "Bearer " + token})
    with urllib.request.urlopen(req) as r:
        info = json.loads(r.read())
    email, name = info["email"].lower(), info.get("name", "")
    if email != ADMIN:
        row = find(email)
        if not row:
            sb("POST", "access_requests", {"name": name, "email": email, "status": "Pending"})
            row = {"status": "Pending"}
        if str(row.get("status", "")).strip().lower() != "approved":
            return RedirectResponse("/login?msg=Your+request+is+pending.+Please+log+in+after+approval.")
    resp = RedirectResponse("/")
    resp.set_cookie("session", make_cookie(email, name), httponly=True, secure=True, samesite="lax", max_age=60*60*24*30)
    return resp

@router.get("/logout")
async def logout():
    resp = RedirectResponse("/login")
    resp.delete_cookie("session")
    return resp

@router.get("/admin", response_class=HTMLResponse)
async def admin(request: Request):
    user = current_user(request)
    if not user or user["email"] != ADMIN:
        return RedirectResponse("/login")
    rows = sb("GET", "access_requests?select=*&order=created_at.desc")
    items = ""
    for r in rows:
        name = html.escape(str(r.get("name", "")))
        email = html.escape(str(r.get("email", "")))
        status = html.escape(str(r.get("status", "Pending")))
        items += f"""<p><b>{name}</b><br>{email}<br>Status: {status}</p>
        <form method=post action='/admin/set'>
        <input type=hidden name=email value='{email}'>
        <button name=status value=Approved>Approve</button>
        <button name=status value=Rejected>Reject</button></form><hr>"""
    body = "<a href='/' style='color:#93c5fd;text-decoration:none;font-weight:600;'>← Back to Home</a><h2>Access Requests</h2><p>After approval, ask the learner to log in with the same Gmail.</p>" + (items or "<p>No pending requests.</p>")
    return PAGE.replace("{body}", body)

@router.post("/admin/set")
async def admin_set(request: Request, email: str = Form(...), status: str = Form(...)):
    user = current_user(request)
    if not user or user["email"] != ADMIN:
        raise HTTPException(status_code=403)
    if status not in ("Approved", "Rejected"):
        raise HTTPException(status_code=400)
    sb("PATCH", "access_requests?email=eq." + urllib.parse.quote(email.strip().lower()), {"status": status})
    return RedirectResponse("/admin", status_code=303)

@router.get("/privacy", response_class=HTMLResponse)
async def privacy():
    return PAGE.replace("{body}", "<h2>Privacy Policy</h2><p>Diamond AI Agent requests your name and email only for login purposes.</p>")

@router.get("/terms", response_class=HTMLResponse)
async def terms():
    return PAGE.replace("{body}", "<h2>Terms</h2><p>This app is only for approved learners.</p>")
