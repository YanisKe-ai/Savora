"""v0.97 Kochmodus-Überarbeitung (run_id kochmodus-ueberarbeitung-20261212). Prüft die Befunde K01 bis K09 aus dem Auftrag
mit den Testrezepten (tests/kochmodus_testrezepte.js) in einem isolierten Testprofil:
Titel (K06), Timer vor den Zutaten und immer erreichbar (K01), ein Backtimer mit Dauerwahl (K03), Timer anderer Rezepte (K04),
Abbrechen mit Rückgängig und Zurücksetzen (K05), Gliederung und Hinweiszeilen (K07), Schliessen in Fenstern (K08), Zuordnung (K02, K09),
eigener Timer mit Prüfung der Eingabe, Neuladen, Verlassen mit laufenden Timern, mobile Grössen ohne Überlauf."""
import asyncio, os, sys
os.environ.setdefault('SAVORA_TEST_PORT', '64800')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
FAIL = []
def check(name, cond, info=''):
    print(('OK   ' if cond else 'FEHL ') + name, info)
    if not cond: FAIL.append(name)

SEED = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'kochmodus_testrezepte.js')).read()
SHOT = os.environ.get('SAVORA_COOK_SHOTS')
OPEN = """([id, i]) => { state.activeRecipeId = id; state.cookStepIndex = i; state.cookMise = false; state.cookFinished = false; state.modal = null; state.view = 'cookmode'; render(); }"""
SHEET = """(s) => { const b = document.createElement('button'); b.dataset.sheet = s; return dispatchAction('cook-sheet', null, b, {}); }"""
SPECS = """(text) => cookTimerSpecs({ text }, 0, 'Schritt 1', false, 'x').map(s => ({ s: s.seconds, n: s.name, c: s.choices }))"""

async def openr(page, rid, i):
    await page.evaluate(OPEN, [rid, i]); await page.wait_for_selector('.cv3-card')
    await page.wait_for_timeout(150)   # Sichtbarkeits-Beobachter der Timer setzt sich nach dem Zeichnen

