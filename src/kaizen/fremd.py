# SPDX-License-Identifier: Apache-2.0
"""Fremdfunktionen über `HOSTCALL`: der Katalog `kaizen.fremd/1`.

Owner 13.12.2026 12:08 MEZ, wörtlich „3 hostcall freigeben“ (zum Entwurf der Host-Schnittstelle, ADR-1265):
ein operandenloser Escape-Befehl `HOSTCALL` (0x80) ruft eine Funktion des Wirts auf. Stapel `a1 … an kennung -> r1 … rm`;
die Kennung ist eine Konstante (der unmittelbar vorangehende Befehl ist ein `PUSHI`), sonst weist der Verifier das
Programm vor dem Lauf ab. Welche Kennung was bedeutet, steht nicht im Programm, sondern hier im Katalog: je Eintrag
Kennung, Name, Signatur und Stapelwirkung, Fähigkeit, Determinismus, Fehlerfälle und Umsetzung je Ziel.

Der Katalog liegt als KIZ-Datensatz neben dieser Datei (`fremd.kiz`, Schema `kaizen.fremd/1`, geschrieben und gelesen
über den Standardwirt); `katalog_bauen()` erzeugt ihn aus der Definition unten samt Prüffällen, die Python rechnet.
Ein Test hält Datei und Definition gleich. Eine Kennung wird nie neu vergeben.

Fehlerregel (dieselbe in jedem Ziel, wie Pythons `math`): ein Aufruf ist ein Laufzeitfehler, wenn das Ergebnis NaN ist,
obwohl kein Argument NaN war, oder unendlich, obwohl alle Argumente endlich waren (`math.log(0)`, `math.sin(inf)`,
`math.exp(1000)`, `math.pow(0, -1)`).
"""
from __future__ import annotations

import math
import struct
from functools import lru_cache
from pathlib import Path
from typing import Any

SCHEMA = "kaizen.fremd/1"
KATALOG_DATEI = Path(__file__).with_name("fremd.kiz")
FREIGABE = {"datum": "13.12.2026 12:08 MEZ", "wortlaut": "3 hostcall freigeben",
            "entscheidung": "ADR-1265"}
#: Ziele, deren Übersetzer `HOSTCALL` umsetzen; die Skriptziele kennen keine Fremdfunktion (siehe `NICHT_VERFUEGBAR`)
ZIELE = ("python", "c", "javascript", "arduino", "cuda")
NICHT_VERFUEGBAR = {
    "bash": "awk rechnet nicht bitgleich zu libm und gibt kein IEEE-Bitmuster zurück",
    "powershell": "[Math] ist .NET (eigene Umsetzung); nicht gegen die VM gemessen",
    "bat": "cmd rechnet nur ganzzahlig, Gleitkomma fehlt dort ganz",
}
#: Fehlerschranken in ULP laut CUDA C Programming Guide (doppelte Genauigkeit) -- nicht gemessen, keine Karte im Lauf
CUDA_ULP = {"sin": 2, "cos": 2, "tan": 2, "log": 1, "exp": 1, "atan2": 2, "pow": 2}

#: Gemessen 13.12.2026 auf Windows x86-64 (scratchpad ulp_messung.py, 700 feste Zufallseingaben je Funktion): höchster
#: ULP-Abstand zur Python-VM (MSVC-UCRT-libm) und Zahl der abweichenden Fälle. gcc = WinLibs mingw-w64 UCRT, zig = zig cc
#: 0.16.0, node = 24.19.0 (V8). Linux und andere Plattformen: UNVERIFIED.
MESSUNG_WINDOWS = {
    "datum": "13.12.2026", "faelle_je_funktion": 700,
    "math.sin": {"c-gcc": [0, 0], "c-zig": [1, 10], "javascript": [1, 14]},
    "math.cos": {"c-gcc": [0, 0], "c-zig": [1, 11], "javascript": [1, 15]},
    "math.tan": {"c-gcc": [0, 0], "c-zig": [1, 29], "javascript": [1, 29]},
    "math.log": {"c-gcc": [0, 0], "c-zig": [0, 0], "javascript": [1, 1]},
    "math.exp": {"c-gcc": [0, 0], "c-zig": [1, 67], "javascript": [1, 67]},
    "math.atan2": {"c-gcc": [0, 0], "c-zig": [0, 0], "javascript": [1, 129]},
    "math.pow": {"c-gcc": [0, 0], "c-zig": [0, 0], "javascript": [1, 2]},
}

