# SPDX-License-Identifier: Apache-2.0
"""Strukturiertes KAIZEN, Modus `sammlungen`: Folgen, Text und Typprüfungen über Listen im Heap -- ohne neue Befehle.

Owner 15.12.2026 17:1x: 'nach möglichkeit sämtliche nicht abbildbare funktionen etc gelöst bekommen. hauptursachen der
großteile beginnen'. Die Absenkung schreibt eine Quelle mit Folgen (`list`, `tuple`), Text (`str` als Folge von
Codepunkten), Typprüfungen (`isinstance`, `type`), Comprehensions und den Eingebauten darüber in die Teilmenge des Modus
`listen` um (`struktur`, Listen im Heap: Zeiger p, Länge in p-1). Was dort fehlt, kommt als Laufzeithilfe in derselben
Teilmenge dazu (`__kz_…`, nur was das Programm braucht). Es gibt keinen neuen Befehl: alles läuft über LOADI/STOREI,
Sprünge und Aufrufe.

**Typen** stehen zur Übersetzungszeit fest (sonst ist eine Folge nicht von einer Zahl zu unterscheiden): Annotationen der
Parameter, Literale, Aufrufstellen (ein Parameter ohne Annotation bekommt den Typ seiner Argumente) und Rückgaben bis zum
Fixpunkt; was übrig bleibt, ist eine ganze Zahl (wie bisher). Wechselt ein Name den Typ, wird mit Zeile abgelehnt
(`StrukturFehler`), nie geraten. `isinstance(x, T)` und `type(x) is T` werden aus dem Typ von x entschieden -- die
Beispiele übergeben ganze Zahlen, Listen und Texte, genau diese Typen sieht auch die Python-Referenz.

**Darstellung**: eine Folge (Liste, Tupel, Text) ist eine Liste im Heap; ein Text trägt Codepunkte, ein Zeichen ist ein
Text der Länge 1 (`s[i]`, `for c in s` legen je Zeichen eine Liste der Länge 1 an). Der Heap wächst nur (`struktur`,
Bereich LISTEN_BASIS bis LISTEN_ENDE); reicht er nicht, bricht das Programm ab -- wie jede Ausnahme.

**Ausgabe** einer Folge über `zahl(x)`: Länge, dann die Elemente (verschachtelt ebenso), getrennt durch Leerzeichen -- so
vergleicht die Bibliothek das Ergebnis mit der Python-Referenz (`wirt_bibliothek._erwartung`).
"""
from __future__ import annotations

import ast
import copy
import re
from typing import Any

from .struktur import StrukturFehler

INT, BOOL, FLOAT, TEXT = "int", "bool", "float", "str"
PRAEFIX = "__kz_"
#: Eingebaute, die die Absenkung kennt (alles andere bleibt dem Übersetzer überlassen)
_EINGEBAUT = {"len", "range", "abs", "min", "max", "sum", "any", "all", "sorted", "list", "tuple", "enumerate", "zip",
              "divmod", "pow", "bin", "hex", "oct", "repr", "format",
              "reversed", "isinstance", "type", "int", "bool", "float", "str", "chr", "ord", "round", "True", "False",
              "None", "math", "text", "zahl", "aus", "ein", "bitmuster", "gleitkomma_aus_bits"}
_TYPNAMEN = {"int", "bool", "float", "str", "list", "tuple"}

#: Formatangabe nach Pythons Mini-Sprache (format(), f-String) -- abgebildet für ganze Zahlen (Typ d, x, X, o, b oder keiner)
#: und Text (Typ s oder keiner); Gleitkomma-Typen, das Kennzeichen z und berechnete Angaben nicht
_FORMAT = re.compile(r"(?:(?P<fuell>.)?(?P<art>[<>=^]))?(?P<vz>[-+ ])?(?P<z>z)?(?P<alt>#)?(?P<null>0)?(?P<breite>\d+)?"
                     r"(?P<gruppe>[,_])?(?:\.(?P<gen>\d+))?(?P<typ>[bcdeEfFgGnosxX%])?", re.DOTALL)
FORMAT_BREITE_MAX = 256


def formatangabe_abbildbar(angabe: str) -> bool:
    """Ob eine feste Formatangabe für ganze Zahl oder Text abgebildet ist (ohne Typwissen: die Absenkung prüft genauer)."""
    m = _FORMAT.fullmatch(angabe)
    return angabe == "" or (m is not None and not m["z"] and m["typ"] in (None, "d", "x", "X", "o", "b", "s")
                            and int(m["breite"] or 0) <= FORMAT_BREITE_MAX)
#: Rahmenaufrufe des strukturierten KAIZEN, deren Text-Argument ein Literal bleibt
_TEXT_ROH = {"text", "schrift"}


# ------------------------------------------------------------------------------------------------------------- Typen

def ist_folge(t: Any) -> bool:
    return t == TEXT or (isinstance(t, tuple) and t[0] in ("list", "tuple", "tup"))


def element(t: Any, knoten: ast.AST | None = None) -> Any:
    """Der Typ eines Elements, wie Python ihn liefert (bei Text: wieder Text, ein Zeichen)."""
    if t == TEXT:
        return TEXT
    if isinstance(t, tuple) and t[0] in ("list", "tuple", "iter"):
        return t[1]
    if isinstance(t, tuple) and t[0] == "tup":
        e = None
        for x in t[1]:
            e = vereinen(e, x, knoten)
        return e
    raise StrukturFehler(knoten, f"{name(t)} ist keine Folge")


def form(t: Any, knoten: ast.AST | None = None) -> str:
    """Die Rohform für Laufzeithilfen: 'i' (eine Zelle mit einer Zahl) oder 'L' + Form der Zellen (Text: 'Li')."""
    if t in (INT, BOOL) or t is None:
        return "i"
    if t == TEXT:
        return "Li"
    if isinstance(t, tuple) and t[0] in ("list", "tuple"):
        return "L" + form(t[1], knoten)
    if isinstance(t, tuple) and t[0] == "tup":
        formen = {form(x, knoten) for x in t[1]}
        if len(formen) > 1:
            raise StrukturFehler(knoten, f"Tupel mit gemischten Elementen ({name(t)}) hier nicht abgebildet")
        return "L" + (formen.pop() if formen else "i")
    raise StrukturFehler(knoten, f"{name(t)}: keine Rohform (Gleitkomma in Folgen ist nicht abgebildet)")


def name(t: Any) -> str:
    if t is None:
        return "?"
    if isinstance(t, str):
        return t
    if t[0] == "tup":
        return "tuple[" + ", ".join(name(x) for x in t[1]) + "]"
    return f"{t[0]}[{name(t[1])}]"


def vereinen(a: Any, b: Any, knoten: ast.AST | None = None) -> Any:
    if a is None:
        return b
    if b is None or a == b:
        return a
    if {a, b} <= {INT, BOOL}:
        return INT
    if isinstance(a, tuple) and isinstance(b, tuple):
        if a[0] == b[0] and a[0] in ("list", "tuple", "iter"):
            return (a[0], vereinen(a[1], b[1], knoten))
        if a[0] == b[0] == "tup" and len(a[1]) == len(b[1]):
            return ("tup", tuple(vereinen(x, y, knoten) for x, y in zip(a[1], b[1])))
        if {a[0], b[0]} <= {"tup", "tuple"}:
            return ("tuple", vereinen(element(a, knoten), element(b, knoten), knoten))
    raise StrukturFehler(knoten, f"Typ wechselt: {name(a)} und {name(b)}")


def aus_annotation(a: ast.AST | None) -> Any:
    """Typ aus einer Annotation (wie die Beispiele ihn liefern: jede Folge als Parameter ist eine Python-Liste)."""
    if a is None:
        return None
    if isinstance(a, ast.Constant) and isinstance(a.value, str):   # Annotation als Zeichenkette ('list[int]')
        try:
            a = ast.parse(a.value, mode="eval").body
        except SyntaxError:
            return None
    basis = a.id if isinstance(a, ast.Name) else a.attr if isinstance(a, ast.Attribute) else None
    if isinstance(a, ast.Name) and basis in ("int", "bool"):
        return INT
    if isinstance(a, ast.Name) and basis == "float":
        return FLOAT
    if isinstance(a, ast.Name) and basis == "str":
        return TEXT
    if basis in _FOLGEN_NAMEN:
        return ("list", INT)
    if isinstance(a, ast.Subscript):
        b = a.value.id if isinstance(a.value, ast.Name) else a.value.attr if isinstance(a.value, ast.Attribute) else None
        innen = a.slice
        if b in ("tuple", "Tuple") and isinstance(innen, ast.Tuple) and len(innen.elts) == 2 \
                and isinstance(innen.elts[1], ast.Constant) and innen.elts[1].value is Ellipsis:
            innen = innen.elts[0]                                   # tuple[int, ...]: eine Folge beliebiger Länge
        elif b not in _FOLGEN_NAMEN or b in ("tuple", "Tuple") or isinstance(innen, ast.Tuple):
            return None
        e = aus_annotation(innen)
        return ("list", e) if e is not None else None
    return None


_FOLGEN_NAMEN = {"list", "List", "Sequence", "MutableSequence", "tuple", "Tuple"}


def annotation_von(t: Any) -> str | None:
    """Die kanonische Annotation eines Parametertyps für die KIZ-Form (None: ganze Zahl, keine Annotation nötig)."""
    if t in (None, INT, BOOL):
        return None
    if t == FLOAT:
        return "float"
    if t == TEXT:
        return "str"
    if isinstance(t, tuple) and t[0] == "list":
        innen = annotation_von(t[1]) or "int"
        return f"list[{innen}]"
    return None


# ------------------------------------------------------------------------------------------------- AST-Bausteine

def _n(name_: str) -> ast.Name:
    return ast.Name(id=name_, ctx=ast.Load())


def _z(wert: int) -> ast.expr:
    return ast.Constant(value=wert) if wert >= 0 else ast.UnaryOp(op=ast.USub(), operand=ast.Constant(value=-wert))


def _ruf(name_: str, *args: ast.expr) -> ast.Call:
    return ast.Call(func=_n(name_), args=list(args), keywords=[])


def _zuw(ziel: str, wert: ast.expr) -> ast.Assign:
    return ast.Assign(targets=[ast.Name(id=ziel, ctx=ast.Store())], value=wert)


def _vgl(links: ast.expr, op: ast.cmpop, rechts: ast.expr) -> ast.Compare:
    return ast.Compare(left=links, ops=[op], comparators=[rechts])


def _text_liste(s: str) -> ast.List:
    return ast.List(elts=[ast.Constant(value=ord(c)) for c in s], ctx=ast.Load())


# ------------------------------------------------------------------------------------- 1. Comprehensions heben

class _Heben(ast.NodeTransformer):
    """Comprehensions und Generatorausdrücke in eigene Funktionen heben -- frei gelesene lokale Namen werden Parameter.
    So bleiben Auswertungsreihenfolge und Kurzschluss (any/all) wie in Python, und die Laufvariablen leben in einem
    eigenen Rahmen (Python 3: sie sickern nicht in die umgebende Funktion)."""

    def __init__(self, modulnamen: set[str]) -> None:
        self.modulnamen = modulnamen
        self.neu: list[ast.FunctionDef] = []
        self.lokal: list[set[str]] = [set()]
        self.zaehler = 0

    def funktion(self, f: ast.FunctionDef) -> None:
        lokal = {a.arg for a in f.args.args + f.args.posonlyargs}
        globale: set[str] = set()
        for k in ast.walk(f):
            if isinstance(k, ast.Global):
                globale.update(k.names)
            if isinstance(k, ast.Name) and isinstance(k.ctx, ast.Store):
                lokal.add(k.id)
        self.lokal = [lokal - globale]
        f.body = [self.visit(s) for s in f.body]

    def _frei(self, knoten: ast.AST, gebunden: set[str]) -> list[str]:
        sichtbar = set().union(*self.lokal)
        frei: list[str] = []
        for k in ast.walk(knoten):
            if isinstance(k, ast.Name) and isinstance(k.ctx, ast.Load) and k.id not in gebunden and k.id not in frei \
                    and (k.id in sichtbar or (k.id not in self.modulnamen and k.id not in _EINGEBAUT)):
                frei.append(k.id)
        return frei

    @staticmethod
    def _gebunden(gens: list[ast.comprehension]) -> set[str]:
        return {n.id for g in gens for n in ast.walk(g.target) if isinstance(n, ast.Name)}

    def _heben(self, knoten: ast.AST, gens: list[ast.comprehension], innen: list[ast.stmt], vorne: list[ast.stmt],
               hinten: list[ast.stmt], art: str) -> ast.Call:
        for g in gens:
            if g.is_async:
                raise StrukturFehler(knoten, "async in Comprehensions nicht abgebildet")
        frei = self._frei(knoten, self._gebunden(gens))
        rumpf = innen
        for g in reversed(gens):
            for c in reversed(g.ifs):
                rumpf = [ast.If(test=c, body=rumpf, orelse=[])]
            rumpf = [ast.For(target=g.target, iter=g.iter, body=rumpf, orelse=[])]
        self.zaehler += 1
        fname = f"{PRAEFIX}{art}{self.zaehler}"
        f = ast.FunctionDef(name=fname, args=ast.arguments(posonlyargs=[], args=[ast.arg(arg=a) for a in frei],
                                                           vararg=None, kwonlyargs=[], kw_defaults=[], kwarg=None,
                                                           defaults=[]),
                            body=vorne + rumpf + hinten, decorator_list=[], returns=None, type_params=[])
        ast.copy_location(f, knoten)
        self.neu.append(f)
        self.modulnamen.add(fname)
        return ast.copy_location(_ruf(fname, *[_n(a) for a in frei]), knoten)

    def _liste(self, knoten: ast.ListComp | ast.GeneratorExp) -> ast.Call:
        r, n = f"{PRAEFIX}r", f"{PRAEFIX}n"
        innen = [ast.If(test=_vgl(_n(n), ast.Eq(), _ruf("len", _n(r))),
                        body=[_zuw(r, _ruf(f"{PRAEFIX}wachsen", _n(r)))], orelse=[]),
                 ast.Assign(targets=[ast.Subscript(value=_n(r), slice=_n(n), ctx=ast.Store())], value=knoten.elt),
                 _zuw(n, ast.BinOp(left=_n(n), op=ast.Add(), right=ast.Constant(value=1)))]
        vorne = [_zuw(r, _ruf(f"{PRAEFIX}neu", ast.Constant(value=4))), _zuw(n, ast.Constant(value=0))]
        hinten = [ast.Return(value=_ruf(f"{PRAEFIX}vorne", _n(r), _n(n)))]   # genau n Elemente (eine Kopie)
        return self._heben(knoten, knoten.generators, innen, vorne, hinten, "lc")

    def visit_ListComp(self, knoten: ast.ListComp) -> ast.AST:
        self.lokal.append(self._gebunden(knoten.generators))
        self.generic_visit(knoten)
        self.lokal.pop()
        return self._liste(knoten)

    def visit_SetComp(self, knoten: ast.SetComp) -> ast.AST:
        raise StrukturFehler(knoten, "Mengen-Comprehension nicht abgebildet")

    def visit_DictComp(self, knoten: ast.DictComp) -> ast.AST:
        raise StrukturFehler(knoten, "Wörterbuch-Comprehension nicht abgebildet")

    def visit_GeneratorExp(self, knoten: ast.GeneratorExp) -> ast.AST:
        raise StrukturFehler(knoten, "Generatorausdruck nur als einziges Argument von any/all/sum/min/max/sorted/list/tuple"
                                     " oder .join")

    def visit_Call(self, knoten: ast.Call) -> ast.AST:
        f = knoten.func.id if isinstance(knoten.func, ast.Name) else None
        if f in ("any", "all", "sum", "min", "max", "sorted", "list", "tuple") and knoten.args \
                and isinstance(knoten.args[0], ast.GeneratorExp) and len(knoten.args) == 1:
            g = knoten.args[0]
            self.lokal.append(self._gebunden(g.generators))
            g.elt = self.visit(g.elt)
            for gen in g.generators:
                gen.iter = self.visit(gen.iter)
                gen.ifs = [self.visit(c) for c in gen.ifs]
            self.lokal.pop()
            knoten.keywords = [self.visit(k) for k in knoten.keywords]
            if f == "any":
                return self._heben(g, g.generators, [ast.If(test=g.elt, body=[ast.Return(value=ast.Constant(value=True))],
                                                            orelse=[])], [], [ast.Return(value=ast.Constant(value=False))], "irgend")
            if f == "all":
                return self._heben(g, g.generators,
                                   [ast.If(test=ast.UnaryOp(op=ast.Not(), operand=g.elt),
                                           body=[ast.Return(value=ast.Constant(value=False))], orelse=[])],
                                   [], [ast.Return(value=ast.Constant(value=True))], "alle")
            if f == "sum" and not knoten.keywords:
                s = f"{PRAEFIX}s"
                return self._heben(g, g.generators, [_zuw(s, ast.BinOp(left=_n(s), op=ast.Add(), right=g.elt))],
                                   [_zuw(s, ast.Constant(value=0))], [ast.Return(value=_n(s))], "summe")
            liste = self._liste(g)
            return ast.copy_location(ast.Call(func=knoten.func, args=[liste], keywords=knoten.keywords), knoten)
        if isinstance(knoten.func, ast.Attribute) and knoten.func.attr == "join" and len(knoten.args) == 1 \
                and isinstance(knoten.args[0], ast.GeneratorExp) and not knoten.keywords:
            g = knoten.args[0]
            knoten.func = self.visit(knoten.func)   # der Trenner zuerst, wie Python
            self.lokal.append(self._gebunden(g.generators))
            g.elt = self.visit(g.elt)
            for gen in g.generators:
                gen.iter = self.visit(gen.iter)
                gen.ifs = [self.visit(c) for c in gen.ifs]
            self.lokal.pop()
            return ast.copy_location(ast.Call(func=knoten.func, args=[self._liste(g)], keywords=[]), knoten)
        return self.generic_visit(knoten)


# --------------------------------------------------------------------------------------------- 2. Typen bestimmen

