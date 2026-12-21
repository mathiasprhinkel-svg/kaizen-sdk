# SPDX-License-Identifier: Apache-2.0
"""KIZ-Werkstatt: KAIZEN-Programme im Auftragston bauen, ausführen, verfolgen, prüfen (ADR-0423).

Owner 2026-09-25: ein Auftragschat zum gezielten Testen und Erstellen von
KIZ-Dateien; direkt in KIZ programmieren, ausführen und debuggen, bevor der
Bedarf entsteht, ins Endformat zu wechseln; auch VCA direkt nutzbar machen
(sinngemäß).

Ein Programm ist sein Bitcode (ADR-0284). Die Werkstatt arbeitet deshalb auf
der Instruktionsfolge (`PUSHI:6 PUSHI:7 MUL OUT HALT`), baut daraus den
Bitcode und macht damit, was der Auftrag sagt. In ein Zielformat (C, Python,
JavaScript, Arduino, HTML) wird erst auf ausdrücklichen Wunsch übersetzt.

Zwei Wege hinein, dieselbe Arbeit:

* `bearbeiten(anfrage)` -- strukturiert, für den Wirt selbst (Werkzeug
  `kaizen.werkstatt`) und Programme;
* `auftrag(text, programm)` -- der Auftragschat im Studio: eine Zeile Text,
  das aktuelle Programm, eine Antwort in Klartext.

Der Auftragschat versteht feste deutsche Befehle und Instruktionsfolgen; er
rät keine Absicht aus freiem Text. Was er nicht versteht, beantwortet er mit
der Befehlsliste.
"""
from __future__ import annotations

import contextvars
import os
import re
import threading
from pathlib import Path
from typing import Any

from .binaries import BUILD_TIMEOUT_S, KaizenBuildAbgebrochen, KaizenBuildError
from .bitcode import (BITCODE_ISA_VERSION, TARGETS, as_isa, bitcode_info, compile_bitcode_to, disassemble_bitcode,
                      pack_bitcode, run_bitcode, unpack_bitcode)
from .codec_v6 import KaizenRuntimeErrorV6, encode_program_v6, program_uses_extensions, run_v6, validate_program_v6
from .container import PART_ISA, pack_container
from .interpreter import KaizenRuntimeError
from .isa import KaizenDecodeError
from .isa_v5 import OPCODES_V5
from .isa_v6 import EXT_OPCODES
from .verifier import verify_bitcode

SCHEMA = "kaizen.werkstatt/1"
#: Obergrenzen, damit ein Auftrag den Kern nicht festhält
MAX_SCHRITTE = 1_000_000
SPUR_MAX = 500
_NAME = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
ZIELE = tuple(z for z in TARGETS if z != "vm")

HILFE = (
    "Instruktionen eingeben, etwa: PUSHI:6 PUSHI:7 MUL OUT HALT -- das baut und führt aus.",
    "                       auch erweiterte Befehle (ITOF, FADD … Gleitkomma, feste Breiten, Heap) laufen, auf der v6-VM",
    "ausführen [Zahlen]  -- das aktuelle Programm mit Eingaben laufen lassen",
    "schritte [Zahlen]   -- Schritt für Schritt: Befehl, Zähler, Stapel (nur Grundbefehle)",
    "prüfen              -- Stapeltiefe, Erreichbarkeit, Sprungziele, Division durch null",
    "zeigen              -- Instruktionen, Bitcode, Größe",
    f"nach <Ziel>         -- übersetzen, erst wenn es gebraucht wird ({', '.join(ZIELE)})",
    "speichern <Name>    -- als .kiz ablegen",
    "exe <Name> [konsole] -- native Windows-EXE bauen (Konsolenrahmen für Programme wie Tic-Tac-Toe)",
    "beispiele           -- Beispielprogramme: Website, Snake, Fänger, Spiel des Lebens, …",
    "beispiel <Name>     -- ein Beispiel laden (und laufen lassen oder im Browser öffnen)",
    "quelle <Name>       -- den Quelltext eines Beispiels zeigen (Assembler oder Python-Teilmenge)",
    "beispiele speichern -- alle Beispiele als .kiz ablegen, dazu .html, .py und .exe",
    "knoten              -- Knoten-Programm und Knoten-Funktionen der Micro-Nodes im KIZ-Format (ADR-0457)",
    "knoten <Name>       -- eine davon laden, etwa knoten adler32 oder knoten knoten",
    "neu                 -- Programm leeren",
)
#: Ziele, die eine ganze Seite liefern -- im Chat ein Link statt des Quelltexts
SEITEN = ("html", "webseite", "spiel", "konsole", "leinwand", "dialog", "seite", "seite_js")   # ADR-0443; C794: seite, seite_js
_DATEI = re.compile(r"^[A-Za-z0-9_-]{1,64}\.(?:kiz|exe|html|py)$")


def packen(instruktionen: list[str]) -> bytes:
    """Instruktionsliste -> Bitcode. C780.1: ein Programm mit erweiterten Befehlen (Gleitkomma, feste Breiten, Heap, Register …)
    trägt den v6-Strom im selben ISA-Container; ohne erweiterte Befehle bleibt der Bitcode bytegleich zu `pack_bitcode`."""
    if program_uses_extensions(instruktionen):
        return pack_container(PART_ISA, BITCODE_ISA_VERSION, encode_program_v6(instruktionen))
    return pack_bitcode(instruktionen)


def erweitert(bitcode: bytes) -> bool:
    """Trägt der Bitcode erweiterte (v6-)Befehle?"""
    return program_uses_extensions(unpack_bitcode(as_isa(bitcode)))


def ausfuehren(bitcode: bytes, *, inputs: list[int] | tuple[int, ...] = (), spur: list[dict[str, Any]] | None = None,
               **kwargs: Any) -> Any:
    """Bitcode ausführen: Grundbefehle über `run_bitcode`, erweiterte über `run_v6` (dort keine Schrittspur)."""
    programm = unpack_bitcode(as_isa(bitcode))
    if program_uses_extensions(programm):
        kwargs.pop("spur_max", None)
        return run_v6(programm, inputs=inputs, **kwargs)
    return run_bitcode(bitcode, inputs=inputs, spur=spur, **kwargs)


def klartext(bitcode: bytes, *, sprache: str = "de") -> list[str]:
    """Klartext zur Kontrolle; für erweiterte Befehle Zeile je Instruktion (die Marken-Form kennt nur die Grundbefehle)."""
    programm = unpack_bitcode(as_isa(bitcode))
    if not program_uses_extensions(programm):
        return disassemble_bitcode(bitcode, sprache=sprache)
    validate_program_v6(programm)
    kopf = ("; KAIZEN bitcode (v6 stream) -- {} instructions, {} bytes" if sprache == "en"
            else "; KAIZEN bitcode (v6-Strom) -- {} Instruktionen, {} Bytes")
    return ([kopf.format(len(programm), len(bitcode))]
            + [f"    {befehl:<16} ; {i:>5}" for i, befehl in enumerate(programm)])


