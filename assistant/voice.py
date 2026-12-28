"""Voice pipeline: native Windows System.Speech wake word + dictation (with sounddevice fallback) and edge-tts/pyttsx3 TTS."""

from __future__ import annotations

import asyncio
import os
import re
import tempfile
import threading
import time
from typing import Callable, Optional, Tuple

import numpy as np

from .config import Settings
from .logger import get_logger
from .win_wake import WindowsSpeechEngine

log = get_logger("nova.voice")

SAMPLE_RATE = 16000
BLOCK_MS = 100
BLOCK_SIZE = int(SAMPLE_RATE * BLOCK_MS / 1000)


class VoiceEngine:
    """Handles TTS playback, push-to-talk listening, and always-on 'Hi Nova' wake detection."""

    def __init__(
        self,
        settings: Settings,
        on_wake_command: Optional[Callable[[str], None]] = None,
        on_wake_detected: Optional[Callable[[], None]] = None,
        on_state_change: Optional[Callable[[str], None]] = None,
        on_error: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.settings = settings
        self.on_wake_command = on_wake_command
        self.on_wake_detected = on_wake_detected
        self.on_state_change = on_state_change
        self.on_error = on_error

        self._stop_event = threading.Event()
        self._pause_wake = threading.Event()
        self._speaking = threading.Event()
        self._recording_lock = threading.Lock()
        self._tts_lock = threading.Lock()
        self._in_wake_flow = threading.Event()
        self._wake_thread: Optional[threading.Thread] = None
        self._wake_enabled = settings.wake_word_enabled
        self._mic_error_count = 0
        self._mic_error_reported = False
        self._win_engine: Optional[WindowsSpeechEngine] = None
        self._use_win_engine = os.name == "nt"
        self.external_voice_handler: Optional[Callable[[], bool]] = None

    def update_settings(self, settings: Settings) -> None:
        old_words = self.settings.wake_words
        self.settings = settings
        self._wake_enabled = settings.wake_word_enabled
        if self._win_engine and settings.wake_words != old_words:
            self._win_engine.stop()
            self._win_engine = None
            if self._wake_enabled:
                self.start_wake_listener()
        elif self._win_engine:
            self._win_engine.set_mode("WAKE" if self._wake_enabled else "PAUSE")

    def set_wake_enabled(self, enabled: bool) -> None:
        self._wake_enabled = enabled
        if enabled:
            self._mic_error_count = 0
            self._mic_error_reported = False
            if self._win_engine and self._win_engine.is_available:
                self._win_engine.set_mode("WAKE")
            else:
                self.start_wake_listener()
        elif self._win_engine and self._win_engine.is_available:
            self._win_engine.set_mode("PAUSE")

    @property
    def is_speaking(self) -> bool:
        return self._speaking.is_set()

    def _emit_state(self, state: str) -> None:
        if self.on_state_change:
            try:
                self.on_state_change(state)
            except Exception:
                pass

    def pause_wake(self) -> None:
        self._pause_wake.set()
        self._in_wake_flow.set()
        if self._win_engine and self._win_engine.is_available:
            self._win_engine.set_mode("PAUSE")

    def resume_wake(self) -> None:
        self._pause_wake.clear()
        self._in_wake_flow.clear()
        if not self._speaking.is_set():
            self._resume_win_wake_if_enabled()

    def _resume_win_wake_if_enabled(self) -> None:
        if (
            self._win_engine
            and self._win_engine.is_available
            and self._wake_enabled
            and not self._stop_event.is_set()
            and not self._in_wake_flow.is_set()
        ):
            self._win_engine.set_mode("WAKE")

    # ── TTS ──────────────────────────────────────────────────────────────

    def speak(self, text: str, blocking: bool = False) -> None:
        cleaned = re.sub(r"[*_`#]+", "", text).strip()
        if not cleaned:
            return
        if blocking:
            self._speak_impl(cleaned)
        else:
            threading.Thread(target=self._speak_impl, args=(cleaned,), daemon=True).start()

    def _speak_impl(self, text: str) -> None:
        with self._tts_lock:
            self._speaking.set()
            self._pause_wake.set()
            if self._win_engine and self._win_engine.is_available:
                self._win_engine.set_mode("PAUSE")
            self._emit_state("speaking")
            try:
                if not self._speak_edge_tts(text):
                    self._speak_pyttsx3(text)
            finally:
                time.sleep(0.3)
                self._speaking.clear()
                self._pause_wake.clear()
                self._resume_win_wake_if_enabled()
                self._emit_state("idle")

    def _speak_edge_tts(self, text: str) -> bool:
        tmp_path = ""
        try:
            import edge_tts
            import miniaudio
            import sounddevice as sd

            fd, tmp_path = tempfile.mkstemp(suffix=".mp3")
            os.close(fd)

            async def _synth() -> None:
                communicate = edge_tts.Communicate(
                    text,
                    voice=self.settings.tts_voice,
                    rate=self.settings.tts_rate,
                )
                await communicate.save(tmp_path)

            asyncio.run(_synth())

            decoded = miniaudio.decode_file(
                tmp_path,
                output_format=miniaudio.SampleFormat.FLOAT32,
                nchannels=1,
                sample_rate=24000,
            )
            audio = np.frombuffer(decoded.samples, dtype=np.float32)
            sd.play(audio, samplerate=24000)
            sd.wait()
            return True
        except Exception as exc:
            log.debug("edge-tts failed, falling back to pyttsx3: %s", exc)
            return False
        finally:
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass

    def _speak_pyttsx3(self, text: str) -> None:
        try:
            import pyttsx3

            engine = pyttsx3.init()
            engine.setProperty("rate", 180)
            engine.say(text)
            engine.runAndWait()
        except Exception as exc:
            log.error("pyttsx3 fallback failed: %s", exc)

    # ── Native Windows Wake Word + Dictation ─────────────────────────────

    def _handle_win_wake(self, phrase: str, conf: float) -> None:
        if not self._wake_enabled or self._speaking.is_set() or self._pause_wake.is_set():
            self._resume_win_wake_if_enabled()
            return
        # Pop window to front immediately on the exact millisecond wake is heard
        if self.on_wake_detected:
            threading.Thread(target=self.on_wake_detected, daemon=True).start()
        if not self._recording_lock.acquire(blocking=False):
            return
        self._in_wake_flow.set()
        try:
            log.info("Wake word triggered: '%s' (conf=%.2f)", phrase, conf)
            # Prefer modern Edge Web Speech API when UI is active (much more accurate!)
            if self.external_voice_handler and self.external_voice_handler():
                return
            # 3. Fallback: greet briefly and capture command via Windows Speech
            self._emit_state("listening")
            t_speak = threading.Thread(target=self._speak_impl, args=("Yes?",), daemon=True)
            t_speak.start()
            t_speak.join(timeout=4.0)
            if self._stop_event.is_set():
                return
            self._pause_wake.set()
            self._emit_state("listening")
            cmd = self._win_engine.listen_command() if self._win_engine else ""
            log.info("Command captured after wake: %r", cmd)
            self._pause_wake.clear()
            if cmd and self.on_wake_command:
                self.on_wake_command(cmd)
            else:
                self._emit_state("idle")
        finally:
            self._pause_wake.clear()
            self._in_wake_flow.clear()
            self._recording_lock.release()
            self._resume_win_wake_if_enabled()

    def start_wake_listener(self) -> None:
        self._stop_event.clear()
        if self._use_win_engine:
            if self._win_engine and self._win_engine.is_available:
                self._win_engine.set_mode("WAKE" if self._wake_enabled else "PAUSE")
                return
            self._win_engine = WindowsSpeechEngine(
                wake_words=self.settings.wake_words,
                on_wake=self._handle_win_wake,
            )
            ok = self._win_engine.start(start_mode="WAKE" if self._wake_enabled else "PAUSE")
            if ok:
                log.info("Using native Windows Speech wake engine (words=%s).", self.settings.wake_words)
                return
            log.warning("Falling back to sounddevice wake loop.")
            self._use_win_engine = False

        if self._wake_thread and self._wake_thread.is_alive():
            return
        self._wake_thread = threading.Thread(target=self._wake_loop, daemon=True)
        self._wake_thread.start()
        log.info("Wake word listener started (words=%s).", self.settings.wake_words)

    def stop(self) -> None:
        self._stop_event.set()
        if self._win_engine:
            self._win_engine.stop()
            self._win_engine = None

    # ── Push-to-Talk Capture ─────────────────────────────────────────────

    def listen_once(self) -> str:
        """Capture one spoken command via Windows Speech (preferred) or sounddevice fallback."""
        self._pause_wake.set()
        acquired = self._recording_lock.acquire(timeout=1.2)
        if not acquired:
            self._pause_wake.clear()
            return ""
        try:
            self._mic_error_reported = False
            self._emit_state("listening")

            if self._win_engine and self._win_engine.is_available:
                text = self._win_engine.listen_command()
                self._emit_state("thinking" if text else "idle")
                return text

            pcm = self.record_utterance(wait_for_speech_timeout=6.0)
            if pcm is None:
                self._emit_state("idle")
                return ""
            self._emit_state("thinking")
            return self.transcribe(pcm)
        finally:
            self._recording_lock.release()
            self._pause_wake.clear()
            self._resume_win_wake_if_enabled()

    # ── Fallback: sounddevice + SpeechRecognition ────────────────────────

    def record_utterance(
        self,
        max_seconds: Optional[float] = None,
        silence_seconds: Optional[float] = None,
        wait_for_speech_timeout: float = 5.0,
        cancel_event: Optional[threading.Event] = None,
    ) -> Optional[np.ndarray]:
        import sounddevice as sd

        max_s = max_seconds or self.settings.max_listen_seconds
        sil_s = silence_seconds or self.settings.silence_duration
        thresh = self.settings.mic_energy_threshold

        frames = []
        heard_speech = False
        silence_elapsed = 0.0
        start_time = time.time()

        try:
            with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="int16", blocksize=BLOCK_SIZE) as stream:
                self._mic_error_count = 0
                self._mic_error_reported = False
                while not self._stop_event.is_set():
                    if cancel_event is not None and cancel_event.is_set():
                        return None
                    data, _ = stream.read(BLOCK_SIZE)
                    chunk = data.copy().reshape(-1)
                    rms = float(np.sqrt(np.mean(chunk.astype(np.float32) ** 2))) / 32768.0
                    elapsed = time.time() - start_time

                    if rms >= thresh:
                        heard_speech = True
                        silence_elapsed = 0.0
                        frames.append(chunk)
                    elif heard_speech:
                        frames.append(chunk)
                        silence_elapsed += BLOCK_MS / 1000.0
                        if silence_elapsed >= sil_s:
                            break
                    elif elapsed >= wait_for_speech_timeout:
                        return None

                    if elapsed >= max_s:
                        break
        except Exception as exc:
            self._mic_error_count += 1
            if not self._mic_error_reported:
                log.warning("Microphone unavailable (%s). Check mic connection or Windows permissions.", exc)
                if self.on_error:
                    self.on_error("Mic unavailable — check Windows mic or type below")
                self._mic_error_reported = True
            return None

        if not frames or not heard_speech:
            return None
        return np.concatenate(frames)

    def transcribe(self, pcm_int16: np.ndarray) -> str:
        import speech_recognition as sr

        recognizer = sr.Recognizer()
        audio_data = sr.AudioData(pcm_int16.tobytes(), SAMPLE_RATE, 2)
        try:
            return recognizer.recognize_google(audio_data, language=self.settings.stt_language).strip()
        except sr.UnknownValueError:
            return ""
        except sr.RequestError as exc:
            log.warning("Speech recognition request failed: %s", exc)
            return ""

    def _match_wake_word(self, transcript: str) -> Tuple[bool, str]:
        low = transcript.lower().strip()
        for wake in sorted(self.settings.wake_words, key=len, reverse=True):
            pattern = r"\b" + re.escape(wake) + r"\b[,.\s]*"
            m = re.search(pattern, low)
            if m:
                trailing = transcript[m.end() :].strip(" ,.!?")
                return True, trailing
        return False, ""

    def _wake_loop(self) -> None:
        while not self._stop_event.is_set():
            if not self._wake_enabled or self._pause_wake.is_set() or self._speaking.is_set():
                time.sleep(0.15)
                continue
            if not self._recording_lock.acquire(blocking=False):
                time.sleep(0.15)
                continue
            try:
                pcm = self.record_utterance(
                    max_seconds=5.5,
                    silence_seconds=0.8,
                    wait_for_speech_timeout=2.5,
                    cancel_event=self._pause_wake,
                )
            finally:
                self._recording_lock.release()

            if pcm is None or self._stop_event.is_set() or self._pause_wake.is_set():
                if self._mic_error_count >= 1:
                    wait_s = min(30.0, 2.0 * (2 ** min(self._mic_error_count - 1, 4)))
                    self._stop_event.wait(wait_s)
                continue

            if len(pcm) < int(SAMPLE_RATE * 0.35):
                continue

            text = self.transcribe(pcm)
            if not text:
                continue

            matched, trailing = self._match_wake_word(text)
            if not matched:
                continue

            if self.on_wake_detected:
                self.on_wake_detected()

            if trailing:
                if self.on_wake_command:
                    self.on_wake_command(trailing)
            else:
                self._emit_state("listening")
                self.speak("Yes?", blocking=True)
                cmd = self.listen_once()
                if cmd and self.on_wake_command:
                    self.on_wake_command(cmd)
                else:
                    self._emit_state("idle")