#: (Kennung, Name, Stelligkeit, Python, C, JavaScript); Ergebnis immer ein f64
_DEFINITION: tuple[tuple[int, str, int, str, str, str], ...] = (
    (1, "math.sin", 1, "math.sin", "sin", "Math.sin"),
    (2, "math.cos", 1, "math.cos", "cos", "Math.cos"),
    (3, "math.tan", 1, "math.tan", "tan", "Math.tan"),
    (4, "math.log", 1, "math.log", "log", "Math.log"),
    (5, "math.exp", 1, "math.exp", "exp", "Math.exp"),
    (6, "math.atan2", 2, "math.atan2", "atan2", "Math.atan2"),
    (7, "math.pow", 2, "math.pow", "pow", "Math.pow"),   # JS: pow(1, NaN), pow(-1, ±inf) wie C99 (Generator)
)
#: Fähigkeit `datei`: Dateizugriff unter einer Dateiwurzel des Wirts (Regeln und Grenze: `dateizugang.py`).
#: Owner-Wort 19.12.2026 11:1x MEZ, wörtlich „datei-fähigkeit ja, wie vorgeschlagen bauen“.
FREIGABE_DATEI = {"datum": "19.12.2026 11:1x MEZ", "wortlaut": "datei-fähigkeit ja, wie vorgeschlagen bauen",
                  "entscheidung": "ADR offen (Entwurf in der Lieferung hostcall-datei)"}
#: Fähigkeiten des Katalogs; `rein` ist immer erlaubt, jede andere nur, wenn der Aufrufer sie ausdrücklich zulässt
FAEHIGKEITEN = ("rein", "datei")
#: (Kennung, Name, Namen der Argumente); alle Argumente und das Ergebnis sind i64. 8 bis 15 bleiben für `math` frei.
_DATEI_DEFINITION: tuple[tuple[int, str, tuple[str, ...]], ...] = (
    (16, "datei.groesse", ("pfad_adresse", "pfad_laenge")),
    (17, "datei.lesen", ("pfad_adresse", "pfad_laenge", "puffer_adresse", "hoechstens")),
    (18, "datei.schreiben", ("pfad_adresse", "pfad_laenge", "puffer_adresse", "anzahl")),
)
_DATEI_ERGEBNIS = {"datei.groesse": "Größe in Bytes oder -1", "datei.lesen": "gelesene Bytes oder -1",
                   "datei.schreiben": "0 oder -1 (ersetzt atomar über eine Zwischendatei)"}
#: Ziele mit Umsetzung der Fähigkeit `datei` und die Begründung der übrigen. `nativ`: die native VM (kaizen_vm.cpp), wenn
#: sie mit Dateizugang gebaut ist (-DKAIZEN_VM_DATEI, so baut `vm_nativ.bauen`); die Firmware baut ohne und liefert -1.
DATEI_ZIELE = {"python": "datei_aufruf", "c": "kz_datei_aufruf", "javascript": "kzDateiAufruf", "nativ": "Vm::datei"}
DATEI_NICHT_VERFUEGBAR = {
    "arduino": "kein Dateisystem auf dem Board",
    "cuda": "kein Dateisystem im Kernel",
    "bash": "nicht umgesetzt; das Ziel kennt bisher keinen HOSTCALL",
    "powershell": "nicht umgesetzt; das Ziel kennt bisher keinen HOSTCALL",
    "bat": "cmd kann keine Bytes lesen oder schreiben",
}
#: Eingaben der Prüffälle (je Stelligkeit); Randwerte zuerst, dann gewöhnliche Werte
_PRUEF_EINS = (0.0, -0.0, 1.0, -1.0, 0.5, 2.0, 3.141592653589793, 10.0, -7.25, 1e-300, 700.0, 710.0, 1e22,
               math.inf, -math.inf, math.nan)
_PRUEF_ZWEI = ((1.0, 1.0), (0.0, -0.0), (-0.0, -1.0), (2.0, 10.0), (2.0, 0.5), (-8.0, 1 / 3), (0.0, -1.0), (10.0, 400.0),
               (1.0, math.nan), (-1.0, math.inf), (math.nan, 0.0), (math.inf, 2.0), (3.5, -2.25), (-2.0, 3.0))


class FremdFehler(ArithmeticError):
    """Ein `HOSTCALL`, der im Wirt scheitert (wie `ValueError`/`OverflowError` in Pythons `math`)."""


