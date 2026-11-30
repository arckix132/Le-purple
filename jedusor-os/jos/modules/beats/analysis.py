"""Analyse audio : BPM, tonalité, loudness, énergie, forme d'onde.

Le décodage passe par ffmpeg (tous formats : mp3, wav, aiff, flac, m4a…) ; à défaut on se
rabat sur soundfile pour wav/aiff/flac. L'analyse ne porte que sur un extrait central (90 s par
défaut) : c'est là que la prod est « installée » (pas d'intro ni de fade-out), et c'est rapide.

    result = analyze_file("prod.mp3")          # dict prêt à stocker
    estimate_tempo(y, sr) / estimate_key(y, sr) # utilisables sur un signal numpy
"""
from __future__ import annotations

import logging
import math
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from . import keys

log = logging.getLogger("jos.beats")

SR = 22050                 # fréquence d'analyse
HOP = 256                  # ~11,6 ms par trame d'onsets : assez fin pour la précision du BPM
WAVEFORM_POINTS = 600
FFMPEG_HINT = "ffmpeg est introuvable. Installe-le : brew install ffmpeg"
AUDIO_EXTS = {".mp3", ".wav", ".aif", ".aiff", ".flac", ".m4a", ".aac", ".ogg", ".opus", ".wma", ".alac", ".caf"}

# Profils de Krumhansl-Kessler (poids perçus de chaque degré dans une tonalité).
KK_MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
KK_MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])


class AnalysisError(Exception):
    """Erreur lisible par l'utilisateur (fichier silencieux, trop court, illisible…)."""


class FFmpegMissing(AnalysisError):
    def __init__(self) -> None:
        super().__init__(FFMPEG_HINT)


# --------------------------------------------------------------------------- outils ffmpeg

def find_tool(name: str) -> str | None:
    """Cherche ffmpeg/ffprobe dans le PATH puis aux emplacements Homebrew (launchd a un PATH minimal)."""
    found = shutil.which(name)
    if found:
        return found
    for base in ("/opt/homebrew/bin", "/usr/local/bin"):
        candidate = Path(base) / name
        if candidate.exists():
            return str(candidate)
    return None


def ffmpeg_path() -> str | None:
    return find_tool("ffmpeg")


def probe_duration(path: Path) -> float | None:
    """Durée en secondes via ffprobe (ou soundfile), None si inconnue."""
    ffprobe = find_tool("ffprobe")
    if ffprobe:
        try:
            out = subprocess.run(
                [ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(path)],
                capture_output=True, text=True, timeout=30)
            value = float(out.stdout.strip().splitlines()[0])
            return value if value > 0 else None
        except (ValueError, IndexError, subprocess.SubprocessError, OSError):
            pass
    try:
        import soundfile as sf
        info = sf.info(str(path))
        return info.frames / float(info.samplerate) if info.samplerate else None
    except Exception:
        return None


def decode(path: Path, sr: int = SR, offset: float = 0.0, duration: float | None = None) -> np.ndarray:
    """Décode en mono float32 à `sr` Hz, depuis `offset` sur `duration` secondes."""
    ffmpeg = ffmpeg_path()
    if ffmpeg:
        cmd = [ffmpeg, "-nostdin", "-hide_banner", "-v", "error"]
        if offset > 0:
            cmd += ["-ss", f"{offset:.3f}"]
        if duration:
            cmd += ["-t", f"{duration:.3f}"]
        cmd += ["-i", str(path), "-vn", "-ac", "1", "-ar", str(sr), "-f", "f32le", "pipe:1"]
        try:
            proc = subprocess.run(cmd, capture_output=True, timeout=300)
        except subprocess.TimeoutExpired as exc:
            raise AnalysisError("Décodage trop long (fichier énorme ou bloqué)") from exc
        data = np.frombuffer(proc.stdout, dtype="<f4")
        if proc.returncode != 0 and data.size == 0:
            detail = proc.stderr.decode("utf-8", "replace").strip().splitlines()
            raise AnalysisError(f"Fichier illisible ou corrompu ({detail[-1] if detail else 'ffmpeg a échoué'})")
        return np.nan_to_num(data.astype(np.float32, copy=True))
    return _decode_soundfile(path, sr, offset, duration)


