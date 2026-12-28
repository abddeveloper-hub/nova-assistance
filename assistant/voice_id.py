"""Lightweight local voiceprint (speaker verification) using pure NumPy.

Extracts a normalized log-mel/spectral + energy/ZCR + pitch-estimate fingerprint
from 16kHz mono PCM audio — zero extra downloads required.

Note: Filters out noticeably different voices and background chatter. It is a
convenience lock, not cryptographic/biometric authentication.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import List, Optional, Tuple

import numpy as np

from .logger import get_logger

log = get_logger("nova.voice_id")

VOICEPRINT_PATH = Path(__file__).resolve().parent.parent / "voiceprint.json"
SAMPLE_RATE = 16000


def _extract_embedding(pcm_float32: np.ndarray, sr: int = SAMPLE_RATE) -> Optional[np.ndarray]:
    """Compute a compact speaker embedding from mono float32 audio in [-1, 1]."""
    sig = np.asarray(pcm_float32, dtype=np.float32).reshape(-1)
    if sig.size < int(sr * 0.25):
        return None

    # Remove DC offset and normalize peak amplitude
    sig = sig - np.mean(sig)
    peak = float(np.max(np.abs(sig)))
    if peak < 1e-4:
        return None
    sig = sig / peak

    # Simple energy gate: keep voiced/active frames only
    frame_len = int(sr * 0.025)  # 25ms
    hop = int(sr * 0.010)  # 10ms
    if sig.size < frame_len * 3:
        return None

    n_frames = 1 + (sig.size - frame_len) // hop
    window = np.hanning(frame_len).astype(np.float32)

    frames = []
    energies = []
    for i in range(n_frames):
        s = i * hop
        frame = sig[s : s + frame_len]
        e = float(np.sqrt(np.mean(frame ** 2)))
        frames.append(frame)
        energies.append(e)

    energies_arr = np.array(energies, dtype=np.float32)
    thresh = max(0.05, float(np.percentile(energies_arr, 55)) * 0.45)
    active = [f for f, e in zip(frames, energies_arr) if e >= thresh]
    if len(active) < 4:
        active = frames

    # Pre-emphasis
    mat = np.stack(active, axis=0)
    mat_pe = np.empty_like(mat)
    mat_pe[:, 0] = mat[:, 0]
    mat_pe[:, 1:] = mat[:, 1:] - 0.97 * mat[:, :-1]
    mat_pe *= window

    # Power spectrum -> 24 log-spaced filterbank-style bands (80 Hz .. 7600 Hz)
    n_fft = 512
    spec = np.abs(np.fft.rfft(mat_pe, n=n_fft, axis=1)) ** 2
    freqs = np.fft.rfftfreq(n_fft, d=1.0 / sr)
    edges = np.geomspace(80.0, min(7600.0, sr * 0.48), num=26)

    band_energies = []
    for b in range(24):
        lo, hi = edges[b], edges[b + 2]
        mask = (freqs >= lo) & (freqs <= hi)
        if not np.any(mask):
            idx = int(np.argmin(np.abs(freqs - edges[b + 1])))
            band_energies.append(spec[:, idx])
        else:
            band_energies.append(np.mean(spec[:, mask], axis=1))
    log_fb = np.log1p(np.stack(band_energies, axis=1))  # (frames, 24)

    # Mean and std across active frames capture timbre + vocal variation
    fb_mean = np.mean(log_fb, axis=0)
    fb_std = np.std(log_fb, axis=0)
    # Subtract per-sample mean of fb_mean so mic volume differences cancel out
    fb_mean = fb_mean - np.mean(fb_mean)

    # Rough pitch/periodicity estimate via autocorrelation on active frames
    pitches = []
    min_lag = int(sr / 360.0)  # 360 Hz max
    max_lag = int(sr / 65.0)  # 65 Hz min
    for f in active[:80]:
        ac = np.correlate(f, f, mode="full")[frame_len - 1 :]
        if max_lag < ac.size and ac[0] > 1e-6:
            seg = ac[min_lag:max_lag]
            lag = int(np.argmax(seg)) + min_lag
            if seg[lag - min_lag] / ac[0] > 0.25:
                pitches.append(sr / lag)
    pitch_med = float(np.median(pitches)) if pitches else 140.0
    pitch_feat = np.array([pitch_med / 300.0], dtype=np.float32)

    # Mean zero-crossing rate (captures spectral brightness)
    zcr = float(np.mean(np.abs(np.diff(np.signbit(mat).astype(np.float32), axis=1))))

    vec = np.concatenate([fb_mean * 1.4, fb_std * 0.6, pitch_feat * 2.0, np.array([zcr * 1.5], dtype=np.float32)])
    norm = float(np.linalg.norm(vec))
    if norm < 1e-6:
        return None
    return (vec / norm).astype(np.float32)


class VoiceprintStore:
    """Stores enrolled speaker embedding and verifies new audio clips."""

    def __init__(self, path: Path = VOICEPRINT_PATH) -> None:
        self.path = path
        self.embedding: Optional[np.ndarray] = None
        self.samples_count: int = 0
        self.threshold: float = 0.80
        self.load()

    @property
    def is_enrolled(self) -> bool:
        return self.embedding is not None

    def load(self) -> None:
        if not self.path.exists():
            self.embedding = None
            self.samples_count = 0
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            vec = data.get("embedding")
            if isinstance(vec, list) and vec:
                self.embedding = np.array(vec, dtype=np.float32)
                self.samples_count = int(data.get("samples", 0))
                self.threshold = float(data.get("threshold", 0.80))
        except Exception as exc:
            log.warning("Failed to load voiceprint: %s", exc)
            self.embedding = None

    def save(self) -> None:
        if self.embedding is None:
            if self.path.exists():
                try:
                    self.path.unlink()
                except OSError:
                    pass
            return
        payload = {
            "embedding": [round(float(x), 6) for x in self.embedding.tolist()],
            "samples": self.samples_count,
            "threshold": self.threshold,
        }
        self.path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def enroll_from_samples(self, samples_float32: List[np.ndarray], sr: int = SAMPLE_RATE) -> Tuple[bool, str]:
        embeddings = []
        for s in samples_float32:
            emb = _extract_embedding(s, sr=sr)
            if emb is not None:
                embeddings.append(emb)
        if not embeddings:
            return False, "No clear speech detected. Please speak louder and try again."
        avg = np.mean(np.stack(embeddings, axis=0), axis=0)
        norm = float(np.linalg.norm(avg))
        if norm < 1e-6:
            return False, "Could not build voiceprint from samples."
        self.embedding = (avg / norm).astype(np.float32)
        self.samples_count = len(embeddings)
        self.save()
        return True, f"Voiceprint saved from {len(embeddings)} sample(s)!"

    def verify(self, pcm_float32: np.ndarray, sr: int = SAMPLE_RATE) -> Tuple[bool, float]:
        if self.embedding is None:
            return True, 1.0
        emb = _extract_embedding(pcm_float32, sr=sr)
        if emb is None:
            return False, 0.0
        sim = float(np.dot(self.embedding, emb))
        ok = sim >= self.threshold
        log.info("Voiceprint check: similarity=%.3f (threshold=%.2f) => %s", sim, self.threshold, "MATCH" if ok else "REJECT")
        return ok, sim

    def clear(self) -> None:
        self.embedding = None
        self.samples_count = 0
        self.save()
