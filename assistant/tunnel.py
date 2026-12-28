"""Hidden Cloudflare tunnel manager, encrypted URL sync, and Windows System Tray icon."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Callable, Optional

from .config import BASE_DIR
from .logger import get_logger

log = get_logger("nova.tunnel")

TUNNEL_JSON_PATH = BASE_DIR / "docs" / "tunnel.json"
MOBILE_PWA_URL = "https://abddeveloper-hub.github.io/nova-assistance/"

_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_TRYCLOUDFLARE_RE = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com", re.IGNORECASE)
_LHR_RE = re.compile(r"https://[a-z0-9.-]+\.lhr\.life", re.IGNORECASE)


def find_ssh() -> Optional[str]:
    """Return path to built-in Windows OpenSSH ssh.exe if available."""
    for p in (r"C:\Windows\System32\OpenSSH\ssh.exe", shutil.which("ssh")):
        if p and os.path.exists(p):
            return p
    return None


def find_cloudflared() -> Optional[str]:
    """Return path to cloudflared.exe if installed."""
    candidates = [
        r"C:\Program Files (x86)\cloudflared\cloudflared.exe",
        r"C:\Program Files\cloudflared\cloudflared.exe",
        os.path.expandvars(r"%LocalAppData%\cloudflared\cloudflared.exe"),
        shutil.which("cloudflared"),
    ]
    for path in candidates:
        if path and os.path.exists(path):
            return path
    return None


def encrypt_tunnel_payload(url: str, pin: str) -> dict:
    """Encrypt the tunnel URL with AES-256-GCM derived from REMOTE_PIN (WebCrypto compatible)."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    salt = os.urandom(16)
    iv = os.urandom(12)
    key = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt, 50_000, dklen=32)
    ct = AESGCM(key).encrypt(iv, url.encode("utf-8"), None)
    return {
        "v": 1,
        "salt": base64.b64encode(salt).decode("ascii"),
        "iv": base64.b64encode(iv).decode("ascii"),
        "ct": base64.b64encode(ct).decode("ascii"),
        "updated_at": int(time.time()),
    }


def _git_no_window(*args: str, timeout: int = 20) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args],
        cwd=str(BASE_DIR),
        capture_output=True,
        text=True,
        timeout=timeout,
        creationflags=_CREATE_NO_WINDOW,
    )


