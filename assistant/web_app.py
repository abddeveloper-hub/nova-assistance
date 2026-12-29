"""Modern glassmorphic Siri-style UI served locally in a frameless Edge/Chrome app window."""

from __future__ import annotations

import ctypes
import hmac
import json
import os
import queue
import secrets
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import List, Optional

from .actions import ActionExecutor
from .brain import AssistantBrain, BrainReply
from .config import ContactsStore, Settings
from .logger import get_logger
from .mobile_brain import MobileBrain
from .tunnel import TrayController, TunnelManager
from .voice import VoiceEngine
from .voice_id import VoiceprintStore

log = get_logger("nova.web")

WEB_DIR = Path(__file__).resolve().parent / "web"
APP_PROFILE_DIR = Path(__file__).resolve().parent.parent / ".ui_profile"


def _find_app_browser() -> Optional[str]:
    candidates = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        os.path.expandvars(r"%LocalAppData%\Microsoft\Edge\Application\msedge.exe"),
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        os.path.expandvars(r"%LocalAppData%\Google\Chrome\Application\chrome.exe"),
    ]
    for path in candidates:
        if path and os.path.exists(path):
            return path
    return None


def _get_screen_size() -> tuple[int, int]:
    try:
        user32 = ctypes.windll.user32
        return user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
    except Exception:
        return 1920, 1080


FIXED_UI_PORT = 47831


def _get_lan_ip() -> str:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"
    finally:
        s.close()


def _is_loopback(ip: str) -> bool:
    return ip in {"127.0.0.1", "::1", "::ffff:127.0.0.1"}


def _pick_free_port(preferred: int = FIXED_UI_PORT, bind_host: str = "127.0.0.1") -> int:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind((bind_host, preferred))
            return preferred
    except OSError:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind((bind_host, 0))
            return s.getsockname()[1]


class QuietHTTPServer(ThreadingHTTPServer):
    """ThreadingHTTPServer that ignores normal browser disconnect errors."""

    def handle_error(self, request, client_address) -> None:
        return


