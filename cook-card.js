/* v0.96 Kochmodus «Rezeptkarte»
   Aufbau: kompakter Kopf (Schliessen, Rezeptname, Mehr) → «2 von 8» + Fortschritt → eine Rezeptkarte
   (Schritttitel, Anleitung, «Für diesen Schritt», Timer) → «Alle Zutaten» → «Danach: …» → feste Navigation.
   Farben nur aus den Savora-Tokens (hell und dunkel), keine eigene Farbwelt. Bestehende Logik bleibt:
   cookSteps, stepIngredientMatch, Timer (state.timers, startTimer, tickTimer), Haken (checkedSetFor),
   Kochfortschritt (saveCookProgress), Abschluss (cook-complete). Keine Vorlesefunktion. */

const COOK_SEGMENT_MAX = 12;
if (typeof ICONS === 'object') {   // Pfeile wie in der Vorlage (Weiter →, Zurück ←)
  if (!ICONS.arrowRight) ICONS.arrowRight = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12h14M13 6l6 6-6 6"/></svg>`;
  if (!ICONS.arrowLeft) ICONS.arrowLeft = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M19 12H5M11 6l-6 6 6 6"/></svg>`;
}   // ab mehr Schritten: durchgehender Balken statt winziger Segmente

/* ---------- Helfer ---------- */
// Wie stepDisplayParts («Titel: Satz»), aber der Satz darf mit einer Zahl beginnen («Teig kneten: 5–7 Minuten kneten.»).
// Nur, wenn der Teil vor dem Doppelpunkt als Titel taugt (rcTitleCandidate) und danach ein ganzer Satz folgt.
function cookTitleFromText(text) {
  const m = /^([^:\n]{2,40}):\s+(\d[\s\S]*)$/.exec(String(text || '').trim());
  if (!m || typeof rcTitleCandidate !== 'function' || !rcTitleCandidate(m[1].trim()) || m[2].trim().split(/\s+/).length < 3) return null;
  return { title: m[1].trim(), text: m[2].trim() };
}
// Schritttitel aus vorhandenen Daten (Abschnitt oder «Titel: Satz»), sonst «Schritt n». Nichts erfinden.
function cookStepTitle(step, n) { return step && step._section ? step._section : `Schritt ${n + 1}`; }

// Absätze nur an echten Zeilenumbrüchen trennen; Text bleibt unverändert (keine eingefügten Mengen)
function cookTextHtml(text) {
  const parts = String(text || '').split(/\n\s*\n|\n/).map(s => s.trim()).filter(Boolean);
  return parts.map(p => `<p>${escapeHtml(p)}</p>`).join('');
}

// Zutat: Name und Zusatz trennen. Nur eindeutige Fälle: Klammer am Ende oder erster Teil vor einem Komma.
function cookIngParts(name) {
  const s = String(name || '').trim();
  let m = /^(.+?)\s*\(([^()]+)\)\s*$/.exec(s);
  if (m && m[1].trim()) return { main: m[1].trim(), note: m[2].trim() };
  m = /^([^,]{2,}),\s*(.+)$/.exec(s);
  if (m) return { main: m[1].trim(), note: m[2].trim() };
  return { main: s, note: '' };
}
function cookUpperFirst(s) { s = String(s || ''); return s ? s.charAt(0).toLocaleUpperCase('de-CH') + s.slice(1) : s; }

// In wie vielen Schritten kommt eine Zutat vor? (für «insgesamt», damit die Gesamtmenge nicht als Teilmenge erscheint)
function cookIngStepCounts(r, steps) {
  const counts = new Map();
  steps.forEach(s => {
    if (s._sourceIndex === undefined) return;
    stepIngredientMatch(r, s).items.forEach(i => counts.set(i._index, (counts.get(i._index) || 0) + 1));
  });
  return counts;
}