class TunnelManager:
    """Runs cloudflared silently without a console window and syncs the encrypted URL."""

    def __init__(self, port: int, pin_getter: Callable[[], str], on_url: Optional[Callable[[str], None]] = None) -> None:
        self._port = port
        self._pin_getter = pin_getter
        self._on_url = on_url
        self._stop_event = threading.Event()
        self._proc: Optional[subprocess.Popen] = None
        self._thread: Optional[threading.Thread] = None
        self._watchdog_thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self.url: str = ""
        self._url_ts: float = 0.0
        self._prefer_lhr_until: float = 0.0
        self.last_error: str = ""

    def start(self) -> None:
        if not (self._thread and self._thread.is_alive()):
            self._stop_event.clear()
            self._thread = threading.Thread(target=self._run_loop, daemon=True)
            self._thread.start()
        if not (self._watchdog_thread and self._watchdog_thread.is_alive()):
            self._watchdog_thread = threading.Thread(target=self._watchdog_loop, daemon=True)
            self._watchdog_thread.start()

    def _wait_and_publish(self, url: str) -> None:
        # Wait before first DNS/HTTP probe so resolvers don't cache NXDOMAIN (60s TTL) during rollout.
        if ".lhr.life" in url:
            if self._stop_event.wait(2.5) or url != self.url:
                return
            if not self._stop_event.is_set():
                self._publish_encrypted_url(url)
            return
        # Cloudflare quick tunnels can take ~20-30s to propagate globally
        if self._stop_event.wait(26.0) or url != self.url:
            return
        if self._is_tunnel_healthy(url) is False:
            if self._stop_event.wait(10.0) or url != self.url:
                return
            if self._is_tunnel_healthy(url) is False:
                log.warning("Cloudflare tunnel %s failed DNS/health check; switching to localhost.run fallback...", url)
                self._prefer_lhr_until = time.time() + 600.0
                self.url = ""
                self.restart()
                return
        if url == self.url and not self._stop_event.is_set():
            self._publish_encrypted_url(url)

    def _is_tunnel_healthy(self, url: str) -> Optional[bool]:
        """Return True if tunnel is healthy, False if Cloudflare expired/530/502 it, None if offline."""
        host = urllib.parse.urlparse(url).hostname or ""
        if not host:
            return None
        try:
            doh_req = urllib.request.Request(
                f"https://1.1.1.1/dns-query?name={urllib.parse.quote(host)}&type=A",
                headers={"Accept": "application/dns-json"},
            )
            with urllib.request.urlopen(doh_req, timeout=5) as resp:
                doh = json.loads(resp.read().decode("utf-8"))
            if doh.get("Status") != 0 or not doh.get("Answer"):
                return False
        except Exception:
            return None  # Internet unreachable right now; don't restart

        try:
            req = urllib.request.Request(f"{url}/api/auth_check")
            with urllib.request.urlopen(req, timeout=8) as resp:
                return resp.status == 200
        except urllib.error.HTTPError as he:
            if he.code in (502, 503, 530, 404):
                return False
            return True
        except Exception:
            if ".lhr.life" in url:
                return False
            return True  # Local router DNS may lag briefly on trycloudflare; rely on DoH above

    def _watchdog_loop(self) -> None:
        last_tick = time.time()
        fail_streak = 0
        no_url_ticks = 0
        while not self._stop_event.wait(40.0):
            now = time.time()
            woke_from_sleep = (now - last_tick) > 75.0
            last_tick = now
            if not self.url:
                no_url_ticks += 1
                if no_url_ticks >= 2:
                    no_url_ticks = 0
                    log.warning("Tunnel had no live URL for >80s; restarting cloudflared...")
                    self.restart()
                continue
            no_url_ticks = 0
            if (now - self._url_ts) < 40.0:
                fail_streak = 0
                continue
            healthy = self._is_tunnel_healthy(self.url)
            if healthy is False:
                fail_streak += 1
                if woke_from_sleep or fail_streak >= 2:
                    log.warning("Tunnel %s expired/disconnected; auto-restarting tunnel...", self.url)
                    fail_streak = 0
                    self.url = ""
                    self.restart()
            else:
                fail_streak = 0

    def restart(self) -> None:
        self.stop_process()
        if not (self._thread and self._thread.is_alive()):
            self.start()

    def stop_process(self) -> None:
        with self._lock:
            proc = self._proc
            self._proc = None
        if proc and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass

    def stop(self) -> None:
        self._stop_event.set()
        self.stop_process()

    def _publish_encrypted_url(self, url: str) -> None:
        pin = (self._pin_getter() or "").strip()
        if not pin:
            return
        try:
            payload = encrypt_tunnel_payload(url, pin)
            TUNNEL_JSON_PATH.parent.mkdir(parents=True, exist_ok=True)
            TUNNEL_JSON_PATH.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

            # Push ONLY docs/tunnel.json without touching any other modified/staged files
            rel = "docs/tunnel.json"
            _git_no_window("add", rel, timeout=10)
            c = _git_no_window("commit", "--only", rel, "-m", "chore: sync encrypted tunnel link", timeout=15)
            if c.returncode == 0 or "nothing to commit" in (c.stdout + c.stderr).lower():
                p = _git_no_window("push", "origin", "main", timeout=45)
                if p.returncode != 0:
                    _git_no_window("pull", "--rebase", "--autostash", "origin", "main", timeout=30)
                    p = _git_no_window("push", "origin", "main", timeout=45)
                if p.returncode == 0:
                    log.info("Synced encrypted tunnel pointer to GitHub for %s", url)
                else:
                    log.warning("Tunnel git push skipped: %s", (p.stderr or p.stdout).strip()[:160])
        except Exception as exc:
            log.warning("Could not sync encrypted tunnel URL: %s", exc)

    def _run_loop(self) -> None:
        cf_exe = find_cloudflared()
        ssh_exe = find_ssh()
        if not cf_exe and not ssh_exe:
            self.last_error = "No tunnel binary installed"
            log.info("Neither cloudflared nor ssh found; skipping automatic tunnel.")
            return

        while not self._stop_event.is_set():
            self.last_error = ""
            use_lhr = (not cf_exe) or (bool(ssh_exe) and time.time() < self._prefer_lhr_until)
            try:
                if not use_lhr:
                    subprocess.run(
                        ["taskkill", "/F", "/IM", "cloudflared.exe"],
                        capture_output=True,
                        creationflags=_CREATE_NO_WINDOW,
                    )
                    cmd = [cf_exe, "tunnel", "--no-autoupdate", "--url", f"http://127.0.0.1:{self._port}"]
                    proc = subprocess.Popen(
                        cmd,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT,
                        text=True,
                        encoding="utf-8",
                        errors="replace",
                        creationflags=_CREATE_NO_WINDOW,
                    )
                    with self._lock:
                        self._proc = proc
                    log.info("Started hidden Cloudflare tunnel targeting 127.0.0.1:%d", self._port)

                    assert proc.stdout is not None
                    for line in proc.stdout:
                        if self._stop_event.is_set():
                            break
                        m = _TRYCLOUDFLARE_RE.search(line)
                        if m:
                            new_url = m.group(0).rstrip("/")
                            if new_url != self.url:
                                self.url = new_url
                                self._url_ts = time.time()
                                log.info("Live hidden tunnel URL: %s", new_url)
                                if self._on_url:
                                    try:
                                        self._on_url(new_url)
                                    except Exception:
                                        pass
                                threading.Thread(
                                    target=self._wait_and_publish,
                                    args=(new_url,),
                                    daemon=True,
                                ).start()
                        elif "ERR " in line or "failed to request quick Tunnel" in line:
                            log.warning("Cloudflare: %s", line.strip()[:160])
                    proc.wait()
                else:
                    lhr_log = BASE_DIR / "logs" / "lhr_tunnel.log"
                    lhr_log.parent.mkdir(parents=True, exist_ok=True)
                    lhr_log.write_text("", encoding="utf-8")
                    cmd = [
                        ssh_exe,
                        "-T",
                        "-o", "StrictHostKeyChecking=no",
                        "-o", "UserKnownHostsFile=NUL",
                        "-o", "ServerAliveInterval=30",
                        "-o", "ConnectTimeout=10",
                        "-o", "ExitOnForwardFailure=yes",
                        "-R", f"80:127.0.0.1:{self._port}",
                        "nokey@localhost.run",
                        "--", "--output", "json",
                    ]
                    with lhr_log.open("w", encoding="utf-8") as lhr_f:
                        proc = subprocess.Popen(
                            cmd,
                            stdin=subprocess.DEVNULL,
                            stdout=lhr_f,
                            stderr=subprocess.STDOUT,
                            creationflags=_CREATE_NO_WINDOW,
                        )
                        with self._lock:
                            self._proc = proc
                        log.info("Started hidden localhost.run tunnel targeting 127.0.0.1:%d", self._port)
                        while proc.poll() is None and not self._stop_event.is_set():
                            try:
                                txt = lhr_log.read_text(encoding="utf-8", errors="replace")
                            except Exception:
                                txt = ""
                            m = _LHR_RE.search(txt)
                            if m:
                                new_url = m.group(0).rstrip("/")
                                if new_url != self.url:
                                    self.url = new_url
                                    self._url_ts = time.time()
                                    log.info("Live hidden tunnel URL: %s", new_url)
                                    if self._on_url:
                                        try:
                                            self._on_url(new_url)
                                        except Exception:
                                            pass
                                    threading.Thread(
                                        target=self._wait_and_publish,
                                        args=(new_url,),
                                        daemon=True,
                                    ).start()
                            if self._stop_event.wait(0.8):
                                break
            except Exception as exc:
                self.last_error = str(exc)
                log.warning("Hidden tunnel error: %s", exc)

            if not self._stop_event.is_set():
                time.sleep(4.0)


