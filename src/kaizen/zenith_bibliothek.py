# SPDX-License-Identifier: Apache-2.0
"""ZENITH-KAIZEN-Bibliothek (ZEN-118): jede Funktion des kanonischen zenith-Namespace, die KAIZEN abbilden kann.

Owner 2026-10-05 14:0x: 'Gerne eine Zenith-Kaizen Bibliothek anlegen mit allen zenith Funktionen die in kiz abgebildet
werden können.' Die bisherige Bibliothek (`bibliothek.py`) übersetzt nur `zenith.algorithmen`; diese hier liest ganz
die kanonischen Paket- und Modulquellen (AST, ohne Import -- es wird nichts ausgeführt außer den geprüften Funktionen
selbst) und führt Buch. Logische Modul- und Beispielnamen bleiben beim Namespace `zenith`, auch wenn eine Quelle in
einem eigenständigen Modulprojekt liegt.

**Bestand**: jede Funktion (Modulebene und Methoden) bekommt entweder den Status 'Eintrag' oder genau einen Grund, der
gezählt wird, nie versteckt. Die Gründe stehen in der Reihenfolge ihrer Prüfung:

1. *Form*: Methode einer Klasse, async oder Generator, Dekorator, Standardwerte, `*args`, Typangaben, die keine ganze
   Zahl oder Wahrheitswert sind (Gleitkomma, Text, Liste, andere), Rückgabe ohne Wert.
2. *Rumpf*: Gleitkomma, Potenz, Text, Netz, Ein- und Ausgabe, Zeit, Zufall, fremde Bibliothek, Aufruf einer Modulfunktion,
   Zugriff auf Modulzustand, Methodenaufruf, Listen und Sammlungen, Lambda, Ausnahme und `with`, nicht aufgeführte
   Eingebaute.
3. *Übersetzung*: `struktur.befehle` lehnt die Funktion ab ('nicht übersetzbar').
4. *Beispiele* (mindestens eines, in der VM genau gleich):
   * aus dem Docstring (`>>>`), wo es welche gibt;
   * sonst Aufrufe mit festem Startwert (feste Werte, feste Reihenfolge), deren Erwartung die Python-Funktion selbst
     liefert (live gerechnet, mit Schrittgrenze); nur ganze Zahlen und Wahrheitswerte.

Aufgenommen wird nur, was die VM mit demselben Wert beantwortet -- eine Funktion mit falscher Erwartung oder abweichendem
Verhalten wird mit Grund gezählt. Seit ZEN-122 rundet `//`/`%` im strukturierten KAIZEN wie Python ab (nicht mehr wie
C), deshalb zählt `BASIS` jetzt auch negative Startwerte; Funktionen mit mehr als `MAX_PARAMETER` Parametern (9,
gemessen als die höchste Zahl freier Parameter einer Funktion über ganz `src/zenith`) sind seitdem ebenfalls erfasst.

**Index** als KIZ (Teil 'T', zlib, wie `bibliothek.py`): je Eintrag Herkunft (Modul, Funktion, Datei, Zeile, Stand der
Funktion), Beispiele mit Quelle und die Ziele, in die er sich übersetzen lässt (aus `bitcode.TARGETS`, daher gehören
Ziele wie bat, bash und powershell dazu, sobald es sie gibt; ändert sich die Zielmenge, baut `laden_oder_bauen` neu).
"""
from __future__ import annotations

import ast
import builtins
import doctest
import hashlib
import json
import sys
import textwrap
import threading
import time
import zlib
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .bibliothek import _ganz

FASSUNG = 2
SCHEMA = "zenith.kaizen.zenith-bibliothek/1"
INDEX = "zenith-bibliothek.kiz"
PRAEFIX = "zb_"
MAX_SCHRITTE = 2_000_000          # VM
PYTHON_SPUR = 200_000             # Zeilenereignisse je Referenzaufruf in Python
MAX_BEISPIELE = 4
MAX_VERSUCHE = 48
#: ZEN-122 (Owner 05.10. 23:4x/23:5x): von 4 auf 9 angehoben -- die VM und `struktur.funktion()` reichen
#: Parameter generisch über den Stapel in Platznummern durch (kein Rahmen für eine feste Anzahl), die
#: Grenze war nur die dieses Werkzeugs. 9 ist gemessen, nicht geraten: die höchste Zahl an Parametern
#: einer freien Funktion (keine Methode, kein Dekorator) über ganz `src/zenith` (05.10., AST-Zählung).
MAX_PARAMETER = 9
BASIS = (0, 1, 2, 3, 5, 7, 10, 12, -1, -2, -3, -5, -7, -10, -12)  # feste Startwerte; seit `struktur._boden`
# (ZEN-122) rundet `//`/`%` im strukturierten KAIZEN wie Python ab, nicht mehr wie C -- negative
# Startwerte liefern jetzt dasselbe Ergebnis wie die Python-Referenzfunktion und lösen den Grund
# "kein Beispiel, das die VM gleich beantwortet" nicht mehr aus, wo vorher `//`/`%` mit einer
# negativen Zahl darin genau diese Abweichung verursacht hat.
LISTEN = ([3, 1, 2], [5], [0, 0, 0], [7, 2, 9, 4, 1], [1, 2, 3, 4, 5, 6, 7, 8], [10, 3, 3, 7, 3])  # feste Listen (nicht leer: ein Feld hat 1 bis 8192 Zellen)
_sperre = threading.Lock()
_zwischen: dict[str, Any] = {}

#: Module nach Art ihrer Wirkung -- bestimmt den Grund, wenn eine Funktion sie benutzt
_ZEIT = {"time", "datetime", "calendar", "zoneinfo", "sched"}
_ZUFALL = {"random", "secrets", "uuid"}
_NETZ = {"socket", "ssl", "http", "urllib", "requests", "asyncio", "ftplib", "smtplib", "xmlrpc", "websockets", "selectors"}
_EA = {"os", "sys", "pathlib", "shutil", "subprocess", "io", "tempfile", "glob", "json", "pickle", "logging", "threading",
       "ctypes", "signal", "platform", "multiprocessing", "sqlite3", "zipfile", "tarfile", "gzip", "zlib", "fcntl", "msvcrt",
       "winreg", "webbrowser", "traceback", "atexit", "gc", "inspect", "importlib", "contextlib", "concurrent", "queue"}
_EA_BUILTINS = {"print", "open", "input", "exec", "eval", "compile", "__import__", "breakpoint", "exit", "quit",
                "getattr", "setattr", "delattr", "globals", "locals", "vars", "dir", "id"}
_TEXT_BUILTINS = {"str", "repr", "format", "bytes", "bytearray", "ascii", "chr", "ord"}
_SAMMLUNG_BUILTINS = {"list", "dict", "set", "frozenset", "tuple", "sorted", "sum", "enumerate", "zip", "map", "filter",
                      "any", "all", "reversed", "iter", "next", "isinstance", "issubclass", "type", "slice", "memoryview"}
