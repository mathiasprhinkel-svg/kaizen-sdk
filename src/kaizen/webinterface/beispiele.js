// SPDX-License-Identifier: Apache-2.0
'use strict';
/* KAIZEN-IDE: BEISPIELE (Karten je Kategorie, öffnen, laden, Zielformat) und die Bibliothek aus den Funktionen des Wirts (optionaler Anschluss).
   Bis 25.11.2026 Teil des Studios (C701: eigenes Programm). */
function vpElement(tag, klasse, text) {
  const el = document.createElement(tag);
  if (klasse) el.className = klasse;
  if (text != null) el.textContent = text;
  return el;
}
async function kizBeispielInKonsole(b) {
  kizKonsoleOeffnen(b.titel);
  const res = await kizAnfrage('beispiel ' + b.name);
  if (!res) { kizKonsoleSchreiben('keine Antwort -- läuft die KAIZEN-IDE noch?', 'kiz-fehler'); return; }
  kizKonsoleLauf(res, 'beispiel ' + b.name);
}
function beispieleStand(bibliothek, anzahl) {
  const b = bibliothek || {};
  const bib = b.zustand === 'OK' ? 'mit Bibliothek aus den Funktionen des Wirts'
    : b.altbestand ? 'Bibliothek aus den Funktionen des Wirts: letzter gebauter Stand'
      : 'ohne Bibliothek aus den Funktionen eines Wirts (optional)';
  const el = $('beispiele-stand');
  if (!el) return;
  el.textContent = `${anzahl} Programme · ${bib} · Stand ${localDateTime(new Date().toISOString())}`;
  el.title = b.grund || '';
}
/* Aufnahme und letzte Prüfung mit Version und Datum -- ohne Prüfung steht es so da, nichts wird vermutet */
function vbVerlaufText(v) {
  if (!v) return 'noch nicht im Verlauf';
  const a = v.aufgenommen ? `aufgenommen ${v.aufgenommen.version} (${String(v.aufgenommen.datum).slice(0, 10)})` : 'Aufnahme unbekannt';
  const g = v.geprueft ? `geprüft ${v.geprueft.version} (${localDateTime(v.geprueft.zeit)}) ${v.geprueft.ok ? '✓' : '✗'}` : 'noch nicht geprüft';
  return `${a} · ${g}`;
}
function vcaBeispielKarte(b) {
  const karte = document.createElement('div');
  karte.className = 'vca-beispiel';
  const kopf = document.createElement('div');
  kopf.className = 'vb-kopf';
  const titel = document.createElement('b');
  titel.textContent = b.titel;
  const marke = document.createElement('span');
  marke.className = 'vb-marke vb-' + (b.sprache === 'strukturiert' ? 'struktur' : 'asm');
  marke.textContent = b.sprache;
  kopf.append(titel, marke);
  const text = document.createElement('p');
  text.textContent = b.beschreibung;
  const ziele = document.createElement('p');
  ziele.className = 'note';
  ziele.textContent = b.ziel + ' · läuft als ' + (b.ziele || []).join(', ');
  const angaben = document.createElement('dl');
  angaben.className = 'vb-angaben';
  const zeilen = [
    ['Modus', b.modus || b.ziel],
    ['Befehle', b.befehle != null ? `${b.befehle} (${b.befehlsarten} Arten)` : '—'],
    ['KIZ', b.kiz_bytes != null ? `${b.kiz_bytes.toLocaleString('de-DE')} Byte` : '—'],
    ['Quelltext', b.quellzeilen != null ? `${b.quellzeilen} Zeilen ${b.sprache}` : '—'],
    ['Führt vor', (b.gruppen || []).join(' · ') || '—'],
  ];
  if (b.eingaben && b.eingaben.length) zeilen.push(['Eingaben', b.eingaben.join(', ')]);
  if (b.takt_ms) zeilen.push(['Takt', `${b.takt_ms} ms je Bild`]);
  if (b.verlauf) zeilen.push(['Verlauf', vbVerlaufText(b.verlauf)]);   // nur am Wirtsprogramm
  for (const [t, w] of zeilen) {
    const dt = document.createElement('dt'); dt.textContent = t;
    const dd = document.createElement('dd'); dd.textContent = w;
    angaben.append(dt, dd);
  }
  const knoepfe = document.createElement('div');
  knoepfe.className = 'vb-knoepfe';
  if (b.seite && String(b.seite).startsWith('/v1/kaizen/seite?')) {
    const a = document.createElement('a');
    a.href = b.seite; a.target = '_blank'; a.rel = 'noopener'; a.textContent = '▶ öffnen';
    knoepfe.append(a);
  } else {
    const k = document.createElement('button');
    k.type = 'button';
    k.className = 'vb-oeffnen';
    k.textContent = '▶ öffnen';
    k.title = 'in der KAIZEN-Konsole ausführen';
    k.addEventListener('click', () => kizBeispielInKonsole(b));
    knoepfe.append(k);
  }
  if ((b.zielformate || []).length) {
    const zf = document.createElement('button');
    zf.type = 'button';
    zf.className = 'vb-zielformat';
    zf.textContent = 'Zielformat';
    zf.title = 'Quelltext im gewählten Zielformat: ' + b.zielformate.join(', ');
    zf.addEventListener('click', () => zielformatZeigen(b));
    knoepfe.append(zf);
  }
  const qt = document.createElement('button');
  qt.type = 'button';
  qt.textContent = 'Quelltext';
  qt.addEventListener('click', () => zielformatZeigen(b, 'Quelltext'));
  knoepfe.append(qt);
  const befehle = [['laden', 'beispiel ' + b.name]];
  for (const [wort, auftrag] of befehle) {
    const k = document.createElement('button');
    k.type = 'button';
    k.textContent = wort;
    k.addEventListener('click', () => { const f = $('kiz-auftrag'); if (f) { seiteZeigen('werkstatt'); f.value = auftrag; kizSenden(); } });
    knoepfe.append(k);
  }
  karte.append(kopf, text, angaben, ziele, knoepfe);
  return karte;
}
async function vcaBeispieleLaden() {
  const ziel = $('vca-beispiele');
  if (!ziel || ziel.dataset.geladen === '1' || vcaBeispieleLaden.laeuft) return;
  vcaBeispieleLaden.laeuft = true;
  const kontrolle = new AbortController();
  const frist = setTimeout(() => kontrolle.abort(), 30000);
  try {
    const r = await fetch('/v1/kaizen/beispiele', { signal: kontrolle.signal });
    if (!r.ok) return;
    const antwort = await r.json();
    const liste = antwort.beispiele || [];
    beispieleStand(antwort.bibliothek, liste.length);
    ziel.dataset.geladen = '1';
    // informationen zum beispiel, mehrere spalten nebeneinander responsive(3-4) scrollbar')
    const gruppen = new Map();
    for (const b of liste) {
      const k = b.kategorie || 'Weitere';
      if (!gruppen.has(k)) gruppen.set(k, []);
      gruppen.get(k).push(b);
    }
    // (dieselbe Leiste wie HILFE -> REFERENZ); 'Bibliothek · <Bereich>' teilt sich einen Reiter und behält die Bereiche
    // als Überschriften. Der gewählte Reiter bleibt gemerkt.
    const reiter = new Map();
    for (const [kategorie, eintraege] of gruppen) {
      const haupt = kategorie.split(' · ')[0];
      if (!reiter.has(haupt)) reiter.set(haupt, []);
      reiter.get(haupt).push([kategorie, eintraege]);
    }
    const leiste = document.createElement('div');
    leiste.className = 'hw-auswahl vb-reiter';
    leiste.id = 'vca-reiter';
    leiste.setAttribute('role', 'tablist');
    leiste.setAttribute('aria-label', 'Kategorie der Beispiele');
    const inhalt = document.createElement('div');
    inhalt.id = 'vca-reiter-inhalt';
    inhalt.dataset.blaettern = '.vca-beispiel';
    const zeigen = (haupt) => {
      for (const b of leiste.querySelectorAll('button')) {
        const aktiv = b.dataset.reiter === haupt;
        b.classList.toggle('active', aktiv);
        b.setAttribute('aria-selected', aktiv ? 'true' : 'false');
      }
      const teile = reiter.get(haupt) || [];
      inhalt.replaceChildren(...teile.map(([kategorie, eintraege]) => {
        const abschnitt = document.createElement('section');
        abschnitt.className = 'vb-kategorie';
        const h = document.createElement('h3');
        h.textContent = `${kategorie} · ${eintraege.length}`;
        const raster = document.createElement('div');
        raster.className = 'vb-raster';
        raster.append(...eintraege.map(vcaBeispielKarte));
        // nur wo ein Reiter mehrere Bereiche hat, sonst wiederholte die Überschrift den Reiter (Prüfbild 28.09.)
        if (teile.length > 1) abschnitt.append(h);
        abschnitt.append(raster);
        return abschnitt;
      }));
      if (inhalt.isConnected) blaetternNeu(inhalt);
      try { localStorage.setItem('kaizenBeispielReiter', haupt); } catch (e) { /* ohne Speicher gilt der erste */ }
    };
    for (const [haupt, teile] of reiter) {
      const b = document.createElement('button');
      b.type = 'button';
      b.dataset.reiter = haupt;
      b.setAttribute('role', 'tab');
      b.textContent = `${haupt} · ${teile.reduce((n, [, eintraege]) => n + eintraege.length, 0)}`;
      b.addEventListener('click', () => zeigen(haupt));
      leiste.append(b);
    }
    let gemerkt = null;
    try { gemerkt = localStorage.getItem('kaizenBeispielReiter'); } catch (e) { gemerkt = null; }
    ziel.replaceChildren(leiste, inhalt);
    zeigen(reiter.has(gemerkt) ? gemerkt : [...reiter.keys()][0]);
  } catch (err) { setText('beispiele-stand', `nicht geladen: ${err.message}`); }
  finally { clearTimeout(frist); vcaBeispieleLaden.laeuft = false; }
}
function wirtKibZeigen(d) {
  const liste = $('zkib-pakete');
  if (!liste) return;
  liste.textContent = '';
  const fehler = d && d.bau_fehler ? `Bau gescheitert um ${localDateTime(d.bau_fehler.zeit)}: ${d.bau_fehler.text}` : '';
  const box = liste.closest('.panel');
  if (box) box.hidden = !!(d && d.zustand === 'NICHT_ENTHALTEN');
  if (d && d.grund && !d.vorhanden) {
    setText('zkib-zeile', 'nicht angeschlossen');
    setText('zkib-summe', d.grund);
    setText('zkib-gruende', '');
    return;
  }
  if (!d || !d.vorhanden) {
    setText('zkib-zeile', fehler || 'wird gebaut …');
    setText('zkib-summe', fehler ? 'Der Index der Bibliothek fehlt; der Wirt baut ihn erst nach einer Pause oder einer Änderung der Quelle neu.'
      : 'Der Index der Bibliothek fehlt noch; der Wirt liest gerade seinen ganzen Quellbaum.');
    setText('zkib-gruende', '');
    return;
  }
  setText('zkib-zeile', `gebaut ${localDateTime(d.gebaut)}${d.veraltet ? (fehler ? ` · veraltet; ${fehler}` : ' · veraltet, wird neu gebaut') : ''}`);
  setText('zkib-summe', `${d.eintraege} Einträge aus ${d.funktionen} Funktionen (${d.kandidaten} Kandidaten: rein, ganze Zahlen) · Ziele: ${(d.zielmenge || []).join(', ')}`);
  const pakete = Object.entries(d.je_paket || {});
  const mit = pakete.filter(([, z]) => z.eintraege > 0).sort((a, b) => b[1].eintraege - a[1].eintraege || a[0].localeCompare(b[0]));
  for (const [name, z] of mit) {
    const zeile = vpElement('div', 'zkib-zeile');
    zeile.setAttribute('role', 'listitem');
    zeile.appendChild(vpElement('span', 'zkib-name', name));
    zeile.appendChild(vpElement('span', 'zkib-zahl', `${z.eintraege} ${z.eintraege === 1 ? 'Eintrag' : 'Einträge'}`));
    zeile.appendChild(vpElement('span', 'note', `aus ${z.funktionen} Funktionen · ${z.kandidaten} Kandidaten`));
    liste.appendChild(zeile);
  }
  const ohne = pakete.filter(([, z]) => !(z.eintraege > 0));
  if (ohne.length) {
    const funktionen = ohne.reduce((s, [, z]) => s + z.funktionen, 0);
    const rest = vpElement('div', 'zkib-zeile');
    rest.setAttribute('role', 'listitem');
    rest.appendChild(vpElement('span', 'zkib-name', `${ohne.length} weitere Pakete`));
    rest.appendChild(vpElement('span', 'zkib-zahl', '0 Einträge'));
    rest.appendChild(vpElement('span', 'note', `aus ${funktionen} Funktionen`));
    liste.appendChild(rest);
  }
  blaetternNeu(liste);
  const gruende = Object.entries(d.gruende || {}).sort((a, b) => b[1] - a[1]).slice(0, 6).map(([g, n]) => `${g} ${n}`);   // der Server ordnet JSON-Schlüssel nach Name
  setText('zkib-gruende', gruende.length ? `Häufigste Gründe, aus denen eine Funktion nicht aufgenommen ist: ${gruende.join(' · ')}` : '');
  // die Zeilen stehen in der Box einzeilig (ohne inneren Scrollbereich), der volle Satz im Titel
  for (const id of ['zkib-summe', 'zkib-gruende']) if ($(id)) $(id).title = $(id).textContent;
}
async function wirtKibLaden() {
  const z = wirtKibLaden.z || (wirtKibLaden.z = { laeuft: false, versuche: 0 });
  if (z.laeuft || !$('zkib-pakete')) return;
  z.laeuft = true;
  try {
    const r = await fetch('/v1/kaizen/wirt-bibliothek');
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    const d = await r.json();
    wirtKibZeigen(d);
    if (d.baut && z.versuche < 12) { z.versuche += 1; setTimeout(wirtKibLaden, 5000); } else if (!d.baut) z.versuche = 0;
  } catch (err) {
    setText('zkib-zeile', `Nicht geladen: ${String((err && err.message) || err)}`);
  } finally {
    z.laeuft = false;
  }
}
