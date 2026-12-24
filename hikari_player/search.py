"""Model typed buat hasil pencarian plugin LavaSearch (``/v4/loadsearch``).

Endpoint ini ditambahkan plugin LavaSearch
(https://github.com/topi314/LavaSearch); sumber pencariannya (Spotify,
Apple Music, Deezer, dll) datang dari plugin source seperti LavaSrc.
Hasilnya dipisah per tipe: ``tracks``, ``albums``, ``artists``,
``playlists``, ``texts``.

Parsingnya TOLERAN: item yang bentuknya rusak dilewati, field yang
hilang diganti default. Struktur antar sumber bisa beda-beda, jadi
library nggak boleh crash gara-gara satu item aneh. Payload mentah
tetap disimpan di ``SearchResult.raw`` buat jaga-jaga.
"""

from __future__ import annotations

import logging
import typing as t
from dataclasses import dataclass, field

from hikari_player.track import Track

__all__ = ("SearchResult", "SearchAlbum", "SearchArtist", "SearchPlaylist", "SearchText")

_log = logging.getLogger("hikari_player.search")


def _as_str(value: t.Any) -> str | None:
    return value if isinstance(value, str) else None


def _as_int(value: t.Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            return None
    return None


def _info_of(item: dict[str, t.Any]) -> dict[str, t.Any]:
    """Ambil dict ``info`` dari item hasil search; fallback ke item itu sendiri (bentuk flat)."""
    info = item.get("info")
    return info if isinstance(info, dict) else item


def _plugin_info_of(item: dict[str, t.Any]) -> dict[str, t.Any]:
    plugin_info = item.get("pluginInfo")
    return plugin_info if isinstance(plugin_info, dict) else {}


def _field(item: dict[str, t.Any], *names: str) -> t.Any:
    """Cari field di ``info`` dulu, lalu di ``pluginInfo`` (metadata LavaSrc ada di sana)."""
    info = _info_of(item)
    plugin_info = _plugin_info_of(item)
    for name in names:
        if info.get(name) is not None:
            return info[name]
        if plugin_info.get(name) is not None:
            return plugin_info[name]
    return None


def _tracks_of(item: dict[str, t.Any]) -> list[Track]:
    return _parse_tracks(item.get("tracks"))


def _parse_tracks(payload: t.Any) -> list[Track]:
    """Parse list track payload; item rusak dilewati (dicatat di log debug)."""
    if not isinstance(payload, list):
        return []
    tracks: list[Track] = []
    for item in payload:
        try:
            tracks.append(Track.from_payload(item))
        except Exception:
            _log.debug("Item track hasil search rusak, dilewati: %r", item)
    return tracks


@dataclass(slots=True, frozen=True)
class SearchAlbum:
    """Satu album dari hasil ``loadsearch``."""

    name: str | None = None
    author: str | None = None
    url: str | None = None
    artwork_url: str | None = None
    total_tracks: int | None = None
    selected_track: int | None = None
    tracks: list[Track] = field(default_factory=list)
    """Track-track di album ini. Di hasil loadsearch LavaSearch ini selalu kosong."""
    plugin_info: dict[str, t.Any] = field(default_factory=dict)

    @classmethod
    def from_payload(cls, payload: t.Any) -> "SearchAlbum | None":
        if not isinstance(payload, dict):
            return None
        return cls(
            name=_as_str(_field(payload, "name")),
            author=_as_str(_field(payload, "author")),
            url=_as_str(_field(payload, "url", "uri")),
            artwork_url=_as_str(_field(payload, "artworkUrl")),
            total_tracks=_as_int(_field(payload, "totalTracks")),
            selected_track=_as_int(_field(payload, "selectedTrack")),
            tracks=_tracks_of(payload),
            plugin_info=_plugin_info_of(payload),
        )


@dataclass(slots=True, frozen=True)
class SearchArtist:
    """Satu artist dari hasil ``loadsearch``."""

    name: str | None = None
    url: str | None = None
    artwork_url: str | None = None
    selected_track: int | None = None
    tracks: list[Track] = field(default_factory=list)
    """Track populer artist ini. Di hasil loadsearch LavaSearch ini selalu kosong."""
    plugin_info: dict[str, t.Any] = field(default_factory=dict)

    @classmethod
    def from_payload(cls, payload: t.Any) -> "SearchArtist | None":
        if not isinstance(payload, dict):
            return None
        return cls(
            name=_as_str(_field(payload, "name", "author")),
            url=_as_str(_field(payload, "url", "uri")),
            artwork_url=_as_str(_field(payload, "artworkUrl")),
            selected_track=_as_int(_field(payload, "selectedTrack")),
            tracks=_tracks_of(payload),
            plugin_info=_plugin_info_of(payload),
        )


@dataclass(slots=True, frozen=True)
class SearchPlaylist:
    """Satu playlist dari hasil ``loadsearch``."""

    name: str | None = None
    author: str | None = None
    url: str | None = None
    artwork_url: str | None = None
    total_tracks: int | None = None
    selected_track: int | None = None
    tracks: list[Track] = field(default_factory=list)
    plugin_info: dict[str, t.Any] = field(default_factory=dict)

    @classmethod
    def from_payload(cls, payload: t.Any) -> "SearchPlaylist | None":
        if not isinstance(payload, dict):
            return None
        return cls(
            name=_as_str(_field(payload, "name")),
            author=_as_str(_field(payload, "author")),
            url=_as_str(_field(payload, "url", "uri")),
            artwork_url=_as_str(_field(payload, "artworkUrl")),
            total_tracks=_as_int(_field(payload, "totalTracks")),
            selected_track=_as_int(_field(payload, "selectedTrack")),
            tracks=_tracks_of(payload),
            plugin_info=_plugin_info_of(payload),
        )


@dataclass(slots=True, frozen=True)
class SearchText:
    """Satu hasil pencarian teks/saran (tipe ``text``) dari ``loadsearch``."""

    text: str = ""
    plugin_info: dict[str, t.Any] = field(default_factory=dict)

    @classmethod
    def from_payload(cls, payload: t.Any) -> "SearchText | None":
        if isinstance(payload, str):
            return cls(text=payload)
        if not isinstance(payload, dict):
            return None
        # Field plugin di item text namanya "plugin" (bukan "pluginInfo").
        plugin = payload.get("plugin")
        return cls(
            text=_as_str(payload.get("text")) or "",
            plugin_info=plugin if isinstance(plugin, dict) else _plugin_info_of(payload),
        )


def _parse_items(payload: t.Any, factory: t.Callable[[t.Any], t.Any]) -> list[t.Any]:
    if not isinstance(payload, list):
        return []
    items = []
    for item in payload:
        parsed = factory(item)
        if parsed is not None:
            items.append(parsed)
    return items


@dataclass(slots=True, frozen=True)
class SearchResult:
    """Hasil utuh ``/v4/loadsearch``, sudah dipisah per tipe."""

    tracks: list[Track] = field(default_factory=list)
    albums: list[SearchAlbum] = field(default_factory=list)
    artists: list[SearchArtist] = field(default_factory=list)
    playlists: list[SearchPlaylist] = field(default_factory=list)
    texts: list[SearchText] = field(default_factory=list)
    plugin_info: dict[str, t.Any] = field(default_factory=dict)
    """Data tambahan plugin di level atas response (field ``plugin``)."""
    raw: dict[str, t.Any] = field(default_factory=dict)
    """Payload mentah aslinya, buat field yang belum dimodelkan."""

    @classmethod
    def from_payload(cls, payload: t.Any) -> "SearchResult":
        """Bikin dari payload mentah ``loadsearch``. Payload bukan dict -> hasil kosong."""
        if not isinstance(payload, dict):
            return cls()
        return cls(
            tracks=_parse_tracks(payload.get("tracks")),
            albums=_parse_items(payload.get("albums"), SearchAlbum.from_payload),
            artists=_parse_items(payload.get("artists"), SearchArtist.from_payload),
            playlists=_parse_items(payload.get("playlists"), SearchPlaylist.from_payload),
            texts=_parse_items(payload.get("texts"), SearchText.from_payload),
            plugin_info=payload.get("plugin") if isinstance(payload.get("plugin"), dict) else {},
            raw=payload,
        )

    @property
    def is_empty(self) -> bool:
        """True kalau nggak ada hasil sama sekali di semua tipe."""
        return not (self.tracks or self.albums or self.artists or self.playlists or self.texts)
