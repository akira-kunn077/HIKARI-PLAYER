"""Cluster: pintu masuk utama library. Pegang semua Node & routing guild->node."""

from __future__ import annotations

import logging
import typing as t

import hikari

from hikari_player.exceptions import NoAvailableNodeError
from hikari_player.events import (
    TrackEndEvent,
    TrackExceptionEvent,
    TrackStartEvent,
    TrackStuckEvent,
    WebSocketClosedEvent,
    parse_event,
)
from hikari_player.enums import EventType
from hikari_player.hikari_events import (
    ExtraEvent,
    NodeDisconnectedEvent,
    NodeReadyEvent,
    PlayerChapterStartedEvent,
    PlayerChaptersLoadFailedEvent,
    PlayerChaptersLoadedEvent,
    PlayerLyricsFoundEvent,
    PlayerLyricsLineEvent,
    PlayerLyricsNotFoundEvent,
    PlayerSegmentSkippedEvent,
    PlayerSegmentsLoadedEvent,
    PlayerTrackEndEvent,
    PlayerTrackExceptionEvent,
    PlayerTrackStartEvent,
    PlayerTrackStuckEvent,
    PlayerVoiceClosedEvent,
    StatsUpdateEvent,
)
from hikari_player.lyrics import Lyrics, LyricsLine
from hikari_player.sponsorblock import Chapter, Segment
from hikari_player.node import Node

__all__ = ("Cluster",)

_log = logging.getLogger("hikari_player.cluster")

DispatchCallback = t.Callable[[int, dict[str, t.Any]], t.Awaitable[None]]


