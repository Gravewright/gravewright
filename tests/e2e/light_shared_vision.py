"""Native light/shader vision controls persist and reveal actual player pixels."""
from io import BytesIO
from PIL import Image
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

            def lit(expected):
                player.wait_for_timeout(300)
                view = player.evaluate('gravewrightMaps.board.viewport()')
                image = Image.open(BytesIO(player.locator('.game-board canvas').first.screenshot())).convert('RGB')
                pixel = image.getpixel((round(view['x'] + 160 * view['scale']), round(view['y'] + 240 * view['scale'])))
                assert (max(pixel) > 30) == expected, (expected, pixel)

            # The player receives a light only while it is on and some of what it lights is in sight.
            command('lighting', 'update', {'mode': 'dynamic', 'darkness': 1, 'lights_out': True})
            door = command('walls', 'create', {'kind': 'door', 'x1': 245, 'x2': 245, 'y1': 180, 'y2': 250})['wall']['id']
            handle = player.locator(f'[data-door-id="{door}"]')
            light = command('lights', 'create', {'x': 150, 'y': 210, 'bright_radius': 2, 'dim_radius': 3, 'intensity': 1})['light']
            lit(False)
            expect(handle).to_have_count(0)
            gm.evaluate("data => dispatchEvent(new CustomEvent('gravewright:selection-edit',{detail:{object:{kind:'light',data}}}))", light)
            editor = gm.locator('.light-editor')
            checkbox = editor.locator('[name=provides_vision]')
            expect(checkbox).not_to_be_checked()
            checkbox.check()
            player.wait_for_function('lightState?.lights[0]?.provides_vision===true')
            lit(True)
            expect(handle).to_be_visible()
            blocker = command('walls', 'create', {'kind': 'wall', 'x1': 200, 'x2': 200, 'y1': 0, 'y2': 500})['wall']['id']
            expect(handle).to_have_count(0)
            command('walls', 'delete', {'wall_id': blocker})
            expect(handle).to_be_visible()
            editor.locator('[name=enabled]').uncheck()
            player.wait_for_function('lightState?.lights.length===0')
            lit(False)
            expect(handle).to_have_count(0)
            editor.locator('[name=enabled]').check()
            player.wait_for_function('lightState?.lights[0]?.enabled===true')
            checkbox.uncheck()
            player.wait_for_function('lightState?.lights.length===0')
            lit(False)
            editor.locator('[data-window-action=close],[data-frame-action=close]').first.click()
            cases.append('Light checkbox persists live; vision respects walls; disabling light/vision hides scene and door')

            for locale, label in [('en', 'Reveal vision'), ('pt-BR', 'Revelar visão'), ('es', 'Revelar visión')]:
                harness.change_locale(gm, locale, seed['campaign'])
                gm.reload()
                gm.wait_for_function('!!window.gravewrightMaps?.board?.viewport()')
                gm.evaluate("id => dispatchEvent(new CustomEvent('gravewright:open-scene',{detail:{id}}))", scene)
                gm.wait_for_function('id => gravewrightMaps.current?.id === id', arg=scene)
                gm.evaluate("data => dispatchEvent(new CustomEvent('gravewright:selection-edit',{detail:{object:{kind:'light',data}}}))", light)
                expect(editor.get_by_label(label, exact=True)).to_be_visible()
                gm.screenshot(path=str(output / f'light-{locale}.png'))
                editor.locator('[data-window-action=close],[data-frame-action=close]').first.click()
            harness.change_locale(gm, 'en', seed['campaign'])
            gm.reload()
            gm.wait_for_function('!!window.gravewrightMaps?.board?.viewport()')
            gm.evaluate("id => dispatchEvent(new CustomEvent('gravewright:open-scene',{detail:{id}}))", scene)
            gm.wait_for_function('id => gravewrightMaps.current?.id === id', arg=scene)
            shader = command('shaders', 'create', {'x': 150, 'y': 210, 'radius': 3,
                'name': 'Vision test', 'source': 'void main() { finalColor = vec4(0.0); }', 'light_emission': 1})['shader']
            gm.get_by_role('group', name='Layers', exact=True).get_by_role('button', name='Effects', exact=True).click()
            origin = gm.locator('[data-effect-kind=shader]').first.bounding_box()
            gm.mouse.dblclick(origin['x'] + origin['width'] / 2, origin['y'] + origin['height'] / 2)
            shader_editor = gm.locator('.effect-editor--shader')
            shared = shader_editor.locator('[name=provides_vision]')
            expect(shared).not_to_be_checked()
            shared.check()
            shader_editor.locator('.effect-editor__actions button').last.click()
            player.wait_for_function('lightState?.shaders[0]?.provides_vision===true')
            lit(True)
            expect(handle).to_be_visible()
            gm.screenshot(path=str(output / 'shader-vision.png'))
            shader_editor.get_by_label('Emit light', exact=True).fill('0')
            expect(shared).to_be_hidden()
            shader_editor.locator('.effect-editor__actions button').last.click()
            player.wait_for_function('lightState?.shaders.length===0')
            lit(False)
            expect(handle).to_have_count(0)
            cases.append('Emitting shader checkbox saves vision; zero emission hides checkbox and revokes shared sight')
            assert not errors, errors
        finally:
            browser.close()
    return {'passed': True, 'cases': cases, 'pageErrors': errors}


if __name__ == '__main__':
    harness.check_browser = check_browser
    harness.main()
