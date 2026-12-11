# SPDX-License-Identifier: Apache-2.0
"""VCA-Beispiele in strukturiertem KAIZEN (ADR-0443, Paket VB).

Owner 2026-09-26: 'Du sollst dir vca Beispiele interessante, sinnvolle, lustige und beeindruckende selbst
zusammenstellen/erstellen' -- 'Tower defense' -- 'Arkanoid Style aber im neuen Format (lass dir was innovatives
neues einfallen). Ein Eingabeformular das multitarget fähig ist. Etwas Plattform unabhängiges, ... paar einfache
Beispiele'.

Die Quellen sind Python-Teilmenge (`zenith.kaizen.struktur`); gebaut wird daraus gewöhnlicher KAIZEN-Bitcode.
"""

TTT_EXTENDED = r'''# Tic-Tac-Toe Extended -- 5 x 5, vier in einer Reihe. Du spielst X, ZENITH spielt O.
# ZENITH bewertet jedes freie Feld über alle 28 Viererreihen: eigene Chancen, deine Drohungen, die Mitte.
# Modus konsole: die Modulebene läuft beim ersten Aufruf, danach runde() je eingegebener Zahl.

BRETT = [0] * 25          # 0 frei, 1 X (du), 2 O (ZENITH)
LINIE = [0] * 112         # 28 Reihen zu je vier Feldern
EIGEN = (1, 12, 150, 20000)       # Wert einer Reihe nur mit O: 0, 1, 2, 3 Steine
GEGNER = (0, 10, 120, 8000)       # Wert einer Reihe nur mit X: blocken
sieger = 0                # 0 läuft, 1 du, 2 ZENITH, 3 unentschieden
punkte_du = 0
punkte_zenith = 0
zuege = 0


def reihe_setzen(nr, start, schritt):
    for k in range(4):
        LINIE[nr * 4 + k] = start + k * schritt


def linien_bauen():
    nr = 0
    for z in range(5):
        for s in range(2):
            reihe_setzen(nr, z * 5 + s, 1)          # waagrecht
            reihe_setzen(nr + 1, s * 5 + z, 5)      # senkrecht
            nr += 2
    for z in range(2):
        for s in range(2):
            reihe_setzen(nr, z * 5 + s, 6)          # fallend
            reihe_setzen(nr + 1, z * 5 + s + 3, 4)  # steigend
            nr += 2


def zaehlen(nr, stein):
    n = 0
    for k in range(4):
        if BRETT[LINIE[nr * 4 + k]] == stein:
            n += 1
    return n


def gewonnen(stein):
    for nr in range(28):
        if zaehlen(nr, stein) == 4:
            return 1
    return 0


def bewerten(feld):
    wert = 0
    for nr in range(28):
        drin = 0
        for k in range(4):
            if LINIE[nr * 4 + k] == feld:
                drin = 1
        if drin:
            x = zaehlen(nr, 1)
            o = zaehlen(nr, 2)
            if x == 0:
                wert += EIGEN[o]
            if o == 0:
                wert += GEGNER[x]
    zeile = feld // 5
    spalte = feld % 5
    return wert * 10 + 4 - abs(zeile - 2) - abs(spalte - 2)


def zenith_zieht():
    bester = -1
    bestwert = -1
    for feld in range(25):
        if BRETT[feld] == 0:
            w = bewerten(feld) * 4 + zufall(4)
            if w > bestwert:
                bestwert = w
                bester = feld
    return bester


def zweistellig(n):
    if n < 10:
        text(" ")
    zahl(n)


def brett_zeigen():
    for z in range(5):
        text(" ")
        for s in range(5):
            feld = z * 5 + s
            if BRETT[feld] == 1:
                text("  X ")
            elif BRETT[feld] == 2:
                text("  O ")
            else:
                text(" ")
                zweistellig(feld + 1)
                text(" ")
            if s < 4:
                text("│")
        text("\n")
        if z < 4:
            text(" ────┼────┼────┼────┼────\n")


def stand_zeigen():
    text("\nStand: du ")
    zahl(punkte_du)
    text(", ZENITH ")
    zahl(punkte_zenith)
    text("\n")


def neues_spiel():
    global sieger, zuege
    fuellen(BRETT, 0)
    sieger = 0
    zuege = 0


def ende_pruefen(stein):
    global sieger, punkte_du, punkte_zenith
    if gewonnen(stein):
        sieger = stein
        if stein == 1:
            punkte_du += 1
            text("Vier in einer Reihe -- du gewinnst!\n")
        else:
            punkte_zenith += 1
            text("Vier in einer Reihe -- ZENITH gewinnt.\n")
        return 1
    if zuege == 25:
        sieger = 3
        text("Das Brett ist voll -- unentschieden.\n")
        return 1
    return 0


def runde():
    global zuege
    e = eingabe()
    if runde_nr() == 0:
        text("TIC-TAC-TOE EXTENDED -- 5 x 5, vier in einer Reihe gewinnen.\n")
        text("Du spielst X, ZENITH spielt O. Feld 1-25 eingeben, 0 = neues Spiel, 99 = beenden.\n\n")
    elif e == 99:
        text("Danke fürs Spielen.")
        stand_zeigen()
        ende()
        return 0
    elif sieger:
        if e == 0:
            neues_spiel()
            text("Neues Spiel.\n")
        else:
            text("0 = neues Spiel, 99 = beenden.\n")
    elif e < 1 or e > 25:
        text("Bitte ein Feld von 1 bis 25.\n")
    elif BRETT[e - 1]:
        text("Das Feld ist besetzt.\n")
    else:
        BRETT[e - 1] = 1
        zuege += 1
        if not ende_pruefen(1):
            feld = zenith_zieht()
            BRETT[feld] = 2
            zuege += 1
            text("ZENITH setzt auf ")
            zahl(feld + 1)
            text(".\n")
            ende_pruefen(2)
    text("\n")
    brett_zeigen()
    stand_zeigen()
    if sieger:
        text("0 = neues Spiel, 99 = beenden: ")
    else:
        text("Dein Zug (1-25): ")
    return 0


linien_bauen()
'''

