# SPDX-License-Identifier: Apache-2.0
"""KAIZEN-Binärbau: aus einem `.kiz` ein echtes Programm für Windows und Linux.

Owner 2026-09-20: „c compiler hier im system installieren … compiler für
binarys fest integriert implementieren“ und „auch für linux binary
natürlich die compiler“ / 'dann zig fest integriert implementieren'.

**Warum das kein weiteres Emitter-Backend ist.** `targets.py` erzeugt
Quelltext -- das ist reine Umschreibung und braucht nichts ausser Python.
Hier läuft ein **fremdes Programm** auf dem Rechner, das scheitern,
fehlen oder eine andere Fassung haben kann. Beides zu vermischen hiesse,
dass ein fehlender Compiler wie ein Übersetzungsfehler aussieht. Deshalb
ein eigenes Modul mit eigener Diagnose.

Die beiden Werkzeugketten
-------------------------

=========  ==================  =============================================
Ziel       Werkzeug            Warum dieses
=========  ==================  =============================================
windows    ``gcc`` (MinGW-w64) oder ``zig cc`` für Windows
linux      ``gcc`` für Linux  oder ``zig cc`` für Linux
=========  ==================  =============================================

`zig cc` ist hier bewusst **kein Zig**, sondern Zigs eingebautes Clang mit
mitgelieferten Zielsystemen. Deshalb baut dieselbe Datei ohne weitere
Installation für Windows *und* Linux, und `zig` kann bei Bedarf auch das
Windows-Ziel übernehmen, wenn kein `gcc` da ist.

Bei GCC bestimmt ``-dumpmachine`` das tatsaechliche Ziel. Ein Linux-GCC ist
kein MinGW, und ein MinGW-GCC ist kein Linux-Crosscompiler.

Was hier **nicht** passiert: es wird nichts heruntergeladen und nichts
installiert. Fehlt eine Werkzeugkette, sagt `toolchains()` das -- der
Aufrufer entscheidet, was dann zu tun ist.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

from .isa import KaizenDecodeError
from .targets import compile_bitcode_to_c

#: Wo winget seine Pakete ablegt. Ein frisch installierter Compiler ist im
#: PATH des **laufenden** Prozesses noch nicht sichtbar -- genau das ist beim
#: Einrichten passiert. Deshalb wird hier zusaetzlich nachgesehen, statt sich
#: allein auf den PATH zu verlassen.
_WINGET_PACKAGES = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Packages"

_EXTRA_BIN_GLOBS = (
    "BrechtSanders.WinLibs*/mingw64/bin",
    "zig.zig*/zig-*",
    "LLVM.LLVM*/bin",
)

BUILD_TIMEOUT_S = 300

TARGET_TRIPLES = {
    "linux": "x86_64-linux-gnu",
    "windows": "x86_64-windows-gnu",
}


class KaizenBuildError(RuntimeError):
    """Der Bau ist gescheitert -- mit der Ausgabe des Übersetzers."""


class KaizenBuildAbgebrochen(KaizenBuildError):
    """Der Bau wurde auf Wunsch abgebrochen (Studio: Knopf Abbrechen) -- der Übersetzer samt Kindprozessen ist beendet."""


def _prozessbaum_beenden(proc: subprocess.Popen) -> None:
    """Den Übersetzer und seine Kinder beenden: unter Windows startet `gcc` `cc1`/`ld`, ein einfaches `kill` liesse sie weiterrechnen."""
    try:
        if os.name == "nt":
            from .host import prozess_zusatz as ohne_fenster

            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True, timeout=15,
                           **ohne_fenster())
        else:
            proc.kill()
    except (OSError, subprocess.SubprocessError):
        proc.kill()
    try:
        proc.communicate(timeout=10)
    except (OSError, subprocess.SubprocessError):
        pass


def _uebersetzer_laufen(command: list[str], abbruch: threading.Event | None) -> subprocess.CompletedProcess:
    """Der Übersetzer als Kindprozess mit Zeitgrenze (BUILD_TIMEOUT_S) und Abbruch: alle halbe Sekunde wird nachgesehen."""
    try:
        proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                encoding="utf-8", errors="replace")
    except OSError as error:
        raise KaizenBuildError(f"Uebersetzer nicht startbar: {error}") from error
    beginn = time.monotonic()
    while True:
        if abbruch is not None and abbruch.is_set():
            _prozessbaum_beenden(proc)
            raise KaizenBuildAbgebrochen("Bau abgebrochen")
        try:
            stdout, stderr = proc.communicate(timeout=0.5)
            return subprocess.CompletedProcess(command, proc.returncode, stdout, stderr)
        except subprocess.TimeoutExpired:
            pass
        if abbruch is not None and abbruch.is_set():
            _prozessbaum_beenden(proc)
            raise KaizenBuildAbgebrochen("Bau abgebrochen")
        if time.monotonic() - beginn > BUILD_TIMEOUT_S:
            _prozessbaum_beenden(proc)
            raise KaizenBuildError(f"Uebersetzer nach {BUILD_TIMEOUT_S}s abgebrochen")


def _extra_bin_dirs() -> list[Path]:
    out: list[Path] = []
    if not _WINGET_PACKAGES.is_dir():
        return out
    for pattern in _EXTRA_BIN_GLOBS:
        out.extend(p for p in _WINGET_PACKAGES.glob(pattern) if p.is_dir())
    return out


def _find(tool: str) -> str | None:
    """`shutil.which`, danach die winget-Ablage."""
    found = shutil.which(tool)
    if found:
        return found
    for d in _extra_bin_dirs():
        for name in (tool, tool + ".exe"):
            candidate = d / name
            if candidate.is_file():
                return str(candidate)
    return None


def _version_of(executable: str, *args: str) -> str | None:
    try:
        # `text=True` ohne `encoding=` decodiert mit der Locale -- auf
        # Windows cp1252. Ein Übersetzer, der einen Umlaut oder ein
        # UTF-8-Zeichen in seiner Versionszeile führt, wirft dann einen
        # UnicodeDecodeError statt eine Version zu liefern.
        result = subprocess.run([executable, *args], capture_output=True, text=True,
                                encoding="utf-8", errors="replace", timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    text = (result.stdout or result.stderr or "").strip()
    return text.splitlines()[0] if text else None


def _gcc_ziele(triple: str | None) -> list[str]:
    if not triple:
        return []
    ziel = triple.casefold()
    if "mingw" in ziel or "windows" in ziel:
        return ["windows"]
    if "linux" in ziel:
        return ["linux"]
    return []


def toolchains() -> dict[str, dict[str, Any]]:
    """Was auf diesem Rechner real vorhanden ist.

    Wird bei **jedem** Aufruf neu ermittelt: ein Compiler kann zwischen
    zwei Aufrufen dazukommen, und eine zwischengespeicherte Antwort wäre
    genau dann falsch, wenn es darauf ankommt.
    """
    gcc = _find("gcc")
    zig = _find("zig")
    gcc_target = _version_of(gcc, "-dumpmachine") if gcc else None
    gcc_ziele = _gcc_ziele(gcc_target)
    zig_version = _version_of(zig, "version") if zig else None
    return {
        "gcc": {"path": gcc, "version": _version_of(gcc, "--version") if gcc else None,
                "target": gcc_target, "builds": gcc_ziele,
                "diagnose": (f"GCC-Ziel nicht unterstuetzt: {gcc_target or 'nicht abfragbar'}"
                             if gcc and not gcc_ziele else None)},
        "zig": {"path": zig, "version": zig_version,
                "builds": ["linux", "windows"] if not zig or zig_version else [],
                "diagnose": "Zig-Version nicht abfragbar" if zig and not zig_version else None},
    }


def available_targets() -> list[str]:
    """Die Zielsysteme, für die hier und jetzt gebaut werden kann."""
    chains = toolchains()
    out: set[str] = set()
    for chain in chains.values():
        if chain["path"]:
            out.update(chain["builds"])
    return sorted(out)


def _command_for(target: str, source: Path, out: Path, chains: dict[str, dict[str, Any]],
                 optimize: str) -> list[str]:
    if chains["gcc"]["path"] and target in chains["gcc"]["builds"]:
        return [chains["gcc"]["path"], str(source), "-o", str(out), optimize, "-std=c99"]
    if chains["zig"]["path"] and target in chains["zig"]["builds"]:
        return [chains["zig"]["path"], "cc", str(source), "-o", str(out),
                "-target", TARGET_TRIPLES[target], optimize, "-std=c99"]
    if target == "windows":
        raise KaizenBuildError(
            "kein Uebersetzer fuer Windows gefunden (MinGW-GCC oder `zig cc` erforderlich)")
    raise KaizenBuildError(
        "kein Uebersetzer fuer Linux gefunden (Linux-GCC oder `zig cc` erforderlich)")


def build_binary(bitcode: bytes, out_path: Path | str, *, target: str = "windows",
                 optimize: str = "-O2", keep_c: Path | str | None = None,
                 rahmen: str | None = None, abbruch: threading.Event | None = None,
                 ausgabe: str = "auto", sprache: str = "de") -> dict[str, Any]:
    """`.kiz` (ISA-Teil) -> ausführbares Programm. `sprache` betrifft nur Kommentare und Meldungen des C-Zwischenschritts.

    Der Weg ist immer derselbe: Bitcode -> C99 (`targets.compile_bitcode_to_c`)
    -> Übersetzer. Der C-Zwischenschritt ist **kein Umweg**, sondern der
    Grund, warum ein einziges Backend zwei Betriebssysteme bedient.

    `keep_c` legt den erzeugten C-Quelltext ab, statt ihn wegzuwerfen -- für
    den Fall, dass der Übersetzer etwas meldet, das man nachlesen will.
    """
    target = target.lower()
    if target not in TARGET_TRIPLES:
        raise KaizenBuildError(f"unbekanntes Ziel {target!r}; bekannt: {sorted(TARGET_TRIPLES)}")
    out_path = Path(out_path)
    chains = toolchains()

    try:
        # `compile_bitcode_to_c` übersetzt den ISA-Teil.
        if rahmen == "konsole":
            # ADR-0425: interaktive Konsole statt eines einzigen Laufs mit Argumenten
            from .rahmen import compile_bitcode_to_konsole_c

            c_source = compile_bitcode_to_konsole_c(bitcode)
        elif rahmen == "einzellauf":
            # C175: ein Lauf mit den Zahlen der Kommandozeile, Text oder Zahlen wie das Python-Skript
            from .rahmen import compile_bitcode_to_einzellauf_c

            c_source = compile_bitcode_to_einzellauf_c(bitcode, ausgabe=ausgabe)
        elif rahmen == "dialog":
            # ADR-0443: Textzeilen statt Zahlen -- dasselbe Programm wie im Browser und als Python-Skript
            from .rahmen import compile_bitcode_to_dialog_c

            c_source = compile_bitcode_to_dialog_c(bitcode)
        elif rahmen:
            raise KaizenBuildError(f"unbekannter Rahmen {rahmen!r}; bekannt: konsole, dialog")
        else:
            c_source = compile_bitcode_to_c(bitcode)
    except (KaizenDecodeError, KaizenBuildError):
        raise
    except Exception as error:                              # noqa: BLE001
        raise KaizenBuildError(f"C-Erzeugung gescheitert: {error}") from error

    if sprache == "en":
        from .zieltext_en import englisch

        c_source = englisch("c", c_source)
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "kaizen_program.c"
        source.write_text(c_source, encoding="utf-8")
        if keep_c is not None:
            Path(keep_c).write_text(c_source, encoding="utf-8")
        command = _command_for(target, source, out_path, chains, optimize)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        # Wie oben: Übersetzerfehler enthalten regelmaessig Nicht-ASCII (Pfade, Quelltextausschnitte); `_uebersetzer_laufen`
        # liest deshalb mit `encoding=` -- sonst verdeckt ein Decodier-Fehler die eigentliche Meldung -- und beendet den Bau
        # nach BUILD_TIMEOUT_S oder auf Abbruch samt Kindprozessen.
        result = _uebersetzer_laufen(command, abbruch)

    # MinGW hängt stillschweigend `.exe` an, wenn der Ausgabename keine
    # Endung trägt -- `gcc -o p` erzeugt `p.exe`. Ohne diese Zeile meldete
    # ein geglueckter Bau einen Fehlschlag, weil die erwartete Datei fehlte.
    if not out_path.is_file() and out_path.with_suffix(".exe").is_file():
        out_path = out_path.with_suffix(".exe")

    if result.returncode != 0 or not out_path.is_file():
        raise KaizenBuildError(
            f"Uebersetzen gescheitert (Rueckgabe {result.returncode}):\n"
            + (result.stderr or result.stdout or "(keine Ausgabe)")[:2000])

    data = out_path.read_bytes()
    format_name = binary_format(data)
    if (target == "windows" and format_name != "PE (Windows)") or (
        target == "linux" and not format_name.startswith("ELF ")
    ):
        raise KaizenBuildError(f"falsches Format fuer Ziel {target}: {format_name}")
    return {
        "ok": True,
        "out": str(out_path),
        "target": target,
        "bytes": len(data),
        "format": format_name,
        "compiler": command[0],
        "c_bytes": len(c_source),
    }


def binary_format(data: bytes) -> str:
    """Was da wirklich erzeugt wurde -- am Kopf der Datei abgelesen.

    Eine erfolgreiche Rückgabe des Übersetzers heißt noch nicht, dass
    das Ergebnis das erwartete Format hat; ein falsch gesetztes Ziel fällt
    sonst erst auf dem Zielsystem auf.
    """
    if data[:4] == b"\x7fELF":
        bits = {1: "32", 2: "64"}.get(data[4], "?")
        machine = int.from_bytes(data[18:20], "little")
        name = {0x3E: "x86-64", 0xB7: "aarch64", 0x28: "arm"}.get(machine, f"0x{machine:X}")
        return f"ELF {bits}-bit {name}"
    if data[:2] == b"MZ":
        return "PE (Windows)"
    if data[:4] in (b"\xcf\xfa\xed\xfe", b"\xce\xfa\xed\xfe"):
        return "Mach-O (macOS)"
    return "unbekannt"


__all__ = ["BUILD_TIMEOUT_S", "KaizenBuildAbgebrochen", "KaizenBuildError", "TARGET_TRIPLES", "available_targets",
           "binary_format", "build_binary", "toolchains"]
