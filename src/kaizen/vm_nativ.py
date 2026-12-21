# SPDX-License-Identifier: Apache-2.0
"""Anbindung der nativen KAIZEN-VM (`module/kaizen/nativ/vm`, C-ABI `kaizen_ausfuehren`) -- Python baut und prüft, nativ läuft.

Owner 06.12.2026 19:0x: „ja der tankesp soll kiz befehle ausführen können“. Dieselbe Quelle läuft in der Fahrzeug-Firmware
(module/terminals/esp32_cockpit) und als DLL/SO auf dem Wirt. `bauen()` übersetzt die Quelle mit g++ oder zig c++ in eine
eigene Bibliothek (statisch gelinkt, ohne Ausnahmen/RTTI); `NativeVm` ruft sie über ctypes. Maßstab der Gleichheit ist die
Python-VM (`run_v5`/`run_v6`), Vergleich über den 64-Bit-Umlauf wie beim C99-Ziel (tests/test_kaizen_vm_nativ.py).
"""
from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

QUELLE = Path(__file__).resolve().parents[3] / "nativ" / "vm"   #: im Modulbaum; das SDK trägt nur die gebauten Bibliotheken
ABI = 1
FEHLERNAMEN = {0: "OK", 1: "CONTAINER", 2: "DEKODIEREN", 3: "PLATZ", 4: "LAUFZEIT", 5: "SCHRITTE", 6: "ARGUMENT"}


class _Befehl(ctypes.Structure):
    _fields_ = [("op", ctypes.c_uint8), ("a", ctypes.c_uint8), ("b", ctypes.c_uint16)]


class _Grenzen(ctypes.Structure):
    _fields_ = [(n, ctypes.c_uint32) for n in ("max_schritte", "stapel", "aufrufe", "speicher_zellen", "ausgaben", "heap_bloecke")]


#: int dienst(void* kontext, uint32_t kennung, int64_t* wert) -- Fähigkeiten zeit und zufall
_DIENST = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(ctypes.c_int64))


class _Wirt(ctypes.Structure):
    _fields_ = [("groesse", ctypes.c_uint32), ("dateiwurzel", ctypes.c_char_p), ("dienst", _DIENST), ("dienst_kontext", ctypes.c_void_p)]


class _Ausgabe(ctypes.Structure):
    _fields_ = [("werte", ctypes.POINTER(ctypes.c_int64)), ("kapazitaet", ctypes.c_uint32), ("anzahl", ctypes.c_uint32),
                ("fehler", ctypes.c_int32), ("pc", ctypes.c_uint32), ("schritte", ctypes.c_uint32), ("meldung", ctypes.c_char_p)]


@dataclass(frozen=True)
class Lauf:
    fehler: str          #: OK oder Fehlerart
    ausgaben: list[int]
    schritte: int
    meldung: str

    @property
    def ok(self) -> bool:
        return self.fehler == "OK"


def bibliotheksname() -> str:
    return "kaizen_vm.dll" if os.name == "nt" else "libkaizen_vm.so"


def mitgeliefert() -> Path | None:
    """Die im SDK mitgelieferte Bibliothek für dieses System (`kaizen/nativ/kaizen_vm.dll` bzw. `libkaizen_vm.so`), sonst None."""
    pfad = Path(__file__).resolve().parent / "nativ" / bibliotheksname()
    return pfad if pfad.is_file() else None


def uebersetzer() -> list[str] | None:
    """g++ oder zig c++ aus dem PATH; None ohne Übersetzer (dann UNVERIFIED, nie bestanden)."""
    gxx = shutil.which("g++")
    if gxx:
        return [gxx]
    zig = shutil.which("zig")
    return [zig, "c++"] if zig else None


def bauen(ziel: Path, *, cxx: list[str] | None = None, linux_quer: bool = False) -> Path:
    """Die native VM als gemeinsame Bibliothek bauen (`linux_quer`: x86_64-Linux-SO mit zig, nur Bau, kein Lauf)."""
    ziel = Path(ziel)
    ziel.mkdir(parents=True, exist_ok=True)
    if linux_quer:
        zig = shutil.which("zig")
        if not zig:
            raise FileNotFoundError("zig fehlt -- Linux-SO nicht baubar")
        befehl = [zig, "c++", "-target", "x86_64-linux-gnu", "-fPIC"]
        datei = ziel / "libkaizen_vm.so"
    else:
        befehl = list(cxx or uebersetzer() or [])
        if not befehl:
            raise FileNotFoundError("kein C++-Übersetzer (g++, zig)")
        datei = ziel / bibliotheksname()
        if os.name == "nt" and "zig" not in Path(befehl[0]).name:
            befehl += ["-static", "-static-libgcc", "-static-libstdc++"]
        elif os.name != "nt":
            befehl += ["-fPIC"]
    befehl += ["-std=c++17", "-O2", "-g0", "-s", "-shared", "-DKAIZEN_VM_DLL", "-DKAIZEN_VM_DATEI", "-fno-exceptions", "-fno-rtti", "-Wall", "-Wextra",
               "-Werror", str(QUELLE / "kaizen_vm.cpp"), "-o", str(datei)]
    lauf = subprocess.run(befehl, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600, check=False)
    if lauf.returncode != 0:
        raise RuntimeError(f"Bau der nativen VM fehlgeschlagen (rc {lauf.returncode}): {lauf.stderr[-2000:]}")
    return datei