FORMULAR = r'''# Eingabeformular -- ein KAIZEN-Programm, drei Ziele: Browser, native EXE, Python-Skript.
# Jedes Feld wird geprüft, bevor es weitergeht: Name, E-Mail, PLZ, Geburtsdatum (mit Schaltjahren) und IBAN
# (Prüfziffer nach ISO 13616, Rest 97). Am Ende eine Zusammenfassung und der Datensatz als JSON.
# Modus dialog: runde() je eingegebener Zeile; zeile_laenge() und zeile(i) lesen sie Zeichen für Zeichen.

NAME = [0] * 40
MAIL = [0] * 60
PLZ = [0] * 5
IBAN = [0] * 34
name_n = 0
mail_n = 0
iban_n = 0
tag = 0
monat = 0
jahr = 0
schritt = 0              # 0 Name, 1 E-Mail, 2 PLZ, 3 Datum, 4 IBAN, 5 Bestätigung
anfang = 0               # erste und letzte Stelle ohne Leerzeichen
ende_z = 0


def trimmen():
    global anfang, ende_z
    anfang = 0
    ende_z = zeile_laenge()
    while anfang < ende_z and zeile(anfang) == 32:
        anfang += 1
    while ende_z > anfang and zeile(ende_z - 1) == 32:
        ende_z -= 1
    return ende_z - anfang


def ziffer(c):
    return 48 <= c <= 57


def buchstabe(c):
    return 65 <= c <= 90 or 97 <= c <= 122 or (192 <= c <= 687 and c != 215 and c != 247)


def gross(c):
    if 97 <= c <= 122:
        return c - 32
    return c


def name_pruefen():
    global name_n
    n = trimmen()
    if n < 2 or n > 40:
        text("Der Name braucht 2 bis 40 Zeichen.\n")
        return 0
    buchstaben = 0
    for i in range(anfang, ende_z):
        c = zeile(i)
        if buchstabe(c):
            buchstaben += 1
        elif c != 32 and c != 45 and c != 46 and c != 39:
            text("Im Namen sind nur Buchstaben, Leerzeichen, Bindestrich, Punkt und Apostroph erlaubt.\n")
            return 0
    if buchstaben < 2:
        text("Der Name braucht mindestens zwei Buchstaben.\n")
        return 0
    for i in range(n):
        NAME[i] = zeile(anfang + i)
    name_n = n
    return 1


def mail_pruefen():
    global mail_n
    n = trimmen()
    if n < 6 or n > 60:
        text("Die E-Mail-Adresse braucht 6 bis 60 Zeichen.\n")
        return 0
    at = -1
    for i in range(anfang, ende_z):
        c = zeile(i)
        if c == 64:
            if at >= 0:
                text("Nur ein @ bitte.\n")
                return 0
            at = i
        elif c <= 32 or c == 44 or c == 59:
            text("Keine Leerzeichen, Kommas oder Semikolons in der Adresse.\n")
            return 0
    if at <= anfang:
        text("Vor dem @ fehlt der Name.\n")
        return 0
    punkt = -1
    for i in range(at + 1, ende_z):
        if zeile(i) == 46:
            punkt = i
    if punkt < at + 2 or zeile(at + 1) == 46:
        text("Nach dem @ fehlt eine Domain mit Punkt (etwa beispiel.de).\n")
        return 0
    if ende_z - punkt - 1 < 2:
        text("Die Endung nach dem letzten Punkt braucht mindestens zwei Buchstaben.\n")
        return 0
    for i in range(punkt + 1, ende_z):
        if not buchstabe(zeile(i)):
            text("Die Endung darf nur Buchstaben enthalten.\n")
            return 0
    for i in range(n):
        MAIL[i] = zeile(anfang + i)
    mail_n = n
    return 1


def plz_pruefen():
    n = trimmen()
    if n != 5:
        text("Die Postleitzahl hat genau fünf Ziffern.\n")
        return 0
    for i in range(5):
        if not ziffer(zeile(anfang + i)):
            text("Die Postleitzahl hat nur Ziffern.\n")
            return 0
    for i in range(5):
        PLZ[i] = zeile(anfang + i)
    return 1


def schaltjahr(j):
    return (j % 4 == 0 and j % 100 != 0) or j % 400 == 0


def tage_im_monat(m, j):
    if m == 2:
        return 29 if schaltjahr(j) else 28
    if m == 4 or m == 6 or m == 9 or m == 11:
        return 30
    return 31


def zahl_lesen(von, bis):
    wert = 0
    for i in range(von, bis):
        c = zeile(i)
        if not ziffer(c):
            return -1
        wert = wert * 10 + c - 48
    return wert


def datum_pruefen():
    global tag, monat, jahr
    n = trimmen()
    if n != 10 or zeile(anfang + 2) != 46 or zeile(anfang + 5) != 46:
        text("Bitte als TT.MM.JJJJ, etwa 17.05.1990.\n")
        return 0
    t = zahl_lesen(anfang, anfang + 2)
    m = zahl_lesen(anfang + 3, anfang + 5)
    j = zahl_lesen(anfang + 6, anfang + 10)
    if t < 0 or m < 0 or j < 0:
        text("Im Datum sind nur Ziffern und Punkte erlaubt.\n")
        return 0
    if j < 1900 or j > 2026:
        text("Das Jahr liegt zwischen 1900 und 2026.\n")
        return 0
    if m < 1 or m > 12:
        text("Den Monat ")
        zahl(m)
        text(" gibt es nicht.\n")
        return 0
    if t < 1 or t > tage_im_monat(m, j):
        text("Der ")
        zahl(m)
        text(". Monat hat im Jahr ")
        zahl(j)
        text(" nur ")
        zahl(tage_im_monat(m, j))
        text(" Tage.\n")
        return 0
    tag = t
    monat = m
    jahr = j
    return 1


def iban_rest():
    # ISO 13616: die ersten vier Zeichen ans Ende, Buchstaben als 10..35, dann Rest 97 -- Stelle für Stelle
    rest = 0
    for k in range(iban_n):
        c = IBAN[(k + 4) % iban_n]
        if ziffer(c):
            rest = (rest * 10 + c - 48) % 97
        else:
            rest = (rest * 100 + c - 55) % 97
    return rest


def iban_pruefen():
    global iban_n
    n = 0
    for i in range(zeile_laenge()):
        c = gross(zeile(i))
        if c == 32:
            continue
        if not (ziffer(c) or 65 <= c <= 90) or n >= 34:
            text("Die IBAN besteht aus Buchstaben und Ziffern (Leerzeichen sind erlaubt), höchstens 34.\n")
            return 0
        IBAN[n] = c
        n += 1
    iban_n = n
    if n < 15:
        text("Die IBAN ist zu kurz.\n")
        return 0
    if not (65 <= IBAN[0] <= 90 and 65 <= IBAN[1] <= 90 and ziffer(IBAN[2]) and ziffer(IBAN[3])):
        text("Die IBAN beginnt mit dem Länderkürzel und zwei Prüfziffern, etwa DE89.\n")
        return 0
    if IBAN[0] == 68 and IBAN[1] == 69 and n != 22:
        text("Eine deutsche IBAN hat 22 Stellen, diese hat ")
        zahl(n)
        text(".\n")
        return 0
    if iban_rest() != 1:
        text("Die Prüfziffer stimmt nicht -- bitte die IBAN noch einmal vergleichen.\n")
        return 0
    return 1


def feld_aus(feld, n):
    for i in range(n):
        aus(feld[i])


def json_text(feld, n):
    text("\"")
    for i in range(n):
        c = feld[i]
        if c == 34 or c == 92:
            text("\\")
        aus(c)
    text("\"")


def zwei(n):
    if n < 10:
        text("0")
    zahl(n)


def iban_aus():
    for i in range(iban_n):
        if i > 0 and i % 4 == 0:
            text(" ")
        aus(IBAN[i])


def zusammenfassung():
    text("\n  Name          ")
    feld_aus(NAME, name_n)
    text("\n  E-Mail        ")
    feld_aus(MAIL, mail_n)
    text("\n  PLZ           ")
    feld_aus(PLZ, 5)
    text("\n  Geburtsdatum  ")
    zwei(tag)
    text(".")
    zwei(monat)
    text(".")
    zahl(jahr)
    text("\n  IBAN          ")
    iban_aus()
    text("\n\nSpeichern? (j/n) ")


def frage():
    if schritt == 0:
        text("Name: ")
    elif schritt == 1:
        text("E-Mail: ")
    elif schritt == 2:
        text("Postleitzahl: ")
    elif schritt == 3:
        text("Geburtsdatum (TT.MM.JJJJ): ")
    elif schritt == 4:
        text("IBAN: ")


def runde():
    global schritt
    if runde_nr() == 0:
        text("EINGABEFORMULAR -- ein KAIZEN-Programm, dasselbe im Browser, als EXE und als Python-Skript.\n")
        text("Jede Angabe wird sofort geprüft. Leere Eingabe beim Namen beendet.\n\n")
        frage()
        return 0
    if schritt == 0 and trimmen() == 0:
        text("Abgebrochen -- nichts gespeichert.\n")
        ende()
        return 0
    ok = 0
    if schritt == 0:
        ok = name_pruefen()
    elif schritt == 1:
        ok = mail_pruefen()
    elif schritt == 2:
        ok = plz_pruefen()
    elif schritt == 3:
        ok = datum_pruefen()
    elif schritt == 4:
        ok = iban_pruefen()
    else:
        c = gross(zeile(anfang)) if trimmen() > 0 else 0
        if c == 74:
            text("\nGespeichert. Der Datensatz als JSON:\n{\"name\": ")
            json_text(NAME, name_n)
            text(", \"email\": ")
            json_text(MAIL, mail_n)
            text(", \"plz\": ")
            json_text(PLZ, 5)
            text(", \"geburtsdatum\": \"")
            zahl(jahr)
            text("-")
            zwei(monat)
            text("-")
            zwei(tag)
            text("\", \"iban\": ")
            json_text(IBAN, iban_n)
            text("}\n")
            ende()
            return 0
        if c == 78:
            text("\nVon vorn.\n\n")
            schritt = 0
            frage()
            return 0
        text("Bitte j oder n: ")
        return 0
    if ok:
        schritt += 1
        if schritt == 5:
            text("\nBitte prüfen:")
            zusammenfassung()
            return 0
    frage()
    return 0
'''