class _Typen:
    """Typen aller Namen je Funktion ('' = Modulebene) und der Rückgaben -- Fixpunkt über Zuweisungen, Schleifen,
    Aufrufstellen und Rückgaben."""

    def __init__(self, baum: ast.Module) -> None:
        self.fdefs = {k.name: k for k in baum.body if isinstance(k, ast.FunctionDef)}
        self.oben = [k for k in baum.body if not isinstance(k, ast.FunctionDef)]
        self.namen: dict[str, dict[str, Any]] = {"": {}} | {n: {} for n in self.fdefs}
        self.rueck: dict[str, Any] = dict.fromkeys(self.fdefs)
        self.annotiert: dict[str, set[str]] = {n: set() for n in self.fdefs}
        self.lokal: dict[str, set[str]] = {}
        for n, f in self.fdefs.items():
            globale = {x for k in ast.walk(f) if isinstance(k, ast.Global) for x in k.names}
            lok = {a.arg for a in f.args.args + f.args.posonlyargs}
            lok |= {k.id for k in ast.walk(f) if isinstance(k, ast.Name) and isinstance(k.ctx, ast.Store)}
            self.lokal[n] = lok - globale
            for a in f.args.args + f.args.posonlyargs:
                t = aus_annotation(a.annotation)
                if t is not None:
                    self.namen[n][a.arg] = t
                    self.annotiert[n].add(a.arg)
        self.geaendert = False

    # -- Bereiche
    def bereich_von(self, b: str, name_: str) -> str:
        return b if b and name_ in self.lokal.get(b, set()) else ""

    def setzen(self, b: str, name_: str, t: Any, k: ast.AST | None) -> None:
        if t is None:
            return
        b = self.bereich_von(b, name_)
        alt = self.namen[b].get(name_)
        neu = vereinen(alt, t, k)
        if neu != alt:
            self.namen[b][name_] = neu
            self.geaendert = True

    def von(self, b: str, name_: str) -> Any:
        return self.namen[self.bereich_von(b, name_)].get(name_)

    # -- Fixpunkt
    def loesen(self) -> None:
        for _ in range(200):
            self.geaendert = False
            for s in self.oben:
                self._anweisung(s, "")
            for n, f in self.fdefs.items():
                for s in f.body:
                    self._anweisung(s, n)
            if not self.geaendert:
                break
        else:
            raise StrukturFehler(None, "Typen ohne Fixpunkt")
        for n, f in self.fdefs.items():   # was offen bleibt, ist eine ganze Zahl (wie bisher)
            for a in f.args.args + f.args.posonlyargs:
                self.namen[n].setdefault(a.arg, INT)
        # Gleitkomma in einer Folge: die Zellen des Heaps tragen ganze Zahlen, der Modus gleitkomma typisiert nur Namen
        for bereich, namen in self.namen.items():
            for name_, t in namen.items():
                if ist_folge(t) and _mit_gleitkomma(t):
                    raise StrukturFehler(self.fdefs.get(bereich), f"{name_}: {name(t)} -- Gleitkomma in Folgen nicht abgebildet")
        for n, t in self.rueck.items():
            if ist_folge(t) and _mit_gleitkomma(t):
                raise StrukturFehler(self.fdefs[n], f"Rückgabe {name(t)} -- Gleitkomma in Folgen nicht abgebildet")

    def _ziel(self, z: ast.expr, t: Any, b: str) -> None:
        if isinstance(z, ast.Name):
            self.setzen(b, z.id, t, z)
        elif isinstance(z, (ast.Tuple, ast.List)):
            if any(isinstance(e, ast.Starred) for e in z.elts):
                raise StrukturFehler(z, "*x beim Auspacken nicht abgebildet")
            if t is None:
                return
            if isinstance(t, tuple) and t[0] == "tup":
                if len(t[1]) != len(z.elts):
                    raise StrukturFehler(z, f"Auspacken: {len(z.elts)} Namen für {len(t[1])} Werte")
                for e, te in zip(z.elts, t[1]):
                    self._ziel(e, te, b)
            elif ist_folge(t):
                for e in z.elts:
                    self._ziel(e, element(t, z), b)
            else:
                raise StrukturFehler(z, f"Auspacken aus {name(t)}")
        elif isinstance(z, ast.Subscript):
            if isinstance(z.value, ast.Name):
                alt = self.von(b, z.value.id)
                if isinstance(alt, tuple) and alt[0] == "list" and t is not None and not isinstance(z.slice, ast.Slice):
                    self.setzen(b, z.value.id, ("list", t), z)
            self.typ(z.value, b)
            self.typ(z.slice, b)

    def _anweisung(self, s: ast.stmt, b: str) -> None:
        if isinstance(s, ast.Assign):
            t = self.typ(s.value, b)
            for z in s.targets:
                self._ziel(z, t, b)
        elif isinstance(s, ast.AnnAssign):
            t = aus_annotation(s.annotation)
            tw = self.typ(s.value, b) if s.value is not None else None
            self._ziel(s.target, t if t is not None else tw, b)
        elif isinstance(s, ast.AugAssign):
            if isinstance(s.target, ast.Name):
                t = self._binop(self.von(b, s.target.id), s.op, self.typ(s.value, b), s)
                self.setzen(b, s.target.id, t, s)
            else:
                self.typ(s.target, b)
                self.typ(s.value, b)
        elif isinstance(s, ast.For):
            self._ziel(s.target, self._iter_element(s.iter, b), b)
            for x in s.body + s.orelse:
                self._anweisung(x, b)
        elif isinstance(s, (ast.While, ast.If)):
            self.typ(s.test, b)
            for x in s.body + s.orelse:
                self._anweisung(x, b)
        elif isinstance(s, ast.Return):
            if b and s.value is not None:
                t = self.typ(s.value, b)
                if t is not None:
                    neu = vereinen(self.rueck[b], t, s)
                    if neu != self.rueck[b]:
                        self.rueck[b] = neu
                        self.geaendert = True
        elif isinstance(s, ast.Expr):
            self.typ(s.value, b)
        elif isinstance(s, ast.Assert):
            self.typ(s.test, b)
        elif isinstance(s, ast.Try):   # Modus ausnahmen (struktur): Körper, except, else und finally gehören zur Funktion
            for x in s.body + s.orelse + s.finalbody + [y for h in s.handlers for y in h.body]:
                self._anweisung(x, b)
        elif isinstance(s, ast.With):
            for x in s.body:
                self._anweisung(x, b)

    def _iter_element(self, it: ast.expr, b: str) -> Any:
        t = self.typ(it, b)
        if t is None:
            return None
        if isinstance(t, tuple) and t[0] == "iter":
            return t[1]
        if ist_folge(t):
            return element(t, it)
        raise StrukturFehler(it, f"Schleife über {name(t)}")

    # -- Ausdrücke
    def _binop(self, links: Any, op: ast.operator, rechts: Any, k: ast.AST) -> Any:
        if ist_folge(links) or ist_folge(rechts):
            if isinstance(op, ast.Add):
                if links is None or rechts is None:
                    return links or rechts
                if links == TEXT or rechts == TEXT:
                    if links != rechts:
                        raise StrukturFehler(k, f"{name(links)} + {name(rechts)}")
                    return TEXT
                if links[0] == "tup" and rechts[0] == "tup":
                    return ("tup", links[1] + rechts[1])
                if {links[0], rechts[0]} <= {"tup", "tuple"} or links[0] == rechts[0]:
                    return vereinen(links if links[0] != "tup" else ("tuple", element(links, k)),
                                    rechts if rechts[0] != "tup" else ("tuple", element(rechts, k)), k)
                raise StrukturFehler(k, f"{name(links)} + {name(rechts)}")
            if isinstance(op, ast.Mult):
                f, z = (links, rechts) if ist_folge(links) else (rechts, links)
                if z not in (INT, BOOL, None):
                    raise StrukturFehler(k, "Folge * keine ganze Zahl")
                return ("tuple", element(f, k)) if isinstance(f, tuple) and f[0] == "tup" else f
            raise StrukturFehler(k, f"Operator {type(op).__name__} mit einer Folge (etwa Text-Formatierung mit %)")
        if isinstance(op, ast.Div) or FLOAT in (links, rechts):
            return FLOAT
        if links is None and rechts is None:
            return None
        return INT

    def typ(self, e: ast.expr | None, b: str) -> Any:
        if e is None:
            return None
        if isinstance(e, ast.Constant):
            v = e.value
            if isinstance(v, bool):
                return BOOL
            if isinstance(v, int):
                return INT
            if isinstance(v, float):
                return FLOAT
            if isinstance(v, str):
                return TEXT
            return None
        if isinstance(e, ast.Name):
            if e.id in ("True", "False"):
                return BOOL
            return self.von(b, e.id)
        if isinstance(e, ast.List):
            el = None
            for x in e.elts:
                if isinstance(x, ast.Starred):
                    tx = self.typ(x.value, b)
                    if tx is not None:
                        el = vereinen(el, element(tx, x), x)
                else:
                    el = vereinen(el, self.typ(x, b), x)
            return ("list", el)
        if isinstance(e, ast.Tuple):
            if any(isinstance(x, ast.Starred) for x in e.elts):
                el = None
                for x in e.elts:
                    tx = self.typ(x.value if isinstance(x, ast.Starred) else x, b)
                    el = vereinen(el, element(tx, x) if isinstance(x, ast.Starred) and tx is not None else tx, x)
                return ("tuple", el)
            return ("tup", tuple(self.typ(x, b) for x in e.elts))
        if isinstance(e, ast.BinOp):
            return self._binop(self.typ(e.left, b), e.op, self.typ(e.right, b), e)
        if isinstance(e, ast.UnaryOp):
            t = self.typ(e.operand, b)
            if isinstance(e.op, ast.Not):
                return BOOL
            return INT if t == BOOL else t
        if isinstance(e, ast.BoolOp):
            ts = [self.typ(v, b) for v in e.values]
            if any(t is None for t in ts):
                return None
            if all(t == ts[0] for t in ts):
                return ts[0]
            if all(t in (INT, BOOL) for t in ts):
                return INT
            return ("bedingung",)
        if isinstance(e, ast.Compare):
            for x in [e.left, *e.comparators]:
                self.typ(x, b)
            return BOOL
        if isinstance(e, ast.IfExp):
            self.typ(e.test, b)
            return vereinen(self.typ(e.body, b), self.typ(e.orelse, b), e)
        if isinstance(e, ast.Subscript):
            v = self.typ(e.value, b)
            if isinstance(e.slice, ast.Slice):
                for x in (e.slice.lower, e.slice.upper, e.slice.step):
                    self.typ(x, b)
                if v is None:
                    return None
                if isinstance(v, tuple) and v[0] == "tup":
                    return ("tuple", element(v, e))
                if not ist_folge(v):
                    raise StrukturFehler(e, f"Teilbereich von {name(v)}")
                return v
            self.typ(e.slice, b)
            if v is None:
                return None
            if isinstance(v, tuple) and v[0] == "tup":
                i = _konstante(e.slice)
                if i is not None and -len(v[1]) <= i < len(v[1]):
                    return v[1][i]
                return element(v, e)
            if not ist_folge(v):
                raise StrukturFehler(e, f"Index auf {name(v)}")
            return element(v, e)
        if isinstance(e, ast.Call):
            return self._aufruf(e, b)
        if isinstance(e, ast.JoinedStr):
            for x in e.values:
                if isinstance(x, ast.FormattedValue):
                    self.typ(x.value, b)
            return TEXT
        if isinstance(e, ast.Attribute):
            if isinstance(e.value, ast.Name) and e.value.id == "math" and e.attr in ("pi", "e"):
                return FLOAT
            return None
        return None

    def _aufruf(self, e: ast.Call, b: str) -> Any:
        args = [self.typ(a.value if isinstance(a, ast.Starred) else a, b) for a in e.args]
        for k in e.keywords:
            self.typ(k.value, b)
        if isinstance(e.func, ast.Attribute):
            tr = self.typ(e.func.value, b)
            if isinstance(e.func.value, ast.Name) and e.func.value.id == "math":
                return INT if e.func.attr in ("floor", "ceil") or e.func.attr in MATHE_GANZ else FLOAT
            if isinstance(e.func.value, ast.Name):
                ziel_t = None
                if e.func.attr == "append" and len(args) == 1:
                    ziel_t = ("list", args[0])
                elif e.func.attr == "insert" and len(args) == 2:
                    ziel_t = ("list", args[1])
                elif e.func.attr == "extend" and len(args) == 1 and args[0] is not None and ist_folge(args[0]):
                    ziel_t = ("list", element(args[0], e))
                if ziel_t is not None and (tr is None or (isinstance(tr, tuple) and tr[0] == "list")):
                    self.setzen(b, e.func.value.id, ziel_t, e)
            if e.func.attr == "pop" and isinstance(tr, tuple) and tr[0] == "list":
                return tr[1]
            return _methode_typ(tr, e.func.attr)
        if not isinstance(e.func, ast.Name):
            return None
        f = e.func.id
        if f in self.fdefs and self.bereich_von(b, f) == "":
            ziel = self.fdefs[f]
            for p, t in zip(ziel.args.args, args):
                if p.arg not in self.annotiert[f]:
                    self.setzen(f, p.arg, t, e)
            return self.rueck[f]
        if f == f"{PRAEFIX}neu":
            return ("list", None)
        if f in (f"{PRAEFIX}wachsen", f"{PRAEFIX}vorne"):
            return args[0] if args else None
        if f in ("len", "ord", "round", "hash") or (f == "int" and args[:1] != [FLOAT]):
            return INT
        if f == "int":
            return INT
        if f in ("bool", "isinstance", "any", "all", "callable"):
            return BOOL
        if f == "float":
            return FLOAT
        if f in ("str", "chr", "repr", "bin", "hex", "oct", "format"):
            return TEXT
        if f == "divmod":
            return ("tup", (INT, INT))
        if f == "pow":
            return INT
        if f == "abs":
            return INT if args and args[0] == BOOL else (args[0] if args else None)
        if f == "sum":
            if not args or args[0] is None:
                return None
            el = _el_iter(args[0], e)
            return INT if el in (INT, BOOL, None) else el
        if f in ("min", "max"):
            if len(args) == 1:
                return None if args[0] is None else _el_iter(args[0], e)
            t = None
            for x in args:
                t = vereinen(t, x, e)
            return INT if t == BOOL else t
        if f in ("sorted", "list", "tuple"):
            if not args:
                return ("list" if f != "tuple" else "tuple", None)
            a = args[0]
            if a is None:
                return None
            el = a[1] if isinstance(a, tuple) and a[0] == "iter" else element(a, e)
            return ("tuple" if f == "tuple" else "list", el)
        if f == "range":
            return ("list", INT)     # außerhalb einer Schleife eine Liste (`__kz_bereich`), in der Schleife gezählt
        if f == "reversed":
            return None if not args or args[0] is None else ("iter", element(args[0], e))
        if f == "enumerate":
            return None if not args or args[0] is None else ("iter", ("tup", (INT, _el_iter(args[0], e))))
        if f == "zip":
            if any(a is None for a in args):
                return None
            return ("iter", ("tup", tuple(_el_iter(a, e) for a in args)))
        if f == "type":
            return ("typ", args[0] if args else None)
        return None


def _mit_gleitkomma(t: Any) -> bool:
    if t == FLOAT:
        return True
    if isinstance(t, tuple) and t[0] == "tup":
        return any(_mit_gleitkomma(x) for x in t[1])
    return isinstance(t, tuple) and len(t) > 1 and _mit_gleitkomma(t[1])


def _el_iter(t: Any, k: ast.AST) -> Any:
    return t[1] if isinstance(t, tuple) and t[0] == "iter" else element(t, k)


def _konstante(k: ast.expr) -> int | None:
    if isinstance(k, ast.Constant) and isinstance(k.value, int) and not isinstance(k.value, bool):
        return k.value
    if isinstance(k, ast.UnaryOp) and isinstance(k.op, ast.USub):
        w = _konstante(k.operand)
        return None if w is None else -w
    return None


# ------------------------------------------------------------------------------------------------- 3. Absenken

_TYP_VON_NAME = {"int": (INT,), "bool": (BOOL,), "float": (FLOAT,), "str": (TEXT,), "list": ("list",),
                 "tuple": ("tuple", "tup")}


def _art(t: Any) -> str:
    """Die Python-Klasse, die ein Wert dieses Typs zur Laufzeit hat."""
    if isinstance(t, tuple):
        return {"list": "list", "tuple": "tuple", "tup": "tuple"}.get(t[0], "?")
    return {INT: "int", BOOL: "bool", FLOAT: "float", TEXT: "str"}.get(t, "?")


def _isinstance(t: Any, klassen: list[str]) -> bool:
    art = _art(t)
    for k in klassen:
        if k == art or (k == "int" and art == "bool"):
            return True
    return False


