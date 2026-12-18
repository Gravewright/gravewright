"""Selected-token camera follow with real keyboard, pointer, chrome and scene lifecycle."""
import map_builder as harness


def check_browser(base, seed, output, executable, db_snapshot):
    import django
    django.setup()
    from gravewright.accounts.models import User
    from gravewright.actors.models import Actor
    from gravewright.maps.models import Scene
    from gravewright.tokens.models import Token
    from gravewright.pdf_system.schema import normalize
    scene = Scene.objects.get(pk=seed['broadcastScene'])
    scene.settings = {**scene.settings, 'initialView': {'x': 0, 'y': 0, 'scale': 3.2}}
    scene.save()
    owner = User.objects.get(email='player@map-builder.test')
    actor = Actor.objects.create(campaign_id=seed['campaign'], name='Explorer', data=normalize({}),
                                permissions={str(owner.pk): 'owner'})
    hero = Token.objects.create(scene=scene, actor=actor, grid_x=1, grid_y=1)
    hero_id = str(hero.pk)
    scene_id = str(scene.pk)
    from scripts.runtime_storage import configure_runtime_storage
    configure_runtime_storage(harness.ROOT, output / 't')
    from playwright.sync_api import sync_playwright, expect
    cases, errors = [], []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(**({'executable_path': str(executable)} if executable else {}))
        try:
            pages = {}
            for role in ('gm', 'player'):
                context = browser.new_context(base_url=base, viewport={'width': 1440, 'height': 1000})
                context.add_cookies([{**seed['sessions'][role], 'url': base}])
                page = context.new_page()
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(f"{base}/game/{seed['campaign']}")
                page.wait_for_function('!!window.gravewrightMaps?.board?.viewport()')
                if role == 'gm':
                    page.evaluate("id=>dispatchEvent(new CustomEvent('gravewright:open-scene',{detail:{id}}))", scene_id)
                page.wait_for_function('id=>gravewrightMaps.current?.id===id', arg=scene_id)
                pages[role] = page
            gm, player = pages['gm'], pages['player']
            gm.locator('.game-menubar__logo').click()
            menu = gm.locator('.house-menu')
            menu.locator('[data-house-section=interface]').click()
            menu.locator('[data-interface-mode-choice]').select_option('classic')
            expect(gm.locator('#table-workspace')).to_have_attribute('data-interface-mode', 'classic')
            menu.locator('.house-menu__close').click()

            def view(page=gm):
                return page.evaluate('gravewrightMaps.board.viewport()')

            def token(page=gm):
                rows = page.request.get(f"/api/containers/{seed['campaign']}/maps/{scene_id}/tokens").json()['tokens']
                return next(row for row in rows if row['id'] == hero_id)

            def center(page=gm):
                t, v = token(page), view(page)
                rect = page.locator('.game-board canvas').first.bounding_box()
                return (rect['x'] + v['x'] + (t['gridX'] + .5) * 70 * v['scale'],
                        rect['y'] + v['y'] + (t['gridY'] + .5) * 70 * v['scale'])

            def step(key, expected):
                gm.keyboard.press(key)
                gm.wait_for_function("([id,x])=>gravewrightTokenState.tokens.some(t=>t.id===id&&Math.abs(t.gridX-x)<.001)", arg=[hero_id, expected])
                gm.wait_for_timeout(200)

            gm.wait_for_timeout(350)
            gm.mouse.click(*center())
            gm.wait_for_function('id=>gravewrightTokenSelection.includes(id)', arg=hero_id)
            baseline = view()
            remote_baseline = view(player)
            step('ArrowRight', 2)
            assert view() == baseline, (view(), baseline)
            for x in range(3, 7):
                step('ArrowRight', x)
            followed = view()
            assert followed['x'] < baseline['x'], (followed, baseline)
            assert followed['scale'] == baseline['scale']
            sidebar = gm.locator('.classic-sidebar').bounding_box()
            assert center()[0] + 35 * followed['scale'] <= sidebar['x'] - 45, (center(), sidebar)
            assert view(player) == remote_baseline, (view(player), remote_baseline)
            gm.screenshot(path=str(output / 'follow-sidebar.png'))
            cases.append('Keyboard follows selected token at the sidebar boundary, preserves zoom and leaves other clients alone')

            gm.mouse.move(450, 750)
            gm.mouse.down(button='right')
            gm.mouse.move(220, 790, steps=8)
            gm.mouse.up(button='right')
            gm.wait_for_timeout(350)
            manual = view()
            assert manual['x'] < followed['x'] - 180, (manual, followed)
            gm.wait_for_timeout(350)
            assert view() == manual
            gm.mouse.move(400, 650)
            gm.mouse.wheel(0, 100)
            gm.wait_for_timeout(350)
            zoomed = view()
            assert zoomed['scale'] < manual['scale']
            gm.wait_for_timeout(250)
            assert view() == zoomed
            cases.append('Manual pan and zoom keep their chosen position without a camera snap-back')

            x, y = center()
            before_drag = view()
            gm.mouse.move(x, y)
            gm.mouse.down()
            gm.mouse.move(60, y, steps=12)
            gm.wait_for_timeout(250)
            assert view() == before_drag, (view(), before_drag)
            gm.mouse.up()
            gm.wait_for_timeout(600)
            assert view()['scale'] == before_drag['scale']
            assert center()[0] >= 90, center()
            gm.screenshot(path=str(output / 'follow-after-drag.png'))
            cases.append('Dragged token stays under the pointer; release restores a safe camera boundary')

            # The selected owner's camera also follows remotely confirmed movement.
            player.evaluate("id=>dispatchEvent(new CustomEvent('gravewright:mixed-selection',{detail:{ids:[id]}}))", hero_id)
            player.wait_for_timeout(150)
            before_owner = view(player)
            gm.evaluate("data=>gravewrightRealtime.resourceCommand('tokens','move',data)",
                        {'mapId': scene_id, 'id': hero_id, 'gridX': 6, 'gridY': 6, 'expectedVersion': token()['version']})
            player.wait_for_timeout(500)
            owner_view = view(player)
            assert owner_view['x'] < before_owner['x'] or owner_view['y'] < before_owner['y'], (before_owner, owner_view)
            assert owner_view['scale'] == before_owner['scale']
            player.screenshot(path=str(output / 'player-follow.png'))
            cases.append('The selected owner follows remote token movement with the bottom dock reserved')

            gm.emulate_media(reduced_motion='reduce')
            gm.evaluate("id=>dispatchEvent(new CustomEvent('gravewright:open-scene',{detail:{id}}))", seed['selectedScene'])
            gm.wait_for_function('id=>gravewrightMaps.current?.id===id', arg=seed['selectedScene'])
            gm.wait_for_timeout(200)
            new_scene = view()
            gm.wait_for_timeout(400)
            assert view() == new_scene
            cases.append('Changing scene cancels old camera work; reduced-motion mode needs no extra camera animation')
            assert not errors, errors
        finally:
            browser.close()
    return {'passed': True, 'cases': cases, 'pageErrors': errors}


if __name__ == '__main__':
    harness.check_browser = check_browser
    harness.main()
