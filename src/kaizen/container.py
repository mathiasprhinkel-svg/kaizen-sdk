# SPDX-License-Identifier: Apache-2.0
"""KAIZEN-Container: die Endung `.kiz` und was darin steht.

Ein Programm **ist** sein Bitcode: `.kiz` trägt einen ISA-Teil (Bitcode) --
KAIZEN ist eine Sprache
für Maschinen, und ein Umweg über Text widersprach dem.

Die **Teil-Kennung im Kopf bleibt**, obwohl es derzeit nur eine gibt.
Sie kostet ein Byte und erlaubt spätere Teile, ohne das Format erneut
zu brechen -- und ein Container, der einen unbekannten Teil ankuendigt,
wird abgewiesen statt fehlgedeutet.

Aufbau::

    Byte 0   Magic 0x4B ('K')
    Byte 1   Teil-Kennung: 0x49 ('I') = ISA
    Byte 2   Version des Teils
    Byte 3-6 CRC32 des Nutzteils, big-endian
    ab 7     Nutzteil: Bitstrom

**Die Prüfsumme gehört zum Format, nicht zur Anwendung.** Ein
Bitcode-Container ist das, was zwei Maschinen austauschen; ohne Prüfsumme
fällt ein gekipptes Bit erst als falsches Rechenergebnis auf, und dann
sieht es aus wie ein Programmfehler. `unpack_container()` prüft sie
immer, ohne Abschaltmöglichkeit -- eine Option dafür wäre eine
Einladung, sie im Zweifel zu benutzen.

**Alte Container bleiben lesbar.** Bis 0.5.281 war Byte 1 die
ISA-Version (5) und es gab keine Prüfsumme. Der Leser erkennt das an
Byte 1 < 0x40: ISA-Versionen sind klein, Teil-Kennungen sind
ASCII-Großbuchstaben. Damit kollidieren die beiden Formen erst ab
ISA-Version 68, und bis dahin ist jeder Altbestand laengst umgeschrieben.
"""
from __future__ import annotations
from ._basis import ablauf as _ablauf

import zlib
from typing import Any, NamedTuple

from .isa import KaizenDecodeError

MAGIC = 0x4B

# Die Teilkennung 0x44 ist nicht belegt. Ein Container trägt nur
# noch den ISA-Teil; die Teil-Kennung bleibt im Kopf, damit spätere
# Teile möglich sind, ohne das Format erneut zu brechen.
PART_ISA = 0x49
#: ADR-0471 (Owner 2026-09-27: 'signal und infromation kiz oder uds7 codiert'): der Datensatz des ZENITH-Wasserzeichens
#: -- kein Programm, deshalb ein eigener Teil; Programmleser verlangen PART_ISA und weisen ihn ab.
PART_WZ = 0x57
#: Owner 2026-09-27 ('kein json, schnelles uds7 oder kiz'): ein Textdokument (UTF-8, zlib-gepackt) -- etwa die
#: Befehlsreferenzen, die das Studio in der HILFE zeigt. Kein Programm; Programmleser weisen ihn ab.
PART_TEXT = 0x54
PART_NAMES = {PART_ISA: "isa", PART_WZ: "wasserzeichen", PART_TEXT: "text"}

HEADER_BYTES = 7
SUFFIX = ".kiz"

#: Ab diesem Wert ist Byte 1 eine Teil-Kennung und keine ISA-Version mehr
#: (siehe Modul-Docstring).
_PART_MARKER_FLOOR = 0x40


#: Owner 2026-09-27 (Auftrag 9): 'ggf für kiz format klartextheader mit Titel, geplante Zielplattform und
#: Beschreibung in klartext und der rest reine kiz bitcode des programms' -- 'der klartext header kann auch am ende
#: stehen'. Am Ende steht er, weil der Kopf (Magic, Teil, Version, CRC) davon unberuehrt bleiben soll:
#:
#:     Kopf (7) | Bitstrom | Klartext (UTF-8, beginnt mit '#KIZ-KLARTEXT') | Länge (4) | CRC32 Klartext (4) | 'KIZTXT1'
#:
#: Die Prüfsumme im Kopf deckt weiter nur den Bitstrom; der Klartext hat seine eigene. Ohne Klartext sind die Bytes
#: dieselben wie vorher -- alte Container bleiben lesbar, neue ohne Klartext sind bitgleich zu alten.
KLARTEXT_MARKE = b"KIZTXT1"
KLARTEXT_KOPF = "#KIZ-KLARTEXT"
KLARTEXT_FUSS = 4 + 4 + len(KLARTEXT_MARKE)
KLARTEXT_MAX = 4096