class Cluster:
    """
    Mengelola sekumpulan Lavalink node. Setiap guild "sticky" ke satu node
    (guild_id -> Node) sampai node itu down, baru di-failover ke node lain.
    """

    def __init__(self, bot: hikari.GatewayBot, *, user_id: int | None = None) -> None:
        self.bot = bot
        self._user_id = user_id
        self._nodes: dict[str, Node] = {}
        self._guild_node_map: dict[int, str] = {}

        # menyimpan voice state/server update sementara sampai keduanya lengkap
        self._voice_state_cache: dict[int, dict[str, t.Any]] = {}

        self._track_event_listeners: list[DispatchCallback] = []
        self._player_update_listeners: list[DispatchCallback] = []

        ResumeCallback = t.Callable[["Node"], t.Awaitable[None]]
        self._resume_listeners: list[ResumeCallback] = []

        NodeCallback = t.Callable[["Node"], t.Awaitable[None]]
        self._disconnect_listeners: list[NodeCallback] = []  # node putus koneksi
        self._session_reset_listeners: list[NodeCallback] = []  # node konek lagi tapi session lama hilang (restart/expired)

        EmptyChannelCallback = t.Callable[[int, int], t.Awaitable[None]]
        self._empty_channel_listeners: list[EmptyChannelCallback] = []

        BotVoiceChangeCallback = t.Callable[[int, "int | None", "int | None"], t.Awaitable[None]]
        self._bot_voice_change_listeners: list[BotVoiceChangeCallback] = []

        bot.subscribe(hikari.VoiceStateUpdateEvent, self._on_voice_state_update)
        bot.subscribe(hikari.VoiceServerUpdateEvent, self._on_voice_server_update)

    @property
    def user_id(self) -> int:
        if self._user_id is None:
            raise RuntimeError("user_id belum diset — pastikan bot sudah ShardReadyEvent sebelum connect node.")
        return self._user_id

    def _current_user_id(self) -> int | None:
        """
        user_id bot tanpa raise. ``user_id`` baru keisi pas node pertama ditambahin, jadi handler voice nggak boleh
        pakai property itu langsung: sebelum node pertama konek (mis. node publik lagi down pas start), SEMUA
        VoiceStateUpdate bakal meledak dan state voice bot nggak pernah ke-cache.
        """
        if self._user_id is not None:
            return self._user_id
        me = self.bot.get_me()
        return me.id if me is not None else None

    # ------------------------------------------------------------------ #
    # Node management
    # ------------------------------------------------------------------ #

    async def add_node(
        self,
        *,
        name: str,
        host: str,
        port: int,
        password: str,
        secure: bool = False,
    ) -> Node:
        if self._user_id is None:
            me = self.bot.get_me()
            if me is None:
                raise RuntimeError("Bot belum ready, tidak bisa dapat user_id. Tunggu ShardReadyEvent dulu.")
            self._user_id = me.id

        node = Node(self, name=name, host=host, port=port, password=password, secure=secure)
        await node.connect()
        self._nodes[name] = node
        _log.debug("Node '%s' ditambahkan ke cluster (%s:%s)", name, host, port)
        return node

    async def remove_node(self, name: str) -> None:
        node = self._nodes.pop(name, None)
        if node is not None:
            await node.disconnect()
            # failover semua guild yang nempel di node ini
            affected = [g for g, n in self._guild_node_map.items() if n == name]
            for guild_id in affected:
                del self._guild_node_map[guild_id]
                _log.warning("Guild %s kehilangan node '%s', perlu re-assign", guild_id, name)

    async def close(self) -> None:
        for node in list(self._nodes.values()):
            await node.disconnect()
        self._nodes.clear()

    def get_node(self, name: str) -> Node | None:
        return self._nodes.get(name)

    @property
    def nodes(self) -> list[Node]:
        return list(self._nodes.values())

    # ------------------------------------------------------------------ #
    # Node selection (load balancing)
    # ------------------------------------------------------------------ #

    def best_node(self) -> Node:
        """Pilih node dengan penalty terendah di antara yang available."""
        available = [n for n in self._nodes.values() if n.is_available]
        if not available:
            raise NoAvailableNodeError("Tidak ada node yang connected & ready di cluster ini.")
        return min(available, key=lambda n: n.penalty)

    def node_for_guild(self, guild_id: int) -> Node:
        """Ambil node yang sudah ditempel ke guild ini, atau pilih baru kalau belum ada."""
        name = self._guild_node_map.get(guild_id)
        if name is not None:
            node = self._nodes.get(name)
            if node is not None and node.is_available:
                return node
            # node lama down -> failover
            _log.warning("Node '%s' untuk guild %s tidak available, memilih node baru", name, guild_id)

        node = self.best_node()
        self._guild_node_map[guild_id] = node.name
        return node

    def is_home_node_available(self, guild_id: int) -> bool:
        """True kalau node "rumah" guild ini lagi konek & siap. (Nggak milih/ngubah assignment node.)"""
        name = self._guild_node_map.get(guild_id)
        node = self._nodes.get(name) if name is not None else None
        return node is not None and node.is_available

    def set_guild_node(self, guild_id: int, node_name: str) -> Node:
        """
        Paksa assign guild ke node tertentu (override load-balancing
        otomatis). Dipakai buat command manual `!node <nama>` -- misalnya
        buat ngetes satu-satu node publik yang beda apa masih jalan.
        Raise `KeyError` kalau node_name nggak ketemu di cluster.
        """
        node = self._nodes.get(node_name)
        if node is None:
            raise KeyError(node_name)
        self._guild_node_map[guild_id] = node.name
        return node

    # ------------------------------------------------------------------ #
    # Voice state routing
    # ------------------------------------------------------------------ #

    def on_empty_channel(
        self,
        callback: "t.Callable[[int, int], t.Awaitable[None]]",
    ) -> None:
        """
        Daftarkan callback yang dipanggil saat voice channel tidak ada user lagi
        (selain bot sendiri). Signature: ``async def cb(guild_id: int, channel_id: int)``
        """
        self._empty_channel_listeners.append(callback)

    def on_bot_voice_change(
        self,
        callback: "t.Callable[[int, int | None, int | None], t.Awaitable[None]]",
    ) -> None:
        """
        Daftarkan callback yang dipanggil saat bot KELUAR dari voice channel (``new_channel_id=None``: di-disconnect,
        channel dihapus, Discord nendang karena koneksi voice mati, dll) atau DIPINDAH ke channel lain.
        Signature: ``async def cb(guild_id: int, old_channel_id: int | None, new_channel_id: int | None)``.
        Join pertama kali (dari nggak di mana-mana ke sebuah channel) TIDAK memicu callback ini.
        """
        self._bot_voice_change_listeners.append(callback)

    async def _check_channel_empty(self, guild_id: int, left_channel_id: int) -> None:
        """Periksa apakah channel yang baru ditinggalkan user kini kosong (tanpa non-bot)."""
        if not self._empty_channel_listeners:
            return

        bot_id = self._current_user_id()
        if bot_id is None:
            return

        bot_vs = self.bot.cache.get_voice_state(guild_id, bot_id)
        if bot_vs is None or bot_vs.channel_id is None:
            return

        if bot_vs.channel_id != left_channel_id:
            return

        voice_states = self.bot.cache.get_voice_states_view_for_guild(guild_id)
        non_bot = [
            vs for uid, vs in voice_states.items()
            if vs.channel_id == left_channel_id and uid != bot_id
        ]
        if non_bot:
            return

        _log.info("Voice channel %s di guild %s sekarang kosong", left_channel_id, guild_id)
        for cb in self._empty_channel_listeners:
            try:
                await cb(guild_id, left_channel_id)
            except Exception:
                _log.exception("Exception di empty_channel handler untuk guild %s", guild_id)

    async def _on_voice_state_update(self, event: hikari.VoiceStateUpdateEvent) -> None:
        state = event.state
        bot_id = self._current_user_id()
        if bot_id is None:
            return

        if state.user_id != bot_id:
            old = event.old_state
            if old is not None and old.channel_id is not None:
                await self._check_channel_empty(state.guild_id, old.channel_id)
            return

        prev_channel_id = self._voice_state_cache.get(state.guild_id, {}).get("channel_id")
        if prev_channel_id is None and event.old_state is not None:
            prev_channel_id = event.old_state.channel_id

        if state.channel_id is None:
            # Bot di-kick / di-disconnect / keluar dari voice channel — bersihkan cache guild ini
            self._voice_state_cache.pop(state.guild_id, None)
            _log.debug("Bot keluar dari voice di guild %s, voice cache dibersihkan", state.guild_id)
            if prev_channel_id is not None:
                await self._call_bot_voice_change(state.guild_id, prev_channel_id, None)
            return

        cache = self._voice_state_cache.setdefault(state.guild_id, {})
        cache["session_id"] = state.session_id
        cache["channel_id"] = state.channel_id

        if prev_channel_id is not None and prev_channel_id != state.channel_id:
            # Dipindah ke channel lain: token/endpoint lama punya channel lama, tunggu VOICE_SERVER_UPDATE baru
            # kalau Discord ngirim; kalau nggak ngirim, kredensial lama tetap dipakai (maybe_send handle).
            await self._call_bot_voice_change(state.guild_id, prev_channel_id, state.channel_id)

        await self._maybe_send_voice_update(state.guild_id)

    async def _call_bot_voice_change(self, guild_id: int, old_channel_id: int | None, new_channel_id: int | None) -> None:
        for cb in self._bot_voice_change_listeners:
            try:
                await cb(guild_id, old_channel_id, new_channel_id)
            except Exception:
                _log.exception("Exception di bot_voice_change handler untuk guild %s", guild_id)

    async def _on_voice_server_update(self, event: hikari.VoiceServerUpdateEvent) -> None:
        cache = self._voice_state_cache.setdefault(event.guild_id, {})
        cache["token"] = event.token

        endpoint = event.raw_endpoint
        if endpoint is not None:
            # Bersihkan format endpoint — Lavalink butuh format bersih tanpa skema atau trailing slash
            endpoint = endpoint.replace("wss://", "").replace("ws://", "")
            endpoint = endpoint.replace("https://", "").replace("http://", "")
            endpoint = endpoint.rstrip("/")
        cache["endpoint"] = endpoint

        await self._maybe_send_voice_update(event.guild_id)

    async def resend_voice_state(self, guild_id: int) -> None:
        """
        Kirim ulang voiceUpdate (token/endpoint/sessionId) yang sudah di-cache buat guild
        ini ke node yang SEKARANG jadi "rumah"-nya (lihat ``node_for_guild``). Dipakai
        ``Player.switch_node`` setelah reassign node supaya node baru dapat kredensial
        voice tanpa perlu Discord kirim ulang VOICE_STATE/VOICE_SERVER update.
        """
        await self._maybe_send_voice_update(guild_id)

    async def _maybe_send_voice_update(self, guild_id: int) -> None:
        cache = self._voice_state_cache.get(guild_id, {})
        required = ("session_id", "token", "endpoint", "channel_id")
        if not all(k in cache and cache[k] is not None for k in required):
            return  # tunggu sampai voice state + voice server lengkap

        try:
            node = self.node_for_guild(guild_id)
        except NoAvailableNodeError:
            # Belum ada node yang siap (mis. baru start). Kredensial voice tetap kesimpen di cache; begitu node
            # ready, PlayerManager.recover() ngirim ulang lewat resend_voice_state().
            _log.warning("Guild %s: belum ada node siap, voiceUpdate ditunda sampai node ready", guild_id)
            return
        if node.session_id is None:
            _log.warning("Node %s belum punya session_id, voiceUpdate ditunda", node.name)
            return

        _log.debug(
            "Kirim voiceUpdate guild=%s endpoint=%s sessionId=%s",
            guild_id,
            cache["endpoint"],
            cache["session_id"],
        )

        try:
            await node.rest.update_player(
                node.session_id,
                guild_id,
                data={
                    "voice": {
                        "token": cache["token"],
                        "endpoint": cache["endpoint"],
                        "sessionId": cache["session_id"],
                        "channelId": str(cache["channel_id"]),
                    }
                },
            )
        except Exception as exc:
            # Jangan dilempar ke event loop hikari (cuma jadi "exception in listener" yang nggak ada yang nanganin).
            # Kalau ini gagal, Lavalink nggak punya koneksi voice -> mode 24/7 watchdog yang ngedeteksi & join ulang.
            _log.warning("Guild %s: gagal kirim voiceUpdate ke node '%s': %s", guild_id, node.name, exc)

    # ------------------------------------------------------------------ #
    # Event dispatch ke listener eksternal (dipakai player.py)
    # ------------------------------------------------------------------ #

    def on_track_event(self, callback: DispatchCallback) -> None:
        self._track_event_listeners.append(callback)

    def on_player_update(self, callback: DispatchCallback) -> None:
        self._player_update_listeners.append(callback)

    def on_resume(self, callback: t.Callable[["Node"], t.Awaitable[None]]) -> None:
        """
        Daftarin callback yang dipanggil pas sebuah node RESUME koneksinya
        (WebSocket putus-nyambung lagi, session Lavalink berhasil di-resume).
        Dipakai `PlayerManager` buat resync state player yang mungkin ketinggalan
        event pas koneksi putus.
        """
        self._resume_listeners.append(callback)

    def on_node_disconnected(self, callback: "t.Callable[[Node], t.Awaitable[None]]") -> None:
        """Callback dipanggil pas sebuah node putus koneksi (dipakai PlayerManager buat failover ke node lain)."""
        self._disconnect_listeners.append(callback)

    def on_session_reset(self, callback: "t.Callable[[Node], t.Awaitable[None]]") -> None:
        """Callback dipanggil pas node konek lagi TAPI session lamanya hilang (player di node itu udah nggak ada)."""
        self._session_reset_listeners.append(callback)

    async def _call_node_listeners(self, listeners: "list[t.Callable[[Node], t.Awaitable[None]]]", node: "Node") -> None:
        for cb in listeners:
            try:
                await cb(node)
            except Exception:
                _log.exception("Exception di node handler '%s' buat node '%s'", getattr(cb, "__name__", repr(cb)), node.name)

    async def dispatch_session_reset(self, node: "Node") -> None:
        await self._call_node_listeners(self._session_reset_listeners, node)

    async def dispatch_resume(self, node: "Node") -> None:
        for cb in self._resume_listeners:
            try:
                await cb(node)
            except Exception:
                _log.exception(
                    "Exception di resume handler '%s' buat node '%s'",
                    getattr(cb, "__name__", repr(cb)), node.name,
                )

    async def dispatch_track_event(self, guild_id: int, payload: dict[str, t.Any], node: "Node | None" = None) -> None:
        for cb in self._track_event_listeners:
            try:
                await cb(guild_id, payload)
            except Exception:
                _log.exception(
                    "Exception di track event handler '%s' untuk guild %s — hook lain tetap jalan",
                    getattr(cb, "__name__", repr(cb)),
                    guild_id,
                )

        try:
            lv_event = parse_event(guild_id, payload)
            if isinstance(lv_event, TrackStartEvent):
                self.bot.dispatch(
                    PlayerTrackStartEvent(app=self.bot, guild_id=guild_id, track=lv_event.track)
                )
            elif isinstance(lv_event, TrackEndEvent):
                self.bot.dispatch(
                    PlayerTrackEndEvent(
                        app=self.bot, guild_id=guild_id, track=lv_event.track, reason=lv_event.reason,
                    )
                )
                # PlayerEmptyEvent di-dispatch dari player._on_track_end()
                # setelah cek queue — bukan di sini
            elif isinstance(lv_event, TrackExceptionEvent):
                self.bot.dispatch(
                    PlayerTrackExceptionEvent(
                        app=self.bot, guild_id=guild_id, track=lv_event.track,
                        message=lv_event.message, severity=lv_event.severity, cause=lv_event.cause,
                    )
                )
            elif isinstance(lv_event, TrackStuckEvent):
                self.bot.dispatch(
                    PlayerTrackStuckEvent(
                        app=self.bot, guild_id=guild_id, track=lv_event.track, threshold_ms=lv_event.threshold_ms,
                    )
                )
            elif isinstance(lv_event, WebSocketClosedEvent):
                home = self._guild_node_map.get(guild_id)
                if node is not None and home is not None and home != node.name:
                    # Event dari node yang bukan rumah guild ini lagi (player basi di node lama): bukan urusan kita.
                    _log.debug("Guild %s: voice-closed dari node '%s' diabaikan (rumah: '%s')", guild_id, node.name, home)
                    return
                _log.warning(
                    "Guild %s: koneksi voice ke Discord ditutup (code=%s, by_remote=%s, reason=%r)",
                    guild_id, lv_event.code, lv_event.by_remote, lv_event.reason,
                )
                self.bot.dispatch(
                    PlayerVoiceClosedEvent(
                        app=self.bot, guild_id=guild_id, code=lv_event.code,
                        reason=lv_event.reason, by_remote=lv_event.by_remote,
                    )
                )
        except Exception:
            _log.exception("Exception dispatch hikari event untuk guild %s", guild_id)

    async def dispatch_player_update(self, guild_id: int, payload: dict[str, t.Any]) -> None:
        for cb in self._player_update_listeners:
            try:
                await cb(guild_id, payload)
            except Exception:
                _log.exception(
                    "Exception di player update handler '%s' untuk guild %s",
                    getattr(cb, "__name__", repr(cb)),
                    guild_id,
                )

    # ------------------------------------------------------------------ #
    # Event dispatch level-node (Ready/Disconnected/Stats/Extra plugin)
    # ------------------------------------------------------------------ #

    async def dispatch_node_ready(self, node: "Node", *, resumed: bool, session_id: str) -> None:
        self.bot.dispatch(
            NodeReadyEvent(app=self.bot, node=node, resumed=resumed, session_id=session_id)
        )

    async def dispatch_node_disconnected(self, node: "Node", delay: float = 0.0) -> None:
        _log.error(
            "[%s / v4] Lost connection - reconnecting in %g second%s.",
            node.name,
            delay,
            "" if delay == 1 else "s",
            extra={"compact": True},  # tampil ringkas ala "❌ Bot#1234 - pesan" (lihat music/logger.py)
        )
        self.bot.dispatch(NodeDisconnectedEvent(app=self.bot, node=node))
        await self._call_node_listeners(self._disconnect_listeners, node)

    async def dispatch_stats(self, node: "Node", payload: dict[str, t.Any]) -> None:
        self.bot.dispatch(StatsUpdateEvent(app=self.bot, node=node, data=payload))

    async def dispatch_extra_event(self, node: "Node", guild_id: int, payload: dict[str, t.Any]) -> None:
        """
        Forward payload `op: event` dari plugin.

        Tipe yang sudah dikenal (LavaLyrics: LyricsFound/NotFound/Line,
        SponsorBlock: SegmentsLoaded/SegmentSkipped/ChaptersLoaded/
        ChapterStarted) di-dispatch sebagai event native Hikari typed.
        ``ExtraEvent`` generik TETAP selalu dikirim juga, supaya listener
        lama yang mengandalkan payload mentah nggak pecah, dan plugin
        lain yang belum dimodelkan tetap lewat jalur yang sama.
        """
        try:
            typed = self._typed_plugin_event(node, guild_id, payload)
        except Exception:
            _log.exception(
                "Gagal parse event plugin typed untuk guild %s (type=%r), ExtraEvent tetap dikirim",
                guild_id, payload.get("type"),
            )
            typed = None
        if typed is not None:
            self.bot.dispatch(typed)
        self.bot.dispatch(ExtraEvent(app=self.bot, node=node, guild_id=guild_id, data=payload))

    def _typed_plugin_event(
        self, node: "Node", guild_id: int, payload: dict[str, t.Any]
    ) -> hikari.Event | None:
        """Ubah payload event plugin yang dikenal jadi event typed. None kalau nggak dikenal."""
        event_type = payload.get("type")
        # SponsorBlock resmi tanpa akhiran "Event"; varian ber-akhiran tetap diterima.
        if isinstance(event_type, str) and event_type.endswith("Event"):
            stripped = event_type[: -len("Event")]
            if stripped in {
                EventType.SEGMENTS_LOADED.value,
                EventType.SEGMENT_SKIPPED.value,
                EventType.CHAPTERS_LOADED.value,
                EventType.CHAPTER_STARTED.value,
                EventType.CHAPTERS_LOAD_FAILED.value,
            }:
                event_type = stripped

        if event_type == EventType.LYRICS_FOUND.value:
            return PlayerLyricsFoundEvent(
                app=self.bot, node=node, guild_id=guild_id,
                lyrics=Lyrics.from_payload(payload.get("lyrics")), data=payload,
            )
        if event_type == EventType.LYRICS_NOT_FOUND.value:
            return PlayerLyricsNotFoundEvent(
                app=self.bot, node=node, guild_id=guild_id, data=payload,
            )
        if event_type == EventType.LYRICS_LINE.value:
            line_index = payload.get("lineIndex")
            return PlayerLyricsLineEvent(
                app=self.bot, node=node, guild_id=guild_id,
                line_index=line_index if isinstance(line_index, int) else 0,
                line=LyricsLine.from_payload(payload.get("line")),
                skipped=bool(payload.get("skipped", False)),
                data=payload,
            )
        if event_type == EventType.SEGMENTS_LOADED.value:
            return PlayerSegmentsLoadedEvent(
                app=self.bot, node=node, guild_id=guild_id,
                segments=Segment.list_from_payload(payload.get("segments")), data=payload,
            )
        if event_type == EventType.SEGMENT_SKIPPED.value:
            return PlayerSegmentSkippedEvent(
                app=self.bot, node=node, guild_id=guild_id,
                segment=Segment.from_payload(payload.get("segment")), data=payload,
            )
        if event_type == EventType.CHAPTERS_LOADED.value:
            return PlayerChaptersLoadedEvent(
                app=self.bot, node=node, guild_id=guild_id,
                chapters=Chapter.list_from_payload(payload.get("chapters")), data=payload,
            )
        if event_type == EventType.CHAPTER_STARTED.value:
            return PlayerChapterStartedEvent(
                app=self.bot, node=node, guild_id=guild_id,
                chapter=Chapter.from_payload(payload.get("chapter")), data=payload,
            )
        if event_type == EventType.CHAPTERS_LOAD_FAILED.value:
            message = payload.get("message")
            return PlayerChaptersLoadFailedEvent(
                app=self.bot, node=node, guild_id=guild_id,
                message=message if isinstance(message, str) else "", data=payload,
            )
        return None
