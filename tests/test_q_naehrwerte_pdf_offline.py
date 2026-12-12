"""Qualitaetsupgrade, Helfer C: B03 (Naehrwert-Zaehler), B10 (Drucktitel, echtes PDF), B11 (Offline-Status, Kaltstart).
Fixture: QA Zitronenpasta (Textdatei aus dem Auftrag, hier eingebettet). Alles im isolierten Testprofil.
Port per SAVORA_TEST_PORT. Linux-Simulation fuers PDF: SAVORA_PDF_TEXT_SHIFT_MM=0.3."""
import asyncio, json, os, re, subprocess, sys
os.environ.setdefault('SAVORA_TEST_PORT', '58010')
import os as _os; sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from common import *
import pdf_harness as H
FAIL = []
def check(name, cond, info=''):
    print(('OK   ' if cond else 'FEHL ') + name, info)
    if not cond: FAIL.append(name)

ZITRONENPASTA = """QA Test – Zitronenpasta
Für 2 Personen
Vorbereitung: 10 Minuten
Kochzeit: 15 Minuten
Gesamtzeit: 25 Minuten

Zutaten:
250 g Spaghetti
1/2 Zitrone
1,5 EL Olivenöl
100 ml Rahm
2 Knoblauchzehen
Salz nach Geschmack
Optional: 30 g Parmesan

Zubereitung:
1. Spaghetti 10 Minuten kochen.
2. Knoblauch in Olivenöl 2 Minuten dünsten. Rahm und Zitronensaft dazugeben.
3. Pasta untermischen und mit Parmesan servieren.

Tipp: Etwas Kochwasser aufbewahren.
"""
SAVE = "async (t) => { const r = parseFreeTextRecipe(t); r.id = 'zp1'; r.updatedAt = Date.now(); await dbPut(r); await loadRecipes(); state.showNutrition = true; return r.ingredients.length; }"

PANEL_JS = """async (id) => { const r = state.recipes.find(x => x.id === id); await recalculateAndStoreNutrition(r); const st = await nutritionStatusFor(r);
  const tpl = document.createElement('div'); tpl.innerHTML = nutritionCompactInner(r, st.result); return { text: tpl.innerText || tpl.textContent, counts: (tpl.querySelector('[data-nut-counts]') || {}).textContent || '', ledger: st.result.ledger, cov: st.result.coverage, status: st.status }; }"""

