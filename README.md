# J.A.R.V.I.S. — Personal AI Command Website

A futuristic, Iron Man–inspired AI assistant website. It has a holographic HUD, an animated AI core with five states, microphone input, British-voiced spoken replies, multi-turn Gemini conversations, and private user accounts. Each user brings their own Gemini API key, which is encrypted on the server.

## Features

- **Accounts:** registration, login, logout, PBKDF2-SHA256 password hashing (200,000 iterations, per-user salt), expiring server-side sessions (14 days). Session tokens are stored only as SHA-256 hashes.
- **Per-user data isolation:** every conversation and message query is filtered by the logged-in user's ID. A user cannot read, change or delete another user's data, and a request for someone else's conversation returns 404.
- **Encrypted API keys:** each user's Gemini key is encrypted with Fernet (AES-128-CBC with HMAC) before it is written to the database. The key is never returned to the browser after it is saved.
- **Gemini brain:** multi-turn context (the last 20 messages are sent with each request), with a JARVIS system prompt: calm, professional, slightly British, technically capable, and addressing the user as "sir".
- **AI core:** idle pulse, listening (faster rings), processing (rotating rings and brighter glow), speaking (core pulses), error (red).
- **Voice:** browser speech recognition (`en-GB`) with live transcript, automatic sending of final speech, British voice selection for speech synthesis when the browser provides one, a voice on/off toggle, a Stop button, and tapping the microphone interrupts JARVIS mid-sentence. Microphone permission errors are shown clearly.
- **Chat:** text and voice input, typing indicator, auto-scroll, New, Clear, and per-conversation history with Open and Delete.
- **Pages:** Login, Register, Command (dashboard), History, Settings.
- **Responsive:** the core scales to fit phones, the composer wraps, the conversation list scrolls sideways within its own container, and the page never scrolls horizontally.

## Project structure

```
jarvis-gemini-website/
├── backend/
│   ├── __init__.py
│   ├── main.py            # FastAPI app: auth, encrypted keys, chat, Gemini calls, static hosting
│   ├── data/              # SQLite database is created here at runtime (git-ignored)
│   └── static/
│       ├── index.html     # Single page shell
│       ├── style.css      # HUD theme, AI core states, responsive rules
│       └── app.js         # Routing, views, voice input and output, API client
├── requirements.txt
├── render.yaml            # Render blueprint (optional one-click setup)
├── .env.example
├── .gitignore
└── README.md
```

## 1. Get a Gemini API key

1. Open https://aistudio.google.com/app/apikey and sign in with a Google account.
2. Create an API key. Each user of the site needs their own key, entered in Settings after sign-up.

## 2. Run locally (optional, for testing)

Requires Python 3.10 or newer.

```bash
cd jarvis-gemini-website
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# Generate a secret and export it (Windows PowerShell: $env:APP_SECRET="...")
export APP_SECRET="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"

uvicorn backend.main:app --reload
```

Open http://127.0.0.1:8000. Microphone features work on `localhost` and on HTTPS pages.

## 3. Upload to your GitHub repository

You already have the repository `jarvis-gemini-website`. Two options:

**Option A: Upload through the browser (easiest)**

1. Unzip `jarvis-gemini-website.zip` on your computer. You should see the files above, including `backend/` and `requirements.txt` at the top level of the folder.
2. Go to https://github.com/YOUR-USERNAME/jarvis-gemini-website.
3. Click **Add file → Upload files**.
4. Drag the *contents* of the unzipped folder into the window. Do not upload the outer folder itself. `requirements.txt` must sit at the repository root.
5. Click **Commit changes**.

**Option B: Git command line**

```bash
git clone https://github.com/YOUR-USERNAME/jarvis-gemini-website.git
cd jarvis-gemini-website
# copy the unzipped project files into this folder, then:
git add .
git commit -m "Add J.A.R.V.I.S. website"
git push origin main
```

Make sure `.env` and `backend/data/` are not committed. The included `.gitignore` already excludes them.

