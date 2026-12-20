# SPDX-License-Identifier: Apache-2.0
"""Dateizugang der Fähigkeit `datei` des Katalogs `kaizen.fremd/1` (Kennungen 16 bis 18): die Grenze an einer Stelle.

Die Regeln hier sind der Maßstab; C und JavaScript bauen sie Zeile für Zeile nach, das Python-Ziel bettet diesen
Quelltext wörtlich ein (`als_python_quelltext`, wie die normative Semantik aus `semantik.py`).

Grenze
------
* Geschlossen als Vorgabe: Der Wirt setzt eine **Dateiwurzel**. Ohne sie (oder mit einer leeren) liefert jeder Aufruf -1.
* Ein Programm sieht nur reguläre Dateien unterhalb der Wurzel. Kein Netz, kein Löschen, kein Auflisten, keine
  Ausführung, keine neuen Ordner.
* Pfad: 1 bis 255 Bytes, Segmente aus ``A-Z a-z 0-9 . _ -`` getrennt durch ``/``. Kein leeres Segment, kein Segment,
  das mit einem Punkt endet (also auch nicht ``.`` und ``..``), kein führendes ``/``, kein ``\\``, kein ``:``.
  Kein Segment, dessen Teil vor dem ersten Punkt ein Windows-Gerätename ist (``CON``, ``PRN``, ``AUX``, ``NUL``,
  ``COM1`` bis ``COM9``, ``LPT1`` bis ``LPT9``; Groß- und Kleinschreibung egal) -- auf jeder Plattform, damit ein
  Programm überall dieselbe Antwort bekommt.
* Jede Verknüpfung (Symlink, Junction, anderer Analysepunkt) an der Wurzel oder auf dem Weg darunter wird abgelehnt.
* Höchstens ``DATEI_MAX`` Bytes je Datei und je Aufruf.
* Fehler sind der Rückgabewert -1. Nur eine Speicheradresse außerhalb des Speichers und eine negative Länge sind ein
  Laufzeitfehler, wie bei ``LOADB``/``STOREB``.

Reihenfolge eines Aufrufs (`datei_aufruf`, in jedem Ziel gleich): negative Pfadlänge -> Laufzeitfehler; Pfad länger
als 255 -> -1, ohne den Speicher zu lesen; sonst Pfad aus dem Speicher lesen; dann den Puffer prüfen bzw. die Daten
lesen (Speicherfehler -> Laufzeitfehler); erst danach die Datei.

Die Prüfung und der Zugriff sind zwei Schritte. Wer während eines Aufrufs unter der Wurzel Verknüpfungen anlegen kann,
kann die Prüfung überholen; die Wurzel gehört deshalb dem Wirt und nicht einem Dritten.
"""
from __future__ import annotations

import os

