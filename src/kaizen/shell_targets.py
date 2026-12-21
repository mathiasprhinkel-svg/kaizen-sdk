# SPDX-License-Identifier: Apache-2.0
"""KAIZEN-Backends: Bash, PowerShell, Batch (ZEN-117).

Owner 05.10. 14:0x: „Neues kiz Target: bat/bash/powershell.“ Derselbe
Bauplan wie bei `targets.py` -- aus dem **Bitcode**:
eine Zustandsmaschine mit `pc`-Verteiler, Stapel, Speicher und
Aufrufkeller. Registerbefehle (``RALLOC`` und Verwandte) bildet **kein**
Ziel hier ab -- wie bei den anderen Nicht-VM-Zielen (`_parsed` in
`targets.py` lehnt sie ab).

Normative Semantik ist seit ADR-0303 `kaizen/semantik.py`: 64 Bit mit
definiertem Umlauf, nicht Pythons unbegrenzte Ganzzahlen. Die Backends
hier sind **gegen diese Datei** entworfen (nicht nur gegen `targets.py`,
dessen C- und JavaScript-Ziele selbst noch nicht vollstaendig konform
sind, ADR-0303 Stufe 1).

Wertebereich je Ziel
---------------------
=============  ============================  ========================================
Ziel           Zahlen                        Abweichung von der normativen Semantik
=============  ============================  ========================================
``powershell`` ``[System.Numerics.BigInteger]`` keine -- jede Instruktion maskiert
                                              selbst auf 64 (bzw. 32) Bit, genau wie
                                              `semantik.py` es tut.
``bash``       ``$(( ))``, int64              keine bei der Ganzzahl-ISA -- **gemessen**
                                              per Differenztest gegen `semantik.py`
                                              (0 von 46 Instruktionen weichen ab, siehe
                                              unten): Bash rechnet nativ mit `long` und
                                              läuft bei Überlauf exakt so um wie die
                                              normative Semantik es festlegt
                                              (``INT64_MAX+1`` ergibt ``INT64_MIN``, usw.).
                                              ``F32DEMOTE``/``F32PROMOTE`` abgelehnt
                                              (siehe unten).
``bat``        ``set /a``, int32              ab |x| >= 2^31 (gemessen: `set /a`
                                              rechnet mit vorzeichenbehafteten 32-Bit-
                                              Ganzzahlen und wirft bei Dezimal-
                                              Literalen ausserhalb dieses Bereichs
                                              einen Fehler). Alle 64-Bit-spezifischen
                                              und Gleitkomma-Instruktionen abgelehnt
                                              (siehe unten) -- `set /a` hat keinen
                                              64-Bit- und keinen Gleitkomma-Typ.
=============  ============================  ========================================

Gemessen, nicht angenommen (Owner-Auftrag ZEN-117, Punkt 2)
-------------------------------------------------------------
Mit echten Aufrufen von `cmd.exe /c <datei>.bat` geprüft (nicht aus der
C-Dokumentation übernommen):

* ``set /a`` rundet Division **zur Null** und das Vorzeichen des Rests
  folgt dem Dividenden -- wie die VM (`div`/`mod` in `semantik.py`):
  ``(-7)/2=-3``, ``(-7)%2=-1``, ``7/(-2)=-3``, ``7%(-2)=1``,
  ``(-7)/(-2)=3``, ``(-7)%(-2)=-1``.
* ``INT32_MIN / -1`` und ``INT32_MIN % -1`` werfen in `set /a` einen
  echten Laufzeitfehler (``Ungültige Zahl. Zahlen sind begrenzt auf
  eine Genauigkeit von 32 Bits.``) statt umzulaufen wie die VM es
  festlegt (Umlauf, wieder ``INT32_MIN``). Die Unterroutine ``:KZ_DIVMOD``
  faengt genau diesen einen Fall vorher ab.
* Schiebeweiten behandelt `set /a` bereits **wie die normative
  Semantik**, nicht wie rohe x86-Hardware: ``1<<32`` und ``1<<33``
  ergeben ``0`` (nicht ``1`` bzw. ``2``, wie ein roher Hardware-Schieber
  liefern würde), ``(-1)>>32`` ergibt ``-1``, ``1>>32`` ergibt ``0``,
  auch negative Schiebeweiten (``1<<(-3)`` ergibt ``0``). Deshalb
  braucht `bat` **keine** eigene Breitenprüfung für `SHL`/`SHR`.
* ``if %%a%% lss %%b%%`` (ebenso ``gtr``/``leq``/``geq``) ist in `cmd.exe`
  falsch, sobald **beide** Operanden im Betrag >= 2^30 liegen --
  unabhängig vom Vorzeichen (``1073741823`` noch richtig, ``1073741824``
  schon falsch; ``2000000000 lss -2000000000`` liefert faelschlich
  *wahr*). ``equ``/``neq`` sind davon nicht betroffen, ebenso jeder
  Vergleich, bei dem **ein** Operand klein ist (etwa gegen die Konstante
  0). Die Unterroutine ``:KZ_SLT32`` umgeht das: Vorzeichen zuerst per
  XOR trennen (unterschiedliches Vorzeichen entscheidet sofort),
  gleiches Vorzeichen per Differenz (kann nicht überlaufen) -- jede
  Teilprüfung vergleicht nur noch gegen 0. Alle Vergleichsinstruktionen
  (`LT`, `LE`, `GT`, `GE`, `MIN`, `MAX`, `LTU32`, `GTU32`, `MEMCMP`)
  laufen darüber.
* Ein Parameterwert wie ``-2147483648`` (INT32_MIN), **als Text** über
  ``%1``/``%2`` in eine Unterroutine gereicht und dort direkt in einem
  `set /a`-Ausdruck verwendet, trifft dieselbe Falle wie der Literal
  ``-2147483648`` im Quelltext selbst: die positive Zahl 2147483648 wird
  vor der Vorzeichenumkehr geprüft und ist zu groß -- derselbe
  ``Ungültige Zahl``-Fehler wie bei der Division, nur ausgelöst durch
  reine Textsubstitution. Jede Unterroutine kopiert ihre Parameter
  deshalb zuerst mit blossem ``set`` (Text, keine Auswertung) in eigene
  Variablen und rechnet nur noch mit diesen.
* **Kein gemeinsames Sprungziel für die nächste Instruktion.** Die
  erste Fassung hatte einen zentralen ``:KZ_LOOPCHECK``, auf den jede
  Instruktion per `goto` zurücksprang. Sobald das Skript zusaetzlich
  mehrere per `call` erreichbare Unterprogramme enthielt, verlor
  `cmd.exe` dieses Ziel nach wenigen Durchlaeufen (``Das Sprungziel ...
  wurde nicht gefunden`` -- das Label stand nachweislich in der Datei,
  war für `goto` aber nicht mehr auffindbar). **Gemessen und
  eingegrenzt**: Entfernt man nur den gemeinsamen Rückspringpunkt (die
  Schrittzählung und der `goto :L<n>`-Sprung stehen jetzt in jeder
  Instruktion selbst), tritt der Fehler nicht mehr auf -- unabhängig
  von der Dateigröße (mit Füllzeilen ohne neue Sprungziele geprüft).
  Eine genaue Erklärung des `cmd.exe`-internen Mechanismus steht nicht
  fest; der Workaround ist durch wiederholte Gegenproben belegt.
* Bash dagegen schiebt roh (Hardware-Semantik): ``1<<64`` ergibt wieder
  ``1`` (Schiebeweite modulo 64), nicht ``0``. Das generierte Bash-`SHL`
  prüft die Weite deshalb selbst (``n < 0 || n >= 64`` -> 0); ebenso
  rechnet Bashs natives Überlaufverhalten bei ``ADD``/``SUB``/``MUL``/
  ``NEG``/``ABS`` bereits von sich aus wie der definierte 64-Bit-Umlauf
  (``INT64_MAX+1`` ergibt nativ ``INT64_MIN`` -- **gemessen**, nicht die
  in C üblich angenommene Abweichung). Das generierte Bash-Ziel ist
  damit **vollstaendig konform** zur normativen Semantik (0 von 46 im
  Differenztest aus `test_kaizen_semantik_differenz.py`, gegenüber
  8 von 46 bei C und 29 von 46 bei JavaScript, ADR-0303 Stufe 1) --
  mit Ausnahme der beiden abgelehnten Gleitkomma-Instruktionen.
* Diese 46 Fälle (`ZWEISTELLIG`/`EINSTELLIG`) prüfen `INT64_MIN` nur
  gegen den Divisor 1 -- die Prüfung vom 05.10. 15:2x fand real, dass ein
  eigenes `kz_tdiv` (Betrag je Operand, dann Vorzeichen zurückdrehen)
  bei `INT64_MIN/2`, `/3` und `/-2` ein falsches Ergebnis lieferte:
  `-INT64_MIN` lief selbst über und blieb negativ (die VM erwartet
  `-4611686018427387904`, `kz_tdiv` lieferte `+...`). Bashs native `/`
  und `%` runden dagegen schon direkt zur Null, mit dem Vorzeichen des
  Dividenden beim Rest -- **gemessen bis INT64_MIN**: `kz_tdiv` ist
  jetzt entfernt, `DIV`/`MOD` nutzen `$((a / b))`/`$((a % b))` direkt.
  `tests/test_kaizen_shell_targets.py` deckt `INT64_MIN x {2, 3, -2,
  -1, INT64_MIN}` eigens ab, da die gemeinsame Randwertliste diese
  Divisoren nicht hat.

Gleitkomma in Bash: eine bewusste, andere Darstellung
-------------------------------------------------------
`ITOF`/`FTOI` & Co. legen in C/JavaScript/PowerShell das
IEEE-754-Bitmuster eines `double` in einer Zelle ab (wie die anderen
Ziele es tun). Bash hat keinen Weg, dieses Bitmuster ohne eine weitere
Interpretersprache (Perl/Python) exakt zu erzeugen oder zu lesen.

Deshalb: Bash-Gleitkommazellen tragen die **Dezimaldarstellung** des
Wertes (über `awk`, das IEEE-754-`double` intern ohnehin verwendet),
nicht das Bitmuster. Das ist beobachtbar **gleichwertig** für jedes
Programm, das sich an die Konvention hält (Gleitkommawerte nur mit
Gleitkomma-Instruktionen verrechnen, vor `OUT` immer `FTOI`) -- das
gilt für alle Beispiele in `test_kaizen_backends_v6.PROGRAMS`. Ein
Programm, das eine rohe Gleitkommazelle vor `FTOI` mit `OUT` ausgibt,
saehe in Bash die Dezimalzahl statt eines Bitmuster-Integers wie in
C/JavaScript -- ein benannter, kein verschwiegener Unterschied.

`F32DEMOTE`/`F32PROMOTE` (Rundung auf Float32-Genauigkeit) sind in Bash
**abgelehnt**: `awk` rechnet nur mit `double`, eine exakte
Float32-Rundung ohne Bitmuster-Zugriff ist nicht ehrlich nachzubilden.

Abgelehnte Instruktionen je Ziel
----------------------------------
* ``bash``: ``F32DEMOTE``, ``F32PROMOTE`` (siehe oben), plus
  Registerbefehle (generisch über `_parsed`).
* ``bat``: alle 14 Gleitkomma-Instruktionen (``ITOF``, ``FTOI``,
  ``FADD``, ``FSUB``, ``FMUL``, ``FDIV``, ``FNEG``, ``FLT``, ``FEQ``,
  ``FSQRT``, ``FFLOOR``, ``FABS``, ``F32DEMOTE``, ``F32PROMOTE`` -- kein
  Gleitkomma-Typ in `set /a`), die neun 64-Bit-spezifischen
  Ganzzahl-Instruktionen (``SHRU``, ``ROL``, ``ROR``, ``DIVU``,
  ``MODU``, ``LTU``, ``GTU``, ``CLZ``, ``POPCNT`` -- `bat` kennt nur
  32 Bit), sowie ``WRAP64`` (kein 64-Bit-Begriff) und ``ZEXT32`` (das
  Ergebnis kann ausserhalb von -2^31..2^31-1 liegen und passt in keine
  `set /a`-Zelle), plus Registerbefehle. Alle anderen 32-Bit- und
  breitenunabhängigen Instruktionen (``ABS``, ``MIN``, ``MAX``,
  ``SAR``, ``SHRU32``, ``ROL32``, ``ROR32``, ``DIVU32``, ``MODU32``,
  ``LTU32``, ``GTU32``, ``CLZ32``, ``POPCNT32``, ``WRAP32``, ``SEXT8``,
  ``SEXT16``, ``SEXT32``, Heap, Bytes, ``CALLI``, ``PICK``, ``DEPTH``,
  ``NIP``, ``TUCK``) sind abgebildet.
* ``powershell``: keine (ausser Registerbefehlen, generisch).

Ein/Ausgabe
-----------
Wie beim Ziel ``python_skript``: Eingaben sind Kommandozeilenargumente
(Ganzzahlen), die Ausgabe ist zeilenweise -- Zeichen zusammenhängend,
wenn jede Ausgabe ein druckbarer Codepunkt ist, sonst eine Zahl je
Zeile (``bat`` ausgenommen, siehe oben: dort immer eine Zahl je Zeile).
Eingaben werden nie als Code ausgeführt: kein ``eval``, kein
``Invoke-Expression``; Text, der in eine Zeile oder ein Attribut geht,
wird für die jeweilige Sprache maskiert.

Befunde 05.10. 15:2x -- Eingaben werden geprüft, nie ausgeführt
--------------------------------------------------------------------------
Zwei echte, mit einer Probe bestaetigte Luecken, beide behoben, bevor
dieses Modul irgendwo lief:

* **P1 (Bash)**: `IN` legte den Rohstring unüberprüft auf den Stapel;
  danach ging er in ``$(( ... ))``. Bashs arithmetische Auswertung
  wertet den Inhalt einer Variable **rekursiv** aus -- ein Wert wie
  ``$(befehl)`` hätte den Befehl ausgeführt. Jetzt prüft
  ``${function_name}_run`` jedes Element von ``KZ_ARGS`` sofort gegen
  ``^-?[0-9]+$`` (``[[ ... =~ ... ]]``, kein `eval`), bevor irgendetwas
  damit rechnet.
* **P1 (Batch)**: `if "%~1"=="" ...` und `set "ARG_!ARGC!=%~1"` setzen
  die Eingabe in eine angeführte Zeile ein. Ein Argument mit einem
  eingebetteten ``"`` bricht die Anführung; ein folgendes ``&`` hängt
  einen beliebigen Befehl an -- **gemessen**: ``1" & echo x >datei &
  echo "`` legte wirklich eine Datei an. ``findstr`` selbst scheiterte
  zunächst ebenfalls zweimal real (nicht angenommen, sondern beim
  Nachbauen gefunden): sein Mengenangabe-Syntax (``\\{n,m\\}``) matcht auf
  diesem `cmd.exe` nicht (``^-*[0-9][0-9]*$`` ohne Mengenangaben schon),
  und ein Leerzeichen vor dem Pipe-Zeichen (``echo.%1 | findstr``) wird
  mit ausgegeben und verhindert den Treffer (``echo.%1|findstr``, ohne
  Leerzeichen, trifft). Der Fix: ``for %%A in (%1) do set
  "KZ_ARGTMP=%%A"`` liest den Wert nur als Text in eine Variable ein,
  ohne ihn als Befehlszeile neu zu parsen -- damit lässt sich auch
  "keine weiteren Argumente" gefahrlos feststellen (keine Instanz von
  `%1` in Anführungszeichen). Erst nachdem ``echo.%1|findstr /r
  "^-*[0-9][0-9]*$"`` (ebenfalls ungeführt) ein reines Zahlenmuster
  bestaetigt hat, geht der -- jetzt garantiert anführungs- und
  kaufmannsund-freie -- Wert in eine angeführte Zuweisung.
* **P1 (PowerShell)**: unverändert sicher -- ``[BigInteger]::Parse``
  wirft bei allem, was keine Ganzzahl ist.
* **P2 (Batch)**: Zeilenenden sind jetzt immer CRLF (``compile_bitcode_to_batch``
  wandelt am Ende selbst um, unabhängig davon, wie der Aufrufer die
  Zeichenkette speichert) -- `cmd.exe` findet Sprungmarken in
  LF-Dateien bei längeren Skripten nicht zuverlaessig.

Beide Eingabe-Lecks waren real aufführbar (mit einer harmlosen Datei
als Beleg geprüft, nicht nur angenommen) und sind mit Zieltests in
`tests/test_kaizen_shell_targets.py` abgedeckt.

Nachtrag 05.10. 15:5x -- zwei P3 nach dem ersten Fix
-------------------------------------------------------------
* Die ersten beiden Bash-Zieltests (``1; touch ...``, ``$(touch ...)``)
  sind auch auf dem unbehobenen Stand nur ein Syntaxfehler in Bashs
  Arithmetik und beweisen den Fix nicht. ``a[$(touch PFAD)]+1``
  (als Eingabewert, der in eine Rechnung wie `ADD` eingeht) dagegen
  **gemessen ausführbar**: Bash wertet den Wert einer Variable in
  einem arithmetischen Kontext rekursiv aus, und das Auswerten eines
  Array-Index führt eine darin enthaltene Befehlsersetzung aus, selbst
  wenn das Array nicht existiert und die Gesamtauswertung am Ende an
  der Rekursionstiefe scheitert (Exitcode der Probe war dabei 0). Mit
  der Eingabeprüfung (oben) nie erreicht, da ``^-?[0-9]+$`` nicht
  passt.
* Eine Zahl in Anführungszeichen (etwa aus `cmd /s /c ""p.bat" "21""`)
  trägt die Anführungszeichen wirklich in ``%1`` -- das reine
  Zahlenmuster ohne sie lehnte sie faelschlich ab (ein Bedienfehler,
  keine Luecke, aber real stoerend). Das `findstr`-Muster erlaubt jetzt
  höchstens ein Anführungszeichen vorn und hinten; danach entfernt
  ``%KZ_ARGTMP:"=%`` (ohne umschließende Anführung -- an dieser
  Stelle gefahrlos, weil das Muster vorher bestaetigt hat, dass nur
  Ziffern, ``-`` und ``"`` enthalten sind) ein etwaiges
  Anführungszeichen aus der sicher eingelesenen Kopie. **Gemessen**:
  der naheliegende Weg, die Anführung schon beim Einlesen über den
  Tilde-Modifikator zu entfernen (``for %%A in (%1) do set
  "KZ_ARGTMP=%%~A"``), war selbst angreifbar -- ein Wert mit einem
  blossen ``&`` erzeugte trotzdem die Markerdatei. ``%%A`` ohne Tilde
  blieb die geprüfte, sichere Form zum Einlesen.
"""
from __future__ import annotations

