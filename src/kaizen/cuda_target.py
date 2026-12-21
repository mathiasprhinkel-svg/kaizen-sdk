# SPDX-License-Identifier: Apache-2.0
"""CUDA-Ziel: aus KIZ-Bitcode wird ein Kernel, dazu die Startparameter als Daten (Owner 12.11.2026).

Zwei Stufen, beide aus demselben Bitcode:

* **Backend** (`compile_bitcode_to_cuda`): CUDA C++ mit einem `__global__`-Kernel. Abbildung datenparallel -- **ein Programm
  je Thread**: Thread t liest seine Eingaben aus Zeile t des Eingabefelds (`IN`), schreibt seine Ausgaben in Zeile t des
  Ausgabefelds (`OUT`) und meldet Zahl der Ausgaben und Status. Jeder Thread hat seinen eigenen kleinen Zustand (Stapel,
  Aufrufstapel, Speicherzellen) auf dem Thread-Stapel; die Threads teilen nichts. Der Rechenkern ist derselbe Text wie im
  C-Ziel (`targets._c_body`), deshalb gilt dessen benannte Abweichung: int64_t statt unbegrenzter Zahlen.
* **Parameterschnittstelle** (`cuda_parameter`): Kernelname, Signatur, Datenlayout der Puffer, Block und Grid für eine
  Thread-Zahl, Speicherbedarf -- als Wörterbuch (`kaizen.cuda-start/1`), damit ein Wirt (nvcc-Programm, cupy `RawKernel`,
  ein eigenes Startprogramm) den Kernel ohne den mitgelieferten Rahmen starten kann.

Dieselbe Quelldatei übersetzt ohne CUDA als gewöhnliches C++ (`#ifdef __CUDACC__`): dann läuft die Thread-Schleife auf der
CPU. Das ist der CPU-Rückfall der Rundreise gegen die VM. Belegt ist damit die Übersetzung des Rechenkerns und des Rahmens
auf der CPU; die Übersetzung mit nvcc und ein Lauf auf einer Karte sind eigene Belege und ohne sie UNVERIFIED.

Nicht darstellbar (der Übersetzer lehnt ab, mit Grund): Heap (`ALLOC`, `FREE`) und Register (`RALLOC` …) -- beide brauchen
Zustand, der nicht in den festen Thread-Zustand gehört.

Datenparallele Befehle (Owner-Freigabe 12.11.2026): `TID` ist hier die Thread-Nummer
(`blockIdx.x * blockDim.x + threadIdx.x`), `INCNT` die Zahl der Eingaben je Thread, `INAT` liest das ganze Eingabefeld
aller Threads an einer Stelle -- Zeile t beginnt bei `TID * INCNT`, ein Thread sieht damit auch die Zeilen seiner
Nachbarn. Das Feld wird nur gelesen; die Ausgabe bleibt je Thread getrennt.
"""
from __future__ import annotations

import hashlib
from typing import Any

from .bitcode import as_isa, unpack_bitcode
from .isa import KaizenDecodeError

SCHEMA_START = "kaizen.cuda-start/1"
#: Vorgaben des Thread-Zustands (je Thread auf dem Geräte-Stapel)
STAPEL = 64
AUFRUFE = 32
ZELLEN = 256
AUSGABEN = 16
SCHRITTE = 100_000
BLOCK = 256
#: Statuswerte je Thread
STATUS = {0: "ok", 1: "Laufzeitfehler (Stapel, Division durch null, Adresse, fehlende Eingabe, Ausgabepuffer voll)",
          2: "Schrittgrenze erreicht", 3: "Programmende ohne HALT"}
NICHT_DARSTELLBAR = {"ALLOC": "Heap", "FREE": "Heap", "RALLOC": "Register", "RFREE": "Register", "RLOAD": "Register",
                     "RSTORE": "Register"}