def _bauen(anfrage: dict[str, Any]) -> bytes:
    if "beispiel" in anfrage:
        from .beispiele import beispiel

        return packen(beispiel(str(anfrage["beispiel"])).programm())
    if "instructions" in anfrage:
        roh = anfrage["instructions"]
        if not isinstance(roh, list) or not roh:
            raise ValueError("'instructions' muss eine nicht leere Liste sein")
        return packen([str(i).strip() for i in roh])
    if "bitcode_hex" in anfrage:
        return bytes.fromhex(str(anfrage["bitcode_hex"]))
    raise ValueError("Anfrage braucht 'instructions' (Liste), 'bitcode_hex' oder 'beispiel'")


def _code_felder(fehler: BaseException, phase: str, fehler_ordner: Path | None) -> dict[str, Any]:
    """ADR-0452: Code, Bedeutung und Abhilfe zu einem Werkstattfehler -- wie ein Übersetzer seine Diagnosen
    nummeriert. Tippfehler im Programm sind Hinweise; nur EXE-Bau und Ablage gehen ins Fehlerprotokoll."""
    from .host import aktuell

    return aktuell().fehlercode(fehler, phase, fehler_ordner)


def bearbeiten(anfrage: dict[str, Any], *, ablage: Path | None = None,
               fehler_ordner: Path | None = None) -> dict[str, Any]:
    """Strukturierter Weg. Schlüssel: `instructions` oder `bitcode_hex`, dazu
    `inputs`, `ausfuehren` (Vorgabe ja), `spur`, `pruefen`, `ziel`, `speichern`
    (Name) und `max_steps`. Liefert immer JSON-fähige Daten, nie eine Ausnahme.
    ADR-0452: jeder Fehler trägt `code`, `bedeutung` und `abhilfe`."""
    phase = "bauen"
    try:
        bitcode = _bauen(anfrage)
        info = bitcode_info(bitcode)
        aus: dict[str, Any] = {"schema": SCHEMA, "ok": True, "bitcode_hex": bitcode.hex(),
                               **{k: v for k, v in info.items() if k != "instructions"},
                               "instructions": unpack_bitcode(as_isa(bitcode)),
                               "klartext": klartext(bitcode)}
        eingaben = [int(v) for v in anfrage.get("inputs", []) or []]
        if anfrage.get("ausfuehren", True):
            spur: list[dict[str, Any]] | None = [] if anfrage.get("spur") else None
            try:
                lauf = ausfuehren(bitcode, inputs=eingaben,
                                   max_steps=min(MAX_SCHRITTE, int(anfrage.get("max_steps", MAX_SCHRITTE))),
                                   spur=spur, spur_max=SPUR_MAX)
                aus["lauf"] = {"ok": True, "output": lauf.output, "result": lauf.result, "steps": lauf.steps,
                               "halted": lauf.halted, "stack": lauf.stack[-16:]}
            except (KaizenRuntimeError, KaizenRuntimeErrorV6) as fehler:
                aus["lauf"] = {"ok": False, "fehler": str(fehler), **_code_felder(fehler, "lauf", fehler_ordner)}
            if spur is not None:
                if erweitert(bitcode):
                    aus["spur_hinweis"] = "Schrittspur gibt es nur für Grundbefehle; die v6-VM liefert keine."
                aus["spur"] = spur
                aus["spur_gekappt"] = len(spur) >= SPUR_MAX
        if anfrage.get("pruefen"):
            aus["pruefung"] = verify_bitcode(bitcode).as_dict()
        ziel = anfrage.get("ziel")
        if ziel:
            phase = "ziel"
            if ziel not in ZIELE:
                raise ValueError(f"unbekanntes Ziel {ziel!r}; bekannt: {', '.join(ZIELE)}")
            aus["ziel"] = {"name": ziel, "quelltext": compile_bitcode_to(str(ziel), bitcode)}
        name = anfrage.get("speichern")
        if name:
            phase = "speichern"
            aus["gespeichert"] = str(speichern(bitcode, str(name), ablage))
        exe = anfrage.get("exe")
        if exe:
            phase = "exe"
            aus["exe"] = exe_bauen(bitcode, str(exe), ablage, rahmen=anfrage.get("rahmen"))
        return aus
    except UeberschreibenGesperrt:
        raise
    except (KaizenDecodeError, KaizenRuntimeError, KaizenRuntimeErrorV6, ValueError, OSError, KaizenBuildError) as fehler:
        return {"schema": SCHEMA, "ok": False, "error": f"{type(fehler).__name__}: {fehler}",
                **_code_felder(fehler, phase, fehler_ordner)}


#: ADR-0443: wo ein Beispiel läuft -- dasselbe Programm, je Rahmen andere Ziele
# C175 (Owner 28.09.: 'bei den vca zielformaten fehlt mir exe binary'): EXE auch bei python, text und vm (Einzellauf)
_ZIELE_JE_RAHMEN = {"konsole": ["Browser", "EXE"], "dialog": ["Browser", "EXE", "Python"], "leinwand": ["Browser"],
                    "spiel": ["Browser"], "webseite": ["Browser"], "python": ["Python", "VM", "EXE"],
                    "text": ["VM", "Python", "JavaScript", "C", "EXE"], "vm": ["VM", "Python", "JavaScript", "C", "EXE"]}


#: 0.6.4 (Owner 2026-09-27: 'vca beispiele in kategorien aufteilen und infofenster breiter und reichhaltigere
#: informationen zum beispiel'): Kategorie je Beispiel; neue Beispiele ohne Eintrag ordnet ihr Rahmen ein
KATEGORIEN = ("Rechnen & Algorithmen", "Spiele", "Simulation & Grafik", "Web & Dialoge")
_KATEGORIE = {"fakultaet": 0, "primzahlen": 0, "fizzbuzz": 0, "collatz": 0, "hanoi": 0, "ostern": 0,
              "snake": 1, "faenger": 1, "tictactoe": 1, "zahlenraten": 1, "labyrinth": 1, "ttt_extended": 1,
              "kern_breakout": 1, "tower_defense": 1, "leben": 2, "mandelbrot": 2, "webseite": 3, "formular": 3}
