# SPDX-License-Identifier: Apache-2.0
"""Englische Fassung der Meldungen, die die Kommandozeile und der stdio-Dienst ausgeben (Owner 23.11.2026 02:1x: „kaizen
autark auch mit englischem cli befehlssatz“).

Die Sprachteile von KAIZEN bilden ihre Meldungen an Ort und Stelle (deutsch); diese Tabelle ist die eine englische Quelle
dazu: Vorlage -> Vorlage, `{}` steht für einen eingesetzten Wert, in derselben Reihenfolge. `englisch` übersetzt eine fertige
Meldung an der Ausgabegrenze (eingesetzte Werte werden selbst übersetzt, Unbekanntes bleibt stehen), `antwort_englisch` jeden
Textwert einer JSON-Antwort. Feldnamen, Fehlerarten und Werkzeugnamen gehören zum Vertrag `kaizen.ki/1` und bleiben gleich.

`tests/test_kaizen_autark.py` liest die deutschen Vorlagen aus dem Quelltext und verlangt für jede einen Eintrag hier.
"""
from __future__ import annotations

import re
from functools import lru_cache
from typing import Any

VORLAGEN: dict[str, str] = {
    # verifier
    "keine Verletzung bis zur angegebenen Entroll-Schranke gefunden; das ist kein Beweis für unbegrenzte Läufe":
        "no violation found up to the given unroll bound; this is not a proof for unbounded runs",
    "{} an Stelle {} nimmt {} Wert(e), aber der Stapel kann dort mit {} ankommen":
        "{} at position {} takes {} value(s), but the stack can arrive there with {}",
    "auf keinem Pfad kann der Stapel leerlaufen (strukturell, für jede Eingabe)":
        "the stack cannot underflow on any path (structural, for every input)",
    "jede Instruktion ist erreichbar": "every instruction is reachable",
    "unerreichbar (kein Fehler, aber meist ein Versehen): {}": "unreachable (not an error, but usually an oversight): {}",
    "ein HALT ist erreichbar": "a HALT is reachable",
    "kein erreichbares HALT -- das Programm läuft bis max_steps": "no reachable HALT -- the program runs until max_steps",
    "{} an Stelle {} springt nach {}, das Programm hat {} Instruktionen":
        "{} at position {} jumps to {}, the program has {} instructions",
    "alle Sprungziele liegen im Programm": "all jump targets lie inside the program",
    "alle Sprungziele liegen im Programm; {} indirekte(r) Aufruf(e) bei {} -- deren Ziel steht erst zur Laufzeit fest und wird "
    "hier nicht geprüft":
        "all jump targets lie inside the program; {} indirect call(s) at {} -- their target is only known at run time and is "
        "not checked here",
    "; {} indirekte(r) Aufruf(e) bei {} -- deren Ziel steht erst zur Laufzeit fest und wird hier nicht geprüft":
        "; {} indirect call(s) at {} -- their target is only known at run time and is not checked here",
    "z3-solver nicht installiert ({})": "z3-solver not installed ({})",
    "nicht geprüft: {}": "not checked: {}",
    "keine Division im Programm (strukturell, für jede Eingabe)": "no division in the program (structural, for every input)",
    "nicht prüfbar: rekursiver Aufruf an Stelle {}": "not checkable: recursive call at position {}",
    "erreichbar ohne Bedingung an die Eingabe": "reachable without a condition on the input",
    "nicht prüfbar: Aufruftiefe über {} an Stelle {}": "not checkable: call depth above {} at position {}",
    "nicht prüfbar: Schrittbudget {} reicht nicht für Schranke 1": "not checkable: step budget {} is not enough for bound 1",
    "ungeprüft: Divisor an Stelle {} hängt an nicht nachgebildeten Werten ({})":
        "unchecked: divisor at position {} depends on values that are not modelled ({})",
    "Abbruch bei ungültiger Eingabe an Stelle {} erreichbar (absichtlich, markiert)":
        "abort on invalid input reachable at position {} (intentional, marked)",
    "HOSTCALL an Stelle {}: Kennung nicht konstant (davor kein PUSHI)":
        "HOSTCALL at position {}: the id is not a constant (no PUSHI before it)",
    "HOSTCALL an Stelle {}: ein Sprung führt direkt darauf, die Kennung ist nicht sicher konstant":
        "HOSTCALL at position {}: a jump leads straight to it, the id is not safely constant",
    "HOSTCALL an Stelle {}: das Programm hat CALLI, die Kennung ist nicht sicher konstant":
        "HOSTCALL at position {}: the program has CALLI, the id is not safely constant",
    "HOSTCALL an Stelle {}: Kennung {} steht nicht im Katalog kaizen.fremd/1":
        "HOSTCALL at position {}: id {} is not in the catalogue kaizen.fremd/1",
    "HOSTCALL an Stelle {}: Fähigkeit {} nicht erlaubt (nur rein)":
        "HOSTCALL at position {}: capability {} not allowed (only pure)",
    "HOSTCALL an Stelle {}: Fähigkeit {} nicht erlaubt (erlaubt: {})":
        "HOSTCALL at position {}: capability {} not allowed (allowed: {})",
    "{} HOSTCALL mit konstanter Kennung aus kaizen.fremd/1: {}":
        "{} HOSTCALL with a constant id from kaizen.fremd/1: {}",
    "kein durch null teilender Pfad bis Schranke {} gefunden ({} Pfadstücke dort abgeschnitten{})":
        "no path dividing by zero found up to bound {} ({} path pieces cut off there{})",
    "; Schrittbudget {} reichte nicht für mehr": "; step budget {} was not enough for more",
    "kein durch null teilender Pfad gefunden (Schranke {}, nichts abgeschnitten)":
        "no path dividing by zero found (bound {}, nothing cut off)",
    "auf Wunsch abgeschaltet (--no-z3)": "switched off on request (--no-z3)",
    # binaries
    "Uebersetzer nicht startbar: {}": "compiler cannot be started: {}",
    "Uebersetzer nach {}s abgebrochen": "compiler aborted after {}s",
    "Bau abgebrochen": "build aborted",
    "GCC-Ziel nicht unterstuetzt: {}": "GCC target not supported: {}",
    "nicht abfragbar": "cannot be queried",
    "Zig-Version nicht abfragbar": "Zig version cannot be queried",
    "kein Uebersetzer fuer Windows gefunden (MinGW-GCC oder `zig cc` erforderlich)":
        "no compiler for Windows found (MinGW GCC or `zig cc` required)",
    "kein Uebersetzer fuer Linux gefunden (Linux-GCC oder `zig cc` erforderlich)":
        "no compiler for Linux found (Linux GCC or `zig cc` required)",
    "unbekanntes Ziel {}; bekannt: {}": "unknown target {}; known: {}",
    "unbekannter Rahmen {}; bekannt: konsole, dialog": "unknown frame {}; known: konsole, dialog",
    "C-Erzeugung gescheitert: {}": "C generation failed: {}",
    "Uebersetzen gescheitert (Rueckgabe {}):\n{}": "compilation failed (exit code {}):\n{}",
    "(keine Ausgabe)": "(no output)",
    "falsches Format fuer Ziel {}: {}": "wrong format for target {}: {}",
    "unbekannt": "unknown",
    # bitcode, container
    "kein KAIZEN-Container: ein Programm ist sein Bitcode -- Instruktionen packt `pack_bitcode([...])`.":
        "not a KAIZEN container: a program is its bitcode -- `pack_bitcode([...])` packs instructions.",
    "Klartext-Feld {}: nicht leer und ohne Doppelpunkt": "plain-text field {}: must not be empty and must not contain a colon",
    "Klartext zu lang ({} Bytes, höchstens {})": "plain text too long ({} bytes, at most {})",
    "KAIZEN container: Klartext-Anhang beschädigt (Prüfsumme)": "KAIZEN container: plain-text appendix damaged (checksum)",
    # cuda_target
    "Laufzeitfehler (Stapel, Division durch null, Adresse, fehlende Eingabe, Ausgabepuffer voll)":
        "runtime error (stack, division by zero, address, missing input, output buffer full)",
    "Programmende ohne HALT": "end of program without HALT",
    "cuda target: {} muss zwischen 1 und {} liegen": "cuda target: {} must be between 1 and {}",
    "cuda target does not support {}: kein Platz im festen Thread-Zustand":
        "cuda target does not support {}: no room in the fixed thread state",
    "cuda target: {}:{} liegt außerhalb der {} Zellen je Thread": "cuda target: {}:{} lies outside the {} cells per thread",
    "cuda target: function_name ist kein Bezeichner": "cuda target: function_name is not an identifier",
    "cuda target: Kopfdateien im Kern nicht gefunden": "cuda target: header files not found in the core",
    "cuda target: eingaben_je_thread muss zwischen 0 und 65536 liegen":
        "cuda target: eingaben_je_thread must be between 0 and 65536",
    "Überlauf ab |x| >= 2^63; ein Programm je Thread mit festem Zustand ({} Stapelwerte, {} Zellen, {} Ausgaben, {} Schritte); "
    "kein Heap, keine Register":
        "overflow from |x| >= 2^63; one program per thread with a fixed state ({} stack values, {} cells, {} outputs, {} steps); "
        "no heap, no registers",
    "Überlauf ab |x| >= 2^63; ein Programm je Thread mit festem Zustand ({} Stapelwerte, {} Zellen, {} Ausgaben, {} Schritte); "
    "kein Heap, keine Register; HOSTCALL: Gerätefunktionen mit der Fehlerschranke des CUDA-Handbuchs (nicht gemessen)":
        "overflow from |x| >= 2^63; one program per thread with a fixed state ({} stack values, {} cells, {} outputs, {} steps); "
        "no heap, no registers; HOSTCALL: device functions with the error bound of the CUDA guide (not measured)",
    "Heap": "heap",
    "Register": "registers",
    # targets, shell_targets: Angaben je Ziel
    "Überlauf ab |x| >= 2^63": "overflow from |x| >= 2^63",
    "Überlauf ab |x| >= 2^63; {}": "overflow from |x| >= 2^63; {}",
    "HOSTCALL: Mathebibliothek des Ziels, bis 1 ULP neben der VM (Katalog kaizen.fremd/1)":
        "HOSTCALL: maths library of the target, up to 1 ULP off the VM (catalogue kaizen.fremd/1)",
    "Überlauf ab |x| >= 2^63; HOSTCALL: Mathebibliothek des Ziels, bis 1 ULP neben der VM (Katalog kaizen.fremd/1)":
        "overflow from |x| >= 2^63; HOSTCALL: maths library of the target, up to 1 ULP off the VM (catalogue kaizen.fremd/1)",
    "Ausgaben sind die Zeichen einer Seite (Sandbox ohne Skripte)": "outputs are the characters of a page (sandbox without scripts)",
    "Seitenstruktur: das Programm gibt einen Strukturstrom aus, der Konverter macht statisches HTML":
        "page structure: the program emits a structure stream, the converter turns it into static HTML",
    "Seitenstruktur im Browser: das Programm baut die Seite, Knöpfe rufen es mit ihrer Aktion auf":
        "page structure in the browser: the program builds the page, buttons call it with their action",
    "Rasterspiel: das Programm rechnet je Takt, der Rahmen zeichnet und liest Tasten":
        "grid game: the program computes per tick, the frame draws and reads keys",
    "Konsole: Text je Runde, die eingetippte Zahl geht in die nächste":
        "console: text per round, the typed number goes into the next one",
    "Konsole als native EXE: liest je Runde eine Zeile von der Tastatur":
        "console as a native EXE: reads one line from the keyboard per round",
    "int (unbegrenzt)": "int (unbounded)",
    "Skript: Eingaben von der Kommandozeile, Text oder Zahlen als Ausgabe":
        "script: inputs from the command line, text or numbers as output",
    "Leinwand: je Bild Zeichenbefehle (Flächen, Kreise, Ringe, Linien, Sektoren, Text), Maus und Tasten als Eingabe":
        "canvas: drawing commands per frame (areas, circles, rings, lines, sectors, text), mouse and keys as input",
    "Dialog: Text je Runde, die eingegebene Zeile geht als Zeichen in die nächste":
        "dialog: text per round, the entered line goes into the next one as characters",
    "Dialog als native EXE: liest je Runde eine Zeile (UTF-8) von der Tastatur":
        "dialog as a native EXE: reads one line (UTF-8) from the keyboard per round",
    "Dialog als Python-Skript im Terminal": "dialog as a Python script in the terminal",
    "Überlauf ab |x| >= 2^63; `IN` liest von Serial und blockiert, bis eine Zahl anliegt; Speicher für Mikrocontroller: {} Zellen "
    "(mit Heap {}), {} Stapelwerte, Aufrufe und Ausgaben (wählbar) statt 65536 und 4096":
        "overflow from |x| >= 2^63; `IN` reads from Serial and blocks until a number arrives; memory for microcontrollers: {} cells "
        "(with heap {}), {} stack values, calls and outputs (selectable) instead of 65536 and 4096",
    "Überlauf ab |x| >= 2^63; `IN` liest von Serial und blockiert, bis eine Zahl anliegt; Speicher für Mikrocontroller: {} Zellen "
    "(mit Heap {}), {} Stapelwerte, Aufrufe und Ausgaben (wählbar) statt 65536 und 4096; HOSTCALL: libm des Boards, ohne "
    "Toleranzzusage (AVR: double hat 32 Bit)":
        "overflow from |x| >= 2^63; `IN` reads from Serial and blocks until a number arrives; memory for microcontrollers: {} cells "
        "(with heap {}), {} stack values, calls and outputs (selectable) instead of 65536 and 4096; HOSTCALL: libm of the board, "
        "without a tolerance promise (AVR: double has 32 bits)",
    "arduino target: {} muss zwischen {} und {} liegen": "arduino target: {} must be between {} and {}",
    "arduino target: Groessenangabe im C-Kern nicht gefunden": "arduino target: size constant not found in the C core",
    "Eingaben als Argumente, Ausgabe zeilenweise (wie python_skript)": "inputs as arguments, output line by line (like python_skript)",
    "keine bei der Ganzzahl-ISA (gemessen, 0 von 46); F32DEMOTE/F32PROMOTE abgelehnt (kein Bitmuster-Zugriff ohne Perl/Python)":
        "none for the integer ISA (measured, 0 of 46); F32DEMOTE/F32PROMOTE rejected (no bit-pattern access without Perl/Python)",
    "ab |x| >= 2^31 (gemessen); Gleitkomma und die neun 64-Bit-spezifischen Ganzzahl-Instruktionen abgelehnt (kein 64-Bit- und "
    "kein Gleitkomma-Typ in set /a)":
        "from |x| >= 2^31 (measured); floating point and the nine 64-bit-specific integer instructions rejected (no 64-bit and no "
        "floating-point type in set /a)",
    "Eingaben als Argumente, Ausgabe immer eine Zahl je Zeile (kein verlässlicher Unicode-Weg in cmd.exe)":
        "inputs as arguments, output always one number per line (no reliable Unicode path in cmd.exe)",
    # seitenstruktur, rahmen, semantik (Seiten- und Skriptziele)
    "Diese Seite schreibt ein KAIZEN-Programm": "This page is written by a KAIZEN program",
    "mehr als {} Werte": "more than {} values",
    "Kopf {} statt {}": "header {} instead of {}",
    "Strom endet mitten im Eintrag (Stelle {})": "stream ends inside an entry (position {})",
    "kein Zeichen: {} (Stelle {})": "not a character: {} (position {})",
    "Stil {} unbekannt": "unknown style {}",
    "Abschnitt im Abschnitt": "section inside a section",
    "Abschnittsende ohne Abschnitt": "section end without a section",
    "in einer Liste nur Punkte, nicht {} (Stelle {})": "a list may only contain items, not {} (position {})",
    "Adresse {} nicht erlaubt (nur https, http, mailto, #abschnitt-n)":
        "address {} not allowed (only https, http, mailto, #abschnitt-n)",
    "Feld {}/{} ungültig": "invalid field {}/{}",
    "Zustand {} außerhalb 0..2^31-1": "state {} outside 0..2^31-1",
    "Aktion {} außerhalb 1..999": "action {} outside 1..999",
    "Code {} unbekannt (Stelle {})": "unknown code {} (position {})",
    "Abschnitt ohne Ende": "section without an end",
    "Titel fehlt": "title missing",
    "Text fehlt": "text missing",
    "Reiter brauchen mindestens zwei Abschnitte mit Überschrift": "tabs need at least two sections with a heading",
    "höchstens neun Reiter": "at most nine tabs",
    "Ausgabeart {} unbekannt; bekannt: {}": "unknown output mode {}; known: {}",
    "keine normative Semantik fuer {}": "no normative semantics for {}",
    "fehlt": "missing",
    "darstellbar = der Übersetzer nimmt den Befehl an; die Ergebnisgleichheit belegt die Rundreise je Ziel":
        "representable = the translator accepts the instruction; equality of results is proved by the round trip per target",
    # ki: Fehlerarten und Anfragefehler
    "die Anfrage hat die falsche Form (Feld fehlt, falscher Typ, Grenze überschritten)":
        "the request has the wrong form (field missing, wrong type, limit exceeded)",
    "kein gültiger KIZ-Container oder nicht dekodierbarer Bitstrom": "no valid KIZ container or a bit stream that cannot be decoded",
    "eine Instruktion gehört nicht zum Befehlssatz oder hat falsche Operanden":
        "an instruction is not part of the instruction set or has wrong operands",
    "die VM hat das Programm abgebrochen (Stapel, Division durch null, fehlende Eingabe …)":
        "the VM aborted the program (stack, division by zero, missing input …)",
    "das Programm hat die Schrittgrenze der VM erreicht": "the program reached the step limit of the VM",
    "der Lauf hat die Wandzeitgrenze überschritten und wurde beendet": "the run exceeded the wall-time limit and was stopped",
    "das Ziel gibt es nicht": "the target does not exist",
    "das Ziel kann einen benutzten Befehl nicht darstellen": "the target cannot represent an instruction that is used",
    "das Werkzeug gibt es nicht": "the tool does not exist",
    "unerwarteter Fehler in KAIZEN": "unexpected error in KAIZEN",
    "die Anfrage muss ein Objekt sein": "the request must be an object",
    "Feld 'bitcode_hex' (Zeichenkette) fehlt": "field 'bitcode_hex' (string) is missing",
    "Bitcode größer als {} Bytes": "bitcode larger than {} bytes",
    "'bitcode_hex' ist keine Hex-Zeichenkette": "'bitcode_hex' is not a hex string",
    "'{}' muss eine Liste mit höchstens {} ganzen Zahlen sein": "'{}' must be a list of at most {} integers",
    "'{}' enthält etwas anderes als ganze Zahlen": "'{}' contains something other than integers",
    "'{}' muss größer als 0 und höchstens {} sein": "'{}' must be greater than 0 and at most {}",
    "'{}' muss eine ganze Zahl sein": "'{}' must be an integer",
    "'instruktionen' muss eine Liste von Zeichenketten sein": "'instruktionen' must be a list of strings",
    "die Anfrage braucht 'instruktionen' (Liste) oder 'text'": "the request needs 'instruktionen' (list) or 'text'",
    "keine Instruktion angegeben": "no instruction given",
    "zu viele Zeilen": "too many lines",
    "keine Verletzung bis zur Schranke gefunden; kein Beweis für unbegrenzte Läufe":
        "no violation found up to the bound; not a proof for unbounded runs",
    "kein HALT nach {} Schritten": "no HALT after {} steps",
    "Wandzeit überschritten ({} s); der Lauf wurde beendet": "wall time exceeded ({} s); the run was stopped",
    "Arbeitsprozess endete mit {}: {}": "worker process ended with {}: {}",
    "'testfaelle' muss eine Liste mit 1 bis {} Einträgen sein": "'testfaelle' must be a list of 1 to {} entries",
    "Testfall {} ist kein Objekt": "test case {} is not an object",
    "'optionen' muss ein Objekt sein": "'optionen' must be an object",
    "Option {}: nur Wahrheitswert, ganze Zahl oder kurzer Text": "option {}: only a boolean, an integer or a short text",
    "Option 'function_name' muss ein Bezeichner sein": "option 'function_name' must be an identifier",
    "Option {}: Zeilenumbruch, Anführungszeichen und spitze Klammern sind nicht erlaubt":
        "option {}: line breaks, quotation marks and angle brackets are not allowed",
    "Option passt nicht zum Ziel {}: {}": "option does not fit the target {}: {}",
    "'form' ist 'kompakt', 'json' oder 'zielmatrix'": "'form' is 'kompakt', 'json' or 'zielmatrix'",
    # agentenwerkzeuge: Werkzeugbeschreibungen
    "das Programm: KIZ-Container als Hex-Zeichenkette (Ausgabe von kiz_kompilieren)":
        "the program: KIZ container as a hex string (output of kiz_kompilieren)",
    "Baut aus einer KAIZEN-Instruktionsfolge den KIZ-Bitcode. Der Bitcode ist das Programm; alle weiteren Werkzeuge nehmen "
    "'bitcode_hex'. Instruktionen: NAME oder NAME:operand (siehe isa_beschreiben); im Feld 'text' setzt 'name:' eine "
    "Sprungmarke und '@name' benutzt sie.":
        "Builds the KIZ bitcode from a sequence of KAIZEN instructions. The bitcode is the program; all other tools take "
        "'bitcode_hex'. Instructions: NAME or NAME:operand (see isa_beschreiben); in the field 'text', 'name:' sets a jump "
        "label and '@name' uses it.",
    "eine Instruktion je Eintrag, z. B. [\"IN\", \"IN\", \"ADD\", \"OUT\", \"HALT\"]":
        "one instruction per entry, e.g. [\"IN\", \"IN\", \"ADD\", \"OUT\", \"HALT\"]",
    "dasselbe als Text: Instruktionen durch Leerraum getrennt, ';' oder '#' beginnt einen Kommentar":
        "the same as text: instructions separated by whitespace, ';' or '#' starts a comment",
    "Prüft einen Bitcode ohne ihn auszuführen: Container und Prüfsumme, Befehle, Sprungziele, Stapeltiefe, Erreichbarkeit; mit "
    "z3=true zusätzlich Division durch null bis zur Entroll-Schranke. 'gueltig' heißt: kein Befund widerspricht.":
        "Checks a bitcode without running it: container and checksum, instructions, jump targets, stack depth, reachability; with "
        "z3=true also division by zero up to the unroll bound. 'gueltig' means: no finding contradicts.",
    "Z3 benutzen, wenn installiert (Vorgabe nein)": "use Z3 if installed (default: no)",
    "Führt einen Bitcode auf der KAIZEN-VM aus, einmal je Testfall. Ein Testfall hat 'eingaben' (Werte für IN) und 'erwartet' "
    "(die Ausgabeliste von OUT). 'alle_bestanden' ist die Freigabe für den Zielschritt. Grenzen: 'max_schritte' und optional "
    "'frist_s' (Wandzeit, eigener Prozess).":
        "Runs a bitcode on the KAIZEN VM, once per test case. A test case has 'eingaben' (values for IN) and 'erwartet' (the "
        "output list of OUT). 'alle_bestanden' releases the target step. Limits: 'max_schritte' and optionally 'frist_s' (wall "
        "time, separate process).",
    "Der Zielschritt: übersetzt einen Bitcode in Quelltext des Ziels (python, c, javascript, arduino, cuda und weitere). Erst "
    "hier entsteht lesbarer Text. Ohne 'ziel' kommt die Zielliste mit Sprache, Zahlentyp und Abweichung von der VM; mit "
    "'bitcode_hex' dazu, ob das Programm je Ziel darstellbar ist.":
        "The target step: translates a bitcode into source code of the target (python, c, javascript, arduino, cuda and more). "
        "Readable text appears only here. Without 'ziel' the list of targets comes back with language, number type and deviation "
        "from the VM; with 'bitcode_hex' also whether the program is representable in each target.",
    "Zielname aus der Zielliste": "target name from the list of targets",
    "benannte Schalter des Übersetzers, z. B. {\"function_name\": \"summe\"}":
        "named switches of the translator, e.g. {\"function_name\": \"summe\"}",
    "Beschreibt den KAIZEN-Befehlssatz: 'kompakt' als knapper Text für den Kontext eines Modells (Befehle, Kodierung, Grenzen, "
    "ausgeführte Beispiele), 'json' als Tabelle, 'zielmatrix' als Abdeckung Befehl × Ziel. Vor dem ersten kiz_kompilieren einmal "
    "lesen.":
        "Describes the KAIZEN instruction set: 'kompakt' as a short text for the context of a model (instructions, encoding, "
        "limits, executed examples), 'json' as a table, 'zielmatrix' as the coverage instruction × target. Read it once before "
        "the first kiz_kompilieren.",
    # agentenwerkzeuge: Schemaprüfung und stdio-Dienst
    "Anfrage: erwartet {}": "request: expected {}",
    "{}: erwartet {}": "{}: expected {}",
    " oder ": " or ",
    "{} oder {}": "{} or {}",
    "{}: erwartet einen von {}": "{}: expected one of {}",
    "{}: passt nicht zum Muster {}": "{}: does not match the pattern {}",
    "{}: kleiner als {}": "{}: less than {}",
    "{}: größer als {}": "{}: greater than {}",
    "{}: muss größer als {} sein": "{}: must be greater than {}",
    "{}: weniger als {} Einträge": "{}: fewer than {} entries",
    "{}: mehr als {} Einträge": "{}: more than {} entries",
    "Anfrage: Feld '{}' fehlt": "request: field '{}' is missing",
    "{}: Feld '{}' fehlt": "{}: field '{}' is missing",
    "Feld '{}' fehlt": "field '{}' is missing",
    "Feld 'fehler' fehlt": "field 'fehler' is missing",
    "Anfrage: unbekanntes Feld '{}'": "request: unknown field '{}'",
    "{}: unbekanntes Feld '{}'": "{}: unknown field '{}'",
    "Anfrage": "request",
    "unbekanntes Werkzeug {}; bekannt: {}": "unknown tool {}; known: {}",
    "unbekanntes Werkzeug {}": "unknown tool {}",
    "keine JSON-RPC-2.0-Anfrage": "not a JSON-RPC 2.0 request",
    "'params' muss ein Objekt sein": "'params' must be an object",
    "KAIZEN ist eine Maschinensprache als Bitcode. Arbeitsweg: isa_beschreiben, kiz_kompilieren, kiz_pruefen, kiz_ausfuehren mit "
    "Testfällen, kiz_ziel. Vertrag {}.":
        "KAIZEN is a machine language as bitcode. Workflow: isa_beschreiben, kiz_kompilieren, kiz_pruefen, kiz_ausfuehren with test "
        "cases, kiz_ziel. Contract {}.",
    "'arguments' muss ein Objekt sein": "'arguments' must be an object",
    "unbekannte Methode {}": "unknown method {}",
    "Zeile zu lang": "line too long",
    "kein JSON": "not JSON",
    # fuehrung: geführte Erzeugung und Reparaturhinweise
    "HALT an das Ende des Hauptteils setzen":
        "put HALT at the end of the main part",
    "PUSHI:n mit einer Kennung aus {} bis {} direkt davor":
        "PUSHI:n with an id from {} to {} directly before it",
    "PUSHI:{} und NEG":
        "PUSHI:{} and NEG",
    "PUSHW (bis 65535), darüber PUSHW und APPW":
        "PUSHW (up to 65535), above that PUSHW and APPW",
    "PUSHW und APPW":
        "PUSHW and APPW",
    "Ziel {} liegt hinter dem Programm ({} Instruktionen)":
        "target {} lies behind the program ({} instructions)",
    "braucht die Kennung als PUSHI unmittelbar davor":
        "needs the id as a PUSHI directly before it",
    "das Programm hat kein HALT":
        "the program has no HALT",
    "davor auf den Stapel legen (PUSHI, LOAD, IN, DUP): {}; oder einen früheren Verbrauch streichen":
        "push onto the stack before it (PUSHI, LOAD, IN, DUP): {}; or remove an earlier consumer",
    "den Befehlssatz mit isa_beschreiben lesen":
        "read the instruction set with isa_beschreiben",
    "der zweiten Marke einen anderen Namen geben":
        "give the second label another name",
    "die Adresse vom Stapel nehmen: LOADI oder STOREI":
        "take the address from the stack: LOADI or STOREI",
    "die Kennung steht nicht als PUSHI unmittelbar vor HOSTCALL oder ist unbekannt":
        "the id is not a PUSHI directly before HOSTCALL or is unknown",
    "die Marke {} ist nirgends gesetzt":
        "the label {} is not set anywhere",
    "die Marke {} steht schon in Zeile {}":
        "the label {} is already set in line {}",
    "ein Weg läuft über das Ende des Programms hinaus":
        "a path runs past the end of the program",
    "eine Marke setzen und mit @marke springen":
        "set a label and jump with @label",
    "eine Zahl bis {}":
        "a number up to {}",
    "eine Zahl von 0 bis {}":
        "a number from 0 to {}",
    "eine Zeile '{}:' an das Sprungziel setzen":
        "put a line '{}:' at the jump target",
    "gemeint sein kann {}":
        "possibly meant: {}",
    "hinter dem Aufruf fehlen dann Werte":
        "values would then be missing after the call",
    "kein Register belegt":
        "no register allocated",
    "kein TRY offen":
        "no TRY open",
    "mit HALT, JMP oder RET abschließen":
        "finish with HALT, JMP or RET",
    "nicht zusammen mit CALLI":
        "not together with CALLI",
    "nicht zusammen mit HOSTCALL":
        "not together with HOSTCALL",
    "nimmt {} vom Stapel":
        "takes {} from the stack",
    "nur in einem Unterprogramm":
        "only inside a subroutine",
    "zu viele Aufrufwege für die Führung (mehr als {})":
        "too many call paths for the guidance (more than {})",
    "{} gehört nicht zum Befehlssatz":
        "{} is not part of the instruction set",
    "{} hat {} Operanden, hier stehen {}":
        "{} has {} operands, here there are {}",
    "{} ist als Operand von {} nicht erlaubt":
        "{} is not allowed as an operand of {}",
    "{} ist zu groß für {} (höchstens {})":
        "{} is too large for {} (at most {})",
    "{} nimmt {} Werte, auf einem Weg liegen dort nur {}":
        "{} takes {} values, on one path there are only {}",
    "; hinter CALLI ist die Tiefe unbekannt und nicht geprüft":
        "; after CALLI the depth is unknown and not checked",
    "auf keinem Pfad kann der Stapel leerlaufen (strukturell, für jede Eingabe){}":
        "the stack cannot underflow on any path (structural, for every input){}",
    "'form' ist 'kompakt', 'json', 'zielmatrix' oder 'grammatik'":
        "'form' is 'kompakt', 'json', 'zielmatrix' or 'grammatik'",
    "Beschreibt den KAIZEN-Befehlssatz: 'kompakt' als knapper Text für den Kontext eines Modells (Befehle, "
    "Kodierung, Grenzen, ausgeführte Beispiele), 'json' als Tabelle, 'zielmatrix' als Abdeckung Befehl × Ziel, "
    "'grammatik' als GBNF für grammatikgeführte Ausgabe. Vor dem ersten kiz_kompilieren einmal lesen.":
        "Describes the KAIZEN instruction set: 'kompakt' as concise text for a model's context (instructions, "
        "encoding, limits, executed examples), 'json' as a table, 'zielmatrix' as coverage instruction × target, "
        "'grammatik' as GBNF for grammar-guided output. Read once before the first kiz_kompilieren.",
    "Geführte Erzeugung: nennt zu einem Programmanfang die Befehle, die als Nächstes stehen dürfen (aus "
    "Stapeltiefe, Sprungzielen, Aufrufen und Handlern), die gesetzten und offenen Sprungmarken und ob das "
    "Programm vollständig ist. 'gesperrt' nennt zu jedem Grund die Befehle, die jetzt nicht gehen.":
        "Guided generation: for the beginning of a program, names the instructions that may come next (from stack "
        "depth, jump targets, calls and handlers), the set and open jump labels and whether the program is complete. "
        "'gesperrt' names, for each reason, the instructions that are not possible now.",
    "die bisherigen Zeilen, auch leer; 'name:' setzt eine Sprungmarke":
        "the lines so far, may be empty; 'name:' sets a jump label",
    "dasselbe als Text":
        "the same as text",
}

