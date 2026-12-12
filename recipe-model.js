/* ---------- Savora Datenmodell-Adapter (Feast x Bloom Umbau) ----------
   Grundsatz: KEINE Migration bestehender Datensaetze. Alle neuen Felder sind optional und
   werden erst geschrieben, wenn der Nutzer etwas aendert. Alte Datensaetze werden beim Lesen
   ueber die Adapter unten interpretiert, ihr Rohinhalt bleibt unangetastet. Deshalb bleibt auch
   DB_VERSION unveraendert (5): es gibt keinen neuen Store und keinen neuen Index.

   Neue, optionale Felder:
   - recipe.servingMode        'portions' | 'pieces' (fehlt = 'portions')
   - ingredient.group          Name der Zutatengruppe (fehlt = Gruppe "Zutaten")
   - recipe.cookCount          wie oft im Kochmodus abgeschlossen (fehlt = 0)
   - recipe.lastCookedAt       Zeitstempel des letzten Abschlusses
   - recipe.cookLog            [{ id, date, text }] datierte Kochnotizen
   - recipe.collections        [collectionId] eigene Sammlungen
   - mealplan-Record.entries   [{ id, recipeId, meal, servings }] (recipeIds bleibt synchron)
   - mealplan-Eintrag ohne Rezept (Paket 37, additiv): { id, type:'note', text, meal? } z. B. «Reste», «Auswaerts»; recipeIds enthaelt nur Rezept-Eintraege
   - shopping-Item.manual/edited  von Hand eingetragen bzw. geaendert: wird beim Zusammenfuehren nie ueberschrieben
   - shopping-Item.sources[].ref/ing  Quelle (Rezept-ID oder Rezept@Datum:Eintrag) und Zutatenname gegen stilles Doppel-Uebernehmen
   - shopping-Item.have        "Bereits vorhanden"
   - shopping-Item.sources     [{ recipeId, title, amount, unit }] Quellbezug fuer Trennen
   - shopping-Item.section     manuell gesetzter Einkaufsbereich
   Neue localStorage-Schluessel (alle mit Praefix savora-): siehe Konstanten. */

const COLLECTIONS_KEY = 'savora-collections';
const COOK_PROGRESS_KEY = 'savora-cook-progress';
const RECIPE_DRAFT_KEY = 'savora-recipe-draft';
const HOME_LAYOUT_KEY = 'savora-home-layout';
const COOKBOOK_CONFIG_KEY = 'savora-cookbook-config';   // alte Einzelkonfiguration: bleibt als Sicherung unveraendert (siehe cookbooks.js)
const COOKBOOK_PROJECTS_KEY = 'savora-cookbook-projects';   // Kochbuch-Projekte { v, activeId, books[] }

function readJsonKey(key, fallback) {
  try { const raw = localStorage.getItem(key); return raw ? JSON.parse(raw) : fallback; } catch (e) { return fallback; }
}
function writeJsonKey(key, value) {
  try { localStorage.setItem(key, JSON.stringify(value)); return true; }
  catch (e) { if (typeof storageFullWarn === 'function' && (typeof storageIsQuotaError !== 'function' || storageIsQuotaError(e))) storageFullWarn('local'); return false; }
}

/* ---------- Zutatengruppen ---------- */
// Eine alte Abschnittszeile wie "Teig:" oder "Fuer die Fuellung:" ohne Menge/Einheit gilt beim
// LESEN als Gruppentitel. Der Rohdatensatz bleibt unveraendert, bis der Nutzer das Rezept selbst
// bearbeitet und speichert.
function isIngredientHeaderRow(i) {
  if (!i) return false;
  if (i.isGroupHeader) return true;
  const name = String(i.name || '').trim();
  const hasAmount = String(i.amount ?? '').trim() !== '';
  return !!name && !hasAmount && !String(i.unit || '').trim() && /:\s*$/.test(name) && name.length <= 60;
}
function headerTitle(i) {
  return String(i.name || '').trim().replace(/:\s*$/, '').replace(/^f(ü|ue)r (den|die|das)\s+/i, (m) => m).trim();
}
function realIngredients(r) {
  return (r.ingredients || []).filter(i => i && String(i.name || '').trim() && !isIngredientHeaderRow(i));
}
// Liefert die Struktur aus dem Masterprompt (ingredientGroups) als Lese-Adapter.
// _index zeigt auf die Position im Original-Array (fuer Abhaken/Skalieren).
function getIngredientGroups(r) {
  const groups = [];
  let current = null;
  const ensure = (title) => {
    if (!current || current.title !== title) {
      current = { id: 'g' + groups.length, title, ingredients: [] };
      groups.push(current);
    }
    return current;
  };
  (r.ingredients || []).forEach((i, idx) => {
    if (!i) return;
    if (isIngredientHeaderRow(i)) { current = null; ensure(headerTitle(i)); return; }
    if (!String(i.name || '').trim()) return;
    const title = (i.group && String(i.group).trim()) || (current ? current.title : 'Zutaten');
    ensure(title).ingredients.push({ ...i, _index: idx });
  });
  return groups.filter(g => g.ingredients.length);
}
function hasNamedGroups(r) {
  const g = getIngredientGroups(r);
  return g.length > 1 || (g.length === 1 && g[0].title !== 'Zutaten');
}

/* ---------- Portionen / Stueck / Gesamtertrag ---------- */
// 'portions' (fehlt = portions) | 'pieces' | 'total' (Gesamtertrag, z. B. 1 Glas, 500 ml, 1 Blech; v0.83)
function servingMode(r) { return r && (r.servingMode === 'pieces' || r.servingMode === 'total') ? r.servingMode : 'portions'; }
// Ausbeute bekannt? Unbekannt (0, null, fehlend) wird nie stillschweigend zu 1 oder 4: Mengen bleiben im Original.
function yieldKnown(r) { return !!r && Number(r.servings) > 0; }
function currentServings(r) {
  if (!yieldKnown(r)) return 0;
  return state.servingsOverride[r.id] || r.lastServings || r.servings;
}
// Faktor fuer Anzeige und Einkauf: ohne bekannte Ausbeute immer 1 (Originalmengen)
function servingsFactor(r, servings) {
  if (!yieldKnown(r)) return 1;
  return (servings || r.servings) / r.servings;
}
function servingLabel(r, n) {
  if (!yieldKnown(r) && !(n > 0)) return 'Ergibt: unbekannt';
  const mode = servingMode(r);
  if (mode === 'pieces') return `${yieldNum(n)} ${r.yieldLabel || 'Stück'}`;
  if (mode === 'total') return yieldTotalPhrase(r, n);
  return `${yieldNum(n)} ${n === 1 ? 'Portion' : 'Portionen'}`;
}
function servingShort(r, n) {
  const mode = servingMode(r);
  if (mode === 'pieces') return `${yieldNum(n)} ${r.yieldLabel || 'Stück'}`;
  if (mode === 'total') return yieldTotalPhrase(r, n);
  return `${yieldNum(n)} Port.`;
}

/* ---------- Ertrag: gemeinsame Helfer (v0.83, Vertrag) ----------
   Eine Quelle fuer alle Beschriftungen (Detail, Karten, Auswahl, Einkauf, Wochenplan, PDF).
   Nichts wird umgedeutet: «1 Portion» bleibt «1 Portion»; unbekannter Ertrag erfindet keine Zahl. */
// Zahl fuer Beschriftungen: ganze Zahl oder hoechstens zwei Nachkommastellen mit Komma
function yieldNum(n) {
  const v = Math.round(Number(n) * 100) / 100;
  return Number.isFinite(v) ? String(v).replace('.', ',') : '';
}
// Mehrzahl nur fuer sichere Behaelter-Woerter; Einheiten (ml, g, l) und alles andere bleiben unveraendert.
const YIELD_PLURALS = { glas: 'Gläser', blech: 'Bleche', flasche: 'Flaschen', dose: 'Dosen', schale: 'Schalen', 'schüssel': 'Schüsseln',
  form: 'Formen', laib: 'Laibe', topf: 'Töpfe', kanne: 'Kannen', becher: 'Becher', torte: 'Torten', kuchen: 'Kuchen', terrine: 'Terrinen', auflaufform: 'Auflaufformen' };