_KATEGORIE_JE_RAHMEN = {"spiel": 1, "konsole": 1, "leinwand": 2, "webseite": 3, "dialog": 3}
#: was der Rahmen mit dem Programm macht, in einem Satz
MODUS = {"vm": "ein Lauf in der VM, das Ergebnis liegt auf dem Stapel", "text": "ein Lauf, Ausgabe als Text",
         "python": "als Python-Skript übersetzt", "konsole": "Runde für Runde mit Tasteneingabe",
         "dialog": "Runde für Runde mit einer Textzeile als Eingabe", "spiel": "Spiel im Browser, Bild für Bild im Takt",
         "leinwand": "Leinwand im Browser: Zeichnen, Maus und Tasten im Takt", "webseite": "erzeugt eine Webseite"}
#: Befehlsgruppen -- woran man sieht, was ein Beispiel vorführt
GRUPPEN = (("Sprünge & Schleifen", {"JMP", "JZ", "JNZ"}), ("Unterprogramme", {"CALL", "RET"}),
           ("Speicher", {"LOAD", "STORE", "LOADI", "STOREI"}), ("Ein-/Ausgabe", {"IN", "OUT"}),
           ("Bitoperationen", {"AND", "OR", "XOR", "SHL", "SHR", "NOT"}), ("Division", {"DIV", "MOD"}),
           ("Vergleiche", {"EQ", "NE", "LT", "LE", "GT", "GE"}), ("Register", {"RALLOC", "RFREE", "RLOAD", "RSTORE"}),
           ("Fehlerbehandlung", {"TRY", "ENDTRY", "THROW"}),
           ("Felder", {"VFADD", "VFMUL", "VFSCALE", "VFSUM", "VFDOT", "VFMATMUL"}))
_liste_zwischen: list[dict[str, Any]] = []
#: 0.6.4 (Owner 2026-09-27: 'Bei den Beispielen fehlt noch ein punkt Zielformat welcher dann bei mehrfachmöglichkeit in
#: einem popup das zielformat auswählen lässt um dessen quellcode anzuzeigen, binardaten wie exe werden als ascii text
#: angezeigt und nicht darüber ausgeführt'): je Rahmen die Zielformate -- (Name, Übersetzer oder Sonderfall, Sprache)
ZIELFORMATE: dict[str, tuple[tuple[str, str, str], ...]] = {
    # C175 (Owner 28.09.: 'bei den vca zielformaten fehlt mir exe binary'): EXE auch ohne Rahmen -- ein Einzellauf über
    # C (`exe_bauen`); die grafischen Arten (spiel, leinwand, webseite) brauchen dafür erst einen Fensterrahmen
    "vm": (("KAIZEN-Assembler", "asm", "kaizen"), ("KIZ (binär)", "kiz", "binaer"), ("Python", "python", "python"),
           ("JavaScript", "javascript", "javascript"), ("C", "c", "c"), ("EXE (binär)", "exe", "binaer")),
    "text": (("KAIZEN-Assembler", "asm", "kaizen"), ("KIZ (binär)", "kiz", "binaer"), ("Python", "python", "python"),
             ("JavaScript", "javascript", "javascript"), ("C", "c", "c"), ("EXE (binär)", "exe", "binaer")),
    "python": (("KAIZEN-Assembler", "asm", "kaizen"), ("KIZ (binär)", "kiz", "binaer"),
               ("Python-Skript", "python_skript", "python"), ("EXE (binär)", "exe", "binaer")),
    "konsole": (("KAIZEN-Assembler", "asm", "kaizen"), ("KIZ (binär)", "kiz", "binaer"), ("Browser (HTML)", "seite", "html"),
                ("C", "konsole_c", "c"), ("EXE (binär)", "exe", "binaer")),
    "dialog": (("KAIZEN-Assembler", "asm", "kaizen"), ("KIZ (binär)", "kiz", "binaer"), ("Browser (HTML)", "seite", "html"),
               ("Python-Skript", "dialog_python", "python"), ("C", "dialog_c", "c"), ("EXE (binär)", "exe", "binaer")),
    "spiel": (("KAIZEN-Assembler", "asm", "kaizen"), ("KIZ (binär)", "kiz", "binaer"), ("Browser (HTML)", "seite", "html")),
    "leinwand": (("KAIZEN-Assembler", "asm", "kaizen"), ("KIZ (binär)", "kiz", "binaer"), ("Browser (HTML)", "seite", "html")),
    "webseite": (("KAIZEN-Assembler", "asm", "kaizen"), ("KIZ (binär)", "kiz", "binaer"), ("Browser (HTML)", "seite", "html")),
}
#: so viel Binärdatei zeigt die Hex/ASCII-Ansicht höchstens
HEX_HOECHSTENS = 256 * 1024


def hex_ascii(daten: bytes, *, hoechstens: int = HEX_HOECHSTENS) -> str:
    """Binärdaten als Text: Versatz, 16 Byte hex, druckbare Zeichen -- zum Ansehen, nie zum Ausführen."""
    zeilen = []
    for ab in range(0, min(len(daten), hoechstens), 16):
        stueck = daten[ab:ab + 16]
        hexteil = " ".join(f"{b:02X}" for b in stueck)
        text = "".join(chr(b) if 32 <= b < 127 else "." for b in stueck)
        zeilen.append(f"{ab:08X}  {hexteil:<47}  {text}")
    if len(daten) > hoechstens:
        zeilen.append(f"... gekürzt: {hoechstens:,} von {len(daten):,} Byte gezeigt".replace(",", "."))
    return "\n".join(zeilen)


def zielformat(name: str, format_name: str, ablage: Path | None = None) -> dict[str, Any]:
    """Ein Beispiel im gewählten Zielformat: Quelltext -- oder bei KIZ und EXE die Bytes als Hex/ASCII-Text."""
    b, titel, weg, sprache, formate = _zielformat_weg(name, format_name, ablage)
    if weg == "quelle":
        # Owner 2026-09-27: 'quelltext zeigt ja nur den vca binärcode in lesbarem quelltext an, das bitte auch
        # übersichtlicher' -- die Quelle, wie sie geschrieben wurde; das Studio hebt sie hervor
        quelle = b.quelle if isinstance(b.quelle, str) else ""
        return {"beispiel": name, "format": titel, "formate": formate, "art": "text",
                "sprache": "python" if b.sprache == "struktur" else "kaizen", "inhalt": quelle.strip("\n")}
    programm = b.programm()
    bitcode = packen(programm)
    aus: dict[str, Any] = {"beispiel": name, "format": titel, "sprache": sprache, "formate": formate}
    if weg == "asm":
        return {**aus, "art": "text", "inhalt": "\n".join(programm), "befehle": len(programm)}
    if weg == "kiz":
        return {**aus, "art": "binaer", "bytes": len(bitcode), "inhalt": hex_ascii(bitcode)}
    if weg == "seite":
        return {**aus, "art": "text", "inhalt": seite(beispiel=name)}
    if weg == "exe":
        if ablage is None:
            raise ValueError("keine Werkstatt-Ablage")
        pfad = ablage / f"{name}.exe"
        if not pfad.is_file():
            # C175: ohne Konsole oder Dialog ein Einzellauf -- Zahlen von der Kommandozeile, Text oder Zahlen aus
            exe_bauen(bitcode, name, ablage, rahmen=b.ziel if b.ziel in ("konsole", "dialog") else "einzellauf")
        daten = pfad.read_bytes()
        from .binaries import binary_format

        return {**aus, "art": "binaer", "bytes": len(daten), "binaerformat": binary_format(daten),
                "inhalt": hex_ascii(daten),
                "hinweis": "angezeigt, nicht ausgeführt -- eine EXE ist Maschinencode, kein Quelltext"}
    return {**aus, "art": "text", "inhalt": str(compile_bitcode_to(weg, bitcode))}


