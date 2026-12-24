"""WebSocket client per-node. Cuma dengerin event, semua kontrol lewat REST (v4)."""

from __future__ import annotations

import asyncio
import logging
import typing as t

import aiohttp

from hikari_player._version import __version__
from hikari_player.enums import NodeState

__all__ = ("WebSocketClient",)

_log = logging.getLogger("hikari_player.ws")

DispatchHandler = t.Callable[[dict[str, t.Any]], t.Awaitable[None]]


class WebSocketClient:
    """
    Konek ke `/v4/websocket` sebuah Lavalink node dan forward tiap payload
    yang diterima ke callback `on_dispatch`. Auto-reconnect dengan backoff.
    """

    def __init__(
        self,
        *,
        host: str,
        port: int,
        password: str,
        user_id: int,
        secure: bool = False,
        on_dispatch: DispatchHandler,
        on_disconnect: "t.Callable[[float], t.Awaitable[None]] | None" = None,
        session_id: str | None = None,
    ) -> None:
        scheme = "wss" if secure else "ws"
        self._url = f"{scheme}://{host}:{port}/v4/websocket"
        self._headers = {
            "Authorization": password,
            "User-Id": str(user_id),
            "Client-Name": f"hikari-player/{__version__}",
        }
        if session_id:
            self._headers["Session-Id"] = session_id

        self._on_dispatch = on_dispatch
        self._on_disconnect = on_disconnect
        self._resume_session_id: str | None = session_id
        self._session: aiohttp.ClientSession | None = None
        self._ws: aiohttp.ClientWebSocketResponse | None = None
        self._task: asyncio.Task[None] | None = None
        self.state = NodeState.DISCONNECTED
        self._max_backoff = 60.0

    def set_resume_session(self, session_id: str | None) -> None:
        """
        Simpen session id Lavalink terakhir. Tiap reconnect, id ini dikirim lewat header ``Session-Id`` supaya
        Lavalink v4 nge-resume session lama (player + koneksi voice tetap hidup) alih-alih bikin session kosong baru.
        """
        self._resume_session_id = session_id

    def _connect_headers(self) -> dict[str, str]:
        headers = dict(self._headers)
        if self._resume_session_id:
            headers["Session-Id"] = self._resume_session_id
        return headers

    async def connect(self) -> None:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession()

        self.state = NodeState.CONNECTING
        self._task = asyncio.create_task(self._run())

    async def _run(self) -> None:
        backoff = 1.0
        assert self._session is not None

        while True:
            try:
                # heartbeat: koneksi setengah-mati (TCP nggak ditutup tapi node sebenernya udah nggak ada) ketahuan
                # dalam hitungan detik, bukan nunggu berjam-jam sambil keliatan "CONNECTED".
                async with self._session.ws_connect(
                    self._url, headers=self._connect_headers(), heartbeat=30.0
                ) as ws:
                    self._ws = ws
                    self.state = NodeState.CONNECTED
                    backoff = 1.0
                    _log.debug("Terhubung ke Lavalink node di %s", self._url)

                    async for msg in ws:
                        if msg.type == aiohttp.WSMsgType.TEXT:
                            try:
                                await self._on_dispatch(msg.json())
                            except asyncio.CancelledError:
                                raise
                            except Exception:
                                # Error di handler 1 payload JANGAN sampai matiin loop ini: kalau task ini mati,
                                # node kelihatan CONNECTED selamanya padahal nggak ada event yang masuk lagi.
                                _log.exception("Error pas memproses payload dari node %s, lanjut dengerin", self._url)
                        elif msg.type in (aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.CLOSING, aiohttp.WSMsgType.ERROR):
                            break

            except (aiohttp.ClientError, OSError, asyncio.TimeoutError) as exc:
                _log.warning("Koneksi WebSocket putus: %s", exc)

            was_connected = self.state is NodeState.CONNECTED
            self.state = NodeState.RECONNECTING
            self._ws = None

            if was_connected and self._on_disconnect is not None:
                try:
                    await self._on_disconnect(backoff)
                except Exception:
                    _log.exception("Exception di on_disconnect handler")

            _log.debug("Reconnect dalam %.1fs...", backoff)
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, self._max_backoff)

    async def close(self) -> None:
        if self._task is not None:
            self._task.cancel()
        if self._ws is not None:
            await self._ws.close()
        if self._session is not None and not self._session.closed:
            await self._session.close()
        self.state = NodeState.DISCONNECTED

    async def send(self, data: dict[str, t.Any]) -> None:
        """
        Kirim payload JSON mentah ke Lavalink via WebSocket.
        Berguna buat custom OP atau plugin yang butuh WS langsung.
        Raise ``RuntimeError`` kalau WebSocket belum terhubung.
        """
        if self._ws is None or self.state is not NodeState.CONNECTED:
            raise RuntimeError("WebSocket belum terhubung ke Lavalink node")
        await self._ws.send_json(data)

    @property
    def is_connected(self) -> bool:
        return self.state is NodeState.CONNECTED
