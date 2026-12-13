# SPDX-License-Identifier: Apache-2.0
"""Hostschnittstelle: alles, was KAIZEN von seiner Umgebung braucht, an einer Stelle (Vertrag `kaizen.host/1`).

KAIZEN ist die Maschinensprache; Zeitquelle, Datensatzablage, Speicherort, Fehlercodes, Governance und weitere Dienste
gehören dem Wirt. Der Sprachkern (ISA, Container, VM, Prüfer, Zielübersetzer) braucht keinen Wirt. Die übrigen Teile
(Werkstatt, Programmierjob, Entwurf, Werkzeuge) fragen ausschließlich diese Schnittstelle:

* ohne Registrierung gilt `StandardHost` -- nur Standardbibliothek, Ablage unter `<root>/.kaizen/storage`, keine
  Governance, keine Dienste;
* ein Elternpaket kann einen Wirt anbieten: hat das Paket über KAIZEN eine Fabrik `kaizen_wirt`, registriert der
  Import des Pakets deren Wirt (`wirt_vom_elternpaket`) -- so bietet ein Wirtsprogramm, das KAIZEN als Unterpaket
  einbindet, seinen Wirt an, ohne dass KAIZEN etwas aus dem Wirtsprogramm importiert;
* ein anderer Wirt (fremder Agent, lokales Modell, Testrahmen) leitet von `StandardHost` ab und ruft `registrieren`.

Kein Modul des Pakets importiert etwas außerhalb von KAIZEN und der Standardbibliothek (Owner 23.11.2026 02:1x:
„kaizen autark“; Nachweis `tests/test_kaizen_autark.py` mit Sperre des Wirtsprogramms).
"""
from __future__ import annotations

import json
import os
import subprocess
import zlib
from datetime import datetime
from pathlib import Path
from typing import Any

VERTRAG = "kaizen.host/1"
#: Fassung der Datensatzablage: JSON, zlib, KIZ-Teil T -- dieselbe Form wie die Ablage des Wirtsprogramms
DATENSATZ_FASSUNG = 1
DATENSATZ_MAX = 256 * 1024 * 1024


class HostFehlt(RuntimeError):
    """Eine Funktion braucht einen Dienst, den der registrierte Wirt nicht anbietet."""


