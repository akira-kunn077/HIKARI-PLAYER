"""Audio filter dataclasses — dikirim ke Lavalink lewat `update_player` field `filters`."""

from __future__ import annotations

import typing as t
from dataclasses import dataclass, field

__all__ = (
    "Equalizer",
    "EQBand",
    "Karaoke",
    "Timescale",
    "Tremolo",
    "Vibrato",
    "Rotation",
    "Distortion",
    "ChannelMix",
    "LowPass",
    "Filters",
)


@dataclass
class EQBand:
    """Satu band pada equalizer 15-band Lavalink (band 0-14, gain -0.25 s.d. 1.0)."""

    band: int
    gain: float = 0.0

    def to_payload(self) -> dict[str, t.Any]:
        return {"band": self.band, "gain": self.gain}


@dataclass
class Equalizer:
    """15-band equalizer. Gain 0.0 = default, -0.25 = minimum, 1.0 = +4 dB."""

    bands: list[EQBand] = field(default_factory=list)

    @classmethod
    def flat(cls) -> "Equalizer":
        """Semua band di 0 (tidak ada perubahan)."""
        return cls(bands=[EQBand(i, 0.0) for i in range(15)])

    @classmethod
    def boost(cls) -> "Equalizer":
        """Preset bass boost ringan."""
        gains = [0.2, 0.15, 0.1, 0.05, 0.0, -0.05, -0.1, -0.1, -0.1, -0.1, -0.1, -0.1, -0.1, -0.1, -0.1]
        return cls(bands=[EQBand(i, g) for i, g in enumerate(gains)])

    @classmethod
    def metal(cls) -> "Equalizer":
        """Preset metal/rock — mid scooped, treble tinggi."""
        gains = [0.0, 0.1, 0.1, 0.15, 0.13, 0.1, 0.0, 0.125, 0.175, 0.175, 0.125, 0.125, 0.1, 0.075, 0.0]
        return cls(bands=[EQBand(i, g) for i, g in enumerate(gains)])

    @classmethod
    def piano(cls) -> "Equalizer":
        """Preset piano — treble dan mid-high diperkuat."""
        gains = [-0.25, -0.25, -0.125, 0.0, 0.25, 0.25, 0.0, -0.25, -0.25, 0.0, 0.0, 0.5, 0.25, -0.025, 0.0]
        return cls(bands=[EQBand(i, g) for i, g in enumerate(gains)])

    def to_payload(self) -> list[dict[str, t.Any]]:
        return [b.to_payload() for b in self.bands]


@dataclass
class Karaoke:
    """Filter karaoke — reduksi vokal dari audio stereo."""

    level: float = 1.0
    """0.0–1.0. Seberapa kuat efek karaoke."""
    mono_level: float = 1.0
    filter_band: float = 220.0
    """Frekuensi tengah (Hz) yang akan ditekan."""
    filter_width: float = 100.0

    def to_payload(self) -> dict[str, t.Any]:
        return {
            "level": self.level,
            "monoLevel": self.mono_level,
            "filterBand": self.filter_band,
            "filterWidth": self.filter_width,
        }


@dataclass
class Timescale:
    """Ubah speed, pitch, dan rate audio secara independen."""

    speed: float = 1.0
    """Kecepatan putar. 1.0 = normal, 2.0 = 2x cepat."""
    pitch: float = 1.0
    """Nada suara. 1.0 = normal, 0.5 = satu oktaf bawah."""
    rate: float = 1.0
    """Rate sampling. Mempengaruhi pitch DAN speed sekaligus."""

    def to_payload(self) -> dict[str, t.Any]:
        return {"speed": self.speed, "pitch": self.pitch, "rate": self.rate}


@dataclass
class Tremolo:
    """Efek tremolo — osilasi volume periodik."""

    frequency: float = 2.0
    """Frekuensi osilasi dalam Hz."""
    depth: float = 0.5
    """Kedalaman osilasi (0.0–1.0)."""

    def to_payload(self) -> dict[str, t.Any]:
        return {"frequency": self.frequency, "depth": self.depth}


@dataclass
class Vibrato:
    """Efek vibrato — osilasi pitch periodik."""

    frequency: float = 2.0
    """Frekuensi osilasi dalam Hz (maks 14 Hz)."""
    depth: float = 0.5
    """Kedalaman osilasi (0.0–1.0)."""

    def to_payload(self) -> dict[str, t.Any]:
        return {"frequency": self.frequency, "depth": self.depth}


@dataclass
class Rotation:
    """Efek audio 8D — rotasi audio di ruang stereo."""

    rotation_hz: float = 0.2
    """Kecepatan rotasi dalam Hz. 0.2 = efek 8D yang halus."""

    def to_payload(self) -> dict[str, t.Any]:
        return {"rotationHz": self.rotation_hz}


