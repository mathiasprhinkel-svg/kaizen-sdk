# SPDX-License-Identifier: Apache-2.0
"""C750: Werkzeuge als KIZ „on the fly“ -- bauen, prüfen, ausführen, wiederfinden, freigeben.

Owner 28.10.2026: der Agent muss für einen Auftrag fehlende Werkzeuge „on the fly“ in KIZ entwickeln können (sinngemäß). Entwurf und Entscheidungen 29.10.2026.

Ablauf: Agent 73 bemerkt im Auftrag ein fehlendes Werkzeug, schreibt zuerst Testfälle aus den Auftragsdaten, sucht ein
vorhandenes Werkzeug (`suchen`), sonst schreibt sein Modell die KAIZEN-Instruktionen und reicht sie mit den Testfällen
an `bauen`. Der Kern ruft dabei nie ein Modell; er prüft nur:

1. `pack_bitcode` (Syntax, Sprungziele, mindestens ein HALT),
2. `verify_bitcode` mit Z3 (Stapeltiefe, Erreichbarkeit, Division durch null),
3. jeden Testfall in der KAIZEN-VM -- ohne Datei- und Netzzugriff, mit Schritt-, Speicher-, Ein-/Ausgabe- und Wandzeit-
   grenze, in einem eigenen Prozess (die Python-VM ist in einem Faden nicht abbrechbar),
4. Determinismus: jeder Testfall zweimal, dieselbe Ausgabe,
5. mindestens ein Testfall mit Erwartung (sonst prüft nichts).

Besteht alles, liegt das Werkzeug als **Kandidat** inhaltsadressiert (SHA-256 des Bitcodes) unter
`<storage>/kiz-werkzeuge/kandidaten/<sha256>.kiz` -- ein KIZ-Datensatz mit Programm, Testfällen und Herkunft. Agent 73
darf Kandidaten im laufenden Auftrag ohne Rückfrage nutzen; ihre Ergebnisse tragen sichtbar die Kennzeichnung
„ungeprüftes Eigenwerkzeug“. Die Stufe **eigen** (Werkzeugregister `kiz.<name>`, Fähigkeit im Ledger) setzt nur der Owner
mit seinem Token (`freigeben`) -- kein Selbstfreigeben (AGENTS: Promotion bleibt Owner-only).

Vor jedem Lauf werden SHA-256 und Verifier erneut geprüft (wie `mesh.kiz_auftrag.ausfuehren`). Grenzen sind benannte
Konstanten und nur nach unten einstellbar.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from ._basis import schema_gleich

SCHEMA = "kaizen.kiz-werkzeug/1"
ORDNER = "kiz-werkzeuge"
KANDIDATEN = "kandidaten"
EIGEN = "eigen"
STAND_KANDIDAT = "kandidat"
STAND_EIGEN = "eigen"
#: sichtbare Kennzeichnung jedes Ergebnisses eines noch nicht freigegebenen Werkzeugs (Entscheidung 29.10.)
KENNZEICHEN_KANDIDAT = "ungeprüftes Eigenwerkzeug"

# --- Grenzen (Entwurf C750, angenommen 29.10.; nur nach unten einstellbar)
MAX_SCHRITTE_STANDARD = 1_000_000          # werkstatt.MAX_SCHRITTE
MAX_SCHRITTE = 2_000_000                   # mesh.kiz_auftrag.MAX_SCHRITTE
MAX_SPEICHERZELLEN = 65_536                # interpreter_v5.DEFAULT_MEMORY_CELLS
MAX_AUFRUFTIEFE = 4_096                    # interpreter_v5.DEFAULT_MAX_CALL_DEPTH
MAX_EINGABE = 262_144                      # Werte je Lauf
MAX_AUSGABE = 10_000                       # Werte je Lauf, darüber gekappt und gemeldet (wie kiz_auftrag)
WANDZEIT_S = 30.0                          # je Lauf im eigenen Prozess, danach beendet
Z3_FRIST_S = 10.0                          # für die Prüfung mit Z3
MAX_BITCODE = 64 * 1024
MAX_TESTFAELLE = 50
MAX_INSTRUKTIONEN = 20_000
MAX_NAME = 64
MAX_ZWECK = 500
KODIERUNGEN = ("zahlen", "bytes", "utf8")
_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,63}$")
_SHA = re.compile(r"^[0-9a-f]{64}$")

GRENZEN_HOECHSTENS: dict[str, float] = {"max_schritte": MAX_SCHRITTE, "speicher_zellen": MAX_SPEICHERZELLEN,
                                        "aufruftiefe": MAX_AUFRUFTIEFE, "wandzeit_s": WANDZEIT_S,
                                        "z3_frist_s": Z3_FRIST_S}
GRENZEN_STANDARD: dict[str, float] = {**GRENZEN_HOECHSTENS, "max_schritte": MAX_SCHRITTE_STANDARD}


class WerkzeugFehler(ValueError):
    """Eine Anfrage, die vor jeder Prüfung abgelehnt wird (Form, Grenzen, unbekanntes Werkzeug)."""


def ablage(root: str | Path) -> Path:
    """`<storage>/kiz-werkzeuge` des Kerns unter `root`."""
    from .host import aktuell

    return Path(aktuell().speicherwurzel(root)) / ORDNER


def grenzen(gewuenscht: dict[str, Any] | None = None) -> dict[str, float]:
    """Die Grenzen eines Laufs: Standard, nur nach unten änderbar -- ein höherer Wert ist ein Fehler, kein stilles
    Kappen (wer mehr will, braucht eine Owner-Entscheidung über die Konstante)."""
    aus = dict(GRENZEN_STANDARD)
    for name, wert in (gewuenscht or {}).items():
        if name not in GRENZEN_HOECHSTENS:
            raise WerkzeugFehler(f"unbekannte Grenze {name!r}")
        if isinstance(wert, bool) or not isinstance(wert, (int, float)) or wert <= 0:
            raise WerkzeugFehler(f"Grenze {name!r} muss eine positive Zahl sein")
        if wert > GRENZEN_HOECHSTENS[name]:
            raise WerkzeugFehler(f"Grenze {name!r} höchstens {GRENZEN_HOECHSTENS[name]:g} (nur nach unten einstellbar)")
        aus[name] = wert
    return aus


def kodieren(wert: Any, art: str) -> list[int]:
    """Eingabe für die VM: Ganzzahlen direkt, Bytes (base64) bzw. UTF-8-Text je Byte als Zahl 0..255."""
    if art == "zahlen":
        if not isinstance(wert, list) or any(isinstance(x, bool) or not isinstance(x, int) for x in wert):
            raise WerkzeugFehler("Eingabe 'zahlen' ist eine Liste ganzer Zahlen")
        werte = list(wert)
    elif art == "bytes":
        if not isinstance(wert, str):
            raise WerkzeugFehler("Eingabe 'bytes' ist base64-Text")
        try:
            werte = list(base64.b64decode(wert, validate=True))
        except ValueError as f:
            raise WerkzeugFehler(f"Eingabe 'bytes' ist kein gültiges base64: {f}") from f
    elif art == "utf8":
        if not isinstance(wert, str):
            raise WerkzeugFehler("Eingabe 'utf8' ist Text")
        werte = list(wert.encode("utf-8"))
    else:
        raise WerkzeugFehler(f"unbekannte Kodierung {art!r} (erlaubt: {', '.join(KODIERUNGEN)})")
    if len(werte) > MAX_EINGABE:
        raise WerkzeugFehler(f"Eingabe zu lang: {len(werte)} Werte, höchstens {MAX_EINGABE}")
    return werte


def dekodieren(werte: list[int], art: str) -> Any:
    """Ausgabe der VM in der Kodierung des Werkzeugs; passt sie nicht (Werte außerhalb 0..255, kein UTF-8), bleibt sie
    als Zahlenliste mit Hinweis -- nichts wird still verändert."""
    if art == "zahlen":
        return werte
    if any(not 0 <= w <= 255 for w in werte):
        return {"zahlen": werte, "hinweis": f"Ausgabe passt nicht in {art}: Werte außerhalb 0..255"}
    roh = bytes(werte)
    if art == "bytes":
        return base64.b64encode(roh).decode("ascii")
    try:
        return roh.decode("utf-8")
    except UnicodeDecodeError:
        return {"zahlen": werte, "hinweis": "Ausgabe ist kein gültiges UTF-8"}


# ------------------------------------------------------------------ Arbeitsprozess (VM ohne Datei-/Netzzugriff)
def _arbeiten(anfrage: dict[str, Any]) -> dict[str, Any]:
    """Im eigenen Prozess: Bitcode prüfen (Verifier mit Z3), dann die Läufe in der VM. Nur Zahlen hinein und heraus."""
    from .verifier import verify_bitcode

    bitcode = base64.b64decode(anfrage["bitcode_b64"])
    g = anfrage["grenzen"]
    t = time.perf_counter()
    bericht = verify_bitcode(bitcode, use_z3=True)
    verify_s = time.perf_counter() - t
    ok = bericht.ok() if callable(bericht.ok) else bericht.ok
    verify = {"ok": bool(ok), "sekunden": round(verify_s, 3), "schranke": getattr(bericht, "unrolled", None),
              "befunde": [f.as_dict() if hasattr(f, "as_dict") else str(f) for f in bericht.findings
                          if not getattr(f, "ok", False)][:10],
              "hinweise": [f.detail for f in bericht.findings
                           if getattr(f, "ok", False) and str(getattr(f, "check", "")).startswith("division")][:5]}
    if not ok or verify_s > g["z3_frist_s"]:
        return {"verify": verify, "laeufe": []}
    return {"verify": verify, "laeufe": _laeufe(bitcode, anfrage["laeufe"], g)}


def _laeufe(bitcode: bytes, laeufe: list[list[int]], g: dict[str, float]) -> list[dict[str, Any]]:
    """Die Läufe in der VM, je Lauf Ergebnis oder Fehler (nur im Arbeitsprozess aufrufen)."""
    from .bitcode import run_bitcode

    aus = []
    for eingaben in laeufe:
        t = time.perf_counter()
        try:
            lauf = run_bitcode(bitcode, inputs=eingaben, max_steps=int(g["max_schritte"]),
                               memory_cells=int(g["speicher_zellen"]), max_call_depth=int(g["aufruftiefe"]))
            ausgabe = list(lauf.output)
            aus.append({"ok": True, "ergebnis": lauf.result, "ausgabe": ausgabe[:MAX_AUSGABE],
                        "gekappt": len(ausgabe) > MAX_AUSGABE, "schritte": lauf.steps, "angehalten": lauf.halted,
                        "ms": round((time.perf_counter() - t) * 1000, 2)})
        except Exception as f:  # noqa: BLE001 -- der Fehler ist das Ergebnis dieses Laufs
            aus.append({"ok": False, "fehler": f"{type(f).__name__}: {str(f)[:300]}"})
    return aus


def _arbeiten_suche(anfrage: dict[str, Any]) -> list[dict[str, Any]]:
    """Im eigenen Prozess, für `suchen` (O5): mehrere schon gebaute Programme in **einem** Prozess. Kein erneuter
    Z3-Lauf -- jedes Programm hat ihn beim Bauen bestanden; geprüft wird, dass der Bitcode noch seine SHA-256 hat.
    `ausfuehren` prüft vor jedem echten Lauf weiter vollständig."""
    aus = []
    for programm in anfrage["programme"]:
        bitcode = base64.b64decode(programm["bitcode_b64"])
        if hashlib.sha256(bitcode).hexdigest() != programm["sha256"]:
            aus.append({"fehler": "SHA-256 des Programms stimmt nicht -- Datensatz verändert", "laeufe": []})
            continue
        aus.append({"laeufe": _laeufe(bitcode, programm["laeufe"], programm["grenzen"])})
    return aus


def _im_prozess(bitcode: bytes, laeufe: list[list[int]], g: dict[str, float]) -> dict[str, Any]:
    """`_arbeiten` in einem eigenen Python-Prozess mit Frist (Z3-Frist plus Wandzeit je Lauf); wird sie überschritten,
    wird der Prozess beendet und nichts übernommen."""
    frist = float(g["z3_frist_s"]) + float(g["wandzeit_s"]) * max(1, len(laeufe))
    anfrage = {"bitcode_b64": base64.b64encode(bitcode).decode("ascii"), "laeufe": laeufe, "grenzen": g}
    return _prozess("_arbeiten", anfrage, frist)


def _suche_im_prozess(programme: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """`_arbeiten_suche` für alle Programme in einem eigenen Prozess; Frist = Summe der Wandzeiten aller Läufe."""
    frist = sum(float(p["grenzen"]["wandzeit_s"]) * max(1, len(p["laeufe"])) for p in programme)
    aus = _prozess("_arbeiten_suche", {"programme": programme}, frist)
    if isinstance(aus, dict):           # Prozess scheiterte: für jedes Programm derselbe Grund
        return [{"fehler": aus["fehler"], "laeufe": []} for _ in programme]
    return aus


def _prozess(funktion: str, anfrage: dict[str, Any], frist: float) -> Any:
    from .host import prozess_zusatz as ohne_fenster

    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(p for p in sys.path if p)
    skript = (f"import json, sys\nfrom {__package__}.werkzeuge import {funktion}\n"
              f"sys.stdout.write(json.dumps({funktion}(json.loads(sys.stdin.read()))))\n")
    try:
        r = subprocess.run([sys.executable, "-X", "utf8", "-c", skript], input=json.dumps(anfrage),
                           capture_output=True, text=True, encoding="utf-8", timeout=frist, env=env, check=False,
                           **ohne_fenster())
    except subprocess.TimeoutExpired:
        return {"fehler": f"Wandzeit überschritten ({frist:g} s)", "verify": None, "laeufe": []}
    if r.returncode != 0:
        return {"fehler": f"Arbeitsprozess endete mit {r.returncode}: {r.stderr.strip()[-300:]}", "verify": None,
                "laeufe": []}
    return json.loads(r.stdout)


# ------------------------------------------------------------------ Ablage
def _pfad(basis: Path, stand: str, sha: str) -> Path:
    return basis / (EIGEN if stand == STAND_EIGEN else KANDIDATEN) / f"{sha}.kiz"


def _lesen(pfad: Path) -> dict[str, Any]:
    from .host import datensaetze as json_ablage

    satz = json_ablage.lesen(pfad)
    if not isinstance(satz, dict) or not schema_gleich(satz.get("schema"), SCHEMA):
        raise WerkzeugFehler(f"kein KIZ-Werkzeug: {pfad.name}")
    return satz


def _alle(basis: Path) -> list[dict[str, Any]]:
    aus = []
    for stand_ordner in (EIGEN, KANDIDATEN):
        ordner = basis / stand_ordner
        if not ordner.is_dir():
            continue
        for pfad in sorted(ordner.glob("*.kiz")):
            try:
                aus.append(_lesen(pfad))
            except (OSError, ValueError):
                continue
    return aus


def _kurz(satz: dict[str, Any]) -> dict[str, Any]:
    return {k: satz.get(k) for k in ("name", "zweck", "sha256", "stand", "eingabe", "ausgabe", "schlagworte",
                                     "herkunft")} | {"testfaelle": len(satz.get("testfaelle") or [])}


def pruefstand(satz: dict[str, Any]) -> dict[str, Any]:
    """Was beim Bauen geprüft wurde -- aus dem Datensatz, ohne neu zu rechnen: Verifier (mit erreichter Schranke, wenn
    der Prüfer sie schon meldete), Zahl der Testfälle (je zweimal, deterministisch), Zeitpunkt und Kernstand."""
    verify = satz.get("verify") or {}
    herkunft = satz.get("herkunft") or {}
    return {"verify_ok": bool(verify.get("ok")), "verify_s": verify.get("sekunden"), "schranke": verify.get("schranke"),
            "hinweise": verify.get("hinweise") or [], "testfaelle": len(satz.get("testfaelle") or []),
            "zeit": herkunft.get("zeit"), "kernstand": herkunft.get("kernstand"),
            "freigabe": satz.get("freigabe")}


def freigabe_angebot(satz: dict[str, Any], alle: list[dict[str, Any]]) -> dict[str, Any]:
    """Darf das Studio den Knopf „freigeben“ zeigen? Der Kern entscheidet, das Studio nicht (wie `slot_angebot`).
    Bedingungen: Kandidat, Bitcode mit seiner SHA-256, beim Bauen Verifier und Testfälle bestanden, Herkunft genannt,
    kein eigenes Werkzeug gleichen Namens. Die Freigabe selbst prüft SHA, Verifier und Testfälle noch einmal."""
    def nein(grund: str) -> dict[str, Any]:
        return {"freigebbar": False, "grund": grund}

    if satz.get("stand") != STAND_KANDIDAT:
        return nein("schon eigen" if satz.get("stand") == STAND_EIGEN else "kein Kandidat")
    try:
        bitcode = base64.b64decode(satz.get("bitcode_b64") or "", validate=True)
    except ValueError:
        return nein("Programm nicht lesbar")
    if hashlib.sha256(bitcode).hexdigest() != satz.get("sha256"):
        return nein("SHA-256 des Programms stimmt nicht -- Datensatz verändert")
    if not (satz.get("verify") or {}).get("ok"):
        return nein("Verifier beim Bauen nicht bestanden")
    if not satz.get("testfaelle"):
        return nein("keine Testfälle")
    herkunft = satz.get("herkunft") or {}
    if not (herkunft.get("autor") or herkunft.get("modell")):
        return nein("Herkunft fehlt (Autor oder Modell)")
    if any(s.get("stand") == STAND_EIGEN and s.get("name") == satz.get("name") for s in alle):
        return nein(f"es gibt schon ein eigenes Werkzeug {satz.get('name')!r}")
    return {"freigebbar": True, "grund": "Verifier und Testfälle beim Bauen bestanden; wird vor der Freigabe erneut geprüft"}


def _entwurf_ausgaenge(root: str | Path) -> dict[str, Any]:
    from . import entwurf

    a = entwurf.ausgaenge(root)
    return {"zaehler": a["zaehler"], "anteil_ohne_fremdmodell": a["anteil_ohne_fremdmodell"]}


def liste(root: str | Path) -> dict[str, Any]:
    basis = ablage(root)
    alle = _alle(basis)

    def eintrag(s: dict[str, Any]) -> dict[str, Any]:
        aus = {**_kurz(s), "pruefstand": pruefstand(s)}
        if s["stand"] == STAND_KANDIDAT:
            aus["freigabe_angebot"] = freigabe_angebot(s, alle)
        return aus

    from . import werkzeugbedarf

    return {"ablage": str(basis), "eigen": [eintrag(s) for s in alle if s["stand"] == STAND_EIGEN],
            "kandidaten": [eintrag(s) for s in alle if s["stand"] == STAND_KANDIDAT],
            # C750 Teil 3: offene Vorschläge (jüngste zuerst) und die getrennten Zähler
            "bedarf": werkzeugbedarf.liste(root), "bedarf_zaehler": werkzeugbedarf.zaehler(root),
            # 29.10.2026 (Auflage b): Ausgänge je Bauauftrag -- selbst / Rückfall auf das Modell / beide gescheitert
            "entwurf_ausgaenge": _entwurf_ausgaenge(root)}


def finden(root: str | Path, kennung: str) -> dict[str, Any]:
    """Ein Werkzeug über SHA-256 (eindeutig) oder Namen (eigen vor Kandidat; mehrdeutig ist ein Fehler)."""
    basis = ablage(root)
    if _SHA.match(kennung or ""):
        for stand in (STAND_EIGEN, STAND_KANDIDAT):
            pfad = _pfad(basis, stand, kennung)
            if pfad.is_file():
                return _lesen(pfad)
        raise WerkzeugFehler(f"kein Werkzeug mit SHA-256 {kennung}")
    treffer = [s for s in _alle(basis) if s.get("name") == kennung]
    for stand in (STAND_EIGEN, STAND_KANDIDAT):
        je = [s for s in treffer if s["stand"] == stand]
        if len(je) == 1:
            return je[0]
        if len(je) > 1:
            raise WerkzeugFehler(f"Name {kennung!r} ist mehrdeutig ({len(je)} {stand}) -- über SHA-256 aufrufen")
    raise WerkzeugFehler(f"kein Werkzeug {kennung!r}")


# ------------------------------------------------------------------ Prüfen und bauen
def _testfaelle_lesen(roh: Any, eingabe: str, ausgabe: str) -> list[dict[str, Any]]:
    if not isinstance(roh, list) or not 1 <= len(roh) <= MAX_TESTFAELLE:
        raise WerkzeugFehler(f"1 bis {MAX_TESTFAELLE} Testfälle nötig")
    faelle = []
    for i, t in enumerate(roh):
        if not isinstance(t, dict) or "eingaben" not in t:
            raise WerkzeugFehler(f"Testfall {i}: Objekt mit 'eingaben' nötig")
        fall = {"eingaben": kodieren(t["eingaben"], eingabe), "roh": t}
        if "erwartet_ausgabe" in t:
            fall["erwartet_ausgabe"] = kodieren(t["erwartet_ausgabe"], ausgabe)
        if "erwartet_ergebnis" in t:
            if t["erwartet_ergebnis"] is not None and (isinstance(t["erwartet_ergebnis"], bool)
                                                       or not isinstance(t["erwartet_ergebnis"], int)):
                raise WerkzeugFehler(f"Testfall {i}: 'erwartet_ergebnis' ist eine ganze Zahl oder null")
            fall["erwartet_ergebnis"] = t["erwartet_ergebnis"]
        faelle.append(fall)
    if not any("erwartet_ausgabe" in f or "erwartet_ergebnis" in f for f in faelle):
        raise WerkzeugFehler("mindestens ein Testfall braucht eine Erwartung -- sonst prüft nichts")
    return faelle


def _auswerten(faelle: list[dict[str, Any]], laeufe: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[str]]:
    """Je Testfall zwei Läufe (Determinismus) gegen die Erwartung."""
    tests, gruende = [], []
    for i, fall in enumerate(faelle):
        a, b = laeufe[2 * i], laeufe[2 * i + 1]
        t: dict[str, Any] = {"ok": False, "lauf": a}
        if not a.get("ok"):
            gruende.append(f"Testfall {i}: {a.get('fehler')}")
        elif a != {**b, "ms": a.get("ms")}:
            gruende.append(f"Testfall {i}: nicht deterministisch (zwei Läufe verschieden)")
        elif a.get("gekappt"):
            gruende.append(f"Testfall {i}: Ausgabe über {MAX_AUSGABE} Werte")
        elif "erwartet_ausgabe" in fall and a["ausgabe"] != fall["erwartet_ausgabe"]:
            gruende.append(f"Testfall {i}: Ausgabe {a['ausgabe'][:20]} statt {fall['erwartet_ausgabe'][:20]}")
        elif "erwartet_ergebnis" in fall and a.get("ergebnis") != fall["erwartet_ergebnis"]:
            gruende.append(f"Testfall {i}: Ergebnis {a.get('ergebnis')} statt {fall['erwartet_ergebnis']}")
        else:
            t["ok"] = True
        tests.append(t)
    return tests, gruende


def bauen(root: str | Path, anfrage: dict[str, Any], *, herkunft: dict[str, Any] | None = None) -> dict[str, Any]:
    """Ein Werkzeug aus Instruktionen bauen und prüfen; besteht es alles, als Kandidat ablegen.

    `anfrage`: {name, zweck, instructions[], eingabe, ausgabe, testfälle[], schlagworte?, grenzen?}; `herkunft`:
    {autor, modell, lauf} (Agent 73 nennt das Modell, das den Code geschrieben hat). Antwort mit `ok`; abgelehnt heißt
    `ok: false` mit `abgelehnt_weil` -- nie ein Kandidat."""
    from .bitcode import pack_bitcode
    from .isa_v5 import assemble_v5

    name = str(anfrage.get("name") or "")
    zweck = str(anfrage.get("zweck") or "").strip()
    if not _NAME.match(name):
        raise WerkzeugFehler("Name: Buchstabe, dann Buchstaben, Ziffern, _ (höchstens 64)")
    if not zweck or len(zweck) > MAX_ZWECK:
        raise WerkzeugFehler(f"Zweck nötig (höchstens {MAX_ZWECK} Zeichen)")
    instruktionen = anfrage.get("instructions")
    if (not isinstance(instruktionen, list) or not 1 <= len(instruktionen) <= MAX_INSTRUKTIONEN
            or any(not isinstance(x, str) for x in instruktionen)):
        raise WerkzeugFehler(f"instructions: 1 bis {MAX_INSTRUKTIONEN} Texte")
    eingabe, ausgabe = str(anfrage.get("eingabe") or "zahlen"), str(anfrage.get("ausgabe") or "zahlen")
    for art in (eingabe, ausgabe):
        if art not in KODIERUNGEN:
            raise WerkzeugFehler(f"unbekannte Kodierung {art!r} (erlaubt: {', '.join(KODIERUNGEN)})")
    g = grenzen(anfrage.get("grenzen"))
    faelle = _testfaelle_lesen(anfrage.get("testfaelle"), eingabe, ausgabe)
    schlagworte = [str(s)[:40] for s in (anfrage.get("schlagworte") or [])][:20]

    def abgelehnt(stufe: str, gruende: list[str], **mehr: Any) -> dict[str, Any]:
        return {"ok": False, "stufe": stufe, "abgelehnt_weil": gruende, "name": name, **mehr}

    try:
        # O2 (29.10.): Sprungmarken ('name:' und '@name') löst der Kern auf; ohne Marken bleibt alles gleich
        aufgeloest = assemble_v5(instruktionen)
        bitcode = pack_bitcode(aufgeloest)
    except Exception as f:  # noqa: BLE001 -- die Ablehnung des Assemblers ist der Befund
        return abgelehnt("bauen", [f"{type(f).__name__}: {str(f)[:300]}"])
    if len(bitcode) > MAX_BITCODE:
        return abgelehnt("bauen", [f"Bitcode {len(bitcode)} Bytes, höchstens {MAX_BITCODE}"])
    sha = hashlib.sha256(bitcode).hexdigest()
    arbeit = _im_prozess(bitcode, [f["eingaben"] for f in faelle for _ in (0, 1)], g)
    if arbeit.get("fehler"):
        return abgelehnt("pruefen", [arbeit["fehler"]], sha256=sha)
    verify = arbeit["verify"]
    if not verify["ok"]:
        return abgelehnt("verify", [str(b) for b in verify["befunde"]] or ["Verifier lehnt ab"], sha256=sha,
                         verify=verify)
    if verify["sekunden"] > g["z3_frist_s"]:
        return abgelehnt("verify", [f"Z3-Frist überschritten ({verify['sekunden']} s)"], sha256=sha, verify=verify)
    tests, gruende = _auswerten(faelle, arbeit["laeufe"])
    if gruende:
        return abgelehnt("tests", gruende, sha256=sha, verify=verify, tests=tests)
    basis = ablage(root)
    for stand in (STAND_EIGEN, STAND_KANDIDAT):
        if _pfad(basis, stand, sha).is_file():
            vorhanden = _lesen(_pfad(basis, stand, sha))
            return {"ok": True, "neu": False, "sha256": sha, "stand": vorhanden["stand"], "name": vorhanden["name"],
                    "verify": verify, "tests": tests}
    from .host import version as _hoststand
    from .host import datensaetze as json_ablage
    from .host import jetzt as ortszeit

    satz = {"schema": SCHEMA, "name": name, "zweck": zweck, "schlagworte": schlagworte, "sha256": sha,
            "stand": STAND_KANDIDAT, "eingabe": eingabe, "ausgabe": ausgabe, "instructions": aufgeloest,
            "bitcode_b64": base64.b64encode(bitcode).decode("ascii"),
            "testfaelle": [f["roh"] for f in faelle], "grenzen": g, "verify": verify,
            "herkunft": {**(herkunft or {}), "zeit": ortszeit().isoformat(timespec="seconds"),
                         "kernstand": _hoststand()}}
    if aufgeloest != list(instruktionen):
        satz["instructions_marken"] = list(instruktionen)   # die lesbare Fassung des Entwurfs
    pfad = _pfad(basis, STAND_KANDIDAT, sha)
    pfad.parent.mkdir(parents=True, exist_ok=True)
    json_ablage.schreiben(pfad, satz)
    aus = {"ok": True, "neu": True, "sha256": sha, "stand": STAND_KANDIDAT, "name": name, "verify": verify,
           "tests": tests, "pfad": str(pfad)}
    # C750 Teil 3: offene Bedarfsvorschläge, die dieses Werkzeug deckt, gelten als „gebaut“
    from . import werkzeugbedarf

    aus["bedarf_gedeckt"] = werkzeugbedarf.gebaut_vermerken(root, aus)
    return aus


# ------------------------------------------------------------------ Ausführen und suchen
def ausfuehren(root: str | Path, kennung: str, eingaben: Any, *, grenzen_wunsch: dict[str, Any] | None = None
               ) -> dict[str, Any]:
    """Ein Werkzeug in der VM rechnen: vorher SHA-256 und Verifier erneut (wie kiz_auftrag). Kandidaten-Ergebnisse
    tragen `kennzeichen: ungeprüftes Eigenwerkzeug`."""
    satz = finden(root, kennung)
    bitcode = base64.b64decode(satz["bitcode_b64"])
    if hashlib.sha256(bitcode).hexdigest() != satz["sha256"]:
        return {"ok": False, "fehler": "SHA-256 des Programms stimmt nicht -- Datensatz verändert", "sha256": satz["sha256"]}
    g = grenzen({k: v for k, v in (grenzen_wunsch or {}).items()} or None)
    for k, v in (satz.get("grenzen") or {}).items():      # die Grenzen, unter denen es geprüft wurde, gelten weiter
        if k in g:
            g[k] = min(g[k], v)
    werte = kodieren(eingaben, satz["eingabe"])
    arbeit = _im_prozess(bitcode, [werte], g)
    aus: dict[str, Any] = {"name": satz["name"], "sha256": satz["sha256"], "stand": satz["stand"]}
    if satz["stand"] == STAND_KANDIDAT:
        aus["kennzeichen"] = KENNZEICHEN_KANDIDAT
    if arbeit.get("fehler"):
        return {**aus, "ok": False, "fehler": arbeit["fehler"]}
    if not arbeit["verify"]["ok"]:
        return {**aus, "ok": False, "fehler": "Verifier lehnt ab", "verify": arbeit["verify"]}
    lauf = arbeit["laeufe"][0]
    if not lauf.get("ok"):
        return {**aus, "ok": False, "fehler": lauf.get("fehler")}
    return {**aus, "ok": True, "ergebnis": lauf["ergebnis"], "ausgabe": dekodieren(lauf["ausgabe"], satz["ausgabe"]),
            "gekappt": lauf["gekappt"], "schritte": lauf["schritte"], "angehalten": lauf["angehalten"]}


def _woerter(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-zA-ZäöüÄÖÜß0-9]+", text.lower()) if len(w) > 2}


_ERWARTUNGEN = ("erwartet_ausgabe", "erwartet_ergebnis")


def _aus_baupruefung(faelle: list[dict[str, Any]], satz: dict[str, Any]) -> bool | None:
    """O5: Beantworten die beim Bauen bestandenen Testfälle des Werkzeugs die gesuchten schon? True: jeder gesuchte
    Fall steht dort mit derselben Erwartung. False: einer widerspricht einer dort belegten Erwartung. None: nicht alle
    abgedeckt -- dann muss die VM rechnen. Bauen hat jeden dieser Fälle zweimal deterministisch bestanden."""
    try:
        belegt = _testfaelle_lesen(satz.get("testfaelle"), satz["eingabe"], satz["ausgabe"])
    except WerkzeugFehler:
        return None
    abgedeckt = True
    for fall in faelle:
        gleiche = [b for b in belegt if b["eingaben"] == fall["eingaben"]]
        if not gleiche:
            abgedeckt = False
            continue
        for k in _ERWARTUNGEN:
            if k not in fall:
                continue
            werte = [b[k] for b in gleiche if k in b]
            if not werte:
                abgedeckt = False
            elif any(w != fall[k] for w in werte):
                return False
    return True if abgedeckt else None


def suchen(root: str | Path, zweck: str = "", *, schlagworte: list[str] | None = None,
           testfaelle: list[dict[str, Any]] | None = None, hoechstens: int = 10) -> dict[str, Any]:
    """Vorhandene Werkzeuge zum Zweck (Wortüberdeckung von Zweck, Name, Schlagworten); mit `testfaelle` bleiben nur
    die, die alle bestehen.

    O5 (29.10.): ein Werkzeug, dessen beim Bauen bestandene Testfälle die gesuchten schon abdecken (oder einem
    widersprechen), braucht keinen VM-Lauf (`geprueft: bauprüfung`). Die übrigen rechnen alle zusammen in **einem**
    Arbeitsprozess ohne erneuten Z3-Lauf (`geprueft: vm`) -- vorher startete jedes Werkzeug einen eigenen Prozess mit
    Z3."""
    gesucht = _woerter(zweck) | {s.lower() for s in (schlagworte or [])}
    bewertet = []
    for satz in _alle(ablage(root)):
        text = _woerter(f"{satz.get('zweck', '')} {satz.get('name', '')}") | {s.lower() for s in satz.get("schlagworte") or []}
        treffer = len(gesucht & text) if gesucht else 0
        if gesucht and not treffer:
            continue
        bewertet.append((treffer, satz["stand"] == STAND_EIGEN, satz))
    bewertet.sort(key=lambda x: (-x[0], not x[1], x[2]["name"]))
    aus = []
    offen: list[tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any]]] = []     # (Eintrag, Fälle, Programm)
    for treffer, _eigen, satz in bewertet[:max(1, hoechstens)]:
        eintrag = {**_kurz(satz), "treffer": treffer}
        aus.append(eintrag)
        if testfaelle is None:
            continue
        try:
            faelle = _testfaelle_lesen(testfaelle, satz["eingabe"], satz["ausgabe"])
        except WerkzeugFehler as f:
            eintrag["besteht"] = False
            eintrag["grund"] = str(f)
            continue
        bitcode = base64.b64decode(satz["bitcode_b64"])
        if hashlib.sha256(bitcode).hexdigest() != satz["sha256"]:
            eintrag["besteht"] = False
            eintrag["grund"] = "SHA-256 des Programms stimmt nicht -- Datensatz verändert"
            continue
        urteil = _aus_baupruefung(faelle, satz)
        if urteil is not None:
            eintrag["besteht"] = urteil
            eintrag["geprueft"] = "bauprüfung"
            if not urteil:
                eintrag["grund"] = "widerspricht einem beim Bauen bestandenen Testfall"
            continue
        offen.append((eintrag, faelle, {"bitcode_b64": satz["bitcode_b64"], "sha256": satz["sha256"],
                                        "laeufe": [f["eingaben"] for f in faelle for _ in (0, 1)],
                                        "grenzen": grenzen(satz.get("grenzen"))}))
    if offen:
        for (eintrag, faelle, _p), arbeit in zip(offen, _suche_im_prozess([p for _e, _f, p in offen]), strict=True):
            eintrag["geprueft"] = "vm"
            if arbeit.get("fehler"):
                eintrag["besteht"] = False
                eintrag["grund"] = arbeit["fehler"]
                continue
            _tests, gruende = _auswerten(faelle, arbeit["laeufe"])
            eintrag["besteht"] = not gruende
            if gruende:
                eintrag["grund"] = gruende[0]
    if testfaelle is not None:
        aus = [e for e in aus if e.get("besteht")] + [e for e in aus if not e.get("besteht")]
    return {"zweck": zweck, "treffer": aus}


# ------------------------------------------------------------------ Freigabe (nur Owner)
def freigeben(root: str | Path, sha: str, owner_token: str | None) -> dict[str, Any]:
    """Kandidat -> eigen, nur mit Owner-Token (Kriterium 3: ändert Governance): Datensatz nach `eigen/`, Fähigkeit
    `kiz.<name>` im Ledger (beobachtet -> geprüft durch die Maschine mit dem Prüfbericht -> vom Owner freigegeben).
    Agent 73 ruft das nie; die VSIX hat kein Werkzeug dafür."""
    from .host import datensaetze as json_ablage
    from .host import aktuell
    from .host import jetzt as ortszeit

    if not _SHA.match(sha or ""):
        raise WerkzeugFehler("Freigabe nur über die SHA-256 eines Kandidaten")
    token_sha = aktuell().owner_pruefen(root, owner_token)   # wirft ohne gültiges Token
    basis = ablage(root)
    quelle = _pfad(basis, STAND_KANDIDAT, sha)
    if not quelle.is_file():
        raise WerkzeugFehler(f"kein Kandidat {sha}")
    satz = _lesen(quelle)
    angebot = freigabe_angebot(satz, _alle(basis))
    if not angebot["freigebbar"]:
        raise WerkzeugFehler(f"nicht freigebbar: {angebot['grund']}")
    # Vor der Freigabe noch einmal wie beim Bauen: der heutige Prüfer und jeder Testfall zweimal (C750 Teil 2)
    faelle = _testfaelle_lesen(satz["testfaelle"], satz["eingabe"], satz["ausgabe"])
    arbeit = _im_prozess(base64.b64decode(satz["bitcode_b64"]), [f["eingaben"] for f in faelle for _ in (0, 1)],
                         grenzen(satz.get("grenzen")))
    if arbeit.get("fehler"):
        raise WerkzeugFehler(f"nicht freigebbar: {arbeit['fehler']}")
    if not arbeit["verify"]["ok"]:
        raise WerkzeugFehler(f"nicht freigebbar: Verifier lehnt heute ab -- {arbeit['verify']['befunde'][:2]}")
    _tests, gruende = _auswerten(faelle, arbeit["laeufe"])
    if gruende:
        raise WerkzeugFehler(f"nicht freigebbar: {gruende[0]}")
    satz["verify_freigabe"] = arbeit["verify"]
    satz["stand"] = STAND_EIGEN
    satz["freigabe"] = {"owner_token_sha256": token_sha, "zeit": ortszeit().isoformat(timespec="seconds")}
    ziel = _pfad(basis, STAND_EIGEN, sha)
    ziel.parent.mkdir(parents=True, exist_ok=True)
    json_ablage.schreiben(ziel, satz)
    faehigkeit = f"kiz.{satz['name']}"
    beleg = f"kiz-werkzeug:{sha}"
    ledger_stand = aktuell().faehigkeit_freigeben(root, faehigkeit, beleg, owner_token)
    quelle.unlink()
    return {"ok": True, "sha256": sha, "name": satz["name"], "stand": STAND_EIGEN, "faehigkeit": faehigkeit,
            "ledger": ledger_stand}


def registrieren(registry: Any, root: str | Path) -> list[str]:
    """Die eigenen (vom Owner freigegebenen) Werkzeuge als `kiz.<name>` an der ToolRegistry -- Kandidaten nie."""
    namen = []
    for satz in _alle(ablage(root)):
        if satz["stand"] != STAND_EIGEN:
            continue
        name = f"kiz.{satz['name']}"
        registry.register(name, lambda params, sha=satz["sha256"]: ausfuehren(
            root, sha, params.get("eingaben", []), grenzen_wunsch=params.get("grenzen")),
            description=f"KIZ-Werkzeug (C750, vom Owner freigegeben): {satz['zweck']}")
        namen.append(name)
    return namen


__all__ = [
    "GRENZEN_HOECHSTENS",
    "GRENZEN_STANDARD",
    "KENNZEICHEN_KANDIDAT",
    "KODIERUNGEN",
    "MAX_AUSGABE",
    "MAX_EINGABE",
    "MAX_SCHRITTE",
    "MAX_SCHRITTE_STANDARD",
    "MAX_SPEICHERZELLEN",
    "SCHEMA",
    "STAND_EIGEN",
    "STAND_KANDIDAT",
    "WANDZEIT_S",
    "Z3_FRIST_S",
    "WerkzeugFehler",
    "ablage",
    "ausfuehren",
    "bauen",
    "dekodieren",
    "finden",
    "freigeben",
    "grenzen",
    "kodieren",
    "liste",
    "registrieren",
    "suchen",
]
