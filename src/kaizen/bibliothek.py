# SPDX-License-Identifier: Apache-2.0
"""KAIZEN-Bibliothek: KIZ-Programme aus ZENITHs eigenen Funktionen, geprüft gegen deren Beispiele (0.6.4).

Owner 2026-09-27: 'ggf möglichst viele einfache vca beispiele aus zeniths eigenen funktionen generieren und dort wie
eine Bibliothek aufbauen'.

Quelle sind die eigenständigen Funktionen aus `zenith.algorithmen` (dieselbe Auswahl wie die code-editor-Aufgaben,
`assimilation.code_aufgaben.kandidaten`). Je Funktion:

1. Typangaben und Docstring weg, der Rumpf bleibt -- das strukturierte KAIZEN versteht eine Python-Teilmenge.
2. Aus den Beispielen des Docstrings die Aufrufe mit ganzen Zahlen und ganzzahligem bzw. Wahrheitswert-Ergebnis
   (mindestens eines); jeder wird im Programm mit `zahl(...)` ausgegeben.
3. Übersetzen (`struktur.befehle`) und in der VM ausführen; aufgenommen wird nur, was genau die erwarteten Werte
   liefert. Was nicht übersetzbar ist oder abweicht, wird mit Grund gezählt -- nicht versteckt.

Abgelegt wird der Index als KIZ, Teil 'T' (zlib-gepackt, CRC32, Klartext-Anhang), wie die Referenzen der HILFE.
"""
from __future__ import annotations

import ast
import doctest
import json
import threading
import time
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

FASSUNG = 1
INDEX = "bibliothek.kiz"
#: ein geprüftes Beispiel reicht (Owner: 'möglichst viele') -- jeder Eintrag läuft gegen alle seine Beispiele
MIN_TESTS = 1
MAX_SCHRITTE = 2_000_000
PRAEFIX = "lib_"
_sperre = threading.Lock()
_zwischen: dict[str, Any] = {}


@dataclass(frozen=True)
class Eintrag:
    """Ein Bibliothekseintrag -- mit denselben Feldern wie ein Werkstatt-Beispiel (`beispiele.Beispiel`)."""
    name: str
    titel: str
    bereich: str
    beschreibung: str
    quelle: str
    tests: int
    datei: str
    ziel: str = "text"
    sprache: str = "struktur"
    eingaben: tuple = ()
    takt_ms: int = 0

    def programm(self) -> list[str]:
        from .struktur import befehle

        return befehle(self.quelle)


class _Schlank(ast.NodeTransformer):
    """Typangaben und Docstrings entfernen -- sie tragen nichts zum Programm bei."""

    def visit_FunctionDef(self, knoten: ast.FunctionDef) -> ast.FunctionDef:
        knoten.returns = None
        for a in knoten.args.args + knoten.args.kwonlyargs + knoten.args.posonlyargs:
            a.annotation = None
        if (knoten.body and isinstance(knoten.body[0], ast.Expr) and isinstance(knoten.body[0].value, ast.Constant)
                and isinstance(knoten.body[0].value.value, str)):
            knoten.body = knoten.body[1:] or [ast.Pass()]
        self.generic_visit(knoten)
        return knoten

    def visit_AnnAssign(self, knoten: ast.AnnAssign) -> Any:
        if knoten.value is None:
            return None
        return ast.copy_location(ast.Assign(targets=[knoten.target], value=knoten.value), knoten)


def _ganz(knoten: ast.AST) -> int | None:
    if isinstance(knoten, ast.Constant) and isinstance(knoten.value, bool):
        return None
    if isinstance(knoten, ast.Constant) and isinstance(knoten.value, int):
        return knoten.value
    if isinstance(knoten, ast.UnaryOp) and isinstance(knoten.op, ast.USub):
        wert = _ganz(knoten.operand)
        return None if wert is None else -wert
    return None


def _tests(name: str, doc: str) -> list[tuple[str, int]]:
    """(Aufruf, erwartete Zahl) aus den Beispielen -- nur ganze Zahlen hinein, Zahl oder Wahrheitswert heraus."""
    aus = []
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
        if (not isinstance(aufruf, ast.Call) or not isinstance(aufruf.func, ast.Name) or aufruf.func.id != name
                or aufruf.keywords or any(_ganz(a) is None for a in aufruf.args)):
            continue
        aus.append((ast.unparse(aufruf), erwartet))
    return aus


def _programm(funktion_quelle: str, name: str, tests: list[tuple[str, int]]) -> str:
    baum = _Schlank().visit(ast.parse(funktion_quelle))
    ast.fix_missing_locations(baum)
    zeilen = [ast.unparse(baum), ""]
    for aufruf, _ in tests:
        zeilen += [f"zahl({aufruf})", "text(' ')"]
    return "\n".join(zeilen) + "\n"


def _ausgabe_zahlen(ausgabe: list[int]) -> list[int]:
    text = "".join(chr(c) for c in ausgabe if 0 <= c < 0x110000)
    return [int(t) for t in text.split()]


