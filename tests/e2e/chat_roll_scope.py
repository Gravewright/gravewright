"""Real slash commands across two scenes, history, reconnect and translations."""
import json
import map_builder as harness


def check_browser(base, seed, output, executable, db_snapshot):
    from scripts.runtime_storage import configure_runtime_storage
    configure_runtime_storage(harness.ROOT, output / 't')
    from playwright.sync_api import sync_playwright, expect

    errors, cases, frames = [], [], {'gm': [], 'player': []}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(**({'executable_path': str(executable)} if executable else {}))
        try:
            pages = {}
            for role in ('gm', 'player'):
                context = browser.new_context(viewport={'width': 1440, 'height': 1000})
                context.add_cookies([{**seed['sessions'][role], 'url': base}])
                page = context.new_page()
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.on('websocket', lambda socket, role=role: socket.on('framereceived',
                    lambda payload: frames[role].append(json.loads(payload))))
                page.goto(f"{base}/game/{seed['campaign']}")
                page.wait_for_function('!!window.gravewrightRealtime && !!window.gravewrightMaps?.board')
                page.locator('.game-menubar__logo').click()
                menu = page.locator('.house-menu')
                menu.locator('[data-house-section=interface]').click()
                menu.locator('[data-interface-mode-choice]').select_option('classic')
                menu.locator('[data-frame-action=close]').click()
                page.locator('[data-classic-panel=chat]').click()
                pages[role] = page
            gm, player = pages['gm'], pages['player']
            gm.wait_for_function('id=>gravewrightMaps.current?.id===id', arg=seed['selectedScene'])
            player.wait_for_function('id=>gravewrightMaps.current?.id===id', arg=seed['broadcastScene'])
            def formulas(page, values):
                expect(page.locator('#chat-log .dice-result__formula code')).to_have_text(values)

            def send(page, text):
                field = page.locator('#chat-form textarea')
                field.fill(text)
                field.press('Enter')
                expect(field).to_have_value('')

            field = gm.locator('#chat-form textarea')
            field.fill('/rs')
            expect(gm.locator('.chat-command-menu [role=option]')).to_have_count(1)
            field.press('Enter')
            expect(field).to_have_value('/rs ')
            send(gm, '/rs 1d1')
            formulas(gm, ['1d1'])
            send(gm, '/roll 2d1')
            formulas(player, ['2d1'])
            assert not any(frame.get('type') == 'chat.message' and frame['payload'].get('sceneId') == seed['selectedScene'] for frame in frames['player'])
            send(gm, '/r 3d1')
            formulas(player, ['2d1', '3d1'])
            send(player, '/RS 4d1')
            send(player, '/roll 5d1')
            formulas(gm, ['1d1', '2d1', '3d1', '5d1'])
            formulas(player, ['2d1', '3d1', '4d1', '5d1'])
            public = [frame['payload'] for frame in frames['player'] if frame.get('type') == 'chat.message' and frame['payload'].get('roll', {}).get('expression') == '2d1']
            assert public and all(row['sceneId'] is None for row in public)
            cases.append('Slash suggestions and real /rs, /roll, /r commands preserve scene and campaign scopes across clients')

            gm.evaluate('id=>gravewright.maps.navigate({mapId:id})', seed['broadcastScene'])
            formulas(gm, ['2d1', '3d1', '4d1', '5d1'])
            gm.reload()
            formulas(gm, ['2d1', '3d1', '4d1', '5d1'])
            gm.evaluate('id=>gravewright.maps.navigate({mapId:id})', seed['selectedScene'])
            formulas(gm, ['1d1', '2d1', '3d1', '5d1'])
            gm.locator('.game-menubar__logo').click()
            menu = gm.locator('.house-menu')
            menu.locator('[data-house-section=interface]').click()
            menu.locator('[data-interface-mode-choice]').select_option('gravewright')
            menu.locator('[data-frame-action=close]').click()
            if not gm.locator('#chat-log').is_visible(): gm.evaluate('gravewrightRealtime.toggleChat()')
            send(gm, '/roll 6d1')
            formulas(player, ['2d1', '3d1', '4d1', '5d1', '6d1'])
            cases.append('History and reload retain campaign rolls while scene rolls follow map navigation in both layouts')

            for locale, texts in (
                ('en', ['Roll for the campaign · /roll 2d6+1', 'Roll for the current scene · /rs 2d6+1']),
                ('pt-BR', ['Rolar para toda a campanha · /roll 2d6+1', 'Rolar para o mapa atual · /rs 2d6+1']),
                ('es', ['Tirar para toda la campaña · /roll 2d6+1', 'Tirar para el mapa actual · /rs 2d6+1']),
            ):
                harness.change_locale(gm, locale, seed['campaign'])
                gm.reload()
                gm.wait_for_function('!!window.gravewrightRealtime')
                if not gm.locator('#chat-log').is_visible(): gm.evaluate('gravewrightRealtime.toggleChat()')
                gm.locator('#chat-form textarea').fill('/')
                options = gm.locator('.chat-command-menu [role=option]')
                expect(options).to_have_count(6)
                for index, text in enumerate(texts):
                    expect(options.nth(index).locator('span')).to_have_text(text)
                gm.screenshot(path=str(output / f'commands-{locale}.png'))
            cases.append('Command descriptions are localized through Translator in English, Portuguese and Spanish')
            assert not errors, errors
        finally:
            browser.close()
    return {'passed': True, 'cases': cases, 'pageErrors': errors}


if __name__ == '__main__':
    harness.check_browser = check_browser
    harness.main()