function cookIngRowHtml(r, i, factor, checked, multi) {
  const parts = cookIngParts(i.name);
  const amt = scaledAmountLine(i, factor);
  const on = checked.has(i._index);
  const label = `${i.name}${amt ? ', ' + amt : ''}${multi ? ', Menge für alle Schritte' : ''}`;
  return `<li class="cv3-ing"><button type="button" class="cv3-ing-btn ${on ? 'is-checked' : ''}" data-action="toggle-ingredient-check" data-id="${escapeAttr(r.id)}" data-idx="${i._index}" role="checkbox" aria-checked="${on}" aria-label="${escapeAttr(label)}">
      <span class="cv3-box" aria-hidden="true">${ICONS.check}</span>
      <span class="cv3-ing-main"><span class="cv3-ing-name">${escapeHtml(parts.main)}</span></span>
      ${amt ? `<span class="cv3-ing-amt">${escapeHtml(amt)}${multi ? '<span class="cv3-ing-total">insgesamt</span>' : ''}</span>` : ''}
      ${parts.note ? `<span class="cv3-ing-note">${escapeHtml(cookUpperFirst(parts.note))}</span>` : ''}
    </button></li>`;
}

/* ---------- Timer im Schritt: Bereit, Läuft, Pausiert, Abgelaufen ---------- */
function cookTimerState(t) { return !t ? 'idle' : t.done ? 'done' : t.running ? 'running' : 'paused'; }
function cookDurationWords(sec) {
  sec = Math.max(0, Math.round(sec || 0));
  const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
  const parts = [];
  if (h) parts.push(h === 1 ? '1 Stunde' : `${h} Stunden`);
  if (m) parts.push(m === 1 ? '1 Minute' : `${m} Minuten`);
  if (s || !parts.length) parts.push(s === 1 ? '1 Sekunde' : `${s} Sekunden`);
  return parts.join(' ');
}
function cookTimerRowHtml(id, seconds, name) {
  const t = state.timers[id];
  const st = cookTimerState(t);
  const nm = escapeHtml(name);
  const clock = `<span class="cv3-timer-icon" aria-hidden="true">${ICONS.clock}</span>`;
  let main, actions;
  if (st === 'idle') {
    main = `<span class="cv3-timer-dur">${escapeHtml(cookDurationWords(seconds))}</span>`;
    actions = `<button type="button" class="cv3-tbtn" data-action="toggle-timer" data-timer-id="${escapeAttr(id)}" data-seconds="${seconds}" aria-label="Timer ${escapeAttr(cookDurationWords(seconds))} starten">Starten</button>`;
  } else if (st === 'done') {
    main = `<span class="cv3-timer-name">${nm}</span><span class="cv3-timer-done">Zeit abgelaufen</span>`;
    actions = `<button type="button" class="cv3-tbtn" data-action="cook-timer-ack" data-timer-id="${escapeAttr(id)}" aria-label="Timer ${escapeAttr(name)} beenden">OK</button>`;
  } else {
    // pausiert: der Zustand steht vorne (der Name steht im Knopf-Namen und als Schritttitel über der Zeile)
    main = `<span class="cv3-timer-name">${st === 'paused' ? '<span class="cv3-timer-paused">Pausiert</span>' : nm}</span><b class="cv3-timer-left" data-timer-label="${escapeAttr(id)}">${fmtClock(t.remaining)}</b>`;
    actions = (st === 'running'
      ? `<button type="button" class="cv3-tbtn" data-action="cook-timer-pause" data-timer-id="${escapeAttr(id)}" aria-label="Timer ${escapeAttr(name)} pausieren">Pause</button>`
      : `<button type="button" class="cv3-tbtn" data-action="cook-timer-resume" data-timer-id="${escapeAttr(id)}" aria-label="Timer ${escapeAttr(name)} fortsetzen">Fortsetzen</button>`)
      + `<button type="button" class="cv3-tbtn cv3-tbtn--plus" data-action="timer-plus" data-timer="${escapeAttr(id)}" aria-label="Eine Minute dazugeben">+1 Min.</button>`;
  }
  return `<div class="cv3-timer" data-cook-timer="${escapeAttr(id)}" data-seconds="${seconds}" data-name="${escapeAttr(name)}" data-state="${st}">${clock}<span class="cv3-timer-main">${main}</span><span class="cv3-timer-actions">${actions}</span></div>`;
}
function cookStepTimersHtml(step, idx, title) {
  const segs = (typeof parseStepSegments === 'function' ? parseStepSegments(String(step.text || '')) : []).filter(s => s.type === 'timer' && s.seconds > 0);
  if (!segs.length) return '';
  return `<div class="cv3-timers">${segs.map((seg, n) => cookTimerRowHtml(`${state.activeRecipeId}-${idx}-${seg.key}`, seg.seconds, segs.length > 1 ? `${title} (${n + 1})` : title)).join('')}</div>`;
}
// Zustandswechsel (Start, Pause, Ablauf) ohne ganzes Neuzeichnen: nur die Zeile ersetzen
function cookRefreshTimerRows(id) {
  document.querySelectorAll(`.cv3-timer[data-cook-timer="${cssAttr(id)}"]`).forEach(row => {
    const now = cookTimerState(state.timers[id]);
    if (row.dataset.state === now) return;
    const hadFocus = row.contains(document.activeElement);
    const tmp = document.createElement('div');
    tmp.innerHTML = cookTimerRowHtml(id, parseInt(row.dataset.seconds, 10) || 0, row.dataset.name || '');
    const fresh = tmp.firstElementChild;
    row.replaceWith(fresh);
    fresh.querySelectorAll('[data-action]').forEach(b => b.addEventListener('click', onAction));
    if (hadFocus) { const b = fresh.querySelector('button'); if (b) try { b.focus({ preventScroll: true }); } catch (e) {} }
  });
}
function cookTimerPause(id) {
  const t = state.timers[id];
  if (!t || !t.running) return;
  if (t.endTime <= Date.now()) { tickTimer(id); return; }   // eigentlich schon abgelaufen (gedrosselter Hintergrund): Ablauf statt Pause
  t.remaining = Math.max(0, Math.round((t.endTime - Date.now()) / 1000));
  t.running = false;
  if (t.intervalId) clearInterval(t.intervalId);
  t.intervalId = null;
  SavoraNative.cancelTimer(id);   // pausiert: keine Mitteilung bei gesperrtem Telefon
  SavoraNative.haptic('light');
  updateTimerChipDOM(id);
  refreshCookTimerBar();
  setTimeout(saveCookProgress, 0);
}

