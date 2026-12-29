"""Full Windows desktop actions: WhatsApp, Phone Link, apps (incl. Start Menu scan), files, clipboard, typing, windows, brightness, volume, media, YouTube, weather, notes, timers, system, power."""

from __future__ import annotations

import ctypes
import datetime as dt
import difflib
import json
import os
import re
import subprocess
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path
from typing import Callable, Dict, List, Optional

from .config import BASE_DIR, ContactsStore, Settings
from .logger import get_logger

log = get_logger("nova.actions")

NOTES_PATH = BASE_DIR / "notes.json"
REMINDERS_PATH = BASE_DIR / "reminders.json"

RISKY_ACTIONS = {
    "send_whatsapp_message",
    "make_whatsapp_call",
    "make_phone_call",
    "lock_screen",
    "power_action",
}

APP_MAP: Dict[str, tuple] = {
    "whatsapp": ("uri", "whatsapp:"),
    "whats app": ("uri", "whatsapp:"),
    "whats": ("uri", "whatsapp:"),
    "wa": ("uri", "whatsapp:"),
    "phone link": ("uri", "ms-phone:"),
    "phone": ("uri", "ms-phone:"),
    "settings": ("uri", "ms-settings:"),
    "camera": ("uri", "microsoft.windows.camera:"),
    "calculator": ("exe", "calc.exe"),
    "calc": ("exe", "calc.exe"),
    "notepad": ("exe", "notepad.exe"),
    "paint": ("exe", "mspaint.exe"),
    "explorer": ("exe", "explorer.exe"),
    "file explorer": ("exe", "explorer.exe"),
    "files": ("exe", "explorer.exe"),
    "task manager": ("exe", "taskmgr.exe"),
    "cmd": ("exe", "cmd.exe"),
    "command prompt": ("exe", "cmd.exe"),
    "powershell": ("exe", "powershell.exe"),
    "terminal": ("exe", "wt.exe"),
    "clock": ("uri", "ms-clock:"),
    "calendar": ("uri", "outlookcal:"),
    "store": ("uri", "ms-windows-store:"),
    "microsoft store": ("uri", "ms-windows-store:"),
    "edge": ("path", [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        "msedge.exe",
    ]),
    "microsoft edge": ("path", [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        "msedge.exe",
    ]),
    "chrome": ("path", [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        "chrome.exe",
    ]),
    "google chrome": ("path", [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        "chrome.exe",
    ]),
    "vs code": ("exe", "code"),
    "vscode": ("exe", "code"),
    "code": ("exe", "code"),
    "spotify": ("uri", "spotify:"),
    "discord": ("uri", "discord:"),
    "telegram": ("uri", "tg:"),
    "youtube": ("url", "https://www.youtube.com"),
    "yt": ("url", "https://www.youtube.com"),
    "instagram": ("url", "https://www.instagram.com"),
    "insta": ("url", "https://www.instagram.com"),
    "linkedin": ("url", "https://www.linkedin.com"),
    "gemini": ("url", "https://gemini.google.com"),
    "gmail": ("url", "https://mail.google.com"),
    "chatgpt": ("url", "https://chatgpt.com"),
    "chat gpt": ("url", "https://chatgpt.com"),
    "google": ("url", "https://www.google.com"),
}

_UWP_CACHE: Optional[List[tuple[str, str]]] = None

FOLDER_MAP = {
    "desktop": lambda: Path.home() / "OneDrive" / "Desktop" if (Path.home() / "OneDrive" / "Desktop").exists() else Path.home() / "Desktop",
    "downloads": lambda: Path.home() / "Downloads",
    "documents": lambda: Path.home() / "OneDrive" / "Documents" if (Path.home() / "OneDrive" / "Documents").exists() else Path.home() / "Documents",
    "pictures": lambda: Path.home() / "OneDrive" / "Pictures" if (Path.home() / "OneDrive" / "Pictures").exists() else Path.home() / "Pictures",
    "music": lambda: Path.home() / "Music",
    "videos": lambda: Path.home() / "Videos",
    "screenshots": lambda: Path.home() / "Pictures" / "Nova Screenshots",
    "home": lambda: Path.home(),
}


def _get_uwp_apps() -> List[tuple[str, str]]:
    global _UWP_CACHE
    if _UWP_CACHE is not None:
        return _UWP_CACHE
    try:
        ps = "Get-StartApps | ConvertTo-Json -Compress"
        out = subprocess.check_output(["powershell", "-NoProfile", "-Command", ps], text=True, timeout=6)
        data = json.loads(out)
        if isinstance(data, dict):
            data = [data]
        parsed = []
        for item in data:
            name = str(item.get("Name", "")).strip()
            app_id = str(item.get("AppID", "")).strip()
            if name and app_id:
                parsed.append((name, app_id))
        _UWP_CACHE = parsed
        return parsed
    except Exception as exc:
        log.debug("Get-StartApps lookup failed: %s", exc)
        return []


def _find_uwp_app_id(query: str) -> Optional[tuple[str, str]]:
    """Find any Windows Store / UWP / PWA app via cached Get-StartApps with strict token scoring."""
    q = query.strip().lower()
    if q == "chat gpt":
        q = "chatgpt"
    elif q == "codex":
        q = "chatgpt"
    if not q:
        return None
    stopwords = {"the", "a", "an", "in", "on", "it", "to", "of", "for", "and", "my", "app"}
    q_words = [w for w in re.findall(r"[a-z0-9]+", q) if w not in stopwords and len(w) >= 2]
    if not q_words:
        return None
    best: Optional[tuple[str, str]] = None
    best_score = 0
    for name, app_id in _get_uwp_apps():
        nl = name.lower()
        n_words = set(re.findall(r"[a-z0-9]+", nl))
        if nl == q:
            return name, app_id
        score = 0
        if nl.startswith(q) and len(q) >= 3:
            score = 90
        elif len(q) >= 4 and re.search(rf"\b{re.escape(q)}\b", nl):
            score = 80
        elif all(w in n_words for w in q_words):
            score = 70
        elif len(q_words) == 1 and len(q_words[0]) >= 4 and any(nw.startswith(q_words[0]) for nw in n_words):
            score = 55
        if score > best_score:
            best_score = score
            best = (name, app_id)
    if best and best_score >= 55:
        return best
    # Fuzzy match for speech typos (e.g. "pinterst" -> "Pinterest", "watsapp" -> "WhatsApp")
    if len(q) >= 4:
        apps = _get_uwp_apps()
        names_map = {n.lower(): (n, aid) for n, aid in apps}
        close = difflib.get_close_matches(q, list(names_map.keys()), n=1, cutoff=0.72)
        if close:
            return names_map[close[0]]
    return None


def is_installed_app(app_name: str) -> bool:
    """Return True if app_name matches a known app in APP_MAP, Start Menu, or Get-StartApps."""
    key = app_name.strip().lower()
    if not key:
        return False
    if key in APP_MAP:
        return True
    non_app_hints = (
        "link", "result", "account", "profile", "page", "video", "post",
        "in it", "on it", "from it", "there", "chat", "message", "with ",
    )
    if any(h in key for h in non_app_hints):
        return False
    for k in APP_MAP:
        if k == key or (len(key) >= 4 and (k in key or key in k)):
            return True
    if _scan_start_menu_shortcuts(app_name) is not None:
        return True
    if _find_uwp_app_id(app_name) is not None:
        return True
    return False


def get_active_desktop_context() -> str:
    """Return a concise summary of the top visible non-Nova desktop windows (fast Win32 EnumWindows)."""
    try:
        user32 = ctypes.windll.user32
        titles: List[str] = []

        @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
        def _enum_cb(hwnd, _lparam):
            if not user32.IsWindowVisible(hwnd):
                return True
            length = user32.GetWindowTextLengthW(hwnd)
            if length <= 0:
                return True
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            title = buf.value.replace("\u200b", "").strip()
            if not title:
                return True
            tl = title.lower()
            if tl in {
                "program manager",
                "windows input experience",
                "nova",
                "nova ai assistant",
                "settings",
                "search",
            } or tl.startswith("nova -") or tl.startswith("nova "):
                return True
            if title not in titles:
                titles.append(title)
            return len(titles) < 12

        user32.EnumWindows(_enum_cb, 0)
        if not titles:
            return "none"
        top = titles[0]
        known = []
        for t in titles:
            tl = t.lower()
            if "instagram" in tl and "chrome" not in tl and "microsoft edge" not in tl and "Instagram app" not in known:
                known.append("Instagram app")
            elif "whatsapp" in tl and "WhatsApp app" not in known:
                known.append("WhatsApp app")
            elif "spotify" in tl and "Spotify" not in known:
                known.append("Spotify")
            elif "pinterest" in tl and "Pinterest app" not in known:
                known.append("Pinterest app")
        extra = f" | Open apps: {', '.join(known)}" if known else ""
        return f"Top window: {top[:70]}{extra}"
    except Exception:
        return "unknown"


def _scan_start_menu_shortcuts(query: str) -> Optional[Path]:
    """Search Windows Start Menu .lnk shortcuts so Nova can open ANY installed app."""
    roots = [
        Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
        Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
    ]
    q = query.strip().lower()
    if len(q) < 2:
        return None
    best: Optional[Path] = None
    all_lnks: dict[str, Path] = {}
    for root in roots:
        if not root.exists():
            continue
        try:
            for lnk in root.rglob("*.lnk"):
                stem = lnk.stem.lower()
                all_lnks.setdefault(stem, lnk)
                if stem == q:
                    return lnk
                if len(q) >= 3 and re.search(rf"\b{re.escape(q)}\b", stem) and best is None:
                    best = lnk
        except OSError:
            continue
    if best is None and len(q) >= 4 and all_lnks:
        close = difflib.get_close_matches(q, list(all_lnks.keys()), n=1, cutoff=0.72)
        if close:
            return all_lnks[close[0]]
    return best


def _focus_window_by_title(title_regex: str) -> bool:
    try:
        from pywinauto import Desktop

        desktop = Desktop(backend="uia")
        windows = desktop.windows(title_re=title_regex, visible_only=True)
        for win in windows:
            try:
                win.set_focus()
                return True
            except Exception:
                continue
    except Exception as exc:
        log.debug("Window focus failed for %s: %s", title_regex, exc)
    return False


def _click_uia_button(title_regex: str, button_names: List[str], timeout: float = 4.0) -> bool:
    try:
        from pywinauto import Desktop

        deadline = time.time() + timeout
        lower_targets = [b.lower() for b in button_names]
        pat = re.compile(title_regex, re.IGNORECASE)
        user32 = ctypes.windll.user32

        while time.time() < deadline:
            hwnds: List[int] = []

            @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
            def _cb(hwnd, _lparam):
                if user32.IsWindowVisible(hwnd):
                    length = user32.GetWindowTextLengthW(hwnd)
                    if length > 0:
                        buf = ctypes.create_unicode_buffer(length + 1)
                        user32.GetWindowTextW(hwnd, buf, length + 1)
                        if pat.search(buf.value.replace("\u200b", "")):
                            hwnds.append(int(hwnd))
                return True

            user32.EnumWindows(_cb, 0)
            for hwnd in hwnds:
                try:
                    win = Desktop(backend="uia").window(handle=hwnd)
                    win.set_focus()
                except Exception:
                    pass
                try:
                    for ctrl in win.descendants(control_type="Button"):
                        name = (ctrl.window_text() or "").strip().lower()
                        if not name:
                            continue
                        if any(target in name for target in lower_targets):
                            ctrl.click_input()
                            return True
                except Exception as exc:
                    log.debug("UIA scan error: %s", exc)
            time.sleep(0.35)
    except Exception as exc:
        log.debug("UIA button click unavailable: %s", exc)
    return False


def _press_key(key: str, presses: int = 1) -> None:
    import pyautogui

    pyautogui.FAILSAFE = False
    pyautogui.press(key, presses=presses)


def _get_endpoint_volume():
    from pycaw.pycaw import AudioUtilities

    devices = AudioUtilities.GetSpeakers()
    if hasattr(devices, "EndpointVolume"):
        return devices.EndpointVolume
    from comtypes import CLSCTX_ALL
    from pycaw.pycaw import IAudioEndpointVolume

    interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
    return ctypes.cast(interface, ctypes.POINTER(IAudioEndpointVolume))


def _set_volume_pycaw(level: int) -> bool:
    try:
        volume = _get_endpoint_volume()
        clamped = max(0, min(100, int(level)))
        volume.SetMasterVolumeLevelScalar(clamped / 100.0, None)
        return True
    except Exception as exc:
        log.debug("pycaw set volume failed: %s", exc)
        return False


def _set_mute_pycaw(mute: Optional[bool]) -> bool:
    try:
        volume = _get_endpoint_volume()
        if mute is None:
            current = bool(volume.GetMute())
            volume.SetMute(int(not current), None)
        else:
            volume.SetMute(int(bool(mute)), None)
        return True
    except Exception as exc:
        log.debug("pycaw mute failed: %s", exc)
        return False


def _get_volume_pycaw() -> Optional[int]:
    try:
        volume = _get_endpoint_volume()
        return round(volume.GetMasterVolumeLevelScalar() * 100)
    except Exception:
        return None