class _Absenken:
    """Schreibt jede Funktion und die Modulebene in die Teilmenge des Modus `listen` um."""

    def __init__(self, typen: _Typen) -> None:
        self.typen = typen
        self.b = ""
        self.hilfen: set[str] = set()
        self.zaehler = 0
        self.wachsend: set[str] = set()
        self.nicht_wachsend: dict[str, str] = {}

    # -- Hilfsnamen und Typen
    def t(self, e: ast.expr) -> Any:
        return self.typen.typ(e, self.b)

    def tmp(self) -> str:
        self.zaehler += 1
        return f"{PRAEFIX}t{self.zaehler}"

    def hilfe(self, name_: str) -> str:
        self.hilfen.add(name_)
        return name_

    def ruf(self, name_: str, *args: ast.expr) -> ast.Call:
        return _ruf(self.hilfe(name_), *args)

    # -- Anweisungen
    def block(self, stmts: list[ast.stmt]) -> list[ast.stmt]:
        aus: list[ast.stmt] = []
        for s in stmts:
            aus.extend(self.anweisung(s))
        return aus

    def anweisung(self, s: ast.stmt) -> list[ast.stmt]:
        mu = self.mutation(s)
        if mu is not None:
            return self.mutieren(s, *mu)
        gehoben = self.pop_heben(s)
        if gehoben is not None:
            return gehoben
        if isinstance(s, (ast.Assign, ast.AnnAssign)) and s.value is not None:
            z = s.targets[0] if isinstance(s, ast.Assign) and len(s.targets) == 1 else getattr(s, "target", None)
            if self.ist_wachsend(z):
                zl = _n(z.id)   # type: ignore[union-attr]
                return [ast.copy_location(_zuw(z.id, self.wert(s.value)), s),   # type: ignore[union-attr]
                        ast.copy_location(_zuw(self.nname(z.id), _ruf("len", zl)), s)]   # type: ignore[union-attr]
        if isinstance(s, ast.AugAssign) and self.ist_wachsend(s.target):
            if not isinstance(s.op, ast.Add):
                raise StrukturFehler(s, "*= auf einer Liste nicht abgebildet")
            return [ast.copy_location(a, s) for a in self.erweitern(s.target.id, s.value, s)]   # type: ignore[union-attr]
        if isinstance(s, ast.Expr):
            if isinstance(s.value, ast.Constant) and isinstance(s.value.value, str):
                return []
            return [ast.copy_location(ast.Expr(value=self.wert(s.value)), s)]
        if isinstance(s, ast.Assign):
            if len(s.targets) != 1:
                raise StrukturFehler(s, "nur ein Ziel je Zuweisung")
            z = s.targets[0]
            if isinstance(z, (ast.Tuple, ast.List)):
                if isinstance(s.value, (ast.Tuple, ast.List)) and len(s.value.elts) == len(z.elts) \
                        and not any(isinstance(x, ast.Starred) for x in s.value.elts):
                    werte = [self.wert(x) for x in s.value.elts]
                    ziele = [self.ziel(x) for x in z.elts]
                    if all(isinstance(x, ast.Name) for x in z.elts):
                        return [ast.copy_location(ast.Assign(targets=[ast.Tuple(elts=ziele, ctx=ast.Store())],
                                                             value=ast.Tuple(elts=werte, ctx=ast.Load())), s)]
                    namen = [self.tmp() for _ in werte]
                    return [_zuw(n, w) for n, w in zip(namen, werte)] + \
                        [ast.Assign(targets=[zz], value=_n(n)) for zz, n in zip(ziele, namen)]
                tmp = self.tmp()
                return [ast.copy_location(_zuw(tmp, self.wert(s.value)), s)] + self.auspacken(z, tmp, self.t(s.value), s)
            if isinstance(z, ast.Subscript):
                vt = self.t(z.value)
                if vt == TEXT or (isinstance(vt, tuple) and vt[0] in ("tuple", "tup")):
                    raise StrukturFehler(z, f"{name(vt)} ist unveränderlich")
                if isinstance(z.slice, ast.Slice):
                    raise StrukturFehler(z, "Zuweisung an einen Teilbereich nicht abgebildet")
            wert = self.wert(s.value)
            if self.b == "" and ist_folge(self.t(s.value)):
                wert = self.ruf(f"{PRAEFIX}wert", wert)   # Modulebene: eine Liste im Heap, kein Feld
            return [ast.copy_location(ast.Assign(targets=[self.ziel(z)], value=wert), s)]
        if isinstance(s, ast.AnnAssign):
            if s.value is None:
                return []
            return self.anweisung(ast.copy_location(ast.Assign(targets=[s.target], value=s.value), s))
        if isinstance(s, ast.AugAssign):
            tz = self.t(s.target)
            if ist_folge(tz):
                if _art(tz) == "list":
                    # Python ändert die Liste an Ort und Stelle (jeder andere Name darauf sieht es) -- die Liste im Heap
                    # wächst nicht; abgelehnt statt still anders gerechnet
                    raise StrukturFehler(s, "+=/*= auf einer Liste (ändert sie an Ort und Stelle) nicht abgebildet"
                                         + (f" -- {self.nicht_wachsend[s.target.id]}" if isinstance(s.target, ast.Name)
                                            and s.target.id in self.nicht_wachsend else ""))
                lesen = copy.deepcopy(s.target)
                for k in ast.walk(lesen):
                    if hasattr(k, "ctx"):
                        k.ctx = ast.Load()
                neu = ast.BinOp(left=lesen, op=s.op, right=s.value)
                return self.anweisung(ast.copy_location(ast.Assign(targets=[s.target], value=neu), s))
            return [ast.copy_location(ast.AugAssign(target=self.ziel(s.target), op=s.op, value=self.wert(s.value)), s)]
        if isinstance(s, ast.If):
            return [ast.copy_location(ast.If(test=self.wahr(s.test), body=self.block(s.body) or [ast.Pass()],
                                             orelse=self.block(s.orelse)), s)]
        if isinstance(s, ast.While):
            if s.orelse:
                raise StrukturFehler(s, "while … else nicht erlaubt")
            return [ast.copy_location(ast.While(test=self.wahr(s.test), body=self.block(s.body) or [ast.Pass()],
                                                orelse=[]), s)]
        if isinstance(s, ast.For):
            return self.schleife(s)
        if isinstance(s, ast.Return):
            if s.value is None:
                return [s]
            return [ast.copy_location(ast.Return(value=self.wert(s.value)), s)]
        if isinstance(s, ast.Assert):
            return [ast.copy_location(ast.Assert(test=self.wahr(s.test), msg=None), s)]
        if isinstance(s, (ast.Raise, ast.Pass, ast.Break, ast.Continue, ast.Global)):
            return [s]
        if isinstance(s, ast.Try):
            # Modus ausnahmen (Owner 22.12.2026 22:2x): ob die Form abbildbar ist, entscheidet `struktur` (ausnahmen=True);
            # ohne ihn lehnt der Übersetzer ein try weiter ab
            handler = [ast.copy_location(ast.ExceptHandler(type=h.type, name=h.name, body=self.block(h.body) or [ast.Pass()]), h)
                       for h in s.handlers]
            return [ast.copy_location(ast.Try(body=self.block(s.body) or [ast.Pass()], handlers=handler,
                                              orelse=self.block(s.orelse), finalbody=self.block(s.finalbody)), s)]
        if isinstance(s, ast.With):
            return [ast.copy_location(ast.With(items=s.items, body=self.block(s.body) or [ast.Pass()]), s)]
        if isinstance(s, ast.Import) and all(n.name == "math" and n.asname is None for n in s.names):
            return [s]
        raise StrukturFehler(s, f"Anweisung {type(s).__name__} nicht erlaubt")

    def ziel(self, z: ast.expr) -> ast.expr:
        if isinstance(z, ast.Name):
            return z
        if isinstance(z, ast.Subscript) and self.ist_wachsend(z.value) and not isinstance(z.slice, ast.Slice):
            idx = self.ruf(f"{PRAEFIX}idx", self.wert(z.slice), _n(self.nname(z.value.id)))   # type: ignore[union-attr]
            return ast.copy_location(ast.Subscript(value=_n(z.value.id), slice=idx, ctx=ast.Store()), z)   # type: ignore
        if isinstance(z, ast.Subscript):
            return ast.copy_location(ast.Subscript(value=self.wert(z.value), slice=self.wert(z.slice), ctx=ast.Store()), z)
        raise StrukturFehler(z, "Ziel nicht erlaubt")

    def element_zugriff(self, folge_name: str, index: ast.expr, t: Any) -> ast.expr:
        if t == TEXT:
            return self.ruf(f"{PRAEFIX}zeichen", _n(folge_name), index)
        return ast.Subscript(value=_n(folge_name), slice=index, ctx=ast.Load())

    def auspacken(self, z: ast.expr, quelle: str, t: Any, k: ast.AST) -> list[ast.stmt]:
        if isinstance(z, ast.Name):
            return [_zuw(z.id, _n(quelle))]
        if not isinstance(z, (ast.Tuple, ast.List)):
            raise StrukturFehler(z, "Ziel nicht erlaubt")
        n = len(z.elts)
        aus: list[ast.stmt] = [ast.If(test=_vgl(_ruf("len", _n(quelle)), ast.NotEq(), ast.Constant(value=n)),
                                      body=[ast.Raise(exc=_n("ValueError"), cause=None)], orelse=[])]
        for i, e in enumerate(z.elts):
            te = t[1][i] if isinstance(t, tuple) and t[0] == "tup" else element(t, k)
            zugriff = self.element_zugriff(quelle, ast.Constant(value=i), t)
            if isinstance(e, ast.Name):
                aus.append(_zuw(e.id, zugriff))
            else:
                tmp = self.tmp()
                aus.append(_zuw(tmp, zugriff))
                aus.extend(self.auspacken(e, tmp, te, k))
        return aus

    def schleife(self, s: ast.For) -> list[ast.stmt]:
        if s.orelse:
            raise StrukturFehler(s, "for … else nicht erlaubt")
        it = s.iter
        f = it.func.id if isinstance(it, ast.Call) and isinstance(it.func, ast.Name) else None
        rumpf = self.block(s.body)
        if f == "range" and isinstance(s.target, ast.Name):
            return [ast.copy_location(ast.For(target=s.target, iter=ast.Call(func=it.func, args=[self.wert(a) for a in it.args],
                                                                             keywords=[]), body=rumpf or [ast.Pass()], orelse=[]), s)]
        if self.ist_wachsend(it):
            return self.schleife_wachsend(s)
        if f in ("enumerate", "zip", "reversed") and isinstance(it, ast.Call):
            for a in it.args:
                if self.ist_wachsend(a) and _veraendert(s.body, a.id):   # type: ignore[union-attr]
                    raise StrukturFehler(it, f"{f}() über eine Liste, die in der Schleife wächst, nicht abgebildet")
        i = self.tmp()
        vorne: list[ast.stmt] = []
        if f == "enumerate":
            if len(it.args) not in (1, 2) or it.keywords:
                raise StrukturFehler(it, "enumerate(folge[, start])")
            q = self.tmp()
            tq = self.t(it.args[0])
            vorne.append(_zuw(q, self.wert(it.args[0])))
            grenze = _ruf("len", _n(q))
            start: ast.expr = ast.Constant(value=0)
            if len(it.args) == 2:                       # einmal ausgewertet, wie in Python
                st = self.tmp()
                vorne.append(_zuw(st, self.wert(it.args[1])))
                start = _n(st)
            wert = ast.List(elts=[ast.BinOp(left=_n(i), op=ast.Add(), right=start), self.element_zugriff(q, _n(i), tq)],
                            ctx=ast.Load())
            el_t = ("tup", (INT, element(tq, it)))
            bereich = ast.Call(func=_n("range"), args=[grenze], keywords=[])
        elif f == "zip":
            if not it.args or it.keywords:
                raise StrukturFehler(it, "zip(folge, …) ohne Schlüsselwörter")
            qs, ts = [], []
            for a in it.args:
                q = self.tmp()
                vorne.append(_zuw(q, self.wert(a)))
                qs.append(q)
                ts.append(self.t(a))
            grenze: ast.expr = _ruf("len", _n(qs[0]))
            for q in qs[1:]:
                grenze = _ruf("min", grenze, _ruf("len", _n(q)))
            wert = ast.List(elts=[self.element_zugriff(q, _n(i), tq) for q, tq in zip(qs, ts)], ctx=ast.Load())
            el_t = ("tup", tuple(element(tq, it) for tq in ts))
            bereich = ast.Call(func=_n("range"), args=[grenze], keywords=[])
        elif f == "reversed":
            if len(it.args) != 1:
                raise StrukturFehler(it, "reversed(folge)")
            q = self.tmp()
            tq = self.t(it.args[0])
            vorne.append(_zuw(q, self.wert(it.args[0])))
            wert = self.element_zugriff(q, _n(i), tq)
            el_t = element(tq, it)
            bereich = ast.Call(func=_n("range"), args=[ast.BinOp(left=_ruf("len", _n(q)), op=ast.Sub(), right=ast.Constant(value=1)),
                                                       _z(-1), _z(-1)], keywords=[])
        else:
            tq = self.t(it)
            if not ist_folge(tq):
                raise StrukturFehler(it, f"Schleife über {name(tq)} nicht abgebildet")
            q = self.tmp()
            vorne.append(_zuw(q, self.wert(it)))
            wert = self.element_zugriff(q, _n(i), tq)
            el_t = element(tq, it)
            bereich = ast.Call(func=_n("range"), args=[_ruf("len", _n(q))], keywords=[])
        if isinstance(s.target, ast.Name):
            kopf = [_zuw(s.target.id, wert)]
        elif isinstance(s.target, (ast.Tuple, ast.List)) and isinstance(wert, ast.List) \
                and len(s.target.elts) == len(wert.elts) and all(isinstance(z, ast.Name) for z in s.target.elts):
            kopf = [_zuw(z.id, x) for z, x in zip(s.target.elts, wert.elts)]   # for i, x in enumerate(…): ohne Zwischenliste
        else:
            tmp = self.tmp()
            kopf = [_zuw(tmp, wert)] + self.auspacken(s.target, tmp, el_t, s)
        schleife = ast.For(target=ast.Name(id=i, ctx=ast.Store()), iter=bereich, body=kopf + rumpf, orelse=[])
        return [ast.copy_location(x, s) for x in vorne] + [ast.copy_location(schleife, s)]

    # -- Bedingungen
    def wahr(self, e: ast.expr) -> ast.expr:
        """Der Ausdruck als Wahrheitswert (Bedingung): eine Folge ist wahr, wenn sie nicht leer ist."""
        if isinstance(e, ast.BoolOp):
            return ast.copy_location(ast.BoolOp(op=e.op, values=[self.wahr(v) for v in e.values]), e)
        if isinstance(e, ast.UnaryOp) and isinstance(e.op, ast.Not):
            return ast.copy_location(ast.UnaryOp(op=ast.Not(), operand=self.wahr(e.operand)), e)
        if self.ist_wachsend(e):
            return ast.copy_location(_vgl(_n(self.nname(e.id)), ast.NotEq(), ast.Constant(value=0)), e)   # type: ignore
        t = self.t(e)
        if ist_folge(t):
            return ast.copy_location(_vgl(_ruf("len", self.wert(e)), ast.NotEq(), ast.Constant(value=0)), e)
        return self.wert(e)

    # -- Ausdrücke
    def wert(self, e: ast.expr) -> ast.expr:
        if isinstance(e, ast.Constant):
            if isinstance(e.value, str):
                return ast.copy_location(_text_liste(e.value), e)
            if e.value is None or isinstance(e.value, (bytes, complex)):
                raise StrukturFehler(e, f"{type(e.value).__name__} nicht abgebildet")
            return e
        if isinstance(e, ast.Name):
            if e.id in self.wachsend:   # jede andere Lesestelle: eine Kopie genau der Länge
                return ast.copy_location(self.ruf(f"{PRAEFIX}vorne", _n(e.id), _n(self.nname(e.id))), e)
            return e
        if isinstance(e, ast.Subscript) and self.ist_wachsend(e.value) and not isinstance(e.slice, ast.Slice):
            idx = self.ruf(f"{PRAEFIX}idx", self.wert(e.slice), _n(self.nname(e.value.id)))   # type: ignore[union-attr]
            return ast.copy_location(ast.Subscript(value=_n(e.value.id), slice=idx, ctx=ast.Load()), e)   # type: ignore
        if isinstance(e, ast.Tuple) or (isinstance(e, ast.List) and any(isinstance(x, ast.Starred) for x in e.elts)):
            return self.folge_literal(e)
        if isinstance(e, ast.List):
            return ast.copy_location(ast.List(elts=[self.wert(x) for x in e.elts], ctx=ast.Load()), e)
        if isinstance(e, ast.BinOp):
            tl, tr = self.t(e.left), self.t(e.right)
            if ist_folge(tl) or ist_folge(tr):
                links, rechts = self.wert(e.left), self.wert(e.right)
                if isinstance(e.op, ast.Add):
                    return ast.copy_location(self.ruf(f"{PRAEFIX}plus", links, rechts), e)
                if isinstance(e.op, ast.Mult):
                    if isinstance(e.left, ast.List) and len(e.left.elts) == 1 and not ist_folge(tr):
                        return ast.copy_location(ast.BinOp(left=links, op=e.op, right=rechts), e)   # [e] * n
                    f_, z_ = (links, rechts) if ist_folge(tl) else (rechts, links)
                    return ast.copy_location(self.ruf(f"{PRAEFIX}mal", f_, z_), e)
                raise StrukturFehler(e, "Operator mit einer Folge nicht abgebildet")
            return ast.copy_location(ast.BinOp(left=self.wert(e.left), op=e.op, right=self.wert(e.right)), e)
        if isinstance(e, ast.UnaryOp):
            if isinstance(e.op, ast.Not):
                return ast.copy_location(ast.UnaryOp(op=ast.Not(), operand=self.wahr(e.operand)), e)
            return ast.copy_location(ast.UnaryOp(op=e.op, operand=self.wert(e.operand)), e)
        if isinstance(e, ast.BoolOp):
            t = self.t(e)
            if t == ("bedingung",) or ist_folge(t):
                raise StrukturFehler(e, "and/or mit Folgen nur als Bedingung (if, while, not)")
            return ast.copy_location(ast.BoolOp(op=e.op, values=[self.wert(v) for v in e.values]), e)
        if isinstance(e, ast.IfExp):
            return ast.copy_location(ast.IfExp(test=self.wahr(e.test), body=self.wert(e.body), orelse=self.wert(e.orelse)), e)
        if isinstance(e, ast.Compare):
            return self.vergleich(e)
        if isinstance(e, ast.Subscript):
            tv = self.t(e.value)
            if isinstance(e.slice, ast.Slice):
                sl = e.slice
                null = ast.Constant(value=0)
                args = [self.wert(e.value), self.wert(sl.lower) if sl.lower else null,
                        self.wert(sl.upper) if sl.upper else null, self.wert(sl.step) if sl.step else ast.Constant(value=1),
                        ast.Constant(value=1 if sl.lower else 0), ast.Constant(value=1 if sl.upper else 0)]
                return ast.copy_location(self.ruf(f"{PRAEFIX}teil", *args), e)
            if tv == TEXT:
                return ast.copy_location(self.ruf(f"{PRAEFIX}zeichen", self.wert(e.value), self.wert(e.slice)), e)
            return ast.copy_location(ast.Subscript(value=self.wert(e.value), slice=self.wert(e.slice), ctx=ast.Load()), e)
        if isinstance(e, ast.Call):
            return self.aufruf(e)
        if isinstance(e, ast.JoinedStr):
            return self.fstring(e)
        if isinstance(e, ast.Attribute):
            if isinstance(e.value, ast.Name) and e.value.id == "math":
                return e
            raise StrukturFehler(e, f"Attribut .{e.attr} nicht abgebildet")
        raise StrukturFehler(e, f"Ausdruck {type(e).__name__} nicht abgebildet")

    def folge_literal(self, e: ast.Tuple | ast.List) -> ast.expr:
        """Tupel und Listen mit *x: Stücke zusammenfügen (ein Tupel ist eine Liste im Heap)."""
        stuecke: list[ast.expr] = []
        laufend: list[ast.expr] = []
        for x in e.elts:
            if isinstance(x, ast.Starred):
                if laufend:
                    stuecke.append(ast.List(elts=laufend, ctx=ast.Load()))
                    laufend = []
                tx = self.t(x.value)
                v = self.wert(x.value)
                stuecke.append(self.ruf(f"{PRAEFIX}zeichenliste", v) if tx == TEXT else v)
            else:
                laufend.append(self.wert(x))
        if laufend or not stuecke:
            stuecke.append(ast.List(elts=laufend, ctx=ast.Load()))
        aus = stuecke[0]
        if len(stuecke) == 1 and not isinstance(aus, ast.List):
            aus = self.ruf(f"{PRAEFIX}kopie", aus)
        for s in stuecke[1:]:
            aus = self.ruf(f"{PRAEFIX}plus", aus, s)
        return ast.copy_location(aus, e)

    def vergleich(self, e: ast.Compare) -> ast.expr:
        teile = [e.left, *e.comparators]
        typen = [self.t(x) for x in teile]
        # type(x) is/== T
        if len(e.ops) == 1 and isinstance(e.left, ast.Call) and isinstance(e.left.func, ast.Name) \
                and e.left.func.id == "type" and len(e.left.args) == 1 and isinstance(e.ops[0], (ast.Is, ast.IsNot, ast.Eq, ast.NotEq)):
            rechts = e.comparators[0]
            if not (isinstance(rechts, ast.Name) and rechts.id in _TYPNAMEN):
                raise StrukturFehler(e, "type(x) nur gegen int, bool, float, str, list, tuple")
            gleich = _art(self.t(e.left.args[0])) == rechts.id
            if isinstance(e.ops[0], (ast.IsNot, ast.NotEq)):
                gleich = not gleich
            return ast.copy_location(self.ruf(f"{PRAEFIX}konst", self.wert(e.left.args[0]), ast.Constant(value=int(gleich))), e)
        if not any(ist_folge(t) for t in typen) and not any(isinstance(o, (ast.In, ast.NotIn)) for o in e.ops):
            if any(isinstance(o, (ast.Is, ast.IsNot)) for o in e.ops):
                raise StrukturFehler(e, "is/is not nicht abgebildet")
            return ast.copy_location(ast.Compare(left=self.wert(e.left), ops=e.ops,
                                                 comparators=[self.wert(x) for x in e.comparators]), e)
        if len(e.ops) != 1:
            # a <= b <= c mit Folgen: paarweise mit `and` -- nur wenn die inneren Glieder rein sind (Name, Konstante)
            if not all(isinstance(x, (ast.Name, ast.Constant)) for x in teile[1:-1]):
                raise StrukturFehler(e, "verkettete Vergleiche mit Folgen nur über Namen oder Konstanten")
            paare = [ast.copy_location(ast.Compare(left=x, ops=[o], comparators=[y]), e)
                     for x, o, y in zip(teile, e.ops, teile[1:])]
            return ast.copy_location(ast.BoolOp(op=ast.And(), values=[self.vergleich(c) for c in paare]), e)
        op = e.ops[0]
        a, b = teile
        ta, tb = typen
        if ta == tb == TEXT and isinstance(op, (ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE)):
            # s[i] == 'a': ein Zeichen gegen ein Zeichen -- die Codepunkte direkt, ohne Zwischenliste
            def roh(x: ast.expr) -> ast.expr | None:
                if isinstance(x, ast.Constant) and isinstance(x.value, str) and len(x.value) == 1:
                    return ast.Constant(value=ord(x.value))
                if isinstance(x, ast.Subscript) and not isinstance(x.slice, ast.Slice) and self.t(x.value) == TEXT:
                    return ast.Subscript(value=self.wert(x.value), slice=self.wert(x.slice), ctx=ast.Load())
                return None
            ra, rb = roh(a), roh(b)
            if ra is not None and rb is not None:
                return ast.copy_location(ast.Compare(left=ra, ops=[op], comparators=[rb]), e)
        wa, wb = self.wert(a), self.wert(b)
        if isinstance(op, (ast.In, ast.NotIn)):
            if not ist_folge(tb):
                raise StrukturFehler(e, f"in über {name(tb)} nicht abgebildet")
            if tb == TEXT:
                if ta != TEXT:
                    return ast.copy_location(self.ruf(f"{PRAEFIX}fehler", wa, wb), e)   # TypeError wie Python
                r: ast.expr = self.ruf(f"{PRAEFIX}teiltext", wa, wb)
            else:
                el = element(tb, e)
                if _art(ta) != _art(el) and not ({_art(ta), _art(el)} <= {"int", "bool"}):
                    r = self.ruf(f"{PRAEFIX}konst", self.ruf(f"{PRAEFIX}konst", wa, wb), ast.Constant(value=0))
                else:
                    r = self.ruf(f"{PRAEFIX}in_{form(el, e)}", wa, wb)
            if isinstance(op, ast.NotIn):
                r = ast.UnaryOp(op=ast.Not(), operand=r)
            return ast.copy_location(r, e)
        if isinstance(op, (ast.Is, ast.IsNot)):
            raise StrukturFehler(e, "is/is not mit Folgen nicht abgebildet")
        gleich_art = _art(ta) == _art(tb) and ist_folge(ta) and ist_folge(tb)
        if not gleich_art:
            if isinstance(op, (ast.Eq, ast.NotEq)):
                return ast.copy_location(self.ruf(f"{PRAEFIX}konst", self.ruf(f"{PRAEFIX}konst", wa, wb),
                                                  ast.Constant(value=int(isinstance(op, ast.NotEq)))), e)
            return ast.copy_location(self.ruf(f"{PRAEFIX}fehler", wa, wb), e)
        fa, fb = form(ta, e), form(tb, e)
        if fa != fb:
            raise StrukturFehler(e, f"Vergleich {name(ta)} mit {name(tb)} nicht abgebildet")
        vgl = self.ruf(f"{PRAEFIX}vgl_{fa}", wa, wb)
        return ast.copy_location(ast.Compare(left=vgl, ops=[op], comparators=[ast.Constant(value=0)]), e)

    def aufruf(self, e: ast.Call) -> ast.expr:
        if isinstance(e.func, ast.Attribute):
            if isinstance(e.func.value, ast.Name) and e.func.value.id == "math" and e.func.attr in MATHE_GANZ:
                return self.mathe_ganz(e)
            if isinstance(e.func.value, ast.Name) and e.func.value.id == "math":
                return ast.copy_location(ast.Call(func=e.func, args=[self.wert(a) for a in e.args], keywords=[]), e)
            return self.methode(e)
        if not isinstance(e.func, ast.Name):
            raise StrukturFehler(e, "nur einfache Funktionsnamen")
        f = e.func.id
        if any(isinstance(a, ast.Starred) for a in e.args):
            raise StrukturFehler(e, "*args im Aufruf nicht abgebildet")
        lokal = self.typen.bereich_von(self.b, f) != ""
        if f in _TEXT_ROH and not lokal:
            return e
        if f in self.typen.fdefs and not lokal:
            if e.keywords:
                raise StrukturFehler(e, "Schlüsselwort-Argumente nicht abgebildet")
            return ast.copy_location(ast.Call(func=e.func, args=[self.wert(a) for a in e.args], keywords=[]), e)
        if lokal:
            raise StrukturFehler(e, f"{f} ist ein lokaler Name, kein Aufruf")
        kw = {k.arg: k.value for k in e.keywords}
        args = e.args
        ts = [self.t(a) for a in args]
        w = [self.wert(a) for a in args]

        def neu(x: ast.expr) -> ast.expr:
            return ast.copy_location(x, e)

        if f.startswith(PRAEFIX):            # Laufzeithilfe aus dem Heben (__kz_neu, __kz_wachsen, __kz_vorne)
            return neu(self.ruf(f, *w))
        if f == "len" and len(args) == 1 and not kw and self.ist_wachsend(args[0]):
            return neu(_n(self.nname(args[0].id)))   # type: ignore[union-attr]
        if f == "len":
            if len(args) != 1 or kw or not ist_folge(ts[0]):
                raise StrukturFehler(e, f"len über {name(ts[0]) if ts else '?'} nicht abgebildet")
            return neu(_ruf("len", *w))

        if f == "zahl" and len(args) == 1 and ist_folge(ts[0]):
            return neu(self.ruf(f"{PRAEFIX}zeige_{form(ts[0], e)}", w[0]))
        if f == "isinstance":
            if len(args) != 2:
                raise StrukturFehler(e, "isinstance(x, typ)")
            klassen_k = args[1].elts if isinstance(args[1], ast.Tuple) else [args[1]]
            if not all(isinstance(k, ast.Name) and k.id in _TYPNAMEN for k in klassen_k):
                raise StrukturFehler(e, "isinstance nur gegen int, bool, float, str, list, tuple")
            ja = _isinstance(ts[0], [k.id for k in klassen_k])   # type: ignore[union-attr]
            return neu(self.ruf(f"{PRAEFIX}konst", w[0], ast.Constant(value=int(ja))))
        if f == "type":
            raise StrukturFehler(e, "type(x) nur im Vergleich mit is/== gegen einen Typnamen")
        if f == "range":
            if kw or not 1 <= len(args) <= 3:
                raise StrukturFehler(e, "range(a[, b[, schritt]])")
            ra = list(w)
            if len(ra) == 1:
                ra = [ast.Constant(value=0), ra[0]]
            if len(ra) == 2:
                ra.append(ast.Constant(value=1))
            return neu(self.ruf(f"{PRAEFIX}bereich", *ra))
        if f in ("enumerate", "zip", "reversed"):
            raise StrukturFehler(e, f"{f}(…) nur als Schleife")
        if f == "sum":
            if kw or len(args) not in (1, 2) or not ist_folge(ts[0]):
                raise StrukturFehler(e, "sum(folge[, start])")
            if form(element(ts[0], e), e) != "i":
                raise StrukturFehler(e, "sum über Folgen von Folgen nicht abgebildet")
            r: ast.expr = self.ruf(f"{PRAEFIX}summe", w[0])
            return neu(ast.BinOp(left=w[1], op=ast.Add(), right=r) if len(args) == 2 else r)
        if f in ("any", "all"):
            if len(args) != 1 or kw:
                raise StrukturFehler(e, f"{f}(folge)")
            if ts[0] == TEXT:
                return neu(_vgl(_ruf("len", w[0]), ast.NotEq(), ast.Constant(value=0)) if f == "any"
                           else self.ruf(f"{PRAEFIX}konst", w[0], ast.Constant(value=1)))
            if not ist_folge(ts[0]):
                raise StrukturFehler(e, f"{f} über {name(ts[0])}")
            fe = "i" if form(element(ts[0], e), e) == "i" else "L"
            return neu(self.ruf(f"{PRAEFIX}{'irgend' if f == 'any' else 'alle'}_{fe}", w[0]))
        if f in ("min", "max"):
            if kw:
                raise StrukturFehler(e, f"{f} mit key/default nicht abgebildet")
            if len(args) == 1:
                if not ist_folge(ts[0]):
                    raise StrukturFehler(e, f"{f} über {name(ts[0])}")
                if ts[0] == TEXT:
                    return neu(ast.List(elts=[self.ruf(f"{PRAEFIX}{f}_i", w[0])], ctx=ast.Load()))
                return neu(self.ruf(f"{PRAEFIX}{f}_{form(element(ts[0], e), e)}", w[0]))
            if len(args) < 2:
                raise StrukturFehler(e, f"{f}()")
            if any(ist_folge(t) for t in ts):
                fo = form(ts[0], e)
                r = w[0]
                for x in w[1:]:
                    r = self.ruf(f"{PRAEFIX}{f}2_{fo}", r, x)
                return neu(r)
            r = w[0]
            for x in w[1:]:
                r = _ruf(f, r, x)
            return neu(r)
        if f == "sorted":
            if len(args) != 1 or set(kw) - {"reverse"}:
                raise StrukturFehler(e, "sorted(folge[, reverse=…]) ohne key")
            rueck = self.wert(kw["reverse"]) if "reverse" in kw else ast.Constant(value=0)
            if ts[0] == TEXT:
                return neu(self.ruf(f"{PRAEFIX}zeichenliste", self.ruf(f"{PRAEFIX}sortiert_i", w[0], rueck)))
            if not ist_folge(ts[0]):
                raise StrukturFehler(e, f"sorted über {name(ts[0])}")
            return neu(self.ruf(f"{PRAEFIX}sortiert_{form(element(ts[0], e), e)}", w[0], rueck))
        if f in ("list", "tuple"):
            if kw or len(args) > 1:
                raise StrukturFehler(e, f"{f}(folge)")
            if not args:
                return neu(ast.List(elts=[], ctx=ast.Load()))
            a = args[0]
            if isinstance(a, ast.Call) and isinstance(a.func, ast.Name) and a.func.id == "range":
                ra = [self.wert(x) for x in a.args]
                if len(ra) == 1:
                    ra = [ast.Constant(value=0), ra[0], ast.Constant(value=1)]
                elif len(ra) == 2:
                    ra.append(ast.Constant(value=1))
                return neu(self.ruf(f"{PRAEFIX}bereich", *ra))
            if ts[0] == TEXT:
                return neu(self.ruf(f"{PRAEFIX}zeichenliste", w[0]))
            if not ist_folge(ts[0]):
                raise StrukturFehler(e, f"{f} aus {name(ts[0])}")
            return neu(self.ruf(f"{PRAEFIX}kopie", w[0]))
        if f == "repr":
            if len(args) != 1 or kw:
                raise StrukturFehler(e, "repr(x)")
            return neu(self.als_repr(w[0], ts[0], e))
        if f == "format":
            if kw or not 1 <= len(args) <= 2:
                raise StrukturFehler(e, "format(x[, angabe])")
            if len(args) == 1:
                return neu(self.als_text(w[0], ts[0], e))
            if not (isinstance(args[1], ast.Constant) and isinstance(args[1].value, str)):
                raise StrukturFehler(e, "format(x, angabe): Angabe als fester Text")
            return neu(self.formatieren(w[0], ts[0], args[1].value, e))
        if f == "str":
            if len(args) != 1 or kw:
                raise StrukturFehler(e, "str(x)")
            return neu(self.als_text(w[0], ts[0], e))
        if f == "int" and len(args) == 2 and not kw and ts[0] == TEXT:
            b = args[1]
            if not (isinstance(b, ast.Constant) and type(b.value) is int and 2 <= b.value <= 36):
                raise StrukturFehler(e, "int(text, basis): Basis als feste Zahl 2 bis 36")
            return neu(self.ruf(f"{PRAEFIX}text_zahl_basis", w[0], w[1]))
        if f == "int" and args and ts[0] == TEXT:
            if len(args) != 1 or kw:
                raise StrukturFehler(e, "int(text) ohne Basis")
            return neu(self.ruf(f"{PRAEFIX}text_zahl", w[0]))
        if f == "bool" and len(args) == 1 and ist_folge(ts[0]):
            return neu(_vgl(_ruf("len", w[0]), ast.NotEq(), ast.Constant(value=0)))
        if f == "ord":
            if len(args) != 1 or ts[0] != TEXT:
                raise StrukturFehler(e, "ord(zeichen)")
            return neu(self.ruf(f"{PRAEFIX}ord", w[0]))
        if f == "chr":
            if len(args) != 1:
                raise StrukturFehler(e, "chr(zahl)")
            return neu(self.ruf(f"{PRAEFIX}chr", w[0]))
        if f in ("divmod", "pow", "bin", "hex", "oct"):
            if kw or any(_art(x) not in ("int", "bool") for x in ts):
                raise StrukturFehler(e, f"{f}() nur über ganze Zahlen, ohne Schlüsselwort-Argumente")
            if f == "divmod" and len(w) == 2:
                return neu(self.ruf(f"{PRAEFIX}divmod", *w))
            if f == "pow" and len(w) == 2:
                return neu(self.ruf(f"{PRAEFIX}pot", *w))
            if f == "pow" and len(w) == 3:
                return neu(self.ruf(f"{PRAEFIX}potmod", *w))
            if f in ("bin", "hex", "oct") and len(w) == 1:
                b, p_ = {"bin": (2, 98), "oct": (8, 111), "hex": (16, 120)}[f]
                return neu(self.ruf(f"{PRAEFIX}basis_text", w[0], ast.Constant(value=b), ast.Constant(value=p_)))
            raise StrukturFehler(e, f"{f}() mit {len(w)} Argumenten")
        if f in ("abs", "int", "bool", "float", "round", "ein", "aus", "bitmuster", "gleitkomma_aus_bits", "zahl"):
            if any(ist_folge(t) for t in ts):
                raise StrukturFehler(e, f"{f} mit einer Folge nicht abgebildet")
            return neu(ast.Call(func=e.func, args=w, keywords=[]))
        raise StrukturFehler(e, f"unbekannte Funktion {f}")

    def methode(self, e: ast.Call) -> ast.expr:
        """`x.m(…)`: Text-Methoden (nicht verändernd) und index/count/copy auf Folgen; alles andere mit Grund abgelehnt."""
        m, r = e.func.attr, e.func.value   # type: ignore[union-attr]
        tr = self.t(r)
        args = list(e.args)
        kw = {k.arg: k.value for k in e.keywords}
        if None in kw or any(isinstance(a, ast.Starred) for a in args):
            raise StrukturFehler(e, f".{m}(): *args/**kwargs nicht abgebildet")

        def neu(x: ast.expr) -> ast.expr:
            return ast.copy_location(x, e)

        def stellen(n_min: int, n_max: int, *typen: Any) -> list[ast.expr]:
            if kw:
                raise StrukturFehler(e, f".{m}() ohne Schlüsselwort-Argumente")
            if not n_min <= len(args) <= n_max:
                raise StrukturFehler(e, f".{m}() mit {len(args)} Argumenten nicht abgebildet")
            for a, soll in zip(args, typen):
                ist = self.t(a)
                if not (ist == soll or (soll == INT and ist == BOOL)):
                    raise StrukturFehler(e, f".{m}(): Argument {name(ist)} statt {name(soll)}")
            return [self.wert(a) for a in args]

        if m in METHODEN_LISTE_AENDERND and ist_folge(tr) and tr != TEXT:
            if self.ist_wachsend(r):
                raise StrukturFehler(e, f".{m}() nur als eigene Anweisung (pop: auch x = liste.pop())")
            grund = (self.nicht_wachsend.get(r.id) if isinstance(r, ast.Name) else "kein einfacher Name")                 or ("Modulebene" if not self.b else "nicht lokal")
            raise StrukturFehler(e, f".{m}() verändert eine Liste, die nicht lokal neu angelegt ist ({grund}) -- nicht abgebildet")
        if ist_folge(tr) and tr != TEXT:
            if m not in METHODEN_FOLGE or (m == "copy" and tr[0] != "list"):
                raise StrukturFehler(e, f"Methode .{m}() auf {name(tr)} nicht abgebildet")
            wr = self.wert(r)
            if m == "copy":
                if args or kw:
                    raise StrukturFehler(e, ".copy() ohne Argumente")
                return neu(self.ruf(f"{PRAEFIX}kopie", wr))
            if kw or len(args) != 1:
                raise StrukturFehler(e, f".{m}(x) ohne Bereich")
            el, ta = element(tr, e), self.t(args[0])
            wa = self.wert(args[0])
            if _art(ta) != _art(el) and not ({_art(ta), _art(el)} <= {"int", "bool"}):   # nie gleich: 0 bzw. ValueError
                if m == "count":
                    return neu(self.ruf(f"{PRAEFIX}konst", self.ruf(f"{PRAEFIX}konst", wr, wa), ast.Constant(value=0)))
                return neu(self.ruf(f"{PRAEFIX}fehler", wr, wa))
            return neu(self.ruf(f"{PRAEFIX}{'anzahl' if m == 'count' else 'stelle'}_{form(el, e)}", wr, wa))
        if tr in (INT, BOOL) and m in ("bit_length", "bit_count"):
            if args or kw:
                raise StrukturFehler(e, f".{m}() ohne Argumente")
            return neu(self.ruf(f"{PRAEFIX}{'bitlaenge' if m == 'bit_length' else 'bitzahl'}", self.wert(r)))
        if tr != TEXT:
            raise StrukturFehler(e, f"Methode .{m}() auf {name(tr)} nicht abgebildet")
        if m not in METHODEN_TEXT:
            raise StrukturFehler(e, f"Text-Methode .{m}() nicht abgebildet")
        wr = self.wert(r)
        if m in _TEXT_EINFACH:
            stellen(0, 0)
            return neu(self.ruf(f"{PRAEFIX}{_TEXT_EINFACH[m]}", wr))
        if m in _TEXT_EIN_ARG:
            if len(args) != 1:
                raise StrukturFehler(e, f".{m}(x) ohne Bereich (start/end) nicht abgebildet")
            return neu(self.ruf(f"{PRAEFIX}{_TEXT_EIN_ARG[m]}", wr, *stellen(1, 1, TEXT)))
        if m in ("startswith", "endswith"):
            if kw or len(args) != 1:
                raise StrukturFehler(e, f".{m}(x) ohne Bereich (start/end) nicht abgebildet")
            ta = self.t(args[0])
            hilfe = "beginnt" if m == "startswith" else "endet"
            if ta == TEXT:
                return neu(self.ruf(f"{PRAEFIX}{hilfe}", wr, self.wert(args[0])))
            if isinstance(ta, tuple) and ta[0] in ("tup", "tuple") and element(ta, e) == TEXT:
                return neu(self.ruf(f"{PRAEFIX}{hilfe}_L", wr, self.wert(args[0])))
            raise StrukturFehler(e, f".{m}() mit {name(ta)} nicht abgebildet")
        if m in ("strip", "lstrip", "rstrip"):
            art = ast.Constant(value={"lstrip": 1, "rstrip": 2, "strip": 3}[m])
            if not args or (len(args) == 1 and isinstance(args[0], ast.Constant) and args[0].value is None and not kw):
                if kw:
                    raise StrukturFehler(e, f".{m}() ohne Schlüsselwort-Argumente")
                return neu(self.ruf(f"{PRAEFIX}strip_leer", wr, art))
            return neu(self.ruf(f"{PRAEFIX}strip_mit", wr, *stellen(1, 1, TEXT), art))
        if m == "replace":
            w = stellen(2, 3, TEXT, TEXT, INT)
            return neu(self.ruf(f"{PRAEFIX}ersetzen", wr, *w[:2], w[2] if len(w) == 3 else ast.Constant(value=-1)))
        if m == "split":
            if set(kw) - {"sep", "maxsplit"} or len(args) > 2 or (args and "sep" in kw) or (len(args) == 2 and "maxsplit" in kw):
                raise StrukturFehler(e, ".split(sep, maxsplit) wie Python")
            if kw and not all(_rein(v) for v in [*args, *kw.values()]):
                raise StrukturFehler(e, ".split mit Schlüsselwörtern nur über Namen oder Konstanten")
            sep = args[0] if args else kw.get("sep")
            k = args[1] if len(args) > 1 else kw.get("maxsplit")
            if k is not None and self.t(k) not in (INT, BOOL):
                raise StrukturFehler(e, f".split: maxsplit {name(self.t(k))}")
            wk = self.wert(k) if k is not None else ast.Constant(value=-1)
            if sep is None or (isinstance(sep, ast.Constant) and sep.value is None):
                return neu(self.ruf(f"{PRAEFIX}teilen_leer", wr, wk))
            if self.t(sep) != TEXT:
                raise StrukturFehler(e, f".split: Trenner {name(self.t(sep))}")
            return neu(self.ruf(f"{PRAEFIX}teilen", wr, self.wert(sep), wk))
        if m == "join":
            if kw or len(args) != 1:
                raise StrukturFehler(e, ".join(folge)")
            ta = self.t(args[0])
            if ta == TEXT:
                return neu(self.ruf(f"{PRAEFIX}verbinden", wr, self.ruf(f"{PRAEFIX}zeichenliste", self.wert(args[0]))))
            if not ist_folge(ta) or element(ta, e) != TEXT:
                raise StrukturFehler(e, f".join über {name(ta)} nicht abgebildet")
            return neu(self.ruf(f"{PRAEFIX}verbinden", wr, self.wert(args[0])))
        if m == "zfill":
            return neu(self.ruf(f"{PRAEFIX}zfill", wr, *stellen(1, 1, INT)))
        if m in ("ljust", "rjust", "center"):
            w = stellen(1, 2, INT, TEXT)
            fuell = self.ruf(f"{PRAEFIX}ord", w[1]) if len(w) == 2 else ast.Constant(value=32)
            return neu(self.ruf(f"{PRAEFIX}buendig", wr, w[0], fuell, ast.Constant(value={"ljust": 0, "rjust": 1, "center": 2}[m])))
        raise StrukturFehler(e, f"Text-Methode .{m}() nicht abgebildet")

    # -- wachsende Listen (Paket 2b)
    def nname(self, x: str) -> str:
        return f"{PRAEFIX}n_{x}"

    def ist_wachsend(self, e: ast.AST) -> bool:
        return isinstance(e, ast.Name) and e.id in self.wachsend

    def mutation(self, s: ast.stmt) -> tuple[ast.Call, ast.expr | None, bool] | None:
        """(Aufruf, Ziel, ist_return), wenn die Anweisung eine verändernde Methode einer wachsenden Liste ruft."""
        def pruefe(w: ast.expr | None) -> ast.Call | None:
            if isinstance(w, ast.Call) and isinstance(w.func, ast.Attribute) and w.func.attr in METHODEN_LISTE_AENDERND \
                    and self.ist_wachsend(w.func.value):
                return w
            return None
        if isinstance(s, ast.Expr) and pruefe(s.value):
            return s.value, None, False   # type: ignore[return-value]
        if isinstance(s, ast.Assign) and len(s.targets) == 1 and pruefe(s.value):
            return s.value, s.targets[0], False   # type: ignore[return-value]
        if isinstance(s, ast.Return) and pruefe(s.value):
            return s.value, None, True   # type: ignore[return-value]
        return None

    def mutieren(self, s: ast.stmt, aufruf: ast.Call, ziel: ast.expr | None, rueck: bool) -> list[ast.stmt]:
        x, m = aufruf.func.value.id, aufruf.func.attr   # type: ignore[union-attr]
        n = self.nname(x)
        args = aufruf.args
        kw = {k.arg: k.value for k in aufruf.keywords}
        if any(isinstance(a, ast.Starred) for a in args) or None in kw or (kw and m != "sort"):
            raise StrukturFehler(aufruf, f".{m}() ohne Schlüsselwort-Argumente")
        if m != "pop" and (ziel is not None or rueck):
            raise StrukturFehler(aufruf, f".{m}() liefert None -- als Wert nicht abgebildet")
        tx = self.t(_n(x))
        aus: list[ast.stmt] = []
        plus1 = ast.AugAssign(target=ast.Name(id=n, ctx=ast.Store()), op=ast.Add(), value=ast.Constant(value=1))
        minus1 = ast.AugAssign(target=ast.Name(id=n, ctx=ast.Store()), op=ast.Sub(), value=ast.Constant(value=1))
        if m == "append":
            if len(args) != 1:
                raise StrukturFehler(aufruf, ".append(x)")
            v = self.tmp()
            aus = [_zuw(v, self.wert(args[0])),
                   ast.If(test=_vgl(_n(n), ast.Eq(), _ruf("len", _n(x))),
                          body=[_zuw(x, self.ruf(f"{PRAEFIX}wachsen", _n(x)))], orelse=[]),
                   ast.Assign(targets=[ast.Subscript(value=_n(x), slice=_n(n), ctx=ast.Store())], value=_n(v)), plus1]
        elif m == "extend":
            if len(args) != 1:
                raise StrukturFehler(aufruf, ".extend(folge)")
            aus = self.erweitern(x, args[0], aufruf)
        elif m == "insert":
            if len(args) != 2:
                raise StrukturFehler(aufruf, ".insert(i, x)")
            i, v = self.tmp(), self.tmp()
            aus = [_zuw(i, self.wert(args[0])), _zuw(v, self.wert(args[1])),
                   _zuw(x, self.ruf(f"{PRAEFIX}einfuegen", _n(x), _n(n), _n(i), _n(v))), plus1]
        elif m == "pop":
            if len(args) > 1:
                raise StrukturFehler(aufruf, ".pop([i])")
            v = self.tmp()
            i = self.wert(args[0]) if args else ast.Constant(value=-1)
            aus = [_zuw(v, self.ruf(f"{PRAEFIX}entnehmen", _n(x), _n(n), i)), minus1]
            if ziel is not None:
                aus += self.anweisung(ast.copy_location(ast.Assign(targets=[ziel], value=_n(v)), s))
            if rueck:
                aus.append(ast.Return(value=_n(v)))
        elif m == "clear":
            if args:
                raise StrukturFehler(aufruf, ".clear()")
            aus = [_zuw(n, ast.Constant(value=0))]
        elif m == "reverse":
            if args:
                raise StrukturFehler(aufruf, ".reverse()")
            aus = [ast.Expr(value=self.ruf(f"{PRAEFIX}umkehren", _n(x), _n(n)))]
        elif m == "sort":
            if args or set(kw) - {"reverse"}:
                raise StrukturFehler(aufruf, ".sort(reverse=…) ohne key")
            rueck_w = self.wert(kw["reverse"]) if "reverse" in kw else ast.Constant(value=0)
            fo = form(element(tx, aufruf), aufruf)
            aus = [_zuw(x, self.ruf(f"{PRAEFIX}sortiert_{fo}", self.ruf(f"{PRAEFIX}vorne", _n(x), _n(n)), rueck_w))]
        elif m == "remove":
            if len(args) != 1:
                raise StrukturFehler(aufruf, ".remove(x)")
            el, ta = element(tx, aufruf), self.t(args[0])
            wa = self.wert(args[0])
            if _art(ta) != _art(el) and not ({_art(ta), _art(el)} <= {"int", "bool"}):
                aus = [ast.Expr(value=self.ruf(f"{PRAEFIX}fehler", _n(x), wa))]   # nie gleich: ValueError
            else:
                aus = [ast.Expr(value=self.ruf(f"{PRAEFIX}entfernen_{form(el, aufruf)}", _n(x), _n(n), wa)), minus1]
        return [ast.copy_location(a, s) for a in aus]

    def erweitern(self, x: str, quelle: ast.expr, k: ast.AST) -> list[ast.stmt]:
        """x.extend(quelle) bzw. x += quelle: die Elemente anhängen (Text: die Zeichen)."""
        tq = self.t(quelle)
        w = self.wert(quelle)
        if tq == TEXT:
            w = self.ruf(f"{PRAEFIX}zeichenliste", w)
        elif not ist_folge(tq):
            raise StrukturFehler(k, f"extend/+= mit {name(tq)} nicht abgebildet")
        t, n = self.tmp(), self.nname(x)
        return [_zuw(t, w), _zuw(x, self.ruf(f"{PRAEFIX}anhaengen_alle", _n(x), _n(n), _n(t))),
                _zuw(n, ast.BinOp(left=_n(n), op=ast.Add(), right=_ruf("len", _n(t))))]

    def _ist_pop(self, k: ast.AST) -> bool:
        return isinstance(k, ast.Call) and isinstance(k.func, ast.Attribute) and k.func.attr == "pop" \
            and self.ist_wachsend(k.func.value)

    def _hat_pop(self, k: ast.AST | None) -> bool:
        return k is not None and any(self._ist_pop(x) for x in ast.walk(k))

    def _pops_folge(self, k: ast.AST, aus: list[ast.Call]) -> None:
        """Die pop-Aufrufe in der Reihenfolge, in der Python sie auswertet; bedingt ausgewertet: Grund."""
        if self._ist_pop(k):
            for a in k.args:   # type: ignore[attr-defined]
                self._pops_folge(a, aus)
            aus.append(k)   # type: ignore[arg-type]
            return
        if isinstance(k, (ast.IfExp, ast.BoolOp, ast.Lambda, ast.Dict)) \
                or (isinstance(k, ast.Compare) and len(k.comparators) > 1):
            if self._hat_pop(k):
                raise StrukturFehler(k, ".pop() in einem bedingt ausgewerteten Teil eines Ausdrucks nicht abgebildet")
            return
        for kind in ast.iter_child_nodes(k):
            self._pops_folge(kind, aus)

    def pop_heben(self, s: ast.stmt) -> list[ast.stmt] | None:
        """`… x.pop() …` einer wachsenden Liste in einem Ausdruck: der pop als eigene Anweisung davor (Python-Reihenfolge)."""
        if not self.wachsend or self.mutation(s) is not None:
            return None
        if isinstance(s, (ast.Assign, ast.Return, ast.Expr)) or (isinstance(s, ast.AugAssign) and isinstance(s.target, ast.Name)):
            w = s.value
            if isinstance(w, ast.IfExp) and (self._hat_pop(w.body) or self._hat_pop(w.orelse)):
                a, b_ = copy.copy(s), copy.copy(s)
                a.value, b_.value = w.body, w.orelse   # type: ignore[union-attr]
                return self.anweisung(ast.copy_location(ast.If(test=w.test, body=[a], orelse=[b_]), s))
        if isinstance(s, ast.Assign):
            teile: list[ast.expr] = [s.value, *s.targets]
        elif isinstance(s, ast.AugAssign):
            teile = [s.target, s.value]
        elif isinstance(s, (ast.Return, ast.Expr)):
            teile = [s.value] if s.value is not None else []
        elif isinstance(s, (ast.If, ast.Assert)):
            teile = [s.test]
        elif isinstance(s, ast.While):
            if self._hat_pop(s.test):
                raise StrukturFehler(s, ".pop() in der Bedingung einer while-Schleife nicht abgebildet")
            return None
        else:
            return None
        if not any(self._hat_pop(x) for x in teile):
            return None
        pops: list[ast.Call] = []
        for x in teile:
            self._pops_folge(x, pops)
        listen = {q.func.value.id for q in pops}   # type: ignore[attr-defined]
        empfaenger = {id(q.func.value) for q in pops}   # type: ignore[attr-defined]
        for x in teile:
            for k in ast.walk(x):
                if isinstance(k, ast.Name) and k.id in listen and id(k) not in empfaenger:
                    raise StrukturFehler(k, f"{k.id} wird in derselben Anweisung wie {k.id}.pop() gelesen -- nicht abgebildet")
        vorne: list[ast.stmt] = []
        ersatz: dict[int, str] = {}
        tx = self.typen
        for q in pops:
            tmp = self.tmp()
            el = element(self.t(q.func.value), q)   # type: ignore[attr-defined]
            tx.lokal.setdefault(self.b, set()).add(tmp)
            tx.namen.setdefault(self.b, {})[tmp] = el
            vorne += self.mutieren(s, q, ast.Name(id=tmp, ctx=ast.Store()), False)
            ersatz[id(q)] = tmp

        class _Ersetzen(ast.NodeTransformer):
            def visit_Call(self, k: ast.Call) -> ast.AST:
                if id(k) in ersatz:
                    return ast.copy_location(ast.Name(id=ersatz[id(k)], ctx=ast.Load()), k)
                self.generic_visit(k)
                return k

        rest = _Ersetzen().visit(s)
        return vorne + self.anweisung(rest)

    def schleife_wachsend(self, s: ast.For) -> list[ast.stmt]:
        """for v in x (x wächst vielleicht im Rumpf): wie Pythons Listen-Iterator -- Index gegen die aktuelle Länge."""
        x = s.iter.id   # type: ignore[union-attr]
        i = self.tmp()
        wert = ast.Subscript(value=_n(x), slice=_n(i), ctx=ast.Load())
        if isinstance(s.target, ast.Name):
            kopf: list[ast.stmt] = [_zuw(s.target.id, wert)]
        else:
            tmp = self.tmp()
            kopf = [_zuw(tmp, wert)] + self.auspacken(s.target, tmp, element(self.t(s.iter), s), s)
        kopf.append(ast.AugAssign(target=ast.Name(id=i, ctx=ast.Store()), op=ast.Add(), value=ast.Constant(value=1)))
        rumpf = self.block(s.body)
        schleife = ast.While(test=_vgl(_n(i), ast.Lt(), _n(self.nname(x))), body=kopf + rumpf, orelse=[])
        return [ast.copy_location(_zuw(i, ast.Constant(value=0)), s), ast.copy_location(schleife, s)]

    def mathe_ganz(self, e: ast.Call) -> ast.expr:
        """math.gcd/lcm/isqrt/factorial/comb/perm/prod über ganze Zahlen als Laufzeithilfen."""
        m = e.func.attr   # type: ignore[union-attr]
        if e.keywords or any(isinstance(a, ast.Starred) for a in e.args):
            raise StrukturFehler(e, f"math.{m}() ohne Schlüsselwort-Argumente und *args")
        ts = [self.t(a) for a in e.args]
        w = [self.wert(a) for a in e.args]
        if m == "prod":
            el = element(ts[0], e) if len(e.args) == 1 and ist_folge(ts[0]) and ts[0] != TEXT else FLOAT
            if len(e.args) != 1 or (el is not None and _art(el) not in ("int", "bool")):
                raise StrukturFehler(e, "math.prod(folge ganzer Zahlen)")
            return ast.copy_location(self.ruf(f"{PRAEFIX}produkt", w[0], ast.Constant(value=1)), e)
        if any(_art(x) not in ("int", "bool") for x in ts):
            raise StrukturFehler(e, f"math.{m}() nur über ganze Zahlen")
        if m in ("gcd", "lcm"):
            hilfe = f"{PRAEFIX}{'ggt' if m == 'gcd' else 'kgv'}"
            if not w:
                return ast.copy_location(ast.Constant(value=0 if m == "gcd" else 1), e)
            if len(w) == 1:
                return ast.copy_location(self.ruf(f"{PRAEFIX}betrag", w[0]), e)
            r = self.ruf(hilfe, w[0], w[1])
            for x in w[2:]:
                r = self.ruf(hilfe, r, x)
            return ast.copy_location(r, e)
        stellen = {"isqrt": (1, 1), "factorial": (1, 1), "comb": (2, 2), "perm": (1, 2)}[m]
        if not stellen[0] <= len(w) <= stellen[1]:
            raise StrukturFehler(e, f"math.{m}() mit {len(w)} Argumenten")
        if m == "perm" and len(w) == 1:
            return ast.copy_location(self.ruf(f"{PRAEFIX}fakultaet", w[0]), e)
        name_ = {"isqrt": "isqrt", "factorial": "fakultaet", "comb": "komb", "perm": "perm"}[m]
        return ast.copy_location(self.ruf(f"{PRAEFIX}{name_}", *w), e)

    def als_text(self, w: ast.expr, t: Any, k: ast.AST) -> ast.expr:
        if t == TEXT:
            return w
        if t == INT:
            return self.ruf(f"{PRAEFIX}zahl_text", w)
        if t == BOOL:
            return self.ruf(f"{PRAEFIX}bool_text", w)
        raise StrukturFehler(k, f"str({name(t)}) nicht abgebildet")

    def als_repr(self, w: ast.expr, t: Any, k: ast.AST) -> ast.expr:
        if t == TEXT:
            return self.ruf(f"{PRAEFIX}repr_text", w)
        if t in (INT, BOOL):
            return self.als_text(w, t, k)
        raise StrukturFehler(k, f"repr({name(t)}) nicht abgebildet")

    def formatieren(self, w: ast.expr, t: Any, angabe: str, k: ast.AST) -> ast.expr:
        """format(x, angabe) bzw. f'{x:angabe}' mit fester Angabe -- für ganze Zahl und Text wie Python; was Python mit
        ValueError ablehnt (Genauigkeit bei ganzer Zahl, '=' bei Text …), lehnt die Absenkung mit Grund ab."""
        if angabe == "":
            return self.als_text(w, t, k)
        m = _FORMAT.fullmatch(angabe)
        if m is None or m["z"]:
            raise StrukturFehler(k, f"Formatangabe {angabe!r} nicht abgebildet")
        breite = int(m["breite"] or 0)
        if breite > FORMAT_BREITE_MAX:
            raise StrukturFehler(k, f"Formatangabe: Breite über {FORMAT_BREITE_MAX}")
        fuell, art, typ = m["fuell"], m["art"], m["typ"]
        if t in (INT, BOOL):
            if typ not in (None, "d", "x", "X", "o", "b"):
                raise StrukturFehler(k, f"Formatangabe {angabe!r} für ganze Zahl: nur Typ d, x, X, o, b")
            if m["gen"] is not None:
                raise StrukturFehler(k, "Formatangabe: Genauigkeit bei ganzer Zahl (Python: ValueError)")
            if m["gruppe"] == "," and typ not in (None, "d"):
                raise StrukturFehler(k, f"Formatangabe: ',' mit Typ {typ} (Python: ValueError)")
            if m["null"] and fuell is None:
                fuell = "0"
                art = art or "="
            art = art or ">"
            if m["gruppe"] and art == "=":
                raise StrukturFehler(k, "Formatangabe: Gruppierung mit '='-Ausrichtung nicht abgebildet")
            basis = {None: 10, "d": 10, "x": 16, "X": 16, "o": 8, "b": 2}[typ]
            praefix = "0" + typ if m["alt"] and typ in ("x", "X", "o", "b") else ""
            gruppe = 0 if not m["gruppe"] else (3 if basis == 10 else 4)
            zahlen = [basis, int(typ == "X"), gruppe, ord(m["gruppe"] or "\0"), {None: 0, "-": 0, "+": 1, " ": 2}[m["vz"]]]
            return self.ruf(f"{PRAEFIX}fmt_ganz", w, *[ast.Constant(value=z) for z in zahlen], _text_liste(praefix),
                            *[ast.Constant(value=z) for z in (ord(fuell or " "), breite, "<>^=".index(art))])
        if t == TEXT:
            if typ not in (None, "s") or m["vz"] or m["alt"] or m["gruppe"] or art == "=":
                raise StrukturFehler(k, f"Formatangabe {angabe!r} für Text (Python: ValueError)")
            if m["null"] and fuell is None:
                fuell = "0"
            gen = -1 if m["gen"] is None else int(m["gen"])
            return self.ruf(f"{PRAEFIX}fmt_text", w, *[ast.Constant(value=z) for z in (gen, ord(fuell or " "), breite,
                                                                                        "<>^".index(art or "<"))])
        raise StrukturFehler(k, f"Formatangabe für {name(t)} nicht abgebildet")

    def fstring(self, e: ast.JoinedStr) -> ast.expr:
        teile: list[ast.expr] = []
        for x in e.values:
            if isinstance(x, ast.Constant):
                teile.append(_text_liste(str(x.value)))
            elif isinstance(x, ast.FormattedValue):
                t = self.t(x.value)
                if x.conversion not in (-1, ord("s"), ord("r")):
                    raise StrukturFehler(x, "f-String: !a nicht abgebildet")
                angabe = None
                if x.format_spec is not None:
                    if not all(isinstance(v, ast.Constant) for v in x.format_spec.values):
                        raise StrukturFehler(x, "f-String mit berechneter Formatangabe nicht abgebildet")
                    angabe = "".join(str(v.value) for v in x.format_spec.values)
                w = self.wert(x.value)
                if x.conversion == ord("r"):
                    w, t = self.als_repr(w, t, x), TEXT
                elif x.conversion == ord("s"):
                    w, t = self.als_text(w, t, x), TEXT
                teile.append(self.als_text(w, t, x) if angabe is None else self.formatieren(w, t, angabe, x))
        if not teile:
            return ast.copy_location(ast.List(elts=[], ctx=ast.Load()), e)
        aus = teile[0]
        if len(teile) == 1 and not isinstance(aus, ast.List):
            aus = self.ruf(f"{PRAEFIX}kopie", aus)
        for s in teile[1:]:
            aus = self.ruf(f"{PRAEFIX}plus", aus, s)
        return ast.copy_location(aus, e)


