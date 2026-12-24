"""A simple music bot example using hikari_player.

Run it with environment variables:
    DISCORD_TOKEN=... LAVALINK_HOST=127.0.0.1 LAVALINK_PORT=2333 \
    LAVALINK_PASSWORD=youshallnotpass python examples/simple_bot.py

Discord commands (prefix "!"):
    !join          the bot joins your voice channel
    !play <title>  search for a track, then play/queue it
    !skip          skip the current track
    !pause         pause / resume
    !queue         show the queue + total duration
    !lyrics        enable live lyrics (needs the LavaLyrics plugin on Lavalink)
    !leave         the bot leaves voice
"""

from __future__ import annotations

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
        host=os.environ.get("LAVALINK_HOST", "127.0.0.1"),
        port=int(os.environ.get("LAVALINK_PORT", "2333")),
        password=os.environ.get("LAVALINK_PASSWORD", "youshallnotpass"),
    )
    print("Lavalink node connected, bot is ready.")


@bot.listen(hikari_player.PlayerTrackStartEvent)
async def on_track_start(event: hikari_player.PlayerTrackStartEvent) -> None:
    print(f"[{event.guild_id}] Now playing: {event.track.info.title}")


@bot.listen(hikari_player.PlayerLyricsLineEvent)
async def on_lyrics_line(event: hikari_player.PlayerLyricsLineEvent) -> None:
    if not event.skipped:
        print(f"[{event.guild_id}] ♪ {event.line.text}")


@bot.listen(hikari_player.PlayerSegmentSkippedEvent)
async def on_segment_skipped(event: hikari_player.PlayerSegmentSkippedEvent) -> None:
    print(f"[{event.guild_id}] Segment {event.segment.category} skipped automatically.")


@bot.listen(hikari.GuildMessageCreateEvent)
async def on_message(event: hikari.GuildMessageCreateEvent) -> None:
    if event.is_bot or not event.content or not event.content.startswith("!"):
        return
    command, _, arg = event.content[1:].partition(" ")
    player = players.get_or_create(event.guild_id)

    if command == "join":
        voice_state = bot.cache.get_voice_state(event.guild_id, event.author_id)
        if voice_state is None or voice_state.channel_id is None:
            await event.message.respond("You need to join a voice channel first.")
            return
        await player.connect(voice_state.channel_id)
        await event.message.respond("Joined voice! Request a track with `!play <title>`.")
    elif command == "play" and arg.strip():
        track = await player.play_search(arg.strip(), requester_id=event.author_id)
        if track is None:
            await event.message.respond("Track not found.")
        elif player.current is track:
            await event.message.respond(f"▶️ Now playing **{track.info.title}**")
        else:
            await event.message.respond(f"➕ Queued: **{track.info.title}**")
    elif command == "skip":
        await player.skip()
    elif command == "pause":
        if player.paused:
            await player.resume()
        else:
            await player.pause()
    elif command == "queue":
        total_s = player.queue_total_duration_ms // 1000
        await event.message.respond(
            f"Queue: {len(player.queue)} tracks, total {total_s // 60}:{total_s % 60:02d}."
        )
    elif command == "lyrics":
        await player.subscribe_lyrics()
        await event.message.respond("Live lyrics enabled (see the bot log).")
    elif command == "leave":
        await player.destroy()


if __name__ == "__main__":
    bot.run()
