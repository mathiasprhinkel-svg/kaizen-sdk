# SPDX-License-Identifier: Apache-2.0
"""KAIZEN-eigener Bitstrom: Bits schreiben und lesen, höchstwertiges Bit zuerst.

Eigene Fassung für den Betrieb ohne ZENITH (Owner 12.11.2026: im SDK geht keine Datei fremder Herkunft mit). Im
ZENITH-Kern wählt `_basis.py` weiter die UDiSCo-Klassen; beide Fassungen liefern für jede Folge dieselben Bytes und
lesen jeden Strom gleich (`tests/test_kaizen_ki_vertrag.py`).

Schnittstelle, wie die ISA-Kodierer sie benutzen: `BitWriter.write(wert, breite)`, `write_bit`, `finish`, `bit_length`;
`BitReader(data, bit_length=None).read(breite)`, `read_bit`, `position`, `bit_length`.
"""
from __future__ import annotations


class FormatError(Exception):
    """Der Bitstrom endet vor dem verlangten Bit."""


class BitWriter:
    """Sammelt Bits in einer Ganzzahl; `finish` füllt das letzte Byte mit Nullbits auf."""

    def __init__(self) -> None:
        self._bits = 0
        self.bit_length = 0

    def write(self, value: int, width: int) -> None:
        if width < 0 or value < 0 or (width and value >> width):
            raise ValueError("invalid bit value/width")
        if width == 0:
            return
        self._bits = (self._bits << width) | value
        self.bit_length += width

    def write_bit(self, bit: int) -> None:
        self.write(1 if bit else 0, 1)

    def finish(self) -> bytes:
        luecke = -self.bit_length % 8
        return (self._bits << luecke).to_bytes((self.bit_length + luecke) // 8, "big")


class BitReader:
    """Liest Bits von vorn; ein Lesen über das Ende hinaus ist ein `FormatError`."""

    def __init__(self, data: bytes, bit_length: int | None = None) -> None:
        self.data = bytes(data)
        self.bit_length = len(self.data) * 8 if bit_length is None else bit_length
        if not 0 <= self.bit_length <= len(self.data) * 8:
            raise ValueError("invalid bit length")
        self._bits = int.from_bytes(self.data, "big")
        self._gesamt = len(self.data) * 8
        self.position = 0

    def read(self, width: int) -> int:
        if width < 0 or self.position + width > self.bit_length:
            raise FormatError("truncated bit stream")
        self.position += width
        return (self._bits >> (self._gesamt - self.position)) & ((1 << width) - 1)

    def read_bit(self) -> int:
        return self.read(1)


__all__ = ["BitReader", "BitWriter", "FormatError"]
