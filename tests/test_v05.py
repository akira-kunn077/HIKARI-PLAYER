"""Tes unit fitur v0.5.0 hikari_player.

Jalankan dari root proyek library:
    python -m unittest discover -s tests -v
atau langsung:
    python tests/test_v05.py

Nggak butuh Discord/Lavalink beneran: hikari/aiohttp di-stub kalau
belum terinstall, node/REST diganti fake yang mencatat panggilan.
"""

from __future__ import annotations

import asyncio
import os
import sys
import time
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

# ---- stub hikari/aiohttp kalau belum terinstall (tes harus jalan di mana aja) ----
try:
    import hikari  # noqa: F401
except ImportError:
    hikari = types.ModuleType("hikari")

    class Event:
        ...

    class RESTAware:
        ...

    class GatewayBot:
        ...

    class VoiceStateUpdateEvent(Event):
        def __init__(self, state, old_state=None):
            self.state, self.old_state = state, old_state

    class VoiceServerUpdateEvent(Event):
        def __init__(self, guild_id, token, raw_endpoint):
            self.guild_id, self.token, self.raw_endpoint = guild_id, token, raw_endpoint

    for _name, _value in dict(
        Event=Event, RESTAware=RESTAware, GatewayBot=GatewayBot,
        VoiceStateUpdateEvent=VoiceStateUpdateEvent,
        VoiceServerUpdateEvent=VoiceServerUpdateEvent,
    ).items():
        setattr(hikari, _name, _value)
    sys.modules["hikari"] = hikari

try:
    import aiohttp  # noqa: F401
except ImportError:
    aiohttp = types.ModuleType("aiohttp")

    class ClientError(Exception):
        ...

    class ClientConnectionError(ClientError):
        ...

    class ServerDisconnectedError(ClientError):
        ...

    class WSMsgType:
        TEXT, CLOSED, CLOSING, ERROR = "TEXT", "CLOSED", "CLOSING", "ERROR"

    class ClientSession:
        def __init__(self, *a, **k):
            self.closed = False

    aiohttp.ClientError = ClientError
    aiohttp.ClientConnectionError = ClientConnectionError
    aiohttp.ServerDisconnectedError = ServerDisconnectedError
    aiohttp.WSMsgType = WSMsgType
    aiohttp.ClientSession = ClientSession
    aiohttp.ClientWebSocketResponse = object
    sys.modules["aiohttp"] = aiohttp

import hikari_player  # noqa: E402
from hikari_player import (  # noqa: E402
    Chapter,
    ExtraEvent,
    Lyrics,
    LyricsLine,
    Player,
    PlayerChapterStartedEvent,
    PlayerChaptersLoadFailedEvent,
    PlayerLyricsFoundEvent,
    PlayerLyricsLineEvent,
    PlayerLyricsNotFoundEvent,
    PlayerSegmentSkippedEvent,
    Queue,
    SearchResult,
    Segment,
    Track,
    TrackInfo,
    TrackSource,
)
from hikari_player.cluster import Cluster  # noqa: E402
from hikari_player.rest import RESTClient  # noqa: E402
from hikari_player.ws import WebSocketClient  # noqa: E402


def make_track(title="Lagu", length_ms=200_000, *, is_stream=False, identifier=None):
    return Track(
        encoded=f"enc-{title}",
        info=TrackInfo(
            identifier=identifier or title,
            is_seekable=True,
            author="Artis",
            length_ms=length_ms,
            is_stream=is_stream,
            position_ms=0,
            title=title,
            source_name="youtube",
        ),
    )


def track_payload(title="Lagu", length_ms=200_000):
    return {
        "encoded": f"enc-{title}",
        "info": {
            "identifier": title,
            "isSeekable": True,
            "author": "Artis",
            "length": length_ms,
            "isStream": False,
            "position": 0,
            "title": title,
            "sourceName": "youtube",
            "uri": "https://example.invalid/watch",
            "artworkUrl": None,
            "isrc": None,
        },
        "pluginInfo": {},
        "userData": {},
    }