def _kennzahlen(b: Any) -> dict[str, Any]:
    programm = b.programm()
    befehle = {str(z).split(":", 1)[0] for z in programm}
    quelle = b.quelle if isinstance(b.quelle, str) else ""
    return {"befehle": len(programm), "kiz_bytes": len(packen(programm)),
            "quellzeilen": sum(1 for z in quelle.splitlines() if z.strip() and not z.strip().startswith("#")),
            "befehlsarten": len(befehle), "gruppen": [name for name, satz in GRUPPEN if befehle & satz]}


def _holen(name: str, ablage: Path | None = None) -> Any:
    """Ein Werkstatt-Beispiel -- oder ein Eintrag der KAIZEN-Bibliothek (Name mit 'lib_')."""
    from .bibliothek import PRAEFIX, eintrag

    if name.startswith(PRAEFIX) and ablage is not None:
        return eintrag(name, ablage.parent / "bibliothek")
    from .beispiele import beispiel as hole

    return hole(name)


def _bibliotheksquelle(datei: str) -> str:
    """Quelldatei eines Bibliothekseintrags, relativ zum Quellbaum des Wirts (`<paket>/<ordner>/<datei>`, Dienst
    `code_aufgaben`); ohne den Dienst nur der Pfad im Ordner der Funktionen."""
    from .host import dienst

    wurzel = getattr(dienst("code_aufgaben"), "_wurzel", None)
    if not callable(wurzel):
        return datei
    ordner = Path(wurzel())
    return f"{ordner.parent.name}/{ordner.name}/{datei}"


def beispiele_liste(ablage: Path | None = None, *, zustand: dict[str, Any] | None = None, altbestand: bool = False) -> list[dict[str, Any]]:
    """ADR-0443: die Beispiele für das Panel KAIZEN-BEISPIELE (bis 0.6.3 VCA-BEISPIELE) -- Titel, Rahmen, Sprache,
    Ziele und die Seite.
    0.6.4: dazu Kategorie, Modus im Klartext, Eingaben, Takt und Kennzahlen (Befehle, KIZ-Größe, Quellzeilen,
    Befehlsgruppen) -- einmal je Prozess übersetzt (zusammen rund 120 ms).
    `zustand` (Kernfehler 13.11.2026, ZI-099): bekommt unter 'bibliothek' 'OK', 'NICHT_ANGEFRAGT' oder
    'HOSTDIENST_FEHLT' samt Grund -- fehlt dem Wirt der Dienst `code_aufgaben`, bleiben die Werkstatt-Beispiele lieferbar."""
    from .beispiele import BEISPIELE
    from .host import HostFehlt

    if len(_liste_zwischen) != len(BEISPIELE):
        _liste_zwischen[:] = _beispiele_eintraege(BEISPIELE.values())
    aus = [dict(e) for e in _liste_zwischen]
    stand: dict[str, Any] = {"zustand": "NICHT_ANGEFRAGT"}
    if zustand is not None:
        zustand["bibliothek"] = stand
    if ablage is not None:
        # 0.6.4 (Owner: möglichst viele einfache Beispiele aus den eigenen Funktionen als Bibliothek, sinngemäß): geprüfte
        # Programme aus den Funktionen des Wirts (Dienst code_aufgaben), je Bereich eine Kategorie
        from .bibliothek import laden, laden_oder_bauen

        try:
            bibliothek = laden_oder_bauen(ablage.parent / "bibliothek")["eintraege"]
            stand["zustand"] = "OK"
        except HostFehlt as fehler:
            stand.update(zustand="HOSTDIENST_FEHLT", grund=str(fehler))
            # ohne Wirt wird nicht gebaut; mit `altbestand` bleibt ein früher gebauter Index lesbar (KAIZEN-IDE am Ablageordner des Kerns)
            bibliothek = (laden(ablage.parent / "bibliothek") or {}).get("eintraege") if altbestand else None
            if not bibliothek:
                return aus
            stand["altbestand"] = True
        for e in bibliothek:
            aus.append({"name": e.name, "titel": e.titel, "ziel": e.ziel, "beschreibung": e.beschreibung,
                        "sprache": "strukturiert", "ziele": _ZIELE_JE_RAHMEN["text"], "seite": None,
                        "kategorie": f"Bibliothek · {e.bereich}", "modus": MODUS["text"],
                        "zielformate": ["Quelltext"] + [f[0] for f in ZIELFORMATE["text"]],
                        "eingaben": [], "takt_ms": None, "quelle_datei": _bibliotheksquelle(e.datei),
                        "tests": e.tests, **_kennzahlen(e)})
    return aus


def _beispiele_eintraege(beispiele: Any) -> list[dict[str, Any]]:
    aus = []
    for b in beispiele:
        kat = _KATEGORIE.get(b.name, _KATEGORIE_JE_RAHMEN.get(b.ziel, 0))
        aus.append({"name": b.name, "titel": b.titel, "ziel": b.ziel, "beschreibung": b.beschreibung,
                    "sprache": "strukturiert" if b.sprache == "struktur" else "Assembler",
                    "ziele": _ZIELE_JE_RAHMEN.get(b.ziel, ["VM"]),
                    "seite": seite_link(beispiel=b.name) if b.ziel in SEITEN else None,
                    "kategorie": KATEGORIEN[kat], "modus": MODUS.get(b.ziel, b.ziel),
                    "zielformate": ["Quelltext"] + [f[0] for f in ZIELFORMATE.get(b.ziel, ZIELFORMATE["vm"])],
                    "eingaben": list(b.eingaben or ()), "takt_ms": b.takt_ms if b.ziel in ("spiel", "leinwand") else None,
                    **_kennzahlen(b)})
    return aus


