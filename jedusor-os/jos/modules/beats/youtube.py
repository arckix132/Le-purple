"""Accès YouTube via la bibliothèque Python yt_dlp (pas de sous-process).

Tout passe par `YoutubeDL` (remplaçable dans les tests) :
    search("Ninho type beat", 15)        -> entrées « plates » (sans téléchargement)
    channel_uploads("@beatmaker", 15)    -> derniers uploads d'une chaîne
    video_info(url)                      -> métadonnées complètes d'une vidéo
    download(url, dossier, "mp3", cb)    -> (chemin du fichier audio, métadonnées)
"""
from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, urlparse

from .analysis import FFMPEG_HINT, ffmpeg_path

log = logging.getLogger("jos.beats")

try:  # import paresseux toléré : le module reste utilisable (bibliothèque locale) sans yt-dlp
    from yt_dlp import YoutubeDL  # type: ignore
    from yt_dlp.utils import DownloadCancelled  # type: ignore
except Exception:  # pragma: no cover - dépend de l'installation
    YoutubeDL = None  # type: ignore[assignment,misc]

    class DownloadCancelled(Exception):  # type: ignore[no-redef]
        pass


class YouTubeError(Exception):
    """Erreur lisible (vidéo indisponible, réseau, ffmpeg manquant…)."""


class Cancelled(Exception):
    pass


class _QuietLogger:
    """yt-dlp écrit sinon sur stdout ; on redirige vers le log de l'app."""

    def debug(self, msg: str) -> None:
        pass

    def info(self, msg: str) -> None:
        pass

    def warning(self, msg: str) -> None:
        log.debug("yt-dlp: %s", msg)

    def error(self, msg: str) -> None:
        log.info("yt-dlp: %s", msg)


def version() -> str | None:
    try:
        from yt_dlp.version import __version__  # type: ignore
        return __version__
    except Exception:
        return None


def _require() -> Any:
    if YoutubeDL is None:
        raise YouTubeError("yt-dlp n'est pas installé : pip install -U yt-dlp")
    return YoutubeDL


def _base_opts(**extra: Any) -> dict[str, Any]:
    opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "logger": _QuietLogger(),
        "socket_timeout": 20,
        "retries": 3,
        "extractor_retries": 2,
        "skip_download": False,
    }
    ffmpeg = ffmpeg_path()
    if ffmpeg:
        opts["ffmpeg_location"] = str(Path(ffmpeg).parent)
    opts.update(extra)
    return opts


_ANSI = re.compile(r"\x1b\[[0-9;]*m")


def clean_error(exc: BaseException | str) -> str:
    """Message yt-dlp brut -> phrase compréhensible."""
    text = _ANSI.sub("", str(exc)).strip()
    text = re.sub(r"^(ERROR:\s*)+", "", text)
    low = text.lower()
    if "ffmpeg" in low and ("not found" in low or "not installed" in low or "ffprobe" in low):
        return FFMPEG_HINT
    if "not a bot" in low or "confirm you" in low:
        return ("YouTube demande une vérification anti-robot. Réessaie plus tard, "
                "ou mets à jour yt-dlp : pip install -U yt-dlp")
    if "sign in to confirm your age" in low or "age-restricted" in low:
        return "Vidéo soumise à une limite d'âge : téléchargement impossible sans compte"
    if "private video" in low:
        return "Vidéo privée"
    if "video unavailable" in low or "this video is not available" in low or "has been removed" in low:
        return "Vidéo indisponible (supprimée, privée ou bloquée dans ton pays)"
    if any(s in low for s in ("getaddrinfo", "name or service not known", "nodename nor servname",
                              "network is unreachable", "timed out", "connection refused", "unable to download webpage",
                              "failed to resolve", "temporary failure in name resolution")):
        return "YouTube injoignable : vérifie ta connexion internet"
    if "unsupported url" in low:
        return "Lien non reconnu : colle l'adresse d'une vidéo, d'une playlist ou d'une chaîne YouTube"
    if "http error 403" in low or "http error 429" in low:
        return "YouTube refuse la requête (403/429). Réessaie plus tard ou mets à jour yt-dlp : pip install -U yt-dlp"
    return text[:300] or "Erreur inconnue de yt-dlp"


# --------------------------------------------------------------------------- URLs

