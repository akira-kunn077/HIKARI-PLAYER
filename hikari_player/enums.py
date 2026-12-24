"""Enums yang merepresentasikan konstanta dari protokol Lavalink v4."""

from __future__ import annotations

import enum

__all__ = (
    "LoadType",
    "NodeState",
    "EventType",
    "Severity",
    "LoopMode",
    "AutoPlayMode",
    "TrackSource",
)


class LoadType(str, enum.Enum):
    """Hasil dari endpoint `/v4/loadtracks`."""

    TRACK = "track"
    PLAYLIST = "playlist"
    SEARCH = "search"
    EMPTY = "empty"
    ERROR = "error"


class NodeState(enum.IntEnum):
    """State koneksi sebuah Lavalink node."""

    DISCONNECTED = 0
    CONNECTING = 1
    CONNECTED = 2
    RECONNECTING = 3


class EventType(str, enum.Enum):
    """Tipe event yang dikirim lewat WebSocket dispatch."""

    READY = "ready"
    STATS = "stats"
    PLAYER_UPDATE = "playerUpdate"
    TRACK_START = "TrackStartEvent"
    TRACK_END = "TrackEndEvent"
    TRACK_EXCEPTION = "TrackExceptionEvent"
    TRACK_STUCK = "TrackStuckEvent"
    WEBSOCKET_CLOSED = "WebSocketClosedEvent"
    # Event plugin LavaLyrics (butuh plugin aktif di server Lavalink)
    LYRICS_FOUND = "LyricsFoundEvent"
    LYRICS_NOT_FOUND = "LyricsNotFoundEvent"
    LYRICS_LINE = "LyricsLineEvent"
    # Event plugin SponsorBlock (butuh plugin aktif di server Lavalink)
    # Catatan: type SponsorBlock TIDAK pakai akhiran "Event" (beda dari event inti Lavalink).
    SEGMENTS_LOADED = "SegmentsLoaded"
    SEGMENT_SKIPPED = "SegmentSkipped"
    CHAPTERS_LOADED = "ChaptersLoaded"
    CHAPTER_STARTED = "ChapterStarted"
    CHAPTERS_LOAD_FAILED = "ChaptersLoadFailed"


class Severity(str, enum.Enum):
    """Severity dari exception yang dilempar Lavalink."""

    COMMON = "common"
    SUSPICIOUS = "suspicious"
    FAULT = "fault"


class LoopMode(enum.Enum):
    """Mode pengulangan (loop) untuk player."""

    NONE = "none"
    """Tidak ada pengulangan — queue habis ya selesai."""

    TRACK = "track"
    """Ulangi track yang sedang diputar terus-menerus."""

    QUEUE = "queue"
    """Setelah track terakhir, mulai lagi dari awal queue."""


class AutoPlayMode(enum.Enum):
    """
    Mode autoplay — kontrol perilaku bot saat queue user habis.

    * DISABLED — bot berhenti total saat queue kosong.
    * PARTIAL  — bot putar dari ``player.auto_queue`` kalau sudah diisi manual;
                 tidak cari lagu secara otomatis.
    * ENABLED  — bot cari lagu related via search, isi ``player.auto_queue``,
                 dan putar otomatis.
    """

    DISABLED = "disabled"
    PARTIAL = "partial"
    ENABLED = "enabled"


class TrackSource(str, enum.Enum):
    """
    Sumber pencarian track. Nilai string-nya adalah prefix identifier Lavalink.
    Beberapa source butuh plugin LavaSrc aktif di server Lavalink.
    """

    YOUTUBE = "ytsearch"
    YOUTUBE_MUSIC = "ytmsearch"
    SOUNDCLOUD = "scsearch"
    SPOTIFY = "spsearch"
    APPLE_MUSIC = "amsearch"
    DEEZER = "dzsearch"
    # Source tambahan LavaSrc (butuh plugin + source-nya diaktifkan di server)
    YANDEX_MUSIC = "ymsearch"
    VK_MUSIC = "vksearch"
    JIOSAAVN = "jssearch"
    TIDAL = "tdsearch"
    QOBUZ = "qbsearch"

    def build(self, query: str) -> str:
        """Buat identifier lengkap buat di-pass ke ``node.rest.load_tracks()``."""
        return f"{self.value}:{query}"

    @classmethod
    def from_name(cls, name: str) -> "TrackSource":
        """Konversi nama user-friendly (misal 'yt', 'sc') ke enum."""
        _map: dict[str, "TrackSource"] = {
            "youtube": cls.YOUTUBE,
            "yt": cls.YOUTUBE,
            "youtubemusic": cls.YOUTUBE_MUSIC,
            "ytm": cls.YOUTUBE_MUSIC,
            "soundcloud": cls.SOUNDCLOUD,
            "sc": cls.SOUNDCLOUD,
            "spotify": cls.SPOTIFY,
            "sp": cls.SPOTIFY,
            "applemusic": cls.APPLE_MUSIC,
            "am": cls.APPLE_MUSIC,
            "deezer": cls.DEEZER,
            "dz": cls.DEEZER,
            "yandexmusic": cls.YANDEX_MUSIC,
            "yandex": cls.YANDEX_MUSIC,
            "ym": cls.YANDEX_MUSIC,
            "vkmusic": cls.VK_MUSIC,
            "vk": cls.VK_MUSIC,
            "jiosaavn": cls.JIOSAAVN,
            "js": cls.JIOSAAVN,
            "tidal": cls.TIDAL,
            "td": cls.TIDAL,
            "qobuz": cls.QOBUZ,
            "qb": cls.QOBUZ,
        }
        return _map.get(name.lower().replace(" ", "").replace("_", ""), cls.YOUTUBE)
