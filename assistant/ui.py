"""Siri-style floating Windows desktop UI built with CustomTkinter."""

from __future__ import annotations

import math
import threading
import tkinter as tk
from typing import Optional

import customtkinter as ctk

from .actions import ActionExecutor
from .brain import AssistantBrain, BrainReply, PendingAction
from .config import ContactsStore, Settings
from .logger import get_logger
from .voice import VoiceEngine

log = get_logger("nova.ui")

# Palette
BG = "#0b0f19"
SURFACE = "#131a2b"
SURFACE_ALT = "#1a2338"
BORDER = "#24304d"
TEXT = "#f1f5f9"
MUTED = "#8ea0c0"
ACCENT = "#38bdf8"
ACCENT_2 = "#818cf8"
DANGER = "#ef4444"
SUCCESS = "#22c55e"
WARN = "#f59e0b"


class SiriOrb(tk.Canvas):
    """Animated glowing orb representing assistant state."""

    STATE_COLORS = {
        "idle": ("#1d4ed8", "#38bdf8", "#818cf8"),
        "listening": ("#0ea5e9", "#22d3ee", "#a5f3fc"),
        "thinking": ("#6366f1", "#a855f7", "#e879f9"),
        "speaking": ("#06b6d4", "#34d399", "#60a5fa"),
        "error": ("#dc2626", "#f87171", "#fca5a5"),
    }

    def __init__(self, master, size: int = 84, on_click=None) -> None:
        super().__init__(
            master,
            width=size,
            height=size,
            bg=BG,
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        self.size = size
        self.state = "idle"
        self.phase = 0.0
        self.on_click = on_click
        self.bind("<Button-1>", lambda _e: on_click() if on_click else None)
        self._animate()

    def set_state(self, state: str) -> None:
        if state in self.STATE_COLORS:
            self.state = state

    def _animate(self) -> None:
        self.delete("all")
        cx = cy = self.size / 2
        c1, c2, c3 = self.STATE_COLORS.get(self.state, self.STATE_COLORS["idle"])

        speed = {"idle": 0.06, "listening": 0.22, "thinking": 0.28, "speaking": 0.25, "error": 0.12}.get(
            self.state, 0.08
        )
        amp = {"idle": 2.5, "listening": 7.0, "thinking": 5.0, "speaking": 8.5, "error": 3.0}.get(
            self.state, 3.0
        )
        self.phase += speed

        base_r = self.size * 0.26
        pulse = math.sin(self.phase) * amp

        # Outer halo rings
        for idx, (scale, color) in enumerate(((1.58, c1), (1.32, c2), (1.06, c3))):
            r = base_r * scale + pulse * (0.55 + idx * 0.22)
            ox = math.cos(self.phase * (1.2 + idx * 0.4)) * (2.2 if self.state != "idle" else 0.7)
            oy = math.sin(self.phase * (1.0 + idx * 0.5)) * (2.2 if self.state != "idle" else 0.7)
            self.create_oval(
                cx - r + ox,
                cy - r + oy,
                cx + r + ox,
                cy + r + oy,
                fill="",
                outline=color,
                width=2 if idx < 2 else 3,
            )

        # Core orb
        core_r = base_r * 0.85 + pulse * 0.35
        self.create_oval(cx - core_r, cy - core_r, cx + core_r, cy + core_r, fill=c1, outline=c3, width=2)
        inner_r = core_r * 0.52
        self.create_oval(
            cx - inner_r - 2,
            cy - inner_r - 2,
            cx + inner_r - 2,
            cy + inner_r - 2,
            fill=c2,
            outline="",
        )
        self.after(33, self._animate)


class NovaApp:
    """Main desktop assistant application window."""

    def __init__(self) -> None:
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        self.settings = Settings.load()
        self.contacts = ContactsStore()
        self.executor = ActionExecutor(self.settings, self.contacts, on_timer_done=self._on_timer_done)
        self.brain = AssistantBrain(self.settings, self.executor)
        self.voice = VoiceEngine(
            self.settings,
            on_wake_command=self._on_wake_command,
            on_state_change=self._on_voice_state,
            on_error=self._on_voice_error,
        )

        self.root = ctk.CTk()
        self.root.title(f"{self.settings.assistant_name} — AI Assistant")
        self.root.configure(fg_color=BG)
        self.root.geometry("420x610")
        self.root.minsize(360, 480)
        self._place_bottom_right(420, 610)
        self._topmost = True
        self.root.attributes("-topmost", True)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        self._hotkey_registered = False
        self._build_ui()
        self._register_hotkey()

        if self.settings.wake_word_enabled:
            self.voice.start_wake_listener()

        self._add_welcome_message()

    def _place_bottom_right(self, width: int, height: int) -> None:
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        x = max(20, sw - width - 24)
        y = max(20, sh - height - 72)
        self.root.geometry(f"{width}x{height}+{x}+{y}")

    # ── UI Construction ──────────────────────────────────────────────────

    def _build_ui(self) -> None:
        # Header bar
        header = ctk.CTkFrame(self.root, fg_color=SURFACE, corner_radius=0, height=52)
        header.pack(fill="x")
        header.pack_propagate(False)

        title_frame = ctk.CTkFrame(header, fg_color="transparent")
        title_frame.pack(side="left", padx=14)
        self.title_label = ctk.CTkLabel(
            title_frame,
            text=self.settings.assistant_name,
            font=ctk.CTkFont(size=16, weight="bold"),
            text_color=TEXT,
        )
        self.title_label.pack(side="left")

        mode_text = "Gemini" if self.brain.is_gemini_ready else "Offline"
        mode_color = SUCCESS if self.brain.is_gemini_ready else WARN
        self.mode_badge = ctk.CTkLabel(
            title_frame,
            text=f"  •  {mode_text}",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color=mode_color,
        )
        self.mode_badge.pack(side="left")

        # Header action buttons
        btn_row = ctk.CTkFrame(header, fg_color="transparent")
        btn_row.pack(side="right", padx=8)

        self.pin_btn = ctk.CTkButton(
            btn_row,
            text="Pin",
            width=40,
            height=28,
            fg_color=ACCENT_2,
            hover_color="#6366f1",
            font=ctk.CTkFont(size=11),
            command=self._toggle_topmost,
        )
        self.pin_btn.pack(side="left", padx=2)

        ctk.CTkButton(
            btn_row,
            text="Contacts",
            width=66,
            height=28,
            fg_color=SURFACE_ALT,
            hover_color=BORDER,
            font=ctk.CTkFont(size=11),
            command=self._open_contacts_dialog,
        ).pack(side="left", padx=2)

        ctk.CTkButton(
            btn_row,
            text="Settings",
            width=62,
            height=28,
            fg_color=SURFACE_ALT,
            hover_color=BORDER,
            font=ctk.CTkFont(size=11),
            command=self._open_settings_dialog,
        ).pack(side="left", padx=2)

        # Orb & status section
        orb_section = ctk.CTkFrame(self.root, fg_color=BG, corner_radius=0)
        orb_section.pack(fill="x", pady=(10, 4))

        self.orb = SiriOrb(orb_section, size=88, on_click=self._trigger_listen)
        self.orb.pack()

        self.status_label = ctk.CTkLabel(
            orb_section,
            text=f"Say \"{self.settings.wake_words[0]}\" or press {self.settings.hotkey.upper()}",
            font=ctk.CTkFont(size=12),
            text_color=MUTED,
        )
        self.status_label.pack(pady=(2, 4))

        # Wake word toggle pill
        ctrl_row = ctk.CTkFrame(orb_section, fg_color="transparent")
        ctrl_row.pack(pady=(0, 6))
        self.wake_var = tk.BooleanVar(value=self.settings.wake_word_enabled)
        self.wake_switch = ctk.CTkSwitch(
            ctrl_row,
            text="Wake Word",
            variable=self.wake_var,
            command=self._toggle_wake,
            font=ctk.CTkFont(size=11),
            text_color=MUTED,
            progress_color=ACCENT,
            switch_width=36,
            switch_height=18,
        )
        self.wake_switch.pack(side="left", padx=8)

        ctk.CTkButton(
            ctrl_row,
            text="Clear Chat",
            width=72,
            height=22,
            fg_color="transparent",
            border_width=1,
            border_color=BORDER,
            hover_color=SURFACE_ALT,
            text_color=MUTED,
            font=ctk.CTkFont(size=10),
            command=self._clear_chat,
        ).pack(side="left", padx=8)

        # Chat log
        self.chat_scroll = ctk.CTkScrollableFrame(
            self.root,
            fg_color=BG,
            scrollbar_button_color=SURFACE_ALT,
            scrollbar_button_hover_color=BORDER,
        )
        self.chat_scroll.pack(fill="both", expand=True, padx=10, pady=(4, 6))

        # Confirmation bar (hidden until a risky action needs approval)
        self.confirm_frame = ctk.CTkFrame(self.root, fg_color="#1f2937", corner_radius=12, border_width=1, border_color=WARN)
        self.confirm_label = ctk.CTkLabel(
            self.confirm_frame,
            text="",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color=TEXT,
            wraplength=360,
            justify="left",
        )
        self.confirm_label.pack(padx=12, pady=(8, 6), anchor="w")

        conf_btns = ctk.CTkFrame(self.confirm_frame, fg_color="transparent")
        conf_btns.pack(fill="x", padx=12, pady=(0, 8))
        ctk.CTkButton(
            conf_btns,
            text="Confirm",
            height=30,
            fg_color=SUCCESS,
            hover_color="#16a34a",
            command=lambda: self._resolve_confirmation(True),
        ).pack(side="left", expand=True, fill="x", padx=(0, 4))
        ctk.CTkButton(
            conf_btns,
            text="Cancel",
            height=30,
            fg_color=DANGER,
            hover_color="#dc2626",
            command=lambda: self._resolve_confirmation(False),
        ).pack(side="left", expand=True, fill="x", padx=(4, 0))

        # Bottom input bar
        input_bar = ctk.CTkFrame(self.root, fg_color=SURFACE, corner_radius=0, height=62)
        input_bar.pack(fill="x", side="bottom")
        input_bar.pack_propagate(False)

        self.entry = ctk.CTkEntry(
            input_bar,
            placeholder_text="Type a command or ask anything...",
            fg_color=SURFACE_ALT,
            border_color=BORDER,
            text_color=TEXT,
            height=38,
            corner_radius=19,
        )
        self.entry.pack(side="left", fill="x", expand=True, padx=(12, 6), pady=12)
        self.entry.bind("<Return>", lambda _e: self._submit_text())

        self.send_btn = ctk.CTkButton(
            input_bar,
            text="Send",
            width=54,
            height=38,
            corner_radius=19,
            fg_color=SURFACE_ALT,
            hover_color=BORDER,
            command=self._submit_text,
        )
        self.send_btn.pack(side="left", padx=(0, 6))

        self.mic_btn = ctk.CTkButton(
            input_bar,
            text="Mic",
            width=54,
            height=38,
            corner_radius=19,
            fg_color=ACCENT,
            hover_color="#0284c7",
            text_color="#04121f",
            font=ctk.CTkFont(size=12, weight="bold"),
            command=self._trigger_listen,
        )
        self.mic_btn.pack(side="right", padx=(0, 12))

    # ── Helpers & State Updates ──────────────────────────────────────────

    def _add_welcome_message(self) -> None:
        if self.brain.is_gemini_ready:
            msg = (
                f"Hi! I'm {self.settings.assistant_name}. Say \"{self.settings.wake_words[0]}\", "
                f"press {self.settings.hotkey.upper()}, or type below. Try \"Text Mom on WhatsApp I'm on my way\" "
                "or \"Call Mom\"."
            )
        else:
            msg = (
                f"Hi! I'm {self.settings.assistant_name} in Offline Mode. Open Settings to paste your free "
                "Gemini API key for full AI answers. You can already test WhatsApp, calls, apps, volume, "
                "timers, and time right now!"
            )
        self._append_bubble("assistant", msg)

    def _append_bubble(self, role: str, text: str) -> None:
        is_user = role == "user"
        wrapper = ctk.CTkFrame(self.chat_scroll, fg_color="transparent")
        wrapper.pack(fill="x", pady=4)

        bubble = ctk.CTkFrame(
            wrapper,
            fg_color="#1d4ed8" if is_user else SURFACE,
            corner_radius=14,
            border_width=0 if is_user else 1,
            border_color=BORDER,
        )
        bubble.pack(side="right" if is_user else "left", padx=(36 if is_user else 2, 2 if is_user else 36))

        label = ctk.CTkLabel(
            bubble,
            text=text,
            text_color=TEXT,
            font=ctk.CTkFont(size=12),
            wraplength=290,
            justify="left",
        )
        label.pack(padx=12, pady=8)

        self.root.after(40, lambda: self.chat_scroll._parent_canvas.yview_moveto(1.0))

    def _set_state(self, state: str, status_text: Optional[str] = None) -> None:
        self.orb.set_state(state)
        if state == "idle" and self.brain.pending is not None:
            self.status_label.configure(text="Say 'yes' / 'no' or click Confirm / Cancel")
        elif status_text is not None:
            self.status_label.configure(text=status_text)
        elif state == "idle":
            wake_hint = (
                f"Say \"{self.settings.wake_words[0]}\""
                if self.wake_var.get()
                else "Wake word off"
            )
            self.status_label.configure(text=f"{wake_hint} • {self.settings.hotkey.upper()} to talk")
        elif state == "listening":
            self.status_label.configure(text="Listening...")
        elif state == "thinking":
            self.status_label.configure(text="Thinking...")
        elif state == "speaking":
            self.status_label.configure(text="Speaking...")

    def _show_confirmation(self, pending: Optional[PendingAction]) -> None:
        if pending:
            self.confirm_label.configure(text=pending.prompt)
            self.confirm_frame.pack(fill="x", padx=10, pady=(0, 6), before=self.entry.master)
        else:
            self.confirm_frame.pack_forget()

    def _toggle_topmost(self) -> None:
        self._topmost = not self._topmost
        self.root.attributes("-topmost", self._topmost)
        self.pin_btn.configure(fg_color=ACCENT_2 if self._topmost else SURFACE_ALT)

    def _toggle_wake(self) -> None:
        enabled = bool(self.wake_var.get())
        self.voice.set_wake_enabled(enabled)
        self.settings.wake_word_enabled = enabled
        self.settings.save_key("WAKE_WORD_ENABLED", "true" if enabled else "false")
        self._set_state("idle")

    def _clear_chat(self) -> None:
        self.brain.clear_history()
        self._show_confirmation(None)
        for child in self.chat_scroll.winfo_children():
            child.destroy()
        self._add_welcome_message()

    # ── Command Handling ─────────────────────────────────────────────────

    def _submit_text(self) -> None:
        text = self.entry.get().strip()
        if not text:
            return
        self.entry.delete(0, "end")
        self._process_command(text)

    def _trigger_listen(self) -> None:
        threading.Thread(target=self._listen_worker, daemon=True).start()

    def _listen_worker(self) -> None:
        self.root.after(0, lambda: self._set_state("listening"))
        transcript = self.voice.listen_once()
        if not transcript:
            self.root.after(0, lambda: self._set_state("idle", "Didn't catch anything — try again"))
            return
        self.root.after(0, lambda: self._process_command(transcript))

    def _process_command(self, text: str) -> None:
        self._append_bubble("user", text)
        self._set_state("thinking")
        threading.Thread(target=self._brain_worker, args=(text,), daemon=True).start()

    def _brain_worker(self, text: str) -> None:
        reply = self.brain.respond(text)
        self.root.after(0, lambda: self._handle_reply(reply))

    def _handle_reply(self, reply: BrainReply) -> None:
        self._append_bubble("assistant", reply.text)
        self._show_confirmation(reply.pending_action)
        self.voice.speak(reply.text)
        if not reply.pending_action:
            self._set_state("idle")
        else:
            self._set_state("idle", "Say 'yes' / 'no' or click Confirm / Cancel")

    def _resolve_confirmation(self, approved: bool) -> None:
        self._show_confirmation(None)
        threading.Thread(target=self._confirm_worker, args=(approved,), daemon=True).start()

    def _confirm_worker(self, approved: bool) -> None:
        reply = self.brain.confirm_pending(approved)
        self.root.after(0, lambda: self._handle_reply(reply))

    # ── Background Callbacks ─────────────────────────────────────────────

    def _on_wake_command(self, text: str) -> None:
        self.root.after(0, lambda: self._process_command(text))

    def _on_voice_state(self, state: str) -> None:
        self.root.after(0, lambda: self._set_state(state))

    def _on_voice_error(self, message: str) -> None:
        self.root.after(0, lambda: self._set_state("error", message))

    def _on_timer_done(self, message: str) -> None:
        def _notify() -> None:
            self._append_bubble("assistant", message)
            self.voice.speak(message)
            self.root.deiconify()
            self.root.lift()

        self.root.after(0, _notify)

    # ── Global Hotkey ────────────────────────────────────────────────────

    def _register_hotkey(self) -> None:
        try:
            import keyboard

            if self._hotkey_registered:
                try:
                    keyboard.unhook_all_hotkeys()
                except Exception:
                    pass
            keyboard.add_hotkey(self.settings.hotkey, lambda: self.root.after(0, self._trigger_listen))
            self._hotkey_registered = True
            log.info("Registered global hotkey: %s", self.settings.hotkey)
        except Exception as exc:
            self._hotkey_registered = False
            log.warning("Could not register global hotkey '%s': %s", self.settings.hotkey, exc)

    # ── Contacts Dialog ──────────────────────────────────────────────────

    def _open_contacts_dialog(self) -> None:
        win = ctk.CTkToplevel(self.root)
        win.title("Contacts")
        win.configure(fg_color=BG)
        win.geometry("380x440")
        win.attributes("-topmost", True)

        ctk.CTkLabel(
            win,
            text="Saved Contacts",
            font=ctk.CTkFont(size=15, weight="bold"),
            text_color=TEXT,
        ).pack(pady=(12, 6))

        list_frame = ctk.CTkScrollableFrame(win, fg_color=SURFACE, height=220)
        list_frame.pack(fill="both", expand=True, padx=14, pady=6)

        def refresh_list() -> None:
            for child in list_frame.winfo_children():
                child.destroy()
            items = self.contacts.list_all()
            if not items:
                ctk.CTkLabel(list_frame, text="No contacts yet.", text_color=MUTED).pack(pady=16)
                return
            for entry in items:
                row = ctk.CTkFrame(list_frame, fg_color=SURFACE_ALT, corner_radius=8)
                row.pack(fill="x", pady=3, padx=4)
                alias_str = f" ({', '.join(entry.get('aliases', []))})" if entry.get("aliases") else ""
                ctk.CTkLabel(
                    row,
                    text=f"{entry['name']}{alias_str}\n{entry['phone']}",
                    justify="left",
                    font=ctk.CTkFont(size=11),
                    text_color=TEXT,
                ).pack(side="left", padx=10, pady=6)
                ctk.CTkButton(
                    row,
                    text="Delete",
                    width=56,
                    height=26,
                    fg_color=DANGER,
                    hover_color="#dc2626",
                    font=ctk.CTkFont(size=11),
                    command=lambda n=entry["name"]: (self.contacts.delete(n), refresh_list()),
                ).pack(side="right", padx=8)

        refresh_list()

        form = ctk.CTkFrame(win, fg_color=SURFACE, corner_radius=10)
        form.pack(fill="x", padx=14, pady=(4, 12))

        name_entry = ctk.CTkEntry(form, placeholder_text="Name (e.g. Mom)")
        name_entry.pack(fill="x", padx=10, pady=(10, 4))
        phone_entry = ctk.CTkEntry(form, placeholder_text="Phone (e.g. +919876543210)")
        phone_entry.pack(fill="x", padx=10, pady=4)
        alias_entry = ctk.CTkEntry(form, placeholder_text="Aliases, comma-separated (optional)")
        alias_entry.pack(fill="x", padx=10, pady=4)

        def save_contact() -> None:
            name = name_entry.get().strip()
            phone = phone_entry.get().strip()
            aliases = [a.strip() for a in alias_entry.get().split(",") if a.strip()]
            if not name or not phone:
                return
            self.contacts.add_or_update(name, phone, aliases, self.settings.default_country_code)
            name_entry.delete(0, "end")
            phone_entry.delete(0, "end")
            alias_entry.delete(0, "end")
            refresh_list()

        ctk.CTkButton(form, text="Add / Update Contact", command=save_contact).pack(
            fill="x", padx=10, pady=(6, 10)
        )

    # ── Settings Dialog ──────────────────────────────────────────────────

    def _open_settings_dialog(self) -> None:
        win = ctk.CTkToplevel(self.root)
        win.title("Settings")
        win.configure(fg_color=BG)
        win.geometry("410x520")
        win.attributes("-topmost", True)

        scroll = ctk.CTkScrollableFrame(win, fg_color=BG)
        scroll.pack(fill="both", expand=True, padx=14, pady=10)

        def add_field(label: str, value: str, show: str = "") -> ctk.CTkEntry:
            ctk.CTkLabel(scroll, text=label, text_color=MUTED, font=ctk.CTkFont(size=11)).pack(
                anchor="w", pady=(8, 2)
            )
            e = ctk.CTkEntry(scroll, show=show, fg_color=SURFACE_ALT, border_color=BORDER)
            e.insert(0, value)
            e.pack(fill="x")
            return e

        e_key = add_field("Gemini API Key (from aistudio.google.com/apikey)", self.settings.gemini_api_key, show="*")
        e_model = add_field("Gemini Model", self.settings.gemini_model)
        e_name = add_field("Assistant Name", self.settings.assistant_name)
        e_wake = add_field("Wake Words (comma-separated)", ", ".join(self.settings.wake_words))
        e_hotkey = add_field("Global Hotkey", self.settings.hotkey)
        e_voice = add_field("TTS Voice (edge-tts)", self.settings.tts_voice)
        e_cc = add_field("Default Country Code (digits only)", self.settings.default_country_code)
        e_thresh = add_field("Mic Energy Threshold (e.g. 0.015)", str(self.settings.mic_energy_threshold))

        wa_auto_var = tk.BooleanVar(value=self.settings.whatsapp_auto_send)
        ctk.CTkCheckBox(
            scroll,
            text="Auto-press Enter to send WhatsApp messages",
            variable=wa_auto_var,
            text_color=TEXT,
        ).pack(anchor="w", pady=(10, 4))

        pl_auto_var = tk.BooleanVar(value=self.settings.phone_link_auto_dial)
        ctk.CTkCheckBox(
            scroll,
            text="Auto-click Call button in Phone Link",
            variable=pl_auto_var,
            text_color=TEXT,
        ).pack(anchor="w", pady=4)

        auto_conf_var = tk.BooleanVar(value=self.settings.auto_confirm_risky_actions)
        ctk.CTkCheckBox(
            scroll,
            text="Skip confirmation prompt (not recommended)",
            variable=auto_conf_var,
            text_color=WARN,
        ).pack(anchor="w", pady=4)

        def save_settings() -> None:
            self.settings.save_key("GEMINI_API_KEY", e_key.get().strip())
            self.settings.save_key("GEMINI_MODEL", e_model.get().strip() or "gemini-3.5-flash-lite")
            self.settings.save_key("ASSISTANT_NAME", e_name.get().strip() or "Nova")
            self.settings.save_key("WAKE_WORDS", e_wake.get().strip() or "hey nova,nova")
            self.settings.save_key("HOTKEY", e_hotkey.get().strip().lower() or "ctrl+space")
            self.settings.save_key("TTS_VOICE", e_voice.get().strip() or "en-US-AriaNeural")
            self.settings.save_key("DEFAULT_COUNTRY_CODE", e_cc.get().strip() or "91")
            self.settings.save_key("MIC_ENERGY_THRESHOLD", e_thresh.get().strip() or "0.015")
            self.settings.save_key("WHATSAPP_AUTO_SEND", "true" if wa_auto_var.get() else "false")
            self.settings.save_key("PHONE_LINK_AUTO_DIAL", "true" if pl_auto_var.get() else "false")
            self.settings.save_key("AUTO_CONFIRM_RISKY_ACTIONS", "true" if auto_conf_var.get() else "false")

            self.settings = Settings.load()
            self.brain.reload_settings(self.settings)
            self.voice.update_settings(self.settings)
            self._register_hotkey()

            self.root.title(f"{self.settings.assistant_name} — AI Assistant")
            self.title_label.configure(text=self.settings.assistant_name)
            mode_text = "Gemini" if self.brain.is_gemini_ready else "Offline"
            mode_color = SUCCESS if self.brain.is_gemini_ready else WARN
            self.mode_badge.configure(text=f"  •  {mode_text}", text_color=mode_color)
            self._set_state("idle")
            win.destroy()

        btn_frame = ctk.CTkFrame(win, fg_color="transparent")
        btn_frame.pack(fill="x", padx=14, pady=(0, 12))
        ctk.CTkButton(
            btn_frame,
            text="Test Voice",
            width=96,
            fg_color=SURFACE_ALT,
            hover_color=BORDER,
            command=lambda: self.voice.speak(f"Hi! I am {e_name.get().strip() or 'Nova'}, ready to help."),
        ).pack(side="left", padx=(0, 6))
        ctk.CTkButton(btn_frame, text="Save Settings", command=save_settings).pack(
            side="left", fill="x", expand=True
        )

    # ── Lifecycle ────────────────────────────────────────────────────────

    def _on_close(self) -> None:
        self.voice.stop()
        try:
            import keyboard

            keyboard.unhook_all_hotkeys()
        except Exception:
            pass
        self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()
