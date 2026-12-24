"""
Hikari-native event classes untuk hikari_player.

Dispatch otomatis dari ``Cluster`` tiap kali ada event Lavalink masuk.
Bisa didengarkan langsung via ``@bot.listen()``.

``hikari.Event`` di hikari 2.x pakai attrs di bawahnya — gunakan plain class
dengan ``__init__`` eksplisit supaya tidak konflik dengan ``@dataclass``.

Contoh::

    @bot.listen(hikari_player.PlayerTrackStartEvent)
    async def on_track_start(event: hikari_player.PlayerTrackStartEvent) -> None:
        print(f"Mulai putar: {event.track.info.title} di guild {event.guild_id}")

    @bot.listen(hikari_player.PlayerTrackEndEvent)
    async def on_track_end(event: hikari_player.PlayerTrackEndEvent) -> None:
        if event.may_start_next:
            print("Track selesai, lanjut ke berikutnya")

    @bot.listen(hikari_player.PlayerEmptyEvent)
    async def on_queue_empty(event: hikari_player.PlayerEmptyEvent) -> None:
        print(f"Queue habis di guild {event.guild_id}")
"""

from __future__ import annotations

import typing as t

import hikari

if t.TYPE_CHECKING:
    from hikari_player.lyrics import Lyrics, LyricsLine
    from hikari_player.node import Node
    from hikari_player.sponsorblock import Chapter, Segment
    from hikari_player.track import Track

__all__ = (
    "PlayerTrackStartEvent",
    "PlayerTrackEndEvent",
    "PlayerTrackExceptionEvent",
    "PlayerTrackStuckEvent",
    "PlayerEmptyEvent",
    "PlayerQueueEndEvent",
    "NodeReadyEvent",
    "NodeDisconnectedEvent",
    "StatsUpdateEvent",
    "ExtraEvent",
    "PlayerInactiveEvent",
    "PlayerVoiceClosedEvent",
    "PlayerLyricsFoundEvent",
    "PlayerLyricsNotFoundEvent",
    "PlayerLyricsLineEvent",
    "PlayerSegmentsLoadedEvent",
    "PlayerSegmentSkippedEvent",
    "PlayerChaptersLoadedEvent",
    "PlayerChapterStartedEvent",
    "PlayerChaptersLoadFailedEvent",
)


class PlayerTrackStartEvent(hikari.Event):
    """Dikirim saat Lavalink mulai memutar sebuah track."""

    __slots__ = ("_app", "guild_id", "track")

    def __init__(self, *, app: hikari.RESTAware, guild_id: int, track: "Track") -> None:
        self._app = app
        self.guild_id: int = guild_id
        self.track: Track = track

    @property
    def app(self) -> hikari.RESTAware:
        return self._app


class PlayerTrackEndEvent(hikari.Event):
    """
    Dikirim saat track selesai / berhenti / di-skip.

    ``reason`` bisa berupa: ``finished``, ``loadFailed``, ``stopped``,
    ``replaced``, ``cleanup``.
    """

    __slots__ = ("_app", "guild_id", "track", "reason")

    def __init__(self, *, app: hikari.RESTAware, guild_id: int, track: "Track", reason: str) -> None:
        self._app = app
        self.guild_id: int = guild_id
        self.track: Track = track
        self.reason: str = reason

    @property
    def app(self) -> hikari.RESTAware:
        return self._app

    @property
    def may_start_next(self) -> bool:
        """``True`` kalau bot seharusnya lanjut ke track berikutnya."""
        return self.reason in ("finished", "loadFailed")


class PlayerTrackExceptionEvent(hikari.Event):
    """Dikirim saat Lavalink menemui error saat memutar track."""

    __slots__ = ("_app", "guild_id", "track", "message", "severity", "cause")

    def __init__(
        self,
        *,
        app: hikari.RESTAware,
        guild_id: int,
        track: "Track",
        message: str,
        severity: str,
        cause: str,
    ) -> None:
        self._app = app
        self.guild_id: int = guild_id
        self.track: Track = track
        self.message: str = message
        self.severity: str = severity
        self.cause: str = cause

    @property
    def app(self) -> hikari.RESTAware:
        return self._app


