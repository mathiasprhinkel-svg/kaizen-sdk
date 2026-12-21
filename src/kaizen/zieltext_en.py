# SPDX-License-Identifier: Apache-2.0
"""Englische Fassung der Kommentare und Beschriftungen in erzeugtem Zielquelltext (Owner 23.11.2026 02:1x: „kaizen autark
auch mit englischem cli befehlssatz“).

Die Übersetzer schreiben deutsch; daran ändert sich nichts -- Programmierjob, Vertrag kaizen.ki/1 und Bibliothek liefern
bytegleich dieselbe Ausgabe wie bisher. `englisch` ersetzt an der Ausgabegrenze ganze Zeilen des festen Gerüsts (Kommentare,
Docstrings, Meldungen, Beschriftungen der Browser-Rahmen), eine Zeile durch genau eine Zeile; Zeilen mit Daten des Programms
kommen nicht vor. Seiten, die das Programm selbst ausgibt (`seite`, `seite_js`), bleiben, wie das Programm sie schreibt.

`tests/test_kaizen_zieltext.py` verlangt für jeden Befehl in jedem Ziel eine Fassung ohne deutsche Reste und prüft, dass
beide Fassungen gleich rechnen.
"""
from __future__ import annotations

import re

#: Ziele, deren Text das Programm selbst liefert
UNVERAENDERT = frozenset({"vm", "seite", "seite_js"})
_ZAHL = re.compile(r"Start mit Block (\d+), Rücklesen\. \*/$")

