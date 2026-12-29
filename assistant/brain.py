"""AI Brain powered by Google Gemini (google-genai) with full desktop tool calling + offline fallback."""

from __future__ import annotations

import datetime as dt
import json
import re
import threading
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import List, Optional, Tuple

from .actions import RISKY_ACTIONS, ActionExecutor, get_active_desktop_context, is_installed_app
from .config import Settings
from .logger import get_logger

log = get_logger("nova.brain")


@dataclass
class PendingAction:
    tool_name: str
    args: dict
    prompt: str


@dataclass
class BrainReply:
    text: str
    pending_action: Optional[PendingAction] = None
    used_offline: bool = False


YES_WORDS = {"yes", "yeah", "yep", "yup", "sure", "confirm", "send it", "do it", "go ahead", "ok", "okay", "call"}
NO_WORDS = {"no", "nope", "cancel", "stop", "don't", "dont", "never mind", "nevermind", "abort"}


def _build_gemini_tools():
    from google.genai import types

    decls = [
        types.FunctionDeclaration(
            name="open_whatsapp_chat",
            description="Open ANY contact or group chat inside WhatsApp Desktop by name or number (works even if not in contacts.json).",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "contact": types.Schema(type=types.Type.STRING, description="Any WhatsApp contact/group name or phone number."),
                },
                required=["contact"],
            ),
        ),
        types.FunctionDeclaration(
            name="send_whatsapp_message",
            description="Send a WhatsApp message to ANY contact or group in WhatsApp Desktop (searches WhatsApp automatically if not in contacts.json).",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "contact": types.Schema(type=types.Type.STRING, description="Any WhatsApp contact/group name, alias, or phone number."),
                    "message": types.Schema(type=types.Type.STRING, description="Text message body."),
                },
                required=["contact", "message"],
            ),
        ),
        types.FunctionDeclaration(
            name="make_whatsapp_call",
            description="Start a WhatsApp voice or video call with ANY contact in WhatsApp Desktop (searches automatically if not in contacts.json).",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "contact": types.Schema(type=types.Type.STRING, description="Any WhatsApp contact name or phone number."),
                    "video": types.Schema(type=types.Type.BOOLEAN, description="True for video call, false for voice."),
                },
                required=["contact"],
            ),
        ),
        types.FunctionDeclaration(
            name="whatsapp_action",
            description=(
                "Control ALL WhatsApp Desktop features: open tabs (chats, calls, status, channels, communities, "
                "archived, meta_ai, media, profile, new_chat), filter unread (unread), list chats or unread messages "
                "(list_chats, list_unread), read recent messages inside a chat (read_chat with target), ask Meta AI "
                "(ask_meta_ai with query), search inside a chat (search_messages with query and optional target), "
                "attach/send a local file (attach with target and optional query file path), or start voice_message / scroll_up / scroll_down."
            ),
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "action": types.Schema(
                        type=types.Type.STRING,
                        description="Action: chats, calls, status, channels, communities, archived, meta_ai, media, profile, new_chat, unread, list_chats, list_unread, read_chat, ask_meta_ai, search_messages, attach, voice_message, scroll_up, scroll_down.",
                    ),
                    "query": types.Schema(type=types.Type.STRING, description="Optional prompt for Meta AI, search text, or file path to attach."),
                    "target": types.Schema(type=types.Type.STRING, description="Optional contact/group chat name when reading, searching, or attaching a file."),
                },
                required=["action"],
            ),
        ),
        types.FunctionDeclaration(
            name="make_phone_call",
            description="Place a cellular phone call using Windows Microsoft Phone Link.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "contact": types.Schema(type=types.Type.STRING, description="Contact name or phone number."),
                },
                required=["contact"],
            ),
        ),
        types.FunctionDeclaration(
            name="add_contact",
            description="Save or update a contact in contacts.json.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "name": types.Schema(type=types.Type.STRING),
                    "phone": types.Schema(type=types.Type.STRING),
                    "aliases": types.Schema(type=types.Type.STRING, description="Optional comma-separated nicknames."),
                },
                required=["name", "phone"],
            ),
        ),
        types.FunctionDeclaration(
            name="list_contacts",
            description="List all saved contacts.",
            parameters=types.Schema(type=types.Type.OBJECT, properties={}),
        ),
        types.FunctionDeclaration(
            name="open_app",
            description="Open any installed Windows app (WhatsApp, Chrome, Edge, Spotify, Discord, VS Code, Notepad, Calculator, Settings, Start Menu apps, etc.).",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={"app_name": types.Schema(type=types.Type.STRING)},
                required=["app_name"],
            ),
        ),
        types.FunctionDeclaration(
            name="close_app",
            description="Close a running Windows application by name.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={"app_name": types.Schema(type=types.Type.STRING)},
                required=["app_name"],
            ),
        ),
        types.FunctionDeclaration(
            name="window_control",
            description="Control desktop windows: desktop (show desktop), minimize, maximize, switch (alt+tab), close (alt+f4).",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={"action": types.Schema(type=types.Type.STRING)},
                required=["action"],
            ),
        ),
        types.FunctionDeclaration(
            name="search_in_app",
            description="Search directly INSIDE the currently open desktop app or page (Instagram, WhatsApp, File Explorer, Settings, ChatGPT, Gemini, YouTube, Spotify, VS Code, etc.) WITHOUT opening a new Google tab.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={"query": types.Schema(type=types.Type.STRING, description="Clean text or name to search inside the active app.")},
                required=["query"],
            ),
        ),
        types.FunctionDeclaration(
            name="web_search",
            description="Search directly on Google, YouTube, Instagram (uses the Instagram desktop app when installed), Amazon, Flipkart, GitHub, X/Twitter, Reddit, Wikipedia, or Maps.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "query": types.Schema(type=types.Type.STRING, description="Clean search query, person/brand name, or @username (do NOT include filler words like 'account' or 'profile')."),
                    "site": types.Schema(
                        type=types.Type.STRING,
                        description="Site or app to search: google, youtube, instagram, amazon, flipkart, github, twitter, reddit, wikipedia, maps.",
                    ),
                },
                required=["query"],
            ),
        ),
        types.FunctionDeclaration(
            name="browser_action",
            description="Control the active browser tab or app view: scroll_down, scroll_up, new_tab, close_tab, back, forward, refresh.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={"action": types.Schema(type=types.Type.STRING)},
                required=["action"],
            ),
        ),
        types.FunctionDeclaration(
            name="click_on_page",
            description="Click or open a link, search result, video, tab, or button on the CURRENTLY open browser tab or app page (e.g. 'open first link in it', 'click second result', 'open wikipedia link', 'click images').",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "target": types.Schema(type=types.Type.STRING, description="Link/button text or position like 'first', 'second', 'wikipedia', 'images'."),
                    "index": types.Schema(type=types.Type.INTEGER, description="1-based result index when selecting by position (1 for first, 2 for second)."),
                },
                required=["target"],
            ),
        ),
        types.FunctionDeclaration(
            name="open_website",
            description="Open a website URL or domain.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={"url": types.Schema(type=types.Type.STRING)},
                required=["url"],
            ),
        ),
        types.FunctionDeclaration(
            name="analyze_screen",
            description="Take a screenshot of the user's PC screen and analyze it with Gemini Vision (e.g. 'what error is on my screen', 'summarize this page').",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={"question": types.Schema(type=types.Type.STRING)},
                required=["question"],
            ),
        ),
        types.FunctionDeclaration(
            name="get_news",
            description="Fetch live top news headlines (optionally by topic like tech, cricket, india, business).",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={"topic": types.Schema(type=types.Type.STRING)},
            ),
        ),
        types.FunctionDeclaration(
            name="set_reminder",
            description="Schedule a reminder alert using delay_seconds (e.g. 600 for 10 min) or at_time (e.g. '8:00 PM').",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "text": types.Schema(type=types.Type.STRING),
                    "delay_seconds": types.Schema(type=types.Type.INTEGER),
                    "at_time": types.Schema(type=types.Type.STRING),
                },
                required=["text"],
            ),
        ),
        types.FunctionDeclaration(
            name="list_reminders",
            description="List upcoming scheduled reminders.",
            parameters=types.Schema(type=types.Type.OBJECT, properties={}),
        ),
        types.FunctionDeclaration(
            name="clear_reminders",
            description="Clear all reminders.",
            parameters=types.Schema(type=types.Type.OBJECT, properties={}),
        ),
        types.FunctionDeclaration(
            name="run_routine",
            description="Run a multi-step routine: good morning, study mode, sleep mode, or chill mode.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={"routine_name": types.Schema(type=types.Type.STRING)},
                required=["routine_name"],
            ),
        ),
        types.FunctionDeclaration(
            name="play_youtube",
            description="Open YouTube search results for a song or video instantly.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={"query": types.Schema(type=types.Type.STRING)},
                required=["query"],
            ),
        ),
        types.FunctionDeclaration(
            name="youtube_control",
            description="Control the active YouTube player tab using keyboard shortcuts: play_pause, mute, fullscreen, theater, captions, forward_10s, back_10s, next_video, prev_video, restart.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={"action": types.Schema(type=types.Type.STRING)},
                required=["action"],
            ),
        ),
        types.FunctionDeclaration(
            name="get_weather",
            description="Get live weather for a city (or current location if omitted).",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={"city": types.Schema(type=types.Type.STRING)},
            ),
        ),
        types.FunctionDeclaration(
            name="create_folder",
            description="Create a new folder with a given name in Desktop, Downloads, Documents, Pictures, Music, Videos, or any path, and optionally open it.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "name": types.Schema(type=types.Type.STRING, description="Name of the new folder."),
                    "location": types.Schema(type=types.Type.STRING, description="Parent folder: desktop, downloads, documents, pictures, music, videos, or full path."),
                    "open_after": types.Schema(type=types.Type.BOOLEAN, description="True to open the new folder in Explorer."),
                },
                required=["name"],
            ),
        ),
        types.FunctionDeclaration(
            name="create_file",
            description="Create a new file (e.g. .txt, .py, .html, .md) with optional content inside a folder.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "filename": types.Schema(type=types.Type.STRING),
                    "content": types.Schema(type=types.Type.STRING),
                    "location": types.Schema(type=types.Type.STRING),
                    "open_after": types.Schema(type=types.Type.BOOLEAN),
                },
                required=["filename"],
            ),
        ),
        types.FunctionDeclaration(
            name="rename_item",
            description="Rename an existing file or folder inside a directory.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "old_name": types.Schema(type=types.Type.STRING),
                    "new_name": types.Schema(type=types.Type.STRING),
                    "location": types.Schema(type=types.Type.STRING),
                },
                required=["old_name", "new_name"],
            ),
        ),
        types.FunctionDeclaration(
            name="move_item",
            description="Move a file or folder between directories (e.g. desktop to documents).",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "name": types.Schema(type=types.Type.STRING),
                    "from_location": types.Schema(type=types.Type.STRING),
                    "to_location": types.Schema(type=types.Type.STRING),
                },
                required=["name", "to_location"],
            ),
        ),
        types.FunctionDeclaration(
            name="delete_to_trash",
            description="Safely move a file or folder to the Windows Recycle Bin (never permanent delete).",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "name": types.Schema(type=types.Type.STRING),
                    "location": types.Schema(type=types.Type.STRING),
                },
                required=["name"],
            ),
        ),
        types.FunctionDeclaration(
            name="open_in_vscode",
            description="Open a folder or project directly in VS Code.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "folder_name": types.Schema(type=types.Type.STRING),
                    "location": types.Schema(type=types.Type.STRING),
                },
                required=["folder_name"],
            ),
        ),
        types.FunctionDeclaration(
            name="zip_folder",
            description="Compress a folder into a .zip archive.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "folder_name": types.Schema(type=types.Type.STRING),
                    "location": types.Schema(type=types.Type.STRING),
                },
                required=["folder_name"],
            ),
        ),
        types.FunctionDeclaration(
            name="organize_downloads",
            description="Sort files in Downloads into clean category folders (Images, PDFs & Docs, Videos, Audio, Archives, Code, Installers).",
            parameters=types.Schema(type=types.Type.OBJECT, properties={}),
        ),
        types.FunctionDeclaration(
            name="summarize_file",
            description="Read a text, PDF (.pdf), markdown, or code file and summarize it with Gemini.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "filename": types.Schema(type=types.Type.STRING),
                    "location": types.Schema(type=types.Type.STRING),
                },
                required=["filename"],
            ),
        ),
        types.FunctionDeclaration(
            name="transform_clipboard",
            description="Translate, fix grammar, shorten, or rewrite text currently on the clipboard and copy the result back.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={"instruction": types.Schema(type=types.Type.STRING)},
                required=["instruction"],
            ),
        ),
        types.FunctionDeclaration(
            name="cancel_shutdown",
            description="Abort a scheduled Windows shutdown or restart.",
            parameters=types.Schema(type=types.Type.OBJECT, properties={}),
        ),
        types.FunctionDeclaration(
            name="top_ram_apps",
            description="Show the top 5 running apps using the most RAM.",
            parameters=types.Schema(type=types.Type.OBJECT, properties={}),
        ),
        types.FunctionDeclaration(
            name="check_internet",
            description="Check internet connectivity and latency.",
            parameters=types.Schema(type=types.Type.OBJECT, properties={}),
        ),
        types.FunctionDeclaration(
            name="toggle_dark_mode",
            description="Switch Windows theme between light, dark, or toggle.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={"mode": types.Schema(type=types.Type.STRING, description="light, dark, or toggle")},
            ),
        ),
        types.FunctionDeclaration(
            name="ring_laptop",
            description="Ring a loud beep chime on the laptop (Find My PC).",
            parameters=types.Schema(type=types.Type.OBJECT, properties={}),
        ),
        types.FunctionDeclaration(
            name="open_windows_setting",
            description="Open any Windows Settings page: wifi, bluetooth, display, sound, battery, apps, privacy, microphone, camera, update, storage, notifications, startup, theme, about.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={"page": types.Schema(type=types.Type.STRING)},
                required=["page"],
            ),
        ),
        types.FunctionDeclaration(
            name="get_pc_info",
            description="Get PC name, Windows version, C: drive free storage in GB, and uptime.",
            parameters=types.Schema(type=types.Type.OBJECT, properties={}),
        ),
        types.FunctionDeclaration(
            name="empty_recycle_bin",
            description="Empty the Windows Recycle Bin.",
            parameters=types.Schema(type=types.Type.OBJECT, properties={}),
        ),
        types.FunctionDeclaration(
            name="open_folder",
            description="Open a Windows folder (desktop, downloads, documents, pictures, music, videos, screenshots, home, or path).",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={"folder_name": types.Schema(type=types.Type.STRING)},
                required=["folder_name"],
            ),
        ),
        types.FunctionDeclaration(
            name="search_files",
            description="Search files by filename inside a Windows user folder.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "query": types.Schema(type=types.Type.STRING),
                    "folder": types.Schema(type=types.Type.STRING, description="home, desktop, downloads, documents, pictures"),
                },
                required=["query"],
            ),
        ),
        types.FunctionDeclaration(
            name="read_clipboard",
            description="Read the current text copied to the clipboard.",
            parameters=types.Schema(type=types.Type.OBJECT, properties={}),
        ),
        types.FunctionDeclaration(
            name="write_clipboard",
            description="Copy text to the clipboard.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={"text": types.Schema(type=types.Type.STRING)},
                required=["text"],
            ),
        ),
        types.FunctionDeclaration(
            name="type_text",
            description="Type text into the currently focused window.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "text": types.Schema(type=types.Type.STRING),
                    "press_enter": types.Schema(type=types.Type.BOOLEAN),
                },
                required=["text"],
            ),
        ),
        types.FunctionDeclaration(
            name="press_hotkey",
            description="Press a keyboard shortcut such as ctrl+c, ctrl+v, ctrl+t, alt+tab.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={"keys": types.Schema(type=types.Type.STRING)},
                required=["keys"],
            ),
        ),
        types.FunctionDeclaration(
            name="add_note",
            description="Save a personal note or reminder item.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={"text": types.Schema(type=types.Type.STRING)},
                required=["text"],
            ),
        ),
        types.FunctionDeclaration(
            name="list_notes",
            description="Read saved notes/to-do items.",
            parameters=types.Schema(type=types.Type.OBJECT, properties={}),
        ),
        types.FunctionDeclaration(
            name="clear_notes",
            description="Clear all saved notes.",
            parameters=types.Schema(type=types.Type.OBJECT, properties={}),
        ),
        types.FunctionDeclaration(
            name="control_volume",
            description="Control Windows speaker volume: up, down, mute, unmute, toggle, set, get.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "action": types.Schema(type=types.Type.STRING),
                    "level": types.Schema(type=types.Type.INTEGER, description="0-100 when action is set"),
                },
                required=["action"],
            ),
        ),
        types.FunctionDeclaration(
            name="set_brightness",
            description="Set laptop screen brightness (0-100).",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={"level": types.Schema(type=types.Type.INTEGER)},
                required=["level"],
            ),
        ),
        types.FunctionDeclaration(
            name="media_control",
            description="Control music/video playback: play, pause, toggle, next, previous, stop.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={"action": types.Schema(type=types.Type.STRING)},
                required=["action"],
            ),
        ),
        types.FunctionDeclaration(
            name="set_timer",
            description="Set a countdown timer.",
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
            name="get_datetime",
            description="Get current local date and time.",
            parameters=types.Schema(type=types.Type.OBJECT, properties={}),
        ),
        types.FunctionDeclaration(
            name="get_system_status",
            description="Get CPU, RAM, disk, and battery percentage.",
            parameters=types.Schema(type=types.Type.OBJECT, properties={}),
        ),
        types.FunctionDeclaration(
            name="take_screenshot",
            description="Take a desktop screenshot and save it.",
            parameters=types.Schema(type=types.Type.OBJECT, properties={}),
        ),
        types.FunctionDeclaration(
            name="lock_screen",
            description="Lock the Windows PC.",
            parameters=types.Schema(type=types.Type.OBJECT, properties={}),
        ),
        types.FunctionDeclaration(
            name="inspect_screen_ui",
            description="Inspect visible buttons, text fields, tabs, and links on the currently active window (plus optional visual screen summary) before clicking or typing.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={"question": types.Schema(type=types.Type.STRING, description="Optional visual question about what is on screen.")},
            ),
        ),
        types.FunctionDeclaration(
            name="click_ui_element",
            description="Click any button, tab, link, icon, menu item, or field on screen by visible label/description (uses Windows UI Automation + Vision coordinate fallback).",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "target": types.Schema(type=types.Type.STRING, description="Button, link, tab, or field label/description (e.g. 'Blank presentation', 'New meeting', 'Log in', 'Schedule')."),
                    "app_name": types.Schema(type=types.Type.STRING, description="Optional app window title to focus first."),
                },
                required=["target"],
            ),
        ),
        types.FunctionDeclaration(
            name="type_into_field",
            description="Click/focus a specific input box or text field by label (e.g. 'Email', 'Ask Gemini', 'Search', 'Title') and paste text into it.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "field": types.Schema(type=types.Type.STRING, description="Input field label or description."),
                    "text": types.Schema(type=types.Type.STRING, description="Exact text to type."),
                    "press_enter": types.Schema(type=types.Type.BOOLEAN),
                },
                required=["field", "text"],
            ),
        ),
        types.FunctionDeclaration(
            name="create_presentation",
            description="Create a real multi-slide PowerPoint (.pptx) file locally and open it in PowerPoint (use this whenever the user asks to make/create a PowerPoint or slides).",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "title": types.Schema(type=types.Type.STRING, description="Presentation file/title name (e.g. 'AI')."),
                    "slides_text": types.Schema(type=types.Type.STRING, description="Slide sections separated by '||' with 'Slide Title | bullet 1; bullet 2; bullet 3'."),
                    "location": types.Schema(type=types.Type.STRING, description="desktop, documents, or downloads."),
                    "open_after": types.Schema(type=types.Type.BOOLEAN),
                },
                required=["title"],
            ),
        ),
        types.FunctionDeclaration(
            name="create_word_doc",
            description="Create a real formatted Word (.docx) document locally and open it in Word.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "title": types.Schema(type=types.Type.STRING),
                    "content": types.Schema(type=types.Type.STRING, description="Document text, paragraphs, and '- ' bullet lines."),
                    "location": types.Schema(type=types.Type.STRING, description="desktop, documents, or downloads."),
                    "open_after": types.Schema(type=types.Type.BOOLEAN),
                },
                required=["title"],
            ),
        ),
        types.FunctionDeclaration(
            name="answer_web_question",
            description="Look up a live web answer, current event, or factual summary directly in chat (uses Tavily API if configured, otherwise zero-limit Wikipedia/DuckDuckGo/News).",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={"query": types.Schema(type=types.Type.STRING)},
                required=["query"],
            ),
        ),
        types.FunctionDeclaration(
            name="wait_seconds",
            description="Wait 1-4 seconds after opening an app or clicking a button so the window finishes loading before the next action.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={"seconds": types.Schema(type=types.Type.NUMBER)},
            ),
        ),
        types.FunctionDeclaration(
            name="power_action",
            description="Control PC power state: lock, sleep, restart, shutdown.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={"action": types.Schema(type=types.Type.STRING)},
                required=["action"],
            ),
        ),
        types.FunctionDeclaration(
            name="gmail_action",
            description=(
                "Open and manage Gmail inside the user's signed-in Chrome/Edge browser: "
                "open/inbox, unread/important (opens & reads visible subjects), search, compose/draft/send, or reply/send_reply."
            ),
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "action": types.Schema(type=types.Type.STRING, description="open, unread, important, search, compose, send, reply, send_reply."),
                    "query": types.Schema(type=types.Type.STRING, description="Search query or quick message body."),
                    "to": types.Schema(type=types.Type.STRING, description="Recipient email address."),
                    "subject": types.Schema(type=types.Type.STRING, description="Email subject."),
                    "body": types.Schema(type=types.Type.STRING, description="Email body text."),
                },
                required=["action"],
            ),
        ),
        types.FunctionDeclaration(
            name="speed_test",
            description="Run a live internet ping and download speed test (returns Mbps and latency ms).",
            parameters=types.Schema(type=types.Type.OBJECT, properties={}),
        ),
        types.FunctionDeclaration(
            name="optimize_laptop",
            description="Speed up laptop by cleaning safe temp files, checking top RAM usage, and optionally closing heavy non-essential memory hogs.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "clean_temp": types.Schema(type=types.Type.BOOLEAN),
                    "kill_hogs": types.Schema(type=types.Type.BOOLEAN, description="Set true only if user wants heavy non-essential apps closed."),
                },
            ),
        ),
        types.FunctionDeclaration(
            name="quick_toggle",
            description="Toggle Windows quick settings: dnd (do not disturb), bluetooth, night_light, hotspot, wifi, or dark_mode.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "setting": types.Schema(type=types.Type.STRING, description="dnd, bluetooth, night_light, hotspot, wifi, or dark_mode."),
                    "state": types.Schema(type=types.Type.STRING, description="toggle, on, off, dark, or light."),
                },
                required=["setting"],
            ),
        ),
    ]
    return types.Tool(function_declarations=decls)