function yieldLabelFor(label, n) {
  const l = String(label || '').trim();
  if (!l) return '';
  const lower = l.toLowerCase();
  const plural = YIELD_PLURALS[lower];
  if (plural && Number(n) !== 1) return l[0] === l[0].toUpperCase() ? plural : plural.toLowerCase();
  if (Number(n) === 1) {   // gespeicherte Mehrzahl bei 1 zurueck in die Einzahl («Gläser» -> «Glas»)
    const single = Object.keys(YIELD_PLURALS).find(k => YIELD_PLURALS[k].toLowerCase() === lower && k !== YIELD_PLURALS[k].toLowerCase());
    if (single) return l[0] === l[0].toUpperCase() ? single[0].toUpperCase() + single.slice(1) : single;
  }
  return l;
}
function yieldTotalPhrase(r, n) {
  const label = yieldLabelFor(r && r.yieldLabel, n);
  return label ? `${yieldNum(n)} ${label}` : `${yieldNum(n)}-fache Rezeptmenge`;
}
// { kind: 'portions'|'pieces'|'total'|'unknown', count: number|null, label }
function yieldInfo(r) {
  const count = yieldKnown(r) ? Number(r.servings) : null;
  const mode = servingMode(r);
  if (count === null) return { kind: 'unknown', count: null, label: String((r && r.yieldLabel) || '').trim() };
  if (mode === 'pieces') return { kind: 'pieces', count, label: String(r.yieldLabel || '').trim() || 'Stück' };
  if (mode === 'total') return { kind: 'total', count, label: yieldLabelFor(r.yieldLabel, count) };
  return { kind: 'portions', count, label: count === 1 ? 'Portion' : 'Portionen' };
}
// n = aktuelle (skalierte) Anzahl, sonst Original. «Für 4 Portionen» | «Ergibt 12 Stück» | «Ergibt 1 Glas» | «Ergibt: unbekannt»
function yieldText(r, n) {
  const info = yieldInfo(r);
  const num = Number(n) > 0 ? Number(n) : info.count;
  if (!(num > 0)) return 'Ergibt: unbekannt';
  const mode = servingMode(r);
  if (mode === 'pieces') return `Ergibt ${yieldNum(num)} ${String((r && r.yieldLabel) || '').trim() || 'Stück'}`;
  if (mode === 'total') return `Ergibt ${yieldTotalPhrase(r, num)}`;
  return `Für ${yieldNum(num)} ${num === 1 ? 'Portion' : 'Portionen'}`;
}
// Knappe Form fuer Listen: «4 Port.» | «12 Stück» | «1 Glas» | ''
function yieldShort(r, n) {
  const info = yieldInfo(r);
  const num = Number(n) > 0 ? Number(n) : info.count;
  if (!(num > 0)) return '';
  return servingShort(r, num);
}
// Bezugsbasis der Naehrwerte. Gesamtertrag und unbekannter Ertrag: immer das ganze Rezept (keine erfundene Portion).
function nutritionBasis(r) {
  const info = yieldInfo(r);
  if (info.kind === 'portions') return { kind: 'portion', divisor: info.count, label: 'pro Portion' };
  if (info.kind === 'pieces') return { kind: 'piece', divisor: info.count, label: 'pro Stück' };
  return { kind: 'total', divisor: 1, label: 'für das gesamte Rezept' };
}

// Schrittweite fuer «Menge anpassen»: bei Gesamtertrag in Masseinheiten (500 ml, 250 g) in ganzen Rezeptmengen, sonst 1
function yieldStep(r) {
  if (servingMode(r) === 'total' && yieldKnown(r) && /^(ml|cl|dl|l|liter|g|gramm|kg)$/i.test(String(r.yieldLabel || '').trim())) return Number(r.servings);
  return 1;
}
// Erklaerung im Editor je Ertragsart
function formYieldHint(mode) {
  if (mode === 'pieces') return 'Wie viele Stück das Rezept ergibt, zum Beispiel 12 Cookies.';
  if (mode === 'total') return 'Die ganze Menge des Rezepts, zum Beispiel 1 Glas oder 500 ml. Nährwerte gelten dann für das gesamte Rezept.';
  return 'Für wie viele Portionen das Rezept reicht. Leer lassen, wenn du es nicht weisst.';
}

/* ---------- Zeiten (v0.83) ----------
   timeMinutes = Gesamtzeit (wie Bibliothek und Filter), prepMinutes = Vorbereitung (aktive Arbeit),
   cookMinutes = Garen/Backen, restMinutes = Ruhen/Kuehlen. Nichts wird summiert oder ueberschrieben:
   Arbeitsschritte koennen parallel laufen, eine angegebene Gesamtzeit bleibt, wie sie ist. */
function fmtMinutes(min) {
  const m = Math.round(Number(min));
  if (!Number.isFinite(m) || m <= 0) return '';
  if (m < 60) return m + ' Min.';
  const h = Math.floor(m / 60), rest = m % 60;
  return h + ' Std.' + (rest ? ' ' + rest + ' Min.' : '');
}
function timeInfo(r) {
  const val = (v) => (Number(v) > 0 ? Math.round(Number(v)) : null);
  const total = val(r && r.timeMinutes), prep = val(r && r.prepMinutes), cook = val(r && r.cookMinutes), rest = val(r && r.restMinutes);
  const parts = [];
  if (total) parts.push(fmtMinutes(total) + ' Gesamtzeit');
  if (prep) parts.push(fmtMinutes(prep) + ' Vorbereitung');
  if (cook) parts.push(fmtMinutes(cook) + ' Garen');
  if (rest) parts.push(fmtMinutes(rest) + ' Ruhen/Abkühlen');
  return { total, prep, cook, rest, text: parts.join(' · '), cardText: total ? fmtMinutes(total) : '' };
}

/* ---------- Pruefhinweise zu Ertrag und Zeit (v0.83) ----------
   Reine Pruefungen ohne Seiteneffekt. Sie aendern nie Daten; recipe-check.js (H2) zeigt sie als Hinweis an.
   Rueckgabe { text, field } oder null. */