class FakeRest:
    """REST palsu: mencatat update_player & ngasih hasil search yang disiapkan."""

    def __init__(self, search_tracks=None):
        self.calls = []
        self.search_tracks = search_tracks or []

    async def update_player(self, session_id, guild_id, *, no_replace=False, data):
        self.calls.append({"session": session_id, "guild": guild_id,
                           "no_replace": no_replace, "data": data})
        return {}

    async def load_tracks(self, identifier):
        self.calls.append({"load_tracks": identifier})
        return types.SimpleNamespace(tracks=list(self.search_tracks))


class FakeNode:
    def __init__(self, search_tracks=None):
        self.name = "fake"
        self.session_id = "sess-1"
        self.rest = FakeRest(search_tracks)
        self.search_calls = []

    async def search(self, query, source="ytsearch"):
        self.search_calls.append((query, source))
        return list(self.rest.search_tracks)


class FakeBot:
    def __init__(self):
        self.dispatched = []

    def dispatch(self, event):
        self.dispatched.append(event)

    def subscribe(self, *a, **k):
        pass

    def get_me(self):
        return types.SimpleNamespace(id=999)


class FakeCluster:
    def __init__(self, node):
        self.bot = FakeBot()
        self._node = node

    def node_for_guild(self, guild_id):
        return self._node


def make_player(search_tracks=None):
    node = FakeNode(search_tracks)
    cluster = FakeCluster(node)
    manager = types.SimpleNamespace(cluster=cluster, _players={})
    player = Player(manager, 42)
    return player, node, cluster


class TestVersi(unittest.TestCase):
    def test_version_050_dan_header_ws_sinkron(self):
        self.assertEqual(hikari_player.__version__, "1.0.0")
        ws = WebSocketClient(
            host="127.0.0.1", port=2333, password="x", user_id=1,
            on_dispatch=lambda payload: asyncio.sleep(0),
        )
        self.assertEqual(ws._headers["Client-Name"], "hikari-player/1.0.0")

    def test_enums_all_lengkap(self):
        from hikari_player import enums

        self.assertIn("AutoPlayMode", enums.__all__)
        self.assertIn("TrackSource", enums.__all__)


class TestLyricsModel(unittest.TestCase):
    PAYLOAD = {
        "sourceName": "spotify",
        "provider": "MusixMatch",
        "text": None,
        "lines": [
            {"timestamp": 16770, "duration": None, "line": "Baris satu", "plugin": {}},
            {"timestamp": 214480, "duration": 3000, "line": "", "plugin": {}},
            {"timestamp": 220000, "duration": 2000, "line": "Baris dua", "plugin": {"x": 1}},
        ],
        "plugin": {"a": 1},
    }

    def test_from_payload_lengkap(self):
        lyrics = Lyrics.from_payload(self.PAYLOAD)
        self.assertIsNotNone(lyrics)
        self.assertEqual(lyrics.source_name, "spotify")
        self.assertEqual(lyrics.provider, "MusixMatch")
        self.assertEqual(len(lyrics.lines), 3)
        self.assertEqual(lyrics.lines[0].timestamp_ms, 16770)
        self.assertIsNone(lyrics.lines[0].duration_ms)
        self.assertEqual(lyrics.lines[2].text, "Baris dua")
        self.assertEqual(lyrics.plugin_info, {"a": 1})
        self.assertEqual(lyrics.plain_lines, ["Baris satu", "Baris dua"])

    def test_payload_kurang_field_dan_rusak(self):
        self.assertIsNone(Lyrics.from_payload(None))  # 204 = nggak ketemu
        self.assertIsNone(Lyrics.from_payload("rusak"))
        kosong = Lyrics.from_payload({})
        self.assertEqual(kosong.lines, [])
        self.assertEqual(kosong.plain_lines, [])
        aneh = Lyrics.from_payload({
            "lines": ["baris polos", {"line": 123, "timestamp": "bukan angka"}, None],
            "text": "satu\n\ndua",
            "plugin": "bukan dict",
        })
        self.assertEqual(aneh.lines[0].text, "baris polos")
        self.assertEqual(aneh.lines[1].text, "")
        self.assertEqual(aneh.lines[1].timestamp_ms, 0)
        self.assertEqual(aneh.plugin_info, {})
        self.assertEqual(aneh.plain_lines, ["baris polos"])

    def test_plain_lines_fallback_text_dan_line_at(self):
        lyrics = Lyrics.from_payload({"text": "satu\n\n dua \n", "lines": []})
        self.assertEqual(lyrics.plain_lines, ["satu", "dua"])
        synced = Lyrics.from_payload(self.PAYLOAD)
        self.assertIsNone(synced.line_at(1000))
        self.assertEqual(synced.line_at(20000).text, "Baris satu")
        self.assertEqual(synced.line_at(999999).text, "Baris dua")
        self.assertEqual(LyricsLine.from_payload({"line": "x"}).timestamp_ms, 0)


