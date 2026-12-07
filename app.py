import os, sqlite3, secrets, hashlib, hmac, base64
from contextlib import contextmanager
from fastapi import FastAPI, Request, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from starlette.middleware.sessions import SessionMiddleware
from cryptography.fernet import Fernet, InvalidToken
import httpx

DB_PATH = os.getenv('DATABASE_PATH', 'jarvis.db')
SESSION_SECRET = os.getenv('SESSION_SECRET')
ENCRYPTION_SECRET = os.getenv('ENCRYPTION_SECRET')
if not SESSION_SECRET or not ENCRYPTION_SECRET:
    raise RuntimeError('Set SESSION_SECRET and ENCRYPTION_SECRET environment variables.')
fernet_key = base64.urlsafe_b64encode(hashlib.sha256(ENCRYPTION_SECRET.encode()).digest())
fernet = Fernet(fernet_key)
app = FastAPI(title='JARVIS Gemini Website')
app.add_middleware(SessionMiddleware, secret_key=SESSION_SECRET, https_only=True, same_site='lax')

@contextmanager
def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()

def init_db():
    with db() as c:
        c.execute('CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, salt TEXT NOT NULL, password_hash TEXT NOT NULL, api_key TEXT)')
        c.execute('CREATE TABLE IF NOT EXISTS chats (id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, role TEXT NOT NULL, content TEXT NOT NULL, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)')
        c.commit()
init_db()

def pw_hash(password, salt):
    return hashlib.pbkdf2_hmac('sha256', password.encode(), salt, 310000).hex()

def current_user(request):
    uid = request.session.get('uid')
    if not uid:
        return None
    with db() as c:
        return c.execute('SELECT * FROM users WHERE id=?', (uid,)).fetchone()

def esc(s):
    return str(s).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;').replace("'", '&#39;')

def page(title, body, user=None):
    nav = (f'<span class="muted">Signed in as {esc(user["username"])}</span> <a href="/settings">Settings</a> <a href="/logout">Log out</a>' if user else '<a href="/login">Log in</a> <a href="/register">Create account</a>')
    html = f'''<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1"><title>{title} | JARVIS</title><style>
    :root{{color-scheme:dark}}*{{box-sizing:border-box}}body{{margin:0;background:#070d18;color:#e6f1ff;font:16px system-ui}}
    header{{display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;padding:18px 5%;border-bottom:1px solid #19304a}}
    a{{color:#69d8ff;margin-left:12px}}main{{max-width:900px;margin:30px auto;padding:0 16px}}
    .card{{background:#0d1727;border:1px solid #203954;border-radius:16px;padding:22px;margin:14px 0}}
    input,textarea,button{{width:100%;padding:12px;margin:8px 0;border-radius:9px;border:1px solid #29445e;background:#08111e;color:#fff}}
    button{{background:#087fa8;border:0;font-weight:700;cursor:pointer}}.muted{{color:#91a9c1}}.msg{{white-space:pre-wrap;border-radius:10px;padding:12px;margin:10px 0;background:#132238}}
    .user{{border-left:3px solid #4cbcff}}.assistant{{border-left:3px solid #43e0bd}}h1{{color:#8ce6ff;letter-spacing:3px}}
    </style></head><body><header><strong>◈ J.A.R.V.I.S.</strong><nav>{nav}</nav></header><main>{body}</main></body></html>'''
    return HTMLResponse(html)

def require_user(request):
    u = current_user(request)
    if not u:
        raise HTTPException(401, 'Please log in.')
    return u

@app.get('/', response_class=HTMLResponse)
def home(request: Request):
    u = current_user(request)
    if not u:
        body = '<section class="card"><h1>JARVIS</h1><p>Your personal Gemini-powered assistant. Each account uses its own Gemini API key.</p><a href="/register">Create account</a> or <a href="/login">log in</a>.</section>'
        return page('Welcome', body)
    with db() as c:
        rows = c.execute('SELECT role,content FROM chats WHERE user_id=? ORDER BY id DESC LIMIT 30', (u['id'],)).fetchall()
    rows = list(reversed(rows))
    history = ''.join(f'<div class="msg {esc(r["role"])}"><b>{esc(r["role"].title())}</b><br>{esc(r["content"])}</div>' for r in rows)
    form = '''<div class="card"><form id="chat"><textarea id="prompt" rows="3" placeholder="What can I help you with?" required></textarea><button>Send to JARVIS</button></form><p id="status" class="muted"></p></div>
    <script>document.getElementById('chat').addEventListener('submit',async e=>{e.preventDefault();let p=document.getElementById('prompt'),s=document.getElementById('status');s.textContent='JARVIS is thinking…';let r=await fetch('/api/chat',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({message:p.value})});let d=await r.json();if(!r.ok){s.textContent=d.detail||'Request failed';return;}p.value='';location.reload();});</script>'''
    return page('Command', '<h1>COMMAND CENTER</h1><p class="muted">Gemini-backed personal assistant</p>' + history + form, u)

@app.get('/register', response_class=HTMLResponse)
def register_form():
    return page('Register', '<div class="card"><h2>Create account</h2><form method="post"><input name="username" placeholder="Username" minlength="3" maxlength="40" required><input type="password" name="password" placeholder="Password (12+ characters)" minlength="12" required><button>Create account</button></form></div>')

