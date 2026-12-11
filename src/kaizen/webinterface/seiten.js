// SPDX-License-Identifier: Apache-2.0
'use strict';
/* KAIZEN-IDE: Seiten (Reiter), Blättern statt innerer Bildlaufleisten, Programmierauftrag, gespeicherte Programme, Prüfer und Ziele, Hilfe.
   Werte kommen aus den Endpunkten des Programms und stehen nur als textContent in der Seite. */

/* ---- Blättern: ein Behälter mit data-blaettern="<Wähler der Einträge>" zeigt nur die Einträge, die ganz hineinpassen ---- */
function blaetternNeu(behaelter) {
  if (!behaelter) return;
  behaelter.kzSeiten = [0];
  blaettern(behaelter);
}
function blaettern(b) {
  if (!b || !b.dataset.blaettern || !b.getClientRects().length) return;
  const alle = [...b.querySelectorAll(b.dataset.blaettern)];
  const seiten = b.kzSeiten || (b.kzSeiten = [0]);
  const ab = Math.min(seiten[seiten.length - 1], Math.max(0, alle.length - 1));
  const huellen = [...b.querySelectorAll('.vb-kategorie')];
  huellen.forEach((h) => { h.hidden = false; });
  alle.forEach((e, i) => { e.hidden = i < ab; });
  huellen.forEach((h) => { h.hidden = ![...h.querySelectorAll(b.dataset.blaettern)].some((e) => !e.hidden); });
  const grenze = b.getBoundingClientRect().bottom + 1;
  let bis = ab;
  while (bis < alle.length && (bis === ab || alle[bis].getBoundingClientRect().bottom <= grenze)) bis += 1;
  alle.forEach((e, i) => { if (i >= bis) e.hidden = true; });
  huellen.forEach((h) => { h.hidden = ![...h.querySelectorAll(b.dataset.blaettern)].some((e) => !e.hidden); });
  let leiste = b.nextElementSibling;
  if (!leiste || !leiste.classList.contains('kz-blaettern')) {
    leiste = document.createElement('div');
    leiste.className = 'kz-blaettern';
    const zurueck = document.createElement('button');
    const text = document.createElement('span');
    const weiter = document.createElement('button');
    zurueck.type = 'button'; zurueck.textContent = '‹ zurück';
    weiter.type = 'button'; weiter.textContent = 'weiter ›';
    text.className = 'note';
    zurueck.addEventListener('click', () => { if (b.kzSeiten.length > 1) { b.kzSeiten.pop(); blaettern(b); } });
    weiter.addEventListener('click', () => { b.kzSeiten.push(b.kzBis || 0); blaettern(b); });
    leiste.append(zurueck, text, weiter);
    b.after(leiste);
  }
  b.kzBis = bis;
  leiste.children[0].disabled = ab === 0;
  leiste.children[1].textContent = alle.length ? `${ab + 1}–${bis} von ${alle.length}` : '';
  leiste.children[2].disabled = bis >= alle.length;
  leiste.classList.toggle('kz-aus', ab === 0 && bis >= alle.length);
}
function blaetternSichtbar(neu) {
  document.querySelectorAll('[data-blaettern]').forEach((b) => { if (b.getClientRects().length) { if (neu) blaetternNeu(b); else blaettern(b); } });
}

/* ---- Seiten ---- */
function seiteZeigen(name) {
  const knopf = document.querySelector(`#kz-reiter button[data-seite="${name}"]`);
  if (!knopf || knopf.hidden) return;
  document.querySelectorAll('.kz-seite').forEach((s) => { s.hidden = s.dataset.seite !== name; });
  document.querySelectorAll('#kz-reiter button').forEach((b) => {
    b.classList.toggle('active', b === knopf);
    b.setAttribute('aria-selected', b === knopf ? 'true' : 'false');
  });
  try { localStorage.setItem('kaizenSeite', name); } catch (e) { /* ohne Speicher gilt die Werkstatt */ }
  if (name === 'beispiele') vcaBeispieleLaden();
  if (name === 'programme') { ablageLaden(); zenithKibLaden(); }
  if (name === 'pruefen') { prueferLaden(); zieleLaden(); }
  if (name === 'werkzeuge') kizWzLaden();
  if (name === 'hilfe') hilfeZeigen(seiteZeigen.hilfe || 'werkstatt');
  blaetternSichtbar(true);
}

