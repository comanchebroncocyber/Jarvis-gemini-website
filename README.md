# JARVIS Gemini Website

Standalone web app separate from MARK LVIII. Registered users enter their own Gemini API key.

## Deploy with GitHub + Render
1. Create a new GitHub repository.
2. Upload the files in this folder to its root (`app.py`, `requirements.txt`, `render.yaml`, and this README).
3. On Render, select **New + → Blueprint**, connect the repository, and create the service.
4. Render reads `render.yaml` and deploys the website. Open the generated `https://...onrender.com` URL.

## Important limitations for this free starter
- Render free web services can sleep while idle.
- This starter uses SQLite on the service's local filesystem. On Render free, data can be lost after restart/redeploy; this is suitable for testing only. Before publicly inviting users, connect persistent managed storage/database and add hardening such as CSRF protection, rate limiting, email verification, account recovery, and abuse monitoring.
- Each user supplies their own Gemini key; they are responsible for their own provider usage and charges.
