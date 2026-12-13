# SPDX-License-Identifier: Apache-2.0
"""Die Hostschnittstelle: ein Wirt stellt Zeit, Stand und Ablage; ohne Wirt gilt der Standard.

Aufruf: `python 03_eigener_wirt.py`. So bindet ein anderes System KAIZEN in seine eigene Umgebung ein -- jedes
Wirtsprogramm tut dasselbe mit seinem eigenen Wirt.
"""
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from kaizen import host


class MeinWirt(host.StandardHost):
    kennung = "beispielwirt"

    def version(self) -> str:
        return "beispielwirt-1"

    def jetzt(self) -> datetime:
        return datetime(2026, 1, 1, tzinfo=timezone.utc)

    def speicherwurzel(self, root):
        return Path(root) / "ablage"


assert host.aktuell().kennung == "standard"
vorher = host.registrieren(MeinWirt())
try:
    assert host.version() == "beispielwirt-1" and host.jetzt().year == 2026
    with tempfile.TemporaryDirectory() as ordner:
        ziel = host.aktuell().speicherwurzel(ordner) / "satz.kiz"
        host.datensaetze.schreiben(ziel, {"schema": "beispiel/1", "wert": [1, 2, 3]})   # JSON im KIZ-Textteil, zlib
        assert host.datensaetze.vorhanden(ziel) and host.datensaetze.lesen(ziel)["wert"] == [1, 2, 3]
        groesse = ziel.stat().st_size
    try:
        host.dienst_noetig("knoten_kiz")          # diesen Dienst bietet nur ein Wirt an, der Mesh-Knoten kennt
    except host.HostFehlt as fehlt:
        meldung = str(fehlt)
finally:
    host.registrieren(vorher)

print(f"Wirt {MeinWirt.kennung}: Datensatz als KIZ mit {groesse} Bytes geschrieben und gelesen")
print(f"Fehlender Dienst wird gemeldet: {meldung}")