DATEI_MAX = 64 * 1024 * 1024
DATEI_PFAD_MAX = 255
DATEI_ZEICHEN = frozenset(b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789._-")
DATEI_GERAETE = frozenset(["CON", "PRN", "AUX", "NUL"] + ["COM%d" % i for i in range(1, 10)] + ["LPT%d" % i for i in range(1, 10)])
#: die drei Aufrufe: Name im Katalog -> (Kennung, Argumente)
DATEI_AUFRUFE = {"datei.groesse": (16, 2), "datei.lesen": (17, 4), "datei.schreiben": (18, 4)}


def datei_pfad_teile(roh):
    """Die Segmente eines erlaubten Pfads oder None."""
    roh = bytes(roh)
    if not 1 <= len(roh) <= DATEI_PFAD_MAX:
        return None
    teile = roh.split(b"/")
    for teil in teile:
        if not teil or teil.endswith(b".") or any(z not in DATEI_ZEICHEN for z in teil):
            return None
        if teil.split(b".", 1)[0].upper().decode("ascii") in DATEI_GERAETE:
            return None
    return [teil.decode("ascii") for teil in teile]


def datei_verknuepft(pfad):
    """True, wenn `pfad` selbst eine Verknüpfung ist (Symlink; unter Windows jeder Analysepunkt, also auch Junctions)."""
    try:
        st = os.lstat(pfad)
    except OSError:
        return False
    if (st.st_mode & 0o170000) == 0o120000:
        return True
    return bool(getattr(st, "st_file_attributes", 0) & 0x400)


def datei_aufloesen(wurzel, roh):
    """Der Zielpfad unter der Wurzel oder None (keine Wurzel, Pfadregel verletzt, Verknüpfung auf dem Weg)."""
    if wurzel is None or os.fspath(wurzel) == "":
        return None
    teile = datei_pfad_teile(roh)
    if teile is None:
        return None
    w = os.path.abspath(os.fspath(wurzel))
    if not os.path.isdir(w) or datei_verknuepft(w):
        return None
    pfad = w
    for teil in teile:
        pfad = os.path.join(pfad, teil)
        if datei_verknuepft(pfad):
            return None
    echt_w = os.path.normcase(os.path.realpath(w)).rstrip("\\/")
    echt_p = os.path.normcase(os.path.realpath(pfad))
    if not (echt_p.startswith(echt_w + os.sep) and len(echt_p) > len(echt_w) + 1):
        return None
    return pfad


def datei_groesse(wurzel, roh):
    """Größe einer regulären Datei in Bytes oder -1."""
    pfad = datei_aufloesen(wurzel, roh)
    if pfad is None or not os.path.isfile(pfad):
        return -1
    try:
        n = os.path.getsize(pfad)
    except OSError:
        return -1
    return n if n <= DATEI_MAX else -1


def datei_lesen(wurzel, roh, hoechstens):
    """Bis zu `hoechstens` Bytes vom Anfang; None bei Fehler (auch bei `hoechstens` < 0)."""
    if hoechstens < 0 or datei_groesse(wurzel, roh) < 0:
        return None
    try:
        with open(datei_aufloesen(wurzel, roh), "rb") as f:
            return f.read(hoechstens)
    except (OSError, TypeError):
        return None


def datei_schreiben(wurzel, roh, daten):
    """0 bei Erfolg, sonst -1. Ersetzt atomar über eine Zwischendatei im selben Ordner; legt keine Ordner an."""
    pfad = datei_aufloesen(wurzel, roh)
    if pfad is None or len(daten) > DATEI_MAX or not os.path.isdir(os.path.dirname(pfad)):
        return -1
    if os.path.lexists(pfad) and not os.path.isfile(pfad):
        return -1
    zwischen = pfad + "." + str(os.getpid()) + ".kztmp"
    angelegt = False
    try:
        with open(zwischen, "xb") as f:
            angelegt = True
            f.write(daten)
        os.replace(zwischen, pfad)
        angelegt = False
        return 0
    except OSError:
        return -1
    finally:
        if angelegt:
            try:
                os.remove(zwischen)
            except OSError:
                pass


def datei_aufruf(name, argumente, wurzel, bytes_lesen, bytes_schreiben, adresse_pruefen, fehler):
    """Ein Aufruf der Fähigkeit `datei` mit dem Speicher der Maschine.

    `bytes_lesen(adresse, anzahl)` liefert Bytes aus dem Speicher, `bytes_schreiben(adresse, daten)` legt sie ab,
    `adresse_pruefen(adresse)` und `fehler(text)` brechen mit dem Laufzeitfehler der Maschine ab.
    """
    pfad_adresse, pfad_laenge = argumente[0], argumente[1]
    if pfad_laenge < 0:
        fehler("negative length")
    pfad = bytes_lesen(pfad_adresse, pfad_laenge) if pfad_laenge <= DATEI_PFAD_MAX else None
    if name == "datei.groesse":
        return -1 if pfad is None else datei_groesse(wurzel, pfad)
    puffer, anzahl = argumente[2], argumente[3]
    if name == "datei.lesen":
        if anzahl > 0:
            adresse_pruefen(puffer)
            adresse_pruefen(puffer + anzahl - 1)
        daten = None if pfad is None else datei_lesen(wurzel, pfad, anzahl)
        if daten is None:
            return -1
        bytes_schreiben(puffer, daten)
        return len(daten)
    if name != "datei.schreiben":
        fehler("unknown file call " + str(name))
    if anzahl < 0:
        fehler("negative length")
    if anzahl > DATEI_MAX:
        return -1
    daten = bytes_lesen(puffer, anzahl)
    return -1 if pfad is None else datei_schreiben(wurzel, pfad, daten)


_EINGEBETTET = (datei_pfad_teile, datei_verknuepft, datei_aufloesen, datei_groesse, datei_lesen, datei_schreiben,
                datei_aufruf)


def als_python_quelltext(einrueckung: str = "    ") -> str:
    """Die Regeln dieser Datei als Python-Quelltext zum Einbetten in ein erzeugtes Programm (eine Quelle, kein Abbild)."""
    import inspect

    zeilen = ["import os",
              f"DATEI_MAX = {DATEI_MAX}",
              f"DATEI_PFAD_MAX = {DATEI_PFAD_MAX}",
              f"DATEI_ZEICHEN = frozenset({bytes(sorted(DATEI_ZEICHEN))!r})",
              f"DATEI_GERAETE = frozenset({sorted(DATEI_GERAETE)!r})"]
    for funktion in _EINGEBETTET:
        zeilen.extend(inspect.getsource(funktion).rstrip().splitlines())
    return "\n".join(einrueckung + zeile if zeile else zeile for zeile in zeilen)


__all__ = ["DATEI_AUFRUFE", "DATEI_GERAETE", "DATEI_MAX", "DATEI_PFAD_MAX", "DATEI_ZEICHEN", "als_python_quelltext",
           "datei_aufloesen", "datei_aufruf", "datei_groesse", "datei_lesen", "datei_pfad_teile", "datei_schreiben",
           "datei_verknuepft"]