async def main():
    async with async_playwright() as p:
        b, ctx = await open_ctx(p, 390, 844)
        page = await ctx.new_page(); errs = []
        page.on('pageerror', lambda e: errs.append(str(e)))
        await goto(page); await page.evaluate(SEED)
        ev = page.evaluate
        # ---------- K06 Titel, keine Doppelung im Text ----------
        await openr(page, 't_kar', 0)
        t = await ev("() => cookSteps(state.recipes.find(r => r.id === 't_kar')).map(s => s._section || '')")
        check('K06: Karamell-Titel aus dem Text', t[0] == 'Weissen Zucker karamellisieren' and t[1] == 'Butter einarbeiten' and t[3] == 'Braunen Zucker auflösen', t)
        txt = await ev("() => document.querySelector('.cv3-text').innerText")
        check('K06: Titel nicht doppelt im Text', txt.startswith('Den weissen Zucker'), txt[:60])
        t2 = await ev("() => cookSteps(state.recipes.find(r => r.id === 't_cin')).map(s => s._section || '')")
        check('K06: Cinnamon: sichere Titel, sonst neutral', t2[0] == 'Lauwarme Milch mit Hefe vermischen' and t2[7] == 'Frischkäse und Butter cremig schlagen' and t2[2] == '', t2)
        # ---------- K07 Hinweiszeile an ihrer Stelle, Absätze ----------
        await openr(page, 't_kar', 1)
        n = await ev("() => ({ note: (document.querySelector('.cv3-text .cv3-note') || {}).innerText || '', ps: document.querySelectorAll('.cv3-text p').length })")
        check('K07: «Achtung: …» als Hinweiszeile, Text in Absätzen', n['note'].startswith('Achtung: Die Mischung') and n['ps'] >= 3, n)
        # ---------- Zeitdeutung (K03 und synthetische Fälle) ----------
        cases = {
            'Etwa 25 Minuten backen; je nach Form 20–30 Minuten.': (1, [1500]),
            '5–7 Minuten kneten.': (1, [420]),
            '10 Minuten köcheln, danach 5 Minuten ruhen lassen.': (2, [600, 300]),
            'Kartoffeln 20 Minuten kochen. Parallel Sauce 10 Minuten einkochen.': (2, [1200, 600]),
            'Bei 190 °C in einer 20 × 20 cm Form backen.': (0, []),
            '1 Stunde 15 Minuten ruhen lassen.': (1, [4500]),
            'Etwa 25 Minuten backen (ca. 20–30 Minuten).': (1, [1500]),
            'Ca. 25 Min. backen, je nach Ofen ca. 30 Min.': (1, [1500]),
        }
        for text, (cnt, secs) in cases.items():
            sp = await ev(SPECS, text)
            check(f'Zeitdeutung «{text[:40]}»: {cnt} Timer', len(sp) == cnt and [x['s'] for x in sp] == secs, sp)
        sp = await ev(SPECS, '10 Minuten köcheln, danach 5 Minuten ruhen lassen.')
        check('Zwei Tätigkeiten heissen nach der Tätigkeit', [x['n'] for x in sp] == ['Köcheln', 'Ruhen lassen'], sp)
        sp = await ev(SPECS, 'Backen: 25 Minuten. z. B. bei 180 Grad.')
        check('Tätigkeitsname ohne Abkürzungsreste', sp and sp[0]['n'] != 'Z', sp)
        sp = await ev(SPECS, 'Etwa 25 Minuten backen; je nach Form 20–30 Minuten.')
        check('K03: Backtimer 25 Min., wählbar 20/25/30', sp[0]['c'] == [1200, 1500, 1800] and sp[0]['n'] == 'Backen', sp)
        await openr(page, 't_cin', 6)
        rows = await ev("() => document.querySelectorAll('.cv3-card .cv3-timer').length")
        check('K03: im Backschritt genau eine Timerzeile', rows == 1, rows)
        await page.click('.cv3-chip[data-seconds="1800"]'); await page.wait_for_selector('.cv3-chip.is-on[data-seconds="1800"]')
        await page.click('.cv3-card .cv3-timer [data-action="toggle-timer"]')
        bake = await ev("() => Object.entries(state.timers).filter(([id]) => id.startsWith('t_cin-6-')).map(([id, t]) => t.total)")
        check('K03: gewählte Dauer 30 Min. startet genau einen Timer', bake == [1800], bake)
        # ---------- K01 Timer vor den Zutaten und immer erreichbar (sehr grosse Schrift: langer Schritt) ----------
        await ev("() => { state.cookScale = 2; }")
        await page.set_viewport_size({'width': 390, 'height': 640})   # niedriger Bildschirm: der Schritt ist sicher länger als die Ansicht
        await openr(page, 't_cin', 0)
        order = await ev("() => { const t = document.querySelector('.cv3-card .cv3-timer'), i = document.querySelector('.cv3-card .cv3-ings'); return !!t && !!i && !!(t.compareDocumentPosition(i) & Node.DOCUMENT_POSITION_FOLLOWING); }")
        check('K01: Timerbereich vor der Zutatenliste', order)
        await page.click('.cv3-card .cv3-timer [data-action="toggle-timer"]')
        tid = await ev("() => document.querySelector('.cv3-card .cv3-timer').dataset.cookTimer")
        await page.wait_for_timeout(300)
        vis = await ev("() => { const r = document.querySelector('.cv3-card .cv3-timer').getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight; }")
        bar0 = await ev("(id) => !!document.querySelector(`#cookTimerBar [data-timer-id=\"${id}\"]`)", tid)
        check('K01: laufender Timer oben sichtbar, nicht doppelt in der Leiste', vis and not bar0, [vis, bar0])
        if SHOT: await page.screenshot(path=os.path.join(SHOT, 'kv4_A_390.png'))
        await ev("() => { const s = document.querySelector('.cv3-scroll'); s.scrollTop = s.scrollHeight; }")
        await page.wait_for_function("(id) => !!document.querySelector(`#cookTimerBar [data-timer-id=\"${id}\"]`)", arg=tid, timeout=3000)
        check('K01: nach dem Scrollen übernimmt die Leiste den Timer', True)
        if SHOT: await page.screenshot(path=os.path.join(SHOT, 'kv4_B_390.png'))
        await ev("() => { const s = document.querySelector('.cv3-scroll'); s.scrollTop = 0; }")
        await page.wait_for_function("(id) => !document.querySelector(`#cookTimerBar [data-timer-id=\"${id}\"]`)", arg=tid, timeout=3000)
        check('K01: wieder sichtbar → keine zweite Anzeige in der Leiste', True)
        await ev("() => { state.cookScale = 0; }")
        await page.set_viewport_size({'width': 390, 'height': 844})
        # ---------- K04 Timer anderer Rezepte ----------
        await openr(page, 't_kar', 3)
        bar = await ev("() => document.getElementById('cookTimerBar').innerText.replace(/\\s+/g, ' ')")
        check('K04: Cinnamon-Rolls-Timer in der Karamellsauce erreichbar, mit Rezeptname', 'Cinnamon Rolls' in bar, bar)
        if SHOT: await page.screenshot(path=os.path.join(SHOT, 'kv4_E_390.png'))
        await page.click('#cookTimerBar .cv3-otimer')
        await page.wait_for_function("() => state.activeRecipeId === 't_cin'")
        st = await ev("() => ({ r: state.activeRecipeId, i: state.cookStepIndex })")
        check('K04: Tippen springt zum Rezept und Schritt des Timers', st['r'] == 't_cin', st)
        # ---------- Priorität: laufend vor pausiert ----------
        await openr(page, 't_pas', 0)
        await page.click('.cv3-card .cv3-timer [data-action="toggle-timer"]')
        ptid = await ev("() => document.querySelector('.cv3-card .cv3-timer').dataset.cookTimer")
        await page.click('.cv3-card .cv3-timer [data-action="cook-timer-pause"]')
        await openr(page, 't_pas', 2)
        first = await ev("() => document.querySelector('#cookTimerBar .cv3-otimer').dataset.timerId")
        check('Leiste: laufender Timer vor pausiertem', first != ptid, first)
        # ---------- K05 Abbrechen mit Rückgängig, Zurücksetzen ----------
        await openr(page, 't_pas', 0)
        await page.click('.cv3-card .cv3-timer [data-action="cook-timer-cancel"]')
        gone = await ev("(id) => !state.timers[id]", ptid)
        others = await ev("() => Object.keys(state.timers).length")
        check('K05: Abbrechen beendet genau diesen Timer', gone and others >= 2, others)
        await page.click('.toast-undo-btn')
        back = await ev("(id) => !!state.timers[id] && !state.timers[id].running", ptid)
        check('K05: Rückgängig stellt den pausierten Timer wieder her', back)
        await page.click('[data-action="cook-sheet"][data-sheet="menu"]')
        await page.keyboard.press('Escape'); await page.wait_for_function("() => !state.modal")
        await ev(SHEET, 'timers')
        await page.wait_for_selector('.cv3-sheet [data-action="cook-timer-reset"]')
        await page.click(f'.cv3-sheet [data-action="cook-timer-reset"][data-timer-id="{ptid}"]')
        rs = await ev("(id) => { const t = state.timers[id]; return t && { run: t.running, rem: t.remaining, base: t.base }; }", ptid)
        check('K05: Zurücksetzen → volle Dauer, pausiert, startet nicht von selbst', rs and not rs['run'] and rs['rem'] == rs['base'] == 600, rs)
        # ---------- eigener Timer ----------
        await page.click('[data-action="cook-timer-new"]')
        err = await ev("() => (document.querySelector('.cv3-form-err') || {}).innerText || ''")
        check('Eigener Timer: leere Dauer abgewiesen', 'Minuten' in err, err)
        await page.fill('#cookNewTimerMin', '0'); await page.click('[data-action="cook-timer-new"]')
        err = await ev("() => (document.querySelector('.cv3-form-err') || {}).innerText || ''")
        check('Eigener Timer: 0 Minuten abgewiesen', 'grösser als 0' in err, err)
        await page.fill('#cookNewTimerName', 'Sauce'); await page.fill('#cookNewTimerMin', '3'); await page.click('[data-action="cook-timer-new"]')
        mt = await ev("() => Object.entries(state.timers).filter(([id, t]) => t.name === 'Sauce').map(([id, t]) => ({ id, total: t.total, run: t.running }))")
        check('Eigener Timer: «Sauce» 3 Min. läuft', len(mt) == 1 and mt[0]['total'] == 180 and mt[0]['run'], mt)
        # ---------- K08 Schliessen in allen Fenstern ----------
        await page.keyboard.press('Escape'); await page.wait_for_function("() => !state.modal")
        for sheet in ['steps', 'ings', 'menu', 'timers']:
            await ev(SHEET, sheet)
            await page.wait_for_selector('.cv3-sheet-close')
            c = await ev("() => { const b = document.querySelector('.cv3-sheet-close').getBoundingClientRect(); return { vis: b.top >= 0 && b.bottom <= innerHeight && b.width >= 44 && b.height >= 44 }; }")
            if sheet == 'ings' and SHOT: await page.screenshot(path=os.path.join(SHOT, 'kv4_F_390.png'))
            await page.click('.cv3-sheet-close'); await page.wait_for_function("() => !state.modal")
            check(f'K08: Fenster «{sheet}» hat sichtbaren Schliessen-Knopf (44 px) und schliesst', c['vis'], c)
        # ---------- K02/K09 Zuordnung (Ergebnis der Zutatenlogik) ----------
        M = """(id) => { const r = state.recipes.find(x => x.id === id); return cookSteps(r).map(s => cookMatch(r, s).items.map(i => i.name)); }"""
        cin = await ev(M, 't_cin'); kar = await ev(M, 't_kar')
        check('K02: Teig ohne braunen Zucker und Puderzucker', 'brauner Zucker' not in cin[0] and 'Puderzucker' not in cin[0] and 'Zucker' in cin[0], cin[0])
        check('K02: Füllung nur brauner Zucker', 'brauner Zucker' in cin[3] and 'Zucker' not in cin[3] and 'Puderzucker' not in cin[3], cin[3])
        check('K02: Glasur nur Puderzucker', 'Puderzucker' in cin[7] and 'Zucker' not in cin[7] and 'brauner Zucker' not in cin[7], cin[7])
        check('K02: Karamell 1 weisser, 4 brauner Zucker', kar[0] == ['weisser Zucker'] and 'brauner Zucker' in kar[3] and 'weisser Zucker' not in kar[3], [kar[0], kar[3]])
        check('K09: Milch in Karamell 4 nicht als neue Zutat', 'Vollmilch' not in kar[3], kar[3])
        await openr(page, 't_cin', 1)
        rest = await ev("() => Array.from(document.querySelectorAll('.cv3-card .cv3-ing-amt')).map(e => e.innerText.replace(/\\s+/g, ' '))")
        check('Mehl Schritt 2: «Rest nach Bedarf», Gesamtmenge getrennt', any('Rest nach Bedarf' in x and 'gesamt 250–280 g' in x for x in rest), rest)
        # ---------- Neuladen: laufende und pausierte Timer aller Rezepte ----------
        before = await ev("() => Object.keys(state.timers).sort()")
        await page.reload(); await page.wait_for_function("typeof state !== 'undefined' && document.getElementById('app').children.length > 0")
        await page.wait_for_function("(n) => Object.keys(state.timers).length >= n", arg=len(before), timeout=8000)
        after = await ev("() => Object.keys(state.timers).sort()")
        paused = await ev("(id) => state.timers[id] && !state.timers[id].running && state.timers[id].remaining === 600", ptid)
        check('Neuladen: alle Timer wieder da, pausierter bleibt pausiert', after == before and paused, [len(before), len(after)])
        # ---------- Position je Rezept beim Wechsel über die Timerleiste ----------
        await openr(page, 't_kar', 2)
        await ev("() => { checkedSetFor('t_kar').add(2); saveCookProgress(); }")
        await openr(page, 't_cin', 0)
        await ev("() => saveCookProgress()")
        await ev("() => { const b = document.createElement('button'); b.dataset.action = 'start-cook'; return dispatchAction('start-cook', 't_kar', b, {}); }")
        await page.wait_for_function("() => state.activeRecipeId === 't_kar' && state.view === 'cookmode'")
        pos = await ev("() => ({ i: state.cookStepIndex, c: Array.from(checkedSetFor('t_kar')) })")
        check('Rezeptwechsel: Schritt und Häkchen des anderen Rezepts bleiben', pos['i'] == 2 and 2 in pos['c'], pos)
        # ---------- Bestätigung in der Timer-Anzeige bleibt nach Neuladen ----------
        await ev("() => { const id = 't_pas-0-zz'; state.timers[id] = { total: 60, remaining: 0, running: false, done: true, ack: false, meta: { recipeId: 't_pas', stepIdx: 0, label: 'Zitronenpasta' } }; cookSaveAllTimers(); state.timers[id].ack = true; cookSaveAllTimers(); }")
        saved = await ev("() => !!(JSON.parse(localStorage.getItem('savora-cook-timers')).timers['t_pas-0-zz'])")
        check('Bestätigter Timer wird nicht wieder hergestellt', not saved)
        # ---------- Verlassen mit laufenden Timern ----------
        await openr(page, 't_cin', 0)
        await page.click('[data-action="exit-cook"]')
        await page.wait_for_function("() => document.querySelector('.toast') && /weiter/.test(document.querySelector('.toast').innerText)", timeout=5000)
        check('Verlassen: Hinweis, dass Timer weiterlaufen', True)
        check('Abläufe ohne Seitenfehler', not errs, errs)
        # Testtimer beenden
        await ev("() => { Object.values(state.timers).forEach(t => t.intervalId && clearInterval(t.intervalId)); state.timers = {}; cookSaveAllTimers(); }")
        await b.close()

        # ---------- mobile Grössen, hell/dunkel, Textvergrösserung ----------
        for w, h in [(320, 568), (360, 800), (390, 844), (430, 932), (844, 390)]:
            for scheme in (['light', 'dark'] if w == 390 else ['light']):
                b, ctx = await open_ctx(p, w, h)
                await ctx.add_init_script(f"try{{localStorage.setItem('savora-theme','{scheme}')}}catch(e){{}}")
                page = await ctx.new_page(); errs = []
                page.on('pageerror', lambda e: errs.append(str(e)))
                await goto(page); await page.evaluate(SEED)
                tag = f'{w}x{h} {scheme}'
                for rid, i in [('t_cin', 0), ('t_cin', 6), ('t_kar', 0)]:
                    await openr(page, rid, i)
                    await page.click('.cv3-card .cv3-timer [data-action="toggle-timer"]')
                    ov = await page.evaluate(OVERFLOW_JS)
                    small = await page.evaluate("() => Array.from(document.querySelectorAll('.cv3 button')).filter(b => { const r = b.getBoundingClientRect(); return r.width && (r.width < 43.5 || r.height < 43.5); }).map(b => b.className + ' ' + Math.round(b.getBoundingClientRect().width) + 'x' + Math.round(b.getBoundingClientRect().height))")
                    rowh = await page.evaluate("() => { const r = document.querySelector('.cv3-card .cv3-timer'); const t = r.querySelector('.cv3-timer-left'); const a = r.querySelector('.cv3-timer-actions').getBoundingClientRect(); return { right: a.right <= document.documentElement.clientWidth, time: !!t }; }")
                    check(f'{tag} {rid}/{i + 1}: kein Überlauf, Tippflächen ab 44 px, Timerzeile ganz im Bild', not ov and not small and rowh['right'], [ov, small[:3], rowh])
                    await page.evaluate("() => { Object.values(state.timers).forEach(t => t.intervalId && clearInterval(t.intervalId)); state.timers = {}; }")
                    if SHOT and w == 390 and rid == 't_cin' and i == 6: await page.screenshot(path=os.path.join(SHOT, f'kv4_D_390_{scheme}.png'))
                # 200 % Schrift: Optionen «Sehr gross» bei 320
                if w == 320:
                    await page.evaluate("() => { state.cookScale = 2; }"); await openr(page, 't_pas', 2)
                    nav = await page.evaluate("() => { const n = document.querySelector('.cv3-nav').getBoundingClientRect(); return n.bottom <= innerHeight + 0.5 && n.top > 0; }")
                    check(f'{tag}: sehr grosse Schrift, Navigation erreichbar', nav and not await page.evaluate(OVERFLOW_JS))
                    if SHOT: await page.screenshot(path=os.path.join(SHOT, 'kv4_320_gross.png'))
                check(f'{tag}: keine Seitenfehler', not errs, errs)
                await b.close()
    print('\nFEHLGESCHLAGEN:', FAIL or 'keine')
    sys.exit(1 if FAIL else 0)

asyncio.run(main())