const YIELD_TOTAL_WORDS = /\b(sauce|saucen|soße|sosse|dip|dips|glas|gläser|konfitüre|konfituere|marmelade|gelee|pesto|sirup|chutney|dressing|aufstrich|karamell\w*|caramel\w*|fond|brühe|bouillon|pickles?|relish|ketchup|mayonnaise|aioli|hummus|salsa|würzpaste|paste)\b/i;
function yieldSuspicion(r) {
  if (!r || servingMode(r) !== 'portions' || Number(r.servings) !== 1) return null;
  const title = String(r.title || '');
  const words = title.split(/[^A-Za-zÄÖÜäöüßéèàç]+/).filter(Boolean);
  const titleHit = YIELD_TOTAL_WORDS.test(title) || words.some(w => /(sauce|soße|sosse|konfitüre|marmelade|gelee|pesto|sirup|chutney|dressing|aufstrich|dip)$/i.test(w));
  const catHit = (r.categoryTags || []).includes('sauce');
  if (!titleHit && !catHit) return null;
  return { text: 'Prüfe, ob das Rezept 1 Portion oder einen Gesamtertrag ergibt, zum Beispiel 1 Glas.', field: 'servings' };
}
// Dauer in einem Satz: «1 Std.», «1 Stunde», «eine Stunde», «30 Minuten», «1–2 Std.», «1 1/2 Stunden», «über Nacht»
const TIME_WORD_NUM = { ein: 1, eine: 1, einer: 1, einen: 1, zwei: 2, drei: 3, vier: 4, fünf: 5, fuenf: 5, sechs: 6, acht: 8, zehn: 10, zwölf: 12, zwoelf: 12, zwanzig: 20, dreissig: 30 };
function textDurationMinutes(s) {
  const t = String(s || '').toLowerCase();
  if (/über nacht|ueber nacht|overnight/.test(t)) return 480;
  if (/halbe[n]? stunde/.test(t)) return 30;
  if (/viertelstunde/.test(t)) return 15;
  const num = '(\\d+(?:[.,]\\d+)?(?:\\s+1\\/2|\\s*½)?|' + Object.keys(TIME_WORD_NUM).join('|') + ')';
  const re = new RegExp(num + '(?:\\s*(?:-|–|bis)\\s*\\d+(?:[.,]\\d+)?)?\\s*(std\\.?|stunden?|h\\b|min\\.?|minuten?)', 'i');
  const m = re.exec(t);
  if (!m) return null;
  let raw = m[1];
  let v = TIME_WORD_NUM[raw];
  if (v === undefined) {
    const half = /1\/2|½/.test(raw);
    v = parseFloat(raw.replace(/\s+1\/2|\s*½/, '').replace(',', '.')) + (half ? 0.5 : 0);
  }
  if (!(v > 0)) return null;
  return /^(std|stunde|h)/.test(m[2]) ? Math.round(v * 60) : Math.round(v);
}
const REST_TEXT_RE = /(abkühl|auskühl|abkuehl|auskuehl|kühl stellen|kuehl stellen|kühlschrank|kuehlschrank|kalt stellen|kaltstellen|erkalten|fest werden|ruhen|gehen lassen|aufgehen|ziehen lassen|marinieren|quellen)/i;
function timeTextSuspicion(r) {
  if (!r || Number(r.restMinutes) > 0) return null;
  const total = Number(r.timeMinutes) > 0 ? Number(r.timeMinutes) : 0;
  const check = (text) => {
    // Saetze trennen, Abkuerzungen («1 Std. ruhen», «ca. 1 Std.») aber zusammenlassen
    // Dauer und Stichwort muessen im selben Satzteil stehen: «20 Min. backen, dann abkühlen lassen» ist keine Kühlzeit von 20 Min.
    const sentences = String(text || '').replace(/\b(std|min|ca|bzw|evtl|ggf|stk|el|tl|resp|z\.\s?b)\./gi, '$1\u0001')
      .split(/(?<=[.!?;])\s+|\n+|,|;|\s(?:und|dann|danach|anschliessend|anschließend|sobald|bis)\s/i).map(x => x.replace(/\u0001/g, '.'));
    for (const s of sentences) {
      const kw = REST_TEXT_RE.exec(s);
      if (!kw) continue;
      const min = textDurationMinutes(s);
      if (!min || min < 10) continue;
      if (total && total >= min) continue;   // Gesamtzeit kann die Ruhezeit schon enthalten: kein Widerspruch
      return { min, cool: /kühl|kuehl|kalt|erkalten|fest werden/i.test(kw[1]) };
    }
    return null;
  };
  let n = 0;
  for (const e of stepEntries(r)) {
    if (!e.heading) n++;
    const hit = check(e.text);
    if (hit) return { text: `In Schritt ${e.heading ? n + 1 : n} steht etwa ${fmtMinutes(hit.min)} ${hit.cool ? 'Abkühlen' : 'Ruhen'}. Prüfe das Feld «Ruhen oder Abkühlen».`, field: 'restMinutes' };
  }
  const noteHit = check(r.notes);
  if (noteHit) return { text: `In den Notizen steht etwa ${fmtMinutes(noteHit.min)} ${noteHit.cool ? 'Abkühlen' : 'Ruhen'}. Prüfe das Feld «Ruhen oder Abkühlen».`, field: 'restMinutes' };
  return null;
}
// Kuechenrundung: Grossmengen in g/ml auf sinnvolle Schritte, sonst Brueche via fmtAmount.
// Rechnet immer vom Originalwert, nie von einem bereits skalierten Wert.
function kitchenAmount(value, unit) {
  if (value === null || value === undefined || isNaN(value)) return '';
  const u = (unit || '').trim().toLowerCase();
  if (['g', 'ml', 'gramm'].includes(u)) {
    if (value >= 1000) return fmtAmount(Math.round(value / 10) * 10);
    if (value >= 100) return fmtAmount(Math.round(value / 5) * 5);
    if (value >= 10) return fmtAmount(Math.round(value));
  }
  return fmtAmount(value);
}
function scaledAmountText(i, factor) {
  return scaledAmountDisplay(i, factor).text;
}
// { text, unit }: skalierte Menge in der Anzeigeeinheit (0.125 kg wird zu 125 g), beide Grenzen eines Bereichs
function scaledAmountDisplay(i, factor) {
  const q = qtyFromIngredient(i);
  if (qtyIsNumeric(q)) return qtyDisplay(qtyScale(q, factor), i.unit);
  return { text: String(i.amount == null ? '' : i.amount).trim(), unit: String(i.unit || '').trim() };   // freie oder mehrdeutige Angaben nie erfinden oder raten
}
function scaledAmountLine(i, factor) { const d = scaledAmountDisplay(i, factor); return d.text ? d.text + (d.unit ? ' ' + d.unit : '') : d.unit; }

/* ---------- Sammlungen ---------- */
function getCollections() { return readJsonKey(COLLECTIONS_KEY, []); }
function saveCollections(list) { writeJsonKey(COLLECTIONS_KEY, list); }
function isUncooked(r) { return !(r.cookCount > 0); }
function isFrequentlyCooked(r) { return (r.cookCount || 0) >= 3; }
function recipesInCollection(key, recipes) {
  if (!key || key === 'all') return recipes;
  if (key === 'favorites') return recipes.filter(r => r.favorite);
  if (key === 'quick') return recipes.filter(r => r.timeMinutes > 0 && r.timeMinutes <= 30);
  // Widerspruechlich gekennzeichnete Rezepte (z.B. "vegan" mit Speck) erscheinen nicht im Ernaehrungsfilter.
  if (key === 'veggie') return recipes.filter(r => (r.diet || []).some(d => d === 'vegetarisch' || d === 'vegan') && !dietConflicts(r).length);
  if (key === 'uncooked') return recipes.filter(isUncooked);
  if (key === 'frequent') return recipes.filter(isFrequentlyCooked);
  return recipes.filter(r => (r.collections || []).includes(key));
}

/* ---------- Kochfortschritt (lokal, ueberlebt versehentliches Schliessen) ---------- */
function loadCookProgress() { return readJsonKey(COOK_PROGRESS_KEY, null); }
function saveCookProgress() {
  const r = state.recipes.find(x => x.id === state.activeRecipeId);
  if (!r) return;
  const timers = {};
  Object.entries(state.timers || {}).forEach(([id, t]) => {
    if (id.indexOf(r.id + '-') !== 0) return;
    timers[id] = { total: t.total, remaining: t.remaining, endTime: t.endTime, running: !!t.running, done: !!t.done };
  });
  const checked = Array.from((state.checkedIngredients && state.checkedIngredients[r.id]) || []);
  writeJsonKey(COOK_PROGRESS_KEY, { recipeId: r.id, step: state.cookStepIndex || 0, checked, timers, savedAt: Date.now() });
}
function clearCookProgress() { try { localStorage.removeItem(COOK_PROGRESS_KEY); } catch (e) {} }
function checkedSetFor(recipeId) {
  state.checkedIngredients = state.checkedIngredients || {};
  if (!state.checkedIngredients[recipeId]) state.checkedIngredients[recipeId] = new Set();
  return state.checkedIngredients[recipeId];
}
/* ---------- Zutaten je Kochschritt (F03) ----------
   Heuristik mit Wortgrenzen statt Teilstring-Suche, damit auch kurze Namen ("Ei") gefunden werden,
   ohne dass "Ei" in "Eis" oder "weich" hineinpasst. Zusammengesetzte Woerter liefern zusaetzlich
   ihren Grundbegriff (Trockenhefe -> Hefe, Weissmehl -> Mehl, Rinderhackfleisch -> Hackfleisch).
   Gibt es dieselbe Zutat in mehreren Gruppen (z.B. Salz im Teig und in der Fuellung), entscheidet
   die Gruppe, zu der die uebrigen eindeutig erkannten Zutaten des Schritts gehoeren. Bleibt es
   unklar, werden alle Kandidaten gezeigt und als mehrdeutig markiert. Eine vom Nutzer
   festgelegte Zuordnung (step.ingredientRefs) hat immer Vorrang. */