_GLEITKOMMA_BUILTINS = {"float", "complex", "round"}
_ERLAUBT = {"abs", "min", "max", "range", "len", "True", "False"}


@dataclass
class Beispiel:
    aufruf: str           # der Aufruf der Python-Funktion, Standardwerte ergänzt: f([3, 1, 2], 5)
    erwartet: int
    quelle: str           # 'doctest' oder 'berechnet'
    kiz: str = ""         # der Aufruf im KAIZEN-Programm: ganze Zahlen ohne die Listen, f(5)
    felder: dict[str, list[int]] = field(default_factory=dict)   # die Listen als Felder auf Modulebene (je Beispiel eigene Daten)


@dataclass
class Probe:
    """Ein Beispiel vor der Prüfung: die vollen Argumente (ganze Zahlen und Listen ganzer Zahlen) und die Erwartung."""
    args: list[Any]
    erwartet: int
    quelle: str = "berechnet"


@dataclass
class Eintrag:
    """Ein Eintrag der ZENITH-KAIZEN-Bibliothek -- mit Herkunft, Beispielen und Zielen."""
    name: str
    titel: str
    paket: str
    modul: str
    datei: str
    zeile: int
    funktionsstand: str   # Kurzprüfsumme des Quelltextes der Funktion
    beschreibung: str
    quelle: str           # strukturiertes KAIZEN: die Funktion ohne Typangaben und Docstring
    beispiele: list[dict[str, Any]] = field(default_factory=list)
    ziele: list[str] = field(default_factory=list)
    hilfsfunktionen: list[str] = field(default_factory=list)   # Modulfunktionen, die mit übersetzt werden
    konstanten: list[str] = field(default_factory=list)       # ganzzahlige Modulkonstanten, die mitreisen
    listen: list[str] = field(default_factory=list)           # Parameter mit Liste ganzer Zahlen: im Programm ein Feld, je Beispiel mit eigenen Daten
    vorgaben: dict[str, int] = field(default_factory=dict)    # ganzzahlige Standardwerte: im Programm Pflichtparameter, die Beispiele nennen sie

    @property
    def tests(self) -> int:
        return len(self.beispiele)

    def programm(self) -> list[str]:
        from .struktur import befehle

        return befehle(self.quelle, python_division=True)

    def beispielprogramme(self) -> list[tuple[str, list[int]]]:
        """Die Programme samt Beispielen und ihre erwarteten Ausgaben: ohne Liste eines für alle Beispiele (jedes gibt
        `zahl(Aufruf)` und ein Leerzeichen aus), mit Liste je Beispiel eines (jedes mit seinen Feldern)."""
        if not self.listen:
            return [(_zusammensetzen(self.quelle, self.beispiele), [b["erwartet"] for b in self.beispiele])]
        return [(_zusammensetzen(self.quelle, [b]), [b["erwartet"]]) for b in self.beispiele]

    def beispielprogramm(self) -> str:
        """Das erste Programm samt Beispiel(en) -- die Quelle für die Übersetzung in ein Ziel."""
        return self.beispielprogramme()[0][0]

    def uebersetzt(self, ziel: str) -> str:
        """Das Beispielprogramm im Zielformat (Text; Binärziele als Hexdump)."""
        from .bitcode import compile_bitcode_to, pack_bitcode
        from .struktur import befehle

        ergebnis = compile_bitcode_to(ziel, pack_bitcode(befehle(self.beispielprogramm(), python_division=True)))
        return ergebnis if isinstance(ergebnis, str) else bytes(ergebnis).hex()


def _zusammensetzen(quelle: str, beispiele: list[dict[str, Any]]) -> str:
    """Felder (aus dem ersten Beispiel), die Quelle und je Beispiel `zahl(Aufruf)` mit einem Leerzeichen dahinter."""
    felder = "".join(f"{n} = {list(werte)}\n" for n, werte in (beispiele[0].get("felder") or {}).items())
    zeilen = [z for b in beispiele for z in (f"zahl({b.get('kiz') or b['aufruf']})", "text(' ')")]
    return felder + ("\n" if felder else "") + quelle.rstrip() + "\n\n" + "\n".join(zeilen) + "\n"


# --------------------------------------------------------------------------------------------------------------- Bestand

def wurzel() -> Path:
    return Path(__file__).resolve().parents[1]


def _quelldateien(wurz: Path | None = None) -> list[tuple[Path, Path]]:
    """Physical sources paired with their stable paths inside the zenith package."""
    basis = wurz or wurzel()
    module: dict[str, Path] = {}
    if basis.name == "zenith" and basis.parent.name == "src":
        # C694: jedes Modulprojekt mit kanonischer Python-Quelle (UDiSCo, KAIZEN, Nodes: mesh/netz)
        from .host import dienst_noetig

        modul_teilpakete = dienst_noetig("quellpfade").modul_teilpakete
        module = modul_teilpakete(basis.parent.parent)
    dateien = {p.relative_to(basis): p for p in basis.rglob("*.py")
               if "__pycache__" not in p.parts
               and p.relative_to(basis).parts[0] not in module}
    for name, modul in module.items():
        dateien.update({Path(name) / p.relative_to(modul): p for p in modul.rglob("*.py")
                        if "__pycache__" not in p.parts})
    return [(dateien[rel], rel) for rel in sorted(dateien)]


def _paket(rel: Path) -> str:
    return rel.parts[0] if len(rel.parts) > 1 else "(Wurzel)"


def _modulname(rel: Path) -> str:
    teile = list(rel.with_suffix("").parts)
    if teile[-1] == "__init__":
        teile = teile[:-1]
    return ".".join(["zenith", *teile])


def _kopf_modul(tree: ast.Module) -> dict[str, Any]:
    """Importe, Funktionen, Klassen und Konstanten der Modulebene -- zum Einordnen der Namen im Rumpf."""
    importe: dict[str, str] = {}
    funktionen: set[str] = set()
    sonstige: set[str] = set()
    for k in ast.walk(tree):
        if isinstance(k, ast.Import):
            for a in k.names:
                importe[(a.asname or a.name).split(".")[0]] = a.name.split(".")[0]
        elif isinstance(k, ast.ImportFrom):
            wurz = ("zenith" if k.level else (k.module or "")).split(".")[0]
            for a in k.names:
                importe[a.asname or a.name] = wurz
    zuweisungen: dict[str, int] = {}
    ganze: dict[str, int] = {}
    for k in tree.body:
        if isinstance(k, (ast.FunctionDef, ast.AsyncFunctionDef)):
            funktionen.add(k.name)
        elif isinstance(k, ast.ClassDef):
            sonstige.add(k.name)
        elif isinstance(k, (ast.Assign, ast.AnnAssign)):
            ziele = k.targets if isinstance(k, ast.Assign) else [k.target]
            for z in ziele:
                for n in ast.walk(z):
                    if isinstance(n, ast.Name):
                        sonstige.add(n.id)
                        zuweisungen[n.id] = zuweisungen.get(n.id, 0) + 1
            wert = _ganz(k.value) if k.value is not None else None
            if len(ziele) == 1 and isinstance(ziele[0], ast.Name) and wert is not None:
                ganze[ziele[0].id] = wert
    # eine einmal gesetzte ganze Zahl auf Modulebene ist eine Konstante, die das Programm als Variable mitnimmt
    konstanten = {n: w for n, w in ganze.items() if zuweisungen.get(n) == 1}
    return {"importe": importe, "funktionen": funktionen, "sonstige": sonstige - set(konstanten), "konstanten": konstanten}


