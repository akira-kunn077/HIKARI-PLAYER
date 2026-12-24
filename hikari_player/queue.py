"""
Queue — antrian track yang bisa diindeks, di-filter, di-swap, dan di-copy.
Pengganti ``collections.deque[Track]`` di Player dengan API wavelink-compatible.
"""

from __future__ import annotations

import collections
import random
import typing as t

if t.TYPE_CHECKING:
    from hikari_player.track import Track

__all__ = ("Queue", "QueueEmpty")


class QueueEmpty(Exception):
    """Dilempar saat mencoba ``get()`` dari queue yang kosong."""


class Queue:
    """
    Antrian track dengan API lengkap — mendukung indeks, filter predicate,
    swap posisi, copy, dan semua operasi yang ada di wavelink ``Queue``.

    Kompatibel mundur dengan ``collections.deque``: mendukung ``append``,
    ``appendleft``, ``popleft``, sehingga kode lama yang pakai deque
    langsung bisa pakai Queue tanpa ubahan.
    """

    __slots__ = ("_items",)

    def __init__(self) -> None:
        self._items: collections.deque[Track] = collections.deque()

    # ------------------------------------------------------------------ #
    # Tambah
    # ------------------------------------------------------------------ #

    def put(self, track: Track) -> None:
        """Tambah track ke akhir queue."""
        self._items.append(track)

    def put_first(self, track: Track) -> None:
        """Sisipkan track ke depan queue (akan diputar berikutnya)."""
        self._items.appendleft(track)

    def put_at(self, index: int, track: Track) -> None:
        """
        Sisipkan track di posisi ``index`` (0-based).
        Index di luar range di-clamp ke 0 / akhir.
        """
        lst = list(self._items)
        index = max(0, min(index, len(lst)))
        lst.insert(index, track)
        self._items = collections.deque(lst)

    # ------------------------------------------------------------------ #
    # Ambil / hapus
    # ------------------------------------------------------------------ #

    def get(self) -> Track:
        """Ambil dan hapus track dari depan queue. Raise ``QueueEmpty`` kalau kosong."""
        if not self._items:
            raise QueueEmpty("Queue kosong")
        return self._items.popleft()

    def peek(self) -> Track | None:
        """Lihat track pertama tanpa menghapusnya. Return None kalau kosong."""
        return self._items[0] if self._items else None

    def remove(self, index: int) -> Track:
        """
        Hapus dan return track di posisi ``index`` (0-based).
        Raise ``IndexError`` kalau index di luar range.
        """
        lst = list(self._items)
        if index < 0 or index >= len(lst):
            raise IndexError(f"Index {index} di luar range queue (panjang: {len(lst)})")
        track = lst.pop(index)
        self._items = collections.deque(lst)
        return track

    def remove_if(self, predicate: t.Callable[[Track], bool]) -> int:
        """
        Hapus semua track yang lolos ``predicate``.
        Return jumlah track yang dihapus.

        Contoh::

            player.queue.remove_if(lambda t: t.requester_id == user_id)
        """
        before = len(self._items)
        self._items = collections.deque(tr for tr in self._items if not predicate(tr))
        return before - len(self._items)

    # ------------------------------------------------------------------ #
    # Susun ulang
    # ------------------------------------------------------------------ #

    def swap(self, a: int, b: int) -> None:
        """
        Tukar posisi track ``a`` dan ``b`` di queue (0-based).
        Raise ``IndexError`` kalau salah satu index di luar range.
        """
        lst = list(self._items)
        if not (0 <= a < len(lst)) or not (0 <= b < len(lst)):
            raise IndexError(f"Index {a!r} atau {b!r} di luar range queue")
        lst[a], lst[b] = lst[b], lst[a]
        self._items = collections.deque(lst)

    def move(self, from_index: int, to_index: int) -> None:
        """
        Pindahkan track dari posisi ``from_index`` ke ``to_index`` (0-based).
        """
        lst = list(self._items)
        if not (0 <= from_index < len(lst)) or not (0 <= to_index < len(lst)):
            raise IndexError("Index di luar range queue")
        track = lst.pop(from_index)
        lst.insert(to_index, track)
        self._items = collections.deque(lst)

    def shuffle(self) -> None:
        """Acak urutan queue secara in-place."""
        lst = list(self._items)
        random.shuffle(lst)
        self._items = collections.deque(lst)

    # ------------------------------------------------------------------ #
    # Cari / filter
    # ------------------------------------------------------------------ #

    def filter(self, predicate: t.Callable[[Track], bool]) -> list[Track]:
        """
        Kembalikan semua track yang lolos ``predicate`` (queue tidak berubah).

        Contoh::

            yoasobi_tracks = player.queue.filter(lambda t: t.info.author == "Yoasobi")
        """
        return [tr for tr in self._items if predicate(tr)]

    def find(self, predicate: t.Callable[[Track], bool]) -> Track | None:
        """
        Cari track pertama yang lolos ``predicate``.
        Return ``None`` kalau tidak ada yang cocok.
        """
        return next((tr for tr in self._items if predicate(tr)), None)

    # ------------------------------------------------------------------ #
    # Utilitas
    # ------------------------------------------------------------------ #

    def copy(self) -> Queue:
        """Return salinan dangkal queue ini."""
        new_q: Queue = Queue()
        new_q._items = collections.deque(self._items)
        return new_q

    def clear(self) -> None:
        """Kosongkan queue."""
        self._items.clear()

    def _reset(self, items: t.Iterable[Track]) -> None:
        """Ganti isi queue sekaligus (internal use)."""
        self._items = collections.deque(items)

    @property
    def is_empty(self) -> bool:
        """``True`` kalau queue tidak punya track."""
        return not self._items

    @property
    def count(self) -> int:
        """Jumlah track di queue (alias untuk ``len(queue)``)."""
        return len(self._items)

    @property
    def total_duration_ms(self) -> int:
        """
        Total durasi semua track di queue dalam milidetik.

        Track stream (radio/live, ``is_stream``) dan track yang durasinya
        nggak diketahui (``length_ms`` <= 0) diabaikan — durasi mereka
        memang nggak bisa dijumlahkan secara masuk akal.
        """
        total = 0
        for track in self._items:
            info = track.info
            if info.is_stream or info.length_ms <= 0:
                continue
            total += info.length_ms
        return total

    # ------------------------------------------------------------------ #
    # Backward-compat deque aliases
    # ------------------------------------------------------------------ #

    def append(self, track: Track) -> None:
        """Alias ``put()`` — backward compat dengan deque."""
        self._items.append(track)

    def appendleft(self, track: Track) -> None:
        """Alias ``put_first()`` — backward compat dengan deque."""
        self._items.appendleft(track)

    def popleft(self) -> Track:
        """Alias ``get()`` — backward compat dengan deque."""
        if not self._items:
            raise QueueEmpty("Queue kosong")
        return self._items.popleft()

    # ------------------------------------------------------------------ #
    # Python protocols
    # ------------------------------------------------------------------ #

    def __len__(self) -> int:
        return len(self._items)

    def __bool__(self) -> bool:
        return bool(self._items)

    def __iter__(self) -> t.Iterator[Track]:
        return iter(self._items)

    def __getitem__(self, index: int) -> Track:
        return list(self._items)[index]

    def __contains__(self, item: object) -> bool:
        return item in self._items

    def __repr__(self) -> str:
        return f"Queue({len(self._items)} tracks)"
