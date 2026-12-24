"""Data models untuk track & playlist sesuai response Lavalink v4."""

from __future__ import annotations

import typing as t
from dataclasses import dataclass, field

from hikari_player.enums import LoadType

__all__ = (
    "Artist",
    "Album",
    "TrackInfo",
    "Track",
    "PlaylistInfo",
    "LoadResult",
)

if t.TYPE_CHECKING:
    from hikari_player.node import Node
    from hikari_player.enums import TrackSource


@dataclass(slots=True, frozen=True)
class Artist:
    """
    Data artist dari sebuah track — cuma keisi kalau plugin LavaSrc aktif
    di server Lavalink (data diambil dari ``pluginInfo``).
    """

    url: str | None = None
    artwork_url: str | None = None

    @classmethod
    def from_plugin_info(cls, plugin_info: dict[str, t.Any]) -> "Artist":
        return cls(
            url=plugin_info.get("artistUrl"),
            artwork_url=plugin_info.get("artistArtworkUrl"),
        )


@dataclass(slots=True, frozen=True)
class Album:
    """
    Data album dari sebuah track — cuma keisi kalau plugin LavaSrc aktif
    di server Lavalink (data diambil dari ``pluginInfo``).
    """

    name: str | None = None
    url: str | None = None

    @classmethod
    def from_plugin_info(cls, plugin_info: dict[str, t.Any]) -> "Album":
        return cls(
            name=plugin_info.get("albumName"),
            url=plugin_info.get("albumUrl"),
        )


@dataclass(slots=True, frozen=True)
class TrackInfo:
    """Metadata sebuah track (field `info` di response Lavalink)."""

    identifier: str
    is_seekable: bool
    author: str
    length_ms: int
    is_stream: bool
    position_ms: int
    title: str
    source_name: str
    uri: str | None = None
    artwork_url: str | None = None
    isrc: str | None = None

    @classmethod
    def from_payload(cls, payload: dict[str, t.Any]) -> "TrackInfo":
        return cls(
            identifier=payload["identifier"],
            is_seekable=payload["isSeekable"],
            author=payload["author"],
            length_ms=payload["length"],
            is_stream=payload["isStream"],
            position_ms=payload["position"],
            title=payload["title"],
            source_name=payload["sourceName"],
            uri=payload.get("uri"),
            artwork_url=payload.get("artworkUrl"),
            isrc=payload.get("isrc"),
        )


@dataclass(slots=True, frozen=True)
class Track:
    """Satu track yang bisa diputar. `encoded` dipakai buat kirim ke player."""

    encoded: str
    info: TrackInfo
    plugin_info: dict[str, t.Any] = field(default_factory=dict)
    user_data: dict[str, t.Any] = field(default_factory=dict)
    requester_id: int | None = None
    """Bukan bagian dari spek Lavalink — dipakai internal buat queue tracking."""
    recommended: bool = False
    """True kalau track ini didapat dari fitur AutoPlay (bukan dipilih user)."""

    @classmethod
    def from_payload(cls, payload: dict[str, t.Any], *, recommended: bool = False) -> "Track":
        return cls(
            encoded=payload["encoded"],
            info=TrackInfo.from_payload(payload["info"]),
            plugin_info=payload.get("pluginInfo", {}),
            user_data=payload.get("userData", {}),
            recommended=recommended,
        )

    @property
    def artist(self) -> "Artist":
        """Data artist (butuh plugin LavaSrc). Kembalikan objek kosong kalau nggak ada."""
        return Artist.from_plugin_info(self.plugin_info)

    @property
    def album(self) -> "Album":
        """Data album (butuh plugin LavaSrc). Kembalikan objek kosong kalau nggak ada."""
        return Album.from_plugin_info(self.plugin_info)

    @property
    def is_preview(self) -> bool | None:
        """True/False kalau plugin (LavaSrc) melaporkan track ini cuma preview. None kalau nggak diketahui."""
        return self.plugin_info.get("isPreview")

    @property
    def preview_url(self) -> str | None:
        """URL preview dari plugin (LavaSrc), kalau ada."""
        return self.plugin_info.get("previewUrl")

    @staticmethod
    async def search(query: str, node: "Node", *, source: "TrackSource | str | None" = None) -> "list[Track]":
        """
        Shorthand buat cari track — sama seperti ``node.search()`` tapi dipanggil dari Track.

        Contoh::

            tracks = await Track.search("Yoasobi Idol", node)
        """
        return await node.search(query, source=source)


@dataclass(slots=True, frozen=True)
class PlaylistInfo:
    name: str
    selected_track: int
    plugin_info: dict[str, t.Any] = field(default_factory=dict)
    """Data tambahan dari plugin Lavalink (misal LavaSrc: artworkUrl, url, author, dll)."""

    @property
    def artwork_url(self) -> str | None:
        """Artwork URL playlist dari plugin LavaSrc (None kalau tidak pakai plugin itu)."""
        return self.plugin_info.get("artworkUrl")

    @property
    def url(self) -> str | None:
        """URL asli playlist (Spotify, YouTube, dll) dari plugin LavaSrc."""
        return self.plugin_info.get("url")

    @property
    def author(self) -> str | None:
        """Author/creator playlist dari plugin LavaSrc."""
        return self.plugin_info.get("author")

    @classmethod
    def from_payload(cls, payload: dict[str, t.Any]) -> "PlaylistInfo":
        return cls(
            name=payload["name"],
            selected_track=payload["selectedTrack"],
        )

    @classmethod
    def from_full_payload(cls, info_payload: dict[str, t.Any], plugin_info: dict[str, t.Any]) -> "PlaylistInfo":
        """Buat PlaylistInfo dari `data.info` + `data.pluginInfo` sekaligus."""
        return cls(
            name=info_payload["name"],
            selected_track=info_payload["selectedTrack"],
            plugin_info=plugin_info,
        )


@dataclass(slots=True, frozen=True)
class LoadResult:
    """Hasil mentah dari endpoint `/v4/loadtracks`."""

    load_type: LoadType
    tracks: list[Track] = field(default_factory=list)
    playlist_info: PlaylistInfo | None = None
    error_message: str | None = None
    error_severity: str | None = None
    error_cause: str | None = None

    @classmethod
    def from_payload(cls, payload: dict[str, t.Any]) -> "LoadResult":
        load_type = LoadType(payload["loadType"])
        data = payload.get("data")

        if load_type is LoadType.TRACK:
            return cls(load_type=load_type, tracks=[Track.from_payload(data)])

        if load_type is LoadType.PLAYLIST:
            return cls(
                load_type=load_type,
                tracks=[Track.from_payload(t_) for t_ in data["tracks"]],
                playlist_info=PlaylistInfo.from_full_payload(
                    data["info"], data.get("pluginInfo", {})
                ),
            )

        if load_type is LoadType.SEARCH:
            return cls(load_type=load_type, tracks=[Track.from_payload(t_) for t_ in data])

        if load_type is LoadType.ERROR:
            return cls(
                load_type=load_type,
                error_message=data["message"],
                error_severity=data["severity"],
                error_cause=data["cause"],
            )

        # EMPTY
        return cls(load_type=load_type)