class PlayerTrackStuckEvent(hikari.Event):
    """Dikirim saat track stuck lebih dari ``threshold_ms`` milidetik."""

    __slots__ = ("_app", "guild_id", "track", "threshold_ms")

    def __init__(self, *, app: hikari.RESTAware, guild_id: int, track: "Track", threshold_ms: int) -> None:
        self._app = app
        self.guild_id: int = guild_id
        self.track: Track = track
        self.threshold_ms: int = threshold_ms

    @property
    def app(self) -> hikari.RESTAware:
        return self._app


class PlayerEmptyEvent(hikari.Event):
    """
    Dikirim saat queue player habis dan tidak ada track yang main.
    Di-dispatch dari ``player._on_track_end()`` setelah queue terkonfirmasi kosong.
    """

    __slots__ = ("_app", "guild_id")

    def __init__(self, *, app: hikari.RESTAware, guild_id: int) -> None:
        self._app = app
        self.guild_id: int = guild_id

    @property
    def app(self) -> hikari.RESTAware:
        return self._app


PlayerQueueEndEvent = PlayerEmptyEvent
"""Alias untuk ``PlayerEmptyEvent``."""


class NodeReadyEvent(hikari.Event):
    """
    Dikirim saat sebuah Node berhasil connect (atau reconnect) ke Lavalink
    dan menerima Ready OP. Bisa terjadi berkali-kali sepanjang umur bot.
    """

    __slots__ = ("_app", "node", "resumed", "session_id")

    def __init__(self, *, app: hikari.RESTAware, node: "Node", resumed: bool, session_id: str) -> None:
        self._app = app
        self.node: "Node" = node
        self.resumed: bool = resumed
        self.session_id: str = session_id

    @property
    def app(self) -> hikari.RESTAware:
        return self._app


class NodeDisconnectedEvent(hikari.Event):
    """
    Dikirim saat koneksi WebSocket ke sebuah Node putus (bukan ditutup
    sengaja lewat ``Cluster.remove_node`` / ``Cluster.close``).
    hikari_player akan tetap otomatis mencoba reconnect di background;
    event ini cuma buat notifikasi/logging/monitoring.
    """

    __slots__ = ("_app", "node")

    def __init__(self, *, app: hikari.RESTAware, node: "Node") -> None:
        self._app = app
        self.node: "Node" = node

    @property
    def app(self) -> hikari.RESTAware:
        return self._app


class StatsUpdateEvent(hikari.Event):
    """Dikirim tiap kali Lavalink mengirim OP `stats` (player count, CPU, memory, dll) untuk sebuah Node."""

    __slots__ = ("_app", "node", "data")

    def __init__(self, *, app: hikari.RESTAware, node: "Node", data: dict[str, t.Any]) -> None:
        self._app = app
        self.node: "Node" = node
        self.data: dict[str, t.Any] = data

    @property
    def app(self) -> hikari.RESTAware:
        return self._app


class ExtraEvent(hikari.Event):
    """
    Dikirim saat Lavalink mengirim payload `op: event` dengan `type` yang
    nggak dikenali hikari_player — biasanya event custom dari plugin
    (contoh: segment skip dari SponsorBlock). Cek dokumentasi plugin yang
    bersangkutan buat tahu struktur ``data``.
    """

    __slots__ = ("_app", "node", "guild_id", "data")

    def __init__(self, *, app: hikari.RESTAware, node: "Node", guild_id: int, data: dict[str, t.Any]) -> None:
        self._app = app
        self.node: "Node" = node
        self.guild_id: int = guild_id
        self.data: dict[str, t.Any] = data

    @property
    def app(self) -> hikari.RESTAware:
        return self._app