# ------------------------------------------------------------------------------------- 4. Laufzeithilfen (Teilmenge)
# Jede Hilfe ist selbst strukturiertes KAIZEN im Modus listen (rohe Zellen, ohne Typen); sie kommt nur ins Programm,
# wenn es sie braucht (samt der Hilfen, die sie selbst ruft). Abbruch wie Python (IndexError, ValueError …): `raise`.

_HILFEN: dict[str, str] = {
    "neu": "def __kz_neu(n):\n    return [0] * n\n",
    "wert": "def __kz_wert(x):\n    return x\n",
    "vorne": "def __kz_vorne(a, n):\n    r = [0] * n\n    for i in range(n):\n        r[i] = a[i]\n    return r\n",
    "konst": "def __kz_konst(x, w):\n    return w\n",
    "fehler": "def __kz_fehler(a, b):\n    raise\n",
    "wachsen": ("def __kz_wachsen(r):\n    n = len(r)\n    s = [0] * (n * 2 + 1)\n    for i in range(n):\n        s[i] = r[i]\n"
                "    return s\n"),
    "kopie": "def __kz_kopie(a):\n    n = len(a)\n    r = [0] * n\n    for i in range(n):\n        r[i] = a[i]\n    return r\n",
    "plus": ("def __kz_plus(a, b):\n    n = len(a)\n    m = len(b)\n    r = [0] * (n + m)\n    for i in range(n):\n"
             "        r[i] = a[i]\n    for i in range(m):\n        r[n + i] = b[i]\n    return r\n"),
    "mal": ("def __kz_mal(a, k):\n    n = len(a)\n    if k < 0:\n        k = 0\n    r = [0] * (n * k)\n    for j in range(k):\n"
            "        for i in range(n):\n            r[j * n + i] = a[i]\n    return r\n"),
    "teil": ("def __kz_teil(a, anfang, ende, schritt, hat_a, hat_e):\n    n = len(a)\n    if schritt == 0:\n        raise\n"
             "    if schritt > 0:\n        if hat_a == 0:\n            anfang = 0\n        elif anfang < 0:\n"
             "            anfang = max(anfang + n, 0)\n        elif anfang > n :\n            anfang = n\n"
             "        if hat_e == 0:\n            ende = n\n        elif ende < 0:\n            ende = max(ende + n, 0)\n"
             "        elif ende > n :\n            ende = n\n        zahl_ = 0\n        if ende > anfang:\n"
             "            zahl_ = (ende - anfang + schritt - 1) // schritt\n    else:\n        if hat_a == 0:\n"
             "            anfang = n - 1\n        elif anfang < 0:\n            anfang = max(anfang + n, -1)\n"
             "        elif anfang >= n :\n            anfang = n - 1\n        if hat_e == 0:\n            ende = -1\n"
             "        elif ende < 0:\n            ende = max(ende + n, -1)\n        elif ende >= n :\n            ende = n - 1\n"
             "        zahl_ = 0\n        if ende < anfang:\n            zahl_ = (anfang - ende - schritt - 1) // (0 - schritt)\n"
             "    r = [0] * zahl_\n    for i in range(zahl_):\n        r[i] = a[anfang + i * schritt]\n    return r\n"),
    "zeichen": "def __kz_zeichen(s, i):\n    return [s[i]]\n",
    "zeichenliste": ("def __kz_zeichenliste(s):\n    n = len(s)\n    r = [0] * n\n    for i in range(n):\n"
                     "        r[i] = [s[i]]\n    return r\n"),
    "ord": "def __kz_ord(c):\n    if len(c) != 1:\n        raise\n    return c[0]\n",
    "chr": "def __kz_chr(n):\n    if n < 0 or n > 1114111:\n        raise\n    return [n]\n",
    "summe": "def __kz_summe(a):\n    s = 0\n    for i in range(len(a)):\n        s += a[i]\n    return s\n",
    "teiltext": ("def __kz_teiltext(x, s):\n    n = len(x)\n    m = len(s)\n    for i in range(m - n + 1):\n        j = 0\n"
                 "        while j < n and s[i + j] == x[j]:\n            j += 1\n        if j == n :\n            return 1\n"
                 "    return 0\n"),
    "irgend_i": ("def __kz_irgend_i(a):\n    for i in range(len(a)):\n        if a[i] != 0:\n            return 1\n"
                 "    return 0\n"),
    "irgend_L": ("def __kz_irgend_L(a):\n    for i in range(len(a)):\n        if len(a[i]) != 0:\n            return 1\n"
                 "    return 0\n"),
    "alle_i": "def __kz_alle_i(a):\n    for i in range(len(a)):\n        if a[i] == 0:\n            return 0\n    return 1\n",
    "alle_L": ("def __kz_alle_L(a):\n    for i in range(len(a)):\n        if len(a[i]) == 0:\n            return 0\n"
               "    return 1\n"),
    "bereich": ("def __kz_bereich(a, b, s):\n    if s == 0:\n        raise\n    n = 0\n    if s > 0 and b > a :\n"
                "        n = (b - a + s - 1) // s\n    if s < 0 and b < a :\n        n = (a - b - s - 1) // (0 - s)\n"
                "    r = [0] * n\n    for i in range(n):\n        r[i] = a + i * s\n    return r\n"),
    "zahl_text": ("def __kz_zahl_text(n):\n    if n == 0:\n        return [48]\n    m = n\n    if n < 0:\n        m = 0 - n\n"
                  "    k = 0\n    x = m\n    while x > 0:\n        x = x // 10\n        k += 1\n    v = 0\n    if n < 0:\n"
                  "        v = 1\n    r = [0] * (k + v)\n    if v == 1:\n        r[0] = 45\n    i = k + v - 1\n"
                  "    while m > 0:\n        r[i] = 48 + m % 10\n        m = m // 10\n        i -= 1\n    return r\n"),
    "bool_text": "def __kz_bool_text(b):\n    if b :\n        return [84, 114, 117, 101]\n    return [70, 97, 108, 115, 101]\n",
    "text_zahl": ("def __kz_text_zahl(s):\n    n = len(s)\n    a = 0\n    while a < n and (s[a] == 32 or (s[a] >= 9 and s[a] <= 13)):\n"
                  "        a += 1\n    while n > a and (s[n - 1] == 32 or (s[n - 1] >= 9 and s[n - 1] <= 13)):\n        n -= 1\n"
                  "    v = 1\n    if a < n and (s[a] == 43 or s[a] == 45):\n        if s[a] == 45:\n            v = -1\n"
                  "        a += 1\n    if a >= n :\n        raise\n    w = 0\n    vorher = 0\n    while a < n :\n        c = s[a]\n"
                  "        if c == 95:\n            if vorher != 1 or a + 1 >= n :\n                raise\n            vorher = 2\n"
                  "        elif c >= 48 and c <= 57:\n            w = w * 10 + (c - 48)\n            vorher = 1\n"
                  "        else:\n            raise\n        a += 1\n    if vorher != 1:\n        raise\n    return v * w\n"),
}


