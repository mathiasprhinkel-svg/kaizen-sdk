# SPDX-License-Identifier: Apache-2.0
"""KIZ-Programmierjob: intern in KIZ-Bitcode entwickeln, das Ziel erst am Ende erzeugen (C780, ADR-0879).

Owner 31.10.2026: das System muss intern in KIZ-Maschinencode entwickeln können, bei Programmierjobs also intern in
KIZ mit dem Target der geforderten Programmierplattform (sinngemäß) -- 'kiz maschinencode ist kiz
(binär)' -- 'zielplattform ist eine andere programmiersprache, ggf exe, ... je nach ausgangsbedingung was sein kann mit den
genutzten befehlen(befehlssätzen)' -- 'intern wird für alle ziele in kiz binär entwickelt, die notwendigkeit der für
Menschen lesbarkeit ergibt sich erst beim Ziel'.

KIZ-Bitcode IST der Maschinencode; die Plattform ist nur das Ausgabeziel. Das ist nicht der eigene PE/ELF-Linker (C64): eine
EXE entsteht weiter über den C-Weg von `binaries.py`, aber aus dem Bitcode, nie aus einer Textfassung.

* `befehlssaetze(bitcode)` -- welche Befehle das Programm wirklich benutzt, nach Gruppen der ISA geordnet;
* `ziele(bitcode)` -- welche Ziele es damit darstellen kann: der Übersetzer wird wirklich aufgerufen, seine Ablehnung
  (`KaizenDecodeError`) ist der Grund; keine Handliste. Dazu die Abweichung des Ziels (`TARGET_NOTES`) und bei einer EXE,
  ob die Werkzeugkette da ist;
* `job(anfrage)` -- der durchgehende Weg: Bitcode bauen, gegen die Testfälle auf der VM prüfen (rot = Abbruch, kein Ziel),
  Ziel wählen, erzeugen, Rundreise (Ausgabe des Ziels gleich der VM-Ausgabe), Ablage von `.kiz`, Zieldatei und Beleg als KIZ.

Unterwegs entsteht keine lesbare Zwischenfassung: eine Instruktionsfolge als Text ist nur ein Eingabeweg und wird sofort zu
Bitcode. Lesbares gibt es nur im Zielschritt (Quelltext der Zielsprache) oder auf ausdrücklichen Wunsch (`anzeigen`).
"""
from __future__ import annotations

import functools
import hashlib
import json
import queue
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import zlib
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime
from pathlib import Path
from typing import Any

from .binaries import (BUILD_TIMEOUT_S, KaizenBuildError, _command_for, _prozessbaum_beenden, _uebersetzer_laufen, available_targets,
                       binary_format, build_binary, toolchains)
from .bitcode import TARGETS, as_isa, bitcode_info, compile_bitcode_to, disassemble_bitcode, unpack_bitcode
from .codec_v6 import KaizenRuntimeErrorV6
from .container import PART_TEXT, pack_container
from .interpreter import KaizenRuntimeError
from .isa import KaizenDecodeError
from .isa_v5 import OPCODES_V5, SPRUNGBEFEHLE
from .isa_v5 import split_operand_v5
from .isa_v6 import EXT_OPCODES
from .isa_text import EXT_GRUPPEN
from .rahmen import AUSGABEARTEN
from .targets import target_notes
from .werkstatt import (GRUPPEN, MAX_SCHRITTE, UEBERSCHREIBEN, UeberschreibenGesperrt, _NAME, _bauen, _code_felder,
                        _ueberschreiben_pruefen, ausfuehren, packen)

SCHEMA = "kaizen.programmierjob/1"
#: Kennzeichen für Testfälle, die der Kern selbst aus einer bekannten Aufgabe abgeleitet hat (nicht der Owner)
TESTFAELLE_SELBST = "selbst erzeugt"
BELEG_SCHEMA = "kaizen.programmierjob-beleg/1"
#: Zeitgrenze je Fremdprozess der Rundreise (python, node, bash, powershell, cmd, C, EXE, WSL)
LAUF_GRENZE_S = 60
GRUNDSTAPEL = "Grundstapel und Rechnen"
#: Zielwahl bei `auto`: Programmsprachen ohne Rahmenprotokoll, in dieser Reihenfolge; nur ein Ziel ohne Abweichung
AUTO_REIHE = ("python_skript", "python", "javascript", "powershell")
#: Ziele mit Rahmenprotokoll (Browser-Seiten, Konsole, Dialog): kein Ziel für einen Programmierjob
#: Skriptziele: laufen mit Argumenten und geben die Ausgabe aus -- Programmierziele, kein Rahmenprotokoll
SKRIPTZIELE = frozenset({"python_skript", "powershell", "bash", "bat"})
_RAHMEN = frozenset(n for n, note in target_notes().items() if note.get("rahmen")) - SKRIPTZIELE
#: Rahmenziele, die ein Programmierjob doch erzeugen darf (Owner 01.11.2026, C787: 'kein_erzeuger kann ja nicht sein es kann
#: ja in kiz gebauut werden'): die Webseite -- ein Programm ohne Eingaben gibt die Seite Zeichen für Zeichen aus
#: (Rahmen webseite, ADR-0424), die VM prüft genau diese Ausgabe, das Ziel ist eine eigenständige HTML-Datei
# C794: dazu die Seitenstruktur (kaizen.seitenstruktur): seite (statisch) und seite_js (im Browser gebaut)
RAHMEN_JOBZIELE = frozenset({"webseite", "seite", "seite_js"}) & _RAHMEN
#: Ziele mit `nur_vm` (öffentlicher Chat, Owner 01.11.2026 14:5x: für den öffentlichen Chat freigeben, soweit es die
#: Sicherheit des Wirts nicht gefährdet, sinngemäß): nur die KAIZEN-VM und die Rahmen webseite und seite (C794); keine Rundreise über einen
#: Host-Interpreter (node, bash, powershell, bat, C, WSL), keine Ersatzziele
#: Rechteprofil öffentlich, Teil 2 (01.11.2026 16:54): dazu Sprachziele, die der Kern nur als Text übersetzt
#: (`compile_bitcode_to`, kein Host-Prozess) -- ohne Rundreise, die Prüfung ist die VM
NUR_VM_SPRACHEN = frozenset({"python", "javascript"})
NUR_VM_ZIELE = frozenset({"webseite", "seite"}) | NUR_VM_SPRACHEN
REGISTERBEFEHLE = frozenset(dict(GRUPPEN)["Register"])
EXE_ZIELE = {"exe-windows": "windows", "exe-linux": "linux"}
#: Ziele mit wählbarer Ausgabeart (`rahmen.AUSGABEARTEN`): sie drucken Text oder Zahlen; die übrigen geben Zahlen (bat, c)
#: oder eine Liste (python, javascript) zurück
AUSGABE_ZIELE = frozenset({"python_skript", "bash", "powershell", *EXE_ZIELE})
_PYTHON_NOTE = {"language": "Python 3", "numbers": "int (unbegrenzt)", "deviation": None, "suffix": ".py", "builds": []}


# --------------------------------------------------------------------------- Befehlssätze
#: erwartete Ausgabe als Text in Anführungszeichen: gerade, deutsche oder englische (als chr(), ADR-0393)
_AUF, _ZU = "\"'" + chr(0x201E) + chr(0x201C), "\"'" + chr(0x201C) + chr(0x201D)
_TEXT_ERWARTET = re.compile(r"^\s*[" + re.escape(_AUF) + r"](.*)[" + re.escape(_ZU) + r"]\s*$", re.DOTALL)


# --------------------------------------------------------------------------- Arbeiterprozess (C804)
# Owner 02.11.2026 (etwa 01:58): 'alles ziele der programmierjobs in eigenem prozess';
# 02.11.2026 02:0x: ein Arbeiterprozess je Job rechnet die VM-Testfälle, den VM-Lauf für seite/seite_js und die Übersetzung
# aller Ziele; im Job-Objekt Zeit- und Speichergrenze, Überschreitung ergibt FAIL mit Grund, der Kernprozess bleibt unberührt.
# Die Rundreisen (eigene Prozesse über `_lauf`, Edge für seite_js) und die Ablage bleiben beim Kern.

#: Speichergrenze je Prozess im Job-Objekt des Arbeiters (auch für den Übersetzer, den der Arbeiter für EXE-Ziele startet)
ARBEITER_SPEICHER_BYTES = 2 << 30
#: Zeitgrenze je Aufruf im Arbeiter; der EXE-Bau hat die Zeitgrenze des Übersetzers (`binaries.BUILD_TIMEOUT_S`)
ARBEITER_GRENZE_S = LAUF_GRENZE_S
_JOB_OBJECT_LIMIT_PROCESS_MEMORY = 0x00000100
#: Umgebung des Arbeiters zusätzlich zur Rundreise-Umgebung: die Ablagen der Übersetzer (zig cc braucht seinen Cache unter
#: LOCALAPPDATA, sonst 'AppDataDirUnavailable'), Heim bleibt das echte
ARBEITER_UMGEBUNG = ("LOCALAPPDATA", "APPDATA", "USERPROFILE", "HOME", "XDG_CACHE_HOME", "ZIG_GLOBAL_CACHE_DIR",
                     "ZIG_LOCAL_CACHE_DIR")
#: wahr nur im Arbeiterprozess selbst: dort rechnen die Funktionen unmittelbar
_IM_ARBEITER = False
_ARBEITER: ContextVar[Any] = ContextVar("kaizen_programmierjob_arbeiter", default=None)
_ARBEITER_FUNKTIONEN: dict[str, Any] = {}
_ARBEITER_START = ("import importlib, os, sys\nsys.path[:0] = sys.argv[1].split(os.pathsep)\n"
                   "programmierjob = importlib.import_module(sys.argv[2] + '.programmierjob')\n"
                   "programmierjob._arbeiter_schleife()\n")


class ArbeiterFehler(RuntimeError):
    """Der Arbeiterprozess hat eine Grenze gerissen oder ist ausgefallen -- der Job endet mit FAIL und diesem Grund."""


def _im_arbeiter(grenze: float | None = None) -> Any:
    """Die Funktion rechnet im Arbeiterprozess des Jobs; im Arbeiter selbst unmittelbar. Ohne laufenden Job startet ein
    Arbeiter nur für diesen Aufruf."""
    def deko(fn: Any) -> Any:
        _ARBEITER_FUNKTIONEN[fn.__name__] = fn

        @functools.wraps(fn)
        def huelle(*args: Any, **kwargs: Any) -> Any:
            if _IM_ARBEITER:
                return fn(*args, **kwargs)
            arbeiter = _ARBEITER.get()
            if arbeiter is not None:
                return arbeiter.aufruf(fn.__name__, args, kwargs, grenze)
            with _arbeiter_sitzung():
                return _ARBEITER.get().aufruf(fn.__name__, args, kwargs, grenze)
        return huelle
    return deko


#: Marken der Übertragung zum Arbeiter: Bytes und Wörterbücher stehen beide unter einer Marke, so kann kein Eingabe-Wörterbuch
#: (etwa ein Testfall mit dem Schlüssel '__bytes__', Gegenlesen 02.11.2026 02:28) als Bytes gelesen werden. Tupel werden Listen.
_MARKE_BYTES, _MARKE_DICT = "__kiz_b__", "__kiz_d__"


def _kodieren(wert: Any) -> Any:
    if isinstance(wert, (bytes, bytearray)):
        return {_MARKE_BYTES: bytes(wert).hex()}
    if isinstance(wert, Path):
        return str(wert)
    if isinstance(wert, dict):
        return {_MARKE_DICT: {str(k): _kodieren(v) for k, v in wert.items()}}
    if isinstance(wert, (list, tuple, set, frozenset)):
        return [_kodieren(v) for v in wert]
    return wert


def _dekodieren(wert: Any) -> Any:
    if isinstance(wert, dict):
        if set(wert) == {_MARKE_BYTES}:
            return bytes.fromhex(wert[_MARKE_BYTES])
        if set(wert) == {_MARKE_DICT}:
            return {k: _dekodieren(v) for k, v in wert[_MARKE_DICT].items()}
        raise ValueError("Übertragung zum Arbeiter: Wörterbuch ohne Marke")
    if isinstance(wert, list):
        return [_dekodieren(v) for v in wert]
    return wert


def _fehlerarten() -> dict[str, type]:
    """Ausnahmen, die der Arbeiter mit ihrer Art an den Kern zurückgibt (Ablauf des Jobs wie ohne Arbeiter)."""
    return {k.__name__: k for k in (KaizenDecodeError, KaizenRuntimeError, KaizenRuntimeErrorV6, KaizenBuildError,
                                    ValueError, KeyError, TypeError, _NichtPruefbar)}


def _arbeiter_schleife() -> None:
    """Im Arbeiterprozess: je Zeile ein Auftrag {f, a, k} auf stdin, je Zeile eine Antwort auf stdout. Was die Bibliothek sonst
    druckt, geht nach stderr."""
    global _IM_ARBEITER
    _IM_ARBEITER = True
    # Gegenlesen 02.11.2026 02:28: auch auf Ebene der Dateideskriptoren umlenken -- ein Kindprozess (Übersetzer), der fd 1 erbt,
    # schreibt dann nach stderr, nie in den Antwortstrom
    sys.stdout.flush()
    antwort = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    arten = _fehlerarten()
    for zeile in sys.stdin:
        if not zeile.strip():
            continue
        auftrag = json.loads(zeile)
        try:
            ergebnis = {"ok": _kodieren(_ARBEITER_FUNKTIONEN[auftrag["f"]](*_dekodieren(auftrag["a"]),
                                                                             **_dekodieren(auftrag["k"])))}
        except MemoryError:
            ergebnis = {"fehler": {"art": "MemoryError", "text": "Speichergrenze im Arbeiter erreicht"}}
        except Exception as fehler:  # noqa: BLE001 -- jede Ausnahme geht mit Art und Text an den Kern
            ergebnis = {"fehler": {"art": type(fehler).__name__, "text": str(fehler)[:2000],
                                   "bekannt": type(fehler).__name__ in arten}}
        antwort.write(json.dumps(ergebnis) + "\n")
        antwort.flush()