class TrayController:
    """Windows System Tray icon for controlling Nova without any terminal or IDE tasks."""

    def __init__(
        self,
        assistant_name: str,
        is_active: Callable[[], bool],
        get_tunnel_url: Callable[[], str],
        on_open_ui: Callable[[], None],
        on_toggle_active: Callable[[], None],
        on_restart_tunnel: Callable[[], None],
        on_quit: Callable[[], None],
    ) -> None:
        self._name = assistant_name
        self._is_active = is_active
        self._get_tunnel_url = get_tunnel_url
        self._on_open_ui = on_open_ui
        self._on_toggle_active = on_toggle_active
        self._on_restart_tunnel = on_restart_tunnel
        self._on_quit = on_quit
        self._icon = None
        self._thread: Optional[threading.Thread] = None

    @staticmethod
    def _build_icon_image():
        from PIL import Image, ImageDraw

        img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        # Pearl-indigo rounded robot badge
        d.rounded_rectangle((4, 8, 60, 58), radius=18, fill=(99, 102, 241, 255))
        d.rounded_rectangle((10, 14, 54, 52), radius=14, fill=(255, 255, 255, 255))
        d.rounded_rectangle((14, 20, 50, 46), radius=10, fill=(15, 23, 42, 255))
        # Glowing cyan eyes
        d.ellipse((20, 27, 29, 38), fill=(56, 189, 248, 255))
        d.ellipse((35, 27, 44, 38), fill=(56, 189, 248, 255))
        # Antenna dot
        d.ellipse((29, 1, 35, 7), fill=(236, 72, 153, 255))
        return img

    def _copy_text(self, value: str) -> None:
        try:
            import pyperclip

            pyperclip.copy(value)
        except Exception:
            pass

    def refresh(self) -> None:
        if self._icon is not None:
            try:
                self._icon.update_menu()
            except Exception:
                pass

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._icon is not None:
            try:
                self._icon.stop()
            except Exception:
                pass

    def _run(self) -> None:
        try:
            import pystray

            menu = pystray.Menu(
                pystray.MenuItem(
                    lambda _item: f"{self._name} • {'Active' if self._is_active() else 'Standby'}",
                    lambda _icon, _item: None,
                    enabled=False,
                ),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("Open Nova Window", lambda _icon, _item: self._on_open_ui(), default=True),
                pystray.MenuItem(
                    lambda _item: "Pause to Standby" if self._is_active() else "Activate Nova",
                    lambda _icon, _item: self._on_toggle_active(),
                ),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem(
                    "Copy Mobile PWA Link",
                    lambda _icon, _item: self._copy_text(MOBILE_PWA_URL),
                ),
                pystray.MenuItem(
                    lambda _item: "Copy Laptop Tunnel URL" if self._get_tunnel_url() else "Tunnel Starting...",
                    lambda _icon, _item: self._copy_text(self._get_tunnel_url()) if self._get_tunnel_url() else None,
                    enabled=lambda _item: bool(self._get_tunnel_url()),
                ),
                pystray.MenuItem("Restart Mobile Tunnel", lambda _icon, _item: self._on_restart_tunnel()),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("Quit Nova", lambda _icon, _item: self._on_quit()),
            )
            self._icon = pystray.Icon(
                "nova_assistant",
                self._build_icon_image(),
                f"{self._name} AI Assistant",
                menu,
            )
            self._icon.run()
        except Exception as exc:
            log.warning("System tray unavailable: %s", exc)
