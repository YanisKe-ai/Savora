"""Qualitätsupgrade (run_id qualitaetsupgrade-20261212), Teil Integrator: B09 kompakte Import-Prüfung, B13 Rezepttext teilen/kopieren,
B14 «Heute» im Wochenplan, Belege für B07/B08 (Kochmodus: ein Timerbereich mit Pause, kein Mengeneinschub im Kochmodus-Text)."""
import asyncio, os, sys
os.environ.setdefault('SAVORA_TEST_PORT', '64900')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
FAIL = []
def check(name, cond, info=''):
    print(('OK   ' if cond else 'FEHL ') + name, info)
    if not cond: FAIL.append(name)

FIX = """QA Test – Zitronenpasta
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

Tipp: Etwas Kochwasser aufbewahren."""

async def main():
    async with async_playwright() as p:
        b, ctx = await open_ctx(p, 390, 844)
        await ctx.grant_permissions(['clipboard-read', 'clipboard-write'])
        page = await ctx.new_page(); errs = []
        page.on('pageerror', lambda e: errs.append(str(e)))
        await goto(page)
        ev = page.evaluate
        # ---------- B09 Import-Prüfung ----------
        await ev("() => { state.view = 'paste-import'; render(); }"); await page.wait_for_selector('#pasteText')
        await page.fill('#pasteText', FIX)
        await page.click('[data-action="do-paste-import"]'); await page.wait_for_selector('.import-summary')
        sm = await ev("""() => { const s = document.querySelector('.import-summary'); return { h: s.getBoundingClientRect().height, found: (s.querySelector('.import-found') || {}).innerText || '', rows: s.querySelectorAll('.import-rows .import-row').length, ok: s.querySelectorAll('.import-row--ok').length, raw: !!s.querySelector('.import-raw'), txt: s.innerText }; }""")
        check('B09: Erkanntes in einer kompakten Zeile, keine «Erkannt»-Liste', 'Titel' in sm['found'] and 'Schritte' in sm['found'] and sm['ok'] == 0, sm['found'][:120])
        check('B09: Prüfansicht höchstens drei Viertel des Bildschirms (vorher rund 900 px), Original zugänglich', sm['h'] < 844 * 0.75 and sm['raw'], sm['h'])
        check('B09: Gesamtzeit und Teilzeiten bleiben sichtbar', 'Gesamtzeit 25 Min.' in sm['txt'] and 'Vorbereitung 10 Min.' in sm['txt'], sm['txt'][:200])
        title_before = await ev("() => document.querySelector('#title, input[name=\"title\"], .form-main input[type=\"text\"]').value")
        go = await ev("() => !!document.querySelector('.import-summary [data-action=\"form-goto-step\"]')")
        if go:
            await page.click('.import-summary [data-action="form-goto-step"]'); await page.wait_for_timeout(300)
            await page.click('[data-action="form-goto-step"][data-idx="0"]'); await page.wait_for_timeout(300)
            title_after = await ev("() => document.querySelector('#title, input[name=\"title\"], .form-main input[type=\"text\"]').value")
            check('B09: Sprung zu einem Prüfpunkt und zurück verliert keine Eingaben', title_before == title_after and bool(title_after), [title_before, title_after])
        # ---------- B13 Rezepttext ----------
        await ev("() => { const r = emptyRecipe(); r.id = 'q_txt'; r.title = 'Testsuppe'; r.servings = 2; r.source = 'Omas Heft'; r.notes = 'Heiss servieren.'; r.ingredients = [{ amount: '1', unit: 'l', name: 'Wasser' }, { amount: '', unit: '', name: 'Salz' }]; r.steps = [{ text: 'Wasser kochen.' }, { text: 'Salzen.' }]; return dbPut(r).then(() => loadRecipes()).then(() => { state.activeRecipeId = 'q_txt'; state.view = 'detail'; render(); }); }")
        await page.wait_for_selector('[data-action="open-share-menu"]')
        await page.click('[data-action="open-share-menu"]'); await page.wait_for_selector('[data-action="share-recipe-text"]')
        await page.click('[data-action="share-recipe-text"]')
        await page.wait_for_function("() => document.querySelector('.toast') && /kopiert/.test(document.querySelector('.toast').innerText)", timeout=5000)
        clip = await ev("() => navigator.clipboard.readText()")
        check('B13: Rezepttext mit Titel, Portionen, Zutaten, Schritten, Notiz und Quelle kopiert', all(x in clip for x in ['Testsuppe', 'Für 2 Portionen', '- 1 l Wasser', '- Salz', '1. Wasser kochen.', 'Heiss servieren.', 'Quelle: Omas Heft']), clip)
        pub = await ev("() => (state.recipes.find(r => r.id === 'q_txt').publicOrigin || null)")
        check('B13: nichts veröffentlicht', pub is None)
        # ---------- B14 Heute im Wochenplan ----------
        await ev("() => { state.view = 'mealplan'; state.weekStart = addDays(getMonday(new Date()), 14); render(); }")
        await page.wait_for_selector('[data-action="week-today"]')
        en = await ev("() => !document.querySelector('[data-action=\"week-today\"]').disabled")
        await page.click('[data-action="week-today"]')
        await page.wait_for_function("() => fmtDateKey(state.weekStart) === fmtDateKey(getMonday(new Date()))", timeout=5000)
        dis = await ev("() => document.querySelector('[data-action=\"week-today\"]').disabled && !!document.querySelector('.plan-day.is-today')")
        check('B14: «Heute» vorhanden, springt zur aktuellen Woche (bereits behoben)', en and dis)
        # ---------- B07/B08 Belege ----------
        await ev("() => { const r = emptyRecipe(); r.id = 'q_bul'; r.title = 'Bulgogi'; r.servings = 2; r.ingredients = [{ amount: '500', unit: 'g', name: 'Rindfleisch, dünn geschnitten' }]; r.steps = [{ text: 'Das dünn geschnittene Rindfleisch 5 Minuten braten.' }]; return dbPut(r).then(() => loadRecipes()).then(() => { state.activeRecipeId = 'q_bul'; state.cookStepIndex = 0; state.cookMise = false; state.cookFinished = false; state.view = 'cookmode'; render(); }); }")
        await page.wait_for_selector('.cv3-card')
        t = await ev("() => document.querySelector('.cv3-text').innerText")
        check('B08: Kochmodus-Text ohne eingefügte Menge', t.startswith('Das dünn geschnittene Rindfleisch') and '500 g' not in t, t)
        await page.click('.cv3-card .cv3-timer [data-action="toggle-timer"]')
        n = await ev("() => ({ rows: document.querySelectorAll('.cv3 [data-timer-label]').length, pause: !!document.querySelector('.cv3-card [data-action=\"cook-timer-pause\"]') })")
        check('B07: laufender Timer genau einmal sichtbar, mit Pause', n['rows'] == 1 and n['pause'], n)
        await ev("() => { Object.values(state.timers).forEach(t => t.intervalId && clearInterval(t.intervalId)); state.timers = {}; }")
        # ---------- Prüfbefund: gleiche Zutat zweimal im Rezept, erneutes Übernehmen aus dem Wochenplan ----------
        r = await ev("""async () => {
          state.shopping = [];
          const sel = () => [{ name: 'Butter', amount: 100, unit: 'g', ref: 'r1@2026-12-14:e1', recipeId: 'r1', title: 'T', selected: true }, { name: 'Butter', amount: 50, unit: 'g', ref: 'r1@2026-12-14:e1', recipeId: 'r1', title: 'T', selected: true }];
          await addSelectionToShopping(sel());
          const again = sel(); markShoppingDuplicates(again);
          await addSelectionToShopping(again.filter(x => x.selected));
          const it = state.shopping.find(x => x.name === 'Butter');
          return { changed: again.map(x => !!x.changed), amount: Number(it.amount), unit: it.unit };
        }""")
        check('Butter 100 g + 50 g: erneutes Übernehmen ändert nichts, bleibt 150 g', r['changed'] == [False, False] and r['amount'] == 150 and r['unit'] == 'g', r)
        check('Identität: «00 Mehl» ≠ «Mehl», «Ei» ≠ «Ein», «Ei» = «Eier», «2 Knoblauchzehen» = «Knoblauch»', await ev("() => !ingNamesSame('00 Mehl', 'Mehl') && !ingNamesSame('Ei', 'Ein') && ingNamesSame('Ei', 'Eier') && ingNamesSame('2 Knoblauchzehen', 'Knoblauch')"))
        check('keine Seitenfehler', not errs, errs)
        await b.close()
    print('\nFEHLGESCHLAGEN:', FAIL or 'keine')
    sys.exit(1 if FAIL else 0)

asyncio.run(main())