_KOPF = """/* Erzeugt aus einem KAIZEN-ISA-Teil (.kiz). Nicht von Hand ändern.
 *
 * CUDA-Ziel: ein Programm je Thread. Thread t liest Zeile t des Eingabefelds, schreibt Zeile t des
 * Ausgabefelds. Mit nvcc entsteht der Kernel; ohne CUDA ist dieselbe Datei gewöhnliches C++ und die
 * Thread-Schleife läuft auf der CPU (Rückfall für die Rundreise gegen die KAIZEN-VM).
 * Abweichung von der VM wie im C-Ziel: int64_t statt unbegrenzter Zahlen.
 */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>

#ifdef __CUDACC__
#define KZ_DEV __device__ static
#else
#define KZ_DEV static
#endif

#define KZ_STACK %(stapel)d
#define KZ_CALLS %(aufrufe)d
#define KZ_MEM   %(zellen)d
#define KZ_OUT   %(ausgaben)d
#define KZ_STEPS %(schritte)dL

typedef struct {
    int64_t stack[KZ_STACK];
    int     sp;
    int     calls[KZ_CALLS];
    int     cp;
    int64_t mem[KZ_MEM];
    int64_t *out;
    int     outc;
    const int64_t *inputs;
    int     inputc;
    int     ip;
    long    steps;
    long    max_steps;
    const char *error;
} kz_state;

KZ_DEV int64_t kz_f2b(double v) { int64_t b; memcpy(&b, &v, 8); return b; }
KZ_DEV double  kz_b2f(int64_t b) { double v; memcpy(&v, &b, 8); return v; }

KZ_DEV int64_t kz_sext(int64_t v, int bits) {
    int64_t m = (bits >= 64) ? -1 : ((int64_t)1 << bits) - 1;
    v &= m;
    return (v >> (bits - 1)) & 1 ? v - ((int64_t)1 << bits) : v;
}

KZ_DEV int64_t kz_tdiv(int64_t a, int64_t b) {
    uint64_t ua = (a < 0) ? (uint64_t)0 - (uint64_t)a : (uint64_t)a;
    uint64_t ub = (b < 0) ? (uint64_t)0 - (uint64_t)b : (uint64_t)b;
    uint64_t uq = ua / ub;
    if ((a < 0) != (b < 0)) uq = (uint64_t)0 - uq;
    return (int64_t)uq;
}

KZ_DEV int64_t kz_tmod(int64_t a, int64_t b) {
    uint64_t ua = (a < 0) ? (uint64_t)0 - (uint64_t)a : (uint64_t)a;
    uint64_t ub = (b < 0) ? (uint64_t)0 - (uint64_t)b : (uint64_t)b;
    uint64_t ur = ua %% ub;
    if (a < 0) ur = (uint64_t)0 - ur;
    return (int64_t)ur;
}

KZ_DEV void kz_push(kz_state *s, int64_t v) {
    if (s->sp >= KZ_STACK) { s->error = "stack overflow"; return; }
    s->stack[s->sp++] = v;
}

KZ_DEV int64_t kz_pop(kz_state *s) {
    if (s->sp <= 0) { s->error = "stack underflow"; return 0; }
    return s->stack[--s->sp];
}
"""

_RAHMEN = """
#ifdef __CUDACC__
/* Der Kernel: Thread t = blockIdx.x * blockDim.x + threadIdx.x bearbeitet Zeile t. */
__global__ void %(name)s(const int64_t *in, int n_in, int64_t *out, int *n_out, int *status, int n) {
    int t = blockIdx.x * blockDim.x + threadIdx.x;
    if (t >= n) return;
    status[t] = %(name)s_thread(in + (size_t)t * (size_t)n_in, n_in, out + (size_t)t * KZ_OUT, n_out + t,
                                in, (int64_t)n * (int64_t)n_in, t);
}
#endif
"""