from .ausnahmen import FANGBAR, HANDLER_MAX
from .felder import FELDBEFEHLE
from .isa import KaizenDecodeError
from .targets import _parsed

# --------------------------------------------------------------------------- #
# Gemeinsame Hilfsfunktionen
# --------------------------------------------------------------------------- #

#: Bash: kein eigenes Float32 ohne Bitmuster-Zugriff.
_BASH_ABGELEHNT = frozenset({"F32DEMOTE", "F32PROMOTE"})
#: Owner-Freigabe 20.12.2026 19:36 MEZ -- in bash und bat nicht: Fehler beenden dort das Skript (`exit`), ein Handler-Keller
#: fehlt, und die Feldbefehle brauchen IEEE-Bitmuster je Zelle. PowerShell kann beides.
_SKRIPT_ABGELEHNT = frozenset({"TRY", "ENDTRY", "THROW", "VFADD", "VFMUL", "VFSCALE", "VFSUM", "VFDOT", "VFMATMUL"})

#: Bat: kein Gleitkomma, keine 64-Bit-spezifischen Ganzzahl-Operationen,
#: kein 64-Bit-Begriff (`WRAP64`), kein `ZEXT32` (Ergebnis passt nicht in 32 Bit).
_BAT_GLEITKOMMA = frozenset({"ITOF", "FTOI", "FADD", "FSUB", "FMUL", "FDIV", "FNEG",
                            "FLT", "FEQ", "FSQRT", "FFLOOR", "FABS",
                            "F32DEMOTE", "F32PROMOTE", "FRINT"})
_BAT_NUR_64BIT = frozenset({"SHRU", "ROL", "ROR", "DIVU", "MODU", "LTU", "GTU",
                           "CLZ", "POPCNT", "MULHU", "BSWAP"})
_BAT_ABGELEHNT = _BAT_GLEITKOMMA | _BAT_NUR_64BIT | frozenset({"WRAP64", "ZEXT32"})


def _ablehnen(target: str, name: str, abgelehnt: frozenset) -> None:
    if name in abgelehnt or (target != "powershell" and name in _SKRIPT_ABGELEHNT):
        raise KaizenDecodeError(f"{target} target does not support instruction {name!r} "
                                f"(siehe Modul-Doku shell_targets.py: abgelehnte Instruktionen)")


# --------------------------------------------------------------------------- #
# Bash
# --------------------------------------------------------------------------- #
_BASH_PROLOGUE = r"""#!/usr/bin/env bash
# Erzeugt aus einem KAIZEN-ISA-Teil (.kiz). Nicht von Hand aendern --
# Aenderungen gehoeren in die KAIZEN-Quelle, nicht hierher.
#
# Semantik wie kaizen/semantik.py (ADR-0303): 64 Bit mit definiertem
# Umlauf. Gleitkommazellen tragen hier eine Dezimaldarstellung statt
# eines Bitmusters (siehe Moduldoku shell_targets.py).
set -u
declare -a KZ_ST=() KZ_CALLS=() KZ_OUT=() KZ_ARGS=()
declare -A KZ_MEM=()
KZ_SP=0 KZ_CP=0 KZ_OC=0 KZ_IP=0 KZ_PC=0 KZ_STEPS=0
KZ_MAXSTEPS=1000000
KZ_HEAP_NEXT=0 KZ_HEAP_COUNT=0
declare -a KZ_HEAP_ADDR=() KZ_HEAP_SIZE=() KZ_HEAP_USED=()
declare -A KZ_POPTAB=([0]=0 [1]=1 [2]=1 [3]=2 [4]=1 [5]=2 [6]=2 [7]=3
                      [8]=1 [9]=2 [a]=2 [b]=3 [c]=2 [d]=3 [e]=3 [f]=4)
declare -A KZ_CLZTAB=([0]=4 [1]=3 [2]=2 [3]=2 [4]=1 [5]=1 [6]=1 [7]=1
                      [8]=0 [9]=0 [a]=0 [b]=0 [c]=0 [d]=0 [e]=0 [f]=0)
KZ_MIN64=$(( -9223372036854775807 - 1 ))

kz_err() { printf 'kaizen: %s\n' "$1" >&2; exit 1; }

kz_push() {
    if (( KZ_SP >= 4096 )); then kz_err "stack overflow"; fi
    KZ_ST[KZ_SP]=$1; KZ_SP=$((KZ_SP + 1))
}

kz_pop() {
    if (( KZ_SP <= 0 )); then kz_err "stack underflow"; fi
    KZ_SP=$((KZ_SP - 1)); KZ_R=${KZ_ST[KZ_SP]}
}

# Logisch rechts schieben (64 Bit): Weite >= 64 ergibt 0. Der einzige
# Trick, der in reiner 64-Bit-Zweierkomplement-Arithmetik ohne eine
# vorzeichenlose Zelle noetig ist -- einmal arithmetisch um 1 schieben
# (das Vorzeichenbit faellt dabei weg, da es danach maskiert wird),
# dann den Rest gewoehnlich (das Ergebnis ist ab hier nichtnegativ).
kz_ushr64() {
    local a=$1 n=$2
    if (( n < 0 || n >= 64 )); then KZ_R=0; return; fi
    if (( n == 0 )); then KZ_R=$a; return; fi
    KZ_R=$(( ((a >> 1) & 0x7FFFFFFFFFFFFFFF) >> (n - 1) ))
}

kz_rol64() {
    local a=$1 n=$(( ((${2} % 64) + 64) % 64 ))
    if (( n == 0 )); then KZ_R=$a; return; fi
    kz_ushr64 "$a" $((64 - n)); local u=$KZ_R
    KZ_R=$(( (a << n) | u ))
}

kz_ror64() {
    local a=$1 n=$(( ((${2} % 64) + 64) % 64 ))
    if (( n == 0 )); then KZ_R=$a; return; fi
    kz_ushr64 "$a" "$n"; local u=$KZ_R
    KZ_R=$(( u | (a << (64 - n)) ))
}

# Vorzeichenloser Vergleich ueber den Vorzeichenbit-Kippgriff: das
# Umdrehen des Vorzeichenbits macht aus der unsigned- die signed-
# Ordnung (Hacker's Delight).
kz_ltu64() { (( (${1} ^ KZ_MIN64) < (${2} ^ KZ_MIN64) )) && KZ_R=1 || KZ_R=0; }
kz_geu64() { kz_ltu64 "$1" "$2"; (( KZ_R == 0 )) && KZ_R=1 || KZ_R=0; }

# Vorzeichenlose Division/Modulo (64 Bit): restaurierende Bit-fuer-Bit-
# Division -- die einzige Form, die ohne eine 128-Bit- oder eine echte
# vorzeichenlose Zelle auskommt.
kz_udivmod64() {
    local a=$1 b=$2 q=0 r=0 i bit
    for ((i = 63; i >= 0; i--)); do
        bit=$(( (a >> i) & 1 ))
        r=$(( (r << 1) | bit ))
        kz_geu64 "$r" "$b"
        if (( KZ_R == 1 )); then r=$(( r - b )); q=$(( q | (1 << i) )); fi
    done
    KZ_Q=$q; KZ_RR=$r
}

kz_clz64() {
    local a=$1 hx i=0 c nib
    printf -v hx '%016x' "$a"
    while (( i < 16 )); do
        nib=${hx:i:1}
        if [[ $nib == 0 ]]; then c=4; else c=${KZ_CLZTAB[$nib]}; fi
        if (( c < 4 )); then KZ_R=$(( i * 4 + c )); return; fi
        i=$((i + 1))
    done
    KZ_R=64
}

kz_popcnt64() {
    local a=$1 hx i=0 n=0
    printf -v hx '%016x' "$a"
    while (( i < 16 )); do n=$(( n + KZ_POPTAB[${hx:i:1}] )); i=$((i + 1)); done
    KZ_R=$n
}

kz_clz32() {
    local a=$(( ${1} & 0xFFFFFFFF )) hx i=0 c nib
    printf -v hx '%08x' "$a"
    while (( i < 8 )); do
        nib=${hx:i:1}
        if [[ $nib == 0 ]]; then c=4; else c=${KZ_CLZTAB[$nib]}; fi
        if (( c < 4 )); then KZ_R=$(( i * 4 + c )); return; fi
        i=$((i + 1))
    done
    KZ_R=32
}

kz_popcnt32() {
    local a=$(( ${1} & 0xFFFFFFFF )) hx i=0 n=0
    printf -v hx '%08x' "$a"
    while (( i < 8 )); do n=$(( n + KZ_POPTAB[${hx:i:1}] )); i=$((i + 1)); done
    KZ_R=$n
}

kz_sext() {  # $1=wert $2=breite -> KZ_R
    local v=$1 bits=$2
    local maske=$(( (1 << bits) - 1 ))
    v=$(( v & maske ))
    if (( (v >> (bits - 1)) & 1 )); then KZ_R=$(( v - (1 << bits) )); else KZ_R=$v; fi
}

kz_alloc() {
    local size=$1 i
    if (( size <= 0 )); then KZ_R=0; return; fi
    for ((i = 0; i < KZ_HEAP_COUNT; i++)); do
        if (( KZ_HEAP_USED[i] == 0 && KZ_HEAP_SIZE[i] >= size )); then
            KZ_HEAP_USED[i]=1; KZ_R=${KZ_HEAP_ADDR[i]}; return
        fi
    done
    if (( KZ_HEAP_NEXT == 0 )); then KZ_HEAP_NEXT=16384; fi
    if (( KZ_HEAP_NEXT + size > 32768 || KZ_HEAP_COUNT >= 256 )); then KZ_R=0; return; fi
    KZ_HEAP_ADDR[KZ_HEAP_COUNT]=$KZ_HEAP_NEXT
    KZ_HEAP_SIZE[KZ_HEAP_COUNT]=$size
    KZ_HEAP_USED[KZ_HEAP_COUNT]=1
    KZ_R=$KZ_HEAP_NEXT
    KZ_HEAP_NEXT=$((KZ_HEAP_NEXT + size))
    KZ_HEAP_COUNT=$((KZ_HEAP_COUNT + 1))
}

kz_free() {
    local addr=$1 i
    for ((i = 0; i < KZ_HEAP_COUNT; i++)); do
        if (( KZ_HEAP_ADDR[i] == addr )); then KZ_HEAP_USED[i]=0; return; fi
    done
}

kz_memget() { local a=$1; KZ_R=${KZ_MEM[$a]:-0}; }

# Gleitkomma ueber awk (siehe Moduldoku): Zellen tragen hier eine
# Dezimaldarstellung, kein Bitmuster.
kz_ftoi() {
    local out rc
    out=$(awk -v a="$1" 'BEGIN{
        if (a != a) { print "nan"; exit 1 }
        if (a > 9.2e18 || a < -9.2e18) { print "inf"; exit 1 }
        v = (a < 0) ? -int(-a) : int(a); printf "%d", v
    }') ; rc=$?
    if (( rc != 0 )); then kz_err "FTOI on NaN or infinity"; fi
    KZ_R=$out
}

# Ein Unicodepunkt als UTF-8-Bytes ausgeben. `printf %b` dieses Bash-Baus
# (Cygwin) kennt `\u`/`\U` nicht (gibt sie unveraendert als Text aus,
# gemessen) -- `\xHH`-Byte-Escapes dagegen schon. Deshalb wird die
# UTF-8-Folge selbst berechnet statt dem Escape ueberlassen.
kz_emit_char() {
    local cp=$1 esc=""
    if (( cp < 0x80 )); then
        printf -v esc '\\x%02x' "$cp"
    elif (( cp < 0x800 )); then
        printf -v esc '\\x%02x\\x%02x' $(( 0xC0 | (cp >> 6) )) $(( 0x80 | (cp & 0x3F) ))
    elif (( cp < 0x10000 )); then
        printf -v esc '\\x%02x\\x%02x\\x%02x' $(( 0xE0 | (cp >> 12) )) \
            $(( 0x80 | ((cp >> 6) & 0x3F) )) $(( 0x80 | (cp & 0x3F) ))
    else
        printf -v esc '\\x%02x\\x%02x\\x%02x\\x%02x' $(( 0xF0 | (cp >> 18) )) \
            $(( 0x80 | ((cp >> 12) & 0x3F) )) $(( 0x80 | ((cp >> 6) & 0x3F) )) $(( 0x80 | (cp & 0x3F) ))
    fi
    printf '%b' "$esc"
}
"""