function kzEintrag(titel, text, zustand, knoepfe) {
  const e = document.createElement('div');
  e.className = 'kz-eintrag';
  const led = document.createElement('span');
  led.className = 'reiter-led';
  led.dataset.zustand = zustand || 'aus';
  const kopf = document.createElement('b');
  kopf.textContent = titel;
  const rest = document.createElement('span');
  rest.className = 'note';
  rest.textContent = text || '';
  e.append(led, kopf, rest);
  for (const [wort, tun, hinweis] of knoepfe || []) {
    const k = document.createElement('button');
    k.type = 'button';
    k.textContent = wort;
    if (hinweis) k.title = hinweis;
    k.addEventListener('click', tun);
    e.append(k);
  }
  return e;
}
async function kzHolen(pfad, optionen) {
  const r = await fetch(pfad, { cache: 'no-store', ...(optionen || {}) });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(d.message || d.error || `HTTP ${r.status}`), { status: r.status, antwort: d });
  return d;
}
function kzSenden(pfad, daten) {
  return kzHolen(pfad, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(daten) });
}
function kzUhr() { return localDateTime(new Date().toISOString()); }
function kzFuellen(id, kinder) {
  const ziel = $(id);
  if (!ziel) return;
  ziel.replaceChildren(...kinder);
  blaetternNeu(ziel);
}

/* ---- AUFTRAG ---- */
async function jobBauen() {
  const knopf = $('job-bauen');
  const zweck = $('job-zweck').value.trim();
  const faelle = $('job-faelle').value.trim();
  if (!zweck || !faelle) { setText('job-meldung', 'Auftrag und mindestens ein Testfall gehören dazu.'); return; }
  knopf.disabled = true;
  setText('job-meldung', 'wird gebaut und geprüft …');
  const anfrage = { zweck, testfaelle: faelle, ziel: $('job-ziel').value || 'auto' };
  const name = $('job-name').value.trim();
  if (name) anfrage.name = name;
  if (document.body.dataset.modus === 'kern') {         // der Kern erwartet die Testfälle als Liste
    try { anfrage.testfaelle = jobFaelle(faelle); } catch (err) { setText('job-meldung', err.message); knopf.disabled = false; return; }
  }
  try {
    let d;
    try {
      d = await kzSenden('/v1/kaizen/job', anfrage);
    } catch (err) {
      if (err.status !== 409 || !await kizWzFrage('Überschreiben?', err.message)) throw err;
      d = await kzSenden('/v1/kaizen/job', { ...anfrage, ueberschreiben: true });
    }
    jobZeigen(d);
    setText('job-meldung', '');
  } catch (err) {
    setText('job-meldung', `nicht gebaut: ${err.message}`);
  } finally { knopf.disabled = false; }
}
function jobFaelle(text) {
  return text.split('\n').filter((z) => z.trim()).map((z) => {
    const [links, rechts] = z.split('=');
    if (rechts === undefined) throw new Error(`Testfall „${z.trim()}“: erwartet Eingaben = Ausgaben`);
    const zahlen = (s) => s.trim().split(/\s+/).filter(Boolean).map(Number);
    return { inputs: zahlen(links), expected: zahlen(rechts) };
  });
}
function jobZeigen(d) {
  const ok = d.ok === true;
  setText('job-stand', `${d.urteil || (ok ? 'PASS' : 'FAIL')} · ${kzUhr()}`);
  const aus = [kzEintrag(ok ? 'gebaut' : 'nicht gebaut', ok ? `${d.kiz_bytes} Byte KIZ · Weg: ${d.quelle || 'Folge'}${d.entwurf && d.entwurf.ausdruck ? ` · ${d.entwurf.ausdruck}` : ''}` : (d.fehler || ''), ok ? 'ok' : 'fehler')];
  for (const f of d.testfaelle || []) {
    aus.push(kzEintrag(`${(f.inputs || []).join(' ') || '(ohne Eingabe)'} = ${(f.expected || []).join(' ')}`,
      f.ok ? 'auf der VM erreicht' : `VM: ${f.fehler || (f.output || []).join(' ')}`, f.ok ? 'ok' : 'fehler'));
  }
  if (d.ziel) aus.push(kzEintrag(`Ziel ${d.ziel.name}`, `${d.ziel.sprache || ''}${d.ziel.abweichung ? ` · ${d.ziel.abweichung}` : ''}`, 'an'));
  if (d.rundreise) aus.push(kzEintrag(`Rundreise ${d.rundreise.verdict}`, d.rundreise.grund || `${(d.rundreise.faelle || []).length} Fälle im Ziel ausgeführt`, d.rundreise.verdict === 'PASS' ? 'ok' : 'aus'));
  for (const datei of d.dateien || []) {
    aus.push(kzEintrag(datei, '', 'aus', document.body.dataset.modus === 'programm' ? [['herunterladen', () => { location.href = `/v1/kaizen/jobdatei?name=${encodeURIComponent(datei)}`; }]] : []));
  }
  const a = d.anschluss;
  if (a) aus.push(kzEintrag('Modell', a.fehler || (a.angeschlossen ? `${a.modell || ''} · ${a.hinweis || ''}` : a.grund), a.angeschlossen && !a.fehler ? 'an' : 'aus'));
  kzFuellen('job-ergebnis', aus);
}

