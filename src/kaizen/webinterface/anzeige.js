// SPDX-License-Identifier: Apache-2.0
'use strict';
/* KAIZEN-IDE: Text- und Binäranzeige -- Syntax-Hervorhebung (Zerlegung rechnet das Programm, POST /v1/text/hervorhebung), Hex-Ansicht,
   Musterbild, Zielformat-Popup. Bis 25.11.2026 Teil des Studios (C701: eigenes Programm). */
/* 0.5.457: der Ladezustand hängt am Element, nicht an einer `let` auf Modulebene -- `activateView()` läuft beim Start
   weit oben in dieser Datei (Aufruf per ?view=vca oder gemerktem Reiter), bevor eine `let` hier unten existiert;
   der Zugriff warf einen ReferenceError, und das Panel blieb bei „Beispiele werden geladen …“ stehen. */
function hlEinstellungen(neu) {
  const standard = { nummern: true, spalten: 1, schrift: 12, schema: 'kraeftig' };
  let e = standard;
  try { e = { ...standard, ...JSON.parse(localStorage.getItem('kaizen.hervorhebung') || '{}') }; } catch (err) { e = standard; }
  if (neu) {
    e = { ...e, ...neu };
    try { localStorage.setItem('kaizen.hervorhebung', JSON.stringify(e)); } catch (err) { /* ohne Speicher gilt es nur jetzt */ }
  }
  return e;
}
function hlKernSprachen() {
  if (hlKernSprachen.zusage) return hlKernSprachen.zusage;
  const z = (async () => {
    try {
      const r = await fetch('/v1/text/hervorhebung');
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      const d = await r.json();
      const namen = new Set();
      for (const s of (d.sprachen || [])) { namen.add(String(s.name).toLowerCase()); for (const al of (s.aliase || [])) namen.add(String(al).toLowerCase()); }
      return { namen, maxBytes: Number(d.max_bytes) || 1048576 };
    } catch (err) { hlKernSprachen.zusage = null; return null; }   // beim nächsten Zeichnen neu versuchen
  })();
  hlKernSprachen.zusage = z;
  return z;
}
async function hlKernSpans(text, sprache) {
  const k = await hlKernSprachen();
  if (!k || !k.namen.has(String(sprache || '').toLowerCase())) return null;
  if (typeof TextEncoder === 'function' && new TextEncoder().encode(text).length > k.maxBytes) return null;
  try {
    const r = await fetch('/v1/text/hervorhebung', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text, sprache }) });
    if (!r.ok) return null;
    const d = await r.json();
    return d && /\.text\.hervorhebung\/1$/.test(String(d.schema)) && Array.isArray(d.spans) ? d : null;
  } catch (err) { return null; }
}
/* Spans -> je Zeile eine Liste [spalte, laenge, klasse]; ungültige Einträge entfallen */
function hlSpansJeZeile(spans) {
  const aus = [];
  for (const s of (Array.isArray(spans) ? spans : [])) {
    if (!Array.isArray(s) || s.length < 4 || !(s[0] >= 0) || !(s[1] >= 0) || !(s[2] > 0) || !/^[a-z]{2,12}$/.test(String(s[3]))) continue;
    (aus[s[0]] || (aus[s[0]] = [])).push([s[1], s[2], String(s[3])]);
  }
  return aus;
}
/* Eine Zeile als DOM-Knoten in `ziel` (nie als HTML-Text, CSP): Stücke mit Klasse in <span class="hl-klasse">, der Rest Klartext. Spalten sind
   Codepunkte; eine Zeile mit Zeichen außerhalb der Basisebene geht über Array.from. Überlappungen und Spans über das Zeilenende werden gekappt. */
