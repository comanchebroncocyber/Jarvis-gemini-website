"""J.A.R.V.I.S. backend: accounts, encrypted Gemini API keys, per-user chat history."""
import base64
import hashlib
import hmac
import os
import secrets
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

import httpx
from cryptography.fernet import Fernet, InvalidToken
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
DB_PATH = Path(os.getenv("DATABASE_PATH", BASE_DIR / "data" / "jarvis.db"))
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
SESSION_DAYS = 14
CONTEXT_MESSAGES = 20
PBKDF2_ITERATIONS = 200_000

APP_SECRET = os.getenv("APP_SECRET", "")
if len(APP_SECRET) < 16:
    raise RuntimeError("APP_SECRET must be set to at least 16 characters. See README.md.")

# Derive a valid Fernet key from APP_SECRET. Gemini keys are encrypted with it.
fernet = Fernet(base64.urlsafe_b64encode(hashlib.sha256(APP_SECRET.encode()).digest()))

DB_PATH.parent.mkdir(parents=True, exist_ok=True)

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    created_at REAL NOT NULL,
    gemini_key_enc TEXT,
    voice_enabled INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL,
    expires_at REAL NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS conversations (
    id TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL,
    title TEXT NOT NULL,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id TEXT NOT NULL,
    user_id INTEGER NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    created_at REAL NOT NULL,
    FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_messages_conv ON messages(conversation_id, id);
CREATE INDEX IF NOT EXISTS idx_conv_user ON conversations(user_id, updated_at);
"""

SYSTEM_PROMPT = (
    "You are J.A.R.V.I.S., a calm, intelligent, professional AI assistant with a subtly British manner. "
    "You are technically capable, polite and proactive, and you address the user as 'sir' naturally, "
    "without overdoing it. Keep spoken-style answers concise and clear, because replies may be read aloud. "
    "Avoid markdown symbols such as asterisks and headings unless the user asks for formatted output."
)


@contextmanager
def db():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db():
    with db() as c:
        c.executescript(SCHEMA)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PBKDF2_ITERATIONS)
    return f"{salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    salt_hex, digest_hex = stored.split("$")
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt_hex), PBKDF2_ITERATIONS)
    return hmac.compare_digest(digest.hex(), digest_hex)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(conn, user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    conn.execute(
        "INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (?, ?, ?)",
        (hash_token(token), user_id, time.time() + SESSION_DAYS * 86400),
    )
    return token


def current_user(authorization: str | None = Header(default=None)) -> dict:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "Please sign in.")
    token = authorization[7:].strip()
    with db() as c:
        row = c.execute(
            """SELECT u.* FROM sessions s JOIN users u ON u.id = s.user_id
               WHERE s.token_hash = ? AND s.expires_at > ?""",
            (hash_token(token), time.time()),
        ).fetchone()
    if not row:
        raise HTTPException(401, "Your session has expired. Please sign in again.")
    return dict(row)


def owned_conversation(conn, conversation_id: str, user_id: int):
    row = conn.execute(
        "SELECT id, title FROM conversations WHERE id = ? AND user_id = ?",
        (conversation_id, user_id),
    ).fetchone()
    if not row:
        raise HTTPException(404, "Conversation not found.")
    return row


class Credentials(BaseModel):
    username: str = Field(min_length=3, max_length=32, pattern=r"^[A-Za-z0-9_.-]+$")
    password: str = Field(min_length=8, max_length=128)


class SettingsUpdate(BaseModel):
    gemini_api_key: str | None = Field(default=None, max_length=256)
    voice_enabled: bool | None = None


class ChatIn(BaseModel):
    conversation_id: str = Field(min_length=8, max_length=64)
    message: str = Field(min_length=1, max_length=4000)


app = FastAPI(title="J.A.R.V.I.S.", version="1.0.0")


@app.get("/api/health")
def health():
    return {"status": "online"}


# ---------- Authentication ----------

@app.post("/api/auth/register")
def register(body: Credentials):
    username = body.username.lower()
    with db() as c:
        if c.execute("SELECT 1 FROM users WHERE username = ?", (username,)).fetchone():
            raise HTTPException(409, "That username is already taken.")
        cur = c.execute(
            "INSERT INTO users (username, password_hash, created_at) VALUES (?, ?, ?)",
            (username, hash_password(body.password), time.time()),
        )
        token = create_session(c, cur.lastrowid)
    return {"token": token}


@app.post("/api/auth/login")
def login(body: Credentials):
    with db() as c:
        row = c.execute("SELECT * FROM users WHERE username = ?", (body.username.lower(),)).fetchone()
        if not row or not verify_password(body.password, row["password_hash"]):
            raise HTTPException(401, "Invalid username or password.")
        token = create_session(c, row["id"])
    return {"token": token}


@app.post("/api/auth/logout")
def logout(authorization: str | None = Header(default=None)):
    if authorization and authorization.startswith("Bearer "):
        with db() as c:
            c.execute("DELETE FROM sessions WHERE token_hash = ?", (hash_token(authorization[7:].strip()),))
    return {"ok": True}


# ---------- Profile and settings ----------

@app.get("/api/me")
def me(user=Depends(current_user)):
    return {
        "username": user["username"],
        "has_gemini_key": bool(user["gemini_key_enc"]),
        "voice_enabled": bool(user["voice_enabled"]),
    }


@app.put("/api/settings")
def update_settings(body: SettingsUpdate, user=Depends(current_user)):
    with db() as c:
        if body.gemini_api_key is not None:
            key = body.gemini_api_key.strip()
            if key == "":
                enc = None
            elif len(key) < 20:
                raise HTTPException(400, "That does not look like a valid Gemini API key.")
            else:
                enc = fernet.encrypt(key.encode()).decode()
            c.execute("UPDATE users SET gemini_key_enc = ? WHERE id = ?", (enc, user["id"]))
        if body.voice_enabled is not None:
            c.execute("UPDATE users SET voice_enabled = ? WHERE id = ?", (int(body.voice_enabled), user["id"]))
    return {"ok": True}


# ---------- Conversations ----------

@app.get("/api/conversations")
def list_conversations(user=Depends(current_user)):
    with db() as c:
        rows = c.execute(
            "SELECT id, title, updated_at FROM conversations WHERE user_id = ? ORDER BY updated_at DESC",
            (user["id"],),
        ).fetchall()
    return [dict(r) for r in rows]


@app.post("/api/conversations")
def create_conversation(user=Depends(current_user)):
    cid = uuid.uuid4().hex
    now = time.time()
    with db() as c:
        c.execute(
            "INSERT INTO conversations (id, user_id, title, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
            (cid, user["id"], "New conversation", now, now),
        )
    return {"id": cid, "title": "New conversation"}


@app.get("/api/conversations/{cid}/messages")
def get_messages(cid: str, user=Depends(current_user)):
    with db() as c:
        owned_conversation(c, cid, user["id"])
        rows = c.execute(
            "SELECT role, content, created_at FROM messages WHERE conversation_id = ? ORDER BY id",
            (cid,),
        ).fetchall()
    return [dict(r) for r in rows]


@app.delete("/api/conversations/{cid}/messages")
def clear_messages(cid: str, user=Depends(current_user)):
    with db() as c:
        owned_conversation(c, cid, user["id"])
        c.execute("DELETE FROM messages WHERE conversation_id = ?", (cid,))
        c.execute(
            "UPDATE conversations SET title = 'New conversation', updated_at = ? WHERE id = ?",
            (time.time(), cid),
        )
    return {"ok": True}


@app.delete("/api/conversations/{cid}")
def delete_conversation(cid: str, user=Depends(current_user)):
    with db() as c:
        owned_conversation(c, cid, user["id"])
        c.execute("DELETE FROM messages WHERE conversation_id = ?", (cid,))
        c.execute("DELETE FROM conversations WHERE id = ?", (cid,))
    return {"ok": True}


# ---------- Gemini ----------

async def ask_gemini(api_key: str, history: list[dict], user_text: str) -> str:
    contents = [
        {"role": "user" if m["role"] == "user" else "model", "parts": [{"text": m["content"]}]}
        for m in history
    ]
    contents.append({"role": "user", "parts": [{"text": user_text}]})
    body = {
        "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": contents,
        "generationConfig": {"temperature": 0.7, "maxOutputTokens": 1024},
    }
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"
    try:
        async with httpx.AsyncClient(timeout=60) as client:
            resp = await client.post(url, json=body, headers={"x-goog-api-key": api_key})
    except httpx.HTTPError:
        raise HTTPException(502, "I could not reach the Gemini service, sir. Please try again.")

    if resp.status_code in (401, 403):
        raise HTTPException(400, "Gemini rejected your API key. Please check it in Settings.")
    if resp.status_code == 429:
        raise HTTPException(429, "Gemini rate limit reached, sir. Please wait a moment and try again.")
    if resp.status_code >= 400:
        try:
            detail = resp.json()["error"]["message"]
        except Exception:
            detail = "unknown error"
        raise HTTPException(502, f"Gemini returned an error: {detail}")

    try:
        data = resp.json()
        parts = data["candidates"][0]["content"]["parts"]
        text = "".join(p.get("text", "") for p in parts).strip()
    except (KeyError, IndexError, TypeError, ValueError):
        raise HTTPException(502, "Gemini returned no answer. It may have been blocked by a safety filter.")
    if not text:
        raise HTTPException(502, "Gemini returned an empty answer. Please rephrase and try again.")
    return text


@app.post("/api/chat")
async def chat(body: ChatIn, user=Depends(current_user)):
    if not user["gemini_key_enc"]:
        raise HTTPException(400, "Please add your Gemini API key in Settings first, sir.")
    try:
        api_key = fernet.decrypt(user["gemini_key_enc"].encode()).decode()
    except InvalidToken:
        raise HTTPException(500, "Your stored key could not be decrypted. Please re-enter it in Settings.")

    text = body.message.strip()
    if not text:
        raise HTTPException(400, "Message is empty.")

    with db() as c:
        owned_conversation(c, body.conversation_id, user["id"])
        rows = c.execute(
            "SELECT role, content FROM messages WHERE conversation_id = ? ORDER BY id DESC LIMIT ?",
            (body.conversation_id, CONTEXT_MESSAGES),
        ).fetchall()
    history = [dict(r) for r in reversed(rows)]

    reply = await ask_gemini(api_key, history, text)

    now = time.time()
    with db() as c:
        c.execute(
            "INSERT INTO messages (conversation_id, user_id, role, content, created_at) VALUES (?, ?, 'user', ?, ?)",
            (body.conversation_id, user["id"], text, now),
        )
        c.execute(
            "INSERT INTO messages (conversation_id, user_id, role, content, created_at) VALUES (?, ?, 'assistant', ?, ?)",
            (body.conversation_id, user["id"], reply, now),
        )
        if not history:
            c.execute(
                "UPDATE conversations SET title = ?, updated_at = ? WHERE id = ?",
                (text[:40], now, body.conversation_id),
            )
        else:
            c.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (now, body.conversation_id))
    return {"reply": reply}


# ---------- Frontend ----------

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
def index():
    return FileResponse(STATIC_DIR / "index.html")


init_db()