# ------------------------------------------------------------------------------- 5. Methoden auf Text und Folgen
# Paket 2 (Owner 15.12.2026 17:1x, nach der Gegenprobe der Gründe: .join/.split/.startswith/.replace/.strip/.lower sperren
# nach Paket 1 die meisten Funktionen). Die nicht verändernden Methoden auf Text (und index/count/copy auf Folgen) werden
# Laufzeithilfen derselben Teilmenge. Groß/Klein und die is…-Prüfungen sind genau für ASCII; ein Zeichen ab 128 bricht ab
# (wie eine Ausnahme -- nie ein anderer Wert als Python). Leerraum (strip, split, isspace) ist Pythons ganze Tabelle.

METHODEN_TEXT_WAHR = {"startswith", "endswith", "isdigit", "isdecimal", "isnumeric", "isalpha", "isalnum", "isspace",
                      "isupper", "islower", "isascii"}
METHODEN_TEXT_TEXT = {"strip", "lstrip", "rstrip", "lower", "upper", "casefold", "swapcase", "capitalize", "title",
                      "replace", "join", "zfill", "ljust", "rjust", "center", "removeprefix", "removesuffix"}
METHODEN_TEXT_ZAHL = {"find", "rfind", "index", "rindex", "count"}
METHODEN_TEXT_LISTE = {"split", "splitlines"}
METHODEN_TEXT_TUPEL = {"partition", "rpartition"}
METHODEN_TEXT = METHODEN_TEXT_WAHR | METHODEN_TEXT_TEXT | METHODEN_TEXT_ZAHL | METHODEN_TEXT_LISTE | METHODEN_TEXT_TUPEL
METHODEN_FOLGE = {"index", "count", "copy"}
#: alle Methodennamen, die die Absenkung kennt (die Einordnung lässt sie zu; den Empfängertyp prüft erst die Absenkung)
METHODEN = METHODEN_TEXT | METHODEN_FOLGE