_LISTEN_TYPEN = {"list[int]", "List[int]", "Sequence[int]", "MutableSequence[int]", "tuple[int,...]", "Tuple[int,...]",
                 "list[bool]", "List[bool]", "Sequence[bool]"}


def _listen_typ(annotation: ast.AST | None) -> bool:
    """Eine Liste ganzer Zahlen (oder Wahrheitswerte): im strukturierten KAIZEN ein Feld auf Modulebene."""
    if annotation is None:
        return False
    return ast.unparse(annotation).replace(" ", "").replace("'", "").replace('"', "") in _LISTEN_TYPEN


def _typ_grund(annotation: ast.AST | None, wo: str) -> str | None:
    """Grund aus einer Typangabe: ganze Zahl und Wahrheitswert sind in Ordnung, alles andere ein Befund."""
    if annotation is None:
        return None
    text = ast.unparse(annotation).replace("'", "").replace('"', "")
    if text in ("int", "bool"):
        return None
    if wo == "Rückgabe" and text == "None":
        return "Rückgabe: kein Wert"
    if "float" in text or "Fraction" in text or "Decimal" in text or "complex" in text:
        return f"{wo}: Gleitkomma"
    if "str" in text or "bytes" in text or "Path" in text:
        return f"{wo}: Text"
    if any(w in text for w in ("list", "List", "tuple", "Tuple", "dict", "Dict", "set", "Set", "Sequence", "Iterable", "ndarray", "array")):
        return f"{wo}: Liste oder Sammlung"
    return f"{wo}: anderer Typ"


def _modul_grund(wurz: str) -> str:
    if wurz in _ZEIT:
        return "Zeit"
    if wurz in _ZUFALL:
        return "Zufall"
    if wurz in _NETZ:
        return "Netz"
    if wurz in _EA:
        return "Ein- und Ausgabe"
    if wurz == "zenith":
        return "ruft eine Funktion eines anderen Moduls"
    return "fremde Bibliothek"


def _name_grund(name: str, kopf: dict[str, Any]) -> str:
    if name in kopf["importe"]:
        return _modul_grund(kopf["importe"][name])
    if name in kopf["funktionen"]:
        return "ruft eine Modulfunktion"
    if name in kopf["sonstige"]:
        return "liest Modulzustand oder Klasse"
    if name in _EA_BUILTINS:
        return "Ein- und Ausgabe"
    if name in _GLEITKOMMA_BUILTINS:
        return "Gleitkomma"
    if name in _TEXT_BUILTINS:
        return "Text"
    if name in _SAMMLUNG_BUILTINS:
        return "Liste oder Sammlung"
    if hasattr(builtins, name):
        return "Eingebaute außerhalb der Teilmenge"
    return "unbekannter Name"