@app.post('/register')
def register(request: Request, username: str = Form(...), password: str = Form(...)):
    username = username.strip()
    if len(username) < 3 or len(username) > 40 or len(password) < 12:
        return page('Registration', '<div class="card">Use a username 3–40 characters and a password of at least 12 characters.</div>')
    salt = secrets.token_bytes(16)
    try:
        with db() as c:
            cur = c.execute('INSERT INTO users(username,salt,password_hash) VALUES(?,?,?)', (username, base64.b64encode(salt).decode(), pw_hash(password, salt)))
            c.commit()
            uid = cur.lastrowid
    except sqlite3.IntegrityError:
        return page('Registration', '<div class="card">Username already exists. <a href="/register">Try again</a>.</div>')
    request.session['uid'] = uid
    return RedirectResponse('/settings', status_code=303)

@app.get('/login', response_class=HTMLResponse)
def login_form():
    return page('Log in', '<div class="card"><h2>Log in</h2><form method="post"><input name="username" placeholder="Username" required><input type="password" name="password" placeholder="Password" required><button>Log in</button></form></div>')

@app.post('/login')
def login(request: Request, username: str = Form(...), password: str = Form(...)):
    with db() as c:
        u = c.execute('SELECT * FROM users WHERE username=?', (username.strip(),)).fetchone()
    if not u or not hmac.compare_digest(pw_hash(password, base64.b64decode(u['salt'])), u['password_hash']):
        return page('Log in', '<div class="card">Login details did not match. <a href="/login">Try again</a>.</div>')
    request.session.clear()
    request.session['uid'] = u['id']
    return RedirectResponse('/' if u['api_key'] else '/settings', status_code=303)

@app.get('/logout')
def logout(request: Request):
    request.session.clear()
    return RedirectResponse('/', status_code=303)

@app.get('/settings', response_class=HTMLResponse)
def settings(request: Request):
    u = current_user(request)
    if not u:
        return RedirectResponse('/login', status_code=303)
    status = 'API key saved.' if u['api_key'] else 'Add your own Gemini API key to start chatting.'
    body = f'''<div class="card"><h2>Gemini API settings</h2><p>{status}</p><form method="post"><input type="password" name="api_key" placeholder="Paste Gemini API key" autocomplete="off" required><button>Save key</button></form><form method="post" action="/settings/remove"><button>Remove saved key</button></form><p class="muted">Create a key in Google AI Studio. Your key is encrypted in storage.</p></div>'''
    return page('Settings', body, u)

@app.post('/settings')
def save_key(request: Request, api_key: str = Form(...)):
    u = require_user(request)
    encrypted = fernet.encrypt(api_key.strip().encode()).decode()
    with db() as c:
        c.execute('UPDATE users SET api_key=? WHERE id=?', (encrypted, u['id']))
        c.commit()
    return RedirectResponse('/', status_code=303)

@app.post('/settings/remove')
def remove_key(request: Request):
    u = require_user(request)
    with db() as c:
        c.execute('UPDATE users SET api_key=NULL WHERE id=?', (u['id'],))
        c.commit()
    return RedirectResponse('/settings', status_code=303)

@app.post('/api/chat')
async def chat(request: Request):
    u = require_user(request)
    if not u['api_key']:
        return JSONResponse({'detail': 'Add your Gemini API key in Settings.'}, status_code=400)
    try:
        key = fernet.decrypt(u['api_key'].encode()).decode()
    except InvalidToken:
        return JSONResponse({'detail': 'Saved key could not be decrypted. Replace it in Settings.'}, status_code=400)
    data = await request.json()
    message = str(data.get('message', '')).strip()
    if not message or len(message) > 12000:
        return JSONResponse({'detail': 'Message must be 1–12,000 characters.'}, status_code=400)
    with db() as c:
        history = c.execute('SELECT role,content FROM chats WHERE user_id=? ORDER BY id DESC LIMIT 12', (u['id'],)).fetchall()
    contents = [{'role': 'user' if r['role'] == 'user' else 'model', 'parts': [{'text': r['content']}]} for r in reversed(history)]
    contents.append({'role': 'user', 'parts': [{'text': message}]})
    url = 'https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent'
    try:
        async with httpx.AsyncClient(timeout=60) as client:
            response = await client.post(url, headers={'x-goog-api-key': key}, json={'systemInstruction': {'parts': [{'text': 'You are JARVIS, a composed, helpful, precise AI assistant with subtle British cadence.'}]}, 'contents': contents})
        payload = response.json()
        if response.status_code >= 400:
            detail = payload.get('error', {}).get('message', 'Gemini request failed.')
            return JSONResponse({'detail': detail}, status_code=400)
        answer = payload['candidates'][0]['content']['parts'][0]['text']
    except Exception:
        return JSONResponse({'detail': 'Could not reach Gemini. Check your key and try again.'}, status_code=502)
    with db() as c:
        c.execute('INSERT INTO chats(user_id,role,content) VALUES(?,?,?)', (u['id'], 'user', message))
        c.execute('INSERT INTO chats(user_id,role,content) VALUES(?,?,?)', (u['id'], 'assistant', answer))
        c.commit()
    return {'reply': answer}