class _Arbeiter:
    """Ein Arbeiterprozess je Job: `python -I`, reduzierte Umgebung, temporärer Arbeitsordner, Job-Objekt mit Speichergrenze
    (Windows; sonst RLIMIT_AS in eigener Prozessgruppe), Zeitgrenze je Aufruf. Gestartet beim ersten Aufruf."""

    def __init__(self) -> None:
        self.proc: subprocess.Popen | None = None
        self.job: int | None = None
        self.ordner: Path | None = None
        self.zeilen: queue.Queue = queue.Queue()
        self.fehlertext: list[str] = []
        self.gestartet = 0

    def _starten(self) -> None:
        from .host import prozess_zusatz as ohne_fenster

        if not __package__:
            raise ArbeiterFehler("KAIZEN-Arbeiter benötigt einen Paket-Import")
        if self.ordner is not None:
            shutil.rmtree(self.ordner, ignore_errors=True)
        self.ordner = Path(tempfile.mkdtemp(prefix="kizarbeiter-"))
        # Gegenlesen 02.11.2026 02:28: je Start eine frische Warteschlange -- das Ende-Zeichen des vorigen Prozesses gilt nie
        # für den neuen
        self.zeilen = queue.Queue()
        # der Ordner über dem obersten Paketnamen, aus der eigenen Datei bestimmt (23.11.2026, „kaizen autark“): ist KAIZEN
        # Unterpaket eines Namensraums ohne `__file__`, findet der Arbeiter das Elternpaket trotzdem
        quelle = str(Path(__file__).resolve().parents[__package__.count(".") + 1])
        # das Elternpaket aus demselben Baum wie dieser Prozess: sonst lädt der Arbeiter eines Arbeitsbaums über die Installation
        # im venv den Stand des Hauptbaums (20.12.2026)
        eltern = getattr(sys.modules.get(__package__.split(".")[0]), "__file__", None)
        if eltern:
            quelle = os.pathsep.join(dict.fromkeys([str(Path(eltern).resolve().parents[1]), quelle]))
        self.job = _job_anlegen(speicher=ARBEITER_SPEICHER_BYTES)
        zusatz = ohne_fenster()
        if self.job is not None:
            zusatz["creationflags"] = zusatz.get("creationflags", 0) | _CREATE_SUSPENDED
        # ohne site-packages gestartet (Kernsperre, SDK mit -S) bleibt auch der Arbeiter ohne sie
        schalter = ["-I", "-S"] if sys.flags.no_site else ["-I"]
        self.proc = subprocess.Popen([_arbeiter_python(), *schalter, "-X", "utf8", "-c", _ARBEITER_START, quelle, __package__],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     cwd=str(self.ordner), env=_umgebung(self.ordner, behalten=ARBEITER_UMGEBUNG),
                                     start_new_session=os.name != "nt",
                                     **zusatz)
        if self.job is not None and not _job_aufnehmen(self.job, self.proc):
            self._beenden()
            raise ArbeiterFehler("Arbeiter nicht im Job-Objekt (keine Speichergrenze) -- nicht gestartet")
        if self.job is None and os.name != "nt":
            # Gegenlesen 02.11.2026 02:28: preexec_fn ist in einem Prozess mit Fäden nicht sicher -- die Grenze nach dem Start
            # über prlimit (Linux; UNVERIFIED, hier nicht gelaufen)
            _speichergrenze_setzen(self.proc.pid)
        self.gestartet += 1
        threading.Thread(target=self._lesen, args=(self.proc.stdout, self.zeilen), daemon=True).start()
        threading.Thread(target=self._lesen, args=(self.proc.stderr, None), daemon=True).start()

    def _lesen(self, strom: Any, ziel: queue.Queue | None) -> None:
        for zeile in iter(strom.readline, b""):
            if ziel is not None:
                ziel.put(zeile)
            else:
                self.fehlertext = [*self.fehlertext[-20:], zeile.decode("utf-8", errors="replace")]
        if ziel is not None:
            ziel.put(None)

    def aufruf(self, name: str, args: Any, kwargs: Any, grenze: float | None) -> Any:
        if self.proc is None:
            self._starten()
        assert self.proc is not None and self.proc.stdin is not None
        frist = ARBEITER_GRENZE_S if grenze is None else grenze
        try:
            self.proc.stdin.write((json.dumps({"f": name, "a": _kodieren(args), "k": _kodieren(kwargs)}) + "\n")
                                  .encode("utf-8"))
            self.proc.stdin.flush()
            zeile = self.zeilen.get(timeout=frist)
        except queue.Empty:
            self._beenden()
            raise ArbeiterFehler(f"Zeitgrenze im Arbeiter überschritten ({frist:g} s, {name})") from None
        except OSError as fehler:
            zeile = None
            self.fehlertext.append(f"{type(fehler).__name__}: {fehler}")
        if zeile is None:
            code = self.proc.poll()
            rest = "".join(self.fehlertext)[-400:].strip()
            self._beenden()
            raise ArbeiterFehler(f"Arbeiter beendet ({name}, Exitcode {code})" + (f": {rest}" if rest else ""))
        antwort = json.loads(zeile)
        if "ok" in antwort:
            return _dekodieren(antwort["ok"])
        f = antwort["fehler"]
        if f["art"] == "MemoryError":
            raise ArbeiterFehler(f"Speichergrenze im Arbeiter überschritten ({ARBEITER_SPEICHER_BYTES >> 20} MiB, {name})")
        art = _fehlerarten().get(f["art"]) if f.get("bekannt") else None
        if art is None:
            raise ArbeiterFehler(f"{f['art']} im Arbeiter ({name}): {f['text']}")
        fehler = art.__new__(art)
        Exception.__init__(fehler, f["text"])
        raise fehler

    def _beenden(self) -> None:
        if self.proc is not None:
            _baum_beenden(self.proc, self.job)
            self.job = None
            self.proc = None

    def schliessen(self) -> None:
        if self.proc is not None:
            try:
                assert self.proc.stdin is not None
                self.proc.stdin.close()
                self.proc.wait(timeout=10)
            except (OSError, subprocess.SubprocessError):
                pass
            self._beenden()
        if self.job is not None:
            _job_schliessen(self.job, beenden=True)
            self.job = None
        if self.ordner is not None:
            shutil.rmtree(self.ordner, ignore_errors=True)
            self.ordner = None


def _speichergrenze_setzen(pid: int) -> None:  # pragma: no cover -- nur unter Linux
    """RLIMIT_AS (virtueller Adressraum) des Arbeiters nach dem Start setzen; geht es nicht, startet der Job ohne Arbeiter nicht."""
    import resource

    try:
        resource.prlimit(pid, resource.RLIMIT_AS, (ARBEITER_SPEICHER_BYTES, ARBEITER_SPEICHER_BYTES))
    except (OSError, AttributeError) as fehler:
        raise ArbeiterFehler(f"Speichergrenze des Arbeiters nicht gesetzt: {type(fehler).__name__}: {fehler}") from fehler


def _arbeiter_python() -> str:
    """Der Interpreter des Arbeiters: wie der Kern, aber nie `pythonw` (LEHRE 2026-10-31T22:26: Kinder eines fensterlosen,
    konsolenlosen Aufrufers öffnen sichtbare Fenster -- der Arbeiter startet für EXE-Ziele den Übersetzer)."""
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe" and (exe.parent / "python.exe").is_file():
        return str(exe.parent / "python.exe")
    return sys.executable


@contextmanager
def _arbeiter_sitzung() -> Iterator[Any]:
    """Ein Arbeiterprozess für den laufenden Job (geschachtelte Jobs nutzen denselben); im Arbeiter selbst keiner."""
    if _IM_ARBEITER or _ARBEITER.get() is not None:
        yield _ARBEITER.get()
        return
    arbeiter = _Arbeiter()
    marke = _ARBEITER.set(arbeiter)
    try:
        yield arbeiter
    finally:
        _ARBEITER.reset(marke)
        arbeiter.schliessen()


def _faelle_trennen(text: str) -> list[str]:
    """Testfälle trennen: der Zeilenumbruch gilt (Owner 01.11.2026 11:29: 'zum trennen nichts verwenden das evtl in
    programmiersprachen zu anderen zwecken dient'); ein ';' trennt weiter, wird aber nirgends mehr verlangt. Nie innerhalb
    eines Zitats ('= "Hallo; Welt"', auch mehrzeilig; Gegenlesen 01.11. B1: sonst 'invalid literal for int()')."""
    teile, aktuell, offen = [], [], None
    gegenstueck = {'"': '"', "'": "'", chr(0x201E): chr(0x201C) + chr(0x201D), chr(0x201C): chr(0x201D)}
    for i, zeichen in enumerate(text):
        # ein gerades Hochkomma im Wort ist ein Apostroph, keine Anführung (Gegenlesen 01.11. 10:17)
        im_wort = zeichen == "'" and ((i > 0 and text[i - 1].isalnum()) if offen is None
                                      else (i + 1 < len(text) and text[i + 1].isalnum()))
        if offen is None and zeichen in gegenstueck and not im_wort:
            offen = gegenstueck[zeichen]
        elif offen is not None and zeichen in offen and not im_wort:
            offen = None
        elif offen is None and zeichen in ";\n\r":
            teile.append("".join(aktuell))
            aktuell = []
            continue
        aktuell.append(zeichen)
    if offen is not None:
        raise ValueError(f"Testfall {''.join(aktuell).strip()!r}: Anführungszeichen nicht geschlossen")
    teile.append("".join(aktuell))
    return teile


def testfaelle_aus_text(text: str) -> list[dict[str, Any]]:
    """Eingabeweg für Chat und Befehlszeile: ein Testfall je Zeile ('6 7 = 42', darunter '3 4 = 12'; ein ';' geht noch) --
    Eingaben vor, erwartete Ausgabe nach dem Gleichheitszeichen;
    mehrere Ausgaben durch Leerzeichen ('3 = 1 2 3'), Text in Anführungszeichen ('= "Hallo Welt"', als Zeichencodes mit
    Kennzeichen `text`)."""
    aus = []
    for teil in _faelle_trennen(str(text)):
        if not teil.strip():
            continue
        if "=" not in teil:
            raise ValueError(f"Testfall {teil.strip()!r}: erwartet '<Eingaben> = <Ausgaben>'")
        eingaben, _, erwartet = teil.partition("=")
        als_text = _TEXT_ERWARTET.match(erwartet)
        if als_text:
            aus.append({"inputs": [int(v) for v in eingaben.split()], "expected": [ord(c) for c in als_text.group(1)],
                        "text": True})
            continue
        aus.append({"inputs": [int(v) for v in eingaben.split()], "expected": [int(v) for v in erwartet.split()]})
    if not aus:
        raise ValueError("kein Testfall angegeben (Muster: '6 7 = 42', jeder Testfall in einer eigenen Zeile)")
    return aus


def _bitcode_von(anfrage: dict[str, Any]) -> bytes:
    """Der Eingabeweg: Bitcode (Bytes oder Hex), Beispielname oder eine Instruktionsfolge (Liste oder Text) -- sofort Bitcode."""
    if isinstance(anfrage.get("bitcode"), (bytes, bytearray)):
        return as_isa(bytes(anfrage["bitcode"]))
    roh = anfrage.get("instructions")
    if isinstance(roh, str):
        roh = _folge_aus_text(roh)
    if isinstance(roh, list) and roh:
        return as_isa(_packen([str(i).strip() for i in roh]))
    return as_isa(_bauen(anfrage))


bitcode_aus = _bitcode_von


def _folge_aus_text(text: str) -> list[str]:
    """Instruktionstext (Leerzeichen, Komma, Semikolon, Zeilen) -> Liste; auch erweiterte Befehle. Ein Name, den KAIZEN nicht
    kennt, bleibt stehen (das Packen meldet ihn als fehlenden Befehl -> Bedarf), solange der Text überhaupt Instruktionen enthält."""
    teile = [t for t in re.split(r"[\s,;]+", text.strip()) if t]
    namen = [t.split(":", 1)[0].upper() for t in teile]
    if not teile or not any(n in OPCODES_V5 or n in EXT_OPCODES for n in namen):
        raise ValueError("'instructions' ist keine Instruktionsfolge (etwa 'PUSHI:6 PUSHI:7 MUL OUT HALT')")
    return [n + (":" + t.split(":", 1)[1] if ":" in t else "") for n, t in zip(namen, teile)]


def _packen(instruktionen: list[str]) -> bytes:
    """Bitcode: ein Programm mit erweiterten Befehlen (Gleitkomma, feste Breiten, Heap …) trägt den v6-Strom im selben
    ISA-Container (seit C780.1 der Werkstatt-Weg `werkstatt.packen`)."""
    return packen(instruktionen)


def _gruppe_von(befehl: str) -> str:
    """Gruppe eines Befehls: erweiterte nach dem Halbbyte ihres Codes (`isa_v6`), Grundbefehle nach der Werkstatt-Gruppentafel."""
    if befehl in EXT_OPCODES:
        return EXT_GRUPPEN.get(EXT_OPCODES[befehl] >> 4, "erweitert")
    for name, satz in GRUPPEN:
        if befehl in satz:
            return name
    return GRUNDSTAPEL


def befehlssaetze(bitcode: bytes) -> dict[str, Any]:
    """Die wirklich benutzten Befehle und ihre Gruppen (Befehlssatz-Ableitung aus `isa_v5`/`isa_v6`)."""
    namen = [str(i).split(":", 1)[0] for i in unpack_bitcode(as_isa(bitcode))]
    zaehler = Counter(namen)
    unbekannt = sorted(n for n in zaehler if n not in OPCODES_V5 and n not in EXT_OPCODES)
    gruppen: dict[str, list[str]] = {}
    for n in sorted(zaehler):
        gruppen.setdefault(_gruppe_von(n), []).append(n)
    return {"schema": SCHEMA, "instruktionen": len(namen), "befehlsarten": len(zaehler),
            "befehle": dict(sorted(zaehler.items())), "gruppen": gruppen,
            "erweitert": sorted(n for n in zaehler if n in EXT_OPCODES), "unbekannt": unbekannt}


# --------------------------------------------------------------------------- Ziele
def _note(name: str) -> dict[str, Any]:
    return _PYTHON_NOTE if name == "python" else target_notes().get(name, {})