KERN_BREAKOUT = r'''# Kern-Breakout -- Arkanoid im neuen Format. ZENITHs Kern in der Mitte, drei Ringe aus Steinen in den Farben der
# Capabilities, der Schläger kreist außen auf seiner Umlaufbahn. Der Kern zieht den Ball leicht an: er fliegt Bögen.
# Sind alle Steine weg, öffnet sich der Kern -- ein Treffer hinein bringt die nächste Stufe.
# Alles in ganzen Zahlen: Lage in Hundertstelpixeln, Winkel in Zehntelgrad, Sinus als Näherung nach Bhaskara,
# Winkel über eine Arcustangens-Näherung, Wurzel nach Newton.

MITTE = 320
R_KERN = 36
R_BAHN = 262              # Umlaufbahn des Schlägers
R_WEG = 318               # dahinter ist der Ball verloren
BALL = 7
HALB = 170                # halbe Schlägerbreite in Zehntelgrad
RING_INNEN = (74, 106, 138)
RING_TEILE = (10, 14, 18)
RING_ANFANG = (0, 10, 24)
FARBEN = (0xEF4444, 0xF97316, 0xFACC15, 0x22C55E, 0x22D3EE, 0x3B82F6, 0x8B5CF6, 0xE879F9, 0xFDA4AF, 0xB45309,
          0xF1F5F9, 0xD9C38C, 0xBE123C, 0x93C5FD, 0x94A3B8, 0x4338CA)
STEIN = [0] * 42

bx = 0
by = 0
vx = 0
vy = 0
bahn = 2700               # Winkel des Schlägers (oben)
liegt = 1                 # der Ball liegt auf dem Schläger
leben = 3
stand = 0
stufe = 1
rest = 0
kombo = 1
blitz = 0
maus_vorher_x = 0
maus_vorher_y = 0


def sinus(w):
    w = w % 3600
    if w < 0:
        w += 3600
    vorzeichen = 1
    if w >= 1800:
        w -= 1800
        vorzeichen = -1
    p = w * (1800 - w)
    return vorzeichen * (40000 * p) // (4050000 - p)


def kosinus(w):
    return sinus(w + 900)


def wurzel(n):
    if n <= 0:
        return 0
    x = n
    y = (x + 1) // 2
    while y < x:
        x = y
        y = (x + n // x) // 2
    return x


def winkel(dx, dy):
    ax = abs(dx)
    ay = abs(dy)
    if ax == 0 and ay == 0:
        return 0
    if ax >= ay:
        z = ay * 1000 // ax
        a = z * (450000 + 156 * (1000 - z)) // 1000000
    else:
        z = ax * 1000 // ay
        a = 900 - z * (450000 + 156 * (1000 - z)) // 1000000
    if dx < 0:
        a = 1800 - a
    if dy < 0:
        a = 3600 - a
    return a % 3600


def unterschied(a, b):
    d = (a - b) % 3600
    if d < 0:
        d += 3600
    if d > 1800:
        d -= 3600
    return d


def geschwindigkeit():
    return 480 + stufe * 40


def stufe_bauen():
    global rest
    rest = 0
    for k in range(3):
        for t in range(RING_TEILE[k]):
            haerte = 1
            if stufe >= 2 and k == 2:
                haerte = 2
            if stufe >= 3:
                haerte = 2
            if stufe >= 4 and k == 0:
                haerte = 3
            STEIN[RING_ANFANG[k] + t] = haerte
            rest += 1


def zurueckwerfen():
    # an der Richtung vom Kern zum Ball spiegeln: v' = v - 2 (v·n) n
    global vx, vy
    r2 = bx * bx + by * by
    if r2 == 0:
        return
    d = vx * bx + vy * by
    vx -= 2 * d * bx // r2
    vy -= 2 * d * by // r2


def auf_tempo():
    global vx, vy
    v = wurzel(vx * vx + vy * vy)
    if v > 0:
        s = geschwindigkeit()
        vx = vx * s // v
        vy = vy * s // v


def auf_bahn_legen():
    global bx, by
    bx = kosinus(bahn) * (R_BAHN - 16) // 100
    by = sinus(bahn) * (R_BAHN - 16) // 100


def starten():
    global liegt, vx, vy, kombo
    liegt = 0
    kombo = 1
    s = geschwindigkeit()
    schief = zufall(120) - 60
    vx = -kosinus(bahn + schief) * s // 10000
    vy = -sinus(bahn + schief) * s // 10000


def steine_treffen(r):
    global rest, stand, kombo, blitz
    for k in range(3):
        innen = (RING_INNEN[k] - BALL) * 100
        aussen = (RING_INNEN[k] + 26 + BALL) * 100
        if innen <= r <= aussen:
            teil = winkel(bx, by) * RING_TEILE[k] // 3600
            nr = RING_ANFANG[k] + teil
            if STEIN[nr] > 0:
                STEIN[nr] -= 1
                if STEIN[nr] == 0:
                    rest -= 1
                    stand += 10 * (3 - k) * kombo
                    kombo += 1
                    blitz = 6
                zurueckwerfen()
                return 1
    return 0


def bewegen():
    global bx, by, vx, vy, liegt, leben, stufe, blitz
    r = wurzel(bx * bx + by * by)
    if r > 0:
        zug = 5 + stufe * 2                       # der Kern zieht an
        vx -= bx * zug // r
        vy -= by * zug // r
    auf_tempo()
    bx += vx
    by += vy
    r = wurzel(bx * bx + by * by)
    if r <= (R_KERN + BALL) * 100:
        if rest == 0:
            stufe += 1
            blitz = 20
            stufe_bauen()
            liegt = 1
            return
        zurueckwerfen()
        bx = bx * (R_KERN + BALL + 1) * 100 // max(r, 1)
        by = by * (R_KERN + BALL + 1) * 100 // max(r, 1)
        return
    if steine_treffen(r):
        return
    nach_aussen = bx * vx + by * vy > 0
    if nach_aussen and r >= (R_BAHN - 7 - BALL) * 100 and r <= (R_BAHN + 4) * 100:
        d = unterschied(winkel(bx, by), bahn)
        if abs(d) <= HALB + 30:
            zurueckwerfen()
            # je weiter außen getroffen, desto mehr Drall entlang der Bahn
            vx += -by * d // (r // 40 + 1) // 60
            vy += bx * d // (r // 40 + 1) // 60
            auf_tempo()
            return
    if r > R_WEG * 100:
        leben -= 1
        liegt = 1
        if leben <= 0:
            ende()


def steuern():
    global bahn, maus_vorher_x, maus_vorher_y
    t = taste()
    if t == 4 or t == 1:
        bahn -= 38
    elif t == 2 or t == 3:
        bahn += 38
    mx = maus_x()
    my = maus_y()
    if (mx != maus_vorher_x or my != maus_vorher_y) and mx > 0:
        bahn = winkel(mx - MITTE, my - MITTE)
    maus_vorher_x = mx
    maus_vorher_y = my
    bahn = bahn % 3600
    if bahn < 0:
        bahn += 3600


def zeichnen():
    flaeche(640, 640, 0x05070D)
    ring(MITTE, MITTE, R_BAHN, 1, 0x1D2C44)
    for k in range(3):
        n = RING_TEILE[k]
        for t in range(n):
            h = STEIN[RING_ANFANG[k] + t]
            if h > 0:
                farbe = FARBEN[(RING_ANFANG[k] + t) % 16]
                if h == 1 and stufe >= 2 and k == 2:
                    farbe = farbe | 0x70000000
                a = t * 3600 // n
                b = (t + 1) * 3600 // n
                sektor(MITTE, MITTE, RING_INNEN[k], RING_INNEN[k] + 26 - (h - 1) * 3, a + 12, b - 12, farbe)
    # der Kern: rot außen, blau innen -- offen (pulsierend), wenn alle Steine weg sind
    if rest == 0:
        ring(MITTE, MITTE, R_KERN + 8 + takt() % 12, 3, 0xFF4FB8)
    kreis(MITTE, MITTE, R_KERN, 0xFF3D5A)
    kreis(MITTE, MITTE, R_KERN - 14, 0x3D7BFF)
    sektor(MITTE, MITTE, R_BAHN - 7, R_BAHN + 7, bahn - HALB, bahn + HALB, 0xFF4FB8)
    kreis(MITTE + bx // 100, MITTE + by // 100, BALL, 0xF5D547)
    if blitz > 0:
        ring(MITTE + bx // 100, MITTE + by // 100, BALL + 12 - blitz, 2, 0xFFFFFF)
    schrift(14, 12, 16, 0x9DFF7A, "PUNKTE")
    zahl_bei(90, 12, 16, 0xFFFFFF, stand)
    schrift(14, 34, 16, 0x9DFF7A, "STUFE")
    zahl_bei(90, 34, 16, 0xFFFFFF, stufe)
    for i in range(leben):
        kreis(610 - i * 22, 22, 7, 0xF5D547)
    if liegt:
        schrift(206, 600, 16, 0xDFE8FF, "Leertaste oder Klick: Start")
    if kombo > 2 and liegt == 0:
        schrift(540, 600, 16, 0xFF9F1C, "KOMBO")
        zahl_bei(606, 600, 16, 0xFF9F1C, kombo - 1)


def bild():
    global blitz
    steuern()
    if liegt:
        auf_bahn_legen()
        if taste() == 5 or klick():
            starten()
    else:
        bewegen()
    if blitz > 0:
        blitz -= 1
    zeichnen()
    punkte(stand)
    return 0


stufe_bauen()
auf_bahn_legen()
'''