class PlayerInactiveEvent(hikari.Event):
    """
    Dikirim saat sebuah Player dianggap "nganggur" — dipicu oleh salah satu:

    * ``inactive_timeout`` habis (nggak ada track yang main sekian detik), atau
    * ``inactive_channel_tokens`` habis (sekian track berturut-turut main
      padahal voice channel kosong dari member non-bot).

    hikari_player tidak otomatis disconnect — tangani sendiri di listener-nya,
    misalnya panggil ``player.destroy()``.
    """

    __slots__ = ("_app", "guild_id", "reason")

    def __init__(self, *, app: hikari.RESTAware, guild_id: int, reason: str) -> None:
        self._app = app
        self.guild_id: int = guild_id
        self.reason: str = reason
        """Salah satu dari: ``"timeout"``, ``"empty_channel"``."""

    @property
    def app(self) -> hikari.RESTAware:
        return self._app


class PlayerVoiceClosedEvent(hikari.Event):
    """
    Dikirim saat koneksi voice Lavalink -> Discord buat sebuah guild ditutup (``WebSocketClosedEvent`` dari Lavalink).

    Kode yang umum (voice gateway Discord):

    * ``4014`` — bot di-disconnect / dipindah / channel dihapus (biasanya disertai VOICE_STATE_UPDATE bot).
    * ``4006`` — session voice udah nggak valid -> harus handshake ulang (join ulang).
    * ``4009`` — session voice timeout -> harus handshake ulang.
    * ``4015`` / ``4000`` / ``1006`` — voice server crash / error: Lavalink biasanya coba nyambung sendiri.

    hikari_player nggak otomatis ngapa-ngapain; tangani sendiri di listener-nya.
    """

    __slots__ = ("_app", "guild_id", "code", "reason", "by_remote")

    def __init__(self, *, app: hikari.RESTAware, guild_id: int, code: int, reason: str, by_remote: bool) -> None:
        self._app = app
        self.guild_id: int = guild_id
        self.code: int = code
        self.reason: str = reason
        self.by_remote: bool = by_remote

    @property
    def app(self) -> hikari.RESTAware:
        return self._app


# --------------------------------------------------------------------- #
# Event plugin LavaLyrics (lirik live) — butuh plugin aktif di Lavalink
# dan player sudah subscribe lewat ``player.subscribe_lyrics()``.
# --------------------------------------------------------------------- #


class PlayerLyricsFoundEvent(hikari.Event):
    """Lirik lagu yang lagi main ketemu (plugin LavaLyrics, ``LyricsFoundEvent``)."""

    __slots__ = ("_app", "node", "guild_id", "lyrics", "data")

    def __init__(
        self,
        *,
        app: hikari.RESTAware,
        node: "Node",
        guild_id: int,
        lyrics: "Lyrics | None",
        data: dict[str, t.Any],
    ) -> None:
        self._app = app
        self.node: Node = node
        self.guild_id: int = guild_id
        self.lyrics: Lyrics | None = lyrics
        """Model typed-nya; ``None`` kalau payload liriknya nggak berbentuk dict."""
        self.data: dict[str, t.Any] = data
        """Payload mentah dari Lavalink, buat jaga-jaga field yang belum dimodelkan."""

    @property
    def app(self) -> hikari.RESTAware:
        return self._app


class PlayerLyricsNotFoundEvent(hikari.Event):
    """Lirik lagu yang lagi main nggak ketemu (plugin LavaLyrics, ``LyricsNotFoundEvent``)."""

    __slots__ = ("_app", "node", "guild_id", "data")

    def __init__(
        self, *, app: hikari.RESTAware, node: "Node", guild_id: int, data: dict[str, t.Any]
    ) -> None:
        self._app = app
        self.node: Node = node
        self.guild_id: int = guild_id
        self.data: dict[str, t.Any] = data

    @property
    def app(self) -> hikari.RESTAware:
        return self._app


class PlayerLyricsLineEvent(hikari.Event):
    """
    Baris lirik baru tercapai pas lagu jalan (plugin LavaLyrics, ``LyricsLineEvent``).

    ``skipped`` True kalau baris ini terlewati gara-gara seek, bukan karena
    lagu berjalan normal sampai ke baris itu.
    """

    __slots__ = ("_app", "node", "guild_id", "line_index", "line", "skipped", "data")

    def __init__(
        self,
        *,
        app: hikari.RESTAware,
        node: "Node",
        guild_id: int,
        line_index: int,
        line: "LyricsLine",
        skipped: bool,
        data: dict[str, t.Any],
    ) -> None:
        self._app = app
        self.node: Node = node
        self.guild_id: int = guild_id
        self.line_index: int = line_index
        self.line: LyricsLine = line
        self.skipped: bool = skipped
        self.data: dict[str, t.Any] = data

    @property
    def app(self) -> hikari.RESTAware:
        return self._app


