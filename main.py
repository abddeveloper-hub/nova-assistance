"""Entry point for Nova — Siri-style Windows desktop AI assistant.

Uses the modern glassmorphic UI by default. Pass --classic for the older Tkinter window.
"""

import sys


def main() -> None:
    if "--classic" in sys.argv:
        from assistant.ui import NovaApp

        NovaApp().run()
    else:
        from assistant.web_app import NovaWebApp

        open_browser = "--background" not in sys.argv and "--standby" not in sys.argv
        standby = "--standby" in sys.argv
        NovaWebApp(standby=standby).run(open_browser=open_browser)


if __name__ == "__main__":
    main()