def _versuchen(name: str, bitcode: bytes) -> tuple[bool, str | None]:
    """Den Übersetzer wirklich aufrufen -- seine Ablehnung ist der Grund, nicht eine Liste im Code."""
    try:
        compile_bitcode_to(name, bitcode)
    except (KaizenDecodeError, ValueError, KaizenBuildError) as fehler:
        return False, f"{type(fehler).__name__}: {fehler}"
    except (KaizenRuntimeError, KaizenRuntimeErrorV6) as fehler:
        # C794: die Ziele seite/seite_js lassen das Programm beim Bau auf der VM laufen (Strukturstrom) -- braucht es dafür
        # Eingaben, die das Ziel nicht gibt, geht dieses Ziel nicht (etwa seite für ein Programm mit Knöpfen)
        return False, f"{type(fehler).__name__} beim Bau: {fehler}"
    return True, None


@_im_arbeiter()
def ziele(bitcode: bytes) -> dict[str, Any]:
    """Je Ziel: geht oder geht nicht (mit Grund), Abweichung von der VM, bei EXE die Werkzeugkette.
    `moeglich` nennt die Ziele, die dieses Programm darstellen kann (EXE nur mit vorhandener Werkzeugkette)."""
    bitcode = as_isa(bitcode)
    verfuegbar = set(available_targets())
    ketten = toolchains()
    liste: list[dict[str, Any]] = []
    c_geht, c_grund = _versuchen("c", bitcode)
    for name in TARGETS:
        if name == "vm":
            continue
        geht, grund = _versuchen(name, bitcode)
        note = _note(name)
        liste.append({"name": name, "art": "rahmen" if name in _RAHMEN else "sprache", "sprache": note.get("language"),
                      "geht": geht, "grund": grund, "abweichung": note.get("deviation") if geht else None,
                      "zahlen": note.get("numbers"), "endung": note.get("suffix")})
    c = _note("c")
    for name, plattform in EXE_ZIELE.items():
        kette = plattform in verfuegbar
        liste.append({"name": name, "art": "exe", "sprache": f"native {plattform}-Programm über C99", "geht": c_geht,
                      "grund": c_grund, "abweichung": c.get("deviation") if c_geht else None, "zahlen": c.get("numbers"),
                      "werkzeugkette": kette,
                      "werkzeug": ("gcc" if plattform == "windows" and ketten["gcc"]["path"] else "zig cc") if kette else None})
    moeglich = [z["name"] for z in liste if z["geht"] and z["art"] != "rahmen" and z.get("werkzeugkette", True)]
    return {"schema": SCHEMA, "ziele": liste, "moeglich": moeglich}


@_im_arbeiter()
def _nur_vm_uebersicht(bitcode: bytes, name: str) -> dict[str, Any]:
    """Die Zielübersicht mit `nur_vm`: nur `name` aus `NUR_VM_ZIELE`, in Python übersetzt (`_versuchen`), ohne Werkzeugketten
    oder einen anderen Host-Prozess (Befund 1, 01.11.2026)."""
    geht, grund = _versuchen(name, bitcode)
    note = _note(name)
    return {"schema": SCHEMA, "moeglich": [],
            "ziele": [{"name": name, "art": "rahmen" if name in _RAHMEN else "sprache", "sprache": note.get("language"),
                       "geht": geht, "grund": grund, "abweichung": None, "zahlen": note.get("numbers"),
                       "endung": note.get("suffix")}]}


def _eintrag(uebersicht: dict[str, Any], name: str) -> dict[str, Any] | None:
    return next((z for z in uebersicht["ziele"] if z["name"] == name), None)


class ZielFehler(ValueError):
    """Das geforderte Ziel geht nicht. `art`: unbekannt, rahmen, geht_nicht (Befehlssatz nicht darstellbar), werkzeugkette,
    keines (bei `auto` kein Ziel ohne Abweichung); `ziel` ist das geforderte, `grund` der Grund des Übersetzers."""

    def __init__(self, text: str, art: str, ziel: str, grund: str | None = None) -> None:
        super().__init__(text)
        self.art, self.ziel, self.grund = art, ziel, grund


def ziel_waehlen(uebersicht: dict[str, Any], gewuenscht: str, *, ohne_eingaben: bool | str = False) -> str:
    """Das geforderte Ziel -- oder bei `auto` das erste Programmziel ohne Abweichung. Ein Ziel, das nicht geht, ist ein
    klarer Fehler mit Grund und der Liste möglicher Ziele (`ZielFehler`, ein ValueError). Ein Rahmenziel aus
    `RAHMEN_JOBZIELE` geht nur für ein Programm ohne Eingaben (`ohne_eingaben`: alle Testfälle ohne Eingaben)."""
    moeglich = ", ".join(uebersicht["moeglich"]) or "keines"
    if gewuenscht == "auto":
        for name in AUTO_REIHE:
            e = _eintrag(uebersicht, name)
            if e and e["geht"] and not e["abweichung"]:
                return name
        raise ZielFehler(f"kein Ziel ohne Abweichung für dieses Programm; mögliche Ziele (mit Abweichung): {moeglich}",
                         "keines", gewuenscht)
    e = _eintrag(uebersicht, gewuenscht)
    if e is None:
        raise ZielFehler(f"unbekanntes Ziel {gewuenscht!r}; bekannt: {', '.join(z['name'] for z in uebersicht['ziele'])}",
                         "unbekannt", gewuenscht)
    # seite_js (C794): die Seite ruft das Programm mit Aktion und Zustand auf -- höchstens zwei Eingaben je Testfall
    if gewuenscht == "seite_js" and ohne_eingaben is not True and ohne_eingaben != "aktion":
        raise ZielFehler(f"{gewuenscht}: je Testfall keine oder genau zwei Eingaben (Aktion und Zustand); mögliche Ziele: "
                         f"{moeglich}", "rahmen", gewuenscht)
    if e["art"] == "rahmen" and gewuenscht in RAHMEN_JOBZIELE - {"seite_js"} and ohne_eingaben is not True:
        raise ZielFehler(f"{gewuenscht} gibt eine feste Seite aus: das Programm darf keine Eingaben haben; mögliche Ziele: "
                         f"{moeglich}", "rahmen", gewuenscht)
    if e["art"] == "rahmen" and gewuenscht not in RAHMEN_JOBZIELE:
        raise ZielFehler(f"{gewuenscht} ist ein Rahmenziel (Seite mit Protokoll), kein Programmierziel; mögliche Ziele: {moeglich}",
                         "rahmen", gewuenscht)
    if not e["geht"]:
        raise ZielFehler(f"Ziel {gewuenscht} geht für dieses Programm nicht: {e['grund']}; mögliche Ziele: {moeglich}",
                         "geht_nicht", gewuenscht, e["grund"])
    if e["art"] == "exe" and not e["werkzeugkette"]:
        raise ZielFehler(f"Ziel {gewuenscht}: keine Werkzeugkette auf diesem Rechner (gcc/zig); mögliche Ziele: {moeglich}",
                         "werkzeugkette", gewuenscht)
    return gewuenscht


# --------------------------------------------------------------------------- Testfälle und Rundreise
def _testzahl(v: Any) -> int:
    if isinstance(v, bool) or not isinstance(v, (int, str, float)) or (isinstance(v, float) and not v.is_integer()):
        raise ValueError("Testfall verlangt ganze Zahlen")
    return int(v)


def _testfaelle(roh: Any) -> list[dict[str, Any]]:
    if not isinstance(roh, list) or not roh:
        raise ValueError("'testfaelle' muss eine nicht leere Liste sein: [{'inputs': [...], 'expected': [...]}]")
    aus = []
    for i, fall in enumerate(roh):
        if not isinstance(fall, dict):
            raise ValueError(f"Testfall {i} ist kein Objekt")
        erwartet = fall.get("expected", fall.get("erwartet"))
        if not isinstance(erwartet, list):
            raise ValueError(f"Testfall {i}: 'expected' (erwartete Ausgabe) fehlt")
        eingaben = fall.get("inputs", fall.get("eingaben", []))
        if not isinstance(eingaben, list):
            raise ValueError(f"Testfall {i}: 'inputs' muss eine Liste sein")
        aus.append({"inputs": [_testzahl(v) for v in eingaben], "expected": [_testzahl(v) for v in erwartet],
                    **({"text": True} if fall.get("text") is True else {})})
    return aus


@_im_arbeiter()
def _vm_pruefen(bitcode: bytes, faelle: list[dict[str, Any]]) -> list[dict[str, Any]]:
    ergebnis = []
    for f in faelle:
        try:
            lauf = ausfuehren(bitcode, inputs=f["inputs"], max_steps=MAX_SCHRITTE)
            ausgabe, fehler = list(lauf.output), None
        except (KaizenRuntimeError, KaizenRuntimeErrorV6) as e:
            ausgabe, fehler = None, str(e)
        ergebnis.append({"inputs": f["inputs"], "expected": f["expected"], "output": ausgabe, "fehler": fehler,
                         "ok": fehler is None and ausgabe == f["expected"]})
    return ergebnis


def _skript_ausgabe(ausgabe: list[int]) -> str:
    """Die Ausgaberegel der Skript- und EXE-Ziele: sind es mindestens zwei Ausgaben und alle Zeichen, Text, sonst je Zeile
    eine Zahl -- eine einzelne Ausgabe ist immer eine Zahl wie in werkstatt._als_text (01.11.2026: 40 + 2 druckte '*')."""
    if len(ausgabe) >= 2 and all(c in (9, 10, 13) or 32 <= c <= 0x10FFFF for c in ausgabe):
        return "".join(chr(c) for c in ausgabe)
    return "\n".join(str(c) for c in ausgabe)


#: Umgebung eines Rundreise-Prozesses (Auflage 01.11.2026: der erzeugte Code läuft auf dem Host): nur diese Namen kommen
#: aus der Kernumgebung mit -- kein Owner-Token, keine Geheimnisse; Temp und Heim zeigen auf den Laufordner
UMGEBUNG_ERLAUBT = frozenset({"PATH", "PATHEXT", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "NUMBER_OF_PROCESSORS",
                              "PROCESSOR_ARCHITECTURE", "OS", "LANG", "LC_ALL"})
_LAUFORDNER = ("TEMP", "TMP", "TMPDIR", "HOME", "USERPROFILE")
#: Skriptziele der Rundreise: Werkzeug, Schalter vor dem Skriptpfad, Endung. PowerShell ohne Profil und ohne Rückfrage, die
#: Ausführungsrichtlinie des Systems bleibt unverändert (kein -ExecutionPolicy)
_SKRIPTLAEUFE = {"bash": ("bash", ("--noprofile", "--norc"), ".sh"),
                 "powershell": ("powershell", ("-NoProfile", "-NonInteractive", "-File"), ".ps1"),
                 "bat": ("cmd", ("/d", "/c"), ".bat")}
#: Ziele, deren Rundreise der Kern ausführt; alle übrigen (arduino, Rahmen) bleiben UNVERIFIED
RUNDREISE_ZIELE = frozenset({"python", "python_skript", "javascript", "c", *_SKRIPTLAEUFE})


class _NichtPruefbar(Exception):
    """Das Ziel ist auf diesem System nicht lauffähig prüfbar (Werkzeug fehlt, WSL antwortet nicht): UNVERIFIED mit Grund."""


def _umgebung(ordner: Path, *, vorn: str | None = None, behalten: tuple[str, ...] = ()) -> dict[str, str]:
    """Die Umgebung eines Rundreise-Prozesses: nur `UMGEBUNG_ERLAUBT`, Temp und Heim im Laufordner (außer `behalten`);
    `vorn` kommt vor PATH."""
    env = {k: v for k, v in os.environ.items() if k.upper() in UMGEBUNG_ERLAUBT}
    env.update({k: str(ordner) for k in _LAUFORDNER if k not in behalten})
    env.update({k: os.environ[k] for k in behalten if k in os.environ})
    if vorn:
        env["PATH"] = vorn + os.pathsep + env.get("PATH", "")
    return env


@contextmanager
def _laufordner() -> Iterator[Path]:
    """Der temporäre Laufordner einer Rundreise. wsl.exe hält ihn nach dem Ende noch kurz offen (gemessen 01.11.2026: 0,1 s),
    das Aufräumen versucht es deshalb bis zu 10 s lang."""
    ordner = Path(tempfile.mkdtemp(prefix="kizjob-"))
    try:
        yield ordner
    finally:
        frist = time.monotonic() + 10
        while ordner.exists():
            try:
                shutil.rmtree(ordner)
            except OSError:
                if time.monotonic() > frist:
                    shutil.rmtree(ordner, ignore_errors=True)
                    break
                time.sleep(0.1)


#: Windows: Prozess angehalten anlegen, bis er im Job-Objekt liegt; Job-Grenze 'alle Prozesse enden mit dem letzten Handle'
_CREATE_SUSPENDED = 0x00000004
_JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
_JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9