#: Felder einer Antwort, die nie übersetzt werden: Programme, Zahlen, erzeugter Quelltext
_UNVERAENDERT = frozenset({"bitcode_hex", "sha256", "quelltext", "quelltext_sha256", "pruefsumme", "art", "instruktionen",
                           "plaintext", "target_source", "name", "ziel", "check", "pattern", "const", "enum", "vertrag", "inhalt",
                           "befehle", "sprungmarken", "marken", "bewiesen"})
_AUSNAHME = re.compile(r"^((?:[A-Za-z_][\w.]*)(?:Error|Exception|Fehler|Abgebrochen)(?:V6)?): (.*)$", re.DOTALL)


@lru_cache(maxsize=1)
def _muster() -> list[tuple[re.Pattern[str], str]]:
    """Die Vorlagen mit eingesetzten Werten als Muster, die mit dem meisten festen Text zuerst (`{}: erwartet {}` zuletzt)."""
    aus = []
    for deutsch, englisch_vorlage in VORLAGEN.items():
        if "{}" in deutsch:
            muster = "(.*?)".join(re.escape(teil) for teil in deutsch.split("{}"))
            aus.append((len(deutsch), re.compile(muster, re.DOTALL), englisch_vorlage))
    return [(m, e) for _, m, e in sorted(aus, key=lambda z: -z[0])]