def _decode_soundfile(path: Path, sr: int, offset: float, duration: float | None) -> np.ndarray:
    """Repli sans ffmpeg : wav/aiff/flac (et mp3 si libsndfile récent)."""
    try:
        import soundfile as sf
        with sf.SoundFile(str(path)) as f:
            native = f.samplerate
            f.seek(int(offset * native))
            frames = int(duration * native) if duration else -1
            data = f.read(frames, dtype="float32", always_2d=True)
    except Exception as exc:
        if Path(path).suffix.lower() not in {".wav", ".aif", ".aiff", ".flac"}:
            raise FFmpegMissing() from exc
        raise AnalysisError(f"Fichier illisible ou corrompu ({exc})") from exc
    mono = data.mean(axis=1)
    if native != sr and mono.size:
        import librosa
        mono = librosa.resample(mono, orig_sr=native, target_sr=sr)
    return mono.astype(np.float32)


def integrated_loudness(path: Path, max_seconds: float = 600) -> float | None:
    """LUFS intégré (EBU R128) via le filtre ebur128 de ffmpeg. None si indisponible."""
    ffmpeg = ffmpeg_path()
    if not ffmpeg:
        return None
    cmd = [ffmpeg, "-nostdin", "-hide_banner", "-nostats", "-t", str(max_seconds), "-i", str(path),
           "-vn", "-af", "ebur128=framelog=quiet", "-f", "null", "-"]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    except (subprocess.SubprocessError, OSError):
        return None
    # Le résumé final contient "Integrated loudness:\n    I:   -9.4 LUFS"
    found = re.findall(r"I:\s+(-?\d+(?:\.\d+)?)\s+LUFS", proc.stderr)
    if not found:
        return None
    value = float(found[-1])
    return value if value > -70 else None


# --------------------------------------------------------------------------- BPM

@dataclass
class Tempo:
    bpm: float
    alt: float | None          # half-time / double-time (ex : 140 <-> 70)
    confidence: float          # 0..1


def _parabolic(arr: np.ndarray, i: int) -> float:
    """Position sous-échantillon d'un pic par interpolation parabolique."""
    if 0 < i < len(arr) - 1:
        a, b, c = arr[i - 1], arr[i], arr[i + 1]
        denom = a - 2 * b + c
        if denom != 0:
            return i + 0.5 * (a - c) / denom
    return float(i)


