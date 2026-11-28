# ArtisanProof

A working prototype for authenticating handmade artisan products using a simulated cryptographic NFC tag (**NTAG 424 DNA** style rolling counter + HMAC-SHA256 signature). Physical NFC taps are simulated via QR codes while all key derivation, verification, replay protection, and audit logging run live on the server.

## Stack

- **Backend:** Python 3.11+, FastAPI, SQLite (`sqlite3` with WAL mode), Uvicorn
- **Frontend:** Server-rendered Jinja2 templates + plain HTML/CSS/JS, mobile-first PWA (`manifest.json` + `sw.js`)
- **QR Codes:** `qrcode.js` (cdnjs) rendered in the browser

## Setup

1. Install dependencies:
   ```bash
   python -m pip install -r requirements.txt
   ```

2. Configure environment variables in `.env` (copy from `.env.example` if needed):
   ```env
   MASTER_KEY=your-secret-64-char-hex-key
   BASE_URL=http://localhost:8000
   JUMP_THRESHOLD=5
   DATABASE_PATH=artisanproof.db
   ```

3. Seed 3 sample craft products (Assam Handloom Gamucha, Srikalahasti Kalamkari Stole, Kondapalli Wooden Toy Set) and generate PWA icons:
   ```bash
   python seed.py
   ```

## Run (One Command)

```bash
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Then open [http://localhost:8000](http://localhost:8000) in your browser.

## Testing With a Phone

Because QR codes embed `BASE_URL/v?t=...&c=...&s=...`, `BASE_URL` in `.env` must be an **absolute URL reachable by your phone**.

### Option A: Same Wi-Fi / LAN IP
1. Find your computer's local IP address (e.g., `ipconfig` on Windows -> `192.168.1.42`).
2. Set `BASE_URL=http://192.168.1.42:8000` in `.env`.
3. Start the server with `--host 0.0.0.0 --port 8000` (allow port `8000` through Windows Firewall if prompted).
4. Open `http://192.168.1.42:8000/sim` on your laptop and scan the QR with your phone camera.

### Option B: Cloudflare Tunnel or ngrok (works over any network, enables HTTPS PWA install)
1. Run a tunnel pointing to port `8000`:
   - Cloudflare: `cloudflared tunnel --url http://localhost:8000`
   - ngrok: `ngrok http 8000`
2. Copy the generated `https://...` URL into `BASE_URL` in `.env` (no trailing slash).
3. Restart `python -m uvicorn app.main:app --host 0.0.0.0 --port 8000`.

## Demo Script (Tap -> Scan -> Replay -> Tamper -> Counter Jump)

1. **Register (optional):** Visit `/register`, add a new craft product, and submit to mint a virtual tag. (Or use the 3 seeded crafts from `python seed.py`.)
2. **Tap:** Open `/sim` and click **Tap tag** on a product. The chip counter increments (e.g., `c=1`) and a fresh QR code appears.
3. **Scan (GENUINE):** Scan the QR with your phone (or click **Open in browser**). `/v` displays a **green `GENUINE`** badge, the product passport, and the scan timeline.
4. **Replay (REPLAY):** Scan the **exact same QR code** again (or click **Replay old code** in `/sim` and scan it). `/v` displays a **red `REPLAY`** warning because `c <= last_verified_counter`.
5. **Tamper (INVALID):** Click **Tamper code** in `/sim` and scan the QR. `/v` displays a **red `INVALID`** error because the modified signature fails `hmac.compare_digest`.
6. **Counter Jump (Amber GENUINE):** Click **Tap tag** 7 times in `/sim` without scanning the intermediate QR codes, then scan only the 7th QR. `/v` returns **amber `GENUINE`** with the `"large counter jump"` warning (`7 > JUMP_THRESHOLD=5`).
7. **Audit Log:** Visit `/log` and filter by `GENUINE`, `REPLAY`, `INVALID`, or `Flagged` to inspect every recorded attempt.

## Running Unit & API Tests

```bash
python -m pytest -v
```

## Free Cloud Deployment (Hackathon Demo)

### Option 1: Render (Free `https://<your-app>.onrender.com`, no credit card)
1. Initialize a Git repo in this folder and push to GitHub (`.gitignore` excludes `.env` and local DB files):
   ```bash
   git init
   git add .
   git commit -m "ArtisanProof hackathon prototype"
   git branch -M main
   git remote add origin https://github.com/<your-username>/<your-repo>.git
   git push -u origin main
   ```
2. On [render.com](https://render.com), click **New + -> Blueprint** (uses `render.yaml`) or **Web Service** connected to your repo:
   - **Build Command:** `python -m pip install -r requirements.txt`
   - **Start Command:** `python seed.py && python -m uvicorn app.main:app --host 0.0.0.0 --port $PORT`
   - Render automatically provides `RENDER_EXTERNAL_URL` (used as `BASE_URL` fallback) and generates `MASTER_KEY` via `render.yaml`.
   - *(Tip: Open the URL 1–2 minutes before your pitch so Render's free instance is warm.)*

### Option 2: Hugging Face Spaces (Docker, always-on free `https://...hf.space`)
1. Create a new **Space** on Hugging Face with SDK **Docker**.
2. Push this repo (includes `Dockerfile`).
3. In Space **Settings -> Variables and secrets**, set:
   - `MASTER_KEY` (secret, random 64-char hex)
   - `BASE_URL` = `https://<your-username>-<your-space>.hf.space`
   - `PORT` = `7860` (or set `EXPOSE 7860` / Spaces default port `7860`)