class StandardHost:
    """Wirt ohne Wirtsprogramm: nur Standardbibliothek. Ableiten und einzelne Methoden ersetzen ist der vorgesehene Weg."""

    kennung = "standard"

    # ------------------------------------------------------------------ Stand und Zeit
    def version(self) -> str:
        """Stand des Wirts, wie er in Belegen steht."""
        from . import __version__

        return f"kaizen-{__version__}"

    def jetzt(self) -> datetime:
        """Jetzt mit Zeitzone (Belege tragen den Versatz)."""
        return datetime.now().astimezone()

    # ------------------------------------------------------------------ Prozesse
    def prozess_zusatz(self) -> dict[str, int]:
        """Zusatzangaben für `subprocess`: unter Windows kein aufblitzendes Konsolenfenster."""
        flag = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        return {"creationflags": flag} if flag else {}

    # ------------------------------------------------------------------ Ablage
    def speicherwurzel(self, root: str | Path) -> Path:
        """Ordner für dauerhafte Datensätze unter `root`."""
        return Path(root) / ".kaizen" / "storage"

    def datensatz_vorhanden(self, pfad: str | Path) -> bool:
        return _kiz_pfad(pfad).is_file()

    def datensatz_lesen(self, pfad: str | Path) -> Any:
        from .container import PART_TEXT, unpack_container

        roh = _kiz_pfad(pfad).read_bytes()
        teil = unpack_container(roh, expect=PART_TEXT)
        if teil.version != DATENSATZ_FASSUNG:
            raise ValueError("Unbekannte JSON-KIZ-Fassung")
        entpacker = zlib.decompressobj()
        daten = entpacker.decompress(teil.payload, DATENSATZ_MAX + 1)
        if len(daten) > DATENSATZ_MAX or not entpacker.eof or entpacker.unused_data:
            raise ValueError("KIZ-Lesebudget oder vollständiger Nutzteil verletzt")
        return json.loads(daten.decode("utf-8-sig"))

    def datensatz_schreiben(self, pfad: str | Path, wert: Any) -> Path:
        from .container import PART_TEXT, pack_container

        ziel = _kiz_pfad(pfad)
        roh = json.dumps(wert, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf8") + b"\n"
        gepackt = pack_container(PART_TEXT, DATENSATZ_FASSUNG, zlib.compress(roh, 9))
        ziel.parent.mkdir(parents=True, exist_ok=True)
        zwischen = ziel.with_name(ziel.name + f".{os.getpid()}.tmp")
        try:
            zwischen.write_bytes(gepackt)
            os.replace(zwischen, ziel)
        finally:
            zwischen.unlink(missing_ok=True)
        if self.datensatz_lesen(ziel) != json.loads(roh):
            raise ValueError("Geschriebener Datensatz weicht ab")
        return ziel

    # ------------------------------------------------------------------ Messzeiten
    def messdekorator(self) -> Any | None:
        """Ein Dekorator `ablauf(stage, kind, **optionen)` des Wirts für Laufzeitmessungen, oder `None` (ohne Wirt: keine Messung)."""
        return None

    # ------------------------------------------------------------------ Fehlercodes
    def fehlercode(self, fehler: BaseException, phase: str, fehler_ordner: Path | None) -> dict[str, Any]:
        """Code, Bedeutung und Abhilfe zu einem Fehler. Ohne Wirt: die Fehlerart als Code, kein Fehlerprotokoll."""
        art = type(fehler).__name__
        return {"code": f"KAIZEN-{art}", "bedeutung": f"{art} in der Phase {phase}", "abhilfe": ""}

    # ------------------------------------------------------------------ Governance
    def owner_pruefen(self, root: str | Path, owner_token: str | None) -> str:
        """Owner-Token prüfen, SHA-256 des Tokens liefern; wirft ohne gültiges Token."""
        raise HostFehlt("Owner-Freigaben brauchen einen Wirt mit Governance (keiner registriert)")

    def faehigkeit_freigeben(self, root: str | Path, faehigkeit: str, beleg: str, owner_token: str | None) -> Any:
        """Fähigkeit im Ledger des Wirts als geprüft und freigegeben eintragen; liefert deren Stand."""
        raise HostFehlt("Fähigkeitsfreigaben brauchen einen Wirt mit Governance (keiner registriert)")

    # ------------------------------------------------------------------ weitere Dienste
    def dienst(self, name: str) -> Any | None:
        """Ein benannter Dienst des Wirts oder `None`. Namen: siehe `DIENSTE`."""
        return None


#: benannte Dienste, die ein Wirt anbieten kann (ohne Wirt fehlen sie und die Funktion sagt das)
DIENSTE = {
    "knoten_kiz": "KIZ-Programme und -Funktionen der Mesh-Knoten (Werkstatt-Befehl 'knoten')",
    "pruefbild": "Browser-Prüfbild für die Rundreise des Ziels seite_js",
    "code_aufgaben": "Kandidaten des Algorithmen-Pakets für die KAIZEN-Bibliothek",
    "quellpfade": "kanonische Quellpfade der Modulprojekte für die Bibliothek des Wirts",
}

_host: StandardHost | None = None
#: Standardwirt ohne Registrierung -- getrennt von `_host` gehalten (Kernfehler 13.11.2026, ZI-099 'Wirt: standard' im Kern):
#: früher legte `aktuell()` den Standardwirt in `_host` ab; wer vor dem Ende von `kaizen/__init__` fragte, sperrte
#: damit die Registrierung des angebotenen Wirts (`if _host._host is None`) für den ganzen Prozess.
_standard: StandardHost | None = None


def registrieren(host: StandardHost | None) -> StandardHost | None:
    """Wirt setzen (oder mit `None` auf den Standard zurück); liefert den vorherigen (None: keiner registriert)."""
    global _host
    vorher, _host = _host, host
    return vorher


def aktuell() -> StandardHost:
    """Der registrierte Wirt, sonst der Standardwirt (ohne ihn zu registrieren)."""
    global _standard
    if _host is not None:
        return _host
    if _standard is None:
        _standard = StandardHost()
    return _standard


def wirt_vom_elternpaket(paketname: str) -> StandardHost | None:
    """Den Wirt registrieren, den das Elternpaket von `paketname` anbietet (Fabrik `kaizen_wirt`), solange noch keiner gilt.

    Gelesen wird nur ein schon geladenes Elternpaket aus `sys.modules`; importiert wird nichts. Liefert den registrierten
    Wirt oder `None` (kein Elternpaket, keine Fabrik, schon ein Wirt registriert).
    """
    import sys

    eltern, _, _ = paketname.rpartition(".")
    fabrik = getattr(sys.modules.get(eltern), "kaizen_wirt", None) if eltern else None
    if not callable(fabrik) or _host is not None:
        return None
    wirt = fabrik()
    if not isinstance(wirt, StandardHost):
        raise TypeError(f"{eltern}.kaizen_wirt() liefert keinen StandardHost, sondern {type(wirt).__name__}")
    registrieren(wirt)
    return wirt


def _kiz_pfad(pfad: str | Path) -> Path:
    p = Path(pfad)
    if p.suffix.casefold() == ".json":
        return p.with_suffix(".kiz")
    if p.suffix.casefold() == ".kiz":
        return p
    raise ValueError("Datensatzablage braucht .json oder .kiz")


# ---------------------------------------------------------------------- kurze Wege für die Aufrufer im Paket
def version() -> str:
    return aktuell().version()


def jetzt() -> datetime:
    return aktuell().jetzt()


def prozess_zusatz() -> dict[str, int]:
    return dict(aktuell().prozess_zusatz())


def dienst(name: str) -> Any | None:
    if name not in DIENSTE:
        raise KeyError(f"unbekannter Hostdienst {name!r}")
    return aktuell().dienst(name)


def dienst_noetig(name: str) -> Any:
    gefunden = dienst(name)
    if gefunden is None:
        raise HostFehlt(f"Hostdienst {name!r} fehlt ({DIENSTE[name]}); Wirt: {aktuell().kennung}")
    return gefunden


class _Datensaetze:
    """Die Datensatzablage des Wirts in der Form `lesen`/`schreiben`/`vorhanden`."""

    @staticmethod
    def vorhanden(pfad: str | Path) -> bool:
        return aktuell().datensatz_vorhanden(pfad)

    @staticmethod
    def lesen(pfad: str | Path) -> Any:
        return aktuell().datensatz_lesen(pfad)

    @staticmethod
    def schreiben(pfad: str | Path, wert: Any) -> Path:
        return aktuell().datensatz_schreiben(pfad, wert)


datensaetze = _Datensaetze()

__all__ = ["DIENSTE", "HostFehlt", "StandardHost", "VERTRAG", "aktuell", "datensaetze", "dienst", "dienst_noetig", "jetzt",
           "prozess_zusatz", "registrieren", "version", "wirt_vom_elternpaket"]