function hlZeileZeichnen(ziel, zeile, spans) {
  const text = String(zeile == null ? '' : zeile);
  if (!spans || !spans.length) { if (text) ziel.append(text); return; }
  const punkte = /[\uD800-\uDBFF]/.test(text) ? Array.from(text) : null;
  const teil = (von, bis) => (punkte ? punkte.slice(von, bis).join('') : text.slice(von, bis));
  const laenge = punkte ? punkte.length : text.length;
  let pos = 0;
  for (const [spalte, len, klasse] of spans) {
    const von = Math.max(spalte, pos), bis = Math.min(spalte + len, laenge);
    if (bis <= von) continue;
    if (von > pos) ziel.append(teil(pos, von));
    const s = document.createElement('span');
    s.className = 'hl-' + klasse; s.textContent = teil(von, bis);
    ziel.append(s);
    pos = bis;
  }
  if (pos < laenge) ziel.append(teil(pos, laenge));
}
/* Hex-Editor-Ansicht: Versatz | 8 + 8 Byte hex | ASCII; das Byte unter der Maus und sein Zeichen leuchten zusammen. */
function hlHexZeile(ziel, zeile) {
  const m = /^([0-9A-F]{8})  (.{0,47}?)\s*  (.*)$/.exec(zeile);
  if (!m) { ziel.append(zeile); return; }
  const bytes = m[2].trim().split(' ').filter(Boolean);
  const box = document.createElement('span');
  box.className = 'hl-hexzeile';
  const versatz = document.createElement('span');
  versatz.className = 'hl-versatz'; versatz.textContent = m[1] + '  ';
  const hex = document.createElement('span');
  hex.className = 'hl-hexspalte';   // nicht 'hl-hex': das ist die Klasse der Hex-Zahlen
  const ascii = document.createElement('span');
  ascii.className = 'hl-ascii';
  bytes.forEach((b, i) => {
    const s = document.createElement('span');
    s.textContent = b; s.dataset.i = String(i);
    hex.append(s, i === 7 ? '  ' : ' ');
    const a = document.createElement('span');
    a.textContent = m[3][i] || ' '; a.dataset.i = String(i);
    ascii.append(a);
  });
  hex.append(' '.repeat(Math.max(0, (16 - bytes.length) * 3 + (bytes.length <= 8 ? 1 : 0))));
  const bits = document.createElement('span');
  bits.className = 'hl-bits';
  bytes.forEach((b, i) => {
    const s = document.createElement('span');
    s.textContent = hlBraille(parseInt(b, 16)); s.dataset.i = String(i);
    bits.append(s);
  });
  box.append(versatz, hex, ' ', ascii, ' '.repeat(Math.max(1, 17 - bytes.length)), bits);
  ziel.append(box);
}
function hlHexVerdrahten(pre) {
  if (pre.dataset.hexVerdrahtet) return;
  pre.dataset.hexVerdrahtet = '1';
  pre.addEventListener('mouseover', (e) => {
    const s = e.target;
    const zeile = s && s.closest && s.closest('.hl-hexzeile');
    for (const alt of pre.querySelectorAll('.hl-an')) alt.classList.remove('hl-an');
    if (!zeile || s.dataset.i == null) return;
    for (const passend of zeile.querySelectorAll(`[data-i="${s.dataset.i}"]`)) passend.classList.add('hl-an');
  });
}
/* Zeichnen: Zeilennummern je nach Einstellung, höchstens HL_ZEILEN hervorgehoben -- der Rest als Klartext. */
function hlZeichnen(pre, text, sprache) {
  const HL_ZEILEN = 12000;
  const HL_HEX_ZEILEN = 512;   // Hex-Ansicht: so viele Zeilen zugleich (rund 52 Elemente je Zeile)
  const e = hlEinstellungen();
  pre.hlFolge = (pre.hlFolge || 0) + 1;   // eine späte Antwort des Kerns darf eine neuere Zeichnung nicht überschreiben
  pre.replaceChildren();
  pre.className = pre.className.replace(/\bhl-spalten-\d\b/g, '').trim() + ` hl-spalten-${e.spalten}`;
  pre.classList.toggle('hl-mit-nummern', !!e.nummern);
  pre.classList.toggle('hl-schema-kraeftig', e.schema !== 'dezent');
  pre.classList.toggle('hl-schema-dezent', e.schema === 'dezent');
  pre.style.fontSize = `${e.schrift}px`;
  const zeilen = String(text || '').split('\n');
  const vorne = zeilen.slice(0, HL_ZEILEN).join('\n');
  const frag = document.createDocumentFragment();
  const breite = String(Math.min(zeilen.length, HL_ZEILEN)).length;
  if (sprache === 'binaer') {
    // 216000 bis 636000 DOM-Knoten und ließen den Browser 1 bis 2,5 s (bei langsamerem Rechner länger) stehen, dazu jede Mausbewegung
    // über die Zeilen. Jetzt HL_HEX_ZEILEN Zeilen, der Rest in gleich großen Teilen auf Knopfdruck.
    hlHexVerdrahten(pre);
    pre.append(frag);
    const mehr = document.createElement('button');
    mehr.type = 'button';
    mehr.className = 'hl-mehr';
    let gezeigt = 0;
    const weiter = () => {
      const bis = Math.min(zeilen.length, gezeigt + HL_HEX_ZEILEN);
      const teil = document.createDocumentFragment();
      for (const z of zeilen.slice(gezeigt, bis)) { hlHexZeile(teil, z); teil.append('\n'); }
      gezeigt = bis;
      pre.insertBefore(teil, mehr);
      if (gezeigt >= zeilen.length) { mehr.remove(); return; }
      mehr.textContent = `… ${(zeilen.length - gezeigt).toLocaleString('de-DE')} weitere Zeilen anzeigen (je ${HL_HEX_ZEILEN.toLocaleString('de-DE')}), ${gezeigt.toLocaleString('de-DE')} von ${zeilen.length.toLocaleString('de-DE')} gezeigt`;
    };
    mehr.addEventListener('click', weiter);
    pre.append(mehr);
    weiter();
    return;
  } else {
    const bauen = (jeZeile) => {
      const f = document.createDocumentFragment();
      let n = 1;
      const nr = () => {
        if (!e.nummern) return;
        const k = document.createElement('span');
        k.className = 'hl-nr'; k.textContent = String(n).padStart(breite, ' ') + ' ';
        f.append(k);
        n += 1;
      };
      nr();
      vorne.split('\n').forEach((zeile, i) => {
        if (i > 0) { f.append('\n'); nr(); }
        hlZeileZeichnen(f, zeile, jeZeile ? jeZeile[i] : null);
      });
      return f;
    };
    frag.append(bauen(null));
    const rest = zeilen.length > HL_ZEILEN
      ? `\n… ${(zeilen.length - HL_ZEILEN).toLocaleString('de-DE')} weitere Zeilen ohne Hervorhebung:\n${zeilen.slice(HL_ZEILEN).join('\n')}` : '';
    if (rest) frag.append(rest);
    pre.append(frag);
    if (!sprache || sprache === 'text') return;
    const folge = pre.hlFolge;
    hlKernSpans(vorne, sprache).then((d) => {
      if (!d || folge !== pre.hlFolge) return;   // Ausfall oder inzwischen neu gezeichnet: Klartext bleibt
      const neuFrag = bauen(hlSpansJeZeile(d.spans));
      if (rest) neuFrag.append(rest);
      pre.replaceChildren(neuFrag);
      pre.dataset.hervorhebung = `${d.sprache}`;
    });
    return;
  }
}
function hlBraille(byte) {
  const punkte = [0x01, 0x08, 0x02, 0x10, 0x04, 0x20, 0x40, 0x80];
  let code = 0;
  for (let k = 0; k < 8; k++) if (byte & (0x80 >> k)) code |= punkte[k];
  return String.fromCharCode(0x2800 + code);
}
/* Die Bytes zurück aus der Hex/ASCII-Ansicht -- dieselbe Quelle wie die Anzeige. */
function hlBytesAusHex(text) {
  const aus = [];
  for (const zeile of String(text || '').split('\n')) {
    const m = /^[0-9A-F]{8}  (.{0,47}?)\s*  /.exec(zeile);
    if (!m) continue;
    for (const b of m[1].trim().split(' ')) if (b) aus.push(parseInt(b, 16));
  }
  return new Uint8Array(aus);
}
function hlFarbe(css) {
  const c = document.createElement('canvas');
  c.width = 1; c.height = 1;
  const g = c.getContext('2d');
  g.fillStyle = css; g.fillRect(0, 0, 1, 1);
  return g.getImageData(0, 0, 1, 1).data;
}
/* Musterbild: alle Bits als Bild, ein Bit je Pixel; Breite in Byte je Zeile und Zoom wählbar. */
function musterZeichnen() {
  const daten = musterZeichnen.daten || new Uint8Array(0);
  const breite = Number(($('muster-breite') || {}).value || 64);
  const zoom = Number(($('muster-zoom') || {}).value || 2);
  const cv = $('muster-bild');
  if (!cv) return;
  const zeilen = Math.max(1, Math.ceil(daten.length / breite));
  const hoch = Math.min(zeilen, Math.floor(16000 / zoom));
  cv.width = breite * 8 * zoom;
  cv.height = hoch * zoom;
  const g = cv.getContext('2d');
  const stil = getComputedStyle(document.body);
  const an = hlFarbe(stil.getPropertyValue('--accent').trim() || 'cyan');
  const aus = hlFarbe(stil.getPropertyValue('--bg').trim() || 'black');
  const bild = g.createImageData(breite * 8, hoch);
  for (let z = 0; z < hoch; z++) {
    for (let s = 0; s < breite; s++) {
      const i = z * breite + s;
      const byte = i < daten.length ? daten[i] : 0;
      for (let k = 0; k < 8; k++) {
        const farbe = (i < daten.length && (byte & (0x80 >> k))) ? an : aus;
        const p = (z * breite * 8 + s * 8 + k) * 4;
        bild.data[p] = farbe[0]; bild.data[p + 1] = farbe[1]; bild.data[p + 2] = farbe[2]; bild.data[p + 3] = 255;
      }
    }
  }
  const zwischen = document.createElement('canvas');
  zwischen.width = breite * 8; zwischen.height = hoch;
  zwischen.getContext('2d').putImageData(bild, 0, 0);
  g.imageSmoothingEnabled = false;
  g.drawImage(zwischen, 0, 0, cv.width, cv.height);
  setText('muster-info', `${daten.length.toLocaleString('de-DE')} Byte · ${breite} Byte (${breite * 8} Bit) je Zeile · `
    + `${zeilen.toLocaleString('de-DE')} Zeilen${hoch < zeilen ? ` (gezeigt ${hoch.toLocaleString('de-DE')})` : ''} · Zoom ${zoom}`);
}
function musterZeigen(daten, titel) {
  const box = $('muster-dialog');
  if (!box) return;
  if (!box.dataset.verdrahtet) {
    box.dataset.verdrahtet = '1';
    $('muster-schliessen').addEventListener('click', () => zxModalHide(box));
    box.addEventListener('click', (e) => { if (e.target === box) zxModalHide(box); });
    for (const id of ['muster-breite', 'muster-zoom']) $(id).addEventListener('change', musterZeichnen);
  }
  musterZeichnen.daten = daten;
  $('muster-titel').textContent = `MUSTERBILD · ${titel}`;
  zxModalShow(box);
  musterZeichnen();
}
function zielformatVerdrahten() {
  const box = $('zielformat-dialog');
  if (!box || box.dataset.verdrahtet) return box;
  box.dataset.verdrahtet = '1';
  $('zielformat-schliessen').addEventListener('click', () => zxModalHide(box));
  box.addEventListener('click', (e) => { if (e.target === box) zxModalHide(box); });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !box.hidden) zxModalHide(box); });
  // Einstellungen der Hervorhebung -- gemerkt im Browser, gelten sofort
  const e = hlEinstellungen();
  $('zielformat-nummern').checked = !!e.nummern;
  $('zielformat-spalten').value = String(e.spalten);
  $('zielformat-schrift').value = String(e.schrift);
  $('zielformat-schema').value = e.schema || 'kraeftig';
  const neuZeichnen = () => {
    const a = zielformatLaden.aktuell;
    if (a) hlZeichnen($('zielformat-inhalt'), a.d.inhalt || '', a.d.art === 'binaer' ? 'binaer' : a.d.sprache);
  };
  $('zielformat-nummern').addEventListener('change', (ev) => { hlEinstellungen({ nummern: ev.target.checked }); neuZeichnen(); });
  $('zielformat-spalten').addEventListener('change', (ev) => { hlEinstellungen({ spalten: Number(ev.target.value) }); neuZeichnen(); });
  $('zielformat-schrift').addEventListener('change', (ev) => { hlEinstellungen({ schrift: Number(ev.target.value) }); neuZeichnen(); });
  $('zielformat-schema').addEventListener('change', (ev) => { hlEinstellungen({ schema: ev.target.value }); neuZeichnen(); });
  $('zielformat-muster').addEventListener('click', () => {
    const a = zielformatLaden.aktuell;
    if (a) musterZeigen(hlBytesAusHex(a.d.inhalt), `${a.b.titel} · ${a.d.format}`);
  });
  $('zielformat-kopieren').addEventListener('click', () => {
    const text = $('zielformat-inhalt').textContent || '';
    if (navigator.clipboard) navigator.clipboard.writeText(text).catch(() => {});
  });
  return box;
}
async function zielformatLauf(start, anfrage, url, beispiel) {
  const info = $('zielformat-info');
  const abbrechen = $('zielformat-abbrechen');
  const beginn = Date.now();
  const grenzeS = Number(start.zeitgrenze_s) > 0 ? Number(start.zeitgrenze_s) : 300;
  const uhr = (t) => new Date(t).toLocaleTimeString('de-DE', { timeZone: 'Europe/Berlin' });
  if (abbrechen) {
    abbrechen.hidden = false;
    abbrechen.disabled = false;
    abbrechen.onclick = async () => {
      abbrechen.disabled = true;
      try {
        await fetch('/v1/kaizen/exe-abbrechen', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ beispiel }) });
      } catch (err) { /* der Lauf endet spätestens an der Zeitgrenze des Kerns */ }
    };
  }
  try {
    for (;;) {
      const box = $('zielformat-dialog');
      if (anfrage !== zielformatLaden.folge || (box && box.hidden)) return null;
      const dauerS = Math.round((Date.now() - beginn) / 1000);
      if (dauerS > grenzeS + 30) { info.textContent = `EXE-Bau: nach ${dauerS} s kein Ende gemeldet (Zeitgrenze ${grenzeS} s) -- Abfrage beendet`; return null; }
      let job = null;
      try {
        const jr = await fetch(start.stand_url || `/v1/udisco/jobs?id=${encodeURIComponent(start.job_id)}`);
        job = jr.ok ? await jr.json() : null;
      } catch (err) { job = null; }
      if (anfrage !== zielformatLaden.folge) return null;
      const probe = uhr(Date.now());
      if (!job || typeof job !== 'object') {
        info.textContent = `EXE-Bau: Abfrage des Laufs fehlgeschlagen · Probe ${probe} · wird wiederholt`;
      } else if (job.state === 'RUNNING') {
        info.textContent = `EXE wird gebaut (Lauf ${String(job.job_id || '').slice(0, 8)}) · seit ${uhr(Date.parse(job.started_utc) || beginn)} · ${dauerS} s von höchstens ${grenzeS} s · Probe ${probe}`;
      } else if (job.state === 'FAILED') {
        info.textContent = `EXE-Bau fehlgeschlagen: ${job.error || 'ohne Angabe'} · ${probe}`;
        return null;
      } else if (job.state === 'DONE') {
        if (job.result && job.result.abgebrochen) { info.textContent = `EXE-Bau abgebrochen · ${probe}`; return null; }
        const r2 = await fetch(url);
        return { r: r2, d: await r2.json() };
      } else {
        info.textContent = `EXE-Bau: unbekannter Zustand ${job.state || 'ohne Angabe'} · ${probe}`;
        return null;
      }
      await new Promise((fertig) => setTimeout(fertig, 1000));
    }
  } finally {
    if (abbrechen && anfrage === zielformatLaden.folge) { abbrechen.hidden = true; abbrechen.onclick = null; }
  }
}
async function zielformatLaden(b, format) {
  const anfrage = (zielformatLaden.folge || 0) + 1;
  zielformatLaden.folge = anfrage;
  zielformatLaden.aktuell = null;
  for (const id of ['zielformat-muster']) { const k = $(id); if (k) k.hidden = true; }
  const info = $('zielformat-info');
  const inhalt = $('zielformat-inhalt');
  for (const k of document.querySelectorAll('#zielformat-wahl button')) k.classList.toggle('active', k.dataset.format === format);
  info.textContent = 'wird übersetzt ...';
  inhalt.textContent = '';
  const knopf = $('zielformat-abbrechen');
  if (knopf) { knopf.hidden = true; knopf.onclick = null; }
  const kontrolle = new AbortController();
  const frist = setTimeout(() => kontrolle.abort(), 30000);
  try {
    const url = `/v1/kaizen/zielformat?beispiel=${encodeURIComponent(b.name)}&format=${encodeURIComponent(format)}`;
    let r = await fetch(url, { signal: kontrolle.signal });
    let d = await r.json();
    clearTimeout(frist);
    if (anfrage !== zielformatLaden.folge) return;
    if (r.status === 202 && d && d.laeuft && d.job_id) {
      const fertig = await zielformatLauf(d, anfrage, url, b.name);
      if (!fertig || anfrage !== zielformatLaden.folge) return;
      ({ r, d } = fertig);
    }
    if (!r.ok) { info.textContent = `nicht übersetzt: ${d.detail || d.message || d.error || r.status}`; return; }
    const groesse = d.art === 'binaer'
      ? `${(d.bytes || 0).toLocaleString('de-DE')} Byte binär${d.binaerformat ? ' · ' + d.binaerformat : ''}${d.hinweis ? '' : ' -- als Hex/ASCII angezeigt, nicht ausgeführt'}`
      : `${(d.inhalt || '').split('\n').length.toLocaleString('de-DE')} Zeilen · ${d.sprache}`;
    info.textContent = `${d.format} · ${groesse}` + (d.hinweis ? ` · ${d.hinweis}` : '');
    inhalt.classList.toggle('zf-binaer', d.art === 'binaer');
    zielformatLaden.aktuell = { b, d };
    hlZeichnen(inhalt, d.inhalt || '', d.art === 'binaer' ? 'binaer' : d.sprache);
    for (const id of ['zielformat-muster']) { const k = $(id); if (k) k.hidden = d.art !== 'binaer'; }
  } catch (err) {
    if (anfrage !== zielformatLaden.folge) return;
    info.textContent = err && err.name === 'AbortError' ? 'nicht übersetzt: keine Antwort innerhalb von 30 s' : `nicht übersetzt: ${err.message}`;
  } finally { clearTimeout(frist); }
}
function zielformatZeigen(b, start) {
  const box = zielformatVerdrahten();
  if (!box) return;
  $('zielformat-titel').textContent = `ZIELFORMAT · ${b.titel}`;
  const wahl = $('zielformat-wahl');
  wahl.replaceChildren(...(b.zielformate || []).map((f) => {
    const k = document.createElement('button');
    k.type = 'button'; k.dataset.format = f; k.textContent = f;
    k.addEventListener('click', () => zielformatLaden(b, f));
    return k;
  }));
  wahl.hidden = (b.zielformate || []).length < 2;
  zxModalShow(box);
  const erstes = start || (b.zielformate || []).find((f) => f !== 'Quelltext') || (b.zielformate || [])[0];
  if (erstes) zielformatLaden(b, erstes);
}
