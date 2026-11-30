"""Analyse sur signaux synthétiques : BPM, tonalité, robustesse ; théorie (Camelot)."""
import numpy as np
import pytest

from beats_synth import SR, chords, drums, write_wav
from jos.modules.beats import analysis, keys

C_MAJOR = [["C", "E", "G"], ["F", "A", "C"], ["G", "B", "D"], ["C", "E", "G"]]   # I–IV–V–I
A_MINOR = [["A", "C", "E"], ["D", "F", "A"], ["E", "G", "B"]]                    # i–iv–v


def _octave_close(found, expected, tol=2.0):
    return any(abs(found - expected * r) <= tol * max(1, r) for r in (0.5, 1, 2))


@pytest.mark.parametrize("bpm,half", [(90, False), (140, False), (140, True), (120, False)])
def test_tempo_exact(bpm, half):
    t = analysis.estimate_tempo(drums(bpm, 30, half_time=half).astype(np.float32), SR)
    assert t is not None and abs(t.bpm - bpm) <= 2
    assert t.confidence > 0.5


@pytest.mark.parametrize("bpm", [75, 160, 174])
def test_tempo_octave(bpm):
    t = analysis.estimate_tempo(drums(bpm, 30).astype(np.float32), SR, (70, 180))
    assert _octave_close(t.bpm, bpm)
    assert 70 <= t.bpm <= 180
    assert t.alt and _octave_close(t.alt, bpm)


def test_trap_reports_half_time():
    t = analysis.estimate_tempo(drums(140, 30, half_time=True).astype(np.float32), SR)
    assert t.alt == pytest.approx(70, abs=1)


def test_key_c_major():
    k = analysis.estimate_key(chords(C_MAJOR).astype(np.float32), SR)
    assert (k.tonic, k.mode) == (0, "major")
    assert k.camelot == "8B"


def test_key_a_minor():
    k = analysis.estimate_key(chords(A_MINOR).astype(np.float32), SR)
    assert (k.tonic, k.mode) == (9, "minor")
    assert k.camelot == "8A"
    assert k.confidence > 0.2


def test_key_noise_low_confidence():
    k = analysis.estimate_key(np.random.default_rng(0).standard_normal(SR * 20).astype(np.float32), SR)
    assert k is None or k.confidence < 0.3


def test_analyze_file_full(tmp_path):
    dr = drums(140, 40, half_time=True)
    ch = chords(A_MINOR, chord_seconds=60 / 140 * 4, repeats=8)
    n = min(dr.size, ch.size)
    path = write_wav(tmp_path / "prod.wav", 0.6 * dr[:n] + 0.5 * ch[:n])
    r = analysis.analyze_file(path, segment=30)
    assert abs(r["bpm"] - 140) <= 2
    assert r["camelot"] == "8A" and r["key_en"] == "Am" and r["key_fr"] == "La mineur"
    assert len(r["peaks"]) == 600 and max(r["peaks"]) == 1.0
    assert r["loudness_unit"] in ("LUFS", "dBFS") and -60 < r["loudness"] < 0
    assert 0 <= r["energy"] <= 100
    assert r["duration"] == pytest.approx(n / SR, abs=0.2)


@pytest.mark.parametrize("name,content,msg", [
    ("silence.wav", "silence", "silencieux"),
    ("court.wav", "short", "trop court"),
    ("vide.wav", "empty", "vide"),
    ("casse.mp3", "corrupt", "corrompu"),
])
def test_analyze_errors(tmp_path, name, content, msg):
    path = tmp_path / name
    if content == "silence":
        write_wav(path, np.zeros(SR * 8))
    elif content == "short":
        write_wav(path, drums(120, 1.5))
    elif content == "empty":
        path.write_bytes(b"")
    else:
        path.write_bytes(b"\x00garbage" * 500)
    with pytest.raises(analysis.AnalysisError) as err:
        analysis.analyze_file(path)
    assert msg in str(err.value).lower() or "illisible" in str(err.value).lower()


def test_missing_file():
    with pytest.raises(analysis.AnalysisError, match="introuvable"):
        analysis.analyze_file("/nulle/part.mp3")


def test_camelot_wheel():
    assert keys.camelot(0, "major") == "8B"
    assert keys.camelot(9, "minor") == "8A"
    assert keys.camelot(7, "major") == "9B"
    assert keys.camelot(4, "major") == "12B"
    assert keys.camelot(8, "minor") == "1A"   # Sol♯ mineur
    for code in [f"{n}{l}" for n in range(1, 13) for l in "AB"]:
        assert keys.camelot(*keys.parse_camelot(code)) == code
    assert keys.compatible_camelot("8A") == ["8A", "7A", "9A", "8B"]
    assert keys.compatible_camelot("12B") == ["12B", "11B", "1B", "12A"]
    assert keys.compatible_camelot("1A")[1] == "12A"


def test_key_names_and_parsing():
    assert keys.display(9, "minor") == "La mineur · Am"
    assert keys.display(1, "major") == "Ré♭ majeur · Db"
    assert keys.parse_key_name("F#m") == (6, "minor")
    assert keys.parse_key_name("Bb") == (10, "major")
    assert keys.key_from_title("Dark Type Beat - Nuit | C# Minor | 140 BPM") == (1, "minor")
    assert keys.key_from_title("I Am Legend type beat") is None
    assert keys.bpm_from_title("Ninho type beat 142bpm") == 142
    assert keys.normalize_camelot_list("8A, Em, nope") == ["8A", "9A"]
