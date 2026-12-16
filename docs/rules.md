# Hard Constraints & Engineering Rules

## 1. Context & Workflow Rules
1. **Minimal Context Loading:** At the start of every task, read ONLY `docs/memory.md`, `docs/rules.md`, and the current phase in `docs/phases.md`.
2. **Continuous State Tracking:** After every sub-task, update `docs/memory.md` (what was built, files modified, fixes/credentials) and mark the item done in `docs/phases.md`.
3. **No Hardcoded Secrets:** All secrets, DB credentials, R2 keys, Supabase keys, and Fernet encryption keys MUST live in `/api/.env` (outside `/public_html`).

## 2. Hosting & Resource Limits (cPanel RazorHost)
- **Python Runtime:** Python 3.11.15 via Passenger WSGI (`passenger_wsgi.py` in `/api`).
- **Ultra-Lightweight Backend:** Keep RAM usage minimal. No heavy ML/image libraries (`Pillow`, `opencv`, etc.) on cPanel; all image compression happens in-browser.
- **No Media Proxy:** Never upload or download ID images through `/api`. Use Cloudflare R2 presigned URLs exclusively.
- **Supabase Free Tier Protection:** Supabase is ONLY a temporary `live_events` queue. Delete rows immediately upon completion and run a 4:00 AM daily cron sweep for rows >24h old.

## 3. Security & Privacy Standards
- **ID Encryption at Rest:** Full 12-digit ID numbers MUST be encrypted using `cryptography.fernet` before inserting into MySQL `guest_logs`.
- **Consent Logging:** Store explicit `consent_timestamp` (UTC) for every digital check-in.
- **R2 Private Bucket:** Bucket must have public access blocked.
  - Presigned `PUT`: 60-second expiry, `ContentType: image/jpeg` enforced.
  - Presigned `GET`: 15-minute expiry, authenticated staff dashboard requests only.
  - Lifecycle rule: Auto-delete objects after 180 days.
  - CORS: Explicitly allow domain origin, `PUT`/`GET` methods, and `Content-Type` header.
- **SQL Safety:** Use parameterized queries only (`PyMySQL` / `mysql-connector-python`); never interpolate user input into SQL.
- **CORS & Auth:** Restrict staff dashboard, ID viewer, and Police Register export endpoints with staff/admin token authentication.

## 4. Frontend Standards (`/public_html`)
- Mobile-first responsive HTML/CSS/JS.
- Client-side ID compression via `browser-image-compression` (~150 KB JPEG each, max 1000px width, 0.7 quality).
- QR scanning via `html5-qrcode` in-browser.