const STEP_BASE_WORDS = ['hefe', 'mehl', 'salz', 'zucker', 'pfeffer', 'milch', 'butter', 'oel', 'öl', 'kaese', 'käse',
  'fleisch', 'hackfleisch', 'sauce', 'sosse', 'soße', 'rahm', 'sahne', 'wasser', 'essig', 'senf', 'honig', 'teig', 'nudeln',
  'reis', 'speck', 'schinken', 'zwiebel', 'knoblauch', 'tomaten', 'tomate', 'kartoffeln', 'kartoffel', 'bouillon', 'bruehe',
  'brühe', 'schokolade', 'nuesse', 'nüsse', 'mandeln', 'joghurt', 'quark', 'pulver', 'sesam', 'eier', 'ei'];
const STEP_STOP_WORDS = new Set(['und', 'oder', 'mit', 'ohne', 'fuer', 'für', 'frisch', 'frische', 'frischer', 'gross', 'groß', 'grosse',
  'klein', 'kleine', 'gerieben', 'geriebener', 'gehackt', 'fein', 'grob', 'lauwarm', 'warm', 'kalt', 'weich', 'geschmolzen',
  'ungesalzen', 'gesalzen', 'etwas', 'nach', 'belieben', 'am', 'stueck', 'stück', 'optional', 'alternativ', 'ca', 'zum', 'die',
  'der', 'das', 'den', 'dem', 'des', 'ein', 'eine', 'einer', 'aus', 'von', 'bis', 'je', 'plus', 'mühle', 'muehle']);
const STEP_ADJECTIVES = new Set(['duenne', 'dünne', 'lange', 'kurze', 'grosse', 'große', 'kleine', 'reife', 'mittelgross', 'gross', 'größe', 'groesse', 'alternativ', 'gerieben', 'geriebenen', 'frisch', 'gehackt', 'gehackte', 'verquirlt']);
const INGREDIENT_SYNONYMS = { eier: ['ei'], ei: ['eier', 'eigelb', 'eiweiss'], hackfleisch: ['hack'], sahne: ['rahm'], rahm: ['sahne'],
  zwiebelpulver: ['zwiebelpulver'], knoblauchzehe: ['knoblauch'], knoblauchzehen: ['knoblauch'] };
function stepWordTokens(text) {
  return String(text || '').toLowerCase().replace(/[^a-zäöüßéèàç0-9]+/gi, ' ').split(' ').filter(Boolean);
}
// Alte Importe haben manchmal das Lebensmittel im Einheitenfeld ("1" | "Ei" | "(gross)").
const COUNT_UNIT_WORDS = new Set(['stk', 'stk.', 'stück', 'stueck', 'prise', 'prisen', 'pk', 'pck', 'pack', 'packung', 'päckchen', 'bund', 'dose', 'dosen',
  'el', 'tl', 'becher', 'zehe', 'zehen', 'scheibe', 'scheiben', 'tasse', 'tassen', 'glas', 'msp', 'handvoll', 'tropfen', 'blatt', 'blätter', 'cm', 'wuerfel', 'würfel', 'schuss', 'spritzer', 'stange', 'stangen', 'kopf', 'knolle']);
function isMeasureUnit(u) {
  const s = String(u || '').trim().toLowerCase();
  if (!s) return true;
  if (typeof normalizeUnit === 'function' && normalizeUnit(s)) return true;
  return COUNT_UNIT_WORDS.has(s) || /^(g|kg|mg|ml|cl|dl|l)$/.test(s);
}
function ingredientText(i) {
  return (isMeasureUnit(i.unit) ? '' : String(i.unit) + ' ') + String(i.name || '');
}
/* v0.97 (Kochmodus-Ueberarbeitung): Namensanalyse einer Zutat. keys = [{key, name}]: name=true fuer die Woerter des Zutatennamens
   selbst, false fuer abgeleitete Grundwoerter (Trockenhefe -> hefe), Synonyme und Klammer-Nomen. head = letztes Namenswort
   («brauner Zucker» -> zucker). purpose = Zweck bei «zum Ausrollen / zum Einfetten» (steht NICHT in keys). */
