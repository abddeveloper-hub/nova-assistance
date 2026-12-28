"""Entry point for Nova — Siri-style Windows desktop AI assistant.

Uses the modern glassmorphic UI by default. Pass --classic for the older Tkinter window.
"""

import ctypes
import sys
import urllib.request


def _already_running(open_ui_if_foreground: bool) -> bool:
    """Ensure only one Nova server + tunnel instance runs at a time."""
    try:
        mutex = ctypes.windll.kernel32.CreateMutexW(None, False, "Local\\NovaAIAssistantSingleton")
        if ctypes.windll.kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
            if open_ui_if_foreground:
                try:
                    urllib.request.urlopen("http://127.0.0.1:47831/api/laptop_power", data=b'{"active":true,"open_ui":true}', timeout=2)
                except Exception:
                    pass
            return True
        main._mutex = mutex  # keep handle alive for process lifetime
    except Exception:
        pass
    return False


def main() -> None:
    if "--classic" in sys.argv:
        from assistant.ui import NovaApp

        NovaApp().run()
    else:
        open_browser = "--background" not in sys.argv
        if _already_running(open_browser):
            return
        from assistant.web_app import NovaWebApp

        NovaWebApp().run(open_browser=open_browser)


if __name__ == "__main__":
    main()