def seite_link(*, beispiel: str | None = None, bitcode_hex: str | None = None, ziel: str | None = None) -> str:
    """Adresse der Seite im Kern (`GET /v1/kaizen/seite`), die das Programm im Browser zeigt."""
    if beispiel:
        return f"/v1/kaizen/seite?beispiel={beispiel}"
    return f"/v1/kaizen/seite?ziel={ziel}&bitcode={bitcode_hex}"


def seite(*, beispiel: str | None = None, bitcode_hex: str | None = None, ziel: str | None = None) -> str:
    """Die HTML-Seite zu einem Beispiel oder zu Bitcode -- nur die Seiten-Ziele."""
    if beispiel:
        from .beispiele import beispiel as hole

        b = hole(beispiel)
        ziel = ziel or (b.ziel if b.ziel in SEITEN else "html")
        bitcode = packen(b.programm())
        extra: dict[str, Any] = {"title": b.titel}
        if ziel in ("spiel", "leinwand"):
            extra["takt_ms"] = b.takt_ms
    else:
        if not bitcode_hex:
            raise ValueError("beispiel oder bitcode fehlt")
        bitcode = bytes.fromhex(bitcode_hex)
        extra = {}
    if ziel not in SEITEN:
        raise ValueError(f"kein Seiten-Ziel {ziel!r}; bekannt: {', '.join(SEITEN)}")
    return str(compile_bitcode_to(ziel, bitcode, **extra))


#: Es baut immer nur ein Übersetzer gleichzeitig: gcc/zig rechnen je Bau 2 bis 60 s auf allen Kernen (gemessen 18.10.: Formular 43 bis
#: 58 s), zwei gleichzeitige Bauten derselben oder verschiedener Beispiele ließen den Kern und das Studio stehen.
_EXE_BAU = threading.Lock()
#: laufende Hintergrund-Bauten: Beispielname -> Abbruchzeichen (Studio: Knopf Abbrechen, POST /v1/kaizen/exe-abbrechen)
EXE_ABBRUCH: dict[str, threading.Event] = {}
EXE_JOB = "kiz-exe"


def exe_bauen(bitcode: bytes, name: str, ablage: Path | None, *, rahmen: str | None = None,
              abbruch: threading.Event | None = None) -> dict[str, Any]:
    """ADR-0425: native Windows-EXE über C (gcc/zig). `rahmen='konsole'` legt die Eingabeschleife
    darum (Programme nach dem Konsolenprotokoll), sonst ein einziger Lauf mit Argumenten.
    Nur ein Bau zugleich (`_EXE_BAU`); gebaut wird in eine Hilfsdatei und erst am Ende umbenannt, damit niemand eine halbe EXE liest;
    `abbruch` beendet den Übersetzer samt Kindprozessen (KaizenBuildAbgebrochen)."""
    if ablage is None:
        raise ValueError("keine Ablage für die EXE angegeben")
    if not _NAME.match(name):
        raise ValueError("Name nur aus Buchstaben, Ziffern, - und _ (höchstens 64 Zeichen)")
    if rahmen not in (None, "", "konsole", "dialog", "einzellauf"):
        raise ValueError(f"unbekannter Rahmen {rahmen!r}; bekannt: konsole, dialog, einzellauf")
    from .binaries import build_binary

    ziel = ablage / f"{name}.exe"
    _ueberschreiben_pruefen(ziel)
    while not _EXE_BAU.acquire(timeout=0.5):
        if abbruch is not None and abbruch.is_set():
            raise KaizenBuildAbgebrochen("Bau abgebrochen, bevor er an der Reihe war")
    try:
        ablage.mkdir(parents=True, exist_ok=True)
        hilfe = ablage / f".{name}.bau.exe"
        try:
            ergebnis = build_binary(bitcode, hilfe, target="windows", rahmen=rahmen or None, abbruch=abbruch)
            os.replace(ergebnis["out"], ziel)
        finally:
            for rest in (hilfe, hilfe.with_suffix(".exe")):
                try:
                    if rest != ziel:
                        rest.unlink(missing_ok=True)
                except OSError:
                    pass
    finally:
        _EXE_BAU.release()
    return {"datei": str(ziel), "bytes": ergebnis["bytes"], "format": ergebnis["format"],
            "rahmen": rahmen or "einzellauf", "link": f"/v1/kaizen/datei?name={name}.exe"}


def _zielformat_weg(name: str, format_name: str, ablage: Path | None) -> tuple[Any, str, str, str, list[str]]:
    b = _holen(name, ablage)
    formate = (("Quelltext", "quelle", "quelle"),) + ZIELFORMATE.get(b.ziel, ZIELFORMATE["vm"])
    treffer = next((f for f in formate if f[0] == format_name), None)
    if treffer is None:
        raise ValueError(f"Zielformat {format_name!r} gibt es für {name} nicht; möglich: "
                         + ", ".join(f[0] for f in formate))
    return b, treffer[0], treffer[1], treffer[2], [f[0] for f in formate]


def exe_fehlt(name: str, format_name: str, ablage: Path | None) -> bool:
    """Wahr, wenn das Zielformat die EXE ist und sie noch nicht gebaut wurde -- dann darf der Aufrufer nicht darauf warten (Bau 2 bis
    60 s), sondern startet `exe_job_starten` und fragt den Lauf ab. Unbekanntes Beispiel oder Format: ValueError wie `zielformat`."""
    _b, _titel, weg, _sprache, _formate = _zielformat_weg(name, format_name, ablage)
    return weg == "exe" and ablage is not None and not (ablage / f"{name}.exe").is_file()


def exe_job_starten(jobs: Any, name: str, ablage: Path) -> dict[str, Any]:
    """Den EXE-Bau als Hintergrundlauf in der UDiSCo-Job-Registry (Art `kiz-exe`, GET /v1/udisco/jobs?id=): kehrt sofort zurück. Dasselbe
    Beispiel läuft nur einmal (Doppelklick: UDiSCoJobLaeuftSchon mit der Kennung des laufenden Laufs). Abbrechbar über `exe_abbrechen`."""
    b = _holen(name, ablage)
    rahmen = b.ziel if b.ziel in ("konsole", "dialog") else "einzellauf"
    bitcode = packen(b.programm())
    abbruch = threading.Event()

    def vorbereiten() -> dict[str, Any]:
        EXE_ABBRUCH[name] = abbruch
        return {"beispiel": name, "rahmen": rahmen, "zeitgrenze_s": BUILD_TIMEOUT_S}

    def bauen(_plan: dict[str, Any]) -> dict[str, Any]:
        try:
            return {"abgebrochen": False, **exe_bauen(bitcode, name, ablage, rahmen=rahmen, abbruch=abbruch)}
        except KaizenBuildAbgebrochen as fehler:
            return {"abgebrochen": True, "hinweis": str(fehler)}
        finally:
            EXE_ABBRUCH.pop(name, None)

    return jobs.start_operation(EXE_JOB, name, vorbereiten, bauen)