function ingredientNameInfo(i) {
  const raw = ingredientText(i).toLowerCase();
  const optional = /\boptional\b/.test(raw);
  let core = raw.replace(/\([^)]*\)/g, ' ').split(',')[0];
  let purpose = '';
  const pm = /\bzu[mr]\s+([a-zäöüß]+)/.exec(core);
  if (pm && core.slice(0, pm.index).trim()) { purpose = pm[1]; core = core.slice(0, pm.index); }
  if (!core.trim()) core = raw.replace(/[()]/g, ' ');
  // Aus Klammern nur Nomen (im Deutschen gross geschrieben), z.B. "(alternativ Bauchspeck oder Bacon)".
  const paren = (ingredientText(i).match(/\(([^)]*)\)/g) || []).join(' ').split(/[^A-Za-zÄÖÜäöüßéèàç]+/).filter(w => /^[A-ZÄÖÜ]/.test(w)).join(' ').toLowerCase();
  let words = stepWordTokens(core).filter(w => w.length >= 2 && !STEP_STOP_WORDS.has(w) && !/^\d/.test(w));
  const noUnits = words.filter(w => !COUNT_UNIT_WORDS.has(w));
  if (noUnits.length) words = noUnits;   // «kleine Prise Salz»: Prise ist keine Zutat
  const pwords = stepWordTokens(paren).filter(w => w.length >= 5 && !STEP_STOP_WORDS.has(w) && !STEP_ADJECTIVES.has(w));
  const keys = new Map();
  const add = (k, isName) => { if (!keys.has(k) || isName) keys.set(k, !!(keys.get(k) || isName)); };
  words.forEach(w => add(w, true));
  words.concat(pwords).forEach(w => {
    add(w, words.includes(w));
    STEP_BASE_WORDS.forEach(b => { if (w.length > b.length + 2 && w.endsWith(b)) add(b, false); });
    (INGREDIENT_SYNONYMS[w] || []).forEach(sy => add(sy, false));
  });
  return { keys: Array.from(keys, ([key, name]) => ({ key, name })), words, head: words[words.length - 1] || '', optional, purpose };
}
function ingredientKeywords(i) { return ingredientNameInfo(i).keys.map(k => k.key); }
/* 0 = kein Treffer, 2 = gleiches Wort (auch gebeugt), 1 = nur Teil eines zusammengesetzten Worts (Puderzucker ~ Zucker) */
function tokenMatchKind(tok, key) {
  if (tok === key) return 2;
  if (key.length <= 2) return ['er', 'ern'].some(s => tok === key + s) ? 2 : 0; // Ei -> Eier, Eiern, aber nicht Eis
  if (tok.length >= 4 && (tok === key + 'n' || tok === key + 'en' || tok === key + 'e' || tok === key + 's' || tok === key + 'er' || tok === key + 'es')) return 2;
  if (key.length >= 4 && tok.length >= 4 && (key === tok + 'n' || key === tok + 'en' || key === tok + 'e' || key === tok + 's')) return 2;
  if (key.length >= 5 && tok.length >= key.length + 3 && tok.endsWith(key)) return 1; // Cayennepfeffer -> Pfeffer
  if (tok.length >= 5 && key.length >= tok.length + 3 && key.startsWith(tok)) return 1; // Paprika -> Paprikapulver
  return 0;
}
function tokenMatchesKeyword(tok, key) { return tokenMatchKind(tok, key) > 0; }
function ingredientIdentity(i, idx) { return i && i.id ? 'id:' + i.id : 'idx:' + idx; }
function stepWordPositions(text) {
  const out = [], re = /[a-zäöüßéèàç0-9]+/gi; text = String(text || '');
  let m; while ((m = re.exec(text))) out.push({ w: m[0].toLowerCase(), start: m.index, end: m.index + m[0].length });
  return out;
}
/* Beugung/Schreibweise von Eigenschaftswoertern angleichen: braunen/brauner -> braun, weissen/weißer -> weiss */
function stepQualStem(w) { return String(w || '').toLowerCase().replace(/ß/g, 'ss').replace(/(?:er|en|em|es|e|s|n)$/, ''); }
/* Zweckzutaten («etwas Mehl zum Ausrollen»): woran man im Schritt erkennt, dass genau dieser Zweck gemeint ist */
function stepPurposeRegex(p) {
  p = String(p || '');
  if (/^(ausroll|bemehl|bestäub|bestaeub)/.test(p)) return /^(ausroll|ausgerollt|bemehl|bestäub|bestaeub)/;
  if (/^(einfett|ausfett|befett)/.test(p)) return /^(einfett|ausfett|befett|gefett|eingefett|ausgefett)/;
  if (/^bestreu/.test(p)) return /^bestreu/;
  if (/^bestreich/.test(p)) return /^bestreich/;
  if (/^(garnier|dekorier)/.test(p)) return /^(garnier|dekorier)/;
  return null;
}
/* Rueckblickende Erwaehnung («beim Hinzufuegen der Milch», «Sollten sich ... Klumpen gebildet haben»): keine neue Zugabe */
const STEP_RETRO_PHRASE = /\b(?:beim|bei|nach|durch)\s+(?:dem\s+)?(?:hinzufügen|hinzufuegen|hinzugeben|zugeben|zugabe|zufügen|zufuegen|einrühren|einruehren|unterrühren|unterruehren|untermischen|einarbeiten|dazugeben|zugiessen|eingiessen|einfüllen|einfuellen)\s+(?:der|des|von|vom|dem|den|die|das)(?:\s+[^\s.,;:!?]+){0,2}\s+$/i;
const STEP_RETRO_COND = /^\s*(?:sollte|sollten|falls|wenn|sofern)\b/i;
const STEP_RETRO_DONE = /\b(?:gebildet\s+(?:haben|hat)|geworden\s+(?:ist|sind)|entstanden\s+(?:ist|sind)|geklumpt|geronnen|ausgeflockt)\b/i;
function stepIsRetrospective(text, start) {
  const before = text.slice(0, start);
  const cut = Math.max(before.lastIndexOf('. '), before.lastIndexOf('! '), before.lastIndexOf('? '), before.lastIndexOf('\n'));
  const sentStart = cut < 0 ? 0 : cut + 2;
  const sentence = text.slice(sentStart).split(/(?<=[.!?])\s/)[0];
  if (STEP_RETRO_PHRASE.test(before.slice(sentStart) + ' ')) return true;
  return STEP_RETRO_COND.test(sentence) && STEP_RETRO_DONE.test(sentence);
}
function stepEarlierIndexes(r, step) {
  const steps = r.steps || [];
  let idx = step && step._sourceIndex !== undefined ? step._sourceIndex : steps.indexOf(step);
  if (idx === undefined || idx < 0) return new Set();
  const seen = new Set();
  for (let k = 0; k < idx; k++) if (steps[k] && String(steps[k].text || '').trim()) stepIngredientMatch(r, steps[k], { noRetro: true }).items.forEach(it => seen.add(it._index));
  return seen;
}
function stepIngredientMatch(r, step, opts) {
  opts = opts || {};
  const all = [];
  (r.ingredients || []).forEach((i, idx) => { if (i && String(i.name || '').trim() && !isIngredientHeaderRow(i)) all.push({ ...i, _index: idx }); });
  const groupOf = new Map();
  const groups = getIngredientGroups(r);
  groups.forEach(g => g.ingredients.forEach(i => groupOf.set(i._index, g.title)));
  const text = String(step && step.text || '');
  const toks = stepWordPositions(text);
  const info = new Map(all.map(i => [i._index, ingredientNameInfo(i)]));
  const decorate = (i, extra) => ({ ...i, _group: groupOf.get(i._index), _at: -1, _len: 0, _rest: false, _uncertain: false, ...extra });
  const mentionOf = (idx, ti) => {   // Zusatzfelder fuer eine Erwaehnung an Wortnummer ti
    const t = toks[ti]; if (!t) return { _at: -1, _len: 0, _rest: false };
    let rest = false;
    for (let k = ti - 1; k >= Math.max(0, ti - 2); k--) if (/^(restlich|übrig|uebrig|verbleibend)/.test(toks[k].w) || toks[k].w === 'rest') { rest = true; break; }
    return { _at: t.start, _len: t.end - t.start, _rest: rest };
  };
  // 1. Festgelegte Zuordnung (Vorrang, unveraendert; Position nur zur Anzeige der Menge)
  if (step && Array.isArray(step.ingredientRefs)) {
    const refs = new Set(step.ingredientRefs);
    const items = all.filter(i => refs.has(ingredientIdentity(i, i._index))).map(i => {
      const keys = info.get(i._index).keys.map(k => k.key);
      const ti = toks.findIndex(t => keys.some(k => tokenMatchesKeyword(t.w, k)));
      return decorate(i, ti >= 0 ? mentionOf(i._index, ti) : {});
    });
    return { items, fixed: true, ambiguous: false };
  }
  if (!toks.length) return { items: [], fixed: false, ambiguous: false };
  const named = groups.length > 1 || (groups.length === 1 && groups[0].title !== 'Zutaten');
  // Zweckzutaten: Zweck im Schritt vorhanden?
  const purposeAt = new Map();
  all.forEach(i => { const inf = info.get(i._index); if (!inf.purpose) return; const re = stepPurposeRegex(inf.purpose); const ti = re ? toks.findIndex(t => re.test(t.w)) : -1; if (ti >= 0) purposeAt.set(i._index, ti); });
  // 2. Kandidaten je Wort (nur die spezifischsten)
  const perTok = [];   // { ti, cands:[idx], bare:boolean }
  const strengthOf = (inf, t) => { let best = 0; inf.keys.forEach(k => { const kind = tokenMatchKind(t, k.key); if (!kind) return; const s = kind === 2 ? (k.name ? 3 : 2) : 1; if (s > best) best = s; }); return best; };
  const earlier = (!opts.noRetro) ? { set: null } : null;
  toks.forEach((t, ti) => {
    let cands = [];
    all.forEach(i => {
      const inf = info.get(i._index);
      let s = strengthOf(inf, t.w);
      if (!s) return;
      if (inf.words.length > 1 && inf.head && tokenMatchKind(t.w, inf.head) === 0 && toks[ti + 1] && tokenMatchKind(toks[ti + 1].w, inf.head) > 0) return;   // «brauner» in «brauner Zucker» ist nur Beiwort
      if (inf.words.length > 1 && inf.head && tokenMatchKind(t.w, inf.head) === 0) s = Math.min(s, 1);
      cands.push({ idx: i._index, s, purpose: !!inf.purpose });
    });
    if (!cands.length) return;
    if (cands.some(c => c.purpose) && cands.some(c => !c.purpose)) {
      // Zweckzutat nur, wenn der Zweck im Schritt vorkommt; sonst meint das Wort die Hauptzutat
      cands = cands.filter(c => (c.purpose ? purposeAt.has(c.idx) : !cands.some(o => o.purpose && purposeAt.has(o.idx))));
    }
    if (!cands.length) return;
    const top = Math.max(...cands.map(c => c.s));
    cands = cands.filter(c => c.s === top);
    // Rueckblickende Erwaehnung: schon in frueherem Schritt zugeordnet -> keine neue Zugabe
    if (earlier && stepIsRetrospective(text, t.start)) {
      if (!earlier.set) earlier.set = stepEarlierIndexes(r, step);
      if (cands.some(c => earlier.set.has(c.idx))) return;
    }
    // Eigenschaftswort direkt davor («braunen Zucker») waehlt die passende Variante
    let bare = false;
    if (cands.length > 1) {
      const prev = ti > 0 ? stepQualStem(toks[ti - 1].w) : '';
      const hasQual = (c) => info.get(c.idx).words.slice(0, -1).some(w => stepQualStem(w) === prev);
      const explicit = prev.length >= 3 ? cands.filter(hasQual) : [];
      if (explicit.length) cands = explicit;
      else {
        const plain = cands.filter(c => info.get(c.idx).words.length <= 1);
        if (plain.length && plain.length < cands.length) cands = plain;
        else if (!plain.length && new Set(cands.map(c => info.get(c.idx).words.join(' '))).size > 1) bare = true;
      }
    }
    perTok.push({ ti, cands: cands.map(c => c.idx), bare });
  });
  // Zweckzutaten, deren Zweck im Schritt steht, aber ohne eigene Erwaehnung des Namens
  purposeAt.forEach((ti, idx) => { if (!perTok.some(p => p.cands.length === 1 && p.cands[0] === idx)) perTok.push({ ti, cands: [idx], bare: false, purposeOnly: true }); });
  // 3. Eindeutige Zutaten sammeln
  const chosen = new Map();   // idx -> erste Erwaehnung (Wortnummer) oder -1
  const note = (idx, ti) => { if (!chosen.has(idx) || (ti >= 0 && (chosen.get(idx) < 0 || ti < chosen.get(idx)))) chosen.set(idx, ti); };
  perTok.filter(p => p.cands.length === 1).forEach(p => note(p.cands[0], p.purposeOnly ? -1 : p.ti));
  // 4. Gruppenabstimmung
  const votes = {};
  chosen.forEach((ti, idx) => { const g = groupOf.get(idx); if (g && !info.get(idx).optional) votes[g] = (votes[g] || 0) + 1; });
  toks.forEach(t => groups.forEach(g => { if (stepWordTokens(g.title).some(w => w.length >= 4 && tokenMatchesKeyword(t.w, w))) votes[g.title] = (votes[g.title] || 0) + 3; }));
  const ranked = Object.entries(votes).sort((a, b) => b[1] - a[1]);
  const winner = ranked.length && (ranked.length === 1 || ranked[0][1] > ranked[1][1]) ? ranked[0][0] : null;
  let ambiguous = false;
  const uncertain = new Set();
  const seenUnresolved = new Set();
  perTok.filter(p => p.cands.length > 1).forEach(p => {
    const key = p.cands.join(',') + '|' + p.bare;
    const list = p.cands.map(idx => all.find(i => i._index === idx));
    const already = p.cands.filter(idx => chosen.has(idx));
    if (already.length === 1) { note(already[0], p.ti); return; }
    // optional gestuetzt? «optional Salz»
    const nearOpt = toks.slice(Math.max(0, p.ti - 2), p.ti + 3).some(t => t.w === 'optional');
    const optCands = p.cands.filter(idx => info.get(idx).optional);
    if (nearOpt && optCands.length === 1) { note(optCands[0], p.ti); return; }
    // beschreibende Woerter («verquirlt») entscheiden zuerst, dann die Gruppe des Schritts
    const described = list.filter(i => stepWordTokens(String(i.name).split(',').slice(1).join(' ') + ' ' + (String(i.name).match(/\(([^)]*)\)/) || ['', ''])[1]).some(w => w.length >= 5 && toks.some(t => t.w === w || (t.w.length >= 6 && w.length >= 6 && t.w.slice(0, 6) === w.slice(0, 6)))));
    if (described.length === 1) { note(described[0]._index, p.ti); return; }
    const inWinner = winner ? list.filter(i => groupOf.get(i._index) === winner) : [];
    if (inWinner.length === 1) { note(inWinner[0]._index, p.ti); return; }
    if (seenUnresolved.has(key)) return;
    seenUnresolved.add(key);
    ambiguous = true;
    if (!p.bare) p.cands.forEach(idx => { uncertain.add(idx); if (!chosen.has(idx)) chosen.set(idx, p.ti); });
  });
  // 5. Optionale Zutaten nur mit Rueckhalt im Schritt
  const items = [];
  chosen.forEach((ti, idx) => {
    const inf = info.get(idx), g = groupOf.get(idx);
    if (inf.optional && ti >= 0 && !uncertain.has(idx)) {
      const near = toks.slice(Math.max(0, ti - 2), ti + 3).some(t => t.w === 'optional');
      if (!near && named && !(winner && g === winner)) return;
    }
    const i = all.find(x => x._index === idx);
    const m = ti >= 0 ? mentionOf(idx, ti) : { _at: -1, _len: 0, _rest: false };
    items.push(decorate(i, { ...m, _ambiguous: uncertain.has(idx), _uncertain: uncertain.has(idx) }));
  });
  items.sort((a, b) => a._index - b._index);
  return { items, fixed: false, ambiguous };
}
// Kompatibel zur bisherigen Signatur (Text statt Schritt-Objekt)
function ingredientsForStep(r, stepOrText) {
  const step = typeof stepOrText === 'string' ? { text: stepOrText } : stepOrText;
  return stepIngredientMatch(r, step).items;
}

