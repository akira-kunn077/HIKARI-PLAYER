"""Player per-guild + manager yang menyambungkan Player ke event dari Cluster."""

from __future__ import annotations

import asyncio
import collections
import dataclasses
import logging
import random
import time
import typing as t

import hikari

from hikari_player.cluster import Cluster
from hikari_player.enums import AutoPlayMode, LoopMode, TrackSource
from hikari_player.events import (
    PlayerUpdateEvent,
    TrackEndEvent,
    TrackExceptionEvent,
    TrackStartEvent,
    TrackStuckEvent,
    WebSocketClosedEvent,
    parse_event,
    parse_player_update,
)
from hikari_player.exceptions import NoAvailableNodeError, PlayerNotFoundError, RESTError
from hikari_player.queue import Queue, QueueEmpty  # noqa: F401
from hikari_player.track import Track

if t.TYPE_CHECKING:
    from hikari_player.filters import Filters
    from hikari_player.lyrics import Lyrics

__all__ = ("Player", "PlayerManager")

_log = logging.getLogger("hikari_player.player")


def _same_track(a: "Track", b: "Track") -> bool:
    """Track dianggap sama kalau `encoded` sama ATAU identifier sumbernya sama."""
    return a.encoded == b.encoded or a.info.identifier == b.info.identifier