/* ---------- Andere laufende Timer (anderer Schritt) oberhalb der Navigation ---------- */
function cookOtherTimers(r, idx) { return cookTimerEntries(r).filter(e => e.step !== idx); }
function cookOtherTimersHtml(r, idx) {
  const items = cookOtherTimers(r, idx);
  if (!items.length) return '';
  const steps = cookSteps(r);
  if (items.length === 1) {
    const { id, step, t } = items[0];
    const st = cookTimerState(t);
    const name = cookStepTitle(steps[step], step);
    return `<button type="button" class="cv3-otimer ${st === 'done' ? 'is-done' : ''}" data-action="cook-goto-timer" data-idx="${step}" aria-label="${escapeAttr(`Timer ${name}, ${st === 'done' ? 'Zeit abgelaufen' : st === 'paused' ? 'pausiert' : 'läuft'}, zum Schritt ${step + 1}`)}">
        <span class="cv3-timer-icon" aria-hidden="true">${ICONS.clock}</span><span class="cv3-otimer-name">${escapeHtml(name)}</span>
        ${st === 'done' ? '<span class="cv3-timer-done">Zeit abgelaufen</span>' : `<b class="cv3-timer-left" data-timer-label="${escapeAttr(id)}">${fmtClock(t.remaining)}</b>`}
        <span class="cv3-chev" aria-hidden="true">${ICONS.chevronRight}</span></button>`;
  }
  const rank = e => e.t.done ? 0 : e.t.running ? 1 : 2;   // abgelaufen, dann laufend, dann pausiert
  const next = items.slice().sort((a, b) => rank(a) - rank(b) || a.t.remaining - b.t.remaining)[0];
  return `<button type="button" class="cv3-otimer" data-action="cook-sheet" data-sheet="timers" aria-haspopup="dialog" aria-label="${escapeAttr(`${items.length} weitere Timer anzeigen`)}">
      <span class="cv3-timer-icon" aria-hidden="true">${ICONS.clock}</span><span class="cv3-otimer-name">Timer (${items.length})</span>
      ${next.t.done ? '<span class="cv3-timer-done">Zeit abgelaufen</span>' : `<b class="cv3-timer-left" data-timer-label="${escapeAttr(next.id)}">${fmtClock(next.t.remaining)}</b>`}
      <span class="cv3-chev" aria-hidden="true">${ICONS.chevronRight}</span></button>`;
}