def split_urls(text: str) -> list[str]:
    """Extrait les liens d'un collage (un par ligne, séparés par espaces ou virgules)."""
    found = []
    for token in re.split(r"[\s,;]+", text or ""):
        token = token.strip().strip("<>\"'")
        if not token:
            continue
        if not re.match(r"^https?://", token, re.I):
            if re.match(r"^(www\.|m\.|music\.)?(youtube\.com|youtu\.be)/", token, re.I):
                token = "https://" + token
            else:
                continue
        if token not in found:
            found.append(token)
    return found


def video_id_from_url(url: str) -> str | None:
    try:
        parsed = urlparse(url)
    except ValueError:
        return None
    host = (parsed.hostname or "").lower()
    if host.endswith("youtu.be"):
        vid = parsed.path.strip("/").split("/")[0]
        return vid or None
    if "youtube" in host:
        if parsed.path == "/watch":
            return (parse_qs(parsed.query).get("v") or [None])[0]
        m = re.match(r"^/(shorts|embed|live|v)/([\w-]{6,})", parsed.path)
        if m:
            return m.group(2)
    return None


def is_collection_url(url: str) -> bool:
    """Playlist ou chaîne (plusieurs vidéos) plutôt qu'une vidéo seule."""
    if video_id_from_url(url):
        return False
    parsed = urlparse(url)
    path = parsed.path or ""
    return ("list=" in (parsed.query or "") or path.startswith("/playlist")
            or bool(re.match(r"^/(@[^/]+|channel/|c/|user/)", path)))


def channel_url(value: str) -> str:
    """'@beatmaker', 'youtube.com/@beatmaker', '/channel/UC…' -> URL de l'onglet Vidéos."""
    value = (value or "").strip()
    if value.startswith("@"):
        return f"https://www.youtube.com/{value}/videos"
    if not re.match(r"^https?://", value):
        value = "https://" + value.lstrip("/")
    value = value.split("?")[0].rstrip("/")
    if re.search(r"/(videos|shorts|streams|featured|playlists)$", value):
        value = value.rsplit("/", 1)[0]
    return value + "/videos"


# --------------------------------------------------------------------------- métadonnées

def _upload_date(info: dict[str, Any]) -> str | None:
    raw = info.get("upload_date") or info.get("release_date")
    if raw and re.fullmatch(r"\d{8}", str(raw)):
        raw = str(raw)
        return f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    ts = info.get("timestamp") or info.get("release_timestamp")
    if ts:
        try:
            return datetime.fromtimestamp(float(ts), tz=timezone.utc).date().isoformat()
        except (OverflowError, OSError, ValueError):
            return None
    return None


def _thumbnail(info: dict[str, Any], vid: str | None) -> str | None:
    if vid:  # URL stable et légère, toujours dispo
        return f"https://i.ytimg.com/vi/{vid}/mqdefault.jpg"
    if info.get("thumbnail"):
        return info["thumbnail"]
    thumbs = info.get("thumbnails") or []
    return thumbs[-1].get("url") if thumbs else None


def meta(info: dict[str, Any], parent: dict[str, Any] | None = None) -> dict[str, Any]:
    """Normalise une entrée yt-dlp (complète ou plate) dans notre format."""
    parent = parent or {}
    raw_id = str(info.get("id") or "")
    vid = raw_id if re.fullmatch(r"[\w-]{11}", raw_id) else None
    # URL canonique pour une vidéo YouTube ; sinon ce que yt-dlp a donné.
    url = (f"https://www.youtube.com/watch?v={vid}" if vid
           else info.get("webpage_url") or info.get("original_url") or info.get("url") or "")
    return {
        "video_id": vid or raw_id or None,
        "title": info.get("title") or info.get("fulltitle") or "Sans titre",
        "channel": info.get("channel") or info.get("uploader") or parent.get("channel") or parent.get("uploader"),
        "channel_url": info.get("channel_url") or info.get("uploader_url") or parent.get("channel_url"),
        "url": url,
        "duration": float(info["duration"]) if info.get("duration") else None,
        "views": int(info["view_count"]) if info.get("view_count") is not None else None,
        "upload_date": _upload_date(info),
        "thumbnail": _thumbnail(info, vid),
        "description": (info.get("description") or "")[:2000],
        "live": info.get("live_status") in ("is_live", "is_upcoming") or bool(info.get("is_live")),
    }


