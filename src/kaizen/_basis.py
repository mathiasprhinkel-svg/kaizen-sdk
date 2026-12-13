# SPDX-License-Identifier: Apache-2.0
"""Grundbausteine des Sprachkerns: Bit-I/O, Formatfehler, Messzeiten.

Seit 23.11.2026 immer die KAIZEN-eigene Fassung `_bitstrom.py` (Owner 23.11.2026 02:1x: „kaizen autark“; vorher wählte
diese Datei im Kern die UDiSCo-Klassen). Beide Fassungen schreiben für jede Folge dieselben Bytes und lesen jeden Strom
gleich (`tests/test_kaizen_ki_vertrag.py`). `FormatError` fängt KAIZEN nur intern und meldet ihn als `KaizenDecodeError`.

Die Messung von Laufzeiten ist eine Hostfunktion: `ablauf` fragt beim Aufruf den registrierten Wirt nach seinem
Messdekorator (`host.StandardHost.messdekorator`; ein Wirt kann seine eigene Messung liefern). Ohne Wirt
läuft die Funktion unverändert.
"""
from __future__ import annotations

from functools import wraps

from ._bitstrom import BitReader, BitWriter, FormatError

#: Herkunft der Bitklassen; seit 23.11.2026 immer die eigene Fassung (`_bitstrom.py`)
QUELLE = "eigen"


def schema_gleich(wert: object, schema: str) -> bool:
    """Gleicher Datenvertrag beim Lesen eines gespeicherten Datensatzes: Name und Fassung hinter dem Namensraum (dem Teil
    vor dem ersten Punkt) stimmen überein. So liest jede Ausgabe des Pakets die Datensätze, die eine Ausgabe mit anderem
    Namensraum geschrieben hat (eigenständiges Paket und Wirtsprogramm); geschrieben wird immer `schema`."""
    if not isinstance(wert, str) or "." not in wert:
        return False
    return wert == schema or wert.partition(".")[2] == schema.partition(".")[2]


def ablauf(stage, kind="compute", **optionen):
    """Laufzeitmessung über den Wirt: beim Aufruf entscheidet der registrierte Wirt, ob und wie gemessen wird."""
    def dekorieren(funktion):
        gemessen_je_dekorator: dict = {}

        @wraps(funktion)
        def aufruf(*args, **kwargs):
            from .host import aktuell

            dekorator = aktuell().messdekorator()
            if dekorator is None:
                return funktion(*args, **kwargs)
            gemessen = gemessen_je_dekorator.get(dekorator)
            if gemessen is None:
                gemessen = gemessen_je_dekorator[dekorator] = dekorator(stage, kind, **optionen)(funktion)
            return gemessen(*args, **kwargs)
        return aufruf
    return dekorieren


__all__ = ["BitReader", "BitWriter", "FormatError", "QUELLE", "ablauf"]
