"""Event dataclasses hasil parsing payload `op: event` / `op: playerUpdate`."""

from __future__ import annotations

import typing as t
from dataclasses import dataclass

from hikari_player.enums import EventType
from hikari_player.track import Track

__all__ = (
    "TrackStartEvent",
    "TrackEndEvent",
    "TrackExceptionEvent",
    "TrackStuckEvent",
    "WebSocketClosedEvent",
    "PlayerUpdateEvent",
    "LavalinkEvent",
    "parse_event",
)


@dataclass(slots=True, frozen=True)
class TrackStartEvent:
    guild_id: int
    track: Track


@dataclass(slots=True, frozen=True)
class TrackEndEvent:
    guild_id: int
    track: Track
    reason: str
    """Salah satu dari: finished, loadFailed, stopped, replaced, cleanup."""

    @property
    def may_start_next(self) -> bool:
        """True kalau player harus lanjut ke track berikutnya di queue."""
        return self.reason in ("finished", "loadFailed")


@dataclass(slots=True, frozen=True)
class TrackExceptionEvent:
    guild_id: int
    track: Track
    message: str
    severity: str
    cause: str


@dataclass(slots=True, frozen=True)
class TrackStuckEvent:
    guild_id: int
    track: Track
    threshold_ms: int


@dataclass(slots=True, frozen=True)
class WebSocketClosedEvent:
    guild_id: int
    code: int
    reason: str
    by_remote: bool


@dataclass(slots=True, frozen=True)
class PlayerUpdateEvent:
    guild_id: int
    time_ms: int
    position_ms: int
    connected: bool
    ping_ms: int


LavalinkEvent = (
    TrackStartEvent
    | TrackEndEvent
    | TrackExceptionEvent
    | TrackStuckEvent
    | WebSocketClosedEvent
)


def parse_event(guild_id: int, payload: dict[str, t.Any]) -> LavalinkEvent | None:
    """Ubah payload mentah `op: event` jadi dataclass yang sesuai. None kalau tipe tidak dikenal."""
    event_type = payload.get("type")

    if event_type == EventType.TRACK_START.value:
        return TrackStartEvent(guild_id=guild_id, track=Track.from_payload(payload["track"]))

    if event_type == EventType.TRACK_END.value:
        return TrackEndEvent(
            guild_id=guild_id,
            track=Track.from_payload(payload["track"]),
            reason=payload["reason"],
        )

    if event_type == EventType.TRACK_EXCEPTION.value:
        exc = payload["exception"]
        return TrackExceptionEvent(
            guild_id=guild_id,
            track=Track.from_payload(payload["track"]),
            message=exc.get("message", "unknown"),
            severity=exc["severity"],
            cause=exc["cause"],
        )

    if event_type == EventType.TRACK_STUCK.value:
        return TrackStuckEvent(
            guild_id=guild_id,
            track=Track.from_payload(payload["track"]),
            threshold_ms=payload["thresholdMs"],
        )

    if event_type == EventType.WEBSOCKET_CLOSED.value:
        return WebSocketClosedEvent(
            guild_id=guild_id,
            code=payload["code"],
            reason=payload["reason"],
            by_remote=payload["byRemote"],
        )

    return None


def parse_player_update(guild_id: int, payload: dict[str, t.Any]) -> PlayerUpdateEvent:
    state = payload["state"]
    return PlayerUpdateEvent(
        guild_id=guild_id,
        time_ms=state["time"],
        position_ms=state.get("position", 0),
        connected=state["connected"],
        ping_ms=state.get("ping", -1),
    )