class TestSponsorBlockModel(unittest.TestCase):
    def test_segment_dan_chapter(self):
        seg = Segment.from_payload({"category": "sponsor", "start": 1000, "end": 4500})
        self.assertEqual((seg.category, seg.start_ms, seg.end_ms, seg.duration_ms),
                         ("sponsor", 1000, 4500, 3500))
        chap = Chapter.from_payload({"name": "Intro", "start": 0, "end": 30000, "duration": 30000})
        self.assertEqual((chap.name, chap.duration_ms), ("Intro", 30000))
        # duration nggak dikasih -> dihitung dari start/end
        chap2 = Chapter.from_payload({"name": "Isi", "start": 30000, "end": 90000})
        self.assertEqual(chap2.duration_ms, 60000)

    def test_payload_rusak_toleran(self):
        self.assertEqual(Segment.from_payload(None), Segment())
        self.assertEqual(Segment.list_from_payload("rusak"), [])
        self.assertEqual(len(Segment.list_from_payload([{"category": "intro"}, None])), 2)
        self.assertEqual(Chapter.list_from_payload(None), [])


class TestSearchModel(unittest.TestCase):
    def test_from_payload_lengkap_dan_item_rusak_dilewati(self):
        payload = {
            "tracks": [track_payload("A"), {"encoded": "rusak"}, "bukan dict"],
            # Bentuk asli LavaSearch: album = objek Playlist, metadata di pluginInfo
            "albums": [{
                "info": {"name": "Album X", "selectedTrack": -1},
                "pluginInfo": {"author": "Artis", "url": "https://x",
                               "artworkUrl": "https://img", "totalTracks": 12},
                "tracks": [track_payload("B")],
            }, "rusak"],
            "artists": [{"info": {"name": "Artis Y", "url": "https://y"}, "pluginInfo": {}}],
            "playlists": [{"info": {"name": "Playlist Z", "author": "Siapa",
                                     "totalTracks": "7"}, "pluginInfo": {}}],
            "texts": [{"text": "saran pencarian", "plugin": {"p": 2}}, "teks polos", 123],
        }
        result = SearchResult.from_payload(payload)
        self.assertEqual([t.info.title for t in result.tracks], ["A"])
        self.assertEqual(len(result.albums), 1)
        self.assertEqual(result.albums[0].name, "Album X")
        self.assertEqual(result.albums[0].total_tracks, 12)
        self.assertEqual(result.albums[0].author, "Artis")
        self.assertEqual(result.albums[0].selected_track, -1)
        self.assertEqual(result.albums[0].tracks[0].info.title, "B")
        self.assertEqual(result.artists[0].name, "Artis Y")
        self.assertEqual(result.playlists[0].total_tracks, 7)
        self.assertEqual([t.text for t in result.texts], ["saran pencarian", "teks polos"])
        self.assertEqual(result.texts[0].plugin_info, {"p": 2})  # field "plugin", bukan pluginInfo
        self.assertFalse(result.is_empty)
        self.assertIs(result.raw, payload)

    def test_payload_bukan_dict(self):
        result = SearchResult.from_payload(None)
        self.assertTrue(result.is_empty)
        self.assertEqual(result.tracks, [])


class TestQueueDuration(unittest.TestCase):
    def test_total_duration_abai_stream_dan_tak_diketahui(self):
        q = Queue()
        q.put(make_track("A", 60_000))
        q.put(make_track("Radio", 0, is_stream=True))
        q.put(make_track("B", 90_000))
        q.put(make_track("C", -1))
        self.assertEqual(q.total_duration_ms, 150_000)
        self.assertEqual(Queue().total_duration_ms, 0)


