"""Qualitaetsupgrade B04-B06 / A09-A14: Einkaufsliste.
375 g + 125 g Spaghetti = 500 g (Rezept, Plan, von Hand), Beitraege bleiben, einzelner Beitrag entfernbar,
gleiche Plan-ID nicht doppelt (Portionsaenderung aktualisiert), zwei Mahlzeiten addieren, mengenlose Zutaten ohne erfundene Summe,
nur dimensionsgleiche Umrechnung, Spaghetti nicht unter Backzutaten, Nutzerbereich bleibt erhalten."""
import asyncio, json, os, sys
os.environ.setdefault('SAVORA_TEST_PORT', '57010')
import os as _os; sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from common import *
FAIL = []
def check(name, cond, info=''):
    print(('OK   ' if cond else 'FEHL ') + name, info if not cond else '')
    if not cond: FAIL.append(name)

# Erwartungen aus den Fixtures (shopping_checks)
FIX = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'Fixtures', 'erwartungen.json')
CHECKS = [{'inputs_g': [375, 125], 'expected_g': 500}, {'inputs_g': [375, 125, 375], 'expected_g': 875}]

SETUP = """async () => {
  for (const i of await dbGetAllShopping()) await dbDeleteShopping(i.id);
  await loadShopping(); state.shopStay = new Set();
  const mk = (id, title, servings, ings) => { const r = emptyRecipe(); r.id = id; r.title = title; r.servings = servings; r.ingredients = ings.map(([amount, unit, name]) => ({ amount, unit, name })); r.steps = [{ text: 'Kochen.' }]; return r; };
  const rs = [
    mk('q_pasta', 'Pasta Test', 3, [['375', 'g', 'Spaghetti'], ['', '', 'Salz'], ['30', 'g', 'Parmesan']]),
    mk('q_pasta2', 'Zweite Pasta', 3, [['100', 'g', 'Spaghetti'], ['', '', 'Salz']]),
    mk('q_mix', 'Mix Test', 2, [['1', 'kg', 'Mehl'], ['0.5', 'l', 'Milch'], ['100', 'g', 'Zucker'], ['2', 'Zehen', 'Knoblauch']]),
    mk('q_mix2', 'Mix Zwei', 2, [['500', 'g', 'Mehl'], ['250', 'ml', 'Milch'], ['100', 'ml', 'Zucker'], ['10', 'g', 'Knoblauch']]),
  ];
  for (const r of rs) { await dbPut(r); if (!state.recipes.find(x => x.id === r.id)) state.recipes.push(r); }
  state.mealplanRecords = state.mealplanRecords || {};
  for (const k of currentWeekDays()) await savePlanEntries(k, []);   // Wochenplan leeren: nur die Eintraege dieses Tests zaehlen
  return true; }"""
ROWS = """(name) => state.shopping.filter(i => i.name.toLowerCase() === name.toLowerCase()).map(i => ({ id: i.id, amount: i.amount, amountMax: i.amountMax, unit: i.unit, section: shopSectionFor(i), user: !!i.sectionUser, checked: !!i.checked, n: (i.sources || []).length, manual: (i.sources || []).filter(s => s.manual).length, refs: (i.sources || []).map(s => s.ref || '') }))"""

