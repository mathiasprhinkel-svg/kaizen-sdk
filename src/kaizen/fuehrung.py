# SPDX-License-Identifier: Apache-2.0
"""Geführte Erzeugung: welche Zeilen dürfen als Nächstes kommen, und was fehlt an einer falschen?

Ein Modell, das KAIZEN Zeile für Zeile schreibt, soll gar keinen ungültigen Befehl wählen können (Ausbauplan, Phase 2).
`zustand` rechnet über alle Wege des bisherigen Anfangs die kleinste Stapeltiefe am Ende aus, `naechste` leitet daraus ab,
welche Befehle, Marken und das Programmende erlaubt sind, und nennt für gesperrte den Grund. `grammatik` liefert dieselbe
Schreibweise als GBNF für Laufzeiten mit grammatikgeführter Ausgabe. `reparatur` sagt zu einem fehlerhaften Programm je
Stelle, was zu ändern ist.

Grenze: Die Führung kennt nur den Aufbau (Stapeltiefe, Sprungziele, Aufrufe, Handler). Ob ein Programm die Aufgabe löst oder
zur Laufzeit durch null teilt, zeigen erst Lauf und Testfälle. Nach einem Aufruf einer noch nicht geschriebenen Marke ist die
Tiefe unbekannt, bis die Marke steht; bis dahin sperrt die Führung dort nichts wegen der Tiefe."""
from __future__ import annotations

import difflib
import math
import re
from typing import Any

from .fremd import katalog, wirkung
from .isa import KaizenDecodeError
from .isa_v5 import MAX_PROGRAM_LENGTH_V5, OPERAND_FIELDS_V5, SPRUNGBEFEHLE, split_operand_v5
from .isa_v6 import EXT_OPERAND_FIELDS, all_instructions
from .verifier import _stack_effect

_MARKE = re.compile(r"[A-Za-z_]\w*")
#: Grenze der verfolgten Aufruftiefe (darüber gilt der Aufruf als unbekannt) und der Zustände je Rechnung
_AUFRUFE_HOECHSTENS = 32
_ZUSTAENDE_HOECHSTENS = 100_000
_REGISTER = frozenset({"RFREE", "RLOAD", "RSTORE"})


#: Befunde, die ein noch unfertiger Anfang haben darf
NOCH_OFFEN = frozenset({"MARKE_FEHLT", "HALT_FEHLT", "ENDE_OFFEN"})


def _felder(name: str) -> tuple[int, ...]:
    return tuple(OPERAND_FIELDS_V5.get(name) or EXT_OPERAND_FIELDS.get(name) or ())


def zerlegen(zeilen: list[str]) -> tuple[list[str], dict[str, int], list[int]]:
    """(Instruktionen ohne Marken, Marke -> Stelle, Zeile je Instruktion)."""
    rumpf: list[str] = []
    marken: dict[str, int] = {}
    herkunft: list[int] = []
    for nr, roh in enumerate(zeilen):
        z = roh.strip()
        if not z or z.startswith("#"):
            continue
        if z.endswith(":") and ":" not in z[:-1]:
            name = z[:-1].strip()
            if not _MARKE.fullmatch(name):
                raise KaizenDecodeError(f"invalid label: {roh!r}")
            if name in marken:
                raise KaizenDecodeError(f"duplicate label: {name}")
            marken[name] = len(rumpf)
            continue
        rumpf.append(z)
        herkunft.append(nr)
    return rumpf, marken, herkunft


def _wirkung(rumpf: list[str], pc: int, name: str) -> tuple[int, int] | None:
    if name == "HOSTCALL":
        davor = rumpf[pc - 1].split(":") if pc else [""]
        if davor[0] != "PUSHI" or not davor[-1].isdigit():
            return None
        w = wirkung(int(davor[-1]))
        return None if w is None else (w[0] + 1, w[1])
    return _stack_effect(name)