def _job_anlegen(*, speicher: int | None = None) -> int | None:
    """Ein Windows-Job-Objekt mit KILL_ON_JOB_CLOSE, oder None (kein Windows, Aufruf gescheitert); mit `speicher` zusätzlich
    die Speichergrenze je Prozess (C804).

    Gegenlesen (01.11.2026): `taskkill /T` über die Eltern-PID findet einen Enkel nicht mehr, dessen Elternprozess
    schon beendet ist ('sleep 40 &' + 'exit 0' lief nach der Zeitgrenze weiter). Ein Job-Objekt hält alle Nachfahren fest,
    auch verwaiste; sein Schließen beendet sie."""
    if os.name != "nt":
        return None
    import ctypes
    from ctypes import wintypes

    class _Basis(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong), ("PerJobUserTimeLimit", ctypes.c_longlong),
                    ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD)]

    class _Erweitert(ctypes.Structure):
        _fields_ = [("BasicLimitInformation", _Basis), ("IoInfo", ctypes.c_ulonglong * 6),
                    ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateJobObjectW.restype = wintypes.HANDLE
    k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    job = k32.CreateJobObjectW(None, None)
    if not job:
        return None
    grenze = _Erweitert()
    grenze.BasicLimitInformation.LimitFlags = _JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if speicher is not None:
        grenze.BasicLimitInformation.LimitFlags |= _JOB_OBJECT_LIMIT_PROCESS_MEMORY
        grenze.ProcessMemoryLimit = speicher
    if not k32.SetInformationJobObject(job, _JOB_OBJECT_EXTENDED_LIMIT_INFORMATION, ctypes.byref(grenze),
                                       ctypes.sizeof(grenze)):
        _job_schliessen(job)
        return None
    return job


def _job_aufnehmen(job: int, proc: subprocess.Popen) -> bool:
    """Den angehaltenen Prozess ins Job-Objekt legen und dann laufen lassen; wahr, wenn er im Job liegt."""
    import ctypes
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    ntdll = ctypes.WinDLL("ntdll")
    ntdll.NtResumeProcess.argtypes = [wintypes.HANDLE]
    handle = int(proc._handle)  # type: ignore[attr-defined]  # Prozess-Handle von Popen unter Windows
    drin = bool(k32.AssignProcessToJobObject(job, handle))
    ntdll.NtResumeProcess(handle)
    return drin


def _job_schliessen(job: int, *, beenden: bool = False) -> None:
    import ctypes
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    if beenden:
        k32.TerminateJobObject(job, 1)
    k32.CloseHandle(job)


def _baum_beenden(proc: subprocess.Popen, job: int | None = None) -> None:
    """Den Prozess samt allen Nachfahren beenden: unter Windows über das Job-Objekt (ohne Job `taskkill /T`), sonst die eigene
    Prozessgruppe."""
    if job is not None:
        _job_schliessen(job, beenden=True)
    elif os.name == "nt":
        _prozessbaum_beenden(proc)
        return
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            proc.kill()
    try:
        proc.communicate(timeout=10)
    except (OSError, subprocess.SubprocessError):
        pass


def _lauf(befehl: list[str], stdin: str | None = None, *, ordner: Path, env: dict[str, str] | None = None,
          grenze: float = LAUF_GRENZE_S) -> subprocess.CompletedProcess:
    """Ein Rundreise-Prozess: Laufordner als Arbeitsordner, reduzierte Umgebung, harte Zeitgrenze. Läuft sie ab, enden der
    Prozess und alle Nachfahren, auch verwaiste (Windows: Job-Objekt, sonst Prozessgruppe), danach `subprocess.TimeoutExpired`.
    Auch nach einem normalen Ende bleibt kein Hintergrundprozess des Ziels zurück."""
    from .host import prozess_zusatz as ohne_fenster

    job = _job_anlegen()
    zusatz = ohne_fenster()
    if job is not None:
        zusatz["creationflags"] = zusatz.get("creationflags", 0) | _CREATE_SUSPENDED
    try:
        proc = subprocess.Popen(befehl, stdin=subprocess.DEVNULL if stdin is None else subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=str(ordner),
                                env=_umgebung(ordner) if env is None else env, start_new_session=os.name != "nt", **zusatz)
    except BaseException:
        if job is not None:
            _job_schliessen(job)
        raise
    if job is not None and not _job_aufnehmen(job, proc):
        _job_schliessen(job)
        job = None
    try:
        aus, fehler = proc.communicate(None if stdin is None else stdin.encode("utf-8"), timeout=grenze)
    except subprocess.TimeoutExpired:
        _baum_beenden(proc, job)
        raise
    if job is not None:
        _job_schliessen(job)
    elif os.name != "nt":
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            pass
    return subprocess.CompletedProcess(befehl, proc.returncode, aus.decode("utf-8", errors="replace"),
                                       fehler.decode("utf-8", errors="replace"))


def _bash() -> str | None:
    """Ein bash, das Skripte ausführt; unter Windows nicht der WSL-Starter (System32, WindowsApps), sondern Git-Bash."""
    if os.name != "nt":
        return shutil.which("bash")
    for verzeichnis in os.environ.get("PATH", "").split(os.pathsep):
        kandidat = shutil.which("bash", path=verzeichnis) if verzeichnis else None
        if kandidat and not any(s in kandidat.replace("\\", "/").casefold() for s in ("/windowsapps/", "/system32/")):
            return kandidat
    git = shutil.which("git")
    if git:
        for kandidat in (Path(git).parents[1] / "usr" / "bin" / "bash.exe", Path(git).parents[1] / "bin" / "bash.exe"):
            if kandidat.is_file():
                return str(kandidat)
    return None


def _werkzeug(name: str) -> str | None:
    """Pfad des Werkzeugs einer Rundreise (bash, powershell, cmd, node, wsl) oder None."""
    if name == "bash":
        return _bash()
    if name == "powershell":
        return shutil.which("powershell") or shutil.which("pwsh")
    if name in ("cmd", "wsl") and os.name != "nt":
        return None
    return shutil.which(name)


def _node() -> str | None:
    return _werkzeug("node")


def _zahlen_zeilen(ausgabe: list[int]) -> str:
    """Ausgabe von bat und dem C-Ziel: immer eine Zahl je Zeile."""
    return "".join(f"{c}\n" for c in ausgabe)


def _c_bauen(quelle: str, ordner: Path) -> tuple[Path, dict[str, Any]]:
    """Den erzeugten C-Quelltext selbst übersetzen (gcc bzw. zig cc wie `binaries`); fehlt der Übersetzer, nicht prüfbar."""
    quelle_pfad = ordner / "kizjob.c"
    quelle_pfad.write_text(quelle, encoding="utf-8")
    programm = ordner / ("kizjob.exe" if os.name == "nt" else "kizjob")
    try:
        befehl = _command_for("windows" if os.name == "nt" else "linux", quelle_pfad, programm, toolchains(), "-O2")
    except KaizenBuildError as fehler:
        raise _NichtPruefbar(str(fehler)) from fehler
    bau = _uebersetzer_laufen(befehl, None)
    if bau.returncode != 0:
        raise KaizenBuildError(f"C-Übersetzung gescheitert: {bau.stderr[:300]}")
    return programm, {"uebersetzer": Path(befehl[0]).name}


def _wsl_vorbereiten(wsl: str, programm: Path, ordner: Path) -> tuple[str, str, dict[str, str]]:
    """Distribution und Linux-Pfad des Programms unter WSL. USERPROFILE bleibt (wsl.exe liest dort .wslconfig);
    antwortet WSL nicht, ist die Rundreise nicht prüfbar."""
    env = _umgebung(ordner, behalten=("USERPROFILE",))
    try:
        r = _lauf([*_wsl_aufruf(wsl, ordner), "sh", "-c", 'printf "%s\\n" "$WSL_DISTRO_NAME"; wslpath -u "$1"', "sh",
                   str(programm)], ordner=ordner.parent, env=env)
    except (subprocess.SubprocessError, OSError) as fehler:
        raise _NichtPruefbar(f"WSL antwortet nicht: {type(fehler).__name__}") from fehler
    zeilen = r.stdout.replace("\0", "").split()
    if r.returncode != 0 or len(zeilen) != 2:
        text = (r.stdout + r.stderr).replace("\0", "").strip()
        raise _NichtPruefbar(f"WSL antwortet nicht: {' '.join(text.split())[:200]}")
    return zeilen[0], zeilen[1], env


def _wsl_aufruf(wsl: str, ordner: Path) -> list[str]:
    """wsl.exe selbst läuft im übergeordneten Ordner, das Linux-Programm mit `--cd` im Laufordner: einmal (01.11.2026 05:42,
    WSL kurz zuvor neu gestartet) blieb der leere Laufordner über die Aufräumfrist hinaus gesperrt; Ursache nicht belegt."""
    return [wsl, "--cd", str(ordner), "-e"]


def _wsl_vorsatz(wsl: str, ordner: Path, linux_pfad: str) -> list[str]:
    """Aufruf eines Linux-Programms unter WSL: die Zeitgrenze gilt auch auf der Linux-Seite (endet wsl.exe, läuft dort nichts
    weiter), `env -i` leert die Umgebung."""
    return [*_wsl_aufruf(wsl, ordner), "timeout", "-k", "2", str(max(1, int(LAUF_GRENZE_S) - 5)), "env", "-i", linux_pfad]


def _rundreise(name: str, quelle: Any, bitcode: bytes, vm: list[dict[str, Any]], art: str = "auto") -> dict[str, Any]:
    """Das Ziel ausführen und mit der VM-Ausgabe vergleichen. PASS, FAIL oder UNVERIFIED (nicht lauffähig geprüft).
    Ausgeführt wird nur der hier erzeugte Quelltext, in einem temporären Laufordner (`_lauf`)."""
    if name not in RUNDREISE_ZIELE:
        return {"verdict": "UNVERIFIED", "grund": f"Rundreise für {name} nicht lauffähig geprüft", "faelle": []}
    # C804 (Owner 02.11.2026 etwa 01:39: '3. ja immer'): auch das Python-Ziel läuft in einem eigenen Prozess
    # mit -I (Zeitgrenze und Job-Objekt von `_lauf`), nie per exec im Kernprozess
    with _laufordner() as ordner:
        try:
            return _ausfuehren_und_vergleichen(name, str(quelle), ordner, vm, art)
        except _NichtPruefbar as grund:
            return {"verdict": "UNVERIFIED", "grund": str(grund), "faelle": []}
        except KaizenBuildError as fehler:
            return {"verdict": "FAIL", "grund": str(fehler), "faelle": []}


def _ausfuehren_und_vergleichen(name: str, quelle: str, ordner: Path, vm: list[dict[str, Any]],
                                art: str = "auto") -> dict[str, Any]:
    """Die Rundreise eines Prozessziels: vorbereiten (Skript schreiben, C übersetzen), je Testfall `_lauf`, vergleichen."""
    env = _umgebung(ordner)
    angaben: dict[str, Any] = {"umgebung": "reduziert", "laufordner": "temporär"}
    if name == "python_skript":
        def befehl(e: list[int]) -> tuple[list[str], str | None]:
            return [sys.executable, "-I", "-X", "utf8", "-", *map(str, e)], quelle

        def erwartet(a: list[int]) -> Any:
            return _erwartet_ausgabe(a, leer="\n", art=art)
    elif name == "python":
        # die Funktion kaizen_program(inputs) des Übersetzers, Eingaben und Ausgabe als JSON (Ganzzahlen und Gleitkomma wie die VM);
        # die Eingaben stehen mit im Quelltext auf stdin, nicht in argv (Windows begrenzt die Kommandozeile auf 32.767 Zeichen,
        # Befund 02.11. 01:55)
        def befehl(e: list[int]) -> tuple[list[str], str | None]:
            eingabe = json.dumps(json.dumps(list(e), separators=(",", ":")))
            return [sys.executable, "-I", "-X", "utf8", "-"], (
                quelle + "\nimport json as _kiz_json\n"
                f"print(_kiz_json.dumps(list(kaizen_program(_kiz_json.loads({eingabe}))['output'])))\n")

        def erwartet(a: list[int]) -> Any:
            return a
    elif name == "javascript":
        knoten = _node()
        if knoten is None:
            raise _NichtPruefbar("node nicht gefunden")

        def befehl(e: list[int]) -> tuple[list[str], str | None]:
            return [knoten, "-"], (quelle.replace("export function", "function")
                                   + f"\nconsole.log(JSON.stringify(kaizenProgram({json.dumps(list(map(str, e)))}.map(BigInt)).output.map(String)));\n")

        def erwartet(a: list[int]) -> Any:
            return a
    elif name == "c":
        programm, mehr = _c_bauen(quelle, ordner)
        angaben.update(mehr)

        def befehl(e: list[int]) -> tuple[list[str], str | None]:
            return [str(programm), *map(str, e)], None

        erwartet = _zahlen_zeilen
    else:
        werkzeug_name, schalter, endung = _SKRIPTLAEUFE[name]
        werkzeug = _werkzeug(werkzeug_name)
        if werkzeug is None:
            raise _NichtPruefbar(f"{werkzeug_name} nicht gefunden")
        skript = ordner / f"kizjob{endung}"
        skript.write_text(quelle, encoding="utf-8", newline="")
        if name == "bash":
            env = _umgebung(ordner, vorn=str(Path(werkzeug).parent))
        angaben["aufruf"] = " ".join((werkzeug_name, *schalter))

        def befehl(e: list[int]) -> tuple[list[str], str | None]:
            return [werkzeug, *schalter, str(skript), *map(str, e)], None

        def erwartet(a: list[int]) -> Any:
            return _zahlen_zeilen(a) if name == "bat" else _erwartet_ausgabe(a, leer="", art=art)
    faelle: list[dict[str, Any]] = []
    try:
        for f in vm:
            argv, stdin = befehl(f["inputs"])
            r = _lauf(argv, stdin, ordner=ordner, env=env)
            if name == "powershell" and "UnauthorizedAccess" in r.stderr:
                raise _NichtPruefbar("die Ausführungsrichtlinie erlaubt das Skript nicht (unverändert gelassen)")
            soll = erwartet(f["output"])
            if name == "javascript":
                try:
                    gelaufen: Any = [int(v) for v in json.loads(r.stdout.strip() or "null")]
                except (ValueError, TypeError):
                    gelaufen = None
            elif name == "python":
                # die Werte wie zuvor im Kernprozess unverändert vergleichen (Ganzzahlen und Gleitkomma über JSON)
                try:
                    gelaufen = json.loads(r.stdout.strip() or "null")
                except ValueError:
                    gelaufen = None
            else:
                gelaufen = r.stdout.replace("\r\n", "\n")
            faelle.append({"inputs": f["inputs"], "ok": r.returncode == 0 and gelaufen == soll, "ziel": gelaufen, "vm": soll,
                           **({"stderr": r.stderr[:300]} if r.returncode else {})})
    except (subprocess.SubprocessError, OSError) as fehler:
        return {"verdict": "FAIL", "grund": f"{type(fehler).__name__}: {fehler}", "faelle": faelle, **angaben}
    return {"verdict": "PASS" if all(x["ok"] for x in faelle) else "FAIL", "faelle": faelle, **angaben}


def _skript_roh_text(ausgabe: list[int]) -> bool:
    """Wahr, wenn das Ziel die Ausgabe als Text ohne Zeilenende druckt (alle Ausgaben sind Zeichen)."""
    return len(ausgabe) >= 2 and all(c in (9, 10, 13) or 32 <= c <= 0x10FFFF for c in ausgabe)


def _erwartet_ausgabe(ausgabe: list[int], *, leer: str, art: str = "auto") -> str:
    """Was ein Skript- oder EXE-Ziel druckt: Text unverändert, sonst eine Zahl je Zeile (mit Zeilenende); leer: das Skript druckt
    eine Leerzeile, die EXE nichts. `art` ist die Ausgabeart des Ziels (auto, zahlen, text)."""
    if not ausgabe:
        return leer
    zeichen = all(c in (9, 10, 13) or 32 <= c <= 0x10FFFF for c in ausgabe)
    if art == "text" and zeichen:
        return "".join(chr(c) for c in ausgabe).replace("\r\n", "\n")
    if art == "zahlen":
        return "".join(f"{c}\n" for c in ausgabe)
    text = _skript_ausgabe(ausgabe).replace("\r\n", "\n")
    return text if _skript_roh_text(ausgabe) else text + "\n"


@_im_arbeiter(grenze=BUILD_TIMEOUT_S + 30)
def _exe_bauen(bitcode: bytes, ausgabe_pfad: str, plattform: str, art: str) -> dict[str, Any]:
    """C804: Übersetzung nach C und Übersetzerlauf im Arbeiter (der Übersetzer liegt in dessen Job-Objekt)."""
    return dict(build_binary(bitcode, Path(ausgabe_pfad), target=plattform, rahmen="einzellauf", ausgabe=art))


def _exe_bauen_und_pruefen(bitcode: bytes, plattform: str, vm: list[dict[str, Any]],
                           art: str = "auto") -> tuple[bytes, dict[str, Any], dict[str, Any]]:
    """EXE aus dem Bitcode (Einzellauf-Rahmen, C99 über gcc/zig); Rundreise gegen die VM, wo sie läuft: Windows-Programm unter
    Windows, Linux-Programm unter Linux oder unter WSL (dann 'ausgeführt unter WSL <Distribution>', kein natives Linux)."""
    with _laufordner() as ordner:
        ergebnis = _exe_bauen(bitcode, str(ordner / "kizjob"), plattform, art)
        pfad = Path(ergebnis["out"])
        daten = pfad.read_bytes()
        info = {"format": ergebnis["format"], "bytes": ergebnis["bytes"], "compiler": Path(ergebnis["compiler"]).name,
                "c_bytes": ergebnis["c_bytes"]}
        env = _umgebung(ordner)
        angaben: dict[str, Any] = {"umgebung": "reduziert", "laufordner": "temporär"}
        wsl = _werkzeug("wsl") if plattform == "linux" and os.name == "nt" else None
        if (plattform == "windows") == (os.name == "nt"):
            if os.name != "nt":
                pfad.chmod(0o755)
            vorsatz, lauf_ordner = [str(pfad)], ordner
        elif wsl:
            try:
                distribution, linux_pfad, env = _wsl_vorbereiten(wsl, pfad, ordner)
            except _NichtPruefbar as grund:
                return daten, info, {"verdict": "UNVERIFIED", "grund": str(grund), "faelle": []}
            vorsatz, lauf_ordner = _wsl_vorsatz(wsl, ordner, linux_pfad), ordner.parent
            angaben.update({"ausgefuehrt": f"WSL {distribution}", "linux_nativ": "UNVERIFIED"})
        else:
            return daten, info, {"verdict": "UNVERIFIED", "grund": f"{plattform}-Programm läuft auf diesem System nicht", "faelle": []}
        faelle = []
        try:
            for f in vm:
                r = _lauf([*vorsatz, *map(str, f["inputs"])], ordner=lauf_ordner, env=env)
                gelaufen = r.stdout.replace("\r\n", "\n")
                erwartet = _erwartet_ausgabe(f["output"], leer="", art=art)
                faelle.append({"inputs": f["inputs"], "ok": r.returncode == 0 and gelaufen == erwartet,
                               "ziel": gelaufen, "vm": erwartet})
        except (subprocess.SubprocessError, OSError) as fehler:
            return daten, info, {"verdict": "FAIL", "grund": f"{type(fehler).__name__}: {fehler}", "faelle": faelle, **angaben}
        return daten, info, {"verdict": "PASS" if all(x["ok"] for x in faelle) else "FAIL", "faelle": faelle, **angaben}


def _jetzt() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _beleg_schreiben(pfad: Path, beleg: dict[str, Any]) -> None:
    """Der Beleg als KIZ (Teil T, JSON zlib-gepackt, Klartext-Anhang) -- wie die übrigen Belege des Kerns."""
    text = json.dumps(beleg, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    pfad.write_bytes(pack_container(PART_TEXT, 1, zlib.compress(text, 9), klartext={
        "Titel": f"Programmierjob {beleg.get('name', '')}", "Zeit": beleg["zeit"],
        "Ergebnis": str(beleg.get("urteil")), "Beschreibung": "Beleg eines KIZ-Programmierjobs (kaizen.programmierjob)"}))


def beleg_lesen(pfad: Path | str) -> dict[str, Any]:
    from .container import unpack_container

    return json.loads(zlib.decompress(unpack_container(Path(pfad).read_bytes(), expect=PART_TEXT).payload).decode("utf-8"))


#: das Seitenskript unter node: `document` als Stub, der srcdoc und textContent der Elemente einsammelt (Befund 1,
#: 01.11.: vorher lief nur das Programm, nie das Seitenskript, das die Ausgabe zu Zeichen macht und in den Rahmen setzt)
_SEITE_STUB = ("const _el = {}; const document = {getElementById(id) { return _el[id] || (_el[id] = {textContent: '', srcdoc: ''}); }};\n"
               "document.getElementById('kopf').textContent = 'Diese Seite';\n")
_SEITE_AUSGABE = "\nconsole.log(JSON.stringify({srcdoc: _el.seite ? _el.seite.srcdoc : null, kopf: _el.kopf.textContent}));\n"


def _rundreise_webseite(seite: str, bitcode: bytes, vm: list[dict[str, Any]]) -> dict[str, Any]:
    """Die Rundreise der Webseite: das Skript der Seite selbst läuft unter node (mit `_SEITE_STUB`) und muss in den Rahmen genau
    die Zeichen setzen, die die VM ausgibt; der Rahmen muss `sandbox` ohne Freigaben tragen. Geprüft ist der Inhalt des
    Rahmens, nicht die Darstellung im Browser."""
    skripte = re.findall(r"<script>(.*?)</script>", seite, flags=re.DOTALL)
    if len(skripte) != 1 or not re.search(r'<iframe id="seite" sandbox(?:="")? ', seite):
        return {"verdict": "FAIL", "grund": "die Seite trägt nicht genau ein Skript und einen Rahmen mit sandbox", "faelle": []}
    knoten = _node()
    if knoten is None:
        return {"verdict": "UNVERIFIED", "grund": "node nicht gefunden", "faelle": []}
    erwartet = "".join(chr(int(c)) for c in vm[0]["output"])
    with _laufordner() as ordner:
        try:
            r = _lauf([knoten, "-"], _SEITE_STUB + skripte[0] + _SEITE_AUSGABE, ordner=ordner,
                      env=_umgebung(ordner))
        except (subprocess.SubprocessError, OSError) as fehler:
            return {"verdict": "FAIL", "grund": f"{type(fehler).__name__}: {fehler}", "faelle": []}
    try:
        gelaufen = json.loads(r.stdout.strip() or "null") or {}
    except ValueError:
        gelaufen = {}
    ok = r.returncode == 0 and gelaufen.get("srcdoc") == erwartet
    return {"verdict": "PASS" if ok else "FAIL",
            "faelle": [{"inputs": [], "ok": ok, "ziel_zeichen": len(gelaufen.get("srcdoc") or ""), "vm_zeichen": len(erwartet),
                        **({"stderr": r.stderr[:300]} if r.returncode else {})}],
            "geprueft": "Seitenskript unter node, Inhalt des Rahmens gleich der VM-Ausgabe; die Darstellung im Browser nicht"}


def _rundreise_seite(seite: str, bitcode: bytes, vm: list[dict[str, Any]]) -> dict[str, Any]:
    """Rundreise `seite` (C794): das Programm läuft als JavaScript unter node und gibt denselben Strukturstrom aus wie die VM,
    und die ausgelieferte Seite ist genau die Konvertierung dieses Stroms."""
    start = next((f for f in vm if not f["inputs"]), None)
    if start is None or _seite_aus_strom([int(w) for w in start["output"]]) != seite:
        return {"verdict": "FAIL", "grund": "die Seite ist nicht die Konvertierung des VM-Stroms", "faelle": []}
    with _laufordner() as ordner:
        try:
            ergebnis = _ausfuehren_und_vergleichen("javascript", _quelltext("javascript_ohne_export", bitcode, {}), ordner, vm)
        except _NichtPruefbar as grund:
            return {"verdict": "UNVERIFIED", "grund": str(grund), "faelle": []}
    return {**ergebnis, "geprueft": "Strukturstrom unter node gleich der VM, Seite gleich seiner Konvertierung"}


#: der DOM von main#seite als Text: Tag, sortierte Attribute, Text ohne Leerraum am Rand (C794, Rundreise seite_js)
_DOM_TEXT_JS = ("(() => { const s = (n) => n.nodeType === 3 ? (n.textContent.trim() ? JSON.stringify(n.textContent) : '') "
                ": n.nodeType === 1 ? '<' + n.tagName.toLowerCase() + [...n.attributes].map((a) => ' ' + a.name + '=' + "
                "JSON.stringify(a.value)).sort().join('') + '>' + [...n.childNodes].map(s).join('') + '</>' : ''; "
                "const m = document.getElementById('seite'); return m ? s(m) : null; })()")


def _rundreise_seite_js(seite: str, vm: list[dict[str, Any]]) -> dict[str, Any]:
    """Rundreise `seite_js` (C794): Edge headless rendert die Seite (das Programm läuft im Browser) und die statische
    Konvertierung des VM-Stroms; der DOM von `main#seite` muss gleich sein. Ohne Edge UNVERIFIED."""
    from .host import dienst

    pb = dienst("pruefbild")
    if pb is None:
        return {"verdict": "UNVERIFIED", "grund": "Prüfbild-Werkzeug des Kerns fehlt", "faelle": []}

    if pb.edge() is None:
        return {"verdict": "UNVERIFIED", "grund": "Edge nicht gefunden", "faelle": []}
    faelle = []
    with _laufordner() as ordner:
        for n, fall in enumerate(vm[:4]):
            aktion = (f"zustand = {int(fall['inputs'][1])}, ausfuehren({int(fall['inputs'][0])}), " if fall["inputs"] else "")
            dom: dict[str, Any] = {}
            for art, inhalt, messen in (("js", seite, f"({aktion}{_DOM_TEXT_JS})"),
                                        ("statisch", _seite_aus_strom([int(w) for w in fall["output"]]), _DOM_TEXT_JS)):
                datei = ordner / f"seite-{n}-{art}.html"
                datei.write_text(inhalt, encoding="utf-8")
                try:
                    erg = pb.aufnehmen(datei.resolve().as_uri(), ordner / f"seite-{n}-{art}.png", breite=1000, hoehe=800,
                                       fertig_bis_s=0, warten_s=1.0, messen=messen, messen_frist_s=20.0)
                except (OSError, RuntimeError, ValueError) as fehler:
                    return {"verdict": "UNVERIFIED", "grund": f"Edge: {type(fehler).__name__}: {fehler}", "faelle": faelle}
                dom[art] = erg.get("messung")
            faelle.append({"inputs": fall["inputs"], "ok": bool(dom.get("js")) and dom.get("js") == dom.get("statisch"),
                           "dom_zeichen": [len(dom.get("js") or ""), len(dom.get("statisch") or "")]})
    return {"verdict": "PASS" if faelle and all(f["ok"] for f in faelle) else "FAIL", "faelle": faelle,
            "geprueft": "DOM von main#seite im Edge je Testfall (Knopf über ausfuehren(aktion)): im Browser gebaut gleich der "
                        "statischen Konvertierung des VM-Stroms; höchstens vier Fälle"}


@_im_arbeiter()
def _seite_bauen(ziel: str, bitcode: bytes) -> str:
    """C804: seite/seite_js -- der Bau lässt das Programm auf der VM laufen (Strukturstrom), daher im Arbeiter."""
    from .rahmen import compile_bitcode_to_seite, compile_bitcode_to_seite_js

    return (compile_bitcode_to_seite if ziel == "seite" else compile_bitcode_to_seite_js)(bitcode)


@_im_arbeiter()
def _webseite_bauen(bitcode: bytes, titel: str) -> str:
    from .rahmen import compile_bitcode_to_webseite

    return compile_bitcode_to_webseite(bitcode, title=titel)


@_im_arbeiter()
def _seite_titel(strom: list[int]) -> str:
    from .seitenstruktur import lesen

    return lesen(strom)["titel"]


@_im_arbeiter()
def _seite_aus_strom(strom: list[int]) -> str:
    """Die statische Seite aus dem Strukturstrom der VM (Vergleich der Rundreisen seite und seite_js)."""
    from .seitenstruktur import html

    return html(strom)


@_im_arbeiter()
def _quelltext(ziel: str, bitcode: bytes, angabe: dict[str, Any]) -> str:
    """C804: die Übersetzung in die Zielsprache im Arbeiter."""
    if ziel == "javascript_ohne_export":
        from .targets import compile_bitcode_to_javascript

        return compile_bitcode_to_javascript(bitcode)
    return str(compile_bitcode_to(ziel, bitcode, **angabe))


@_im_arbeiter()
def _lesbar_quelltext(ziel: str, bitcode: bytes, job: str, faelle: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Die lesbare Fassung (`lesbar.erzeugen`) im Arbeiter, wie jede Übersetzung (C804)."""
    from . import lesbar

    return lesbar.erzeugen(ziel, bitcode, job=job, faelle=faelle)


@_im_arbeiter()
def _lesbar_pruefeingaben(bitcode: bytes) -> list[list[int]]:
    from . import lesbar

    return lesbar.pruefeingaben(bitcode)


def _lesbar(ziel: str, bitcode: bytes, vm: list[dict[str, Any]], name: str, art: str) -> tuple[dict[str, Any], bytes | None] | None:
    """Lesbare Fassung neben dem 1:1-Ziel (Owner 20.11.2026: '1 ja' zum lesbaren Zielerzeuger): nur für eine erkannte Kernform
    und die Ziele aus `lesbar.ZIELE`; Rundreise an allen Testfällen und an Grenz- und Zufallsfällen (VM-Ausgabe als Soll).
    Zurück (Eintrag, Dateibytes) -- Bytes nur bei grüner Rundreise; None, wenn es keine lesbare Fassung gibt."""
    from . import lesbar

    if ziel not in lesbar.ZIELE or (ziel == "python_skript" and art != "zahlen"):
        return None
    g = _lesbar_quelltext(ziel, bitcode, name, vm)
    if g is None:
        return None
    zusatz = [f for f in _vm_pruefen(bitcode, [{"inputs": e, "expected": None} for e in _lesbar_pruefeingaben(bitcode)])
              if f["fehler"] is None]
    faelle = [*vm, *zusatz]
    rundreise = _rundreise(ziel, g["quelltext"], bitcode, faelle, art)
    daten = g["quelltext"].encode("utf-8")
    eintrag = {k: g[k] for k in ("form", "k", "funktion", "aufruf", "abweichung", "beispiel", "kiz_sha256")}
    eintrag.update(ziel=ziel, job=name, sprache=lesbar.SPRACHE[ziel], datei=f"{name}-lesbar{lesbar.ZIELE[ziel]}",
                   bytes=len(daten), zeilen=g["quelltext"].count(chr(10)), sha256=hashlib.sha256(daten).hexdigest(),
                   rundreise=rundreise["verdict"], testfaelle=len(vm), grenzfaelle=len(zusatz),
                   gleich=sum(1 for f in rundreise.get("faelle") or [] if f.get("ok")))
    if rundreise["verdict"] != "PASS":
        eintrag["grund"] = rundreise.get("grund") or next(
            (f"Eingabe {f['inputs']}: lesbar {f.get('ziel')}, VM {f.get('vm')}" for f in rundreise.get("faelle") or []
             if not f.get("ok")), "Rundreise nicht grün")
        return eintrag, None
    return eintrag, daten


@_im_arbeiter()
def _klartext(bitcode: bytes) -> str:
    return disassemble_bitcode(bitcode)


def _ziel_erzeugen(ziel: str, bitcode: bytes, vm: list[dict[str, Any]], eintrag: dict[str, Any],
                   name: str, art: str = "auto", titel: str | None = None,
                   nur_vm: bool = False) -> tuple[bytes, str, dict[str, Any], dict[str, Any]]:
    """Das Ziel aus dem Bitcode erzeugen und die Rundreise machen: (Bytes, Dateiname, Angaben, Rundreise).
    Hier, und nur hier, entsteht lesbarer Quelltext der Zielsprache. `art`: Ausgabeart, nur für `AUSGABE_ZIELE`;
    `titel`: Titel der Seite, nur für `webseite`."""
    if ziel in ("seite", "seite_js"):
        seite = _seite_bauen(ziel, bitcode)
        if nur_vm:
            rundreise = {"verdict": "UNVERIFIED", "grund": "nur die KAIZEN-VM (öffentlicher Kanal): keine Rundreise über einen "
                                                          "Host-Interpreter", "faelle": []}
        else:
            rundreise = _rundreise_seite(seite, bitcode, vm) if ziel == "seite" else _rundreise_seite_js(seite, vm)
        start = next((f for f in vm if f["inputs"] in ([], [0, 0])), vm[0])
        return seite.encode("utf-8"), f"{name}.html", {"titel": _seite_titel([int(w) for w in start["output"]])}, rundreise
    if ziel == "webseite":
        seite = _webseite_bauen(bitcode, titel or name)
        rundreise = ({"verdict": "UNVERIFIED", "grund": "nur die KAIZEN-VM (öffentlicher Kanal): keine Rundreise über einen "
                                                        "Host-Interpreter", "faelle": []}
                     if nur_vm else _rundreise_webseite(seite, bitcode, vm))
        return seite.encode("utf-8"), f"{name}{eintrag.get('endung') or '.html'}", {"titel": titel or name}, rundreise
    art = art if ziel in AUSGABE_ZIELE else "auto"
    angabe = {"ausgabe": art} if art != "auto" else {}
    if ziel in EXE_ZIELE:
        daten, info, rundreise = _exe_bauen_und_pruefen(bitcode, EXE_ZIELE[ziel], vm, art)
        endung = ".exe" if EXE_ZIELE[ziel] == "windows" else ""
        return daten, f"{name}{'' if endung else '-linux'}{endung}", {**info, **angabe}, rundreise
    quelle = _quelltext(ziel, bitcode, angabe)
    if nur_vm:
        if ziel not in NUR_VM_SPRACHEN:
            raise ValueError(f"Ziel {ziel} ist mit nur_vm nicht erlaubt")
        # öffentlicher Kanal: der Quelltext ist nur übersetzt, kein Host-Interpreter führt ihn aus
        return (quelle.encode("utf-8"), f"{name}{eintrag.get('endung') or '.txt'}", angabe,
                {"verdict": "UNVERIFIED", "grund": "nur die KAIZEN-VM (öffentlicher Kanal): keine Rundreise über einen "
                                                   "Host-Interpreter", "faelle": []})
    return (quelle.encode("utf-8"), f"{name}{eintrag.get('endung') or '.txt'}", angabe,
            _rundreise(ziel, quelle, bitcode, vm, art))


def _abgelehnte_befehle(fehler: ZielFehler, benutzt: dict[str, Any]) -> list[str]:
    """Welche der benutzten Befehle das Ziel ablehnt: aus dem Grund des Übersetzers gelesen, sonst die erweiterten und die
    Registerbefehle (die einzigen, die ein Ziel überhaupt ablehnt)."""
    grund = fehler.grund or str(fehler)
    namen = [n for n in benutzt["befehle"] if re.search(rf"\b{n}\b", grund)]
    return namen or sorted(set(benutzt["erweitert"]) | {n for n in benutzt["befehle"] if n in REGISTERBEFEHLE})


def _alternativen(uebersicht: dict[str, Any], bitcode: bytes, vm: list[dict[str, Any]], ausser: str,
                  art: str = "auto") -> list[dict[str, Any]]:
    """Gleichwertige Ziele ohne Abweichung, jedes mit Rundreise gegen die VM -- bestandene zuerst. Eine Ersatzfolge aus
    vorhandenen Befehlen (Gleitkomma über Festkomma, Register über Speicherzellen) gibt es noch nicht (offen, C780)."""
    aus = []
    for name in AUTO_REIHE:
        e = _eintrag(uebersicht, name)
        if name == ausser or not e or not e["geht"] or e["abweichung"]:
            continue
        _daten, _datei, _info, rundreise = _ziel_erzeugen(name, bitcode, vm, e, "alt", art)
        aus.append({"art": "anderes_ziel", "ziel": name, "sprache": e["sprache"], "abweichung": None,
                    "rundreise": rundreise["verdict"], "besteht": rundreise["verdict"] == "PASS"})
    return sorted(aus, key=lambda a: not a["besteht"])


#: Registerbreiten (Breitencode -> Bit), wie `registers.WIDTH_BITS`/`CODE_WIDTH`
_REGISTER_MASKE = {0: ["PUSHI:1"], 1: ["PUSHI:255"], 2: ["PUSHI:1", "PUSHI:16", "SHL", "PUSHI:1", "SUB"],
                   3: ["PUSHI:1", "PUSHI:32", "SHL", "PUSHI:1", "SUB"]}
ERSATZ_REGISTER = "register_ueber_speicherzellen"


def register_ersatzfolge(instruktionen: list[str]) -> tuple[list[str] | None, str]:
    """Ersatzfolge (Owner 31.10.2026: 'gleichwertige alternative anbieten'): RALLOC/RFREE/RLOAD/RSTORE auf feste Speicherzellen
    umschreiben -- nur vorhandene Befehle, keine Änderung am Befehlssatz. RALLOC setzt die Zelle auf 0, RLOAD maskiert die Sicht,
    RSTORE ersetzt nur die unteren Sichtbits und lässt die darüber stehen (wie `RegisterPool.write`); RFREE wird zu NOP.
    Sprungziele werden auf die neuen Indizes umgerechnet. Zellen: von 255 abwärts, nie eine vom Programm selbst per LOAD/STORE
    benutzte. Nicht umgeschrieben wird ein Programm mit LOADI/STOREI (dynamische Adressen -- Kollision mit den Registerzellen
    nicht auszuschließen) oder CALLI (dynamische Sprungziele). Fehlerfälle des Originals (doppelte RALLOC, Sicht breiter als das
    Register) bleiben nicht erhalten; die Ersatzfolge gilt nur für Läufe, die das Original fehlerfrei beendet -- das belegt der
    Aufrufer gegen die VM. Ergebnis: (Ersatzfolge, Grund); ohne Registerbefehle oder bei Ablehnung steht None und der Grund."""
    zerlegt = [split_operand_v5(str(i)) for i in instruktionen]
    namen = {n for n, _ in zerlegt}
    if not namen & REGISTERBEFEHLE:
        return None, "das Programm benutzt keine Registerbefehle"
    for sperre in ("LOADI", "STOREI", "CALLI"):
        if sperre in namen:
            return None, f"{sperre}: dynamische Adresse bzw. Sprungziel, Kollision mit den Registerzellen nicht auszuschließen"
    belegt = {ops[0] for n, ops in zerlegt if n in ("LOAD", "STORE")}
    slots = sorted({ops[0] for n, ops in zerlegt if n in REGISTERBEFEHLE})
    frei = [a for a in range(255, 1, -1) if a not in belegt]
    if len(slots) > len(frei):
        return None, f"{len(slots)} Registerplätze, aber nur {len(frei)} freie Speicherzellen"
    zelle = dict(zip(slots, frei))
    teile: list[list[str]] = []
    for name, ops in zerlegt:
        if name == "RALLOC":
            teile.append(["PUSHI:0", f"STORE:{zelle[ops[0]]}"])
        elif name == "RFREE":
            teile.append(["NOP"])
        elif name == "RLOAD":
            teile.append([f"LOAD:{zelle[ops[0]]}", *_REGISTER_MASKE[ops[1]], "AND"])
        elif name == "RSTORE":
            c = zelle[ops[0]]
            teile.append([f"LOAD:{c}", *_REGISTER_MASKE[ops[1]], "NOT", "AND", "OR", f"STORE:{c}"])
        else:
            teile.append([str(i) for i in instruktionen[len(teile):len(teile) + 1]])
    start = [0]
    for t in teile:
        start.append(start[-1] + len(t))
    if start[-1] > 0xFFFF:
        return None, "die Ersatzfolge wäre länger als 65535 Instruktionen"
    aus: list[str] = []
    for (name, ops), t in zip(zerlegt, teile):
        if name in SPRUNGBEFEHLE:
            aus.append(f"{name}:{start[ops[0]]}")
        else:
            aus.extend(t)
    return aus, "ok"


@_im_arbeiter()
def _register_ersatz(bitcode: bytes, vm: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Die Registerersatzfolge bauen und auf der VM gegen die Ausgabe des Originals belegen; sonst None."""
    folge, _grund = register_ersatzfolge(unpack_bitcode(bitcode))
    if folge is None:
        return None
    try:
        ersatz = _packen(folge)
        pruefung = _vm_pruefen(ersatz, [{"inputs": f["inputs"], "expected": f["output"]} for f in vm])
    except (KaizenDecodeError, KaizenRuntimeError, ValueError):
        return None
    if not all(p["ok"] for p in pruefung):
        return None
    return {"bitcode": ersatz, "sha256": hashlib.sha256(ersatz).hexdigest(), "instruktionen": len(folge), "art": ERSATZ_REGISTER}


def _ersatz_alternativen(ersatz: dict[str, Any] | None, gewuenscht: str, vm: list[dict[str, Any]],
                         art: str = "auto") -> list[dict[str, Any]]:
    """Dasselbe Ziel, aber mit der Ersatzfolge als Programm: bei `auto` das erste Programmziel ohne Abweichung."""
    if ersatz is None:
        return []
    u2 = ziele(ersatz["bitcode"])
    for name in ([gewuenscht] if gewuenscht != "auto" else list(AUTO_REIHE)):
        e = _eintrag(u2, name)
        if not e or not e["geht"] or e["art"] == "rahmen" or (e["art"] == "exe" and not e["werkzeugkette"]):
            continue
        if gewuenscht == "auto" and e["abweichung"]:
            continue
        _daten, _datei, _info, rundreise = _ziel_erzeugen(name, ersatz["bitcode"], vm, e, "alt", art)
        return [{"art": "ersatzfolge", "ersatz": ersatz["art"], "ziel": name, "sprache": e["sprache"],
                 "abweichung": e["abweichung"], "rundreise": rundreise["verdict"], "besteht": rundreise["verdict"] == "PASS",
                 "kiz_sha256": ersatz["sha256"], "vm_gleich": True}]
    return []


def _bedarf(root: Path | None, ziel: str, befehle: list[str], anlass: str, beleg: str, alternative: dict[str, Any] | None,
            ereignis: Any) -> dict[str, Any]:
    """Den Bedarf über die vorhandene Bedarfserkennung ablegen (Regel BEFEHLSSATZ, `werkzeugbedarf`); ohne Wurzel nur melden."""
    if root is None:
        return {"ergebnis": "nicht abgelegt", "grund": "keine Wurzel angegeben", "ziel": ziel, "befehle": befehle,
                "anlass": anlass, "alternative": alternative}
    from . import werkzeugbedarf

    return werkzeugbedarf.befehlssatz_melden(root, ziel, befehle, anlass=anlass, beleg=beleg, alternative=alternative,
                                             ereignis=ereignis)


#: Felder der Entwurfsherkunft, die der eigene Agent73-Weg in den Beleg schreibt (Gegenlesen 01.11. 10:41: vorher
#: übernahm job() jedes `anfrage['entwurf']` unbegrenzt, eine fremde Herkunft sah im Beleg aus wie ein Kernentwurf)
ENTWURF_BELEG_FELDER = ("weg", "schablone", "bausteine", "ausdruck", "obergrenze_glieder", "testfaelle")


def _entwurf_fuer_beleg(herkunft: dict[str, Any]) -> dict[str, Any]:
    aus: dict[str, Any] = {"herkunft": "kernentwurf"}
    for k in ENTWURF_BELEG_FELDER:
        v = herkunft.get(k)
        if isinstance(v, bool) or v is None:
            continue
        if isinstance(v, int):
            aus[k] = v
        elif isinstance(v, str):
            aus[k] = v[:300]
        elif isinstance(v, list):
            aus[k] = [str(x)[:40] for x in v[:8]]
    return aus


def job(anfrage: dict[str, Any], *, ablage: Path | None = None, root: Path | str | None = None,
        ereignis: Any = None, _kernentwurf: dict[str, Any] | None = None) -> dict[str, Any]:
    """Siehe `_job`; C804: alles, was das Programm ausführt oder übersetzt, rechnet im Arbeiterprozess des Jobs."""
    with _arbeiter_sitzung():
        return _job(anfrage, ablage=ablage, root=root, ereignis=ereignis, _kernentwurf=_kernentwurf)


def _job(anfrage: dict[str, Any], *, ablage: Path | None = None, root: Path | str | None = None,
         ereignis: Any = None, _kernentwurf: dict[str, Any] | None = None) -> dict[str, Any]:
    """Programmierjob. Felder: `instructions` (Liste oder Text) | `bitcode_hex` | `bitcode` (Bytes) | `beispiel`; `testfaelle`
    [{inputs, expected}] (Pflicht); `ziel` (Sprache, `exe-windows`, `exe-linux`, `auto`; ohne Ziel bleibt es beim KIZ);
    `alternative: 'annehmen'` (geht das Ziel nicht, das erste gleichwertige nehmen); `name` (Dateiname in der Ablage);
    `anzeigen` ('disassemblierung' oder 'hex' -- ausdrücklicher Wunsch nach Lesbarem); `ausgabe` ('auto', 'zahlen', 'text':
    wie Skript- und EXE-Ziele drucken, `AUSGABE_ZIELE`); `titel` (nur Ziel `webseite`: Titel der Seite);
    `nur_vm: true` (öffentlicher Kanal: nur `NUR_VM_ZIELE`, keine Rundreise über einen Host-Interpreter, keine
    Ersatzziele). `root` ist die Wurzel des Wirts für die
    Bedarfserkennung. Liefert immer Daten, nie eine Ausnahme: `ok`, `phase` (wo es endete), `urteil`.
    Geht das Ziel nicht, endet der Job nie nur mit einem Fehler: `alternativen` (mit Rundreise) oder ein `bedarf`."""
    phase = "bauen"
    aus: dict[str, Any] = {"schema": SCHEMA, "ok": False, "phase": phase}
    beleg: dict[str, Any] = {"schema": BELEG_SCHEMA, "zeit": _jetzt(), "urteil": "FAIL"}
    name = str(anfrage.get("name") or "job")
    benannt = bool(anfrage.get("name"))
    wurzel = Path(root) if root is not None else None
    try:
        if ablage is not None and not _NAME.match(name):
            raise ValueError("Name nur aus Buchstaben, Ziffern, - und _ (höchstens 64 Zeichen)")
        art = str(anfrage.get("ausgabe") or "auto")
        if art not in AUSGABEARTEN:
            raise ValueError(f"Ausgabeart {art!r} unbekannt; bekannt: {', '.join(AUSGABEARTEN)}")
        try:
            bitcode = _bitcode_von(anfrage)
        except KaizenDecodeError as fehler:
            # ein Befehl, den KAIZEN nicht hat: Bedarf (Erweiterungsvorschlag), nicht nur ein Fehler
            gefunden = re.search(r"instruction: '([A-Za-z0-9_]+)'", str(fehler))
            if gefunden:
                aus["bedarf"] = beleg["bedarf"] = _bedarf(
                    wurzel, str(anfrage.get("ziel") or "kiz"), [gefunden.group(1)],
                    f"der Auftrag benutzt den Befehl {gefunden.group(1).upper()}, den KAIZEN nicht hat", f"programmierjob {name}",
                    None, ereignis)
            raise
        if not benannt:
            name = f"job-{hashlib.sha256(bitcode).hexdigest()[:12]}"
        beleg.update(name=name, kiz_sha256=hashlib.sha256(bitcode).hexdigest(), kiz_bytes=len(bitcode),
                     befehlssaetze=befehlssaetze(bitcode), container=bitcode_info(bitcode)["container_bytes"])
        if _kernentwurf is not None:
            # Herkunft des Kernentwurfs im Beleg (etwa die Obergrenze der Glieder einer Iteration) -- nur vom eigenen
            # Agent73-Weg (Schlüsselwortparameter, nicht aus der Anfrage), Weißliste, Längengrenze, gekennzeichnet
            beleg["entwurf"] = _entwurf_fuer_beleg(_kernentwurf)
        aus.update(kiz_sha256=beleg["kiz_sha256"], kiz_bytes=len(bitcode), befehlssaetze=beleg["befehlssaetze"],
                   bitcode_hex=bitcode.hex())
        anzeigen = anfrage.get("anzeigen")
        if anzeigen == "disassemblierung":
            aus["klartext"] = _klartext(bitcode)
        elif anzeigen == "hex":
            aus["hex"] = bitcode.hex(" ", 1)

        phase = "testfaelle"
        faelle = _testfaelle(anfrage.get("testfaelle"))
        vm = _vm_pruefen(bitcode, faelle)
        beleg["testfaelle"] = aus["testfaelle"] = vm
        rot = [i for i, f in enumerate(vm) if not f["ok"]]
        if rot:
            aus["phase"] = "vm-rot"
            aus["fehler"] = f"Testfall {rot[0]} rot: erwartet {vm[rot[0]]['expected']}, VM {vm[rot[0]]['output']}" + (
                f" ({vm[rot[0]]['fehler']})" if vm[rot[0]]["fehler"] else "") + " -- kein Ziel erzeugt"
            beleg["fehler"] = aus["fehler"]
            return _abschliessen(aus, beleg, ablage, name)

        phase = "ziel"
        gewuenscht = anfrage.get("ziel")
        nur_vm = anfrage.get("nur_vm") is True
        if nur_vm and gewuenscht not in NUR_VM_ZIELE:
            aus["phase"] = "ziel"
            aus["fehler"] = beleg["fehler"] = (f"Ziel {gewuenscht or 'keines'}: hier gehen nur die KAIZEN-VM und "
                                               f"{', '.join(sorted(NUR_VM_ZIELE))} (öffentlicher Kanal, kein Host-Interpreter)")
            return _abschliessen(aus, beleg, ablage, name)
        # Befund 1 (01.11.): mit nur_vm keine Zielübersicht -- ziele() fragt gcc/zig ab (Host-Prozesse); nur das
        # eine Rahmenziel, in Python übersetzt, ohne Prozess
        uebersicht = _nur_vm_uebersicht(bitcode, str(gewuenscht)) if nur_vm else ziele(bitcode)
        beleg["ziele"] = {z["name"]: z["geht"] for z in uebersicht["ziele"]}
        aus["moegliche_ziele"] = beleg["moegliche_ziele"] = uebersicht["moeglich"]
        dateien: list[tuple[str, bytes]] = [(f"{name}.kiz", bitcode)]
        if gewuenscht:
            ersatz_fuer, ziel_bitcode, ersatzfolge = None, bitcode, None
            try:
                ohne = all(not f["inputs"] for f in vm) or ("aktion" if all(len(f["inputs"]) in (0, 2) for f in vm) else False)
                ziel = ziel_waehlen(uebersicht, str(gewuenscht), ohne_eingaben=ohne)
            except ZielFehler as fehler:
                aus["fehler"] = beleg["fehler"] = f"{type(fehler).__name__}: {fehler}"
                ziel = None
                if fehler.art in ("geht_nicht", "keines", "werkzeugkette") and not nur_vm:
                    ersatz = _register_ersatz(bitcode, vm)
                    alternativen = sorted([*_ersatz_alternativen(ersatz, fehler.ziel, vm, art),
                                           *_alternativen(uebersicht, bitcode, vm, fehler.ziel, art)],
                                          key=lambda a: not a["besteht"])
                    aus["alternativen"] = beleg["alternativen"] = alternativen
                    gut = next((a for a in alternativen if a["besteht"]), None)
                    benutzt = beleg["befehlssaetze"]
                    if fehler.art == "geht_nicht":
                        befehle = _abgelehnte_befehle(fehler, benutzt)
                    else:
                        befehle = sorted(set(benutzt["erweitert"]) | {n for n in benutzt["befehle"] if n in REGISTERBEFEHLE})
                    if fehler.art != "werkzeugkette" and (gut is not None or not uebersicht["moeglich"]):
                        aus["bedarf"] = beleg["bedarf"] = _bedarf(
                            wurzel, fehler.ziel, befehle or sorted(benutzt["befehle"]),
                            f"Ziel {fehler.ziel} kann den benutzten Befehlssatz nicht darstellen: {fehler.grund or fehler}",
                            f"programmierjob {name}", gut, ereignis)
                    if anfrage.get("alternative") == "annehmen" and gut is not None and not nur_vm:
                        ziel = gut["ziel"]
                        ersatz_fuer = fehler.ziel if ziel != fehler.ziel else None
                        if gut["art"] == "ersatzfolge":
                            ziel_bitcode, ersatzfolge = ersatz["bitcode"], ersatz
                            dateien.append((f"{name}-ersatz.kiz", ersatz["bitcode"]))
                if fehler.art == "unbekannt":
                    # ein Ziel, das KAIZEN nicht kennt (etwa Rust, Go, C#): gezählter Bedarf -- so entsteht die Rangfolge der
                    # fehlenden Ziele aus echten Anfragen, nicht aus einer Schätzung
                    aus["bedarf"] = beleg["bedarf"] = _bedarf(
                        wurzel, fehler.ziel, ["ZIEL"], f"das Ziel {fehler.ziel} gibt es in KAIZEN nicht", f"programmierjob {name}",
                        None, ereignis)
                if ziel is None:
                    aus["phase"] = "ziel"
                    return _abschliessen(aus, beleg, ablage, name)
                aus.pop("fehler", None)
                beleg.pop("fehler", None)
            e = _eintrag(ziele(ziel_bitcode) if ersatzfolge else uebersicht, ziel) or {}
            aus["ziel"] = beleg["ziel"] = {"name": ziel, "gewuenscht": str(gewuenscht), "abweichung": e.get("abweichung"),
                                           "sprache": e.get("sprache"), **({"ersatz_fuer": ersatz_fuer} if ersatz_fuer else {}),
                                           **({"ersatzfolge": ersatzfolge["art"], "ersatz_kiz_sha256": ersatzfolge["sha256"]}
                                              if ersatzfolge else {})}
            phase = "erzeugen"
            try:
                titel = str(anfrage.get("titel") or "").strip()[:200] or None
                daten, zieldatei, info, rundreise = _ziel_erzeugen(ziel, ziel_bitcode, vm, e, name, art, titel, nur_vm)
            except KaizenBuildError as fehler:
                raise ValueError(f"EXE-Bau gescheitert: {fehler}") from fehler
            aus["ziel"].update(info)
            aus["ziel"].update(datei=zieldatei, bytes=len(daten), sha256=hashlib.sha256(daten).hexdigest())
            beleg["ziel"] = dict(aus["ziel"])
            beleg["rundreise"] = aus["rundreise"] = rundreise
            if rundreise["verdict"] == "FAIL":
                aus["phase"] = "rundreise-rot"
                aus["fehler"] = f"Rundreise {ziel} rot: Ausgabe des Ziels weicht von der VM ab -- Zieldatei nicht abgelegt"
                beleg["fehler"] = aus["fehler"]
                return _abschliessen(aus, beleg, ablage, name)
            dateien.append((zieldatei, daten))
            aus["ziel"]["rundreise"] = rundreise["verdict"]
            if not nur_vm and ersatzfolge is None and rundreise["verdict"] == "PASS":
                lesbar_eintrag = _lesbar(ziel, ziel_bitcode, vm, name, art)
                if lesbar_eintrag is not None:
                    eintrag_lesbar, lesbar_daten = lesbar_eintrag
                    beleg["lesbar"] = dict(eintrag_lesbar)
                    aus["lesbar"] = dict(eintrag_lesbar)
                    if lesbar_daten is not None:
                        dateien.append((eintrag_lesbar["datei"], lesbar_daten))
                        aus["lesbar"]["quelltext"] = lesbar_daten.decode("utf-8")

        phase = "ablage"
        aus["phase"] = "fertig"
        aus["ok"] = True
        beleg["urteil"] = "UNVERIFIED" if (beleg.get("rundreise") or {}).get("verdict") == "UNVERIFIED" else "PASS"
        return _abschliessen(aus, beleg, ablage, name, dateien)
    except UeberschreibenGesperrt:
        # wie `werkstatt.bearbeiten`: die Sperre ist kein Jobfehler, der Aufrufer (Kern: 403) muss sie sehen
        raise
    except (KaizenDecodeError, KaizenRuntimeError, ValueError, OSError, KaizenBuildError, ArbeiterFehler) as fehler:
        aus.update(ok=False, phase=phase, fehler=f"{type(fehler).__name__}: {fehler}")
        if phase in ("bauen", "testfaelle"):
            aus.update(_code_felder(fehler, "bauen", None))
        beleg["fehler"] = aus["fehler"]
        return _abschliessen(aus, beleg, ablage, name)


def _neuer_belegpfad(ablage: Path, name: str) -> Path:
    """Ein noch freier Belegname: Zeitstempel mit Mikrosekunden, bei Gleichstand (gleicher Takt der Uhr) ein Zähler -- zwei Jobs
    ohne Überschreibrecht im selben Augenblick ergeben zwei Belege, nie einen Fehler am Beleg."""
    stempel = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    pfad = ablage / f"{name}-beleg-{stempel}.kiz"
    zaehler = 2
    while pfad.exists():
        pfad = ablage / f"{name}-beleg-{stempel}-{zaehler}.kiz"
        zaehler += 1
    return pfad


def _abschliessen(aus: dict[str, Any], beleg: dict[str, Any], ablage: Path | None, name: str,
                  dateien: list[tuple[str, bytes]] | None = None) -> dict[str, Any]:
    """Ablage: `.kiz` und Zieldatei nur bei grünem Job, der Beleg (KIZ) immer, wenn eine Ablage da ist."""
    aus["urteil"] = beleg["urteil"] = beleg["urteil"] if aus["ok"] else "FAIL"
    if ablage is None:
        return aus
    try:
        ablage.mkdir(parents=True, exist_ok=True)
        beleg_pfad = ablage / f"{name}-beleg.kiz"
        if beleg_pfad.exists() and not UEBERSCHREIBEN.get():
            # ein Beleg ist ein Verlauf: ohne Überschreibrecht kommt ein neuer dazu, der alte bleibt
            beleg_pfad = _neuer_belegpfad(ablage, name)
        gleich = {d for d, daten in dateien or [] if (ablage / d).is_file() and (ablage / d).read_bytes() == daten}
        for datei in [*(d for d, _ in dateien or [] if d not in gleich), beleg_pfad.name]:
            _ueberschreiben_pruefen(ablage / datei)
        geschrieben = []
        for datei, daten in dateien or []:
            if datei not in gleich:
                (ablage / datei).write_bytes(daten)
            geschrieben.append(datei)
        beleg["dateien"] = geschrieben
        _beleg_schreiben(beleg_pfad, beleg)
        aus["dateien"] = [*geschrieben, beleg_pfad.name]
        aus["beleg"] = str(beleg_pfad)
    except UeberschreibenGesperrt:
        raise
    except OSError as fehler:
        aus.update(ok=False, phase="ablage", fehler=f"{type(fehler).__name__}: {fehler}", urteil="FAIL")
    return aus


# --------------------------------------------------------------------------- Agent73-Weg (C780.2)
#: Felder, mit denen ein Fremdmodell Zielquelltext statt einer Instruktionsfolge liefern würde -- für diesen Weg nie zulässig
QUELLTEXT_FELDER = ("quelltext", "quellcode", "source", "source_code", "sourcecode", "code", "zielquelltext", "program", "programm")
#: Felder, die den Bitcode am Kern vorbei festlegen würden: ein Agent73-Auftrag nimmt ihn nur aus Kern, Entwurf oder `vorschlag`
_BITCODE_FELDER = ("instructions", "bitcode", "bitcode_hex")
MAX_VORSCHLAG_SCHRITTE = 4000
_VORSCHLAG_TOKEN = re.compile(r"^[A-Za-z0-9_@:.\-]{1,64}$")


def _vorschlag_folge(roh: Any) -> list[str]:
    """Ein Modellvorschlag ist nur eine Instruktionsfolge (Liste oder Text, auch Sprungmarken `name:`/`@name`); alles, was nach
    Quelltext einer Programmiersprache aussieht, wird abgelehnt (ValueError)."""
    if isinstance(roh, str):
        teile = [t for t in re.split(r"[\s,;]+", roh.strip()) if t]
    elif isinstance(roh, list):
        teile = [str(t).strip() for t in roh]
    else:
        raise ValueError("'vorschlag' muss eine Instruktionsfolge sein (Liste oder Text)")
    if not teile or len(teile) > MAX_VORSCHLAG_SCHRITTE:
        raise ValueError(f"'vorschlag' braucht 1 bis {MAX_VORSCHLAG_SCHRITTE} Instruktionen")
    schlecht = next((t for t in teile if not _VORSCHLAG_TOKEN.match(t)), None)
    if schlecht is not None:
        raise ValueError(f"'{schlecht[:40]}' ist keine KIZ-Instruktion (das sieht nach Quelltext aus)")
    namen = [t.split(":", 1)[0].upper() for t in teile if not t.endswith(":") and not t.startswith("@")]
    if not any(n in OPCODES_V5 or n in EXT_OPCODES for n in namen):
        raise ValueError("'vorschlag' enthält keinen einzigen KAIZEN-Befehl")
    return teile


def _aufgeloest(folge: list[str]) -> list[str]:
    """Sprungmarken auflösen (wie der Werkzeugbau); was der Assembler nicht kennt, bleibt stehen -- das Packen meldet es dann."""
    from .isa_v5 import assemble_v5

    try:
        return list(assemble_v5(folge))
    except Exception:  # noqa: BLE001 -- die Ablehnung kommt aus job() mit Befehl und Bedarf
        return folge


def _entwurf_faelle(faelle: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{"eingaben": f["inputs"], "erwartet_ausgabe": f["expected"], **({"text": True} if f.get("text") else {})}
            for f in faelle]


@_im_arbeiter()
def _entwerfen(zweck: str, faelle: list[dict[str, Any]], schlagworte: Any, root: str | None) -> dict[str, Any]:
    """C804: der Entwurf des Kerns prüft seine Kandidaten auf der VM -- im Arbeiter."""
    from . import entwurf

    return entwurf.entwerfen(zweck, faelle, schlagworte=schlagworte, root=None if root is None else Path(root))


def agent73_job(anfrage: dict[str, Any], *, ablage: Path | None = None, root: Path | str | None = None,
                ereignis: Any = None) -> dict[str, Any]:
    """Siehe `_agent73_job`; C804: Entwurf und Job in einem Arbeiterprozess."""
    with _arbeiter_sitzung():
        return _agent73_job(anfrage, ablage=ablage, root=root, ereignis=ereignis)


def _agent73_job(anfrage: dict[str, Any], *, ablage: Path | None = None, root: Path | str | None = None,
                 ereignis: Any = None) -> dict[str, Any]:
    """Programmierauftrag eines Agenten (C780.2; erst der eigene Entwurf, dann ein Modell). Felder: `zweck`, `testfaelle`
    (Pflicht), `ziel`, `name`, `alternative`, `anzeigen`, `schlagworte`, optional `vorschlag` (Instruktionsfolge eines Modells)
    und `herkunft` ({autor, modell}). Der Bitcode entsteht in dieser Reihenfolge: (1) `beispiel` aus dem Kern, (2) der eigene
    Entwurf des Kerns (`entwurf.entwerfen`, ohne Modell), (3) der Modellvorschlag -- nur als Instruktionsfolge, die der Kern
    übersetzt und auf der VM prüft. Zielquelltext vom Modell (`quelltext`, `code` …) oder ein am Kern vorbei gesetzter Bitcode
    wird abgelehnt (`QUELLTEXT_ABGELEHNT`, kein Ziel); ohne Weg meldet der Kern einen Bedarf (`KEIN_KIZ_WEG`, Regel FEHLT),
    nie stillen Zielcode. Danach der ganz normale `job()` (VM, Ziel, Rundreise, Beleg). Liefert immer Daten."""
    herkunft_in = anfrage.get("herkunft") if isinstance(anfrage.get("herkunft"), dict) else {}
    aus: dict[str, Any] = {"schema": SCHEMA, "ok": False, "phase": "quelle", "urteil": "FAIL", "quelle": None,
                           "herkunft": {"autor": str(herkunft_in.get("autor") or "agent73")[:40],
                                        "modell": str(herkunft_in.get("modell") or "")[:80] or None}}

    def ablehnen(urteil: str, phase: str, fehler: str, **mehr: Any) -> dict[str, Any]:
        aus.update(urteil=urteil, phase=phase, fehler=fehler, **mehr)
        if ereignis is not None:
            ereignis("kaizen.programmierjob.agent73", {"urteil": urteil, "phase": phase, "quelle": aus["quelle"]})
        return aus

    for feld in QUELLTEXT_FELDER:
        if anfrage.get(feld) not in (None, "", []):
            return ablehnen("QUELLTEXT_ABGELEHNT", "abgelehnt",
                            f"Feld '{feld}': ein Fremdmodell darf hier keinen Zielquelltext liefern -- nur eine KIZ-"
                            "Instruktionsfolge als 'vorschlag'; den Zielquelltext erzeugt der Kern am Ende aus dem Bitcode")
    fest = [f for f in _BITCODE_FELDER if anfrage.get(f) not in (None, "", [])]
    if fest:
        return ablehnen("QUELLTEXT_ABGELEHNT", "abgelehnt",
                        f"Feld '{fest[0]}' setzt den Bitcode am Kern vorbei -- Agent73 liefert 'zweck' und Testfälle, einen "
                        "Modellvorschlag nur als 'vorschlag'")
    try:
        faelle = _testfaelle(anfrage.get("testfaelle"))
    except ValueError as fehler:
        return ablehnen("FAIL", "testfaelle", str(fehler))
    zweck = str(anfrage.get("zweck") or "").strip()
    gemeinsam = {k: anfrage[k] for k in ("testfaelle", "ziel", "name", "alternative", "anzeigen", "ausgabe", "titel", "nur_vm")
                 if k in anfrage}
    # vom Kern selbst abgeleitete Testfälle (entwurf_liste.selbst_testfaelle) sind im Ergebnis und im Beleg gekennzeichnet; nur
    # dieser eine Wert wird angenommen
    selbst = anfrage.get("testfaelle_herkunft") == TESTFAELLE_SELBST
    if selbst:
        aus["testfaelle_herkunft"] = TESTFAELLE_SELBST

    def lauf(quelle: str, eingabe: dict[str, Any], kernentwurf: dict[str, Any] | None = None) -> dict[str, Any]:
        ergebnis = job({**gemeinsam, **eingabe}, ablage=ablage, root=root, ereignis=ereignis, _kernentwurf=kernentwurf)
        ergebnis["quelle"] = quelle
        ergebnis["herkunft"] = aus["herkunft"]
        if selbst:
            ergebnis["testfaelle_herkunft"] = TESTFAELLE_SELBST
        return ergebnis

    def ausgang(art: str, grund: str = "", sha: str | None = None) -> None:
        if root is None or not zweck:
            return
        try:
            from . import entwurf

            entwurf.ausgang_vermerken(root, art, zweck=zweck, grund=grund, sha256=sha, ereignis=ereignis)
        except (OSError, ValueError):  # der Zähler ist Beleg, kein Grund, den Job zu kippen
            pass

    if anfrage.get("beispiel"):
        aus["quelle"] = "kern"
        return lauf("kern", {"beispiel": anfrage["beispiel"]})

    entwurf_grund = "kein Zweck angegeben"
    if zweck:
        e = _entwerfen(zweck, _entwurf_faelle(faelle), anfrage.get("schlagworte"), None if root is None else str(root))
        if e.get("ok"):
            # der Entwurf weiß, ob er Zahlen oder Text erzeugt (01.11.2026: eine Folge 50 51 52 druckte sonst '234')
            art = {"ausgabe": e["ausgabe"]} if e.get("ausgabe") in ("zahlen", "text") and "ausgabe" not in anfrage else {}
            herkunft = {k: e["herkunft"][k] for k in ("weg", "schablone", "bausteine", "ausdruck", "obergrenze_glieder")
                        if k in e["herkunft"]}
            if selbst:
                herkunft["testfaelle"] = TESTFAELLE_SELBST
            ergebnis = lauf("entwurf", {"instructions": _aufgeloest(list(e["instructions"])), **art}, herkunft)
            ergebnis["entwurf"] = {k: e["herkunft"].get(k) for k in ("weg", "schablone", "bausteine", "ausdruck")}
            if "obergrenze_glieder" in herkunft:
                ergebnis["entwurf"]["obergrenze_glieder"] = herkunft["obergrenze_glieder"]
            if ergebnis.get("phase") != "bauen" and ergebnis.get("phase") != "vm-rot":
                ausgang("selbst", sha=ergebnis.get("kiz_sha256"))
                return ergebnis
            entwurf_grund = f"der Entwurf des Kerns ergab keinen grünen Bitcode: {ergebnis.get('fehler')}"
        else:
            # 800 statt 300 Zeichen: die Rückfrage der Regel FOLGE nennt zwei Folgenformen und endet mit dem gesuchten Testfall
            # (01.11.2026: gekürzt fehlte '… dazu', der Chat erkannte die Nachfrage nicht)
            entwurf_grund = str(e.get("grund") or "kein Entwurf")[:800]
    aus["entwurf_grund"] = entwurf_grund

    if anfrage.get("vorschlag") not in (None, "", []):
        aus["quelle"] = "modell"
        try:
            folge = _vorschlag_folge(anfrage["vorschlag"])
        except ValueError as fehler:
            ausgang("beide_gescheitert", f"{entwurf_grund}; Vorschlag ungültig: {fehler}")
            return ablehnen("VORSCHLAG_UNGUELTIG", "vorschlag", str(fehler))
        ergebnis = lauf("modell", {"instructions": _aufgeloest(folge)})
        ergebnis["entwurf_grund"] = entwurf_grund
        if ergebnis["ok"] or ergebnis.get("phase") not in ("bauen", "vm-rot"):
            ausgang("rueckfall_modell", entwurf_grund, ergebnis.get("kiz_sha256"))
            return ergebnis
        ausgang("beide_gescheitert", f"{entwurf_grund}; Vorschlag: {ergebnis.get('fehler')}")
        ergebnis["urteil"] = "VORSCHLAG_UNGUELTIG" if ergebnis.get("phase") == "bauen" else ergebnis.get("urteil", "FAIL")
        return ergebnis

    bedarf = None
    if root is not None and zweck:
        try:
            from . import werkzeugbedarf

            bedarf = werkzeugbedarf.fehlt_pruefen(root, zweck, _entwurf_faelle(faelle), schlagworte=anfrage.get("schlagworte"),
                                                  ereignis=ereignis)
        except Exception as fehler:  # noqa: BLE001 -- der Bedarf ist Zugabe, die Meldung bleibt
            bedarf = {"ergebnis": "nicht abgelegt", "grund": f"{type(fehler).__name__}: {fehler}"}
    ausgang("beide_gescheitert", f"{entwurf_grund}; kein Modellvorschlag")
    return ablehnen("KEIN_KIZ_WEG", "kein-kiz-weg",
                    f"Für diesen Auftrag gibt es keinen KIZ-Weg: {entwurf_grund}. Es entsteht bewusst kein Zielcode; Bedarf "
                    "gemeldet. Ein Modell kann eine KIZ-Instruktionsfolge als 'vorschlag' liefern (der Kern prüft sie auf der VM).",
                    bedarf=bedarf)


__all__ = ["BELEG_SCHEMA", "ERSATZ_REGISTER", "TESTFAELLE_SELBST", "EXE_ZIELE", "SCHEMA", "QUELLTEXT_FELDER", "ZielFehler", "agent73_job", "register_ersatzfolge", "befehlssaetze", "beleg_lesen", "bitcode_aus", "job",
           "testfaelle_aus_text", "ziel_waehlen", "ziele"]