def split_hpss(y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Séparation harmonique / percussive en une seule STFT (la partie la plus coûteuse)."""
    import librosa
    stft = librosa.stft(y)
    harm, perc = librosa.decompose.hpss(stft, margin=(2.0, 1.0))
    return librosa.istft(harm, length=y.size), librosa.istft(perc, length=y.size)


def _onset_envelope(y_perc: np.ndarray, sr: int) -> np.ndarray:
    """Enveloppe d'attaques sur la partie percussive (nappes et basses longues brouillent la pulsation)."""
    import librosa
    return librosa.onset.onset_strength(y=y_perc, sr=sr, hop_length=HOP, aggregate=np.median)


def estimate_tempo(y: np.ndarray, sr: int = SR, bpm_range: tuple[float, float] = (70, 180),
                   onset_env: np.ndarray | None = None) -> Tempo | None:
    """BPM par autocorrélation de l'enveloppe d'onsets + correction d'octave.

    1. Candidats = pics de l'autocorrélation entre 40 et 240 BPM ; chaque candidat est noté par
       la « somme harmonique » (le vrai tempo a aussi des pics à 2, 3, 4 temps).
    2. Un léger a priori log-normal centré sur la plage utile départage 70/140.
    3. Le tempo retenu est ramené dans la plage (×2 / ÷2) puis affiné sur un pic lointain
       (4 ou 8 temps) : la précision passe sous 0,2 BPM.
    4. Confiance = proéminence du pic, bonifiée si l'estimateur tempogramme de librosa concorde.
    """
    import librosa

    lo, hi = sorted(bpm_range)
    if onset_env is None:
        onset_env = _onset_envelope(split_hpss(y)[1], sr)
    oenv = onset_env
    if oenv.size < 64 or float(np.max(oenv)) <= 1e-6:
        return None
    fps = sr / HOP
    centered = oenv - oenv.mean()
    max_lag = min(len(centered) - 1, int(fps * 60 / 40 * 8) + 2)
    ac = librosa.autocorrelate(centered, max_size=max_lag + 1)
    if ac[0] <= 0:
        return None
    ac = ac / ac[0]

    lag_min, lag_max = max(2, int(fps * 60 / 240)), min(len(ac) - 2, int(fps * 60 / 40) + 1)
    if lag_max <= lag_min:
        return None
    window = ac[lag_min:lag_max + 1]
    peaks = [lag_min + i for i in range(1, len(window) - 1) if window[i] >= window[i - 1] and window[i] > window[i + 1]]
    if not peaks:
        return None

    def at(lag: float) -> float:
        """Valeur max de l'autocorrélation autour d'un retard (tolérance ±2 trames)."""
        k = int(round(lag))
        if k + 2 >= len(ac):
            return 0.0
        return float(np.max(ac[max(0, k - 2):k + 3]))

    center = math.sqrt(lo * hi)
    scored = []
    for lag in peaks:
        exact = _parabolic(ac, lag)
        bpm = 60 * fps / exact
        harmonic = ac[lag] + 0.5 * at(2 * exact) + 0.33 * at(3 * exact) + 0.25 * at(4 * exact)
        prior = math.exp(-0.5 * (math.log2(bpm / center) / 1.2) ** 2)
        scored.append((harmonic * prior, bpm, lag))
    scored.sort(reverse=True)
    _, bpm, lag = scored[0]

    # Correction d'octave vers la plage utile.
    while bpm < lo and bpm * 2 <= hi * 1.02:
        bpm *= 2
    while bpm > hi and bpm / 2 >= lo * 0.98:
        bpm /= 2

    # Affinage sur un multiple lointain de la période (moyenne sur plusieurs temps).
    period = 60 * fps / bpm
    for beats in (8, 4, 2):
        target = period * beats
        if target + 3 < len(ac):
            k = int(round(target))
            seg = ac[max(1, k - 3):k + 4]
            peak = max(1, k - 3) + int(np.argmax(seg))
            refined = 60 * fps * beats / _parabolic(ac, peak)
            if abs(refined - bpm) / bpm < 0.03:
                bpm = refined
            break

    # Confiance : proéminence du pic retenu par rapport au "fond" de l'autocorrélation.
    floor = float(np.median(window))
    prominence = (at(60 * fps / bpm) - floor) / max(1e-6, 1 - floor)
    confidence = float(np.clip(prominence * 1.6, 0, 1))
    try:
        other = float(np.atleast_1d(librosa.feature.tempo(onset_envelope=oenv, sr=sr, hop_length=HOP))[0])
        ratio = bpm / other if other > 0 else 0
        if any(abs(ratio - r) < 0.03 * r for r in (0.5, 1, 2)):
            confidence = min(1.0, confidence + 0.15)
        else:
            confidence *= 0.75
    except Exception:  # l'estimateur secondaire n'est qu'un bonus
        pass

    # Lecture alternative à afficher : half-time pour les tempos rapides, double-time sinon.
    alt = bpm / 2 if bpm >= 110 else bpm * 2
    return Tempo(bpm=round(float(bpm), 1), alt=round(float(alt), 1) if alt else None,
                 confidence=round(float(confidence), 2))


# --------------------------------------------------------------------------- tonalité

@dataclass
class Key:
    tonic: int
    mode: str
    confidence: float
    score: float

    @property
    def camelot(self) -> str:
        return keys.camelot(self.tonic, self.mode)


def key_from_chroma(profile: np.ndarray, compress: bool = True) -> Key | None:
    """Krumhansl-Schmuckler : corrélation du profil de chroma moyen avec les 24 profils.

    `compress` applique une racine carrée : la basse (808 sur la tonique, fondamentales des
    accords) écrase sinon les tierces, qui sont justement ce qui distingue majeur et mineur.
    """
    profile = np.asarray(profile, dtype=float)
    if profile.shape != (12,) or not np.isfinite(profile).all() or profile.std() < 1e-9 or profile.min() < 0:
        return None
    # Un profil presque plat (bruit, batterie seule non accordée) ne dit rien de la tonalité.
    flatness_penalty = float(np.clip((profile.std() / profile.mean()) / 0.25, 0, 1))
    if compress:
        profile = np.sqrt(profile)
    scores = []
    for mode, ref in ((keys.MAJOR, KK_MAJOR), (keys.MINOR, KK_MINOR)):
        for tonic in range(12):
            r = float(np.corrcoef(profile, np.roll(ref, tonic))[0, 1])
            scores.append((r, tonic, mode))
    scores.sort(reverse=True)
    best, second = scores[0], scores[1]
    # Confiance = marge entre la meilleure et la 2e tonalité (souvent le relatif ou la quinte).
    margin = float(np.clip((best[0] - second[0]) / 0.12, 0, 1))
    fit = float(np.clip(best[0] / 0.6, 0, 1))
    confidence = margin * fit * flatness_penalty
    return Key(tonic=best[1], mode=best[2], confidence=round(confidence, 2), score=round(best[0], 3))


def estimate_key(y: np.ndarray, sr: int = SR, y_harm: np.ndarray | None = None) -> Key | None:
    import librosa
    if y_harm is None:
        y_harm = split_hpss(y)[0]
    if float(np.max(np.abs(y_harm))) < 1e-5:
        y_harm = y
    # hop large : la tonalité est une moyenne, pas besoin de résolution temporelle.
    chroma = librosa.feature.chroma_cqt(y=y_harm, sr=sr, hop_length=4096, bins_per_octave=36)
    # Pondère chaque trame par son énergie : les silences ne votent pas.
    weights = chroma.sum(axis=0)
    if weights.sum() <= 0:
        return None
    profile = (chroma * weights).sum(axis=1) / weights.sum()
    return key_from_chroma(profile)


# --------------------------------------------------------------------------- forme d'onde

def waveform_peaks(path: Path, duration: float | None, points: int = WAVEFORM_POINTS) -> list[float]:
    """~600 pics normalisés (0..1) sur tout le fichier, pour dessiner la forme d'onde."""
    # Basse résolution suffisante pour un affichage ; on la réduit encore pour les très longs fichiers.
    sr = 4000 if not duration or duration < 1200 else 1000
    y = decode(path, sr=sr)
    return peaks_from_signal(y, points)


def peaks_from_signal(y: np.ndarray, points: int = WAVEFORM_POINTS) -> list[float]:
    if y.size == 0:
        return []
    n = min(points, y.size)
    edges = np.linspace(0, y.size, n + 1).astype(int)
    absy = np.abs(y)
    peaks = np.array([absy[a:b].max() if b > a else 0.0 for a, b in zip(edges[:-1], edges[1:])])
    top = peaks.max()
    if top > 0:
        peaks = peaks / top
    return [round(float(v), 3) for v in peaks]


# --------------------------------------------------------------------------- point d'entrée

def _count_onsets(env: np.ndarray, min_gap: int = 8) -> int:
    """Nombre d'attaques : maxima locaux au-dessus d'un seuil adaptatif, espacés d'au moins ~90 ms.

    (Volontairement en numpy pur : librosa.onset.onset_detect passe par un gufunc numba qui
    peut planter sur certaines installations.)"""
    if env.size < 3:
        return 0
    threshold = float(np.median(env) + 0.5 * np.std(env))
    is_peak = (env[1:-1] > env[:-2]) & (env[1:-1] >= env[2:]) & (env[1:-1] > threshold)
    count, last = 0, -min_gap
    for i in np.flatnonzero(is_peak):
        if i - last >= min_gap:
            count += 1
            last = i
    return count


def _energy(y: np.ndarray, sr: int, rms_db: float, onset_env: np.ndarray) -> int:
    """Indice 0–100 : niveau RMS + densité d'attaques. Sert à trier « calme » vs « qui tape »."""
    loud = np.clip((rms_db + 28) / 20, 0, 1)            # -28 dBFS -> 0 ; -8 dBFS -> 1
    density = np.clip((_count_onsets(onset_env) / max(1.0, y.size / sr)) / 6, 0, 1)  # 6 attaques/s -> max
    return int(round(100 * (0.6 * loud + 0.4 * density)))


def analyze_file(path: str | Path, bpm_range: tuple[float, float] = (70, 180), segment: float = 90,
                 with_waveform: bool = True, with_loudness: bool = True) -> dict[str, Any]:
    """Analyse complète d'un fichier. Lève AnalysisError avec un message clair en cas de souci."""
    path = Path(path).expanduser()
    if not path.is_file():
        raise AnalysisError(f"Fichier introuvable : {path}")
    if path.stat().st_size == 0:
        raise AnalysisError("Fichier vide (0 octet)")

    duration = probe_duration(path)
    segment = max(10.0, float(segment or 90))
    offset = max(0.0, (duration - segment) / 2) if duration else 0.0
    y = decode(path, SR, offset, segment)
    if duration is None:
        duration = y.size / SR if offset == 0 and y.size < segment * SR else None
    if y.size < SR * 3:
        if y.size == 0:
            raise AnalysisError("Aucun son décodé : fichier corrompu ou format non audio")
        raise AnalysisError(f"Fichier trop court ({y.size / SR:.1f} s) pour une analyse fiable (3 s minimum)")

    peak = float(np.max(np.abs(y)))
    rms = float(np.sqrt(np.mean(np.square(y, dtype=np.float64))))
    if peak < 1e-4 or rms < 1e-5:
        raise AnalysisError("Fichier silencieux : rien à analyser")
    rms_db = 20 * math.log10(rms)

    y_harm, y_perc = split_hpss(y)
    onset_env = _onset_envelope(y_perc, SR)
    tempo = estimate_tempo(y, SR, bpm_range, onset_env=onset_env)
    key = estimate_key(y, SR, y_harm=y_harm)

    loudness = integrated_loudness(path) if with_loudness else None
    result: dict[str, Any] = {
        "duration": round(duration, 2) if duration else None,
        "bpm": tempo.bpm if tempo else None,
        "bpm_alt": tempo.alt if tempo else None,
        "bpm_confidence": tempo.confidence if tempo else 0.0,
        "key_tonic": key.tonic if key else None,
        "key_mode": key.mode if key else None,
        "key_confidence": key.confidence if key else 0.0,
        "camelot": key.camelot if key else None,
        "key_en": keys.name_en(key.tonic, key.mode) if key else None,
        "key_fr": keys.name_fr(key.tonic, key.mode) if key else None,
        "loudness": round(loudness, 1) if loudness is not None else round(rms_db, 1),
        "loudness_unit": "LUFS" if loudness is not None else "dBFS",
        "energy": _energy(y, SR, rms_db, onset_env),
        "peaks": [],
    }
    if with_waveform:
        try:
            result["peaks"] = waveform_peaks(path, duration)
        except AnalysisError:
            result["peaks"] = peaks_from_signal(y)
    return result