_BASH_SIMPLE: dict[str, list[str]] = {}


def _bash_two() -> str:
    return "kz_pop; local b=$KZ_R; kz_pop; local a=$KZ_R"


def _bash_body(name: str, operands: tuple[int, ...], index: int) -> list[str]:
    _ablehnen("bash", name, _BASH_ABGELEHNT)
    two = _bash_two()
    nxt = f"KZ_PC=$(({index + 1}))"
    simple: dict[str, list[str]] = {
        "ADD": [two, "kz_push $((a + b))"], "SUB": [two, "kz_push $((a - b))"],
        "MUL": [two, "kz_push $((a * b))"],
        # Bash rundet `/`/`%` schon nativ zur Null, mit dem Vorzeichen des Dividenden beim Rest -- **gemessen**
        # bis INT64_MIN (05.10. 15:2x): MIN/-1=MIN, MIN%3=-2, usw. Ein eigenes tdiv (Betrag je Operand,
        # dann Vorzeichen zurückdrehen) hatte genau hier einen Fehler: `-aa` lief bei a=INT64_MIN selbst über
        # und blieb negativ -- MIN/2 ergab +4611686018427387904 statt der korrekten negativen Zahl.
        "DIV": [two, 'if (( b == 0 )); then kz_err "DIV by zero"; fi', "kz_push $((a / b))"],
        "MOD": [two, 'if (( b == 0 )); then kz_err "MOD by zero"; fi', "kz_push $((a % b))"],
        "NEG": ["kz_pop; kz_push $((-KZ_R))"],
        "AND": [two, "kz_push $((a & b))"], "OR": [two, "kz_push $((a | b))"],
        "XOR": [two, "kz_push $((a ^ b))"], "NOT": ["kz_pop; kz_push $((~KZ_R))"],
        "SHL": [two, 'if (( b < 0 || b >= 64 )); then kz_push 0; else kz_push $((a << b)); fi'],
        "SHR": [two, 'if (( b < 0 || b >= 64 )); then kz_push $(( a < 0 ? -1 : 0 )); else kz_push $((a >> b)); fi'],
        "EQ": [two, "kz_push $(( a == b ? 1 : 0 ))"], "NE": [two, "kz_push $(( a != b ? 1 : 0 ))"],
        "LT": [two, "kz_push $(( a < b ? 1 : 0 ))"], "LE": [two, "kz_push $(( a <= b ? 1 : 0 ))"],
        "GT": [two, "kz_push $(( a > b ? 1 : 0 ))"], "GE": [two, "kz_push $(( a >= b ? 1 : 0 ))"],
        "DUP": ['if (( KZ_SP < 1 )); then kz_err "stack underflow"; fi',
                "kz_push \"${KZ_ST[KZ_SP - 1]}\""],
        "POP": ["kz_pop"],
        "SWAP": [two, "kz_push \"$b\"; kz_push \"$a\""],
        "OVER": ['if (( KZ_SP < 2 )); then kz_err "stack underflow"; fi',
                 "kz_push \"${KZ_ST[KZ_SP - 2]}\""],
        "ROT": ['if (( KZ_SP < 3 )); then kz_err "stack underflow"; fi',
                "local a=${KZ_ST[KZ_SP - 3]} b=${KZ_ST[KZ_SP - 2]} c=${KZ_ST[KZ_SP - 1]}",
                "KZ_ST[KZ_SP - 3]=$b; KZ_ST[KZ_SP - 2]=$c; KZ_ST[KZ_SP - 1]=$a"],
        "NOP": [],
        "OUT": ['if (( KZ_OC >= 4096 )); then kz_err "OUT: output buffer full"; fi',
                "kz_pop; KZ_OUT[KZ_OC]=$KZ_R; KZ_OC=$((KZ_OC + 1))"],
        "IN": ['if (( KZ_IP >= ${#KZ_ARGS[@]} )); then kz_err "IN: no more input values"; fi',
               "kz_push \"${KZ_ARGS[KZ_IP]}\"; KZ_IP=$((KZ_IP + 1))"],
        "LOADI": ['kz_pop; local addr=$KZ_R',
                  'if (( addr < 0 || addr >= 65536 )); then kz_err "address outside memory"; fi',
                  "kz_memget \"$addr\"; kz_push \"$KZ_R\""],
        "STOREI": ['kz_pop; local addr=$KZ_R',
                   'if (( addr < 0 || addr >= 65536 )); then kz_err "address outside memory"; fi',
                   "kz_pop; KZ_MEM[$addr]=$KZ_R"],
        "RET": ['if (( KZ_CP <= 0 )); then kz_err "RET without CALL"; fi',
                "KZ_CP=$((KZ_CP - 1)); KZ_PC=${KZ_CALLS[KZ_CP]}"],
        "HALT": ["break"],
    }
    if name in simple:
        body = list(simple[name])
        if name not in ("RET", "HALT"):
            body.append(nxt)
        return body
    extended = _bash_extended(name, index)
    if extended is not None:
        return extended
    if name in ("PUSHI", "PUSHW"):
        return [f"kz_push {operands[0]}", nxt]
    if name == "APPW":
        return [f"kz_pop; kz_push $(( (KZ_R << 16) | {operands[0]} ))", nxt]
    if name == "LOAD":
        return [f"kz_memget {operands[0]}", "kz_push \"$KZ_R\"", nxt]
    if name == "STORE":
        return [f"kz_pop; KZ_MEM[{operands[0]}]=$KZ_R", nxt]
    if name == "JMP":
        return [f"KZ_PC=$(({operands[0]}))"]
    if name == "JZ":
        return [f"kz_pop; KZ_PC=$(( KZ_R == 0 ? {operands[0]} : {index + 1} ))"]
    if name == "JNZ":
        return [f"kz_pop; KZ_PC=$(( KZ_R != 0 ? {operands[0]} : {index + 1} ))"]
    if name == "CALL":
        return ['if (( KZ_CP >= 4096 )); then kz_err "call depth exceeded"; fi',
                f"KZ_CALLS[KZ_CP]=$(({index + 1})); KZ_CP=$((KZ_CP + 1)); KZ_PC=$(({operands[0]}))"]
    raise KaizenDecodeError(f"bash target does not know instruction {name!r}")


def _bash_extended(name: str, index: int) -> list[str] | None:
    nxt = f"KZ_PC=$(({index + 1}))"
    two = _bash_two()
    one = "kz_pop; local a=$KZ_R"
    table: dict[str, list[str]] = {
        "PICK": ["kz_pop; local n=$KZ_R",
                 'if (( n < 0 || n >= KZ_SP )); then kz_err "PICK outside the stack"; fi',
                 "kz_push \"${KZ_ST[KZ_SP - 1 - n]}\""],
        "DEPTH": ["kz_push \"$KZ_SP\""],
        # datenparallel (Owner-Freigabe 12.11.2026): ein Skript ist ein Thread, das gemeinsame Feld sind seine Argumente
        "TID": ["kz_push 0"],
        "INCNT": ["kz_push \"${#KZ_ARGS[@]}\""],
        "INAT": ["kz_pop; local addr=$KZ_R",
                 'if (( addr < 0 || addr >= ${#KZ_ARGS[@]} )); then kz_err "INAT outside the field"; fi',
                 "kz_push \"${KZ_ARGS[addr]}\""],
        "NIP": [two, "kz_push \"$b\""],
        "TUCK": [two, "kz_push \"$b\"; kz_push \"$a\"; kz_push \"$b\""],
        "ABS": [one, "kz_push $(( a < 0 ? -a : a ))"],
        # Teilprodukte zu 32 Bit: das Umlaufprodukt ist bitgleich zum vorzeichenlosen, `>>` braucht die Maske
        "MULHU": [two, "local M=$(( 0xFFFFFFFF )); local h1=$(( (a >> 32) & M )) l1=$(( a & M )) h2=$(( (b >> 32) & M )) l2=$(( b & M ))",
                  "local m1=$(( h1 * l2 + (((l1 * l2) >> 32) & M) )); local m2=$(( l1 * h2 + (m1 & M) ))",
                  "kz_push $(( h1 * h2 + ((m1 >> 32) & M) + ((m2 >> 32) & M) ))"],
        "BSWAP": [one, "local i n=0; for ((i = 0; i < 8; i++)); do n=$(( (n << 8) | ((a >> (8 * i)) & 0xFF) )); done", 'kz_push "$n"'],
        "MIN": [two, "kz_push $(( a < b ? a : b ))"],
        "MAX": [two, "kz_push $(( a > b ? a : b ))"],
        "SAR": [two, 'if (( b < 0 || b >= 64 )); then kz_push $(( a < 0 ? -1 : 0 )); else kz_push $((a >> b)); fi'],
        "SHRU": [two, "kz_ushr64 \"$a\" \"$b\"; kz_push \"$KZ_R\""],
        "ROL": [two, "kz_rol64 \"$a\" \"$b\"; kz_push \"$KZ_R\""],
        "ROR": [two, "kz_ror64 \"$a\" \"$b\"; kz_push \"$KZ_R\""],
        "DIVU": [two, 'if (( b == 0 )); then kz_err "DIVU by zero"; fi',
                 "kz_udivmod64 \"$a\" \"$b\"; kz_push \"$KZ_Q\""],
        "MODU": [two, 'if (( b == 0 )); then kz_err "MODU by zero"; fi',
                 "kz_udivmod64 \"$a\" \"$b\"; kz_push \"$KZ_RR\""],
        "LTU": [two, "kz_ltu64 \"$a\" \"$b\"; kz_push \"$KZ_R\""],
        "GTU": [two, "kz_ltu64 \"$b\" \"$a\"; kz_push \"$KZ_R\""],
        "CLZ": [one, "kz_clz64 \"$a\"; kz_push \"$KZ_R\""],
        "POPCNT": [one, "kz_popcnt64 \"$a\"; kz_push \"$KZ_R\""],
        "WRAP32": [one, "kz_sext \"$(( a & 0xFFFFFFFF ))\" 32; kz_push \"$KZ_R\""],
        "WRAP64": [one, "kz_push \"$a\""],
        "SEXT8": [one, "kz_sext \"$a\" 8; kz_push \"$KZ_R\""],
        "SEXT16": [one, "kz_sext \"$a\" 16; kz_push \"$KZ_R\""],
        "SEXT32": [one, "kz_sext \"$a\" 32; kz_push \"$KZ_R\""],
        "ZEXT32": [one, "kz_push $(( a & 0xFFFFFFFF ))"],
        "SHRU32": [two, ("if (( b < 0 || b >= 32 )); then kz_push 0; else "
                   "kz_push $(( (a & 0xFFFFFFFF) >> b )); fi")],
        "ROL32": [two, "local n=$(( ((b % 32) + 32) % 32 )); local v=$(( a & 0xFFFFFFFF ))",
                  ("if (( n == 0 )); then kz_sext \"$v\" 32; else "
                  "kz_sext $(( ((v << n) | (v >> (32 - n))) & 0xFFFFFFFF )) 32; fi"),
                  "kz_push \"$KZ_R\""],
        "ROR32": [two, "local n=$(( ((b % 32) + 32) % 32 )); local v=$(( a & 0xFFFFFFFF ))",
                  ("if (( n == 0 )); then kz_sext \"$v\" 32; else "
                  "kz_sext $(( ((v >> n) | (v << (32 - n))) & 0xFFFFFFFF )) 32; fi"),
                  "kz_push \"$KZ_R\""],
        "DIVU32": [two, 'local ua=$(( a & 0xFFFFFFFF )) ub=$(( b & 0xFFFFFFFF ))',
                   'if (( ub == 0 )); then kz_err "DIVU32 by zero"; fi',
                   "kz_sext $(( ua / ub )) 32; kz_push \"$KZ_R\""],
        "MODU32": [two, 'local ua=$(( a & 0xFFFFFFFF )) ub=$(( b & 0xFFFFFFFF ))',
                   'if (( ub == 0 )); then kz_err "MODU32 by zero"; fi',
                   "kz_sext $(( ua % ub )) 32; kz_push \"$KZ_R\""],
        "LTU32": [two, "kz_push $(( (a & 0xFFFFFFFF) < (b & 0xFFFFFFFF) ? 1 : 0 ))"],
        "GTU32": [two, "kz_push $(( (a & 0xFFFFFFFF) > (b & 0xFFFFFFFF) ? 1 : 0 ))"],
        "CLZ32": [one, "kz_clz32 \"$a\"; kz_push \"$KZ_R\""],
        "POPCNT32": [one, "kz_popcnt32 \"$a\"; kz_push \"$KZ_R\""],
        "ALLOC": [one, "kz_alloc \"$a\"; kz_push \"$KZ_R\""],
        "FREE": [one, "kz_free \"$a\""],
        "MEMCPY": ["kz_pop; local ln=$KZ_R", "kz_pop; local src=$KZ_R", "kz_pop; local dst=$KZ_R",
                   'if (( ln < 0 )); then kz_err "MEMCPY with a negative length"; fi',
                   'local i; for ((i = 0; i < ln; i++)); do',
                   ('  if (( dst+i < 0 || dst+i >= 65536 || src+i < 0 || src+i >= 65536 )); then '
                   'kz_err "address outside memory"; fi'),
                   '  kz_memget $((src + i)); KZ_MEM[$((dst + i))]=$KZ_R',
                   'done'],
        "MEMSET": ["kz_pop; local ln=$KZ_R", "kz_pop; local c=$KZ_R", "kz_pop; local dst=$KZ_R",
                   'if (( ln < 0 )); then kz_err "MEMSET with a negative length"; fi',
                   'local i; for ((i = 0; i < ln; i++)); do',
                   '  if (( dst+i < 0 || dst+i >= 65536 )); then kz_err "address outside memory"; fi',
                   '  KZ_MEM[$((dst + i))]=$c',
                   'done'],
        "MEMCMP": ["kz_pop; local ln=$KZ_R", two, "local c=0 i",
                   'for ((i = 0; i < ln; i++)); do',
                   ('  if (( a+i < 0 || a+i >= 65536 || b+i < 0 || b+i >= 65536 )); then '
                   'kz_err "address outside memory"; fi'),
                   '  kz_memget $((a + i)); local x=$KZ_R', '  kz_memget $((b + i)); local y=$KZ_R',
                   '  if (( x != y )); then c=$(( x < y ? -1 : 1 )); break; fi',
                   'done', "kz_push \"$c\""],
        "LOADB": [one, 'local addr=$a',
                  'if (( addr < 0 || addr/8 >= 65536 )); then kz_err "address outside memory"; fi',
                  "kz_memget $((addr / 8))",
                  "kz_push $(( (KZ_R >> ((addr % 8) * 8)) & 0xFF ))"],
        "STOREB": [two, 'local addr=$b c=$a',
                   'if (( addr < 0 || addr/8 >= 65536 )); then kz_err "address outside memory"; fi',
                   "kz_memget $((addr / 8))",
                   "local n=$(( (addr % 8) * 8 ))",
                   "KZ_MEM[$((addr / 8))]=$(( (KZ_R & ~(0xFF << n)) | ((c & 0xFF) << n) ))"],
        "ITOF": [one, 'local v; v=$(awk -v a="$a" \'BEGIN{printf "%.17g", a}\'); kz_push "$v"'],
        "FTOI": [one, "kz_ftoi \"$a\"; kz_push \"$KZ_R\""],
        "FADD": [two, 'local v; v=$(awk -v a="$a" -v b="$b" \'BEGIN{printf "%.17g", a+b}\'); kz_push "$v"'],
        "FSUB": [two, 'local v; v=$(awk -v a="$a" -v b="$b" \'BEGIN{printf "%.17g", a-b}\'); kz_push "$v"'],
        "FMUL": [two, 'local v; v=$(awk -v a="$a" -v b="$b" \'BEGIN{printf "%.17g", a*b}\'); kz_push "$v"'],
        "FDIV": [two, ('local rc v; v=$(awk -v a="$a" -v b="$b" '
                 '\'BEGIN{if (b==0){exit 1} printf "%.17g", a/b}\'); rc=$?'),
                 'if (( rc != 0 )); then kz_err "FDIV by zero"; fi', 'kz_push "$v"'],
        "FNEG": [one, 'local v; v=$(awk -v a="$a" \'BEGIN{printf "%.17g", -a}\'); kz_push "$v"'],
        "FLT": [two, 'kz_push $(awk -v a="$a" -v b="$b" \'BEGIN{print (a<b)?1:0}\')'],
        "FEQ": [two, 'kz_push $(awk -v a="$a" -v b="$b" \'BEGIN{print (a==b)?1:0}\')'],
        "FSQRT": [one, ('local rc v; v=$(awk -v a="$a" '
                  '\'BEGIN{if (a<0){exit 1} printf "%.17g", sqrt(a)}\'); rc=$?'),
                  'if (( rc != 0 )); then kz_err "FSQRT of a negative number"; fi', 'kz_push "$v"'],
        "FFLOOR": [one, ('local v; v=$(awk -v a="$a" '
                   '\'BEGIN{f=int(a); if (a<0 && f!=a) f-=1; printf "%.17g", f}\'); kz_push "$v"')],
        "FRINT": [one, ('local v; v=$(awk -v a="$a" \'BEGIN{f=int(a); if (a<0 && f!=a) f-=1; d=a-f; '
                  'if (d>0.5 || (d==0.5 && f%2!=0)) f+=1; printf "%.17g", f}\'); kz_push "$v"')],
        "FABS": [one, 'local v; v=$(awk -v a="$a" \'BEGIN{printf "%.17g", (a<0)?-a:a}\'); kz_push "$v"'],
    }
    if name == "CALLI":
        return ["kz_pop; local addr=$KZ_R",
                'if (( KZ_CP >= 4096 )); then kz_err "call depth exceeded"; fi',
                f"KZ_CALLS[KZ_CP]=$(({index + 1})); KZ_CP=$((KZ_CP + 1)); KZ_PC=$addr"]
    body = table.get(name)
    return None if body is None else body + [nxt]