def exe_abbrechen(name: str) -> bool:
    """Den laufenden Hintergrund-Bau dieses Beispiels abbrechen; wahr, wenn einer lief."""
    abbruch = EXE_ABBRUCH.get(name)
    if abbruch is None:
        return False
    abbruch.set()
    return True


def datei(name: str, ablage: Path) -> Path:
    """Eine gespeicherte .kiz oder gebaute .exe der Werkstatt -- nur einfache Namen, nur aus der Ablage."""
    if not _DATEI.match(name or ""):
        raise ValueError("nur <Name>.kiz, .exe, .html oder .py aus der Werkstatt")
    pfad = ablage / name
    if not pfad.is_file():
        raise ValueError(f"{name} gibt es in der Werkstatt nicht")
    return pfad


def beispiele_schreiben(ablage: Path, *, exe: bool = True) -> list[dict[str, Any]]:
    """ADR-0425 (Owner 2026-09-25: 'alles als kiz file bitte'): jedes Beispiel als `<name>.kiz`, dazu
    die Datei, als die es läuft -- `.html` (Website, Spiele, Konsole im Browser), `.py` (Python-Skript),
    `.exe` (Konsole nativ, wenn ein Übersetzer da ist)."""
    from .beispiele import BEISPIELE

    ablage.mkdir(parents=True, exist_ok=True)
    aus: list[dict[str, Any]] = []
    for b in BEISPIELE.values():
        bitcode = packen(b.programm())
        dateien = [speichern(bitcode, b.name, ablage).name]
        if b.ziel in SEITEN:
            (ablage / f"{b.name}.html").write_text(seite(beispiel=b.name), encoding="utf-8")
            dateien.append(f"{b.name}.html")
        if b.ziel == "python":
            (ablage / f"{b.name}.py").write_text(str(compile_bitcode_to("python_skript", bitcode)), encoding="utf-8")
            dateien.append(f"{b.name}.py")
        if b.ziel == "dialog":
            # ADR-0443: dasselbe Programm auch als Python-Skript im Terminal
            (ablage / f"{b.name}.py").write_text(str(compile_bitcode_to("dialog_python", bitcode)), encoding="utf-8")
            dateien.append(f"{b.name}.py")
        if b.ziel in ("konsole", "dialog") and exe:
            try:
                exe_bauen(bitcode, b.name, ablage, rahmen=b.ziel)
                dateien.append(f"{b.name}.exe")
            except KaizenBuildError as fehler:
                dateien.append(f"(keine EXE: {str(fehler)[:80]})")
        aus.append({"name": b.name, "titel": b.titel, "dateien": dateien})
    return aus


def _rahmen_fuer(programm: list[str]) -> str | None:
    """Ist das Programm ein Beispiel mit Konsolenprotokoll, braucht die EXE den Konsolenrahmen."""
    from .beispiele import BEISPIELE

    for b in BEISPIELE.values():
        if b.ziel in ("konsole", "dialog") and b.programm() == programm:
            return b.ziel
    return None


#: QA 22:06 (P3.1), 22:07: ob dieser Aufruf vorhandene Dateien der Ablage überschreiben darf. Der Kern setzt
#: es je Anfrage ohne gültiges Owner-Token auf False (Neuanlage frei, Überschreiben Kriterium 1); Befehlszeile und
#: Werkzeugweg behalten die Vorgabe True
UEBERSCHREIBEN: contextvars.ContextVar[bool] = contextvars.ContextVar("werkstatt_ueberschreiben", default=True)


class UeberschreibenGesperrt(PermissionError):
    """Eigene Klasse: bearbeiten() gibt sie weiter (Kern: 403), statt sie wie andere OSError als Fehlertext zu melden."""


def _ueberschreiben_pruefen(ziel: Path) -> None:
    if ziel.exists() and not UEBERSCHREIBEN.get():
        raise UeberschreibenGesperrt(f"{ziel.name} gibt es schon -- überschreiben nur mit Owner-Token (neuer Name ist frei)")


def speichern(bitcode: bytes, name: str, ablage: Path | None) -> Path:
    """Als `<ablage>/<name>.kiz`. Nur einfache Namen -- kein Pfad, kein Ausbruch."""
    if ablage is None:
        raise ValueError("keine Ablage für .kiz-Dateien angegeben")
    if not _NAME.match(name):
        raise ValueError("Name nur aus Buchstaben, Ziffern, - und _ (höchstens 64 Zeichen)")
    ablage.mkdir(parents=True, exist_ok=True)
    ziel = ablage / f"{name}.kiz"
    _ueberschreiben_pruefen(ziel)
    ziel.write_bytes(bitcode)
    return ziel


_BEFEHL = {name for name in OPCODES_V5} | set(EXT_OPCODES)
_ZAHL = re.compile(r"-?\d+")


def _instruktionen(text: str) -> list[str] | None:
    """Eine Instruktionsfolge (Leerzeichen, Komma, Semikolon, Zeilen), sonst None."""
    teile = [t for t in re.split(r"[\s,;]+", text.strip()) if t]
    if not teile:
        return None
    if all(t.split(":", 1)[0].upper() in _BEFEHL for t in teile):
        return [t.split(":", 1)[0].upper() + (":" + t.split(":", 1)[1] if ":" in t else "") for t in teile]
    return None


