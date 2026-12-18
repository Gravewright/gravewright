"""Dynamic exploration keeps only gray terrain; optional GM collisions match server rules."""
from io import BytesIO
from PIL import Image, ImageDraw
import map_builder as harness


def check_browser(base, seed, output, executable, db_snapshot):
    import django
    django.setup()
    from gravewright.accounts.models import User
    from gravewright.actors.models import Actor
    from gravewright.tokens.models import Token
    from gravewright.maps.models import Tile
    from gravewright.pdf_system.schema import normalize
    player_id = User.objects.get(email='player@map-builder.test').pk
    actor = Actor.objects.create(campaign_id=seed['campaign'], name='Explorer', data=normalize({}),
                                 permissions={str(player_id): 'owner'})
    hero = Token.objects.create(scene_id=seed['broadcastScene'], actor=actor, grid_x=1, grid_y=1, vision_range=2)
    enemy_actor = Actor.objects.create(campaign_id=seed['campaign'], name='Creature', data=normalize({}))
    Token.objects.create(scene_id=seed['broadcastScene'], actor=enemy_actor, grid_x=2, grid_y=1, vision_range=0)
    terrain = Image.new('RGB', (512, 512), '#45635c')
    ImageDraw.Draw(terrain).rectangle((40, 140, 85, 185), fill='#b0c090')
    tile = Tile.objects.get(scene_id=seed['broadcastScene'], lod=0, x=0, y=0)
    with tile.file.open('wb') as file:
        terrain.save(file, 'WEBP')
    hero_id = str(hero.pk)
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
                context = browser.new_context(base_url=base, viewport={'width': 1440, 'height': 1000})
                context.add_cookies([{**seed['sessions'][role], 'url': base}])
                page = context.new_page()
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(f"{base}/game/{seed['campaign']}")
                page.wait_for_function('!!window.gravewrightMaps?.board?.viewport()')
                if role == 'gm':
                    page.evaluate("id => dispatchEvent(new CustomEvent('gravewright:open-scene',{detail:{id}}))", scene)
                page.wait_for_function('id => gravewrightMaps.current?.id === id', arg=scene)
                pages[role] = page
            gm, player = pages['gm'], pages['player']

            def command(area, action, data):
                return gm.evaluate("a => gravewrightRealtime.mapCommand('objects',a)",
                    {'mapId': scene, 'area': area, 'action': action, 'data': data})

            def lighting(**values):
                state = gm.request.get(f'/api/maps/{scene}/state').json()['lighting']
                command('lighting', 'update', {**state, **values})

            def tokens():
                return gm.request.get(f"/api/containers/{seed['campaign']}/maps/{scene}/tokens").json()['tokens']

            def position():
                return next(t for t in tokens() if t['id'] == hero_id)

            def move(x, y):
                return gm.evaluate("data => gravewrightRealtime.resourceCommand('tokens','move',data)",
                    {'mapId': scene, 'id': hero_id, 'gridX': x, 'gridY': y, 'expectedVersion': position()['version']})

            def pixel(page, x, y):
                page.wait_for_timeout(350)
                view = page.evaluate('gravewrightMaps.board.viewport()')
                image = Image.open(BytesIO(page.locator('.game-board canvas').first.screenshot())).convert('RGB')
                return image.getpixel((round(view['x'] + x * view['scale']), round(view['y'] + y * view['scale'])))

            def gray(p):
                assert 15 < max(p) < 90 and max(p) - min(p) <= 2, p

            lighting(mode='dynamic', darkness=1, lights_out=True, remember_exploration=True)
            assert max(pixel(player, 155, 80)) > 30
            assert max(pixel(player, 350, 50)) < 5
            move(6, 6)
            gray(pixel(player, 155, 80))
            # Creature remains at (175,105), but explored terrain must hide its live body.
            gray(pixel(player, 175, 105))
            assert max(pixel(player, 60, 160)) > max(pixel(player, 155, 80)) + 20
            assert max(pixel(player, 350, 50)) < 5
            player.screenshot(path=str(output / 'explored-gray.png'))
            cases.append('Moving vision leaves gray terrain, hides old creatures and keeps unknown regions black')
            player.wait_for_timeout(1100)
            player.reload()
            player.wait_for_function('!!window.gravewrightMaps?.board?.viewport()')
            gray(pixel(player, 155, 80))
            lighting(remember_exploration=False)
            assert max(pixel(player, 155, 80)) < 5
            lighting(remember_exploration=True)
            gray(pixel(player, 155, 80))
            cases.append('Exploration survives reload and disabling/re-enabling; only compact geometry is cached')

            move(3, 2)
            command('walls', 'create', {'kind': 'wall', 'x1': 280, 'x2': 280, 'y1': 0, 'y2': 512})
            gm.locator('[data-map-visibility]:visible').first.click()
            panel = gm.locator('.game-panel--visibility')
            checkbox = panel.locator('[data-lighting-option=restrict_gm_movement]')
            checkbox.check()
            expect(checkbox).to_be_enabled()
            assert gm.request.get(f'/api/maps/{scene}/state').json()['lighting']['restrict_gm_movement'] is True
            panel.locator('[data-visibility-action=close]').click()
            gm.wait_for_timeout(350)
            view = gm.evaluate('gravewrightMaps.board.viewport()')
            bounds = gm.locator('.game-board canvas').first.bounding_box()
            x, y = bounds['x'] + view['x'] + 245 * view['scale'], bounds['y'] + view['y'] + 175 * view['scale']
            gm.mouse.click(x, y)
            gm.keyboard.press('ArrowRight')
            gm.wait_for_timeout(350)
            assert position()['gridX'] == 3, position()
            gm.mouse.move(x, y)
            gm.mouse.down()
            gm.mouse.move(x + 140 * view['scale'], y, steps=12)
            gm.mouse.up()
            gm.wait_for_timeout(350)
            assert position()['gridX'] < 3.5, position()
            # Move back within this side before checking the unrestricted case.
            move(3, 2)
            lighting(restrict_gm_movement=False)
            gm.wait_for_timeout(300)
            gm.mouse.click(x, y)
            gm.keyboard.press('ArrowRight')
            gm.wait_for_timeout(500)
            assert position()['gridX'] == 4, position()
            cases.append('GM checkbox blocks keyboard and drag at walls; disabling restores normal GM movement')

            for locale, labels in [('en', ['Remember explored areas', 'GM tokens respect walls']),
                                   ('pt-BR', ['Manter áreas exploradas', 'Tokens do GM respeitam paredes']),
                                   ('es', ['Mantener áreas exploradas', 'Los tokens del GM respetan las paredes'])]:
                harness.change_locale(gm, locale, seed['campaign'])
                gm.reload()
                gm.wait_for_function('!!window.gravewrightMaps?.board?.viewport()')
                gm.evaluate("id => dispatchEvent(new CustomEvent('gravewright:open-scene',{detail:{id}}))", scene)
                gm.wait_for_function('id => gravewrightMaps.current?.id === id', arg=scene)
                gm.locator('[data-map-visibility]:visible').first.click()
                for label in labels:
                    expect(panel.get_by_label(label, exact=True)).to_be_visible()
                expect(panel.get_by_label(labels[0], exact=True)).to_be_checked()
                expect(panel.get_by_label(labels[1], exact=True)).not_to_be_checked()
                gm.screenshot(path=str(output / f'options-{locale}.png'))
                panel.locator('[data-mode=manual]').click()
                expect(panel.get_by_label(labels[0], exact=True)).to_be_hidden()
                panel.locator('[data-mode=dynamic]').click()
                expect(panel.get_by_label(labels[0], exact=True)).to_be_visible()
                expect(panel.locator('[data-mode=dynamic]')).to_be_enabled()
            cases.append('EN/PT-BR/ES labels, persisted values and contextual visibility')
            assert not errors, errors
        finally:
            browser.close()
    return {'passed': True, 'cases': cases, 'pageErrors': errors}


if __name__ == '__main__':
    harness.check_browser = check_browser
    harness.main()
