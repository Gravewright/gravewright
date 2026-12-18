"""Diagonal token movement through real keyboard chords, dragging and wall collisions."""
import map_builder as harness


def check_browser(base, seed, output, executable, db_snapshot):
    import django
    django.setup()
    from gravewright.accounts.models import User
    from gravewright.actors.models import Actor
    from gravewright.tokens.models import Token
    from gravewright.pdf_system.schema import normalize
    owner = User.objects.get(email='player@map-builder.test')
    actor = Actor.objects.create(campaign_id=seed['campaign'], name='Explorer', data=normalize({}),
                                permissions={str(owner.pk): 'owner'})
    hero = Token.objects.create(scene_id=seed['broadcastScene'], actor=actor, grid_x=2, grid_y=2)
    hero_id, scene_id = str(hero.pk), seed['broadcastScene']
    from scripts.runtime_storage import configure_runtime_storage
    configure_runtime_storage(harness.ROOT, output / 't')
    from playwright.sync_api import sync_playwright, expect
    cases, errors = [], []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(**({'executable_path': str(executable)} if executable else {}))
        try:
            context = browser.new_context(base_url=base, viewport={'width': 1440, 'height': 1000})
            context.add_cookies([{**seed['sessions']['gm'], 'url': base}])
            page = context.new_page()
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto(f"{base}/game/{seed['campaign']}")
            page.wait_for_function('!!window.gravewrightMaps?.board?.viewport()')
            page.evaluate("id=>dispatchEvent(new CustomEvent('gravewright:open-scene',{detail:{id}}))", scene_id)
            page.wait_for_function('id=>gravewrightMaps.current?.id===id', arg=scene_id)

            page.locator('.game-menubar__logo').click()
            menu = page.locator('.house-menu')
            menu.locator('[data-house-section=interface]').click()
            menu.locator('[data-interface-mode-choice]').select_option('classic')
            expect(page.locator('#table-workspace')).to_have_attribute('data-interface-mode', 'classic')
            menu.locator('.house-menu__close').click()

            def token():
                rows = page.request.get(f"/api/containers/{seed['campaign']}/maps/{scene_id}/tokens").json()['tokens']
                return next(row for row in rows if row['id'] == hero_id)

            def at(x, y):
                page.wait_for_function("([id,x,y])=>gravewrightTokenState.tokens.some(t=>t.id===id&&Math.abs(t.gridX-x)<.001&&Math.abs(t.gridY-y)<.001)", arg=[hero_id, x, y])
                page.wait_for_timeout(180)
                t = token()
                assert abs(t['gridX'] - x) < .001 and abs(t['gridY'] - y) < .001, t

            def reset(x=2, y=2):
                page.evaluate("data=>gravewrightRealtime.resourceCommand('tokens','move',data)",
                              {'mapId': scene_id, 'id': hero_id, 'gridX': x, 'gridY': y, 'expectedVersion': token()['version']})
                at(x, y)

            def center():
                t = token()
                v = page.evaluate('gravewrightMaps.board.viewport()')
                rect = page.locator('.game-board canvas').first.bounding_box()
                return (rect['x'] + v['x'] + (t['gridX'] + .5) * 70 * v['scale'],
                        rect['y'] + v['y'] + (t['gridY'] + .5) * 70 * v['scale'], 70 * v['scale'])

            def command(area, action, data):
                return page.evaluate("a=>gravewrightRealtime.mapCommand('objects',a)",
                                     {'mapId': scene_id, 'area': area, 'action': action, 'data': data})

            page.wait_for_timeout(350)
            page.mouse.click(*center()[:2])
            page.wait_for_function('id=>gravewrightTokenSelection.includes(id)', arg=hero_id)
            for horizontal, vertical, dx, dy in [
                ('ArrowRight', 'ArrowUp', 1, -1), ('ArrowLeft', 'ArrowUp', -1, -1),
                ('ArrowRight', 'ArrowDown', 1, 1), ('ArrowLeft', 'ArrowDown', -1, 1),
            ]:
                reset(3, 3)
                page.keyboard.down(horizontal)
                at(3 + dx, 3)
                page.keyboard.down(vertical)
                at(3 + 2 * dx, 3 + dy)
                page.keyboard.down(vertical)  # The OS repeats the most recently held key.
                at(3 + 3 * dx, 3 + 2 * dy)
                page.keyboard.up(vertical)
                page.keyboard.up(horizontal)
            cases.append('All four keyboard diagonals combine held arrows, including key repeat')

            reset(3, 3)
            version = token()['version']
            page.evaluate("""() => new Promise(resolve=>requestAnimationFrame(()=>{
                for(const key of ['ArrowRight','ArrowUp']) dispatchEvent(new KeyboardEvent('keydown',{key,bubbles:true,cancelable:true}));
                resolve();
            }))""")
            at(4, 2)
            page.keyboard.up('ArrowRight'); page.keyboard.up('ArrowUp')
            assert token()['version'] == version + 1
            cases.append('Two arrows in the same frame produce a single diagonal operation')

            reset()
            page.keyboard.down('ArrowRight'); at(3, 2)
            page.keyboard.down('ArrowDown'); at(4, 3)
            page.keyboard.up('ArrowDown')
            page.keyboard.down('ArrowRight'); at(5, 3)
            page.keyboard.up('ArrowRight')
            page.wait_for_timeout(250); at(5, 3)
            cases.append('Releasing one arrow restores cardinal movement; releasing both stops')

            reset()
            x, y, cell = center()
            page.mouse.move(x, y); page.mouse.down()
            page.mouse.move(x + cell, y + cell, steps=8); page.mouse.up()
            at(3, 3)
            x, y, cell = center()
            page.keyboard.down('Alt')
            page.mouse.move(x, y); page.mouse.down()
            page.mouse.move(x - cell / 2, y - cell / 2, steps=8); page.mouse.up()
            page.keyboard.up('Alt')
            at(2.5, 2.5)
            cases.append('Mouse dragging moves diagonally with grid snapping and free Alt movement')

            reset(3, 3)
            wall = command('walls', 'create', {'kind': 'door', 'x1': 220, 'y1': 280, 'x2': 380, 'y2': 280})['wall']['id']
            lighting = page.request.get(f'/api/maps/{scene_id}/state').json()['lighting']
            command('lighting', 'update', {**lighting, 'mode': 'dynamic', 'restrict_gm_movement': True})
            page.wait_for_timeout(250)
            # Deliver both downs in one render frame to verify the chord is one operation.
            page.evaluate("""() => new Promise(resolve=>requestAnimationFrame(()=>{
                for(const key of ['ArrowRight','ArrowDown']) dispatchEvent(new KeyboardEvent('keydown',{key,bubbles:true,cancelable:true}));
                resolve();
            }))""")
            page.wait_for_timeout(250)
            page.keyboard.up('ArrowRight'); page.keyboard.up('ArrowDown')
            at(3, 3)
            x, y, cell = center()
            page.mouse.move(x, y); page.mouse.down()
            page.mouse.move(x + cell, y + cell); page.mouse.up()
            page.wait_for_timeout(250); at(3, 3)
            cases.append('A closed door blocks diagonal keyboard steps and diagonal mouse drags')

            command('walls', 'door', {'wall_id': wall, 'door_state': 'open'})
            page.wait_for_timeout(250)
            x, y, cell = center()
            page.mouse.move(x, y); page.mouse.down()
            page.mouse.move(x + cell, y + cell, steps=8); page.mouse.up()
            at(4, 4)
            page.screenshot(path=str(output / 'diagonal.png'))
            cases.append('Opening the same door permits the diagonal movement')
            assert not errors, errors
        except Exception:
            page.screenshot(path=str(output / 'failure.png'))
            print({'pageErrors': errors, 'cases': cases}, flush=True)
            raise
        finally:
            browser.close()
    return {'passed': True, 'cases': cases, 'pageErrors': errors}


if __name__ == '__main__':
    harness.check_browser = check_browser
    harness.main()