def bits(wert: float) -> int:
    """IEEE-754-Bitmuster, vorzeichenlos 64 Bit (wie `isa_v6.float_to_bits`)."""
    return int.from_bytes(struct.pack("<d", wert), "little")


def wert(muster: int) -> float:
    return struct.unpack("<d", (muster & ((1 << 64) - 1)).to_bytes(8, "little"))[0]


def fehlerhaft(argumente: list[float] | tuple[float, ...], ergebnis: float) -> bool:
    """Die Fehlerregel aller Ziele: NaN aus Nicht-NaN oder unendlich aus lauter endlichen Argumenten."""
    if math.isnan(ergebnis):
        return not any(math.isnan(a) for a in argumente)
    return math.isinf(ergebnis) and all(math.isfinite(a) for a in argumente)


def _python(name: str) -> Any:
    return getattr(math, name.split(".", 1)[1])


def _rechnen(funktion: Any, argumente: tuple[float, ...]) -> float | None:
    try:
        ergebnis = float(funktion(*argumente))
    except (ValueError, OverflowError):
        return None
    return None if fehlerhaft(argumente, ergebnis) else ergebnis


def katalog_bauen() -> dict[str, Any]:
    """Der Katalog aus der Definition, mit Prüffällen (Python rechnet; `fehler` heißt Laufzeitfehler)."""
    eintraege = []
    for kennung, name, stellig, py, c, js in _DEFINITION:
        kurz = name.split(".", 1)[1]
        faelle = [(a,) for a in _PRUEF_EINS] if stellig == 1 else list(_PRUEF_ZWEI)
        pruef = []
        for args in faelle:
            r = _rechnen(_python(py), args)
            pruef.append({"argumente": [bits(a) for a in args], "erwartet": "fehler" if r is None else bits(r)})
        eintraege.append({
            "kennung": kennung, "name": name,
            "signatur": {"argumente": ["f64"] * stellig, "ergebnisse": ["f64"]},
            "wirkung": [stellig, 1],
            "faehigkeit": "rein",
            "determinismus": {
                "klasse": "ziel_gleich",
                "python": "bitgleich (dieselbe libm wie die VM)",
                "c": "Plattform-libm; gegen die VM gemessen, Toleranz siehe toleranz_ulp",
                "javascript": "Math der Engine; gegen die VM gemessen, Toleranz siehe toleranz_ulp",
                "arduino": "frei (AVR: double hat 32 Bit; auf dem Wirt emuliert wie C)",
                "nativ": "Plattform-libm der nativen VM (kaizen_vm.cpp); Toleranz siehe toleranz_ulp",
                "cuda": f"Gerätefunktion, höchstens {CUDA_ULP[kurz]} ULP laut CUDA-Handbuch (nicht gemessen)",
            },
            "toleranz_ulp": {"python": 0, "c": 1, "javascript": 1, "nativ": 1},
            "messung_windows": {"datum": MESSUNG_WINDOWS["datum"], "faelle": MESSUNG_WINDOWS["faelle_je_funktion"],
                                  **{z: {"max_ulp": w[0], "abweichend": w[1]} for z, w in MESSUNG_WINDOWS[name].items()}},
            "fehler": "Laufzeitfehler bei NaN aus Nicht-NaN-Argumenten oder unendlich aus endlichen Argumenten",
            "ziele": {"python": py, "c": c, "javascript": js, "arduino": c, "cuda": c,
                      **{z: f"nicht verfügbar: {grund}" for z, grund in NICHT_VERFUEGBAR.items()}},
            "herkunft": "Python-Standardbibliothek math (Referenz); C99 <math.h>; ECMAScript Math",
            "pruef_faelle": pruef,
        })
    from .dateizugang import DATEI_MAX, DATEI_PFAD_MAX

    for kennung, name, argumente in _DATEI_DEFINITION:
        eintraege.append({
            "kennung": kennung, "name": name,
            "signatur": {"argumente": ["i64"] * len(argumente), "ergebnisse": ["i64"], "namen": list(argumente),
                         "ergebnis": _DATEI_ERGEBNIS[name]},
            "wirkung": [len(argumente), 1],
            "faehigkeit": "datei",
            "determinismus": {
                "klasse": "wirt_zustand",
                "python": "dieselben Regeln wie die VM (Quelltext von dateizugang.py eingebettet)",
                "c": "Regeln nachgebaut; gegen die VM geprüft unter Windows (MSVC, zig cc)",
                "javascript": "Regeln nachgebaut; Wirtsobjekt kaizenNodeDateien (Node) oder kaizenBrowserDateien (Browser)",
                "nativ": "Regeln nachgebaut (kaizen_vm.cpp); Dateiwurzel über kaizen_wirt; gegen die VM geprüft unter Windows (zig c++)",
            },
            "grenze": {
                "dateiwurzel": "vom Wirt gesetzt; ohne sie liefert jeder Aufruf -1",
                "pfad": f"1 bis {DATEI_PFAD_MAX} Bytes, Segmente [A-Za-z0-9._-]+ mit / getrennt; kein leeres Segment, keines "
                        "endet mit einem Punkt, kein Windows-Gerätename",
                "verknuepfungen": "an der Wurzel und auf dem Weg abgelehnt",
                "bytes_max": DATEI_MAX,
                "nicht": ["Netz", "Löschen", "Auflisten", "Ausführen", "Ordner anlegen"],
            },
            "fehler": "Rückgabewert -1; Laufzeitfehler nur bei Speicheradresse außerhalb des Speichers oder negativer Länge",
            "ziele": {**DATEI_ZIELE, **{z: f"nicht verfügbar: {grund}" for z, grund in DATEI_NICHT_VERFUEGBAR.items()}},
            "herkunft": "KAIZEN dateizugang.py (Referenz)",
            "freigabe": FREIGABE_DATEI,
            "pruef_faelle": [],
        })
    return {"schema": SCHEMA, "fassung": 2, "freigabe": FREIGABE, "eintraege": eintraege}