TOWER_DEFENSE = r'''# Tower Defense -- Gegner laufen in Wellen den Pfad entlang, deine Türme schießen mit Laser.
# Klick auf ein freies Feld: Turm bauen (40). Klick auf einen Turm: verbessern. Rechtsklick: verkaufen.
# Leertaste: die nächste Welle sofort. Drei Gegnerarten: normal (rot), schnell (gelb), gepanzert (violett).
# Jede Welle wird zäher; ein Turm zielt immer auf den Gegner, der am weitesten gekommen ist.

FELD = 50
SPALTEN = 16
ZEILEN = 10
WEG = (-1, 2, 4, 2, 4, 7, 9, 7, 9, 2, 13, 2, 13, 8, 16, 8)     # Wegpunkte (Spalte, Zeile)
PUNKTE_WEG = 8
PFAD = [0] * 160
MAX_G = 24
GX = [0] * MAX_G           # Hundertstelpixel
GY = [0] * MAX_G
GZIEL = [0] * MAX_G        # nächster Wegpunkt
GLEBEN = [0] * MAX_G
GVOLL = [0] * MAX_G
GART = [0] * MAX_G         # 0 frei, 1 normal, 2 schnell, 3 gepanzert
GWEIT = [0] * MAX_G        # zurückgelegter Weg -- wer vorne ist, wird zuerst beschossen
MAX_T = 40
TS = [0] * MAX_T           # Spalte
TZ = [0] * MAX_T           # Zeile
TSTUFE = [0] * MAX_T       # 0 frei
TKUEHL = [0] * MAX_T
TZIEL = [0] * MAX_T
TSTRAHL = [0] * MAX_T
ART_FARBE = (0, 0xEF4444, 0xFACC15, 0xA855F7)
STUFE_FARBE = (0, 0x22D3EE, 0x3B82F6, 0xE879F9)

geld = 100
leben = 20
welle = 0
noch_kommen = 0
bis_naechster = 0
pause_welle = 90
stand = 0
getoetet = 0


def wegpunkt_x(i):
    return (WEG[i * 2] * FELD + FELD // 2) * 100


def wegpunkt_y(i):
    return (WEG[i * 2 + 1] * FELD + FELD // 2) * 100


def pfad_bauen():
    for i in range(PUNKTE_WEG - 1):
        s = WEG[i * 2]
        z = WEG[i * 2 + 1]
        s2 = WEG[i * 2 + 2]
        z2 = WEG[i * 2 + 3]
        while True:
            if 0 <= s < SPALTEN and 0 <= z < ZEILEN:
                PFAD[z * SPALTEN + s] = 1
            if s == s2 and z == z2:
                break
            if s < s2:
                s += 1
            elif s > s2:
                s -= 1
            elif z < z2:
                z += 1
            else:
                z -= 1


def gegner_neu(art):
    for i in range(MAX_G):
        if GART[i] == 0:
            GART[i] = art
            GX[i] = wegpunkt_x(0)
            GY[i] = wegpunkt_y(0)
            GZIEL[i] = 1
            GWEIT[i] = 0
            voll = 26 + welle * 14
            if art == 2:
                voll = voll * 2 // 3
            if art == 3:
                voll = voll * 3
            GLEBEN[i] = voll
            GVOLL[i] = voll
            return


def tempo(art):
    if art == 2:
        return 260 + welle * 6
    if art == 3:
        return 110 + welle * 3
    return 160 + welle * 4


def gegner_bewegen():
    global leben
    for i in range(MAX_G):
        art = GART[i]
        if art == 0:
            continue
        rest = tempo(art)
        GWEIT[i] += rest
        while rest > 0 and GART[i] != 0:
            zx = wegpunkt_x(GZIEL[i])
            zy = wegpunkt_y(GZIEL[i])
            dx = zx - GX[i]
            dy = zy - GY[i]
            weit = abs(dx) + abs(dy)            # die Wege laufen nur waagrecht oder senkrecht
            if weit <= rest:
                GX[i] = zx
                GY[i] = zy
                rest -= weit
                GZIEL[i] += 1
                if GZIEL[i] >= PUNKTE_WEG:
                    GART[i] = 0
                    leben -= 2 if art == 3 else 1
                    if leben <= 0:
                        leben = 0
                        ende()
            else:
                if dx > 0:
                    GX[i] += rest
                elif dx < 0:
                    GX[i] -= rest
                elif dy > 0:
                    GY[i] += rest
                else:
                    GY[i] -= rest
                rest = 0


def reichweite(stufe):
    return 90 + stufe * 26


def tuerme_schiessen():
    global geld, stand, getoetet
    for t in range(MAX_T):
        st = TSTUFE[t]
        if st == 0:
            continue
        if TSTRAHL[t] > 0:
            TSTRAHL[t] -= 1
        if TKUEHL[t] > 0:
            TKUEHL[t] -= 1
            continue
        tx = (TS[t] * FELD + FELD // 2) * 100
        ty = (TZ[t] * FELD + FELD // 2) * 100
        r = reichweite(st) * 100
        bester = -1
        weitester = -1
        for i in range(MAX_G):
            if GART[i] != 0:
                dx = GX[i] - tx
                dy = GY[i] - ty
                if dx * dx + dy * dy <= r * r and GWEIT[i] > weitester:
                    weitester = GWEIT[i]
                    bester = i
        if bester >= 0:
            GLEBEN[bester] -= 7 + st * st * 5
            TZIEL[t] = bester
            TSTRAHL[t] = 4
            TKUEHL[t] = 16 - st * 3
            if GLEBEN[bester] <= 0:
                art = GART[bester]
                GART[bester] = 0
                lohn = 4 + welle // 2 + (6 if art == 3 else 0)
                geld += lohn
                stand += lohn * 10
                getoetet += 1


def welle_steuern():
    global welle, noch_kommen, bis_naechster, pause_welle
    if noch_kommen > 0:
        bis_naechster -= 1
        if bis_naechster <= 0:
            art = 1
            if welle >= 2 and noch_kommen % 3 == 0:
                art = 2
            if welle >= 3 and noch_kommen % 5 == 0:
                art = 3
            gegner_neu(art)
            noch_kommen -= 1
            bis_naechster = max(8, 22 - welle)
        return
    lebend = 0
    for i in range(MAX_G):
        if GART[i] != 0:
            lebend += 1
    if lebend > 0:
        return
    pause_welle -= 1
    if pause_welle <= 0 or taste() == 5:
        welle += 1
        noch_kommen = 6 + welle * 2
        bis_naechster = 1
        pause_welle = 120


def turm_bei(s, z):
    for t in range(MAX_T):
        if TSTUFE[t] and TS[t] == s and TZ[t] == z:
            return t
    return -1


def klicken():
    global geld
    k = klick()
    if k == 0:
        return
    s = maus_x() // FELD
    z = maus_y() // FELD
    if not (0 <= s < SPALTEN and 0 <= z < ZEILEN):
        return
    t = turm_bei(s, z)
    if k == 2:
        if t >= 0:
            geld += 20 * TSTUFE[t] + 10
            TSTUFE[t] = 0
        return
    if t >= 0:
        preis = 50 * TSTUFE[t]
        if TSTUFE[t] < 3 and geld >= preis:
            geld -= preis
            TSTUFE[t] += 1
        return
    if PFAD[z * SPALTEN + s] or geld < 40:
        return
    for t in range(MAX_T):
        if TSTUFE[t] == 0:
            TS[t] = s
            TZ[t] = z
            TSTUFE[t] = 1
            TKUEHL[t] = 0
            TSTRAHL[t] = 0
            geld -= 40
            return


def zeichnen():
    flaeche(800, 560, 0x0B1120)
    for i in range(PUNKTE_WEG - 1):
        linie(wegpunkt_x(i) // 100, wegpunkt_y(i) // 100, wegpunkt_x(i + 1) // 100, wegpunkt_y(i + 1) // 100,
              40, 0x1E293B)
    # Feld unter der Maus: grün, wenn ein Turm hierhin darf -- erst, wenn sich die Maus bewegt hat
    s = maus_x() // FELD
    z = maus_y() // FELD
    if (maus_x() > 0 or maus_y() > 0) and 0 <= s < SPALTEN and 0 <= z < ZEILEN:
        t = turm_bei(s, z)
        if t >= 0:
            ring(s * FELD + 25, z * FELD + 25, reichweite(TSTUFE[t]), 1, 0x94A3B8)
        elif PFAD[z * SPALTEN + s] == 0:
            rechteck(s * FELD + 2, z * FELD + 2, FELD - 4, FELD - 4, 0xB022C55E if geld >= 40 else 0xB0EF4444)
    for t in range(MAX_T):
        st = TSTUFE[t]
        if st:
            x = TS[t] * FELD + 25
            y = TZ[t] * FELD + 25
            kreis(x, y, 18, 0x334155)
            kreis(x, y, 8 + st * 2, STUFE_FARBE[st])
            if TSTRAHL[t] > 0 and GART[TZIEL[t]] != 0:
                linie(x, y, GX[TZIEL[t]] // 100, GY[TZIEL[t]] // 100, 1 + st, STUFE_FARBE[st])
    for i in range(MAX_G):
        art = GART[i]
        if art:
            x = GX[i] // 100
            y = GY[i] // 100
            kreis(x, y, 9 if art == 2 else (13 if art == 3 else 11), ART_FARBE[art])
            rechteck(x - 12, y - 20, 24, 4, 0x7F1D1D)
            rechteck(x - 12, y - 20, 24 * max(GLEBEN[i], 0) // GVOLL[i], 4, 0x22C55E)
    rechteck(0, 500, 800, 60, 0x05070D)
    schrift(16, 512, 16, 0x9DFF7A, "GELD")
    zahl_bei(70, 512, 16, 0xFFFFFF, geld)
    schrift(150, 512, 16, 0x9DFF7A, "LEBEN")
    zahl_bei(214, 512, 16, 0xFFFFFF, leben)
    schrift(280, 512, 16, 0x9DFF7A, "WELLE")
    zahl_bei(344, 512, 16, 0xFFFFFF, welle)
    schrift(410, 512, 16, 0x9DFF7A, "PUNKTE")
    zahl_bei(484, 512, 16, 0xFFFFFF, stand)
    schrift(16, 536, 13, 0x94A3B8, "Klick: Turm (40) / verbessern (50, 100) · Rechtsklick: verkaufen · Leertaste: Welle")
    if noch_kommen == 0 and welle == 0:
        schrift(250, 240, 20, 0xDFE8FF, "Türme bauen, dann Leertaste")


def bild():
    klicken()
    welle_steuern()
    gegner_bewegen()
    tuerme_schiessen()
    zeichnen()
    punkte(stand)
    return 0


pfad_bauen()
'''