_WIRT = """
/* Wirtsrahmen: liest von stdin `n n_in` und danach n * n_in Zahlen; druckt je Thread eine Zeile
 * `status n_out wert ...`. Mit CUDA: Speicher auf der Karte, Start mit Block %(block)d, Rücklesen. */
int main(void) {
    int n = 0, n_in = 0, t = 0, k = 0;
    int64_t *in = NULL, *out = NULL;
    int *n_out = NULL, *status = NULL;
    long long wert = 0;
    if (scanf("%%d %%d", &n, &n_in) != 2 || n <= 0 || n_in < 0) { fprintf(stderr, "kaizen-cuda: erwartet 'n n_in'\\n"); return 2; }
    in = (int64_t *)calloc((size_t)n * (size_t)(n_in > 0 ? n_in : 1), sizeof(int64_t));
    out = (int64_t *)calloc((size_t)n * KZ_OUT, sizeof(int64_t));
    n_out = (int *)calloc((size_t)n, sizeof(int));
    status = (int *)calloc((size_t)n, sizeof(int));
    if (!in || !out || !n_out || !status) { fprintf(stderr, "kaizen-cuda: kein Speicher\\n"); return 2; }
    for (t = 0; t < n * n_in; t++) {
        if (scanf("%%lld", &wert) != 1) { fprintf(stderr, "kaizen-cuda: zu wenige Eingaben\\n"); return 2; }
        in[t] = (int64_t)wert;
    }
#ifdef __CUDACC__
    {
        int64_t *d_in = NULL, *d_out = NULL;
        int *d_n = NULL, *d_s = NULL;
        size_t b_in = (size_t)n * (size_t)(n_in > 0 ? n_in : 1) * sizeof(int64_t), b_out = (size_t)n * KZ_OUT * sizeof(int64_t);
        int block = %(block)d, grid = (n + block - 1) / block;
        if (cudaMalloc((void **)&d_in, b_in) != cudaSuccess || cudaMalloc((void **)&d_out, b_out) != cudaSuccess ||
            cudaMalloc((void **)&d_n, (size_t)n * sizeof(int)) != cudaSuccess || cudaMalloc((void **)&d_s, (size_t)n * sizeof(int)) != cudaSuccess) {
            fprintf(stderr, "kaizen-cuda: cudaMalloc gescheitert\\n"); return 3; }
        cudaMemcpy(d_in, in, b_in, cudaMemcpyHostToDevice);
        %(name)s<<<grid, block>>>(d_in, n_in, d_out, d_n, d_s, n);
        if (cudaDeviceSynchronize() != cudaSuccess) { fprintf(stderr, "kaizen-cuda: Kernel gescheitert\\n"); return 3; }
        cudaMemcpy(out, d_out, b_out, cudaMemcpyDeviceToHost);
        cudaMemcpy(n_out, d_n, (size_t)n * sizeof(int), cudaMemcpyDeviceToHost);
        cudaMemcpy(status, d_s, (size_t)n * sizeof(int), cudaMemcpyDeviceToHost);
        cudaFree(d_in); cudaFree(d_out); cudaFree(d_n); cudaFree(d_s);
    }
#else
    for (t = 0; t < n; t++)
        status[t] = %(name)s_thread(in + (size_t)t * (size_t)n_in, n_in, out + (size_t)t * KZ_OUT, n_out + t,
                                    in, (int64_t)n * (int64_t)n_in, t);
#endif
    for (t = 0; t < n; t++) {
        printf("%%d %%d", status[t], n_out[t]);
        for (k = 0; k < n_out[t]; k++) printf(" %%lld", (long long)out[(size_t)t * KZ_OUT + (size_t)k]);
        printf("\\n");
    }
    free(in); free(out); free(n_out); free(status);
    return 0;
}
"""


def _grenze(name: str, wert: int, hoechstens: int) -> int:
    if isinstance(wert, bool) or not isinstance(wert, int) or not 1 <= wert <= hoechstens:
        raise KaizenDecodeError(f"cuda target: {name} muss zwischen 1 und {hoechstens} liegen")
    return wert


