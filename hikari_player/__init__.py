"""hikari-player — Lavalink v4 client library buat Hikari, dengan dukungan cluster."""

from hikari_player._version import __version__

from hikari_player.cluster import Cluster
from hikari_player.node import Node
from hikari_player.player import Player, PlayerManager
from hikari_player.queue import Queue, QueueEmpty
from hikari_player.rest import RESTClient
from hikari_player.track import Album, Artist, LoadResult, PlaylistInfo, Track, TrackInfo
from hikari_player.lyrics import Lyrics, LyricsLine
from hikari_player.sponsorblock import Chapter, Segment
from hikari_player.search import SearchAlbum, SearchArtist, SearchPlaylist, SearchResult, SearchText
from hikari_player.enums import AutoPlayMode, EventType, LoadType, LoopMode, NodeState, Severity, TrackSource
from hikari_player.hikari_events import (
    ExtraEvent,
    NodeDisconnectedEvent,
    NodeReadyEvent,
    PlayerEmptyEvent,
    PlayerInactiveEvent,
    PlayerQueueEndEvent,
    PlayerTrackEndEvent,
    PlayerTrackExceptionEvent,
    PlayerTrackStartEvent,
    PlayerTrackStuckEvent,
    PlayerVoiceClosedEvent,
    StatsUpdateEvent,
    PlayerLyricsFoundEvent,
    PlayerLyricsNotFoundEvent,
    PlayerLyricsLineEvent,
    PlayerSegmentsLoadedEvent,
    PlayerSegmentSkippedEvent,
    PlayerChaptersLoadedEvent,
    PlayerChapterStartedEvent,
    PlayerChaptersLoadFailedEvent,
)
from hikari_player.events import (
    PlayerUpdateEvent,
    TrackEndEvent,
    TrackExceptionEvent,
    TrackStartEvent,
    TrackStuckEvent,
    WebSocketClosedEvent,
)
from hikari_player.exceptions import (
    HikariPlayerError,
    NoAvailableNodeError,
    NodeConnectionError,
    PlayerNotFoundError,
    RESTError,
    TrackLoadError,
)
from hikari_player.filters import (
    ChannelMix,
    Distortion,
    EQBand,
    Equalizer,
    Filters,
    Karaoke,
    LowPass,
    Rotation,
    Timescale,
    Tremolo,
    Vibrato,
)


__all__ = (
    "__version__",
    # Core
    "Cluster",
    "Node",
    "Player",
    "PlayerManager",
    "RESTClient",
    # Track models
    "Track",
    "TrackInfo",
    "PlaylistInfo",
    "LoadResult",
    "Artist",
    "Album",
    # Queue
    "Queue",
    "QueueEmpty",
    # Lirik typed (plugin LavaLyrics)
    "Lyrics",
    "LyricsLine",
    # SponsorBlock typed
    "Segment",
    "Chapter",
    # Search typed (plugin LavaSearch)
    "SearchResult",
    "SearchAlbum",
    "SearchArtist",
    "SearchPlaylist",
    "SearchText",
    # Hikari-native events
    "PlayerTrackStartEvent",
    "PlayerTrackEndEvent",
    "PlayerTrackExceptionEvent",
    "PlayerTrackStuckEvent",
    "PlayerEmptyEvent",
    "PlayerQueueEndEvent",
    "NodeReadyEvent",
    "NodeDisconnectedEvent",
    "StatsUpdateEvent",
    "ExtraEvent",
    "PlayerInactiveEvent",
    "PlayerVoiceClosedEvent",
    "PlayerLyricsFoundEvent",
    "PlayerLyricsNotFoundEvent",
    "PlayerLyricsLineEvent",
    "PlayerSegmentsLoadedEvent",
    "PlayerSegmentSkippedEvent",
    "PlayerChaptersLoadedEvent",
    "PlayerChapterStartedEvent",
    "PlayerChaptersLoadFailedEvent",
    # Enums
    "AutoPlayMode",
    "LoadType",
    "LoopMode",
    "NodeState",
    "EventType",
    "Severity",
    "TrackSource",
    # Events
    "TrackStartEvent",
    "TrackEndEvent",
    "TrackExceptionEvent",
    "TrackStuckEvent",
    "WebSocketClosedEvent",
    "PlayerUpdateEvent",
    # Exceptions
    "HikariPlayerError",
    "NodeConnectionError",
    "NoAvailableNodeError",
    "RESTError",
    "TrackLoadError",
    "PlayerNotFoundError",
    # Filters
    "Filters",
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
)