@dataclass
class Distortion:
    """Distorsi audio dengan gelombang sinus/kosinus."""

    sin_offset: float = 0.0
    sin_scale: float = 1.0
    cos_offset: float = 0.0
    cos_scale: float = 1.0
    tan_offset: float = 0.0
    tan_scale: float = 1.0
    offset: float = 0.0
    scale: float = 1.0

    def to_payload(self) -> dict[str, t.Any]:
        return {
            "sinOffset": self.sin_offset,
            "sinScale": self.sin_scale,
            "cosOffset": self.cos_offset,
            "cosScale": self.cos_scale,
            "tanOffset": self.tan_offset,
            "tanScale": self.tan_scale,
            "offset": self.offset,
            "scale": self.scale,
        }


@dataclass
class ChannelMix:
    """Campur channel kiri dan kanan — bisa buat efek mono, swap, dll."""

    left_to_left: float = 1.0
    left_to_right: float = 0.0
    right_to_left: float = 0.0
    right_to_right: float = 1.0

    @classmethod
    def mono(cls) -> "ChannelMix":
        """Kedua channel disamain jadi mono."""
        return cls(left_to_left=0.5, left_to_right=0.5, right_to_left=0.5, right_to_right=0.5)

    @classmethod
    def swap(cls) -> "ChannelMix":
        """Tukar channel kiri dan kanan."""
        return cls(left_to_left=0.0, left_to_right=1.0, right_to_left=1.0, right_to_right=0.0)

    def to_payload(self) -> dict[str, t.Any]:
        return {
            "leftToLeft": self.left_to_left,
            "leftToRight": self.left_to_right,
            "rightToLeft": self.right_to_left,
            "rightToRight": self.right_to_right,
        }


@dataclass
class LowPass:
    """Low-pass filter — reduksi frekuensi tinggi, bikin audio terdengar 'lebih lembut'."""

    smoothing: float = 20.0
    """Makin tinggi, makin banyak frekuensi tinggi yang dipotong."""

    def to_payload(self) -> dict[str, t.Any]:
        return {"smoothing": self.smoothing}


@dataclass
class Filters:
    """
    Kumpulan semua filter yang bisa dikirim ke Lavalink sekaligus.
    Set field ke None untuk skip/tidak mengaktifkan filter tersebut.
    """

    volume: float | None = None
    """Volume 0.0–5.0. Berbeda dengan volume player (ini filter, bukan REST volume)."""
    equalizer: Equalizer | None = None
    karaoke: Karaoke | None = None
    timescale: Timescale | None = None
    tremolo: Tremolo | None = None
    vibrato: Vibrato | None = None
    rotation: Rotation | None = None
    distortion: Distortion | None = None
    channel_mix: ChannelMix | None = None
    low_pass: LowPass | None = None

    @classmethod
    def reset(cls) -> "Filters":
        """Kembalikan semua filter ke default (kosong = reset di Lavalink)."""
        return cls()

    @classmethod
    def nightcore(cls) -> "Filters":
        """Preset nightcore — speed dan pitch naik."""
        return cls(timescale=Timescale(speed=1.2, pitch=1.2, rate=1.0))

    @classmethod
    def vaporwave(cls) -> "Filters":
        """Preset vaporwave — pitch dan speed turun."""
        return cls(timescale=Timescale(speed=0.85, pitch=0.85, rate=1.0))

    @classmethod
    def audio_8d(cls) -> "Filters":
        """Preset 8D audio."""
        return cls(rotation=Rotation(rotation_hz=0.2))

    @classmethod
    def bass_boost(cls) -> "Filters":
        """Preset bass boost."""
        return cls(equalizer=Equalizer.boost())

    def to_payload(self) -> dict[str, t.Any]:
        payload: dict[str, t.Any] = {}
        if self.volume is not None:
            payload["volume"] = self.volume
        if self.equalizer is not None:
            payload["equalizer"] = self.equalizer.to_payload()
        if self.karaoke is not None:
            payload["karaoke"] = self.karaoke.to_payload()
        if self.timescale is not None:
            payload["timescale"] = self.timescale.to_payload()
        if self.tremolo is not None:
            payload["tremolo"] = self.tremolo.to_payload()
        if self.vibrato is not None:
            payload["vibrato"] = self.vibrato.to_payload()
        if self.rotation is not None:
            payload["rotation"] = self.rotation.to_payload()
        if self.distortion is not None:
            payload["distortion"] = self.distortion.to_payload()
        if self.channel_mix is not None:
            payload["channelMix"] = self.channel_mix.to_payload()
        if self.low_pass is not None:
            payload["lowPass"] = self.low_pass.to_payload()
        return payload
