# Nova — Siri-Style Windows Desktop & Mobile AI Assistant

A modern, fast, voice-first AI assistant for **Windows PC + Mobile**, powered by **Google Gemini (`gemini-3.5-flash-lite`)**, **native Windows wake word (`System.Speech`)**, **Edge live Web Speech API**, **WhatsApp Desktop**, **Microsoft Phone Link**, and **Cloudflare Tunnel**.

![Nova Mobile PWA](https://abddeveloper-hub.github.io/nova-assistance/icon.svg)

## Highlights
- **Always-On Wake Word** (`"Hello Nova"`, `"Hi Nova"`, `"Hey Nova"`, `"OK Nova"`) with background-noise rejection so it stays quiet until you call it.
- **Crisp White Pearl UI** with an expressive animated **AI Bot with glowing eyes** (happy, sleepy, listening, thinking, speaking moods) + 4 switchable themes (**Pearl**, **Sunset**, **Mint**, **Obsidian**).
- **Mobile-Optimized & Lag-Free** — works both on your **same Wi-Fi** and **anywhere in the world** over a free PIN-protected **Cloudflare HTTPS Tunnel**, with a scannable **QR Code** inside Settings.
- **Standalone Mobile Web App (`docs/`)** — deployed on GitHub Pages so **Phone Mode works even when your laptop is OFF**: https://abddeveloper-hub.github.io/nova-assistance/
- **Instant Local Fast-Path** — executes common commands (`open chrome`, `battery`, `volume 50`, `time`, `routines`, etc.) in `<150ms` without waiting for a cloud round-trip.
- **53 Gemini Desktop Tools:**
  - **Messaging & Calls:** WhatsApp Desktop texts (saved + unsaved contact search), voice & video calls, open any chat, Phone Link cellular calls, SMS (mobile), contacts manager.
  - **Apps & Windows:** Open ANY installed Start Menu app, close apps, minimize/maximize/show desktop/Alt+Tab, type text, press hotkeys, toggle Windows dark/light mode.
  - **Files & Folders:** Create/rename/move folders & files, safely delete to Recycle Bin, zip folders, auto-organize `Downloads/`, open folders in VS Code, search files, download files from laptop to phone (`/api/download?path=...`).
  - **AI Vision & Reading:** Screen Vision (`analyze_screen`), live PC screen view button (`Live PC` → `/api/live_screen`), summarize `.txt`/`.md`/code/**`.pdf`** files, translate/rewrite clipboard text.
  - **Web, Media & News:** Direct search on Google, YouTube (auto-play!), Instagram, Amazon, Flipkart, GitHub, X/Twitter, Reddit, Wikipedia, Maps; live weather (`wttr.in`); live news headlines; media playback controls.
  - **Routines, Notes & System:** `"good morning"`, `"study mode"`, `"sleep mode"`, `"chill mode"`; persistent notes & scheduled reminders; timers; volume & brightness; CPU/RAM/disk/battery; top RAM apps; internet latency check; ring laptop; screenshots; lock/sleep/restart/shutdown/cancel shutdown.
- **Voice Lock (Only My Voice)** — enroll 3 quick voice samples locally in **Settings → Voice Lock** (zero extra downloads, NumPy spectral/pitch fingerprint).

## Quick Setup
```powershell
git clone https://github.com/abddeveloper-hub/nova-assistance.git
cd nova-assistance
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
copy .env.example .env
copy contacts.example.json contacts.json
```
1. Add your free **Gemini API key** (from https://aistudio.google.com/apikey) to `.env` as `GEMINI_API_KEY=...`
2. Launch Nova:
   ```powershell
   .\.venv\Scripts\python.exe main.py
   ```
   *(Pass `--background` to start silently until you say `"Hello Nova"`, or `--classic` for the legacy Tkinter UI.)*

## Remote Mobile Control (Anywhere on Mobile Data)
1. Install Cloudflare Tunnel once: `winget install Cloudflare.cloudflared`
2. Run: `cloudflared tunnel --url http://127.0.0.1:47831`
3. Open the printed `https://xxxx.trycloudflare.com` URL on your phone and unlock with the 6-digit `REMOTE_PIN` shown in **Nova Settings → Mobile Access**.
   - Proxied/tunnel requests **always require the PIN** (`CF-Connecting-IP` / `CF-Ray` / `X-Forwarded-For` aware).

## Project Structure
- `main.py` — entry point (`--background`, `--classic`)
- `assistant/web_app.py` — local & PIN-protected LAN/tunnel server, SSE live events, `/api/hud`, `/api/live_screen`, `/api/download`, `/api/mobile_command`
- `assistant/web/index.html` — white Pearl glass UI + animated AI bot + mobile optimizations + Voice Lock enrollment + QR code
- `assistant/actions.py` — all 53 Windows desktop actions (including PDF summarization via `pypdf`)
- `assistant/brain.py` — Gemini 3.5 multi-tool brain + instant local fast-path + offline fallback
- `assistant/mobile_brain.py` — Phone Mode planner (`wa.me`, `tel:`, `sms:`, Maps, YouTube, timers, notes)
- `assistant/win_wake.py` & `assistant/win_speech.ps1` — native Windows `System.Speech` wake-word engine with background-noise rejection
- `assistant/voice_id.py` — local NumPy speaker-verification voiceprint lock
- `docs/` — standalone mobile PWA hosted on GitHub Pages
- `.env.example` & `contacts.example.json` — safe templates (real `.env`, `contacts.json`, `notes.json`, `reminders.json`, and `voiceprint.json` are gitignored)

## Safety Notes
- Your `.env` (API key & PIN) and `contacts.json` are never committed to GitHub.
- `delete_to_trash` always moves items to the Windows Recycle Bin instead of permanent deletion.
- Unsaved WhatsApp contacts found via search never blindly auto-send — Nova types the message for you to double-check before pressing Enter.
- Nova does not automate liking/commenting on logged-in Instagram posts to avoid account restrictions.