OSTERN = r'''# Ostern und die beweglichen Feiertage -- Gaußsche Osterformel (gregorianisch, nach Meeus/Jones/Butcher).
# Eingaben: erstes und letztes Jahr. Karfreitag, Ostersonntag, Christi Himmelfahrt und Pfingstsonntag hängen alle
# am Ostersonntag; gerechnet wird über den Tag im Jahr.

VOR_MONAT = (0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334)
ostertag = 0
ostermonat = 0


def schaltjahr(j):
    return (j % 4 == 0 and j % 100 != 0) or j % 400 == 0


def ostern(j):
    global ostertag, ostermonat
    a = j % 19
    b = j // 100
    c = j % 100
    d = b // 4
    e = b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i = c // 4
    k = c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    ostermonat = (h + l - 7 * m + 114) // 31
    ostertag = (h + l - 7 * m + 114) % 31 + 1


def tag_im_jahr(t, m, j):
    n = VOR_MONAT[m - 1] + t
    if m > 2 and schaltjahr(j):
        n += 1
    return n


def zwei(n):
    if n < 10:
        text("0")
    zahl(n)


def datum_zeigen(n, j):
    # Tag im Jahr -> TT.MM.
    m = 12
    while m > 1 and tag_im_jahr(1, m, j) > n:
        m -= 1
    zwei(n - tag_im_jahr(1, m, j) + 1)
    text(".")
    zwei(m)
    text(".")


erstes = ein()
letztes = ein()
text("Ostern und bewegliche Feiertage (Gaußsche Osterformel)\n\n")
text("Jahr  Karfreitag  Ostersonntag  Himmelfahrt  Pfingstsonntag\n")
for jahr in range(erstes, letztes + 1):
    ostern(jahr)
    o = tag_im_jahr(ostertag, ostermonat, jahr)
    zahl(jahr)
    text("  ")
    datum_zeigen(o - 2, jahr)
    text("      ")
    datum_zeigen(o, jahr)
    text("        ")
    datum_zeigen(o + 39, jahr)
    text("       ")
    datum_zeigen(o + 49, jahr)
    text("\n")
'''

HANOI = r'''# Türme von Hanoi -- Rekursion in KAIZEN: eine Funktion ruft sich selbst, jeder Aufruf mit eigenem Rahmen.
# Eingabe: Zahl der Scheiben (1 bis 10). Ausgabe: jeder Zug und am Ende die Zahl der Züge (2^n - 1).

STAB = (0, 65, 66, 67)        # A, B, C als Zeichen
zuege = 0


def bewegen(n, von, nach, ueber):
    global zuege
    if n == 0:
        return 0
    bewegen(n - 1, von, ueber, nach)
    zuege += 1
    text("Scheibe ")
    zahl(n)
    text(" von ")
    aus(STAB[von])
    text(" nach ")
    aus(STAB[nach])
    text("\n")
    bewegen(n - 1, ueber, nach, von)
    return 0


scheiben = min(max(ein(), 1), 10)
text("Türme von Hanoi mit ")
zahl(scheiben)
text(" Scheiben:\n")
bewegen(scheiben, 1, 3, 2)
text("Fertig nach ")
zahl(zuege)
text(" Zügen.\n")
'''

__all__ = ["TTT_EXTENDED", "FORMULAR", "KERN_BREAKOUT", "TOWER_DEFENSE", "OSTERN", "HANOI"]
