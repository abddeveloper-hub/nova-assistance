# Nova v2 — Siri-Style Windows Desktop AI Assistant

A modern glassmorphic, always-listening AI voice assistant for Windows powered by **Google Gemini (`gemini-3.5-flash-lite`)**, **Windows native wake word (`System.Speech`)**, **Edge live Web Speech API**, **WhatsApp Desktop**, and **Microsoft Phone Link**.

## What's New in v2
- **Instant Wake Word (`"Hello Nova"`, `"Hi Nova"`, `"Hey Nova"`, `"OK Nova"`, `"Nova"`)** — wakes and pops open the glowing Siri window right to the front, even when minimized or closed.
- **Live Voice Captions** — Edge's built-in Web Speech API displays every word live under the orb as you speak.
- **Voice Lock (Only My Voice)** — Enroll 3 quick samples inside **Settings → Voice Lock** (0 MB local speaker fingerprint lock using NumPy).
- **Full Desktop Control (30 Gemini Tools):**
  - **Messaging & Calls:** WhatsApp Desktop text, voice & video calls, Microsoft Phone Link cellular calls, contacts CRUD.
  - **Apps & Windows:** Open ANY installed Windows app (scans Start Menu shortcuts!), close apps, minimize/maximize/show desktop/Alt+Tab/Alt+F4.
  - **Files & Folders:** Open Desktop, Downloads, Documents, Pictures, Music, Videos, Screenshots; search files by name.
  - **Media & Web:** YouTube search/play, Google search, open websites, play/pause/skip/prev media.
  - **Productivity:** Live weather (`wttr.in`), persistent notes (`"remember to..."`, `"read my notes"`), timers, clipboard read/write, type text into any window, keyboard shortcuts (`ctrl+c`, `ctrl+v`, etc.).
  - **System:** Exact volume (`pycaw`), laptop screen brightness, CPU/RAM/disk/battery status, screenshots, lock/sleep/restart/shutdown.
- **Auto-Start on Boot:** Shortcut already installed in Windows Startup folder pointing to `main.py --background`.

## Launch Options
- **With UI:** Double-click `run.bat` (or `.\.venv\Scripts\python.exe main.py`)
- **Silent Background (pops up only on `"Hello Nova"`):** `run_background.bat` (or `.\.venv\Scripts\pythonw.exe main.py --background`)
- **Classic Tkinter UI:** `.\.venv\Scripts\python.exe main.py --classic`

## Quick Tips
- **Minimize (`—`)** instead of closing (`X`) so `"Hello Nova"` pops the window back in ~15 ms.
- Click **Allow** for Microphone once on `http://127.0.0.1:47831` — Edge remembers it permanently.
- Toggle **Skip confirmation prompt** anytime inside **Settings**.
- Add/edit your **Gemini API key**, **wake words**, **TTS voice**, and **Voice Lock** inside **Settings**.
- Voice Lock is a local spectral/pitch convenience filter — it blocks noticeably different voices and background chatter, not a cryptographic/OS password.
