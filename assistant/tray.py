"""Windows System Tray controller so Nova runs silently on startup without any terminal or IDE."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
from pathlib import Path
from typing import TYPE_CHECKING, Optional

from .logger import get_logger

if TYPE_CHECKING:
    from .web_app import NovaWebApp

log = get_logger("nova.tray")


def _build_tray_icon_image(active: bool = True):
    """Draw a crisp 64x64 Nova bot icon for the Windows System Tray."""
    from PIL import Image, ImageDraw

    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    # Antenna
    d.line([(32, 12), (32, 4)], fill=(99, 102, 241, 255), width=4)
    ant_col = (14, 165, 233, 255) if active else (148, 163, 184, 255)
    d.ellipse([27, 1, 37, 11], fill=ant_col)

    # White Pearl bot head
    d.rounded_rectangle([8, 14, 56, 56], radius=16, fill=(255, 255, 255, 255), outline=(99, 102, 241, 255), width=3)
    # Dark visor
    d.rounded_rectangle([14, 22, 50, 48], radius=10, fill=(15, 23, 42, 255))

    # Eyes
    eye_col = (56, 189, 248, 255) if active else (148, 163, 184, 255)
    if active:
        d.rounded_rectangle([20, 29, 28, 41], radius=4, fill=eye_col)
        d.rounded_rectangle([36, 29, 44, 41], radius=4, fill=eye_col)
    else:
        d.rounded_rectangle([20, 34, 28, 37], radius=2, fill=eye_col)
        d.rounded_rectangle([36, 34, 44, 37], radius=2, fill=eye_col)

    return img


class NovaTray:
    """Manages the pystray icon in the Windows notification area."""

    def __init__(self, app: "NovaWebApp") -> None:
        self.app = app
        self._icon = None
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        try:
            import pystray
        except Exception as exc:
            log.warning("pystray unavailable, running without tray icon: %s", exc)
            return

        def _open_ui(_icon, _item):
            self.app.set_standby(False, open_ui=True)

        def _set_active(_icon, _item):
            self.app.set_standby(False, open_ui=False)
            self.refresh()

        def _set_standby(_icon, _item):
            self.app.set_standby(True)
            self.refresh()

        def _copy_tailscale(_icon, _item):
            url = self.app.tailscale_url
            if not url:
                url = f"http://{self.app._lan_ip}:{self.app._port}"
            try:
                import pyperclip

                pyperclip.copy(url)
                self.app._push_state("idle", f"Copied link: {url}")
            except Exception:
                pass

        def _copy_lan(_icon, _item):
            url = f"http://{self.app._lan_ip}:{self.app._port}"
            try:
                import pyperclip

                pyperclip.copy(url)
                self.app._push_state("idle", f"Copied Wi-Fi link: {url}")
            except Exception:
                pass

        def _restart(_icon, _item):
            try:
                root = Path(__file__).resolve().parent.parent
                py = root / ".venv" / "Scripts" / "pythonw.exe"
                exe = str(py) if py.exists() else sys.executable
                subprocess.Popen(
                    [exe, str(root / "main.py"), "--background"],
                    cwd=str(root),
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            except Exception as exc:
                log.error("Tray restart failed: %s", exc)
            self.app.shutdown()

        def _quit(_icon, _item):
            self.app.shutdown()

        menu = pystray.Menu(
            pystray.MenuItem("Open Nova", _open_ui, default=True),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Start (Active Mode)", _set_active, checked=lambda _i: not self.app.standby),
            pystray.MenuItem("Standby (Quiet Mode)", _set_standby, checked=lambda _i: self.app.standby),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Copy Tailscale Mobile Link", _copy_tailscale),
            pystray.MenuItem("Copy Wi-Fi Mobile Link", _copy_lan),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Restart Nova", _restart),
            pystray.MenuItem("Quit Nova", _quit),
        )

        self._icon = pystray.Icon(
            "NovaAssistant",
            _build_tray_icon_image(active=not self.app.standby),
            f"{self.app.settings.assistant_name} — Ready",
            menu,
        )
        self._thread = threading.Thread(target=self._icon.run, daemon=True)
        self._thread.start()
        log.info("Windows System Tray icon started.")

    def refresh(self) -> None:
        if self._icon is None:
            return
        try:
            self._icon.icon = _build_tray_icon_image(active=not self.app.standby)
            mode = "Standby" if self.app.standby else "Active"
            self._icon.title = f"{self.app.settings.assistant_name} — {mode}"
        except Exception:
            pass

    def stop(self) -> None:
        if self._icon is not None:
            try:
                self._icon.stop()
            except Exception:
                pass
            self._icon = None
