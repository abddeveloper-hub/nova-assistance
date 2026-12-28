"""Mobile-mode command planner: returns native phone URLs (wa.me, tel:, sms:, maps, youtube) for execution on Android/iOS."""

from __future__ import annotations

import datetime as dt
import re
import urllib.parse
from typing import Optional

from .actions import _load_notes, _save_notes
from .config import ContactsStore, Settings
from .logger import get_logger

log = get_logger("nova.mobile")


def _phone_digits(raw: str) -> str:
    return re.sub(r"\D", "", raw or "")


class MobileBrain:
    """Plans commands to execute directly on the user's mobile phone."""

    def __init__(self, settings: Settings, contacts: ContactsStore) -> None:
        self.settings = settings
        self.contacts = contacts

    def _get_client(self):
        if not self.settings.gemini_api_key:
            return None
        try:
            from google import genai

            return genai.Client(api_key=self.settings.gemini_api_key)
        except Exception as exc:
            log.warning("Mobile Gemini init failed: %s", exc)
            return None

    def _build_tools(self):
        from google.genai import types

        decls = [
            types.FunctionDeclaration(
                name="phone_whatsapp",
                description="Open WhatsApp on the user's phone with a contact/number and optional pre-filled message.",
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={
                        "contact": types.Schema(type=types.Type.STRING),
                        "message": types.Schema(type=types.Type.STRING),
                    },
                    required=["contact"],
                ),
            ),
            types.FunctionDeclaration(
                name="phone_call",
                description="Open the phone's dialer to place a cellular call.",
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={"contact": types.Schema(type=types.Type.STRING)},
                    required=["contact"],
                ),
            ),
            types.FunctionDeclaration(
                name="phone_sms",
                description="Open the phone's SMS Messages app with a pre-filled text.",
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={
                        "contact": types.Schema(type=types.Type.STRING),
                        "message": types.Schema(type=types.Type.STRING),
                    },
                    required=["contact", "message"],
                ),
            ),
            types.FunctionDeclaration(
                name="phone_youtube",
                description="Search or play a song/video on YouTube on the phone.",
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={"query": types.Schema(type=types.Type.STRING)},
                    required=["query"],
                ),
            ),
            types.FunctionDeclaration(
                name="phone_maps",
                description="Open Google Maps on the phone for a place or directions.",
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={"place": types.Schema(type=types.Type.STRING)},
                    required=["place"],
                ),
            ),
            types.FunctionDeclaration(
                name="phone_search",
                description="Search Google in the phone's browser.",
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={"query": types.Schema(type=types.Type.STRING)},
                    required=["query"],
                ),
            ),
            types.FunctionDeclaration(
                name="phone_open_url",
                description="Open a website URL on the phone.",
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={"url": types.Schema(type=types.Type.STRING)},
                    required=["url"],
                ),
            ),
            types.FunctionDeclaration(
                name="phone_timer",
                description="Start a countdown timer on the phone screen.",
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={
                        "seconds": types.Schema(type=types.Type.INTEGER),
                        "label": types.Schema(type=types.Type.STRING),
                    },
                    required=["seconds"],
                ),
            ),
            types.FunctionDeclaration(
                name="add_note",
                description="Save a shared note (synced with Nova PC).",
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={"text": types.Schema(type=types.Type.STRING)},
                    required=["text"],
                ),
            ),
            types.FunctionDeclaration(
                name="list_notes",
                description="Read saved notes.",
                parameters=types.Schema(type=types.Type.OBJECT, properties={}),
            ),
        ]
        return types.Tool(function_declarations=decls)

    def _exec_mobile_tool(self, name: str, args: dict) -> tuple[dict, Optional[dict]]:
        """Return (tool_result_for_gemini, action_payload_for_phone)."""
        if name == "phone_whatsapp":
            contact = str(args.get("contact", ""))
            msg = str(args.get("message", ""))
            entry = self.contacts.resolve(contact, self.settings.default_country_code)
            if entry:
                digits = _phone_digits(entry["phone"])
                url = f"https://wa.me/{digits}"
                if msg:
                    url += f"?text={urllib.parse.quote(msg, safe='')}"
                label = f"Open WhatsApp ({entry['name']})"
                return (
                    {"ok": True, "message": f"Opening WhatsApp on your phone for {entry['name']}."},
                    {"type": "open_url", "url": url, "label": label},
                )
            # Unknown contact -> open WhatsApp share/message composer
            if msg:
                url = f"https://api.whatsapp.com/send?text={urllib.parse.quote(msg, safe='')}"
                return (
                    {"ok": True, "message": f"'{contact}' isn't in Contacts, so I opened WhatsApp with your message ready to pick them."},
                    {"type": "open_url", "url": url, "label": "Open WhatsApp"},
                )
            return (
                {"ok": False, "error": f"Add {contact}'s number in Contacts to open their chat directly."},
                {"type": "open_url", "url": "whatsapp://", "label": "Open WhatsApp"},
            )

        if name == "phone_call":
            contact = str(args.get("contact", ""))
            entry = self.contacts.resolve(contact, self.settings.default_country_code)
            if not entry:
                return {"ok": False, "error": f"I couldn't find '{contact}' in your Contacts."}, None
            url = f"tel:{entry['phone']}"
            return (
                {"ok": True, "message": f"Opening dialer to call {entry['name']}."},
                {"type": "open_url", "url": url, "label": f"Call {entry['name']}"},
            )

        if name == "phone_sms":
            contact = str(args.get("contact", ""))
            msg = str(args.get("message", ""))
            entry = self.contacts.resolve(contact, self.settings.default_country_code)
            target = entry["phone"] if entry else contact
            url = f"sms:{target}?body={urllib.parse.quote(msg, safe='')}"
            return (
                {"ok": True, "message": f"Opening SMS to {entry['name'] if entry else contact}."},
                {"type": "open_url", "url": url, "label": "Send SMS"},
            )

        if name == "phone_youtube":
            q = str(args.get("query", ""))
            url = f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(q)}"
            return (
                {"ok": True, "message": f"Opening YouTube for {q}."},
                {"type": "open_url", "url": url, "label": "Open YouTube"},
            )

        if name == "phone_maps":
            place = str(args.get("place", ""))
            url = f"https://www.google.com/maps/search/?api=1&query={urllib.parse.quote_plus(place)}"
            return (
                {"ok": True, "message": f"Opening Maps for {place}."},
                {"type": "open_url", "url": url, "label": "Open Maps"},
            )

        if name == "phone_search":
            q = str(args.get("query", ""))
            url = f"https://www.google.com/search?q={urllib.parse.quote_plus(q)}"
            return (
                {"ok": True, "message": f"Searching Google for {q}."},
                {"type": "open_url", "url": url, "label": "Open Search"},
            )

        if name == "phone_open_url":
            raw = str(args.get("url", "")).strip()
            if not raw.startswith(("http://", "https://")):
                raw = "https://" + raw
            return (
                {"ok": True, "message": f"Opening {raw}."},
                {"type": "open_url", "url": raw, "label": "Open Website"},
            )

        if name == "phone_timer":
            secs = max(1, int(args.get("seconds", 60)))
            lbl = str(args.get("label", "Timer"))
            return (
                {"ok": True, "message": f"Started {lbl} for {secs} seconds on your phone."},
                {"type": "timer", "seconds": secs, "label": lbl},
            )

        if name == "add_note":
            notes = _load_notes()
            txt = str(args.get("text", "")).strip()
            notes.append({"text": txt, "created": dt.datetime.now().strftime("%b %d %I:%M %p")})
            _save_notes(notes)
            return {"ok": True, "message": f"Saved note: {txt}"}, None

        if name == "list_notes":
            notes = _load_notes()
            if not notes:
                return {"ok": True, "message": "You have no saved notes yet."}, None
            summary = "; ".join(f"{i+1}. {n['text']}" for i, n in enumerate(notes[-10:]))
            return {"ok": True, "message": f"Your notes: {summary}"}, None

        return {"ok": False, "error": f"Unknown phone tool: {name}"}, None

    def respond(self, text: str) -> dict:
        clean = text.strip()
        if not clean:
            return {"reply": "Didn't catch that. Try again?", "action": None}

        client = self._get_client()
        if client is not None:
            try:
                from google.genai import types

                contacts = ", ".join(c["name"] for c in self.contacts.list_all()) or "none"
                sys_prompt = (
                    f"You are {self.settings.assistant_name} running in PHONE MODE directly on the user's mobile phone. "
                    f"Current time: {dt.datetime.now().strftime('%A, %B %d, %Y %I:%M %p')}. "
                    f"Saved contacts: {contacts}. "
                    "Keep replies short (1-2 sentences, no markdown or emojis). "
                    "Use phone_whatsapp, phone_call, phone_sms, phone_youtube, phone_maps, phone_search, phone_open_url, phone_timer, add_note, list_notes."
                )
                tool = self._build_tools()
                config = types.GenerateContentConfig(
                    system_instruction=sys_prompt,
                    tools=[tool],
                    automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
                    temperature=0.4,
                )
                contents = [types.Content(role="user", parts=[types.Part.from_text(text=clean)])]
                resp = client.models.generate_content(model=self.settings.gemini_model, contents=contents, config=config)

                action_out: Optional[dict] = None
                calls = resp.function_calls or []
                if calls:
                    call = calls[0]
                    result, action_out = self._exec_mobile_tool(call.name, dict(call.args or {}))
                    contents.append(resp.candidates[0].content)
                    contents.append(
                        types.Content(
                            role="user",
                            parts=[types.Part.from_function_response(name=call.name, response=result)],
                        )
                    )
                    resp2 = client.models.generate_content(model=self.settings.gemini_model, contents=contents, config=config)
                    reply = (resp2.text or result.get("message") or "Done.").strip()
                    return {"reply": reply, "action": action_out}
                return {"reply": (resp.text or "Done.").strip(), "action": None}
            except Exception as exc:
                log.warning("Mobile Gemini error: %s", exc)

        # Simple offline fallback for core phone actions
        low = clean.lower()
        m = re.match(r"^(?:call|dial)\s+(.+)$", clean, re.IGNORECASE)
        if m:
            res, act = self._exec_mobile_tool("phone_call", {"contact": m.group(1).strip()})
            return {"reply": res.get("message") or res.get("error", "Done."), "action": act}
        m = re.match(r"^(?:text|whatsapp|message)\s+(.+?)(?:\s+on\s+whatsapp)?\s+(?:saying\s+)?(.+)$", clean, re.IGNORECASE)
        if m:
            res, act = self._exec_mobile_tool("phone_whatsapp", {"contact": m.group(1).strip(), "message": m.group(2).strip()})
            return {"reply": res.get("message") or res.get("error", "Done."), "action": act}
        m = re.match(r"^play\s+(.+)$", clean, re.IGNORECASE)
        if m:
            res, act = self._exec_mobile_tool("phone_youtube", {"query": m.group(1).strip()})
            return {"reply": res["message"], "action": act}
        if "notes" in low:
            res, _ = self._exec_mobile_tool("list_notes", {})
            return {"reply": res["message"], "action": None}
        return {"reply": "Couldn't reach Gemini right now. Try 'Call baapa', 'Text umma hi', or 'Play songs'.", "action": None}