/* ---------- Zwischenueberschriften in Schritten (F11) ----------
   Alte Rezepte enthalten Zeilen wie "Speck vorbereiten" als eigenen Schritt. Sie werden nur in der
   ANZEIGE als Zwischentitel ohne Nummer dargestellt; der gespeicherte Text bleibt unveraendert. */
function isHeadingStep(text, nextText) {
  const t = String(text || '').trim();
  if (!t || !nextText) return false;
  if (t.length > 42 || /[.!?;]$/.test(t) || /\d/.test(t)) return false;
  if (/:.+/.test(t)) return false; // "Tipp: Text" ist Inhalt, kein Titel
  return t.replace(/:$/, '').split(/\s+/).length <= 5;
}
function stepEntries(r) {
  const steps = (r.steps || []).filter(s => s && String(s.text || '').trim());
  const out = [];
  steps.forEach((s, i) => {
    const heading = isHeadingStep(s.text, steps[i + 1] && steps[i + 1].text);
    out.push({ step: s, text: s.text, heading, sourceIndex: (r.steps || []).indexOf(s) });
  });
  return out;
}

/* ---------- Ernaehrungskennzeichnung pruefen (F02) ----------
   Vergleicht die gespeicherte Kennzeichnung mit erkennbaren Zutaten. Aendert NICHTS am Rezept;
   liefert nur Hinweise, die in der Oberflaeche angezeigt und bewusst korrigiert werden koennen. */
const DIET_CHECK_MEAT = ['fleisch', 'hackfleisch', 'speck', 'bauchspeck', 'bacon', 'pancetta', 'guanciale', 'schinken', 'salami', 'wurst', 'chorizo',
  'prosciutto', 'lardo', 'coppa', 'pastrami', 'poulet', 'huhn', 'hähnchen', 'haehnchen', 'rind', 'schwein', 'kalb', 'lamm', 'ente', 'pute',
  'truthahn', 'wild', 'hirsch', 'reh', 'cervelat', 'mortadella', 'kebab', 'gelatine'];
const DIET_CHECK_FISH = ['fisch', 'lachs', 'thunfisch', 'sardelle', 'sardellen', 'anchovis', 'crevetten', 'garnelen', 'muscheln', 'scampi', 'kaviar',
  'dorsch', 'kabeljau', 'forelle', 'hering', 'makrele', 'tintenfisch', 'surimi', 'fischsauce'];
const DIET_CHECK_ANIMAL = ['ei', 'eier', 'eigelb', 'eiweiss', 'eiklar', 'milch', 'butter', 'butterschmalz', 'ghee', 'rahm', 'sahne', 'sauerrahm', 'schmand',
  'käse', 'kaese', 'parmesan', 'pecorino', 'grana', 'mozzarella', 'feta', 'gruyère', 'gruyere', 'emmentaler', 'sbrinz', 'cheddar', 'gorgonzola',
  'burrata', 'ricotta', 'mascarpone', 'quark', 'joghurt', 'jogurt', 'honig', 'crème', 'creme', 'kondensmilch', 'molke', 'schmelzkäse'];
function dietFindings(r) {
  const found = { meat: [], fish: [], animal: [] };
  const plantQualifier = /(vegan|pflanzlich|hafer|soja|mandel|kokos|reis-?milch|erbsen)/i;
  realIngredients(r).forEach(i => {
    const toks = stepWordTokens(ingredientText(i));
    const has = (list) => toks.some(t => list.some(w => t === w || (w.length >= 4 && t.length > w.length + 2 && t.endsWith(w)) || (w === 'ei' && (t === 'eier' || t === 'eiern'))));
    if (has(DIET_CHECK_MEAT)) found.meat.push(i.name);
    else if (has(DIET_CHECK_FISH)) found.fish.push(i.name);
    else if (has(DIET_CHECK_ANIMAL) && !plantQualifier.test(i.name)) found.animal.push(i.name);
  });
  return found;
}
function dietConflicts(r) {
  const diet = r.diet || [];
  if (!diet.includes('vegan') && !diet.includes('vegetarisch')) return [];
  const f = dietFindings(r);
  const out = [];
  if (diet.includes('vegan') && (f.meat.length || f.fish.length || f.animal.length)) out.push({ label: 'vegan', items: f.meat.concat(f.fish, f.animal) });
  if (diet.includes('vegetarisch') && (f.meat.length || f.fish.length)) out.push({ label: 'vegetarisch', items: f.meat.concat(f.fish) });
  return out;
}

