"""A GM unlocks doors explicitly before opening them in either table layout."""
import map_builder as harness


def check_browser(base, seed, output, executable, db_snapshot):
    from playwright.sync_api import sync_playwright, expect

    cases, errors = [], []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(**({'executable_path': str(executable)} if executable else {}))
        context = browser.new_context(viewport={'width': 1440, 'height': 1000})
        context.add_cookies([{**seed['sessions']['gm'], 'url': base}])
        page = context.new_page()
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(f"{base}/game/{seed['campaign']}")
        page.wait_for_function('!!window.gravewrightMaps?.board?.viewport()')
        scene = page.evaluate('gravewrightMaps.current.id')
        result = page.evaluate('''mapId => gravewrightRealtime.mapCommand('objects', {
            mapId, area:'walls', action:'create', data:{kind:'door',
                x1:210,y1:210,x2:280,y2:210,door_state:'locked'}})''', scene)
        identifier = result['wall']['id']
        door = page.locator(f'[data-door-id="{identifier}"]')

        def stored():
            return page.evaluate('''async ({scene, identifier}) => {
                const state = await (await fetch(`/api/maps/${scene}/state`)).json();
                return state.walls.find(w => w.id === identifier).door_state;
            }''', {'scene': scene, 'identifier': identifier})

        try:
            for mode in ('gravewright', 'classic'):
                page.locator('.game-menubar__logo').click()
                menu = page.locator('.house-menu')
                menu.locator('[data-house-section=interface]').click()
                menu.locator('[data-interface-mode-choice]').select_option(mode)
                menu.locator('[data-frame-action=close]').click()
                expect(door).to_have_attribute('data-door-state', 'locked')
                door.click()
                door.dblclick()
                door.press('Enter')
                assert stored() == 'locked'
                expect(door).to_have_attribute('data-door-state', 'locked')
                door.click(button='right')
                expect(door).to_have_attribute('data-door-state', 'closed')
                door.click()
                expect(door).to_have_attribute('data-door-state', 'open')
                door.click()
                expect(door).to_have_attribute('data-door-state', 'closed')
                door.click(button='right')
                expect(door).to_have_attribute('data-door-state', 'locked')
                assert stored() == 'locked'
                page.screenshot(path=str(output / f'{mode}-locked-door.png'))
                cases.append(f'{mode}: locked clicks and Enter do nothing; right-click unlocks before opening')
            refused = page.evaluate('''async data => {
                try {
                    await gravewrightRealtime.mapCommand('objects', {
                        mapId:data.scene,area:'walls',action:'door',
                        data:{wall_id:data.identifier,door_state:'open'}});
                    return false;
                } catch { return true; }
            }''', {'scene': scene, 'identifier': identifier})
            assert refused and stored() == 'locked'
            page.reload()
            expect(door).to_have_attribute('data-door-state', 'locked')
            cases.append('The server rejects a stale opening gesture and the lock survives reload')
            assert not errors, errors
        finally:
            browser.close()
    return {'passed': True, 'cases': cases, 'pageErrors': errors}


if __name__ == '__main__':
    harness.check_browser = check_browser
    harness.main()