_TEXT_EINFACH = {"lower": "klein", "casefold": "klein", "upper": "gross", "swapcase": "tausch", "capitalize": "gross_erst",
                 "title": "titel", "isdigit": "ist_ziffern", "isdecimal": "ist_ziffern", "isnumeric": "ist_ziffern",
                 "isalpha": "ist_buchstaben", "isalnum": "ist_alnum", "isspace": "ist_leerraum", "isupper": "ist_gross",
                 "islower": "ist_klein", "isascii": "ist_ascii", "splitlines": "zeilen"}
_TEXT_EIN_ARG = {"find": "finden", "rfind": "rfinden", "index": "stelle_text", "rindex": "rstelle_text", "count": "zaehlen",
                 "partition": "partition", "rpartition": "rpartition", "removeprefix": "ohne_vorne",
                 "removesuffix": "ohne_hinten"}


def _methode_typ(tr: Any, m: str) -> Any:
    """Der Typ des Ergebnisses einer Methode (None: unbekannt -- die Absenkung lehnt dann mit Grund ab)."""
    if tr in (INT, BOOL) and m in ("bit_length", "bit_count"):
        return INT
    if tr == TEXT:
        if m in METHODEN_TEXT_WAHR:
            return BOOL
        if m in METHODEN_TEXT_TEXT:
            return TEXT
        if m in METHODEN_TEXT_ZAHL:
            return INT
        if m in METHODEN_TEXT_LISTE:
            return ("list", TEXT)
        if m in METHODEN_TEXT_TUPEL:
            return ("tup", (TEXT, TEXT, TEXT))
        return None
    if ist_folge(tr):
        if m in ("index", "count"):
            return INT
        if m == "copy" and tr[0] == "list":
            return tr
    return None


def _rein(k: ast.expr) -> bool:
    """Ein Ausdruck ohne Nebenwirkung (Name oder Konstante) -- nur solche dürfen in anderer Reihenfolge ausgewertet werden."""
    return isinstance(k, (ast.Name, ast.Constant)) or (isinstance(k, ast.UnaryOp) and isinstance(k.operand, ast.Constant))