def zustand(zeilen: list[str]) -> dict[str, Any]:
    """Alle Wege des Anfangs: Tiefe am Ende, offene Marken, erster Unterlauf.

    `tiefe` ist die kleinste mögliche Tiefe am Ende (`None`: unbekannt), `erreichbar`, ob ein Weg dort ankommt."""
    rumpf, marken, herkunft = zerlegen(zeilen)
    n = len(rumpf)
    fest = {pc for pc in marken.values()}
    best: dict[tuple[Any, tuple[Any, ...]], tuple[float, int]] = {(0, ()): (0, 0)}
    reihe: list[tuple[Any, tuple[Any, ...]]] = [(0, ())]
    unterlauf: dict[str, Any] | None = None
    ende: list[tuple[float, int, bool]] = []
    # auch Marken in unerreichbarem Code müssen gesetzt werden, sonst lässt sich das Programm nicht zusammensetzen
    genannt = {z.partition(":@")[2] for z in rumpf if ":@" in z}

    def stelle(operand: str) -> Any:
        if not operand.startswith("@"):
            return int(operand)
        return marken.get(operand[1:], operand)            # offene Marke: der Name selbst ist die Stelle

    def weiter(pc: Any, aufrufe: tuple[Any, ...], tiefe: float, handler: int) -> None:
        alt = best.get((pc, aufrufe))
        neu = (tiefe, handler) if alt is None else (min(alt[0], tiefe), min(alt[1], handler))
        if neu != alt:
            best[(pc, aufrufe)] = neu
            reihe.append((pc, aufrufe))
            if len(best) > _ZUSTAENDE_HOECHSTENS:
                raise KaizenDecodeError(f"zu viele Aufrufwege für die Führung (mehr als {_ZUSTAENDE_HOECHSTENS})")

    while reihe:
        pc, aufrufe = reihe.pop()
        tiefe, handler = best[(pc, aufrufe)]
        if isinstance(pc, str):
            continue                                        # offene Marke: wirkt erst, wenn sie gesetzt ist
        if not 0 <= pc < n:
            continue
        name, _, rest = rumpf[pc].partition(":")
        nimmt, gibt = _wirkung(rumpf, pc, name) or (0, 0)
        if tiefe < nimmt and (unterlauf is None or pc < unterlauf["stelle"]):
            unterlauf = {"stelle": pc, "zeile": herkunft[pc], "befehl": name, "nimmt": nimmt, "vorhanden": int(tiefe)}
        danach = max(0, tiefe - nimmt) + gibt
        if name == "JMP":
            weiter(stelle(rest), aufrufe, danach, handler)
        elif name in ("JZ", "JNZ"):
            weiter(stelle(rest), aufrufe, danach, handler)
            weiter(pc + 1, aufrufe, danach, handler)
        elif name == "CALL":
            ziel = stelle(rest)
            rueck = (pc + 1, handler)
            if any(a[0] == pc + 1 for a in aufrufe) or len(aufrufe) >= _AUFRUFE_HOECHSTENS:
                weiter(pc + 1, aufrufe, danach, handler)          # Rekursion: tiefenneutral, wie im Prüfer
            else:
                weiter(ziel, aufrufe + (rueck,), danach, 0)
                if isinstance(ziel, str):
                    weiter(pc + 1, aufrufe, math.inf, handler)    # noch nicht geschrieben: Wirkung unbekannt
        elif name == "RET":
            if aufrufe:
                weiter(aufrufe[-1][0], aufrufe[:-1], danach, aufrufe[-1][1])
        elif name in ("HALT", "THROW"):
            pass
        elif name == "TRY":
            weiter(stelle(rest), aufrufe, danach + 1, handler)
            weiter(pc + 1, aufrufe, danach, handler + 1)
        elif name == "ENDTRY":
            weiter(pc + 1, aufrufe, danach, max(0, handler - 1))
        elif name == "CALLI":
            weiter(pc + 1, aufrufe, math.inf, handler)
        else:
            if name == "PUSHW" and rest.startswith("@"):          # Adresse einer Marke: Ziel eines späteren CALLI
                ziel = stelle(rest)
                weiter(ziel, aufrufe + ((-1, 0),), math.inf, 0)
            weiter(pc + 1, aufrufe, danach, handler)
    for (pc, aufrufe), (tiefe, handler) in best.items():
        if pc == n:
            ende.append((tiefe, handler, bool(aufrufe)))
    if not ende and any(marken.get(g) == n for g in genannt):
        ende.append((math.inf, 0, False))                  # Marke am Ende, nur aus unerreichbarem Code: dort muss noch etwas stehen
    tiefe = min((e[0] for e in ende), default=0)
    return {"instruktionen": n, "marken": marken, "erreichbar": bool(ende), "tiefe": None if math.isinf(tiefe) else int(tiefe),
            "_tiefe": tiefe, "handler": min((e[1] for e in ende), default=0), "im_aufruf": bool(ende) and all(e[2] for e in ende),
            "offene_marken": sorted(genannt - set(marken)), "unterlauf": unterlauf, "hat_halt": any(z == "HALT" for z in rumpf),
            "register": sorted({int(z.split(":")[1]) for z in rumpf if z.startswith("RALLOC:")}), "_rumpf": rumpf,
            "_sprungziele": fest}


