# ArtisanProof

**Live Demo:** [https://artisanproof.onrender.com/](https://artisanproof.onrender.com/)

A working prototype for authenticating handmade artisan products using a simulated cryptographic NFC tag (**NTAG 424 DNA** style rolling counter + HMAC-SHA256 signature). Physical NFC taps are simulated via QR codes while all key derivation, verification, replay protection, and audit logging run live on the server.

## Pages & Features

- **`/` (Home):** Showcase of the 3-step authentication flow, live sample verification card, and attacks prevented.
- **`/how-it-works`:** Plain-language guide to the rolling-counter NFC architecture with an interactive mini-demo.
- **`/sim` (Tag Simulator):**
  - Lists registered crafts (protecting the 3 seeded default crafts while allowing removal of custom-registered products).
  - Generates real scannable QR codes (`qrcode.js`) in a **carousel** that automatically advances to the next rolling counter when a QR is scanned (`Auto-advance QR on scan` + manual `Sync` button).
  - Attack simulation buttons: **Replay old code** (jumps the carousel back to an already-verified slide) and **Tamper code** (renders a modified-signature test QR outside the carousel).
- **`/register`:** Single-column registration form with live photo preview that provisions a new product passport and virtual tag.
- **`/v` (Verify):** Mobile-first verification result banner (`GENUINE`, amber `GENUINE` counter-jump warning, `REPLAY`, or dark-red `INVALID`) with the product passport and scan timeline.
- **`/log` (Scan Audit Log):** Filterable table (`All`, `GENUINE`, `REPLAY`, `INVALID`, `Flagged`) highlighting replays, invalids, and counter jumps.
- **`/health`:** JSON health check (`{"status": "ok"}`).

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

## Run Locally (One Command)

```bash
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

Then open [http://localhost:8000](http://localhost:8000) in your browser.

## Testing With a Phone Locally

Because QR codes embed `BASE_URL/v?t=...&c=...&s=...`, `BASE_URL` in `.env` must be an **absolute URL reachable by your phone** (or use the live site at [https://artisanproof.onrender.com/](https://artisanproof.onrender.com/)).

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

1. **Register (optional):** Visit `/register`, add a new craft product with an optional photo, and submit to mint a virtual tag. (Or use the 3 default crafts seeded by `python seed.py`.)
2. **Tap:** Open `/sim` and click **Tap tag** on a product (fresh tags auto-mint `c=1`). A scannable QR code appears in the carousel.
3. **Scan (`GENUINE`):** Scan the QR with your phone (or click **Open in browser**). `/v` displays a **green `GENUINE`** banner, the product passport, and the scan timeline. Back on `/sim`, the carousel automatically advances to `c=2`.
4. **Replay (`REPLAY`):** Click **Replay old code** (or use `‹` in the carousel to go back to `c=1`) and scan it again. `/v` displays a **red `REPLAY`** warning because `c <= last_verified_counter`.
5. **Tamper (`INVALID`):** Click **Tamper code** in `/sim` and scan the test QR. `/v` displays a **dark-red `INVALID`** error because the modified signature fails `hmac.compare_digest`.
6. **Counter Jump (Amber `GENUINE`):** Click **Tap tag** 7 times in `/sim` without scanning the intermediate QR codes, then scan only the 7th QR. `/v` returns **amber `GENUINE`** with the `"large counter jump"` warning (`7 > JUMP_THRESHOLD=5`).
7. **Audit Log:** Visit `/log` and filter by `GENUINE`, `REPLAY`, `INVALID`, or `Flagged` to inspect every recorded attempt.

## Running Unit & API Tests

```bash
python -m pytest -v
```

## Cloud Deployment

### Render (`https://artisanproof.onrender.com/`)
1. Push to GitHub (`.gitignore` excludes `.env` and local DB files).
2. On [render.com](https://render.com), deploy via **Blueprint** (`render.yaml`) or **Web Service** (`Dockerfile` or Python 3 runtime):
   - **Build Command (Python runtime):** `python -m pip install -r requirements.txt`
   - **Start Command:** `python seed.py && python -m uvicorn app.main:app --host 0.0.0.0 --port $PORT`
   - **Environment Variables:** `MASTER_KEY` (generated secret) and `JUMP_THRESHOLD=5`. Leave `BASE_URL` unset so `config.py` uses Render's `RENDER_EXTERNAL_URL` automatically.
   - *(Tip: Ping `/health` 1 minute before presenting so Render's free instance is warm.)*

### Hugging Face Spaces (Docker)
1. Create a new **Space** with SDK **Docker** and push this repo (includes `Dockerfile`).
2. In Space **Settings -> Variables and secrets**, set `MASTER_KEY`, `BASE_URL=https://<your-username>-<your-space>.hf.space`, and `PORT=7860`.
