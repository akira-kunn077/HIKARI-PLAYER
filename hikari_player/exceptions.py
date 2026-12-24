"""Custom exceptions untuk hikari-player."""

from __future__ import annotations

__all__ = (
    "HikariPlayerError",
    "NodeConnectionError",
    "NoAvailableNodeError",
    "RESTError",
    "TrackLoadError",
    "PlayerNotFoundError",
)


class HikariPlayerError(Exception):
    """Base exception untuk semua error di library ini."""


class NodeConnectionError(HikariPlayerError):
    """Gagal konek atau koneksi putus ke sebuah Lavalink node."""

    def __init__(self, node_name: str, message: str) -> None:
        self.node_name = node_name
        super().__init__(f"[{node_name}] {message}")


class NoAvailableNodeError(HikariPlayerError):
    """Tidak ada node yang tersedia/sehat di dalam cluster."""


class RESTError(HikariPlayerError):
    """Lavalink REST API mengembalikan response error."""

    def __init__(self, status: int, message: str, path: str) -> None:
        self.status = status
        self.path = path
        super().__init__(f"REST {status} on {path}: {message}")


class TrackLoadError(HikariPlayerError):
    """Gagal memuat track (LoadType.ERROR)."""

    def __init__(self, message: str, severity: str, cause: str) -> None:
        self.severity = severity
        self.cause = cause
        super().__init__(message)


class PlayerNotFoundError(HikariPlayerError):
    """Tidak ada player aktif untuk guild yang dimaksud."""

    def __init__(self, guild_id: int) -> None:
        self.guild_id = guild_id
        super().__init__(f"Tidak ada player aktif untuk guild {guild_id}")
