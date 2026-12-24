# hikari-player

A [Lavalink](https://lavalink.dev) **v4** client for the
[Hikari](https://github.com/hikari-py/hikari) Discord framework, with
**multi-node cluster** support. Built for the HIKARI music bot, but usable
by any Hikari bot.

Current version: **1.0.0**

*Versi Bahasa Indonesia ada di bawah / Indonesian version below.*

## Features

- **Per-guild player**: play, pause/resume, skip, skip to a specific
  position, stop, seek, volume, replay the previous track from history.
- **One-step play from search**: `player.play_search("song title")`
  searches and plays immediately (or queues if something is already
  playing).
- **Play a slice of a track**: `play(track, start_position_ms=30_000,
  end_time_ms=60_000)` for previews or specific sections.
- **Full queue**: add, play-next, insert, move, remove, shuffle,
  filter/find/remove-if, loop (off / one track / whole queue),
  `queue.total_duration_ms`.
- **Local position without a REST call**: `player.estimated_position_ms`
  (alias `position_now_ms`) is extrapolated from the last update, freezes
  while paused, and is clamped to the track duration.
- **Autoplay** with 3 modes: off, partial (from a manual `auto_queue`),
  enabled (finds related tracks itself when the queue runs out).
- **Search** YouTube, YouTube Music, SoundCloud, Spotify, Apple Music,
  Deezer (plugin-based sources need LavaSrc on the Lavalink server), plus
  typed per-type search via the LavaSearch plugin
  (`node.load_search_typed(...)` → `SearchResult`).
- **Audio filters**: every Lavalink filter (equalizer, karaoke,
  timescale, tremolo, vibrato, rotation 8D, distortion, channel mix,
  lowpass) plus nightcore, vaporwave, 8D, and bassboost presets.
- **Multi-node cluster**: several Lavalink servers at once, guilds stick
  to one node, automatic least-loaded node selection, failover when a
  node goes down, manual node moves without stopping playback, session
  resume.
- **Native Hikari events**: track start/end/error/stuck, queue finished,
  node ready/disconnected, node stats, idle player, voice closed —
  listen with `@bot.listen(...)` like any other Hikari event.
- **Empty-channel and idle-player detection** (idle timeout plus a limit
  on playing to an empty channel).
- **Lavalink plugins** (when enabled on the server):
  - **LavaLyrics**: typed lyrics (`player.fetch_lyrics_typed()` →
    `Lyrics`) and live line-by-line lyrics (`player.subscribe_lyrics()`
    → `PlayerLyricsLineEvent`).
  - **SponsorBlock**: configure auto-skipped segment categories, plus
    typed events `PlayerSegmentSkippedEvent`,
    `PlayerSegmentsLoadedEvent`, `PlayerChaptersLoadedEvent`,
    `PlayerChapterStartedEvent`, `PlayerChaptersLoadFailedEvent`.
  - Other unmodeled plugin events are still forwarded as `ExtraEvent`
    with the raw payload (the typed events above are also accompanied by
    an `ExtraEvent` for backward compatibility with older listeners).

## Installation

Requires Python ≥ 3.10, `hikari`, and `aiohttp` (both installed
automatically as dependencies), plus a running Lavalink v4 server.

```bash
pip install hikari-player
```

Alternatively, copy the `hikari_player/` folder into your project
(vendored) — that is how the HIKARI bot uses it.

## Example

```python
import os

import hikari
import hikari_player

bot = hikari.GatewayBot(token=os.environ["DISCORD_TOKEN"])
cluster = hikari_player.Cluster(bot)
players = hikari_player.PlayerManager(cluster)


@bot.listen(hikari.ShardReadyEvent)
async def on_ready(event: hikari.ShardReadyEvent) -> None:
    await cluster.add_node(
        name="main",
        host="127.0.0.1",
        port=2333,
        password="youshallnotpass",
    )


@bot.listen(hikari_player.PlayerTrackStartEvent)
async def on_track_start(event: hikari_player.PlayerTrackStartEvent) -> None:
    print(f"Now playing: {event.track.info.title}")


@bot.listen(hikari_player.PlayerLyricsLineEvent)
async def on_lyrics_line(event: hikari_player.PlayerLyricsLineEvent) -> None:
    print(f"♪ {event.line.text}")


async def play_song(guild_id: int, channel_id: int, query: str) -> None:
    player = players.get_or_create(guild_id)
    await player.connect(channel_id)
    track = await player.play_search(query)  # search + play/queue
    if track is None:
        print("Track not found")
    await player.set_filters(hikari_player.Filters.bass_boost())
    await player.subscribe_lyrics()  # needs the LavaLyrics plugin


bot.run()
```

A more complete example bot (`!join`, `!play`, `!skip`, etc.) is in
[`examples/simple_bot.py`](examples/simple_bot.py).

## Plugin notes

Plugin features only work when the plugin is enabled on the Lavalink
server:

| Feature | Lavalink server plugin |
| --- | --- |
| Lyrics + live lyrics | LavaLyrics (Lavalink ≥ 4.0.8) |
| SponsorBlock + chapters | SponsorBlock-Plugin |
| `load_search_typed` | LavaSearch (+ sources such as LavaSrc) |
| Spotify/Apple Music/Deezer search | LavaSrc |

If a plugin is missing, the REST call raises `RESTError` (usually status
404) — handle it in your bot code.

## Tests

```bash
python -m unittest discover -s tests -v
```

The tests do not need a real Discord/Lavalink (node and REST are faked).
Behavior against a real Lavalink/Discord still needs live testing,
especially the plugin paths above.

## Changelog

### 1.0.0

- First stable release on PyPI, with a bilingual README (English +
  Indonesian). The API is unchanged from 0.5.0.

### 0.5.0

- Typed lyrics (`Lyrics`, `LyricsLine`) + `fetch_lyrics_typed()` on
  Player/REST, and live lyrics: `subscribe_lyrics()` /
  `unsubscribe_lyrics()` with `PlayerLyricsFoundEvent`,
  `PlayerLyricsNotFoundEvent`, `PlayerLyricsLineEvent`.
- Typed SponsorBlock events: `Segment`/`Chapter` +
  `PlayerSegmentsLoadedEvent`, `PlayerSegmentSkippedEvent`,
  `PlayerChaptersLoadedEvent`, `PlayerChapterStartedEvent`,
  `PlayerChaptersLoadFailedEvent`.
- Player helpers: `play_search()`, `queue_total_duration_ms`,
  `remaining_duration_ms`, `estimated_position_ms` / `position_now_ms`,
  and slice limits in `play(start_position_ms=..., end_time_ms=...)`.
- Typed advanced search: `SearchResult` and friends +
  `load_search_typed()` on REST/Node.
- Pip-installable packaging (`pyproject.toml`), README, and example.
- The WebSocket `Client-Name` header is now always in sync with
  `__version__` (it was stuck at 0.1.0).
- All older APIs remain compatible; `fetch_lyrics()` and
  `load_search()` still return raw dicts.

---

# hikari-player (Bahasa Indonesia)

Client [Lavalink](https://lavalink.dev) **v4** buat framework
[Hikari](https://github.com/hikari-py/hikari) (Discord), dengan dukungan
**cluster multi-node**. Ditulis buat bot musik HIKARI, tapi bisa dipakai
bot Hikari mana pun.

Versi saat ini: **1.0.0**

## Fitur

- **Player per guild**: play, pause/resume, skip, skip ke nomor tertentu,
  stop, seek, volume, putar lagu sebelumnya dari history.
- **Play satu langkah dari pencarian**: `player.play_search("judul lagu")`
  langsung mencari lalu memutar (atau mengantrekan kalau lagi ada lagu
  main).
- **Play potongan lagu**: `play(track, start_position_ms=30_000,
  end_time_ms=60_000)` buat preview / potongan tertentu.
- **Queue lengkap**: tambah, play-next, sisip, geser, hapus, shuffle,
  filter/find/remove-if, loop (mati / 1 lagu / seluruh queue),
  `queue.total_duration_ms`.
- **Posisi lokal tanpa REST call**: `player.estimated_position_ms`
  (alias `position_now_ms`) diekstrapolasi dari update terakhir, berhenti
  saat pause, ter-clamp ke durasi lagu.
- **Autoplay** 3 mode: mati, partial (dari `auto_queue` manual), enabled
  (cari lagu related sendiri pas queue habis).
- **Pencarian** YouTube, YouTube Music, SoundCloud, Spotify, Apple Music,
  Deezer (yang berbasis plugin butuh LavaSrc di server Lavalink), plus
  pencarian lanjutan typed per tipe lewat plugin LavaSearch
  (`node.load_search_typed(...)` → `SearchResult`).
- **Filter audio** semua filter Lavalink (equalizer, karaoke, timescale,
  tremolo, vibrato, rotation 8D, distortion, channel mix, lowpass) plus
  preset nightcore, vaporwave, 8D, bassboost.
- **Cluster multi-node**: banyak server Lavalink sekaligus, guild nempel
  ke satu node, otomatis pilih node paling ringan, failover kalau node
  down, pindah node manual tanpa stop lagu, session resume.
- **Event native Hikari**: lagu mulai/selesai/error/macet, queue habis,
  node siap/putus, statistik node, player nganggur, voice tertutup —
  didengarkan pakai `@bot.listen(...)` seperti event Hikari biasa.
- **Deteksi channel kosong & player nganggur** (timeout idle + batas lagu
  main di channel kosong).
- **Plugin Lavalink** (kalau aktif di server):
  - **LavaLyrics**: lirik typed (`player.fetch_lyrics_typed()` →
    `Lyrics`) dan lirik live per baris (`player.subscribe_lyrics()` →
    `PlayerLyricsLineEvent`).
  - **SponsorBlock**: atur kategori segmen yang di-skip otomatis, plus
    event typed `PlayerSegmentSkippedEvent`,
    `PlayerSegmentsLoadedEvent`, `PlayerChaptersLoadedEvent`,
    `PlayerChapterStartedEvent`, `PlayerChaptersLoadFailedEvent`.
  - Event plugin lain yang belum dimodelkan tetap diteruskan sebagai
    `ExtraEvent` dengan payload mentah (event typed di atas juga tetap
    disertai `ExtraEvent` demi kompatibilitas listener lama).

## Instalasi

Butuh Python ≥ 3.10, `hikari`, dan `aiohttp` (keduanya otomatis ikut
terinstall sebagai dependensi), plus server Lavalink v4 yang jalan.

```bash
pip install hikari-player
```

Alternatif tanpa pip: salin folder `hikari_player/` ke proyekmu
(vendored) — cara ini yang dipakai bot HIKARI.

Contoh pemakaian, catatan plugin, dan cara menjalankan tes sama seperti
versi Bahasa Inggris di atas; contoh bot yang lebih utuh ada di
[`examples/simple_bot.py`](examples/simple_bot.py).

## Changelog

### 1.0.0

- Rilis stabil pertama di PyPI, dengan README dua bahasa (Inggris +
  Indonesia). API-nya sama dengan 0.5.0, tidak ada perubahan kode.

### 0.5.0

- Lirik typed (`Lyrics`, `LyricsLine`) + `fetch_lyrics_typed()` di
  Player/REST, dan lirik live: `subscribe_lyrics()` /
  `unsubscribe_lyrics()` dengan event `PlayerLyricsFoundEvent`,
  `PlayerLyricsNotFoundEvent`, `PlayerLyricsLineEvent`.
- Event SponsorBlock typed: `Segment`/`Chapter` +
  `PlayerSegmentsLoadedEvent`, `PlayerSegmentSkippedEvent`,
  `PlayerChaptersLoadedEvent`, `PlayerChapterStartedEvent`,
  `PlayerChaptersLoadFailedEvent`.
- Helper player: `play_search()`, `queue_total_duration_ms`,
  `remaining_duration_ms`, `estimated_position_ms` / `position_now_ms`,
  dan batas potongan di `play(start_position_ms=..., end_time_ms=...)`.
- Pencarian lanjutan typed: `SearchResult` dan kawan-kawan +
  `load_search_typed()` di REST/Node.
- Kemasan pip-installable (`pyproject.toml`), README, dan contoh.
- Header `Client-Name` WebSocket sekarang selalu sinkron dengan
  `__version__` (sebelumnya nyangkut di 0.1.0).
- Semua API lama tetap kompatibel; `fetch_lyrics()` dan `load_search()`
  tetap mengembalikan dict mentah.