class NativeVm:
    """ctypes-Hülle um eine gebaute kaizen_vm-Bibliothek."""

    def __init__(self, pfad: str | Path) -> None:
        self._lib = ctypes.CDLL(str(pfad))
        lib = self._lib
        lib.kaizen_vm_abi.restype = ctypes.c_uint32
        if lib.kaizen_vm_abi() != ABI:
            raise RuntimeError("kaizen_vm: andere ABI-Fassung")
        lib.kaizen_grenzen_vorgabe.argtypes = [ctypes.POINTER(_Grenzen)]
        lib.kaizen_arbeitsbedarf.argtypes = [ctypes.POINTER(_Grenzen)]
        lib.kaizen_arbeitsbedarf.restype = ctypes.c_size_t
        lib.kaizen_befehlszahl.argtypes = [ctypes.c_char_p, ctypes.c_size_t]
        lib.kaizen_befehlszahl.restype = ctypes.c_uint32
        lib.kaizen_ausfuehren.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_int64), ctypes.c_uint32,
                                          ctypes.POINTER(_Grenzen), ctypes.POINTER(_Befehl), ctypes.c_uint32, ctypes.c_void_p,
                                          ctypes.c_size_t, ctypes.POINTER(_Ausgabe)]
        lib.kaizen_ausfuehren.restype = ctypes.c_int
        # Fähigkeit datei (HOSTCALL 16 bis 18): nur Bibliotheken, die mit Dateizugang gebaut sind; ältere kennen die Namen nicht
        self.dateizugang = False
        if hasattr(lib, "kaizen_vm_datei") and hasattr(lib, "kaizen_ausfuehren_wirt"):
            lib.kaizen_vm_datei.restype = ctypes.c_uint32
            lib.kaizen_ausfuehren_wirt.argtypes = [*lib.kaizen_ausfuehren.argtypes, ctypes.POINTER(_Wirt)]
            lib.kaizen_ausfuehren_wirt.restype = ctypes.c_int
            self.dateizugang = bool(lib.kaizen_vm_datei())
        self._arbeit: dict[tuple, ctypes.Array] = {}

    def grenzen(self, **aenderungen: int) -> _Grenzen:
        g = _Grenzen()
        self._lib.kaizen_grenzen_vorgabe(ctypes.byref(g))
        for name, wert in aenderungen.items():
            setattr(g, name, int(wert))
        return g

    def arbeitsbedarf(self, **grenzen: int) -> int:
        return int(self._lib.kaizen_arbeitsbedarf(ctypes.byref(self.grenzen(**grenzen))))

    def ausfuehren(self, bitcode: bytes, eingaben: list[int] | tuple[int, ...] = (), *, dateiwurzel: str | os.PathLike | None = None,
                   dienste: dict | None = None, **grenzen: int) -> Lauf:
        """Ein Lauf. `dateiwurzel`: Ordner für die Fähigkeit datei (HOSTCALL 16 bis 18); ohne sie liefert jeder dieser
        Aufrufe -1. `dienste`: Werte der Fähigkeiten zeit und zufall (`fremd.wirtsdienste`). Eine Bibliothek ohne Dateizugang weist eine Dateiwurzel ab, statt sie still zu übergehen."""
        wurzel = None
        if dateiwurzel is not None and os.fspath(dateiwurzel) != "":
            if not self.dateizugang:
                raise RuntimeError("kaizen_vm: diese Bibliothek ist ohne Dateizugang gebaut")
            wurzel = os.path.abspath(os.fspath(dateiwurzel)).encode("utf-8")
        g = self.grenzen(**grenzen)
        schluessel = tuple(getattr(g, n) for n, _ in _Grenzen._fields_)
        bedarf = int(self._lib.kaizen_arbeitsbedarf(ctypes.byref(g)))
        if not bedarf:
            raise ValueError("Grenzen unsinnig")
        arbeit = self._arbeit.get(schluessel)
        if arbeit is None:
            arbeit = self._arbeit.setdefault(schluessel, (ctypes.c_int64 * ((bedarf + 7) // 8))())
        zahl = max(1, int(self._lib.kaizen_befehlszahl(bitcode, len(bitcode))))
        puffer = (_Befehl * zahl)()
        ein = (ctypes.c_int64 * max(1, len(eingaben)))(*[_i64(v) for v in eingaben])
        werte = (ctypes.c_int64 * max(1, g.ausgaben))()
        aus = _Ausgabe(werte, g.ausgaben, 0, 0, 0, 0, None)
        argumente = (bitcode, len(bitcode), ein, len(eingaben), ctypes.byref(g), puffer, zahl,
                     ctypes.cast(arbeit, ctypes.c_void_p), ctypes.sizeof(arbeit), ctypes.byref(aus))
        if wurzel is None and not dienste:
            rc = self._lib.kaizen_ausfuehren(*argumente)
        else:
            def stellen(_kontext, kennung, wert):
                if not dienste or kennung not in dienste:
                    return 0
                wert[0] = _i64(dienste[kennung]())
                return 1

            rueckruf = _DIENST(stellen)
            wirt = _Wirt(ctypes.sizeof(_Wirt), wurzel, rueckruf, None)
            rc = self._lib.kaizen_ausfuehren_wirt(*argumente, ctypes.byref(wirt))
        return Lauf(FEHLERNAMEN.get(rc, str(rc)), [werte[i] for i in range(aus.anzahl)], aus.schritte,
                    (aus.meldung or b"").decode("utf-8", "replace"))


def _i64(wert: int) -> int:
    return ((int(wert) + (1 << 63)) % (1 << 64)) - (1 << 63)


__all__ = ["ABI", "FEHLERNAMEN", "Lauf", "NativeVm", "QUELLE", "bauen", "bibliotheksname", "mitgeliefert", "uebersetzer"]

if __name__ == "__main__":  # pragma: no cover -- Bau von Hand: python -m kaizen.vm_nativ <ordner>
    print(bauen(Path(sys.argv[1] if len(sys.argv) > 1 else ".")))