def englisch(text: str) -> str:
    """Eine fertige Meldung auf Englisch; was keine Vorlage hat, bleibt unverändert."""
    if not text:
        return text
    fest = VORLAGEN.get(text)
    if fest is not None and "{}" not in text:
        return fest
    for muster, vorlage in _muster():
        treffer = muster.fullmatch(text)
        if treffer is not None:
            teile = vorlage.split("{}")
            werte = [englisch(wert) for wert in treffer.groups()]
            return "".join(teil + wert for teil, wert in zip(teile, [*werte, ""], strict=True))
    ausnahme = _AUSNAHME.match(text)
    if ausnahme is not None:
        return f"{ausnahme.group(1)}: {englisch(ausnahme.group(2))}"
    return text


def antwort_englisch(wert: Any, feld: str = "") -> Any:
    """Jeden Textwert einer JSON-Antwort übersetzen; Schlüssel und die Felder in `_UNVERAENDERT` bleiben."""
    if isinstance(wert, dict):
        return {k: (v if k in _UNVERAENDERT and not isinstance(v, (dict, list)) else antwort_englisch(v, k)) for k, v in wert.items()}
    if isinstance(wert, list):
        return wert if feld in _UNVERAENDERT else [antwort_englisch(v, feld) for v in wert]
    return englisch(wert) if isinstance(wert, str) else wert


__all__ = ["VORLAGEN", "antwort_englisch", "englisch"]
