# SPDX-License-Identifier: Apache-2.0
"""KAIZEN als interne Maschinensprache für KI-Systeme: der Vertrag `kaizen.ki/1`.

Sechs Funktionen, jede nimmt ein JSON-fähiges Wörterbuch und liefert eines -- nie eine Ausnahme, nie Text außerhalb
des Ergebnisses. Sie brauchen keinen Wirt, nur die Standardbibliothek:

* `kompilieren` -- Instruktionsfolge -> KIZ-Bitcode (das Programm IST sein Bitcode);
* `pruefen`     -- Container, Befehle, Sprungziele, Stapeltiefe, Erreichbarkeit, optional Z3;
* `ausfuehren`  -- auf der VM gegen Testfälle, mit Schrittgrenze und optionaler Wandzeitgrenze (eigener Prozess);
* `ziel`        -- erst hier entsteht lesbarer Quelltext (Python, C99, JavaScript, Arduino, CUDA …) oder die Zielliste;
* `isa_beschreiben` -- der Befehlssatz, erzeugt aus den Tabellen der ISA (`isa_text`).

Der Weg für einen Agenten: kompilieren -> prüfen -> ausführen (alle Testfälle grün) -> ziel. Unterwegs gibt es keine
lesbare Zwischenfassung; `bitcode_hex` ist die einzige Programmform zwischen den Aufrufen.

Die Agentenschnittstelle (`agentenwerkzeuge`: JSON-Schema, stdio-Dienst) und die Kommandozeile (`kaizen ki …`) rufen
genau diese Funktionen. Der Programmierjob (`programmierjob.job`) bleibt der Weg mit Rundreise und Ablage.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from typing import Any

from .bitcode import BITCODE_ISA_VERSION, TARGETS, as_isa, bitcode_info, compile_bitcode_to, unpack_bitcode
from .codec_v6 import (KaizenRuntimeErrorV6, encode_program_v6, program_uses_extensions, run_v6,
                       validate_program_v6)
from .container import PART_ISA, pack_container
from .interpreter import KaizenRuntimeError
from .interpreter_v5 import run_v5
from .isa import KaizenDecodeError
from .isa_v5 import MAX_PROGRAM_LENGTH_V5, assemble_v5, encode_program_v5

VERTRAG = "kaizen.ki/1"
#: Schrittgrenze der VM: Vorgabe und Obergrenze (mehr gibt es über diese Schnittstelle nicht)
SCHRITTE_STANDARD = 1_000_000
SCHRITTE_HOECHSTENS = 50_000_000
#: Wandzeitgrenze eines Laufs im eigenen Prozess: Obergrenze in Sekunden
FRIST_HOECHSTENS_S = 60.0
TESTFAELLE_HOECHSTENS = 256
EINGABEN_HOECHSTENS = 100_000
#: Ausgabe je Lauf, die im Ergebnis steht; mehr wird gekürzt und gezählt
AUSGABE_HOECHSTENS = 100_000
BITCODE_HOECHSTENS = 4 * 1024 * 1024

#: Fehlerarten des Vertrags (Feld `fehler.art`)
FEHLERARTEN = {
    "ANFRAGE": "die Anfrage hat die falsche Form (Feld fehlt, falscher Typ, Grenze überschritten)",
    "BITCODE_UNGUELTIG": "kein gültiger KIZ-Container oder nicht dekodierbarer Bitstrom",
    "BEFEHL_UNBEKANNT": "eine Instruktion gehört nicht zum Befehlssatz oder hat falsche Operanden",
    "LAUFZEIT": "die VM hat das Programm abgebrochen (Stapel, Division durch null, fehlende Eingabe …)",
    "SCHRITTGRENZE": "das Programm hat die Schrittgrenze der VM erreicht",
    "ZEITGRENZE": "der Lauf hat die Wandzeitgrenze überschritten und wurde beendet",
    "ZIEL_UNBEKANNT": "das Ziel gibt es nicht",
    "ZIEL_NICHT_DARSTELLBAR": "das Ziel kann einen benutzten Befehl nicht darstellen",
    "WERKZEUG_UNBEKANNT": "das Werkzeug gibt es nicht",
    "INTERN": "unerwarteter Fehler in KAIZEN",
}


class _Anfragefehler(ValueError):
    def __init__(self, art: str, text: str) -> None:
        super().__init__(text)
        self.art = art


def _reparatur(zeilen: list[str]) -> list[dict[str, Any]]:
    from .fuehrung import reparatur

    return reparatur(zeilen)


def _fehler(art: str, text: str, **mehr: Any) -> dict[str, Any]:
    return {"vertrag": VERTRAG, "ok": False, "fehler": {"art": art, "text": text, **mehr}}


def _gut(**felder: Any) -> dict[str, Any]:
    return {"vertrag": VERTRAG, "ok": True, **felder}


def _sicher(funktion):
    """Jede Vertragsfunktion antwortet mit einem Wörterbuch, auch im Fehlerfall."""
    def gerufen(anfrage: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            if anfrage is None:
                anfrage = {}
            if not isinstance(anfrage, dict):
                raise _Anfragefehler("ANFRAGE", "die Anfrage muss ein Objekt sein")
            return funktion(anfrage)
        except _Anfragefehler as fehler:
            return _fehler(fehler.art, str(fehler))
        except KaizenDecodeError as fehler:
            return _fehler(_dekodierart(str(fehler)), str(fehler))
        except (KaizenRuntimeError, KaizenRuntimeErrorV6) as fehler:
            return _fehler("LAUFZEIT", str(fehler))
        except Exception as fehler:  # noqa: BLE001 -- Vertrag: nie eine Ausnahme nach außen
            return _fehler("INTERN", f"{type(fehler).__name__}: {fehler}")
    gerufen.__name__ = funktion.__name__
    gerufen.__doc__ = funktion.__doc__
    return gerufen


def _dekodierart(text: str) -> str:
    klein = text.lower()
    if "unknown target" in klein:
        return "ZIEL_UNBEKANNT"
    if "unknown kaizen" in klein or "operand" in klein or "label" in klein or "target" in klein or "halt" in klein:
        return "BEFEHL_UNBEKANNT"
    return "BITCODE_UNGUELTIG"


# ---------------------------------------------------------------------- Eingaben lesen
def _bitcode(anfrage: dict[str, Any]) -> bytes:
    roh = anfrage.get("bitcode_hex")
    if not isinstance(roh, str) or not roh:
        raise _Anfragefehler("ANFRAGE", "Feld 'bitcode_hex' (Zeichenkette) fehlt")
    if len(roh) > 2 * BITCODE_HOECHSTENS:
        raise _Anfragefehler("ANFRAGE", f"Bitcode größer als {BITCODE_HOECHSTENS} Bytes")
    try:
        daten = bytes.fromhex(roh)
    except ValueError:
        raise _Anfragefehler("BITCODE_UNGUELTIG", "'bitcode_hex' ist keine Hex-Zeichenkette") from None
    try:
        as_isa(daten)
        unpack_bitcode(daten)
    except KaizenDecodeError as fehler:
        raise _Anfragefehler("BITCODE_UNGUELTIG", str(fehler)) from None
    except Exception as fehler:  # noqa: BLE001 -- FormatError des Bitlesers, struct.error …
        raise _Anfragefehler("BITCODE_UNGUELTIG", f"{type(fehler).__name__}: {fehler}") from None
    return daten


def _zahlen(wert: Any, feld: str, hoechstens: int = EINGABEN_HOECHSTENS) -> list[int]:
    if wert is None:
        return []
    if not isinstance(wert, list) or len(wert) > hoechstens:
        raise _Anfragefehler("ANFRAGE", f"'{feld}' muss eine Liste mit höchstens {hoechstens} ganzen Zahlen sein")
    for z in wert:
        if isinstance(z, bool) or not isinstance(z, int):
            raise _Anfragefehler("ANFRAGE", f"'{feld}' enthält etwas anderes als ganze Zahlen")
    return list(wert)


def _grenze(anfrage: dict[str, Any], feld: str, standard: float, hoechstens: float, ganz: bool) -> Any:
    wert = anfrage.get(feld, standard)
    if isinstance(wert, bool) or not isinstance(wert, (int, float)) or wert <= 0 or wert > hoechstens:
        raise _Anfragefehler("ANFRAGE", f"'{feld}' muss größer als 0 und höchstens {hoechstens:g} sein")
    if ganz and not isinstance(wert, int):
        raise _Anfragefehler("ANFRAGE", f"'{feld}' muss eine ganze Zahl sein")
    return wert


def _zeilen_aus(anfrage: dict[str, Any], *, leer_erlaubt: bool = False) -> list[str]:
    """Die Zeilen einer Anfrage ohne Kommentare, noch mit Marken; `zeile` in Reparaturhinweisen zählt hier ab 0. Die Instruktionsfolge einer Anfrage: Liste `instruktionen` oder `text` (eine Instruktion je Zeile oder durch
    Leerzeichen getrennt; `name:` setzt eine Sprungmarke, `@name` benutzt sie; `;` und `#` beginnen einen Kommentar)."""
    if "instruktionen" in anfrage:
        roh = anfrage["instruktionen"]
        if not isinstance(roh, list) or not all(isinstance(z, str) for z in roh):
            raise _Anfragefehler("ANFRAGE", "'instruktionen' muss eine Liste von Zeichenketten sein")
        zeilen = [z.strip() for z in roh]
    elif isinstance(anfrage.get("text"), str):
        zeilen = []
        for zeile in anfrage["text"].splitlines():
            zeile = zeile.split(";", 1)[0].split("#", 1)[0]
            zeilen.extend(zeile.split())
    else:
        raise _Anfragefehler("ANFRAGE", "die Anfrage braucht 'instruktionen' (Liste) oder 'text'")
    zeilen = [z for z in zeilen if z]
    if not zeilen and not leer_erlaubt:
        raise _Anfragefehler("ANFRAGE", "keine Instruktion angegeben")
    if len(zeilen) > 2 * MAX_PROGRAM_LENGTH_V5:
        raise _Anfragefehler("ANFRAGE", "zu viele Zeilen")
    return zeilen


def instruktionen_aus(anfrage: dict[str, Any]) -> list[str]:
    """Die fertige Instruktionsfolge einer Anfrage, Marken in Sprungziele aufgelöst (Formen: `_zeilen_aus`)."""
    return assemble_v5(_zeilen_aus(anfrage))


def packen(instruktionen: list[str]) -> bytes:
    """Instruktionsliste -> Bitcode; erweiterte Befehle tragen den v6-Strom im selben ISA-Container (wie
    `werkstatt.packen`, ohne dessen Abhängigkeiten)."""
    validate_program_v6(instruktionen)
    if program_uses_extensions(instruktionen):
        return pack_container(PART_ISA, BITCODE_ISA_VERSION, encode_program_v6(instruktionen))
    return pack_container(PART_ISA, BITCODE_ISA_VERSION, encode_program_v5(instruktionen))


def _kopf(bitcode: bytes) -> dict[str, Any]:
    programm = unpack_bitcode(bitcode)
    info = bitcode_info(bitcode)
    return {"bitcode_hex": bitcode.hex(), "sha256": hashlib.sha256(bitcode).hexdigest(), "bytes": len(bitcode),
            "instruktionen": len(programm), "pruefsumme": info["checksum"], "isa_version": info["isa_version"],
            "erweitert": program_uses_extensions(programm)}


# ---------------------------------------------------------------------- 1 kompilieren
@_sicher
def kompilieren(anfrage: dict[str, Any]) -> dict[str, Any]:
    """Instruktionsfolge -> KIZ-Bitcode. Eingabe `instruktionen` (Liste) oder `text`; Ausgabe `bitcode_hex`, SHA-256,
    Größe, Zahl der Instruktionen und ob erweiterte (v6-)Befehle benutzt sind. Im Fehlerfall nennt `fehler.reparatur` je
    Stelle die Ursache und einen Vorschlag."""
    zeilen = _zeilen_aus(anfrage)
    try:
        return _gut(**_kopf(packen(assemble_v5(zeilen))))
    except KaizenDecodeError as fehler:
        return _fehler(_dekodierart(str(fehler)), str(fehler), reparatur=_reparatur(zeilen))


# ---------------------------------------------------------------------- 2 prüfen
@_sicher
def pruefen(anfrage: dict[str, Any]) -> dict[str, Any]:
    """Bitcode prüfen: Container und Prüfsumme, Befehle und Operanden, Sprungziele, Stapeltiefe, Erreichbarkeit; mit
    `z3: true` zusätzlich Division durch null bis zur Entroll-Schranke (nur wenn Z3 installiert ist). `gueltig` heißt:
    kein Befund widerspricht; `bewiesen` nennt, welche Befunde Beweise sind; `reparatur` steht nur bei `gueltig: false`."""
    from .verifier import DEFAULT_UNROLL, KaizenVerifyError, verify_program

    bitcode = _bitcode(anfrage)
    programm = unpack_bitcode(bitcode)
    validate_program_v6(programm)
    entrollen = _grenze(anfrage, "entrollen", DEFAULT_UNROLL, 4096, True)
    try:
        bericht = verify_program(programm, unroll=entrollen, use_z3=bool(anfrage.get("z3", False)))
    except KaizenVerifyError as fehler:
        return _gut(**_kopf(bitcode), gueltig=False, pruefbar=False, grund=str(fehler), befunde=[],
                    reparatur=_reparatur(programm))
    befunde = [f.as_dict() for f in bericht.findings]
    return _gut(**_kopf(bitcode), gueltig=bericht.ok, pruefbar=True, befunde=befunde,
                bewiesen=sorted({b["check"] for b in befunde if b["proved"]}),
                z3={"vorhanden": bericht.z3_available, "grund": bericht.z3_reason},
                schranke=bericht.unrolled, **({} if bericht.ok else {"reparatur": _reparatur(programm)}),
                bedeutung="keine Verletzung bis zur Schranke gefunden; kein Beweis für unbegrenzte Läufe")


# ---------------------------------------------------------------------- 3 ausführen
def _ein_lauf(programm: list[str], eingaben: list[int], schritte: int) -> dict[str, Any]:
    try:
        if program_uses_extensions(programm):
            lauf = run_v6(programm, inputs=eingaben, max_steps=schritte)
        else:
            lauf = run_v5(programm, inputs=eingaben, max_steps=schritte)
    except (KaizenRuntimeError, KaizenRuntimeErrorV6) as fehler:
        text = str(fehler)
        art = "SCHRITTGRENZE" if "max_steps" in text else "LAUFZEIT"
        return {"ok": False, "fehler": {"art": art, "text": text}}
    if not lauf.halted:
        return {"ok": False, "fehler": {"art": "SCHRITTGRENZE", "text": f"kein HALT nach {lauf.steps} Schritten"},
                "schritte": lauf.steps}
    ausgabe = list(lauf.output)
    aus: dict[str, Any] = {"ok": True, "ausgabe": ausgabe[:AUSGABE_HOECHSTENS], "ergebnis": lauf.result, "schritte": lauf.steps}
    if len(ausgabe) > AUSGABE_HOECHSTENS:
        aus["ausgabe_gekuerzt_von"] = len(ausgabe)
    return aus


def _laeufe(bitcode: bytes, faelle: list[dict[str, Any]], schritte: int) -> list[dict[str, Any]]:
    programm = unpack_bitcode(bitcode)
    aus = []
    for fall in faelle:
        lauf = _ein_lauf(programm, fall["eingaben"], schritte)
        lauf["eingaben"] = fall["eingaben"]
        if fall.get("erwartet") is not None:
            lauf["erwartet"] = fall["erwartet"]
            lauf["bestanden"] = bool(lauf["ok"] and lauf.get("ausgabe") == fall["erwartet"]
                                     and "ausgabe_gekuerzt_von" not in lauf)
        aus.append(lauf)
    return aus


def _laeufe_im_prozess(bitcode: bytes, faelle: list[dict[str, Any]], schritte: int, frist: float) -> list[dict[str, Any]] | dict[str, Any]:
    """Dieselben Läufe in einem eigenen Python-Prozess; nach `frist` Sekunden endet er. Ohne Wirt, nur dieses Paket."""
    from .host import prozess_zusatz

    paket = __package__ or "kaizen"
    skript = (f"import json, sys\nfrom {paket}.ki import _laeufe\n"
              "a = json.loads(sys.stdin.read())\n"
              "sys.stdout.write(json.dumps(_laeufe(bytes.fromhex(a['b']), a['f'], a['s'])))\n")
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(p for p in sys.path if p)
    try:
        r = subprocess.run([sys.executable, "-X", "utf8", "-c", skript],
                           input=json.dumps({"b": bitcode.hex(), "f": faelle, "s": schritte}), capture_output=True, text=True,
                           encoding="utf-8", timeout=frist, env=env, check=False, **prozess_zusatz())
    except subprocess.TimeoutExpired:
        return _fehler("ZEITGRENZE", f"Wandzeit überschritten ({frist:g} s); der Lauf wurde beendet")
    if r.returncode != 0:
        return _fehler("INTERN", f"Arbeitsprozess endete mit {r.returncode}: {r.stderr.strip()[-300:]}")
    return json.loads(r.stdout)


@_sicher
def ausfuehren(anfrage: dict[str, Any]) -> dict[str, Any]:
    """Bitcode auf der VM ausführen. `testfaelle` ist eine Liste aus `{eingaben, erwartet}`; ohne sie läuft ein Lauf mit
    `eingaben`. Grenzen: `max_schritte` (Vorgabe 1 000 000) und optional `frist_s` -- dann läuft die VM in einem eigenen
    Prozess, der nach der Frist endet. `alle_bestanden` ist nur wahr, wenn jeder Testfall eine Erwartung hat und trifft."""
    bitcode = _bitcode(anfrage)
    schritte = _grenze(anfrage, "max_schritte", SCHRITTE_STANDARD, SCHRITTE_HOECHSTENS, True)
    roh = anfrage.get("testfaelle")
    if roh is None:
        faelle = [{"eingaben": _zahlen(anfrage.get("eingaben"), "eingaben"), "erwartet": None}]
    else:
        if not isinstance(roh, list) or not roh or len(roh) > TESTFAELLE_HOECHSTENS:
            raise _Anfragefehler("ANFRAGE", f"'testfaelle' muss eine Liste mit 1 bis {TESTFAELLE_HOECHSTENS} Einträgen sein")
        faelle = []
        for n, fall in enumerate(roh):
            if not isinstance(fall, dict):
                raise _Anfragefehler("ANFRAGE", f"Testfall {n} ist kein Objekt")
            erwartet = fall.get("erwartet")
            faelle.append({"eingaben": _zahlen(fall.get("eingaben"), f"testfaelle[{n}].eingaben"),
                           "erwartet": None if erwartet is None else _zahlen(erwartet, f"testfaelle[{n}].erwartet")})
    if "frist_s" in anfrage:
        frist = float(_grenze(anfrage, "frist_s", 10.0, FRIST_HOECHSTENS_S, False))
        laeufe = _laeufe_im_prozess(bitcode, faelle, schritte, frist)
        if isinstance(laeufe, dict):
            return laeufe
    else:
        laeufe = _laeufe(bitcode, faelle, schritte)
    mit_erwartung = [lauf for lauf in laeufe if "bestanden" in lauf]
    return _gut(sha256=hashlib.sha256(bitcode).hexdigest(), laeufe=laeufe, testfaelle=len(mit_erwartung),
                bestanden=sum(1 for lauf in mit_erwartung if lauf["bestanden"]),
                alle_bestanden=bool(mit_erwartung) and len(mit_erwartung) == len(laeufe)
                and all(lauf["bestanden"] for lauf in mit_erwartung),
                grenzen={"max_schritte": schritte, "frist_s": anfrage.get("frist_s")})


# ---------------------------------------------------------------------- 4 ziel
def zielliste() -> list[dict[str, Any]]:
    """Alle Ziele mit Sprache, Zahlentyp, Abweichung von der VM, Dateiendung und Rahmen -- aus `TARGETS`/`target_notes`."""
    from .targets import target_notes
    from .zielmatrix import HAUPTZIELE

    notizen = target_notes()
    notizen.setdefault("python", {"language": "Python 3", "numbers": "int (unbegrenzt)", "deviation": None, "suffix": ".py",
                                  "builds": []})
    aus = []
    for name in sorted(TARGETS):
        if name == "vm":
            continue
        n = notizen.get(name, {})
        aus.append({"ziel": name, "sprache": n.get("language"), "zahlen": n.get("numbers"), "abweichung": n.get("deviation"),
                    "endung": n.get("suffix"), "rahmen": n.get("rahmen"), "hauptziel": name in HAUPTZIELE})
    return aus


@_sicher
def ziel(anfrage: dict[str, Any]) -> dict[str, Any]:
    """Den Zielschritt ausführen: aus Bitcode entsteht Quelltext des Ziels (`ziel`: python, c, javascript, arduino, cuda …).
    Ohne `ziel` kommt die Zielliste; mit `bitcode_hex` dazu je Ziel, ob dieses Programm darstellbar ist (der Übersetzer
    wird wirklich aufgerufen, seine Ablehnung ist der Grund). `optionen` reicht benannte Schalter an den Übersetzer."""
    name = anfrage.get("ziel")
    if name is None:
        liste = zielliste()
        if "bitcode_hex" in anfrage:
            bitcode = _bitcode(anfrage)
            for eintrag in liste:
                try:
                    compile_bitcode_to(eintrag["ziel"], bitcode)
                    eintrag["darstellbar"], eintrag["grund"] = True, None
                except Exception as fehler:  # noqa: BLE001 -- Seitenziele führen das Programm aus; jede Ablehnung ist der Grund
                    eintrag["darstellbar"], eintrag["grund"] = False, f"{type(fehler).__name__}: {fehler}"
        return _gut(ziele=liste)
    if not isinstance(name, str) or name == "vm" or name not in TARGETS:
        raise _Anfragefehler("ZIEL_UNBEKANNT", f"unbekanntes Ziel {name!r}; bekannt: {sorted(set(TARGETS) - {'vm'})}")
    bitcode = _bitcode(anfrage)
    optionen = anfrage.get("optionen") or {}
    if not isinstance(optionen, dict) or not all(isinstance(k, str) for k in optionen):
        raise _Anfragefehler("ANFRAGE", "'optionen' muss ein Objekt sein")
    # Optionen landen im erzeugten Quelltext: nur einfache Werte, und ein Funktionsname muss ein Bezeichner sein --
    # sonst könnte eine Anfrage fremden Text in das Ziel schreiben, der nicht aus dem Bitcode stammt
    for schluessel, wert in optionen.items():
        if not isinstance(wert, (bool, int, str)) or (isinstance(wert, str) and len(wert) > 200):
            raise _Anfragefehler("ANFRAGE", f"Option {schluessel!r}: nur Wahrheitswert, ganze Zahl oder kurzer Text")
        if schluessel == "function_name" and not (isinstance(wert, str) and wert.isidentifier()):
            raise _Anfragefehler("ANFRAGE", "Option 'function_name' muss ein Bezeichner sein")
        if isinstance(wert, str) and schluessel != "function_name" and any(z in wert for z in "\n\r<>\"'\\`"):
            raise _Anfragefehler("ANFRAGE", f"Option {schluessel!r}: Zeilenumbruch, Anführungszeichen und spitze Klammern sind nicht erlaubt")
    try:
        quelltext = compile_bitcode_to(name, bitcode, **optionen)
    except KaizenDecodeError as fehler:
        return _fehler("ZIEL_NICHT_DARSTELLBAR", str(fehler), ziel=name)
    except TypeError as fehler:
        raise _Anfragefehler("ANFRAGE", f"Option passt nicht zum Ziel {name}: {fehler}") from None
    eintrag = next(e for e in zielliste() if e["ziel"] == name)
    if not isinstance(quelltext, str):
        quelltext = json.dumps(quelltext, ensure_ascii=False, default=str)
    return _gut(sha256=hashlib.sha256(bitcode).hexdigest(), quelltext=quelltext, **eintrag,
                quelltext_sha256=hashlib.sha256(quelltext.encode("utf-8")).hexdigest())


# ---------------------------------------------------------------------- 5 isa_beschreiben
@_sicher
def isa_beschreiben(anfrage: dict[str, Any]) -> dict[str, Any]:
    """Der Befehlssatz für Modelle: `form` = `kompakt` (Text für den Kontext eines Modells), `json` (Tabelle),
    `zielmatrix` (Befehl × Ziel) oder `grammatik` (GBNF für grammatikgeführte Ausgabe). Erzeugt aus den Tabellen der ISA, nicht von Hand."""
    from . import isa_text

    form = anfrage.get("form", "kompakt")
    if form == "kompakt":
        return _gut(form=form, text=isa_text.kompakt(), sha256=isa_text.fingerabdruck())
    if form == "json":
        return _gut(form=form, isa=isa_text.tabelle(), sha256=isa_text.fingerabdruck())
    if form == "zielmatrix":
        from .zielmatrix import matrix

        return _gut(form=form, zielmatrix=matrix())
    if form == "grammatik":
        from .fuehrung import grammatik

        text = grammatik()
        return _gut(form=form, text=text, sha256=hashlib.sha256(text.encode("utf-8")).hexdigest())
    raise _Anfragefehler("ANFRAGE", "'form' ist 'kompakt', 'json', 'zielmatrix' oder 'grammatik'")


# ---------------------------------------------------------------------- 6 nächste Befehle
@_sicher
def naechste(anfrage: dict[str, Any]) -> dict[str, Any]:
    """Geführte Erzeugung: zu einem Anfang (`instruktionen` oder `text`, auch leer) die Befehle, die als Nächstes stehen dürfen,
    mit Operandenbreiten, Sprungmarken und offenen Marken; `gesperrt` nennt je Grund die übrigen Befehle, `ende` sagt, ob das
    Programm vollständig ist. Ein schon falscher Anfang kommt als Fehler mit `fehler.reparatur` zurück."""
    from . import fuehrung

    zeilen = _zeilen_aus({"instruktionen": [], **anfrage} if "text" not in anfrage else anfrage, leer_erlaubt=True)
    falsch = [r for r in _reparatur(zeilen) if r["art"] not in fuehrung.NOCH_OFFEN]
    if falsch:
        return _fehler("BEFEHL_UNBEKANNT", falsch[0]["text"], reparatur=falsch)
    return _gut(**fuehrung.naechste(zeilen))


FUNKTIONEN = {"kompilieren": kompilieren, "pruefen": pruefen, "ausfuehren": ausfuehren, "ziel": ziel,
              "isa_beschreiben": isa_beschreiben, "naechste": naechste}

__all__ = ["FEHLERARTEN", "FUNKTIONEN", "VERTRAG", "ausfuehren", "instruktionen_aus", "isa_beschreiben", "kompilieren", "naechste",
           "packen",
           "pruefen", "ziel", "zielliste"]
