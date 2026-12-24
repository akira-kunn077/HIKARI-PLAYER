"""REST client per-node, sesuai spek REST API Lavalink v4."""

from __future__ import annotations

import asyncio
import logging
import random
import typing as t

import aiohttp

from hikari_player.exceptions import RESTError, TrackLoadError
from hikari_player.track import LoadResult
from hikari_player.enums import LoadType

if t.TYPE_CHECKING:
    from hikari_player.filters import Filters
    from hikari_player.lyrics import Lyrics
    from hikari_player.search import SearchResult

__all__ = ("RESTClient",)

_log = logging.getLogger("hikari_player.rest")

# Status code yang boleh di-retry otomatis (transient/rate-limit).
# 4xx selain 429 dianggap error permanen (query salah, dsb) -> jangan retry.
_RETRYABLE_STATUS = {429, 500, 502, 503, 504}


class RESTClient:
    """Wrapper tipis di atas aiohttp buat hit endpoint REST `/v4/...` sebuah node."""

    def __init__(
        self,
        *,
        host: str,
        port: int,
        password: str,
        secure: bool = False,
        max_retries: int = 3,
        backoff_base: float = 0.5,
        backoff_max: float = 8.0,
    ) -> None:
        scheme = "https" if secure else "http"
        self._base_url = f"{scheme}://{host}:{port}/v4"
        self._headers = {"Authorization": password}
        self._session: aiohttp.ClientSession | None = None
        self.max_retries = max_retries
        self.backoff_base = backoff_base
        self.backoff_max = backoff_max

    async def start(self) -> None:
        """Buat ClientSession. Harus dipanggil sebelum request pertama."""
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(headers=self._headers)

    async def close(self) -> None:
        if self._session is not None and not self._session.closed:
            await self._session.close()

    def _backoff_delay(self, attempt: int, retry_after: float | None) -> float:
        """Exponential backoff + jitter. Hormati header `Retry-After` kalau ada (429)."""
        if retry_after is not None:
            return min(retry_after, self.backoff_max)
        delay = min(self.backoff_base * (2 ** attempt), self.backoff_max)
        return delay * (0.5 + random.random() * 0.5)  # jitter 50%-100% dari delay

    async def _request(
        self,
        method: str,
        path: str,
        *,
        json: dict[str, t.Any] | None = None,
        params: dict[str, t.Any] | None = None,
    ) -> t.Any:
        if self._session is None or self._session.closed:
            raise RESTError(0, "RESTClient belum di-start()", path)

        url = f"{self._base_url}{path}"
        last_exc: Exception | None = None

        for attempt in range(self.max_retries + 1):
            try:
                async with self._session.request(method, url, json=json, params=params) as resp:
                    if resp.status == 204:
                        return None

                    if resp.status in _RETRYABLE_STATUS and attempt < self.max_retries:
                        retry_after_header = resp.headers.get("Retry-After")
                        retry_after = float(retry_after_header) if retry_after_header else None
                        delay = self._backoff_delay(attempt, retry_after)
                        _log.warning(
                            "REST %s %s -> HTTP %s, retry %d/%d dalam %.2fs",
                            method, path, resp.status, attempt + 1, self.max_retries, delay,
                        )
                        await asyncio.sleep(delay)
                        continue

                    payload = await resp.json(content_type=None)

                    if resp.status >= 400:
                        if isinstance(payload, dict):
                            message = payload.get("message") or payload.get("error") or "unknown error"
                            trace = payload.get("trace")
                            if trace:
                                _log.debug("Lavalink error trace untuk %s:\n%s", path, trace)
                        else:
                            message = str(payload)
                        raise RESTError(resp.status, message, path)

                    return payload

            except (aiohttp.ClientConnectionError, aiohttp.ServerDisconnectedError, asyncio.TimeoutError) as exc:
                last_exc = exc
                if attempt >= self.max_retries:
                    break
                delay = self._backoff_delay(attempt, None)
                _log.warning(
                    "REST %s %s -> %s: %s, retry %d/%d dalam %.2fs",
                    method, path, type(exc).__name__, exc, attempt + 1, self.max_retries, delay,
                )
                await asyncio.sleep(delay)

        if last_exc is not None:
            raise RESTError(0, f"Koneksi gagal setelah {self.max_retries} retry: {last_exc}", path) from last_exc
        raise RESTError(0, f"Gagal setelah {self.max_retries} retry (rate-limited/transient error)", path)

    # ------------------------------------------------------------------ #
    # Track loading
    # ------------------------------------------------------------------ #

    async def load_tracks(self, identifier: str) -> LoadResult:
        """Load track/playlist/search result dari sebuah identifier atau query."""
        payload = await self._request("GET", "/loadtracks", params={"identifier": identifier})
        result = LoadResult.from_payload(payload)

        if result.load_type is LoadType.ERROR:
            raise TrackLoadError(
                result.error_message or "unknown",
                result.error_severity or "unknown",
                result.error_cause or "unknown",
            )

        return result

    async def decode_track(self, encoded: str) -> dict[str, t.Any]:
        """Decode satu encoded track string jadi track object."""
        return await self._request("GET", "/decodetrack", params={"encodedTrack": encoded})

    async def decode_tracks(self, encoded_list: list[str]) -> list[dict[str, t.Any]]:
        """Decode banyak encoded track sekaligus."""
        return await self._request("POST", "/decodetracks", json=encoded_list)

    # ------------------------------------------------------------------ #
    # Session & player management
    # ------------------------------------------------------------------ #

    async def update_session(self, session_id: str, *, resuming: bool, timeout_s: int = 60) -> t.Any:
        """Konfigurasi resuming buat session ini (dipanggil setelah dapat Ready OP)."""
        return await self._request(
            "PATCH",
            f"/sessions/{session_id}",
            json={"resuming": resuming, "timeout": timeout_s},
        )

    async def get_players(self, session_id: str) -> list[dict[str, t.Any]]:
        return await self._request("GET", f"/sessions/{session_id}/players")

    async def get_player(self, session_id: str, guild_id: int) -> dict[str, t.Any]:
        return await self._request("GET", f"/sessions/{session_id}/players/{guild_id}")

    async def update_player(
        self,
        session_id: str,
        guild_id: int,
        *,
        no_replace: bool = False,
        data: dict[str, t.Any],
    ) -> dict[str, t.Any]:
        """
        Update state player: play/stop/pause/seek/volume/filters semua lewat sini.
        Contoh `data` buat play track: {"track": {"encoded": "..."}}
        Contoh buat stop: {"track": {"encoded": None}}
        """
        return await self._request(
            "PATCH",
            f"/sessions/{session_id}/players/{guild_id}",
            params={"noReplace": str(no_replace).lower()},
            json=data,
        )

    async def destroy_player(self, session_id: str, guild_id: int) -> None:
        await self._request("DELETE", f"/sessions/{session_id}/players/{guild_id}")

    async def update_filters(
        self,
        session_id: str,
        guild_id: int,
        filters: "Filters",
    ) -> dict[str, t.Any]:
        """Kirim semua filter audio sekaligus ke player."""
        return await self._request(
            "PATCH",
            f"/sessions/{session_id}/players/{guild_id}",
            json={"filters": filters.to_payload()},
        )

    # ------------------------------------------------------------------ #
    # Node info
    # ------------------------------------------------------------------ #

    async def get_stats(self) -> dict[str, t.Any]:
        """Dipakai buat load-balancing: player count, cpu load, dll."""
        return await self._request("GET", "/stats")

    async def get_info(self) -> dict[str, t.Any]:
        return await self._request("GET", "/info")

    async def get_version(self) -> str:
        if self._session is None:
            raise RESTError(0, "RESTClient belum di-start()", "/version")
        base = self._base_url.rsplit("/v4", 1)[0]
        async with self._session.get(f"{base}/version") as resp:
            return await resp.text()

    # ------------------------------------------------------------------ #
    # Route planner (opsional, butuh plugin di server Lavalink)
    # ------------------------------------------------------------------ #

    async def get_route_planner_status(self) -> dict[str, t.Any]:
        """Ambil status route planner (butuh RoutePlanner plugin aktif di node)."""
        return await self._request("GET", "/routeplanner/status")

    async def unmark_failed_address(self, address: str) -> None:
        """Hapus satu alamat dari blacklist route planner."""
        await self._request("POST", "/routeplanner/free/address", json={"address": address})

    async def unmark_all_failed_addresses(self) -> None:
        """Hapus semua alamat dari blacklist route planner."""
        await self._request("POST", "/routeplanner/free/all")

    # ------------------------------------------------------------------ #
    # Plugin: SponsorBlock (https://github.com/topi314/Sponsorblock-Plugin)
    # Butuh plugin ini aktif di server Lavalink -- kalau nggak ada,
    # request bakal raise RESTError(404, ...).
    # ------------------------------------------------------------------ #

    async def get_sponsorblock_categories(self, session_id: str, guild_id: int) -> list[str]:
        """Ambil daftar kategori SponsorBlock yang aktif buat player ini."""
        return await self._request(
            "GET", f"/sessions/{session_id}/players/{guild_id}/sponsorblock/categories"
        )

    async def set_sponsorblock_categories(
        self, session_id: str, guild_id: int, categories: list[str]
    ) -> None:
        """
        Set kategori segmen yang mau di-skip otomatis. Contoh kategori:
        ``sponsor``, ``selfpromo``, ``interaction``, ``intro``, ``outro``,
        ``preview``, ``music_offtopic``, ``filler``.
        """
        await self._request(
            "PUT",
            f"/sessions/{session_id}/players/{guild_id}/sponsorblock/categories",
            json=categories,
        )

    async def clear_sponsorblock_categories(self, session_id: str, guild_id: int) -> None:
        """Matiin SponsorBlock buat player ini (hapus semua kategori)."""
        await self._request(
            "DELETE", f"/sessions/{session_id}/players/{guild_id}/sponsorblock/categories"
        )

    # ------------------------------------------------------------------ #
    # Plugin: LavaLyrics (https://github.com/topi314/LavaLyrics)
    # ------------------------------------------------------------------ #

    async def get_current_lyrics(
        self, session_id: str, guild_id: int, *, skip_track_source: bool = False
    ) -> dict[str, t.Any]:
        """Ambil lirik dari track yang SEDANG diputar player ini."""
        return await self._request(
            "GET",
            f"/sessions/{session_id}/players/{guild_id}/track/lyrics",
            params={"skipTrackSource": str(skip_track_source).lower()},
        )

    async def get_lyrics_for_track(
        self, encoded_track: str, *, skip_track_source: bool = False
    ) -> dict[str, t.Any]:
        """Ambil lirik buat encoded track tertentu (nggak harus lagi diputar)."""
        return await self._request(
            "GET",
            "/lyrics",
            params={"track": encoded_track, "skipTrackSource": str(skip_track_source).lower()},
        )

    async def get_current_lyrics_typed(
        self, session_id: str, guild_id: int, *, skip_track_source: bool = False
    ) -> "Lyrics | None":
        """Versi typed ``get_current_lyrics()``. ``None`` kalau lirik nggak ketemu (204)."""
        from hikari_player.lyrics import Lyrics

        payload = await self.get_current_lyrics(
            session_id, guild_id, skip_track_source=skip_track_source
        )
        return Lyrics.from_payload(payload)

    async def get_lyrics_for_track_typed(
        self, encoded_track: str, *, skip_track_source: bool = False
    ) -> "Lyrics | None":
        """Versi typed ``get_lyrics_for_track()``. ``None`` kalau lirik nggak ketemu (204)."""
        from hikari_player.lyrics import Lyrics

        payload = await self.get_lyrics_for_track(
            encoded_track, skip_track_source=skip_track_source
        )
        return Lyrics.from_payload(payload)

    async def subscribe_lyrics(
        self, session_id: str, guild_id: int, *, skip_track_source: bool = False
    ) -> None:
        """
        Nyalain lirik live buat player ini. Baris lirik dikirim lewat WebSocket
        sebagai event ``LyricsFoundEvent`` / ``LyricsNotFoundEvent`` /
        ``LyricsLineEvent`` (di-dispatch library jadi event native Hikari).
        """
        await self._request(
            "POST",
            f"/sessions/{session_id}/players/{guild_id}/lyrics/subscribe",
            params={"skipTrackSource": str(skip_track_source).lower()},
        )

    async def unsubscribe_lyrics(self, session_id: str, guild_id: int) -> None:
        """Matiin lirik live buat player ini."""
        await self._request(
            "DELETE", f"/sessions/{session_id}/players/{guild_id}/lyrics/subscribe"
        )

    # ------------------------------------------------------------------ #
    # Plugin: LavaSearch (https://github.com/topi314/LavaSearch)
    # Hasil pencarian dipisah per tipe (track/album/artist/playlist/text),
    # lebih rapi daripada /loadtracks biasa buat UI "pencarian".
    # ------------------------------------------------------------------ #

    async def load_search(
        self, query: str, *, types: t.Sequence[str] = ("track",)
    ) -> dict[str, t.Any]:
        """
        Contoh ``types``: ``("track", "album", "artist", "playlist", "text")``.
        Return payload mentah (`{"tracks": [...], "albums": [...], ...}`)
        karena strukturnya beda-beda per tipe.
        """
        return await self._request(
            "GET", "/loadsearch", params={"query": query, "types": ",".join(types)}
        )

    async def load_search_typed(
        self, query: str, *, types: t.Sequence[str] = ("track", "album", "artist", "playlist", "text")
    ) -> "SearchResult":
        """
        Versi typed ``load_search()``: hasil dipisah jadi model
        ``SearchResult`` (tracks/albums/artists/playlists/texts).
        Parsingnya toleran — item yang bentuknya rusak dilewati, bukan crash.
        """
        from hikari_player.search import SearchResult

        payload = await self.load_search(query, types=types)
        return SearchResult.from_payload(payload)