def katalog_schreiben(pfad: Path | str = KATALOG_DATEI) -> Path:
    from .host import StandardHost

    ziel = StandardHost().datensatz_schreiben(pfad, katalog_bauen())
    katalog.cache_clear()
    return ziel


@lru_cache(maxsize=1)
def katalog() -> dict[int, dict[str, Any]]:
    """Kennung -> Eintrag, gelesen aus `fremd.kiz`. Ein fehlender oder fremder Datensatz ist ein Fehler, kein leerer Katalog."""
    from .host import StandardHost

    daten = StandardHost().datensatz_lesen(KATALOG_DATEI)
    if not isinstance(daten, dict) or daten.get("schema") != SCHEMA:
        raise ValueError(f"{KATALOG_DATEI.name}: kein Katalog {SCHEMA}")
    return {int(e["kennung"]): e for e in daten["eintraege"]}


def eintrag(kennung: int) -> dict[str, Any] | None:
    return katalog().get(int(kennung))


def wirkung(kennung: int) -> tuple[int, int] | None:
    """Stapelwirkung des ganzen Aufrufs ohne die Kennung: (Argumente, Ergebnisse)."""
    e = eintrag(kennung)
    return None if e is None else (int(e["wirkung"][0]), int(e["wirkung"][1]))


def faehigkeit(kennung: int) -> str | None:
    """Fähigkeit eines Eintrags (`rein`, `datei`) oder None bei unbekannter Kennung."""
    e = eintrag(kennung)
    return None if e is None else str(e["faehigkeit"])


def nutzt_datei(parsed: list[tuple[str, tuple[int, ...]]]) -> bool:
    """Ob ein Programm einen `HOSTCALL` der Fähigkeit `datei` enthält (Kennung als Operand oder als `PUSHI` davor)."""
    for pc, (name, operanden) in enumerate(parsed):
        if name != "HOSTCALL":
            continue
        kennung = int(operanden[0]) if operanden else konstante_kennung(parsed, pc)
        if kennung is not None and faehigkeit(kennung) == "datei":
            return True
    return False


def nach_name(name: str) -> int | None:
    """Kennung zu `math.sin` usw."""
    for kennung, e in katalog().items():
        if e["name"] == name:
            return kennung
    return None