_HILFEN_TEXT = {
    "ist_leer": '''
def __kz_ist_leer(c):
    if c >= 9 and c <= 13:
        return 1
    if c >= 28 and c <= 32:
        return 1
    if c < 133:
        return 0
    if c == 133 or c == 160 or c == 5760 or c == 8232 or c == 8233 or c == 8239 or c == 8287 or c == 12288:
        return 1
    if c >= 8192 and c <= 8202:
        return 1
    return 0
''',
    "zeilengrenze": '''
def __kz_zeilengrenze(c):
    if c >= 10 and c <= 13:
        return 1
    if c >= 28 and c <= 30:
        return 1
    if c == 133 or c == 8232 or c == 8233:
        return 1
    return 0
''',
    "stueck": '''
def __kz_stueck(s, a, b):
    r = [0] * (b - a)
    for i in range(b - a):
        r[i] = s[a + i]
    return r
''',
    "beginnt": '''
def __kz_beginnt(s, p):
    m = len(p)
    if m > len(s):
        return 0
    for i in range(m):
        if s[i] != p[i]:
            return 0
    return 1
''',
    "endet": '''
def __kz_endet(s, p):
    m = len(p)
    n = len(s)
    if m > n:
        return 0
    for i in range(m):
        if s[n - m + i] != p[i]:
            return 0
    return 1
''',
    "beginnt_L": '''
def __kz_beginnt_L(s, ps):
    for i in range(len(ps)):
        if __kz_beginnt(s, ps[i]):
            return 1
    return 0
''',
    "endet_L": '''
def __kz_endet_L(s, ps):
    for i in range(len(ps)):
        if __kz_endet(s, ps[i]):
            return 1
    return 0
''',
    "strip_leer": '''
def __kz_strip_leer(s, art):
    a = 0
    n = len(s)
    if art != 2:
        while a < n and __kz_ist_leer(s[a]):
            a += 1
    if art != 1:
        while n > a and __kz_ist_leer(s[n - 1]):
            n -= 1
    return __kz_stueck(s, a, n)
''',
    "strip_mit": '''
def __kz_strip_mit(s, z, art):
    a = 0
    n = len(s)
    if art != 2:
        while a < n and __kz_in_i(s[a], z):
            a += 1
    if art != 1:
        while n > a and __kz_in_i(s[n - 1], z):
            n -= 1
    return __kz_stueck(s, a, n)
''',
    "klein": '''
def __kz_klein(s):
    n = len(s)
    r = [0] * n
    for i in range(n):
        c = s[i]
        if c >= 128:
            raise
        if c >= 65 and c <= 90:
            c = c + 32
        r[i] = c
    return r
''',
    "gross": '''
def __kz_gross(s):
    n = len(s)
    r = [0] * n
    for i in range(n):
        c = s[i]
        if c >= 128:
            raise
        if c >= 97 and c <= 122:
            c = c - 32
        r[i] = c
    return r
''',
    "tausch": '''
def __kz_tausch(s):
    n = len(s)
    r = [0] * n
    for i in range(n):
        c = s[i]
        if c >= 128:
            raise
        if c >= 97 and c <= 122:
            c = c - 32
        elif c >= 65 and c <= 90:
            c = c + 32
        r[i] = c
    return r
''',
    "gross_erst": '''
def __kz_gross_erst(s):
    r = __kz_klein(s)
    if len(r) > 0 and r[0] >= 97 and r[0] <= 122:
        r[0] = r[0] - 32
    return r
''',
    "titel": '''
def __kz_titel(s):
    n = len(s)
    r = [0] * n
    vorher = 0
    for i in range(n):
        c = s[i]
        if c >= 128:
            raise
        if (c >= 65 and c <= 90) or (c >= 97 and c <= 122):
            if vorher == 1 and c <= 90:
                c = c + 32
            if vorher == 0 and c >= 97:
                c = c - 32
            vorher = 1
        else:
            vorher = 0
        r[i] = c
    return r
''',
    "ist_ziffern": '''
def __kz_ist_ziffern(s):
    n = len(s)
    if n == 0:
        return 0
    for i in range(n):
        c = s[i]
        if c >= 128:
            raise
        if c < 48 or c > 57:
            return 0
    return 1
''',
    "ist_buchstaben": '''
def __kz_ist_buchstaben(s):
    n = len(s)
    if n == 0:
        return 0
    for i in range(n):
        c = s[i]
        if c >= 128:
            raise
        if not ((c >= 65 and c <= 90) or (c >= 97 and c <= 122)):
            return 0
    return 1
''',
    "ist_alnum": '''
def __kz_ist_alnum(s):
    n = len(s)
    if n == 0:
        return 0
    for i in range(n):
        c = s[i]
        if c >= 128:
            raise
        if not ((c >= 65 and c <= 90) or (c >= 97 and c <= 122) or (c >= 48 and c <= 57)):
            return 0
    return 1
''',
    "ist_leerraum": '''
def __kz_ist_leerraum(s):
    n = len(s)
    if n == 0:
        return 0
    for i in range(n):
        if __kz_ist_leer(s[i]) == 0:
            return 0
    return 1
''',
    "ist_gross": '''
def __kz_ist_gross(s):
    gross = 0
    for i in range(len(s)):
        c = s[i]
        if c >= 128:
            raise
        if c >= 97 and c <= 122:
            return 0
        if c >= 65 and c <= 90:
            gross = 1
    return gross
''',
    "ist_klein": '''
def __kz_ist_klein(s):
    klein = 0
    for i in range(len(s)):
        c = s[i]
        if c >= 128:
            raise
        if c >= 65 and c <= 90:
            return 0
        if c >= 97 and c <= 122:
            klein = 1
    return klein
''',
    "ist_ascii": '''
def __kz_ist_ascii(s):
    for i in range(len(s)):
        if s[i] >= 128:
            return 0
    return 1
''',
    "finden": '''
def __kz_finden(s, a):
    n = len(s)
    m = len(a)
    for i in range(n - m + 1):
        j = 0
        while j < m and s[i + j] == a[j]:
            j += 1
        if j == m:
            return i
    return -1
''',
    "rfinden": '''
def __kz_rfinden(s, a):
    n = len(s)
    m = len(a)
    i = n - m
    while i >= 0:
        j = 0
        while j < m and s[i + j] == a[j]:
            j += 1
        if j == m:
            return i
        i -= 1
    return -1
''',
    "stelle_text": '''
def __kz_stelle_text(s, a):
    i = __kz_finden(s, a)
    if i < 0:
        raise
    return i
''',
    "rstelle_text": '''
def __kz_rstelle_text(s, a):
    i = __kz_rfinden(s, a)
    if i < 0:
        raise
    return i
''',
    "zaehlen": '''
def __kz_zaehlen(s, a):
    n = len(s)
    m = len(a)
    if m == 0:
        return n + 1
    z = 0
    i = 0
    while i <= n - m:
        j = 0
        while j < m and s[i + j] == a[j]:
            j += 1
        if j == m:
            z += 1
            i += m
        else:
            i += 1
    return z
''',
    "partition": '''
def __kz_partition(s, a):
    m = len(a)
    if m == 0:
        raise
    n = len(s)
    i = __kz_finden(s, a)
    if i < 0:
        return [__kz_stueck(s, 0, n), [0] * 0, [0] * 0]
    return [__kz_stueck(s, 0, i), __kz_stueck(s, i, i + m), __kz_stueck(s, i + m, n)]
''',
    "rpartition": '''
def __kz_rpartition(s, a):
    m = len(a)
    if m == 0:
        raise
    n = len(s)
    i = __kz_rfinden(s, a)
    if i < 0:
        return [[0] * 0, [0] * 0, __kz_stueck(s, 0, n)]
    return [__kz_stueck(s, 0, i), __kz_stueck(s, i, i + m), __kz_stueck(s, i + m, n)]
''',
    "ohne_vorne": '''
def __kz_ohne_vorne(s, p):
    if __kz_beginnt(s, p):
        return __kz_stueck(s, len(p), len(s))
    return __kz_stueck(s, 0, len(s))
''',
    "ohne_hinten": '''
def __kz_ohne_hinten(s, p):
    if len(p) > 0 and __kz_endet(s, p):
        return __kz_stueck(s, 0, len(s) - len(p))
    return __kz_stueck(s, 0, len(s))
''',
    "ersetzen": '''
def __kz_ersetzen(s, a, b, k):
    n = len(s)
    m = len(a)
    p = len(b)
    if k < 0:
        k = n + 1
    z = 0
    if m == 0:
        z = n + 1
        if z > k:
            z = k
    else:
        i = 0
        while i <= n - m and z < k:
            j = 0
            while j < m and s[i + j] == a[j]:
                j += 1
            if j == m:
                z += 1
                i += m
            else:
                i += 1
    r = [0] * (n + z * (p - m))
    o = 0
    i = 0
    t = 0
    if m == 0:
        while i <= n:
            if t < z:
                for q in range(p):
                    r[o] = b[q]
                    o += 1
                t += 1
            if i < n:
                r[o] = s[i]
                o += 1
            i += 1
        return r
    while i < n:
        if t < z and i <= n - m:
            j = 0
            while j < m and s[i + j] == a[j]:
                j += 1
            if j == m:
                for q in range(p):
                    r[o] = b[q]
                    o += 1
                i += m
                t += 1
                continue
        r[o] = s[i]
        o += 1
        i += 1
    return r
''',
    "teilen": '''
def __kz_teilen(s, a, k):
    n = len(s)
    m = len(a)
    if m == 0:
        raise
    if k < 0:
        k = n + 1
    z = 0
    i = 0
    while i <= n - m and z < k:
        j = 0
        while j < m and s[i + j] == a[j]:
            j += 1
        if j == m:
            z += 1
            i += m
        else:
            i += 1
    r = [0] * (z + 1)
    i = 0
    anfang = 0
    t = 0
    while t < z:
        j = 0
        while j < m and s[i + j] == a[j]:
            j += 1
        if j == m:
            r[t] = __kz_stueck(s, anfang, i)
            t += 1
            i += m
            anfang = i
        else:
            i += 1
    r[z] = __kz_stueck(s, anfang, n)
    return r
''',
    "teilen_leer": '''
def __kz_teilen_leer(s, k):
    n = len(s)
    if k < 0:
        k = n + 1
    r = __kz_neu(4)
    z = 0
    i = 0
    while k > 0:
        k -= 1
        while i < n and __kz_ist_leer(s[i]):
            i += 1
        if i == n:
            break
        j = i
        i += 1
        while i < n and __kz_ist_leer(s[i]) == 0:
            i += 1
        if z == len(r):
            r = __kz_wachsen(r)
        r[z] = __kz_stueck(s, j, i)
        z += 1
    if i < n:
        while i < n and __kz_ist_leer(s[i]):
            i += 1
        if i != n:
            if z == len(r):
                r = __kz_wachsen(r)
            r[z] = __kz_stueck(s, i, n)
            z += 1
    return __kz_vorne(r, z)
''',
    "zeilen": '''
def __kz_zeilen(s):
    n = len(s)
    r = __kz_neu(4)
    z = 0
    i = 0
    while i < n:
        j = i
        while i < n and __kz_zeilengrenze(s[i]) == 0:
            i += 1
        e = i
        if i < n:
            if s[i] == 13 and i + 1 < n and s[i + 1] == 10:
                i += 2
            else:
                i += 1
        if z == len(r):
            r = __kz_wachsen(r)
        r[z] = __kz_stueck(s, j, e)
        z += 1
    return __kz_vorne(r, z)
''',
    "verbinden": '''
def __kz_verbinden(sep, a):
    n = len(a)
    m = len(sep)
    g = 0
    for i in range(n):
        g += len(a[i])
    if n > 0:
        g += m * (n - 1)
    r = [0] * g
    o = 0
    for i in range(n):
        if i > 0:
            for q in range(m):
                r[o] = sep[q]
                o += 1
        x = a[i]
        for q in range(len(x)):
            r[o] = x[q]
            o += 1
    return r
''',
    "zfill": '''
def __kz_zfill(s, w):
    n = len(s)
    if w <= n:
        return __kz_stueck(s, 0, n)
    r = [0] * w
    p = w - n
    a = 0
    if n > 0 and (s[0] == 43 or s[0] == 45):
        r[0] = s[0]
        a = 1
    for i in range(p):
        r[a + i] = 48
    for i in range(a, n):
        r[p + i] = s[i]
    return r
''',
    "buendig": '''
def __kz_buendig(s, w, f, art):
    n = len(s)
    if w <= n:
        return __kz_stueck(s, 0, n)
    marg = w - n
    links = 0
    if art == 1:
        links = marg
    if art == 2:
        links = marg // 2 + (marg & w & 1)
    r = [0] * w
    for i in range(w):
        r[i] = f
    for i in range(n):
        r[links + i] = s[i]
    return r
''',
}
_HILFEN.update({k: v.lstrip("\n") for k, v in _HILFEN_TEXT.items()})


# ------------------------------------------------------------------------- 6. Wachsende Listen (Paket 2b)
# Eine Liste, die die Funktion selbst neu anlegt (Literal, Comprehension, list()/sorted(), +, *, Teilbereich, split …) und
# nirgends weitergibt (kein Alias, kein Element eines Behälters, kein Argument einer eigenen Funktion), darf wachsen: Puffer
# im Heap plus Zähler `__kz_n_<name>`; append/extend/insert/pop/clear/reverse/sort/remove und += ändern Puffer und Zähler.
# Jede andere Lesestelle bekommt eine Kopie genau der Länge (`__kz_vorne`) -- weil niemand sonst die Liste hält, sieht
# niemand den Unterschied. Eine `return`-Anweisung darf alles (danach ändert die Funktion nichts mehr). Eine veränderte
# Liste, die diese Bedingungen nicht erfüllt (Parameter, Alias, weitergegeben), wird mit Grund abgelehnt.

METHODEN_LISTE_AENDERND = {"append", "extend", "insert", "pop", "clear", "reverse", "sort", "remove"}
METHODEN = METHODEN | METHODEN_LISTE_AENDERND
_FRISCH_AUFRUFE = {"list", "sorted"}
_FRISCH_METHODEN = {"split", "splitlines", "copy"}


def _frisch(e: ast.expr) -> bool:
    """Legt der Ausdruck eine neue Liste an (kein Alias einer bestehenden)?"""
    if isinstance(e, (ast.List, ast.ListComp)):
        return True
    if isinstance(e, ast.BinOp) and isinstance(e.op, (ast.Add, ast.Mult)):
        return True
    if isinstance(e, ast.Subscript) and isinstance(e.slice, ast.Slice):
        return True
    if isinstance(e, ast.IfExp):
        return _frisch(e.body) and _frisch(e.orelse)
    if isinstance(e, ast.Call):
        if isinstance(e.func, ast.Name):
            return e.func.id in _FRISCH_AUFRUFE or e.func.id.startswith(PRAEFIX)
        if isinstance(e.func, ast.Attribute):
            return e.func.attr in _FRISCH_METHODEN
    return False


def _wachsende_listen(f: ast.FunctionDef, typen: Any) -> tuple[set[str], dict[str, str]]:
    """Die Namen der Funktion, die als wachsende Listen abgesenkt werden, und für jede andere veränderte Liste der Grund."""
    params = {a.arg for a in f.args.args + f.args.posonlyargs}
    globale = {n for k in ast.walk(f) if isinstance(k, (ast.Global, ast.Nonlocal)) for n in k.names}
    kandidaten: set[str] = set()
    for k in ast.walk(f):
        if isinstance(k, ast.Call) and isinstance(k.func, ast.Attribute) and k.func.attr in METHODEN_LISTE_AENDERND \
                and isinstance(k.func.value, ast.Name):
            kandidaten.add(k.func.value.id)
        if isinstance(k, ast.AugAssign) and isinstance(k.target, ast.Name) and isinstance(k.op, ast.Add):
            tz = typen.namen[f.name].get(k.target.id)
            if isinstance(tz, tuple) and tz[0] == "list":
                kandidaten.add(k.target.id)
    eltern: dict[int, ast.AST] = {}
    for k in ast.walk(f):
        for kind in ast.iter_child_nodes(k):
            eltern[id(kind)] = k
    gut: set[str] = set()
    gruende: dict[str, str] = {}
    for x in sorted(kandidaten):
        tx = typen.namen[f.name].get(x)
        if x in params:
            gruende[x] = f"{x} ist ein Parameter (die Änderung sähe der Aufrufer)"
        elif x in globale:
            gruende[x] = f"{x} ist global"
        elif not (isinstance(tx, tuple) and tx[0] == "list"):
            gruende[x] = f"{x}: {name(tx)} ist keine Liste"
        else:
            grund = _bleibt_lokal(f, x, eltern)
            if grund:
                gruende[x] = grund
            else:
                gut.add(x)
    return gut, gruende


def _veraendert(stmts: list[ast.stmt], x: str) -> bool:
    """Ändert der Block die Liste x an Ort und Stelle (verändernde Methode, +=, Elementzuweisung)?"""
    for s in stmts:
        for k in ast.walk(s):
            if isinstance(k, ast.Subscript) and isinstance(k.ctx, (ast.Store, ast.Del))                     and isinstance(k.value, ast.Name) and k.value.id == x:
                return True
            if isinstance(k, ast.Call) and isinstance(k.func, ast.Attribute) and k.func.attr in METHODEN_LISTE_AENDERND                     and isinstance(k.func.value, ast.Name) and k.func.value.id == x:
                return True
            if isinstance(k, ast.AugAssign) and isinstance(k.target, ast.Name) and k.target.id == x:
                return True
    return False


def _bleibt_lokal(f: ast.FunctionDef, x: str, eltern: dict[int, ast.AST]) -> str | None:
    """None, wenn die Liste x nur frisch angelegt und nie weitergegeben wird; sonst der Grund."""
    for k in ast.walk(f):
        if not (isinstance(k, ast.Name) and k.id == x):
            continue
        p = eltern.get(id(k))
        if isinstance(k.ctx, ast.Store):
            if isinstance(p, ast.Assign) and len(p.targets) == 1 and p.targets[0] is k:
                if not _frisch(p.value):
                    return f"{x} wird ein Alias zugewiesen (nicht neu angelegt)"
                continue
            if isinstance(p, ast.AnnAssign) and p.target is k and p.value is not None:
                if not _frisch(p.value):
                    return f"{x} wird ein Alias zugewiesen (nicht neu angelegt)"
                continue
            if isinstance(p, ast.AugAssign) and p.target is k:
                continue
            return f"{x} wird anders als durch eine Zuweisung gebunden"
        if not isinstance(k.ctx, ast.Load):
            return f"{x}: del nicht abgebildet"
        # in einer return-Anweisung ist jede Verwendung erlaubt
        a: ast.AST | None = p
        while a is not None and not isinstance(a, (ast.Return, ast.stmt)):
            a = eltern.get(id(a))
        if isinstance(a, ast.Return):
            continue
        kind: ast.AST = k
        while isinstance(p, (ast.IfExp, ast.BoolOp, ast.Starred)) and not (isinstance(p, ast.IfExp) and p.test is kind):
            kind, p = p, eltern.get(id(p))
        if isinstance(p, (ast.List, ast.Tuple, ast.Set, ast.Dict)):
            return f"{x} wird Element eines Behälters"
        if isinstance(p, (ast.Assign, ast.AnnAssign)) and p.value is kind:
            return f"{x} wird einem anderen Namen zugewiesen (Alias)"
        if isinstance(p, ast.Call) and kind is not p.func:
            if isinstance(p.func, ast.Name) and not p.func.id.startswith(PRAEFIX) and p.func.id not in _EINGEBAUT:
                return f"{x} wird an {p.func.id}() übergeben"
            if isinstance(p.func, ast.Attribute) and p.func.attr in ("append", "insert"):
                return f"{x} wird in eine andere Liste gelegt"
        if isinstance(p, ast.keyword):
            return f"{x} als Schlüsselwort-Argument"
    return None

_HILFEN.update({
    "idx": ("def __kz_idx(i, n):\n    if i < 0:\n        i = i + n\n    if i < 0 or i >= n :\n        raise\n    return i\n"),
    "anhaengen_alle": ("def __kz_anhaengen_alle(x, n, t):\n    m = len(t)\n    if n + m > len(x):\n"
                       "        s = [0] * (2 * (n + m) + 1)\n        for i in range(n):\n            s[i] = x[i]\n        x = s\n"
                       "    for i in range(m):\n        x[n + i] = t[i]\n    return x\n"),
    "einfuegen": ("def __kz_einfuegen(x, n, i, v):\n    if i < 0:\n        i = i + n\n        if i < 0:\n            i = 0\n"
                  "    if i > n :\n        i = n\n    if n == len(x):\n        x = __kz_wachsen(x)\n    j = n\n"
                  "    while j > i :\n        x[j] = x[j - 1]\n        j -= 1\n    x[i] = v\n    return x\n"),
    "entnehmen": ("def __kz_entnehmen(x, n, i):\n    if i < 0:\n        i = i + n\n    if i < 0 or i >= n :\n        raise\n"
                  "    v = x[i]\n    for j in range(i, n - 1):\n        x[j] = x[j + 1]\n    return v\n"),
    "umkehren": ("def __kz_umkehren(x, n):\n    i = 0\n    j = n - 1\n    while i < j :\n        t = x[i]\n        x[i] = x[j]\n"
                 "        x[j] = t\n        i += 1\n        j -= 1\n"),
})


