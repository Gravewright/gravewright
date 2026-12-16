"""Exercise the shared table menubar with disposable GM and player sessions."""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

import map_builder as harness


def name_fixture(campaign, output):
    """Use a long campaign name without touching the operator's database."""
    assert Path(os.environ['GRAVEWRIGHT_DATABASE']).resolve() == output / 'fixture' / 'review.sqlite3'
    source = '''
import os
from gravewright.campaigns.models import Campaign
Campaign.objects.filter(pk=os.environ['MENUBAR_REVIEW_CAMPAIGN']).update(
    name='Synthetic tabletop workshop — a deliberately long campaign name for compact navigation and translated controls')
'''
    subprocess.run([sys.executable, '-B', 'manage.py', 'shell', '-c', source],
                   cwd=harness.ROOT, env={**os.environ, 'MENUBAR_REVIEW_CAMPAIGN': campaign},
                   check=True, capture_output=True, text=True)


def check_browser(base, seed, output, executable, db_snapshot):
    from playwright.sync_api import expect, sync_playwright

    errors, cases, contexts = [], [], []
    campaign = seed['campaign']
    name_fixture(campaign, output)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            **({'executable_path': str(executable)} if executable else {}))

        def ready(page):
            page.wait_for_function('''!!window.gravewrightMaps?.board?.viewport()
                && !!window.gravewrightDice
                && !!document.querySelector('[data-menubar-audio-popover] .individual-audio__volume')
                && !document.querySelector('[data-audio-control="volume"]')''')

        def client(role):
            context = browser.new_context(viewport={'width': 1440, 'height': 1000})
            contexts.append(context)
            context.add_cookies([{**seed['sessions'][role], 'url': base}])
            page = context.new_page()
            page.on('pageerror', lambda error: errors.append(f'{role}: {error}'))
            response = page.goto(f'{base}/game/{campaign}')
            assert response and response.ok, f'Table page failed: {response.status if response else "no response"}'
            ready(page)
            return page

        def mode(page, value):
            page.locator('.game-menubar__logo').click()
            menu = page.locator('.house-menu')
            expect(menu).to_be_visible()
            menu.locator('[data-house-section=interface]').click()
            menu.locator('[data-interface-mode-choice]').select_option(value)
            expect(page.locator('#table-workspace')).to_have_attribute('data-interface-mode', value)
            menu.locator('.house-menu__close').click()

        def layer(page, name):
            return page.locator(f'[data-menubar-shortcut="layer-{name}"]')

        def geometry(page, owner):
            page.mouse.move(2, 100)
            metrics = page.locator('.game-menubar').evaluate('''bar => {
                const bounds=bar.getBoundingClientRect();
                const buttons=[...bar.querySelectorAll('button')].filter(button=>
                    button.getClientRects().length && !button.closest(
                        '[data-menubar-menu], [data-menubar-audio-popover], .game-roster'));
                return {height:bounds.height, width:bounds.width, viewport:innerWidth,
                    controls:buttons.map(button=>{const b=button.getBoundingClientRect();return {
                        name:button.getAttribute('aria-label')||button.title||button.textContent.trim(),
                        fits:b.left>=-1&&b.right<=innerWidth+1&&b.top>=bounds.top-1&&b.bottom<=bounds.bottom+1,
                        reachable:button.contains(document.elementFromPoint(b.x+b.width/2,b.y+b.height/2)),
                        height:b.height, width:b.width};})};
            }''')
            assert abs(metrics['height'] - 36) < 1, metrics
            assert abs(metrics['width'] - metrics['viewport']) < 1, metrics
            assert all(c['fits'] and c['reachable'] and c['name'] and c['height'] >= 24
                       and c['width'] >= 24 for c in metrics['controls']), metrics
            for selector in ('.game-menubar__logo',
                             '[data-menubar-audio-toggle]', '.game-menubar__roster > button'):
                expect(page.locator(selector)).to_be_visible()
            for selector in ('.game-menubar__library', '.game-menubar__settings'):
                source = page.locator(selector)
                if not source.is_visible():
                    expect(source).to_have_attribute('data-menubar-overflowed', '')
                    expect(page.locator('[data-menubar-more]')).to_be_visible()
                    expect(page.locator('[data-menubar-menu]').get_by_role(
                        'menuitem', name=source.get_attribute('aria-label'), exact=True,
                        include_hidden=True)).to_have_count(1)
            if owner:
                active = page.locator('[data-menubar-shortcut^="layer-"][aria-pressed=true]')
                expect(active).to_have_count(1)
                expect(active).to_be_visible()
            else:
                expect(page.locator('[data-menubar-shortcut]')).to_have_count(0)

        def audio(page):
            popover = page.locator('[data-menubar-audio-popover]')
            if not popover.is_visible():
                page.locator('[data-menubar-audio-toggle]').click()
            expect(popover).to_be_visible()
            expect(popover.locator('[data-frame-action]')).to_have_count(0)
            expect(popover.locator('header')).to_have_count(0)
            assert popover.get_attribute('data-movable') is None
            bounds = popover.bounding_box()
            assert bounds and bounds['x'] >= 0 and bounds['x'] + bounds['width'] <= page.viewport_size['width'] + 1, bounds
            return popover

        def range_value(control, count):
            control.focus()
            control.press('Home')
            for _ in range(count):
                control.press('ArrowRight')

        gm = None
        try:
            gm = client('gm')
            layers = ('game', 'gm', 'composition', 'audio', 'effects', 'walls', 'lighting')
            for layout in ('gravewright', 'classic'):
                mode(gm, layout)
                for width in (1440, 320):
                    gm.set_viewport_size({'width': width, 'height': 900})
                    for number, name in enumerate(layers, 1):
                        gm.keyboard.press(f'F{number}')
                        expect(layer(gm, name)).to_have_attribute('aria-pressed', 'true')
                        expect(layer(gm, name)).to_be_visible()
                        geometry(gm, True)
                    gm.keyboard.press('F1')
                    if width == 320:
                        gm.locator('[data-menubar-more]').click()
                        menu = gm.locator('[data-menubar-menu]')
                        expect(menu).to_be_visible()
                        gm.screenshot(path=str(output / f'menubar-{layout}-overflow-320.png'))
                        hidden = next(name for name in layers if not layer(gm, name).is_visible())
                        label = layer(gm, hidden).get_attribute('aria-label')
                        menu.get_by_role('menuitemradio', name=label, exact=True).click()
                        expect(layer(gm, hidden)).to_have_attribute('aria-pressed', 'true')
                        expect(layer(gm, hidden)).to_be_visible()
                        expect(menu).to_be_hidden()
                        gm.locator('[data-menubar-more]').click()
                        gm.keyboard.press('Escape')
                        expect(menu).to_be_hidden()
                        expect(gm.locator('[data-menubar-more]')).to_be_focused()
                        gm.keyboard.press('F1')
                gm.set_viewport_size({'width': 1440, 'height': 1000})
            cases.append('Both modes retain all seven real layer actions and F1–F7, including hidden overflow entries at 320px')

            popover = audio(gm)
            master = popover.locator('.individual-audio__volume')
            gm.evaluate('window.__menubarAudio = document.querySelector(".individual-audio__volume")')
            range_value(master, 37)
            expect(master).to_have_value('37')
            gm.wait_for_function('localStorage.getItem("gravewright.audio.volume")==="0.37"')
            toggles = popover.locator('.individual-audio__toggle')
            toggles.nth(0).click()
            expect(toggles.nth(0)).to_have_attribute('aria-pressed', 'true')
            toggles.nth(0).click()
            expect(toggles.nth(0)).to_have_attribute('aria-pressed', 'false')
            gm.wait_for_function('localStorage.getItem("gravewright.audio.muted")==="true"')
            toggles.nth(1).click()
            mixer = popover.locator('.individual-audio__mixer')
            expect(mixer).to_be_visible()
            expect(mixer.locator('input[type=range]')).to_have_count(4)
            range_value(mixer.locator('input[type=range]').first, 25)
            gm.wait_for_function('JSON.parse(localStorage.getItem("gravewright.audio.channels")).music===0.25')
            gm.screenshot(path=str(output / 'menubar-audio-mixer.png'))
            gm.set_viewport_size({'width': 320, 'height': 900})
            audio(gm)
            bounds = mixer.bounding_box()
            assert bounds and bounds['x'] >= 0 and bounds['x'] + bounds['width'] <= 321, bounds
            gm.screenshot(path=str(output / 'menubar-audio-mixer-320.png'))
            gm.set_viewport_size({'width': 1440, 'height': 1000})
            gm.keyboard.press('Escape')
            expect(mixer).to_be_hidden()
            gm.keyboard.press('Escape')
            expect(popover).to_be_hidden()
            expect(gm.locator('[data-classic-panel=chat]')).to_be_visible()
            expect(gm.locator('[data-menubar-audio-toggle]')).to_be_focused()
            mode(gm, 'gravewright')
            assert gm.evaluate('window.__menubarAudio===document.querySelector(".individual-audio__volume")')
            gm.reload()
            ready(gm)
            popover = audio(gm)
            expect(popover.locator('.individual-audio__volume')).to_have_value('37')
            expect(popover.locator('.individual-audio__toggle').first).to_have_attribute('aria-pressed', 'false')
            popover.locator('.individual-audio__toggle').nth(1).click()
            expect(popover.locator('.individual-audio__mixer input').first).to_have_value('0.25')
            gm.locator('[data-menubar-audio-toggle]').click()
            cases.append('Original audio widget handles real volume, mute and mixer changes, survives mode changes, and restores local preferences after reload')

            for layout in ('gravewright', 'classic'):
                mode(gm, layout)
                gm.locator('.game-menubar__library').click()
                expect(gm.locator('.upload-library')).to_be_visible()
                expect(gm.locator('[data-library-body]')).to_be_visible()
                gm.locator('[data-library-close]').click()
                expect(gm.locator('.upload-library')).to_be_hidden()
                roster = gm.locator('.game-menubar__roster > button')
                roster.click()
                expect(gm.locator('.game-roster')).to_be_visible()
                expect(roster).to_have_attribute('aria-expanded', 'true')
                roster.click()
                expect(gm.locator('.game-roster')).to_be_hidden()
                gm.locator('.game-menubar__logo').click()
                expect(gm.locator('.house-menu')).to_be_visible()
                expect(gm.locator('.house-menu [data-house-section]')).to_have_count(8)
                gm.locator('.house-menu__close').click()
                for width in (1440, 320):
                    gm.set_viewport_size({'width': width, 'height': 900})
                    gm.evaluate('() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))')
                    settings = gm.locator('.game-menubar__settings')
                    if settings.is_visible():
                        settings.click()
                    else:
                        gm.locator('[data-menubar-more]').click()
                        gm.locator('[data-menubar-menu]').get_by_role(
                            'menuitem', name=settings.get_attribute('aria-label'), exact=True).click()
                    house = gm.locator('.house-menu')
                    expect(house).to_be_visible()
                    expect(house).to_have_attribute('aria-modal', 'true')
                    gm.keyboard.press('Tab')
                    assert house.evaluate('node=>node.contains(document.activeElement)')
                    house.evaluate('''node => {
                        const controls=[...node.querySelectorAll('button,input,select,textarea,a[href],[tabindex]')]
                            .filter(control=>!control.disabled&&control.tabIndex>=0&&control.getClientRects().length);
                        controls.at(-1).focus();
                    }''')
                    gm.keyboard.press('Tab')
                    assert house.evaluate('node=>node.contains(document.activeElement)')
                    gm.keyboard.press('Shift+Tab')
                    assert house.evaluate('node=>node.contains(document.activeElement)')
                    gm.keyboard.press('Escape')
                    expect(house).to_be_hidden()
                gm.set_viewport_size({'width': 1440, 'height': 1000})
            cases.append('Both modes open the existing House, asset library and connected-player roster')

            for locale in ('en', 'pt-BR', 'es'):
                harness.change_locale(gm, locale, campaign)
                gm.reload()
                ready(gm)
                for layout in ('gravewright', 'classic'):
                    mode(gm, layout)
                    for width in (1440, 1024, 390, 320):
                        gm.set_viewport_size({'width': width, 'height': 900})
                        geometry(gm, True)
                        if width in (1440, 320):
                            gm.screenshot(path=str(output / f'menubar-{locale}-{layout}-{width}.png'))
                    gm.set_viewport_size({'width': 1440, 'height': 1000})
            cases.append('Long campaign names and English, Portuguese and Spanish controls fit one 36px row at 1440, 1024, 390 and 320px in both modes')

            player = client('player')
            for layout in ('gravewright', 'classic'):
                mode(player, layout)
                for width in (1440, 320):
                    player.set_viewport_size({'width': width, 'height': 900})
                    geometry(player, False)
                    expect(player.locator('[data-menubar-menu] [role=menuitemradio]')).to_have_count(0)
                    audio(player)
                    expect(player.locator('[data-menubar-audio-popover] .individual-audio__volume')).to_be_visible()
                    player.locator('[data-menubar-audio-toggle]').click()
                player.set_viewport_size({'width': 1440, 'height': 1000})
            player.screenshot(path=str(output / 'menubar-player.png'))
            cases.append('Player navigation preserves personal audio and shared actions without exposing GM layers or scene editing')

            gm.keyboard.press('F8')
            gm.wait_for_url('**/map-builder?project=*')
            cases.append('F8 still opens the actual scene editor')
            leave = player.locator('.game-menubar__leave')
            leave.click()
            player.wait_for_url('**/inside')
            cases.append('Original leave action returns to Inside')
            assert not errors, errors
        finally:
            if gm and not gm.is_closed():
                try:
                    gm.screenshot(path=str(output / 'last-state.png'), timeout=2000)
                except Exception:
                    pass
            for context in contexts:
                context.close()
            browser.close()
    return {'passed': True, 'cases': cases, 'pageErrors': errors}


if __name__ == '__main__':
    harness.check_browser = check_browser
    harness.main()