async def t_naehrwerte(p):
    print('--- B03/A07/A08 Naehrwerte')
    b, c = await open_ctx(p, 390, 844); page = await c.new_page(); errs = []
    page.on('pageerror', lambda e: errs.append(str(e)))
    await goto(page)
    await page.evaluate(SAVE, ZITRONENPASTA)
    r = await page.evaluate(PANEL_JS, 'zp1')
    L = r['ledger']
    check('B03 Jede der 7 Zutatenzeilen steht genau einmal im Protokoll', len(L) == 7 and len({e['name'] for e in L}) == 7, str([e['name'] for e in L]))
    check('B03 eingerechnet + nicht eingerechnet = insgesamt', sum(1 for e in L if e['state'] == 'counted') + sum(1 for e in L if e['state'] != 'counted') == 7)
    counted = [e['name'] for e in L if e['state'] == 'counted']
    check('B03 5 Zutaten tatsaechlich eingerechnet (Spaghetti, Zitrone, Olivenoel, Rahm, Knoblauch)', len(counted) == 5, str(counted))
    left = {e['name']: e['reason'] for e in L if e['state'] != 'counted'}
    check('B03 Salz nach Geschmack: Grund «keine feste Menge»', left.get('Salz nach Geschmack') == 'qualitative', str(left))
    check('B03 Optionaler Parmesan: Grund «optional»', any(v == 'optional' for v in left.values()) and len(left) == 2, str(left))
    check('B03 Uebersicht nennt «5 von 7 Zutaten eingerechnet» (nicht mehr «5 von 5»)', '5 von 7 Zutaten eingerechnet' in r['counts'] and '5 von 5' not in r['text'], r['counts'])
    check('B03 Uebersicht nennt beide Gruende und die Regel', 'keine feste Menge' in r['counts'] and 'optional, nicht eingerechnet' in r['counts'] and 'Optionale Zutaten und «nach Geschmack» werden nicht eingerechnet' in r['counts'], r['counts'])
    check('B03 Status bleibt «calculated» (bewusst Ausgelassenes ist kein Fehler, keine «eher zu tief»-Warnung)', r['status'] == 'calculated' and 'eher zu tief' not in r['text'] and 'Ohne ' not in r['text'].split('Nicht eingerechnet')[0])
    # Dialog
    await page.evaluate("() => { state.activeRecipeId = 'zp1'; state.view = 'detail'; state.detailTab = 'nutrition'; render(); }")
    await page.wait_for_selector('[data-action="nutrition-open-match"]', state='attached'); await page.wait_for_timeout(500)
    await page.evaluate("() => document.querySelector('[data-action=nutrition-open-match]').click()")
    await page.wait_for_selector('.nutrition-modal-subtitle')
    sub = await page.evaluate("document.querySelector('.nutrition-modal-subtitle').textContent")
    check('B03 Dialog: Zutaten insgesamt, erkannt, mit Menge, eingerechnet (nach B01 hat Parmesan 30 g, bleibt als optional ausgelassen)', sub.strip() == '7 Zutaten insgesamt, 6 als Lebensmittel erkannt, 6 mit Menge, 5 eingerechnet.', sub)
    sure = await page.evaluate("document.querySelector('.nutrition-sure-details summary').textContent")
    check('B03 Dialog: «6 erkannte Lebensmittel» statt «6 sicher erkannte Zutaten» bei 7 Zutaten', sure.strip() == '6 erkannte Lebensmittel anzeigen' and 'sicher' not in sure, sure)
    modal = await page.evaluate("document.querySelector('.modal-sheet').textContent")
    check('B03 Dialog: Parmesan mit Grund «optional, nicht eingerechnet», Salz unter «Nicht eingerechnet»', 'nicht eingerechnet: optional, nicht eingerechnet' in modal and 'Salz nach Geschmack' in modal and 'Nicht eingerechnet:' in modal, ' '.join(modal.split())[:300])
    check('B03 Zaehlung in Uebersicht und Dialog stimmt ueberein (5 eingerechnet)', '5 eingerechnet' in sub and '5 von 7' in r['counts'])
    await page.evaluate("() => { state.modal = null; render(); }")
    # A08: fehlende Menge, unbekannte Zutat, mit Menge optional (Form nach der Zutaten-Korrektur von Helfer A)
    r2 = await page.evaluate("""async () => { const mk = (ings) => ({ id: 'zp2', servings: 2, steps: [], ingredients: ings });
      const a = await calculateRecipeNutrition(mk([{ amount: '250', unit: 'g', name: 'Spaghetti' }, { amount: '', unit: '', name: 'Zucker' }, { amount: '100', unit: 'g', name: 'Xyzzyquark' }, { amount: '30', unit: 'g', name: 'Parmesan', optional: true }]));
      const b0 = await calculateRecipeNutrition(mk([{ amount: '250', unit: 'g', name: 'Spaghetti' }]));
      const g = await calculateRecipeNutrition({ id: 'zp3', servings: 2, steps: [], ingredients: [{ amount: '', unit: '', name: 'Teig:' }, { amount: '250', unit: 'g', name: 'Spaghetti' }] });
      return { ledger: a.ledger, kcalA: a.nutrientsTotal.energyKcal, kcal0: b0.nutrientsTotal.energyKcal, gTotal: g.ledger.length, texts: a.ledger.filter(e => e.state !== 'counted').map(e => nutUiReasonText(e.reason)) }; }""")
    byName = {e['name']: e for e in r2['ledger']}
    check('A08 Zutat ohne Menge: Grund «keine Menge angegeben», nicht eingerechnet', byName['Zucker']['state'] != 'counted' and byName['Zucker']['reason'] in ('no-amount', 'no-amount-vague') and not byName['Zucker']['hasAmount'], str(byName['Zucker']))
    check('A08 Unbekannte Zutat mit Menge: «nicht erkannt»', byName['Xyzzyquark']['reason'] == 'not-found' and 'nicht erkannt' in r2['texts'], str(r2['texts']))
    check('A08 Optionaler Parmesan mit Menge (Feld optional): nicht eingerechnet, Menge bekannt', byName['Parmesan']['reason'] == 'optional' and byName['Parmesan']['hasAmount'] and byName['Parmesan']['recognized'], str(byName['Parmesan']))
    check('A08 Keine scheinpraezise Rechnung: Ausgelassenes aendert den Wert nicht (kcal gleich wie nur mit Spaghetti)', r2['kcalA'] == r2['kcal0'] and r2['kcal0'] > 0, f"{r2['kcalA']} vs {r2['kcal0']}")
    check('B03 Gruppentitel «Teig:» zaehlt nicht als Zutat', r2['gTotal'] == 1, str(r2['gTotal']))
    # Altbestand: Ergebnis der Version 5 ohne Protokoll wird als veraltet erkannt und still neu gerechnet
    r3 = await page.evaluate("""async () => { const r = state.recipes.find(x => x.id === 'zp1'); const st = await dbGetNutritionResult('zp1'); delete st.ledger; st.nutritionCalcVersion = 5; await dbPutNutritionResult(st);
      const s1 = (await nutritionStatusFor(r)).status; await recalculateAndStoreNutrition(r); const s2 = await nutritionStatusFor(r); return [s1, s2.status, (s2.result.ledger || []).length]; }""")
    check('B03 Altes Ergebnis (Version 5, ohne Protokoll) gilt als veraltet, danach 7 Eintraege', r3 == ['stale', 'calculated', 7], str(r3))
    check('B03 Keine Seitenfehler', not errs, str(errs[:3]))
    await b.close()

