"""Schémas d'entrée de l'API (pydantic). Les chaînes vides des formulaires deviennent None pour les dates/nombres."""
from __future__ import annotations

from datetime import date
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, field_validator


def _blank_to_none(v: Any) -> Any:
    return None if isinstance(v, str) and not v.strip() else v


class TrackIn(BaseModel):
    title: Optional[str] = Field(default=None, max_length=200)
    main_artists: Optional[str] = None
    feat_artists: Optional[str] = None
    producers: Optional[str] = None
    bpm: Optional[float] = Field(default=None, ge=20, le=400)
    musical_key: Optional[str] = None
    duration: Optional[str] = None          # "3:25" ou secondes
    status: Optional[Literal["idee", "ecriture", "enregistre", "mixe", "masterise", "sorti"]] = None
    isrc: Optional[str] = None
    release_date: Optional[date] = None
    distributor: Optional[str] = None
    spotify_url: Optional[str] = None
    apple_url: Optional[str] = None
    youtube_url: Optional[str] = None
    deezer_url: Optional[str] = None
    master_path: Optional[str] = None
    instru_path: Optional[str] = None
    stems_path: Optional[str] = None
    cover_path: Optional[str] = None
    lyrics: Optional[str] = None
    notes: Optional[str] = None
    epk_hidden: Optional[bool] = None

    _blank = field_validator("bpm", "release_date", "status", mode="before")(_blank_to_none)

    @field_validator("duration", mode="before")
    @classmethod
    def _duration(cls, v: Any) -> Any:
        if v is None:
            return None
        return str(v)


class ProjectIn(BaseModel):
    title: Optional[str] = Field(default=None, max_length=200)
    kind: Optional[Literal["single", "ep", "album", "mixtape"]] = None
    artists: Optional[str] = None
    release_date: Optional[date] = None
    distributor: Optional[str] = None
    upc: Optional[str] = None
    cover_path: Optional[str] = None
    notes: Optional[str] = None

    _blank = field_validator("release_date", "kind", mode="before")(_blank_to_none)


class TracklistIn(BaseModel):
    track_ids: list[int]


class ContributorIn(BaseModel):
    legal_name: str = ""
    artist_name: str = ""
    roles: list[str] = []
    pro: str = ""
    ipi: str = ""
    email: str = ""
    lyrics_share: float = Field(default=0, ge=0, le=100)
    music_share: float = Field(default=0, ge=0, le=100)
    master_share: float = Field(default=0, ge=0, le=100)

    _blank = field_validator("lyrics_share", "music_share", "master_share", mode="before")(
        lambda v: 0 if v in (None, "") else v)


class SplitsIn(BaseModel):
    contributors: list[ContributorIn]
    split_date: Optional[date] = None
    instrumental: bool = False

    _blank = field_validator("split_date", mode="before")(_blank_to_none)


class PlanIn(BaseModel):
    track_id: Optional[int] = None
    project_id: Optional[int] = None
    title: Optional[str] = None
    release_date: date
    template_id: Optional[int] = None

    _blank = field_validator("track_id", "project_id", "template_id", mode="before")(_blank_to_none)


class PlanPatch(BaseModel):
    title: Optional[str] = None
    release_date: Optional[date] = None
    notes: Optional[str] = None

    _blank = field_validator("release_date", mode="before")(_blank_to_none)


class TaskIn(BaseModel):
    title: Optional[str] = Field(default=None, max_length=200)
    category: Optional[str] = None
    due_date: Optional[date] = None
    span_days: Optional[int] = Field(default=None, ge=1, le=120)
    status: Optional[Literal["a_faire", "en_cours", "fait", "ignore"]] = None
    note: Optional[str] = None

    _blank = field_validator("due_date", "span_days", "status", mode="before")(_blank_to_none)


class TemplateTaskIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    category: str = "Organisation"
    offset_days: int = Field(ge=-365, le=365)
    span_days: int = Field(default=1, ge=1, le=120)
    note: str = ""


class TemplateIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = ""
    is_default: bool = False
    tasks: list[TemplateTaskIn] = []


class LicenseIn(BaseModel):
    direction: Literal["vente", "achat"] = "vente"
    license_type: Literal["mp3", "wav", "stems", "exclusive"] = "mp3"
    beat_title: str = Field(min_length=1, max_length=200)
    track_id: Optional[int] = None
    producer_legal: str = ""
    producer_artist: str = ""
    producer_email: str = ""
    producer_address: str = ""
    licensee_legal: str = ""
    licensee_artist: str = ""
    licensee_email: str = ""
    licensee_address: str = ""
    price: float = Field(default=0, ge=0)
    stream_limit: Optional[int] = Field(default=None, ge=0)
    sales_limit: Optional[int] = Field(default=None, ge=0)
    video_limit: Optional[int] = Field(default=None, ge=0)
    radio: bool = False
    credit_text: str = ""
    producer_music_share: float = Field(default=50, ge=0, le=100)
    producer_publishing_share: float = Field(default=0, ge=0, le=100)
    producer_master_share: float = Field(default=0, ge=0, le=100)
    duration_years: Optional[int] = Field(default=None, ge=1, le=99)
    territory: str = "Monde entier"
    effective_date: Optional[date] = None
    extra_clauses: str = ""

    _blank = field_validator("track_id", "stream_limit", "sales_limit", "video_limit", "duration_years",
                             "effective_date", mode="before")(_blank_to_none)
    _price = field_validator("price", "producer_music_share", "producer_publishing_share",
                             "producer_master_share", mode="before")(lambda v: 0 if v in (None, "") else v)


class SettingsIn(BaseModel):
    artist_name: Optional[str] = None
    legal_name: Optional[str] = None
    email: Optional[str] = None
    booking_email: Optional[str] = None
    phone: Optional[str] = None
    city: Optional[str] = None
    address: Optional[str] = None
    tagline: Optional[str] = None
    bio: Optional[str] = None
    bio_short: Optional[str] = None
    instagram: Optional[str] = None
    tiktok: Optional[str] = None
    youtube: Optional[str] = None
    spotify_artist: Optional[str] = None
    apple_artist: Optional[str] = None
    deezer_artist: Optional[str] = None
    website: Optional[str] = None
    pro: Optional[str] = None
    ipi: Optional[str] = None
    distributor: Optional[str] = None