class Player:
    """
    Representasi satu music player untuk satu guild. Nyimpen queue sendiri,
    dan tiap perubahan state (play/pause/volume/filters/dll) dikirim ke Lavalink
    lewat REST `update_player` di node yang jadi "rumah" guild ini.
    """

    def __init__(self, manager: "PlayerManager", guild_id: int) -> None:
        self._manager = manager
        self.guild_id = guild_id
        self.queue: Queue = Queue()
        self.auto_queue: Queue = Queue()
        """Queue terpisah untuk lagu-lagu autoplay. Diisi otomatis saat autoplay ENABLED,
        atau bisa diisi manual untuk mode PARTIAL."""
        self.current: Track | None = None
        self.volume: int = 100
        self.paused: bool = False
        self.channel_id: int | None = None
        self.position_ms: int = 0
        self.ping_ms: int = -1
        self.connected: bool = False
        self.loop_mode: LoopMode = LoopMode.NONE
        self.autoplay_mode: AutoPlayMode = AutoPlayMode.DISABLED
        self.inactive_timeout: int = 0
        """
        Detik idle (nggak ada track main) sebelum ``PlayerInactiveEvent(reason="timeout")``
        di-dispatch. 0 = nonaktif. Hitung mundur mulai pas track berakhir & queue kosong,
        dibatalkan begitu track baru mulai main.
        """
        self.inactive_channel_tokens: int | None = 3
        """
        Jumlah track berturut-turut yang boleh main sebelum
        ``PlayerInactiveEvent(reason="empty_channel")`` di-dispatch, kalau voice channel-nya
        nggak ada member non-bot. Reset ke nilai ini tiap kali ada member non-bot terdeteksi.
        ``None`` atau <= 0 buat nonaktifin pengecekan ini.
        """
        self.shuffle: bool = False
        self._history: collections.deque[Track] = collections.deque(maxlen=50)
        self._filters: "Filters | None" = None
        self._inactive_timeout_task: "asyncio.Task[None] | None" = None
        self._inactive_tokens_left: int | None = None
        self._leave_expected_until: float = 0.0
        self._connected_at: float = 0.0
        # Buat ekstrapolasi posisi lokal (estimated_position_ms): kapan position_ms
        # terakhir kali diketahui pasti (dari playerUpdate/seek/play/pause/resume).
        self._position_updated_at: float = time.monotonic()
        self._end_time_ms: int | None = None  # batas akhir play() terakhir, kalau ada
        self.lyrics_subscribed: bool = False
        """True setelah ``subscribe_lyrics()`` berhasil (lirik live LavaLyrics aktif)."""

    @property
    def _cluster(self) -> Cluster:
        return self._manager.cluster

    @property
    def is_playing(self) -> bool:
        return self.current is not None and not self.paused

    @property
    def queue_list(self) -> list[Track]:
        """Queue sebagai list (baca saja)."""
        return list(self.queue)

    @property
    def history(self) -> list[Track]:
        """History track yang sudah diputar (paling baru di akhir)."""
        return list(self._history)

    @property
    def queue_total_duration_ms(self) -> int:
        """Total durasi track di queue (stream/durasi tak diketahui diabaikan). Lihat ``Queue.total_duration_ms``."""
        return self.queue.total_duration_ms

    @property
    def remaining_duration_ms(self) -> int:
        """Sisa durasi lagu yang lagi main + total durasi queue, dalam milidetik."""
        remaining = 0
        if self.current is not None and not self.current.info.is_stream:
            length = self.current.info.length_ms
            if length > 0:
                remaining += max(0, length - self.estimated_position_ms)
        return remaining + self.queue.total_duration_ms

    def _note_position(self, position_ms: int) -> None:
        """Catat posisi yang diketahui pasti + waktunya, buat ekstrapolasi lokal."""
        self.position_ms = max(0, int(position_ms))
        self._position_updated_at = time.monotonic()

    @property
    def estimated_position_ms(self) -> int:
        """
        Posisi putar sekarang dalam milidetik, dihitung LOKAL tanpa REST call.

        Berangkat dari ``position_ms`` terakhir yang diketahui pasti
        (playerUpdate/seek/play/pause/resume) ditambah selisih waktu
        monotonik sejak itu. Berhenti nambah saat pause, dan di-clamp ke
        durasi track (atau ``end_time_ms`` kalau play-nya dibatasi).
        Buat posisi yang dijamin akurat dari server, pakai ``fetch_position()``.
        """
        if self.current is None:
            return 0
        position = self.position_ms
        if not self.paused:
            elapsed_ms = int((time.monotonic() - self._position_updated_at) * 1000)
            position += max(0, elapsed_ms)
        position = max(0, position)
        if self._end_time_ms is not None:
            position = min(position, self._end_time_ms)
        info = self.current.info
        if not info.is_stream and info.length_ms > 0:
            position = min(position, info.length_ms)
        return position

    @property
    def position_now_ms(self) -> int:
        """Alias ``estimated_position_ms``."""
        return self.estimated_position_ms

    # ------------------------------------------------------------------ #
    # Voice connection
    # ------------------------------------------------------------------ #

    def expect_voice_leave(self, seconds: float = 10.0) -> None:
        """
        Tandai bahwa bot sengaja keluar/pindah voice dalam ``seconds`` detik ke depan, supaya VOICE_STATE_UPDATE
        yang muncul gara-gara itu nggak dianggap "bot ditendang Discord" (lihat ``Cluster.on_bot_voice_change``).
        """
        self._leave_expected_until = time.monotonic() + seconds

    @property
    def leave_expected(self) -> bool:
        return time.monotonic() < self._leave_expected_until

    @property
    def seconds_since_connect(self) -> float:
        """Berapa detik sejak join voice terakhir (``inf`` kalau belum pernah join)."""
        return time.monotonic() - self._connected_at if self._connected_at else float("inf")

    def note_voice_handshake(self) -> None:
        """Tandai "baru ada perubahan koneksi voice" (mis. habis pindah node) supaya masa tunggu handshake berlaku."""
        self._connected_at = time.monotonic()

    async def connect(self, channel_id: int, *, self_deaf: bool = True, self_mute: bool = False) -> None:
        """Join voice channel."""
        previous = self.channel_id
        self.channel_id = channel_id
        try:
            await self._cluster.bot.update_voice_state(
                self.guild_id, channel_id, self_deaf=self_deaf, self_mute=self_mute
            )
        except BaseException:
            self.channel_id = previous  # gagal join: jangan nyisain channel_id palsu (bot kelihatan "ada di voice")
            raise
        self._connected_at = time.monotonic()

    async def move_to(self, channel_id: int) -> None:
        """Pindah ke voice channel lain tanpa stop track yang sedang main."""
        previous = self.channel_id
        self.channel_id = channel_id
        try:
            await self._cluster.bot.update_voice_state(self.guild_id, channel_id, self_deaf=True)
        except BaseException:
            self.channel_id = previous
            raise
        self._connected_at = time.monotonic()

    async def disconnect(self) -> None:
        self.expect_voice_leave()
        await self._cluster.bot.update_voice_state(self.guild_id, None)
        self.channel_id = None
        self.connected = False

    async def reconnect_voice(self, *, delay: float = 1.0) -> None:
        """
        Paksa handshake voice baru: keluar dari channel lalu masuk lagi ke channel yang SAMA. Lagu, queue, dan
        setting player nggak disentuh (``channel_id`` tetap). Voice server Discord ngasih token/endpoint baru,
        ``Cluster`` otomatis kirim ``voiceUpdate`` ke Lavalink. Dipakai buat nyembuhin koneksi voice yang mati
        (mis. close code 4006/4009) tanpa ngandelin Discord ngirim ulang event sendiri.
        """
        channel_id = self.channel_id
        if channel_id is None:
            raise PlayerNotFoundError(self.guild_id)
        self.expect_voice_leave(delay + 10.0)
        await self._cluster.bot.update_voice_state(self.guild_id, None)
        await asyncio.sleep(delay)
        await self._cluster.bot.update_voice_state(self.guild_id, channel_id, self_deaf=True, self_mute=False)
        self.connected = False
        self._connected_at = time.monotonic()

    async def voice_status(self) -> str:
        """
        Cek ke Lavalink (REST) apakah koneksi voice player ini beneran nyambung ke Discord.

        Return salah satu dari:
        ``"ok"`` (nyambung), ``"disconnected"`` (player ada tapi voice-nya nggak nyambung),
        ``"missing"`` (Lavalink nggak punya player ini sama sekali), ``"unknown"`` (nggak bisa dicek: node down, dll).
        """
        try:
            node = self._cluster.node_for_guild(self.guild_id)
        except NoAvailableNodeError:
            return "unknown"
        if node.session_id is None:
            return "unknown"
        try:
            data = await node.rest.get_player(node.session_id, self.guild_id)
        except RESTError as exc:
            return "missing" if exc.status == 404 else "unknown"
        except Exception:
            return "unknown"
        state = (data or {}).get("state", {}) if isinstance(data, dict) else {}
        return "ok" if state.get("connected") else "disconnected"

    # ------------------------------------------------------------------ #
    # Queue management
    # ------------------------------------------------------------------ #

    def add(self, track: Track) -> None:
        """Tambah track ke akhir queue."""
        self.queue.put(track)

    def add_next(self, track: Track) -> None:
        """Tambah track ke posisi pertama queue (akan diputar setelah track sekarang)."""
        self.queue.put_first(track)

    def clear_queue(self) -> None:
        self.queue.clear()

    def remove(self, index: int) -> Track:
        """Hapus track di posisi ``index`` (0-based). Raise ``IndexError`` kalau di luar range."""
        return self.queue.remove(index)

    def put_at(self, index: int, track: Track) -> None:
        """Sisipkan track di posisi ``index`` (0-based). Index di luar range di-clamp."""
        self.queue.put_at(index, track)

    def move_track(self, from_index: int, to_index: int) -> None:
        """Pindahkan track dari ``from_index`` ke ``to_index`` dalam queue."""
        self.queue.move(from_index, to_index)

    def shuffle_queue(self) -> None:
        """Acak urutan queue sekarang (in-place)."""
        self.queue.shuffle()

    def set_loop(self, mode: LoopMode) -> None:
        self.loop_mode = mode

    def set_shuffle(self, enabled: bool) -> None:
        self.shuffle = enabled

    def queue_filter(self, predicate: t.Callable[[Track], bool]) -> list[Track]:
        """Alias ``player.queue.filter(predicate)`` — backward compat."""
        return self.queue.filter(predicate)

    def queue_find(self, predicate: t.Callable[[Track], bool]) -> Track | None:
        """Alias ``player.queue.find(predicate)`` — backward compat."""
        return self.queue.find(predicate)

    def queue_remove_if(self, predicate: t.Callable[[Track], bool]) -> int:
        """Alias ``player.queue.remove_if(predicate)`` — backward compat."""
        return self.queue.remove_if(predicate)

    # ------------------------------------------------------------------ #
    # Playback control
    # ------------------------------------------------------------------ #

    async def play(
        self,
        track: Track | None = None,
        *,
        replace: bool = True,
        start_position_ms: int | None = None,
        end_time_ms: int | None = None,
        _record_history: bool = True,
    ) -> None:
        """
        Mainkan track tertentu, atau kalau `track=None` ambil dari depan queue.
        Kalau shuffle aktif, ambil track random dari queue.

        Track yang lagi main dan DIGANTI lewat sini (skip manual, tombol next, dll) dicatat ke history, supaya
        ``play_previous()`` bisa balik ke lagu itu. (Kalau lagunya selesai sendiri, ``_on_track_end`` yang nyatet.)

        ``start_position_ms`` / ``end_time_ms`` membatasi potongan yang diputar
        (mis. preview 30 detik: ``start_position_ms=30_000, end_time_ms=60_000``).
        Keduanya dalam milidetik dari awal track dan diteruskan ke Lavalink
        sebagai field ``position`` / ``endTime`` di update player.
        Raise ``ValueError`` kalau negatif atau ``end_time_ms`` <= titik mulai.
        """
        # Validasi SEBELUM ngambil track dari queue, biar track nggak hilang
        # cuma gara-gara parameter batas waktu yang salah.
        if start_position_ms is not None and start_position_ms < 0:
            raise ValueError(f"start_position_ms nggak boleh negatif: {start_position_ms}")
        if end_time_ms is not None:
            if end_time_ms < 0:
                raise ValueError(f"end_time_ms nggak boleh negatif: {end_time_ms}")
            if end_time_ms <= (start_position_ms or 0):
                raise ValueError(
                    f"end_time_ms ({end_time_ms}) harus lebih besar dari titik mulai "
                    f"({start_position_ms or 0})"
                )

        if track is None:
            if not self.queue:
                _log.debug("Queue kosong untuk guild %s, tidak ada yang diputar", self.guild_id)
                return
            if self.shuffle:
                track = self.queue.remove(random.randrange(len(self.queue)))
            else:
                track = self.queue.get()

        node = self._cluster.node_for_guild(self.guild_id)
        if node.session_id is None:
            raise PlayerNotFoundError(self.guild_id)

        data: dict[str, t.Any] = {"track": {"encoded": track.encoded}, "paused": False}
        # "paused": False penting: state pause di Lavalink nempel antar-track, jadi tanpa ini lagu berikutnya
        # (abis di-pause lalu skip / standby 24/7) bakal nyala tapi diem.
        if start_position_ms is not None:
            data["position"] = start_position_ms
        # endTime SELALU dikirim: null me-reset batas akhir dari lagu sebelumnya
        # (menurut spek Lavalink v4, endTime nempel di player sampai di-reset).
        data["endTime"] = end_time_ms

        await node.rest.update_player(
            node.session_id,
            self.guild_id,
            no_replace=not replace,
            data=data,
        )
        if _record_history and self.current is not None and not _same_track(self.current, track):
            self._history.append(self.current)
        self.current = track
        self.paused = False
        self._end_time_ms = end_time_ms
        self._note_position(start_position_ms or 0)

    async def play_search(
        self,
        query: str,
        *,
        source: "TrackSource | str" = TrackSource.YOUTUBE,
        requester_id: int | None = None,
        start_position_ms: int | None = None,
        end_time_ms: int | None = None,
    ) -> Track | None:
        """
        Cari lagu dari teks/URL lalu langsung putar atau antrekan, satu langkah.

        Hasil pencarian pertama yang dipakai. Kalau lagi nggak ada lagu yang
        main, track langsung diputar (``start_position_ms``/``end_time_ms``
        berlaku); kalau lagi ada yang main, track masuk akhir queue seperti
        ``add()`` (batas waktu nggak ikut tersimpan di queue).

        Return track yang diputar/diantrekan, atau ``None`` kalau pencarian
        nggak nemu apa-apa. Raise ``ValueError`` kalau ``query`` kosong.
        """
        query = query.strip()
        if not query:
            raise ValueError("query pencarian kosong")

        node = self._cluster.node_for_guild(self.guild_id)
        if query.startswith(("http://", "https://")):
            # URL langsung: jangan ditempeli prefix pencarian.
            results = (await node.rest.load_tracks(query)).tracks
        else:
            results = await node.search(query, source=source)
        if not results:
            return None

        track = results[0]
        if requester_id is not None:
            track = dataclasses.replace(track, requester_id=requester_id)

        if self.current is None:
            await self.play(
                track,
                start_position_ms=start_position_ms,
                end_time_ms=end_time_ms,
            )
        else:
            self.add(track)
        return track

    async def play_previous(self) -> Track | None:
        """
        Balik ke lagu sebelumnya dari history. Lagu yang lagi main dipindah ke DEPAN queue (jadi nggak hilang, lanjut
        sesudah lagu sebelumnya). Return track yang sekarang diputar, atau None kalau history kosong.
        """
        if not self._history:
            return None
        previous = self._history.pop()
        current = self.current
        try:
            await self.play(previous, _record_history=False)
        except BaseException:
            self._history.append(previous)  # gagal muter: history jangan ilang
            raise
        if current is not None and not _same_track(current, previous):
            self.queue.put_first(current)
        return previous

    async def skip(self) -> None:
        """Skip track sekarang. TrackEndEvent (reason=stopped) akan trigger next play."""
        await self.stop()

    async def skip_to(self, index: int) -> None:
        """
        Skip langsung ke track di posisi `index` dalam queue (0-based).
        Track sebelum index tersebut dibuang dari queue.
        """
        if index < 0 or index >= len(self.queue):
            raise IndexError(f"Index {index} di luar range queue (panjang: {len(self.queue)})")
        lst = list(self.queue)
        track = lst[index]
        self.queue._reset(lst[index + 1:])
        await self.play(track)

    async def stop(self) -> None:
        """Stop track sekarang tanpa otomatis lanjut ke queue."""
        node = self._cluster.node_for_guild(self.guild_id)
        if node.session_id is None:
            return
        await node.rest.update_player(node.session_id, self.guild_id, data={"track": {"encoded": None}})
        self.current = None
        self._end_time_ms = None
        self._note_position(0)

    async def pause(self) -> None:
        await self._set_pause(True)

    async def resume(self) -> None:
        await self._set_pause(False)

    async def _set_pause(self, value: bool) -> None:
        node = self._cluster.node_for_guild(self.guild_id)
        if node.session_id is None:
            raise PlayerNotFoundError(self.guild_id)
        if value and not self.paused:
            # Bekukan posisi hasil ekstrapolasi sebelum pause, biar
            # estimated_position_ms berhenti di titik yang benar.
            self._note_position(self.estimated_position_ms)
        await node.rest.update_player(node.session_id, self.guild_id, data={"paused": value})
        self.paused = value
        if not value:
            # Resume: ekstrapolasi jalan lagi dari posisi terakhir yang diketahui.
            self._note_position(self.position_ms)

    async def set_volume(self, volume: int) -> None:
        """Volume 0-1000 sesuai spek Lavalink (100 = default/normal)."""
        volume = max(0, min(1000, volume))
        node = self._cluster.node_for_guild(self.guild_id)
        if node.session_id is None:
            raise PlayerNotFoundError(self.guild_id)
        await node.rest.update_player(node.session_id, self.guild_id, data={"volume": volume})
        self.volume = volume

    async def seek(self, position_ms: int) -> None:
        """Seek ke posisi tertentu (dalam milidetik; negatif di-clamp ke 0)."""
        position_ms = max(0, position_ms)
        node = self._cluster.node_for_guild(self.guild_id)
        if node.session_id is None:
            raise PlayerNotFoundError(self.guild_id)
        await node.rest.update_player(node.session_id, self.guild_id, data={"position": position_ms})
        self._note_position(position_ms)

    @property
    def filters(self) -> "Filters":
        """Filter audio yang sedang aktif. Kembalikan objek kosong kalau belum di-set."""
        from hikari_player.filters import Filters
        return self._filters if self._filters is not None else Filters()

    async def set_filters(self, filters: "Filters") -> None:
        """
        Kirim semua filter audio ke Lavalink sekaligus.
        Gunakan `Filters.reset()` untuk menghapus semua filter.
        Setelah dipanggil, ``player.filters`` akan mencerminkan filter yang aktif.
        """
        node = self._cluster.node_for_guild(self.guild_id)
        if node.session_id is None:
            raise PlayerNotFoundError(self.guild_id)
        await node.rest.update_filters(node.session_id, self.guild_id, filters)
        self._filters = filters

    async def fetch_current(self) -> dict[str, t.Any] | None:
        """
        Ambil state player sekarang langsung dari Lavalink REST.
        Berguna buat posisi yang akurat. Return None kalau gagal.
        """
        node = self._cluster.node_for_guild(self.guild_id)
        if node.session_id is None:
            return None
        try:
            return await node.rest.get_player(node.session_id, self.guild_id)
        except Exception:
            _log.debug("Gagal fetch player state dari REST untuk guild %s", self.guild_id)
            return None

    # ------------------------------------------------------------------ #
    # Plugin: SponsorBlock — butuh plugin aktif di server Lavalink,
    # kalau nggak ada bakal raise RESTError(404, ...).
    # ------------------------------------------------------------------ #

    async def get_sponsorblock_categories(self) -> list[str]:
        node = self._cluster.node_for_guild(self.guild_id)
        if node.session_id is None:
            raise PlayerNotFoundError(self.guild_id)
        return await node.rest.get_sponsorblock_categories(node.session_id, self.guild_id)

    async def set_sponsorblock_categories(self, categories: list[str]) -> None:
        """
        Contoh kategori: ``sponsor``, ``selfpromo``, ``interaction``, ``intro``,
        ``outro``, ``preview``, ``music_offtopic``, ``filler``.
        """
        node = self._cluster.node_for_guild(self.guild_id)
        if node.session_id is None:
            raise PlayerNotFoundError(self.guild_id)
        await node.rest.set_sponsorblock_categories(node.session_id, self.guild_id, categories)

    async def clear_sponsorblock_categories(self) -> None:
        node = self._cluster.node_for_guild(self.guild_id)
        if node.session_id is None:
            raise PlayerNotFoundError(self.guild_id)
        await node.rest.clear_sponsorblock_categories(node.session_id, self.guild_id)

    # ------------------------------------------------------------------ #
    # Plugin: LavaLyrics — butuh plugin aktif di server Lavalink.
    # ------------------------------------------------------------------ #

    async def fetch_lyrics(self, *, skip_track_source: bool = False) -> dict[str, t.Any]:
        """Ambil lirik dari track yang sedang diputar player ini (dict mentah, backward-compat)."""
        node = self._cluster.node_for_guild(self.guild_id)
        if node.session_id is None:
            raise PlayerNotFoundError(self.guild_id)
        return await node.rest.get_current_lyrics(
            node.session_id, self.guild_id, skip_track_source=skip_track_source
        )

    async def fetch_lyrics_typed(self, *, skip_track_source: bool = False) -> "Lyrics | None":
        """
        Sama seperti ``fetch_lyrics()`` tapi hasilnya model typed ``Lyrics``.

        Return ``None`` kalau plugin bilang liriknya nggak ketemu
        (response 204 dari LavaLyrics).
        """
        from hikari_player.lyrics import Lyrics

        payload = await self.fetch_lyrics(skip_track_source=skip_track_source)
        return Lyrics.from_payload(payload)

    async def subscribe_lyrics(self, *, skip_track_source: bool = False) -> None:
        """
        Nyalain lirik live buat player ini (plugin LavaLyrics).

        Setelah ini, tiap baris lirik yang tercapai dikirim sebagai event
        native Hikari ``PlayerLyricsLineEvent`` (plus ``PlayerLyricsFoundEvent``
        / ``PlayerLyricsNotFoundEvent`` pas lagu berganti). Dengarkan lewat
        ``@bot.listen(hikari_player.PlayerLyricsLineEvent)``.
        """
        node = self._cluster.node_for_guild(self.guild_id)
        if node.session_id is None:
            raise PlayerNotFoundError(self.guild_id)
        await node.rest.subscribe_lyrics(
            node.session_id, self.guild_id, skip_track_source=skip_track_source
        )
        self.lyrics_subscribed = True

    async def unsubscribe_lyrics(self) -> None:
        """Matiin lirik live buat player ini."""
        node = self._cluster.node_for_guild(self.guild_id)
        if node.session_id is None:
            raise PlayerNotFoundError(self.guild_id)
        await node.rest.unsubscribe_lyrics(node.session_id, self.guild_id)
        self.lyrics_subscribed = False

    async def _resubscribe_lyrics(self, node: t.Any) -> None:
        """Kirim ulang subscription lirik live ke node (baru) setelah pindah node/recover. Best-effort."""
        if not self.lyrics_subscribed or node.session_id is None:
            return
        try:
            await node.rest.subscribe_lyrics(node.session_id, self.guild_id)
        except Exception:
            _log.debug(
                "Guild %s: gagal subscribe ulang lirik live di node '%s'",
                self.guild_id, getattr(node, "name", "?"),
            )

    async def fetch_position(self) -> int:
        """
        Ambil posisi putar yang akurat dari Lavalink REST (milidetik).
        Fallback ke `position_ms` dari playerUpdate kalau REST gagal.
        """
        data = await self.fetch_current()
        if data is None:
            return self.position_ms
        return data.get("state", {}).get("position", self.position_ms)

    async def switch_node(self, node_name: str) -> None:
        """
        Pindahin player ini secara live ke node lain di cluster yang sama,
        TANPA stop lagu yang lagi main (setara ``wavelink.Player.switch_node``).

        Track yang lagi main (+posisi), volume, status paused, dan filters
        akan dipindah ke node baru.

        Raises
        ------
        KeyError
            Node dengan ``node_name`` nggak ketemu di cluster.
        ValueError
            Node tujuan sama dengan node yang sekarang dipakai.
        NoAvailableNodeError
            Node tujuan belum ready (belum dapat sessionId dari Lavalink).
        RuntimeError
            Gagal mindahin state ke node baru — player bisa kepentok state
            "stale". Pertimbangkan panggil ``destroy()`` kalau ini terjadi.
        """
        old_node = self._cluster.node_for_guild(self.guild_id)
        new_node = self._cluster.get_node(node_name)
        if new_node is None:
            raise KeyError(node_name)
        if new_node is old_node:
            raise ValueError(f"Node '{node_name}' sama dengan node yang sekarang dipakai player ini")
        if new_node.session_id is None:
            raise NoAvailableNodeError(f"Node '{node_name}' belum ready (belum punya session_id)")

        current_track = self.current
        position_ms = await self.fetch_position() if current_track is not None else 0
        volume = self.volume
        paused = self.paused
        filters = self._filters

        # Pindahin dulu registrasi guild->node, supaya semua REST call abis ini
        # (termasuk voice update) otomatis ngarah ke node baru.
        self._cluster.set_guild_node(self.guild_id, new_node.name)

        try:
            await self._cluster.resend_voice_state(self.guild_id)

            data: dict[str, t.Any] = {"volume": volume, "paused": paused}
            if current_track is not None:
                data["track"] = {"encoded": current_track.encoded}
                data["position"] = position_ms
                data["endTime"] = self._end_time_ms
            if filters is not None:
                data["filters"] = filters.to_payload()

            await new_node.rest.update_player(new_node.session_id, self.guild_id, data=data)
        except Exception as exc:
            _log.error(
                "Guild %s: gagal switch_node ke '%s', player bisa dalam state stale: %s",
                self.guild_id, node_name, exc,
            )
            raise RuntimeError(f"Gagal switch guild {self.guild_id} ke node '{node_name}': {exc}") from exc

        # Best-effort: bersihin player lama supaya nggak dobel resource kepake di node lama.
        if old_node.session_id is not None:
            try:
                await old_node.rest.destroy_player(old_node.session_id, self.guild_id)
            except Exception:
                _log.debug("Gagal cleanup player lama di node '%s' setelah switch_node", old_node.name)

        self._note_position(position_ms)
        await self._resubscribe_lyrics(new_node)
        _log.info("Guild %s: berhasil pindah dari node '%s' ke '%s'", self.guild_id, old_node.name, new_node.name)

    async def recover(self) -> bool:
        """
        Pulihin player setelah node "rumahnya" mati/restart: pindah ke node yang available (kalau node lama
        masih down) atau re-create di node yang sama (kalau node-nya restart), lalu lanjutin lagu yang lagi
        main dari posisi terakhir yang diketahui. Queue nggak hilang (disimpan lokal).

        Return True kalau berhasil, False kalau nggak ada node yang siap / player lagi nggak di voice channel.
        """
        if self.channel_id is None:
            return False
        try:
            node = self._cluster.node_for_guild(self.guild_id)  # otomatis milih node lain kalau node lama down
        except NoAvailableNodeError:
            _log.warning("Guild %s: nggak ada node available buat mulihin player", self.guild_id)
            return False
        if node.session_id is None:
            return False

        track = self.current
        try:
            await self._cluster.resend_voice_state(self.guild_id)
            data: dict[str, t.Any] = {"volume": self.volume, "paused": self.paused}
            if self._filters is not None:
                data["filters"] = self._filters.to_payload()
            if track is not None:
                data["track"] = {"encoded": track.encoded}
                data["position"] = self.estimated_position_ms
                data["endTime"] = self._end_time_ms
            await node.rest.update_player(node.session_id, self.guild_id, data=data)
            if track is not None:
                self._note_position(data["position"])
        except Exception:
            _log.exception("Guild %s: gagal mulihin player di node '%s'", self.guild_id, node.name)
            return False

        await self._resubscribe_lyrics(node)
        if track is None and self.queue:
            await self._play_next_from_queue()
        _log.info(
            "Guild %s: player dipulihin di node '%s' (lagu=%s, posisi=%dms)",
            self.guild_id, node.name, track.info.title if track else "-", self.position_ms if track else 0,
        )
        return True

    async def destroy(self) -> None:
        """Hapus player dari node & disconnect voice. Panggil ini pas bot leave channel."""
        self._cancel_inactive_timeout()
        self.expect_voice_leave()
        try:
            node = self._cluster.node_for_guild(self.guild_id)
        except NoAvailableNodeError:
            node = None  # semua node lagi down: tetap keluar dari voice & bersihin state lokal
        if node is not None and node.session_id is not None:
            try:
                await node.rest.destroy_player(node.session_id, self.guild_id)
            except Exception:
                _log.exception("Gagal destroy player di node untuk guild %s", self.guild_id)
        try:
            await self.disconnect()
        except Exception:
            _log.exception("Guild %s: gagal disconnect voice pas destroy player", self.guild_id)
        finally:
            self.queue.clear()
            self.auto_queue.clear()
            self.current = None
            self._filters = None
            self._end_time_ms = None
            self.lyrics_subscribed = False
            self._note_position(0)
            self._manager._players.pop(self.guild_id, None)

    # ------------------------------------------------------------------ #
    # Internal: dipanggil PlayerManager saat ada event dari node
    # ------------------------------------------------------------------ #

    async def _on_track_start(self, event: TrackStartEvent) -> None:
        self.current = event.track
        self._note_position(event.track.info.position_ms or 0)
        _log.info("Guild %s: mulai putar '%s'", self.guild_id, event.track.info.title)
        self._cancel_inactive_timeout()
        self._check_inactive_channel_tokens()

    async def _on_voice_closed(self, event: WebSocketClosedEvent) -> None:
        self.connected = False
        _log.warning(
            "Guild %s: voice ditutup code=%s by_remote=%s reason=%r",
            self.guild_id, event.code, event.by_remote, event.reason,
        )

    async def _fetch_autoplay_track(self, seed: Track) -> Track | None:
        """
        Cari 1 track "related" buat autoplay (dipanggil pas `autoplay_mode`
        ENABLED & queue+auto_queue kosong). Buat YouTube, manfaatin fitur
        Mix/Radio (`&list=RD<video_id>`) biar hasilnya beneran nyambung.
        Buat source lain (SoundCloud/Spotify/dll), fallback ke pencarian
        berdasarkan nama artist yang sama. Track yang udah ada di `history`
        di-skip biar nggak langsung repeat.
        """
        node = self._cluster.node_for_guild(self.guild_id)
        info = seed.info
        played = {tr.info.identifier for tr in self._history}
        played.add(info.identifier)

        try:
            if info.source_name == "youtube":
                identifier = f"https://www.youtube.com/watch?v={info.identifier}&list=RD{info.identifier}"
                result = await node.rest.load_tracks(identifier)
            else:
                source = TrackSource.from_name(info.source_name)
                result = await node.rest.load_tracks(source.build(info.author))
        except Exception:
            _log.exception("Guild %s: gagal fetch autoplay related track", self.guild_id)
            return None

        candidates = [tr for tr in result.tracks if tr.info.identifier not in played]
        if not candidates:
            _log.debug("Guild %s: autoplay nggak nemu kandidat related yang cocok", self.guild_id)
            return None
        chosen = random.choice(candidates[: min(5, len(candidates))])
        return dataclasses.replace(chosen, recommended=True)

    async def _on_track_end(self, event: TrackEndEvent) -> None:
        # Guard anti-event-basi: kalau kita manual replace track (mis. lewat skip())
        # sebelum TrackEndEvent utk track LAMA sempat nyampe dari Lavalink, event itu
        # jadi "basi" — bukan tentang track yang sekarang lagi kita anggap aktif.
        # Tanpa guard ini, event basi bakal nge-null-in `current` yang sebenernya udah
        # keisi track baru. Cuma proses event kalau memang cocok sama track saat ini,
        # atau memang track-nya sudah None (kasus normal, akhir track apa adanya).
        _log.info(
            "Guild %s: TrackEnd reason=%s lagu='%s' sisa_queue=%d",
            self.guild_id, event.reason, event.track.info.title if event.track else "?", len(self.queue),
        )

        # Event basi = event buat track LAMA yang nyampe setelah `current` udah diganti track baru.
        # - reason "finished": SELALU diproses. Track baru nggak mungkin mulai sebelum track lama selesai,
        #   jadi kalau `encoded`-nya beda (Lavalink kadang meng-encode ulang track playlist) itu bukan event basi.
        #   Kalau salah diabaikan, lagu berikutnya di playlist nggak pernah jalan.
        # - reason lain (loadFailed/stopped/replaced): tetap pakai guard. Khususnya "loadFailed" selalu didahului
        #   TrackException yang UDAH lanjut ke lagu berikutnya; kalau diproses lagi, lagu berikutnya itu keskip.
        if (
            event.track is not None
            and self.current is not None
            and not _same_track(event.track, self.current)
        ):
            if event.reason != "finished":
                _log.debug("Guild %s: TrackEndEvent basi (reason=%s), diabaikan", self.guild_id, event.reason)
                return
            _log.warning("Guild %s: TrackEnd 'finished' beda identitas sama current, tetap diproses", self.guild_id)

        if self.current is not None:
            self._history.append(self.current)
        self.current = None
        self._end_time_ms = None
        self._note_position(0)
        self._start_inactive_timeout_countdown()

        if self.loop_mode is LoopMode.TRACK and event.track is not None and event.reason == "finished":
            # Ulangi track yang sama — HANYA kalau lagunya selesai sendiri. Tanpa cek ini, stop (reason "stopped")
            # malah muter ulang lagunya, dan lagu yang gagal load (reason "loadFailed") diulang selamanya.
            await self.play(event.track)
            return

        if not event.may_start_next:
            return

        if self.loop_mode is LoopMode.QUEUE and not self.queue:
            # Queue habis, tambahkan track ke akhir queue lagi buat loop
            self.queue.append(event.track)

        if self.queue:
            _log.info("Guild %s: lagu selesai (%s), lanjut ke lagu berikutnya (sisa queue: %d)", self.guild_id, event.reason, len(self.queue))
            await self._play_next_from_queue()
            return

        if self.autoplay_mode is AutoPlayMode.ENABLED:
            if not self.auto_queue:
                related = await self._fetch_autoplay_track(event.track)
                if related is not None:
                    self.auto_queue.put(related)
            if self.auto_queue:
                await self.play(self.auto_queue.get())
                return
        elif self.autoplay_mode is AutoPlayMode.PARTIAL:
            if self.auto_queue:
                await self.play(self.auto_queue.get())
                return

        # Queue & auto_queue benar-benar kosong — dispatch hikari-native PlayerEmptyEvent
        from hikari_player.hikari_events import PlayerEmptyEvent  # local import hindari cycle
        self._cluster.bot.dispatch(PlayerEmptyEvent(app=self._cluster.bot, guild_id=self.guild_id))

    async def _play_next_from_queue(self, max_attempts: int = 3) -> None:
        """Putar lagu berikutnya dari queue. Kalau REST ke Lavalink gagal, coba lagu setelahnya (jangan diem aja)."""
        for attempt in range(1, max_attempts + 1):
            if not self.queue:
                return
            try:
                await self.play()
                return
            except Exception:
                _log.exception(
                    "Guild %s: gagal muter lagu berikutnya (percobaan %d/%d), coba lagu setelahnya",
                    self.guild_id, attempt, max_attempts,
                )
                self.current = None
                await asyncio.sleep(1.0)

    async def _on_track_exception(self, event: TrackExceptionEvent) -> None:
        _log.error(
            "Guild %s — TrackException [%s] saat putar '%s': %s (cause: %s)",
            self.guild_id,
            event.severity,
            event.track.info.title,
            event.message,
            event.cause,
        )
        self.current = None
        self._end_time_ms = None
        self._note_position(0)
        # Lanjut ke track berikutnya walau ada error
        if self.queue:
            await self._play_next_from_queue()

    async def _on_track_stuck(self, event: TrackStuckEvent) -> None:
        _log.warning(
            "Guild %s — TrackStuck setelah %dms saat putar '%s', skip otomatis.",
            self.guild_id,
            event.threshold_ms,
            event.track.info.title,
        )
        self.current = None
        self._end_time_ms = None
        self._note_position(0)
        if self.queue:
            await self._play_next_from_queue()

    def _on_player_update(self, event: PlayerUpdateEvent) -> None:
        self._note_position(event.position_ms)
        self.connected = event.connected
        self.ping_ms = event.ping_ms

    # ------------------------------------------------------------------ #
    # Inactive-player detection (timeout + empty-channel token bucket)
    # ------------------------------------------------------------------ #

    def _cancel_inactive_timeout(self) -> None:
        task = self._inactive_timeout_task
        if task is not None and not task.done():
            task.cancel()
        self._inactive_timeout_task = None

    def _start_inactive_timeout_countdown(self) -> None:
        """Mulai hitung mundur ``inactive_timeout`` detik. Dipanggil tiap kali track berakhir."""
        self._cancel_inactive_timeout()
        if self.inactive_timeout <= 0:
            return
        self._inactive_timeout_task = asyncio.ensure_future(self._inactive_timeout_worker())

    async def _inactive_timeout_worker(self) -> None:
        try:
            await asyncio.sleep(self.inactive_timeout)
        except asyncio.CancelledError:
            return
        if self.current is not None:
            # Keburu ada track baru mulai main sebelum sleep selesai — jangan trigger.
            return
        if not self._cluster.is_home_node_available(self.guild_id):
            # Node Lavalink-nya lagi putus: player bukan "nganggur", node-nya yang bermasalah. Jangan keluar dari
            # voice channel; tunda & cek lagi nanti (pas node balik, recover() yang ngelanjutin lagunya).
            _log.warning("Guild %s: timeout idle ditunda karena node Lavalink lagi putus", self.guild_id)
            self._start_inactive_timeout_countdown()
            return
        from hikari_player.hikari_events import PlayerInactiveEvent  # local import hindari cycle
        _log.info("Guild %s: player nganggur %ds, dispatch PlayerInactiveEvent(timeout)", self.guild_id, self.inactive_timeout)
        self._cluster.bot.dispatch(
            PlayerInactiveEvent(app=self._cluster.bot, guild_id=self.guild_id, reason="timeout")
        )

    def _channel_has_real_members(self) -> bool:
        """True kalau ada member non-bot di voice channel yang lagi ditempatin player ini."""
        if self.channel_id is None:
            return True  # nggak konek ke channel manapun, nggak bisa dicek -> anggap aman

        bot = self._cluster.bot
        try:
            bot_user_id = self._cluster.user_id
        except RuntimeError:
            return True  # cluster belum ready sepenuhnya, jangan false-positive

        voice_states = bot.cache.get_voice_states_view_for_guild(self.guild_id)
        for uid, vs in voice_states.items():
            if vs.channel_id == self.channel_id and uid != bot_user_id:
                return True
        return False

    def _check_inactive_channel_tokens(self) -> None:
        """Dipanggil tiap track mulai main — turunin token kalau channel kosong dari member non-bot."""
        limit = self.inactive_channel_tokens
        if limit is None or limit <= 0:
            return

        if self._inactive_tokens_left is None:
            self._inactive_tokens_left = limit

        if self._channel_has_real_members():
            self._inactive_tokens_left = limit
            return

        self._inactive_tokens_left -= 1
        if self._inactive_tokens_left > 0:
            return

        self._inactive_tokens_left = limit
        from hikari_player.hikari_events import PlayerInactiveEvent  # local import hindari cycle
        _log.info(
            "Guild %s: %d track main berturut-turut tanpa member di voice channel, dispatch PlayerInactiveEvent(empty_channel)",
            self.guild_id, limit,
        )
        self._cluster.bot.dispatch(
            PlayerInactiveEvent(app=self._cluster.bot, guild_id=self.guild_id, reason="empty_channel")
        )