class TestPlayerHelpers(unittest.IsolatedAsyncioTestCase):
    async def test_play_start_end_payload(self):
        player, node, _ = make_player()
        await player.play(make_track("A"), start_position_ms=30_000, end_time_ms=60_000)
        data = node.rest.calls[-1]["data"]
        self.assertEqual(data["position"], 30_000)
        self.assertEqual(data["endTime"], 60_000)
        self.assertEqual(player.position_ms, 30_000)
        self.assertGreaterEqual(player.estimated_position_ms, 30_000)

    async def test_play_tanpa_batas_tidak_kirim_field(self):
        player, node, _ = make_player()
        await player.play(make_track("A"))
        data = node.rest.calls[-1]["data"]
        self.assertNotIn("position", data)
        # endTime null = reset batas akhir lagu sebelumnya (spek Lavalink v4)
        self.assertIn("endTime", data)
        self.assertIsNone(data["endTime"])

    async def test_play_validasi_batas_dan_queue_tidak_hilang(self):
        player, node, _ = make_player()
        player.add(make_track("Diantre"))
        for kwargs in ({"start_position_ms": -1}, {"end_time_ms": -5},
                       {"start_position_ms": 60_000, "end_time_ms": 60_000},
                       {"end_time_ms": 0}):
            with self.assertRaises(ValueError):
                await player.play(**kwargs)
        self.assertEqual(len(player.queue), 1)  # track nggak kemakan validasi gagal
        self.assertEqual(node.rest.calls, [])

    async def test_play_search_langsung_main_dan_antre(self):
        hasil = make_track("Hasil")
        player, node, _ = make_player(search_tracks=[hasil])
        track = await player.play_search("judul lagu", requester_id=777)
        self.assertIsNotNone(track)
        self.assertEqual(track.requester_id, 777)
        self.assertIs(player.current, track)
        self.assertEqual(node.search_calls, [("judul lagu", TrackSource.YOUTUBE)])

        # Lagi ada yang main -> masuk queue, bukan ganti lagu
        player2, node2, _ = make_player(search_tracks=[make_track("Baru")])
        player2.current = make_track("Sedang Main")
        track2 = await player2.play_search("lagu lain")
        self.assertEqual(player2.current.info.title, "Sedang Main")
        self.assertEqual([t.info.title for t in player2.queue], ["Baru"])
        self.assertIs(track2, player2.queue[0])

    async def test_play_search_url_dan_tidak_ketemu_dan_kosong(self):
        player, node, _ = make_player(search_tracks=[make_track("Dari URL")])
        track = await player.play_search("https://example.invalid/watch?v=1")
        self.assertEqual(track.info.title, "Dari URL")
        self.assertEqual(node.search_calls, [])  # URL nggak ditempeli prefix search
        self.assertIn({"load_tracks": "https://example.invalid/watch?v=1"}, node.rest.calls)

        kosong, _, _ = make_player(search_tracks=[])
        self.assertIsNone(await kosong.play_search("nggak ada"))
        with self.assertRaises(ValueError):
            await kosong.play_search("   ")

    async def test_estimated_position_pause_clamp_dan_seek(self):
        player, node, _ = make_player()
        player.current = make_track("A", 10_000)
        player._note_position(2_000)
        player._position_updated_at = time.monotonic() - 3.0  # pura-pura 3 detik berlalu
        self.assertTrue(4_900 <= player.estimated_position_ms <= 5_100)
        self.assertEqual(player.position_now_ms, player.estimated_position_ms)

        await player.pause()
        beku = player.estimated_position_ms
        player._position_updated_at = time.monotonic() - 5.0
        self.assertEqual(player.estimated_position_ms, beku)  # pause: nggak nambah

        await player.resume()
        player._position_updated_at = time.monotonic() - 60.0
        self.assertEqual(player.estimated_position_ms, 10_000)  # clamp durasi

        await player.seek(1_500)
        self.assertEqual(player.position_ms, 1_500)
        self.assertLess(player.estimated_position_ms, 2_000)
        await player.seek(-100)
        self.assertEqual(player.position_ms, 0)

    async def test_estimated_position_clamp_end_time_dan_tanpa_lagu(self):
        player, _, _ = make_player()
        self.assertEqual(player.estimated_position_ms, 0)
        await player.play(make_track("Preview", 200_000),
                          start_position_ms=30_000, end_time_ms=60_000)
        player._position_updated_at = time.monotonic() - 120.0
        self.assertEqual(player.estimated_position_ms, 60_000)

    async def test_queue_total_dan_remaining(self):
        player, _, _ = make_player()
        player.current = make_track("Main", 100_000)
        player._note_position(40_000)
        player.paused = True
        player.add(make_track("Berikut", 60_000))
        player.add(make_track("Radio", 0, is_stream=True))
        self.assertEqual(player.queue_total_duration_ms, 60_000)
        self.assertEqual(player.remaining_duration_ms, 120_000)