def _geprueft(bitcode: bytes, zellen: int) -> list[tuple[str, tuple[int, ...]]]:
    from .codec_v6 import validate_program_v6
    from .fremd import mit_kennungen

    # HOSTCALL (Owner 13.12.2026 12:08 MEZ): Gerätefunktionen sin, cos … mit der Fehlerschranke laut CUDA-Handbuch
    parsed = mit_kennungen(validate_program_v6(unpack_bitcode(as_isa(bitcode))), "cuda")
    fehlt = sorted({name for name, _ in parsed if name in NICHT_DARSTELLBAR})
    if fehlt:
        raise KaizenDecodeError("cuda target does not support " + ", ".join(f"{n} ({NICHT_DARSTELLBAR[n]})" for n in fehlt)
                                + ": kein Platz im festen Thread-Zustand")
    for name, operanden in parsed:
        if name in ("LOAD", "STORE") and operanden[0] >= zellen:
            raise KaizenDecodeError(f"cuda target: {name}:{operanden[0]} liegt außerhalb der {zellen} Zellen je Thread")
    return parsed


#: die Kopfdateien des Kerns und ihr Ersatz für Übersetzer ohne C-Bibliothek (NVRTC, cupy `RawKernel`): dort gibt es die
#: festen Breiten nicht als Kopfdatei; `memcpy`, `sqrt` und `floor` kennt der CUDA-Übersetzer selbst
_KOPFDATEIEN = "#include <stdint.h>\n#include <stdio.h>\n#include <stdlib.h>\n#include <string.h>\n#include <math.h>\n"
_OHNE_KOPFDATEIEN = ("typedef long long int64_t;\ntypedef unsigned long long uint64_t;\n"
                     "typedef int int32_t;\ntypedef unsigned int uint32_t;\n#ifndef NULL\n#define NULL 0\n#endif\n")


