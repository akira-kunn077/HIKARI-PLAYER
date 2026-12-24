"""Model typed buat lirik dari plugin LavaLyrics.

Struktur payload mengikuti dokumentasi plugin LavaLyrics
(https://github.com/topi314/LavaLyrics): Lyrics Object punya field
``sourceName``, ``provider``, ``text``, ``lines``, dan ``plugin``;
tiap baris punya ``timestamp``, ``duration``, ``line``, dan ``plugin``.

Semua ``from_payload`` di sini TOLERAN: field yang hilang / tipe-nya
nggak sesuai diganti default yang masuk akal, bukan meledak. Plugin
lirik itu opsional dan payload-nya bisa beda-beda antar sumber, jadi
library nggak boleh crash cuma gara-gara satu field aneh.
"""

from __future__ import annotations

import typing as t
from dataclasses import dataclass, field

__all__ = ("Lyrics", "LyricsLine")


def _as_int(value: t.Any) -> int | None:
    """Ubah nilai payload jadi int kalau bisa, selain itu None (bool bukan int di sini)."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            return None
    return None


def _as_str(value: t.Any) -> str | None:
    return value if isinstance(value, str) else None


def _as_dict(value: t.Any) -> dict[str, t.Any]:
    return value if isinstance(value, dict) else {}


@dataclass(slots=True, frozen=True)
class LyricsLine:
    """Satu baris lirik bersinkron waktu."""

    timestamp_ms: int = 0
    """Waktu baris ini mulai (milidetik dari awal lagu)."""

    duration_ms: int | None = None
    """Durasi baris dalam milidetik, ``None`` kalau sumbernya nggak ngasih tahu."""

    text: str = ""
    """Teks barisnya (field ``line`` di payload LavaLyrics)."""

    plugin_info: dict[str, t.Any] = field(default_factory=dict)
    """Data tambahan khusus plugin (field ``plugin`` di payload)."""

    @classmethod
    def from_payload(cls, payload: t.Any) -> "LyricsLine":
        """Bikin dari satu item ``lines`` payload LavaLyrics. Toleran field hilang/aneh.

        Item berupa string polos juga diterima (dianggap teks baris tanpa timestamp),
        karena sebagian sumber lirik ngirim baris tanpa sinkronisasi waktu.
        """
        if isinstance(payload, str):
            return cls(text=payload)
        data = _as_dict(payload)
        # "line" nama resmi LavaLyrics; "text" diterima sebagai fallback sumber lain.
        text = _as_str(data.get("line"))
        if text is None:
            text = _as_str(data.get("text")) or ""
        return cls(
            timestamp_ms=_as_int(data.get("timestamp")) or 0,
            duration_ms=_as_int(data.get("duration")),
            text=text,
            plugin_info=_as_dict(data.get("plugin")),
        )


@dataclass(slots=True, frozen=True)
class Lyrics:
    """Hasil lirik utuh dari plugin LavaLyrics (response GET lirik / LyricsFoundEvent)."""

    source_name: str | None = None
    """Nama sumber liriknya diambil (field ``sourceName``), mis. ``"spotify"``."""

    provider: str | None = None
    """Nama provider lirik di sumber itu, mis. ``"MusixMatch"``."""

    text: str | None = None
    """Teks lirik utuh tanpa sinkronisasi waktu. Sering ``None`` kalau ``lines`` terisi."""

    lines: list[LyricsLine] = field(default_factory=list)
    """Baris-baris lirik bersinkron waktu (kosong kalau cuma ada ``text``)."""

    plugin_info: dict[str, t.Any] = field(default_factory=dict)
    """Data tambahan khusus plugin (field ``plugin`` di payload)."""

    @classmethod
    def from_payload(cls, payload: t.Any) -> "Lyrics | None":
        """
        Bikin dari payload Lyrics Object LavaLyrics.

        Return ``None`` kalau payload-nya bukan dict sama sekali (mis. response
        204 No Content dari plugin = lirik nggak ketemu, yang di REST client
        kita jadi ``None``). Field yang hilang di dalam dict ditoleransi.
        """
        if not isinstance(payload, dict):
            return None
        raw_lines = payload.get("lines")
        lines = (
            [LyricsLine.from_payload(item) for item in raw_lines]
            if isinstance(raw_lines, list)
            else []
        )
        return cls(
            source_name=_as_str(payload.get("sourceName")) or _as_str(payload.get("source")),
            provider=_as_str(payload.get("provider")),
            text=_as_str(payload.get("text")),
            lines=lines,
            plugin_info=_as_dict(payload.get("plugin")),
        )

    @property
    def plain_lines(self) -> list[str]:
        """
        Baris teks lirik yang nggak kosong, siap ditampilkan.

        Ambil dari ``lines`` kalau ada isinya; kalau nggak, pecah ``text``
        per baris. Ini perilaku yang sama dengan yang selama ini dilakukan
        manual dari dict mentah di lapisan bot.
        """
        texts = [line.text.strip() for line in self.lines if line.text.strip()]
        if texts:
            return texts
        if self.text:
            return [ln.strip() for ln in self.text.splitlines() if ln.strip()]
        return []

    def line_at(self, position_ms: int) -> LyricsLine | None:
        """Baris lirik yang sedang aktif di posisi ``position_ms`` (None kalau belum ada / nggak bersinkron)."""
        current: LyricsLine | None = None
        for line in self.lines:
            if line.timestamp_ms <= position_ms and (
                current is None or line.timestamp_ms >= current.timestamp_ms
            ):
                current = line
        return current