def aufrufen(kennung: int, argumente: list[int]) -> int:
    """Referenz (Python-VM) für die Fähigkeit `rein`: Bitmuster hinein, Bitmuster heraus; `FremdFehler` bei unbekannter
    Kennung oder Fehlerfall. Die Fähigkeit `datei` braucht den Speicher der Maschine und läuft über
    `dateizugang.datei_aufruf` (siehe `codec_v6`), nie über diesen Weg."""
    e = eintrag(kennung)
    if e is None:
        raise FremdFehler(f"HOSTCALL: unknown id {kennung}")
    if e["faehigkeit"] != "rein":
        raise FremdFehler(f"HOSTCALL {kennung} ({e['name']}): capability {e['faehigkeit']!r} not allowed")
    r = _rechnen(_python(e["ziele"]["python"]), tuple(wert(a) for a in argumente))
    if r is None:
        raise FremdFehler(f"HOSTCALL {kennung} ({e['name']}): invalid argument")
    return bits(r)


def umsetzung(kennung: int, ziel: str) -> tuple[dict[str, Any], str]:
    """(Eintrag, Ausdruck im Ziel); `ValueError` bei unbekannter Kennung oder Ziel ohne Umsetzung."""
    e = eintrag(kennung)
    if e is None:
        raise ValueError(f"HOSTCALL: unknown id {kennung} (catalogue {SCHEMA})")
    ausdruck = e["ziele"].get(ziel)
    if not ausdruck or ausdruck.startswith("nicht verfügbar"):
        raise ValueError(f"HOSTCALL {kennung} ({e['name']}) not available on target {ziel!r}")
    return e, ausdruck


def konstante_kennung(parsed: list[tuple[str, tuple[int, ...]]], pc: int) -> int | None:
    """Die Kennung eines `HOSTCALL` an `pc`, wenn der Befehl davor ein `PUSHI` ist -- sonst None."""
    if pc <= 0 or parsed[pc - 1][0] != "PUSHI":
        return None
    return int(parsed[pc - 1][1][0])


# ------------------------------------------------------------------ Zielerzeuger
def mit_kennungen(parsed: list[tuple[str, tuple[int, ...]]], ziel: str) -> list[tuple[str, tuple[int, ...]]]:
    """Für die Zielerzeuger: jeder `HOSTCALL` trägt seine Kennung als Operand (aus dem `PUSHI` davor), damit der Rumpf je
    Befehl die Fremdfunktion kennt. `KaizenDecodeError`, wenn die Kennung nicht konstant oder unbekannt ist oder das
    Ziel keine Umsetzung hat (Skriptziele: `NICHT_VERFUEGBAR`)."""
    from .isa import KaizenDecodeError

    if not any(name == "HOSTCALL" for name, _ in parsed):
        return parsed
    if ziel in NICHT_VERFUEGBAR:
        raise KaizenDecodeError(f"{ziel} target does not support HOSTCALL: {NICHT_VERFUEGBAR[ziel]}")
    aus = list(parsed)
    for pc, (name, _) in enumerate(parsed):
        if name != "HOSTCALL":
            continue
        kennung = konstante_kennung(parsed, pc)
        if kennung is None:
            raise KaizenDecodeError(f"HOSTCALL at {pc}: the id is not a constant (no PUSHI before it)")
        try:
            umsetzung(kennung, ziel)
        except ValueError as fehler:
            raise KaizenDecodeError(str(fehler)) from fehler
        aus[pc] = ("HOSTCALL", (kennung,))
    return aus


def _meldung(e: dict[str, Any]) -> str:
    return f"HOSTCALL {e['kennung']} ({e['name']}): invalid argument"


def python_zeilen(kennung: int, index: int) -> list[str]:
    e, ausdruck = umsetzung(kennung, "python")
    n = int(e["wirkung"][0])
    if e["faehigkeit"] == "datei":
        return [f"stack.pop()   # Kennung {kennung}: {e['name']} (kaizen.fremd/1, Fähigkeit datei)",
                f"dargs = [stack.pop() for _ in range({n})][::-1]",
                (f"stack.append({ausdruck}({e['name']!r}, dargs, dateiwurzel, kz_bytes_lesen, kz_bytes_schreiben, "
                 "kz_adresse_pruefen, kz_fehler))"),
                f"pc = {index + 1}"]
    return [f"stack.pop()   # Kennung {kennung}: {e['name']} (kaizen.fremd/1)",
            f"fargs = [b2f(stack.pop()) for _ in range({n})][::-1]",
            f"try: r = float(_{ausdruck}(*fargs))",
            f"except (ValueError, OverflowError): raise RuntimeError({_meldung(e)!r})",
            ("if (r != r and not any(a != a for a in fargs)) or "
             "(r in (float('inf'), float('-inf')) and all(a == a and a not in (float('inf'), float('-inf')) for a in fargs)):"),
            f"    raise RuntimeError({_meldung(e)!r})",
            "stack.append(f2b(r))",
            f"pc = {index + 1}"]


