# SPDX-License-Identifier: Apache-2.0
"""C750 Teil 3: Bedarfserkennung für KIZ-Werkzeuge -- erkennen, wenn ein Werkzeug fehlt oder im Kontext helfen würde.

Owner 29.10.2026: erkennen, wenn ein Werkzeug fehlt oder eins im Kontext hilfreich sein könnte (sinngemäß). Keine Heuristik ohne Regel -- es gibt genau zwei, beide benannt und prüfbar:

**Regel FEHLT** (`fehlt_pruefen`): Ein Auftrag bringt einen Zweck und Testfälle mit. Besteht kein vorhandenes Werkzeug
(Kandidat oder eigen) alle Testfälle (`werkzeuge.suchen`), ist das ein Bedarf ``werkzeugbedarf.fehlt`` mit Zweck,
Testfällen und dem Vorschlag „bauen“. Besteht eines, gibt es keinen Vorschlag, sondern das Werkzeug (gezählt als
wiederverwendet).

**Regel HILFREICH** (`rechnung_melden`): Wer eine Rechnung selbst ausführt (etwa Agent73 im Auftrag), meldet ihre Art
-- einen Namen aus Kleinbuchstaben, Ziffern und ``_``; *gleiche Art heißt gleicher Name*, sonst nichts. Erreicht die Zahl
der Meldungen einer Art die Schwelle (`SCHWELLE_HILFREICH`, Vorgabe 3; einstellbar über die Einstellungsdatei des
Wirts (`EINSTELLUNGEN`) → ``kiz_werkzeuge.schwelle_hilfreich`` oder den Aufrufparameter) und trägt kein vorhandenes Werkzeug diese Art als Namen
oder Schlagwort, entsteht ``werkzeugbedarf.hilfreich`` mit Begründung und den Belegstellen der Meldungen.

Je Art bzw. Zweck steht höchstens ein offener Vorschlag. Ein Vorschlag wird „gebaut“, wenn danach ein Werkzeug den
Bedarf deckt (`gebaut_vermerken`, von `werkzeuge.bauen` aufgerufen). Gezählt wird getrennt: erkannt, gebaut,
wiederverwendet. Gebaut wird im Auftrag nach ADR-0859 als Kandidat; die Freigabe bleibt beim Owner (Token).

**Regel BEFEHLSSATZ** (`befehlssatz_melden`, C780): Ein Programmierjob braucht einen Befehl, den KAIZEN nicht hat, oder sein
Ziel kann einen benutzten Befehlssatz nicht darstellen (Owner 31.10.2026: „Kaizen Befehlssätze ggf für weitere häufige Ziele
erweitern aber spätestens bei bedarf durch anforderung des kontext oder gleichwertige alternative anbieten“). Gibt es eine
gleichwertige Alternative (anderes Ziel ohne Abweichung, Ersatzfolge), wird sie angeboten und gezählt, kein Vorschlag offen;
sonst entsteht ``werkzeugbedarf.befehlssatz`` mit Befehl, Ziel, Anlass und Belegstelle und dem Vorschlag „erweitern“. Eine
ISA-Erweiterung ist ein Kandidat: die Aufnahme in `isa_v6`/SPEC gibt nur der Owner frei, nie ein Automatismus. Gezählt wird
getrennt: erkannt, Alternative angeboten, erweitert (`befehlssatz_zaehler`).

Ablage: ``<storage>/kiz-werkzeuge/bedarf.kiz`` -- ein KIZ-Datensatz mit Vorschlägen, Meldungen je Art und Zählern
(C693). Der Kern ruft dabei nie ein Modell.
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import werkzeuge as W
from ._basis import schema_gleich

SCHEMA = "kaizen.kiz-werkzeugbedarf/1"
#: Einstellungsdatei des Wirts unter der Wurzel (Abschnitt `kiz_werkzeuge`); fehlt sie, gilt die Vorgabe
EINSTELLUNGEN = Path("config") / "kaizen.json"
DATEI = "bedarf.kiz"
#: Regel HILFREICH: so viele gleichartige Rechnungen, bis ein Werkzeug vorgeschlagen wird (einstellbar, mindestens 2)
SCHWELLE_HILFREICH = 3
SCHWELLE_MIN, SCHWELLE_MAX = 2, 1000
MAX_BELEGE_JE_ART = 50
MAX_VORSCHLAEGE = 500
EREIGNIS_FEHLT = "werkzeugbedarf.fehlt"
EREIGNIS_HILFREICH = "werkzeugbedarf.hilfreich"
EREIGNIS_BEFEHLSSATZ = "werkzeugbedarf.befehlssatz"
_ART = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_SPERRE = threading.Lock()

Ereignis = Callable[[str, dict[str, Any]], Any] | None


def _pfad(root: str | Path) -> Path:
    return W.ablage(root) / DATEI


def _laden(root: str | Path) -> dict[str, Any]:
    from .host import datensaetze as json_ablage

    pfad = _pfad(root)
    if json_ablage.vorhanden(pfad):
        satz = json_ablage.lesen(pfad)
        if isinstance(satz, dict) and schema_gleich(satz.get("schema"), SCHEMA):
            return satz
    return {"schema": SCHEMA, "vorschlaege": [], "meldungen": {},
            "zaehler": {"erkannt": 0, "gebaut": 0, "wiederverwendet": 0}}


def _speichern(root: str | Path, satz: dict[str, Any]) -> None:
    from .host import datensaetze as json_ablage

    pfad = _pfad(root)
    pfad.parent.mkdir(parents=True, exist_ok=True)
    satz["vorschlaege"] = satz["vorschlaege"][-MAX_VORSCHLAEGE:]
    json_ablage.schreiben(pfad, satz)


def _jetzt() -> str:
    from .host import jetzt as ortszeit

    return ortszeit().isoformat(timespec="seconds")


def schwelle(root: str | Path, gewuenscht: int | None = None) -> int:
    """Die Schwelle der Regel HILFREICH: Parameter vor `EINSTELLUNGEN` vor der Vorgabe; immer 2..1000."""
    wert: Any = gewuenscht
    if wert is None:
        try:
            konfig = json.loads((Path(root) / EINSTELLUNGEN).read_text(encoding="utf-8"))
            wert = ((konfig.get("kiz_werkzeuge") or {}).get("schwelle_hilfreich"))
        except (OSError, ValueError, AttributeError):
            wert = None
    if wert is None:
        return SCHWELLE_HILFREICH
    if isinstance(wert, bool) or not isinstance(wert, int) or not SCHWELLE_MIN <= wert <= SCHWELLE_MAX:
        raise W.WerkzeugFehler(f"Schwelle: ganze Zahl {SCHWELLE_MIN}..{SCHWELLE_MAX}")
    return wert


def _zweck_schluessel(zweck: str) -> str:
    return " ".join(sorted(W._woerter(zweck)))


def _offen(satz: dict[str, Any], *, regel: str, schluessel: str) -> dict[str, Any] | None:
    return next((v for v in satz["vorschlaege"] if v["regel"] == regel and v["schluessel"] == schluessel
                 and v["stand"] == "offen"), None)


def _vorschlag(satz: dict[str, Any], **felder: Any) -> dict[str, Any]:
    roh = json.dumps({k: felder[k] for k in ("regel", "schluessel")}, sort_keys=True) + _jetzt()
    v = {"id": hashlib.sha256(roh.encode()).hexdigest()[:16], "zeit": _jetzt(), "stand": "offen",
         "vorschlag": "bauen", **felder}
    satz["vorschlaege"].append(v)
    satz["zaehler"]["erkannt"] += 1
    return v


def _melden(ereignis: Ereignis, art: str, v: dict[str, Any]) -> None:
    if ereignis is not None:
        ereignis(art, {k: v.get(k) for k in ("id", "regel", "zweck", "art", "begruendung", "vorschlag", "zeit")})


# ------------------------------------------------------------------ Regel FEHLT
def fehlt_pruefen(root: str | Path, zweck: str, testfaelle: list[dict[str, Any]], *,
                  schlagworte: list[str] | None = None, ereignis: Ereignis = None) -> dict[str, Any]:
    """Regel FEHLT. Antwort ``{"werkzeug": …}``, wenn ein vorhandenes alle Testfälle besteht (wiederverwendet), sonst
    ``{"bedarf": <Vorschlag>}`` -- neu (Ereignis ``werkzeugbedarf.fehlt``) oder der schon offene zum selben Zweck."""
    zweck = str(zweck or "").strip()
    if not zweck or len(zweck) > W.MAX_ZWECK:
        raise W.WerkzeugFehler(f"Zweck nötig (höchstens {W.MAX_ZWECK} Zeichen)")
    if not isinstance(testfaelle, list) or not testfaelle:
        raise W.WerkzeugFehler("Regel FEHLT braucht Testfälle -- ohne sie lässt sich nicht prüfen, ob eines passt")
    treffer = [t for t in W.suchen(root, zweck, schlagworte=schlagworte, testfaelle=testfaelle)["treffer"]
               if t.get("besteht")]
    with _SPERRE:
        satz = _laden(root)
        if treffer:
            satz["zaehler"]["wiederverwendet"] += 1
            _speichern(root, satz)
            return {"werkzeug": treffer[0], "regel": "FEHLT", "ergebnis": "vorhanden"}
        schluessel = _zweck_schluessel(zweck)
        offen = _offen(satz, regel="FEHLT", schluessel=schluessel)
        if offen is not None:
            return {"bedarf": offen, "regel": "FEHLT", "ergebnis": "schon offen"}
        v = _vorschlag(satz, regel="FEHLT", schluessel=schluessel, zweck=zweck,
                       schlagworte=[str(s)[:40] for s in (schlagworte or [])][:20], testfaelle=testfaelle[:W.MAX_TESTFAELLE],
                       begruendung="kein vorhandenes Werkzeug besteht die Testfälle des Auftrags")
        _speichern(root, satz)
    _melden(ereignis, EREIGNIS_FEHLT, v)
    return {"bedarf": v, "regel": "FEHLT", "ergebnis": "neu"}


# ------------------------------------------------------------------ Regel HILFREICH
def _werkzeug_fuer_art(root: str | Path, art: str) -> dict[str, Any] | None:
    for satz in W._alle(W.ablage(root)):
        if satz.get("name") == art or art in [str(s).lower() for s in satz.get("schlagworte") or []]:
            return satz
    return None


def rechnung_melden(root: str | Path, art: str, *, beleg: str = "", zweck: str = "", schwelle_wunsch: int | None = None,
                    ereignis: Ereignis = None) -> dict[str, Any]:
    """Regel HILFREICH: eine selbst ausgeführte Rechnung der Art `art` melden (mit Belegstelle, z. B. Auftrag/Datei).
    Antwort ``{"meldungen": n, "schwelle": s, "bedarf": <Vorschlag oder None>, "werkzeug": <Name oder None>}``."""
    art = str(art or "").strip()
    if not _ART.match(art):
        raise W.WerkzeugFehler("Art: Kleinbuchstabe, dann Kleinbuchstaben, Ziffern, _ (höchstens 64)")
    s = schwelle(root, schwelle_wunsch)
    vorhanden = _werkzeug_fuer_art(root, art)
    with _SPERRE:
        satz = _laden(root)
        belege = satz["meldungen"].setdefault(art, [])
        belege.append({"zeit": _jetzt(), "beleg": str(beleg)[:200], "zweck": str(zweck)[:W.MAX_ZWECK]})
        del belege[:-MAX_BELEGE_JE_ART]
        aus: dict[str, Any] = {"art": art, "meldungen": len(belege), "schwelle": s, "bedarf": None,
                               "werkzeug": vorhanden["name"] if vorhanden else None}
        neu = None
        if vorhanden is None and len(belege) >= s and _offen(satz, regel="HILFREICH", schluessel=art) is None:
            neu = _vorschlag(satz, regel="HILFREICH", schluessel=art, art=art,
                             zweck=next((b["zweck"] for b in reversed(belege) if b["zweck"]), art),
                             begruendung=f"{len(belege)} gleichartige Rechnungen der Art {art} (Schwelle {s}), "
                                         "kein Werkzeug trägt diese Art",
                             belegstellen=[{"zeit": b["zeit"], "beleg": b["beleg"]} for b in belege])
        aus["bedarf"] = neu or _offen(satz, regel="HILFREICH", schluessel=art)
        _speichern(root, satz)
    if neu is not None:
        _melden(ereignis, EREIGNIS_HILFREICH, neu)
    return aus


# ------------------------------------------------------------------ Regel BEFEHLSSATZ (C780)
def _befehlssatz_zaehler(satz: dict[str, Any]) -> dict[str, int]:
    return satz.setdefault("befehlssatz", {"erkannt": 0, "alternative_angeboten": 0, "erweitert": 0})


def befehlssatz_melden(root: str | Path, ziel: str, befehle: list[str], *, anlass: str, beleg: str = "",
                       alternative: dict[str, Any] | None = None, ereignis: Ereignis = None) -> dict[str, Any]:
    """Regel BEFEHLSSATZ: `befehle` (Befehle oder Befehlssatz-Gruppen) sind für `ziel` nicht darstellbar bzw. KAIZEN hat sie nicht.
    Mit `alternative` (gleichwertiges Ziel, Ersatzfolge mit Rundreise) wird nur gezählt; ohne sie entsteht der Vorschlag
    „erweitern“ (neu mit Ereignis ``werkzeugbedarf.befehlssatz`` oder der schon offene). Antwort
    ``{"ergebnis": "alternative"|"neu"|"schon offen", "bedarf": <Vorschlag oder None>, "alternative": …}``."""
    ziel = str(ziel or "").strip()
    namen = sorted({str(b).strip().upper() for b in befehle if str(b).strip()})
    if not ziel or not namen:
        raise W.WerkzeugFehler("Regel BEFEHLSSATZ braucht ein Ziel und mindestens einen Befehl")
    schluessel = f"{ziel}:{' '.join(namen)}"
    with _SPERRE:
        satz = _laden(root)
        zaehl = _befehlssatz_zaehler(satz)
        zaehl["erkannt"] += 1
        if alternative is not None:
            zaehl["alternative_angeboten"] += 1
            _speichern(root, satz)
            return {"ergebnis": "alternative", "regel": "BEFEHLSSATZ", "bedarf": None, "alternative": alternative}
        offen = _offen(satz, regel="BEFEHLSSATZ", schluessel=schluessel)
        if offen is not None:
            # dieselbe Anforderung noch einmal: kein zweiter Vorschlag, aber eine weitere Belegstelle -- aus ihrer Zahl folgt
            # die Rangfolge der fehlenden Befehlssätze und Ziele
            zaehl["erkannt"] -= 1
            offen["belegstellen"] = [*offen.get("belegstellen", []), {"zeit": _jetzt(), "beleg": str(beleg)[:200]}][-MAX_BELEGE_JE_ART:]
            _speichern(root, satz)
            return {"ergebnis": "schon offen", "regel": "BEFEHLSSATZ", "bedarf": offen, "alternative": None}
        v = _vorschlag(satz, regel="BEFEHLSSATZ", schluessel=schluessel, ziel=ziel, befehle=namen,
                       zweck=f"Befehlssatz für {ziel}: {', '.join(namen)}", vorschlag="erweitern",
                       begruendung=str(anlass)[:300], belegstellen=[{"zeit": _jetzt(), "beleg": str(beleg)[:200]}],
                       hinweis="Kandidat: Aufnahme in isa_v6/SPEC nur mit Owner-Freigabe")
        _speichern(root, satz)
    _melden(ereignis, EREIGNIS_BEFEHLSSATZ, v)
    return {"ergebnis": "neu", "regel": "BEFEHLSSATZ", "bedarf": v, "alternative": None}


def erweitert_vermerken(root: str | Path, vorschlag_id: str) -> bool:
    """Nur nach Owner-Freigabe und tatsächlicher Aufnahme in den Befehlssatz: den Vorschlag auf „erweitert“ setzen und zählen."""
    with _SPERRE:
        satz = _laden(root)
        v = next((x for x in satz["vorschlaege"] if x["id"] == vorschlag_id and x["regel"] == "BEFEHLSSATZ"
                  and x["stand"] == "offen"), None)
        if v is None:
            return False
        v.update(stand="erweitert", erweitert={"zeit": _jetzt()})
        _befehlssatz_zaehler(satz)["erweitert"] += 1
        _speichern(root, satz)
    return True


def befehlssatz_zaehler(root: str | Path) -> dict[str, int]:
    """Getrennt gezählt: erkannt, Alternative angeboten, erweitert (Regel BEFEHLSSATZ)."""
    return dict(_befehlssatz_zaehler(_laden(root)))


# ------------------------------------------------------------------ gebaut, Liste, Zähler
def gebaut_vermerken(root: str | Path, gebaut: dict[str, Any]) -> list[str]:
    """Nach `werkzeuge.bauen` (neu, ok): offene Vorschläge, die das neue Werkzeug deckt, werden „gebaut“ -- FEHLT, wenn es
    die Testfälle des Vorschlags besteht; HILFREICH, wenn es die Art als Namen oder Schlagwort trägt."""
    if not gebaut.get("ok") or not gebaut.get("neu"):
        return []
    satz_wz = W.finden(root, gebaut["sha256"])
    erledigt: list[str] = []
    with _SPERRE:
        satz = _laden(root)
        for v in satz["vorschlaege"]:
            if v["stand"] != "offen":
                continue
            if v["regel"] == "HILFREICH":
                passt = satz_wz["name"] == v["art"] or v["art"] in [str(s).lower() for s in satz_wz.get("schlagworte") or []]
            else:
                treffer = W.suchen(root, v["zweck"], schlagworte=v.get("schlagworte"), testfaelle=v["testfaelle"])
                passt = any(t.get("besteht") and t["sha256"] == gebaut["sha256"] for t in treffer["treffer"])
            if passt:
                v.update(stand="gebaut", gebaut={"sha256": gebaut["sha256"], "name": satz_wz["name"], "zeit": _jetzt()})
                satz["zaehler"]["gebaut"] += 1
                erledigt.append(v["id"])
        if erledigt:
            _speichern(root, satz)
    return erledigt


def liste(root: str | Path, *, nur_offen: bool = True) -> list[dict[str, Any]]:
    """Vorschläge, jüngste zuerst (für Studio-Zählzeile, KAIZEN-Webinterface und Agent73)."""
    vs = _laden(root)["vorschlaege"]
    return [dict(v) for v in reversed(vs) if not nur_offen or v["stand"] == "offen"]


def zaehler(root: str | Path) -> dict[str, int]:
    """Getrennt gezählt: erkannt (Vorschläge), gebaut (durch ein neues Werkzeug gedeckt), wiederverwendet (FEHLT fand ein
    vorhandenes Werkzeug)."""
    return dict(_laden(root)["zaehler"])


__all__ = ["EREIGNIS_BEFEHLSSATZ", "EREIGNIS_FEHLT", "EREIGNIS_HILFREICH", "SCHEMA", "SCHWELLE_HILFREICH", "befehlssatz_melden",
           "befehlssatz_zaehler", "erweitert_vermerken", "fehlt_pruefen", "gebaut_vermerken", "liste", "rechnung_melden",
           "schwelle", "zaehler"]