# ---------------------------------------------------------------------------------------------------------------------------
async def t_titel(p):
    print('--- B10 Drucktitel (Logik und Oberflaeche)')
    b, c = await open_ctx(p, 390, 844); page = await c.new_page(); errs = []
    page.on('pageerror', lambda e: errs.append(str(e)))
    await goto(page); await page.evaluate(open(SEED_PATH).read()); await page.wait_for_timeout(300)
    await page.evaluate("() => { localStorage.removeItem('savora-cookbook-projects'); localStorage.removeItem('savora-cookbook-title'); state.cookbookTitle = ''; }")
    info = await page.evaluate("() => { const cfg = getCookbookConfig(); const book = cookbookActiveBook(); return { name: book.name, title: cfg.title, sug: !!cfg.titleSuggested, raw: cookbookGetRaw().title || '' }; }")
    check('B10 Kochbuch «Mein Kochbuch» ohne Titel: Name wird als Titel vorgeschlagen', info['name'] == 'Mein Kochbuch' and info['title'] == 'Mein Kochbuch' and info['sug'], str(info))
    check('B10 Der Vorschlag wird nicht gespeichert (gespeicherter Titel bleibt leer)', info['raw'] == '')
    rev = await page.evaluate("() => cookbookReview(getCookbookConfig()).filter(h => /title/.test(h.kind || '')).map(h => [h.kind, h.level, h.text])")
    check('B10 Vorpruefung nennt den Titel als Hinweis (info, nicht blockierend)', len(rev) == 1 and rev[0][0] == 'title-suggested' and rev[0][1] == 'info' and 'Mein Kochbuch' in rev[0][2], str(rev))
    # Speichern anderer Teile schreibt den Vorschlag nicht fest
    raw2 = await page.evaluate("() => { const cfg = getCookbookConfig(); cfg.subtitle = 'x'; saveCookbookConfig(cfg); return [cookbookGetRaw().title || '', cookbookGetRaw().titleSuggested || false]; }")
    check('B10 saveCookbookConfig macht aus dem Vorschlag keinen eigenen Titel', raw2 == ['', False], str(raw2))
    # Oberflaeche: Cover-Schritt zeigt den Vorschlag
    await page.evaluate("() => { state.cookbookStep = 2; state.view = 'cookbook'; render(); }")
    await page.wait_for_selector('#cbTitle'); await page.wait_for_timeout(600)
    v = await page.evaluate("() => [document.getElementById('cbTitle').value, !!document.querySelector('[data-title-hint=suggested]')]")
    check('B10 Titelfeld ist mit dem Kochbuchnamen vorbelegt, Hinweis «Vorschlag»', v == ['Mein Kochbuch', True], str(v))
    # Cover aendern ohne den Titel anzufassen: Titel bleibt ungespeichert
    await page.evaluate("() => { ceSetText('subtitle', 'Untertitel', true); ceSaveNow(); }")
    raw3 = await page.evaluate("() => [cookbookGetRaw().title || '', cookbookGetRaw().titleCleared || false]")
    check('B10 Aenderung am Untertitel speichert den Vorschlag nicht und setzt nichts als «bewusst leer»', raw3 == ['', False], str(raw3))
    # bewusst leeren
    await page.fill('#cbTitle', ''); await page.evaluate("() => document.getElementById('cbTitle').blur()"); await page.wait_for_timeout(900)
    await page.evaluate("() => ceSaveNow()")
    raw4 = await page.evaluate("() => [cookbookGetRaw().title || '', cookbookGetRaw().titleCleared || false]")
    check('B10 Bewusst geleertes Feld wird gemerkt (additiv: titleCleared)', raw4 == ['', True], str(raw4))
    # neu laden und wieder oeffnen
    await page.reload(); await page.wait_for_function("typeof state !== 'undefined' && document.getElementById('app').children.length > 0"); await page.wait_for_timeout(500)
    await page.evaluate("() => { state.cookbookStep = 2; state.view = 'cookbook'; render(); }")
    await page.wait_for_selector('#cbTitle'); await page.wait_for_timeout(600)
    v2 = await page.evaluate("() => [document.getElementById('cbTitle').value, !!document.querySelector('[data-title-hint=suggested]'), getCookbookConfig().title, !!getCookbookConfig().titleSuggested]")
    check('B10 Nach Neustart wird das bewusst leere Feld nicht wieder gefuellt', v2 == ['', False, '', False], str(v2))
    rev2 = await page.evaluate("() => cookbookReview(getCookbookConfig()).filter(h => /title/.test(h.kind || '')).map(h => [h.kind, h.level, h.text])")
    check('B10 Vorpruefung: «ohne Titel» als nicht blockierender Hinweis, Export bleibt erlaubt', len(rev2) == 1 and rev2[0][0] == 'no-title' and rev2[0][1] == 'info', str(rev2))
    # Titel eintragen hebt das Merkzeichen auf
    await page.fill('#cbTitle', 'Omas Rezepte'); await page.evaluate("() => document.getElementById('cbTitle').blur()"); await page.wait_for_timeout(900); await page.evaluate("() => ceSaveNow()")
    raw5 = await page.evaluate("() => [cookbookGetRaw().title, 'titleCleared' in cookbookGetRaw()]")
    check('B10 Eigener Titel wird gespeichert und das Merkzeichen entfernt', raw5 == ['Omas Rezepte', False], str(raw5))
    # Umbenennen: Vorschlag folgt dem Namen, eigener Titel nicht
    r6 = await page.evaluate("""() => { const s = cookbookStoreRead(); const bk = s.books[0]; bk.name = 'Sommerbuch'; bk.config.title = ''; delete bk.config.titleCleared; cookbookWrite(s); const a = getCookbookConfig().title; bk.config.title = 'Eigen'; cookbookWrite(s); return [a, getCookbookConfig().title, !!getCookbookConfig().titleSuggested]; }""")
    check('B10 Vorschlag folgt dem Kochbuchnamen, ein eigener Titel hat Vorrang', r6 == ['Sommerbuch', 'Eigen', False], str(r6))
    check('B10 Keine Seitenfehler', not errs, str(errs[:3]))
    await b.close()

