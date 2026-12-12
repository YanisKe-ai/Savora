"""Paket 6: Kochmodus (Schriftgroesse, Timer-Leiste, Wischen), Sicherungs-Erinnerung, Naehrwerte abschaltbar, Einstieg."""
import asyncio, sys, time
import os as _os; sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from common import *
FAIL = []
def check(name, cond, info=''):
    print(('OK   ' if cond else 'FEHL ') + name, info)
    if not cond: FAIL.append(name)

async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        ctx = await browser.new_context(viewport={'width': 390, 'height': 844}, has_touch=True, reduced_motion='reduce', timezone_id='UTC')
        await ctx.add_init_script(NO_SW + " try{localStorage.setItem('savora-splash-seen','1')}catch(e){}")
        page = await ctx.new_page(); errs = []
        page.on('pageerror', lambda e: errs.append(str(e)))
        await goto(page); await page.evaluate(open(SEED_PATH).read()); await page.wait_for_timeout(500)
        async def js(code): return await page.evaluate(code)
        async def click(sel):
            await page.evaluate("(s) => { const e = document.querySelector(s); if (!e) throw new Error('fehlt: ' + s); e.click(); }", sel); await page.wait_for_timeout(200)

        # ---- Einstieg (leeres Kochbuch) ----
        await js("() => { const keep = state.recipes; state.recipes = []; state.view = 'home'; render(); window.__keep = keep; }")
        check('Leeres Kochbuch zeigt drei Einstiegsschritte', await js("document.querySelectorAll('.empty-steps li').length") == 3)
        await js("() => { state.recipes = window.__keep; state.view = 'home'; render(); }")

        # ---- Sicherungs-Erinnerung ----
        # v91.15 (Nutzerwunsch): keine Erinnerung mehr auf der Startseite, sie steht als Etikett an «Einstellungen» auf «Mehr»
        chip = "(() => { state.view = 'more'; render(); const c = document.querySelector('.settings-row[data-view=\"settings\"] .settings-row-chip'); return c ? c.textContent.trim() : ''; })()"
        await js("() => { localStorage.removeItem(LAST_BACKUP_KEY); state.lastBackupAt = null; state.view = 'home'; render(); }")
        check('Startseite: keine Sicherungserinnerung mehr', await js("!document.querySelector('.nudge-card')"))
        check('Noch nie gesichert: «Mehr» zeigt «Sicherung fehlt»', await js(chip) == 'Sicherung fehlt')
        await js("() => { state.lastBackupAt = new Date(Date.now() - 20*86400000).toISOString(); }")
        check('Letzte Sicherung vor 20 Tagen: «Mehr» zeigt «Sicherung alt»', await js(chip) == 'Sicherung alt')
        await js("() => { state.lastBackupAt = new Date(Date.now() - 3*86400000).toISOString(); }")
        check('Sicherung vor 3 Tagen: kein Etikett', await js(chip) == '')
        await js("() => { state.lastBackupAt = new Date().toISOString(); state.view = 'home'; render(); }")

        # ---- Naehrwerte abschaltbar ----
        await js("() => { state.activeRecipeId = 'r_legacy_1'; state.view = 'detail'; render(); }")
        check('Standard: Reiter Nährwerte ist da', await js("Array.from(document.querySelectorAll('.tab-v2')).some(b => b.textContent.trim() === 'Nährwerte')"))
        await js("() => { state.view = 'settings-nutrition'; render(); }")
        await click('[data-action="set-show-nutrition"][data-value="0"]')
        check('Ausblenden gespeichert', await js("localStorage.getItem('savora-show-nutrition')") == '0' and await js("state.showNutrition") is False)
        await js("() => { state.activeRecipeId = 'r_legacy_1'; state.view = 'detail'; render(); }")
        check('Aus: Reiter Nährwerte fehlt', not await js("Array.from(document.querySelectorAll('.tab-v2')).some(b => b.textContent.trim() === 'Nährwerte')"))
        opt = await js("() => { state.modal = { type: 'pdf-export', target: 'single', recipeId: 'r_legacy_1', stage: 'options', nutritionDetail: 'off' }; return pdfExportOptionsStage(); }")
        check('Aus: PDF-Dialog ohne Nährwert-Option', 'Nährwerte im PDF' not in opt and 'PDF erstellen' in opt)
        check('Aus: Standard für PDF ist "off"', await js("defaultPdfNutritionDetail('single', 'r_legacy_1')") == 'off')
        await js("() => { state.modal = null; state.view = 'settings-nutrition'; render(); }")
        await click('[data-action="set-show-nutrition"][data-value="1"]')
        await js("() => { state.activeRecipeId = 'r_legacy_1'; state.view = 'detail'; render(); }")
        check('Wieder an: Reiter Nährwerte ist zurück', await js("Array.from(document.querySelectorAll('.tab-v2')).some(b => b.textContent.trim() === 'Nährwerte')"))

        # ---- Kochmodus ----
        await click('[data-action="start-cook"]'); await page.wait_for_selector('.cookmode-overlay.cv3')
        await page.evaluate("() => { const b = document.querySelector('[data-action=\"cook-mise-done\"]'); if (b) b.click(); }")   # v89: Vorbereitung (Mise en place) ueberspringen
        # Schriftgroesse (jetzt im Optionen-Fenster: Normal / Gross / Sehr gross)
        FS = "parseFloat(getComputedStyle(document.querySelector('.cv3-text p')).fontSize)"
        f0 = await js(FS)
        await click('[data-action="cook-sheet"][data-sheet="menu"]'); await page.wait_for_selector('.cv3-seg-btn')
        await click('[data-action="cook-font-set"][data-scale="1"]'); f1 = await js(FS)
        await click('[data-action="cook-font-set"][data-scale="2"]'); f2 = await js(FS)
        check('Schriftgröße: Normal < Gross < Sehr gross', f0 < f1 < f2, f'{f0} {f1} {f2}')
        check('Schriftgröße bleibt gespeichert', await js("localStorage.getItem('savora-cook-scale')") == '2')
        await click('[data-action="cook-font-set"][data-scale="0"]')
        check('Wieder Normal gewählt', await js("localStorage.getItem('savora-cook-scale')") == '0' and await js(FS) == f0)
        seg_small = await js("Array.from(document.querySelectorAll('.cv3-seg-btn')).filter(e => { const r = e.getBoundingClientRect(); return r.height < 43.5 || r.width < 43.5 }).length")
        check('Tippflächen der Schriftgrössen-Tasten mind. 44 px', seg_small == 0, str(seg_small))
        await js("() => { closeModal && closeModal(); if (state.modal) { state.modal = null; render(); } }"); await page.wait_for_timeout(300)
        # Wischen: zum Schritt mit Timer
        async def swipe(dx, duration_ms=None):
            # Finger-Geste mit Pointer Events: runter, in Schritten bewegen, loslassen (wie auf dem Telefon)
            steps = 6
            dur = duration_ms if duration_ms is not None else 120
            ev = "(a) => { const el = document.querySelector('.cookmode-overlay.cv3 .cookmode-body'); el.dispatchEvent(new PointerEvent(a[0], { bubbles: true, pointerId: 1, pointerType: 'touch', isPrimary: true, button: 0, clientX: a[1], clientY: a[2] })); }"
            await page.evaluate(ev, ['pointerdown', 200, 400])
            for i in range(1, steps + 1):
                await page.wait_for_timeout(dur // steps)
                await page.evaluate(ev, ['pointermove', 200 + dx * i / steps, 401])
            await page.evaluate(ev, ['pointerup', 200 + dx, 401])
            await page.wait_for_timeout(450)
        s0 = await js("state.cookStepIndex")
        await swipe(-140); s1 = await js("state.cookStepIndex")
        await swipe(140); s2 = await js("state.cookStepIndex")
        check('Wischen nach links = weiter, nach rechts = zurück', (s0, s1, s2) == (0, 1, 0), str((s0, s1, s2)))
        await swipe(-30, 600); check('Kurzes, langsames Wischen tut nichts', await js("state.cookStepIndex") == 0)
        # Timer: im Schritt 2 starten, Schritt wechseln, Leiste (nur Timer anderer Schritte) zeigt ihn
        await swipe(-140)
        check('Ohne Timer ist die Leiste leer', await js("document.getElementById('cookTimerBar').hidden") is True)
        await click('.cv3-timer[data-state="idle"] [data-action="toggle-timer"]'); await page.wait_for_timeout(300)
        check('Timer im eigenen Schritt läuft in der Karte, Leiste bleibt leer', await js("document.querySelector('.cv3-timer').dataset.state") == 'running' and await js("document.getElementById('cookTimerBar').hidden") is True)
        r0 = await js("Object.values(state.timers)[0].remaining")
        await click('[data-action="timer-plus"]')
        r1 = await js("Object.values(state.timers)[0].remaining")
        check('"+1 Min." verlängert den Timer um 60 Sekunden', 58 <= r1 - r0 <= 62, f'{r0} -> {r1}')
        await page.wait_for_timeout(1300)
        lab = await js("document.querySelector('.cv3-timer .cv3-timer-left').textContent")
        check('Restzeit in der Karte läuft und ist gesetzt', lab != '' and lab != '00:00', lab)
        await swipe(140)   # zurueck zu Schritt 1
        check('Leiste zeigt den Timer in anderen Schritten', await js("!document.getElementById('cookTimerBar').hidden && state.cookStepIndex") == 0)
        lab2 = await js("document.querySelector('#cookTimerBar .cv3-otimer [data-timer-label]').textContent")
        check('Zeit in der Leiste läuft mit und ist gleich wie in der Karte', lab2 != '' and lab2 != '00:00', f'{lab} / {lab2}')
        await click('#cookTimerBar .cv3-otimer'); await page.wait_for_timeout(200)
        check('Tippen auf einen Timer springt zu seinem Schritt', await js("state.cookStepIndex") == 1)
        bad = await js("Array.from(document.querySelectorAll('.cv3-timer button, .cv3-otimer, .cv3-icon')).filter(e => { const r = e.getBoundingClientRect(); return r.height < 43.5 || r.width < 43.5 }).length")
        check('Tippflächen von Timer-Knöpfen, Timer-Leiste und Kopf-Knöpfen mind. 44 px', bad == 0, str(bad))
        await click('[data-action="exit-cook"]'); await page.wait_for_timeout(300)
        check('Kochmodus verlassen: Timer laufen weiter (v95, Timer-Pille)', await js("Object.values(state.timers).filter(t => t.running).length") >= 1)
        check('Keine Seitenfehler', not errs, str(errs[:3]))
        await browser.close()
    print('\nFEHLGESCHLAGEN:', FAIL or 'keine')
asyncio.run(main())
sys.exit(1 if FAIL else 0)
