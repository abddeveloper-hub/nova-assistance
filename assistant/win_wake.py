"""Native Windows System.Speech wake word & command listener.

Uses Windows' built-in SpeechRecognitionEngine (MS-1033-80-DESK) via PowerShell,
avoiding PortAudio/MME driver errors on Realtek Microphone Arrays.
"""

from __future__ import annotations

import atexit
import os
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Callable, List, Optional

from .logger import get_logger

log = get_logger("nova.win_wake")

SCRIPT_PATH = Path(__file__).resolve().parent / "win_speech.ps1"


class WindowsSpeechEngine:
    """Persistent native Windows speech engine for wake word + dictation."""

    def __init__(
        self,
        wake_words: List[str],
        on_wake: Optional[Callable[[str, float], None]] = None,
        min_confidence: float = 0.78,
    ) -> None:
        self.wake_words = [w.strip().lower() for w in wake_words if w.strip()] or ["hi nova", "hey nova", "nova"]
        self.on_wake = on_wake
        self.min_confidence = min_confidence

        self._proc: Optional[subprocess.Popen] = None
        self._reader_thread: Optional[threading.Thread] = None
        self._ready = threading.Event()
        self._cmd_event = threading.Event()
        self._last_cmd = ""
        self._write_lock = threading.Lock()
        self._cmd_counter = 0
        self._cmd_file: Optional[Path] = None
        self._stopped = False
        self._failed = False
        atexit.register(self.stop)

    @staticmethod
    def _cleanup_orphan_speech_processes() -> None:
        """Terminate any stray win_speech.ps1 PowerShell processes left behind by earlier runs."""
        try:
            import psutil

            for proc in psutil.process_iter(["pid", "name", "cmdline"]):
                name = (proc.info.get("name") or "").lower()
                if "powershell" not in name:
                    continue
                cmd = " ".join(proc.info.get("cmdline") or []).lower()
                if "win_speech.ps1" in cmd:
                    try:
                        proc.kill()
                    except Exception:
                        pass
        except Exception:
            pass

    @property
    def is_available(self) -> bool:
        return not self._failed and self._proc is not None and self._proc.poll() is None

    def start(self, start_mode: str = "WAKE") -> bool:
        if self.is_available:
            self.set_mode(start_mode)
            return True

        self._stopped = False
        self._failed = False
        self._ready.clear()
        self._cleanup_orphan_speech_processes()

        fd, tmp_name = tempfile.mkstemp(prefix="nova_cmd_", suffix=".txt")
        os.close(fd)
        self._cmd_file = Path(tmp_name)

        env = os.environ.copy()
        env["NOVA_WAKE_WORDS"] = "|".join(self.wake_words)
        env["NOVA_START_MODE"] = start_mode
        env["NOVA_MIN_CONF"] = str(self.min_confidence)
        env["NOVA_CMD_FILE"] = str(self._cmd_file)
        env["NOVA_PARENT_PID"] = str(os.getpid())

        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            self._proc = subprocess.Popen(
                [
                    "powershell",
                    "-NoProfile",
                    "-NonInteractive",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(SCRIPT_PATH),
                ],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=env,
                bufsize=1,
                creationflags=creationflags,
            )
        except Exception as exc:
            log.warning("Could not start Windows Speech helper: %s", exc)
            self._failed = True
            return False

        self._reader_thread = threading.Thread(target=self._read_loop, daemon=True)
        self._reader_thread.start()

        threading.Thread(target=self._stderr_loop, daemon=True).start()

        ok = self._ready.wait(timeout=8.0)
        if not ok:
            log.warning("Windows Speech helper did not become ready in time.")
            self._failed = True
            return False

        log.info("Windows Speech wake engine READY (words=%s).", self.wake_words)
        return True

    def _stderr_loop(self) -> None:
        if not self._proc or not self._proc.stderr:
            return
        for line in self._proc.stderr:
            s = line.strip()
            if s:
                log.warning("Windows Speech stderr: %s", s)

    def _read_loop(self) -> None:
        assert self._proc is not None and self._proc.stdout is not None
        for raw in self._proc.stdout:
            line = raw.strip()
            if not line:
                continue
            if line == "READY" or line.startswith("READY:"):
                if line.startswith("READY:"):
                    log.info("Windows Speech loaded wake phrases: [%s]", line[6:])
                self._ready.set()
            elif line.startswith("ACK:"):
                log.info("Windows Speech mode -> %s", line[4:])
            elif line.startswith("HEARD:"):
                log.info("Windows Speech heard low-conf wake candidate: %s", line[6:])
            elif line.startswith("WAKE:"):
                payload = line[5:]
                if "|" in payload:
                    phrase, conf_s = payload.rsplit("|", 1)
                    try:
                        conf = float(conf_s)
                    except ValueError:
                        conf = 1.0
                else:
                    phrase, conf = payload, 1.0
                log.info("Windows wake detected: '%s' (conf=%.2f)", phrase, conf)
                if self.on_wake:
                    threading.Thread(target=self.on_wake, args=(phrase, conf), daemon=True).start()
            elif line.startswith("CMD:"):
                self._last_cmd = line[4:].strip()
                self._cmd_event.set()
            elif line.startswith("ERR:"):
                log.warning("Windows Speech error: %s", line[4:])
        if not self._stopped:
            self._failed = True

    def _send(self, command: str) -> None:
        with self._write_lock:
            if not self._cmd_file:
                return
            # Strictly monotonic counter guarantees back-to-back commands are never dropped
            self._cmd_counter += 1
            stamp = self._cmd_counter
            tmp = self._cmd_file.with_suffix(".tmp")
            try:
                tmp.write_text(f"{stamp}|{command}\n", encoding="utf-8")
                os.replace(tmp, self._cmd_file)
            except OSError:
                try:
                    self._cmd_file.write_text(f"{stamp}|{command}\n", encoding="utf-8")
                except OSError:
                    pass

    def set_mode(self, mode: str) -> None:
        self._send(mode.upper())

    def listen_command(self, timeout: float = 9.0) -> str:
        """Switch to dictation grammar and return one spoken phrase."""
        if not self.is_available and not self.start(start_mode="PAUSE"):
            return ""
        self._last_cmd = ""
        self._cmd_event.clear()
        self.set_mode("LISTEN")
        self._cmd_event.wait(timeout=timeout)
        return self._last_cmd

    def stop(self) -> None:
        self._stopped = True
        self._send("QUIT")
        if self._proc and self._proc.poll() is None:
            try:
                self._proc.wait(timeout=1.5)
            except subprocess.TimeoutExpired:
                self._proc.kill()
        self._proc = None
        if self._cmd_file and self._cmd_file.exists():
            try:
                self._cmd_file.unlink()
            except OSError:
                pass
        self._cmd_file = None