def compile_bitcode_to_cuda(bitcode: bytes, *, function_name: str = "kaizen_kernel", with_host: bool = True, nvrtc: bool = False,
                            stapel: int = STAPEL, aufrufe: int = AUFRUFE, zellen: int = ZELLEN, ausgaben: int = AUSGABEN,
                            schritte: int = SCHRITTE, block: int = BLOCK) -> str:
    """Bitcode -> CUDA C++ (ein Programm je Thread). `with_host` hängt den Wirtsrahmen an (Speicher, Start, Rücklesen);
    ohne ihn bleiben Thread-Funktion und Kernel zum Einbinden. `nvrtc` liefert die Form für Übersetzer ohne C-Bibliothek
    (NVRTC, cupy `RawKernel`): keine Kopfdateien, kein Wirtsrahmen. Die Größen des Thread-Zustands sind wählbar."""
    from .targets import C_INAT_GRENZE, C_INAT_LESEN, C_RET_FANG, C_TID, AUSNAHMEBEFEHLE, _c_body, c_zusaetze

    if not function_name.isidentifier():
        raise KaizenDecodeError("cuda target: function_name ist kein Bezeichner")
    werte = {"name": function_name, "stapel": _grenze("stapel", stapel, 4096), "aufrufe": _grenze("aufrufe", aufrufe, 4096),
             "zellen": _grenze("zellen", zellen, 65536), "ausgaben": _grenze("ausgaben", ausgaben, 4096),
             "schritte": _grenze("schritte", schritte, 1_000_000_000), "block": _grenze("block", block, 1024)}
    parsed = _geprueft(bitcode, werte["zellen"])
    kopf = _KOPF % werte
    if nvrtc:
        if kopf.count(_KOPFDATEIEN) != 1:
            raise KaizenDecodeError("cuda target: Kopfdateien im Kern nicht gefunden")  # pragma: no cover
        kopf, with_host = kopf.replace(_KOPFDATEIEN, _OHNE_KOPFDATEIEN), False
    namen = {name for name, _ in parsed}
    mit_try = bool(namen & AUSNAHMEBEFEHLE)
    zusatz = c_zusaetze(namen, "KZ_DEV")
    zeilen = [kopf, *([zusatz] if zusatz else []),
              f"KZ_DEV int {function_name}_thread(const int64_t *in, int n_in, int64_t *out, int *n_out,",
              "        const int64_t *feld, int64_t feld_n, int tid) {",
              "    kz_state zustand;",
              "    kz_state *s = &zustand;",
              "    int64_t a = 0, b = 0, c = 0, addr = 0, n = 0, ln = 0, src = 0, dst = 0;",
              "    uint64_t ua = 0, ub = 0;",
              "    double fa = 0.0, fb = 0.0;",
              "    int pc = 0, i = 0, ende = 0;",
              "    (void)a; (void)b; (void)c; (void)addr; (void)n; (void)ln;",
              "    (void)src; (void)dst; (void)ua; (void)ub; (void)fa; (void)fb; (void)i;",
              "    s->sp = 0; s->cp = 0; s->outc = 0; s->ip = 0; s->steps = 0; s->error = NULL;",
              "    s->max_steps = KZ_STEPS; s->inputs = in; s->inputc = n_in; s->out = out;",
              "    for (i = 0; i < KZ_MEM; i++) s->mem[i] = 0;",
              "    while (!ende) {",
              "        if (++s->steps > s->max_steps) { *n_out = s->outc; return 2; }",
              "        switch (pc) {"]
    if mit_try:
        zeilen[-3:-3] = ["    kz_fang fang;", "    fang.n = 0;"]
        zeilen[-1:-1] = ["        fang.sp0 = s->sp;"]
    for index, (name, operanden) in enumerate(parsed):
        zeilen.append(f"        case {index}: {{")
        for teil in _c_body(name, operanden, index):
            # derselbe Rumpf wie im C-Ziel; nur das Programmende und die Grenze des Ausgabepuffers sind hier anders
            teil = teil.replace("goto done;", "ende = 1;").replace("s->outc >= KZ_STACK", "s->outc >= KZ_OUT")
            # datenparallel (Owner-Freigabe 12.11.2026): TID ist die Thread-Nummer, INAT liest das ganze Eingabefeld
            # aller Threads (Zeile t beginnt bei TID * INCNT), INCNT bleibt die Zahl der Eingaben je Thread
            teil = {C_TID: "kz_push(s, (int64_t)tid); /* TID: blockIdx.x * blockDim.x + threadIdx.x */",
                    C_INAT_GRENZE: 'if (addr < 0 || addr >= feld_n) { s->error = "INAT outside the field"; break; }',
                    C_INAT_LESEN: "kz_push(s, feld[addr]);"}.get(teil, teil)
            zeilen.append("            " + teil)
        if name == "RET" and mit_try:
            zeilen.append("            " + C_RET_FANG)
        zeilen.append("            break;")
        zeilen.append("        }")
    zeilen += ["        default: *n_out = s->outc; return 3;",
               "        }",
               ("        if (s->error && !kz_fangen(s, &fang, &pc)) { *n_out" if mit_try else "        if (s->error) { *n_out") + " = s->outc; return 1; }",
               "    }",
               "    (void)feld; (void)feld_n; (void)tid;",
               "    *n_out = s->outc;",
               "    return 0;",
               "}",
               _RAHMEN % werte]
    if with_host:
        zeilen.append(_WIRT % werte)
    return "\n".join(zeilen) + "\n"


