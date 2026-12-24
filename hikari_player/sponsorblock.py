"""Model typed buat plugin SponsorBlock di Lavalink.

Struktur payload mengikuti dokumentasi plugin SponsorBlock
(https://github.com/topi314/Sponsorblock-Plugin): segmen punya field
``category``, ``start``, ``end``; chapter punya ``name``, ``start``,
``end``, ``duration``. Semua waktu dalam milidetik.

``from_payload`` toleran: field hilang / tipe aneh diganti default,
bukan meledak — event plugin nggak boleh bikin bot crash.
"""

from __future__ import annotations

import typing as t
from dataclasses import dataclass

__all__ = ("Segment", "Chapter")


def _as_ms(value: t.Any) -> int:
    """Ubah nilai waktu payload jadi milidetik int (0 kalau nggak bisa)."""
    if isinstance(value, bool):
        return 0
    if isinstance(value, (int, float)):
        return int(value)
    if isinstance(value, str):
        try:
            return int(float(value))
        except ValueError:
            return 0
    return 0


def _as_str(value: t.Any) -> str:
    return value if isinstance(value, str) else ""


@dataclass(slots=True, frozen=True)
class Segment:
    """Satu segmen SponsorBlock (sponsor/intro/outro/dll) di sebuah track."""

    category: str = ""
    """Kategori segmen, mis. ``"sponsor"``, ``"selfpromo"``, ``"intro"``."""

    start_ms: int = 0
    """Awal segmen dalam milidetik dari awal track."""

    end_ms: int = 0
    """Akhir segmen dalam milidetik dari awal track."""

    @property
    def duration_ms(self) -> int:
        return max(0, self.end_ms - self.start_ms)

    @classmethod
    def from_payload(cls, payload: t.Any) -> "Segment":
        data = payload if isinstance(payload, dict) else {}
        return cls(
            category=_as_str(data.get("category")),
            start_ms=_as_ms(data.get("start", data.get("startMs"))),
            end_ms=_as_ms(data.get("end", data.get("endMs"))),
        )

    @classmethod
    def list_from_payload(cls, payload: t.Any) -> "list[Segment]":
        if not isinstance(payload, list):
            return []
        return [cls.from_payload(item) for item in payload]


@dataclass(slots=True, frozen=True)
class Chapter:
    """Satu chapter di video/track yang lagi main."""

    name: str = ""
    """Judul chapter."""

    start_ms: int = 0
    """Awal chapter dalam milidetik dari awal track."""

    end_ms: int = 0
    """Akhir chapter dalam milidetik dari awal track."""

    duration_ms: int = 0
    """Durasi chapter dalam milidetik (dihitung dari start/end kalau payload nggak ngasih)."""

    @classmethod
    def from_payload(cls, payload: t.Any) -> "Chapter":
        data = payload if isinstance(payload, dict) else {}
        start = _as_ms(data.get("start", data.get("startMs")))
        end = _as_ms(data.get("end", data.get("endMs")))
        duration = _as_ms(data.get("duration", data.get("durationMs")))
        if duration <= 0 and end > start:
            duration = end - start
        return cls(
            name=_as_str(data.get("name") or data.get("title")),
            start_ms=start,
            end_ms=end,
            duration_ms=duration,
        )

    @classmethod
    def list_from_payload(cls, payload: t.Any) -> "list[Chapter]":
        if not isinstance(payload, list):
            return []
        return [cls.from_payload(item) for item in payload]