def pruefen_eintrag(k: dict[str, Any]) -> tuple[Eintrag | None, str]:
    """Einen Kandidaten übersetzen und in der VM gegen seine Beispiele prüfen -- (Eintrag oder None, Grund)."""
    from .bitcode import pack_bitcode, run_bitcode
    from .struktur import befehle

    tests = _tests(k["funktion"], k["doc"])
    if len(tests) < MIN_TESTS:
        return None, "kein ganzzahliges Beispiel"
    quelle = _programm(k["quelle"], k["funktion"], tests)
    try:
        programm = befehle(quelle)
    except Exception as fehler:  # noqa: BLE001 -- nicht übersetzbar ist ein Befund, kein Absturz
        return None, f"nicht übersetzbar: {str(fehler).splitlines()[0][:80]}"
    try:
        lauf = run_bitcode(pack_bitcode(programm), max_steps=MAX_SCHRITTE)
    except Exception as fehler:  # noqa: BLE001
        return None, f"VM: {type(fehler).__name__}"
    ist = _ausgabe_zahlen(list(getattr(lauf, "output", []) or []))
    soll = [e for _, e in tests]
    if ist != soll:
        return None, "Ergebnis weicht ab"
    bereich = k["datei"].split("/", 1)[0]
    kopf = k["kopf"].splitlines()[0].strip()
    return Eintrag(name=f"{PRAEFIX}{bereich}_{k['funktion']}"[:64], titel=k["funktion"], bereich=bereich,
                   beschreibung=_erste_zeile(k["doc"], kopf),
                   quelle=quelle, tests=len(tests), datei=k["datei"]), "aufgenommen"


def _erste_zeile(doc: str, ersatz: str) -> str:
    for z in doc.splitlines():
        z = z.strip()
        if z and not z.startswith(">>>"):
            return z[:160]
    return ersatz


def bauen(wurzel: Path | None = None) -> dict[str, Any]:
    """Die Bibliothek aus allen Kandidaten bauen -- Einträge und Zählung der Gründe."""
    from .host import dienst_noetig

    kandidaten = dienst_noetig("code_aufgaben").kandidaten

    t0 = time.perf_counter()
    eintraege: list[Eintrag] = []
    gruende: dict[str, int] = {}
    namen: set[str] = set()
    for k in kandidaten(wurzel):
        e, grund = pruefen_eintrag(k)
        schluessel = grund.split(":")[0]
        gruende[schluessel] = gruende.get(schluessel, 0) + 1
        if e is not None and e.name not in namen:
            namen.add(e.name)
            eintraege.append(e)
    return {"eintraege": eintraege, "gruende": gruende, "kandidaten": sum(gruende.values()),
            "sekunden": round(time.perf_counter() - t0, 1)}


def quellstand(wurzel: Path | None = None) -> float:
    """Jüngste Änderung im Algorithmen-Paket -- ändert sich eine Funktion, wird die Bibliothek neu gebaut."""
    from .host import dienst_noetig

    _wurzel = dienst_noetig("code_aufgaben")._wurzel

    return max((d.stat().st_mtime for d in (wurzel or _wurzel()).rglob("*.py")), default=0.0)


def speichern(ergebnis: dict[str, Any], ablage: Path) -> Path:
    """Den Index als KIZ (Teil T) ablegen."""
    from .container import PART_TEXT, pack_container

    daten = {"fassung": FASSUNG, "quellstand": ergebnis.get("quellstand", quellstand()),
             "kandidaten": ergebnis["kandidaten"], "gruende": ergebnis["gruende"],
             "eintraege": [e.__dict__ for e in ergebnis["eintraege"]]}
    roh = json.dumps(daten, ensure_ascii=False).encode("utf-8")
    ablage.mkdir(parents=True, exist_ok=True)
    ziel = ablage / INDEX
    ziel.write_bytes(pack_container(PART_TEXT, FASSUNG, zlib.compress(roh, 9), klartext={
        "Titel": "KAIZEN-Bibliothek", "Zielplattform": "Studio, Reiter VCA (KAIZEN-BEISPIELE)",
        "Beschreibung": f"{len(ergebnis['eintraege'])} geprüfte Programme aus zenith.algorithmen"}))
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
    daten["eintraege"] = [Eintrag(**{**e, "eingaben": tuple(e.get("eingaben") or ())}) for e in daten["eintraege"]]
    with _sperre:
        _zwischen.update(stand=stand, daten=daten)
    return daten


#: Den Bau gibt es nur einmal zugleich: `bauen()` rechnet 1 bis 4 s auf einem Kern (AST-Lauf über das ganze Algorithmen-Paket). Ohne die
#: Sperre baute jeder gleichzeitige Aufruf (Studio öffnet VCA, Beispiele, Bibliothek, Chat) für sich, und der Kern stand 5 bis 9 s
#: (Spurenprotokoll 03./04. und 17.10.: GET /v1/kaizen/beispiele 3,1 bis 8,6 s, 14 Aufrufe).
_bau_sperre = threading.Lock()


def _veraltet(daten: dict[str, Any] | None) -> bool:
    return daten is None or daten.get("fassung") != FASSUNG or float(daten.get("quellstand") or 0) < quellstand()


def laden_oder_bauen(ablage: Path) -> dict[str, Any]:
    """Den Index lesen; fehlt er oder ist das Algorithmen-Paket neuer, jetzt bauen (1 bis 4 s) -- genau einmal, auch bei vielen
    gleichzeitigen Aufrufen: wer wartet, bekommt danach den fertigen Index, ohne ihn noch einmal zu bauen."""
    daten = laden(ablage)
    if _veraltet(daten):
        with _bau_sperre:
            daten = laden(ablage)   # ein anderer Aufruf hat inzwischen gebaut
            if _veraltet(daten):
                speichern(bauen(), ablage)
                daten = laden(ablage) or {"eintraege": []}
    return daten


def eintrag(name: str, ablage: Path) -> Eintrag:
    daten = laden(ablage) or {"eintraege": []}
    for e in daten["eintraege"]:
        if e.name == name:
            return e
    raise KeyError(f"{name} gibt es in der Bibliothek nicht")


__all__ = ["Eintrag", "INDEX", "PRAEFIX", "bauen", "eintrag", "laden", "laden_oder_bauen", "pruefen_eintrag",
           "quellstand", "speichern"]