class PlayerManager:
    """
    Factory + registry buat `Player` per guild. Nyambungin dispatch event
    dari `Cluster` ke `Player` yang bersangkutan berdasarkan guild_id.
    """

    def __init__(self, cluster: Cluster) -> None:
        self.cluster = cluster
        self._players: dict[int, Player] = {}

        cluster.on_track_event(self._route_track_event)
        cluster.on_player_update(self._route_player_update)
        cluster.on_resume(self._handle_node_resume)
        cluster.on_node_disconnected(self._handle_node_lost)
        cluster.on_session_reset(self._handle_session_reset)

    def get(self, guild_id: int) -> Player | None:
        return self._players.get(guild_id)

    def get_or_create(self, guild_id: int) -> Player:
        player = self._players.get(guild_id)
        if player is None:
            player = Player(self, guild_id)
            self._players[guild_id] = player
        return player

    def all_players(self) -> list[Player]:
        return list(self._players.values())

    def _players_homed_on(self, node: t.Any, *, include_unassigned: bool = False) -> list["Player"]:
        """
        Player yang lagi ada di voice channel dan "rumahnya" di node ini. Player yang lagi idle (nggak ada lagu &
        queue kosong, mis. bot mode 24/7 yang lagi diem) TETAP dihitung: koneksi voice-nya hidup di Lavalink, jadi
        kalau node restart ikut ilang dan bot ditendang Discord dari voice kalau nggak dipulihkan.
        ``include_unassigned``: sertakan juga player yang belum punya node rumah (join pas semua node belum siap).
        """
        result = []
        for guild_id, player in self._players.items():
            mapped = self.cluster._guild_node_map.get(guild_id)
            if mapped != node.name and not (include_unassigned and mapped is None):
                continue
            if player.channel_id is None:
                continue
            result.append(player)
        return result

    async def _handle_node_lost(self, node: t.Any) -> None:
        """
        Node putus koneksi -> kalau ada node LAIN yang available, pindahin player-nya ke sana sekarang juga
        (lagu lanjut dari posisi terakhir). Kalau nggak ada node lain, tunggu node ini reconnect.
        """
        affected = self._players_homed_on(node)
        if not affected:
            return
        if not any(n is not node and n.is_available for n in self.cluster.nodes):
            _log.warning("Node '%s' putus & nggak ada node cadangan yang siap, nunggu reconnect...", node.name)
            return

        async def _failover() -> None:
            for player in affected:
                _log.warning("Guild %s: node '%s' putus, failover ke node lain...", player.guild_id, node.name)
                await player.recover()

        asyncio.ensure_future(_failover())  # background: jangan nahan loop reconnect node yang putus

    async def _handle_session_reset(self, node: t.Any) -> None:
        """Node konek lagi tapi session-nya baru (node restart): player lama hilang di Lavalink -> bikin ulang."""
        for player in self._players_homed_on(node, include_unassigned=True):
            _log.warning("Guild %s: session node '%s' ke-reset, mulihin player...", player.guild_id, node.name)
            try:
                await player.recover()
            except Exception:
                _log.exception("Guild %s: gagal mulihin player setelah session node '%s' ke-reset", player.guild_id, node.name)

    async def _handle_node_resume(self, node: t.Any) -> None:
        """
        Resync state player yang mungkin ketinggalan event pas WebSocket
        putus-nyambung. Narik ulang `get_players()` dari REST & bandingin
        sama state lokal — kalau Lavalink ternyata udah nggak lagi mainin
        track (TrackEnd kelewat pas offline), lanjutin manual ke queue.
        """
        if node.session_id is None:
            return

        try:
            remote_players = await node.rest.get_players(node.session_id)
        except Exception:
            _log.exception("Gagal resync player state setelah node '%s' resume", node.name)
            return

        remote_by_guild = {int(p["guildId"]): p for p in remote_players}

        for guild_id, player in list(self._players.items()):
            try:
                if self.cluster.node_for_guild(guild_id) is not node:
                    continue  # player ini "tinggal" di node lain, bukan urusan resync ini
            except Exception:
                continue

            remote = remote_by_guild.get(guild_id)
            if remote is None:
                # Lavalink udah nggak punya player ini lagi buat guild ini
                _log.warning("Guild %s: player nggak ketemu lagi di node '%s' setelah resume, mulihin...", guild_id, node.name)
                await player.recover()
                continue

            remote_track = remote.get("track")
            state = remote.get("state", {})

            if remote_track is None and player.current is not None:
                _log.info(
                    "Guild %s: kelewat TrackEnd pas node '%s' putus koneksi, lanjutin manual",
                    guild_id, node.name,
                )
                player.current = None
                if player.queue:
                    await player.play()
            elif remote_track is not None:
                # Track yang sama masih main -> sinkronin posisi/volume/paused aja
                player._note_position(state.get("position", player.position_ms))
                player.paused = remote.get("paused", player.paused)
                player.volume = remote.get("volume", player.volume)

        # Player "basi": node ini nge-resume session lama yang masih nyimpen player buat guild yang SEKARANG rumahnya
        # di node lain (sempat di-failover pas node ini putus). Dua node yang sama-sama pegang voice satu guild bakal
        # rebutan koneksi voice Discord -> bersihin yang basi.
        for guild_id in remote_by_guild:
            mapped = self.cluster._guild_node_map.get(guild_id)
            if mapped is not None and mapped != node.name:
                try:
                    await node.rest.destroy_player(node.session_id, guild_id)
                    _log.info("Guild %s: player basi di node '%s' dibersihin (sekarang di node '%s')", guild_id, node.name, mapped)
                except Exception:
                    _log.debug("Gagal bersihin player basi guild %s di node '%s'", guild_id, node.name)

    async def _route_track_event(self, guild_id: int, payload: dict[str, t.Any]) -> None:
        event = parse_event(guild_id, payload)
        if event is None:
            return

        player = self._players.get(guild_id)
        if player is None:
            return

        if isinstance(event, TrackStartEvent):
            await player._on_track_start(event)
        elif isinstance(event, TrackEndEvent):
            await player._on_track_end(event)
        elif isinstance(event, TrackExceptionEvent):
            await player._on_track_exception(event)
        elif isinstance(event, TrackStuckEvent):
            await player._on_track_stuck(event)
        elif isinstance(event, WebSocketClosedEvent):
            await player._on_voice_closed(event)

    async def _route_player_update(self, guild_id: int, payload: dict[str, t.Any]) -> None:
        event = parse_player_update(guild_id, payload)
        player = self._players.get(guild_id)
        if player is not None:
            player._on_player_update(event)