def _sperre(z: dict[str, Any], name: str) -> str | None:
    """Warum `name` am Ende des Anfangs nicht stehen darf -- None, wenn er darf."""
    tiefe = z["_tiefe"]
    if name == "HOSTCALL":
        rumpf, n = z["_rumpf"], z["instruktionen"]
        w = _wirkung([*rumpf, name], n, name)
        if w is None or n in z["_sprungziele"]:
            return "braucht die Kennung als PUSHI unmittelbar davor"
        if any(i == "CALLI" for i in rumpf):
            return "nicht zusammen mit CALLI"
    else:
        w = _stack_effect(name) or (0, 0)
    if tiefe < w[0]:
        return f"nimmt {w[0]} vom Stapel"
    if name == "RET" and not z["im_aufruf"]:
        return "nur in einem Unterprogramm"
    if name == "ENDTRY" and z["handler"] < 1:
        return "kein TRY offen"
    if name in _REGISTER and not z["register"]:
        return "kein Register belegt"
    if name == "CALLI" and any(i == "HOSTCALL" for i in z["_rumpf"]):
        return "nicht zusammen mit HOSTCALL"
    return None


def naechste(zeilen: list[str]) -> dict[str, Any]:
    """Die erlaubten nächsten Zeilen nach einem gültigen Anfang.

    `befehle`: Name -> Operandenbreiten; bei Sprungbefehlen stehen unter `sprungmarken` die gesetzten Marken, zu denen der
    Sprung ohne Unterlauf möglich ist (eine neue Marke ist immer erlaubt und danach offen). `marken`: offene Marken, die hier
    gesetzt werden dürfen. `ende`: das Programm ist vollständig. `gesperrt`: je Grund die Befehle."""
    z = zustand(zeilen)
    if z["unterlauf"]:
        u = z["unterlauf"]
        raise KaizenDecodeError(f"stack underflow at {u['stelle']} ({u['befehl']})")
    befehle: dict[str, list[int]] = {}
    gesperrt: dict[str, list[str]] = {}
    moeglich: dict[tuple[str, str], bool] = {}

    def springbar(name: str, marke: str) -> bool:
        art = "JZ" if name == "JNZ" else name                  # JZ und JNZ haben dieselben Wege
        if (art, marke) not in moeglich:
            moeglich[(art, marke)] = zustand([*zeilen, f"{art}:@{marke}"])["unterlauf"] is None
        return moeglich[(art, marke)]

    sprungmarken: dict[str, list[str]] = {}
    if z["erreichbar"] and z["instruktionen"] < MAX_PROGRAM_LENGTH_V5:
        for name in all_instructions():
            grund = _sperre(z, name)
            if grund is None and name == "RET" and zustand([*zeilen, name])["unterlauf"]:
                grund = "hinter dem Aufruf fehlen dann Werte"       # der schon geschriebene Aufrufer verbraucht mehr
            if grund:
                gesperrt.setdefault(grund, []).append(name)
                continue
            befehle[name] = list(_felder(name))
            if name in SPRUNGBEFEHLE:
                sprungmarken[name] = [m for m in z["marken"] if springbar(name, m)]
    return {"befehle": befehle, "sprungmarken": sprungmarken, "marken": z["offene_marken"],
            "gesperrt": [{"grund": g, "befehle": b} for g, b in gesperrt.items()],
            "ende": not z["erreichbar"] and not z["offene_marken"] and z["hat_halt"], "erreichbar": z["erreichbar"],
            "tiefe": z["tiefe"], "instruktionen": z["instruktionen"], "register": z["register"]}