/* ---- PROGRAMME ---- */
async function ablageLaden() {
  if (document.body.dataset.modus !== 'programm') return;
  try {
    const d = await kzHolen('/v1/kaizen/ablage');
    setText('ablage-stand', `${d.programme.length} · Stand ${kzUhr()}`);
    $('ablage-stand').title = d.ordner;
    kzFuellen('ablage-liste', d.programme.length ? d.programme.map((p) => kzEintrag(p.name,
      p.fehler ? `nicht lesbar: ${p.fehler}` : `${p.befehle} Befehle · ${p.bytes} Byte · ${localDateTime(p.zeit)}`, p.fehler ? 'fehler' : 'ok',
      p.fehler ? [] : [['laden', () => { seiteZeigen('werkstatt'); kizAnfrage(p.programm.join(' ')); }],
        ['Datei', () => { location.href = `/v1/kaizen/datei?name=${encodeURIComponent(p.name)}.kiz`; }, 'als .kiz herunterladen']]))
      : [kzEintrag('Noch kein Programm gespeichert', 'in der Werkstatt: speichern <Name>')]);
  } catch (err) { setText('ablage-stand', `nicht geladen: ${err.message}`); }
}

/* ---- PRÜFEN & ZIELE ---- */
async function prueferLaden() {
  if (!kizProgramm.length) { kzFuellen('pruefer-liste', [kzEintrag('Noch kein Programm', 'in der Werkstatt bauen oder ein Beispiel laden')]); setText('pruefer-stand', ''); return; }
  try {
    const d = await kzSenden('/v1/kaizen/pruefen', { programm: kizProgramm });
    setText('pruefer-stand', `${d.ok === null ? 'nicht anwendbar' : d.ok ? 'ohne Befund' : 'Befunde'} · ${kzUhr()}`);
    kzFuellen('pruefer-liste', d.ok === null ? [kzEintrag('Prüfer', d.grund)]
      : (d.findings || []).map((f) => kzEintrag(f.check, `${f.detail || ''}${f.proved ? ' · bewiesen' : ''}`, f.ok ? 'ok' : 'fehler')));
  } catch (err) { setText('pruefer-stand', `nicht geprüft: ${err.message}`); }
}
async function zieleLaden() {
  if (!kizProgramm.length) { kzFuellen('ziele-liste', []); setText('ziele-stand', ''); return; }
  try {
    const d = await kzHolen(`/v1/kaizen/ziele?instructions=${encodeURIComponent(kizProgramm.join(' '))}`);
    const geht = d.ziele.filter((z) => z.geht).length;
    setText('ziele-stand', `${geht} von ${d.ziele.length} Zielen · ${kzUhr()}`);
    kzFuellen('ziele-liste', d.ziele.map((z) => kzEintrag(z.name, z.geht ? `${z.sprache || ''}${z.abweichung ? ` · ${z.abweichung}` : ''}` : (z.grund || 'nicht darstellbar'), z.geht ? 'ok' : 'aus',
      z.geht && z.art === 'sprache' ? [['zeigen', () => { seiteZeigen('werkstatt'); kizAnfrage(`nach ${z.name}`); }]] : [])));
  } catch (err) { setText('ziele-stand', `nicht geladen: ${err.message}`); }
}