def compile_bitcode_to_bash(bitcode: bytes, *, function_name: str = "kaizen_program", ausgabe: str = "auto") -> str:
    """Bitcode -> Bash-Skript. Eingaben als Argumente, Ausgabe zeilenweise
    (wie `python_skript`, auch `ausgabe`: auto, zahlen, text)."""
    from .rahmen import _ausgabeart

    bedingung = {"auto": "KZ_OC > 1 && printable == 1", "zahlen": "0", "text": "printable == 1"}[_ausgabeart(ausgabe)]
    parsed = _parsed(bitcode, "bash")
    lines = [_BASH_PROLOGUE.replace("kaizen_program", function_name),
             f"{function_name}_run() {{",
             "KZ_ARGS=(\"$@\")",
             # Befund P1 (05.10. 15:2x): ein Eingabewert landet über IN unverändert auf dem Stapel und
             # danach in $(( ... )) -- Bashs arithmetische Auswertung wertet den Inhalt einer Variable rekursiv
             # aus, ein Wert wie 'x[$(befehl)]' würde den Befehl ausführen. Jede Eingabe deshalb VOR jeder
             # Benutzung gegen ein reines Zahlenmuster prüfen, nie als Code vertrauen.
             'for _a in "${KZ_ARGS[@]}"; do',
             '    if [[ ! $_a =~ ^-?[0-9]+$ ]]; then kz_err "input is not an integer"; fi',
             "done",
             "while :; do",
             "    KZ_STEPS=$((KZ_STEPS + 1))",
             '    if (( KZ_STEPS > KZ_MAXSTEPS )); then kz_err "exceeded max_steps"; fi',
             '    case "$KZ_PC" in']
    for index, (name, operands) in enumerate(parsed):
        lines.append(f"    {index})")
        lines.extend("        " + part for part in _bash_body(name, operands, index))
        lines.append("        ;;")
    lines += ['    *) kz_err "program ran past its last instruction without HALT" ;;',
              "    esac",
              "done",
              "}",
              "",
              f'{function_name}_run "$@"',
              "",
              "printable=1",
              "for ((_i = 0; _i < KZ_OC; _i++)); do",
              "    c=${KZ_OUT[_i]}",
              ("    if ! (( (c >= 32 && c <= 0x10FFFF) || c == 9 || c == 10 || c == 13 )); then "
              "printable=0; break; fi"),
              "done",
              f"if (( {bedingung} )); then",
              '    for ((_i = 0; _i < KZ_OC; _i++)); do kz_emit_char "${KZ_OUT[_i]}"; done',
              "else",
              '    for ((_i = 0; _i < KZ_OC; _i++)); do printf "%d\\n" "${KZ_OUT[_i]}"; done',
              "fi"]
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- #
# PowerShell -- [System.Numerics.BigInteger], keine Abweichung
# --------------------------------------------------------------------------- #
#: `break` in einer `switch`-Anweisung verlässt **die switch**, nicht die
#: umschließende `while`-Schleife (gemessen) -- deshalb ein Flag statt
#: `break` für HALT.
_PS_PROLOGUE = r"""# Erzeugt aus einem KAIZEN-ISA-Teil (.kiz). Nicht von Hand aendern --
# Aenderungen gehoeren in die KAIZEN-Quelle, nicht hierher.
#
# Semantik wie kaizen/semantik.py (ADR-0303): 64 Bit mit definiertem
# Umlauf, nachgebildet mit [System.Numerics.BigInteger] -- jede
# Instruktion maskiert selbst, genau wie die normative Semantik.
using namespace System.Numerics

$KzMask64 = ([BigInteger]1 -shl 64) - 1
$KzMask32 = ([BigInteger]1 -shl 32) - 1
$KzSignBit64 = [BigInteger]1 -shl 63
$KzOver64 = [BigInteger]1 -shl 64
$KzSignBit32 = [BigInteger]1 -shl 31
$KzOver32 = [BigInteger]1 -shl 32

function KzS64([BigInteger]$v) {
    $v = $v -band $KzMask64
    if ($v -ge $KzSignBit64) { return $v - $KzOver64 }
    return $v
}
function KzU64([BigInteger]$v) { return $v -band $KzMask64 }
function KzS32([BigInteger]$v) {
    $v = $v -band $KzMask32
    if ($v -ge $KzSignBit32) { return $v - $KzOver32 }
    return $v
}
function KzU32([BigInteger]$v) { return $v -band $KzMask32 }

function KzBitLen([BigInteger]$v) {
    $n = 0
    while ($v -gt 0) { $v = $v -shr 1; $n++ }
    return $n
}
function KzPopCount([BigInteger]$v) {
    $n = 0
    while ($v -gt 0) { if (($v -band 1) -eq 1) { $n++ }; $v = $v -shr 1 }
    return $n
}

$KzSt = New-Object 'System.Collections.Generic.List[System.Numerics.BigInteger]'
$KzCalls = New-Object 'System.Collections.Generic.List[int]'
$KzOut = New-Object 'System.Collections.Generic.List[System.Numerics.BigInteger]'
$KzMem = @{}
$KzHeapAddr = New-Object 'System.Collections.Generic.List[BigInteger]'
$KzHeapSize = New-Object 'System.Collections.Generic.List[BigInteger]'
$KzHeapUsed = New-Object 'System.Collections.Generic.List[bool]'
$KzHeapNext = [BigInteger]0

function KzErr([string]$msg) { Write-Error "kaizen: $msg" -ErrorAction Stop }

function KzPush([BigInteger]$v) {
    if ($KzSt.Count -ge 4096) { KzErr "stack overflow" }
    $KzSt.Add($v)
}
function KzPop() {
    if ($KzSt.Count -le 0) { KzErr "stack underflow" }
    $v = $KzSt[$KzSt.Count - 1]
    $KzSt.RemoveAt($KzSt.Count - 1)
    return $v
}
function KzTDiv([BigInteger]$a, [BigInteger]$b) {
    $q = [BigInteger]::Divide($a, $b)
    return $q
}
function KzMemGet([BigInteger]$addr) {
    $k = [int]$addr
    if ($KzMem.ContainsKey($k)) { return $KzMem[$k] }
    return [BigInteger]0
}
function KzAlloc([BigInteger]$size) {
    if ($size -le 0) { return [BigInteger]0 }
    for ($i = 0; $i -lt $KzHeapAddr.Count; $i++) {
        if (-not $KzHeapUsed[$i] -and $KzHeapSize[$i] -ge $size) { $KzHeapUsed[$i] = $true; return $KzHeapAddr[$i] }
    }
    if ($KzHeapNext -eq 0) { $script:KzHeapNext = [BigInteger]16384 }
    if ($KzHeapNext + $size -gt 32768 -or $KzHeapAddr.Count -ge 256) { return [BigInteger]0 }
    $addr = $KzHeapNext
    $KzHeapAddr.Add($addr); $KzHeapSize.Add($size); $KzHeapUsed.Add($true)
    $script:KzHeapNext = $KzHeapNext + $size
    return $addr
}
function KzFree([BigInteger]$addr) {
    for ($i = 0; $i -lt $KzHeapAddr.Count; $i++) {
        if ($KzHeapAddr[$i] -eq $addr) { $KzHeapUsed[$i] = $false; return }
    }
}
function KzSext([BigInteger]$v, [int]$bits) {
    $maske = ([BigInteger]1 -shl $bits) - 1
    $v = $v -band $maske
    if ((($v -shr ($bits - 1)) -band 1) -eq 1) { return $v - ([BigInteger]1 -shl $bits) }
    return $v
}
@AUSNAHMEN@@FELDER@function KzF2B([double]$d) { return [BigInteger][System.BitConverter]::DoubleToInt64Bits($d) }
function KzB2F([BigInteger]$bits) { return [System.BitConverter]::Int64BitsToDouble([int64](KzS64 $bits)) }
"""


def _ps_two() -> str:
    return "$b = KzPop; $a = KzPop"