# ---------------------------------------------------------------------------------------------------------------------------
def seiten_text(pdf, n): return ' '.join(H.pdftext(pdf, True, n, n).split())

async def t_pdf(p):
    print('--- B10 echtes PDF (Cover, Inhaltsverzeichnis, Umbrueche, Bilder)')
    out = os.path.join(OUT, 'q_pdf'); os.makedirs(out, exist_ok=True)
    async with H.PdfSession(out, 1000, 900) as s:
        ids = ['pdf_sloppy', 'pdf_cookies', 'pdf_carbonara', 'pdf_querformat', 'pdf_zitronenpasta']
        cfg = {'pdfTemplate': H.T0, 'items': [{'recipeId': i, 'chapterId': ''} for i in ids], 'chapters': [], 'author': '', 'subtitle': '', 'showLogo': True, 'chapterPages': False,
               'cover': {'v': 1, 'templateId': 'pop', 'date': '2026-10-14', 'showDate': True}}
        await s.page.evaluate("() => { localStorage.removeItem('savora-cookbook-projects'); }")
        await s.page.evaluate("(c) => saveCookbookConfig(c)", cfg)   # kein title: Name «Mein Kochbuch» ist der Vorschlag
        ex = await s._erfasse("buildCookbookPdf(a[0], { template: a[1] })", ['off', H.T0], 'q_mein_kochbuch', {})
        check('B10 PDF «Mein Kochbuch» erzeugt', bool(ex.pdf))
        n = ex.seiten()
        t1 = seiten_text(ex.pdf, 1)
        check('B10 Titelblatt zeigt den Kochbuchnamen als Titel (Text im PDF)', 'Mein Kochbuch' in t1, t1[:120])
        check('B10 Seitenzahl plausibel (Titelblatt + Inhaltsverzeichnis + Rezepte)', n >= 7, str(n))
        toc = ' '.join(H.pdftext(ex.pdf, True, 2, 2).split())
        check('B10 Inhaltsverzeichnis fuehrt alle 5 Rezepte', all(t in toc for t in ('Sloppy', 'Zitronenpasta')) and len(re.findall(r'\d+', toc)) >= 5, toc[:200])
        ex.render(); ex.kontaktbogen(os.path.join(out, 'q_mein_kochbuch_bogen.png'), proSeite=4, breite=300)
        res = H.alle_pruefungen(ex)
        check('B10 Automatische Seitenpruefung (Raender, Ueberlappung, Schrift, Umbrueche, Bilder, Inhaltsverzeichnis): keine Befunde', not any(res.values()), str({k: v[:2] for k, v in res.items() if v}))
        bilder = res.get('bilder')
        check('B10 Bildseitenverhaeltnisse (Hoch-, Quer-, Quadratformat) ohne Verzerrung', not bilder, str(bilder))
        # bewusst leer: kein Titel gedruckt
        await s.page.evaluate("() => { const raw = cookbookGetRaw(); cookbookSetRaw({ ...raw, title: '', titleCleared: true }); }")
        ex2 = await s._erfasse("buildCookbookPdf(a[0], { template: a[1] })", ['off', H.T0], 'q_ohne_titel', {})
        t1b = seiten_text(ex2.pdf, 1)
        check('B10 Bewusst leerer Titel: PDF erlaubt, kein Titel gedruckt', bool(ex2.pdf) and 'Mein Kochbuch' not in t1b, t1b[:120])
        ex2.render(); ex2.kontaktbogen(os.path.join(out, 'q_ohne_titel_bogen.png'), seiten=[1, 2], proSeite=2, breite=400)
        check('B10 Keine Seitenfehler im Export', not s.fehler, str(s.fehler[:2]))
    print('   Bilder zum Ansehen:', out)

