<h1 align="center">HIKARI-PLAYER</h1>

<p align="center">
  Lavalink v4 client for the Hikari Discord framework
</p>

<p align="center">
  <a href="https://pypi.org/project/hikari-player/"><img src="https://img.shields.io/pypi/v/hikari-player?style=for-the-badge&labelColor=1a1b27&color=7aa2f7" alt="PyPI" /></a>
  <a href="https://pypi.org/project/hikari-player/"><img src="https://img.shields.io/pypi/pyversions/hikari-player?style=for-the-badge&labelColor=1a1b27&color=7aa2f7" alt="Python" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/akira-kunn077/HIKARI-PLAYER?style=for-the-badge&labelColor=1a1b27&color=7aa2f7" alt="License" /></a>
</p>

<p align="center">
  🎵 Play music in your Hikari bot — queues, filters, lyrics, and a
  multi-node <a href="https://lavalink.dev">Lavalink</a> cluster included.
</p>

---

## 📦 Install

```bash
pip install hikari-player
```

Requires Python 3.10+ and a running Lavalink v4 server.

## 🚀 Quick start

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
        name="main", host="127.0.0.1", port=2333, password="youshallnotpass"
    )


@bot.listen(hikari_player.PlayerTrackStartEvent)
async def on_track_start(event: hikari_player.PlayerTrackStartEvent) -> None:
    print(f"Now playing: {event.track.info.title}")


async def play_song(guild_id: int, channel_id: int, query: str) -> None:
    player = players.get_or_create(guild_id)
    await player.connect(channel_id)
    await player.play_search(query)  # search, then play or queue


bot.run()
```

A fuller example bot is in [`examples/simple_bot.py`](examples/simple_bot.py).

## ✨ Features

| | |
| --- | --- |
| 🎵 **Playback** | Player per guild — play, pause, seek, volume, stop, history |
| 📋 **Queue** | Play-next, insert, move, remove, shuffle, loop, autoplay |
| 🔍 **Search** | YouTube, YouTube Music, SoundCloud, and more via plugins |
| 🎚️ **Filters** | Equalizer, timescale, karaoke, 8D, bassboost, and more |
| 🌐 **Cluster** | Multiple Lavalink nodes, least-loaded selection, failover |
| 📡 **Events** | Native Hikari events for tracks, queue, and node status |
| 🔌 **Plugins** | Lyrics + live lyrics, SponsorBlock, advanced search, extra sources |

> Plugin features need the matching plugin enabled on your Lavalink server.

## 🧪 Tests

```bash
python -m unittest discover -s tests -v
```

## 📄 License

[MIT](LICENSE)

<p align="center">
  <sub>🎵 hikari-player