# --------------------------------------------------------------------- #
# Event plugin SponsorBlock — butuh plugin aktif di Lavalink dan
# kategori sudah di-set lewat ``player.set_sponsorblock_categories()``.
# --------------------------------------------------------------------- #


class PlayerSegmentsLoadedEvent(hikari.Event):
    """Daftar segmen SponsorBlock buat lagu yang lagi main sudah dimuat (type ``SegmentsLoaded``)."""

    __slots__ = ("_app", "node", "guild_id", "segments", "data")

    def __init__(
        self,
        *,
        app: hikari.RESTAware,
        node: "Node",
        guild_id: int,
        segments: "list[Segment]",
        data: dict[str, t.Any],
    ) -> None:
        self._app = app
        self.node: Node = node
        self.guild_id: int = guild_id
        self.segments: list[Segment] = segments
        self.data: dict[str, t.Any] = data

    @property
    def app(self) -> hikari.RESTAware:
        return self._app


class PlayerSegmentSkippedEvent(hikari.Event):
    """Satu segmen (sponsor/intro/dll) baru saja di-skip otomatis (type ``SegmentSkipped``)."""

    __slots__ = ("_app", "node", "guild_id", "segment", "data")

    def __init__(
        self,
        *,
        app: hikari.RESTAware,
        node: "Node",
        guild_id: int,
        segment: "Segment",
        data: dict[str, t.Any],
    ) -> None:
        self._app = app
        self.node: Node = node
        self.guild_id: int = guild_id
        self.segment: Segment = segment
        self.data: dict[str, t.Any] = data

    @property
    def app(self) -> hikari.RESTAware:
        return self._app


class PlayerChaptersLoadedEvent(hikari.Event):
    """Daftar chapter video yang lagi main sudah dimuat (type ``ChaptersLoaded``)."""

    __slots__ = ("_app", "node", "guild_id", "chapters", "data")

    def __init__(
        self,
        *,
        app: hikari.RESTAware,
        node: "Node",
        guild_id: int,
        chapters: "list[Chapter]",
        data: dict[str, t.Any],
    ) -> None:
        self._app = app
        self.node: Node = node
        self.guild_id: int = guild_id
        self.chapters: list[Chapter] = chapters
        self.data: dict[str, t.Any] = data

    @property
    def app(self) -> hikari.RESTAware:
        return self._app


class PlayerChapterStartedEvent(hikari.Event):
    """Chapter baru mulai di video yang lagi main (type ``ChapterStarted``)."""

    __slots__ = ("_app", "node", "guild_id", "chapter", "data")

    def __init__(
        self,
        *,
        app: hikari.RESTAware,
        node: "Node",
        guild_id: int,
        chapter: "Chapter",
        data: dict[str, t.Any],
    ) -> None:
        self._app = app
        self.node: Node = node
        self.guild_id: int = guild_id
        self.chapter: Chapter = chapter
        self.data: dict[str, t.Any] = data

    @property
    def app(self) -> hikari.RESTAware:
        return self._app


class PlayerChaptersLoadFailedEvent(hikari.Event):
    """Chapter video gagal dimuat, jadi nggak ketahuan ada chapter atau nggak (type ``ChaptersLoadFailed``)."""

    __slots__ = ("_app", "node", "guild_id", "message", "data")

    def __init__(
        self,
        *,
        app: hikari.RESTAware,
        node: "Node",
        guild_id: int,
        message: str,
        data: dict[str, t.Any],
    ) -> None:
        self._app = app
        self.node: Node = node
        self.guild_id: int = guild_id
        self.message: str = message
        self.data: dict[str, t.Any] = data

    @property
    def app(self) -> hikari.RESTAware:
        return self._app