/* ---------- Fortschritt ---------- */
function cookProgressHtml(idx, total) {
  const label = `Schritt ${idx + 1} von ${total}`;
  if (total > COOK_SEGMENT_MAX) {
    return `<div class="cv3-bar cv3-bar--line" role="progressbar" aria-label="Fortschritt" aria-valuemin="1" aria-valuemax="${total}" aria-valuenow="${idx + 1}" aria-valuetext="${label}"><span style="width:${Math.round(((idx + 1) / total) * 100)}%"></span></div>`;
  }
  return `<div class="cv3-bar" role="progressbar" aria-label="Fortschritt" aria-valuemin="1" aria-valuemax="${total}" aria-valuenow="${idx + 1}" aria-valuetext="${label}">${Array.from({ length: total }, (_, n) => `<span class="${n < idx ? 'is-done' : n === idx ? 'is-current' : ''}"></span>`).join('')}</div>`;
}

/* ---------- Fenster (Sheets): Alle Schritte, Alle Zutaten, Timer, Mehr ---------- */
function cookSheetHtml(r, steps, idx) {
  const html = cookSheetInner(r, steps, idx);
  // Fenster liegen über dem Kochmodus (gleiche Grundebene wie Modale): wie «Zutaten anpassen» eine Ebene höher
  return html.replace('class="modal-backdrop"', 'class="modal-backdrop modal-backdrop--top cv3-sheet"');
}
function cookSheetInner(r, steps, idx) {
  const m = state.modal;
  if (!m || m.type !== 'cook-sheet') return '';
  const checked = checkedSetFor(r.id);
  const factor = servingsFactor(r, currentServings(r));
  if (m.sheet === 'steps') {
    return sheet('cookStepsTitle', 'Alle Schritte', `<ol class="cv3-steplist">${steps.map((s, n) => `<li>
        <button type="button" class="cv3-steplist-btn ${n === idx ? 'is-current' : ''}" data-action="cook-sheet-goto" data-idx="${n}" ${n === idx ? 'aria-current="step"' : ''}>
          <span class="cv3-steplist-no" aria-hidden="true">${n + 1}</span>
          <span class="cv3-steplist-text"><span class="cv3-steplist-title">${escapeHtml(cookStepTitle(s, n))}${n === idx ? ' <span class="cv3-steplist-now">Aktuell</span>' : ''}</span><span class="cv3-steplist-sub">${escapeHtml(String(s.text || ''))}</span></span>
        </button></li>`).join('')}</ol>`);
  }
  if (m.sheet === 'ings') {
    const step = steps[idx];
    const here = new Set(step && step._sourceIndex !== undefined ? stepIngredientMatch(r, step).items.map(i => i._index) : []);
    const groups = getIngredientGroups(r);
    const titles = hasNamedGroups(r);
    const body = groups.map(g => `${titles && g.title ? `<h3 class="cv3-sheet-group">${escapeHtml(g.title)}</h3>` : ''}<ul class="cv3-ings">${g.ingredients.filter(i => String(i.name || '').trim()).map(i => {
      const row = cookIngRowHtml(r, i, factor, checked, false);
      return here.has(i._index) ? row.replace('class="cv3-ing"', 'class="cv3-ing is-here"').replace('<span class="cv3-ing-name">', '<span class="cv3-ing-here">In diesem Schritt</span><span class="cv3-ing-name">') : row;
    }).join('')}</ul>`).join('');
    return sheet('cookIngsTitle', 'Alle Zutaten', body || '<p class="hint-line">Für dieses Rezept sind keine Zutaten erfasst.</p>');
  }
  if (m.sheet === 'timers') {
    const items = cookOtherTimers(r, idx);
    return sheet('cookTimersTitle', 'Timer', items.length ? `<div class="cv3-timers cv3-timers--sheet">${items.map(({ id, step, t }) => `<div class="cv3-timer-sheetrow">${cookTimerRowHtml(id, t.total || 0, cookStepTitle(steps[step], step))}<button type="button" class="text-btn cv3-gostep" data-action="cook-sheet-goto" data-idx="${step}">Zu Schritt ${step + 1}</button></div>`).join('')}</div>` : '<p class="hint-line">Keine weiteren Timer.</p>');
  }
  if (m.sheet === 'menu') {
    const step = steps[idx];
    const scale = state.cookScale || 0;
    const wl = state.wakeLock ? 'Bildschirm bleibt beim Kochen an.' : (state.wakeLockUnsupported ? 'Dein Gerät kann den Bildschirm hier nicht anlassen.' : '');
    const links = typeof cookLinkTargets === 'function' ? cookLinkTargets(r.id) : [];
    return sheet('cookMenuTitle', 'Optionen', `<div class="cv3-menu">
        <fieldset class="cv3-scale"><legend class="cv3-menu-label">Schriftgrösse</legend><div class="cv3-seg">${['Normal', 'Gross', 'Sehr gross'].map((l, n) => `<button type="button" class="cv3-seg-btn ${n === scale ? 'is-on' : ''}" data-action="cook-font-set" data-scale="${n}" aria-pressed="${n === scale}">${l}</button>`).join('')}</div></fieldset>
        <div class="menu-list">
          ${step && step._sourceIndex !== undefined ? `<button type="button" class="menu-item" data-action="cook-edit-step-ings" data-idx="${step._sourceIndex}">${ICONS.edit}<span>Zutaten für diesen Schritt anpassen</span></button>` : ''}
          ${links && links.length && typeof cookLinksButtonHtml === 'function' ? `<button type="button" class="menu-item" data-action="cook-links" data-id="${escapeAttr(r.id)}">${ICONS.link}<span>Passt dazu (${links.length})</span></button>` : ''}
          ${typeof cookVoiceSupported === 'function' && cookVoiceSupported() ? `<button type="button" class="menu-item" data-action="cook-voice-control" aria-pressed="${!!state.cookVoiceControl}">${ICONS.mic || ''}<span>Sprachsteuerung ${state.cookVoiceControl ? 'aus' : 'ein'}<span class="menu-item-hint">«weiter», «zurück», «Timer»</span></span></button>` : ''}
        </div>
        ${wl ? `<p class="cv3-menu-note">${escapeHtml(wl)}</p>` : ''}
      </div>`);
  }
  return '';
}