def grammatik() -> str:
    """Die Schreibweise als GBNF (eine Zeile je Befehl oder Marke). Sie sichert Namen, Operandenzahl und Wertebereich; Tiefe und
    Sprungziele hängen vom Anfang ab und kommen aus `naechste`."""
    breiten = sorted({b for n in all_instructions() if n not in SPRUNGBEFEHLE for b in _felder(n)})
    zeilen = ["root ::= (zeile \"\\n\")+", "zeile ::= marke \":\" | befehl", "marke ::= [a-zA-Z_] [a-zA-Z0-9_]*"]
    gruppen: dict[tuple[str, ...], list[str]] = {}
    for n in all_instructions():
        art = ("ziel",) if n in SPRUNGBEFEHLE else ("wort",) if n == "PUSHW" else tuple(f"zahl{b}" for b in _felder(n))
        gruppen.setdefault(art, []).append(n)
    teile = []
    for art, namen in gruppen.items():
        auswahl = " | ".join(f'"{n}"' for n in sorted(namen, key=lambda n: (-len(n), n)))
        teile.append(f"({auswahl})" + "".join(f' ":" {a}' for a in art))
    zeilen.append("befehl ::= " + " | ".join(teile))
    zeilen += ["ziel ::= \"@\" marke", "wort ::= zahl16 | ziel"]
    zeilen += [f"zahl{b} ::= {_zahlbereich((1 << b) - 1)}" for b in breiten]
    return "\n".join(zeilen) + "\n"


def _zahlbereich(hoechstens: int) -> str:
    """0..hoechstens ohne führende Null als GBNF-Auswahl."""
    s = str(hoechstens)
    wahl = ['"0"'] if len(s) > 1 else []
    for laenge in range(1, len(s)):
        wahl.append("[1-9]" + " [0-9]" * (laenge - 1))
    for i, ziffer in enumerate(s):
        unten, oben = (1 if i == 0 and len(s) > 1 else 0), int(ziffer) - (i < len(s) - 1)
        if oben >= unten:
            vorn = f'"{s[:i]}" ' if i else ""
            wahl.append(vorn + (f"[{unten}-{oben}]" if oben > unten else f'"{oben}"') + " [0-9]" * (len(s) - i - 1))
    return " | ".join(wahl)


