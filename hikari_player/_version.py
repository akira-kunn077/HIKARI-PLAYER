"""Sumber tunggal nomor versi library.

Dipisah ke modul sendiri supaya modul lain (mis. ``ws.py`` buat header
``Client-Name``) bisa membaca versi tanpa circular import ke ``__init__``.
"""

__version__ = "1.0.0"

__all__ = ("__version__",)