def _extract(url: str, flat: bool = False, playlistend: int | None = None) -> dict[str, Any]:
    cls = _require()
    opts = _base_opts(skip_download=True)
    if flat:
        opts["extract_flat"] = "in_playlist"
    if playlistend:
        opts["playlistend"] = playlistend
    try:
        with cls(opts) as ydl:
            info = ydl.extract_info(url, download=False)
    except Exception as exc:
        raise YouTubeError(clean_error(exc)) from exc
    if not info:
        raise YouTubeError("Aucune donnée renvoyée par YouTube")
    return info


def search(query: str, n: int = 15, by_date: bool = True) -> list[dict[str, Any]]:
    """Recherche YouTube (les plus récentes d'abord par défaut)."""
    prefix = f"ytsearchdate{n}" if by_date else f"ytsearch{n}"
    info = _extract(f"{prefix}:{query}", flat=True)
    return [meta(e) for e in (info.get("entries") or []) if e]


def channel_uploads(channel: str, n: int = 15) -> list[dict[str, Any]]:
    info = _extract(channel_url(channel), flat=True, playlistend=n)
    entries = [e for e in (info.get("entries") or []) if e][:n]
    return [meta(e, parent=info) for e in entries]


def video_info(url: str) -> dict[str, Any]:
    return meta(_extract(url))


def expand(url: str) -> list[dict[str, Any]]:
    """Playlist / chaîne -> liste des vidéos (métadonnées plates)."""
    info = _extract(url, flat=True)
    if info.get("_type") in ("playlist", "multi_video") or info.get("entries") is not None:
        return [meta(e, parent=info) for e in (info.get("entries") or []) if e]
    return [meta(info)]


def download(url: str, dest: Path, audio_format: str = "mp3",
             progress: Callable[[float, str], bool | None] | None = None) -> tuple[Path, dict[str, Any]]:
    """Télécharge l'audio et le convertit (MP3 320k ou WAV) dans `dest`.

    `progress(fraction, message)` est appelé régulièrement ; s'il renvoie False, on annule.
    """
    cls = _require()
    if not ffmpeg_path():
        raise YouTubeError(FFMPEG_HINT)
    dest.mkdir(parents=True, exist_ok=True)
    codec = "wav" if audio_format == "wav" else "mp3"

    def report(fraction: float, message: str) -> None:
        if progress and progress(fraction, message) is False:
            raise DownloadCancelled("Annulé")

    def on_progress(d: dict[str, Any]) -> None:
        if d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            done = d.get("downloaded_bytes") or 0
            frac = (done / total) if total else 0.0
            report(0.05 + 0.75 * min(1.0, frac), "Téléchargement")
        elif d.get("status") == "finished":
            report(0.8, "Conversion")

    def on_postprocess(d: dict[str, Any]) -> None:
        if d.get("status") == "started" and d.get("postprocessor") == "ExtractAudio":
            report(0.82, f"Conversion en {codec.upper()}")

    extract_pp: dict[str, Any] = {"key": "FFmpegExtractAudio", "preferredcodec": codec}
    if codec == "mp3":
        extract_pp["preferredquality"] = "320"
    opts = _base_opts(
        format="bestaudio/best",
        paths={"home": str(dest), "temp": str(dest)},
        outtmpl="%(id)s.%(ext)s",
        noplaylist=True,
        overwrites=True,
        postprocessors=[extract_pp, {"key": "FFmpegMetadata", "add_metadata": True}],
        progress_hooks=[on_progress],
        postprocessor_hooks=[on_postprocess],
    )
    report(0.02, "Connexion à YouTube")
    try:
        with cls(opts) as ydl:
            info = ydl.extract_info(url, download=True)
    except DownloadCancelled as exc:
        raise Cancelled() from exc
    except Cancelled:
        raise
    except Exception as exc:
        raise YouTubeError(clean_error(exc)) from exc
    if not info:
        raise YouTubeError("Aucune donnée renvoyée par YouTube")
    if info.get("entries"):  # lien de playlist passé par erreur : on prend la 1re vidéo
        info = next(e for e in info["entries"] if e)

    path = None
    for req in info.get("requested_downloads") or []:
        if req.get("filepath") and Path(req["filepath"]).exists():
            path = Path(req["filepath"])
    if path is None:
        candidates = sorted(dest.glob(f"{info.get('id')}.*"))
        preferred = [c for c in candidates if c.suffix.lower() == f".{codec}"]
        path = (preferred or candidates or [None])[0]
    if path is None or not path.exists():
        raise YouTubeError("Téléchargement terminé mais fichier audio introuvable (conversion ffmpeg échouée ?)")
    return path, meta(info)