# ------------------------------------------------------------------------- 7. Ganzzahlige Eingebaute (Paket 3)
METHODEN_ZAHL = {"bit_length", "bit_count"}
METHODEN = METHODEN | METHODEN_ZAHL
#: math-Funktionen über ganze Zahlen (Python-Semantik; negative Eingaben, wo Python ValueError wirft: Abbruch)
MATHE_GANZ = {"gcd", "lcm", "isqrt", "factorial", "comb", "perm", "prod"}
_HILFEN.update({k: v.lstrip("\n") for k, v in {
    "ggt": '''
def __kz_ggt(a, b):
    if a < 0:
        a = 0 - a
    if b < 0:
        b = 0 - b
    while b != 0:
        t = a % b
        a = b
        b = t
    return a
''',
    "kgv": '''
def __kz_kgv(a, b):
    if a == 0 or b == 0:
        return 0
    r = a // __kz_ggt(a, b) * b
    if r < 0:
        r = 0 - r
    return r
''',
    "betrag": "def __kz_betrag(a):\n    if a < 0:\n        return 0 - a\n    return a\n",
    "isqrt": '''
def __kz_isqrt(n):
    if n < 0:
        raise
    if n == 0:
        return 0
    x = n
    y = (x + 1) // 2
    while y < x:
        x = y
        y = (x + n // x) // 2
    return x
''',
    "fakultaet": '''
def __kz_fakultaet(n):
    if n < 0:
        raise
    r = 1
    for i in range(2, n + 1):
        r = r * i
    return r
''',
    "komb": '''
def __kz_komb(n, k):
    if n < 0 or k < 0:
        raise
    if k > n:
        return 0
    if k > n - k:
        k = n - k
    r = 1
    for i in range(k):
        r = r * (n - i) // (i + 1)
    return r
''',
    "perm": '''
def __kz_perm(n, k):
    if n < 0 or k < 0:
        raise
    if k > n:
        return 0
    r = 1
    for i in range(k):
        r = r * (n - i)
    return r
''',
    "produkt": "def __kz_produkt(a, s):\n    r = s\n    for i in range(len(a)):\n        r = r * a[i]\n    return r\n",
    "divmod": "def __kz_divmod(a, b):\n    r = [0] * 2\n    r[0] = a // b\n    r[1] = a % b\n    return r\n",
    "pot": '''
def __kz_pot(a, b):
    if b < 0:
        raise
    r = 1
    while b > 0:
        if b % 2 == 1:
            r = r * a
        b = b // 2
        if b > 0:
            a = a * a
    return r
''',
    "invers": '''
def __kz_invers(a, m):
    if m < 0:
        m = 0 - m
    a = a % m
    t0 = 0
    t1 = 1
    r0 = m
    r1 = a
    while r1 != 0:
        q = r0 // r1
        t = r0 - q * r1
        r0 = r1
        r1 = t
        t = t0 - q * t1
        t0 = t1
        t1 = t
    if r0 != 1:
        raise
    return t0 % m
''',
    "potmod": '''
def __kz_potmod(a, b, m):
    if m == 0:
        raise
    if b < 0:
        a = __kz_invers(a, m)
        b = 0 - b
    x = a % m
    r = 1 % m
    while b > 0:
        if b % 2 == 1:
            r = r * x % m
        b = b // 2
        if b > 0:
            x = x * x % m
    return r
''',
    "fmt_ganz": '''
def __kz_fmt_ganz(n, b, gr, g, sep, vz, pf, f, w, art):
    m = n
    neg = 0
    if n < 0:
        m = 0 - n
        neg = 1
    k = 1
    x = m // b
    while x > 0:
        x = x // b
        k += 1
    s = 0
    if g > 0:
        s = (k - 1) // g
    nz = k + s
    vl = 0
    if neg == 1 or vz > 0:
        vl = 1
    np = len(pf)
    gesamt = vl + np + nz
    pad = 0
    if w > gesamt:
        pad = w - gesamt
    links = 0
    mitte = 0
    if art == 1:
        links = pad
    if art == 2:
        links = pad // 2
    if art == 3:
        mitte = pad
    r = [0] * (gesamt + pad)
    i = 0
    while i < links:
        r[i] = f
        i += 1
    if vl == 1:
        if neg == 1:
            r[i] = 45
        elif vz == 1:
            r[i] = 43
        else:
            r[i] = 32
        i += 1
    for j in range(np):
        r[i] = pf[j]
        i += 1
    for j in range(mitte):
        r[i] = f
        i += 1
    e = i + nz - 1
    c = 0
    while e >= i:
        if g > 0 and c == g:
            r[e] = sep
            e -= 1
            c = 0
        d = m % b
        if d < 10:
            r[e] = 48 + d
        elif gr == 1:
            r[e] = 55 + d
        else:
            r[e] = 87 + d
        m = m // b
        c += 1
        e -= 1
    i = i + nz
    while i < gesamt + pad:
        r[i] = f
        i += 1
    return r
''',
    "fmt_text": '''
def __kz_fmt_text(s, gen, f, w, art):
    n = len(s)
    if gen >= 0 and gen < n:
        n = gen
    pad = 0
    if w > n:
        pad = w - n
    links = 0
    if art == 1:
        links = pad
    if art == 2:
        links = pad // 2
    r = [0] * (n + pad)
    for i in range(n + pad):
        r[i] = f
    for i in range(n):
        r[links + i] = s[i]
    return r
''',
    "repr_text": '''
def __kz_repr_text(s):
    n = len(s)
    q = 39
    e1 = 0
    e2 = 0
    for i in range(n):
        if s[i] == 39:
            e1 = 1
        if s[i] == 34:
            e2 = 1
    if e1 == 1 and e2 == 0:
        q = 34
    k = 2
    for i in range(n):
        c = s[i]
        if c >= 128:
            raise
        if c == 92 or c == q or c == 9 or c == 10 or c == 13:
            k += 2
        elif c < 32 or c == 127:
            k += 4
        else:
            k += 1
    r = [0] * k
    r[0] = q
    j = 1
    for i in range(n):
        c = s[i]
        if c == 92 or c == q:
            r[j] = 92
            r[j + 1] = c
            j += 2
        elif c == 9:
            r[j] = 92
            r[j + 1] = 116
            j += 2
        elif c == 10:
            r[j] = 92
            r[j + 1] = 110
            j += 2
        elif c == 13:
            r[j] = 92
            r[j + 1] = 114
            j += 2
        elif c < 32 or c == 127:
            r[j] = 92
            r[j + 1] = 120
            r[j + 2] = 48 + c // 16
            d = c % 16
            if d < 10:
                r[j + 3] = 48 + d
            else:
                r[j + 3] = 87 + d
            j += 4
        else:
            r[j] = c
            j += 1
    r[k - 1] = q
    return r
''',
    "basis_text": '''
def __kz_basis_text(n, b, p):
    m = n
    v = 0
    if n < 0:
        m = 0 - n
        v = 1
    k = 1
    x = m // b
    while x > 0:
        x = x // b
        k += 1
    r = [0] * (k + v + 2)
    i = 0
    if v == 1:
        r[0] = 45
        i = 1
    r[i] = 48
    r[i + 1] = p
    j = k + v + 1
    while j >= i + 2:
        d = m % b
        if d < 10:
            r[j] = 48 + d
        else:
            r[j] = 87 + d
        m = m // b
        j -= 1
    return r
''',
    "text_zahl_basis": '''
def __kz_text_zahl_basis(s, b):
    n = len(s)
    a = 0
    while a < n and __kz_ist_leer(s[a]):
        a += 1
    while n > a and __kz_ist_leer(s[n - 1]):
        n -= 1
    v = 1
    if a < n and (s[a] == 43 or s[a] == 45):
        if s[a] == 45:
            v = -1
        a += 1
    vorher = 0
    if n - a >= 2 and s[a] == 48:
        c = s[a + 1]
        if c >= 65 and c <= 90:
            c = c + 32
        if (b == 16 and c == 120) or (b == 8 and c == 111) or (b == 2 and c == 98):
            a += 2
            vorher = 1
    if a >= n:
        raise
    w = 0
    ziffer = 0
    while a < n:
        c = s[a]
        if c == 95:
            if vorher != 1 or a + 1 >= n:
                raise
            vorher = 2
        else:
            d = 99
            if c >= 48 and c <= 57:
                d = c - 48
            elif c >= 97 and c <= 122:
                d = c - 87
            elif c >= 65 and c <= 90:
                d = c - 55
            if d >= b:
                raise
            w = w * b + d
            vorher = 1
            ziffer = 1
        a += 1
    if vorher != 1 or ziffer == 0:
        raise
    return v * w
''',
    "bitlaenge": "def __kz_bitlaenge(x):\n    if x < 0:\n        x = 0 - x\n    n = 0\n    while x > 0:\n        x = x // 2\n        n += 1\n    return n\n",
    "bitzahl": ("def __kz_bitzahl(x):\n    if x < 0:\n        x = 0 - x\n    n = 0\n    while x > 0:\n        n += x % 2\n"
                "        x = x // 2\n    return n\n"),
}.items()})


def _vgl_hilfe(fo: str) -> str:
    """Lexikographischer Vergleich zweier Folgen der Form fo ('Li', 'LLi', …): -1, 0 oder 1."""
    innen = fo[1:]
    if innen == "i":
        ungleich = ("        if a[i] != b[i]:\n            if a[i] < b[i]:\n                return -1\n            return 1\n")
    else:
        ungleich = (f"        c = __kz_vgl_{innen}(a[i], b[i])\n        if c != 0:\n            return c\n")
    return (f"def __kz_vgl_{fo}(a, b):\n    n = len(a)\n    m = len(b)\n    i = 0\n    while i < n and i < m :\n"
            + ungleich + "        i += 1\n    if n < m :\n        return -1\n    if n > m :\n        return 1\n    return 0\n")


#: Modus ausnahmen (Owner 22.12.2026 22:2x): die Python-Art, mit der eine Laufzeithilfe abbricht -- dieselbe, die Python an
#: der ersetzten Stelle wirft. `GRENZE_NAME`: Python wirft dort nicht (Nicht-ASCII bei Groß/Klein, pow mit negativem
#: Exponenten rechnet Gleitkomma) -- eine Grenze der Maschine, die kein except fängt. `fehler` (TypeError oder ValueError
#: je Aufrufstelle) bleibt ohne Art: unbestimmt. Ohne Modus ausnahmen übersetzt `struktur` jedes raise gleich (bitgleich).
GRENZE_NAME = f"{PRAEFIX}grenze"
HILFE_AUSNAHME: dict[str, str] = {
    **dict.fromkeys(("teil", "chr", "bereich", "text_zahl", "text_zahl_basis", "stelle_text", "rstelle_text", "partition",
                     "rpartition", "teilen", "isqrt", "fakultaet", "komb", "perm", "invers", "potmod"), "ValueError"),
    **dict.fromkeys(("idx", "entnehmen"), "IndexError"),
    "ord": "TypeError",
    **dict.fromkeys(("klein", "gross", "tausch", "titel", "ist_ziffern", "ist_buchstaben", "ist_alnum", "ist_gross",
                     "ist_klein", "repr_text", "pot"), GRENZE_NAME),
}
#: dynamisch gebaute Hilfen (`art_form`): die Art hängt an `art`
HILFE_AUSNAHME_ART: dict[str, str] = {"min": "ValueError", "max": "ValueError", "entfernen": "ValueError",
                                      "stelle": "ValueError"}


def hilfe_ausnahme(name_: str) -> str | None:
    """Die Python-Art, mit der die Laufzeithilfe `name_` (ohne Präfix) abbricht; None: unbestimmt oder ohne Abbruch."""
    if name_ in HILFE_AUSNAHME:
        return HILFE_AUSNAHME[name_]
    if name_ in _HILFEN:
        return None
    return HILFE_AUSNAHME_ART.get(name_.rpartition("_")[0])


def _hilfe_quelle(name_: str) -> str:
    """Die Quelle der Laufzeithilfe `name_` (ohne Präfix), jedes nackte `raise` mit seiner Python-Art (`hilfe_ausnahme`)."""
    import re

    quelle = _hilfe_quelle_roh(name_)
    art = hilfe_ausnahme(name_)
    return quelle if art is None else re.sub(r"(?m)^(\s*)raise\s*$", rf"\1raise {art}", quelle)


def _hilfe_quelle_roh(name_: str) -> str:
    """Die Quelle der Laufzeithilfe `name_` (ohne Präfix)."""
    if name_ in _HILFEN:
        return _HILFEN[name_]
    art, _, fo = name_.rpartition("_")
    if art == "vgl":
        return _vgl_hilfe(fo)
    gleich = "a[i] == x" if fo == "i" else f"__kz_vgl_{fo}(a[i], x) == 0"
    kleiner = "a[i] < m" if fo == "i" else f"__kz_vgl_{fo}(a[i], m) < 0"
    groesser = "a[i] > m" if fo == "i" else f"__kz_vgl_{fo}(a[i], m) > 0"
    if art == "in":
        return (f"def __kz_in_{fo}(x, a):\n    for i in range(len(a)):\n        if {gleich}:\n            return 1\n"
                "    return 0\n")
    if art in ("min", "max"):
        bed = kleiner if art == "min" else groesser
        return (f"def __kz_{art}_{fo}(a):\n    if len(a) == 0:\n        raise\n    m = a[0]\n    for i in range(1, len(a)):\n"
                f"        if {bed}:\n            m = a[i]\n    return m\n")
    if art in ("min2", "max2"):
        bed = f"__kz_vgl_{fo}(b, a) < 0" if art == "min2" else f"__kz_vgl_{fo}(b, a) > 0"
        return f"def __kz_{art}_{fo}(a, b):\n    if {bed}:\n        return b\n    return a\n"
    if art == "anzahl":
        return (f"def __kz_anzahl_{fo}(a, x):\n    z = 0\n    for i in range(len(a)):\n        if {gleich}:\n"
                "            z += 1\n    return z\n")
    if art == "entfernen":
        g = gleich.replace("a[i]", "x[i]").replace(", x)", ", v)").replace("== x", "== v")
        return (f"def __kz_entfernen_{fo}(x, n, v):\n    for i in range(n):\n        if {g}:\n"
                "            for j in range(i, n - 1):\n                x[j] = x[j + 1]\n            return 0\n    raise\n")
    if art == "stelle":
        return (f"def __kz_stelle_{fo}(a, x):\n    for i in range(len(a)):\n        if {gleich}:\n            return i\n"
                "    raise\n")
    if art == "sortiert":
        vor = "r[j] > v" if fo == "i" else f"__kz_vgl_{fo}(r[j], v) > 0"
        nach = "r[j] < v" if fo == "i" else f"__kz_vgl_{fo}(r[j], v) < 0"
        return (f"def __kz_sortiert_{fo}(a, rueck):\n    n = len(a)\n    r = [0] * n\n    for i in range(n):\n        r[i] = a[i]\n"
                "    for i in range(1, n):\n        v = r[i]\n        j = i - 1\n"
                f"        while j >= 0 and ((rueck == 0 and {vor}) or (rueck != 0 and {nach})):\n"
                "            r[j + 1] = r[j]\n            j -= 1\n        r[j + 1] = v\n    return r\n")
    if art == "zeige":
        if fo == "i":
            return "def __kz_zeige_i(x):\n    zahl(x)\n"
        return (f"def __kz_zeige_{fo}(x):\n    zahl(len(x))\n    for i in range(len(x)):\n        text(' ')\n"
                f"        __kz_zeige_{fo[1:]}(x[i])\n")
    raise StrukturFehler(None, f"Laufzeithilfe {name_} unbekannt")


def _hilfen_mit_abhaengigen(namen: set[str]) -> list[str]:
    """Die Quellen der Hilfen samt der Hilfen, die sie selbst rufen (in fester Reihenfolge)."""
    offen = sorted(namen)
    fertig: dict[str, str] = {}
    while offen:
        n = offen.pop()
        if n in fertig:
            continue
        q = _hilfe_quelle(n[len(PRAEFIX):])
        fertig[n] = q
        for k in ast.walk(ast.parse(q)):
            if isinstance(k, ast.Call) and isinstance(k.func, ast.Name) and k.func.id.startswith(PRAEFIX) \
                    and k.func.id not in fertig and k.func.id != n:
                offen.append(k.func.id)
    return [fertig[n] for n in sorted(fertig)]


# ------------------------------------------------------------------------------------------------- Einstieg

def absenken(quelle: str) -> str:
    """Quelle mit Folgen, Text und Typprüfungen -> Quelle im Modus listen (mit den nötigen Laufzeithilfen)."""
    try:
        baum = ast.parse(quelle)
    except SyntaxError as fehler:
        raise StrukturFehler(None, f"Zeile {fehler.lineno}: {fehler.msg}") from fehler
    for k in ast.walk(baum):
        if isinstance(k, ast.FunctionDef) and k.name.startswith(PRAEFIX):
            raise StrukturFehler(k, f"Namen mit {PRAEFIX} sind der Absenkung vorbehalten")
    modulnamen = {k.name for k in baum.body if isinstance(k, ast.FunctionDef)}
    for k in baum.body:
        if not isinstance(k, ast.FunctionDef):
            modulnamen |= {n.id for n in ast.walk(k) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
    heben = _Heben(modulnamen)
    for k in baum.body:
        if isinstance(k, ast.FunctionDef):
            heben.funktion(k)
    heben.lokal = [set()]                     # Modulebene: alle Namen sind global
    oben = [heben.visit(k) for k in baum.body if not isinstance(k, ast.FunctionDef)]
    fdefs = [k for k in baum.body if isinstance(k, ast.FunctionDef)]
    # gehobene Funktionen vor ihre Nutzer (die Reihenfolge der Definitionen spielt für den Übersetzer keine Rolle)
    baum.body = heben.neu + fdefs + oben
    ast.fix_missing_locations(baum)
    typen = _Typen(baum)
    typen.loesen()
    ab = _Absenken(typen)
    neu: list[ast.stmt] = []
    for k in baum.body:
        if isinstance(k, ast.FunctionDef):
            ab.b = k.name
            ab.wachsend, ab.nicht_wachsend = _wachsende_listen(k, typen)
            k.body = ab.block(k.body) or [ast.Pass()]
            for a in k.args.args + k.args.posonlyargs:
                # nur `float` bleibt: daran typisiert der Übersetzer im Modus gleitkomma seine Parameter
                gk = typen.namen[k.name].get(a.arg) == FLOAT
                a.annotation = ast.Name(id="float", ctx=ast.Load()) if gk else None
            k.returns = None
            neu.append(k)
    ab.b = ""
    ab.wachsend, ab.nicht_wachsend = set(), {}
    for k in baum.body:
        if not isinstance(k, ast.FunctionDef):
            neu.extend(ab.block([k]))
    baum.body = neu
    ast.fix_missing_locations(baum)
    hilfen = _hilfen_mit_abhaengigen(ab.hilfen)
    return "\n\n".join([*hilfen, ast.unparse(baum)]) + "\n"


__all__ = ["absenken", "annotation_von", "aus_annotation", "form", "ist_folge"]
