"""GM light radius handles preview locally, save on release and cancel safely."""
import map_builder as harness


def check_browser(base, seed, output, executable, db_snapshot):
    from scripts.runtime_storage import configure_runtime_storage
    configure_runtime_storage(harness.ROOT, output / 't')
    from playwright.sync_api import sync_playwright, expect

    cases, errors = [], []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(**({'executable_path': str(executable)} if executable else {}))
        try:
            pages = {}
            scene = seed['broadcastScene']
            for role in ('gm', 'player'):
                context = browser.new_context(viewport={'width': 1440, 'height': 1000})
                context.add_cookies([{**seed['sessions'][role], 'url': base}])
                page = context.new_page()
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(f"{base}/game/{seed['campaign']}")
                page.wait_for_function('!!window.gravewrightMaps?.board?.viewport()')
                if role == 'gm':
                    page.evaluate("id => dispatchEvent(new CustomEvent('gravewright:open-scene',{detail:{id}}))", scene)
                page.wait_for_function('id => gravewrightMaps.current?.id === id', arg=scene)
                page.evaluate("window.addEventListener('gravewright:map-layers',e=>window.lightState=e.detail)")
                pages[role] = page
            gm, player = pages['gm'], pages['player']

            def command(area, action, data):
                return gm.evaluate("a => gravewrightRealtime.mapCommand('objects',a)",
                    {'mapId': scene, 'area': area, 'action': action, 'data': data})

            command('lighting', 'update', {'mode': 'dynamic', 'darkness': .7})
            light = command('lights', 'create', {'x': 200, 'y': 256, 'bright_radius': .75, 'dim_radius': 1.5})['light']

            def world(x, y):
                return gm.evaluate("p=>{const b=document.querySelector('.selection-workspace').getBoundingClientRect(),v=gravewrightMaps.board.viewport();return {x:b.x+v.x+p.x*v.scale,y:b.y+v.y+p.y*v.scale}}", {'x': x, 'y': y})

            def mouse_at(p):
                gm.mouse.move(p['x'], p['y'], steps=8)

            def current():
                return gm.evaluate('lightState.lights[0]')

            handle = gm.locator('[data-light-resize][role=slider]')
            ring = gm.locator('[data-light-range]')
            for mode in ('gravewright', 'classic'):
                gm.locator('.game-menubar__logo').click()
                menu = gm.locator('.house-menu')
                menu.locator('[data-house-section=interface]').click()
                menu.locator('[data-interface-mode-choice]').select_option(mode)
                menu.locator('[data-frame-action=close]').click()
                gm.get_by_role('group', name='Layers', exact=True).get_by_role('button', name='Lighting', exact=True).click()
                command('lights', 'update', {'light_id': light['id'], 'dim_radius': 1.5, 'bright_radius': .75})
                gm.wait_for_function('lightState?.lights[0]?.dim_radius===1.5')
                p = world(200, 256)
                gm.mouse.click(p['x'], p['y'])
                expect(handle).to_be_visible()
                expect(ring).to_have_attribute('r', '105')
                expect(player.locator('[data-light-range],[data-light-resize]')).to_have_count(0)
                # Renderer receives the changing light before any persisted update.
                gm.evaluate("""()=>{window.radiusPreviews=[];const board=gravewrightMaps.board,update=board.update.bind(board);board.update=(props)=>{if(props.state?.lights[0])radiusPreviews.push(props.state.lights[0].dim_radius);return update(props)}}""")
                box = handle.bounding_box()
                mouse_at({'x': box['x'] + box['width']/2, 'y': box['y'] + box['height']/2})
                gm.mouse.down()
                mouse_at(world(200 + 210, 256))
                gm.wait_for_function('radiusPreviews.some(r=>r>2.9)')
                assert current()['dim_radius'] == 1.5
                expect(ring).to_have_attribute('r', '210')
                gm.mouse.up()
                gm.wait_for_function('lightState.lights[0].dim_radius===3')
                assert current()['bright_radius'] == 1.5
                player.wait_for_function('lightState.lights[0].dim_radius===3')
                gm.screenshot(path=str(output / f'{mode}-radius.png'))

                # The whole circumference, not only the handle, can resize.
                mouse_at(world(200, 256 + 210))
                gm.mouse.down()
                mouse_at(world(200, 256 + 140))
                gm.mouse.up()
                gm.wait_for_function('lightState.lights[0].dim_radius===2')
                assert current()['bright_radius'] == 1
                box = handle.bounding_box()
                mouse_at({'x': box['x'] + box['width']/2, 'y': box['y'] + box['height']/2})
                gm.mouse.down()
                mouse_at(world(200 + 70, 256))
                gm.keyboard.press('Escape')
                gm.mouse.up()
                gm.wait_for_timeout(200)
                assert current()['dim_radius'] == 2
                expect(handle).to_have_count(0)
                p = world(200, 256)
                gm.mouse.click(p['x'], p['y'])
                handle.focus()
                gm.keyboard.press('ArrowRight')
                gm.wait_for_function('lightState.lights[0].dim_radius===2.1')
                expect(handle).to_be_focused()
                cases.append(f'{mode}: drag previews, saves, syncs; edge resizes; Escape cancels; arrows resize; GM only')

            # Range follows viewport changes and unlimited lights have no false boundary.
            gm.mouse.move(700, 500)
            gm.mouse.wheel(0, 240)
            gm.wait_for_timeout(250)
            p = world(200, 256)
            gm.mouse.click(p['x'], p['y'])
            expect(handle).to_be_visible()
            box = handle.bounding_box()
            expected = world(200 + 2.1*70, 256)
            assert abs(box['x'] + box['width']/2 - expected['x']) < 2
            # An open editor follows map changes instead of overwriting them later.
            gm.evaluate("data => dispatchEvent(new CustomEvent('gravewright:selection-edit',{detail:{object:{kind:'light',data}}}))", current())
            editor = gm.locator('.light-editor')
            command('lights', 'update', {'light_id': light['id'], 'dim_radius': 3, 'bright_radius': 1.5})
            expect(editor.locator('[name=dim_radius]')).to_have_value('3')
            expect(editor.locator('[name=bright_radius]')).to_have_value('1.5')
            editor.locator('[name=enabled]').uncheck()
            gm.wait_for_function('lightState.lights[0].enabled===false')
            assert current()['dim_radius'] == 3
            editor.locator('[data-window-action=close],[data-frame-action=close]').first.click()
            cases.append('Open light editor stays synchronized with on-map radius edits')

            for locale, label in [('en', 'Light radius'), ('pt-BR', 'Raio da luz'), ('es', 'Radio de la luz')]:
                harness.change_locale(gm, locale, seed['campaign'])
                gm.reload()
                gm.wait_for_function('!!window.gravewrightMaps?.board?.viewport()')
                gm.evaluate("id => dispatchEvent(new CustomEvent('gravewright:open-scene',{detail:{id}}))", scene)
                gm.wait_for_function('id => gravewrightMaps.current?.id === id', arg=scene)
                gm.evaluate("window.addEventListener('gravewright:map-layers',e=>window.lightState=e.detail)")
                # Opening the existing light switches to the lighting selection layer.
                gm.evaluate("data => dispatchEvent(new CustomEvent('gravewright:selection-edit',{detail:{object:{kind:'light',data}}}))", light)
                editor.locator('[data-window-action=close],[data-frame-action=close]').first.click()
                p = world(200, 256)
                gm.mouse.click(p['x'], p['y'])
                expect(handle).to_have_attribute('aria-label', label)
                expect(handle).to_have_attribute('aria-valuenow', '3')
            cases.append('Radius survives reload; handle translated in English, Portuguese and Spanish')
            command('lights', 'update', {'light_id': light['id'], 'dim_radius': 0})
            expect(handle).to_have_count(0)
            expect(ring).to_have_count(0)
            cases.append('Zoom keeps the handle aligned; unlimited light has no finite ring')
            assert not errors, errors
        finally:
            browser.close()
    return {'passed': True, 'cases': cases, 'pageErrors': errors}


if __name__ == '__main__':
    harness.check_browser = check_browser
    harness.main()