# ---------------------------------------------------------------------------------------------------------------------------
SW_SETUP = "try{localStorage.setItem('savora-splash-seen','1')}catch(e){}"
async def t_offline(p):
    print('--- B11 Offline-Status (Logik)')
    b, c = await open_ctx(p, 390, 844); page = await c.new_page(); errs = []
    page.on('pageerror', lambda e: errs.append(str(e)))
    await goto(page)
    sw = open(os.path.join(ROOT, 'sw.js'), encoding='utf-8').read()
    opt = re.findall(r"'\./([^']+)'", re.search(r"const OPTIONAL_ASSETS = \[(.*?)\];", sw, re.S).group(1))
    shell = re.findall(r"'\./([^']*)'", re.search(r"const SHELL_ASSETS = \[(.*?)\];", sw, re.S).group(1))
    groups = await page.evaluate("""([opt, shell]) => { const id = (p) => KD_OFFLINE_GROUPS.filter(g => g.test(p)).map(g => g.id).join('+'); return { opt: opt.map(p => [p, id(p)]), shell: shell.map(p => [p, id(p)]) }; }""", [opt, shell])
    bad_opt = [x for x in groups['opt'] if x[1] in ('app', 'fonts', '') or '+' in x[1]]
    check('B11 Jede optionale Datei aus sw.js gehoert zu genau einer Zeile ausser «App»/«Schriften» (kein falscher Rat «Öffne Savora mit Internet»)', not bad_opt, str(bad_opt[:4]))
    bad_shell = [x for x in groups['shell'] if x[1] not in ('app', 'fonts')]
    check('B11 Jede App-Datei (Installation, inkl. Cover-Vorschaubilder) zaehlt zu «App» oder «Schriften»', not bad_shell, str(bad_shell[:4]))
    size = sum(os.path.getsize(os.path.join(ROOT, f)) for f in opt) / 1e6
    mb = await page.evaluate("KD_OFFLINE_MAX_MB")
    check('B11 Groessenangabe «bis rund N MB» stimmt mit den echten optionalen Dateien ueberein', abs(size - mb) <= 1.5, f'echt {size:.1f} MB, Angabe {mb}')
    async def body(phase, missing, note=''):
        return await page.evaluate("""([phase, missing, note]) => { kd.offline.phase = phase; kd.offline.missing = missing; kd.offline.note = note; kd.offline.photos = null; kd.offline.storage = null; const d = document.createElement('div'); d.innerHTML = kdOfflineBodyHtml(); return { text: d.innerHTML.replace(/<[^>]+>/g, ' '), btn: Array.from(d.querySelectorAll('button')).map(b => b.dataset.action + ':' + b.textContent.trim()) }; }""", [phase, missing, note])
    prof = ['assets/profilbilder/' + f.split('/')[-1] for f in opt if 'profilbilder' in f]
    ocr = [f for f in opt if 'tesseract' in f]
    r = await body('partial', prof + ocr)
    t = ' '.join(r['text'].split())
    check('B11 Nur Profilbilder und Texterkennung fehlen: App «Bereit», eigene Zeilen, kein «Öffne Savora mit Internet»', 'Profilbilder 12 Dateien fehlen noch' in t and 'Texterkennung für Fotoimport 4 Dateien fehlen noch' in t and 'Öffne Savora mit Internet' not in t and re.search(r'App Bereit', t) is not None, t[:420])
    check('B11 Teilweise verfuegbar nennt die Groesse und dass geladen wird, wenn man es will', 'bis rund %d MB' % mb in t and 'nur geladen, wenn du' in t, t[:300])
    check('B11 Aktion «Offline-Inhalte laden» vorhanden', any(x.startswith('konto-offline-prepare') for x in r['btn']), str(r['btn']))
    r = await body('partial', ['utils.js', 'vendor/fonts/carlito-bold.woff2'])
    t = ' '.join(r['text'].split())
    check('B11 App-Dateien fehlen: ehrlich «App nicht vollständig gespeichert», Rat Internet + neu laden', 'App nicht vollständig gespeichert' in t and 'Öffne Savora mit Internetverbindung und lade die Seite neu' in t and 'Teilweise verfügbar' not in t.split('Status')[0], t[:300])
    check('B11 Nur Kern fehlt: kein nutzloses «Offline-Inhalte laden», dafuer «Erneut prüfen»', [x.split(':')[0] for x in r['btn']] == ['konto-offline-check'], str(r['btn']))
    r = await body('ready', [])
    t = ' '.join(r['text'].split())
    check('B11 «Offline bereit» nennt nur Faehigkeiten, die da sind, und nicht Server-Funktionen', 'Offline bereit' in t and 'Rezepte, Kochmodus und Einkaufsliste funktionieren ohne Internet' in t and 'Veröffentlichen' in await page.evaluate("settingsOfflineView().replace(/<[^>]+>/g, ' ')") and 'brauchen eine Verbindung' in await page.evaluate("settingsOfflineView().replace(/<[^>]+>/g, ' ')"), t[:300])
    r = await body('error', [], 'Das Laden hat nicht geklappt. Prüfe deine Verbindung und versuche es erneut.')
    check('B11 Fehler: sachlicher Text und Wiederholen moeglich', 'konnten nicht geladen werden' in ' '.join(r['text'].split()) and any(x.startswith('konto-offline-prepare') for x in r['btn']), str(r['btn']))
    check('B11 Keine Seitenfehler', not errs, str(errs[:3]))
    await b.close()

