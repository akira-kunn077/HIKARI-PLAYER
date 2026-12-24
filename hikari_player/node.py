"""Satu Lavalink node = 1 REST client + 1 WebSocket client + stats buat load balancing."""

from __future__ import annotations

import logging
import typing as t

from hikari_player.enums import EventType, NodeState
from hikari_player.rest import RESTClient
from hikari_player.ws import WebSocketClient

if t.TYPE_CHECKING:
    from hikari_player.cluster import Cluster
    from hikari_player.search import SearchResult

__all__ = ("Node",)

_log = logging.getLogger("hikari_player.node")


class Node:
    """
    Satu instance server Lavalink. Nyimpen session_id (dari Ready OP),
    stats terbaru (buat penalty scoring), dan jumlah player yang lagi
    ditanganin node ini.
    """

    def __init__(
        self,
        cluster: "Cluster",
        *,
        name: str,
        host: str,
        port: int,
        password: str,
        secure: bool = False,
    ) -> None:
        self.cluster = cluster
        self.name = name
        self.host = host
        self.port = port
        self.secure = secure

        self.rest = RESTClient(host=host, port=port, password=password, secure=secure)
        self._ws: WebSocketClient | None = None
        self._password = password

        self.session_id: str | None = None
        self.stats: dict[str, t.Any] = {}
        self._player_guild_ids: set[int] = set()

    # ------------------------------------------------------------------ #
    # Lifecycle
    # ------------------------------------------------------------------ #

    async def connect(self) -> None:
        await self.rest.start()
        self._ws = WebSocketClient(
            host=self.host,
            port=self.port,
            password=self._password,
            user_id=self.cluster.user_id,
            secure=self.secure,
            on_dispatch=self._handle_dispatch,
            on_disconnect=self._handle_disconnect,
        )
        await self._ws.connect()

    async def _handle_disconnect(self, delay: float = 0.0) -> None:
        """Dipanggil WebSocketClient begitu koneksi yang tadinya CONNECTED putus."""
        self.session_id = None
        await self.cluster.dispatch_node_disconnected(self, delay)

    async def disconnect(self) -> None:
        if self._ws is not None:
            await self._ws.close()
        await self.rest.close()

    @property
    def state(self) -> NodeState:
        return self._ws.state if self._ws is not None else NodeState.DISCONNECTED

    @property
    def is_available(self) -> bool:
        return self.state is NodeState.CONNECTED and self.session_id is not None

    @property
    def player_count(self) -> int:
        return len(self._player_guild_ids)

    # ------------------------------------------------------------------ #
    # Load-balancing score — makin kecil makin diprioritaskan
    # ------------------------------------------------------------------ #

    @property
    def penalty(self) -> float:
        """
        Skor penalty sederhana berdasarkan jumlah player & CPU load sistem.
        Node dengan penalty terendah dipilih buat player baru.
        """
        if not self.is_available:
            return float("inf")

        cpu = self.stats.get("cpu", {}).get("systemLoad", 0.0)
        players = self.stats.get("playingPlayers", self.player_count)
        return (players * 1.0) + (cpu * 100.0)

    # ------------------------------------------------------------------ #
    # Raw WebSocket send
    # ------------------------------------------------------------------ #

    async def send(self, data: dict[str, t.Any]) -> None:
        """
        Kirim payload JSON mentah ke Lavalink node via WebSocket.
        Berguna buat custom Lavalink plugin yang pakai OP di luar REST.

        Raise ``RuntimeError`` kalau node belum terhubung.
        """
        if self._ws is None:
            raise RuntimeError(f"Node '{self.name}' belum punya WebSocket client")
        await self._ws.send(data)

    # ------------------------------------------------------------------ #
    # Search helper
    # ------------------------------------------------------------------ #

    async def search(
        self,
        query: str,
        source: "TrackSource | str | None" = "ytsearch",
    ) -> "list[Track]":
        """
        Shorthand pencarian track.

        Parameters
        ----------
        query:
            Teks yang mau dicari.
        source:
            Enum ``TrackSource`` atau string prefix (misal ``"ytsearch"``).
            Default: YouTube.

        Returns
        -------
        list[Track]
            Daftar hasil pencarian (kosong kalau tidak ada hasil).
        """
        from hikari_player.enums import TrackSource
        from hikari_player.track import Track  # noqa: F401

        if query.startswith(("http://", "https://")):
            identifier = query
        elif isinstance(source, TrackSource):
            identifier = source.build(query)
        elif isinstance(source, str) and source:
            identifier = f"{source}:{query}"
        else:
            # source None/kosong (mis. default Track.search): anggap YouTube.
            identifier = TrackSource.YOUTUBE.build(query)

        result = await self.rest.load_tracks(identifier)
        return result.tracks

    async def load_search_typed(
        self,
        query: str,
        *,
        source: "TrackSource | str | None" = None,
        types: t.Sequence[str] = ("track", "album", "artist", "playlist", "text"),
    ) -> "SearchResult":
        """
        Pencarian lanjutan typed lewat plugin LavaSearch (``/v4/loadsearch``).

        Hasilnya model ``SearchResult`` yang sudah dipisah per tipe
        (tracks/albums/artists/playlists/texts). Butuh plugin LavaSearch
        (+ source seperti LavaSrc) aktif di server Lavalink.

        Query LavaSearch butuh prefix sumber (mis. ``spsearch:...``).
        Kasih ``source=TrackSource.SPOTIFY`` biar prefix-nya ditambahin
        otomatis, atau tulis sendiri prefix-nya di ``query``.
        """
        from hikari_player.enums import TrackSource

        if isinstance(source, TrackSource):
            query = source.build(query)
        elif isinstance(source, str) and source:
            query = f"{source}:{query}"
        return await self.rest.load_search_typed(query, types=types)

    # ------------------------------------------------------------------ #
    # Dispatch handling
    # ------------------------------------------------------------------ #

    async def _handle_dispatch(self, payload: dict[str, t.Any]) -> None:
        op = payload.get("op")

        if op == "ready":
            self.session_id = payload["sessionId"]
            resumed = payload.get("resumed", False)
            _log.info("Music server: [%s / v4] is ready to use!", self.name)
            _log.debug("Node %s session=%s resumed=%s", self.name, self.session_id, resumed)
            if self._ws is not None:
                self._ws.set_resume_session(self.session_id)  # reconnect berikutnya minta resume session ini
            try:
                await self.rest.update_session(self.session_id, resuming=True)
            except Exception:
                # Gagal ngaktifin resume bukan alasan buat nganggap node ini rusak (tapi player nggak bisa di-resume).
                _log.warning("Node %s: gagal ngaktifin resume session", self.name, exc_info=True)
            await self.cluster.dispatch_node_ready(self, resumed=resumed, session_id=self.session_id)
            if resumed:
                # Koneksi WS putus-nyambung lagi & Lavalink berhasil resume session-nya.
                # Kita mungkin kelewat beberapa event selama putus -> resync state player.
                await self.cluster.dispatch_resume(self)
            else:
                # Session baru (node restart / session lama expired): player lama di node ini udah nggak ada.
                await self.cluster.dispatch_session_reset(self)
            return

        if op == "stats":
            self.stats = payload
            await self.cluster.dispatch_stats(self, payload)
            return

        if op == "playerUpdate":
            guild_id = int(payload["guildId"])
            await self.cluster.dispatch_player_update(guild_id, payload)
            return

        if op == "event":
            guild_id = int(payload["guildId"])
            event_type = payload.get("type")

            if event_type == EventType.TRACK_END.value:
                self._player_guild_ids.discard(guild_id)
            elif event_type == EventType.TRACK_START.value:
                self._player_guild_ids.add(guild_id)

            known = {
                EventType.TRACK_START.value,
                EventType.TRACK_END.value,
                EventType.TRACK_EXCEPTION.value,
                EventType.TRACK_STUCK.value,
                EventType.WEBSOCKET_CLOSED.value,
            }
            if event_type not in known:
                # Kemungkinan besar event custom dari plugin (mis. SponsorBlock segment skip).
                _log.debug("Event tipe '%s' nggak dikenal dari node %s, forward sebagai ExtraEvent", event_type, self.name)
                await self.cluster.dispatch_extra_event(self, guild_id, payload)
                return

            await self.cluster.dispatch_track_event(guild_id, payload, node=self)
            return

        _log.debug("Payload tidak dikenal dari node %s: %s", self.name, payload)