def reparatur(zeilen: list[str]) -> list[dict[str, Any]]:
    """Je Fehler eine Stelle und ein Vorschlag; leer, wenn der Aufbau stimmt. Höchstens 20 Einträge."""
    aus: list[dict[str, Any]] = []

    def melden(zeile: int, art: str, text: str, vorschlag: str) -> None:
        aus.append({"zeile": zeile, "inhalt": zeilen[zeile].strip() if 0 <= zeile < len(zeilen) else "", "art": art, "text": text,
                    "vorschlag": vorschlag})

    namen = set(all_instructions())
    gesetzt: dict[str, int] = {}
    for nr, roh in enumerate(zeilen):
        z = roh.strip()
        if z.endswith(":") and ":" not in z[:-1]:
            if z[:-1] in gesetzt:
                melden(nr, "MARKE_DOPPELT", f"die Marke {z[:-1]} steht schon in Zeile {gesetzt[z[:-1]]}", "der zweiten Marke einen anderen Namen geben")
            gesetzt.setdefault(z[:-1], nr)
    for nr, roh in enumerate(zeilen):
        z = roh.strip()
        if not z or z.startswith("#") or (z.endswith(":") and ":" not in z[:-1]):
            continue
        name, *operanden = z.split(":")
        if name not in namen:
            nah = difflib.get_close_matches(name.upper(), sorted(namen), n=3, cutoff=0.5)
            melden(nr, "BEFEHL_UNBEKANNT", f"{name} gehört nicht zum Befehlssatz", f"gemeint sein kann {', '.join(nah)}" if nah else "den Befehlssatz mit isa_beschreiben lesen")
            continue
        felder = _felder(name)
        if len(operanden) != len(felder):
            melden(nr, "OPERANDENZAHL", f"{name} hat {len(felder)} Operanden, hier stehen {len(operanden)}",
                   name + "".join(":@marke" if name in SPRUNGBEFEHLE else ":n" for _ in felder))
            continue
        for o, b in zip(operanden, felder):
            if o.startswith("@") and (name in SPRUNGBEFEHLE or name == "PUSHW"):
                if o[1:] not in gesetzt:
                    nah = difflib.get_close_matches(o[1:], sorted(gesetzt), n=1, cutoff=0.5)
                    melden(nr, "MARKE_FEHLT", f"die Marke {o[1:]} ist nirgends gesetzt", f"gemeint sein kann @{nah[0]}" if nah else f"eine Zeile '{o[1:]}:' an das Sprungziel setzen")
            elif not o.isdigit():
                rat = f"PUSHI:{o[1:]} und NEG" if name in ("PUSHI", "PUSHW") and o[1:].isdigit() and o[0] == "-" else f"eine Zahl von 0 bis {(1 << b) - 1}"
                melden(nr, "OPERAND", f"{o!r} ist als Operand von {name} nicht erlaubt", rat)
            elif int(o) >= 1 << b:
                rat = "PUSHW (bis 65535), darüber PUSHW und APPW" if name == "PUSHI" else "PUSHW und APPW" if name == "PUSHW" else "die Adresse vom Stapel nehmen: LOADI oder STOREI" if name in ("LOAD", "STORE") else f"eine Zahl bis {(1 << b) - 1}"
                melden(nr, "OPERAND", f"{o} ist zu groß für {name} (höchstens {(1 << b) - 1})", rat)
    if any(a["art"] != "MARKE_FEHLT" for a in aus):
        return aus[:20]
    rumpf, _, herkunft = zerlegen(zeilen)
    if not rumpf or "HALT" not in rumpf:
        melden(max(0, len(zeilen) - 1), "HALT_FEHLT", "das Programm hat kein HALT", "HALT an das Ende des Hauptteils setzen")
    for nr, z in zip(herkunft, rumpf):
        name, o = z.split(":")[0], z.split(":")[-1]
        if name in SPRUNGBEFEHLE and o.isdigit() and int(o) >= len(rumpf):
            melden(nr, "SPRUNGZIEL", f"Ziel {o} liegt hinter dem Programm ({len(rumpf)} Instruktionen)", "eine Marke setzen und mit @marke springen")
    if any(a["art"] == "SPRUNGZIEL" for a in aus):
        return aus[:20]
    stand = zustand(zeilen)
    if stand["unterlauf"]:
        u = stand["unterlauf"]
        fehlt = u["nimmt"] - u["vorhanden"]
        melden(u["zeile"], "STAPEL_LEER", f"{u['befehl']} nimmt {u['nimmt']} Werte, auf einem Weg liegen dort nur {u['vorhanden']}",
               f"davor auf den Stapel legen (PUSHI, LOAD, IN, DUP): {fehlt}; oder einen früheren Verbrauch streichen")
    for pc, (nr, z) in enumerate(zip(herkunft, rumpf)):
        if z == "HOSTCALL" and _wirkung(rumpf, pc, "HOSTCALL") is None:
            melden(nr, "KENNUNG", "die Kennung steht nicht als PUSHI unmittelbar vor HOSTCALL oder ist unbekannt",
                   f"PUSHI:n mit einer Kennung aus {min(katalog())} bis {max(katalog())} direkt davor")
    if stand["erreichbar"]:
        melden(len(zeilen) - 1, "ENDE_OFFEN", "ein Weg läuft über das Ende des Programms hinaus", "mit HALT, JMP oder RET abschließen")
    return aus[:20]


__all__ = ["NOCH_OFFEN", "grammatik", "naechste", "reparatur", "zerlegen", "zustand"]