def _ps_body(name: str, operands: tuple[int, ...], index: int) -> list[str]:
    _ablehnen("powershell", name, frozenset())
    two = _ps_two()
    nxt = f"$KzPc = {index + 1}"
    simple: dict[str, list[str]] = {
        "ADD": [two, "KzPush (KzS64 ($a + $b))"], "SUB": [two, "KzPush (KzS64 ($a - $b))"],
        "MUL": [two, "KzPush (KzS64 ($a * $b))"],
        "DIV": [two, 'if ($b -eq 0) { KzErr "DIV by zero" }', "KzPush (KzS64 (KzTDiv $a $b))"],
        "MOD": [two, 'if ($b -eq 0) { KzErr "MOD by zero" }',
                "KzPush (KzS64 ($a - $b * (KzTDiv $a $b)))"],
        "NEG": ["KzPush (KzS64 (-(KzPop)))"],
        "AND": [two, "KzPush (KzS64 ((KzU64 $a) -band (KzU64 $b)))"],
        "OR": [two, "KzPush (KzS64 ((KzU64 $a) -bor (KzU64 $b)))"],
        "XOR": [two, "KzPush (KzS64 ((KzU64 $a) -bxor (KzU64 $b)))"],
        "NOT": ["KzPush (KzS64 (-bnot (KzU64 (KzPop))))"],
        "SHL": [two, ('if ($b -lt 0 -or $b -ge 64) { KzPush ([BigInteger]0) } '
                'else { KzPush (KzS64 ((KzU64 $a) -shl [int]$b)) }')],
        "SHR": [two, ('if ($b -lt 0 -or $b -ge 64) { KzPush ([BigInteger]$(if ($a -lt 0) { -1 } else { 0 })) } '
                'else { KzPush (KzS64 ($a -shr [int]$b)) }')],
        "EQ": [two, "KzPush ([BigInteger]$(if ($a -eq $b) { 1 } else { 0 }))"],
        "NE": [two, "KzPush ([BigInteger]$(if ($a -ne $b) { 1 } else { 0 }))"],
        "LT": [two, "KzPush ([BigInteger]$(if ($a -lt $b) { 1 } else { 0 }))"],
        "LE": [two, "KzPush ([BigInteger]$(if ($a -le $b) { 1 } else { 0 }))"],
        "GT": [two, "KzPush ([BigInteger]$(if ($a -gt $b) { 1 } else { 0 }))"],
        "GE": [two, "KzPush ([BigInteger]$(if ($a -ge $b) { 1 } else { 0 }))"],
        "DUP": ['if ($KzSt.Count -lt 1) { KzErr "stack underflow" }',
                "KzPush $KzSt[$KzSt.Count - 1]"],
        "POP": ["[void](KzPop)"],
        "SWAP": [two, "KzPush $b; KzPush $a"],
        "OVER": ['if ($KzSt.Count -lt 2) { KzErr "stack underflow" }',
                 "KzPush $KzSt[$KzSt.Count - 2]"],
        "ROT": ['if ($KzSt.Count -lt 3) { KzErr "stack underflow" }',
                "$ra = $KzSt[$KzSt.Count - 3]; $rb = $KzSt[$KzSt.Count - 2]; $rc = $KzSt[$KzSt.Count - 1]",
                "$KzSt[$KzSt.Count - 3] = $rb; $KzSt[$KzSt.Count - 2] = $rc; $KzSt[$KzSt.Count - 1] = $ra"],
        "NOP": [],
        "OUT": ['if ($KzOut.Count -ge 4096) { KzErr "OUT: output buffer full" }', "$KzOut.Add((KzPop))"],
        "IN": ['if ($KzIp -ge $KzArgs.Count) { KzErr "IN: no more input values" }',
               "KzPush $KzArgs[$KzIp]; $KzIp++"],
        "LOADI": ["$addr = KzPop",
                  'if ($addr -lt 0 -or $addr -ge 65536) { KzErr "address outside memory" }',
                  "KzPush (KzMemGet $addr)"],
        "STOREI": ["$addr = KzPop",
                   'if ($addr -lt 0 -or $addr -ge 65536) { KzErr "address outside memory" }',
                   "$KzMem[[int]$addr] = KzPop"],
        "RET": ['if ($KzCp -le 0) { KzErr "RET without CALL" }',
                "$KzCp--; $KzPc = $KzCalls[$KzCp]"],
        "HALT": ["$KzRunning = $false"],
    }
    if name in simple:
        body = list(simple[name])
        if name not in ("RET", "HALT"):
            body.append(nxt)
        return body
    extended = _ps_extended(name, index)
    if extended is not None:
        return extended
    if name in ("PUSHI", "PUSHW"):
        return [f"KzPush ([BigInteger]{operands[0]})", nxt]
    if name == "APPW":
        return [f"$a = KzPop; KzPush (KzS64 ($a * 65536 + {operands[0]}))", nxt]
    if name == "LOAD":
        return [f"KzPush (KzMemGet ([BigInteger]{operands[0]}))", nxt]
    if name == "STORE":
        return [f"$KzMem[{operands[0]}] = KzPop", nxt]
    if name == "JMP":
        return [f"$KzPc = {operands[0]}"]
    if name == "TRY":
        return [f'if ($KzFang.Count -ge {HANDLER_MAX}) {{ KzErr "too many nested TRY" }}',
                f"$KzFang.Add([int[]]@({operands[0]}, $KzSt.Count, $KzCp))", nxt]
    if name == "ENDTRY":
        return ['if ($KzFang.Count -eq 0) { KzErr "ENDTRY without TRY" }', "$KzFang.RemoveAt($KzFang.Count - 1)", nxt]
    if name == "THROW":
        return ["$a = KzPop", "$h = KzZumHandler $a $KzSt.Count; $KzCp = $h[2]; $KzPc = $h[0]"]
    if name in FELDBEFEHLE:
        return [f"$KzSteps += KzFeld '{name}' {FELDBEFEHLE[name]}", nxt]
    if name == "JZ":
        return [f"$KzPc = if ((KzPop) -eq 0) {{ {operands[0]} }} else {{ {index + 1} }}"]
    if name == "JNZ":
        return [f"$KzPc = if ((KzPop) -ne 0) {{ {operands[0]} }} else {{ {index + 1} }}"]
    if name == "CALL":
        return ['if ($KzCp -ge 4096) { KzErr "call depth exceeded" }',
                # C435 (07.10.): `.Add()` hängt immer an -- nach dem ersten RET-dann-CALL
                # steht die Rückkehradresse nicht mehr am Index $KzCp, sondern eins weiter vorn
                # (die Liste waechst, aber nichts wird je entfernt). Wie bei bash (`KZ_CALLS[KZ_CP]=`)
                # die Zelle an $KzCp überschreiben, nur beim allerersten Mal an dieser Tiefe wachsen.
                (f"if ($KzCp -lt $KzCalls.Count) {{ $KzCalls[$KzCp] = {index + 1} }} "
                 f"else {{ $KzCalls.Add({index + 1}) }}; $KzCp++; $KzPc = {operands[0]}")]
    raise KaizenDecodeError(f"powershell target does not know instruction {name!r}")


def _ps_extended(name: str, index: int) -> list[str] | None:
    nxt = f"$KzPc = {index + 1}"
    two = _ps_two()
    one = "$a = KzPop"
    ftwo = f"{two}; $fb = KzB2F $b; $fa = KzB2F $a"
    fone = f"{one}; $fa = KzB2F $a"
    table: dict[str, list[str]] = {
        "PICK": ["$n = [int](KzPop)",
                 'if ($n -lt 0 -or $n -ge $KzSt.Count) { KzErr "PICK outside the stack" }',
                 "KzPush $KzSt[$KzSt.Count - 1 - $n]"],
        "DEPTH": ["KzPush ([BigInteger]$KzSt.Count)"],
        # datenparallel (Owner-Freigabe 12.11.2026): ein Skript ist ein Thread, das gemeinsame Feld sind seine Argumente
        "TID": ["KzPush ([BigInteger]0)"],
        "INCNT": ["KzPush ([BigInteger]$KzArgs.Count)"],
        "INAT": ["$addr = KzPop",
                 'if ($addr -lt 0 -or $addr -ge $KzArgs.Count) { KzErr "INAT outside the field" }',
                 "$kzstelle = [int]$addr", "KzPush $KzArgs[$kzstelle]"],
        "NIP": [two, "KzPush $b"],
        "TUCK": [two, "KzPush $b; KzPush $a; KzPush $b"],
        "MULHU": [two, "KzPush (KzS64 (((KzU64 $a) * (KzU64 $b)) -shr 64))"],
        "BSWAP": [one, "$u = KzU64 $a; $r = [BigInteger]0",
                  "for ($i = 0; $i -lt 8; $i++) { $r = ($r -shl 8) + (($u -shr (8 * $i)) -band 0xFF) }", "KzPush (KzS64 $r)"],
        "FRINT": [fone, 'if ([double]::IsNaN($fa) -or [double]::IsInfinity($fa)) { KzErr "FRINT on NaN or infinity" }',
                  "$fb = [Math]::Round($fa, [MidpointRounding]::ToEven)",
                  "KzPush $(if ($fb -eq 0) { KzS64 ((KzF2B $fa) -band ([BigInteger]1 -shl 63)) } else { KzF2B $fb })"],
        "ABS": [one, "KzPush (KzS64 ([BigInteger]::Abs((KzS64 $a))))"],
        "MIN": [two, "KzPush $(if ((KzS64 $a) -lt (KzS64 $b)) { KzS64 $a } else { KzS64 $b })"],
        "MAX": [two, "KzPush $(if ((KzS64 $a) -gt (KzS64 $b)) { KzS64 $a } else { KzS64 $b })"],
        "SAR": [two, ('if ($b -lt 0 -or $b -ge 64) { KzPush ([BigInteger]$(if ($a -lt 0) { -1 } else { 0 })) } '
                'else { KzPush (KzS64 ($a -shr [int]$b)) }')],
        "SHRU": [two, ('if ($b -lt 0 -or $b -ge 64) { KzPush ([BigInteger]0) } '
                 'else { KzPush (KzS64 ((KzU64 $a) -shr [int]$b)) }')],
        "ROL": [two, "$n = [int]((KzU64 $b) % 64)",
                ("KzPush $(if ($n -eq 0) { KzS64 (KzU64 $a) } else { "
                "KzS64 ((((KzU64 $a) -shl $n) -bor ((KzU64 $a) -shr (64 - $n))) -band $KzMask64) })")],
        "ROR": [two, "$n = [int]((KzU64 $b) % 64)",
                ("KzPush $(if ($n -eq 0) { KzS64 (KzU64 $a) } else { "
                "KzS64 ((((KzU64 $a) -shr $n) -bor ((KzU64 $a) -shl (64 - $n))) -band $KzMask64) })")],
        "DIVU": [two, 'if ((KzU64 $b) -eq 0) { KzErr "DIVU by zero" }',
                 "KzPush (KzS64 ([BigInteger]::Divide((KzU64 $a), (KzU64 $b))))"],
        "MODU": [two, 'if ((KzU64 $b) -eq 0) { KzErr "MODU by zero" }',
                 "KzPush (KzS64 ([BigInteger]::Remainder((KzU64 $a), (KzU64 $b))))"],
        "LTU": [two, "KzPush ([BigInteger]$(if ((KzU64 $a) -lt (KzU64 $b)) { 1 } else { 0 }))"],
        "GTU": [two, "KzPush ([BigInteger]$(if ((KzU64 $a) -gt (KzU64 $b)) { 1 } else { 0 }))"],
        "CLZ": [one, "$u = KzU64 $a",
                "KzPush ([BigInteger]$(if ($u -eq 0) { 64 } else { 64 - (KzBitLen $u) }))"],
        "POPCNT": [one, "KzPush ([BigInteger](KzPopCount (KzU64 $a)))"],
        "WRAP32": [one, "KzPush (KzS64 (KzS32 $a))"],
        "WRAP64": [one, "KzPush (KzS64 $a)"],
        "SEXT8": [one, "KzPush (KzS64 (KzSext $a 8))"],
        "SEXT16": [one, "KzPush (KzS64 (KzSext $a 16))"],
        "SEXT32": [one, "KzPush (KzS64 (KzSext $a 32))"],
        "ZEXT32": [one, "KzPush (KzS64 (KzU32 $a))"],
        "SHRU32": [two, ('if ($b -lt 0 -or $b -ge 32) { KzPush ([BigInteger]0) } '
                   'else { KzPush (KzS64 (KzS32 ((KzU32 $a) -shr [int]$b))) }')],
        "ROL32": [two, "$n = [int]((KzU64 $b) % 32)",
                  ("KzPush $(if ($n -eq 0) { KzS64 (KzS32 (KzU32 $a)) } else { "
                  "KzS64 (KzS32 ((((KzU32 $a) -shl $n) -bor ((KzU32 $a) -shr (32 - $n))) -band $KzMask32)) })")],
        "ROR32": [two, "$n = [int]((KzU64 $b) % 32)",
                  ("KzPush $(if ($n -eq 0) { KzS64 (KzS32 (KzU32 $a)) } else { "
                  "KzS64 (KzS32 ((((KzU32 $a) -shr $n) -bor ((KzU32 $a) -shl (32 - $n))) -band $KzMask32)) })")],
        "DIVU32": [two, 'if ((KzU32 $b) -eq 0) { KzErr "DIVU32 by zero" }',
                   "KzPush (KzS64 (KzS32 ([BigInteger]::Divide((KzU32 $a), (KzU32 $b)))))"],
        "MODU32": [two, 'if ((KzU32 $b) -eq 0) { KzErr "MODU32 by zero" }',
                   "KzPush (KzS64 (KzS32 ([BigInteger]::Remainder((KzU32 $a), (KzU32 $b)))))"],
        "LTU32": [two, "KzPush ([BigInteger]$(if ((KzU32 $a) -lt (KzU32 $b)) { 1 } else { 0 }))"],
        "GTU32": [two, "KzPush ([BigInteger]$(if ((KzU32 $a) -gt (KzU32 $b)) { 1 } else { 0 }))"],
        "CLZ32": [one, "$u = KzU32 $a",
                  "KzPush ([BigInteger]$(if ($u -eq 0) { 32 } else { 32 - (KzBitLen $u) }))"],
        "POPCNT32": [one, "KzPush ([BigInteger](KzPopCount (KzU32 $a)))"],
        "ALLOC": [one, "KzPush (KzAlloc $a)"],
        "FREE": [one, "KzFree $a"],
        "MEMCPY": ["$ln = KzPop", "$src = KzPop", "$dst = KzPop",
                   'if ($ln -lt 0) { KzErr "MEMCPY with a negative length" }',
                   "for ($i = [BigInteger]0; $i -lt $ln; $i += 1) {",
                   ('    if ($dst+$i -lt 0 -or $dst+$i -ge 65536 -or $src+$i -lt 0 -or $src+$i -ge 65536) '
                   '{ KzErr "address outside memory" }'),
                   "    $KzMem[[int]($dst + $i)] = KzMemGet ($src + $i)",
                   "}"],
        "MEMSET": ["$ln = KzPop", "$c = KzPop", "$dst = KzPop",
                   'if ($ln -lt 0) { KzErr "MEMSET with a negative length" }',
                   "for ($i = [BigInteger]0; $i -lt $ln; $i += 1) {",
                   '    if ($dst+$i -lt 0 -or $dst+$i -ge 65536) { KzErr "address outside memory" }',
                   "    $KzMem[[int]($dst + $i)] = $c",
                   "}"],
        "MEMCMP": ["$ln = KzPop", two, "$c = [BigInteger]0",
                   "for ($i = [BigInteger]0; $i -lt $ln; $i += 1) {",
                   ('    if ($a+$i -lt 0 -or $a+$i -ge 65536 -or $b+$i -lt 0 -or $b+$i -ge 65536) '
                   '{ KzErr "address outside memory" }'),
                   "    $x = KzMemGet ($a + $i); $y = KzMemGet ($b + $i)",
                   "    if ($x -ne $y) { $c = if ($x -lt $y) { -1 } else { 1 }; break }",
                   "}", "KzPush ([BigInteger]$c)"],
        "LOADB": [one, '$addrdiv = [BigInteger]::Divide($a, 8); $addrmod = $a - $addrdiv * 8',
                  'if ($a -lt 0 -or $addrdiv -ge 65536) { KzErr "address outside memory" }',
                  "$cell = KzMemGet $addrdiv",
                  "KzPush (((KzU64 $cell) -shr [int]($addrmod * 8)) -band 0xFF)"],
        "STOREB": [two, '$addrdiv = [BigInteger]::Divide($b, 8); $addrmod = $b - $addrdiv * 8',
                   'if ($b -lt 0 -or $addrdiv -ge 65536) { KzErr "address outside memory" }',
                   "$cell = KzU64 (KzMemGet $addrdiv)",
                   "$n = [int]($addrmod * 8)",
                   ("$KzMem[[int]$addrdiv] = KzS64 (($cell -band (-bnot ([BigInteger]0xFF -shl $n))) "
                   "-bor (($a -band 0xFF) -shl $n))")],
        "ITOF": [one, "KzPush (KzF2B ([double]$a))"],
        "FTOI": [one, "$fa = KzB2F $a",
                 'if ([double]::IsNaN($fa) -or [double]::IsInfinity($fa)) { KzErr "FTOI on NaN or infinity" }',
                 "KzPush (KzS64 ([BigInteger]([Math]::Truncate($fa))))"],
        "FADD": [ftwo, "KzPush (KzF2B ($fa + $fb))"],
        "FSUB": [ftwo, "KzPush (KzF2B ($fa - $fb))"],
        "FMUL": [ftwo, "KzPush (KzF2B ($fa * $fb))"],
        "FDIV": [ftwo, 'if ($fb -eq 0) { KzErr "FDIV by zero" }', "KzPush (KzF2B ($fa / $fb))"],
        "FNEG": [fone, "KzPush (KzF2B (-$fa))"],
        "FLT": [ftwo, "KzPush ([BigInteger]$(if ($fa -lt $fb) { 1 } else { 0 }))"],
        "FEQ": [ftwo, "KzPush ([BigInteger]$(if ($fa -eq $fb) { 1 } else { 0 }))"],
        "FSQRT": [fone, 'if ($fa -lt 0) { KzErr "FSQRT of a negative number" }',
                  "KzPush (KzF2B ([Math]::Sqrt($fa)))"],
        "FFLOOR": [fone, "KzPush (KzF2B ([Math]::Floor($fa)))"],
        "FABS": [fone, "KzPush (KzF2B ([Math]::Abs($fa)))"],
        "F32DEMOTE": [fone, ('if (-not [double]::IsInfinity($fa) -and [double]::IsInfinity([double][float]$fa)) '
                             '{ KzErr "F32DEMOTE: value too large for float" }'), "KzPush (KzF2B ([double]([float]$fa)))"],
        "F32PROMOTE": [fone, "KzPush (KzF2B ($fa))"],
    }
    if name == "CALLI":
        return ["$addr = [int](KzPop)",
                'if ($KzCp -ge 4096) { KzErr "call depth exceeded" }',
                # C435: dieselbe Korrektur wie bei "CALL" -- siehe dort.
                (f"if ($KzCp -lt $KzCalls.Count) {{ $KzCalls[$KzCp] = {index + 1} }} "
                 f"else {{ $KzCalls.Add({index + 1}) }}; $KzCp++; $KzPc = $addr")]
    body = table.get(name)
    return None if body is None else body + [nxt]