class Container(NamedTuple):
    """Ein gelesener `.kiz`-Container."""

    part: int           #: bisher nur PART_ISA
    version: int        #: Formatfassung bzw. ISA-Version
    payload: bytes      #: Nutzteil, Prüfsumme bereits verifiziert
    legacy: bool        #: aus einem Container ohne Prüfsumme gelesen
    klartext: dict[str, str] | None = None  #: Titel, Zielplattform, Beschreibung -- falls angehängt (Auftrag 9)

    @property
    def part_name(self) -> str:
        return PART_NAMES.get(self.part, f"0x{self.part:02X}")

    @property
    def is_isa(self) -> bool:
        return self.part == PART_ISA

    def text(self) -> str:
        """Der Textinhalt eines Textteils."""
        if not self.is_dsl:
            raise KaizenDecodeError(f"container holds the {self.part_name} part, not text")
        return self.payload.decode("utf-8")


def _teile() -> str:
    return ", ".join(f"{name.upper()} 0x{teil:02X}" for teil, name in sorted(PART_NAMES.items()))


def checksum(payload: bytes) -> int:
    """CRC32 des Nutzteils. Bewusst CRC32 und kein SHA: die Prüfsumme
    soll **Übertragungsfehler** finden, nicht Faelschungen abwehren --
    Echtheit ist eine Frage von Signaturen und gehört nicht hierher."""
    return zlib.crc32(payload) & 0xFFFFFFFF


def klartext_bytes(felder: dict[str, str]) -> bytes:
    """Der Klartext-Anhang: eine Zeile je Feld ('Titel: ...'), UTF-8, mit Länge, eigener Prüfsumme und Marke."""
    zeilen = [KLARTEXT_KOPF]
    for schluessel, wert in felder.items():
        schluessel = " ".join(str(schluessel).split())
        if not schluessel or ":" in schluessel:
            raise ValueError(f"Klartext-Feld {schluessel!r}: nicht leer und ohne Doppelpunkt")
        zeilen.append(f"{schluessel}: {' '.join(str(wert).split())}")
    text = ("\n".join(zeilen) + "\n").encode("utf-8")
    if len(text) > KLARTEXT_MAX:
        raise ValueError(f"Klartext zu lang ({len(text)} Bytes, höchstens {KLARTEXT_MAX})")
    return text + len(text).to_bytes(4, "big") + checksum(text).to_bytes(4, "big") + KLARTEXT_MARKE


def _klartext_abtrennen(rest: bytes) -> tuple[bytes, dict[str, str] | None]:
    """(Bitstrom, Klartext) -- ohne Anhang der unveränderte Rest und None."""
    if len(rest) < KLARTEXT_FUSS or not rest.endswith(KLARTEXT_MARKE):
        return rest, None
    laenge = int.from_bytes(rest[-KLARTEXT_FUSS:-KLARTEXT_FUSS + 4], "big")
    crc = int.from_bytes(rest[-KLARTEXT_FUSS + 4:-len(KLARTEXT_MARKE)], "big")
    if laenge > len(rest) - KLARTEXT_FUSS or laenge > KLARTEXT_MAX:
        return rest, None
    text = rest[-KLARTEXT_FUSS - laenge:-KLARTEXT_FUSS]
    if not text.startswith(KLARTEXT_KOPF.encode("ascii") + b"\n"):
        return rest, None             # kein Anhang -- ein Bitstrom, der zufällig mit der Marke endet
    if checksum(text) != crc:
        raise KaizenDecodeError("KAIZEN container: Klartext-Anhang beschädigt (Prüfsumme)")
    felder: dict[str, str] = {}
    for zeile in text.decode("utf-8").splitlines()[1:]:
        schluessel, _, wert = zeile.partition(": ")
        if schluessel:
            felder[schluessel] = wert
    return rest[:-KLARTEXT_FUSS - laenge], felder