def c_zeilen(kennung: int, index: int) -> list[str]:
    """C99 (auch Arduino und CUDA, die den C-Rumpf übernehmen)."""
    e, ausdruck = umsetzung(kennung, "c")
    n = int(e["wirkung"][0])
    if e["faehigkeit"] == "datei":
        return [f"a = kz_pop(s); /* Kennung {kennung}: {e['name']} (kaizen.fremd/1, Fähigkeit datei) */",
                f"{ausdruck}(s, {kennung});", f"pc = {index + 1};"]
    if n == 1:
        lesen, aufruf, nan, endlich = "fa = kz_b2f(kz_pop(s));", f"{ausdruck}(fa)", "!isnan(fa)", "isfinite(fa)"
    else:
        lesen = "fb = kz_b2f(kz_pop(s)); fa = kz_b2f(kz_pop(s));"
        aufruf, nan, endlich = f"{ausdruck}(fa, fb)", "!isnan(fa) && !isnan(fb)", "isfinite(fa) && isfinite(fb)"
    return [f"a = kz_pop(s); /* Kennung {kennung}: {e['name']} (kaizen.fremd/1) */", lesen, f"c = kz_f2b({aufruf});",
            (f"if ((isnan(kz_b2f(c)) && {nan}) || (isinf(kz_b2f(c)) && {endlich})) "
             f'{{ s->error = "{_meldung(e)}"; break; }}'),
            "kz_push(s, c);", f"pc = {index + 1};"]


def js_zeilen(kennung: int, index: int) -> list[str]:
    e, ausdruck = umsetzung(kennung, "javascript")
    n = int(e["wirkung"][0])
    if e["faehigkeit"] == "datei":
        return [f"stack.pop(); // Kennung {kennung}: {e['name']} (kaizen.fremd/1, Fähigkeit datei)",
                (f"{{ const kzA = []; for (let kzI = 0; kzI < {n}; kzI++) kzA.unshift(stack.pop()); "
                 f"stack.push({ausdruck}('{e['name']}', kzA)); }}"),
                f"pc = {index + 1};"]
    if n == 1:
        lesen, aufruf, args = "fa = b2f(stack.pop());", f"{ausdruck}(fa)", ("fa",)
    else:
        lesen, aufruf, args = "fb = b2f(stack.pop()); fa = b2f(stack.pop());", f"{ausdruck}(fa, fb)", ("fa", "fb")
    if e["name"] == "math.pow":
        # C99/Python: pow(1, y) = 1 und pow(x, 0) = 1 auch mit NaN, pow(-1, ±inf) = 1; Math.pow liefert dort NaN
        aufruf = f"((fa === 1 || fb === 0 || (fa === -1 && (fb === Infinity || fb === -Infinity))) ? 1 : {aufruf})"
    nan = " && ".join(f"!Number.isNaN({a})" for a in args)
    endlich = " && ".join(f"Number.isFinite({a})" for a in args)
    return [f"stack.pop(); // Kennung {kennung}: {e['name']} (kaizen.fremd/1)", lesen, f"a = f2b({aufruf});",
            (f"if ((Number.isNaN(b2f(a)) && {nan}) || (!Number.isFinite(b2f(a)) && !Number.isNaN(b2f(a)) && {endlich})) "
             f"throw new Error('{_meldung(e)}');"),
            "stack.push(a);", f"pc = {index + 1};"]


__all__ = [
    "CUDA_ULP",
    "DATEI_NICHT_VERFUEGBAR",
    "DATEI_ZIELE",
    "FAEHIGKEITEN",
    "FREIGABE",
    "FREIGABE_DATEI",
    "KATALOG_DATEI",
    "MESSUNG_WINDOWS",
    "NICHT_VERFUEGBAR",
    "SCHEMA",
    "ZIELE",
    "FremdFehler",
    "aufrufen",
    "bits",
    "c_zeilen",
    "eintrag",
    "faehigkeit",
    "fehlerhaft",
    "js_zeilen",
    "katalog",
    "katalog_bauen",
    "katalog_schreiben",
    "konstante_kennung",
    "mit_kennungen",
    "nach_name",
    "nutzt_datei",
    "python_zeilen",
    "umsetzung",
    "wert",
    "wirkung",
]