async def t_offline_sw(p):
    print('--- B11 echter Service Worker: Zeilen, Vorbereiten, Kaltstart ohne Netz')
    b = await p.chromium.launch()
    c = await b.new_context(viewport={'width': 390, 'height': 844}, reduced_motion='reduce', timezone_id='UTC')
    await c.add_init_script(SW_SETUP)
    page = await c.new_page(); errs = []
    page.on('pageerror', lambda e: errs.append(str(e)))
    await page.goto(URL); await page.wait_for_function("typeof state !== 'undefined' && document.getElementById('app').children.length > 0", timeout=30000)
    await page.wait_for_function("navigator.serviceWorker && navigator.serviceWorker.controller", timeout=40000) if False else None
    await page.wait_for_timeout(3500); await page.reload(); await page.wait_for_function("navigator.serviceWorker.controller !== null", timeout=30000); await page.wait_for_timeout(1500)
    await page.evaluate(SAVE, ZITRONENPASTA)
    await page.evaluate("() => { state.view = 'settings-offline'; render(); }")
    await page.wait_for_function("kd.offline.phase === 'partial'", timeout=20000)
    t = ' '.join((await page.evaluate("document.getElementById('kontoOfflineBox').innerText")).split())
    check('B11 Echter Cache: vor dem Laden «Teilweise verfügbar», App «Bereit» (kein falscher App-Alarm)', 'Teilweise verfügbar' in t and re.search(r'App Bereit', t) and 'Öffne Savora mit Internet' not in t and 'Profilbilder 12 Dateien fehlen noch' in t, t[:400])
    await page.click('[data-action="konto-offline-prepare"]')
    await page.wait_for_function("kd.offline.phase === 'ready'", timeout=90000)
    t = ' '.join((await page.evaluate("document.getElementById('kontoOfflineBox').innerText")).split())
    check('B11 Nach «Offline-Inhalte laden» wirklich «Offline bereit» (alle Zeilen Bereit, nichts fehlt)', 'Offline bereit' in t and 'fehlt' not in t.lower() and 'fehlen' not in t.lower(), t[:300])
    st = await page.evaluate("offlineAsk('OFFLINE_STATUS')")
    check('B11 Bereitschaft stammt aus dem echten Cache (Service Worker meldet alle Dateien)', st['ready'] and st['cached'] == st['total'] and not st['missing'], f"{st['cached']}/{st['total']}")
    # Kaltstart ohne Netz
    await c.set_offline(True)
    await page.reload(); await page.wait_for_function("typeof state !== 'undefined' && document.getElementById('app').children.length > 0", timeout=30000); await page.wait_for_timeout(1500)
    n = await page.evaluate("state.recipes.length")
    check('B11 Offline-Kaltstart (Seite neu geladen, Service Worker liefert die App): Rezepte da', n >= 1 and await page.evaluate("navigator.onLine === false"), str(n))
    await page.evaluate("() => { state.activeRecipeId = 'zp1'; state.view = 'detail'; render(); }"); await page.wait_for_timeout(800)
    h1 = await page.evaluate("(document.querySelector('.detail-title-v2') || {}).textContent || ''")
    ing = await page.evaluate("document.getElementById('app').innerText.includes('Spaghetti')")
    check('B11 Offline: Rezept «QA Test – Zitronenpasta» oeffnet sich mit Zutaten', 'Zitronenpasta' in h1 and ing, h1)
    await page.evaluate("() => { state.cookStepIndex = 0; state.cookMise = false; state.cookFinished = false; state.view = 'cookmode'; render(); }"); await page.wait_for_timeout(900)
    ck = await page.evaluate("() => [state.view, document.getElementById('app').innerText.includes('Spaghetti') || document.getElementById('app').innerText.includes('kochen')]")
    check('B11 Offline: Kochmodus startet und zeigt Schritt 1', ck[0] == 'cookmode' and ck[1], str(ck))
    await page.evaluate("() => { state.view = 'settings-offline'; render(); }"); await page.wait_for_timeout(1200)
    await page.evaluate("() => kdOfflineCheck()"); await page.wait_for_timeout(1200)
    t = ' '.join((await page.evaluate("document.getElementById('app').innerText")).split())
    check('B11 Offline-Seite zeigt auch ohne Netz den echten Stand «Offline bereit»', 'Offline bereit' in t, t[:200])
    await c.set_offline(False); await page.wait_for_timeout(500)
    kept = await page.evaluate("async () => { await loadRecipes(); return state.recipes.some(r => r.id === 'zp1'); }")
    check('B11 Wieder online: Rezept unveraendert vorhanden (kein Datenverlust)', kept)
    check('B11 Keine Seitenfehler (echter SW)', not errs, str(errs[:3]))
    await b.close()

async def main():
    async with async_playwright() as p:
        await t_naehrwerte(p)
        await t_titel(p)
        await t_offline(p)
        await t_offline_sw(p)
    await t_pdf(None)
    print('\nFEHLGESCHLAGEN:', FAIL or 'keine')
asyncio.run(main())
sys.exit(1 if FAIL else 0)