/* ---------- Abschluss und Vorbereitung (gleiche Karte, gleiche Farben) ---------- */
function cookShellHtml(r, inner, nav, extraCls) {
  return `<div class="cookmode-overlay cv3 ${extraCls || ''} cook-scale-${state.cookScale || 0}" role="main" aria-label="Kochmodus">
    <div class="cv3-head">
      <button type="button" class="cv3-icon" data-action="exit-cook" aria-label="Kochmodus schliessen">${ICONS.x}</button>
      <h1 class="cv3-title">${escapeHtml(r.title || 'Rezept')}</h1>
      <span class="cv3-icon-spacer" aria-hidden="true"></span>
    </div>
    <div class="cookmode-body cv3-scroll">${inner}</div>
    <div class="cv3-foot"><div class="cv3-nav">${nav}</div></div>
  </div>`;
}
function cookFinishHtml(r) {
  return cookShellHtml(r, `<section class="cv3-card cv3-finish">
      <h2 class="cv3-step-title">Guten Appetit.</h2>
      <p class="cv3-finish-line">${escapeHtml(r.title || 'Rezept')} ist fertig.</p>
      ${r.lastCookedAt ? `<p class="cv3-finish-last">Zuletzt gekocht am ${escapeHtml(new Date(r.lastCookedAt).toLocaleDateString('de-CH', { day: 'numeric', month: 'long', year: 'numeric' }))}</p>` : ''}
      <div class="field cook-note-field"><label for="cookRunNote">Notiz zu diesem Kochdurchgang (optional)</label>
        <textarea id="cookRunNote" rows="3" placeholder="z.B. 15 Minuten länger backen"></textarea></div>
    </section>`,
    `<button type="button" class="cv3-btn cv3-btn--ghost cv3-btn--wide" data-action="exit-cook">Später</button>
     <button type="button" class="cv3-btn cv3-btn--primary" data-action="cook-complete" data-id="${escapeAttr(r.id)}">Als gekocht speichern</button>`, 'cv3--finish');
}
function cookMiseHtml(r) {
  const set = (state.cookMiseChecked && state.cookMiseChecked[r.id]) || new Set();
  const factor = servingsFactor(r, currentServings(r));
  const ings = realIngredients(r);
  const rows = ings.map(i => {
    const idx = r.ingredients.indexOf(i);
    const parts = cookIngParts(i.name);
    const amt = scaledAmountLine(i, factor);
    const on = set.has(idx);
    return `<li class="cv3-ing"><button type="button" class="cv3-ing-btn ${on ? 'is-checked' : ''}" data-action="cook-mise-toggle" data-idx="${idx}" role="checkbox" aria-checked="${on}" aria-label="${escapeAttr(i.name + (amt ? ', ' + amt : ''))}">
        <span class="cv3-box" aria-hidden="true">${ICONS.check}</span>
        <span class="cv3-ing-main"><span class="cv3-ing-name">${escapeHtml(parts.main)}</span></span>
        ${amt ? `<span class="cv3-ing-amt">${escapeHtml(amt)}</span>` : ''}
        ${parts.note ? `<span class="cv3-ing-note">${escapeHtml(cookUpperFirst(parts.note))}</span>` : ''}</button></li>`;
  }).join('');
  return cookShellHtml(r, `<section class="cv3-card cv3-mise">
      <h2 class="cv3-step-title">Alles bereit?</h2>
      <p class="cv3-mise-hint">Lege die Zutaten bereit und hake sie ab. <span id="cookMiseCount">${set.size} von ${ings.length} bereit</span></p>
      <ul class="cv3-ings">${rows}</ul>
    </section>`,
    `<button type="button" class="cv3-btn cv3-btn--ghost cv3-btn--wide" data-action="cook-mise-done">Überspringen</button>
     <button type="button" class="cv3-btn cv3-btn--primary" data-action="cook-mise-done">Los geht's ${ICONS.arrowRight}</button>`, 'cv3--mise');
}