/* ---------- Zahleneingaben (F04) ----------
   Strenger Parser fuer Eingabefelder: akzeptiert 0,5 / 0.5 / 1/2 / 1 1/2 / ½ / 1½ / 1'000.
   Gibt { value } oder { error } zurueck, nie stillschweigend 0. */
function parseQuantityInput(raw) {
  const s = String(raw === undefined || raw === null ? '' : raw).trim().replace(/[’']/g, '');
  if (!s) return { error: 'Bitte eine Menge eingeben.' };
  const glyph = { '¼': 0.25, '½': 0.5, '¾': 0.75, '⅓': 1 / 3, '⅔': 2 / 3, '⅛': 0.125 };
  let m;
  if ((m = /^(\d+)\s*([¼½¾⅓⅔⅛])$/.exec(s))) return { value: parseInt(m[1], 10) + glyph[m[2]] };
  if (glyph[s] !== undefined) return { value: glyph[s] };
  if ((m = /^(\d+)\s+(\d+)\s*\/\s*(\d+)$/.exec(s))) return Number(m[3]) ? { value: parseInt(m[1], 10) + Number(m[2]) / Number(m[3]) } : { error: 'Division durch null ist nicht möglich.' };
  if ((m = /^(\d+(?:[.,]\d+)?)\s*\/\s*(\d+(?:[.,]\d+)?)$/.exec(s))) { const d = Number(m[2].replace(',', '.')); return d ? { value: Number(m[1].replace(',', '.')) / d } : { error: 'Division durch null ist nicht möglich.' }; }
  if (/^\d+(?:[.,]\d+)?$/.test(s)) return { value: Number(s.replace(',', '.')) };
  if (/^\d{1,3}(?:\.\d{3})+(?:,\d+)?$/.test(s)) return { value: Number(s.replace(/\./g, '').replace(',', '.')) };
  return { error: 'Das ist keine gültige Zahl. Beispiele: 0,5 oder 1/2.' };
}

/* ---------- Entwurf ---------- */
function loadRecipeDraft() { return readJsonKey(RECIPE_DRAFT_KEY, null); }
function saveRecipeDraft(recipe, isNew) {
  const copy = JSON.parse(JSON.stringify(recipe));
  delete copy._importSummary; delete copy._import;
  writeJsonKey(RECIPE_DRAFT_KEY, { recipe: copy, isNew: !!isNew, formStep: state.formStep || 0, savedAt: Date.now() });
}
function clearRecipeDraft() { try { localStorage.removeItem(RECIPE_DRAFT_KEY); } catch (e) {} }

/* ---------- Wochenplan-Eintraege ---------- */
const MEAL_SLOTS = [
  { id: 'breakfast', label: 'Frühstück' },
  { id: 'lunch', label: 'Mittagessen' },
  { id: 'dinner', label: 'Abendessen' },
];
function mealLabel(meal) {
  const m = MEAL_SLOTS.find(x => x.id === meal);
  return m ? m.label : (meal || 'Ohne Zuordnung');
}
// Notizeintrag (ohne Rezept): { id, type:'note', text, meal? }
function isNoteEntry(e) { return !!e && e.type === 'note'; }
const PLAN_NOTE_MAX = 60;
// Was an einem Tag wirklich geplant ist: Rezepte (nur vorhandene) und Notizen. Fuer Startseite «Heute geplant».
function plannedItemsFor(dateKey) {
  return planEntriesFor(dateKey).filter(e => isNoteEntry(e) ? !!String(e.text || '').trim() : (e.recipeId && state.recipes.some(r => r.id === e.recipeId)));
}
// Alte Records ({date, recipeIds}) werden als Eintraege ohne Mahlzeit gelesen.
function planEntriesFor(dateKey) {
  const rec = (state.mealplanRecords || {})[dateKey];
  if (rec && Array.isArray(rec.entries)) return rec.entries;
  return (state.mealplan[dateKey] || []).map((rid, n) => ({ id: `${dateKey}-${n}-${rid}`, recipeId: rid, meal: '', servings: null }));
}
async function savePlanEntries(dateKey, entries) {
  const existing = (state.mealplanRecords || {})[dateKey] || {};
  const record = { ...existing, date: dateKey, entries, recipeIds: entries.filter(e => e && e.recipeId).map(e => e.recipeId), keyVersion: 2 };
  state.mealplanRecords = state.mealplanRecords || {};
  state.mealplanRecords[dateKey] = record;
  state.mealplan[dateKey] = record.recipeIds;
  await dbPutMealplanDay(record);
}

/* ---------- Einkaufsbereiche ---------- */
const SHOP_SECTIONS = ['Gemüse und Früchte', 'Kühlregal', 'Fleisch und Fisch', 'Backzutaten', 'Vorrat', 'Sonstiges'];
const LEGACY_CATEGORY_TO_SECTION = {
  'Obst & Gemüse': 'Gemüse und Früchte', 'Milchprodukte & Eier': 'Kühlregal', 'Tiefkühl': 'Kühlregal',
  'Fleisch & Fisch': 'Fleisch und Fisch', 'Getreide & Backwaren': 'Backzutaten',
  'Konserven & Trockenware': 'Vorrat', 'Gewürze & Öle': 'Vorrat', 'Getränke': 'Sonstiges', 'Sonstiges': 'Sonstiges',
};
// Pasta, Reis und Getreideprodukte gehoeren in den Vorrat, nicht zu den Backzutaten (Mehl, Zucker, Hefe ...)
const SHOP_PANTRY_STAPLE_RE = /spaghetti|pasta|penne|fusilli|tagliatelle|linguine|rigatoni|farfalle|maccheroni|makkaroni|lasagne|nudel|teigwaren|couscous|bulgur|quinoa|polenta|haferflocken|basmati|(^|[^a-zäöü])(reis|hirse|griess|grieß|müesli|muesli|cornflakes)/;
function shopSectionFor(item) {
  if (item.section && SHOP_SECTIONS.includes(item.section)) return item.section;
  if (SHOP_PANTRY_STAPLE_RE.test(String(item.name || '').toLowerCase())) return 'Vorrat';
  const legacy = typeof categorizeIngredient === 'function' ? categorizeIngredient(item.name) : 'Sonstiges';
  return LEGACY_CATEGORY_TO_SECTION[legacy] || 'Sonstiges';
}

/* Fuegt eine vorbereitete Auswahl {name, amount, unit, recipeId, title} der Einkaufsliste hinzu.
   Zusammengefuehrt wird nur bei gleichem Namen (inkl. einfachem Plural) UND kompatibler Einheit,
   sonst entsteht eine eigene Zeile. Quellen bleiben pro Beitrag erhalten, damit der Nutzer eine
   Zusammenfuehrung wieder trennen kann. Gruppentitel kommen hier gar nicht erst an. */
async function addSelectionToShopping(selection) {
  let added = 0, merged = 0, updated = 0;
  const touched = new Set();   // Beitraege, die in diesem Durchlauf neu entstanden oder aktualisiert wurden (nie zweimal anfassen)
  for (const s of selection) {
    if (!s.name || isIngredientHeaderRow(s)) continue;
    const sq = shopQty(s);
    const numeric = qtyIsNumeric(sq);
    const qtyless = !numeric && (s.amount === '' || s.amount == null);
    const source = { recipeId: s.recipeId || null, title: s.title || '', amount: numeric ? sq.min : '', unit: s.unit || '' };
    if (s.ref) { source.ref = s.ref; source.ing = String(s.name).trim().toLowerCase(); }   // Quelle merken: gegen stilles Doppel-Uebernehmen
    if (numeric && sq.max > sq.min) source.amountMax = sq.max;
    // Gleiche Plan-Eintrags-ID, aber andere Menge (Portionen geaendert): bestehenden Beitrag aktualisieren statt addieren
    if (s.update && s.ref) {
      const hit = shoppingFindSourceByRef(s.ref, s.name, touched);
      if (hit && await shoppingUpdateSource(hit.item, hit.source, source, numeric ? sq : null)) { touched.add(hit.source); updated++; continue; }
    }
    const match = numeric ? shoppingFindMatch(s.name, s.unit) : (qtyless ? shoppingFindQtylessMatch(s.name, s.unit) : null);
    if (match) {
      const conv = numeric ? shoppingConvertQty(sq, s.unit, match.unit) : sq;
      if (conv === null) { await pushNewShoppingItem(s, sq, source); touched.add(source); added++; continue; }
      shoppingEnsureSources(match);
      if (numeric) shoppingApplyQty(match, qtyAdd(shopQty(match), conv));
      match.sources.push(source);
      touched.add(source);
      await dbPutShopping(match);
      merged++;
    } else {
      await pushNewShoppingItem(s, numeric ? sq : null, source);
      touched.add(source);
      added++;
    }
  }
  return { added, merged, updated };
}
async function pushNewShoppingItem(s, q, source) {
  const item = { id: uid(), name: s.name, amount: '', unit: s.unit || '', checked: false, recipeId: s.recipeId || null, createdAt: Date.now(), sources: [source] };
  if (q) shoppingApplyQty(item, q);
  const sec = typeof shoppingRememberedSection === 'function' ? shoppingRememberedSection(s.name) : '';
  if (sec) { item.section = sec; item.sectionUser = true; }   // fruehere Wahl des Nutzers fuer diese Zutat
  await dbPutShopping(item);
  state.shopping.push(item);
}
// Baut die Vorschau-Liste fuer das Auswahl-Sheet (ein Rezept, mehrere oder Wochenplan).
function shoppingSelectionFor(recipe, servings, planRef) {
  const ref = planRef ? `${recipe.id}@${planRef}` : recipe.id;   // Rezept-ID (+ Datum:Eintrag beim Wochenplan)
  const factor = servingsFactor(recipe, servings);
  return realIngredients(recipe).map((i, n) => {
    const q = qtyFromIngredient(i);
    const f = qtyIsNumeric(q) ? shopFieldsFromQty(qtyScale(q, factor)) : { amount: '' };
    return {
      key: `${recipe.id}-${n}`, recipeId: recipe.id, ref, title: recipe.title || '', name: i.name.trim(),
      amount: typeof f.amount === 'number' ? f.amount : '', amountMax: f.amountMax, unit: i.unit || '',
      group: i.group || '', selected: true,
    };
  });
}

/* ---------- Kochbuch-Konfiguration ---------- */
function getCookbookConfig() {
  const cfg = cookbookGetRaw();   // Konfiguration des aktiven Kochbuch-Projekts (cookbooks.js)
  const ids = new Set(state.recipes.map(r => r.id));
  const cover = (typeof coverSanitizeConfig === 'function') ? coverSanitizeConfig(cfg && cfg.cover, false) : undefined;
  if (!cfg || !Array.isArray(cfg.items)) {
    // Ohne gespeicherte Auswahl verhaelt sich der Export wie bisher: alle Rezepte (auch ein Stub mit nur Titelblatt-Daten).
    const stub = cfg || {};
    return cookbookApplyTitleSuggestion({ title: stub.title || state.cookbookTitle || '', subtitle: stub.subtitle || '', author: stub.author || '', coverRecipeId: stub.coverRecipeId || '', chapters: stub.chapters || [], items: state.recipes.map(r => ({ recipeId: r.id, chapterId: '' })), isDefault: true, ...(stub.showLogo === false ? { showLogo: false } : {}), ...(stub.printName ? { printName: stub.printName } : {}), ...(stub.titleCleared ? { titleCleared: true } : {}), cover });
  }
  cfg.items = (cfg.items || []).filter(it => ids.has(it.recipeId));
  cfg.chapters = cfg.chapters || [];
  cfg.cover = cover;
  return cookbookApplyTitleSuggestion(cfg);
}
function saveCookbookConfig(cfg) {
  const copy = { ...cfg }; delete copy.isDefault;
  if (copy.titleSuggested) {
    // B10: der Vorschlag (Kochbuchname) wird nie still als eigener Titel gespeichert. Hat der Aufrufer den Titel geändert, gilt seine Eingabe.
    let sug = ''; try { sug = cookbookTitleInfo(cookbookActiveBook()).title; } catch (e) { sug = ''; }
    const t = String(copy.title || '').trim();
    if (t === sug) copy.title = String(cookbookGetRaw().title || '');
    else if (!t) { copy.title = ''; copy.titleCleared = true; }
    else if ('titleCleared' in copy) delete copy.titleCleared;
  } else {
    // eigener Titel bewusst geleert: gemerkt, damit nicht wieder der Kochbuchname erscheint
    const t = String(copy.title || '').trim();
    if (t) { if ('titleCleared' in copy) delete copy.titleCleared; }
    else if (String(cookbookGetRaw().title || '').trim()) copy.titleCleared = true;
  }
  delete copy.titleSuggested;
  cookbookSetRaw(copy);   // schreibt ins aktive Projekt; die alte Einzelkonfiguration bleibt unberuehrt
}
// Reihenfolge fuer den Export: Kapitel in ihrer Reihenfolge, Rezepte ohne Kapitel am Ende.
function cookbookOrderedSections(cfg) {
  const byId = Object.fromEntries(state.recipes.map(r => [r.id, r]));
  const sections = cfg.chapters.map(c => ({ chapter: c, recipes: cfg.items.filter(it => it.chapterId === c.id).map(it => byId[it.recipeId]).filter(Boolean) }));
  const loose = cfg.items.filter(it => !it.chapterId || !cfg.chapters.some(c => c.id === it.chapterId)).map(it => byId[it.recipeId]).filter(Boolean);
  if (loose.length) sections.push({ chapter: null, recipes: loose });
  return sections.filter(s => s.recipes.length);
}
function cookbookWarnings(cfg) {
  const warnings = [];
  const byId = Object.fromEntries(state.recipes.map(r => [r.id, r]));
  if (!cfg.items.length) warnings.push({ level: 'error', text: 'Es ist noch kein Rezept ausgewählt.' });
  if (typeof coverLayout === 'function' && cfg.cover) {
    coverLayout(coverInputFromConfig(cfg)).warnings.forEach(w => warnings.push({ level: (!w.kind || w.kind === 'cut' || w.kind === 'outside') ? 'error' : 'warn', text: 'Titelblatt: ' + w.message }));
  }
  if (cfg.items.length > 40) warnings.push({ level: 'warn', text: `Ein Kochbuch mit ${cfg.items.length} Rezepten braucht beim Erstellen einige Minuten und viel Speicher. Teile es bei Bedarf in mehrere Bücher auf.` });
  cfg.items.forEach(it => {
    const r = byId[it.recipeId]; if (!r) return;
    const t = r.title || 'Ohne Titel';
    if (!realIngredients(r).length) warnings.push({ level: 'warn', text: `„${t}“ hat keine Zutaten.` });
    if (!(r.steps || []).some(s => (s.text || '').trim())) warnings.push({ level: 'warn', text: `„${t}“ hat keine Zubereitungsschritte.` });
    if ((r.steps || []).length > 12 || realIngredients(r).length > 22) warnings.push({ level: 'info', text: `„${t}“ ist lang und wird über mehrere Seiten gesetzt.` });
    if (!r.image && !r.imageId) warnings.push({ level: 'info', text: `„${t}“ hat kein Foto, die Seite wird ohne Bild gestaltet.` });
    if (typeof recipeIssuesSummary === 'function') { const w = recipeIssuesSummary(r); if (w) warnings.push({ level: 'info', text: w }); }
  });
  cfg.chapters.forEach(c => { if (!cfg.items.some(it => it.chapterId === c.id)) warnings.push({ level: 'info', text: `Kapitel „${c.name}“ ist leer und wird übersprungen.` }); });
  if (cfg.coverRecipeId) {
    const r = byId[cfg.coverRecipeId];
    if (!r || (!r.image && !r.imageId)) warnings.push({ level: 'warn', text: 'Das gewählte Titelbild ist nicht mehr verfügbar.' });
  }
  return warnings;
}