def _load_notes() -> List[dict]:
    if not NOTES_PATH.exists():
        return []
    try:
        data = json.loads(NOTES_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (OSError, json.JSONDecodeError):
        return []


def _save_notes(notes: List[dict]) -> None:
    NOTES_PATH.write_text(json.dumps(notes, indent=2, ensure_ascii=False), encoding="utf-8")


def _load_reminders() -> List[dict]:
    if not REMINDERS_PATH.exists():
        return []
    try:
        data = json.loads(REMINDERS_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (OSError, json.JSONDecodeError):
        return []


def _save_reminders(reminders: List[dict]) -> None:
    REMINDERS_PATH.write_text(json.dumps(reminders, indent=2, ensure_ascii=False), encoding="utf-8")


class ActionExecutor:
    """Executes all Windows desktop, messaging, calling, file, and utility actions."""

    def __init__(
        self,
        settings: Settings,
        contacts: ContactsStore,
        on_timer_done: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.settings = settings
        self.contacts = contacts
        self.on_timer_done = on_timer_done
        self._timers: List[threading.Timer] = []

    def describe_risky_action(self, name: str, args: dict) -> str:
        if name == "send_whatsapp_message":
            contact = self.contacts.resolve(str(args.get("contact", "")), self.settings.default_country_code)
            target = contact["name"] if contact else str(args.get("contact", "unknown"))
            return f"Send WhatsApp message to {target}: \"{args.get('message', '')}\"?"
        if name == "make_whatsapp_call":
            contact = self.contacts.resolve(str(args.get("contact", "")), self.settings.default_country_code)
            target = contact["name"] if contact else str(args.get("contact", "unknown"))
            kind = "video" if args.get("video", False) else "voice"
            return f"Start a WhatsApp {kind} call with {target}?"
        if name == "make_phone_call":
            contact = self.contacts.resolve(str(args.get("contact", "")), self.settings.default_country_code)
            target = contact["name"] if contact else str(args.get("contact", "unknown"))
            return f"Call {target} using Phone Link?"
        if name == "lock_screen":
            return "Lock your Windows PC?"
        if name == "power_action":
            return f"{str(args.get('action', 'change power')).capitalize()} your Windows PC?"
        return f"Run {name}?"

    DEMO_BLOCKED_TOOLS = {
        "open_whatsapp_chat", "send_whatsapp_message", "make_whatsapp_call", "whatsapp_action",
        "make_phone_call", "add_contact", "delete_to_trash", "move_item", "rename_item",
        "empty_recycle_bin", "power_action", "lock_screen", "read_clipboard",
        "transform_clipboard", "gmail_action", "optimize_laptop",
    }

    def execute(self, name: str, args: dict) -> dict:
        log.info("Executing tool: %s(%s)", name, args)
        if getattr(self.settings, "demo_mode", False) and name in self.DEMO_BLOCKED_TOOLS:
            return {
                "ok": False,
                "error": f"Blocked in Demo Mode ({name} is disabled while showing Nova to guests).",
            }
        handler = getattr(self, f"_tool_{name}", None)
        if handler is None:
            return {"ok": False, "error": f"Unknown tool: {name}"}
        try:
            return handler(**args)
        except Exception as exc:
            log.exception("Tool %s failed", name)
            return {"ok": False, "error": str(exc)}

    # ── Messaging & Calling ──────────────────────────────────────────────

    def _find_whatsapp_hwnd(self) -> Optional[int]:
        """Fast Win32 lookup for an existing WhatsApp Desktop window."""
        try:
            user32 = ctypes.windll.user32
            found: List[int] = []

            @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
            def enum_cb(hwnd, _lparam):
                if not user32.IsWindowVisible(hwnd):
                    return True
                length = user32.GetWindowTextLengthW(hwnd)
                if length > 0:
                    buf = ctypes.create_unicode_buffer(length + 1)
                    user32.GetWindowTextW(hwnd, buf, length + 1)
                    if "whatsapp" in buf.value.lower():
                        found.append(hwnd)
                return True

            user32.EnumWindows(enum_cb, 0)
            return found[0] if found else None
        except Exception:
            return None

    def _ensure_whatsapp_focused(self, timeout: float = 4.0) -> Optional[int]:
        """Focus WhatsApp immediately if already open, otherwise launch and poll until ready."""
        user32 = ctypes.windll.user32
        hwnd = self._find_whatsapp_hwnd()
        if not hwnd:
            os.startfile("whatsapp:")  # type: ignore[attr-defined]
            deadline = time.time() + timeout
            while time.time() < deadline:
                hwnd = self._find_whatsapp_hwnd()
                if hwnd:
                    time.sleep(0.35)
                    break
                time.sleep(0.15)
        if not hwnd:
            return None

        if user32.IsIconic(hwnd):
            try:
                os.startfile("whatsapp:")  # type: ignore[attr-defined]
                time.sleep(0.65)
            except Exception:
                pass
        self._focus_hwnd(hwnd)
        try:
            from pywinauto import Desktop

            Desktop(backend="uia").window(handle=hwnd).set_focus()
        except Exception:
            pass
        return hwnd

    def _get_whatsapp_doc(self, hwnd: Optional[int] = None):
        """Return WhatsApp WebView2 RootWebArea Document quickly (~0.15s), avoiding WinUI duplicate tree hangs."""
        try:
            from pywinauto import Desktop

            desk = Desktop(backend="uia")
            win = desk.window(handle=hwnd).wrapper_object() if hwnd else None
            if win is None:
                for w in desk.windows():
                    if "whatsapp" in (w.window_text() or "").lower():
                        win = w
                        break
            if win is None:
                return None

            def _find_root_doc(elem, depth: int = 0):
                if depth > 10:
                    return None
                try:
                    if (
                        elem.element_info.control_type == "Document"
                        and getattr(elem.element_info, "automation_id", "") == "RootWebArea"
                    ):
                        return elem
                    for child in elem.children():
                        found = _find_root_doc(child, depth + 1)
                        if found is not None:
                            return found
                except Exception:
                    pass
                return None

            return _find_root_doc(win) or win
        except Exception as exc:
            log.debug("WhatsApp RootWebArea lookup failed: %s", exc)
            return None

    def _find_whatsapp_button(self, doc, titles: List[str], *, min_left: int = 0, min_top: int = 0, contains: bool = False):
        """Find a visible WhatsApp UIA Button quickly (<0.1s) by exact or substring title."""
        if doc is None:
            return None
        lows = [t.strip().lower() for t in titles if t.strip()]
        try:
            btns = doc.descendants(control_type="Button")
        except Exception:
            btns = []
        # Exact pass first, then substring pass if allowed
        for allow_sub in ([False, True] if contains else [False]):
            for b in btns:
                try:
                    name = (b.window_text() or "").strip().lower()
                    if not name:
                        continue
                    r = b.rectangle()
                    if r.right <= r.left or r.bottom <= r.top:
                        continue
                    if r.left < min_left or r.top < min_top:
                        continue
                    matched = (name in lows) if not allow_sub else any(t in name for t in lows)
                    if matched:
                        return b, r
                except Exception:
                    continue
        return None

    def _click_rect_center(self, rect) -> None:
        import pyautogui

        pyautogui.FAILSAFE = False
        pyautogui.click((rect.left + rect.right) // 2, (rect.top + rect.bottom) // 2)

    def _get_whatsapp_composer(self, doc):
        """Locate the active right-pane WhatsApp message composer Edit control cleanly."""
        if doc is None:
            return None
        try:
            dr = doc.rectangle()
            doc_w = max(800, dr.right - dr.left)
            doc_h = max(500, dr.bottom - dr.top)
            for e in doc.descendants(control_type="Edit"):
                try:
                    aid = getattr(e.element_info, "automation_id", "") or ""
                    r = e.rectangle()
                    if r.right <= r.left or r.bottom <= r.top:
                        continue
                    # Left-hand chat search box has automation_id '_r_u_' and sits at top-left
                    if aid == "_r_u_" or (r.left < dr.left + int(doc_w * 0.30) and r.top < dr.top + 260):
                        continue
                    if (r.left - dr.left) >= max(420, int(doc_w * 0.25)) and (r.top - dr.top) >= int(doc_h * 0.55):
                        return e, r
                except Exception:
                    continue
        except Exception:
            pass
        return None

    def _focus_whatsapp_message_box(self, hwnd: int) -> bool:
        """Click directly inside WhatsApp Desktop's DPI-accurate right-pane message composer."""
        import pyautogui

        pyautogui.FAILSAFE = False
        doc = self._get_whatsapp_doc(hwnd)
        found = self._get_whatsapp_composer(doc)
        if found is not None:
            _, r = found
            # Click slightly away from edge so rich-text WebView2 editor activates immediately
            pyautogui.click(min(r.left + 80, (r.left + r.right) // 2), (r.top + r.bottom) // 2)
            time.sleep(0.14)
            return True

        # Fallback using UIA Document rectangle (physical screen pixels, DPI-safe!)
        try:
            if doc is not None:
                dr = doc.rectangle()
                w = dr.right - dr.left
                h = dr.bottom - dr.top
                if w > 400 and h > 300:
                    pyautogui.click(dr.left + int(w * 0.65), dr.bottom - 45)
                    time.sleep(0.14)
                    return True
        except Exception as exc:
            log.debug("Message box UIA rect fallback error: %s", exc)
        return False

    def _paste_and_send(self, message: str, auto_send: bool, hwnd: Optional[int] = None) -> bool:
        """Paste text safely, press Enter, and click WhatsApp's Send button if Enter didn't dispatch it."""
        import pyautogui
        import pyperclip

        pyautogui.FAILSAFE = False
        old_clip = ""
        try:
            old_clip = pyperclip.paste() or ""
        except Exception:
            pass

        try:
            pyperclip.copy(message)
            time.sleep(0.05)
            pyautogui.hotkey("ctrl", "v")
            time.sleep(0.20)
            if auto_send:
                pyautogui.press("enter")
                time.sleep(0.22)
                # Double-check WebView2 Send button in case Enter inserted a newline or lagged
                doc = self._get_whatsapp_doc(hwnd)
                if doc is not None:
                    dr = doc.rectangle()
                    send_btn = self._find_whatsapp_button(
                        doc,
                        ["send"],
                        min_left=dr.right - 220,
                        min_top=dr.bottom - 140,
                        contains=False,
                    )
                    if send_btn is not None:
                        self._click_rect_center(send_btn[1])
                        time.sleep(0.18)
            return True
        finally:
            try:
                pyperclip.copy(old_clip)
            except Exception:
                pass

    @staticmethod
    def _clean_whatsapp_row_text(raw: str) -> str:
        s = re.sub(r"\s+", " ", (raw or "")).strip()
        s = re.sub(r"^view status\s+", "", s, flags=re.IGNORECASE)
        s = re.sub(r"^\d+\s+unread messages?\s+", "", s, flags=re.IGNORECASE)
        s = re.sub(r"^pinned\s+", "", s, flags=re.IGNORECASE)
        return s.strip()

    @classmethod
    def _score_whatsapp_match(cls, query: str, row_text: str, section: str = "chats") -> tuple[float, str]:
        q = re.sub(r"\s+", " ", (query or "").strip().lower())
        cleaned = cls._clean_whatsapp_row_text(row_text)
        # Strip trailing timestamp/yesterday hints often appended by WhatsApp UIA DataItem titles
        title = re.sub(
            r"\s+(?:yesterday|today|\d{1,2}/\d{1,2}/\d{2,4}|\d{1,2}:\d{2}\s*(?:am|pm)?)(?:\s+.*)?$",
            "",
            cleaned,
            flags=re.IGNORECASE,
        ).strip()
        if not title:
            title = cleaned
        t_low = title.lower()
        c_low = cleaned.lower()

        if not q or not t_low:
            return 0.0, title

        q_digits = re.sub(r"\D", "", q)
        c_digits = re.sub(r"\D", "", c_low)
        if len(q_digits) >= 7 and q_digits in c_digits:
            base = 0.96
        elif q == t_low:
            base = 1.0
        elif t_low.startswith(q + " ") or t_low == q:
            base = 0.95
        elif re.search(rf"(?<!\w){re.escape(q)}(?!\w)", t_low):
            base = 0.90
        elif q in t_low:
            base = 0.85
        else:
            q_tokens = [tok for tok in re.split(r"[^a-z0-9]+", q) if tok]
            t_tokens = set(re.split(r"[^a-z0-9]+", t_low))
            c_tokens = set(re.split(r"[^a-z0-9]+", c_low))
            if q_tokens and all(tok in t_tokens for tok in q_tokens):
                base = 0.86
            elif q_tokens and all(any(tok in tt for tt in t_tokens) for tok in q_tokens):
                base = 0.80
            elif q_tokens and all(tok in c_tokens for tok in q_tokens):
                base = 0.72
            else:
                ratio = difflib.SequenceMatcher(None, q, t_low).ratio()
                ratio_c = difflib.SequenceMatcher(None, q, c_low[: max(len(q) + 8, 24)]).ratio()
                base = max(ratio, ratio_c)

        if section in ("chats", "contacts"):
            base += 0.05
        elif section == "messages":
            base -= 0.30
        return round(min(1.0, max(0.0, base)), 3), title

    def _clear_whatsapp_search(self, doc, hwnd: Optional[int] = None) -> None:
        """Clear WhatsApp's left-pane search input cleanly if active."""
        import pyautogui

        pyautogui.FAILSAFE = False
        dr = None
        try:
            dr = doc.rectangle()
        except Exception:
            pass
        top_limit = (dr.top + 220) if dr else 240
        if doc is not None:
            end_btn = self._find_whatsapp_button(doc, ["end icon button", "cancel search", "clear search"])
            if end_btn is not None and end_btn[1].top < top_limit:
                self._click_rect_center(end_btn[1])
                time.sleep(0.18)
                return

    def _get_active_whatsapp_chat_name(self, doc) -> str:
        """Read the currently open chat/group title from WhatsApp's right-pane top header."""
        if doc is None:
            return ""
        try:
            dr = doc.rectangle()
            for b in doc.descendants(control_type="Button"):
                r = b.rectangle()
                if r.left < dr.left + 520 or r.top > dr.top + 145:
                    continue
                txt = re.sub(r"\s+", " ", (b.window_text() or "")).strip()
                if txt.lower().startswith("contact info "):
                    return txt[len("contact info ") :].strip()
                if txt.lower().startswith("group info "):
                    return txt[len("group info ") :].strip()
        except Exception:
            pass
        return ""

    def _open_whatsapp_contact_by_search(self, contact_name: str) -> tuple[Optional[int], str, float]:
        """Search WhatsApp Desktop and accurately open + verify the best matching contact/group chat."""
        import pyautogui
        import pyperclip

        pyautogui.FAILSAFE = False
        hwnd = self._ensure_whatsapp_focused()
        if not hwnd:
            return None, "", 0.0

        old_clip = ""
        try:
            old_clip = pyperclip.paste() or ""
        except Exception:
            pass

        try:
            user32 = ctypes.windll.user32
            try:
                from pywinauto import Desktop

                if user32.GetForegroundWindow() != hwnd:
                    Desktop(backend="uia").window(handle=hwnd).set_focus()
                    time.sleep(0.24)
            except Exception:
                pass

            doc0 = self._get_whatsapp_doc(hwnd)
            prev_active = self._get_active_whatsapp_chat_name(doc0) if doc0 is not None else ""
            if doc0 is not None:
                self._clear_whatsapp_search(doc0, hwnd)

            # Ctrl+F reliably focuses WhatsApp's search Edit; verify text landed in _r_u_
            pyautogui.hotkey("ctrl", "f")
            time.sleep(0.18)
            pyautogui.hotkey("ctrl", "a")
            pyautogui.press("backspace")
            pyperclip.copy(contact_name.strip())
            time.sleep(0.05)
            pyautogui.hotkey("ctrl", "v")
            time.sleep(0.85)

            doc = self._get_whatsapp_doc(hwnd)
            if doc is not None:
                try:
                    dr0 = doc.rectangle()
                    for e in doc.descendants(control_type="Edit"):
                        aid = getattr(e.element_info, "automation_id", "") or ""
                        er = e.rectangle()
                        if aid == "_r_u_" or (er.left < dr0.left + 520 and er.top < dr0.top + 240 and er.right > er.left):
                            cur_q = (e.window_text() or "").strip().lower()
                            if cur_q != contact_name.strip().lower():
                                self._click_rect_center(er)
                                time.sleep(0.10)
                                pyautogui.hotkey("ctrl", "a")
                                pyautogui.press("backspace")
                                pyperclip.copy(contact_name.strip())
                                time.sleep(0.05)
                                pyautogui.hotkey("ctrl", "v")
                                time.sleep(0.80)
                            break
                except Exception:
                    pass
            if doc is not None:
                dr = doc.rectangle()
                dgs = []
                try:
                    dgs = doc.descendants(control_type="DataGrid")
                except Exception:
                    pass
                if dgs:
                    section_headers = {"chats", "contacts", "groups in common", "other contacts", "messages", "channels"}
                    current_section = "chats"
                    selectable_idx = 0
                    prev_bottom = dr.top + 240
                    best = None  # (score, title, ir, click_y, row_idx)

                    for item in dgs[0].children()[:35]:
                        try:
                            if item.element_info.control_type != "DataItem":
                                continue
                            ir = item.rectangle()
                            w = ir.right - ir.left
                            h = ir.bottom - ir.top
                            if w < 180 or h < 20:
                                continue
                            txt = (item.window_text() or "").strip()
                            if not txt:
                                continue
                            in_view = dr.top + 200 <= ir.top < dr.bottom - 20
                            row_y = ((ir.top + ir.bottom) // 2) if in_view else (prev_bottom + max(30, min(60, h // 2)))
                            prev_bottom = ir.bottom if in_view else (prev_bottom + max(56, min(100, h)))

                            low = txt.lower()
                            if low in section_headers:
                                current_section = "groups" if "group" in low else ("messages" if "message" in low else low)
                                continue
                            selectable_idx += 1
                            score, title = self._score_whatsapp_match(contact_name, txt, section=current_section)
                            if best is None or score > best[0]:
                                best = (score, title, ir, row_y, selectable_idx)
                        except Exception:
                            continue

                    if best is not None and best[0] >= 0.42:
                        score, matched_title, ir, row_y, row_idx = best
                        if dr.top + 200 <= row_y < dr.bottom - 20:
                            click_x = min(ir.right - 30, max(ir.left + 40, dr.left + 240))
                            pyautogui.click(click_x, row_y)
                        else:
                            for _ in range(max(1, min(row_idx, 8))):
                                pyautogui.press("down")
                                time.sleep(0.06)
                            pyautogui.press("enter")

                        # Wait briefly for right-pane Contact info header to switch away from prev_active
                        active_title = ""
                        deadline = time.time() + 1.15
                        while time.time() < deadline:
                            time.sleep(0.18)
                            doc2 = self._get_whatsapp_doc(hwnd)
                            cur_title = self._get_active_whatsapp_chat_name(doc2)
                            if cur_title:
                                active_title = cur_title
                                cur_sc, _ = self._score_whatsapp_match(contact_name, cur_title, section="chats")
                                if cur_title != prev_active or cur_sc >= 0.65:
                                    break
                        if active_title:
                            verified_score, _ = self._score_whatsapp_match(contact_name, active_title, section="chats")
                            if verified_score < 0.55 and score >= 0.65:
                                # Retry once cleanly if WebView2 dropped the first click while waking/animating
                                try:
                                    from pywinauto import Desktop

                                    Desktop(backend="uia").window(handle=hwnd).set_focus()
                                    time.sleep(0.18)
                                except Exception:
                                    pass
                                pyautogui.hotkey("ctrl", "f")
                                time.sleep(0.15)
                                for _ in range(max(1, min(row_idx, 8))):
                                    pyautogui.press("down")
                                    time.sleep(0.06)
                                pyautogui.press("enter")
                                time.sleep(0.45)
                                doc3 = self._get_whatsapp_doc(hwnd)
                                retry_title = self._get_active_whatsapp_chat_name(doc3)
                                if retry_title:
                                    active_title = retry_title
                                    verified_score, _ = self._score_whatsapp_match(contact_name, active_title, section="chats")
                            return hwnd, active_title, verified_score
                        return hwnd, matched_title, score

            # Fallback keyboard selection if UIA DataGrid had no match
            pyautogui.press("down")
            time.sleep(0.08)
            pyautogui.press("enter")
            time.sleep(0.40)
            doc2 = self._get_whatsapp_doc(hwnd)
            active_title = self._get_active_whatsapp_chat_name(doc2)
            if active_title:
                verified_score, _ = self._score_whatsapp_match(contact_name, active_title, section="chats")
                return hwnd, active_title, verified_score
            return hwnd, contact_name.strip(), 0.50
        except Exception as exc:
            log.warning("WhatsApp search automation failed: %s", exc)
            return None, "", 0.0
        finally:
            try:
                pyperclip.copy(old_clip)
            except Exception:
                pass

    def _tool_open_whatsapp_chat(self, contact: str) -> dict:
        entry = self.contacts.resolve(contact, self.settings.default_country_code)
        if entry:
            phone_digits = re.sub(r"\D", "", entry["phone"])
            if phone_digits:
                already_open = self._find_whatsapp_hwnd() is not None
                os.startfile(f"whatsapp://send?phone={phone_digits}")  # type: ignore[attr-defined]
                time.sleep(0.75 if already_open else 1.8)
                self._ensure_whatsapp_focused(timeout=2.5)
                return {"ok": True, "message": f"Opened WhatsApp chat with {entry['name']}."}

        hwnd, matched_name, score = self._open_whatsapp_contact_by_search(contact)
        if hwnd and score >= 0.42:
            return {"ok": True, "message": f"Opened WhatsApp chat with {matched_name or contact}."}
        return {"ok": False, "error": f"Could not find a WhatsApp chat for '{contact}'."}

    def _tool_send_whatsapp_message(self, contact: str, message: str) -> dict:
        import pyautogui

        pyautogui.FAILSAFE = False
        entry = self.contacts.resolve(contact, self.settings.default_country_code)
        if entry:
            phone_digits = re.sub(r"\D", "", entry["phone"])
            if not phone_digits:
                return {"ok": False, "error": f"Invalid phone number for {entry['name']}."}

            already_open = self._find_whatsapp_hwnd() is not None
            os.startfile(f"whatsapp://send?phone={phone_digits}")  # type: ignore[attr-defined]
            if already_open:
                time.sleep(0.65)
            else:
                deadline = time.time() + max(3.2, float(self.settings.whatsapp_load_wait))
                while time.time() < deadline:
                    if self._find_whatsapp_hwnd():
                        time.sleep(0.65)
                        break
                    time.sleep(0.15)

            hwnd = self._ensure_whatsapp_focused(timeout=3.5)
            if not hwnd:
                return {"ok": False, "error": "WhatsApp window did not open."}

            self._focus_whatsapp_message_box(hwnd)
            self._paste_and_send(message, auto_send=self.settings.whatsapp_auto_send, hwnd=hwnd)
            if self.settings.whatsapp_auto_send:
                return {"ok": True, "message": f"Sent WhatsApp message to {entry['name']}."}
            return {"ok": True, "message": f"Opened WhatsApp chat with {entry['name']} with your message ready."}

        # Not in contacts.json -> search WhatsApp Desktop and select exact/best matching chat
        hwnd, matched_name, score = self._open_whatsapp_contact_by_search(contact)
        if not hwnd:
            return {"ok": False, "error": f"Could not open WhatsApp to search for '{contact}'."}
        if score < 0.42:
            return {"ok": False, "error": f"Could not find a matching WhatsApp chat for '{contact}'."}

        focused = self._focus_whatsapp_message_box(hwnd)
        if not focused:
            return {"ok": False, "error": f"Opened WhatsApp for '{contact}', but the message input box was not ready."}

        # Send automatically on strong matches when whatsapp_auto_send is enabled; hold only on weak ambiguous matches
        should_send = bool(self.settings.whatsapp_auto_send) and score >= 0.65
        self._paste_and_send(message, auto_send=should_send, hwnd=hwnd)
        target_label = matched_name or contact
        if should_send:
            return {"ok": True, "message": f"Sent WhatsApp message to {target_label}."}
        if self.settings.whatsapp_auto_send:
            return {
                "ok": True,
                "message": (
                    f"Opened the closest match '{target_label}' and typed your message without sending. "
                    "Press Enter to send if that is the right chat."
                ),
            }
        return {"ok": True, "message": f"Opened '{target_label}' with your message typed and ready."}

    def _tool_make_whatsapp_call(self, contact: str, video: bool = False) -> dict:
        entry = self.contacts.resolve(contact, self.settings.default_country_code)
        target_name = entry["name"] if entry else contact
        hwnd = None
        if entry:
            phone_digits = re.sub(r"\D", "", entry["phone"])
            already_open = self._find_whatsapp_hwnd() is not None
            os.startfile(f"whatsapp://send?phone={phone_digits}")  # type: ignore[attr-defined]
            time.sleep(0.85 if already_open else 2.0)
            hwnd = self._ensure_whatsapp_focused(timeout=2.5)
        else:
            hwnd, matched_name, score = self._open_whatsapp_contact_by_search(contact)
            if not hwnd or score < 0.42:
                return {"ok": False, "error": f"Could not find a WhatsApp contact for '{contact}'."}
            if matched_name:
                target_name = matched_name

        kind = "video" if video else "voice"
        targets = ["video call", "video"] if video else ["voice call", "audio call"]
        doc = self._get_whatsapp_doc(hwnd)
        btn = self._find_whatsapp_button(doc, targets, min_left=550, contains=True) if doc is not None else None
        if btn is not None:
            self._click_rect_center(btn[1])
            return {"ok": True, "message": f"Starting WhatsApp {kind} call with {target_name}."}

        # Fallback via Vision click
        desc = f"WhatsApp {'Video call camera' if video else 'Voice call phone'} button at top right of chat"
        v_res = self._vision_click(desc)
        if v_res.get("ok"):
            return {"ok": True, "message": f"Starting WhatsApp {kind} call with {target_name}."}
        return {"ok": True, "message": f"Opened {target_name}'s WhatsApp chat. Tap the {kind} call icon if needed."}

    def _tool_whatsapp_action(self, action: str, query: str = "", target: str = "") -> dict:
        """Full WhatsApp Desktop control: tabs, unread messages, read chats, Meta AI, attach files, chat search."""
        import pyautogui

        pyautogui.FAILSAFE = False
        act = re.sub(r"[\s\-]+", "_", (action or "").strip().lower())
        hwnd = self._ensure_whatsapp_focused(timeout=4.0)
        if not hwnd:
            return {"ok": False, "error": "Could not open WhatsApp Desktop."}

        doc = self._get_whatsapp_doc(hwnd)
        if doc is None:
            return {"ok": False, "error": "WhatsApp window UI is not ready."}
        dr = doc.rectangle()

        # Clear stale search before tab/list actions when user isn't searching
        tab_aliases = {
            "chats": "Chats",
            "open_chats": "Chats",
            "calls": "Calls",
            "open_calls": "Calls",
            "call_history": "Calls",
            "status": "Status",
            "updates": "Status",
            "open_status": "Status",
            "channels": "Channels",
            "open_channels": "Channels",
            "communities": "Communities",
            "open_communities": "Communities",
            "archived": "Archived",
            "archive": "Archived",
            "open_archived": "Archived",
            "meta_ai": "Meta AI",
            "open_meta_ai": "Meta AI",
            "media": "Media",
            "open_media": "Media",
            "profile": "You",
            "you": "You",
            "new_chat": "New chat",
        }
        if act in tab_aliases:
            label = tab_aliases[act]
            btn = self._find_whatsapp_button(doc, [label], contains=False)
            if btn is not None:
                self._click_rect_center(btn[1])
                time.sleep(0.30)
                if label == "Chats":
                    self._clear_whatsapp_search(doc, hwnd)
                return {"ok": True, "message": f"Opened WhatsApp {label}."}
            return {"ok": False, "error": f"Could not find the {label} button in WhatsApp."}

        if act in ("unread", "filter_unread", "show_unread"):
            chats_btn = self._find_whatsapp_button(doc, ["Chats"])
            if chats_btn is not None:
                self._click_rect_center(chats_btn[1])
                time.sleep(0.20)
            self._clear_whatsapp_search(doc, hwnd)
            doc = self._get_whatsapp_doc(hwnd)
            unread_btn = self._find_whatsapp_button(doc, ["Unread"])
            if unread_btn is None:
                more_btn = self._find_whatsapp_button(doc, ["More lists"])
                if more_btn is not None:
                    self._click_rect_center(more_btn[1])
                    time.sleep(0.25)
                    doc = self._get_whatsapp_doc(hwnd)
                    unread_btn = self._find_whatsapp_button(doc, ["Unread"], contains=True)
            if unread_btn is not None:
                self._click_rect_center(unread_btn[1])
                time.sleep(0.25)
                return {"ok": True, "message": "Showing unread WhatsApp chats."}
            act = "list_unread"

        if act in ("list_chats", "list_unread", "check_unread", "unread_messages"):
            chats_btn = self._find_whatsapp_button(doc, ["Chats"])
            if chats_btn is not None and not act.startswith("list"):
                self._click_rect_center(chats_btn[1])
                time.sleep(0.18)
            doc = self._get_whatsapp_doc(hwnd)
            dgs = []
            try:
                dgs = doc.descendants(control_type="DataGrid")
            except Exception:
                pass
            if not dgs:
                return {"ok": False, "error": "Could not read the WhatsApp chat list."}
            items = []
            seen_bands = set()
            for item in dgs[0].descendants(control_type="DataItem")[:45]:
                try:
                    ir = item.rectangle()
                    if ir.right - ir.left < 380 or ir.bottom - ir.top < 35:
                        continue
                    band = ir.top // 20
                    if band in seen_bands:
                        continue
                    seen_bands.add(band)
                    raw = re.sub(r"\s+", " ", (item.window_text() or "")).strip()
                    if not raw or raw.lower() in {"chats", "contacts", "groups in common", "messages"}:
                        continue
                    if act in ("list_unread", "check_unread", "unread_messages") and "unread" not in raw.lower():
                        continue
                    items.append(raw[:120])
                    if len(items) >= 12:
                        break
                except Exception:
                    continue
            if not items:
                if act != "list_chats":
                    return {"ok": True, "unread": [], "message": "You have no visible unread chats right now."}
                return {"ok": True, "chats": [], "message": "No chats visible."}
            return {
                "ok": True,
                "items": items,
                "message": " | ".join(items[:6]),
            }

        if act in ("read_chat", "read_messages", "last_messages"):
            chat_target = (target or query).strip()
            if chat_target:
                res = self._tool_open_whatsapp_chat(chat_target)
                if not res.get("ok"):
                    return res
                time.sleep(0.45)
                doc = self._get_whatsapp_doc(hwnd)
                dr = doc.rectangle()

            texts: List[tuple[int, str]] = []
            seen_txt = set()
            left_pane_edge = dr.left + max(550, int((dr.right - dr.left) * 0.28))
            skip_ui_tokens = {
                "today", "yesterday", "quoted message", "end-to-end encrypted",
                "messages and calls are end-to-end encrypted.", "unread", "attach",
                "emojis, gifs, stickers", "voice message", "send",
            }
            for ct in ("DataItem", "Text", "Button"):
                try:
                    for el in doc.descendants(control_type=ct):
                        er = el.rectangle()
                        if er.left < left_pane_edge or er.top < dr.top + 130 or er.bottom > dr.bottom - 95:
                            continue
                        t = re.sub(r"\s+", " ", (el.window_text() or "")).strip()
                        tl = t.lower()
                        if len(t) < 1 or tl in skip_ui_tokens or re.match(r"^\d{1,2}:\d{2}\s*(?:am|pm)\s*(?:read|delivered|sent)?$", tl):
                            continue
                        if t not in seen_txt:
                            seen_txt.add(t)
                            texts.append((er.top, t))
                except Exception:
                    continue
            texts.sort(key=lambda pair: pair[0])
            msgs = [t for _, t in texts[-12:]]
            if not msgs:
                return {"ok": True, "messages": [], "message": "Could not extract text messages from this chat view; try analyze_screen if media/images are shown."}
            return {"ok": True, "messages": msgs, "message": "Recent messages: " + " | ".join(msgs[-6:])}

        if act in ("ask_meta_ai", "meta_ai_ask"):
            if not query.strip():
                return {"ok": False, "error": "Please provide a prompt for Meta AI."}
            meta_btn = self._find_whatsapp_button(doc, ["Meta AI"])
            if meta_btn is None:
                return {"ok": False, "error": "Meta AI button is not visible in WhatsApp."}
            self._click_rect_center(meta_btn[1])
            time.sleep(0.55)
            self._focus_whatsapp_message_box(hwnd)
            self._paste_and_send(query.strip(), auto_send=True, hwnd=hwnd)
            return {"ok": True, "message": f"Asked Meta AI on WhatsApp: {query.strip()}"}

        if act in ("search_messages", "find_in_chat"):
            if target.strip():
                self._tool_open_whatsapp_chat(target.strip())
                time.sleep(0.35)
                doc = self._get_whatsapp_doc(hwnd)
                dr = doc.rectangle()
            srch_btn = self._find_whatsapp_button(doc, ["Search"], min_left=dr.left + 550)
            if srch_btn is not None:
                self._click_rect_center(srch_btn[1])
            else:
                pyautogui.hotkey("ctrl", "shift", "f")
            if query.strip():
                time.sleep(0.25)
                self._paste_and_send(query.strip(), auto_send=True, hwnd=hwnd)
            return {"ok": True, "message": f"Searching in WhatsApp chat{f' for {query}' if query else ''}."}

        if act in ("attach", "send_file", "attach_file"):
            chat_target = target.strip()
            if chat_target:
                res = self._tool_open_whatsapp_chat(chat_target)
                if not res.get("ok"):
                    return res
                time.sleep(0.35)
                doc = self._get_whatsapp_doc(hwnd)
            attach_btn = self._find_whatsapp_button(doc, ["Attach"], contains=True)
            if attach_btn is None:
                return {"ok": False, "error": "Open a chat first before attaching a file."}
            self._click_rect_center(attach_btn[1])
            time.sleep(0.35)
            file_path = os.path.expandvars(os.path.expanduser(query.strip().strip('"'))) if query.strip() else ""
            if file_path and os.path.exists(file_path):
                is_media = Path(file_path).suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".gif", ".mp4", ".mov"}
                doc2 = self._get_whatsapp_doc(hwnd)
                choice = self._find_whatsapp_button(
                    doc2,
                    ["Photos & videos", "Photos and videos"] if is_media else ["Document"],
                    contains=True,
                )
                if choice is not None:
                    self._click_rect_center(choice[1])
                    time.sleep(1.1)
                    import pyperclip
                    pyperclip.copy(os.path.abspath(file_path))
                    time.sleep(0.05)
                    pyautogui.hotkey("ctrl", "v")
                    time.sleep(0.25)
                    pyautogui.press("enter")
                    time.sleep(0.90)
                    pyautogui.press("enter")
                    return {"ok": True, "message": f"Attached and sent {Path(file_path).name} on WhatsApp."}
            return {"ok": True, "message": "Opened WhatsApp attachment menu."}

        if act in ("voice_message", "record_voice"):
            if target.strip():
                self._tool_open_whatsapp_chat(target.strip())
                time.sleep(0.30)
                doc = self._get_whatsapp_doc(hwnd)
            mic_btn = self._find_whatsapp_button(doc, ["Voice message"], contains=True)
            if mic_btn is not None:
                self._click_rect_center(mic_btn[1])
                return {"ok": True, "message": "Toggled WhatsApp voice message recording."}
            return {"ok": False, "error": "Open a chat first to record a voice message."}

        if act in ("scroll_up", "scroll_down"):
            cx = dr.left + max(650, int((dr.right - dr.left) * 0.65))
            cy = (dr.top + dr.bottom) // 2
            pyautogui.moveTo(cx, cy)
            pyautogui.scroll(600 if act == "scroll_up" else -600)
            return {"ok": True, "message": f"Scrolled WhatsApp {'up' if act == 'scroll_up' else 'down'}."}

        return {"ok": False, "error": f"Unknown WhatsApp action: {action}"}

    def _tool_make_phone_call(self, contact: str) -> dict:
        entry = self.contacts.resolve(contact, self.settings.default_country_code)
        if not entry:
            return {
                "ok": False,
                "error": f"I couldn't find '{contact}' in your contacts. Add them in Contacts or give a phone number.",
            }
        phone = entry["phone"]
        try:
            os.startfile(f"tel:{phone}")  # type: ignore[attr-defined]
        except OSError:
            os.startfile("ms-phone:")  # type: ignore[attr-defined]

        clicked = False
        if self.settings.phone_link_auto_dial:
            time.sleep(1.8)
            clicked = _click_uia_button(r".*Phone Link.*", ["call", "dial"], timeout=4.0)

        if clicked:
            return {"ok": True, "message": f"Calling {entry['name']} ({phone}) via Phone Link."}
        return {"ok": True, "message": f"Opened Phone Link to dial {entry['name']} ({phone})."}

    # ── Contacts ─────────────────────────────────────────────────────────

    def _tool_add_contact(self, name: str, phone: str, aliases: str = "") -> dict:
        alias_list = [a.strip() for a in aliases.split(",") if a.strip()] if aliases else []
        entry = self.contacts.add_or_update(name, phone, alias_list, self.settings.default_country_code)
        return {"ok": True, "message": f"Saved contact {entry['name']} ({entry['phone']}).", "contact": entry}

    def _tool_list_contacts(self) -> dict:
        items = self.contacts.list_all()
        if not items:
            return {"ok": True, "contacts": [], "message": "No contacts saved yet."}
        summary = ", ".join(f"{c['name']} ({c['phone']})" for c in items)
        return {"ok": True, "contacts": items, "message": f"Saved contacts: {summary}"}

    # ── Apps & Windows ───────────────────────────────────────────────────

    def _tool_open_app(self, app_name: str) -> dict:
        key = app_name.strip().lower()
        comspec = os.environ.get("COMSPEC", r"C:\Windows\System32\cmd.exe")
        no_win = getattr(subprocess, "CREATE_NO_WINDOW", 0)

        # 1. Exact built-in desktop executables & system URIs (word-boundary match so 'codex' never matches 'code')
        desktop_first = {k: v for k, v in APP_MAP.items() if v[0] != "url"}
        target = desktop_first.get(key)
        if not target:
            for k, v in desktop_first.items():
                if k == key or (len(k) >= 4 and re.search(rf"\b{re.escape(k)}\b", key)):
                    target = v
                    break

        if target:
            kind, value = target
            if kind == "uri":
                os.startfile(value)  # type: ignore[attr-defined]
            elif kind == "path":
                chosen = next((p for p in value if os.path.exists(p)), value[-1])
                if os.path.exists(chosen):
                    subprocess.Popen([chosen], shell=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                else:
                    subprocess.Popen([comspec, "/c", "start", "", chosen], shell=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=no_win)
            else:
                subprocess.Popen([comspec, "/c", "start", "", value], shell=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=no_win)
            return {"ok": True, "message": f"Opening {app_name}."}

        # 2. Search installed Windows Start Menu .lnk shortcuts FIRST (Word, Photoshop, VN, Git, etc.)
        shortcut = _scan_start_menu_shortcuts(app_name)
        if shortcut is not None:
            os.startfile(str(shortcut))  # type: ignore[attr-defined]
            return {"ok": True, "message": f"Opening {shortcut.stem}."}

        # 3. Search ALL Microsoft Store / UWP / PWA desktop apps (Instagram, Pinterest, ChatGPT, MyASUS, Snipping Tool...)
        uwp = _find_uwp_app_id(app_name)
        if uwp is not None:
            uwp_name, app_id = uwp
            subprocess.Popen(
                ["explorer.exe", f"shell:AppsFolder\\{app_id}"],
                shell=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return {"ok": True, "message": f"Opening {uwp_name}."}

        # 4. Fallback to web URLs (YouTube, Gmail, Gemini, etc.) only if no desktop app matched
        url_target = APP_MAP.get(key)
        if url_target and url_target[0] == "url":
            webbrowser.open(url_target[1])
            return {"ok": True, "message": f"Opening {app_name} in browser."}

        try:
            subprocess.Popen([comspec, "/c", "start", "", app_name], shell=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=no_win)
            return {"ok": True, "message": f"Opening {app_name}."}
        except Exception as exc:
            return {"ok": False, "error": f"Could not open {app_name}: {exc}"}

    def _tool_close_app(self, app_name: str) -> dict:
        import psutil

        q = app_name.strip().lower()
        alias_exe = {
            "chrome": "chrome.exe",
            "edge": "msedge.exe",
            "notepad": "notepad.exe",
            "calculator": "calculatorapp.exe",
            "whatsapp": "whatsapp.exe",
            "spotify": "spotify.exe",
            "vs code": "code.exe",
            "vscode": "code.exe",
            "paint": "mspaint.exe",
            "discord": "discord.exe",
            "telegram": "telegram.exe",
        }
        target = alias_exe.get(q, q)
        closed = 0
        for proc in psutil.process_iter(["name"]):
            try:
                pname = (proc.info["name"] or "").lower()
                if target in pname or q in pname:
                    proc.terminate()
                    closed += 1
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        if closed:
            return {"ok": True, "message": f"Closed {app_name}."}
        return {"ok": False, "error": f"I couldn't find a running window for {app_name}."}

    def _tool_window_control(self, action: str) -> dict:
        import pyautogui

        pyautogui.FAILSAFE = False
        act = action.strip().lower()
        if act in {"desktop", "show desktop", "minimize all"}:
            pyautogui.hotkey("win", "d")
            return {"ok": True, "message": "Showing desktop."}
        if act == "minimize":
            pyautogui.hotkey("win", "down")
            return {"ok": True, "message": "Window minimized."}
        if act == "maximize":
            pyautogui.hotkey("win", "up")
            return {"ok": True, "message": "Window maximized."}
        if act in {"switch", "next window", "alt tab"}:
            pyautogui.hotkey("alt", "tab")
            return {"ok": True, "message": "Switched window."}
        if act == "close":
            pyautogui.hotkey("alt", "f4")
            return {"ok": True, "message": "Closed active window."}
        return {"ok": False, "error": f"Unknown window action: {action}"}

    # ── Web & YouTube & Weather ──────────────────────────────────────────

    @staticmethod
    def _clean_instagram_query(query: str) -> str:
        """Strip filler words like 'account', 'profile', 'on instagram' from an Instagram search/handle."""
        q = re.sub(r"\s+", " ", (query or "").strip())
        q = re.sub(r"\b(?:on|in)\s+(?:instagram|insta|ig)\b", "", q, flags=re.IGNORECASE).strip()
        q = re.sub(r"^(?:open|search|find|show|go\s+to|the)\s+", "", q, flags=re.IGNORECASE).strip()
        for _ in range(3):
            q = re.sub(
                r"\b(?:official\s+)?(?:account|profile|page|handle|id|channel|user)\b$",
                "",
                q,
                flags=re.IGNORECASE,
            ).strip()
        q = re.sub(r"['’]s$", "", q).strip()
        return q.lstrip("@").strip()

    @staticmethod
    def _find_instagram_pwa_hwnd() -> Optional[int]:
        """Find the HWND of the Instagram desktop PWA via fast Win32 EnumWindows (0.002s)."""
        user32 = ctypes.windll.user32
        browser_suffixes = ("- google chrome", "- microsoft edge", "- brave", "- mozilla firefox", "- opera")
        found: Optional[int] = None

        @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
        def _cb(hwnd, _lparam):
            nonlocal found
            if not user32.IsWindowVisible(hwnd):
                return True
            length = user32.GetWindowTextLengthW(hwnd)
            if length <= 0:
                return True
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            tl = buf.value.replace("\u200b", "").strip().lower()
            if "instagram" in tl and not any(suf in tl for suf in browser_suffixes):
                found = int(hwnd)
                return False
            return True

        user32.EnumWindows(_cb, 0)
        return found

    def _open_in_instagram_app(self, query: str) -> Optional[dict]:
        """Navigate or search directly inside the Instagram Windows desktop app instead of opening Chrome."""
        import pyautogui
        from pywinauto import Desktop

        clean_q = self._clean_instagram_query(query)
        ql = clean_q.lower()

        try:
            user32 = ctypes.windll.user32
            hwnd = self._find_instagram_pwa_hwnd()
            if hwnd is None:
                uwp = _find_uwp_app_id("instagram")
                if uwp is None:
                    return None
                subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{uwp[1]}"])
                deadline = time.time() + 10.0
                while time.time() < deadline:
                    hwnd = self._find_instagram_pwa_hwnd()
                    if hwnd is not None:
                        break
                    time.sleep(0.3)
                if hwnd is None:
                    return None
                time.sleep(1.5)

            if user32.IsIconic(hwnd):
                user32.ShowWindow(hwnd, 9)  # SW_RESTORE so Edge PWA wakes up UIA Document
                time.sleep(0.6)

            spec = Desktop(backend="uia").window(handle=hwnd)
            try:
                spec.set_focus()
            except Exception:
                try:
                    user32.SetForegroundWindow(hwnd)
                except Exception:
                    pass
            time.sleep(0.2)

            doc = spec.child_window(control_type="Document")
            doc.wait("exists", timeout=6.0)

            def _invoke_nav(title_pattern: str) -> bool:
                try:
                    link = doc.child_window(title_re=title_pattern, control_type="Hyperlink")
                    if link.exists(timeout=2.0):
                        ctrl = link.wrapper_object()
                        try:
                            ctrl.invoke()
                        except Exception:
                            ctrl.click_input()
                        return True
                except Exception:
                    pass
                return False

            if not ql or ql in {"instagram", "insta", "ig", "home", "feed"}:
                _invoke_nav(r"^Home$")
                return {"ok": True, "message": "Instagram desktop app is open."}
            if ql in {"dm", "dms", "messages", "message", "inbox", "chat"}:
                if _invoke_nav(r".*Messages.*"):
                    return {"ok": True, "message": "Opened Messages in the Instagram app."}
            if ql in {"reels", "reel"}:
                if _invoke_nav(r"^Reels$"):
                    return {"ok": True, "message": "Opened Reels in the Instagram app."}
            if ql in {"notifications", "notification", "activity"}:
                if _invoke_nav(r"^Notifications$"):
                    return {"ok": True, "message": "Opened Notifications in the Instagram app."}

            # Open or reuse the in-app Search box
            edit_spec = doc.child_window(title="Search input", control_type="Edit")
            if not edit_spec.exists(timeout=0.35):
                if not _invoke_nav(r"^Search$"):
                    return None
                if not edit_spec.exists(timeout=2.5):
                    # Retry with direct click_input in case DOM ignored UIA invoke
                    try:
                        link = doc.child_window(title_re=r"^Search$", control_type="Hyperlink")
                        if link.exists(timeout=1.0):
                            link.wrapper_object().click_input()
                    except Exception:
                        pass
                edit_spec.wait("exists", timeout=5.0)

            edit_ctrl = edit_spec.wrapper_object()
            edit_rect = edit_ctrl.rectangle()
            edit_ctrl.click_input()
            time.sleep(0.1)
            pyautogui.FAILSAFE = False
            pyautogui.hotkey("ctrl", "a")
            pyautogui.press("backspace")
            if clean_q.isascii():
                pyautogui.write(clean_q, interval=0.02)
            else:
                import pyperclip

                pyperclip.copy(clean_q)
                pyautogui.hotkey("ctrl", "v")

            # Poll early starting at 0.65s so fast results open immediately without extra waiting
            time.sleep(0.65)
            q_tokens = [t for t in re.split(r"[\s._]+", ql) if len(t) >= 2]
            best_ctrl = None
            best_label = ""
            best_score = -10**9

            # Find the shallowest ancestor containing both Search input and result links
            deadline = time.time() + 2.8
            while time.time() < deadline:
                try:
                    anc = edit_ctrl.parent()
                    candidates = []
                    for _ in range(4):
                        anc = anc.parent()
                        if anc is None:
                            break
                        for c in anc.descendants(control_type="Hyperlink"):
                            txt = (c.window_text() or "").strip()
                            if not txt or txt.lower() in {"clear", "clear all"}:
                                continue
                            r = c.rectangle()
                            if (
                                r.left >= edit_rect.left - 120
                                and r.right <= edit_rect.right + 120
                                and edit_rect.bottom + 5 < r.top < edit_rect.bottom + 550
                            ):
                                candidates.append((c, txt, r))
                        if candidates:
                            break
                    if candidates:
                        for c, txt, r in candidates:
                            tl = txt.lower()
                            score = 0
                            if ql and ql in tl:
                                score += 12
                            score += sum(5 for tok in q_tokens if tok in tl)
                            if "verified" in tl:
                                score += 4
                            if not tl.endswith("'s profile picture"):
                                score += 3
                            score -= r.top / 1000.0
                            if score > best_score:
                                best_score = score
                                best_ctrl = c
                                best_label = txt
                        break
                except Exception:
                    pass
                time.sleep(0.25)

            if best_ctrl is not None:
                try:
                    best_ctrl.invoke()
                except Exception:
                    best_ctrl.click_input()
                short_name = best_label.split("'s profile picture")[-1].strip() or best_label
                short_name = short_name.split("•")[0].strip()[:60]
                return {"ok": True, "message": f"Opened {short_name} in the Instagram app."}

            return {"ok": True, "message": f"Searched for '{clean_q}' in the Instagram app."}
        except Exception as exc:
            log.warning("Instagram desktop UIA search failed, falling back to browser: %s", exc)
            return None

    def _tool_search_in_app(self, query: str) -> dict:
        """Search directly inside the currently active/open desktop app or page instead of opening a new browser search."""
        import pyautogui
        import pyperclip

        q = (query or "").strip()
        if not q:
            return {"ok": False, "error": "Please say what to search."}

        user32 = ctypes.windll.user32
        top_windows: List[tuple[int, str, str]] = []

        @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
        def _cb(hwnd, _lparam):
            if not user32.IsWindowVisible(hwnd):
                return True
            length = user32.GetWindowTextLengthW(hwnd)
            if length <= 0:
                return True
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            title = buf.value.replace("\u200b", "").strip()
            tl = title.lower()
            if not title or tl in {"program manager", "windows input experience", "search"} or tl.startswith("nova"):
                return True
            cls_buf = ctypes.create_unicode_buffer(128)
            user32.GetClassNameW(hwnd, cls_buf, 128)
            top_windows.append((int(hwnd), title, cls_buf.value))
            return len(top_windows) < 5

        user32.EnumWindows(_cb, 0)
        if not top_windows:
            return self._tool_web_search(q, site="google")

        hwnd, title, cls_name = top_windows[0]
        tl = title.lower()
        browser_suffixes = ("- google chrome", "- microsoft edge", "- brave", "- mozilla firefox", "- opera")
        is_browser = any(s in tl for s in browser_suffixes)

        # 1. Instagram desktop app
        if "instagram" in tl and not is_browser:
            res = self._open_in_instagram_app(q)
            if res is not None:
                return res

        # 2. WhatsApp desktop app
        if "whatsapp" in tl:
            if self._open_whatsapp_contact_by_search(q):
                return {"ok": True, "message": f"Searched WhatsApp for '{q}'."}

        self._focus_hwnd(hwnd)
        pyautogui.FAILSAFE = False

        # 3. YouTube tab already open in browser
        if "youtube" in tl:
            pyautogui.press("/")
            time.sleep(0.15)
            pyautogui.hotkey("ctrl", "a")
            pyperclip.copy(q)
            pyautogui.hotkey("ctrl", "v")
            time.sleep(0.08)
            pyautogui.press("enter")
            return {"ok": True, "message": f"Searched YouTube for '{q}'."}

        # 4. File Explorer
        if cls_name == "CabinetWClass" or "file explorer" in tl:
            pyautogui.hotkey("ctrl", "e")
            time.sleep(0.18)
            pyautogui.hotkey("ctrl", "a")
            pyperclip.copy(q)
            pyautogui.hotkey("ctrl", "v")
            time.sleep(0.08)
            pyautogui.press("enter")
            return {"ok": True, "message": f"Searched in File Explorer for '{q}'."}

        # 5. VS Code / Antigravity / Cursor
        if any(k in tl for k in ("visual studio code", "antigravity", "cursor")):
            pyautogui.hotkey("ctrl", "shift", "f")
            time.sleep(0.18)
            pyperclip.copy(q)
            pyautogui.hotkey("ctrl", "v")
            time.sleep(0.08)
            pyautogui.press("enter")
            return {"ok": True, "message": f"Searched in {title[:30]} for '{q}'."}

        # 6. General UIA Edit search/input box inside the currently open app (Settings, Spotify, ChatGPT, Gemini, Pinterest...)
        try:
            from pywinauto import Desktop

            win = Desktop(backend="uia").window(handle=hwnd)
            edits = win.descendants(control_type="Edit")
            target_edit = None
            best_score = -1
            for e in edits:
                r = e.rectangle()
                if r.right <= r.left or r.bottom <= r.top:
                    continue
                name = ((e.window_text() or "") + " " + (e.element_info.name or "")).lower()
                score = 1
                if any(k in name for k in ("search", "find", "ask", "prompt", "message", "type", "filter")):
                    score += 10
                if "address" in name or "url" in name:
                    score -= 5
                if score > best_score:
                    best_score = score
                    target_edit = e
            if target_edit is not None and best_score >= 1:
                target_edit.click_input()
                time.sleep(0.1)
                pyautogui.hotkey("ctrl", "a")
                pyperclip.copy(q)
                pyautogui.hotkey("ctrl", "v")
                time.sleep(0.08)
                pyautogui.press("enter")
                app_label = title.split(" - ")[0][:40]
                return {"ok": True, "message": f"Searched for '{q}' inside {app_label}."}
        except Exception as exc:
            log.debug("UIA in-app search fallback on %s: %s", title, exc)

        # 6.5 Vision-guided search/prompt box fallback for Chromium/PWA apps (Gemini, Pinterest, ChatGPT...)
        if self.settings.gemini_api_key and not is_browser:
            if self._vision_click("search bar or ask prompt text input box"):
                time.sleep(0.15)
                pyautogui.hotkey("ctrl", "a")
                pyperclip.copy(q)
                pyautogui.hotkey("ctrl", "v")
                time.sleep(0.08)
                pyautogui.press("enter")
                return {"ok": True, "message": f"Searched for '{q}' inside {title[:40]}."}

        # 7. Standard in-app search shortcut fallback
        if any(k in tl for k in ("discord", "slack", "notion", "spotify", "pinterest", "chatgpt")):
            pyautogui.hotkey("ctrl", "k")
        elif "settings" in tl:
            pyautogui.hotkey("ctrl", "e")
        else:
            pyautogui.hotkey("ctrl", "f")
        time.sleep(0.18)
        pyperclip.copy(q)
        pyautogui.hotkey("ctrl", "v")
        time.sleep(0.08)
        pyautogui.press("enter")
        return {"ok": True, "message": f"Searched for '{q}' inside {title[:40]}."}

    def _tool_web_search(self, query: str, site: str = "google") -> dict:
        q = query.strip()
        s = (site or "google").strip().lower()
        enc = urllib.parse.quote_plus(q)
        if s in {"youtube", "yt"}:
            url = f"https://www.youtube.com/results?search_query={enc}"
        elif s in {"instagram", "ig", "insta"}:
            app_res = self._open_in_instagram_app(q)
            if app_res is not None:
                return app_res
            clean_q = self._clean_instagram_query(q)
            ql = clean_q.lower()
            if not clean_q or ql in {"instagram", "insta", "ig", "home", "feed"}:
                url = "https://www.instagram.com/"
            elif ql in {"dm", "dms", "messages", "inbox", "chat"}:
                url = "https://www.instagram.com/direct/inbox/"
            elif " " not in clean_q and len(clean_q) >= 3:
                handle = re.sub(r"[^a-zA-Z0-9._]", "", clean_q)
                url = f"https://www.instagram.com/{handle}/" if handle else "https://www.instagram.com/"
            else:
                url = f"https://www.google.com/search?q={urllib.parse.quote_plus('site:instagram.com ' + clean_q)}"
        elif s == "amazon":
            url = f"https://www.amazon.in/s?k={enc}"
        elif s == "flipkart":
            url = f"https://www.flipkart.com/search?q={enc}"
        elif s == "github":
            url = f"https://github.com/search?q={enc}"
        elif s in {"twitter", "x"}:
            url = f"https://x.com/search?q={enc}"
        elif s == "reddit":
            url = f"https://www.reddit.com/search/?q={enc}"
        elif s == "wikipedia":
            url = f"https://en.wikipedia.org/wiki/Special:Search?search={enc}"
        elif s == "maps":
            url = f"https://www.google.com/maps/search/?api=1&query={enc}"
        else:
            url = f"https://www.google.com/search?q={enc}"
        webbrowser.open(url)
        return {"ok": True, "message": f"Searching {site or 'Google'} for '{q}'."}

    def _find_active_web_or_app_hwnd(self, title_hint: str = "") -> Optional[tuple[int, str]]:
        """Find the top-most visible browser or Instagram PWA window via fast Win32 EnumWindows."""
        user32 = ctypes.windll.user32
        browser_suffixes = ("- google chrome", "- microsoft edge", "- brave", "- mozilla firefox", "- opera")
        hint = (title_hint or "").strip().lower()
        candidates: List[tuple[int, str, bool]] = []

        @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
        def _cb(hwnd, _lparam):
            if not user32.IsWindowVisible(hwnd):
                return True
            length = user32.GetWindowTextLengthW(hwnd)
            if length <= 0:
                return True
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            title = buf.value.replace("\u200b", "").strip()
            tl = title.lower()
            if not title or tl.startswith("nova"):
                return True
            is_browser = any(suf in tl for suf in browser_suffixes)
            is_insta = "instagram" in tl and not is_browser
            if is_browser or is_insta:
                candidates.append((int(hwnd), title, is_browser))
            return len(candidates) < 10

        user32.EnumWindows(_cb, 0)
        if not candidates:
            return None
        if hint:
            for hwnd, title, _ in candidates:
                if hint in title.lower():
                    return hwnd, title
        for hwnd, title, is_browser in candidates:
            if is_browser:
                return hwnd, title
        return candidates[0][0], candidates[0][1]

    @staticmethod
    def _focus_hwnd(hwnd: int) -> None:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, 9)
            time.sleep(0.22)
        fg_hwnd = user32.GetForegroundWindow()
        cur_tid = kernel32.GetCurrentThreadId()
        fg_tid = user32.GetWindowThreadProcessId(fg_hwnd, None) if fg_hwnd else 0
        attached = False
        if fg_tid and fg_tid != cur_tid:
            attached = bool(user32.AttachThreadInput(fg_tid, cur_tid, True))
        try:
            user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x0002 | 0x0001 | 0x0040)
            user32.BringWindowToTop(hwnd)
            user32.SetForegroundWindow(hwnd)
            user32.SetWindowPos(hwnd, -2, 0, 0, 0, 0, 0x0002 | 0x0001)
        except Exception:
            pass
        finally:
            if attached:
                user32.AttachThreadInput(fg_tid, cur_tid, False)
        time.sleep(0.1)

    def _tool_click_on_page(self, target: str = "first", index: int = 1) -> dict:
        """Click a search result, link, tab, or button inside the currently open browser/app page."""
        from pywinauto import Desktop

        raw = (target or "first").strip()
        low = raw.lower()

        ordinals = {
            "first": 1, "1st": 1, "top": 1, "one": 1, "1": 1,
            "second": 2, "2nd": 2, "two": 2, "2": 2,
            "third": 3, "3rd": 3, "three": 3, "3": 3,
            "fourth": 4, "4th": 4, "four": 4, "4": 4,
            "fifth": 5, "5th": 5, "five": 5, "5": 5,
        }
        cleaned = re.sub(
            r"\b(?:open|click|select|tap|the|in\s+it|on\s+it|init|link|result|video|post|option|item|button)\b",
            " ",
            low,
        )
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        positional_idx: Optional[int] = None
        if cleaned in ordinals:
            positional_idx = ordinals[cleaned]
        elif not cleaned:
            positional_idx = max(1, int(index or 1))
        elif index and index > 1 and any(w in low for w in ("link", "result", "video", "first", "second", "third", "fourth", "fifth")):
            positional_idx = int(index)

        win_info = self._find_active_web_or_app_hwnd()
        if not win_info:
            return {"ok": False, "error": "No browser or app page is currently open to click in."}

        hwnd, title = win_info
        self._focus_hwnd(hwnd)

        spec = Desktop(backend="uia").window(handle=hwnd)
        try:
            doc_spec = spec.child_window(control_type="Document")
            container = doc_spec.wrapper_object() if doc_spec.exists(timeout=1.5) else spec.wrapper_object()
        except Exception:
            container = spec.wrapper_object()

        title_low = title.lower()
        is_google = "google search" in title_low or "- google" in title_low
        is_youtube = "youtube" in title_low

        ignore_exact = {
            "ai mode", "all", "images", "news", "videos", "forums", "shopping",
            "short videos", "web", "books", "finance", "flights", "more", "tools",
            "skip to main content", "accessibility help", "accessibility feedback",
            "sign in", "search", "clear", "clear all", "settings", "privacy", "terms",
            "more images", "more news", "home", "shorts", "subscriptions", "you",
            "history", "google", "about this result",
        }

        if positional_idx is not None:
            raw_links = container.descendants(control_type="Hyperlink")
            results = []
            seen_pos = []
            for c in raw_links:
                txt = (c.window_text() or "").strip()
                if not txt:
                    continue
                tl = txt.lower()
                if tl in ignore_exact or tl.startswith("http://") and len(tl) < 12:
                    continue
                r = c.rectangle()
                if r.right <= r.left or r.bottom <= r.top or r.top < 180 or r.left < 60:
                    continue
                if is_google and (r.top < 270 or r.left > 920):
                    # Skip top nav tabs and right-hand sidebar facts when user asks for "first link"
                    if len(txt) < 20:
                        continue
                if is_youtube and (r.left < 220 or len(txt) < 8):
                    continue
                if len(txt) < 6:
                    continue
                if any(abs(r.top - py) < 12 and abs(r.left - px) < 30 for px, py in seen_pos):
                    continue
                seen_pos.append((r.left, r.top))
                results.append((r.top, r.left, c, txt))

            results.sort(key=lambda item: (item[0], item[1]))
            if not results:
                return {"ok": False, "error": f"Could not find clickable result links on '{title[:40]}'."}
            pick = results[min(positional_idx - 1, len(results) - 1)]
            ctrl, label = pick[2], pick[3]
            try:
                ctrl.invoke()
            except Exception:
                ctrl.click_input()
            short = re.sub(r"\s+", " ", label)[:65]
            return {"ok": True, "message": f"Opened '{short}'."}

        # Named target search across Hyperlinks and Buttons
        tokens = [t for t in re.split(r"\s+", cleaned) if len(t) >= 2]
        best_ctrl = None
        best_label = ""
        best_score = 0
        for ctype in ("Hyperlink", "Button"):
            for c in container.descendants(control_type=ctype):
                txt = (c.window_text() or "").strip()
                if not txt:
                    continue
                r = c.rectangle()
                if r.right <= r.left or r.bottom <= r.top or r.top < 120:
                    continue
                tl = txt.lower()
                score = 0
                if tl == cleaned:
                    score += 50
                elif cleaned in tl:
                    score += 22
                score += sum(8 for tok in tokens if tok in tl)
                if score > 0 and 120 <= r.top <= 1100:
                    score += 4
                if score > best_score:
                    best_score = score
                    best_ctrl = c
                    best_label = txt

        if best_ctrl is None:
            return {"ok": False, "error": f"Couldn't find '{raw}' on the current page."}
        try:
            best_ctrl.invoke()
        except Exception:
            best_ctrl.click_input()
        short = re.sub(r"\s+", " ", best_label)[:65]
        return {"ok": True, "message": f"Clicked '{short}'."}

    def _tool_browser_action(self, action: str) -> dict:
        import pyautogui

        pyautogui.FAILSAFE = False
        win_info = self._find_active_web_or_app_hwnd()
        if win_info:
            self._focus_hwnd(win_info[0])
        act = action.strip().lower()
        if act in {"scroll_down", "scroll down", "down"}:
            pyautogui.scroll(-600)
            return {"ok": True, "message": "Scrolled down."}
        if act in {"scroll_up", "scroll up", "up"}:
            pyautogui.scroll(600)
            return {"ok": True, "message": "Scrolled up."}
        if act in {"new_tab", "new tab"}:
            pyautogui.hotkey("ctrl", "t")
            return {"ok": True, "message": "Opened new tab."}
        if act in {"close_tab", "close tab"}:
            pyautogui.hotkey("ctrl", "w")
            return {"ok": True, "message": "Closed current tab."}
        if act == "back":
            pyautogui.hotkey("alt", "left")
            return {"ok": True, "message": "Went back."}
        if act == "forward":
            pyautogui.hotkey("alt", "right")
            return {"ok": True, "message": "Went forward."}
        if act in {"refresh", "reload"}:
            pyautogui.press("f5")
            return {"ok": True, "message": "Refreshed page."}
        return {"ok": False, "error": f"Unknown browser action: {action}"}

    def _tool_open_website(self, url: str) -> dict:
        target = url.strip()
        if not target.startswith(("http://", "https://")):
            target = "https://" + target
        webbrowser.open(target)
        return {"ok": True, "message": f"Opening {target}."}

    def _tool_play_youtube(self, query: str) -> dict:
        q = query.strip()
        search_url = f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(q)}"
        webbrowser.open(search_url)
        return {"ok": True, "message": f"Opening YouTube for '{q}'."}

    def _tool_youtube_control(self, action: str) -> dict:
        import pyautogui

        pyautogui.FAILSAFE = False
        win_info = self._find_active_web_or_app_hwnd(title_hint="youtube")
        if win_info:
            self._focus_hwnd(win_info[0])
        act = action.strip().lower()
        key_map = {
            "play": "k",
            "pause": "k",
            "play_pause": "k",
            "toggle": "k",
            "mute": "m",
            "unmute": "m",
            "fullscreen": "f",
            "exit_fullscreen": "f",
            "theater": "t",
            "captions": "c",
            "subtitles": "c",
            "forward": "l",
            "forward_10s": "l",
            "skip": "l",
            "back": "j",
            "back_10s": "j",
            "rewind": "j",
            "restart": "0",
        }
        if act in {"next", "next_video"}:
            pyautogui.hotkey("shift", "n")
            return {"ok": True, "message": "Next YouTube video."}
        if act in {"previous", "prev", "prev_video"}:
            pyautogui.hotkey("shift", "p")
            return {"ok": True, "message": "Previous YouTube video."}
        key = key_map.get(act)
        if not key:
            return {"ok": False, "error": f"Unknown YouTube control: {action}"}
        pyautogui.press(key)
        return {"ok": True, "message": f"YouTube '{act}' done."}

    def _get_top_non_nova_window(self) -> Optional[tuple[int, str]]:
        user32 = ctypes.windll.user32
        found: List[tuple[int, str]] = []

        @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
        def _cb(hwnd, _lparam):
            if not user32.IsWindowVisible(hwnd):
                return True
            length = user32.GetWindowTextLengthW(hwnd)
            if length <= 0:
                return True
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            title = buf.value.replace("\u200b", "").strip()
            tl = title.lower()
            if not title or tl in {"program manager", "windows input experience", "search"} or tl.startswith("nova"):
                return True
            found.append((int(hwnd), title))
            return False

        user32.EnumWindows(_cb, 0)
        return found[0] if found else None

    def _vision_click(self, target: str) -> bool:
        """Use Gemini Vision on a live screenshot to locate and click a UI control by description."""
        import io
        import pyautogui
        from google import genai
        from google.genai import types

        if not self.settings.gemini_api_key:
            return False
        try:
            sw, sh = pyautogui.size()
            img = pyautogui.screenshot()
            img.thumbnail((1280, 1280))
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=80)
            client = genai.Client(api_key=self.settings.gemini_api_key)
            prompt = (
                f"Find the UI element matching '{target}' on this Windows screen. "
                "Return ONLY compact JSON: {\"found\": true, \"x\": <0-1000>, \"y\": <0-1000>} "
                "where (x, y) is normalized 0..1000 center coordinates from top-left (0,0) to bottom-right (1000,1000). "
                "If not visible, return {\"found\": false}."
            )
            resp = client.models.generate_content(
                model=self.settings.gemini_model,
                contents=[types.Part.from_bytes(data=buf.getvalue(), mime_type="image/jpeg"), prompt],
                config=types.GenerateContentConfig(
                    temperature=0.0,
                    thinking_config=types.ThinkingConfig(thinking_level="LOW"),
                ) if "3." in (self.settings.gemini_model or "") else types.GenerateContentConfig(temperature=0.0),
            )
            raw = (resp.text or "").strip()
            m = re.search(r"\{.*\}", raw, re.DOTALL)
            if not m:
                return False
            data = json.loads(m.group(0))
            if not data.get("found"):
                return False
            nx = max(0, min(1000, float(data.get("x", 0))))
            ny = max(0, min(1000, float(data.get("y", 0))))
            px, py = int(nx * sw / 1000.0), int(ny * sh / 1000.0)
            pyautogui.FAILSAFE = False
            pyautogui.click(px, py)
            return True
        except Exception as exc:
            log.debug("Vision click failed for %r: %s", target, exc)
            return False

    def _tool_wait_seconds(self, seconds: float = 1.5) -> dict:
        dur = max(0.2, min(6.0, float(seconds or 1.5)))
        time.sleep(dur)
        return {"ok": True, "message": f"Waited {dur:.1f}s."}

    def _tool_inspect_screen_ui(self, question: str = "") -> dict:
        """Inspect interactive UI controls on the active window and optionally describe screen state."""
        win_info = self._get_top_non_nova_window()
        elements: List[str] = []
        title = "Desktop"
        if win_info:
            hwnd, title = win_info
            try:
                from pywinauto import Desktop

                win = Desktop(backend="uia").window(handle=hwnd)
                for ctype in ("Button", "Edit", "MenuItem", "TabItem", "Hyperlink"):
                    for c in win.descendants(control_type=ctype):
                        txt = (c.window_text() or c.element_info.name or "").strip()
                        if not txt or len(txt) > 55:
                            continue
                        r = c.rectangle()
                        if r.right <= r.left or r.bottom <= r.top:
                            continue
                        tag = f"{ctype}:{txt}"
                        if tag not in elements:
                            elements.append(tag)
                        if len(elements) >= 35:
                            break
                    if len(elements) >= 35:
                        break
            except Exception as exc:
                log.debug("UIA inspect failed: %s", exc)
        msg = f"Active window: {title}. Visible UI elements: " + (", ".join(elements) if elements else "none via UIA")
        vis_q = question.strip() or (
            "List the main visible clickable buttons, menus, templates, or input boxes on screen concisely."
            if len(elements) <= 5 else ""
        )
        if vis_q and self.settings.gemini_api_key:
            vis = self._tool_analyze_screen(vis_q)
            if vis.get("ok"):
                msg += f". Vision: {vis.get('message')}"
        return {"ok": True, "message": msg}

    def _tool_click_ui_element(self, target: str, app_name: str = "") -> dict:
        """Click any button, field, tab, link, or menu item by label using UIA + Gemini Vision fallback."""
        import pyautogui
        from pywinauto import Desktop

        q = (target or "").strip()
        if not q:
            return {"ok": False, "error": "Specify which UI element to click."}

        if app_name.strip():
            _focus_window_by_title(re.escape(app_name.strip()))
            time.sleep(0.25)

        win_info = self._get_top_non_nova_window()
        if win_info:
            hwnd, title = win_info
            self._focus_hwnd(hwnd)
            cleaned = q.lower()
            tokens = [t for t in re.split(r"\s+", cleaned) if len(t) >= 2]
            best_ctrl = None
            best_label = ""
            best_score = 0
            try:
                win = Desktop(backend="uia").window(handle=hwnd)
                for ctype in ("Button", "Edit", "MenuItem", "TabItem", "Hyperlink", "ListItem", "CheckBox", "ComboBox", "Text"):
                    for c in win.descendants(control_type=ctype):
                        txt = (c.window_text() or c.element_info.name or "").strip()
                        if not txt:
                            continue
                        r = c.rectangle()
                        if r.right <= r.left or r.bottom <= r.top:
                            continue
                        tl = txt.lower()
                        score = 0
                        if tl == cleaned:
                            score += 60
                        elif cleaned in tl:
                            score += 26
                        score += sum(9 for tok in tokens if tok in tl)
                        if score > best_score:
                            best_score = score
                            best_ctrl = c
                            best_label = txt
            except Exception as exc:
                log.debug("UIA click scan error: %s", exc)

            if best_ctrl is not None and best_score >= 9:
                try:
                    best_ctrl.invoke()
                except Exception:
                    try:
                        best_ctrl.click_input()
                    except Exception:
                        r = best_ctrl.rectangle()
                        pyautogui.click((r.left + r.right) // 2, (r.top + r.bottom) // 2)
                return {"ok": True, "message": f"Clicked '{best_label[:50]}'."}

        if self._vision_click(q):
            return {"ok": True, "message": f"Clicked '{q}' on screen."}
        return {"ok": False, "error": f"Could not find '{q}' on screen. Call inspect_screen_ui() to see the exact labels visible right now."}

    def _tool_type_into_field(self, field: str, text: str, press_enter: bool = False, replace_existing: bool = True) -> dict:
        """Click/focus a specific input box or field by name and type text into it."""
        import pyautogui
        import pyperclip

        clicked = self._tool_click_ui_element(field)
        if not clicked.get("ok"):
            return clicked
        time.sleep(0.15)
        pyautogui.FAILSAFE = False
        if replace_existing:
            pyautogui.hotkey("ctrl", "a")
        pyperclip.copy(text)
        pyautogui.hotkey("ctrl", "v")
        if press_enter:
            time.sleep(0.08)
            pyautogui.press("enter")
        return {"ok": True, "message": f"Typed into '{field}'."}

    def _tool_analyze_screen(self, question: str = "Briefly describe what is on my screen.") -> dict:
        import io
        import pyautogui
        from google import genai
        from google.genai import types

        if not self.settings.gemini_api_key:
            return {"ok": False, "error": "Gemini API key is required for screen vision."}
        img = pyautogui.screenshot()
        img.thumbnail((1280, 1280))
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=80)
        client = genai.Client(api_key=self.settings.gemini_api_key)
        resp = client.models.generate_content(
            model=self.settings.gemini_model,
            contents=[
                types.Part.from_bytes(data=buf.getvalue(), mime_type="image/jpeg"),
                f"Look at this Windows desktop screenshot and answer concisely in 1-3 plain sentences (no markdown): {question}",
            ],
        )
        ans = (resp.text or "I looked at your screen but couldn't describe it.").strip()
        return {"ok": True, "message": ans}

    def _tool_get_news(self, topic: str = "top") -> dict:
        import xml.etree.ElementTree as ET

        t = (topic or "top").strip().lower()
        if t in {"top", "general", "latest", "headlines", ""}:
            url = "https://news.google.com/rss?hl=en-IN&gl=IN&ceid=IN:en"
        else:
            url = f"https://news.google.com/rss/search?q={urllib.parse.quote_plus(topic)}&hl=en-IN&gl=IN&ceid=IN:en"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=6) as resp:
                xml_data = resp.read()
            root = ET.fromstring(xml_data)
            titles = []
            for item in root.findall(".//item")[:4]:
                title_el = item.find("title")
                if title_el is not None and title_el.text:
                    titles.append(title_el.text.split(" - ")[0].strip())
            if not titles:
                return {"ok": False, "error": "No headlines found right now."}
            return {"ok": True, "message": "Top headlines: " + "; ".join(titles) + "."}
        except Exception as exc:
            return {"ok": False, "error": f"Couldn't fetch news: {exc}"}

    def _tool_set_reminder(self, text: str, delay_seconds: int = 0, at_time: str = "") -> dict:
        now = dt.datetime.now()
        due_ts = 0.0
        if delay_seconds and int(delay_seconds) > 0:
            due_ts = time.time() + int(delay_seconds)
        elif at_time.strip():
            raw = at_time.strip().upper().replace(".", "")
            parsed_dt = None
            for fmt in ("%I:%M %p", "%I %p", "%H:%M"):
                try:
                    t_obj = dt.datetime.strptime(raw, fmt).time()
                    parsed_dt = dt.datetime.combine(now.date(), t_obj)
                    if parsed_dt <= now:
                        parsed_dt += dt.timedelta(days=1)
                    break
                except ValueError:
                    continue
            if parsed_dt is not None:
                due_ts = parsed_dt.timestamp()
        if due_ts <= 0:
            due_ts = time.time() + 300  # default 5 min if unspecified

        due_human = dt.datetime.fromtimestamp(due_ts).strftime("%I:%M %p")
        reminders = _load_reminders()
        reminders.append({"text": text.strip(), "due_ts": due_ts, "due_human": due_human, "done": False})
        _save_reminders(reminders)

        def _fire() -> None:
            msg = f"Reminder: {text.strip()}"
            if self.on_timer_done:
                self.on_timer_done(msg)

        wait_s = max(1.0, due_ts - time.time())
        if wait_s <= 86400:
            t = threading.Timer(wait_s, _fire)
            t.daemon = True
            t.start()
            self._timers.append(t)
        return {"ok": True, "message": f"Reminder set for {due_human}: {text.strip()}."}

    def _tool_list_reminders(self) -> dict:
        items = [r for r in _load_reminders() if not r.get("done") and r.get("due_ts", 0) > time.time() - 60]
        if not items:
            return {"ok": True, "message": "No upcoming reminders."}
        summary = "; ".join(f"{r['text']} at {r.get('due_human', '')}" for r in items[:8])
        return {"ok": True, "message": f"Upcoming reminders: {summary}."}

    def _tool_clear_reminders(self) -> dict:
        _save_reminders([])
        return {"ok": True, "message": "Cleared all reminders."}

    def _tool_run_routine(self, routine_name: str) -> dict:
        r = routine_name.strip().lower()
        if "morning" in r:
            weather = self._tool_get_weather().get("message", "")
            status = self._tool_get_system_status().get("message", "")
            notes = self._tool_list_notes().get("message", "")
            self._tool_open_app("chrome")
            return {"ok": True, "message": f"Good morning! {weather}. {status} {notes}"}
        if "study" in r or "focus" in r or "work" in r:
            self._tool_control_volume("mute")
            self._tool_close_app("discord")
            self._tool_open_app("vs code")
            self._tool_set_timer(45 * 60, "Study session")
            return {"ok": True, "message": "Study mode on: audio muted, VS Code opened, 45-minute timer started."}
        if "sleep" in r or "night" in r:
            self._tool_set_brightness(10)
            self._tool_media_control("pause")
            self._tool_lock_screen()
            return {"ok": True, "message": "Sleep mode: brightness lowered, media paused, locking PC."}
        if "chill" in r or "relax" in r:
            self._tool_set_volume(50) if hasattr(self, "_tool_set_volume") else self._tool_control_volume("set", 50)
            self._tool_play_youtube("lo-fi chill beats")
            return {"ok": True, "message": "Chill mode: volume at 50% and playing lo-fi beats on YouTube."}
        return {"ok": False, "error": f"Unknown routine '{routine_name}'. Try: good morning, study mode, sleep mode, or chill mode."}

    def _tool_get_weather(self, city: str = "") -> dict:
        loc = urllib.parse.quote(city.strip()) if city.strip() else ""
        url = f"https://wttr.in/{loc}?format=%l:+%C,+%t,+humidity+%h,+wind+%w"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "curl/8.0"})
            with urllib.request.urlopen(req, timeout=6) as resp:
                text = resp.read().decode("utf-8", errors="replace").strip()
            return {"ok": True, "message": f"Weather: {text}"}
        except Exception as exc:
            return {"ok": False, "error": f"Couldn't fetch weather right now: {exc}"}

    # ── Files & Folders ──────────────────────────────────────────────────

    def _resolve_base_folder(self, folder_name: str) -> Path:
        key = (folder_name or "desktop").strip().lower()
        factory = FOLDER_MAP.get(key)
        return factory() if factory else Path(folder_name).expanduser()

    def _tool_create_folder(self, name: str, location: str = "desktop", open_after: bool = True) -> dict:
        clean_name = re.sub(r'[<>:"/\\|?*]', "", name).strip()
        if not clean_name:
            return {"ok": False, "error": "Please provide a valid folder name."}
        base = self._resolve_base_folder(location)
        target = base / clean_name
        target.mkdir(parents=True, exist_ok=True)
        if open_after:
            os.startfile(str(target))  # type: ignore[attr-defined]
        return {"ok": True, "path": str(target), "message": f"Created folder '{clean_name}' in {base.name}." + (" Opened it." if open_after else "")}

    def _tool_create_file(self, filename: str, content: str = "", location: str = "desktop", open_after: bool = False) -> dict:
        clean_name = re.sub(r'[<>:"/\\|?*]', "", filename).strip()
        if not clean_name:
            return {"ok": False, "error": "Please provide a valid file name."}
        low_ext = clean_name.lower()
        if low_ext.endswith(".pptx"):
            return self._tool_create_presentation(title=Path(clean_name).stem, slides_text=content, location=location, open_after=True)
        if low_ext.endswith(".docx"):
            return self._tool_create_word_doc(title=Path(clean_name).stem, content=content, location=location, open_after=True)
        base = self._resolve_base_folder(location)
        base.mkdir(parents=True, exist_ok=True)
        target = base / clean_name
        target.write_text(content, encoding="utf-8")
        if open_after:
            os.startfile(str(target))  # type: ignore[attr-defined]
        return {"ok": True, "path": str(target), "message": f"Created file '{clean_name}' in {base.name}."}

    def _tool_create_presentation(self, title: str, slides_text: str = "", location: str = "desktop", open_after: bool = True) -> dict:
        """Create a real multi-slide PowerPoint (.pptx) presentation locally using python-pptx (zero API quota)."""
        from pptx import Presentation

        clean_title = re.sub(r'[<>:"/\\|?*]', "", title).strip() or "Presentation"
        if clean_title.lower().endswith(".pptx"):
            clean_title = clean_title[:-5].strip() or "Presentation"
        base = self._resolve_base_folder(location)
        base.mkdir(parents=True, exist_ok=True)
        target = base / f"{clean_title}.pptx"

        prs = Presentation()
        slide0 = prs.slides.add_slide(prs.slide_layouts[0])
        slide0.shapes.title.text = clean_title
        if len(slide0.placeholders) > 1:
            slide0.placeholders[1].text = f"Created by {self.settings.assistant_name}"

        raw = (slides_text or "").strip()
        if raw:
            # Parse blocks separated by ||, ---, or double newlines; each block becomes a content slide
            blocks = [b.strip() for b in re.split(r"\|\||\n\s*---+\s*\n|\n\s*\n", raw) if b.strip()]
            for idx, blk in enumerate(blocks[:15], 1):
                lines = [re.sub(r"^[-*•\d.)\s]+", "", ln).strip() for ln in blk.splitlines() if ln.strip()]
                if not lines:
                    continue
                if "|" in lines[0] and len(lines) == 1:
                    head, rest = [x.strip() for x in lines[0].split("|", 1)]
                    bullets = [x.strip() for x in re.split(r"[;\n]", rest) if x.strip()]
                else:
                    head = lines[0][:80]
                    bullets = lines[1:] or [lines[0]]
                s = prs.slides.add_slide(prs.slide_layouts[1])
                s.shapes.title.text = head or f"Slide {idx}"
                tf = s.placeholders[1].text_frame
                tf.clear()
                for bi, bullet in enumerate(bullets[:8]):
                    p = tf.paragraphs[0] if bi == 0 else tf.add_paragraph()
                    p.text = bullet

        prs.save(str(target))
        if open_after:
            os.startfile(str(target))  # type: ignore[attr-defined]
        return {"ok": True, "path": str(target), "message": f"Created PowerPoint '{target.name}' in {base.name} with {len(prs.slides)} slides."}

    def _tool_create_word_doc(self, title: str, content: str = "", location: str = "desktop", open_after: bool = True) -> dict:
        """Create a real formatted Word (.docx) document locally using python-docx (zero API quota)."""
        from docx import Document

        clean_title = re.sub(r'[<>:"/\\|?*]', "", title).strip() or "Document"
        if clean_title.lower().endswith(".docx"):
            clean_title = clean_title[:-5].strip() or "Document"
        base = self._resolve_base_folder(location)
        base.mkdir(parents=True, exist_ok=True)
        target = base / f"{clean_title}.docx"

        doc = Document()
        doc.add_heading(clean_title, level=1)
        for line in (content or "").splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            if stripped.startswith(("- ", "* ", "• ")):
                doc.add_paragraph(stripped[2:].strip(), style="List Bullet")
            elif stripped.startswith("## "):
                doc.add_heading(stripped[3:].strip(), level=2)
            else:
                doc.add_paragraph(stripped)
        doc.save(str(target))
        if open_after:
            os.startfile(str(target))  # type: ignore[attr-defined]
        return {"ok": True, "path": str(target), "message": f"Created Word document '{target.name}' in {base.name}."}

    def _tool_answer_web_question(self, query: str) -> dict:
        """Answer live factual/web questions via Tavily (if configured) or zero-limit Wikipedia + DuckDuckGo + News RSS."""
        q = (query or "").strip()
        if not q:
            return {"ok": False, "error": "Provide a question or topic to look up."}

        if self.settings.tavily_api_key:
            try:
                body = json.dumps({
                    "api_key": self.settings.tavily_api_key,
                    "query": q,
                    "search_depth": "basic",
                    "include_answer": True,
                    "max_results": 3,
                }).encode("utf-8")
                req = urllib.request.Request(
                    "https://api.tavily.com/search",
                    data=body,
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=8) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                ans = (data.get("answer") or "").strip()
                if ans:
                    return {"ok": True, "message": ans}
                snippets = [r.get("content", "").strip() for r in (data.get("results") or []) if r.get("content")]
                if snippets:
                    return {"ok": True, "message": " ".join(snippets[:2])[:500]}
            except Exception as exc:
                log.warning("Tavily lookup failed, falling back to free web sources: %s", exc)

        # Zero-limit fallback: DuckDuckGo Instant Answer + Wikipedia summary
        try:
            ddg_url = f"https://api.duckduckgo.com/?q={urllib.parse.quote_plus(q)}&format=json&no_html=1&skip_disambig=1"
            req = urllib.request.Request(ddg_url, headers={"User-Agent": "NovaAssistant/1.0"})
            with urllib.request.urlopen(req, timeout=6) as resp:
                ddg = json.loads(resp.read().decode("utf-8"))
            ans = (ddg.get("AbstractText") or ddg.get("Answer") or "").strip()
            if ans:
                return {"ok": True, "message": ans[:450]}
        except Exception:
            pass

        try:
            topic = re.sub(r"^(?:who\s+is|what\s+is|tell\s+me\s+about|when\s+was)\s+", "", q, flags=re.IGNORECASE).strip(" ?.")
            wiki_url = f"https://en.wikipedia.org/api/rest_v1/page/summary/{urllib.parse.quote(topic.replace(' ', '_'))}"
            req = urllib.request.Request(wiki_url, headers={"User-Agent": "NovaAssistant/1.0"})
            with urllib.request.urlopen(req, timeout=6) as resp:
                w = json.loads(resp.read().decode("utf-8"))
            extract = (w.get("extract") or "").strip()
            if extract:
                return {"ok": True, "message": extract[:450]}
        except Exception:
            pass

        return self._tool_get_news(topic=q)

    def _tool_rename_item(self, old_name: str, new_name: str, location: str = "desktop") -> dict:
        base = self._resolve_base_folder(location)
        src = base / old_name.strip()
        clean_new = re.sub(r'[<>:"/\\|?*]', "", new_name).strip()
        if not src.exists():
            return {"ok": False, "error": f"'{old_name}' not found in {base.name}."}
        if not clean_new:
            return {"ok": False, "error": "Please provide a valid new name."}
        dst = base / clean_new
        src.rename(dst)
        return {"ok": True, "path": str(dst), "message": f"Renamed '{old_name}' to '{clean_new}' in {base.name}."}

    def _tool_move_item(self, name: str, from_location: str = "desktop", to_location: str = "documents") -> dict:
        import shutil

        src_base = self._resolve_base_folder(from_location)
        dst_base = self._resolve_base_folder(to_location)
        src = src_base / name.strip()
        if not src.exists():
            return {"ok": False, "error": f"'{name}' not found in {src_base.name}."}
        dst_base.mkdir(parents=True, exist_ok=True)
        dst = dst_base / src.name
        shutil.move(str(src), str(dst))
        return {"ok": True, "message": f"Moved '{src.name}' to {dst_base.name}."}

    def _tool_delete_to_trash(self, name: str, location: str = "desktop") -> dict:
        base = self._resolve_base_folder(location)
        target = base / name.strip()
        if not target.exists():
            return {"ok": False, "error": f"'{name}' not found in {base.name}."}
        escaped = str(target).replace("'", "''")
        kind = "DeleteDirectory" if target.is_dir() else "DeleteFile"
        ps = (
            f"Add-Type -AssemblyName Microsoft.VisualBasic; "
            f"[Microsoft.VisualBasic.FileIO.FileSystem]::{kind}('{escaped}', 'OnlyErrorDialogs', 'SendToRecycleBin')"
        )
        res = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True)
        if res.returncode == 0:
            return {"ok": True, "message": f"Moved '{target.name}' to Recycle Bin."}
        return {"ok": False, "error": f"Could not move '{target.name}' to Recycle Bin: {res.stderr.strip()}"}

    def _tool_open_in_vscode(self, folder_name: str, location: str = "desktop") -> dict:
        base = self._resolve_base_folder(location)
        target = Path(folder_name) if os.path.isabs(folder_name) else (base / folder_name.strip())
        if not target.exists():
            target = self._resolve_base_folder(folder_name)
        if not target.exists():
            return {"ok": False, "error": f"Folder '{folder_name}' not found."}
        subprocess.Popen(["cmd", "/c", "code", str(target)], shell=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return {"ok": True, "message": f"Opening '{target.name}' in VS Code."}

    def _tool_zip_folder(self, folder_name: str, location: str = "desktop") -> dict:
        import shutil

        base = self._resolve_base_folder(location)
        target = base / folder_name.strip()
        if not target.exists() or not target.is_dir():
            return {"ok": False, "error": f"Folder '{folder_name}' not found in {base.name}."}
        zip_path = shutil.make_archive(str(target), "zip", root_dir=str(target))
        return {"ok": True, "path": zip_path, "message": f"Created zip file '{Path(zip_path).name}' in {base.name}."}

    def _tool_organize_downloads(self) -> dict:
        import shutil

        dl = FOLDER_MAP["downloads"]()
        if not dl.exists():
            return {"ok": False, "error": "Downloads folder not found."}
        categories = {
            "Images": {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".bmp"},
            "PDFs & Docs": {".pdf", ".doc", ".docx", ".txt", ".md", ".xlsx", ".xls", ".pptx", ".csv"},
            "Videos": {".mp4", ".mkv", ".avi", ".mov", ".webm"},
            "Audio": {".mp3", ".wav", ".m4a", ".flac", ".ogg"},
            "Archives": {".zip", ".rar", ".7z", ".tar", ".gz"},
            "Installers": {".exe", ".msi"},
            "Code": {".py", ".js", ".ts", ".html", ".css", ".json", ".java", ".cpp"},
        }
        moved = 0
        for item in list(dl.iterdir()):
            if not item.is_file():
                continue
            ext = item.suffix.lower()
            for cat, exts in categories.items():
                if ext in exts:
                    dest_dir = dl / cat
                    dest_dir.mkdir(exist_ok=True)
                    dest = dest_dir / item.name
                    if not dest.exists():
                        shutil.move(str(item), str(dest))
                        moved += 1
                    break
        return {"ok": True, "message": f"Organized Downloads — moved {moved} file(s) into folders."}

    def _tool_summarize_file(self, filename: str, location: str = "downloads") -> dict:
        from google import genai

        if not self.settings.gemini_api_key:
            return {"ok": False, "error": "Gemini API key is required to summarize files."}
        base = self._resolve_base_folder(location)
        target = base / filename.strip()
        if not target.exists():
            return {"ok": False, "error": f"'{filename}' not found in {base.name}."}
        try:
            if target.suffix.lower() == ".pdf":
                from pypdf import PdfReader

                reader = PdfReader(str(target))
                pages = [p.extract_text() or "" for p in reader.pages[:15]]
                content = "\n".join(pages)[:12000]
            else:
                content = target.read_text(encoding="utf-8", errors="ignore")[:12000]
        except Exception as exc:
            return {"ok": False, "error": f"Could not read file: {exc}"}
        if not content.strip():
            return {"ok": False, "error": "File is empty or unreadable as text."}
        client = genai.Client(api_key=self.settings.gemini_api_key)
        resp = client.models.generate_content(
            model=self.settings.gemini_model,
            contents=f"Summarize this file concisely in 2-4 plain sentences (no markdown):\n\n{content}",
        )
        return {"ok": True, "message": (resp.text or "Could not summarize.").strip()}

    def _tool_transform_clipboard(self, instruction: str) -> dict:
        import pyperclip
        from google import genai

        if not self.settings.gemini_api_key:
            return {"ok": False, "error": "Gemini API key is required to transform clipboard text."}
        text = (pyperclip.paste() or "").strip()
        if not text:
            return {"ok": False, "error": "Your clipboard is empty."}
        client = genai.Client(api_key=self.settings.gemini_api_key)
        resp = client.models.generate_content(
            model=self.settings.gemini_model,
            contents=f"{instruction.strip()}. Return ONLY the transformed text:\n\n{text[:8000]}",
        )
        out = (resp.text or "").strip()
        if out:
            pyperclip.copy(out)
        return {"ok": True, "message": f"Updated clipboard: {out[:220]}"}

    def _tool_cancel_shutdown(self) -> dict:
        subprocess.run(["shutdown", "/a"], capture_output=True)
        return {"ok": True, "message": "Cancelled any scheduled shutdown or restart."}

    def _tool_top_ram_apps(self) -> dict:
        import psutil

        usage: Dict[str, float] = {}
        for p in psutil.process_iter(["name", "memory_info"]):
            try:
                name = p.info["name"] or "unknown"
                mb = (p.info["memory_info"].rss if p.info["memory_info"] else 0) / (1024 * 1024)
                usage[name] = usage.get(name, 0.0) + mb
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        top = sorted(usage.items(), key=lambda x: x[1], reverse=True)[:5]
        summary = ", ".join(f"{n.replace('.exe', '')} ({mb:.0f} MB)" for n, mb in top)
        return {"ok": True, "message": f"Top RAM apps: {summary}."}

    def _tool_check_internet(self) -> dict:
        import socket

        t0 = time.time()
        try:
            sock = socket.create_connection(("8.8.8.8", 53), timeout=3)
            sock.close()
            ms = round((time.time() - t0) * 1000)
            return {"ok": True, "message": f"Internet is connected ({ms} ms latency to 8.8.8.8)."}
        except Exception:
            return {"ok": False, "message": "No internet connection detected."}

    def _tool_toggle_dark_mode(self, mode: str = "toggle") -> dict:
        import winreg

        key_path = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_READ | winreg.KEY_SET_VALUE) as key:
            cur, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            m = mode.strip().lower()
            if m == "dark":
                new_val = 0
            elif m == "light":
                new_val = 1
            else:
                new_val = 0 if cur == 1 else 1
            winreg.SetValueEx(key, "AppsUseLightTheme", 0, winreg.REG_DWORD, new_val)
            winreg.SetValueEx(key, "SystemUsesLightTheme", 0, winreg.REG_DWORD, new_val)
        return {"ok": True, "message": f"Switched Windows to {'light' if new_val == 1 else 'dark'} mode."}

    def _tool_ring_laptop(self) -> dict:
        try:
            import winsound

            for freq in (880, 1175, 880, 1175):
                winsound.Beep(freq, 180)
        except Exception:
            pass
        return {"ok": True, "message": "Ringing your laptop!"}

    def _tool_open_windows_setting(self, page: str) -> dict:
        pages = {
            "wifi": "ms-settings:network-wifi",
            "wi-fi": "ms-settings:network-wifi",
            "network": "ms-settings:network-status",
            "bluetooth": "ms-settings:bluetooth",
            "display": "ms-settings:display",
            "screen": "ms-settings:display",
            "sound": "ms-settings:sound",
            "audio": "ms-settings:sound",
            "battery": "ms-settings:batterysaver",
            "power": "ms-settings:powersleep",
            "apps": "ms-settings:appsfeatures",
            "privacy": "ms-settings:privacy",
            "mic": "ms-settings:privacy-microphone",
            "microphone": "ms-settings:privacy-microphone",
            "camera": "ms-settings:privacy-webcam",
            "update": "ms-settings:windowsupdate",
            "storage": "ms-settings:storagesense",
            "notifications": "ms-settings:notifications",
            "about": "ms-settings:about",
            "theme": "ms-settings:personalization",
            "wallpaper": "ms-settings:personalization-background",
            "startup": "ms-settings:startupapps",
        }
        p = page.strip().lower()
        uri = pages.get(p)
        if not uri:
            for k, v in pages.items():
                if k in p or p in k:
                    uri = v
                    break
        os.startfile(uri or "ms-settings:")  # type: ignore[attr-defined]
        return {"ok": True, "message": f"Opening Windows {page} settings."}

    def _tool_get_pc_info(self) -> dict:
        import platform
        import psutil
        import socket

        disk = psutil.disk_usage("C:\\")
        free_gb = disk.free / (1024 ** 3)
        total_gb = disk.total / (1024 ** 3)
        boot = dt.datetime.fromtimestamp(psutil.boot_time())
        uptime_hrs = (dt.datetime.now() - boot).total_seconds() / 3600.0
        hostname = socket.gethostname()
        return {
            "ok": True,
            "message": (
                f"PC {hostname} running Windows {platform.release()}. "
                f"Disk C has {free_gb:.0f} GB free out of {total_gb:.0f} GB. "
                f"Uptime is {uptime_hrs:.1f} hours."
            ),
        }

    def _tool_empty_recycle_bin(self) -> dict:
        try:
            # SHERB_NOCONFIRMATION | SHERB_NOPROGRESSUI | SHERB_NOSOUND
            ctypes.windll.shell32.SHEmptyRecycleBinW(None, None, 0x0007)
            return {"ok": True, "message": "Emptied the Recycle Bin."}
        except Exception as exc:
            return {"ok": False, "error": f"Could not empty Recycle Bin: {exc}"}

    def _tool_open_folder(self, folder_name: str) -> dict:
        key = folder_name.strip().lower()
        factory = FOLDER_MAP.get(key)
        path = factory() if factory else Path(folder_name).expanduser()
        if path.exists():
            os.startfile(str(path))  # type: ignore[attr-defined]
            return {"ok": True, "message": f"Opening {path.name or str(path)} folder."}
        return {"ok": False, "error": f"Folder '{folder_name}' not found."}

    def _tool_search_files(self, query: str, folder: str = "home") -> dict:
        base = FOLDER_MAP.get(folder.strip().lower(), FOLDER_MAP["home"])()
        q = query.strip().lower()
        matches: List[str] = []
        skip_dirs = {".venv", "node_modules", ".git", "AppData", "__pycache__"}
        for root, dirs, files in os.walk(base):
            dirs[:] = [d for d in dirs if d not in skip_dirs]
            for fn in files:
                if q in fn.lower():
                    matches.append(str(Path(root) / fn))
                    if len(matches) >= 5:
                        break
            if len(matches) >= 5:
                break
        if not matches:
            return {"ok": True, "files": [], "message": f"No files matching '{query}' found in {base.name}."}
        names = ", ".join(Path(p).name for p in matches)
        return {"ok": True, "files": matches, "message": f"Found: {names}"}

    # ── Clipboard & Typing ───────────────────────────────────────────────

    def _tool_read_clipboard(self) -> dict:
        import pyperclip

        content = pyperclip.paste() or ""
        if not content:
            return {"ok": True, "text": "", "message": "Your clipboard is empty."}
        preview = content[:300] + ("..." if len(content) > 300 else "")
        return {"ok": True, "text": preview, "message": f"Clipboard says: {preview}"}

    def _tool_write_clipboard(self, text: str) -> dict:
        import pyperclip

        pyperclip.copy(text)
        return {"ok": True, "message": "Copied to clipboard."}

    def _tool_type_text(self, text: str, press_enter: bool = False) -> dict:
        import pyautogui
        import pyperclip

        pyperclip.copy(text)
        pyautogui.hotkey("ctrl", "v")
        if press_enter:
            pyautogui.press("enter")
        return {"ok": True, "message": "Typed your text."}

    def _tool_press_hotkey(self, keys: str) -> dict:
        import pyautogui

        parts = [k.strip().lower() for k in keys.replace("-", "+").split("+") if k.strip()]
        if not parts:
            return {"ok": False, "error": "No keys provided."}
        pyautogui.hotkey(*parts)
        return {"ok": True, "message": f"Pressed {keys}."}

    # ── Notes / Reminders ────────────────────────────────────────────────

    def _tool_add_note(self, text: str) -> dict:
        notes = _load_notes()
        notes.append({"text": text.strip(), "created": dt.datetime.now().strftime("%b %d %I:%M %p")})
        _save_notes(notes)
        return {"ok": True, "message": f"Saved note: {text.strip()}"}

    def _tool_list_notes(self) -> dict:
        notes = _load_notes()
        if not notes:
            return {"ok": True, "notes": [], "message": "You have no saved notes yet."}
        summary = "; ".join(f"{i + 1}. {n['text']}" for i, n in enumerate(notes[-10:]))
        return {"ok": True, "notes": notes, "message": f"Your notes: {summary}"}

    def _tool_clear_notes(self) -> dict:
        _save_notes([])
        return {"ok": True, "message": "Cleared all notes."}

    # ── Volume, Brightness, Media ────────────────────────────────────────

    def _tool_control_volume(self, action: str, level: Optional[int] = None) -> dict:
        act = action.strip().lower()
        if act == "set" and level is not None:
            if _set_volume_pycaw(int(level)):
                return {"ok": True, "message": f"Volume set to {max(0, min(100, int(level)))}%."}
            return {"ok": False, "error": "Could not set exact volume on this device."}
        if act in {"mute", "unmute", "toggle"}:
            mute_val = True if act == "mute" else (False if act == "unmute" else None)
            if not _set_mute_pycaw(mute_val):
                _press_key("volumemute")
            return {"ok": True, "message": f"Audio {act}d." if act != "toggle" else "Toggled mute."}
        if act == "up":
            cur = _get_volume_pycaw()
            if cur is not None and _set_volume_pycaw(cur + 10):
                return {"ok": True, "message": f"Volume increased to {min(100, cur + 10)}%."}
            _press_key("volumeup", presses=5)
            return {"ok": True, "message": "Volume increased."}
        if act == "down":
            cur = _get_volume_pycaw()
            if cur is not None and _set_volume_pycaw(cur - 10):
                return {"ok": True, "message": f"Volume decreased to {max(0, cur - 10)}%."}
            _press_key("volumedown", presses=5)
            return {"ok": True, "message": "Volume decreased."}
        if act == "get":
            cur = _get_volume_pycaw()
            return {"ok": cur is not None, "volume": cur, "message": f"Volume is at {cur}%." if cur is not None else "Could not read volume."}
        return {"ok": False, "error": f"Unknown volume action: {action}"}

    def _tool_set_brightness(self, level: int) -> dict:
        clamped = max(0, min(100, int(level)))
        ps = (
            f"(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightnessMethods)"
            f".WmiSetBrightness(1, {clamped})"
        )
        res = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True)
        if res.returncode == 0:
            return {"ok": True, "message": f"Brightness set to {clamped}%."}
        return {"ok": False, "error": "Could not change brightness on this display."}

    def _tool_media_control(self, action: str) -> dict:
        mapping = {
            "play": "playpause",
            "pause": "playpause",
            "toggle": "playpause",
            "playpause": "playpause",
            "next": "nexttrack",
            "skip": "nexttrack",
            "previous": "prevtrack",
            "prev": "prevtrack",
            "stop": "stop",
        }
        key = mapping.get(action.strip().lower())
        if not key:
            return {"ok": False, "error": f"Unknown media action: {action}"}
        _press_key(key)
        return {"ok": True, "message": f"Media command '{action}' sent."}

    # ── Timers, System, Screenshot, Power ────────────────────────────────

    def _tool_set_timer(self, seconds: int, label: str = "Timer") -> dict:
        secs = max(1, int(seconds))

        def _done() -> None:
            msg = f"Timer finished: {label}!"
            log.info(msg)
            if self.on_timer_done:
                self.on_timer_done(msg)

        timer = threading.Timer(secs, _done)
        timer.daemon = True
        timer.start()
        self._timers.append(timer)

        if secs >= 60:
            mins, rem = divmod(secs, 60)
            human = f"{mins} minute{'s' if mins != 1 else ''}" + (f" and {rem} seconds" if rem else "")
        else:
            human = f"{secs} second{'s' if secs != 1 else ''}"
        return {"ok": True, "message": f"Timer '{label}' set for {human}."}

    def _tool_get_datetime(self) -> dict:
        now = dt.datetime.now()
        return {
            "ok": True,
            "date": now.strftime("%A, %B %d, %Y"),
            "time": now.strftime("%I:%M %p"),
            "message": f"It's {now.strftime('%I:%M %p')} on {now.strftime('%A, %B %d, %Y')}.",
        }

    def _tool_get_system_status(self) -> dict:
        import psutil

        cpu = psutil.cpu_percent(interval=0.2)
        mem = psutil.virtual_memory().percent
        disk = psutil.disk_usage("C:\\").percent
        bat = psutil.sensors_battery()
        parts = [f"CPU {cpu:.0f}%", f"RAM {mem:.0f}%", f"Disk {disk:.0f}%"]
        if bat:
            state = "charging" if bat.power_plugged else "on battery"
            parts.append(f"Battery {bat.percent:.0f}% ({state})")
        return {"ok": True, "message": "System status: " + ", ".join(parts) + "."}

    def _tool_take_screenshot(self) -> dict:
        import pyautogui

        out_dir = Path.home() / "Pictures" / "Nova Screenshots"
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / f"screenshot_{dt.datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
        img = pyautogui.screenshot()
        img.save(str(path))
        return {"ok": True, "path": str(path), "message": f"Screenshot saved as {path.name}."}

    def _tool_lock_screen(self) -> dict:
        ctypes.windll.user32.LockWorkStation()
        return {"ok": True, "message": "Locking your PC."}

    def _tool_power_action(self, action: str) -> dict:
        act = action.strip().lower()
        if act == "lock":
            ctypes.windll.user32.LockWorkStation()
            return {"ok": True, "message": "Locking your PC."}
        if act == "sleep":
            subprocess.Popen(["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"])
            return {"ok": True, "message": "Putting your PC to sleep."}
        if act == "restart":
            subprocess.Popen(["shutdown", "/r", "/t", "5"])
            return {"ok": True, "message": "Restarting your PC in 5 seconds."}
        if act == "shutdown":
            subprocess.Popen(["shutdown", "/s", "/t", "5"])
            return {"ok": True, "message": "Shutting down your PC in 5 seconds."}
        return {"ok": False, "error": f"Unknown power action: {action}"}

    # ── Gmail (Signed-in Browser), Laptop Speedup, Quick Toggles, Speed Test ─

    def _tool_gmail_action(
        self,
        action: str = "open",
        query: str = "",
        to: str = "",
        subject: str = "",
        body: str = "",
    ) -> dict:
        """Open, search, read unread subjects, compose, or reply in the user's signed-in Gmail browser."""
        import pyautogui
        import pyperclip

        act = re.sub(r"[\s\-]+", "_", (action or "open").strip().lower())
        q = (query or "").strip()

        if act in ("open", "inbox", "open_gmail"):
            webbrowser.open("https://mail.google.com/mail/u/0/#inbox")
            return {"ok": True, "message": "Opened your Gmail inbox in the browser."}

        if act in ("unread", "important", "check_unread", "read_unread"):
            url = "https://mail.google.com/mail/u/0/#search/is%3Aunread" if act != "important" else "https://mail.google.com/mail/u/0/#imp"
            webbrowser.open(url)
            time.sleep(2.1)
            win_info = self._find_active_web_or_app_hwnd("gmail") or self._find_active_web_or_app_hwnd()
            if win_info:
                try:
                    from pywinauto import Desktop

                    win = Desktop(backend="uia").window(handle=win_info[0]).wrapper_object()
                    items = []
                    for c in win.descendants(control_type="DataItem")[:25]:
                        t = re.sub(r"\s+", " ", (c.window_text() or "")).strip()
                        if len(t) > 12:
                            items.append(t[:120])
                    if items:
                        return {"ok": True, "items": items[:6], "message": "Unread Gmail items: " + " | ".join(items[:4])}
                except Exception:
                    pass
            return {"ok": True, "message": "Opened your unread Gmail messages in the browser."}

        if act in ("search", "find"):
            if not q:
                return {"ok": False, "error": "Please say what to search for in Gmail."}
            webbrowser.open(f"https://mail.google.com/mail/u/0/#search/{urllib.parse.quote_plus(q)}")
            return {"ok": True, "message": f"Searching Gmail for '{q}'."}

        if act in ("compose", "draft", "new", "send", "email"):
            params = {
                "view": "cm",
                "fs": "1",
                "to": (to or "").strip(),
                "su": (subject or "").strip(),
                "body": (body or q).strip(),
            }
            qs = urllib.parse.urlencode({k: v for k, v in params.items() if v})
            webbrowser.open(f"https://mail.google.com/mail/?{qs}")
            if act == "send" and (to or "").strip() and (body or q or "").strip():
                time.sleep(2.4)
                pyautogui.hotkey("ctrl", "enter")
                return {"ok": True, "message": f"Opened Gmail compose to {to} and triggered send."}
            return {"ok": True, "message": f"Opened Gmail compose draft{f' to {to}' if to else ''} — review and press Ctrl+Enter or Send."}

        if act in ("reply", "send_reply"):
            win_info = self._find_active_web_or_app_hwnd("gmail") or self._find_active_web_or_app_hwnd()
            if not win_info:
                webbrowser.open("https://mail.google.com/mail/u/0/#inbox")
                return {"ok": False, "error": "Open a Gmail email thread first, then ask me to reply."}
            self._focus_hwnd(win_info[0])
            time.sleep(0.18)
            pyautogui.press("r")
            time.sleep(0.40)
            reply_text = (body or q).strip()
            if reply_text:
                old_clip = ""
                try:
                    old_clip = pyperclip.paste() or ""
                except Exception:
                    pass
                try:
                    pyperclip.copy(reply_text)
                    time.sleep(0.05)
                    pyautogui.hotkey("ctrl", "v")
                    time.sleep(0.18)
                    if act == "send_reply":
                        pyautogui.hotkey("ctrl", "enter")
                        return {"ok": True, "message": "Typed and sent your Gmail reply."}
                finally:
                    try:
                        pyperclip.copy(old_clip)
                    except Exception:
                        pass
            return {"ok": True, "message": "Opened Gmail reply box with your message ready."}

        return {"ok": False, "error": f"Unknown Gmail action: {action}"}

    def _tool_speed_test(self) -> dict:
        """Measure ping latency and real download throughput in Mbps."""
        import socket

        ping_ms = None
        try:
            t0 = time.time()
            sock = socket.create_connection(("8.8.8.8", 53), timeout=3)
            sock.close()
            ping_ms = round((time.time() - t0) * 1000)
        except Exception:
            return {"ok": False, "error": "No active internet connection detected."}

        mbps = None
        try:
            req = urllib.request.Request(
                "https://speed.cloudflare.com/__down?bytes=4000000",
                headers={"User-Agent": "NovaAssistant/1.0"},
            )
            t1 = time.time()
            total_bytes = 0
            with urllib.request.urlopen(req, timeout=8) as resp:
                while total_bytes < 4_000_000:
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    total_bytes += len(chunk)
            elapsed = max(0.05, time.time() - t1)
            mbps = round((total_bytes * 8) / (elapsed * 1_000_000), 1)
        except Exception as exc:
            log.debug("Speed probe error: %s", exc)

        if mbps is not None:
            return {
                "ok": True,
                "ping_ms": ping_ms,
                "download_mbps": mbps,
                "message": f"Internet speed: {mbps} Mbps download, {ping_ms} ms ping.",
            }
        return {"ok": True, "ping_ms": ping_ms, "message": f"Internet connected ({ping_ms} ms ping)."}

    def _tool_optimize_laptop(self, clean_temp: bool = True, kill_hogs: bool = False) -> dict:
        """Clean safe temporary files and report/optionally close heavy background RAM hogs."""
        import psutil
        import shutil
        import tempfile

        ram_before = psutil.virtual_memory().percent
        deleted_files = 0
        freed_mb = 0.0

        if clean_temp:
            temp_dir = Path(tempfile.gettempdir())
            cutoff = time.time() - 300  # keep files modified in the last 5 minutes
            for item in list(temp_dir.iterdir()):
                try:
                    st = item.stat()
                    if st.st_mtime > cutoff:
                        continue
                    size = st.st_size if item.is_file() else 0
                    if item.is_file():
                        item.unlink()
                        deleted_files += 1
                        freed_mb += size / (1024 * 1024)
                    elif item.is_dir():
                        shutil.rmtree(item, ignore_errors=False)
                        deleted_files += 1
                except Exception:
                    continue

        protected = {
            "system", "idle", "registry", "smss.exe", "csrss.exe", "wininit.exe", "services.exe",
            "lsass.exe", "svchost.exe", "dwm.exe", "explorer.exe", "taskmgr.exe", "audiodg.exe",
            "python.exe", "pythonw.exe", "cloudflared.exe", "msedge.exe", "chrome.exe",
            "code.exe", "whatsapp.exe", "whatsapp.root.exe", "windowsterminal.exe",
        }
        closed: List[str] = []
        usage: Dict[str, float] = {}
        my_pid = os.getpid()

        for p in psutil.process_iter(["pid", "name", "memory_info"]):
            try:
                name = (p.info["name"] or "").strip()
                low = name.lower()
                rss_mb = (p.info["memory_info"].rss if p.info["memory_info"] else 0) / (1024 * 1024)
                usage[name] = usage.get(name, 0.0) + rss_mb
                if kill_hogs and p.info["pid"] != my_pid and low not in protected and rss_mb >= 350:
                    if not any(sys_kw in low for sys_kw in ("antimalware", "defender", "nvidia", "intel", "realtek", "asus", "webview")):
                        p.terminate()
                        closed.append(f"{name.replace('.exe', '')} ({rss_mb:.0f} MB)")
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue

        ram_after = psutil.virtual_memory().percent
        top = sorted(usage.items(), key=lambda x: x[1], reverse=True)[:4]
        top_str = ", ".join(f"{n.replace('.exe', '')} {mb:.0f} MB" for n, mb in top)
        parts = [f"Cleaned {deleted_files} temp item(s) ({freed_mb:.1f} MB)"]
        if closed:
            parts.append(f"closed {', '.join(closed[:4])}")
        parts.append(f"RAM {ram_before:.0f}% -> {ram_after:.0f}%")
        parts.append(f"Top apps: {top_str}")
        return {"ok": True, "message": "; ".join(parts) + "."}

    def _toggle_quick_setting_uia(self, targets: List[str], shortcut: str = "win+a") -> Optional[bool]:
        """Open Windows Quick Settings / Notifications panel and click a matching quick-action button."""
        import pyautogui

        try:
            from pywinauto import Desktop

            pyautogui.FAILSAFE = False
            keys = shortcut.split("+")
            pyautogui.hotkey(*keys)
            time.sleep(0.55)
            low_targets = [t.lower() for t in targets]
            desk = Desktop(backend="uia")
            for w in desk.windows():
                title_l = (w.window_text() or "").lower()
                if "quick settings" in title_l or "control center" in title_l or "notification" in title_l:
                    for b in w.descendants(control_type="Button") + w.descendants(control_type="ToggleButton"):
                        name = (b.window_text() or "").strip().lower()
                        if any(t in name for t in low_targets):
                            try:
                                b.invoke()
                            except Exception:
                                b.click_input()
                            time.sleep(0.18)
                            pyautogui.press("esc")
                            return True
            pyautogui.press("esc")
        except Exception as exc:
            log.debug("Quick setting UIA toggle failed: %s", exc)
        return None

    def _tool_quick_toggle(self, setting: str, state: str = "toggle") -> dict:
        """Toggle Windows Night Light, Do Not Disturb, Bluetooth, Mobile Hotspot, Wi-Fi, or Dark Mode."""
        key = re.sub(r"[\s\-]+", "_", (setting or "").strip().lower())
        aliases = {
            "do_not_disturb": "dnd", "focus_assist": "dnd", "quiet_hours": "dnd",
            "nightlight": "night_light", "blue_light": "night_light",
            "mobile_hotspot": "hotspot", "wi_fi": "wifi",
            "theme": "dark_mode", "dark": "dark_mode", "light_mode": "dark_mode",
        }
        key = aliases.get(key, key)

        if key == "dark_mode":
            return self._tool_toggle_dark_mode(mode="light" if "light" in setting.lower() else state)

        table = {
            "bluetooth": (["bluetooth"], "win+a", "ms-settings:bluetooth", "Bluetooth"),
            "night_light": (["night light"], "win+a", "ms-settings:nightlight", "Night Light"),
            "hotspot": (["mobile hotspot", "hotspot"], "win+a", "ms-settings:network-mobilehotspot", "Mobile Hotspot"),
            "wifi": (["wi-fi", "wifi"], "win+a", "ms-settings:network-wifi", "Wi-Fi"),
            "dnd": (["do not disturb", "focus"], "win+n", "ms-settings:notifications", "Do Not Disturb"),
        }
        if key not in table:
            return {"ok": False, "error": f"Unsupported quick toggle '{setting}'. Try Bluetooth, Night Light, Do Not Disturb, Hotspot, Wi-Fi, or Dark Mode."}

        targets, hotkey, uri, label = table[key]
        if self._toggle_quick_setting_uia(targets, shortcut=hotkey):
            return {"ok": True, "message": f"Toggled Windows {label}."}
        os.startfile(uri)  # type: ignore[attr-defined]
        return {"ok": True, "message": f"Opened Windows {label} settings."}

    @staticmethod
    def capture_security_snapshot() -> Optional[str]:
        """Optional silent camera snapshot saved to logs/security/ on repeated wrong remote PIN attempts."""
        out_dir = Path(__file__).resolve().parent.parent / "logs" / "security"
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / f"alert_{dt.datetime.now().strftime('%Y%m%d_%H%M%S')}.jpg"
        try:
            import cv2  # type: ignore

            cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)
            if cap is not None and cap.isOpened():
                ok, frame = cap.read()
                cap.release()
                if ok and frame is not None:
                    cv2.imwrite(str(out_path), frame)
                    return str(out_path)
        except Exception:
            pass
        return None
