# SPDX-License-Identifier: Apache-2.0
"""Syntax-Hervorhebung der KAIZEN-IDE, ohne Wirt: Text -> Spans (zeile, spalte, laenge, klasse).

Antwortform und Klassen wie der Vertrag `zenith.text.hervorhebung/1` (Zeile und Spalte ab 0 in Codepunkten, ein Span geht nie
über ein Zeilenende, Spans überlappen nie), damit die Oberfläche am eigenen Programm und am ZENITH-Kern gleich zeichnet. Hier
stehen nur die Sprachen, die KAIZEN selbst zeigt: KAIZEN-Instruktionen, Python, JavaScript, C und Verwandte, HTML, CSS und die
Skriptsprachen. Unbekannte Sprache heißt `text` ohne Span -- gezeigt wird dann Klartext.
"""
from __future__ import annotations

import re
from typing import Any

SCHEMA = "zenith.text.hervorhebung/1"
MAX_BYTES = 1024 * 1024
MAX_SPANS = 200_000

_PY = ("False None True and as assert async await break case class continue def del elif else except finally for from global if "
       "import in is lambda match nonlocal not or pass raise return try while with yield").split()
_JS = ("async await break case catch class const continue default delete do else export extends false finally for from function "
       "if import in instanceof let new null of return super switch this throw true try typeof undefined var void while yield").split()
_C = ("auto bool break case char const continue default do double else enum extern float for goto if inline int int32_t int64_t long "
      "register return short signed sizeof static struct switch typedef uint32_t uint64_t uint8_t union unsigned void volatile while").split()
_SH = ("begin break case catch continue do done echo elif else end esac exit fi for foreach function goto if in param process return "
       "set setlocal then throw trap try until while").split()

_ZAHLEN = r"(?P<hex>\b0[xX][0-9A-Fa-f_]+)|(?P<flt>\b\d+\.\d+(?:[eE][+-]?\d+)?\b)|(?P<int>\b\d[\d_]*\b)"
_STR2 = r'"(?:\\.|[^"\\\n])*"'
_STR1 = r"'(?:\\.|[^'\\\n])*'"
_OPZ = r"(?P<opz>[-+*/%=<>!&|^~?:;,.(){}\[\]]+)"


def _muster(kw: list[str], *, kom: str, zeichen: str, pre: str = "", gross: bool = False) -> re.Pattern[str]:
    worte = r"(?P<kw>(?<![\w$.-])(?:" + "|".join(map(re.escape, sorted(kw, key=len, reverse=True))) + r")(?![\w-]))"
    teile = [f"(?P<kom>{kom})", *([f"(?P<pre>{pre})"] if pre else []), f"(?P<str>{zeichen})", worte,
             r"(?P<fn>\b[A-Za-z_]\w*(?=\s*\())", _ZAHLEN, _OPZ]
    return re.compile("|".join(teile), re.IGNORECASE if gross else 0)


_SPRACHEN: dict[str, re.Pattern[str]] = {
    "python": _muster(_PY, kom=r"#[^\n]*", pre=r"(?m:^)[ \t]*@[\w.]+",
                      zeichen=r'[rbfuRBFU]{0,2}(?:"""[\s\S]*?"""|' + r"'''[\s\S]*?'''|" + _STR2 + "|" + _STR1 + ")"),
    "javascript": _muster(_JS, kom=r"//[^\n]*|/\*[\s\S]*?\*/", zeichen=_STR2 + "|" + _STR1 + r"|`(?:\\.|[^`\\])*`"),
    "c": _muster(_C, kom=r"//[^\n]*|/\*[\s\S]*?\*/", pre=r"(?m:^)[ \t]*#[^\n]*", zeichen=_STR2 + "|" + _STR1),
    "shell": _muster(_SH, kom=r"(?m:^)[ \t]*(?:rem\b|::)[^\n]*|(?<![\w$])#[^\n]*|<#[\s\S]*?#>", zeichen=_STR2 + "|" + _STR1, gross=True),
    # KAIZEN: Marke mit Doppelpunkt am Zeilenanfang, Befehl in Großbuchstaben, Operand hinter Doppelpunkt
    "kaizen": re.compile(r"(?P<kom>[;#][^\n]*)|(?P<label>(?m:^)[ \t]*[A-Za-z_]\w*:(?=\s|$))|(?P<kw>\b[A-Z][A-Z0-9_]+\b)"
                         r"|(?P<sprung>@[A-Za-z_]\w*)|" + _ZAHLEN + r"|(?P<str>" + _STR2 + r")|(?P<opz>[:,])"),
    "html": re.compile(r"(?P<kom><!--[\s\S]*?-->)|(?P<pre><!doctype[^>]*>)|(?P<tag></?[A-Za-z][\w-]*|/?>)"
                       r"|(?P<attr>\b[\w-]+(?==[\"']))|(?P<str>" + _STR2 + ")", re.IGNORECASE),
    "css": re.compile(r"(?P<kom>/\*[\s\S]*?\*/)|(?P<str>" + _STR2 + "|" + _STR1 + r")|(?P<attr>[\w-]+(?=\s*:))"
                      r"|(?P<hex>#[0-9A-Fa-f]{3,8}\b)|(?P<flt>\b\d+\.\d+)|(?P<int>\b\d+)|(?P<opz>[{};:,])"),
}
_ALIAS = {"py": "python", "python_skript": "python", "struktur": "python", "js": "javascript", "cpp": "c", "c++": "c", "c99": "c",
          "arduino": "c", "cuda": "c", "asm": "kaizen", "kiz": "kaizen", "bash": "shell", "sh": "shell", "bat": "shell", "cmd": "shell",
          "powershell": "shell", "ps1": "shell", "webseite": "html", "seite": "html"}


def sprachen() -> dict[str, Any]:
    namen = sorted(_SPRACHEN)
    return {"schema": SCHEMA, "max_bytes": MAX_BYTES,
            "sprachen": [{"name": n, "aliase": sorted(a for a, ziel in _ALIAS.items() if ziel == n)} for n in namen]}


def hervorheben(text: str, sprache: str | None = None) -> dict[str, Any]:
    text = str(text).replace("\r\n", "\n")
    if len(text.encode("utf-8")) > MAX_BYTES:
        raise ValueError(f"Text größer als {MAX_BYTES} Byte")
    name = str(sprache or "").strip().lower()
    name = _ALIAS.get(name, name)
    muster = _SPRACHEN.get(name)
    spans: list[list[Any]] = []
    gekappt = False
    if muster is not None:
        zeile, anfang = 0, 0
        for treffer in muster.finditer(text):
            zeile += text.count("\n", anfang, treffer.start())
            anfang = treffer.start()
            spalte = anfang - (text.rfind("\n", 0, anfang) + 1)
            for i, stueck in enumerate(treffer.group(0).split("\n")):
                ab = spalte if i == 0 else 0
                vorn = len(stueck) - len(stueck.lstrip())       # Einrückung gehört nie zu einem Span
                if stueck.strip():
                    spans.append([zeile + i, ab + vorn, len(stueck.strip()), treffer.lastgroup])
            if len(spans) >= MAX_SPANS:
                gekappt = True
                break
    return {"schema": SCHEMA, "sprache": name if muster is not None else "text", "zeilen": text.count("\n") + 1, "spans": spans,
            "gekappt": gekappt}


__all__ = ["MAX_BYTES", "MAX_SPANS", "SCHEMA", "hervorheben", "sprachen"]