class EventHub:
    """Thread-safe Server-Sent Events broadcaster."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._clients: List[queue.Queue] = []

    def subscribe(self) -> queue.Queue:
        q: queue.Queue = queue.Queue()
        with self._lock:
            self._clients.append(q)
        return q

    def unsubscribe(self, q: queue.Queue) -> None:
        with self._lock:
            if q in self._clients:
                self._clients.remove(q)

    def client_count(self) -> int:
        with self._lock:
            return len(self._clients)

    def publish(self, event: dict) -> None:
        payload = json.dumps(event, ensure_ascii=False)
        with self._lock:
            dead = []
            for q in self._clients:
                try:
                    q.put_nowait(payload)
                except queue.Full:
                    dead.append(q)
            for q in dead:
                self._clients.remove(q)


def _focus_nova_window(title_hint: str) -> bool:
    """Find an existing Nova UI window (even minimized/hidden) and instantly force it to front."""
    try:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        target_hwnds = []
        target_lower = title_hint.lower()

        @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
        def enum_cb(hwnd, _lparam):
            length = user32.GetWindowTextLengthW(hwnd)
            if length > 0:
                buf = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buf, length + 1)
                if target_lower in buf.value.lower():
                    target_hwnds.append(hwnd)
            return True

        user32.EnumWindows(enum_cb, 0)
        if not target_hwnds:
            return False

        hwnd = target_hwnds[0]
        SW_SHOW = 5
        SW_RESTORE = 9
        user32.ShowWindow(hwnd, SW_RESTORE if user32.IsIconic(hwnd) else SW_SHOW)

        # AttachThreadInput bypasses Windows focus-stealing delay so popup is instant
        fg_hwnd = user32.GetForegroundWindow()
        cur_tid = kernel32.GetCurrentThreadId()
        fg_tid = user32.GetWindowThreadProcessId(fg_hwnd, None) if fg_hwnd else 0
        attached = False
        if fg_tid and fg_tid != cur_tid:
            attached = bool(user32.AttachThreadInput(fg_tid, cur_tid, True))
        try:
            HWND_TOPMOST = -1
            HWND_NOTOPMOST = -2
            SWP_NOMOVE = 0x0002
            SWP_NOSIZE = 0x0001
            SWP_SHOWWINDOW = 0x0040
            user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW)
            user32.BringWindowToTop(hwnd)
            user32.SetForegroundWindow(hwnd)
            user32.SetWindowPos(hwnd, HWND_NOTOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE)
        finally:
            if attached:
                user32.AttachThreadInput(fg_tid, cur_tid, False)
        return True
    except Exception as exc:
        log.debug("Window focus helper error: %s", exc)
        return False


class NovaWebApp:
    """Runs the local UI server, global hotkey, voice engine, and opens the floating app window."""

    def __init__(self) -> None:
        self.settings = Settings.load()
        if not self.settings.remote_pin:
            pin = f"{secrets.randbelow(900000) + 100000}"
            self.settings.remote_pin = pin
            self.settings.save_key("REMOTE_PIN", pin)
        self.contacts = ContactsStore()
        self.voiceprint = VoiceprintStore()
        self.executor = ActionExecutor(self.settings, self.contacts, on_timer_done=self._on_timer_done)
        self.brain = AssistantBrain(self.settings, self.executor)
        self.mobile_brain = MobileBrain(self.settings, self.contacts)
        self._lan_ip = _get_lan_ip()
        self._port = FIXED_UI_PORT
        self.hub = EventHub()
        self.messages: List[dict] = []
        self._msg_seq = 0
        self._msg_lock = threading.Lock()
        self._hotkey_registered = False
        self._stop_event = threading.Event()
        self._browser_proc: Optional[subprocess.Popen] = None
        self._url: Optional[str] = None
        self._open_lock = threading.Lock()
        self._last_open_ts = 0.0
        self._last_listen_ts = 0.0
        self._voice_gen = 0
        self._server = None
        self._laptop_active = bool(self.settings.wake_word_enabled)
        self.alerts: List[dict] = []
        self._alert_seq = 0
        self._failed_pin_count = 0
        self._last_plugged: Optional[bool] = None
        self._low_bat_alerted = False
        self._monitor_started = False

        self.tunnel = TunnelManager(
            port=self._port,
            pin_getter=lambda: self.settings.remote_pin,
            on_url=lambda _url: self.tray.refresh() if hasattr(self, "tray") else None,
        )
        self.tray = TrayController(
            assistant_name=self.settings.assistant_name,
            is_active=lambda: self._laptop_active,
            get_tunnel_url=lambda: self.tunnel.url,
            on_open_ui=self._bring_window_to_front_or_open,
            on_toggle_active=lambda: self._set_laptop_power(not self._laptop_active, open_ui=False),
            on_restart_tunnel=self.tunnel.restart,
            on_quit=self._quit_app,
        )

        self.voice = VoiceEngine(
            self.settings,
            on_wake_command=self._on_wake_command,
            on_wake_detected=self._bring_window_to_front_or_open,
            on_state_change=self._on_voice_state,
            on_error=self._on_voice_error,
        )
        self.voice.external_voice_handler = self._start_browser_voice_after_wake

        self._add_welcome()
        self._register_hotkey()
        if self.settings.wake_word_enabled:
            self.voice.start_wake_listener()
        self._start_security_battery_monitor()

    def _add_alert(self, level: str, title: str, message: str) -> dict:
        self._alert_seq += 1
        entry = {
            "id": self._alert_seq,
            "level": level,
            "title": title,
            "message": message,
            "ts": time.strftime("%I:%M %p"),
        }
        self.alerts.append(entry)
        if len(self.alerts) > 20:
            self.alerts = self.alerts[-20:]
        self.hub.publish({"type": "alert", "alert": entry})
        return entry

    def _start_security_battery_monitor(self) -> None:
        if self._monitor_started:
            return
        self._monitor_started = True

        def _loop() -> None:
            import psutil

            while not self._stop_event.is_set():
                try:
                    if getattr(self.settings, "security_watch_enabled", True):
                        bat = psutil.sensors_battery()
                        if bat is not None:
                            plugged = bool(bat.power_plugged)
                            pct = int(round(bat.percent))
                            thresh = int(getattr(self.settings, "battery_alert_threshold", 20) or 20)
                            if self._last_plugged is True and not plugged:
                                self._add_alert("warn", "Power Watch", f"Laptop charger unplugged ({pct}% battery).")
                            self._last_plugged = plugged
                            if not plugged and pct <= thresh and not self._low_bat_alerted:
                                self._low_bat_alerted = True
                                self._add_alert("warn", "Low Battery", f"Laptop battery dropped to {pct}% — plug in charger.")
                            elif plugged or pct > thresh + 5:
                                self._low_bat_alerted = False
                except Exception:
                    pass
                self._stop_event.wait(12.0)

        threading.Thread(target=_loop, daemon=True).start()

    def _add_welcome(self) -> None:
        if self.brain.is_gemini_ready:
            msg = (
                f"Hey! I'm {self.settings.assistant_name}. Tap the glowing orb, press "
                f"{self.settings.hotkey.upper()}, say \"{self.settings.wake_words[0]}\", or click a quick chip below."
            )
        else:
            msg = (
                f"Hey! I'm {self.settings.assistant_name} in Offline Mode. Open Settings to paste your Gemini API key. "
                "You can already send WhatsApp texts, make Phone Link calls, open apps, and set timers!"
            )
        self.messages.append({"role": "assistant", "text": msg})

    def _set_laptop_power(self, active: bool, open_ui: bool = False) -> None:
        self._laptop_active = bool(active)
        self.voice.set_wake_enabled(self._laptop_active)
        self.settings.wake_word_enabled = self._laptop_active
        self.settings.save_key("WAKE_WORD_ENABLED", "true" if self._laptop_active else "false")
        if self._laptop_active and open_ui:
            threading.Thread(target=self._bring_window_to_front_or_open, daemon=True).start()
        self.tray.refresh()
        header = self._header_state()
        self.hub.publish({"type": "header", "data": header})

    def _quit_app(self) -> None:
        self._stop_event.set()
        if self._server is not None:
            threading.Thread(target=self._server.shutdown, daemon=True).start()

    def _header_state(self) -> dict:
        return {
            "assistant_name": self.settings.assistant_name,
            "gemini_ready": self.brain.is_gemini_ready,
            "wake_word_enabled": self.settings.wake_word_enabled,
            "laptop_active": self._laptop_active,
            "tunnel_url": self.tunnel.url,
            "tts_enabled": self.settings.tts_enabled,
            "voice_lock_enabled": self.settings.voice_lock_enabled and self.voiceprint.is_enrolled,
            "voice_enrolled": self.voiceprint.is_enrolled,
            "wake_words": self.settings.wake_words,
            "hotkey": self.settings.hotkey,
            "demo_mode": bool(getattr(self.settings, "demo_mode", False)),
            "security_watch_enabled": bool(getattr(self.settings, "security_watch_enabled", True)),
            "battery_alert_threshold": int(getattr(self.settings, "battery_alert_threshold", 20)),
            "accent_color": getattr(self.settings, "accent_color", "emerald") or "emerald",
        }

    def _push_message(self, role: str, text: str) -> dict:
        with self._msg_lock:
            self._msg_seq += 1
            entry = {"id": self._msg_seq, "role": role, "text": text}
            self.messages.append(entry)
            if len(self.messages) > 500:
                self.messages = self.messages[-500:]
        self.hub.publish({"type": "message", "id": entry["id"], "role": role, "text": text})
        return entry

    def _push_state(self, state: str, text: Optional[str] = None) -> None:
        if state == "idle" and self.brain.pending is not None:
            text = "Say 'yes' / 'no' or click Confirm / Cancel"
        self.hub.publish({"type": "state", "state": state, "text": text})

    def _process_command_sync(self, text: str, skip_user_id: Optional[int] = None, speak_on_pc: bool = True) -> dict:
        clean = text.strip()
        if not clean:
            return {"ok": False, "reply": "Didn't catch that. Try again?", "pending_prompt": None}
        user_entry = self._push_message("user", clean)
        self._push_state("thinking")
        try:
            reply = self.brain.respond(clean)
        except Exception as exc:
            log.exception("Brain error on %r", clean)
            reply = BrainReply(f"Sorry, I hit an error: {exc}")
        bot_entry = self._handle_reply(reply, speak_on_pc=speak_on_pc)
        return {
            "ok": True,
            "user_id": user_entry["id"],
            "bot_id": bot_entry["id"],
            "reply": reply.text,
            "pending_prompt": reply.pending_action.prompt if reply.pending_action else None,
        }

    def _process_command(self, text: str) -> None:
        clean = text.strip()
        if not clean:
            return
        self._push_message("user", clean)
        self._push_state("thinking")
        threading.Thread(target=self._brain_worker, args=(clean,), daemon=True).start()

    def _brain_worker(self, text: str) -> None:
        try:
            reply = self.brain.respond(text)
        except Exception as exc:
            log.exception("Brain error on %r", text)
            reply = BrainReply(f"Sorry, I hit an error: {exc}")
        self._handle_reply(reply)

    def _handle_reply(self, reply: BrainReply, speak_on_pc: bool = True) -> dict:
        bot_entry = self._push_message("assistant", reply.text)
        self.hub.publish(
            {"type": "confirm", "prompt": reply.pending_action.prompt if reply.pending_action else None}
        )
        if speak_on_pc and self.settings.tts_enabled:
            self.voice.speak(reply.text)
        self._push_state("idle")
        return bot_entry

    def _start_browser_voice_after_wake(self) -> bool:
        """Hand command capture to Edge's modern Web Speech API (waits briefly if window just opened)."""
        # Give a freshly reopened Edge window up to 2.5s to connect SSE
        deadline = time.time() + 2.5
        while self.hub.client_count() == 0 and time.time() < deadline:
            time.sleep(0.1)
        if self.hub.client_count() == 0:
            return False
        log.info("Handing command capture to live browser Speech API.")
        self.voice.pause_wake()
        self.hub.publish({"type": "start_voice", "greet": True})
        self._voice_gen += 1
        gen = self._voice_gen
        # Safety watchdog: auto-resume wake word after 15s only if THIS session didn't finish
        threading.Timer(30.0, lambda: self._voice_watchdog(gen)).start()
        return True

    def _voice_watchdog(self, gen: int) -> None:
        if gen == self._voice_gen and self.voice._in_wake_flow.is_set():
            log.info("Browser voice watchdog: resuming wake word listener.")
            self.voice.resume_wake()
            self._push_state("idle")

    def _trigger_listen(self) -> None:
        now = time.time()
        if now - self._last_listen_ts < 1.0:
            return
        self._last_listen_ts = now
        self._bring_window_to_front_or_open()
        if self.hub.client_count() > 0:
            self.voice.pause_wake()
            self.hub.publish({"type": "start_voice", "greet": False})
            self._voice_gen += 1
            gen = self._voice_gen
            threading.Timer(30.0, lambda: self._voice_watchdog(gen)).start()
        else:
            threading.Thread(target=self._listen_worker, daemon=True).start()

    def _listen_worker(self) -> None:
        self._push_state("listening")
        transcript = self.voice.listen_once()
        if not transcript:
            self._push_state("idle", "Didn't catch anything — tap the orb to try again")
            return
        self._process_command(transcript)

    def _on_wake_command(self, text: str) -> None:
        self._process_command(text)

    def _on_voice_state(self, state: str) -> None:
        self._push_state(state)

    def _on_voice_error(self, message: str) -> None:
        self._push_state("error", message)

    def _on_timer_done(self, message: str) -> None:
        self._push_message("assistant", message)
        self.voice.speak(message)

    def _register_hotkey(self) -> None:
        try:
            import keyboard

            if self._hotkey_registered:
                try:
                    keyboard.unhook_all_hotkeys()
                except Exception:
                    pass
            keyboard.add_hotkey(self.settings.hotkey, self._trigger_listen)
            self._hotkey_registered = True
            log.info("Registered global hotkey: %s", self.settings.hotkey)
        except Exception as exc:
            self._hotkey_registered = False
            log.warning("Could not register global hotkey '%s': %s", self.settings.hotkey, exc)

    def _make_handler(self):
        app = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):  # silence HTTP access logs
                return

            def _send_cors_headers(self) -> None:
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Nova-Pin")

            def do_OPTIONS(self) -> None:
                self.send_response(204)
                self._send_cors_headers()
                self.send_header("Content-Length", "0")
                self.end_headers()

            def _send_json(self, payload: dict, status: int = 200) -> None:
                body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self._send_cors_headers()
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def _read_json(self) -> dict:
                length = int(self.headers.get("Content-Length", "0") or 0)
                if not length:
                    return {}
                raw = self.rfile.read(length)
                try:
                    return json.loads(raw.decode("utf-8"))
                except json.JSONDecodeError:
                    return {}

            def _parsed(self):
                return urllib.parse.urlparse(self.path)

            def _is_direct_local(self) -> bool:
                # Reverse proxies/tunnels (e.g. Cloudflare Tunnel) connect from 127.0.0.1
                # but add proxy headers — always require PIN for proxied/tunnel requests.
                if (
                    self.headers.get("CF-Connecting-IP")
                    or self.headers.get("CF-Ray")
                    or self.headers.get("X-Forwarded-For")
                    or self.headers.get("X-Forwarded-Host")
                    or self.headers.get("X-Forwarded-Proto")
                    or self.headers.get("Forwarded")
                ):
                    return False
                return _is_loopback(self.client_address[0])

            def _is_authorized(self) -> bool:
                if self._is_direct_local():
                    return True
                expected = app.settings.remote_pin or ""
                if not expected:
                    return False
                provided = (self.headers.get("X-Nova-Pin") or "").strip()
                if not provided:
                    qs = urllib.parse.parse_qs(self._parsed().query)
                    provided = (qs.get("pin", [""])[0]).strip()
                ok = bool(provided) and hmac.compare_digest(provided, expected)
                if ok:
                    app._failed_pin_count = 0
                elif provided:
                    app._failed_pin_count += 1
                    if getattr(app.settings, "security_watch_enabled", True) and app._failed_pin_count >= 2:
                        app._add_alert(
                            "warn",
                            "Security Watch",
                            f"Failed mobile PIN attempt #{app._failed_pin_count} from {self.client_address[0]}.",
                        )
                        threading.Thread(target=ActionExecutor.capture_security_snapshot, daemon=True).start()
                return ok

            def do_GET(self) -> None:
                parsed = self._parsed()
                route = parsed.path

                if route == "/" or route.startswith("/index"):
                    html_path = WEB_DIR / "index.html"
                    content = html_path.read_bytes()
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(content)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(content)
                    return

                if route == "/manifest.json":
                    manifest_path = WEB_DIR / "manifest.json"
                    if manifest_path.exists():
                        content = manifest_path.read_bytes()
                        self.send_response(200)
                        self.send_header("Content-Type", "application/manifest+json; charset=utf-8")
                        self.send_header("Content-Length", str(len(content)))
                        self.end_headers()
                        self.wfile.write(content)
                        return

                if route == "/icon.svg":
                    icon_path = WEB_DIR / "icon.svg"
                    if icon_path.exists():
                        content = icon_path.read_bytes()
                        self.send_response(200)
                        self.send_header("Content-Type", "image/svg+xml")
                        self.send_header("Content-Length", str(len(content)))
                        self.end_headers()
                        self.wfile.write(content)
                        return

                if route.startswith("/vendor/"):
                    rel_name = route[len("/vendor/"):].strip("/")
                    vendor_root = (WEB_DIR / "vendor").resolve()
                    target_js = (vendor_root / rel_name).resolve()
                    try:
                        target_js.relative_to(vendor_root)
                    except ValueError:
                        self.send_error(403)
                        return
                    if target_js.exists() and target_js.is_file():
                        content = target_js.read_bytes()
                        self.send_response(200)
                        self.send_header("Content-Type", "application/javascript; charset=utf-8")
                        self.send_header("Content-Length", str(len(content)))
                        self.send_header("Cache-Control", "public, max-age=86400")
                        self.end_headers()
                        self.wfile.write(content)
                        return

                if route == "/api/auth_check":
                    self._send_json(
                        {
                            "is_local": self._is_direct_local(),
                            "authorized": self._is_authorized(),
                            "assistant_name": app.settings.assistant_name,
                        }
                    )
                    return

                if route.startswith("/api/") and not self._is_authorized():
                    self._send_json({"ok": False, "error": "PIN required"}, status=401)
                    return

                if route == "/api/mobile_info":
                    self._send_json(
                        {
                            "remote_enabled": app.settings.remote_enabled,
                            "lan_url": f"http://{app._lan_ip}:{app._port}",
                            "tunnel_url": app.tunnel.url,
                            "pin": app.settings.remote_pin,
                        }
                    )
                    return

                if route == "/api/state":
                    data = app._header_state()
                    data["messages"] = app.messages
                    data["pending_prompt"] = app.brain.pending.prompt if app.brain.pending else None
                    data["is_local"] = self._is_direct_local()
                    data["lan_url"] = f"http://{app._lan_ip}:{app._port}"
                    self._send_json(data)
                    return

                if route == "/api/contacts":
                    self._send_json({"contacts": app.contacts.list_all()})
                    return

                if route == "/api/download":
                    qs = urllib.parse.parse_qs(parsed.query)
                    rel = (qs.get("path", [""])[0]).strip()
                    if not rel:
                        self._send_json({"ok": False, "error": "Missing path parameter"}, status=400)
                        return
                    home = Path.home().resolve()
                    target = Path(rel).expanduser().resolve()
                    try:
                        target.relative_to(home)
                    except ValueError:
                        self._send_json({"ok": False, "error": "Access restricted to user home folder"}, status=403)
                        return
                    if not target.exists() or not target.is_file():
                        self._send_json({"ok": False, "error": "File not found"}, status=404)
                        return
                    raw = target.read_bytes()
                    self.send_response(200)
                    self._send_cors_headers()
                    self.send_header("Content-Type", "application/octet-stream")
                    self.send_header("Content-Disposition", f'attachment; filename="{target.name}"')
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                    return

                if route == "/api/live_screen":
                    import io
                    import pyautogui

                    img = pyautogui.screenshot()
                    img.thumbnail((1280, 1280))
                    buf = io.BytesIO()
                    img.save(buf, format="JPEG", quality=70)
                    raw = buf.getvalue()
                    self.send_response(200)
                    self._send_cors_headers()
                    self.send_header("Content-Type", "image/jpeg")
                    self.send_header("Content-Length", str(len(raw)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(raw)
                    return

                if route == "/api/hud":
                    import psutil

                    bat = psutil.sensors_battery()
                    self._send_json(
                        {
                            "cpu": round(psutil.cpu_percent(interval=None)),
                            "ram": round(psutil.virtual_memory().percent),
                            "battery": round(bat.percent) if bat else None,
                            "charging": bool(bat.power_plugged) if bat else False,
                            "alerts": app.alerts[-5:],
                            "demo_mode": bool(getattr(app.settings, "demo_mode", False)),
                        }
                    )
                    return

                if route == "/api/alerts":
                    self._send_json({"ok": True, "alerts": app.alerts})
                    return

                if route == "/api/clipboard":
                    if getattr(app.settings, "demo_mode", False):
                        self._send_json({"ok": False, "text": "", "error": "Clipboard sync is disabled in Demo Mode."})
                        return
                    import pyperclip

                    txt = pyperclip.paste() or ""
                    self._send_json({"ok": True, "text": txt})
                    return

                if route == "/api/settings":
                    s = app.settings
                    self._send_json(
                        {
                            "gemini_api_key": s.gemini_api_key,
                            "gemini_model": s.gemini_model,
                            "groq_api_key": s.groq_api_key,
                            "groq_model": s.groq_model,
                            "tavily_api_key": s.tavily_api_key,
                            "assistant_name": s.assistant_name,
                            "wake_words": s.wake_words,
                            "hotkey": s.hotkey,
                            "tts_voice": s.tts_voice,
                            "default_country_code": s.default_country_code,
                            "mic_energy_threshold": s.mic_energy_threshold,
                            "whatsapp_auto_send": s.whatsapp_auto_send,
                            "phone_link_auto_dial": s.phone_link_auto_dial,
                            "auto_confirm_risky_actions": s.auto_confirm_risky_actions,
                            "voice_lock_enabled": s.voice_lock_enabled,
                            "voice_enrolled": app.voiceprint.is_enrolled,
                            "voice_samples": app.voiceprint.samples_count,
                            "remote_enabled": s.remote_enabled,
                            "remote_pin": s.remote_pin,
                            "demo_mode": bool(getattr(s, "demo_mode", False)),
                            "security_watch_enabled": bool(getattr(s, "security_watch_enabled", True)),
                            "battery_alert_threshold": int(getattr(s, "battery_alert_threshold", 20)),
                            "accent_color": getattr(s, "accent_color", "emerald") or "emerald",
                            "lan_url": f"http://{app._lan_ip}:{app._port}",
                            "tunnel_url": app.tunnel.url,
                        }
                    )
                    return

                if route == "/api/events":
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.send_header("Cache-Control", "no-cache")
                    self.send_header("Connection", "keep-alive")
                    self.end_headers()
                    q = app.hub.subscribe()
                    try:
                        while not app._stop_event.is_set():
                            try:
                                payload = q.get(timeout=15)
                                self.wfile.write(f"data: {payload}\n\n".encode("utf-8"))
                                self.wfile.flush()
                            except queue.Empty:
                                self.wfile.write(b": keepalive\n\n")
                                self.wfile.flush()
                    except OSError:
                        pass
                    finally:
                        app.hub.unsubscribe(q)
                    return

                self.send_error(404)

            def do_POST(self) -> None:
                if self.path.startswith("/api/") and not self._is_authorized():
                    self._send_json({"ok": False, "error": "PIN required"}, status=401)
                    return

                data = self._read_json()

                if self.path == "/api/mobile_command":
                    text = str(data.get("text", ""))
                    log.info("HTTP /api/mobile_command: %r", text[:120])
                    result = app.mobile_brain.respond(text)
                    self._send_json(result)
                    return

                if self.path == "/api/send":
                    text = str(data.get("text", ""))
                    is_remote = not self._is_direct_local()
                    log.info("HTTP /api/send (remote=%s): %r", is_remote, text[:120])
                    app.voice.resume_wake()
                    res = app._process_command_sync(text, speak_on_pc=not is_remote)
                    self._send_json(res)
                    return

                if self.path == "/api/listen":
                    app._trigger_listen()
                    self._send_json({"ok": True})
                    return

                if self.path == "/api/listen_py":
                    threading.Thread(target=app._listen_worker, daemon=True).start()
                    self._send_json({"ok": True})
                    return

                if self.path == "/api/voice_done":
                    app.voice.resume_wake()
                    app._push_state("idle")
                    self._send_json({"ok": True})
                    return

                if self.path == "/api/voice_pause":
                    app.voice.pause_wake()
                    self._send_json({"ok": True})
                    return

                if self.path == "/api/confirm":
                    approved = bool(data.get("approved", False))
                    app.hub.publish({"type": "confirm", "prompt": None})
                    reply = app.brain.confirm_pending(approved)
                    app._handle_reply(reply)
                    self._send_json(
                        {
                            "ok": True,
                            "reply": reply.text,
                            "pending_prompt": reply.pending_action.prompt if reply.pending_action else None,
                        }
                    )
                    return

                if self.path == "/api/laptop_power":
                    active = bool(data.get("active", True))
                    open_ui = bool(data.get("open_ui", False))
                    app._set_laptop_power(active, open_ui=open_ui)
                    self._send_json(
                        {
                            "ok": True,
                            "active": app._laptop_active,
                            "tunnel_url": app.tunnel.url,
                            "lan_url": f"http://{app._lan_ip}:{app._port}",
                        }
                    )
                    return

                if self.path == "/api/toggle_wake":
                    enabled = bool(data.get("enabled", True))
                    app.voice.set_wake_enabled(enabled)
                    app.settings.wake_word_enabled = enabled
                    app.settings.save_key("WAKE_WORD_ENABLED", "true" if enabled else "false")
                    self._send_json(app._header_state())
                    return

                if self.path == "/api/toggle_tts":
                    enabled = bool(data.get("enabled", True))
                    app.settings.tts_enabled = enabled
                    app.settings.save_key("TTS_ENABLED", "true" if enabled else "false")
                    header = app._header_state()
                    app.hub.publish({"type": "header", "data": header})
                    self._send_json(header)
                    return

                if self.path == "/api/clear":
                    log.info("HTTP /api/clear (remote=%s)", not self._is_direct_local())
                    app.brain.clear_history()
                    app.messages.clear()
                    app._add_welcome()
                    for m in app.messages:
                        app.hub.publish({"type": "message", "role": m["role"], "text": m["text"]})
                    self._send_json({"ok": True})
                    return

                if self.path == "/api/contacts/add":
                    name = str(data.get("name", "")).strip()
                    phone = str(data.get("phone", "")).strip()
                    raw_aliases = str(data.get("aliases", ""))
                    aliases = [a.strip() for a in raw_aliases.split(",") if a.strip()]
                    if name and phone:
                        app.contacts.add_or_update(name, phone, aliases, app.settings.default_country_code)
                    self._send_json({"ok": True, "contacts": app.contacts.list_all()})
                    return

                if self.path == "/api/contacts/delete":
                    app.contacts.delete(str(data.get("name", "")))
                    self._send_json({"ok": True, "contacts": app.contacts.list_all()})
                    return

                if self.path == "/api/test_voice":
                    app.voice.speak(str(data.get("text", "Hello! I am Nova.")))
                    self._send_json({"ok": True})
                    return

                if self.path == "/api/voiceprint/enroll":
                    import numpy as np

                    raw_samples = data.get("samples", [])
                    sr = int(data.get("sample_rate", 16000))
                    arrays = [np.array(s, dtype=np.float32) for s in raw_samples if isinstance(s, list) and s]
                    ok, msg = app.voiceprint.enroll_from_samples(arrays, sr=sr)
                    if ok:
                        app.settings.voice_lock_enabled = True
                        app.settings.save_key("VOICE_LOCK_ENABLED", "true")
                        app.hub.publish({"type": "header", "data": app._header_state()})
                    self._send_json({"ok": ok, "message": msg, "samples": app.voiceprint.samples_count})
                    return

                if self.path == "/api/voiceprint/verify":
                    import numpy as np

                    if not (app.settings.voice_lock_enabled and app.voiceprint.is_enrolled):
                        self._send_json({"ok": True, "similarity": 1.0, "enabled": False})
                        return
                    pcm = np.array(data.get("samples", []), dtype=np.float32)
                    sr = int(data.get("sample_rate", 16000))
                    ok, sim = app.voiceprint.verify(pcm, sr=sr)
                    self._send_json({"ok": ok, "similarity": round(sim, 3), "enabled": True})
                    return

                if self.path == "/api/voiceprint/clear":
                    app.voiceprint.clear()
                    app.settings.voice_lock_enabled = False
                    app.settings.save_key("VOICE_LOCK_ENABLED", "false")
                    app.hub.publish({"type": "header", "data": app._header_state()})
                    self._send_json({"ok": True})
                    return

                if self.path == "/api/clipboard":
                    if getattr(app.settings, "demo_mode", False):
                        self._send_json({"ok": False, "error": "Clipboard sync is disabled in Demo Mode."})
                        return
                    import pyperclip

                    txt = str(data.get("text", ""))
                    pyperclip.copy(txt)
                    pasted = False
                    if data.get("paste") and txt:
                        import pyautogui

                        pyautogui.FAILSAFE = False
                        pyautogui.hotkey("ctrl", "v")
                        pasted = True
                    self._send_json({"ok": True, "pasted": pasted, "message": "Pasted to laptop." if pasted else "Synced to laptop clipboard."})
                    return

                if self.path == "/api/speedup":
                    res = app.executor.execute("optimize_laptop", {"clean_temp": True, "kill_hogs": bool(data.get("kill_hogs", False))})
                    self._send_json(res)
                    return

                if self.path == "/api/speedtest":
                    res = app.executor.execute("speed_test", {})
                    self._send_json(res)
                    return

                if self.path == "/api/quick_toggle":
                    res = app.executor.execute("quick_toggle", {"setting": str(data.get("setting", ""))})
                    self._send_json(res)
                    return

                if self.path == "/api/alerts/clear":
                    app.alerts.clear()
                    self._send_json({"ok": True})
                    return

                if self.path == "/api/demo_mode":
                    enabled = bool(data.get("enabled", False))
                    app.settings.save_key("DEMO_MODE", "true" if enabled else "false")
                    app.settings = Settings.load()
                    app.brain.reload_settings(app.settings)
                    header = app._header_state()
                    app.hub.publish({"type": "header", "data": header})
                    self._send_json(header)
                    return

                if self.path == "/api/settings":
                    for key in (
                        "GEMINI_API_KEY",
                        "GEMINI_MODEL",
                        "GROQ_API_KEY",
                        "GROQ_MODEL",
                        "TAVILY_API_KEY",
                        "ASSISTANT_NAME",
                        "WAKE_WORDS",
                        "HOTKEY",
                        "TTS_VOICE",
                        "DEFAULT_COUNTRY_CODE",
                        "MIC_ENERGY_THRESHOLD",
                        "WHATSAPP_AUTO_SEND",
                        "PHONE_LINK_AUTO_DIAL",
                        "AUTO_CONFIRM_RISKY_ACTIONS",
                        "VOICE_LOCK_ENABLED",
                        "REMOTE_ENABLED",
                        "REMOTE_PIN",
                        "DEMO_MODE",
                        "SECURITY_WATCH_ENABLED",
                        "BATTERY_ALERT_THRESHOLD",
                        "ACCENT_COLOR",
                    ):
                        if key in data and str(data[key]) != "":
                            app.settings.save_key(key, str(data[key]))
                    app.settings = Settings.load()
                    app.brain.reload_settings(app.settings)
                    app.mobile_brain.settings = app.settings
                    app.voice.update_settings(app.settings)
                    app._register_hotkey()
                    header = app._header_state()
                    app.hub.publish({"type": "header", "data": header})
                    self._send_json(header)
                    return

                self.send_error(404)

        return Handler

    def _bring_window_to_front_or_open(self) -> None:
        """Restore existing Nova window, or reopen it automatically if closed."""
        title = f"{self.settings.assistant_name} — AI Assistant"
        if _focus_nova_window(title):
            log.info("Focused existing Nova window.")
            return
        if self._url:
            with self._open_lock:
                now = time.time()
                if now - self._last_open_ts < 3.0:
                    return
                if not _focus_nova_window(title):
                    self._last_open_ts = now
                    self._open_window(self._url)

    def _open_window(self, url: str) -> None:
        browser = _find_app_browser()
        sw, sh = _get_screen_size()
        win_w = min(940, max(440, sw - 80))
        win_h = min(690, max(540, sh - 90))
        pos_x = max(16, (sw - win_w) // 2)
        pos_y = max(16, (sh - win_h - 32) // 2)

        if browser:
            APP_PROFILE_DIR.mkdir(parents=True, exist_ok=True)
            cmd = [
                browser,
                f"--app={url}",
                f"--window-size={win_w},{win_h}",
                f"--window-position={pos_x},{pos_y}",
                f"--user-data-dir={APP_PROFILE_DIR}",
                "--no-first-run",
                "--no-default-browser-check",
                "--disable-features=TranslateUI",
                "--disable-extensions",
                "--no-proxy-server",
            ]
            self._browser_proc = subprocess.Popen(cmd)
            log.info("Opened modern UI window via %s at %s", browser, url)
        else:
            webbrowser.open(url)
            log.info("Opened modern UI in default browser at %s", url)

    def run(self, open_browser: bool = True) -> None:
        bind_host = "0.0.0.0" if self.settings.remote_enabled else "127.0.0.1"
        port = _pick_free_port(bind_host=bind_host)
        self._port = port
        self.tunnel._port = port
        server = QuietHTTPServer((bind_host, port), self._make_handler())
        self._server = server
        self._url = f"http://127.0.0.1:{port}/"
        if self.settings.remote_enabled and "--no-tunnel" not in sys.argv:
            self.tunnel.start()
        if "--no-tray" not in sys.argv:
            self.tray.start()
        if self.settings.remote_enabled:
            log.info(
                "Nova UI server running locally at %s and on Wi-Fi at http://%s:%d (PIN=%s)",
                self._url,
                self._lan_ip,
                port,
                self.settings.remote_pin,
            )
        else:
            log.info("Nova UI server running at %s", self._url)

        if open_browser:
            threading.Timer(0.25, lambda: self._open_window(self._url)).start()

        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            self._stop_event.set()
            self.tunnel.stop()
            self.tray.stop()
            self.voice.stop()
            server.server_close()
            try:
                import keyboard

                keyboard.unhook_all_hotkeys()
            except Exception:
                pass