def auftrag(text: str, programm: list[str] | None = None, *, ablage: Path | None = None,
            fehler_ordner: Path | None = None) -> dict[str, Any]:
    """Auftragschat: eine Zeile, das aktuelle Programm -> Antwort (Zeilen), neues Programm, Details.
    ADR-0452: Fehlerzeilen tragen Code und 'Was tun'; EXE- und Ablagefehler gehen ins Fehlerprotokoll."""
    programm = [str(i) for i in (programm or [])]
    roh = (text or "").strip()
    wort, _, rest = roh.partition(" ")
    befehl = wort.lower().replace("ue", "ü")
    zahlen = [int(z) for z in _ZAHL.findall(rest)]

    def antwort(zeilen: list[str], neu: list[str] | None = None, **mehr: Any) -> dict[str, Any]:
        return {"schema": SCHEMA, "antwort": zeilen, "programm": programm if neu is None else neu, **mehr}

    folge = _instruktionen(roh)
    if folge is not None:
        ergebnis = bearbeiten({"instructions": folge})
        return antwort(_zusammenfassung(ergebnis), folge if ergebnis["ok"] else programm, details=ergebnis)
    if befehl in ("hilfe", "?", "help"):
        return antwort(list(HILFE))
    if befehl == "beispiele" and rest.strip().lower() == "speichern":
        if ablage is None:
            return antwort(["Keine Ablage für Dateien angegeben."])
        liste = beispiele_schreiben(ablage)
        links = [{"text": f"⬇ {d}", "href": f"/v1/kaizen/datei?name={d}", "download": True}
                 for e in liste for d in e["dateien"] if d.endswith((".exe", ".py"))]
        return antwort([f"Abgelegt in {ablage}:"] + [f"{e['name']:<12} {', '.join(e['dateien'])}" for e in liste],
                       links=links)
    if befehl == "beispiele":
        from .beispiele import BEISPIELE

        links = [{"text": f"▶ {b.titel} öffnen", "href": seite_link(beispiel=b.name)}
                 for b in BEISPIELE.values() if b.ziel in SEITEN]
        return antwort([f"{b.name:<14} {b.titel} ({b.ziel}): {b.beschreibung}" for b in BEISPIELE.values()]
                       + ["Laden mit: beispiel <Name>"], links=links)
    if befehl == "beispiel":
        from .beispiele import beispiel as hole

        try:
            b = hole(rest.strip().lower())
        except ValueError as fehler:
            return antwort([str(fehler)])
        neu = b.programm()
        if b.ziel in SEITEN:
            ergebnis = bearbeiten({"instructions": neu, "ausfuehren": False})
            extra = [f"Als native EXE: exe {b.name}"] if b.ziel in ("konsole", "dialog") else []
            if b.sprache == "struktur":
                extra.append(f"Strukturierter Quelltext: quelle {b.name}")
            return antwort([f"{b.titel} geladen: {b.beschreibung}"] + _zusammenfassung(ergebnis)
                           + [f"Läuft als {b.ziel} im Browser -- der Link darunter öffnet es."] + extra, neu,
                           details=ergebnis, links=[{"text": f"▶ {b.titel} öffnen", "href": seite_link(beispiel=b.name)}])
        ergebnis = bearbeiten({"instructions": neu, "inputs": list(b.eingaben)})
        return antwort([f"{b.titel} geladen: {b.beschreibung}",
                        f"Eingaben {list(b.eingaben)} -- mit 'ausführen <Zahlen>' andere."]
                       + _zusammenfassung(ergebnis), neu, details=ergebnis)
    if wort.lower() == "quelle":               # nicht über `befehl` -- dort wird ue zu ü (quelle -> qülle)
        # ADR-0443: der strukturierte Quelltext eines Beispiels (Python-Teilmenge), aus dem der Bitcode entsteht
        from .beispiele import beispiel as hole

        try:
            b = hole(rest.strip().lower())
        except ValueError as fehler:
            return antwort([str(fehler)])
        if b.sprache != "struktur":
            # Owner 2026-09-27: 'warum kann man bei den assembler beispielen kein quelltext ansehen'
            return antwort([f"{b.titel} -- KAIZEN-Assembler, übersetzt nach {len(b.programm())} Instruktionen:"]
                           + b.quelle.strip("\n").splitlines())
        return antwort([f"{b.titel} -- strukturiertes KAIZEN, übersetzt nach {len(b.programm())} Instruktionen:"]
                       + b.quelle.strip("\n").splitlines())
    if befehl == "knoten":
        # ADR-0457: was jeder Micro-Node als .kiz mitbringt -- ansehen, laden, ausführen, übersetzen wie jedes Programm
        from .host import dienst

        knoten_kiz = dienst("knoten_kiz")
        if knoten_kiz is None:
            return antwort(["Die Knoten-KIZ gehören dem Wirt und fehlen in dieser Installation."])
        name = rest.strip().lower()
        if not name:
            stand = knoten_kiz.pruefen()
            zeilen = [f"{e['name']:<15} {e['bytes']:>4} B  {e['sha256'][:12]}  {e['titel']}"
                      + (f" -- Parameter: {', '.join(e['parameter'])}" if e["parameter"] else "")
                      for e in knoten_kiz.liste()]
            return antwort(["Micro-Nodes im KIZ-Format: das Knoten-Programm und die Knoten-Funktionen, die jeder "
                            "Knoten mitbringt."] + zeilen
                           + [f"Gleichstand mit den Quellen: {stand['verdict']}",
                              "Laden mit: knoten <Name>. Eingabe einer Funktion: Parameter, Länge, Bytes."])
        try:
            neu = unpack_bitcode(as_isa(knoten_kiz.bitcode_laden(name)))
        except (KeyError, ValueError, OSError) as fehler:
            text = str(fehler.args[0]) if isinstance(fehler, KeyError) and fehler.args else str(fehler)
            return antwort([text, "knoten zeigt die Liste."])
        ergebnis = bearbeiten({"instructions": neu, "ausfuehren": False})
        if name == knoten_kiz.PROGRAMM:
            beispiel = "ausführen 4 3 0 5 469 3 0 5 468 -- Frage 4: ist 0.5.469 neuer als 0.5.468? Antwort 1"
        else:
            # die Probe aus der echten Eingabeform: Parameter, Länge, Bytes -- und was die Funktion daraus macht
            daten = bytes([1, 2, 1, 2, 3, 4, 5, 6])
            werte = {"block": 4, "lag": 1, "wortbreite": 4, "n": 1}
            eigene = knoten_kiz.FUNKTIONEN[name].get("probe")   # ZEN-116 K3: Bildmaße bringen ihre Probe mit
            if eigene:
                daten, param = bytes(eigene["daten"]), list(eigene["parameter"])
            else:
                param = [1, 2] if name == "muster" else [werte[p] for p in knoten_kiz.FUNKTIONEN[name]["parameter"]]
            probe = knoten_kiz.eingaben(name, daten, param)
            beispiel = (f"ausführen {' '.join(map(str, probe))} -- {knoten_kiz.FUNKTIONEN[name]['titel']}, "
                        f"ergibt {knoten_kiz.funktion(name, daten, param)[:12]}")
        return antwort([f"{name}.kiz geladen (so, wie es auf jedem Knoten liegt)."] + _zusammenfassung(ergebnis)
                       + [f"Probe: {beispiel}"], neu, details=ergebnis)
    if befehl == "neu":
        return antwort(["Programm geleert."], [])
    if not programm:
        return antwort(["Noch kein Programm. Instruktionen eingeben, etwa: PUSHI:6 PUSHI:7 MUL OUT HALT",
                        "hilfe zeigt alle Befehle."])
    if befehl in ("ausführen", "run", "los"):
        ergebnis = bearbeiten({"instructions": programm, "inputs": zahlen})
        return antwort(_zusammenfassung(ergebnis), details=ergebnis)
    if befehl in ("schritte", "debug", "spur"):
        ergebnis = bearbeiten({"instructions": programm, "inputs": zahlen, "spur": True})
        zeilen = _zusammenfassung(ergebnis)
        for s in ergebnis.get("spur", [])[:40]:
            zeilen.append(f"#{s['schritt']:>3}  pc {s['pc']:>3}  {s['befehl']:<12} Stapel {s['stapel']}")
        if len(ergebnis.get("spur", [])) > 40:
            zeilen.append(f"… {len(ergebnis['spur']) - 40} weitere Schritte in den Details")
        return antwort(zeilen, details=ergebnis)
    if befehl == "prüfen":
        ergebnis = bearbeiten({"instructions": programm, "ausfuehren": False, "pruefen": True})
        if not ergebnis["ok"]:
            return antwort(_fehlerzeilen(ergebnis), details=ergebnis)
        p = ergebnis["pruefung"]
        zeilen = ["Prüfung bestanden." if p["ok"] else "Prüfung mit Befunden:"]
        zeilen += [f"- {'ok' if f['ok'] else 'FEHLER'} {f['check']}: {f['detail']}"
                   + (f" (bei {f['at']})" if "at" in f else "") for f in p["findings"]]
        return antwort(zeilen, details=ergebnis)
    if befehl == "zeigen":
        ergebnis = bearbeiten({"instructions": programm, "ausfuehren": False})
        if not ergebnis["ok"]:
            return antwort(_fehlerzeilen(ergebnis), details=ergebnis)
        return antwort(ergebnis["klartext"] + [f"Bitcode {ergebnis['bitcode_hex']}"], details=ergebnis)
    if befehl == "nach":
        ziel = rest.strip().lower()
        ergebnis = bearbeiten({"instructions": programm, "ausfuehren": False, "ziel": ziel})
        if not ergebnis["ok"]:
            return antwort(_fehlerzeilen(ergebnis), details=ergebnis)
        if ziel in SEITEN:
            laenge = len(str(ergebnis["ziel"]["quelltext"]))
            return antwort([f"Seite erzeugt ({ziel}, {laenge} Zeichen) -- der Link darunter öffnet sie."],
                           details=ergebnis, links=[{"text": f"▶ als {ziel} öffnen",
                                                     "href": seite_link(bitcode_hex=ergebnis["bitcode_hex"], ziel=ziel)}])
        quelltext = ergebnis["ziel"]["quelltext"]
        return antwort([f"Übersetzt nach {ziel}:"] + str(quelltext).splitlines(), details=ergebnis)
    if befehl == "exe":
        teile = rest.split()
        name = teile[0] if teile else ""
        rahmen = teile[1].lower() if len(teile) > 1 else _rahmen_fuer(programm)
        ergebnis = bearbeiten({"instructions": programm, "ausfuehren": False, "exe": name, "rahmen": rahmen},
                              ablage=ablage, fehler_ordner=fehler_ordner)
        if not ergebnis["ok"]:
            return antwort(_fehlerzeilen(ergebnis), details=ergebnis)
        e = ergebnis["exe"]
        return antwort([f"EXE gebaut ({e['rahmen']}): {e['datei']}", f"{e['bytes']} Byte, {e['format']}.",
                        "Doppelklick startet sie; der Link darunter lädt sie herunter."], details=ergebnis,
                       links=[{"text": f"⬇ {name}.exe herunterladen", "href": e["link"], "download": True}])
    if befehl == "speichern":
        ergebnis = bearbeiten({"instructions": programm, "ausfuehren": False, "speichern": rest.strip()}, ablage=ablage,
                              fehler_ordner=fehler_ordner)
        if not ergebnis["ok"]:
            return antwort(_fehlerzeilen(ergebnis), details=ergebnis)
        return antwort([f"Gespeichert: {ergebnis['gespeichert']}"], details=ergebnis)
    return antwort([f"Nicht verstanden: {roh!r}"] + list(HILFE))


