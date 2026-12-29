"""Configuration, .env management, and contacts store."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from dotenv import load_dotenv, set_key

BASE_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = BASE_DIR / ".env"
ENV_EXAMPLE_PATH = BASE_DIR / ".env.example"
CONTACTS_PATH = BASE_DIR / "contacts.json"


def _as_bool(value: Optional[str], default: bool = False) -> bool:
    if value is None or value == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _as_float(value: Optional[str], default: float) -> float:
    try:
        return float(value) if value not in (None, "") else default
    except ValueError:
        return default


def _as_int(value: Optional[str], default: int) -> int:
    try:
        return int(value) if value not in (None, "") else default
    except ValueError:
        return default


def ensure_env_file() -> None:
    if not ENV_PATH.exists() and ENV_EXAMPLE_PATH.exists():
        ENV_PATH.write_text(ENV_EXAMPLE_PATH.read_text(encoding="utf-8"), encoding="utf-8")


@dataclass
class Settings:
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"
    tavily_api_key: str = ""
    assistant_name: str = "Nova"
    wake_words: List[str] = field(default_factory=lambda: ["hello nova", "hi nova", "hey nova", "ok nova"])
    hotkey: str = "ctrl+space"
    tts_voice: str = "en-US-AriaNeural"
    tts_rate: str = "+5%"
    wake_word_enabled: bool = True
    tts_enabled: bool = True
    voice_lock_enabled: bool = False
    auto_confirm_risky_actions: bool = False
    remote_enabled: bool = True
    remote_pin: str = ""
    mic_energy_threshold: float = 0.015
    silence_duration: float = 1.1
    max_listen_seconds: int = 30
    stt_language: str = "en-US"
    default_country_code: str = "91"
    whatsapp_auto_send: bool = True
    whatsapp_load_wait: float = 2.5
    phone_link_auto_dial: bool = True
    demo_mode: bool = False
    security_watch_enabled: bool = True
    battery_alert_threshold: int = 20
    accent_color: str = "emerald"

    @classmethod
    def load(cls) -> "Settings":
        ensure_env_file()
        load_dotenv(ENV_PATH, override=True)
        raw_wake = os.getenv("WAKE_WORDS", "hello nova,hi nova,hey nova,ok nova")
        wake_words = [w.strip().lower() for w in raw_wake.split(",") if w.strip()]
        return cls(
            gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
            gemini_model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite",
            groq_api_key=os.getenv("GROQ_API_KEY", "").strip(),
            groq_model=os.getenv("GROQ_MODEL", "openai/gpt-oss-120b").strip() or "openai/gpt-oss-120b",
            tavily_api_key=os.getenv("TAVILY_API_KEY", "").strip(),
            assistant_name=os.getenv("ASSISTANT_NAME", "Nova").strip() or "Nova",
            wake_words=wake_words or ["hey nova", "nova"],
            hotkey=os.getenv("HOTKEY", "ctrl+space").strip().lower() or "ctrl+space",
            tts_voice=os.getenv("TTS_VOICE", "en-US-AriaNeural").strip() or "en-US-AriaNeural",
            tts_rate=os.getenv("TTS_RATE", "+5%").strip() or "+5%",
            wake_word_enabled=_as_bool(os.getenv("WAKE_WORD_ENABLED"), True),
            tts_enabled=_as_bool(os.getenv("TTS_ENABLED"), True),
            voice_lock_enabled=_as_bool(os.getenv("VOICE_LOCK_ENABLED"), False),
            auto_confirm_risky_actions=_as_bool(os.getenv("AUTO_CONFIRM_RISKY_ACTIONS"), False),
            remote_enabled=_as_bool(os.getenv("REMOTE_ENABLED"), True),
            remote_pin=os.getenv("REMOTE_PIN", "").strip(),
            mic_energy_threshold=_as_float(os.getenv("MIC_ENERGY_THRESHOLD"), 0.015),
            silence_duration=_as_float(os.getenv("SILENCE_DURATION"), 1.1),
            max_listen_seconds=_as_int(os.getenv("MAX_LISTEN_SECONDS"), 30),
            stt_language=os.getenv("STT_LANGUAGE", "en-US").strip() or "en-US",
            default_country_code=re.sub(r"\D", "", os.getenv("DEFAULT_COUNTRY_CODE", "91")) or "91",
            whatsapp_auto_send=_as_bool(os.getenv("WHATSAPP_AUTO_SEND"), True),
            whatsapp_load_wait=_as_float(os.getenv("WHATSAPP_LOAD_WAIT"), 2.5),
            phone_link_auto_dial=_as_bool(os.getenv("PHONE_LINK_AUTO_DIAL"), True),
            demo_mode=_as_bool(os.getenv("DEMO_MODE"), False),
            security_watch_enabled=_as_bool(os.getenv("SECURITY_WATCH_ENABLED"), True),
            battery_alert_threshold=_as_int(os.getenv("BATTERY_ALERT_THRESHOLD"), 20),
            accent_color=os.getenv("ACCENT_COLOR", "emerald").strip().lower() or "emerald",
        )

    def save_key(self, env_key: str, value: str) -> None:
        ensure_env_file()
        set_key(str(ENV_PATH), env_key, value, quote_mode="never")


def normalize_phone(raw: str, default_country_code: str = "91") -> str:
    """Normalize a phone number to E.164-like format (+<digits>)."""
    cleaned = raw.strip()
    has_plus = cleaned.startswith("+")
    digits = re.sub(r"\D", "", cleaned)
    if not digits:
        return ""
    if has_plus:
        return f"+{digits}"
    if len(digits) == 10 and default_country_code:
        return f"+{default_country_code}{digits}"
    if len(digits) > 10:
        return f"+{digits}"
    return f"+{digits}"


class ContactsStore:
    """Simple JSON contacts manager with fuzzy/alias lookup."""

    def __init__(self, path: Path = CONTACTS_PATH) -> None:
        self.path = path
        self.contacts: Dict[str, dict] = {}
        self.load()

    def load(self) -> None:
        if not self.path.exists():
            self.contacts = {}
            self.save()
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self.contacts = data.get("contacts", {}) if isinstance(data, dict) else {}
        except (OSError, json.JSONDecodeError):
            self.contacts = {}

    def save(self) -> None:
        payload = {
            "_comment": (
                "Add your contacts using international format (+countrycode and digits). "
                "You can also manage contacts inside the app or by voice."
            ),
            "contacts": self.contacts,
        }
        self.path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    def add_or_update(
        self,
        name: str,
        phone: str,
        aliases: Optional[List[str]] = None,
        default_country_code: str = "91",
    ) -> dict:
        display_name = name.strip()
        key = display_name.lower()
        norm_phone = normalize_phone(phone, default_country_code)
        if not key or not norm_phone:
            raise ValueError("Both a contact name and valid phone number are required.")
        entry = {
            "name": display_name,
            "phone": norm_phone,
            "aliases": [a.strip().lower() for a in (aliases or []) if a.strip()],
        }
        self.contacts[key] = entry
        self.save()
        return entry

    def delete(self, name_or_key: str) -> bool:
        key = name_or_key.strip().lower()
        if key in self.contacts:
            del self.contacts[key]
            self.save()
            return True
        for k, info in list(self.contacts.items()):
            if info.get("name", "").lower() == key:
                del self.contacts[k]
                self.save()
                return True
        return False

    def resolve(self, query: str, default_country_code: str = "91") -> Optional[dict]:
        """Resolve a contact by name, alias, partial match, or direct phone number."""
        q = query.strip()
        if not q:
            return None

        # If the user spoke or typed a phone number directly
        digits = re.sub(r"\D", "", q)
        if len(digits) >= 7 and not any(ch.isalpha() for ch in q):
            norm = normalize_phone(q, default_country_code)
            return {"name": norm, "phone": norm, "aliases": []}

        ql = q.lower()
        # Exact key match
        if ql in self.contacts:
            return self.contacts[ql]

        # Exact display name or alias match
        for info in self.contacts.values():
            if info.get("name", "").strip().lower() == ql:
                return info
            aliases = [str(a).strip().lower() for a in info.get("aliases", [])]
            if ql in aliases:
                return info

        # Partial substring match
        for key, info in self.contacts.items():
            name_l = info.get("name", "").strip().lower()
            if ql in key or ql in name_l or key in ql:
                return info
            for a in info.get("aliases", []):
                al = str(a).strip().lower()
                if ql in al or al in ql:
                    return info

        return None

    def list_all(self) -> List[dict]:
        return [
            self.contacts[k]
            for k in sorted(self.contacts.keys())
            if k != "example" or len(self.contacts) == 1
        ]
