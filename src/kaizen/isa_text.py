# SPDX-License-Identifier: Apache-2.0
"""Die ISA für Modelle beschrieben -- erzeugt aus den Tabellen, nicht von Hand.

Quellen: `isa_v5.OPCODES_V5`/`OPERAND_FIELDS_V5` (Präfixcodes, Operandenfelder), `isa_v6.EXT_OPCODES`/`EXT_PREFIX`/
`EXT_STACK_EFFECT` (Escape-Erweiterung), `verifier.BASE_STACK_EFFECT` (Stapelwirkung), `bitcode._EXPLAIN` (Kurzbedeutung),
`container` (Kopf), `interpreter_v5`/`codec_v6` (Grenzen der VM). Die Beispiele werden beim Erzeugen wirklich gepackt und
auf der VM ausgeführt; im Text stehen deren Bytes und Ausgaben.

`kompakt()` ist der Text für den Kontext eines Modells, `tabelle()` dieselben Angaben als Daten, `fingerabdruck()` ändert
sich genau dann, wenn sich eine dieser Tabellen ändert.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

from .bitcode import BITCODE_ISA_VERSION, _EXPLAIN, _EXPLAIN_EN
from .codec_v6 import HEAP_BASE, HEAP_TOP
from .container import HEADER_BYTES, MAGIC, PART_ISA, SUFFIX
from .interpreter_v5 import DEFAULT_MAX_CALL_DEPTH, DEFAULT_MEMORY_CELLS
from .isa_v5 import MAX_PROGRAM_LENGTH_V5, OPCODES_V5, OPERAND_FIELDS_V5, SPRUNGBEFEHLE, kraft_sum
from .isa_v6 import EXT_OPCODES, EXT_OPERAND_BITS, EXT_OPERAND_FIELDS, EXT_PREFIX, EXT_STACK_EFFECT
from .semantik import WORT_BITS
from .verifier import BASE_STACK_EFFECT

#: die erweiterten Befehle sind in `isa_v6.EXT_OPCODES` nach dem oberen Halbbyte ihres Codes gruppiert (0x00-0x0F, 0x10-0x1F …)
EXT_GRUPPEN = {0x0: "Stapel und Aufrufe (erweitert)", 0x1: "Ganzzahl (erweitert, 64 Bit)", 0x2: "Gleitkomma (double)",
               0x3: "Heap und Speicherblöcke", 0x4: "Byte-Zugriff", 0x5: "Feste Breiten (32/64 Bit)",
               0x6: "Gleitkomma einfacher Genauigkeit (f32)", 0x7: "Datenparallel (Thread, Feld, Eingaben)",
               0x8: "Wirt (Fremdfunktionen, Katalog kaizen.fremd/1)", 0x9: "Ausnahmen (Fehler fangen)",
               0xA: "Felder aus double im Speicher"}

#: Bedeutung der Grundbefehle mit Operand (die übrigen stehen in `bitcode._EXPLAIN`)
_MIT_OPERAND = {
    "PUSHI": "Konstante n auf den Stapel", "LOAD": "Speicher[n] auf den Stapel", "STORE": "Top nach Speicher[n]",
    "JMP": "springe zu Instruktion n", "JZ": "springe zu n, wenn Top == 0", "JNZ": "springe zu n, wenn Top != 0",
    "CALL": "Unterprogramm bei n aufrufen", "RALLOC": "Register r mit Breitencode w belegen", "RFREE": "Register r freigeben",
    "RLOAD": "Register r in Sicht w auf den Stapel", "RSTORE": "Top in Register r mit Sicht w",
}

#: dieselben Gruppen und Bedeutungen auf Englisch (`kompakt("en")`, Kommandozeile `kaizen isa --compact`)
EXT_GRUPPEN_EN = {0x0: "stack and calls (extended)", 0x1: "integer (extended, 64 bit)", 0x2: "floating point (double)",
                  0x3: "heap and memory blocks", 0x4: "byte access", 0x5: "fixed widths (32/64 bit)",
                  0x6: "single-precision floating point (f32)", 0x7: "data parallel (thread, field, inputs)",
                  0x8: "host (foreign functions, catalogue kaizen.fremd/1)", 0x9: "exceptions (catch errors)",
                  0xA: "arrays of double in memory"}
_MIT_OPERAND_EN = {
    "PUSHI": "push constant n", "LOAD": "push memory[n]", "STORE": "top to memory[n]",
    "JMP": "jump to instruction n", "JZ": "jump to n if top == 0", "JNZ": "jump to n if top != 0",
    "CALL": "call subroutine at n", "RALLOC": "allocate register r with width code w", "RFREE": "free register r",
    "RLOAD": "push register r in view w", "RSTORE": "top to register r with view w",
}
#: Titel der Beispiele auf Englisch, in der Reihenfolge von `BEISPIELE`
BEISPIEL_TITEL_EN = ("print 6 times 7", "add two inputs", "count down from n to 1 (loop with label)",
                     "subroutine: square of the input", "memory cell as variable: sum 1..n",
                     "extended instruction (escape): maximum of two inputs",
                     "sum of all inputs, however many (INCNT = number of inputs, INAT = input at a position)",
                     "catch an error: print the quotient, or 0 on division by zero")

#: Beispiele: Titel, Instruktionen (mit Marken), Eingaben. Gepackt und ausgeführt wird beim Erzeugen.
BEISPIELE: tuple[tuple[str, tuple[str, ...], tuple[int, ...]], ...] = (
    ("6 mal 7 ausgeben", ("PUSHI:6", "PUSHI:7", "MUL", "OUT", "HALT"), ()),
    ("zwei Eingaben addieren", ("IN", "IN", "ADD", "OUT", "HALT"), (20, 22)),
    ("von n herunter bis 1 zählen (Schleife mit Marke)",
     ("IN", "schleife:", "DUP", "OUT", "PUSHI:1", "SUB", "DUP", "JNZ:@schleife", "HALT"), (3,)),
    ("Unterprogramm: Quadrat der Eingabe",
     ("IN", "CALL:@quadrat", "OUT", "HALT", "quadrat:", "DUP", "MUL", "RET"), (9,)),
    ("Speicherzelle als Variable: Summe 1..n",
     ("IN", "STORE:10", "PUSHI:0", "STORE:11", "weiter:", "LOAD:10", "JZ:@fertig", "LOAD:11", "LOAD:10", "ADD", "STORE:11",
      "LOAD:10", "PUSHI:1", "SUB", "STORE:10", "JMP:@weiter", "fertig:", "LOAD:11", "OUT", "HALT"), (10,)),
    ("erweiterter Befehl (Escape): Maximum zweier Eingaben", ("IN", "IN", "MAX", "OUT", "HALT"), (3, 8)),
    ("Summe aller Eingaben, gleich wie viele (INCNT = Zahl der Eingaben, INAT = Eingabe an einer Stelle)",
     ("PUSHI:0", "STORE:10", "PUSHI:0", "STORE:11", "weiter:", "LOAD:11", "INCNT", "LT", "JZ:@fertig", "LOAD:11", "INAT",
      "LOAD:10", "ADD", "STORE:10", "LOAD:11", "PUSHI:1", "ADD", "STORE:11", "JMP:@weiter", "fertig:", "LOAD:10", "OUT",
      "HALT"), (4, 8, 15, 16, 23, 42)),
    ("Fehler fangen: Quotient, bei Division durch null 0 ausgeben",
     ("TRY:@fehler", "IN", "IN", "DIV", "ENDTRY", "JMP:@ende", "fehler:", "POP", "PUSHI:0", "ende:", "OUT", "HALT"), (7, 0)),
)


def _wirkung(name: str) -> tuple[int, int] | None:
    return BASE_STACK_EFFECT.get(name) or EXT_STACK_EFFECT.get(name)


def tabelle(sprache: str = "de") -> dict[str, Any]:
    """Die ISA als Daten: Grundbefehle, erweiterte Befehle, Kodierung, Grenzen, Beispiele; die Textwerte deutsch (Vorgabe,
    Vertrag kaizen.ki/1) oder englisch."""
    if sprache == "en":
        t = tabelle()
        t["container"]["pruefsumme"] = "CRC32 of the payload, 4 bytes, most significant first"
        t["bitstrom"]["reihenfolge"] = "most significant bit first, padded with zero bits to a byte at the end"
        for b in t["grundbefehle"]:
            b["bedeutung"] = _MIT_OPERAND_EN.get(b["name"]) or _EXPLAIN_EN.get(b["name"], "")
        for b in t["erweitert"]:
            b["gruppe"] = EXT_GRUPPEN_EN.get(b["nummer"] >> 4, "other")
        for titel, b in zip(BEISPIEL_TITEL_EN, t["beispiele"], strict=True):
            b["titel"] = titel
        return t
    from .ki import VERTRAG, packen
    from .codec_v6 import program_uses_extensions, run_v6
    from .interpreter_v5 import run_v5
    from .isa_v5 import assemble_v5

    grund = []
    for name, code in OPCODES_V5.items():
        wirkung = _wirkung(name)
        grund.append({"name": name, "code": code, "bits": len(code), "operanden_bits": list(OPERAND_FIELDS_V5.get(name, ())),
                      "nimmt": wirkung[0] if wirkung else None, "gibt": wirkung[1] if wirkung else None,
                      "bedeutung": _MIT_OPERAND.get(name) or _EXPLAIN.get(name, ""),
                      "sprung": name in SPRUNGBEFEHLE})
    erweitert = []
    for name, nummer in sorted(EXT_OPCODES.items(), key=lambda paar: paar[1]):
        wirkung = EXT_STACK_EFFECT[name]
        erweitert.append({"name": name, "nummer": nummer, "code": EXT_PREFIX + format(nummer, f"0{EXT_OPERAND_BITS}b"),
                          "bits": len(EXT_PREFIX) + EXT_OPERAND_BITS,
                          "operanden_bits": list(EXT_OPERAND_FIELDS.get(name, ())), "sprung": name in SPRUNGBEFEHLE, "nimmt": wirkung[0], "gibt": wirkung[1],
                          "gruppe": EXT_GRUPPEN.get(nummer >> 4, "weitere")})
    beispiele = []
    for titel, zeilen, eingaben in BEISPIELE:
        programm = assemble_v5(list(zeilen))
        bitcode = packen(programm)
        lauf = (run_v6 if program_uses_extensions(programm) else run_v5)(programm, inputs=list(eingaben))
        beispiele.append({"titel": titel, "instruktionen": list(zeilen), "eingaben": list(eingaben),
                          "bitcode_hex": bitcode.hex(), "ausgabe": list(lauf.output), "schritte": lauf.steps})
    return {
        "vertrag": VERTRAG, "isa_version": BITCODE_ISA_VERSION, "dateiendung": SUFFIX,
        "container": {"kopf_bytes": HEADER_BYTES, "magic": MAGIC, "teil_isa": PART_ISA, "version": BITCODE_ISA_VERSION,
                      "pruefsumme": "CRC32 des Nutzteils, 4 Bytes, höchstwertiges zuerst"},
        "bitstrom": {"instruktionszahl_bits": 16, "reihenfolge": "höchstwertiges Bit zuerst, am Ende mit Nullbits auf ein Byte gefüllt",
                     "escape": EXT_PREFIX, "escape_nummer_bits": EXT_OPERAND_BITS},
        "kraft_summe": round(kraft_sum(OPCODES_V5), 4),
        "grenzen": {"instruktionen_hoechstens": MAX_PROGRAM_LENGTH_V5, "speicherzellen": DEFAULT_MEMORY_CELLS,
                    "aufruftiefe": DEFAULT_MAX_CALL_DEPTH, "heap_von": HEAP_BASE, "heap_bis": HEAP_TOP,
                    "operand_hoechstens": {name: [2 ** bits - 1 for bits in felder] for name, felder in {**OPERAND_FIELDS_V5, **EXT_OPERAND_FIELDS}.items()}},
        "grundbefehle": grund, "erweitert": erweitert, "beispiele": beispiele,
    }


def fingerabdruck() -> str:
    """SHA-256 über die Tabelle: ändert sich die ISA oder ein Beispiel, ändert sich dieser Wert."""
    return hashlib.sha256(json.dumps(tabelle(), sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def kompakt(sprache: str = "de") -> str:
    """Der Befehlssatz als knapper Text für den Kontext eines Modells, auf Deutsch (Vorgabe, Vertrag kaizen.ki/1) oder
    Englisch (`sprache="en"`, Kommandozeile mit `--lang en`). Beide Fassungen lesen dieselbe Tabelle."""
    if sprache == "en":
        return _kompakt_en()
    t = tabelle()
    g = t["grenzen"]
    z = [
        f"KAIZEN -- Maschinensprache als Bitcode (Vertrag {t['vertrag']}, ISA v{t['isa_version']} mit Escape-Erweiterung v6)",
        "",
        f"MODELL: Stapelmaschine. Werte sind ganze Zahlen; gerechnet wird mit {WORT_BITS} Bit im Zweierkomplement mit Umlauf "
        "(Division zur Null gerundet, Division durch null ist ein Laufzeitfehler). Gleitkomma liegt als IEEE-754-Bitmuster "
        "in einer Zelle (ITOF/FTOI, F…-Befehle). Eingaben nur über IN (nächster Wert der Eingabeliste; ohne weiteren Wert Laufzeitfehler), Ausgaben nur "
        "über OUT (hängt an die Ausgabeliste an). Keine Datei-, Netz- oder Systembefehle. Jedes Programm braucht HALT. "
        "Datenparallel: TID ist die Thread-Nummer (VM: 0), INCNT die Zahl der Eingaben, INAT liest das gemeinsame Feld an "
        "einer Stelle (VM: die Eingabeliste; im CUDA-Ziel das ganze Eingabefeld aller Threads, Zeile t beginnt bei TID*INCNT). "
        "HOSTCALL ruft eine Fremdfunktion des Wirts (Katalog kaizen.fremd/1): Stapel a1..an kennung -> "
        "ergebnis, die Kennung als PUSHI unmittelbar davor (1 sin, 2 cos, 3 tan, 4 log, 5 exp, 6 atan2, 7 pow, "
        "8 asin, 9 acos, 10 sinh, 11 cosh, 12 tanh, 13 log2, 14 log10, 15 fmod; Gleitkomma als "
        "Bitmuster; NaN aus Nicht-NaN oder unendlich aus Endlichem ist ein Laufzeitfehler). Diese fünfzehn sind reine Funktionen. "
        "Die Fähigkeit datei gibt es nur, wo der Aufrufer sie zulässt und der Wirt eine Dateiwurzel setzt: 16 datei.groesse "
        "(pfad_adresse pfad_laenge -> Größe), 17 datei.lesen (pfad_adresse pfad_laenge puffer_adresse höchstens -> Anzahl), "
        "18 datei.schreiben (pfad_adresse pfad_laenge puffer_adresse anzahl -> 0); Pfad und Daten sind Bytes im Speicher "
        "(LOADB/STOREB), der Pfad ist relativ aus [A-Za-z0-9._-] und /, jeder Dateifehler ergibt -1. Ebenso nur auf Zulassung die "
        "Fähigkeiten zeit (19 zeit.unix_ms, 20 zeit.monoton_us, ohne Argumente) und zufall (21 zufall.wort: 64 zufällige Bit).",
        "AUSNAHMEN: TRY:ziel merkt Stapel- und Aufruftiefe; tritt danach ein fangbarer Fehler ein oder kommt THROW (nimmt den Code "
        "vom Stapel), geht es bei ziel weiter, der Stapel auf der gemerkten Tiefe und darüber der Code: -1 Division durch null, -2 "
        "Adresse oder Stelle außerhalb, -3 ungültiger Wert oder keine Eingabe mehr, sonst der Code des THROW. ENDTRY hebt den "
        "innersten Handler auf (am Ende des geschützten Teils, vor dem Sprung über den Handler). Nie fangbar: leerer oder voller "
        "Stapel, RET ohne CALL, Aufruftiefe, Schrittgrenze.",
        "FELDER: VF-Befehle rechnen über n aufeinanderfolgende Zellen mit double-Bitmustern: VFADD und VFMUL (ziel a b n), VFSCALE "
        "(ziel a faktor n), VFSUM (a n), VFDOT (a b n), VFMATMUL (ziel a b m k n: ziel m*n = a m*k mal b k*n, zeilenweise); ein "
        "Schritt je 16 Rechnungen zählt zusätzlich.",
        f"SPEICHER: Zellen 0..{g['speicherzellen'] - 1}; LOAD/STORE mit fester Adresse 0..{g['operand_hoechstens']['LOAD'][0]}, "
        f"LOADI/STOREI mit Adresse vom Stapel (STOREI nimmt zuerst die Adresse, dann den Wert); Heap (ALLOC/FREE) in "
        f"{g['heap_von']}..{g['heap_bis'] - 1}; Aufruftiefe höchstens {g['aufruftiefe']}; höchstens {g['instruktionen_hoechstens']} Instruktionen.",
        "SCHREIBWEISE: NAME oder NAME:operand[:operand], Operanden dezimal und nicht negativ (negative Zahl: PUSHI:n, NEG; "
        f"bis {g['operand_hoechstens']['PUSHW'][0]}: PUSHW:n; jede 64-Bit-Zahl: PUSHW:w3, APPW:w2, APPW:w1, APPW:w0, höchstwertiges Wort zuerst). Sprungziele sind "
        "Instruktionsnummern ab 0; beim Kompilieren setzt eine Zeile 'name:' eine Marke und '@name' benutzt sie, auch als PUSHW:@name für CALLI.",
        f"KODIERUNG: Datei {t['dateiendung']} = Kopf {t['container']['kopf_bytes']} Bytes (0x{t['container']['magic']:02X}, Teil "
        f"0x{t['container']['teil_isa']:02X}, Version {t['container']['version']}, {t['container']['pruefsumme']}) + Bitstrom: "
        f"{t['bitstrom']['instruktionszahl_bits']} Bit Instruktionszahl, dann je Instruktion Präfixcode + Operandenfelder, "
        f"{t['bitstrom']['reihenfolge']}. Erweiterte Befehle: Escape {t['bitstrom']['escape']} + "
        f"{t['bitstrom']['escape_nummer_bits']} Bit Nummer. Den Bitstrom baut `kiz_kompilieren`; von Hand packen ist nicht nötig.",
        "",
        "GRUNDBEFEHLE  Name[:Operandenbits]  Code  Stapel(nimmt>gibt)  Bedeutung",
    ]
    for b in t["grundbefehle"]:
        operand = "".join(f":{bits}" for bits in b["operanden_bits"])
        z.append(f"  {b['name'] + operand:<12} {b['code']:<8} {b['nimmt']}>{b['gibt']}  {b['bedeutung']}")
    z += ["", f"ERWEITERT (je {t['erweitert'][0]['bits']} Bit, dazu Operandenbits)  Name[:Operandenbits]=Nummer(nimmt>gibt)"]
    gruppen: dict[str, list[str]] = {}
    for b in t["erweitert"]:
        gruppen.setdefault(b["gruppe"], []).append(f"{b['name']}{''.join(f':{w}' for w in b['operanden_bits'])}=0x{b['nummer']:02X}({b['nimmt']}>{b['gibt']})")
    for gruppe, eintraege in gruppen.items():
        z.append(f"  {gruppe}: " + " ".join(eintraege))
    z += ["", "BEISPIELE (gepackt und auf der VM ausgeführt)"]
    for b in t["beispiele"]:
        z.append(f"  {b['titel']}: {' '.join(b['instruktionen'])}")
        z.append(f"    Eingaben {b['eingaben']} -> Ausgabe {b['ausgabe']} in {b['schritte']} Schritten; Bitcode {b['bitcode_hex']}")
    z += ["", "ARBEITSWEG: kiz_kompilieren -> kiz_pruefen -> kiz_ausfuehren mit Testfällen (alle bestanden) -> kiz_ziel. "
          "Zwischen den Schritten ist bitcode_hex die einzige Programmform; lesbarer Quelltext entsteht erst in kiz_ziel."]
    return "\n".join(z) + "\n"


def _kompakt_en() -> str:
    """Die englische Fassung von `kompakt`: dieselben Zahlen aus `tabelle()`, Texte aus den *_EN-Tabellen."""
    t = tabelle("en")
    g = t["grenzen"]
    z = [
        f"KAIZEN -- machine language as bitcode (contract {t['vertrag']}, ISA v{t['isa_version']} with escape extension v6)",
        "",
        f"MODEL: stack machine. Values are integers; arithmetic uses {WORT_BITS} bits in two's complement with wrap-around "
        "(division rounds toward zero, division by zero is a runtime error). Floating point is stored as an IEEE 754 bit "
        "pattern in one cell (ITOF/FTOI, F... instructions). Input only via IN (next value of the input list; a runtime error "
        "if there is none), output only via OUT (appends to the output list). No file, network or system instructions. Every "
        "program needs HALT. Data parallel: TID is the thread number (VM: 0), INCNT the number of inputs, INAT reads the shared "
        "field at a position (VM: the input list; in the CUDA target the whole input field of all threads, row t starts at "
        "TID*INCNT). HOSTCALL calls a foreign function of the host (catalogue kaizen.fremd/1): stack "
        "a1..an id -> result, the id as a PUSHI right before it (1 sin, 2 cos, 3 tan, 4 log, 5 exp, 6 atan2, 7 pow, 8 asin, "
        "9 acos, 10 sinh, 11 cosh, 12 tanh, 13 log2, 14 log10, 15 fmod; floating "
        "point as bit pattern; NaN from non-NaN or infinity from finite arguments is a runtime error). These fifteen are pure "
        "functions. The capability datei (files) exists only where the caller allows it and the host sets a file root: 16 "
        "datei.groesse (path_address path_length -> size), 17 datei.lesen (path_address path_length buffer_address at_most -> "
        "count), 18 datei.schreiben (path_address path_length buffer_address count -> 0); path and data are bytes in memory "
        "(LOADB/STOREB), the path is relative, made of [A-Za-z0-9._-] and /, every file error yields -1. Also only where allowed: the "
        "capabilities zeit (time: 19 zeit.unix_ms, 20 zeit.monoton_us, no arguments) and zufall (random: 21 zufall.wort, 64 random bits).",
        "EXCEPTIONS: TRY:target remembers stack and call depth; if a catchable error follows or THROW runs (takes the code from the "
        "stack), execution continues at target with the stack at the remembered depth and the code on top: -1 division by zero, -2 "
        "address or position outside, -3 invalid value or no more input, otherwise the code of THROW. ENDTRY drops the innermost "
        "handler (at the end of the protected part, before jumping over the handler). Never catchable: empty or full stack, RET "
        "without CALL, call depth, step limit.",
        "ARRAYS: VF instructions work on n consecutive cells holding double bit patterns: VFADD and VFMUL (dest a b n), VFSCALE "
        "(dest a factor n), VFSUM (a n), VFDOT (a b n), VFMATMUL (dest a b m k n: dest m*n = a m*k times b k*n, row by row); one "
        "extra step counts per 16 operations.",
        f"MEMORY: cells 0..{g['speicherzellen'] - 1}; LOAD/STORE with a fixed address 0..{g['operand_hoechstens']['LOAD'][0]}, "
        "LOADI/STOREI with the address from the stack (STOREI takes the address first, then the value); heap (ALLOC/FREE) in "
        f"{g['heap_von']}..{g['heap_bis'] - 1}; call depth at most {g['aufruftiefe']}; at most {g['instruktionen_hoechstens']} instructions.",
        "NOTATION: NAME or NAME:operand[:operand], operands decimal and not negative (negative number: PUSHI:n, NEG; "
        f"up to {g['operand_hoechstens']['PUSHW'][0]}: PUSHW:n; any 64-bit number: PUSHW:w3, APPW:w2, APPW:w1, APPW:w0, most significant word first). Jump targets are "
        "instruction numbers from 0; when compiling, a line 'name:' sets a label and '@name' uses it, also as PUSHW:@name for CALLI.",
        f"ENCODING: file {t['dateiendung']} = header of {t['container']['kopf_bytes']} bytes (0x{t['container']['magic']:02X}, part "
        f"0x{t['container']['teil_isa']:02X}, version {t['container']['version']}, {t['container']['pruefsumme']}) "
        f"+ bit stream: {t['bitstrom']['instruktionszahl_bits']} bits instruction count, then per instruction prefix code + "
        "operand fields, most significant bit first, padded with zero bits to a byte at the end. Extended instructions: escape "
        f"{t['bitstrom']['escape']} + {t['bitstrom']['escape_nummer_bits']} bits number. `kiz_kompilieren` builds the bit stream; "
        "packing by hand is not needed.",
        "",
        "BASIC INSTRUCTIONS  name[:operand bits]  code  stack(takes>gives)  meaning",
    ]
    for b in t["grundbefehle"]:
        operand = "".join(f":{bits}" for bits in b["operanden_bits"])
        z.append(f"  {b['name'] + operand:<12} {b['code']:<8} {b['nimmt']}>{b['gibt']}  {b['bedeutung']}")
    z += ["", f"EXTENDED ({t['erweitert'][0]['bits']} bits each, plus operand bits)  name[:operand bits]=number(takes>gives)"]
    gruppen: dict[str, list[str]] = {}
    for b in t["erweitert"]:
        gruppen.setdefault(b["gruppe"], []).append(f"{b['name']}{''.join(f':{w}' for w in b['operanden_bits'])}=0x{b['nummer']:02X}({b['nimmt']}>{b['gibt']})")
    for gruppe, eintraege in gruppen.items():
        z.append(f"  {gruppe}: " + " ".join(eintraege))
    z += ["", "EXAMPLES (packed and run on the VM)"]
    for b in t["beispiele"]:
        z.append(f"  {b['titel']}: {' '.join(b['instruktionen'])}")
        z.append(f"    inputs {b['eingaben']} -> output {b['ausgabe']} in {b['schritte']} steps; bitcode {b['bitcode_hex']}")
    z += ["", "WORKFLOW: kiz_kompilieren -> kiz_pruefen -> kiz_ausfuehren with test cases (all passed) -> kiz_ziel. "
          "Between the steps bitcode_hex is the only program form; readable source appears only in kiz_ziel."]
    return "\n".join(z) + "\n"


__all__ = ["BEISPIEL_TITEL_EN", "BEISPIELE", "EXT_GRUPPEN", "EXT_GRUPPEN_EN", "fingerabdruck", "kompakt", "tabelle"]