def _fehlerzeilen(ergebnis: dict[str, Any]) -> list[str]:
    """ADR-0452: die Fehlermeldung mit Code vorn und darunter, was zu tun ist."""
    zeilen = [f"{ergebnis['code']} {ergebnis['bedeutung']}: {ergebnis.get('error') or ergebnis.get('fehler')}"
              if ergebnis.get("code") else str(ergebnis.get("error") or ergebnis.get("fehler") or "Fehler")]
    if ergebnis.get("abhilfe"):
        zeilen.append(f"Was tun: {ergebnis['abhilfe']}")
    return zeilen


def _zusammenfassung(ergebnis: dict[str, Any]) -> list[str]:
    if not ergebnis.get("ok"):
        return _fehlerzeilen(ergebnis)
    zeilen = [f"Gebaut: {len(ergebnis['instructions'])} Instruktionen, {len(ergebnis['bitcode_hex']) // 2} Byte Bitcode."]
    lauf = ergebnis.get("lauf")
    if lauf:
        if lauf["ok"]:
            ausgabe = lauf["output"]
            text = _als_text(ausgabe)
            zeilen.append(f"Ausgabe {ausgabe if text is None else f'{len(ausgabe)} Zeichen'}, Ergebnis "
                          f"{lauf['result']}, {lauf['steps']} Schritte" + ("" if lauf["halted"] else ", ohne HALT beendet"))
            if text is not None:
                teile = text.split("\n")
                zeilen += ["Text: " + t for t in teile[:12]] + ([f"… {len(teile) - 12} weitere Zeilen"]
                                                                 if len(teile) > 12 else [])
        else:
            zeilen += ["Laufzeitfehler " + z if i == 0 else z for i, z in enumerate(_fehlerzeilen(lauf))]
    return zeilen


def _als_text(ausgabe: list[int]) -> str | None:
    """Sind alle Ausgaben druckbare Zeichen (dazu Zeilenumbruch und Tab), als Text -- sonst None."""
    if len(ausgabe) < 2 or not all(isinstance(c, int) and (c in (9, 10, 13) or 32 <= c <= 0x10FFFF) for c in ausgabe):
        return None
    return "".join(chr(c) for c in ausgabe)


__all__ = ["HILFE", "SCHEMA", "SEITEN", "ZIELE", "auftrag", "bearbeiten", "beispiele_liste", "beispiele_schreiben", "datei",
           "exe_bauen", "seite", "seite_link", "speichern"]
