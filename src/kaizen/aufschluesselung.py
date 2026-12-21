# SPDX-License-Identifier: Apache-2.0
"""Ein KAIZEN-Programm aufgeschlüsselt: Klartext-Tabelle und KIZ-Binär, wie es in der Datei steht.

Owner 2026-09-27: in der KIZ-Werkstatt eine eigene Box für die Klartext-Programmausgabe und eine kleine für das
KIZ-Binär so, wie es in der Datei steht und wie das System direkt damit arbeitet; den Klartext übersichtlich tabellarisch
in Spalten (sinngemäß).

Der ISA-v5-Bitstrom (`isa_v5.encode_program_v5`): 16 Bit Befehlszahl, dann je Befehl der präfixfreie Opcode
(3, 5 oder 7 Bit) und seine Operanden mit fester Breite. Im `.kiz` steht davor der 7-Byte-Kopf (Magic, Teil,
Version, CRC32). Daraus ergibt sich für jeden Befehl, ab welchem Bit und in welchem Byte der Datei er steht.
"""
from __future__ import annotations

from typing import Any

from .bitcode import pack_bitcode
from .container import HEADER_BYTES
from .codec_v6 import validate_program_v6
from .isa_v6 import all_instructions, operand_fields

BREITE = {0: "Bit", 1: "Byte", 2: "Wort", 3: "Doppelwort"}

#: je Befehl ein Satz: was er tut ("oben" = oberster Wert des Stapels)
BEDEUTUNG: dict[str, str] = {
    "ADD": "addiert die beiden obersten Werte", "PUSHI": "legt die Zahl {0} auf den Stapel",
    "LOAD": "lädt Speicherzelle {0} auf den Stapel", "STORE": "speichert den obersten Wert in Zelle {0}",
    "SUB": "zieht den oberen vom unteren Wert ab", "JZ": "springt zu Befehl {0}, wenn oben 0 steht (nimmt ihn weg)",
    "JMP": "springt zu Befehl {0}", "CALL": "ruft das Unterprogramm bei Befehl {0} auf",
    "RET": "kehrt aus dem Unterprogramm zurück", "EQ": "1, wenn die beiden obersten gleich sind, sonst 0",
    "LT": "1, wenn der untere kleiner ist als der obere", "DUP": "verdoppelt den obersten Wert",
    "POP": "verwirft den obersten Wert", "SWAP": "vertauscht die beiden obersten Werte",
    "OVER": "kopiert den zweiten Wert nach oben", "ROT": "dreht die drei obersten: a b c -> b c a",
    "MUL": "multipliziert die beiden obersten Werte", "DIV": "teilt ganzzahlig (Rundung zur Null)",
    "MOD": "Rest der ganzzahligen Division", "NEG": "wechselt das Vorzeichen",
    "AND": "bitweises UND", "OR": "bitweises ODER", "XOR": "bitweises exklusives ODER",
    "NOT": "bitweises Komplement", "SHL": "schiebt nach links", "SHR": "schiebt arithmetisch nach rechts",
    "NE": "1, wenn ungleich, sonst 0", "LE": "1, wenn kleiner oder gleich", "GT": "1, wenn größer",
    "GE": "1, wenn größer oder gleich", "JNZ": "springt zu Befehl {0}, wenn oben nicht 0 steht (nimmt ihn weg)",
    "LOADI": "lädt die Zelle, deren Adresse oben liegt", "STOREI": "speichert in die Zelle, deren Adresse oben liegt",
    "NOP": "tut nichts", "OUT": "gibt den obersten Wert aus", "IN": "legt den nächsten Eingabewert auf den Stapel",
    "HALT": "hält an", "RALLOC": "belegt Register {0} mit Breite {1}", "RFREE": "gibt Register {0} frei",
    "RLOAD": "lädt Register {0} ({1}) auf den Stapel", "RSTORE": "speichert den obersten Wert in Register {0} ({1})",
}


def _bedeutung(name: str, operanden: tuple[int, ...]) -> str:
    werte = [str(v) for v in operanden]
    if name in ("RALLOC", "RLOAD", "RSTORE") and len(operanden) == 2:
        werte[1] = BREITE.get(operanden[1], str(operanden[1]))
    from .bitcode import _EXPLAIN

    return BEDEUTUNG[name].format(*werte) if name in BEDEUTUNG else _EXPLAIN.get(name, "")


def aufschluesseln(programm: list[str]) -> dict[str, Any]:
    """Klartext-Tabelle (eine Zeile je Befehl) und die Bytes der `.kiz`-Datei mit ihren Abschnitten."""
    befehle = validate_program_v6(programm)
    codes = all_instructions()
    kiz = pack_bitcode(programm)
    zeilen, bit = [], 16
    for nr, (name, operanden) in enumerate(befehle):
        felder = [format(v, f"0{w}b") for v, w in zip(operanden, operand_fields(name))]
        bits = len(codes[name]) + sum(len(f) for f in felder)
        zeilen.append({"nr": nr, "befehl": name, "operanden": list(operanden), "bedeutung": _bedeutung(name, operanden),
                       "opcode_bits": codes[name], "operand_bits": felder, "bits": bits, "bit_ab": bit,
                       "byte_in_datei": HEADER_BYTES + bit // 8})
        bit += bits
    nutz_bytes = (bit + 7) // 8
    abschnitte = [{"name": "Magic 'K'", "von": 0, "bis": 0}, {"name": "Teil ISA", "von": 1, "bis": 1},
                  {"name": "Version", "von": 2, "bis": 2}, {"name": "CRC32", "von": 3, "bis": 6},
                  {"name": "Befehlszahl", "von": 7, "bis": 8},
                  {"name": "Befehle", "von": 9, "bis": HEADER_BYTES + nutz_bytes - 1}]
    return {"schema": "kaizen.aufschluesselung/1", "befehle": len(zeilen), "zeilen": zeilen,
            "bits": bit, "padding_bits": nutz_bytes * 8 - bit, "kiz_bytes": len(kiz), "kiz_hex": kiz.hex(),
            "abschnitte": abschnitte}


__all__ = ["BEDEUTUNG", "aufschluesseln"]