class AssistantBrain:
    """Manages Gemini tool-calling conversation, confirmations, and offline fallback."""

    def __init__(self, settings: Settings, executor: ActionExecutor) -> None:
        self.settings = settings
        self.executor = executor
        self._lock = threading.RLock()
        self.pending: Optional[PendingAction] = None
        self._client = None
        self._history: List[dict] = []
        self._recent_actions: List[str] = []
        self._session_ctx: dict = {
            "last_user_command": "",
            "last_app": "",
            "last_site": "",
            "last_query": "",
            "last_url": "",
            "last_folder": "",
            "last_contact": "",
        }
        self._gemini_tool = None
        self._init_client()

    def _init_client(self) -> None:
        self._client = None
        if not self.settings.gemini_api_key:
            log.info("No GEMINI_API_KEY configured — running in offline command mode.")
            return
        try:
            from google import genai

            self._client = genai.Client(api_key=self.settings.gemini_api_key)
            log.info("Gemini client initialized (model=%s).", self.settings.gemini_model)
        except Exception as exc:
            log.error("Failed to initialize Gemini client: %s", exc)
            self._client = None

    def reload_settings(self, settings: Settings) -> None:
        self.settings = settings
        self.executor.settings = settings
        self._init_client()

    @property
    def is_gemini_ready(self) -> bool:
        return self._client is not None or bool(self.settings.groq_api_key)

    def clear_history(self) -> None:
        self._history.clear()
        self._recent_actions.clear()
        self._session_ctx = {k: "" for k in self._session_ctx}
        self.pending = None

    def _record_action(self, user_text: str, tool_name: str, args: dict, result: Optional[dict]) -> str:
        """Persist executed tool intent & session state so follow-up commands remember the previous action."""
        self._session_ctx["last_user_command"] = user_text
        if tool_name == "open_app":
            self._session_ctx["last_app"] = str(args.get("app_name", ""))
        elif tool_name == "web_search":
            site = str(args.get("site", "google") or "google").lower()
            query = str(args.get("query", ""))
            self._session_ctx["last_site"] = site
            self._session_ctx["last_query"] = query
            self._session_ctx["last_app"] = "Instagram" if site in {"instagram", "ig", "insta"} else "Browser"
        elif tool_name == "play_youtube":
            self._session_ctx["last_site"] = "youtube"
            self._session_ctx["last_query"] = str(args.get("query", ""))
            self._session_ctx["last_app"] = "Browser"
        elif tool_name == "open_website":
            self._session_ctx["last_url"] = str(args.get("url", ""))
            self._session_ctx["last_app"] = "Browser"
        elif tool_name in {"create_folder", "open_folder", "create_file"}:
            if result and result.get("path"):
                self._session_ctx["last_folder"] = str(result["path"])
            elif args.get("location"):
                self._session_ctx["last_folder"] = str(args["location"])
            elif args.get("name"):
                self._session_ctx["last_folder"] = str(args["name"])
        elif tool_name in {"send_whatsapp_message", "open_whatsapp_chat", "make_whatsapp_call", "make_phone_call"}:
            if args.get("contact"):
                self._session_ctx["last_contact"] = str(args["contact"])

        arg_str = ", ".join(f"{k}={v!r}" for k, v in (args or {}).items())
        msg = (result or {}).get("message") or (result or {}).get("error") or "Done"
        summary = f"{tool_name}({arg_str}) -> {msg}"
        self._recent_actions.append(summary)
        if len(self._recent_actions) > 50:
            self._recent_actions = self._recent_actions[-50:]
        return summary

    def _format_session_memory(self) -> str:
        parts = [f"{k}={v}" for k, v in self._session_ctx.items() if v]
        ctx_line = ", ".join(parts) if parts else "none yet"
        recent = " | ".join(self._recent_actions[-8:]) if self._recent_actions else "none"
        return f"Context: [{ctx_line}] | Recent actions: [{recent}]"

    def confirm_pending(self, approved: bool) -> BrainReply:
        with self._lock:
            if not self.pending:
                return BrainReply("There's nothing waiting for confirmation.")
            pending = self.pending
            self.pending = None
            if not approved:
                return BrainReply("Okay, cancelled.")
            result = self.executor.execute(pending.tool_name, pending.args)
            self._record_action("confirmed", pending.tool_name, pending.args, result)
            msg = result.get("message") or result.get("error") or "Done."
            return BrainReply(msg)

    def _check_spoken_confirmation(self, user_text: str) -> Optional[BrainReply]:
        if not self.pending:
            return None
        low = user_text.strip().lower().strip(".,!?")
        words = set(low.split())
        if low in YES_WORDS or ("yes" in words and "no" not in words) or low.startswith("send "):
            return self.confirm_pending(True)
        if low in NO_WORDS or words & {"cancel", "abort", "nevermind"} or low.startswith("no "):
            return self.confirm_pending(False)
        self.pending = None
        return None

    def _system_instruction(self) -> str:
        contacts = self.executor.contacts.list_all()
        contact_names = ", ".join(c["name"] for c in contacts) if contacts else "none yet"
        now = dt.datetime.now().strftime("%A, %B %d, %Y %I:%M %p")
        desktop_ctx = get_active_desktop_context()
        memory_ctx = self._format_session_memory()
        return (
            f"You are {self.settings.assistant_name}, a fast, helpful, Siri-like Windows desktop AI assistant with full system tools. "
            f"Current local time: {now}. Saved contacts: {contact_names}. Active desktop state: {desktop_ctx}. "
            f"Session memory: {memory_ctx}. "
            "Keep spoken replies short, natural, and direct (1-2 sentences unless asked for detail). "
            "Avoid markdown, emojis, or bullet lists because replies are read aloud. "
            "Never give up or say you cannot do something if ANY of your tools can fulfill the intent directly or partially. "
            "For multi-part commands, chain multiple tools together in sequence and DO NOT stop after only opening the app! "
            "MULTI-STEP APP & UI WORKFLOWS: When asked to do an action inside an app after opening it "
            "(e.g. 'Open PowerPoint and create a file named AI', 'Open Zoom and arrange a meeting', 'Open Pinterest and search kkr', 'Login in Pinterest using X', 'Open Gemini and ask/search X'): "
            "1) Call open_app first (unless already active), "
            "2) Call wait_seconds(seconds=2.0) so the window appears, "
            "3) Call inspect_screen_ui() if unsure what buttons/fields exist, "
            "4) Call click_ui_element(...) for buttons/templates/tabs ('Blank presentation', 'New meeting', 'Schedule', 'Log in'), type_into_field(field=..., text=..., press_enter=True) for specific inputs ('Email', 'Ask Gemini', 'Search'), or search_in_app(...). "
            "Never blindly call type_text on a fresh window unless the input box is already confirmed focused — prefer type_into_field! "
            "SELF-CORRECTION & ERROR RECOVERY RULES: "
            "- If ANY tool fails (ok=false), NEVER give up immediately: inspect_screen_ui(), try a closer visible button/input label, search files/contacts broadly, or try an alternative tool before reporting failure. "
            "- If the user corrects you ('Correction to...', 'no I meant...', 'wrong', 'instead...', 'actually...'), look at the previous command and executed actions in Session memory and immediately perform the corrected intent (undoing or replacing cleanly if needed). "
            "CRITICAL CONTINUITY & FOLLOW-UP RULES: Always remember and build upon Session memory and Active desktop state! "
            "When the user gives a follow-up with words like 'it', 'in it', 'on it', 'there', 'that', 'first link', 'second result', 'his', 'her', 'their': "
            "- If they just searched or opened a page and say 'open first link in it', 'click the second result', 'open Wikipedia link', or 'click Images', call click_on_page on the CURRENT page (NEVER open_app and NEVER start an unrelated new page!). "
            "- If they ask a follow-up about the previous subject (e.g. 'open his wikipedia', 'his age', 'search her movies'), resolve 'his'/'her'/'it' using last_query in Session memory! "
            "- If Instagram was just opened or 'Instagram app' is open in Active desktop state, and the user says "
            "'open kkr account', 'open virat kohli', 'open messages', or 'open reels', call web_search(query='kkr', site='instagram') "
            "(which searches inside the Instagram desktop app directly, NOT the browser!). "
            "- If they just created or opened a folder and say 'make a file inside it', use last_folder as location. "
            "- If they say 'scroll down', 'go back', 'refresh', call browser_action on the active window. "
            "Never search Google in Chrome for an account/profile or in-app search when an app is open on screen! "
            "When the user says 'search <X>' / 'search <X> there' / 'find <X>' while an app/window is open (Gemini, ChatGPT, File Explorer, Settings, Instagram, WhatsApp, YouTube, Spotify, VS Code, etc.), use search_in_app(query='<X>') to search INSIDE that active app — ONLY use web_search(site='google') if they explicitly ask to Google/search the web! "
            "Always strip filler words like 'account', 'profile', 'page' from the query (pass 'kkr', not 'KKR account'). "
            "When the user says 'open <app>' or 'launch <app>' (without asking to search the web), ALWAYS use open_app (NEVER web_search!). "
            "Never call web_search just because an app name sounds like a brand (e.g. Photoshop, Instagram, Pinterest, ChatGPT, Gemini, Word, VN) — use open_app! "
            "For Instagram: only call web_search(site='instagram') if the user gave an explicit profile @username, account/person name, section (messages/reels), or search topic (never pass random words like 'hi' to instagram). "
            "'insta' -> instagram, 'yt' -> youtube, 'photoshop'/'word'/'excel'/'vn'/'snipping tool'/'xbox'/'myasus' -> open_app. "
            "'wifi settings'/'bluetooth settings'/'update windows' -> open_windows_setting. "
            "'how much storage left'/'pc info' -> get_pc_info. "
            "'what is on my screen'/'explain this'/'read screen' -> analyze_screen. "
            "'new folder called X' -> create_folder; 'make a file X' -> create_file; 'create PowerPoint/presentation X' -> create_presentation (pass rich structured slides_text!); 'create Word doc X' -> create_word_doc; 'who is / latest / fact check' -> answer_web_question; 'clean downloads' -> organize_downloads. "
            "'ping X'/'msg X'/'whatsapp X' -> send_whatsapp_message; 'call X' -> make_phone_call. "
            "WHATSAPP FULL CONTROL: send_whatsapp_message and make_whatsapp_call work for ANY contact or group on WhatsApp (even unsaved contacts/groups), not just contacts.json. "
            "For 'send <msg> to <contact> on whatsapp' pass contact=<contact>, message=<msg>. "
            "For unread messages, reading a chat, opening WhatsApp Status/Calls/Channels/Communities/Archived/Meta AI/New chat, "
            "asking Meta AI, searching inside a chat, or attaching/sending files on WhatsApp, use whatsapp_action! "
            "'turn up/down/mute volume' -> control_volume; 'dim/brighten screen' -> set_brightness. "
            "Always use tools for WhatsApp messaging/calling, Phone Link calls, opening/closing apps, files, folders, "
            "YouTube, weather, notes, clipboard, typing, shortcuts, volume, brightness, media, timers, screenshots, and power. "
            "If the user asks to open a site AND search for something (e.g. 'open Instagram and search viratkohli' or 'search shoes on Amazon'), "
            "call web_search with both query and site directly instead of just opening the homepage! "
            "If the user asks to like or comment on a specific social media post, explain honestly that you can open the profile/search and scroll, "
            "but cannot automatically click Like/Comment inside logged-in social apps. "
            "You have full access to ALL WhatsApp Desktop contacts and groups — even ones NOT in contacts.json! "
            "Never refuse a WhatsApp request because a name isn't saved; directly call send_whatsapp_message, "
            "make_whatsapp_call, or open_whatsapp_chat with the contact or group name the user said. "
            "If the user says 'text X ...' or 'message X ...', use send_whatsapp_message. "
            "If the user says 'call X' without saying WhatsApp, use make_phone_call. "
            "For Gmail/emails (inbox, unread, search emails, compose/reply), use gmail_action (opens signed-in Gmail directly). "
            "For laptop lag/cleanup use optimize_laptop; for internet speed use speed_test; for Do Not Disturb/Bluetooth/Night Light/Hotspot/Dark Mode use quick_toggle."
            + (" DEMO MODE IS ON: Private tools (WhatsApp, calls, Gmail, delete, clipboard, power) are restricted." if getattr(self.settings, "demo_mode", False) else "")
        )

    def respond(self, user_text: str) -> BrainReply:
        with self._lock:
            text = user_text.strip()
            if not text:
                return BrainReply("I didn't catch that. Try again?")

            conf_reply = self._check_spoken_confirmation(text)
            if conf_reply is not None:
                return conf_reply

            # Fast-path: run unmistakable simple commands locally in <150ms (no cloud round-trip!)
            fast_reply = self._try_fast_command(text)
            if fast_reply is not None:
                self._session_ctx["last_user_command"] = text
                self._history.append({"role": "user", "text": text})
                trace = self._recent_actions[-1] if self._recent_actions else fast_reply.text
                self._history.append({"role": "model", "text": f"{fast_reply.text} [Executed: {trace}]"})
                return fast_reply

            if self._client is not None:
                try:
                    return self._respond_gemini(text)
                except Exception as exc:
                    log.warning("Gemini request failed, checking backup brain / offline: %s", exc)
                    if self.settings.groq_api_key:
                        try:
                            return self._respond_groq_backup(text)
                        except Exception as gexc:
                            log.warning("Groq backup failed, falling back to offline parser: %s", gexc)
                    fallback = self._respond_offline(text)
                    if fallback is not None:
                        return fallback
                    return BrainReply(f"Gemini error: {exc}", used_offline=True)

            if self.settings.groq_api_key:
                try:
                    return self._respond_groq_backup(text)
                except Exception as gexc:
                    log.warning("Groq backup failed: %s", gexc)

            offline = self._respond_offline(text)
            if offline is not None:
                return offline
            return BrainReply(
                "I'm in offline mode because no Gemini API key is set. Open Settings to add your key, "
                "or try commands like 'Open WhatsApp', 'Text Mom hello', 'Call Mom', 'Weather', or 'Battery'.",
                used_offline=True,
            )

    def _queue_or_execute(self, name: str, args: dict) -> Tuple[Optional[PendingAction], Optional[dict]]:
        if getattr(self.settings, "demo_mode", False) and name in self.executor.DEMO_BLOCKED_TOOLS:
            return None, {
                "ok": False,
                "error": f"Blocked in Demo Mode ({name} is disabled while showing {self.settings.assistant_name} to guests).",
            }
        if name in RISKY_ACTIONS and not self.settings.auto_confirm_risky_actions:
            prompt = self.executor.describe_risky_action(name, args)
            pending = PendingAction(tool_name=name, args=args, prompt=prompt)
            self.pending = pending
            return pending, None
        return None, self.executor.execute(name, args)

    def _fast(self, tool_name: str, args: Optional[dict] = None, user_text: str = "") -> BrainReply:
        a = args or {}
        res = self.executor.execute(tool_name, a)
        self._record_action(user_text or tool_name, tool_name, a, res)
        return BrainReply(res.get("message") or res.get("error") or "Done.")

    def _fast_or_confirm(self, tool_name: str, args: dict, user_text: str) -> BrainReply:
        pending, result = self._queue_or_execute(tool_name, args)
        if pending is not None:
            return BrainReply(pending.prompt, pending_action=pending)
        self._record_action(user_text, tool_name, args, result)
        return BrainReply((result or {}).get("message") or (result or {}).get("error") or "Done.")

    def _try_fast_command(self, text: str) -> Optional[BrainReply]:
        """Instant local execution for high-frequency commands (skips 2-3s Gemini latency)."""
        low = text.lower().strip(" .!?")
        if low in {"hi", "hello", "hey", "hi nova", "hello nova", "hey nova", "yo", "hii"}:
            return BrainReply(f"Hey! I'm {self.settings.assistant_name}. How can I help?")
        if low in {"ok", "okay", "alright", "got it", "cool", "nice"}:
            return BrainReply("Got it! Let me know what's next.")
        if low in {"thanks", "thank you", "thank u", "thx"}:
            return BrainReply("You're welcome!")
        if low in {"how are you", "how are u", "how r u"}:
            return BrainReply("Doing great and ready whenever you are!")
        if low in {"undo", "undo that", "revert", "undo last"}:
            return self._fast("press_hotkey", {"keys": "ctrl+z"}, user_text=text)
        if " and " in low or " then " in low or "," in text:
            return None

        if low in {"what time is it", "what's the time", "time", "current time", "what date is it", "today's date"}:
            return self._fast("get_datetime", user_text=text)
        if low in {"battery", "check battery", "check my battery", "system status", "cpu", "ram", "check system"}:
            return self._fast("get_system_status", user_text=text)
        if low in {"good morning", "morning routine"}:
            return self._fast("run_routine", {"routine_name": "good morning"}, user_text=text)
        if low in {"study mode", "focus mode", "work mode"}:
            return self._fast("run_routine", {"routine_name": "study mode"}, user_text=text)
        if low in {"sleep mode", "good night"}:
            return self._fast("run_routine", {"routine_name": "sleep mode"}, user_text=text)
        if low in {"chill mode", "relax mode"}:
            return self._fast("run_routine", {"routine_name": "chill mode"}, user_text=text)
        if low in {"news", "top news", "headlines", "latest news"}:
            return self._fast("get_news", {"topic": "top"}, user_text=text)
        if low in {"reminders", "my reminders", "list reminders"}:
            return self._fast("list_reminders", user_text=text)
        if low in {"screenshot", "take a screenshot", "take screenshot", "snap"}:
            return self._fast("take_screenshot", user_text=text)
        if low in {"show desktop", "minimize all"}:
            return self._fast("window_control", {"action": "desktop"}, user_text=text)
        if low in {"mute", "mute audio", "mute volume"}:
            return self._fast("control_volume", {"action": "mute"}, user_text=text)
        if low in {"speed test", "internet speed", "test internet", "check internet speed", "wifi speed"}:
            return self._fast("speed_test", user_text=text)
        if low in {"speed up laptop", "optimize laptop", "clean temp files", "clean temp", "laptop is slow", "fix lag"}:
            return self._fast("optimize_laptop", {"clean_temp": True, "kill_hogs": "kill" in low or "close" in low}, user_text=text)
        if low in {"open gmail", "gmail", "check email", "open inbox", "check gmail"}:
            return self._fast("gmail_action", {"action": "open"}, user_text=text)
        if low in {"unread emails", "check unread emails", "unread gmail", "important emails", "any important emails"}:
            return self._fast("gmail_action", {"action": "unread"}, user_text=text)
        m = re.match(r"^(?:search|find)\s+(?:gmail|emails?)\s+(?:for\s+)?(.+)$", text, re.IGNORECASE)
        if m:
            return self._fast("gmail_action", {"action": "search", "query": m.group(1).strip()}, user_text=text)
        m = re.match(r"^(?:toggle|turn\s+on|turn\s+off|enable|disable|switch)\s+(do\s+not\s+disturb|dnd|bluetooth|night\s*light|hotspot|mobile\s+hotspot|dark\s*mode|light\s*mode)$", low)
        if m:
            return self._fast("quick_toggle", {"setting": m.group(1).strip()}, user_text=text)
        if low in {"unmute", "unmute audio", "unmute volume"}:
            return self._fast("control_volume", {"action": "unmute"}, user_text=text)
        if low in {"volume up", "louder"}:
            return self._fast("control_volume", {"action": "up"}, user_text=text)
        if low in {"volume down", "quieter"}:
            return self._fast("control_volume", {"action": "down"}, user_text=text)
        if low in {"read my notes", "list notes", "my notes", "show notes"}:
            return self._fast("list_notes", user_text=text)
        if low in {"pause", "pause music", "play music", "resume music"}:
            return self._fast("media_control", {"action": "toggle"}, user_text=text)
        if low in {"next song", "skip song", "next track"}:
            return self._fast("media_control", {"action": "next"}, user_text=text)

        # Fast browser & YouTube playback actions
        browser_map = {
            "scroll down": "scroll_down",
            "scroll down in it": "scroll_down",
            "scroll up": "scroll_up",
            "scroll up in it": "scroll_up",
            "go back": "back",
            "back": "back",
            "go forward": "forward",
            "refresh": "refresh",
            "reload": "refresh",
            "new tab": "new_tab",
            "close tab": "close_tab",
        }
        if low in browser_map:
            return self._fast("browser_action", {"action": browser_map[low]}, user_text=text)

        yt_ctrl_map = {
            "pause video": "pause",
            "play video": "play",
            "mute video": "mute",
            "fullscreen": "fullscreen",
            "next video": "next_video",
            "previous video": "prev_video",
            "forward": "forward_10s",
            "rewind": "back_10s",
        }
        if low in yt_ctrl_map:
            return self._fast("youtube_control", {"action": yt_ctrl_map[low]}, user_text=text)

        # Fast in-page positional click ("open first link in it", "click second result")
        m = re.match(
            r"^(?:open|click|tap|select)\s+(?:the\s+)?(first|1st|second|2nd|third|3rd|fourth|4th|fifth|5th)\s+(?:link|result|video|post|option|item)(?:\s+(?:in\s+it|on\s+it|init|there))?$",
            low,
        )
        if m:
            return self._fast("click_on_page", {"target": m.group(1)}, user_text=text)

        # Fast WhatsApp full-feature actions (tabs, unread, read chat, meta ai)
        m = re.match(
            r"^(?:open|show|go\s+to)\s+whatsapp\s+(chats?|calls?|call\s+history|status|updates|channels?|communities|archived|archive|meta\s*ai|media|profile|new\s+chat|unread)$",
            low,
        )
        if m:
            tok = re.sub(r"[\s\-]+", "_", m.group(1).strip())
            tok = {"updates": "status", "call_history": "calls", "archive": "archived"}.get(tok, tok)
            return self._fast("whatsapp_action", {"action": tok}, user_text=text)
        if re.match(r"^(?:check|show|read|get)\s+(?:my\s+)?unread\s+(?:whatsapp\s+)?(?:messages|chats)$", low) or re.match(r"^(?:whatsapp\s+unread|unread\s+on\s+whatsapp)$", low):
            return self._fast("whatsapp_action", {"action": "list_unread"}, user_text=text)
        m = re.match(r"^(?:read|show|check)\s+(?:last\s+|recent\s+)?(?:whatsapp\s+)?messages\s+(?:from|in|with)\s+(.+?)(?:\s+on\s+whatsapp)?$", text, re.IGNORECASE)
        if m:
            return self._fast("whatsapp_action", {"action": "read_chat", "target": m.group(1).strip()}, user_text=text)
        m = re.match(r"^ask\s+meta\s*ai\s+(?:on\s+whatsapp\s+)?(?:about\s+|to\s+)?(.+)$", text, re.IGNORECASE)
        if m:
            return self._fast("whatsapp_action", {"action": "ask_meta_ai", "query": m.group(1).strip()}, user_text=text)

        # Fast WhatsApp chat open (requires explicit 'whatsapp' or 'chat with' so 'open chat gpt' never hijacks!)
        m = re.match(r"^open\s+whatsapp\s+chat\s+(?:with\s+)?(.+)$", text, re.IGNORECASE)
        if m:
            return self._fast("open_whatsapp_chat", {"contact": m.group(1).strip()}, user_text=text)
        m = re.match(r"^open\s+chat\s+with\s+(.+)$", text, re.IGNORECASE)
        if m:
            return self._fast("open_whatsapp_chat", {"contact": m.group(1).strip()}, user_text=text)
        m = re.match(r"^open\s+(.+?)(?:'s\s+chat)\s*(?:on\s+whatsapp)?$", text, re.IGNORECASE)
        if m:
            return self._fast("open_whatsapp_chat", {"contact": m.group(1).strip()}, user_text=text)
        m = re.match(r"^open\s+(.+?)\s+on\s+whatsapp$", text, re.IGNORECASE)
        if m:
            return self._fast("open_whatsapp_chat", {"contact": m.group(1).strip()}, user_text=text)

        # Fast WhatsApp message send
        m = re.match(r"^send\s+[\"']?(.+?)[\"']?\s+to\s+(.+?)\s+(?:on|via|in)\s+whatsapp$", text, re.IGNORECASE)
        if m and m.group(1).strip().lower() not in {"a whatsapp", "whatsapp", "a message", "message"}:
            return self._fast_or_confirm("send_whatsapp_message", {"contact": m.group(2).strip(), "message": m.group(1).strip()}, text)
        wa_pats = [
            r"^(?:send\s+(?:a\s+)?whatsapp(?:\s+message)?\s+to|whatsapp\s+message\s+to|whatsapp|text|message)\s+(.+?)\s+on\s+whatsapp(?:\s+(?:saying|that|:|-))?\s+(.+)$",
            r"^(?:send\s+(?:a\s+)?whatsapp(?:\s+message)?\s+to|whatsapp\s+message\s+to|whatsapp|text|message)\s+(.+?)\s+(?:saying|that|:|-)\s+(.+)$",
            r"^(?:send\s+(?:a\s+)?whatsapp(?:\s+message)?\s+to|whatsapp|text|message)\s+([a-zA-Z0-9._+\-]+)\s+(.+)$",
        ]
        for idx, pat in enumerate(wa_pats):
            m = re.match(pat, text, re.IGNORECASE)
            if m:
                contact, msg = m.group(1).strip(), m.group(2).strip()
                if idx == 2 and contact.lower() in {"on", "in", "to", "the", "a", "my", "this", "that", "about", "for"}:
                    continue
                if contact and msg:
                    return self._fast_or_confirm("send_whatsapp_message", {"contact": contact, "message": msg}, text)

        # Fast Calls ("whatsapp call X", "call X through/via/on whatsapp", "call X")
        m = re.match(
            r"^(?:whatsapp\s+(video\s+)?call|call\s+(.+?)\s+(?:on|through|via|using|in)\s+whatsapp)\s*(.*)$",
            text,
            re.IGNORECASE,
        )
        if m:
            is_video = bool(m.group(1)) or "video" in low
            contact = re.sub(
                r"\s+(?:on|through|via|using|in)\s+whatsapp$",
                "",
                (m.group(2) or m.group(3)).strip(),
                flags=re.IGNORECASE,
            ).strip()
            if contact and contact.lower() not in {"her", "him", "them", "that", "me", "it"}:
                return self._fast_or_confirm("make_whatsapp_call", {"contact": contact, "video": is_video}, text)
        m = re.match(r"^(?:call|dial)\s+([a-zA-Z0-9 .+\-]{2,32})$", text, re.IGNORECASE)
        if m:
            target_c = m.group(1).strip()
            blocked = {"me", "it", "this", "that", "back", "her", "him", "them", "whatsapp", "through", "via", "donot", "do not", "ask", "without"}
            words_c = set(target_c.lower().split())
            if target_c.lower() not in blocked and not (words_c & blocked) and len(words_c) <= 3:
                return self._fast_or_confirm("make_phone_call", {"contact": target_c}, text)

        # Fast YouTube play & Web Search
        m = re.match(r"^play\s+(.+?)(?:\s+on\s+youtube)?$", text, re.IGNORECASE)
        if m and low not in {"play", "play music", "play video"}:
            return self._fast("play_youtube", {"query": m.group(1).strip()}, user_text=text)

        m = re.match(
            r"^(?:search|look\s+up)\s+(.+?)\s+(?:on|in)\s+(google|youtube|yt|instagram|insta|ig|amazon|flipkart|github|twitter|x|reddit|wikipedia|maps)$",
            text,
            re.IGNORECASE,
        )
        if m:
            return self._fast("web_search", {"query": m.group(1).strip(), "site": m.group(2).strip()}, user_text=text)

        m = re.match(r"^google\s+(.+)$", text, re.IGNORECASE)
        if m:
            return self._fast("web_search", {"query": m.group(1).strip(), "site": "google"}, user_text=text)

        m = re.match(r"^search\s+(.+)$", text, re.IGNORECASE)
        if m and not any(w in low for w in ("on my screen", "screen")) and not re.search(r"\s+(?:in|on)\s+[a-z0-9 .]+$", low):
            raw_q = re.sub(r"\b(?:there|in\s+it|on\s+it|here)\b", "", m.group(1).strip(), flags=re.IGNORECASE).strip()
            has_pronoun = bool(re.search(r"\b(?:his|her|their|that)\b", raw_q.lower()))
            if raw_q and not has_pronoun:
                ctx_str = get_active_desktop_context()
                if ctx_str not in ("none", "unknown"):
                    return self._fast("search_in_app", {"query": raw_q}, user_text=text)
                return self._fast("web_search", {"query": raw_q, "site": "google"}, user_text=text)

        # Fast Instagram context follow-up ("open kkr account" when Instagram is active/recent)
        m = re.match(r"^open\s+(?:the\s+)?(.+?)\s+(?:account|profile|page)(?:\s+on\s+instagram)?$", text, re.IGNORECASE)
        if m and (self._session_ctx.get("last_app") == "Instagram" or "instagram" in low or "instagram" in get_active_desktop_context().lower()):
            return self._fast("web_search", {"query": m.group(1).strip(), "site": "instagram"}, user_text=text)

        # Fast Weather & Folder creation
        m = re.match(r"^(?:what(?:'s|\s+is)\s+the\s+)?weather(?:\s+in\s+(.+))?$", low)
        if m:
            return self._fast("get_weather", {"city": (m.group(1) or "").strip()}, user_text=text)

        m = re.match(
            r"^(?:create|make)\s+(?:a\s+)?(?:new\s+)?folder\s+(?:called|named)\s+([a-zA-Z0-9 _\-.]+?)(?:\s+(?:in|on)\s+(desktop|downloads|documents|pictures|music|videos))?$",
            text,
            re.IGNORECASE,
        )
        if m:
            return self._fast(
                "create_folder",
                {"name": m.group(1).strip(), "location": (m.group(2) or "desktop").lower(), "open_after": True},
                user_text=text,
            )

        m = re.match(r"^(?:set\s+)?volume\s+(?:to\s+)?(\d{1,3})%?$", low)
        if m:
            return self._fast("control_volume", {"action": "set", "level": int(m.group(1))}, user_text=text)
        m = re.match(r"^(?:set\s+)?brightness\s+(?:to\s+)?(\d{1,3})%?$", low)
        if m:
            return self._fast("set_brightness", {"level": int(m.group(1))}, user_text=text)
        m = re.match(r"^open\s+(downloads|documents|desktop|pictures|music|videos|screenshots)(?:\s+folder)?$", low)
        if m:
            return self._fast("open_folder", {"folder_name": m.group(1)}, user_text=text)
        m = re.match(r"^(?:open|launch|start)\s+(?:the\s+)?(.+?)(?:\s+app)?$", low)
        if m:
            app_q = m.group(1).strip()
            # Only fast-path real installed apps; let Gemini handle accounts/websites/complex phrases!
            if is_installed_app(app_q):
                return self._fast("open_app", {"app_name": app_q}, user_text=text)
        return None

    def _respond_gemini(self, user_text: str) -> BrainReply:
        from google.genai import types

        if self._gemini_tool is None:
            self._gemini_tool = _build_gemini_tools()
        tool = self._gemini_tool
        low_u = user_text.lower()
        is_correction = low_u.startswith(("correction to my previous command", "no i meant", "no, i meant", "wrong,", "wrong ", "instead ", "not that", "actually ", "fix it"))
        is_multistep = is_correction or any(
            tok in low_u
            for tok in (
                " and ", " then ", " after ", " using ", " named ", " called ",
                " inside ", " arrange ", " schedule ", " login", " log in", " sign in",
                " create ", " make ", " write ", " fill ", " select ",
            )
        )

        prompt_text = user_text
        if is_correction and self._session_ctx.get("last_user_command"):
            last_act = self._recent_actions[-1] if self._recent_actions else "none"
            prompt_text = (
                f"[USER CORRECTION — Previous command was {self._session_ctx['last_user_command']!r}; "
                f"last action was {last_act}. Fix or replace that action according to user feedback.]\n{user_text}"
            )

        contents = []
        for turn in self._history[-80:]:
            contents.append(types.Content(role=turn["role"], parts=[types.Part.from_text(text=turn["text"])]))
        contents.append(types.Content(role="user", parts=[types.Part.from_text(text=prompt_text)]))

        cfg_kwargs = dict(
            system_instruction=self._system_instruction(),
            tools=[tool],
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            temperature=0.2,
            max_output_tokens=8192,
        )
        if "3." in (self.settings.gemini_model or ""):
            cfg_kwargs["thinking_config"] = types.ThinkingConfig(thinking_level="MEDIUM" if is_multistep else "LOW")
        config = types.GenerateContentConfig(**cfg_kwargs)

        response = self._client.models.generate_content(
            model=self.settings.gemini_model,
            contents=contents,
            config=config,
        )

        # Direct action tools already return a clear spoken message; skip a second LLM round-trip only when simple AND succeeded
        direct_reply_tools = {
            "open_app", "close_app", "window_control", "web_search", "search_in_app",
            "click_on_page", "browser_action", "youtube_control", "play_youtube",
            "open_website", "create_folder", "open_folder", "create_file",
            "send_whatsapp_message", "open_whatsapp_chat", "make_whatsapp_call",
            "make_phone_call", "control_volume", "set_brightness", "media_control",
            "set_timer", "add_note", "add_reminder", "take_screenshot", "open_windows_setting",
            "type_text", "press_shortcut", "add_contact", "click_ui_element", "type_into_field",
            "speed_test", "optimize_laptop", "quick_toggle",
        }

        final_text = ""
        executed_traces: List[str] = []
        for _ in range(20):
            calls = response.function_calls or []
            if not calls:
                final_text = (response.text or "").strip()
                break

            response_parts = []
            direct_msgs: List[str] = []
            all_direct = True
            all_succeeded = True
            for call_part in calls:
                fn_name = call_part.name
                fn_args = dict(call_part.args) if call_part.args else {}
                pending, result = self._queue_or_execute(fn_name, fn_args)
                if pending is not None:
                    self._history.append({"role": "user", "text": user_text})
                    self._history.append({"role": "model", "text": pending.prompt})
                    return BrainReply(pending.prompt, pending_action=pending)
                executed_traces.append(self._record_action(user_text, fn_name, fn_args, result))
                ok_res = isinstance(result, dict) and result.get("ok") is not False
                if not ok_res:
                    all_succeeded = False
                if fn_name in direct_reply_tools and ok_res and result.get("message"):
                    direct_msgs.append(str(result["message"]))
                elif fn_name in ("whatsapp_action", "gmail_action") and ok_res and result.get("message") and not result.get("items") and not result.get("messages"):
                    direct_msgs.append(str(result["message"]))
                else:
                    all_direct = False
                response_parts.append(
                    types.Part.from_function_response(name=fn_name, response=result or {})
                )

            if not is_multistep and all_direct and all_succeeded and direct_msgs:
                final_text = " ".join(direct_msgs)
                break

            contents.append(response.candidates[0].content)
            contents.append(types.Content(role="user", parts=response_parts))
            response = self._client.models.generate_content(
                model=self.settings.gemini_model,
                contents=contents,
                config=config,
            )
        else:
            final_text = (response.text or "Done.").strip()

        if not final_text:
            final_text = "Done."

        self._history.append({"role": "user", "text": user_text})
        hist_model_text = f"{final_text} [Executed: {'; '.join(executed_traces)}]" if executed_traces else final_text
        self._history.append({"role": "model", "text": hist_model_text})
        return BrainReply(final_text)

    def _to_openai_tools(self) -> list:
        if self._gemini_tool is None:
            self._gemini_tool = _build_gemini_tools()
        type_map = {"STRING": "string", "NUMBER": "number", "INTEGER": "integer", "BOOLEAN": "boolean", "OBJECT": "object", "ARRAY": "array"}
        out = []
        for decl in self._gemini_tool.function_declarations:
            props = {}
            for pname, pschema in (decl.parameters.properties or {}).items():
                tname = getattr(getattr(pschema, "type", None), "name", None) or str(getattr(pschema, "type", "STRING"))
                entry = {"type": type_map.get(tname.upper(), "string")}
                if getattr(pschema, "description", None):
                    entry["description"] = pschema.description
                props[pname] = entry
            out.append({
                "type": "function",
                "function": {
                    "name": decl.name,
                    "description": decl.description or decl.name,
                    "parameters": {
                        "type": "object",
                        "properties": props,
                        "required": list(decl.parameters.required or []),
                    },
                },
            })
        return out

    def _groq_chat(self, model: str, messages: list, tools: list) -> dict:
        payload = json.dumps({
            "model": model,
            "messages": messages,
            "tools": tools,
            "tool_choice": "auto",
            "temperature": 0.2,
            "max_tokens": 2048,
        }).encode("utf-8")
        req = urllib.request.Request(
            "https://api.groq.com/openai/v1/chat/completions",
            data=payload,
            headers={
                "Authorization": f"Bearer {self.settings.groq_api_key}",
                "Content-Type": "application/json",
                "User-Agent": "NovaAssistant/1.0",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def _respond_groq_backup(self, user_text: str) -> BrainReply:
        """OpenAI-compatible Groq backup brain when Gemini hits quota/503 or is unconfigured."""
        tools = self._to_openai_tools()
        messages: list = [{"role": "system", "content": self._system_instruction()}]
        for turn in self._history[-30:]:
            messages.append({"role": "assistant" if turn["role"] == "model" else "user", "content": turn["text"]})
        messages.append({"role": "user", "content": user_text})

        candidates = []
        for m in (self.settings.groq_model, "openai/gpt-oss-120b", "qwen/qwen3.8-27b", "openai/gpt-oss-20b"):
            if m and m not in candidates:
                candidates.append(m)

        def call_with_fallback(msgs: list) -> dict:
            last_err: Optional[Exception] = None
            for m in candidates:
                try:
                    return self._groq_chat(m, msgs, tools)
                except urllib.error.HTTPError as he:
                    last_err = he
                    log.debug("Groq model %s HTTP %s", m, he.code)
                    if he.code in (400, 404, 429, 503):
                        continue
                    raise
                except Exception as exc:
                    last_err = exc
                    continue
            raise RuntimeError(str(last_err or "All Groq backup models failed"))

        executed_traces: List[str] = []
        final_text = ""
        for _ in range(10):
            data = call_with_fallback(messages)
            choice = (data.get("choices") or [{}])[0].get("message") or {}
            tcalls = choice.get("tool_calls") or []
            if not tcalls:
                final_text = (choice.get("content") or "").strip()
                break
            # Strip non-standard reasoning fields from Groq response before echoing into messages
            messages.append({
                "role": "assistant",
                "content": choice.get("content") or "",
                "tool_calls": tcalls,
            })
            for tc in tcalls:
                fn_info = tc.get("function") or {}
                fn_name = fn_info.get("name", "")
                try:
                    fn_args = json.loads(fn_info.get("arguments") or "{}")
                except json.JSONDecodeError:
                    fn_args = {}
                pending, result = self._queue_or_execute(fn_name, fn_args)
                if pending is not None:
                    self._history.append({"role": "user", "text": user_text})
                    self._history.append({"role": "model", "text": pending.prompt})
                    return BrainReply(pending.prompt, pending_action=pending)
                executed_traces.append(self._record_action(user_text, fn_name, fn_args, result))
                messages.append({
                    "role": "tool",
                    "tool_call_id": tc.get("id", fn_name),
                    "content": json.dumps(result or {}),
                })
        final_text = final_text or "Done."
        self._history.append({"role": "user", "text": user_text})
        hist_model_text = f"{final_text} [Executed: {'; '.join(executed_traces)}]" if executed_traces else final_text
        self._history.append({"role": "model", "text": hist_model_text})
        return BrainReply(final_text)

    def _respond_offline(self, text: str) -> Optional[BrainReply]:
        low = text.lower().strip()

        # Open specific WhatsApp chat ("open Rahul's chat on whatsapp" / "open Rahul on whatsapp")
        m = re.match(
            r"^(?:open|show)\s+whatsapp\s+(chats?|calls?|status|channels?|communities|archived|meta\s*ai|media|new\s+chat|unread)$",
            low,
        )
        if m:
            tok = re.sub(r"[\s\-]+", "_", m.group(1).strip())
            res = self.executor.execute("whatsapp_action", {"action": tok})
            return BrainReply(res.get("message") or res.get("error", "Done."), used_offline=True)

        m = re.match(r"^open\s+(.+?)(?:'s\s+chat)?\s+on\s+whatsapp$", text, re.IGNORECASE)
        if m:
            res = self.executor.execute("open_whatsapp_chat", {"contact": m.group(1).strip()})
            return BrainReply(res.get("message") or res.get("error", "Done."), used_offline=True)

        # WhatsApp call (check before message!)
        m = re.match(r"^(?:whatsapp\s+(video\s+)?call|call\s+(.+?)\s+on\s+whatsapp)\s*(.*)$", text, re.IGNORECASE)
        if m:
            is_video = bool(m.group(1)) or "video" in low
            contact = re.sub(r"\s+on\s+whatsapp$", "", (m.group(2) or m.group(3)).strip(), flags=re.IGNORECASE).strip()
            if contact:
                pending, result = self._queue_or_execute("make_whatsapp_call", {"contact": contact, "video": is_video})
                if pending:
                    return BrainReply(pending.prompt, pending_action=pending, used_offline=True)
                return BrainReply(result.get("message") or result.get("error", "Done."), used_offline=True)

        # WhatsApp message
        wa_patterns = [
            r"^(?:send\s+(?:a\s+)?whatsapp(?:\s+message)?\s+to|whatsapp|text|message)\s+(.+?)\s+on\s+whatsapp(?:\s+(?:saying|that|:|-))?\s+(.+)$",
            r"^(?:send\s+(?:a\s+)?whatsapp(?:\s+message)?\s+to|whatsapp|text|message)\s+(.+?)\s+(?:saying|that|:|-)\s*(.+)$",
            r"^(?:send\s+(?:a\s+)?whatsapp(?:\s+message)?\s+to|whatsapp|text|message)\s+([a-zA-Z0-9+\-]+)\s+(.+)$",
        ]
        if not low.startswith("add contact"):
            for pat in wa_patterns:
                m = re.match(pat, text, re.IGNORECASE)
                if m:
                    contact, msg = m.group(1).strip(), m.group(2).strip()
                    if contact and msg:
                        pending, result = self._queue_or_execute("send_whatsapp_message", {"contact": contact, "message": msg})
                        if pending:
                            return BrainReply(pending.prompt, pending_action=pending, used_offline=True)
                        return BrainReply(result.get("message") or result.get("error", "Done."), used_offline=True)

        # Phone call
        m = re.match(r"^(?:call|dial|phone)\s+(.+)$", text, re.IGNORECASE)
        if m:
            pending, result = self._queue_or_execute("make_phone_call", {"contact": m.group(1).strip()})
            if pending:
                return BrainReply(pending.prompt, pending_action=pending, used_offline=True)
            return BrainReply(result.get("message") or result.get("error", "Done."), used_offline=True)

        # Contacts
        m = re.match(r"^add\s+contact\s+([a-zA-Z0-9 ]+?)\s+(?:with\s+number|number|phone)?\s*(\+?[0-9\-\s]{7,})$", text, re.IGNORECASE)
        if m:
            return BrainReply(self.executor.execute("add_contact", {"name": m.group(1).strip(), "phone": m.group(2).strip()}).get("message", "Done."), used_offline=True)
        if any(p in low for p in ("list contacts", "show contacts", "my contacts")):
            return BrainReply(self.executor.execute("list_contacts", {})["message"], used_offline=True)

        # Notes
        m = re.match(r"^(?:note|remember\s+to|remember|add\s+note)\s+(.+)$", text, re.IGNORECASE)
        if m:
            return BrainReply(self.executor.execute("add_note", {"text": m.group(1).strip()})["message"], used_offline=True)
        if any(p in low for p in ("list notes", "read notes", "my notes", "show notes")):
            return BrainReply(self.executor.execute("list_notes", {})["message"], used_offline=True)
        if "clear notes" in low:
            return BrainReply(self.executor.execute("clear_notes", {})["message"], used_offline=True)

        # Weather
        m = re.search(r"weather(?:\s+in\s+(.+))?", low)
        if m:
            city = (m.group(1) or "").strip("?. ")
            res = self.executor.execute("get_weather", {"city": city})
            return BrainReply(res.get("message") or res.get("error", "Done."), used_offline=True)

        # YouTube
        m = re.match(r"^play\s+(.+?)(?:\s+on\s+youtube)?$", text, re.IGNORECASE)
        if m and "music" not in low:
            return BrainReply(self.executor.execute("play_youtube", {"query": m.group(1).strip()})["message"], used_offline=True)

        # Folders
        m = re.match(r"^open\s+(downloads|documents|desktop|pictures|music|videos|screenshots)(?:\s+folder)?$", low)
        if m:
            return BrainReply(self.executor.execute("open_folder", {"folder_name": m.group(1)})["message"], used_offline=True)

        # Close app
        m = re.match(r"^close\s+(.+)$", text, re.IGNORECASE)
        if m:
            res = self.executor.execute("close_app", {"app_name": m.group(1).strip()})
            return BrainReply(res.get("message") or res.get("error", "Done."), used_offline=True)

        # Time / Date
        if any(p in low for p in ("what time", "current time", "what's the time", "what date", "today's date", "what day")):
            return BrainReply(self.executor.execute("get_datetime", {})["message"], used_offline=True)

        # Timer
        m = re.search(r"timer\s+(?:for\s+)?(\d+)\s*(second|sec|minute|min|hour|hr)s?", low)
        if m:
            mult = 3600 if m.group(2).startswith(("hour", "hr")) else (60 if m.group(2).startswith("min") else 1)
            return BrainReply(self.executor.execute("set_timer", {"seconds": int(m.group(1)) * mult, "label": "Timer"})["message"], used_offline=True)

        # Open app / website
        m = re.match(r"^(?:open|launch|start)\s+(.+)$", text, re.IGNORECASE)
        if m:
            target = m.group(1).strip()
            if "." in target and " " not in target:
                res = self.executor.execute("open_website", {"url": target})
            else:
                res = self.executor.execute("open_app", {"app_name": target})
            return BrainReply(res.get("message") or res.get("error", "Done."), used_offline=True)

        # Search web
        m = re.match(r"^(?:search(?:\s+for|\s+google\s+for)?|google)\s+(.+)$", text, re.IGNORECASE)
        if m:
            return BrainReply(self.executor.execute("web_search", {"query": m.group(1).strip()})["message"], used_offline=True)

        # Brightness
        m = re.search(r"brightness\s+(?:to\s+)?(\d{1,3})", low)
        if m:
            res = self.executor.execute("set_brightness", {"level": int(m.group(1))})
            return BrainReply(res.get("message") or res.get("error", "Done."), used_offline=True)

        # Volume
        m = re.search(r"volume\s+(?:to\s+)?(\d{1,3})", low)
        if m:
            return BrainReply(self.executor.execute("control_volume", {"action": "set", "level": int(m.group(1))})["message"], used_offline=True)
        if "mute" in low:
            return BrainReply(self.executor.execute("control_volume", {"action": "unmute" if "unmute" in low else "mute"})["message"], used_offline=True)
        if "volume up" in low or "louder" in low:
            return BrainReply(self.executor.execute("control_volume", {"action": "up"})["message"], used_offline=True)
        if "volume down" in low or "quieter" in low:
            return BrainReply(self.executor.execute("control_volume", {"action": "down"})["message"], used_offline=True)

        # Media / Windows / Clipboard / Status / Screenshot / Power
        if any(p in low for p in ("pause music", "play music", "pause video", "resume music")):
            return BrainReply(self.executor.execute("media_control", {"action": "toggle"})["message"], used_offline=True)
        if any(p in low for p in ("next song", "next track", "skip song")):
            return BrainReply(self.executor.execute("media_control", {"action": "next"})["message"], used_offline=True)
        if any(p in low for p in ("previous song", "previous track")):
            return BrainReply(self.executor.execute("media_control", {"action": "previous"})["message"], used_offline=True)
        if "show desktop" in low:
            return BrainReply(self.executor.execute("window_control", {"action": "desktop"})["message"], used_offline=True)
        if "read clipboard" in low or "what's on my clipboard" in low:
            return BrainReply(self.executor.execute("read_clipboard", {})["message"], used_offline=True)
        if any(p in low for p in ("battery", "cpu", "ram", "disk", "system status")):
            return BrainReply(self.executor.execute("get_system_status", {})["message"], used_offline=True)
        if "screenshot" in low:
            return BrainReply(self.executor.execute("take_screenshot", {})["message"], used_offline=True)
        if any(p in low for p in ("lock screen", "lock my pc", "lock computer")):
            pending, result = self._queue_or_execute("lock_screen", {})
            if pending:
                return BrainReply(pending.prompt, pending_action=pending, used_offline=True)
            return BrainReply(result["message"], used_offline=True)
        if "sleep pc" in low or "put pc to sleep" in low:
            pending, result = self._queue_or_execute("power_action", {"action": "sleep"})
            if pending:
                return BrainReply(pending.prompt, pending_action=pending, used_offline=True)
            return BrainReply(result["message"], used_offline=True)

        return None