def _knoten_grund(k: ast.AST, f: ast.FunctionDef, kopf: dict[str, Any], lokal: set[str], listen: set[str]) -> str | None:
    """Der Grund, den ein einzelner Knoten des Rumpfes gegen die Teilmenge liefert (Namen: siehe `_rumpf_pruefen`)."""
    if isinstance(k, ast.Constant):
        if isinstance(k.value, (float, complex)):
            return "Gleitkomma"
        if isinstance(k.value, (str, bytes)):
            return "Text"
    elif isinstance(k, ast.JoinedStr):
        return "Text"
    elif isinstance(k, ast.BinOp) and isinstance(k.op, ast.Div):
        return "Gleitkomma"
    elif isinstance(k, ast.BinOp) and isinstance(k.op, ast.MatMult):
        return "Liste oder Sammlung"
    elif isinstance(k, (ast.Yield, ast.YieldFrom, ast.Await)):
        return "async oder Generator"
    elif (isinstance(k, ast.Subscript) and isinstance(k.value, ast.Name) and k.value.id in listen
          and not isinstance(k.slice, (ast.Slice, ast.Tuple))):
        return None   # a[i] auf einer Liste ganzer Zahlen: Zugriff auf das Feld
    elif isinstance(k, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp, ast.List, ast.Dict, ast.Set,
                        ast.Subscript, ast.Starred)):
        return "Liste oder Sammlung"
    elif isinstance(k, ast.Lambda):
        return "Lambda"
    elif isinstance(k, (ast.Try, ast.With, ast.AsyncWith, ast.Delete)):
        return "Ausnahme (try/with) oder Löschen"
    # ZEN-122: `raise`/`assert` werden seit `struktur._abbruch` übersetzt (eine Division durch Null --
    # dasselbe Fehlerbild, das jedes Ziel schon kennt); ein Beispiel, das in Python wirft, muss dafür
    # auch in der VM mit einem Fehler enden -- siehe `_spur_begrenzt`/die Beispielerzeugung weiter unten.
    elif isinstance(k, (ast.Import, ast.ImportFrom)):
        return "Import in der Funktion"
    elif isinstance(k, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and k is not f:
        return "verschachtelte Definition"
    elif isinstance(k, ast.Attribute):
        basis = k.value
        if isinstance(basis, ast.Name) and basis.id in kopf["importe"] and basis.id not in lokal:
            return _modul_grund(kopf["importe"][basis.id])
        return "Attribut oder Methodenaufruf"
    elif isinstance(k, ast.Call) and any(isinstance(a, ast.Name) and a.id in listen for a in k.args) \
            and not (isinstance(k.func, ast.Name) and k.func.id == "len"):
        return "Liste an eine andere Funktion weitergegeben"
    elif isinstance(k, ast.Name) and isinstance(k.ctx, (ast.Store, ast.Del)) and k.id in listen:
        return "Liste wird neu zugewiesen"
    return None


def _rumpf_knoten(stmt: ast.stmt) -> list[ast.AST]:
    """Wie `ast.walk(stmt)`, aber ohne die Ausnahme selbst bei `raise` (`exc`, `cause`) und ohne die
    Meldung bei `assert` (`msg`) -- `struktur._abbruch` übersetzt beide nicht (ZEN-122: `raise`/`assert`
    brechen immer gleich ab, der Text spielt für die VM keine Rolle), ein `raise ValueError("…")` zählt
    deshalb nicht gegen die Teilmenge, nur weil `ValueError(...)` sonst ein nicht aufgeführter Aufruf wäre."""
    aus: list[ast.AST] = []
    warteschlange = [stmt]
    while warteschlange:
        knoten = warteschlange.pop(0)
        aus.append(knoten)
        if isinstance(knoten, ast.Raise):
            kinder: list[ast.AST] = []
        elif isinstance(knoten, ast.Assert):
            kinder = [knoten.test]
        else:
            kinder = list(ast.iter_child_nodes(knoten))
        warteschlange.extend(kinder)
    return aus


def _rumpf_pruefen(f: ast.FunctionDef, kopf: dict[str, Any], listen: set[str]) -> tuple[str | None, set[str], set[str]]:
    deps: set[str] = set()
    konst: set[str] = set()
    lokal = {a.arg for a in f.args.args + f.args.posonlyargs}
    for k in ast.walk(f):
        if isinstance(k, ast.Name) and isinstance(k.ctx, (ast.Store, ast.Del)):
            lokal.add(k.id)
    erlaubt = lokal | {f.name} | _ERLAUBT
    rumpf = list(f.body)
    if (rumpf and isinstance(rumpf[0], ast.Expr) and isinstance(rumpf[0].value, ast.Constant)
            and isinstance(rumpf[0].value.value, str)):
        rumpf = rumpf[1:]
    for stmt in rumpf:
        for k in _rumpf_knoten(stmt):
            grund = _knoten_grund(k, f, kopf, lokal, listen)
            if grund:
                return grund, deps, konst
            if isinstance(k, ast.Name) and isinstance(k.ctx, ast.Load) and k.id not in erlaubt:
                if k.id in kopf["konstanten"]:
                    konst.add(k.id)
                elif k.id in kopf["funktionen"]:
                    deps.add(k.id)
                else:
                    return _name_grund(k.id, kopf), deps, konst
    return None, deps, konst


@dataclass
class Einordnung:
    """Das Ergebnis der Prüfung einer Funktion: der Grund (None = Kandidat) und was sie braucht."""
    grund: str | None = None
    abhaengig: list[str] = field(default_factory=list)   # Modulfunktionen im Rumpf
    konstanten: list[str] = field(default_factory=list)  # ganzzahlige Modulkonstanten im Rumpf
    listen: list[str] = field(default_factory=list)      # Parameter mit Liste ganzer Zahlen
    vorgaben: dict[str, int] = field(default_factory=dict)   # ganzzahlige Standardwerte
    parameter: list[str] = field(default_factory=list)   # alle Parameter in Reihenfolge


def _vorgabe(d: ast.AST) -> int | None:
    if isinstance(d, ast.Constant) and isinstance(d.value, bool):
        return int(d.value)
    return _ganz(d)


def klassifizieren(f: ast.FunctionDef | ast.AsyncFunctionDef, kopf: dict[str, Any], *, methode: bool) -> Einordnung:
    """Der Grund (None, wenn die Funktion ein Kandidat ist; siehe Modul-Docstring, Prüfung 1 und 2) und was sie braucht:
    Modulfunktionen und ganzzahlige Modulkonstanten reisen mit dem Programm, Listen ganzer Zahlen werden je Beispiel zu
    Feldern, ganzzahlige Standardwerte zu Pflichtparametern."""
    if methode:
        return Einordnung("Methode einer Klasse")
    if isinstance(f, ast.AsyncFunctionDef):
        return Einordnung("async oder Generator")
    if f.decorator_list:
        return Einordnung("Dekorator")
    a = f.args
    if a.kw_defaults or a.vararg or a.kwarg or a.kwonlyargs:
        return Einordnung("*args oder Schlüsselwort-Parameter")
    alle = a.posonlyargs + a.args
    if len(alle) > MAX_PARAMETER:
        return Einordnung(f"mehr als {MAX_PARAMETER} Parameter")
    parameter = [p.arg for p in alle]
    vorgaben: dict[str, int] = {}
    for p, d in zip(alle[len(alle) - len(a.defaults):], a.defaults):
        wert = _vorgabe(d)
        if wert is None:
            return Einordnung("Standardwert: nicht ganzzahlig")
        vorgaben[p.arg] = wert
    listen = []
    for p in alle:
        if _listen_typ(p.annotation):
            if p.arg in vorgaben:
                return Einordnung("Standardwert für eine Liste")
            listen.append(p.arg)
            continue
        grund = _typ_grund(p.annotation, "Parameter")
        if grund:
            return Einordnung(grund)
    grund = _typ_grund(f.returns, "Rückgabe")
    if grund:
        return Einordnung(grund)
    if not any(isinstance(k, ast.Return) and k.value is not None for k in ast.walk(f)):
        return Einordnung("Rückgabe: kein Wert")
    grund, deps, konst = _rumpf_pruefen(f, kopf, set(listen))
    return Einordnung(grund, sorted(deps), sorted(konst), listen, vorgaben, parameter)


@dataclass
class Fund:
    """Eine Funktion des Bestands mit ihrer Einordnung."""
    paket: str
    modul: str
    datei: str
    name: str
    zeile: int
    kandidat: bool
    grund: str | None
    modulebene: bool = True
    eigen: str = ""                 # Quelltext der Funktion selbst
    quelle: str = ""                # das Programm: ganzzahlige Modulkonstanten, Hilfsfunktionen, dann die Funktion
    doc: str = ""
    abhaengig: list[str] = field(default_factory=list)
    konstanten: list[str] = field(default_factory=list)
    hilfsfunktionen: list[str] = field(default_factory=list)
    listen: list[str] = field(default_factory=list)
    vorgaben: dict[str, int] = field(default_factory=dict)
    parameter: list[str] = field(default_factory=list)


def bestand(wurz: Path | None = None) -> tuple[list[Fund], dict[str, int]]:
    """Alle kanonischen zenith-Funktionen ohne Modulimport -- Funde und nicht lesbare Dateien."""
    funde: list[Fund] = []
    ungelesen = {"nicht lesbar": 0}
    for pfad, rel in _quelldateien(wurz):
        try:
            text = pfad.read_text(encoding="utf-8")
            tree = ast.parse(text)
        except (OSError, SyntaxError, ValueError):
            ungelesen["nicht lesbar"] += 1
            continue
        kopf = _kopf_modul(tree)
        paket, modul, datei = _paket(rel), _modulname(rel), rel.as_posix()
        modulfunde: list[Fund] = []
        _sammeln(tree.body, False, kopf, text, (paket, modul, datei), modulfunde)
        _aufloesen(modulfunde, kopf)
        funde.extend(modulfunde)
    return funde, ungelesen


def _sammeln(knoten: list[ast.stmt], methode: bool, kopf: dict[str, Any], text: str, herkunft: tuple[str, str, str],
             funde: list[Fund]) -> None:
    """Funktionen der Modulebene (auch unter `if` und `try`) und Methoden der Klassen einordnen."""
    for k in knoten:
        if isinstance(k, (ast.FunctionDef, ast.AsyncFunctionDef)):
            e = klassifizieren(k, kopf, methode=methode)
            kandidat = e.grund is None
            eigen = textwrap.dedent(ast.get_source_segment(text, k) or "") if kandidat else ""
            funde.append(Fund(*herkunft, k.name, k.lineno, kandidat, e.grund, not methode, eigen, eigen,
                              (ast.get_docstring(k) or "") if kandidat else "", e.abhaengig, e.konstanten,
                              listen=e.listen, vorgaben=e.vorgaben, parameter=e.parameter))
        elif isinstance(k, ast.ClassDef):
            _sammeln(k.body, True, kopf, text, herkunft, funde)
        elif isinstance(k, ast.If):
            _sammeln(k.body + k.orelse, methode, kopf, text, herkunft, funde)
        elif isinstance(k, ast.Try):
            zweige = k.body + k.orelse + k.finalbody + [s for h in k.handlers for s in h.body]
            _sammeln(zweige, methode, kopf, text, herkunft, funde)


def _aufloesen(funde: list[Fund], kopf: dict[str, Any]) -> None:
    """Eine Funktion mit Modulfunktionen im Rumpf ist nur ein Kandidat, wenn auch diese Kandidaten sind (und weder Listen
    noch Standardwerte tragen: ihr Aufruf im Rumpf kennt beides nicht); ihr Programm bekommt dann die Konstanten und die
    Hilfsfunktionen (in Aufrufreihenfolge) vorangestellt."""
    nach_name = {f.name: f for f in funde if f.modulebene}
    geaendert = True
    while geaendert:
        geaendert = False
        for f in funde:
            if not f.kandidat:
                continue
            for d in f.abhaengig:
                g = nach_name.get(d)
                if g is None or not g.kandidat:
                    f.kandidat, f.grund, f.quelle = False, "ruft eine Modulfunktion, die selbst nicht abbildbar ist", ""
                    geaendert = True
                    break
                if g.listen or g.vorgaben:
                    f.kandidat, f.grund, f.quelle = False, "ruft eine Modulfunktion mit Liste oder Standardwert", ""
                    geaendert = True
                    break
    for f in funde:
        if not f.kandidat or not (f.abhaengig or f.konstanten):
            continue
        reihenfolge: list[str] = []
        besucht: set[str] = {f.name}

        def besuchen(n: str, reihenfolge: list[str] = reihenfolge, besucht: set[str] = besucht) -> None:
            if n in besucht:
                return
            besucht.add(n)
            for d in nach_name[n].abhaengig:
                besuchen(d)
            reihenfolge.append(n)

        for d in f.abhaengig:
            besuchen(d)
        konst = sorted({c for n in (*reihenfolge, f.name) for c in nach_name[n].konstanten})
        teile = [f"{c} = {kopf['konstanten'][c]}" for c in konst] + [nach_name[n].eigen for n in reihenfolge] + [f.eigen]
        f.quelle = "\n\n".join(teile)
        f.hilfsfunktionen = reihenfolge


# ------------------------------------------------------------------------------------------------------------ Beispiele

def _spur_begrenzt(fn: Any, args: tuple[Any, ...]) -> Any:
    zaehler = [0]

    def spur(frame: Any, ereignis: str, arg: Any) -> Any:
        zaehler[0] += 1
        if zaehler[0] > PYTHON_SPUR:
            raise TimeoutError("Schrittgrenze")
        return spur

    alt = sys.gettrace()
    sys.settrace(spur)
    try:
        return fn(*args)
    finally:
        sys.settrace(alt)


def _referenz_funktion(quelle: str, name: str) -> Any | None:
    """Die Python-Funktion (ohne Typangaben und Docstring, mit ihren Standardwerten) in einem leeren Namensraum."""
    from .bibliothek import _Schlank

    try:
        baum = _Schlank().visit(ast.parse(quelle))
        ast.fix_missing_locations(baum)
        ns: dict[str, Any] = {"__builtins__": {"abs": abs, "min": min, "max": max, "range": range, "len": len,
                                               "bool": bool, "int": int, "True": True, "False": False}}
        exec(compile(baum, "<zenith-bibliothek>", "exec"), ns)  # noqa: S102 -- nur statisch geprüfte, reine Funktionen
    except Exception:  # noqa: BLE001
        return None
    fn = ns.get(name)
    return fn if callable(fn) else None


def _wert_text(w: Any) -> str:
    return str(w) if isinstance(w, int) else "[" + ", ".join(str(x) for x in w) + "]"


def aufruf_text(name: str, args: list[Any]) -> str:
    return f"{name}({', '.join(_wert_text(a) for a in args)})"


def beispiel_von(name: str, parameter: list[str], listen: list[str], p: Probe) -> dict[str, Any]:
    """Das Beispiel als Eintrag: der Aufruf in Python, der Aufruf im Programm (ohne Listen) und die Listen als Felder."""
    felder = {n: list(a) for n, a in zip(parameter, p.args) if n in listen}
    ganze = [str(a) for n, a in zip(parameter, p.args) if n not in listen]
    return asdict(Beispiel(aufruf_text(name, p.args), p.erwartet, p.quelle, f"{name}({', '.join(ganze)})", felder))


def _kopie(args: tuple[Any, ...] | list[Any]) -> list[Any]:
    return [list(a) if isinstance(a, list) else a for a in args]


def proben_berechnet(quelle: str, name: str, parameter: list[str], listen: list[str], vorgaben: dict[str, int]) -> list[Probe]:
    """Aufrufe mit festen Startwerten (ganze Zahlen aus BASIS, Listen aus LISTEN); die Erwartung liefert die Python-Funktion
    selbst (live gerechnet). Ein Parameter mit Standardwert beginnt mit diesem: das erste Beispiel ist der Aufruf mit den
    Standardwerten."""
    fn = _referenz_funktion(quelle, name)
    if fn is None or len(parameter) > MAX_PARAMETER:
        return []
    optionen: list[list[Any]] = []
    for n in parameter:
        if n in listen:
            optionen.append([list(w) for w in LISTEN])
        elif n in vorgaben:
            optionen.append([vorgaben[n], *[w for w in BASIS if w != vorgaben[n]]])
        else:
            optionen.append(list(BASIS))
    # ZEN-122: kein `list(itertools.product(*optionen))` mehr -- bei mehr als vier Parametern (die
    # angehobene Grenze, siehe MAX_PARAMETER) würde das die ganze Kombinationsmenge aufbauen, auch wenn
    # nur MAX_VERSUCHE Stichproben gebraucht werden (bei acht Parametern und acht Startwerten 8**8 =
    # 16 777 216 Tupel). Die Zahl der Kombinationen steht fest (`gesamt`), ein einzelnes Tupel wird erst
    # bei Bedarf aus seinem Index errechnet (gemischte Stellenwerte, dieselbe Idee wie eine Zahl in einem
    # Stellenwertsystem mit wechselnder Basis).
    gesamt = 1
    for o in optionen:
        gesamt *= len(o)

    def kombi_bei(index: int) -> tuple[Any, ...]:
        index %= gesamt
        werte: list[Any] = []
        for o in optionen:
            werte.append(o[index % len(o)])
            index //= len(o)
        return tuple(werte)

    aus: list[Probe] = []
    gesehen: set[str] = set()
    versuche = 0
    i = 0
    while len(aus) < MAX_BEISPIELE and versuche < MAX_VERSUCHE and i < 4 * gesamt + 1:
        args = _kopie(kombi_bei(i * 37))
        i += 1
        schluessel = repr(args)
        if schluessel in gesehen:
            continue
        gesehen.add(schluessel)
        versuche += 1
        try:
            wert = _spur_begrenzt(fn, tuple(_kopie(args)))
        except BaseException:  # noqa: BLE001, S112 -- Ausnahmen, Rekursionstiefe, Schrittgrenze: dieser Aufruf zählt nicht
            continue
        if isinstance(wert, bool):
            wert = int(wert)
        if not isinstance(wert, int) or abs(wert) > 2**31 - 1:
            continue
        aus.append(Probe(args, wert, "berechnet"))
    return aus


def proben_doctest(name: str, doc: str, parameter: list[str], listen: list[str], vorgaben: dict[str, int]) -> list[Probe]:
    """Die Beispiele des Docstrings (`>>>`): ganze Zahlen und nicht leere Listen ganzer Zahlen hinein, Zahl oder Wahrheitswert
    heraus; ausgelassene Standardwerte werden ergänzt."""
    aus: list[Probe] = []
    for bsp in doctest.DocTestParser().get_examples(doc):
        want = bsp.want.strip()
        if want in ("True", "False"):
            erwartet = 1 if want == "True" else 0
        else:
            try:
                erwartet = int(want)
            except ValueError:
                continue
        try:
            aufruf = ast.parse(bsp.source.strip(), mode="eval").body
        except SyntaxError:
            continue
        if not isinstance(aufruf, ast.Call) or not isinstance(aufruf.func, ast.Name) or aufruf.func.id != name or aufruf.keywords:
            continue
        args: list[Any] = []
        for a in aufruf.args:
            wert = _ganz(a)
            if wert is not None:
                args.append(wert)
            elif isinstance(a, (ast.List, ast.Tuple)) and a.elts and all(_ganz(e) is not None for e in a.elts):
                args.append([_ganz(e) for e in a.elts])
            else:
                args = []
                break
        if not args and aufruf.args:
            continue
        for n in parameter[len(args):]:
            if n not in vorgaben:
                break
            args.append(vorgaben[n])
        if len(args) != len(parameter) or any((n in listen) != isinstance(a, list) for n, a in zip(parameter, args)):
            continue
        aus.append(Probe(args, erwartet, "doctest"))
    return aus


def _vm_ausgabe(programm_text: str) -> list[int] | None:
    from .bibliothek import _ausgabe_zahlen
    from .bitcode import pack_bitcode, run_bitcode
    from .struktur import befehle

    try:
        lauf = run_bitcode(pack_bitcode(befehle(programm_text, python_division=True)), max_steps=MAX_SCHRITTE)
        return _ausgabe_zahlen(list(getattr(lauf, "output", []) or []))
    except Exception:  # noqa: BLE001 -- VM-Fehler, Zahlformat: das Programm zählt nicht
        return None


def in_vm_geprueft(quelle: str, beispiele: list[dict[str, Any]], *, mit_listen: bool = False) -> list[dict[str, Any]]:
    """Nur die Beispiele, die die VM mit demselben Wert beantwortet. Ohne Liste zuerst alle in einem Lauf, sonst je Beispiel;
    mit Liste je Beispiel ein Programm (jedes hat seine eigenen Felder)."""
    if not beispiele:
        return []
    if not mit_listen and _vm_ausgabe(_zusammensetzen(quelle, beispiele)) == [b["erwartet"] for b in beispiele]:
        return list(beispiele)
    return [b for b in beispiele if _vm_ausgabe(_zusammensetzen(quelle, [b])) == [b["erwartet"]]]


def ziele_von(programm_bitcode: bytes) -> list[str]:
    """Die Ziele, in die sich das Programm übersetzen lässt -- aus `bitcode.TARGETS` (ohne VM und Binärziele)."""
    from .bitcode import TARGETS, compile_bitcode_to

    gut = []
    for ziel in TARGETS:
        if ziel in ("vm", "exe"):
            continue
        try:
            if compile_bitcode_to(ziel, programm_bitcode):
                gut.append(ziel)
        except Exception:  # noqa: BLE001, S112 -- nicht übersetzbar in dieses Ziel
            continue
    return gut


def zielmenge() -> list[str]:
    from .bitcode import TARGETS

    return sorted(z for z in TARGETS if z not in ("vm", "exe"))


def _beschreibung(doc: str, name: str) -> str:
    for z in doc.splitlines():
        z = z.strip()
        if z and not z.startswith(">>>"):
            return z[:160]
    return name.replace("_", " ")


class _KizForm:
    """Die Funktion für das strukturierte KAIZEN: ohne Typangaben und Docstring, Listen-Parameter entfernt (sie sind Felder
    auf Modulebene), Standardwerte entfernt (alle Parameter sind Pflicht)."""

    def __new__(cls, name: str, listen: list[str]) -> Any:
        from .bibliothek import _Schlank

        ziel = set(listen)

        class _Form(_Schlank):
            def visit_FunctionDef(self, knoten: ast.FunctionDef) -> ast.FunctionDef:
                knoten = super().visit_FunctionDef(knoten)
                if knoten.name == name:
                    knoten.args.posonlyargs = [a for a in knoten.args.posonlyargs if a.arg not in ziel]
                    knoten.args.args = [a for a in knoten.args.args if a.arg not in ziel]
                    knoten.args.defaults = []
                return knoten

        return _Form()


def kiz_quelle(fund: Fund) -> str:
    """Das Programm des Funds in der Form des strukturierten KAIZEN (siehe `_KizForm`), mit Zeilenumbruch am Ende."""
    baum = _KizForm(fund.name, fund.listen).visit(ast.parse(fund.quelle))
    ast.fix_missing_locations(baum)
    return ast.unparse(baum) + "\n"


def _python_bestaetigt(fund: Fund, proben: list[Probe]) -> list[Probe]:
    """Nur die Beispiele, deren Erwartung die Python-Funktion selbst liefert (ohne Referenzfunktion bleiben alle)."""
    fn = _referenz_funktion(fund.quelle, fund.name)
    if fn is None:
        return proben
    gut = []
    for p in proben:
        try:
            wert = _spur_begrenzt(fn, tuple(_kopie(p.args)))
        except BaseException:  # noqa: BLE001, S112 -- Ausnahmen, Rekursionstiefe, Schrittgrenze: das Beispiel gilt nicht
            continue
        if isinstance(wert, bool):
            wert = int(wert)
        if wert == p.erwartet:
            gut.append(p)
    return gut


def eintrag_pruefen(fund: Fund) -> tuple[Eintrag | None, str]:
    """Einen Kandidaten übersetzen, mit Beispielen in der VM prüfen und als Eintrag aufnehmen -- (Eintrag, Grund)."""
    from .bitcode import pack_bitcode
    from .struktur import befehle

    quelle = kiz_quelle(fund)
    kopf = "".join(f"{n} = [0]\n" for n in fund.listen)
    try:
        befehle(kopf + quelle, python_division=True)
    except Exception:  # noqa: BLE001 -- nicht übersetzbar ist ein Befund, kein Absturz
        return None, "nicht übersetzbar"
    mit_listen = bool(fund.listen)
    # Docstring-Beispiele, deren Erwartung die Python-Funktion selbst nicht bestätigt, sind falsch beschriftet und fallen weg;
    # was Python bestätigt und die VM anders rechnet, weist die Funktion ab (kein stilles Weglassen einzelner Beispiele)
    proben = _python_bestaetigt(fund, proben_doctest(fund.name, fund.doc, fund.parameter, fund.listen, fund.vorgaben))
    if not proben:
        proben = proben_berechnet(fund.quelle, fund.name, fund.parameter, fund.listen, fund.vorgaben)
    if not proben:
        return None, "kein Beispiel, das die VM gleich beantwortet"
    tests = [beispiel_von(fund.name, fund.parameter, fund.listen, p) for p in proben]
    if len(in_vm_geprueft(quelle, tests, mit_listen=mit_listen)) < len(tests):
        return None, "VM rechnet anders"
    bitcode = pack_bitcode(befehle(_zusammensetzen(quelle, tests[:1] if mit_listen else tests), python_division=True))
    kurz = hashlib.sha256(fund.eigen.encode("utf-8")).hexdigest()[:12]
    return Eintrag(name="", titel=fund.name, paket=fund.paket, modul=fund.modul, datei=fund.datei, zeile=fund.zeile,
                   funktionsstand=kurz, beschreibung=_beschreibung(fund.doc, fund.name), quelle=quelle, beispiele=tests,
                   ziele=ziele_von(bitcode), hilfsfunktionen=list(fund.hilfsfunktionen), konstanten=list(fund.konstanten),
                   listen=list(fund.listen), vorgaben=dict(fund.vorgaben)), "aufgenommen"


def _eindeutiger_name(paket: str, modul: str, funktion: str, vergeben: set[str]) -> str:
    kern = "".join(c if c.isalnum() or c in "_-" else "_" for c in f"{paket}_{funktion}")
    name = f"{PRAEFIX}{kern}"[:64]
    if name in vergeben:
        suffix = hashlib.sha256(f"{modul}.{funktion}".encode()).hexdigest()[:6]
        name = f"{PRAEFIX}{kern}"[:64 - 7] + "_" + suffix
    vergeben.add(name)
    return name


def bauen(wurz: Path | None = None) -> dict[str, Any]:
    """Bestand lesen, jeden Kandidaten prüfen, Register mit Zahlen je Paket und Gründe führen -- nichts wird versteckt."""
    t0 = time.perf_counter()
    funde, ungelesen = bestand(wurz)
    eintraege: list[Eintrag] = []
    vergeben: set[str] = set()
    je_paket: dict[str, dict[str, int]] = {}
    gruende: dict[str, int] = {}
    for f in funde:
        z = je_paket.setdefault(f.paket, {"funktionen": 0, "kandidaten": 0, "eintraege": 0})
        z["funktionen"] += 1
        if not f.kandidat:
            gruende[f.grund or "?"] = gruende.get(f.grund or "?", 0) + 1
            continue
        z["kandidaten"] += 1
        e, grund = eintrag_pruefen(f)
        if e is None:
            gruende[grund] = gruende.get(grund, 0) + 1
            continue
        e.name = _eindeutiger_name(f.paket, f.modul, f.name, vergeben)
        eintraege.append(e)
        z["eintraege"] += 1
    return {"eintraege": eintraege, "gruende": dict(sorted(gruende.items(), key=lambda x: -x[1])),
            "je_paket": dict(sorted(je_paket.items())), "funktionen": len(funde), "ungelesen": ungelesen["nicht lesbar"],
            "kandidaten": sum(z["kandidaten"] for z in je_paket.values()), "sekunden": round(time.perf_counter() - t0, 1)}


# ---------------------------------------------------------------------------------------------------------- Ablage

def quellstand(wurz: Path | None = None) -> float:
    """Jüngste Änderung derselben kanonischen Quellen, die auch der Bestand liest."""
    return max((d.stat().st_mtime for d, _ in _quelldateien(wurz)), default=0.0)


def speichern(ergebnis: dict[str, Any], ablage: Path) -> Path:
    """Den Index als KIZ (Teil T) ablegen -- mit Datum und Version der Quelle."""
    from .host import jetzt as ortszeit

    from .container import PART_TEXT, pack_container

    daten = {"fassung": FASSUNG, "schema": SCHEMA, "gebaut": ortszeit().isoformat(timespec="seconds"),
             "quellstand": ergebnis.get("quellstand", quellstand()), "zielmenge": zielmenge(),
             "funktionen": ergebnis["funktionen"], "kandidaten": ergebnis["kandidaten"], "ungelesen": ergebnis["ungelesen"],
             "gruende": ergebnis["gruende"], "je_paket": ergebnis["je_paket"], "sekunden": ergebnis.get("sekunden"),
             "eintraege": [asdict(e) for e in ergebnis["eintraege"]]}
    roh = json.dumps(daten, ensure_ascii=False).encode("utf-8")
    ablage.mkdir(parents=True, exist_ok=True)
    ziel = ablage / INDEX
    ziel.write_bytes(pack_container(PART_TEXT, FASSUNG, zlib.compress(roh, 9), klartext={
        "Titel": "ZENITH-KAIZEN-Bibliothek", "Zielplattform": "KAIZEN-VM, c, javascript, python_skript und weitere Ziele",
        "Beschreibung": f"{len(ergebnis['eintraege'])} geprüfte Programme aus {ergebnis['funktionen']} Funktionen des kanonischen zenith-Namespace"}))
    with _sperre:
        _zwischen.clear()
    return ziel


def laden(ablage: Path) -> dict[str, Any] | None:
    """Den Index lesen (zwischengespeichert, solange die Datei sich nicht ändert) -- None, wenn es keinen gibt."""
    from .container import PART_TEXT, unpack_container

    ziel = ablage / INDEX
    if not ziel.is_file():
        return None
    stand = ziel.stat().st_mtime
    with _sperre:
        if _zwischen.get("stand") == stand:
            return _zwischen["daten"]
    c = unpack_container(ziel.read_bytes(), expect=PART_TEXT)
    daten = json.loads(zlib.decompress(c.payload).decode("utf-8"))
    daten["eintraege"] = [Eintrag(**e) for e in daten["eintraege"]]
    with _sperre:
        _zwischen.update(stand=stand, daten=daten)
    return daten


def veraltet(daten: dict[str, Any] | None) -> bool:
    return (daten is None or daten.get("fassung") != FASSUNG or float(daten.get("quellstand") or 0) < quellstand()
            or list(daten.get("zielmenge") or []) != zielmenge())


def laden_oder_bauen(ablage: Path) -> dict[str, Any]:
    """Den Index lesen; fehlt er oder ist die Quelle (oder die Zielmenge) neuer, jetzt bauen."""
    daten = laden(ablage)
    if veraltet(daten):
        speichern(bauen(), ablage)
        daten = laden(ablage) or {"eintraege": []}
    return daten


def ablage_von(paths: Any) -> Path:
    """Wo der Index liegt: `storage/kaizen/zenith-bibliothek` (neben der Werkstatt und der bisherigen Bibliothek)."""
    return Path(paths.storage_root) / "kaizen" / "zenith-bibliothek"


BAU_PAUSE_S = 300.0   # nach einem gescheiterten Bau im Hintergrund frühestens nach so langer Pause neu, früher nur bei geänderter Quelle
_bau: dict[str, Any] = {"thread": None, "fehler": None}


def _bau_lauf(ablage: Path) -> None:
    """Der Bau im Hintergrund; ein Fehler stirbt nicht still, sondern steht mit Zeit im Stand (`bau_fehler`)."""
    from .host import jetzt as ortszeit

    quelle = quellstand()
    try:
        speichern(bauen(), ablage)
        _bau["fehler"] = None
    except Exception as fehler:  # noqa: BLE001 -- jeder Fehler des Baus wird festgehalten
        _bau["fehler"] = {"text": f"{type(fehler).__name__}: {str(fehler)[:200]}", "zeit": ortszeit().isoformat(timespec="seconds"),
                          "mono": time.monotonic(), "quellstand": quelle}


def stand_und_bauen(ablage: Path) -> dict[str, Any]:
    """Wie `stand`, aber fehlt der Index oder ist er veraltet, wird er im Hintergrund gebaut (ein Lauf zur Zeit) --
    der Aufrufer bekommt sofort den alten Stand mit `baut: true`. Scheiterte der letzte Bau, steht der Fehler mit Zeit in
    `bau_fehler`, und ein neuer Bau beginnt erst nach `BAU_PAUSE_S` oder wenn sich die Quelle geändert hat."""
    daten = laden(ablage)
    baut = False
    if veraltet(daten):
        with _sperre:
            lauf = _bau["thread"]
            f = _bau["fehler"]
            gesperrt = bool(f) and time.monotonic() - f["mono"] < BAU_PAUSE_S and quellstand() <= f["quellstand"]
            if (lauf is None or not lauf.is_alive()) and not gesperrt:
                lauf = threading.Thread(target=_bau_lauf, args=(ablage,), name="zenith-bibliothek", daemon=True)
                _bau["thread"] = lauf
                lauf.start()
            baut = lauf is not None and lauf.is_alive()
    antwort = {**stand(ablage), "baut": baut}
    f = _bau["fehler"]
    if f:
        antwort["bau_fehler"] = {"text": f["text"], "zeit": f["zeit"]}
    return antwort


def stand(ablage: Path) -> dict[str, Any]:
    """Zahlen je Paket mit Datum des Baus -- nur lesen, nie bauen (für Studio und Chat)."""
    daten = laden(ablage)
    if daten is None:
        return {"schema": SCHEMA, "vorhanden": False}
    return {**zahlen(daten), "veraltet": veraltet(daten)}


def zahlen(daten: dict[str, Any]) -> dict[str, Any]:
    """Die Zahlen eines gelesenen Index -- ohne Blick auf die Quelle, also auch ohne Wirt."""
    je_paket: dict[str, dict[str, int]] = {p: dict(z) for p, z in (daten.get("je_paket") or {}).items()}
    return {"schema": SCHEMA, "vorhanden": True, "gebaut": daten.get("gebaut"),
            "funktionen": daten.get("funktionen"), "kandidaten": daten.get("kandidaten"), "eintraege": len(daten["eintraege"]),
            "ungelesen": daten.get("ungelesen"), "gruende": daten.get("gruende"), "je_paket": je_paket,
            "zielmenge": daten.get("zielmenge")}


def eintrag(name: str, ablage: Path) -> Eintrag:
    daten = laden(ablage) or {"eintraege": []}
    for e in daten["eintraege"]:
        if e.name == name:
            return e
    raise KeyError(f"{name} gibt es in der ZENITH-KAIZEN-Bibliothek nicht")


def suchen(daten: dict[str, Any], text: str, *, paket: str | None = None, grenze: int = 12) -> list[Eintrag]:
    such = text.strip().lower()
    treffer = [e for e in daten["eintraege"]
               if (paket is None or e.paket == paket)
               and (not such or such in e.titel.lower() or such in e.beschreibung.lower() or such in e.modul.lower())]
    return treffer[:grenze]


def register_text(daten: dict[str, Any]) -> str:
    """Das Register als Markdown: Zahlen je Paket und alle Gründe -- ohne Zeitprognosen, nur Gezähltes."""
    zeilen = ["# ZENITH-KAIZEN-Bibliothek: Register", "",
              f"Gebaut {daten.get('gebaut')}; Quelle: kanonischer `zenith`-Namespace (`src/zenith` und `module/udisco/referenz/zenith/udisco`); Zielmenge: {', '.join(daten.get('zielmenge') or [])}.", "",
              (f"**{daten.get('funktionen')} Funktionen** (Modulebene und Methoden), davon **{daten.get('kandidaten')} Kandidaten** "
               f"(rein, ganze Zahlen) und **{len(daten['eintraege'])} Einträge** (mit Beispielen, in der VM gleich); "
               f"{daten.get('ungelesen')} Dateien nicht lesbar."), "",
              "## Je Paket", "", "| Paket | Funktionen | Kandidaten | Einträge |", "|---|---:|---:|---:|"]
    for p, z in (daten.get("je_paket") or {}).items():
        zeilen.append(f"| {p} | {z['funktionen']} | {z['kandidaten']} | {z['eintraege']} |")
    zeilen += ["", "## Gründe, aus denen eine Funktion nicht aufgenommen ist (jede Funktion zählt genau einen)", "",
               "| Grund | Funktionen |", "|---|---:|"]
    for g, n in (daten.get("gruende") or {}).items():
        zeilen.append(f"| {g} | {n} |")
    return "\n".join(zeilen) + "\n"


__all__ = [
    "INDEX",
    "PRAEFIX",
    "Beispiel",
    "Einordnung",
    "Eintrag",
    "Fund",
    "Probe",
    "aufruf_text",
    "bauen",
    "beispiel_von",
    "bestand",
    "eintrag",
    "eintrag_pruefen",
    "in_vm_geprueft",
    "kiz_quelle",
    "klassifizieren",
    "laden",
    "laden_oder_bauen",
    "proben_berechnet",
    "proben_doctest",
    "register_text",
    "speichern",
    "stand",
    "suchen",
    "veraltet",
    "zielmenge",
]