#: Ausnahmen in PowerShell (nur Programme mit TRY, ENDTRY oder THROW); Regeln: `ausnahmen.py`
_PS_AUSNAHMEN = r"""$KzFang = New-Object 'System.Collections.Generic.List[int[]]'
$KzFangbar = @(@FANGBAR@)
function KzZumHandler([BigInteger]$code, [int]$tiefe) {
    if ($KzFang.Count -eq 0) { KzErr "uncaught THROW $code" }
    $h = $KzFang[$KzFang.Count - 1]; $KzFang.RemoveAt($KzFang.Count - 1)
    if ($tiefe -lt $h[1]) { KzErr "stack is below the TRY level" }
    $KzSt.RemoveRange($h[1], $KzSt.Count - $h[1])
    $KzSt.Add($code)
    return $h
}
function KzCode([string]$text) {
    foreach ($f in $KzFangbar) { if ($text.Contains($f[0])) { return $f[1] } }
    return 0
}
"""
#: Feldbefehle in PowerShell (nur Programme, die sie benutzen); Reihenfolge der Prüfungen wie `felder.feld_rechnen`
_PS_FELDER = r"""function KzBereich([BigInteger]$a, [BigInteger]$n) {
    if ($n -gt 0 -and ($a -lt 0 -or $a -ge 65536 -or $n -gt 65536 - $a)) { KzErr "address outside memory" }
}
function KzZelle([int]$a) { if ($KzMem.ContainsKey($a)) { return KzB2F $KzMem[$a] }; return 0.0 }
function KzFeld([string]$name, [int]$anzahl) {
    $w = New-Object 'BigInteger[]' $anzahl
    for ($i = $anzahl - 1; $i -ge 0; $i--) { $w[$i] = KzPop }
    $n = $w[$anzahl - 1]
    if ($name -eq 'VFMATMUL') {
        $z, $a, $b, $m, $k, $n = $w
        if ($m -lt 0 -or $k -lt 0 -or $n -lt 0) { KzErr "VFMATMUL with a negative length" }
        if ($m -eq 0 -or $n -eq 0) { return 0 }
        if ($m -gt 65536 -or $k -gt 65536 -or $n -gt 65536) { KzErr "address outside memory" }
        KzBereich $z ($m * $n); KzBereich $a ($m * $k); KzBereich $b ($k * $n)
        for ($i = 0; $i -lt $m; $i++) {
            for ($j = 0; $j -lt $n; $j++) {
                [double]$s = 0.0
                for ($q = 0; $q -lt $k; $q++) { [double]$p = (KzZelle ($a + $i * $k + $q)) * (KzZelle ($b + $q * $n + $j)); $s = $s + $p }
                $KzMem[[int]($z + $i * $n + $j)] = KzF2B $s
            }
        }
        return [int]([BigInteger]::Divide($m * $k * $n, 16))
    }
    if ($n -lt 0) { KzErr "$name with a negative length" }
    if ($name -eq 'VFSUM' -or $name -eq 'VFDOT') {
        KzBereich $w[0] $n
        if ($name -eq 'VFDOT') { KzBereich $w[1] $n }
        [double]$s = 0.0
        for ($i = 0; $i -lt $n; $i++) {
            [double]$p = KzZelle ($w[0] + $i)
            if ($name -eq 'VFDOT') { $p = $p * (KzZelle ($w[1] + $i)) }
            $s = $s + $p
        }
        KzPush (KzF2B $s)
    } else {
        KzBereich $w[0] $n; KzBereich $w[1] $n
        if ($name -ne 'VFSCALE') { KzBereich $w[2] $n } else { $y = KzB2F $w[2] }
        for ($i = 0; $i -lt $n; $i++) {
            $x = KzZelle ($w[1] + $i)
            if ($name -ne 'VFSCALE') { $y = KzZelle ($w[2] + $i) }
            [double]$p = $(if ($name -eq 'VFADD') { $x + $y } else { $x * $y })
            $KzMem[[int]($w[0] + $i)] = KzF2B $p
        }
    }
    return [int]([BigInteger]::Divide($n, 16))
}
"""


def _ps_vorspann(namen: set[str], mit_try: bool) -> str:
    fangbar = ", ".join(f"@('{teil}', {code})" for teil, code in FANGBAR)
    return (_PS_PROLOGUE.replace("@AUSNAHMEN@", _PS_AUSNAHMEN.replace("@FANGBAR@", fangbar) if mit_try else "")
            .replace("@FELDER@", _PS_FELDER if namen & set(FELDBEFEHLE) else ""))