@_ablauf('kiz.container.encode','codec',direction='encode',eingang=lambda *a,**k:a[2] if len(a)>2 else k.get('payload'))
def pack_container(part: int, version: int, payload: bytes, *, klartext: dict[str, str] | None = None) -> bytes:
    """Kopf + Prüfsumme + Nutzteil, auf Wunsch mit Klartext-Anhang am Ende (Titel, Zielplattform, Beschreibung)."""
    if part not in PART_NAMES:
        raise ValueError(f"unknown KAIZEN part marker 0x{part:02X}; expected one of {_teile()}")
    if not 0 <= version <= 0xFF:
        raise ValueError(f"version {version} does not fit in one byte")
    crc = checksum(payload)
    return bytes((MAGIC, part, version)) + crc.to_bytes(4, "big") + payload + (
        klartext_bytes(klartext) if klartext else b"")


@_ablauf('kiz.container.decode','codec',direction='decode',eingang=lambda *a,**k:a[0] if a else k.get('data'),ausgang=lambda r:r.payload)
def unpack_container(data: bytes, *, expect: int | None = None) -> Container:
    """Container lesen und die Prüfsumme **immer** verifizieren.

    `expect` verlangt einen bestimmten Teil; passt er nicht, ist das ein
    Fehler mit klarer Meldung statt einer stillen Fehlinterpretation --
    einen fremden Teil als Bitstrom zu dekodieren ergäbe sonst wirre
    Instruktionen statt einer Diagnose.
    """
    if len(data) < 3 or data[0] != MAGIC:
        raise KaizenDecodeError("not a KAIZEN container (bad magic)")
    marker = data[1]

    if marker < _PART_MARKER_FLOOR:
        # Altbestand: Byte 1 war die ISA-Version, keine Prüfsumme.
        container = Container(part=PART_ISA, version=marker, payload=data[2:], legacy=True)
    else:
        if marker not in PART_NAMES:
            raise KaizenDecodeError(f"unknown KAIZEN part marker 0x{marker:02X} (expected one of {_teile()})")
        if len(data) < HEADER_BYTES:
            raise KaizenDecodeError("truncated KAIZEN container (header incomplete)")
        stored = int.from_bytes(data[3:7], "big")
        payload, klartext = _klartext_abtrennen(data[HEADER_BYTES:])
        actual = checksum(payload)
        if stored != actual:
            raise KaizenDecodeError(
                f"KAIZEN container checksum mismatch: header says {stored:08X}, "
                f"payload is {actual:08X} -- the file is damaged, not the program")
        container = Container(part=marker, version=data[2], payload=payload, legacy=False, klartext=klartext)

    if expect is not None and container.part != expect:
        want = PART_NAMES.get(expect, f"0x{expect:02X}")
        raise KaizenDecodeError(f"expected the {want} part, got the {container.part_name} part")
    return container


def container_info(data: bytes) -> dict[str, Any]:
    """Was in einem `.kiz` steckt, ohne es auszuführen."""
    c = unpack_container(data)
    info: dict[str, Any] = {
        "part": c.part_name,
        "version": c.version,
        "container_bytes": len(data),
        "payload_bytes": len(c.payload),
        "checksum": None if c.legacy else f"{checksum(c.payload):08X}",
        "legacy_container": c.legacy,
        "klartext": c.klartext,        # Auftrag 9: Titel, Zielplattform, Beschreibung -- None ohne Anhang
    }
    # Die Zahl der Instruktionen beschreibt einen ISA-Teil. Ein kaputter Inhalt darf die
    # Auskunft nicht mitreissen -- wer `container_info` ruft, will ja
    # gerade wissen, was in einer Datei steckt, der er noch nicht traut.
    from .isa_v5 import decode_program_v5

    try:
        info["instructions"] = len(decode_program_v5(c.payload)) if c.part == PART_ISA else None
    except Exception:  # noqa: BLE001
        info["instructions"] = None
    return info


def looks_like_container(data: bytes) -> bool:
    """Erkennt einen `.kiz`-Container am Kopf -- ohne ihn zu lesen.

    Gebraucht dort, wo eine Datei auch etwas anderes sein kann: eine
    Textdatei, die zufällig mit 'K' beginnt, darf nicht als
    Container missverstanden werden, deshalb wird Byte 1 mitgeprüft.
    """
    if len(data) < 3 or data[0] != MAGIC:
        return False
    return data[1] in PART_NAMES or data[1] < _PART_MARKER_FLOOR


__all__ = ["Container", "HEADER_BYTES", "KLARTEXT_MARKE", "MAGIC", "PART_ISA", "PART_NAMES", "PART_TEXT", "PART_WZ",
           "SUFFIX", "checksum", "container_info", "klartext_bytes", "looks_like_container",
           "pack_container", "unpack_container"]