/* ---------- Hauptansicht ---------- */
function cookCardView() {
  const r = state.recipes.find(x => x.id === state.activeRecipeId);
  if (!r) { state.view = 'home'; return homeView(); }
  if (state.cookFinished) return cookFinishHtml(r);
  const steps = cookSteps(r);
  const total = Math.max(steps.length, 1);
  const idx = Math.min(state.cookStepIndex, total - 1);
  if (state.cookMise && idx !== 0) state.cookMise = false;   // Sprung zu einem anderen Schritt beendet die Vorbereitung
  if (state.cookMise && idx === 0) return cookMiseHtml(r);
  const step = steps[idx] || { text: 'Für dieses Rezept sind noch keine Schritte erfasst.' };
  const isLast = idx >= total - 1;
  const title = steps.length ? cookStepTitle(step, idx) : 'Keine Schritte';
  const checked = checkedSetFor(r.id);
  const factor = servingsFactor(r, currentServings(r));
  const match = step._sourceIndex !== undefined ? stepIngredientMatch(r, step) : { items: [], fixed: false, ambiguous: false };
  const counts = match.items.length ? cookIngStepCounts(r, steps) : new Map();
  const ingRows = match.items.map(i => cookIngRowHtml(r, i, factor, checked, (counts.get(i._index) || 0) > 1)).join('');
  const sugg = match.items.length && !match.fixed ? `<span class="cv3-sugg">${match.ambiguous ? 'Vorschlag, nicht eindeutig' : 'Vorgeschlagen'}</span>` : '';
  const timers = steps.length ? cookStepTimersHtml(step, idx, title) : '';
  const next = !isLast && steps[idx + 1] ? cookStepTitle(steps[idx + 1], idx + 1) : '';
  const other = cookOtherTimersHtml(r, idx);
  const refModal = state.modal && state.modal.type === 'step-ings' ? stepIngredientsModal(r, state.modal.stepIndex) : '';
  const linkModal = typeof cookLinkModalHtml === 'function' ? cookLinkModalHtml(r) : '';   // v84: «Passt dazu» als Vorschau
  return `${refModal}${linkModal}${cookSheetHtml(r, steps, idx)}<div class="cookmode-overlay cv3 cook-scale-${state.cookScale || 0}" role="main" aria-label="Kochmodus">
    <div class="cv3-head">
      <button type="button" class="cv3-icon" data-action="exit-cook" aria-label="Kochmodus schliessen">${ICONS.x}</button>
      <h1 class="cv3-title">${escapeHtml(r.title || 'Rezept')}</h1>
      <button type="button" class="cv3-icon" data-action="cook-sheet" data-sheet="menu" aria-haspopup="dialog" aria-label="Optionen: Schriftgrösse und mehr">${ICONS.moreH}</button>
    </div>
    <div class="cv3-progress">
      <div class="cv3-progress-row"><span class="cv3-count"><span aria-hidden="true">${idx + 1} von ${total}</span><span class="sr-only cookmode-progress" aria-live="polite">Schritt ${idx + 1} von ${total}: ${escapeHtml(title)}</span></span>
        <button type="button" class="cv3-link" data-action="cook-sheet" data-sheet="steps" aria-haspopup="dialog">Alle Schritte</button></div>
      ${cookProgressHtml(idx, total)}
    </div>
    <div class="cookmode-body cv3-scroll">
      <article class="cv3-card" aria-labelledby="cv3StepTitle">
        <h2 class="cv3-step-title" id="cv3StepTitle">${escapeHtml(title)}</h2>
        <div class="cv3-text">${cookTextHtml(step.text)}</div>
        ${ingRows ? `<div class="cv3-section"><h3 class="cv3-label">Für diesen Schritt${sugg}</h3><ul class="cv3-ings">${ingRows}</ul></div>` : ''}
        ${timers ? `<div class="cv3-section cv3-section--timer">${timers}</div>` : ''}
      </article>
      <button type="button" class="cv3-link cv3-allings" data-action="cook-sheet" data-sheet="ings" aria-haspopup="dialog">Alle Zutaten</button>
      ${next ? `<button type="button" class="cv3-next" data-action="cook-next" aria-label="${escapeAttr(`Weiter zu Schritt ${idx + 2}: ${next}`)}"><span>Danach: ${escapeHtml(next)}</span><span class="cv3-chev" aria-hidden="true">${ICONS.chevronRight}</span></button>` : ''}
    </div>
    <div class="cv3-foot">
      <div class="cook-timerbar cv3-otimers" id="cookTimerBar" ${other ? '' : 'hidden'}>${other}</div>
      <nav class="cv3-nav" aria-label="Schritte">
        <button type="button" class="cv3-btn cv3-btn--ghost cv3-btn--back" data-action="cook-prev" ${idx === 0 ? 'disabled' : ''} aria-label="Vorheriger Schritt">${ICONS.arrowLeft}</button>
        <button type="button" class="cv3-btn cv3-btn--primary" data-action="${isLast ? 'cook-finish' : 'cook-next'}">${isLast ? `Fertig ${ICONS.check}` : `Weiter ${ICONS.arrowRight}`}</button>
      </nav>
    </div>
  </div>`;
}