## 4. Deploy on Render (free tier)

**Option A: Blueprint (uses render.yaml)**

1. Log in at https://render.com and click **New → Blueprint**.
2. Connect your GitHub account if asked, and select the `jarvis-gemini-website` repository.
3. Render reads `render.yaml`. Click **Apply**. Render generates a random `APP_SECRET` automatically.
4. Wait for the build to finish (usually 2 to 4 minutes). Your site is live at `https://jarvis-gemini-website.onrender.com` or a similar URL shown in the dashboard.

**Option B: Manual web service**

1. Click **New → Web Service** and select your repository.
2. Fill in:
   - **Runtime:** Python 3
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `uvicorn backend.main:app --host 0.0.0.0 --port $PORT`
   - **Instance Type:** Free
3. Under **Environment**, add:
   - `APP_SECRET`: a random string of at least 16 characters. Generate one with `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
   - `PYTHON_VERSION`: `3.12.4` (recommended)
   - `GEMINI_MODEL` (optional): `gemini-2.5-flash`
4. Click **Create Web Service**.

**Health check:** Render can use `/api/health`, which returns `{"status": "online"}`.

## 5. Use the site

1. Open your Render URL and click **Create an account**.
2. Go to **Settings** and paste your Gemini API key. Save it.
3. Go to **Command**, press the microphone, and speak. Or type and press Send.
4. Turn spoken replies on or off with the Voice button. Press **Stop** or the microphone to interrupt JARVIS.

**Voice notes:** Voice input requires Google Chrome, Microsoft Edge, or Safari (iOS 14.5 or newer, or macOS). Firefox does not support speech recognition. The first time you press the microphone, your browser asks for permission. For a British voice, install an English (UK) voice on your device. Chrome and Edge usually include "Google UK English" voices.

## Important: free-tier limitations

- **Data is not persistent on Render's free tier.** The SQLite database lives on the instance's disk, which is reset on each redeploy or restart. Users and chats may disappear. For permanent storage, either attach a Render persistent disk (paid) and set `DATABASE_PATH` to a path on it, or move to a hosted PostgreSQL database.
- **Free services sleep after about 15 minutes of inactivity.** The first request after a sleep can take 30 to 60 seconds.
- **Do not change `APP_SECRET` after users have saved keys.** The secret is used to encrypt stored Gemini keys. If it changes, saved keys can no longer be decrypted, and users must re-enter them in Settings. Sign-in is not affected.

## Security notes

- Passwords are never stored in plain text. Sessions use random tokens, and only their SHA-256 hashes are stored.
- Gemini keys are sent to Google in the `x-goog-api-key` header, not in the URL, and are never logged.
- All API routes except registration, login and health require a valid `Authorization: Bearer` token.
- Input lengths are limited on the server: 4,000 characters per message, 32 for usernames, and 128 for passwords.
- Rate limiting for login attempts is not included in this version. If the site becomes public, add it at the Render or reverse-proxy level.

## Environment variables

| Variable | Required | Description |
| --- | --- | --- |
| `APP_SECRET` | Yes | At least 16 random characters. Used to derive the encryption key for stored Gemini keys. |
| `GEMINI_MODEL` | No | Gemini model name. Default `gemini-2.5-flash`. |
| `DATABASE_PATH` | No | SQLite file location. Default `backend/data/jarvis.db`. |
| `PYTHON_VERSION` | No | Python version for Render. `3.12.4` recommended. |

## Troubleshooting

- **"APP_SECRET must be set"** on startup: add `APP_SECRET` in Render's Environment tab, then redeploy.
- **"Gemini rejected your API key"**: copy the key again from AI Studio and save it in Settings. Make sure the Gemini API is enabled for the key's project.
- **Microphone does nothing:** check the browser's site permissions for the microphone, and confirm you are on HTTPS or `localhost`.
- **No British voice:** the browser must have an English (UK) voice installed. JARVIS falls back to the default English voice otherwise.