def cuda_parameter(bitcode: bytes, *, threads: int, eingaben_je_thread: int, function_name: str = "kaizen_kernel",
                   stapel: int = STAPEL, aufrufe: int = AUFRUFE, zellen: int = ZELLEN, ausgaben: int = AUSGABEN,
                   schritte: int = SCHRITTE, block: int = BLOCK) -> dict[str, Any]:
    """Startparameter und Datenlayout für `threads` Threads: was ein Wirt braucht, um den Kernel selbst zu starten."""
    _grenze("threads", threads, 1 << 30)
    if isinstance(eingaben_je_thread, bool) or not isinstance(eingaben_je_thread, int) or not 0 <= eingaben_je_thread <= 65536:
        raise KaizenDecodeError("cuda target: eingaben_je_thread muss zwischen 0 und 65536 liegen")
    quelle = compile_bitcode_to_cuda(bitcode, function_name=function_name, with_host=False, stapel=stapel, aufrufe=aufrufe,
                                     zellen=zellen, ausgaben=ausgaben, schritte=schritte, block=block)
    zustand = stapel * 8 + aufrufe * 4 + zellen * 8 + 64
    return {
        "schema": SCHEMA_START,
        "bitcode_sha256": hashlib.sha256(bitcode).hexdigest(),
        "quelltext_sha256": hashlib.sha256(quelle.encode("utf-8")).hexdigest(),
        "kernel": {"name": function_name,
                   "signatur": f"void {function_name}(const int64_t *in, int n_in, int64_t *out, int *n_out, int *status, int n)",
                   "thread_funktion": f"{function_name}_thread"},
        "start": {"threads": threads, "block": [block, 1, 1], "grid": [(threads + block - 1) // block, 1, 1],
                  "shared_memory_bytes": 0, "thread_index": "blockIdx.x * blockDim.x + threadIdx.x"},
        "argumente": [
            {"name": "in", "typ": "int64", "form": [threads, eingaben_je_thread], "richtung": "hin",
             "bytes": threads * eingaben_je_thread * 8, "bedeutung": "Zeile t = Eingaben des Threads t in der Reihenfolge der IN-Befehle"},
            {"name": "n_in", "typ": "int32", "wert": eingaben_je_thread},
            {"name": "out", "typ": "int64", "form": [threads, ausgaben], "richtung": "zurück", "bytes": threads * ausgaben * 8,
             "bedeutung": "Zeile t = Ausgaben des Threads t in der Reihenfolge der OUT-Befehle"},
            {"name": "n_out", "typ": "int32", "form": [threads], "richtung": "zurück", "bytes": threads * 4,
             "bedeutung": "Zahl der gültigen Ausgaben je Thread"},
            {"name": "status", "typ": "int32", "form": [threads], "richtung": "zurück", "bytes": threads * 4,
             "bedeutung": "Status je Thread", "werte": {str(k): v for k, v in STATUS.items()}},
            {"name": "n", "typ": "int32", "wert": threads},
        ],
        "thread_zustand": {"stapel": stapel, "aufrufe": aufrufe, "zellen": zellen, "ausgaben": ausgaben, "schritte": schritte,
                           "bytes_ungefaehr": zustand,
                           "hinweis": "liegt auf dem Thread-Stapel des Geräts; bei großen Werten die Stapelgröße des Geräts prüfen"},
        "nicht_darstellbar": dict(NICHT_DARSTELLBAR),
        "abweichung": "int64_t statt unbegrenzter Zahlen (wie das C-Ziel)",
        "formen": {"nvcc": "compile_bitcode_to_cuda(bitcode) -- mit Wirtsrahmen, Datei .cu",
                   "nvrtc": "compile_bitcode_to_cuda(bitcode, nvrtc=True) -- ohne Kopfdateien, für NVRTC und cupy RawKernel"},
        "beleg": {"cpu_rueckfall": "dieselbe Quelle als C++ ohne CUDA", "nvcc": "UNVERIFIED ohne Übersetzungsbeleg",
                  "karte": "UNVERIFIED ohne Lauf auf einer Karte"},
    }


TARGET_NOTE_CUDA = {"language": "CUDA C++", "numbers": "int64_t",
                    "deviation": "Überlauf ab |x| >= 2^63; ein Programm je Thread mit festem Zustand "
                                 f"({STAPEL} Stapelwerte, {ZELLEN} Zellen, {AUSGABEN} Ausgaben, {SCHRITTE} Schritte); kein Heap, keine Register; "
                                 "HOSTCALL: Gerätefunktionen mit der Fehlerschranke des CUDA-Handbuchs (nicht gemessen)",
                    "suffix": ".cu", "builds": ["CUDA-Kernel (nvcc)", "CPU-Rückfall (C++)"]}

__all__ = ["NICHT_DARSTELLBAR", "SCHEMA_START", "STATUS", "TARGET_NOTE_CUDA", "compile_bitcode_to_cuda", "cuda_parameter"]
