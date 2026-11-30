"""Signaux de test synthétiques : batterie à BPM connu, progressions d'accords à tonalité connue."""
from __future__ import annotations

from pathlib import Path

import numpy as np

SR = 22050
NOTE = {"C": 0, "C#": 1, "Db": 1, "D": 2, "Eb": 3, "E": 4, "F": 5, "F#": 6, "G": 7, "G#": 8, "Ab": 8, "A": 9, "Bb": 10, "B": 11}


def _env(n: int, decay: float, sr: int = SR) -> np.ndarray:
    return np.exp(-np.arange(n) / (decay * sr))


def kick(sr: int = SR) -> np.ndarray:
    n = int(0.25 * sr)
    t = np.arange(n) / sr
    freq = 45 + 90 * np.exp(-t * 30)
    return np.sin(2 * np.pi * np.cumsum(freq) / sr) * _env(n, 0.08, sr)


def hat(rng: np.random.Generator, sr: int = SR) -> np.ndarray:
    n = int(0.05 * sr)
    noise = np.diff(rng.standard_normal(n + 1))
    return 0.25 * noise * _env(n, 0.012, sr)


def snare(rng: np.random.Generator, sr: int = SR) -> np.ndarray:
    n = int(0.18 * sr)
    t = np.arange(n) / sr
    return (0.5 * rng.standard_normal(n) + 0.5 * np.sin(2 * np.pi * 190 * t)) * _env(n, 0.05, sr)


def _place(out: np.ndarray, sample: np.ndarray, at: float, sr: int = SR) -> None:
    i = int(at * sr)
    if i >= out.size:
        return
    j = min(out.size, i + sample.size)
    out[i:j] += sample[: j - i]


def drums(bpm: float, seconds: float = 30, half_time: bool = False, seed: int = 0, sr: int = SR) -> np.ndarray:
    """Kick sur 1 et 3 (+ une syncope), caisse claire sur 2 et 4 (ou 3 en half-time), charley en croches."""
    rng = np.random.default_rng(seed)
    out = np.zeros(int(seconds * sr))
    beat = 60.0 / bpm
    k, s = kick(sr), snare(rng, sr)
    n_beats = int(seconds / beat)
    for b in range(n_beats):
        t = b * beat
        pos = b % 4
        if pos in (0, 2) and not (half_time and pos == 2):
            _place(out, k, t, sr)
        if half_time and pos == 3:
            _place(out, 0.7 * k, t + beat / 2, sr)
        if (half_time and pos == 2) or (not half_time and pos in (1, 3)):
            _place(out, 0.8 * s, t, sr)
        for sub in (0, 0.5):
            _place(out, hat(rng, sr), t + sub * beat, sr)
    return out / np.max(np.abs(out)) * 0.8


def tone(freq: float, seconds: float, sr: int = SR) -> np.ndarray:
    t = np.arange(int(seconds * sr)) / sr
    wave = sum((0.6 ** h) * np.sin(2 * np.pi * freq * (h + 1) * t) for h in range(4))
    attack = np.minimum(1, t / 0.02)
    release = np.minimum(1, (seconds - t) / 0.05)
    return wave * attack * release


def midi_freq(pc: int, octave: int) -> float:
    return 440.0 * 2 ** ((pc + 12 * (octave + 1) - 69) / 12)


def chords(progression: list[list[str]], chord_seconds: float = 2.0, repeats: int = 4, sr: int = SR) -> np.ndarray:
    """progression = [["C","E","G"], ...] ; la 1re note de chaque accord est doublée à la basse."""
    parts = []
    for _ in range(repeats):
        for notes in progression:
            pcs = [NOTE[n] for n in notes]
            seg = tone(midi_freq(pcs[0], 2), chord_seconds, sr) * 0.8
            for pc in pcs:
                seg = seg + tone(midi_freq(pc, 4), chord_seconds, sr) * 0.5
            parts.append(seg)
    out = np.concatenate(parts)
    return out / np.max(np.abs(out)) * 0.8


def write_wav(path: Path, y: np.ndarray, sr: int = SR) -> Path:
    import soundfile as sf
    sf.write(str(path), y.astype(np.float32), sr)
    return path