def compile_bitcode_to_powershell(bitcode: bytes, *, function_name: str = "KaizenProgram", ausgabe: str = "auto") -> str:
    """Bitcode -> PowerShell-Skript. Eingaben als Argumente, Ausgabe
    zeilenweise (wie `python_skript`). ``[System.Numerics.BigInteger]``
    bildet die normative Semantik (`kaizen/semantik.py`, ADR-0303) ohne
    Abweichung nach -- jede Instruktion maskiert selbst auf 64 bzw.
    32 Bit, genauso wie die normative Semantik es tut. `ausgabe` wie bei `python_skript`."""
    from .rahmen import _ausgabeart

    bedingung = {"auto": "$KzOut.Count -gt 1 -and $KzPrintable", "zahlen": "$false",
                 "text": "$KzPrintable"}[_ausgabeart(ausgabe)]
    parsed = _parsed(bitcode, "powershell")
    namen = {name for name, _ in parsed}
    mit_try = bool(namen & {"TRY", "ENDTRY", "THROW"})
    lines = [_ps_vorspann(namen, mit_try),
             "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8",
             "$KzArgs = New-Object 'System.Collections.Generic.List[System.Numerics.BigInteger]'",
             "foreach ($rawArg in $args) { $KzArgs.Add([BigInteger]::Parse($rawArg)) }",
             "$KzIp = 0; $KzCp = 0; $KzPc = 0; $KzSteps = 0; $KzMaxSteps = 1000000",
             "$KzRunning = $true",
             f"function {function_name}Run() {{",
             "    while ($KzRunning) {",
             "        $KzSteps++",
             '        if ($KzSteps -gt $KzMaxSteps) { KzErr "exceeded max_steps" }',
             *(["        $KzTiefe = $KzSt.Count; $KzAb = [Math]::Max(0, $KzTiefe - 6); $KzOben = $KzSt.GetRange($KzAb, $KzTiefe - $KzAb)",
                "        try {"] if mit_try else []),
             "        switch ($KzPc) {"]
    for index, (name, operands) in enumerate(parsed):
        lines.append(f"            {index} {{")
        lines.extend("                " + part for part in _ps_body(name, operands, index))
        if name == "RET" and mit_try:
            lines.append("                while ($KzFang.Count -gt 0 -and $KzFang[$KzFang.Count - 1][2] -gt $KzCp) "
                         "{ $KzFang.RemoveAt($KzFang.Count - 1) }")
        lines.append("            }")
    lines += ['            default { KzErr "program ran past its last instruction without HALT" }',
              "        }",
              *(["        } catch {",
                 "            $KzFehler = [string]$_",
                 "            $KzNr = KzCode $KzFehler",
                 ("            if ($KzNr -eq 0 -or $KzFang.Count -eq 0 -or $KzTiefe -lt $KzFang[$KzFang.Count - 1][1]) "
                  "{ [Console]::Error.WriteLine($KzFehler); exit 1 }"),
                 "            $KzSt.RemoveRange($KzAb, $KzSt.Count - $KzAb); $KzSt.AddRange($KzOben)",
                 "            $h = KzZumHandler $KzNr $KzTiefe; $KzCp = $h[2]; $KzPc = $h[0]",
                 "        }"] if mit_try else []),
              "    }",
              "}",
              "",
              f"{function_name}Run",
              "",
              "$KzPrintable = $true",
              "foreach ($o in $KzOut) {",
              "    $ov = [int64](KzS64 $o)",
              ("    if (-not (($ov -ge 32 -and $ov -le 0x10FFFF) -or $ov -eq 9 -or $ov -eq 10 -or $ov -eq 13)) "
              "{ $KzPrintable = $false; break }"),
              "}",
              f"if ({bedingung}) {{",
              "    $KzText = New-Object System.Text.StringBuilder",
              "    foreach ($o in $KzOut) { [void]$KzText.Append([char]::ConvertFromUtf32([int]$o)) }",
              "    [Console]::Out.Write($KzText.ToString())",
              "} else {",
              "    foreach ($o in $KzOut) { [Console]::Out.WriteLine([string]$o) }",
              "}"]
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- #
# Batch (.bat) -- ``set /a``, 32 Bit
# --------------------------------------------------------------------------- #
#: Indirekte Variablen (`ST_<n>`, `MEM_<n>`, ...) über die doppelte
#: Indirektion ``call set "x=%%NAME_!IDX!%%"`` gelesen -- **gemessen**:
#: ``!NAME_%IDX%!`` (ein Ausdruck, kein zweifaches `call set`) liefert
#: innerhalb eines `for`/`if`-Blocks den Stand **vor** dem Block (die
#: klassische verzoegerte-Erweiterung-Falle trifft auch die indirekte
#: Form), ausserhalb eines Blocks sogar gar nichts Lesbares. Schreiben
#: (``set "NAME_!IDX!=wert"``) braucht den Umweg nicht.
_BAT_PROLOGUE = r'''@echo off
rem Erzeugt aus einem KAIZEN-ISA-Teil (.kiz). Nicht von Hand aendern --
rem Aenderungen gehoeren in die KAIZEN-Quelle, nicht hierher.
rem
rem Semantik wie kaizen/semantik.py (ADR-0303), hier auf die 32 Bit von
rem `set /a` beschraenkt (siehe Moduldoku shell_targets.py).
setlocal enabledelayedexpansion
set /a SP=0, CP=0, OC=0, PC=0, STEPS=0, MAXSTEPS=1000000
set /a HEAP_NEXT=0, HEAP_COUNT=0

rem Befund P1 (05.10. 15:2x), empirisch nachvollzogen: `if "%~1"=="" ...` und
rem `set "ARG_!ARGC!=%~1"` setzen eine Eingabe in eine angefuehrte Zeile ein -- ein
rem Argument mit einem eingebetteten `"` bricht die Anfuehrung, ein folgendes `&` haengt
rem einen beliebigen Befehl an (gemessen: `1" & echo x >datei & echo "` legte wirklich
rem eine Datei an). `for %%A in (%1) do ...` (ohne Anfuehrungszeichen) liest den Wert
rem dagegen nur als Text in eine Variable ein, ohne ihn als Befehlszeile neu zu lesen --
rem damit laesst sich auch "keine weiteren Argumente" gefahrlos feststellen. Erst NACH
rem der Pruefung gegen ein reines Zahlenmuster (per `findstr`, ebenfalls ungefuehrt) darf
rem der Wert in eine angefuehrte Zuweisung -- dann kann er kein Anfuehrungszeichen und
rem kein `&`/`|` mehr enthalten.
rem Befund P3 (05.10. 15:5x), gemessen: eine Zahl in Anfuehrungszeichen (etwa aus
rem `cmd /s /c ""p.bat" "21""`) traegt die Anfuehrungszeichen wirklich in %1 -- das reine
rem Zahlenmuster ohne sie lehnt sie dann faelschlich ab (Bedienfehler, keine Luecke). Das
rem Muster erlaubt deshalb hoechstens ein Anfuehrungszeichen vorn und hinten (dreifaches
rem Anfuehrungszeichen escaped eines innerhalb der findstr-Anfuehrung); erst NACH dieser
rem Pruefung wird ein etwaiges Anfuehrungszeichen aus der sicher eingelesenen Kopie
rem entfernt (`%%VAR:"=%%` ohne umschliessende Anfuehrung -- an dieser Stelle gefahrlos,
rem weil das Muster bereits bestaetigt hat, dass nur Ziffern, `-` und `"` enthalten sind).
rem **Gemessen**: `%%~A` (Tilde-Modifikator) im `for`, probiert als Weg, die Anfuehrung
rem schon beim Einlesen zu entfernen, war selbst angreifbar -- ein Wert mit einem blossen
rem `&` erzeugte trotzdem die Markerdatei (vermutlich eine eigene Neuauswertung des
rem Tilde-Modifikators). `%%A` ohne Tilde ist die gepruefte, sichere Form.
set ARGC=0
:KZ_ARGLOOP
set "KZ_ARGTMP="
for %%A in (%1) do set "KZ_ARGTMP=%%A"
if not defined KZ_ARGTMP goto :KZ_ARGSDONE
echo.%1|findstr /r "^"""*-*[0-9][0-9]*"""*$" >nul
if errorlevel 1 (call :KZ_ERR "input is not an integer")
if defined KZ_ARGTMP set KZ_ARGTMP=%KZ_ARGTMP:"=%
set /a ARGC+=1
set "ARG_!ARGC!=%KZ_ARGTMP%"
shift
goto :KZ_ARGLOOP
:KZ_ARGSDONE
set /a IP=0

goto :KZ_START

:KZ_ERR
rem `exit /b` beendet nur den naechsten `call`, nicht das ganze Skript
rem (**gemessen**: der Lauf lief nach einem ausgeloesten Fehler munter
rem weiter, mit stehengebliebenem Zustand) -- dieses Ziel laeuft immer
rem als eigener Prozess (cmd /c), deshalb beendet das blosse `exit` ohne
rem `/b` wirklich alles, unabhaengig von der Aufruftiefe.
echo kaizen: %~1 1>&2
exit 1

rem Jede Subroutine unten kopiert %1/%2/... zuerst mit blossem `set`
rem (Text, keine Auswertung) in eigene Variablen -- **gemessen**: ein
rem Parameterwert wie INT32_MIN (-2147483648), direkt als Text in einen
rem `set /a`-Ausdruck oder einen `if`-Vergleich eingesetzt, trifft dieselbe
rem Falle wie der Literal `-2147483648` im Quelltext (die positive Zahl
rem 2147483648 wird vor der Vorzeichenumkehr geprueft und ist zu gross).
rem Eine vorher per `set /a` zugewiesene Variable hat dieses Problem nicht
rem -- deshalb erst kopieren, dann ausschliesslich mit der Kopie rechnen.

:KZ_DIVMOD
rem %1=a %2=b %3=0(div)/1(mod)
set "KZ_P1=%~1"
set "KZ_P2=%~2"
set "KZ_P3=%~3"
if !KZ_P2! equ 0 (
    if !KZ_P3! equ 0 (call :KZ_ERR "DIV by zero") else (call :KZ_ERR "MOD by zero")
)
if !KZ_P1! equ -2147483648 if !KZ_P2! equ -1 (
    if !KZ_P3! equ 0 (set /a "RESULT=(-2147483647-1)") else (set /a RESULT=0)
    exit /b 0
)
if !KZ_P3! equ 0 (set /a "RESULT=KZ_P1/KZ_P2") else (set /a "RESULT=KZ_P1%%KZ_P2")
exit /b 0

:KZ_ALLOC
rem %1=size -> RESULT
set "KZ_P1=%~1"
set /a KZ_I=0
:KZ_ALLOC_SCAN
if !KZ_I! geq !HEAP_COUNT! goto :KZ_ALLOC_NEW
call set "KZ_HU=%%HEAP_USED_!KZ_I!%%"
call set "KZ_HS=%%HEAP_SIZE_!KZ_I!%%"
if !KZ_HU! equ 0 if !KZ_HS! geq !KZ_P1! (
    set "HEAP_USED_!KZ_I!=1"
    call set "RESULT=%%HEAP_ADDR_!KZ_I!%%"
    exit /b 0
)
set /a KZ_I+=1
goto :KZ_ALLOC_SCAN
:KZ_ALLOC_NEW
if !KZ_P1! leq 0 (set /a RESULT=0 & exit /b 0)
if !HEAP_NEXT! equ 0 (set /a HEAP_NEXT=16384)
set /a "KZ_END=HEAP_NEXT+KZ_P1"
if !KZ_END! gtr 32768 (set /a RESULT=0 & exit /b 0)
if !HEAP_COUNT! geq 256 (set /a RESULT=0 & exit /b 0)
set /a "HEAP_ADDR_!HEAP_COUNT!=HEAP_NEXT"
set /a "HEAP_SIZE_!HEAP_COUNT!=KZ_P1"
set "HEAP_USED_!HEAP_COUNT!=1"
set /a RESULT=HEAP_NEXT
set /a "HEAP_NEXT+=KZ_P1"
set /a HEAP_COUNT+=1
exit /b 0

:KZ_FREE
rem %1=addr
set "KZ_P1=%~1"
set /a KZ_I=0
:KZ_FREE_SCAN
if !KZ_I! geq !HEAP_COUNT! exit /b 0
call set "KZ_HA=%%HEAP_ADDR_!KZ_I!%%"
if !KZ_HA! equ !KZ_P1! (set "HEAP_USED_!KZ_I!=0" & exit /b 0)
set /a KZ_I+=1
goto :KZ_FREE_SCAN

:KZ_CLZ32
rem %1=wert (als Bitmuster) -> RESULT
set "KZ_P1=%~1"
set /a RESULT=32
for /l %%b in (31,-1,0) do (
    set /a "KZ_BIT=(KZ_P1 >> %%b) & 1"
    if !KZ_BIT! equ 1 (
        set /a RESULT=31-%%b
        goto :KZ_CLZ32_DONE
    )
)
:KZ_CLZ32_DONE
exit /b 0

:KZ_POPCNT32
rem %1=wert -> RESULT
set "KZ_P1=%~1"
set /a RESULT=0
for /l %%b in (0,1,31) do (
    set /a "KZ_BIT=(KZ_P1 >> %%b) & 1"
    set /a "RESULT+=KZ_BIT"
)
exit /b 0

:KZ_SLT32
rem %1=a %2=b -> RESULT (1 wenn a<b vorzeichenbehaftet, sonst 0).
rem
rem Gemessen (ZEN-117, 05.10.): "if %%a%% lss %%b%%" ist in cmd.exe falsch,
rem sobald BEIDE Operanden im Betrag >= 2^30 liegen (1073741823 noch
rem richtig, 1073741824 schon falsch) -- unabhaengig vom Vorzeichen. Ein
rem Vergleich gegen die Konstante 0 bleibt dagegen bei jedem Betrag
rem richtig (bis INT32_MIN/MAX geprueft). Deshalb hier zuerst das
rem Vorzeichen trennen (a^b<0 heisst unterschiedliches Vorzeichen) und
rem nur bei gleichem Vorzeichen subtrahieren (dort kann a-b nicht
rem ueberlaufen) -- jede Teilpruefung vergleicht nur noch gegen 0.
set "KZ_P1=%~1"
set "KZ_P2=%~2"
set /a "KZ_SXOR=KZ_P1 ^ KZ_P2"
if !KZ_SXOR! lss 0 (
    if !KZ_P1! lss 0 (set /a RESULT=1) else (set /a RESULT=0)
) else (
    set /a "KZ_SDIFF=KZ_P1-KZ_P2"
    if !KZ_SDIFF! lss 0 (set /a RESULT=1) else (set /a RESULT=0)
)
exit /b 0

:KZ_UDIVMOD32
rem %1=a %2=b -> UQ, UR (vorzeichenlose 32-Bit-Division, restaurierend).
rem Eigene Namen (KZ_UA/KZ_UB), nicht KZ_P1/KZ_P2 -- diese Routine ruft
rem selbst :KZ_SLT32 auf, das KZ_P1/KZ_P2 fuer seine eigenen Parameter
rem ueberschreibt (**gemessen**: ohne eigene Namen wurde das Bit nach dem
rem ersten Durchlauf immer 0, weil KZ_P1 auf den SLT32-Parameter zeigte).
set "KZ_UA=%~1"
set "KZ_UB=%~2"
set /a UQ=0, UR=0
for /l %%b in (31,-1,0) do (
    set /a "KZ_BIT=(KZ_UA >> %%b) & 1"
    set /a "UR=(UR << 1) | KZ_BIT"
    set /a "KZ_URF=UR ^ 0x80000000"
    set /a "KZ_BF=KZ_UB ^ 0x80000000"
    call :KZ_SLT32 !KZ_URF! !KZ_BF!
    if !RESULT! equ 0 (
        set /a "UR-=KZ_UB"
        set /a "UQ = UQ | (1 << %%b)"
    )
)
exit /b 0

:KZ_START
'''


def _bat_push(expr: str) -> list[str]:
    return ["if !SP! geq 4096 (call :KZ_ERR \"stack overflow\")",
            f'set /a "ST_!SP!={expr}"',
            "set /a SP+=1"]


def _bat_one() -> list[str]:
    return ["if !SP! leq 0 (call :KZ_ERR \"stack underflow\")",
            "set /a SP-=1",
            'call set "KZA=%%ST_!SP!%%"']


def _bat_two() -> list[str]:
    return ["if !SP! leq 1 (call :KZ_ERR \"stack underflow\")",
            "set /a SP-=1", 'call set "KZB=%%ST_!SP!%%"',
            "set /a SP-=1", 'call set "KZA=%%ST_!SP!%%"']


def _bat_body(name: str, operands: tuple[int, ...], index: int) -> list[str]:
    _ablehnen("bat", name, _BAT_ABGELEHNT)
    two = _bat_two()
    one = _bat_one()
    nxt = f"set /a PC={index + 1}"
    simple: dict[str, list[str]] = {
        "ADD": [*two, *_bat_push("KZA+KZB")], "SUB": [*two, *_bat_push("KZA-KZB")],
        "MUL": [*two, *_bat_push("KZA*KZB")],
        "DIV": [*two, "call :KZ_DIVMOD !KZA! !KZB! 0", *_bat_push("RESULT")],
        "MOD": [*two, "call :KZ_DIVMOD !KZA! !KZB! 1", *_bat_push("RESULT")],
        "NEG": [*one, *_bat_push("-KZA")],
        "AND": [*two, *_bat_push("KZA & KZB")], "OR": [*two, *_bat_push("KZA | KZB")],
        "XOR": [*two, *_bat_push("KZA ^ KZB")], "NOT": [*one, *_bat_push("~KZA")],
        "SHL": [*two, *_bat_push("KZA << KZB")],
        "SHR": [*two, *_bat_push("KZA >> KZB")],
        "EQ": [*two, "if !KZA! equ !KZB! (set /a KZR=1) else (set /a KZR=0)", *_bat_push("KZR")],
        "NE": [*two, "if !KZA! neq !KZB! (set /a KZR=1) else (set /a KZR=0)", *_bat_push("KZR")],
        "LT": [*two, "call :KZ_SLT32 !KZA! !KZB!", *_bat_push("RESULT")],
        "LE": [*two, "call :KZ_SLT32 !KZB! !KZA!", *_bat_push("1-RESULT")],
        "GT": [*two, "call :KZ_SLT32 !KZB! !KZA!", *_bat_push("RESULT")],
        "GE": [*two, "call :KZ_SLT32 !KZA! !KZB!", *_bat_push("1-RESULT")],
        "DUP": ["if !SP! leq 0 (call :KZ_ERR \"stack underflow\")",
                "set /a KZPEEK=SP-1", 'call set "KZA=%%ST_!KZPEEK!%%"', *_bat_push("KZA")],
        "POP": [*one],
        "SWAP": [*two, *_bat_push("KZB"), *_bat_push("KZA")],
        "OVER": ["if !SP! leq 1 (call :KZ_ERR \"stack underflow\")",
                 "set /a KZPEEK=SP-2", 'call set "KZA=%%ST_!KZPEEK!%%"', *_bat_push("KZA")],
        "ROT": ["if !SP! leq 2 (call :KZ_ERR \"stack underflow\")",
                "set /a KZP1=SP-3", 'call set "KZA=%%ST_!KZP1!%%"',
                "set /a KZP2=SP-2", 'call set "KZB=%%ST_!KZP2!%%"',
                "set /a KZP3=SP-1", 'call set "KZC=%%ST_!KZP3!%%"',
                'set "ST_!KZP1!=!KZB!"', 'set "ST_!KZP2!=!KZC!"', 'set "ST_!KZP3!=!KZA!"'],
        "NOP": [],
        "OUT": [*one, "if !OC! geq 4096 (call :KZ_ERR \"OUT: output buffer full\")",
                'set "OUT_!OC!=!KZA!"', "set /a OC+=1"],
        "IN": ["if !IP! geq !ARGC! (call :KZ_ERR \"IN: no more input values\")",
               "set /a KZARGIDX=IP+1", 'call set "KZA=%%ARG_!KZARGIDX!%%"',
               *_bat_push("KZA"), "set /a IP+=1"],
        "LOADI": [*one, "if !KZA! lss 0 (call :KZ_ERR \"address outside memory\")",
                  "if !KZA! geq 65536 (call :KZ_ERR \"address outside memory\")",
                  'call set "KZV=%%MEM_!KZA!%%"', *_bat_push("KZV")],
        "STOREI": [*one, "set /a KZADDR=KZA",
                   "if !SP! leq 0 (call :KZ_ERR \"stack underflow\")",
                   "set /a SP-=1", 'call set "KZV=%%ST_!SP!%%"',
                   "if !KZADDR! lss 0 (call :KZ_ERR \"address outside memory\")",
                   "if !KZADDR! geq 65536 (call :KZ_ERR \"address outside memory\")",
                   'set /a "MEM_!KZADDR!=KZV"'],
        "RET": ["if !CP! leq 0 (call :KZ_ERR \"RET without CALL\")",
                "set /a CP-=1", 'call set "PC=%%CALLS_!CP!%%"'],
        "HALT": ["goto :KZ_DONE"],
    }
    if name in simple:
        body = list(simple[name])
        if name not in ("RET", "HALT"):
            body.append(nxt)
        return body
    extended = _bat_extended(name, index)
    if extended is not None:
        return extended
    if name in ("PUSHI", "PUSHW"):
        return [*_bat_push(str(operands[0])), nxt]
    if name == "APPW":      # 32 Bit wie jede Zahl dieses Ziels
        return [*one, *_bat_push(f"(KZA << 16) | {operands[0]}"), nxt]
    if name == "LOAD":
        return [*_bat_push(f"MEM_{operands[0]}"), nxt]
    if name == "STORE":
        return [*one, f'set /a "MEM_{operands[0]}=KZA"', nxt]
    if name == "JMP":
        return [f"set /a PC={operands[0]}"]
    if name == "JZ":
        return [*one, f"if !KZA! equ 0 (set /a PC={operands[0]}) else (set /a PC={index + 1})"]
    if name == "JNZ":
        return [*one, f"if !KZA! neq 0 (set /a PC={operands[0]}) else (set /a PC={index + 1})"]
    if name == "CALL":
        return ["if !CP! geq 4096 (call :KZ_ERR \"call depth exceeded\")",
                f'set /a "CALLS_!CP!={index + 1}"', "set /a CP+=1", f"set /a PC={operands[0]}"]
    raise KaizenDecodeError(f"bat target does not know instruction {name!r}")


