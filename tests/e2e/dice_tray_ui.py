"""Shared GM palettes and compact dice composition in isolated browser fixtures."""
import json
import uuid
import map_builder as harness


def check_browser(base, seed, output, executable, db_snapshot):
    from playwright.sync_api import sync_playwright, expect
    cases, errors = [], []
    game = f"{base}/game/{seed['campaign']}"
    endpoint = f"/api/containers/{seed['campaign']}/dice-preferences"
    with sync_playwright() as pw:
        browser = pw.chromium.launch(**({'executable_path': str(executable)} if executable else {}))
        pages = {}
        for role in ('gm', 'player', 'streamer'):
            context = browser.new_context(viewport={'width': 1440, 'height': 1000})
            context.add_cookies([{**seed['sessions'][role], 'url': base}])
            page = context.new_page()
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.goto(game)
            page.wait_for_function('!!window.gravewrightDice && !!window.gravewrightRealtime')
            pages[role] = page
        gm, player = pages['gm'], pages['player']
        tray = gm.locator('#dice-tray')

        def open_tray(page=gm):
            page.evaluate('window.gravewrightDice.toggle()')
            expect(page.locator('#dice-tray')).to_be_visible()

        def settings(page=gm):
            page.locator('.game-menubar__logo').click()
            page.locator('.house-menu__section').nth(2).click()
            return page.locator('[data-dice-settings]')

        def post(page, payload):
            return page.evaluate('''async ({endpoint,payload}) => {
                const {HttpClient}=await import('/static/gravewright_modules/http-client.js');
                try {return {status:200,value:await new HttpClient().post(endpoint,payload)}}
                catch(e){return {status:e.status,message:e.message}}
            }''', {'endpoint': endpoint, 'payload': payload})

        try:
            open_tray(); open_tray(player)
            expect(tray.locator('[data-dice-faces]:visible')).to_have_count(18)
            tray.locator('[data-dice-faces="6"]').click()
            tray.locator('[data-term-step="1"]').click()
            expect(tray.locator('[name=expression]')).to_have_value('2d6')
            tray.locator('[data-term-step="-1"]').click()
            expect(tray.locator('[name=expression]')).to_have_value('1d6')
            tray.locator('[data-term-select]').click()
            tray.locator('[name=selection]').select_option('kh')
            expect(tray.locator('[name=expression]')).to_have_value('1d6kh1')
            tray.locator('[data-dice-action=clear]').click()
            expect(tray.locator('[name=expression]')).to_have_value('')
            tray.locator('[name=expression]').fill('4d6dl1 + 2')
            initial = tray.bounding_box()
            tray.locator('[data-dice-tab=presets]').click()
            expect(tray.locator('[name=expression]')).to_have_value('4d6dl1 + 2')
            assert abs(tray.bounding_box()['width'] - initial['width']) < 1
            tray.locator('[data-preset="pool-sum"]').click()
            expect(tray.locator('[name=expression]')).to_have_value('3d6')
            tray.locator('[data-preset-field=count]').fill('5')
            expect(tray.locator('[name=expression]')).to_have_value('5d6')
            tray.locator('[data-preset-field=count]').fill('0')
            expect(tray.locator('button[type=submit]')).to_be_disabled()
            tray.locator('[name=expression]').fill('1d1')
            expect(tray.locator('button[type=submit]')).to_be_enabled()
            tray.locator('[data-dice-tab=manual]').click()
            expect(tray.locator('[name=expression]')).to_have_value('1d1')
            tray.locator('.dice-presets__saved > summary').click()
            tray.locator('[name=customName]').fill('Synthetic favorite')
            tray.locator('[data-dice-action=save]').click()
            expect(tray.locator('[data-saved-use]')).to_have_count(1)
            tray.locator('[name=keepOpen]').check()
            tray.locator('button[type=submit]').click()
            expect(tray.locator('[data-history-count]')).to_have_text('1', timeout=15000)
            expect(tray).to_be_visible()
            tray.locator('[data-dice-action=close]').click(); open_tray()
            expect(tray.locator('[name=expression]')).to_have_value('1d1')
            tray.locator('[name=keepOpen]').uncheck()
            tray.locator('[data-dice-action=gm]').click()
            expect(tray).to_be_hidden(timeout=15000)
            cases.append('Quantity, term options, direct presets, manual drafts, favorites and public/private rolling')

            group = settings()
            for checkbox in group.locator('[name=faces]').all():
                checkbox.set_checked(checkbox.get_attribute('value') in ('6', '20'))
            group.locator('[type=submit]').click()
            expect(group.locator('[data-dice-settings-status]')).to_have_text('Dice selection saved.')
            expect(player.locator('#dice-tray [data-dice-faces]:visible')).to_have_count(2)
            gm.locator('.house-menu__close').click(); open_tray()
            expect(tray.locator('[data-dice-faces]:visible')).to_have_count(2)
            tray.locator('#dice-faces').fill('7'); tray.locator('[data-dice-action=custom]').click()
            expect(tray.locator('[name=expression]')).to_have_value('1d7')
            tray.locator('[data-dice-action=close]').click()
            for role in ('player','streamer'):
                result = post(pages[role], {'faces':['4'], 'version':1, 'requestId':str(uuid.uuid4())})
                assert result['status'] == 403, result
                expect(pages[role].locator('[data-dice-settings]')).to_have_count(0)
            cases.append('GM palette persists on the server, updates player live and rejects player/streamer writes')

            group = settings()
            group.locator('[value="4"]').check()
            result = post(gm, {'faces':['8'], 'version':1, 'requestId':str(uuid.uuid4())})
            assert result['status'] == 200, result
            group.locator('[type=submit]').click()
            expect(group.locator('[data-dice-settings-error]')).to_contain_text('Review the current selection')
            expect(group.locator('[value="8"]')).to_be_checked()
            expect(group.locator('[value="4"]')).not_to_be_checked()
            group.locator('[value="8"]').uncheck(); group.locator('[type=submit]').click()
            expect(group.locator('[data-dice-settings-error]')).to_contain_text('at least one')
            group.locator('[data-dice-settings-reset]').click(); group.locator('[type=submit]').click()
            expect(group.locator('[data-dice-settings-status]')).to_have_text('Dice selection saved.')
            gm.locator('.house-menu__close').click()
            gm.reload(); gm.wait_for_function('!!window.gravewrightDice'); open_tray()
            expect(tray.locator('[data-saved-use]')).to_have_count(1)
            expect(tray.locator('[data-dice-faces]:visible')).to_have_count(18)
            cases.append('Concurrent edit conflicts refresh without overwriting; empty selection rejected; restore and reload')
            tray.locator('[data-dice-action=history]').click()
            tray.locator('[data-dice-action=clear]').click()
            tray.locator('[data-dice-faces="20"]').click()
            tray.locator('.dice-tray__more > summary').click()
            tray.locator('[name=label]').fill('Synthetic long roll name with accents áéíóú — test')
            tray.locator('[name=repeat]').fill('12')
            tray.locator('.dice-tray__more > summary').click()
            expect(tray.locator('[data-options-summary]')).to_contain_text('12 rolls')
            gm.set_viewport_size({'width':320,'height':844})
            tray.evaluate("n=>{n.style.left='8px';n.style.top='60px'}")
            assert tray.evaluate('n=>n.scrollWidth<=n.clientWidth')
            gm.screenshot(path=str(output/'dice-long-name-320.png'))
            gm.set_viewport_size({'width':1440,'height':1000})


            tray.locator('[data-dice-action=close]').click()
            from dice_validation import check as validate_submissions
            validate_submissions(gm, player, seed, output)
            tray.locator('[data-dice-action=close]').click()
            open_tray()
            tray.locator('[name=expression]').fill('1d1')
            with gm.expect_popup() as opened:
                tray.locator('[data-dice-action=detach]').click()
            detached = opened.value
            expect(detached.locator('#dice-tray')).to_be_visible()
            expect(detached.locator('[name=expression]')).to_have_value('1d1')
            detached.locator('[name=keepOpen]').check()
            detached.locator('#dice-tray button[type=submit]').click()
            expect(detached.locator('#dice-tray button[type=submit]')).to_be_enabled(timeout=15000)
            expect(detached.locator('#dice-tray')).to_be_visible()
            detached.screenshot(path=str(output/'dice-detached.png'))
            detached.close()
            # The shared window manager adopts the tray back after popup closure.
            expect(tray).to_have_count(1)
            gm.evaluate('window.gravewrightDice.close()')
            cases.append('Submitted fields validate independently; detached tray rolls and returns to the table')

            for locale, label in [('en','Keep open'),('pt-BR','Manter aberta'),('es','Mantener abierta')]:
                harness.change_locale(gm, locale, seed['campaign'])
                gm.reload(); gm.wait_for_function('!!window.gravewrightDice'); open_tray()
                expect(tray.locator('.dice-tray__footer label')).to_have_text(label)
                tray.locator('[data-dice-action=history]').click()
                for mode in ('manual','presets'):
                    tray.locator(f'[data-dice-tab={mode}]').click()
                    if mode == 'presets': tray.locator('[data-preset=pool-sum]').click()
                    for width in (1440,390,320):
                        gm.set_viewport_size({'width':width,'height':844})
                        # Window manager normally clamps after a user resize; reset position for narrow fixtures.
                        tray.evaluate("node=>{node.style.left='8px';node.style.top='60px';node.style.width='';node.style.height=''}")
                        metrics = tray.evaluate('''root=>({overflow:root.scrollWidth>root.clientWidth,
                            tiny:[...root.querySelectorAll('button,label,summary,small')].filter(n=>n.getClientRects().length && parseFloat(getComputedStyle(n).fontSize)<12).map(n=>[n.outerHTML,getComputedStyle(n).fontSize]),
                            footer:root.querySelector('.dice-tray__footer').getBoundingClientRect().bottom,
                            right:root.getBoundingClientRect().right})''')
                        gm.screenshot(path=str(output/f'dice-{locale}-{mode}-{width}.png'))
                        assert not metrics['overflow'] and not metrics['tiny'], metrics
                        assert metrics['right'] <= width and metrics['footer'] <= 844, metrics
                gm.set_viewport_size({'width':1440,'height':1000})
                tray.evaluate("n=>{n.style.width='754px';n.style.height='700px'}")
                tray.locator('[data-dice-tab=manual]').click()
                assert tray.bounding_box()['width'] == 754
                tray.locator('[data-dice-tab=presets]').click()
                assert tray.bounding_box()['width'] == 754
                gm.screenshot(path=str(output/f'dice-{locale}-wide.png'))
                tray.locator('[data-dice-action=close]').click()
                settings(); gm.set_viewport_size({'width':320,'height':844})
                group = gm.locator('[data-dice-settings]'); group.scroll_into_view_if_needed()
                assert group.evaluate('e=>e.scrollWidth<=e.clientWidth')
                gm.screenshot(path=str(output/f'dice-{locale}-preferences.png'))
                gm.locator('.house-menu__close').click(); gm.set_viewport_size({'width':1440,'height':1000})
            cases.append('English, Portuguese and Spanish in both modes at 1440/390/320px, resized columns and preferences')
            assert not errors, errors
        finally:
            browser.close()
    return {'passed':True,'cases':cases,'pageErrors':errors}


if __name__ == '__main__':
    harness.check_browser = check_browser
    harness.main()