class TestRestTyped(unittest.IsolatedAsyncioTestCase):
    def make_rest(self, responses):
        rest = RESTClient(host="127.0.0.1", port=2333, password="x")
        calls = []

        async def fake_request(method, path, *, json=None, params=None):
            calls.append((method, path, json, params))
            return responses.pop(0) if responses else None

        rest._request = fake_request
        return rest, calls

    async def test_lyrics_typed_dan_subscribe_endpoint(self):
        payload = {"sourceName": "spotify", "provider": "MusixMatch", "text": None,
                   "lines": [{"timestamp": 0, "duration": None, "line": "Halo", "plugin": {}}],
                   "plugin": {}}
        rest, calls = self.make_rest([payload, None, None, None])
        lyrics = await rest.get_current_lyrics_typed("sess", 42)
        self.assertEqual(lyrics.lines[0].text, "Halo")
        self.assertEqual(calls[0][0:2], ("GET", "/sessions/sess/players/42/track/lyrics"))
        self.assertEqual(calls[0][3], {"skipTrackSource": "false"})

        # 204 (None) -> lirik nggak ketemu -> None, bukan crash
        self.assertIsNone(await rest.get_lyrics_for_track_typed("enc"))
        self.assertEqual(calls[1][0:2], ("GET", "/lyrics"))

        await rest.subscribe_lyrics("sess", 42, skip_track_source=True)
        self.assertEqual(calls[2][0:2], ("POST", "/sessions/sess/players/42/lyrics/subscribe"))
        self.assertEqual(calls[2][3], {"skipTrackSource": "true"})
        await rest.unsubscribe_lyrics("sess", 42)
        self.assertEqual(calls[3][0:2], ("DELETE", "/sessions/sess/players/42/lyrics/subscribe"))

    async def test_load_search_typed(self):
        rest, calls = self.make_rest([{"tracks": [track_payload("A")], "albums": []}])
        result = await rest.load_search_typed("query")
        self.assertEqual(result.tracks[0].info.title, "A")
        self.assertEqual(calls[0][0:2], ("GET", "/loadsearch"))
        self.assertEqual(calls[0][3]["types"], "track,album,artist,playlist,text")

    async def test_player_subscribe_lyrics_flag(self):
        player, node, _ = make_player()
        seen = []

        async def fake_subscribe(session_id, guild_id, *, skip_track_source=False):
            seen.append(("sub", session_id, guild_id, skip_track_source))

        async def fake_unsubscribe(session_id, guild_id):
            seen.append(("unsub", session_id, guild_id))

        node.rest.subscribe_lyrics = fake_subscribe
        node.rest.unsubscribe_lyrics = fake_unsubscribe
        await player.subscribe_lyrics(skip_track_source=True)
        self.assertTrue(player.lyrics_subscribed)
        await player.unsubscribe_lyrics()
        self.assertFalse(player.lyrics_subscribed)
        self.assertEqual(seen, [("sub", "sess-1", 42, True), ("unsub", "sess-1", 42)])