def _bat_extended(name: str, index: int) -> list[str] | None:
    nxt = f"set /a PC={index + 1}"
    two = _bat_two()
    one = _bat_one()
    table: dict[str, list[str]] = {
        "PICK": [*one, "if !KZA! lss 0 (call :KZ_ERR \"PICK outside the stack\")",
                 "if !KZA! geq !SP! (call :KZ_ERR \"PICK outside the stack\")",
                 "set /a KZPEEK=SP-1-KZA", 'call set "KZV=%%ST_!KZPEEK!%%"', *_bat_push("KZV")],
        "DEPTH": [*_bat_push("SP")],
        # datenparallel (Owner-Freigabe 12.11.2026): ein Skript ist ein Thread, das gemeinsame Feld sind seine Argumente
        "TID": [*_bat_push("0")],
        "INCNT": [*_bat_push("ARGC")],
        "INAT": [*one, "if !KZA! lss 0 (call :KZ_ERR \"INAT outside the field\")",
                 "if !KZA! geq !ARGC! (call :KZ_ERR \"INAT outside the field\")",
                 "set /a KZARGIDX=KZA+1", 'call set "KZA=%%ARG_!KZARGIDX!%%"', *_bat_push("KZA")],
        "NIP": [*two, *_bat_push("KZB")],
        "TUCK": [*two, *_bat_push("KZB"), *_bat_push("KZA"), *_bat_push("KZB")],
        "ABS": [*one, "if !KZA! lss 0 (set /a KZR=-KZA) else (set /a KZR=KZA)", *_bat_push("KZR")],
        "MIN": [*two, "call :KZ_SLT32 !KZA! !KZB!",
                "if !RESULT! equ 1 (set /a KZR=KZA) else (set /a KZR=KZB)", *_bat_push("KZR")],
        "MAX": [*two, "call :KZ_SLT32 !KZB! !KZA!",
                "if !RESULT! equ 1 (set /a KZR=KZA) else (set /a KZR=KZB)", *_bat_push("KZR")],
        "SAR": [*two, *_bat_push("KZA >> KZB")],
        "ALLOC": [*one, "call :KZ_ALLOC !KZA!", *_bat_push("RESULT")],
        "FREE": [*one, "call :KZ_FREE !KZA!"],
        "MEMCPY": ["if !SP! leq 2 (call :KZ_ERR \"stack underflow\")",
                   "set /a SP-=1", 'call set "KZLN=%%ST_!SP!%%"',
                   "set /a SP-=1", 'call set "KZSRC=%%ST_!SP!%%"',
                   "set /a SP-=1", 'call set "KZDST=%%ST_!SP!%%"',
                   "if !KZLN! lss 0 (call :KZ_ERR \"MEMCPY with a negative length\")",
                   "for /l %%i in (0,1,!KZLN!) do if %%i lss !KZLN! (",
                   "    set /a KZSA=KZSRC+%%i", "    set /a KZDA=KZDST+%%i",
                   "    if !KZSA! lss 0 (call :KZ_ERR \"address outside memory\")",
                   "    if !KZSA! geq 65536 (call :KZ_ERR \"address outside memory\")",
                   "    if !KZDA! lss 0 (call :KZ_ERR \"address outside memory\")",
                   "    if !KZDA! geq 65536 (call :KZ_ERR \"address outside memory\")",
                   '    call set "KZV=%%MEM_!KZSA!%%"', '    set /a "MEM_!KZDA!=KZV"',
                   ")"],
        "MEMSET": ["if !SP! leq 2 (call :KZ_ERR \"stack underflow\")",
                   "set /a SP-=1", 'call set "KZLN=%%ST_!SP!%%"',
                   "set /a SP-=1", 'call set "KZC=%%ST_!SP!%%"',
                   "set /a SP-=1", 'call set "KZDST=%%ST_!SP!%%"',
                   "if !KZLN! lss 0 (call :KZ_ERR \"MEMSET with a negative length\")",
                   "for /l %%i in (0,1,!KZLN!) do if %%i lss !KZLN! (",
                   "    set /a KZDA=KZDST+%%i",
                   "    if !KZDA! lss 0 (call :KZ_ERR \"address outside memory\")",
                   "    if !KZDA! geq 65536 (call :KZ_ERR \"address outside memory\")",
                   '    set /a "MEM_!KZDA!=KZC"',
                   ")"],
        "MEMCMP": ["if !SP! leq 2 (call :KZ_ERR \"stack underflow\")",
                   "set /a SP-=1", 'call set "KZLN=%%ST_!SP!%%"',
                   *two, "set /a KZC=0",
                   "for /l %%i in (0,1,!KZLN!) do if %%i lss !KZLN! if !KZC! equ 0 (",
                   "    set /a KZAA=KZA+%%i", "    set /a KZBA=KZB+%%i",
                   "    if !KZAA! lss 0 (call :KZ_ERR \"address outside memory\")",
                   "    if !KZAA! geq 65536 (call :KZ_ERR \"address outside memory\")",
                   "    if !KZBA! lss 0 (call :KZ_ERR \"address outside memory\")",
                   "    if !KZBA! geq 65536 (call :KZ_ERR \"address outside memory\")",
                   '    call set "KZX=%%MEM_!KZAA!%%"', '    call set "KZY=%%MEM_!KZBA!%%"',
                   ("    if !KZX! neq !KZY! (call :KZ_SLT32 !KZX! !KZY! & "
                   "if !RESULT! equ 1 (set /a KZC=-1) else (set /a KZC=1))"),
                   ")", *_bat_push("KZC")],
        "LOADB": [*one, "set /a KZCELL=KZA/4", "set /a KZOFF=(KZA-KZCELL*4)*8",
                  "if !KZCELL! lss 0 (call :KZ_ERR \"address outside memory\")",
                  "if !KZCELL! geq 65536 (call :KZ_ERR \"address outside memory\")",
                  'call set "KZV=%%MEM_!KZCELL!%%"',
                  *_bat_push("(KZV >> KZOFF) & 0xFF")],
        "STOREB": [*two, "set /a KZCELL=KZB/4", "set /a KZOFF=(KZB-KZCELL*4)*8",
                   "if !KZCELL! lss 0 (call :KZ_ERR \"address outside memory\")",
                   "if !KZCELL! geq 65536 (call :KZ_ERR \"address outside memory\")",
                   'call set "KZV=%%MEM_!KZCELL!%%"',
                   "set /a \"KZMASK=~(0xFF << KZOFF)\"",
                   'set /a "MEM_!KZCELL!=(KZV & KZMASK) | ((KZA & 0xFF) << KZOFF)"'],
        "WRAP32": [*one, *_bat_push("KZA")],
        "SEXT8": [*one, "set /a \"KZV=KZA & 0xFF\"",
                  "if !KZV! geq 0x80 (set /a KZR=KZV-256) else (set /a KZR=KZV)", *_bat_push("KZR")],
        "SEXT16": [*one, "set /a \"KZV=KZA & 0xFFFF\"",
                   "if !KZV! geq 0x8000 (set /a KZR=KZV-65536) else (set /a KZR=KZV)", *_bat_push("KZR")],
        "SEXT32": [*one, *_bat_push("KZA")],
        "SHRU32": [*two,
                   "if !KZB! lss 0 (set /a KZN=32) else if !KZB! geq 32 (set /a KZN=32) else (set /a KZN=KZB)",
                   ("if !KZN! geq 32 (set /a KZR=0) else if !KZN! equ 0 (set /a KZR=KZA) else ("
                   'set /a "KZT=(KZA >> 1) & 0x7FFFFFFF" & set /a "KZM=KZN-1" & '
                   'set /a "KZR=KZT >> KZM"'
                   ")"), *_bat_push("KZR")],
        "ROL32": [*two, "set /a KZN=((KZB %% 32) + 32) %% 32",
                  ("if !KZN! equ 0 (set /a KZR=KZA) else ("
                  'set /a "KZR=((KZA << KZN) | ((KZA >> 1 & 0x7FFFFFFF) >> (31-KZN))) "'
                  ")"), *_bat_push("KZR")],
        "ROR32": [*two, "set /a KZN=((KZB %% 32) + 32) %% 32",
                  ("if !KZN! equ 0 (set /a KZR=KZA) else ("
                  'set /a "KZT=(KZA >> 1) & 0x7FFFFFFF" & set /a "KZM=KZN-1" & '
                  'set /a "KZU=KZT >> KZM" & '
                  'set /a "KZR=KZU | (KZA << (32-KZN))"'
                  ")"), *_bat_push("KZR")],
        "DIVU32": [*two, "if !KZB! equ 0 (call :KZ_ERR \"DIVU32 by zero\")",
                   "call :KZ_UDIVMOD32 !KZA! !KZB!", *_bat_push("UQ")],
        "MODU32": [*two, "if !KZB! equ 0 (call :KZ_ERR \"MODU32 by zero\")",
                   "call :KZ_UDIVMOD32 !KZA! !KZB!", *_bat_push("UR")],
        "LTU32": [*two, 'set /a "KZAF=KZA ^ 0x80000000"', 'set /a "KZBF=KZB ^ 0x80000000"',
                  "call :KZ_SLT32 !KZAF! !KZBF!", *_bat_push("RESULT")],
        "GTU32": [*two, 'set /a "KZAF=KZA ^ 0x80000000"', 'set /a "KZBF=KZB ^ 0x80000000"',
                  "call :KZ_SLT32 !KZBF! !KZAF!", *_bat_push("RESULT")],
        "CLZ32": [*one, "call :KZ_CLZ32 !KZA!", *_bat_push("RESULT")],
        "POPCNT32": [*one, "call :KZ_POPCNT32 !KZA!", *_bat_push("RESULT")],
    }
    if name == "CALLI":
        return [*one, "if !CP! geq 4096 (call :KZ_ERR \"call depth exceeded\")",
                f'set /a "CALLS_!CP!={index + 1}"', "set /a CP+=1", "set /a PC=KZA"]
    body = table.get(name)
    return None if body is None else body + [nxt]


def compile_bitcode_to_batch(bitcode: bytes) -> str:
    """Bitcode -> Batch-Skript (.bat). Eingaben als Argumente, Ausgabe
    **immer eine Zahl je Zeile** -- anders als bei den anderen Zielen
    (siehe Moduldoku shell_targets.py: cmd.exe hat keinen verlaesslichen
    Weg, einen beliebigen Unicodepunkt auszugeben)."""
    parsed = _parsed(bitcode, "bat")
    # Kein gemeinsames Sprungziel für "nächste Instruktion" -- **gemessen**
    # (ZEN-117, 05.10.): springen viele verschiedene Stellen per `goto` auf
    # dasselbe Ziel (hier: ein zentrales ":KZ_LOOPCHECK"), while gleichzeitig
    # per `call` erreichte Unterprogramme im selben Skript stehen, verliert
    # cmd.exe nach wenigen Durchlaeufen das Ziel ("Sprungziel ... wurde nicht
    # gefunden") -- in der *Datei* vorhanden, aber nicht mehr auffindbar.
    # Schrittzählung und `goto :L<n>` deshalb in jede Instruktion inline,
    # kein Sammelpunkt mehr.
    nextinstr = ["set /a STEPS+=1",
                 "if !STEPS! gtr !MAXSTEPS! (call :KZ_ERR \"exceeded max_steps\")",
                 "goto :L%PC%"]
    lines = [_BAT_PROLOGUE, *nextinstr, ""]
    for index, (name, operands) in enumerate(parsed):
        lines.append(f":L{index}")
        lines.extend(_bat_body(name, operands, index))
        lines.extend(nextinstr)
    lines += ["",
              ":KZ_DONE",
              "set /a KZI=0",
              ":KZ_PRINTLOOP",
              "if !KZI! geq !OC! goto :KZ_EOF",
              'call set "KZV=%%OUT_!KZI!%%"',
              "echo !KZV!",
              "set /a KZI+=1",
              "goto :KZ_PRINTLOOP",
              ":KZ_EOF"]
    # Befund P2 (05.10. 15:2x): `cmd.exe` findet Sprungmarken in LF-Dateien bei
    # längeren Skripten nicht zuverlaessig -- batch braucht CRLF, unabhängig davon, wie
    # der Aufrufer die Zeichenkette speichert (die Zeichenkette selbst trägt es schon).
    return ("\n".join(lines) + "\n").replace("\n", "\r\n")


TARGET_NOTES_SHELL: dict[str, dict] = {
    "powershell": {"language": "Windows PowerShell 5.1+", "numbers": "[System.Numerics.BigInteger]",
                   "deviation": None, "suffix": ".ps1", "builds": [],
                   "rahmen": "Eingaben als Argumente, Ausgabe zeilenweise (wie python_skript)"},
    "bash": {"language": "Bash (POSIX-Shell, `$(( ))`)", "numbers": "int64",
             "deviation": "keine bei der Ganzzahl-ISA (gemessen, 0 von 46); "
                          "F32DEMOTE/F32PROMOTE abgelehnt (kein Bitmuster-Zugriff ohne Perl/Python)",
             "suffix": ".sh", "builds": [],
             "rahmen": "Eingaben als Argumente, Ausgabe zeilenweise (wie python_skript)"},
    "bat": {"language": "Windows-Batch (`set /a`)", "numbers": "int32",
            "deviation": "ab |x| >= 2^31 (gemessen); Gleitkomma und die neun "
                         "64-Bit-spezifischen Ganzzahl-Instruktionen abgelehnt "
                         "(kein 64-Bit- und kein Gleitkomma-Typ in set /a)",
            "suffix": ".bat", "builds": [],
            "rahmen": "Eingaben als Argumente, Ausgabe immer eine Zahl je Zeile "
                     "(kein verlässlicher Unicode-Weg in cmd.exe)"},
}

EXTRA_TARGETS_SHELL = {
    "powershell": compile_bitcode_to_powershell,
    "bash": compile_bitcode_to_bash,
    "bat": compile_bitcode_to_batch,
}

__all__ = ["EXTRA_TARGETS_SHELL", "TARGET_NOTES_SHELL", "compile_bitcode_to_bash",
           "compile_bitcode_to_batch", "compile_bitcode_to_powershell"]