ZEILEN: dict[str, str] = {
    '/* Ausnahmen (TRY, ENDTRY, THROW): Handler-Keller neben Stapel und Aufrufkeller. */':
        '/* Exceptions (TRY, ENDTRY, THROW): handler stack next to the value stack and the call stack. */',
    'int sp0;                    /* Stapeltiefe vor dem laufenden Befehl */':
        'int sp0;                    /* stack depth before the current instruction */',
    '/* Code eines fangbaren Fehlers oder 0 */':
        '/* code of a catchable error or 0 */',
    '/* Jedes Produkt wird einzeln gerundet: wo der Übersetzer Multiplizieren und Addieren verschmelzen darf, hält volatile':
        '/* Every product is rounded on its own: where the compiler may fuse multiply and add, volatile keeps',
    '* die Zwischenwerte auseinander. */':
        '* the intermediate values apart. */',
    '/* Fähigkeiten zeit und zufall des Katalogs kaizen.fremd/1 (Kennungen 19 bis 21) */':
        '/* Capabilities zeit (time) and zufall (random) of the catalogue kaizen.fremd/1 (ids 19 to 21) */',
    '"""Obere 64 Bit des vorzeichenlosen 128-Bit-Produkts."""':
        '"""Upper 64 bits of the unsigned 128-bit product."""',
    '"""Einen Feldbefehl ausführen; `args` in Stapelreihenfolge (unterstes zuerst). Liefert die zusätzlichen Schritte."""':
        '"""Run an array instruction; `args` in stack order (lowest first). Returns the additional steps."""',
    "ausgabe.textContent += '\\nFehler: ' + error.message;":
        "ausgabe.textContent += '\\nError: ' + error.message;",
    '/* Erzeugt aus einem KAIZEN-ISA-Teil (.kiz). Nicht von Hand ändern --':
        '/* Generated from a KAIZEN ISA part (.kiz). Do not edit by hand --',
    '* Änderungen gehören in die KAIZEN-Quelle, nicht hierher.':
        '* changes belong in the KAIZEN source, not here.',
    '* Semantik wie die KAIZEN-VM, mit EINER benannten Abweichung: hier wird':
        '* Semantics like the KAIZEN VM, with ONE named deviation: this code',
    '* mit int64_t gerechnet, die VM rechnet unbegrenzt. Ab |x| >= 2^63':
        '* computes with int64_t, the VM computes without bounds. From |x| >= 2^63',
    '* laufen die beiden auseinander.':
        '* on the two diverge.',
    '/* derselbe schlichte Belegungsplan wie in der VM --':
        '/* the same simple allocation plan as in the VM --',
    '* Blöcke werden wiederverwendet, aber nicht verschmolzen. Ein':
        '* blocks are reused but not merged. A KAIZEN',
    '* KAIZEN-Programm ist eine Berechnung, kein Dauerläufer. */':
        '* program is a computation, not a long-running process. */',
    'int     heap_used[KZ_HEAP_BLOCKS];   /* 1 = belegt, 0 = frei */':
        'int     heap_used[KZ_HEAP_BLOCKS];   /* 1 = used, 0 = free */',
    '/* Ein double liegt als IEEE-754-Bitmuster in einer Zelle.':
        '/* A double is stored as an IEEE 754 bit pattern in one cell.',
    '* `memcpy` statt Zeiger-Umdeutung: Letzteres verletzt die':
        '* `memcpy` instead of pointer reinterpretation: the latter breaks the',
    '* Alias-Regeln und darf vom Übersetzer wegoptimiert werden. */':
        '* aliasing rules and may be optimised away by the compiler. */',
    '/* C436 (07.10.): `-a` auf INT64_MIN ist Überlauf (undefiniert, in der':
        '/* C436 (07.10.): `-a` on INT64_MIN is overflow (undefined, in',
    'Praxis wieder INT64_MIN -- also noch negativ, keine Betragsbildung). Die':
        'practice INT64_MIN again -- still negative, no absolute value). The',
    'Beträge deshalb in uint64_t bilden, wo Überlauf wohldefiniert umläuft':
        'magnitudes are therefore formed in uint64_t, where overflow wraps in a defined way',
    '(ADR-0303), und die Vorzeichenkorrektur ebenso unsigned -- der':
        '(ADR-0303), and the sign correction is unsigned as well -- the',
    'Rückumlauf nach int64_t liefert INT64_MIN für den einen Fall, in dem':
        'wrap back to int64_t yields INT64_MIN for the one case in which',
    'der Betrag (2^63) selbst nicht mehr positiv passt (INT64_MIN/-1). */':
        'the magnitude (2^63) itself no longer fits as a positive value (INT64_MIN/-1). */',
    '/* P4 (10.10., QA zu C436): `a - b * kz_tdiv(a, b)` ist bei INT64_MIN MOD -1':
        '/* P4 (10.10., QA on C436): for INT64_MIN MOD -1, `a - b * kz_tdiv(a, b)` is',
    'selbst wieder signed Überlauf (b * q = -1 * INT64_MIN, formal UB), obwohl das':
        'itself signed overflow again (b * q = -1 * INT64_MIN, formally UB), although the',
    'Ergebnis (0) nie überläuft. Dieselbe unsigned-Rechnung wie `kz_tdiv`, ohne den':
        'result (0) never overflows. The same unsigned computation as `kz_tdiv`, without the',
    'Umweg über die Multiplikation. */':
        'detour via the multiplication. */',
    '/* Arduino-Aussenwelt: OUT geht als Dezimalzahl je Zeile auf Serial (volle 64 Bit, nicht `long`). */':
        '/* Arduino world outside: OUT goes to Serial as a decimal number per line (full 64 bits, not `long`). */',
    'void loop() { /* eine Berechnung, keine Schleife -- siehe oben */ }':
        'void loop() { /* one computation, no loop -- see above */ }',
    'kz_push(s, 0); /* TID: ein Programm, ein Thread */':
        'kz_push(s, 0); /* TID: one program, one thread */',
    '# Erzeugt aus einem KAIZEN-ISA-Teil (.kiz). Nicht von Hand aendern --':
        '# Generated from a KAIZEN ISA part (.kiz). Do not edit by hand --',
    '# Aenderungen gehoeren in die KAIZEN-Quelle, nicht hierher.':
        '# changes belong in the KAIZEN source, not here.',
    '# Semantik wie kaizen/semantik.py (ADR-0303): 64 Bit mit definiertem':
        '# Semantics like kaizen/semantik.py (ADR-0303): 64 bits with defined',
    '# Umlauf. Gleitkommazellen tragen hier eine Dezimaldarstellung statt':
        '# wrap-around. Floating-point cells carry a decimal representation here instead',
    '# eines Bitmusters (siehe Moduldoku shell_targets.py).':
        '# of a bit pattern (see the module documentation of shell_targets.py).',
    '# Logisch rechts schieben (64 Bit): Weite >= 64 ergibt 0. Der einzige':
        '# Logical shift right (64 bits): a width >= 64 gives 0. The only',
    '# Trick, der in reiner 64-Bit-Zweierkomplement-Arithmetik ohne eine':
        "# trick that is needed in pure 64-bit two's complement arithmetic without an",
    '# vorzeichenlose Zelle noetig ist -- einmal arithmetisch um 1 schieben':
        '# unsigned cell -- shift arithmetically by 1 once',
    '# (das Vorzeichenbit faellt dabei weg, da es danach maskiert wird),':
        '# (the sign bit drops out, as it is masked afterwards),',
    '# dann den Rest gewoehnlich (das Ergebnis ist ab hier nichtnegativ).':
        '# then the rest as usual (the result is non-negative from here on).',
    '# Vorzeichenloser Vergleich ueber den Vorzeichenbit-Kippgriff: das':
        '# Unsigned comparison via the sign-bit flip: flipping',
    '# Umdrehen des Vorzeichenbits macht aus der unsigned- die signed-':
        '# the sign bit turns the unsigned order into the signed',
    "# Ordnung (Hacker's Delight).":
        "# order (Hacker's Delight).",
    '# Vorzeichenlose Division/Modulo (64 Bit): restaurierende Bit-fuer-Bit-':
        '# Unsigned division/modulo (64 bits): restoring bit-by-bit',
    '# Division -- die einzige Form, die ohne eine 128-Bit- oder eine echte':
        '# division -- the only form that works without a 128-bit or a real',
    '# vorzeichenlose Zelle auskommt.':
        '# unsigned cell.',
    'kz_sext() {  # $1=wert $2=breite -> KZ_R':
        'kz_sext() {  # $1=value $2=width -> KZ_R',
    '# Gleitkomma ueber awk (siehe Moduldoku): Zellen tragen hier eine':
        '# Floating point via awk (see module documentation): cells carry a',
    '# Dezimaldarstellung, kein Bitmuster.':
        '# decimal representation here, not a bit pattern.',
    '# Ein Unicodepunkt als UTF-8-Bytes ausgeben. `printf %b` dieses Bash-Baus':
        '# Print a Unicode code point as UTF-8 bytes. `printf %b` of this Bash build',
    '# (Cygwin) kennt `\\u`/`\\U` nicht (gibt sie unveraendert als Text aus,':
        '# (Cygwin) does not know `\\u`/`\\U` (it prints them unchanged as text,',
    '# gemessen) -- `\\xHH`-Byte-Escapes dagegen schon. Deshalb wird die':
        '# measured) -- but it does know `\\xHH` byte escapes. That is why the',
    '# UTF-8-Folge selbst berechnet statt dem Escape ueberlassen.':
        '# UTF-8 sequence is computed here instead of being left to the escape.',
    'rem Erzeugt aus einem KAIZEN-ISA-Teil (.kiz). Nicht von Hand aendern --':
        'rem Generated from a KAIZEN ISA part (.kiz). Do not edit by hand --',
    'rem Aenderungen gehoeren in die KAIZEN-Quelle, nicht hierher.':
        'rem changes belong in the KAIZEN source, not here.',
    'rem Semantik wie kaizen/semantik.py (ADR-0303), hier auf die 32 Bit von':
        'rem Semantics like kaizen/semantik.py (ADR-0303), here on the 32 bits of',
    'rem Befund P1 (05.10. 15:2x), empirisch nachvollzogen: `if "%~1"=="" ...` und':
        'rem Finding P1 (05.10. 15:2x), reproduced empirically: a quoted test of the first',
    'rem `set "ARG_!ARGC!=%~1"` setzen eine Eingabe in eine angefuehrte Zeile ein -- ein':
        'rem argument and a quoted assignment put an input into a quoted line -- an',
    'rem Argument mit einem eingebetteten `"` bricht die Anfuehrung, ein folgendes `&` haengt':
        'rem argument with an embedded quotation mark breaks the quoting, a following',
    'rem einen beliebigen Befehl an (gemessen: `1" & echo x >datei & echo "` legte wirklich':
        'rem ampersand appends any command (measured: a marker file was really',
    'rem eine Datei an). `for %%A in (%1) do ...` (ohne Anfuehrungszeichen) liest den Wert':
        'rem created that way). A FOR loop over the argument without quotation marks reads the value',
    'rem dagegen nur als Text in eine Variable ein, ohne ihn als Befehlszeile neu zu lesen --':
        'rem only as text into a variable, without reading it as a command line again --',
    'rem damit laesst sich auch "keine weiteren Argumente" gefahrlos feststellen. Erst NACH':
        'rem so the case of no further arguments can be detected safely as well. Only AFTER',
    'rem der Pruefung gegen ein reines Zahlenmuster (per `findstr`, ebenfalls ungefuehrt) darf':
        'rem the check against a pure number pattern (with findstr, also unquoted) may',
    'rem der Wert in eine angefuehrte Zuweisung -- dann kann er kein Anfuehrungszeichen und':
        'rem the value go into a quoted assignment -- then it can no longer contain a quotation mark',
    'rem kein `&`/`|` mehr enthalten.':
        'rem and no ampersand or pipe.',
    'rem Befund P3 (05.10. 15:5x), gemessen: eine Zahl in Anfuehrungszeichen (etwa aus':
        'rem Finding P3 (05.10. 15:5x), measured: a number in quotation marks (for example from',
    'rem `cmd /s /c ""p.bat" "21""`) traegt die Anfuehrungszeichen wirklich in %1 -- das reine':
        'rem a call through cmd /s /c) really carries the quotation marks in the argument -- the pure',
    'rem Zahlenmuster ohne sie lehnt sie dann faelschlich ab (Bedienfehler, keine Luecke). Das':
        'rem number pattern without them then rejects it wrongly (a usage error, not a gap). The',
    'rem Muster erlaubt deshalb hoechstens ein Anfuehrungszeichen vorn und hinten (dreifaches':
        'rem pattern therefore allows at most one quotation mark in front and behind (a triple',
    'rem Anfuehrungszeichen escaped eines innerhalb der findstr-Anfuehrung); erst NACH dieser':
        'rem quotation mark escapes one inside the findstr quoting); only AFTER this',
    'rem Pruefung wird ein etwaiges Anfuehrungszeichen aus der sicher eingelesenen Kopie':
        'rem check a possible quotation mark is removed from the safely read copy',
    'rem entfernt (`%%VAR:"=%%` ohne umschliessende Anfuehrung -- an dieser Stelle gefahrlos,':
        'rem (a replacement without enclosing quotation marks -- safe at this point,',
    'rem weil das Muster bereits bestaetigt hat, dass nur Ziffern, `-` und `"` enthalten sind).':
        'rem because the pattern has already confirmed that only digits, minus and quotation marks occur).',
    'rem **Gemessen**: `%%~A` (Tilde-Modifikator) im `for`, probiert als Weg, die Anfuehrung':
        'rem **Measured**: the tilde modifier in the FOR loop, tried as a way to remove the quoting',
    'rem schon beim Einlesen zu entfernen, war selbst angreifbar -- ein Wert mit einem blossen':
        'rem while reading, was itself open to attack -- a value with a bare',
    'rem `&` erzeugte trotzdem die Markerdatei (vermutlich eine eigene Neuauswertung des':
        'rem ampersand still created the marker file (probably a re-evaluation by the',
    'rem Tilde-Modifikators). `%%A` ohne Tilde ist die gepruefte, sichere Form.':
        'rem tilde modifier). The variable without a tilde is the checked, safe form.',
    'rem `exit /b` beendet nur den naechsten `call`, nicht das ganze Skript':
        'rem A plain exit /b only ends the nearest CALL, not the whole script',
    'rem (**gemessen**: der Lauf lief nach einem ausgeloesten Fehler munter':
        'rem (**measured**: the run continued cheerfully after an error was raised,',
    'rem weiter, mit stehengebliebenem Zustand) -- dieses Ziel laeuft immer':
        'rem with stale state) -- this target always runs',
    'rem als eigener Prozess (cmd /c), deshalb beendet das blosse `exit` ohne':
        'rem as a process of its own (cmd /c), so the plain exit without',
    'rem `/b` wirklich alles, unabhaengig von der Aufruftiefe.':
        'rem /b really ends everything, regardless of the call depth.',
    'rem Jede Subroutine unten kopiert %1/%2/... zuerst mit blossem `set`':
        'rem Every subroutine below first copies its parameters with a plain SET',
    'rem (Text, keine Auswertung) in eigene Variablen -- **gemessen**: ein':
        'rem (text, no evaluation) into variables of its own -- **measured**: a',
    'rem Parameterwert wie INT32_MIN (-2147483648), direkt als Text in einen':
        'rem parameter value such as INT32_MIN (-2147483648), put directly as text into a',
    'rem `set /a`-Ausdruck oder einen `if`-Vergleich eingesetzt, trifft dieselbe':
        'rem SET /A expression or an IF comparison, falls into the same',
    'rem Falle wie der Literal `-2147483648` im Quelltext (die positive Zahl':
        'rem trap as the literal -2147483648 in the source (the positive number',
    'rem 2147483648 wird vor der Vorzeichenumkehr geprueft und ist zu gross).':
        'rem 2147483648 is checked before the sign is flipped and is too large).',
    'rem Eine vorher per `set /a` zugewiesene Variable hat dieses Problem nicht':
        'rem A variable assigned beforehand with SET /A does not have this problem',
    'rem -- deshalb erst kopieren, dann ausschliesslich mit der Kopie rechnen.':
        'rem -- so copy first, then compute only with the copy.',
    'rem %1=wert (als Bitmuster) -> RESULT':
        'rem 1=value (as a bit pattern), result in RESULT',
    'rem %1=wert -> RESULT':
        'rem 1=value, result in RESULT',
    'rem %1=a %2=b -> RESULT (1 wenn a<b vorzeichenbehaftet, sonst 0).':
        'rem 1=a 2=b, RESULT (1 if a is less than b signed, otherwise 0).',
    'rem Gemessen (ZEN-117, 05.10.): "if %%a%% lss %%b%%" ist in cmd.exe falsch,':
        'rem Measured (ZEN-117, 05.10.): the LSS comparison of two variables is wrong in cmd.exe',
    'rem sobald BEIDE Operanden im Betrag >= 2^30 liegen (1073741823 noch':
        'rem as soon as BOTH operands are at least 2 to the power of 30 in magnitude (1073741823 still',
    'rem richtig, 1073741824 schon falsch) -- unabhaengig vom Vorzeichen. Ein':
        'rem right, 1073741824 already wrong) -- regardless of the sign. A',
    'rem Vergleich gegen die Konstante 0 bleibt dagegen bei jedem Betrag':
        'rem comparison with the constant 0, however, stays right for every',
    'rem richtig (bis INT32_MIN/MAX geprueft). Deshalb hier zuerst das':
        'rem magnitude (checked up to INT32_MIN/MAX). So first separate the',
    'rem Vorzeichen trennen (a^b<0 heisst unterschiedliches Vorzeichen) und':
        'rem signs here (a xor b negative means different signs) and',
    'rem nur bei gleichem Vorzeichen subtrahieren (dort kann a-b nicht':
        'rem subtract only if the signs are equal (a-b cannot overflow there)',
    'rem ueberlaufen) -- jede Teilpruefung vergleicht nur noch gegen 0.':
        'rem -- every partial check only compares with 0.',
    'rem %1=a %2=b -> UQ, UR (vorzeichenlose 32-Bit-Division, restaurierend).':
        'rem 1=a 2=b, UQ, UR (unsigned 32-bit division, restoring).',
    'rem Eigene Namen (KZ_UA/KZ_UB), nicht KZ_P1/KZ_P2 -- diese Routine ruft':
        'rem Names of its own (KZ_UA/KZ_UB), not KZ_P1/KZ_P2 -- this routine itself',
    'rem selbst :KZ_SLT32 auf, das KZ_P1/KZ_P2 fuer seine eigenen Parameter':
        'rem calls the label KZ_SLT32, which overwrites KZ_P1/KZ_P2 for its own parameters',
    'rem ueberschreibt (**gemessen**: ohne eigene Namen wurde das Bit nach dem':
        'rem (**measured**: without names of its own the bit was always 0 after the',
    'rem ersten Durchlauf immer 0, weil KZ_P1 auf den SLT32-Parameter zeigte).':
        'rem first pass, because KZ_P1 pointed to the SLT32 parameter).',
    '/* Erzeugt aus einem KAIZEN-ISA-Teil (.kiz). Nicht von Hand ändern.':
        '/* Generated from a KAIZEN ISA part (.kiz). Do not edit by hand.',
    '* CUDA-Ziel: ein Programm je Thread. Thread t liest Zeile t des Eingabefelds, schreibt Zeile t des':
        '* CUDA target: one program per thread. Thread t reads row t of the input field, writes row t of the',
    '* Ausgabefelds. Mit nvcc entsteht der Kernel; ohne CUDA ist dieselbe Datei gewöhnliches C++ und die':
        '* output field. With nvcc this becomes the kernel; without CUDA the same file is ordinary C++ and the',
    '* Thread-Schleife läuft auf der CPU (Rückfall für die Rundreise gegen die KAIZEN-VM).':
        '* thread loop runs on the CPU (fallback for the round trip against the KAIZEN VM).',
    '* Abweichung von der VM wie im C-Ziel: int64_t statt unbegrenzter Zahlen.':
        '* Deviation from the VM as in the C target: int64_t instead of unbounded numbers.',
    '/* Der Kernel: Thread t = blockIdx.x * blockDim.x + threadIdx.x bearbeitet Zeile t. */':
        '/* The kernel: thread t = blockIdx.x * blockDim.x + threadIdx.x processes row t. */',
    '/* Wirtsrahmen: liest von stdin `n n_in` und danach n * n_in Zahlen; druckt je Thread eine Zeile':
        '/* Host frame: reads `n n_in` from stdin and then n * n_in numbers; prints one line per thread',
    '* `status n_out wert ...`. Mit CUDA: Speicher auf der Karte, Start mit Block 256, Rücklesen. */':
        '* `status n_out value ...`. With CUDA: memory on the card, start with block 256, read back. */',
    'if (!in || !out || !n_out || !status) { fprintf(stderr, "kaizen-cuda: kein Speicher\\n"); return 2; }':
        'if (!in || !out || !n_out || !status) { fprintf(stderr, "kaizen-cuda: no memory\\n"); return 2; }',
    'if (scanf("%lld", &wert) != 1) { fprintf(stderr, "kaizen-cuda: zu wenige Eingaben\\n"); return 2; }':
        'if (scanf("%lld", &wert) != 1) { fprintf(stderr, "kaizen-cuda: too few inputs\\n"); return 2; }',
    'fprintf(stderr, "kaizen-cuda: cudaMalloc gescheitert\\n"); return 3; }':
        'fprintf(stderr, "kaizen-cuda: cudaMalloc failed\\n"); return 3; }',
    'if (cudaDeviceSynchronize() != cudaSuccess) { fprintf(stderr, "kaizen-cuda: Kernel gescheitert\\n"); return 3; }':
        'if (cudaDeviceSynchronize() != cudaSuccess) { fprintf(stderr, "kaizen-cuda: Kernel failed\\n"); return 3; }',
    '<html lang="de">':
        '<html lang="en">',
    '<form id="form"><input id="eingabe" autocomplete="off" autofocus aria-label="Eingabe"><button>Senden</button></form>':
        '<form id="form"><input id="eingabe" autocomplete="off" autofocus aria-label="Input"><button>Send</button></form>',
    '<p class="hinweis">Dasselbe KAIZEN-Programm läuft auch als native EXE und als Python-Skript.</p>':
        '<p class="hinweis">The same KAIZEN program also runs as a native EXE and as a Python script.</p>',
    '// Erzeugt aus einem KAIZEN-ISA-Teil (.kiz). Nicht von Hand ändern.':
        '// Generated from a KAIZEN ISA part (.kiz). Do not edit by hand.',
    '// BigInt, damit die Semantik der KAIZEN-VM exakt erhalten bleibt.':
        '// BigInt, so that the semantics of the KAIZEN VM are preserved exactly.',
    '// Ein double liegt als IEEE-754-Bitmuster in einer Zelle.':
        '// A double is stored as an IEEE 754 bit pattern in one cell.',
    '// `DataView` ist der Weg, in JavaScript an diese Bits zu kommen.':
        '// `DataView` is the way to get at these bits in JavaScript.',
    '// Derselbe schlichte Belegungsplan wie in der VM.':
        '// The same simple allocation plan as in the VM.',
    "if (k < 0) { ausgabe.textContent += '\\nFehler: Ausgabe ohne Rundenende'; ende = true; return; }":
        "if (k < 0) { ausgabe.textContent += '\\nError: output without end of round'; ende = true; return; }",
    "if (ende) { feld.disabled = true; ausgabe.textContent += '\\n(Ende)'; }":
        "if (ende) { feld.disabled = true; ausgabe.textContent += '\\n(end)'; }",
    'const regw = new Map(), regv = new Map();   // Register: Platz -> Breite in Bit, Platz -> Wert':
        'const regw = new Map(), regv = new Map();   // registers: slot -> width in bits, slot -> value',
    '/* UTF-8 -> Zeichen; ungültige Bytes werden als Ersatzzeichen U+FFFD gelesen */':
        '/* UTF-8 -> characters; invalid bytes are read as the replacement character U+FFFD */',
    'printf("\\n(Enter schliesst das Fenster)");':
        'printf("\\n(Enter closes the window)");',
    'if (i + 2 >= s.outc) { fprintf(stderr, "\\nkaizen: Ausgabe ohne Rundenende\\n"); kz_warten(); return 1; }':
        'if (i + 2 >= s.outc) { fprintf(stderr, "\\nkaizen: output without end of round\\n"); kz_warten(); return 1; }',
    'fprintf(stderr, "\\nkaizen: Zustand passt nicht\\n"); kz_warten(); return 1;':
        'fprintf(stderr, "\\nkaizen: state does not fit\\n"); kz_warten(); return 1;',
    '"""Erzeugt aus einem KAIZEN-Programm (.kiz): Dialog im Terminal. Aufruf: python <datei>.py"""':
        '"""Generated from a KAIZEN program (.kiz): dialog in the terminal. Call: python <file>.py"""',
    '# Standardbibliothek, INNERHALB der Funktion: der erzeugte Code':
        '# Standard library, INSIDE the function: the generated code',
    '# bleibt damit eine einzelne, kopierbare Funktion ohne':
        '# thus stays a single function that can be copied, without',
    '# Modulkopf -- und ohne jede Abhängigkeit von diesem Paket.':
        '# a module header -- and without any dependency on this package.',
    '# Ein double liegt als IEEE-754-Bitmuster in einer Zelle --':
        '# A double is stored as an IEEE 754 bit pattern in one cell --',
    '# die Zelle bleibt damit typfrei, so wie in der VM.':
        '# the cell thus stays type-free, just as in the VM.',
    '"""Die Schiebeweite, vorzeichenlos gelesen.':
        '"""The shift width, read unsigned.',
    'Es gibt keine negative Weite: `-1` ist 2⁶⁴-1 und damit ≥ 64, also':
        'There is no negative width: `-1` is 2⁶⁴-1 and thus ≥ 64, that is',
    'der Randfall, den die Regeln unten behandeln.':
        'the boundary case which the rules below handle.',
    '"""Auf die Wortbreite bringen, vorzeichenbehaftet gelesen."""':
        '"""Bring to the word width, read as signed."""',
    '"""`-INT64_MIN` passt nicht in 64 Bit -- Umlauf, wieder INT64_MIN."""':
        '"""`-INT64_MIN` does not fit into 64 bits -- wrap-around, INT64_MIN again."""',
    '"""Ganzzahldivision, zur Null gerundet (wie C99 und wie `tdiv` in':
        '"""Integer division, rounded toward zero (like C99 and like `tdiv` in',
    'den Backends).':
        'the backends).',
    '`INT64_MIN / -1` ist in C undefiniert; hier festgelegt als Umlauf.':
        '`INT64_MIN / -1` is undefined in C; defined as wrap-around here.',
    '"""Rest mit dem Vorzeichen des Dividenden -- passend zu `div`,':
        '"""Remainder with the sign of the dividend -- matching `div`,',
    'sodass `div(a,b) * b + mod(a,b) == a` gilt (im Rahmen des Umlaufs)."""':
        'so that `div(a,b) * b + mod(a,b) == a` holds (within the wrap-around)."""',
    '"""`abs(INT64_MIN)` passt nicht -- Umlauf, wieder INT64_MIN."""':
        '"""`abs(INT64_MIN)` does not fit -- wrap-around, INT64_MIN again."""',
    '"""Links schieben. Weite ≥ 64 ergibt 0 (in C undefiniert)."""':
        '"""Shift left. A width ≥ 64 gives 0 (undefined in C)."""',
    '"""Logisch rechts schieben, Nullen nach. Weite ≥ 64 ergibt 0."""':
        '"""Logical shift right, filling with zeros. A width ≥ 64 gives 0."""',
    '"""Arithmetisch rechts schieben, Vorzeichen nach.':
        '"""Arithmetic shift right, filling with the sign.',
    'Weite ≥ 64 ergibt **0 oder -1**, je nach Vorzeichen -- das Ergebnis,':
        'A width ≥ 64 gives **0 or -1**, depending on the sign -- the result',
    'das ein unbegrenztes Schieben hätte.':
        'that an unbounded shift would have.',
    '"""Führende Nullen. Für 0 sind es alle 64."""':
        '"""Leading zeros. For 0 it is all 64."""',
    '"""Vorzeichenerweiterung aus `bits` Bit."""':
        '"""Sign extension from `bits` bits."""',
    '"""Vorzeichenlos auf 32 Bit beschneiden -- das Ergebnis ist nie':
        '"""Cut to 32 bits unsigned -- the result is never',
    'negativ, anders als bei `sext32`."""':
        'negative, unlike `sext32`."""',
    '# Derselbe schlichte Belegungsplan wie in der VM: Blöcke werden':
        '# The same simple allocation plan as in the VM: blocks are',
    '# wiederverwendet, aber nicht verschmolzen.':
        '# reused but not merged.',
    'regw, regv = {}, {}   # Register: Platz -> Breite in Bit, Platz -> Wert':
        'regw, regv = {}, {}   # registers: slot -> width in bits, slot -> value',
    '<p class="hint">Erzeugt aus einem KAIZEN-ISA-Teil. Rechnet mit BigInt und':
        '<p class="hint">Generated from a KAIZEN ISA part. Computes with BigInt and',
    'liefert damit exakt dasselbe wie die KAIZEN-VM.</p>':
        'thus delivers exactly the same as the KAIZEN VM.</p>',
    '<label>Eingaben (durch Leerzeichen getrennt):':
        '<label>Inputs (separated by spaces):',
    '<button id="run" type="button">Ausf&uuml;hren</button>':
        '<button id="run" type="button">Run</button>',
    '<output id="result">noch nicht ausgef&uuml;hrt</output>':
        '<output id="result">not run yet</output>',
    ": '(keine Ausgabe) Ergebnis: ' + String(res.result);":
        ": '(no output) result:' + String(res.result);",
    "target.textContent = 'Fehler: ' + error.message;":
        "target.textContent = 'Error: ' + error.message;",
    '<form id="form"><input id="eingabe" autocomplete="off" autofocus inputmode="numeric"><button>Eingabe</button></form>':
        '<form id="form"><input id="eingabe" autocomplete="off" autofocus inputmode="numeric"><button>Enter</button></form>',
    '<p class="hinweis">Die Spiellogik ist ein KAIZEN-Programm und rechnet jedes Bild neu.<br>':
        '<p class="hinweis">The game logic is a KAIZEN program and computes every frame anew.<br>',
    'Maus/Finger, Pfeiltasten oder WASD · Leertaste: Start / Aktion · P: Pause</p>':
        'Mouse/finger, arrow keys or WASD · space bar: start / action · P: pause</p>',
    "throw new Error('unbekannter Zeichenbefehl ' + c);":
        "throw new Error('unknown drawing command' + c);",
    "stand.textContent = 'Fehler: ' + error.message;":
        "stand.textContent = 'Error: ' + error.message;",
    "stand.textContent = 'Punkte ' + punkte + (vorbei ? ' -- vorbei, Leertaste startet neu' : '')":
        "stand.textContent = 'Points ' + punkte + (vorbei ? ' -- over, space bar restarts' : '')",
    "+ ' · ' + res.steps + ' KAIZEN-Schritte · ' + (performance.now() - t0).toFixed(1) + ' ms';":
        "+ ' · ' + res.steps + ' KAIZEN steps· ' + (performance.now() - t0).toFixed(1) + ' ms';",
    '# Umlauf, nachgebildet mit [System.Numerics.BigInteger] -- jede':
        '# wrap-around, reproduced with [System.Numerics.BigInteger] -- every',
    '# Instruktion maskiert selbst, genau wie die normative Semantik.':
        '# instruction masks itself, exactly like the normative semantics.',
    '"""Erzeugt aus einem KAIZEN-Programm (.kiz). Aufruf: python <datei>.py [Zahlen ...]"""':
        '"""Generated from a KAIZEN program (.kiz). Call: python <file>.py [numbers ...]"""',
    '<p class="hinweis">Die Spiellogik ist ein KAIZEN-Programm und läuft je Takt einmal.<br>':
        '<p class="hinweis">The game logic is a KAIZEN program and runs once per tick.<br>',
    'Pfeiltasten oder WASD · Leertaste: Aktion / neu · P: Pause</p>':
        'Arrow keys or WASD · space bar: action / restart · P: pause</p>',
    '<p id="stand">Punkte 0</p>':
        '<p id="stand">Points 0</p>',
    "stand.textContent = 'Punkte ' + punkte + (status === 1n ? ' -- vorbei, Leertaste startet neu' : '')":
        "stand.textContent = 'Points ' + punkte + (status === 1n ? ' -- over, space bar restarts' : '')",
    "+ ' · Takt ' + takt + ' · ' + res.steps + ' KAIZEN-Schritte';":
        "+ ' · tick ' + takt + ' · ' + res.steps + ' KAIZEN steps';",
    '<div class="kopf" id="kopf">Diese Seite schreibt ein KAIZEN-Programm: jede Ausgabe ist ein Zeichen.</div>':
        '<div class="kopf" id="kopf">This page is written by a KAIZEN program: every output is one character.</div>',
    "document.getElementById('kopf').textContent += ' ' + res.output.length + ' Zeichen, ' + res.steps + ' Schritte.';":
        "document.getElementById('kopf').textContent += ' ' + res.output.length + ' characters, ' + res.steps + ' steps.';",
    "document.getElementById('kopf').textContent = 'Fehler: ' + error.message;":
        "document.getElementById('kopf').textContent = 'Error: ' + error.message;",
    "/* eine einzelne Ausgabe ist immer eine Zahl (werkstatt._als_text, 01.11.2026: 42 druckte '*') */":
        "/* a single output is always a number (werkstatt._als_text, 01.11.2026: 42 printed '*') */",
    '<title>KAIZEN-Webseite</title>':
        '<title>KAIZEN web page</title>',
    '<h1>KAIZEN-Webseite</h1>':
        '<h1>KAIZEN web page</h1>',
    '<iframe id="seite" sandbox title="KAIZEN-Webseite"></iframe>':
        '<iframe id="seite" sandbox title="KAIZEN web page"></iframe>',
    '<title>KAIZEN-Programm</title>':
        '<title>KAIZEN program</title>',
    '<h1>KAIZEN-Programm</h1>':
        '<h1>KAIZEN program</h1>',
    '<iframe id="seite" sandbox title="KAIZEN-Programm"></iframe>':
        '<iframe id="seite" sandbox title="KAIZEN program"></iframe>',
    '<title>KAIZEN-Spiel</title>':
        '<title>KAIZEN game</title>',
    '<h1>KAIZEN-Spiel</h1>':
        '<h1>KAIZEN game</h1>',
    '<iframe id="seite" sandbox title="KAIZEN-Spiel"></iframe>':
        '<iframe id="seite" sandbox title="KAIZEN game"></iframe>',
    '<title>KAIZEN-Leinwand</title>':
        '<title>KAIZEN canvas</title>',
    '<h1>KAIZEN-Leinwand</h1>':
        '<h1>KAIZEN canvas</h1>',
    '<iframe id="seite" sandbox title="KAIZEN-Leinwand"></iframe>':
        '<iframe id="seite" sandbox title="KAIZEN canvas"></iframe>',
    '<title>KAIZEN-Konsole</title>':
        '<title>KAIZEN console</title>',
    '<h1>KAIZEN-Konsole</h1>':
        '<h1>KAIZEN console</h1>',
    '<iframe id="seite" sandbox title="KAIZEN-Konsole"></iframe>':
        '<iframe id="seite" sandbox title="KAIZEN console"></iframe>',
    '<title>KAIZEN-Dialog</title>':
        '<title>KAIZEN dialog</title>',
    '<h1>KAIZEN-Dialog</h1>':
        '<h1>KAIZEN dialog</h1>',
    '<iframe id="seite" sandbox title="KAIZEN-Dialog"></iframe>':
        '<iframe id="seite" sandbox title="KAIZEN dialog"></iframe>',
}


def zeile(text: str) -> str:
    """Eine Zeile auf Englisch (Einrückung bleibt); unbekannte Zeilen unverändert."""
    kern = text.strip()
    treffer = ZEILEN.get(kern)
    if treffer is None:
        m = _ZAHL.search(kern)
        if m is None:
            return text
        treffer = ZEILEN[kern.replace(f"Block {m.group(1)},", "Block 256,")].replace("block 256,", f"block {m.group(1)},")
    return text.replace(kern, treffer, 1)


def englisch(ziel: str, quelltext: str) -> str:
    """Der erzeugte Quelltext mit englischen Kommentaren und Beschriftungen; gleiche Zeilenzahl, gleiche Anweisungen."""
    if ziel in UNVERAENDERT:
        return quelltext
    return "\n".join(zeile(z) for z in quelltext.split("\n"))


__all__ = ["UNVERAENDERT", "ZEILEN", "englisch", "zeile"]