class TestDispatchPluginEvent(unittest.IsolatedAsyncioTestCase):
    def make_cluster(self):
        cluster = Cluster.__new__(Cluster)
        cluster.bot = FakeBot()
        cluster._guild_node_map = {}
        node = types.SimpleNamespace(name="fake")
        return cluster, node

    async def test_lyrics_events_typed_plus_extra(self):
        cluster, node = self.make_cluster()
        await cluster.dispatch_extra_event(node, 42, {
            "op": "event", "type": "LyricsLineEvent", "guildId": "42",
            "lineIndex": 3, "skipped": True,
            "line": {"timestamp": 1000, "duration": 2000, "line": "Halo", "plugin": {}},
        })
        typed, extra = cluster.bot.dispatched
        self.assertIsInstance(typed, PlayerLyricsLineEvent)
        self.assertEqual((typed.line_index, typed.line.text, typed.skipped), (3, "Halo", True))
        self.assertIsInstance(extra, ExtraEvent)  # backward-compat listener lama

        cluster.bot.dispatched.clear()
        await cluster.dispatch_extra_event(node, 42, {
            "op": "event", "type": "LyricsFoundEvent", "guildId": "42",
            "lyrics": {"sourceName": "spotify", "provider": "MusixMatch",
                       "text": None, "lines": [], "plugin": {}},
        })
        self.assertIsInstance(cluster.bot.dispatched[0], PlayerLyricsFoundEvent)
        self.assertEqual(cluster.bot.dispatched[0].lyrics.provider, "MusixMatch")

        cluster.bot.dispatched.clear()
        await cluster.dispatch_extra_event(node, 42, {
            "op": "event", "type": "LyricsNotFoundEvent", "guildId": "42",
        })
        self.assertIsInstance(cluster.bot.dispatched[0], PlayerLyricsNotFoundEvent)

    async def test_sponsorblock_events_typed(self):
        cluster, node = self.make_cluster()
        await cluster.dispatch_extra_event(node, 42, {
            "op": "event", "type": "SegmentSkipped", "guildId": "42",
            "segment": {"category": "sponsor", "start": 1000, "end": 5000},
        })
        typed = cluster.bot.dispatched[0]
        self.assertIsInstance(typed, PlayerSegmentSkippedEvent)
        self.assertEqual(typed.segment.category, "sponsor")
        self.assertEqual(typed.segment.duration_ms, 4000)

        cluster.bot.dispatched.clear()
        await cluster.dispatch_extra_event(node, 42, {
            "op": "event", "type": "ChapterStarted", "guildId": "42",
            "chapter": {"name": "Intro", "start": 0, "end": 30000, "duration": 30000},
        })
        self.assertIsInstance(cluster.bot.dispatched[0], PlayerChapterStartedEvent)
        self.assertEqual(cluster.bot.dispatched[0].chapter.name, "Intro")

    async def test_chapters_load_failed_typed(self):
        cluster, node = self.make_cluster()
        await cluster.dispatch_extra_event(node, 42, {
            "op": "event", "type": "ChaptersLoadFailed", "guildId": "42",
            "message": "gagal ambil chapter",
        })
        typed = cluster.bot.dispatched[0]
        self.assertIsInstance(typed, PlayerChaptersLoadFailedEvent)
        self.assertEqual(typed.message, "gagal ambil chapter")

    async def test_sponsorblock_varian_suffix_event_tetap_dikenali(self):
        # Nama resmi tanpa akhiran "Event"; varian ber-akhiran tetap diterima.
        cluster, node = self.make_cluster()
        await cluster.dispatch_extra_event(node, 42, {
            "op": "event", "type": "SegmentSkippedEvent", "guildId": "42",
            "segment": {"category": "intro", "start": 0, "end": 3000},
        })
        self.assertIsInstance(cluster.bot.dispatched[0], PlayerSegmentSkippedEvent)

    async def test_event_plugin_asing_cuma_extra_dan_payload_rusak_tetap_extra(self):
        cluster, node = self.make_cluster()
        await cluster.dispatch_extra_event(node, 42, {
            "op": "event", "type": "EventPluginLainEvent", "guildId": "42", "apa": "aja",
        })
        self.assertEqual(len(cluster.bot.dispatched), 1)
        self.assertIsInstance(cluster.bot.dispatched[0], ExtraEvent)

        cluster.bot.dispatched.clear()
        await cluster.dispatch_extra_event(node, 42, {
            "op": "event", "type": "LyricsLineEvent", "guildId": "42",
            "lineIndex": "rusak", "line": None,
        })
        # Payload rusak tetap menghasilkan event typed toleran + ExtraEvent, bukan crash
        self.assertIsInstance(cluster.bot.dispatched[0], PlayerLyricsLineEvent)
        self.assertEqual(cluster.bot.dispatched[0].line_index, 0)
        self.assertIsInstance(cluster.bot.dispatched[1], ExtraEvent)


if __name__ == "__main__":
    unittest.main(verbosity=2)