/* ---- HILFE (aus den Quellen des Programms) ---- */
async function hilfeZeigen(teil) {
  seiteZeigen.hilfe = teil;
  document.querySelectorAll('#hilfe-wahl button').forEach((b) => b.classList.toggle('active', b.dataset.hilfe === teil));
  try {
    let eintraege;
    if (teil === 'isa' || teil === 'zielmatrix') {
      const r = await fetch(`/v1/kaizen/${teil}`);
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      eintraege = (await r.text()).split('\n').filter((z) => z.trim()).map((z) => {
        const e = document.createElement('div');
        e.className = 'kz-eintrag kz-textzeile';
        e.textContent = z;
        return e;
      });
    } else {
      const d = hilfeZeigen.daten || (hilfeZeigen.daten = await kzHolen('/v1/kaizen/hilfe'));
      eintraege = teil === 'werkstatt' ? d.werkstatt.map((z) => { const [k, ...r] = z.split(' -- '); return kzEintrag(k.trim(), r.join(' -- ').trim()); })
        : d[teil].map((k) => kzEintrag(teil === 'kommandozeile' ? `kaizen ${k.name}${k.aliase.length ? ` (auch ${k.aliase.join(', ')})` : ''}` : k.name, k.zweck));
      setText('hilfe-stand', `KAIZEN ${d.version}`);
    }
    kzFuellen('hilfe-text', eintraege);
  } catch (err) { kzFuellen('hilfe-text', [kzEintrag('nicht geladen', err.message, 'fehler')]); }
}

/* ---- Beenden ---- */
async function programmBeenden() {
  if (!await kizWzFrage('KAIZEN-IDE beenden?', 'Das Programm endet; gespeicherte Programme bleiben. Neu starten: kaizen ide')) return;
  try {
    await kzSenden('/v1/kaizen/beenden', {});
    setText('pw-kern', 'beendet — diese Seite kann geschlossen werden');
    document.body.dataset.beendet = '1';
  } catch (err) { setText('pw-kern', `nicht beendet: ${err.message}`); }
}

function seitenInit() {
  document.querySelectorAll('#kz-reiter button').forEach((b) => b.addEventListener('click', () => seiteZeigen(b.dataset.seite)));
  document.querySelectorAll('#hilfe-wahl button').forEach((b) => b.addEventListener('click', () => hilfeZeigen(b.dataset.hilfe)));
  $('job-bauen').addEventListener('click', jobBauen);
  $('kz-beenden').addEventListener('click', programmBeenden);
  let zeitgeber = null;
  window.addEventListener('resize', () => { clearTimeout(zeitgeber); zeitgeber = setTimeout(() => blaetternSichtbar(true), 120); });
  modusErmitteln().then((stand) => {
    const ziele = $('job-ziel');
    for (const z of [...((stand && stand.ziele) || []), 'exe-windows', 'exe-linux']) {
      const o = document.createElement('option');
      o.value = z; o.textContent = z;
      ziele.append(o);
    }
    const m = stand && stand.anschluesse && stand.anschluesse.modell;
    setText('job-anschluss', !stand ? 'Am ZENITH-Kern: der Auftrag läuft über den Entwurf des Kerns.'
      : m.angeschlossen ? `Modell (optional): ${m.modell} unter ${m.adresse}` : `Modell (optional): ${m.grund}`);
    let gemerkt = new URLSearchParams(location.search).get('seite') || '';
    if (!gemerkt) { try { gemerkt = localStorage.getItem('kaizenSeite') || ''; } catch (e) { gemerkt = ''; } }
    seiteZeigen('werkstatt');
    if (gemerkt) seiteZeigen(gemerkt);
  });
}
if (document.readyState === 'complete') seitenInit(); else document.addEventListener('DOMContentLoaded', seitenInit);