async def main():
    async with async_playwright() as p:
        b, ctx = await open_ctx(p, 390, 844)
        page = await ctx.new_page(); errs = []
        page.on('pageerror', lambda e: errs.append(str(e)))
        await goto(page)
        ev = page.evaluate
        await ev(open(SEED_PATH).read()); await page.wait_for_timeout(300)
        await ev(SETUP)

        async def click(sel):
            await ev("(s) => document.querySelector(s).click()", sel); await page.wait_for_timeout(250)
        async def reset():
            await ev(SETUP)
        async def rows(name): return await ev(ROWS, name)
        async def take_recipe(rid, servings=None):
            await ev("async ([id, sv]) => { state.view = 'shopping'; const r = state.recipes.find(x => x.id === id); state.servingsOverride[id] = sv || r.servings; await handleActionV2('add-to-shopping', id, document.body, null); }", [rid, servings])
            await page.wait_for_selector('.shop-select-list')
            await click('[data-action="confirm-shop-select"]'); await page.wait_for_timeout(300)
        async def manual(text):
            await ev("() => { state.view = 'shopping'; render(); }"); await page.wait_for_selector('#shoppingAddInput')
            await page.fill('#shoppingAddInput', text)
            await click('[data-action="add-shopping-item-manual"]'); await page.wait_for_timeout(300)
        async def plan(day, entry_id, rid, servings):
            await ev("async ([day, id, rid, sv]) => { const cur = planEntriesFor(day).filter(e => e.id !== id); await savePlanEntries(day, cur.concat([{ id, recipeId: rid, meal: '', servings: sv }])); }", [day, entry_id, rid, servings])
        async def take_plan():
            await ev("() => { state.planSelectedDays = new Set(); state.view = 'mealplan'; render(); }"); await page.wait_for_timeout(200)
            await click('[data-action="mealplan-to-shopping"]'); await page.wait_for_selector('.shop-select-list')
            info = await ev("() => ({ rows: Array.from(document.querySelectorAll('.shop-select-row')).map(r => ({ t: r.textContent.trim(), on: r.querySelector('input').checked })), hint: (document.querySelector('.shop-dup-hint') || {}).textContent || '' })")
            await click('[data-action="confirm-shop-select"]'); await page.wait_for_timeout(300)
            toast = await ev("() => (document.querySelector('.toast .toast-text, .toast') || {}).textContent || ''")
            return info, toast
        week = await ev("() => currentWeekDays()")

        # ---- A09 / B04: Rezept 375 g + von Hand 125 g ----
        await reset()
        await take_recipe('q_pasta')
        r = await rows('Spaghetti'); check('A09 Rezept allein: 375 g', len(r) == 1 and r[0]['amount'] == 375 and r[0]['unit'] == 'g', str(r))
        await manual('125 g Spaghetti')
        r = await rows('Spaghetti')
        check('A09 Rezept 375 g + von Hand 125 g = eine Zeile 500 g (Fixture ' + str(CHECKS[0]['expected_g']) + ')', len(r) == 1 and r[0]['amount'] == CHECKS[0]['expected_g'] and r[0]['n'] == 2 and r[0]['manual'] == 1, str(r))
        txt = await ev("() => Array.from(document.querySelectorAll('.shop-row')).filter(e => /Spaghetti/.test(e.textContent)).map(e => e.querySelector('.shop-name').textContent.trim())")
        check('A09 sichtbar «500 g Spaghetti»', len(txt) == 1 and '500' in txt[0], str(txt))
        # umgekehrte Reihenfolge
        await reset(); await manual('125 g Spaghetti'); await take_recipe('q_pasta')
        r = await rows('Spaghetti'); check('A09 erst von Hand, dann Rezept: eine Zeile 500 g, zwei Beitraege', len(r) == 1 and r[0]['amount'] == 500 and r[0]['n'] == 2, str(r))
        # zweimal von Hand
        await reset(); await manual('125 g Spaghetti'); await manual('375 g Spaghetti')
        r = await rows('Spaghetti'); check('Zweimal von Hand: eine Zeile 500 g', len(r) == 1 and r[0]['amount'] == 500, str(r))

        # ---- A12: Beitrag entfernen ----
        await reset(); await take_recipe('q_pasta'); await manual('125 g Spaghetti'); await take_recipe('q_pasta2')   # 375 + 125 + 100
        r = await rows('Spaghetti'); check('A12 Vorbereitung: 600 g aus drei Beitraegen', len(r) == 1 and r[0]['amount'] == 600 and r[0]['n'] == 3, str(r))
        sid = r[0]['id']
        await ev("(id) => { state.view = 'shopping'; render(); openModal({ type: 'shop-item', itemId: id }); }", sid); await page.wait_for_selector('.shop-source-list')
        n_btn = await ev("() => document.querySelectorAll('[data-action=\"remove-shop-source\"]').length")
        check('A12 Fenster listet jeden Beitrag mit «Entfernen»', n_btn == 3, str(n_btn))
        idx = await ev("(id) => state.shopping.find(i => i.id === id).sources.findIndex(s => s.manual)", sid)
        await click(f'[data-action="remove-shop-source"][data-idx="{idx}"]')
        r = await rows('Spaghetti'); check('A12 von Hand entfernt: 475 g bleiben, zwei Beitraege', len(r) == 1 and r[0]['amount'] == 475 and r[0]['n'] == 2 and r[0]['manual'] == 0, str(r))
        await ev("() => document.querySelector('.toast-action-btn').click()"); await page.wait_for_timeout(500)
        r = await rows('Spaghetti'); check('A12 Rueckgaengig stellt 600 g und drei Beitraege her', len(r) == 1 and r[0]['amount'] == 600 and r[0]['n'] == 3, str(r))
        sid = r[0]['id']
        await ev("(id) => { render(); openModal({ type: 'shop-item', itemId: id }); }", sid); await page.wait_for_selector('.shop-source-list')
        await click('[data-action="remove-shop-source"][data-idx="0"]'); await click('[data-action="remove-shop-source"][data-idx="0"]')
        r = await rows('Spaghetti'); check('A12 zwei Beitraege entfernt: ein Beitrag bleibt, Summe stimmt', len(r) == 1 and r[0]['n'] == 1 and r[0]['amount'] in (100, 125, 375), str(r))
        left = await ev("(id) => state.shopping.find(i => i.id === id).sources[0]", sid)
        check('A12 Rest-Summe entspricht dem verbleibenden Beitrag', r[0]['amount'] == left['amount'], str(left))
        check('A12 letzter Beitrag hat keinen Entfernen-Knopf (dafuer «Entfernen» der Zeile)', await ev("() => !document.querySelector('[data-action=\"remove-shop-source\"]')"))

        # ---- A10 / A11 / B05: Wochenplan ----
        await reset(); await manual('125 g Spaghetti')
        await plan(week[0], 'q_e1', 'q_pasta', 3)
        info, toast = await take_plan()
        r = await rows('Spaghetti'); check('A10 Plan 375 g + von Hand 125 g = 500 g, eine Zeile', len(r) == 1 and r[0]['amount'] == 500 and r[0]['n'] == 2, str(r))
        check('A10 Herkunft: Plan-Eintrags-ID im Beitrag', any(f'q_pasta@{week[0]}:q_e1' == x for x in r[0]['refs']), str(r[0]['refs']))
        sal = await rows('Salz'); check('Salz aus dem Plan: eine Zeile ohne Summe', len(sal) == 1 and sal[0]['amount'] == '', str(sal))
        # dieselbe Plan-ID erneut
        info, toast = await take_plan()
        r = await rows('Spaghetti')
        check('A11 gleiche Plan-ID erneut: alle abgewaehlt, Hinweis, nichts doppelt (500 g)', all(not x['on'] for x in info['rows']) and 'Schon auf der Einkaufsliste' in info['hint'] and r[0]['amount'] == 500 and r[0]['n'] == 2, str(info['hint']) + str(r))
        check('A11 Meldung «Nichts Neues»', 'Nichts Neues' in toast, toast)
        sal = await rows('Salz'); check('A11 Salz nicht doppelt', len(sal) == 1, str(sal))
        # zweite Mahlzeit an anderem Tag: addiert
        await plan(week[2], 'q_e2', 'q_pasta', 3)
        info, toast = await take_plan()
        r = await rows('Spaghetti')
        check('A10 zweite Mahlzeit (anderer Tag) 375 g: 375+125+375 = ' + str(CHECKS[1]['expected_g']) + ' g, drei Beitraege', len(r) == 1 and r[0]['amount'] == CHECKS[1]['expected_g'] and r[0]['n'] == 3 and r[0]['manual'] == 1, str(r) + str(info['rows']))
        sal = await rows('Salz'); check('A10 Salz mengenlos bleibt EINE Zeile ohne erfundene Summe', len(sal) == 1 and sal[0]['amount'] == '' and sal[0]['n'] == 2, str(sal))
        par = await rows('Parmesan'); check('A10 Parmesan: eine Zeile 60 g', len(par) == 1 and par[0]['amount'] == 60, str(par))
        # Portionen geaendert
        await plan(week[0], 'q_e1', 'q_pasta', 6)
        info, toast = await take_plan()
        r = await rows('Spaghetti')
        check('A11 Portionen 3 -> 6: Beitrag aktualisiert (750+125+375 = 1250 g), keine zusaetzliche Zeile', len(r) == 1 and r[0]['amount'] == 1250 and r[0]['n'] == 3, str(r) + str(info) + toast)
        check('A11 Meldung nennt «aktualisiert»', 'aktualisiert' in toast, toast)
        # zurueck auf 3 Portionen
        await plan(week[0], 'q_e1', 'q_pasta', 3)
        await take_plan(); r = await rows('Spaghetti')
        check('A11 Portionen wieder 3: 875 g', len(r) == 1 and r[0]['amount'] == 875 and r[0]['n'] == 3, str(r))
        # bewusst nochmals: Haken setzen => addiert (ausdrueckliche Entscheidung)
        await ev("() => { state.planSelectedDays = new Set(); state.view = 'mealplan'; render(); }"); await page.wait_for_timeout(200)
        await click('[data-action="mealplan-to-shopping"]'); await page.wait_for_selector('.shop-select-list')
        await ev("() => { const row = Array.from(document.querySelectorAll('.shop-select-row')).find(r => /Spaghetti/.test(r.textContent)); row.querySelector('input').click(); }")
        await click('[data-action="confirm-shop-select"]'); await page.wait_for_timeout(300)
        r = await rows('Spaghetti'); check('Ausdruecklich gewollte Wiederholung wird nicht verhindert (1250 g)', r[0]['amount'] == 1250 and r[0]['n'] == 4, str(r))
        # Entfernen eines Plan-Beitrags laesst andere stehen
        sid = r[0]['id']
        await ev("(id) => { state.view = 'shopping'; render(); openModal({ type: 'shop-item', itemId: id }); }", sid); await page.wait_for_selector('.shop-source-list')
        await click('[data-action="remove-shop-source"][data-idx="3"]')
        r = await rows('Spaghetti'); check('A12 Plan-Beitrag entfernt: 875 g, drei Beitraege', r[0]['amount'] == 875 and r[0]['n'] == 3, str(r))
        # Abhaken / Rueckgaengig / Entfernen auf der zusammengefuehrten Zeile
        sid = r[0]['id']
        await ev("() => { closeModal(); state.view = 'shopping'; render(); }"); await page.wait_for_timeout(200)
        await click(f'.shop-row[data-id="{sid}"] .shop-check')
        check('Abhaken: die ganze zusammengefuehrte Zeile ist erledigt', (await rows('Spaghetti'))[0]['checked'])
        await ev("() => document.querySelector('.toast-action-btn').click()"); await page.wait_for_timeout(300)
        check('Rueckgaengig: Zeile wieder offen, 875 g', (await rows('Spaghetti'))[0]['checked'] is False and (await rows('Spaghetti'))[0]['amount'] == 875)
        await ev("(id) => handleActionV2('delete-shopping-item', id, document.body, null)", sid); await page.wait_for_timeout(300)
        check('Entfernen: Zeile samt Beitraegen weg', len(await rows('Spaghetti')) == 0)
        await ev("() => document.querySelector('.toast-action-btn').click()"); await page.wait_for_timeout(500)
        r = await rows('Spaghetti'); check('Rueckgaengig nach Entfernen: 875 g mit drei Beitraegen', len(r) == 1 and r[0]['amount'] == 875 and r[0]['n'] == 3, str(r))
        # abgehakte Zeile wird nicht weiter beschrieben: neue Mahlzeit erzeugt neue Zeile
        await ev("(id) => { const i = state.shopping.find(x => x.id === id); i.checked = true; return dbPutShopping(i); }", r[0]['id'])
        await take_recipe('q_pasta')
        r = await rows('Spaghetti'); check('Abgehakte Zeile bleibt unveraendert, neue Zeile entsteht (schon gekauft)', len(r) == 2 and sorted(x['amount'] for x in r) == [375, 875], str(r))

        # ---- A13: mengenlos und Einheiten ----
        await reset(); await take_recipe('q_pasta'); await take_recipe('q_pasta2'); await manual('Salz')
        sal = await rows('Salz'); check('A13 Salz dreimal (zwei Rezepte + von Hand): eine Zeile, keine erfundene Menge', len(sal) == 1 and sal[0]['amount'] == '' and sal[0]['unit'] == '' and sal[0]['n'] == 3, str(sal))
        sp = await rows('Spaghetti'); check('A13 Spaghetti aus zwei Rezepten: 475 g', len(sp) == 1 and sp[0]['amount'] == 475, str(sp))
        await reset(); await manual('1 TL Salz'); await manual('Salz')
        sal = await rows('Salz'); check('A13 Salz mit Menge und Salz ohne Menge bleiben getrennt (keine erfundene Summe)', len(sal) == 2, str(sal))
        await reset(); await take_recipe('q_mix'); await take_recipe('q_mix2')
        mehl = await rows('Mehl'); check('A13 1 kg + 500 g Mehl = 1,5 kg (eine Zeile, Einheit kg)', len(mehl) == 1 and mehl[0]['amount'] == 1.5 and mehl[0]['unit'] == 'kg', str(mehl))
        milch = await rows('Milch'); check('A13 0,5 l + 250 ml Milch = 0,75 l', len(milch) == 1 and milch[0]['amount'] == 0.75 and milch[0]['unit'] == 'l', str(milch))
        zu = await rows('Zucker'); check('A13 100 g und 100 ml Zucker: NICHT umgerechnet, zwei Zeilen', len(zu) == 2, str(zu))
        kn = await rows('Knoblauch'); check('A13 2 Zehen und 10 g Knoblauch: NICHT umgerechnet, zwei Zeilen', len(kn) == 2, str(kn))
        txt = await ev("() => Array.from(document.querySelectorAll('.shop-row')).filter(e => /Mehl|Milch/.test(e.textContent)).map(e => e.querySelector('.shop-name').textContent.trim())")
        print('     Anzeige:', txt)

        # ---- A14 / B06: Bereiche ----
        await reset(); await take_recipe('q_pasta'); await take_recipe('q_mix')
        sp = await rows('Spaghetti'); check('A14 Spaghetti nicht unter Backzutaten (Vorrat)', sp[0]['section'] == 'Vorrat', str(sp))
        mehl = await rows('Mehl'); check('A14 Mehl bleibt unter Backzutaten', mehl[0]['section'] == 'Backzutaten', str(mehl))
        title = await ev("() => { const row = Array.from(document.querySelectorAll('.shop-row')).find(e => /Spaghetti/.test(e.textContent)); return row ? row.closest('.shop-section').querySelector('.shop-section-title').textContent : null; }")
        check('A14 in der Ansicht steht Spaghetti unter «Vorrat»', title == 'Vorrat', str(title))
        sec_ok = await ev("() => SHOP_SECTIONS.includes(shopSectionFor({ name: 'Spaghetti' })) && ['Nudeln', 'Penne', 'Vollkornspaghetti', 'Reis', 'Basmatireis', 'Pasta'].every(n => shopSectionFor({ name: n }) === 'Vorrat') && ['Preiselbeeren', 'Eier', 'Reisessig'].every(n => shopSectionFor({ name: n }) !== 'Vorrat' || n === 'Reisessig')")
        check('A14 Pasta-/Reisnamen ordnen sich in bestehende Abteilung Vorrat ein, Preiselbeeren nicht', sec_ok)
        # Nutzer aendert Bereich
        sid = sp[0]['id']
        await ev("(id) => { render(); openModal({ type: 'shop-item', itemId: id }); }", sid); await page.wait_for_selector('#shopEditSection')
        await ev("() => { document.getElementById('shopEditSection').value = 'Sonstiges'; }")
        await click(f'[data-action="save-shop-item"][data-id="{sid}"]')
        sp = await rows('Spaghetti'); check('A14 manuell gewaehlter Bereich «Sonstiges» gilt', sp[0]['section'] == 'Sonstiges' and sp[0]['user'], str(sp))
        for _ in range(3): await ev("() => { render(); }")
        sp = await rows('Spaghetti'); check('A14 keine Neueinordnung beim erneuten Zeichnen', sp[0]['section'] == 'Sonstiges', str(sp))
        # Speichern ohne Aenderung des Bereichs pinnt nichts
        mehl = await rows('Mehl'); mid = mehl[0]['id']
        await ev("(id) => { openModal({ type: 'shop-item', itemId: id }); }", mid); await page.wait_for_selector('#shopEditSection')
        await click(f'[data-action="save-shop-item"][data-id="{mid}"]')
        pinned = await ev("(id) => !!state.shopping.find(i => i.id === id).section", mid)
        check('Speichern ohne Bereichswechsel pinnt keinen Bereich fest', not pinned)
        # spaeter gleiche Zutat: Zusammenfuehrung behaelt Bereich, neue Zeile (nach Abhaken) uebernimmt die Wahl
        await take_recipe('q_pasta2')
        sp = await rows('Spaghetti'); check('A14 weiteres Rezept fliesst in die Zeile, Bereich bleibt Sonstiges', len(sp) == 1 and sp[0]['section'] == 'Sonstiges' and sp[0]['amount'] in (475, 100 + 375), str(sp))
        await ev("(id) => { const i = state.shopping.find(x => x.id === id); i.checked = true; return dbPutShopping(i); }", sp[0]['id'])
        await manual('200 g Spaghetti')
        sp = await rows('Spaghetti'); new = [x for x in sp if not x['checked']]
        check('A14 spaetere gleiche Zutat uebernimmt die frueher gewaehlte Abteilung (von Hand)', len(new) == 1 and new[0]['section'] == 'Sonstiges' and new[0]['user'], str(sp))
        await ev("(id) => { const i = state.shopping.find(x => x.id === id); i.checked = true; return dbPutShopping(i); }", new[0]['id'])
        await take_recipe('q_pasta')
        sp = await rows('Spaghetti'); new = [x for x in sp if not x['checked']]
        check('A14 spaetere gleiche Zutat uebernimmt die Abteilung (aus Rezept)', len(new) == 1 and new[0]['section'] == 'Sonstiges', str(sp))

        # ---- Identitaet (ingredient-identity.js) ----
        await reset(); await manual('2 Knoblauch'); await manual('3 Knoblauchzehen'); await manual('100 ml Rahm'); await manual('100 ml Vollrahm')
        kn = await rows('Knoblauch'); check('Knoblauch + Knoblauchzehen: eine Zeile 5', len(kn) == 1 and kn[0]['amount'] == 5, str(kn))
        check('Rahm und Vollrahm bleiben getrennt', len(await rows('Rahm')) == 1 and len(await rows('Vollrahm')) == 1)

        # ---- Wischen und Anzeige ----
        await reset(); await take_recipe('q_pasta'); await manual('125 g Spaghetti')
        await ev("() => { state.view = 'shopping'; render(); }"); await page.wait_for_timeout(300)
        ok = await ev("() => document.documentElement.scrollWidth <= window.innerWidth + 1")
        check('Einkaufsliste ohne seitlichen Ueberlauf', ok)
        check('Wisch-Hilfe geladen und Reihen vorhanden', await ev("() => !!document.querySelector('.shop-row .shop-swipe-bg')"))
        check('Keine Seitenfehler', not errs, str(errs[:3]))
        await ev("() => { document.documentElement.style.fontSize = '24px'; }"); await page.wait_for_timeout(200)
        sid = (await rows('Spaghetti'))[0]['id']
        await ev("(id) => { openModal({ type: 'shop-item', itemId: id }); }", sid); await page.wait_for_selector('.shop-source-list')
        check('Fenster mit Beitraegen bei 24 px ohne Ueberlauf', await ev("() => document.documentElement.scrollWidth <= window.innerWidth + 1"))
        small = await ev("() => Array.from(document.querySelectorAll('[data-action=\"remove-shop-source\"]')).every(b => b.getBoundingClientRect().height >= 44)")
        check('Entfernen-Knoepfe mindestens 44 px hoch', small)
        await ev("() => { document.documentElement.style.fontSize = ''; }")
        await b.close()
    print('\nFEHLER:' if FAIL else '\nAlles in Ordnung.', FAIL if FAIL else '')
    sys.exit(1 if FAIL else 0)
asyncio.run(main())
